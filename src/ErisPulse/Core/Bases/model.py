"""
ErisPulse 数据模型层（ORM）—— 声明式模型与 Active Record CRUD

构建于内置存储层（:mod:`ErisPulse.Core.storage`，SQLite / MySQL / PostgreSQL）
之上：模型对后端透明——切换 ``ErisPulse.storage.backend`` 配置即可换库，模型
代码不变。自动建表、增删改查、查询表达式均由字段声明驱动。

声明形态与声明式配置类（``Core/Bases/config_schema.py``）对齐：一份约束词表
（choices / ge / le / max_length）、同一校验器引擎
（:func:`ErisPulse.Core.Bases.config_schema.validate_field_constraints`）、
同一类型类别注册表（:func:`ErisPulse.Core.Bases.config_schema.python_type_category`）。
基座有意分立——配置字段是普通值（TOML 往返），模型字段是列描述符
（类访问=查询表达式，实例访问=行值），生命周期与消费点各自独立。

{!--< tips >!--}
1. 表名默认取类名 snake_case（``UserProfile → user_profile``），可用
   ``__tablename__`` 覆写
2. ``Field(autoincrement=True)`` 的主键由数据库自增，``create`` 后自动回填
   （``save`` 主键缺失退化为插入时同样回填）
3. ``list`` / ``dict`` 类型字段（含 ``list[int]`` 等参数化泛型）以 JSON
   文本列存储，读写自动序列化
4. 环境无关：``Model.__storage__`` 可覆写为自定义 SQL 存储后端实例
   （默认使用全局 ``ErisPulse.Core.storage`` 单例）
5. 处于 ``storage.atransaction()`` 环境事务内时，读写自动复用事务连接，
   随事务统一提交/回滚
6. 关系映射：``relationship()`` 声明 has-many / belongs-to，实例上链式查询
   或直接 await（见 :class:`Relationship`）
7. 复合主键：多个 ``Field(primary_key=True)`` 组成表级 ``PRIMARY KEY (a, b)``
   约束（自增主键仅单列）；``__unique_together__`` 声明联合唯一（唯一索引
   实现，已存在的表自动补建）
8. 惯用快捷：``get_or_create`` / ``update_or_create``、
   ``save(update_fields=[...])`` 部分列更新、``Field(auto_now_add=True /
   auto_now=True)`` 时间戳列、``Field(on_delete="CASCADE")`` 外键删除动作
9. 类型检查友好：条件入口（``where`` / ``count`` / ``delete_all`` /
   ``update_all`` 等）同时接受 ``Condition`` 与 ``bool``——字段按值类型注解
   （``age: int = Field(...)``）声明时，类访问比较（``User.age > 18``）在
   类型检查器视角为 ``bool``（注解类型屏蔽描述符协议），运行时实际产物是
   :class:`Condition`；框架拒绝真
   ``bool`` 入参（无法编译为 SQL 条件）。IN 条件用 :meth:`Model.where_in`
   （``Field.in_`` 挂在运行时列表达式上，值注解风格下静态不可达）
{!--< /tips >!--}

:example:
>>> from ErisPulse.Core.Bases import Model, Field
>>>
>>> class User(Model):
...     id: int = Field(primary_key=True, autoincrement=True)
...     name: str = Field(max_length=64)
...     age: int = Field(default=0, ge=0, le=150)
>>> await User.create_table()
>>> alice = await User.create(name="Alice", age=20)
>>> adults = await User.where(User.age > 18).all()
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
import time
from collections.abc import Generator
from typing import Any, ClassVar, Generic, TypeVar

if sys.version_info >= (3, 11):
    from typing import Self, dataclass_transform
else:
    from typing_extensions import Self, dataclass_transform


from .config_schema import python_type_category, validate_field_constraints
from .sql_base import SQLDialect, SQLStorageBase
from .storage import _current_txn

_UNSET = object()
_SNAKE_RE = re.compile(r"(?<!^)(?=[A-Z])")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# 类别 → SQL 基础列类型（与 config 的 TOML 映射同源派生自 python_type_category）
_CATEGORY_TO_SQL: dict[str, str] = {
    "int": "INTEGER",
    "float": "REAL",
    "bool": "BOOLEAN",
    "str": "TEXT",
    "list": "TEXT",
    "dict": "TEXT",
}

# 需要读写 JSON 序列化的类别
_JSON_CATEGORIES = frozenset({"list", "dict"})

# Field(on_delete=...) 允许的外键删除动作（SQL 标准，三后端通用）
_ON_DELETE_ACTIONS = frozenset({"CASCADE", "SET NULL", "RESTRICT", "NO ACTION", "SET DEFAULT"})

# 查询集持有的模型类型
ModelT = TypeVar("ModelT", bound="Model")


class Field:
    """
    模型字段描述符（声明式列定义）

    :param default: 字段默认值（未提供且非自增主键 → 必填 NOT NULL）
    :param primary_key: 是否主键；多个 ``primary_key=True`` 字段组成复合主键
        （DDL 收敛为表级 ``PRIMARY KEY (a, b)`` 约束）
    :param autoincrement: 是否自增主键（隐含 primary_key，整型；单列主键专用，
        与其他主键字段共存时模型定义报错）
    :param max_length: 字符串最大长度（生成 VARCHAR(n)，并参与写入校验）
    :param nullable: 是否允许 NULL（默认 False → NOT NULL）
    :param index: 是否生成普通索引
    :param unique: 是否唯一约束
    :param choices: 枚举选项（写入校验）
    :param ge: 数值下界（写入校验）
    :param le: 数值上界（写入校验）
    :param description: 字段描述（i18n 字典格式与配置类一致，预留文档/面板用）
    :param column_type: 覆写 SQL 列类型定义（如 ``"TEXT"``）；默认按类型注册表派生
    :param foreign_key: 列级外键约束（``"表.列"``，如 ``"users.id"``）——DDL 生成
        ``REFERENCES`` 约束（关系映射的基础设施；ORM 级关系对象后续版本交付）
    :param on_delete: 外键删除动作（``foreign_key`` 声明时生效）：``"CASCADE"``
        / ``"SET NULL"`` / ``"RESTRICT"`` / ``"NO ACTION"`` / ``"SET DEFAULT"``，
        生成 ``ON DELETE`` 子句；其他值模型定义报错
    :param auto_now_add: 插入时自动写入当前时间戳（``time.time()`` 浮点纪秒）
    :param auto_now: 插入与实例 ``save()`` 更新时均自动写入当前时间戳
        （隐含插入侧行为；``QuerySet.update`` 批量路径不触发）

    :example:
    >>> id: int = Field(primary_key=True, autoincrement=True)
    >>> name: str = Field(max_length=64)
    >>> created_at: float = Field(auto_now_add=True)
    >>> user_id: int = Field(foreign_key="users.id", on_delete="CASCADE")
    """

    def __new__(cls, *args: Any, **kwargs: Any) -> Any:
        """
        实例化类型标注为 ``Any``

        类体声明 ``name: str = Field(...)`` 的赋值侧类型检查：Field 是声明
        哨兵（类属性由 Model 机制消费、实例属性由 ``__init__`` 写入真实值），
        哨兵本身与声明类型不匹配——返回 ``Any`` 让类型检查器跳过赋值侧检查；
        实例属性读取类型由声明注解（``str`` / ``int``）提供。
        """
        return super().__new__(cls)

    def __init__(
        self,
        default: Any = _UNSET,
        *,
        default_factory: Any | None = None,
        primary_key: bool = False,
        autoincrement: bool = False,
        max_length: int | None = None,
        nullable: bool = False,
        index: bool = False,
        unique: bool = False,
        choices: list | tuple | None = None,
        ge: int | float | None = None,
        le: int | float | None = None,
        description: dict | None = None,
        column_type: str | None = None,
        foreign_key: str | None = None,
        on_delete: str | None = None,
        auto_now_add: bool = False,
        auto_now: bool = False,
    ) -> None:
        """
        初始化字段声明

        :param default: [Any] 默认值（未提供且非自增主键 → 必填 NOT NULL）
        :param default_factory: [Any | None] 默认值工厂（default 未提供时调用取默认值）
        :param primary_key: [bool] 是否主键（多个主键字段组成复合主键）
        :param autoincrement: [bool] 是否自增主键（隐含 primary_key，单列主键专用）
        :param max_length: [int | None] 字符串最大长度（生成 VARCHAR(n)，参与写入校验）
        :param nullable: [bool] 是否允许 NULL（默认 False → NOT NULL）
        :param index: [bool] 是否生成普通索引
        :param unique: [bool] 是否唯一约束
        :param choices: [list | tuple | None] 枚举选项（写入校验）
        :param ge: [int | float | None] 数值下界（写入校验）
        :param le: [int | float | None] 数值上界（写入校验）
        :param description: [dict | None] 字段描述（i18n 字典格式，与配置类一致）
        :param column_type: [str | None] 覆写 SQL 列类型定义（默认按类型注册表派生）
        :param foreign_key: [str | None] 列级外键约束（``"表.列"``，如 ``"users.id"``）
        :param on_delete: [str | None] 外键删除动作（``"CASCADE"`` / ``"SET NULL"`` /
            ``"RESTRICT"`` / ``"NO ACTION"`` / ``"SET DEFAULT"``）
        :param auto_now_add: [bool] 插入时自动写入当前时间戳（``time.time()`` 浮点纪秒）
        :param auto_now: [bool] 插入与实例 ``save()`` 更新时均自动写入当前时间戳
        :raises ValueError: ``on_delete`` 不在允许动作集合内时
        """
        if autoincrement:
            primary_key = True
        action = (on_delete or "").strip().upper()
        if action and action not in _ON_DELETE_ACTIONS:
            raise ValueError(
                f"invalid on_delete action: {on_delete!r} "
                f"(expected one of {', '.join(sorted(_ON_DELETE_ACTIONS))})"
            )
        self.default = default
        self.default_factory = default_factory
        self.primary_key = primary_key
        self.autoincrement = autoincrement
        self.max_length = max_length
        self.nullable = nullable
        self.index = index
        self.unique = unique
        self.choices = list(choices) if choices else None
        self.ge = ge
        self.le = le
        self.description = description
        self.column_type = column_type
        self.foreign_key = foreign_key
        self.on_delete = action or None
        self.auto_now_add = auto_now_add or auto_now
        self.auto_now = auto_now
        self.name: str = ""
        self.owner: type[Model] | None = None
        self.category: str = "str"

    def __set_name__(self, owner: type[Model], name: str) -> None:
        if not _IDENTIFIER_RE.fullmatch(name):
            raise ValueError(f"invalid field name: {name!r}")
        self.name = name
        self.owner = owner
        self.category = python_type_category(self._annotation())

    def _annotation(self) -> Any:
        """字段注解（__set_name__ 阶段从 owner __annotations__ 反查）"""
        if self.owner is None:
            return str
        for klass in self.owner.__mro__:
            if self.name in klass.__annotations__:
                return klass.__annotations__[self.name]
        return str

    @property
    def required(self) -> bool:
        """是否必填（无默认值且非自增且非自动时间列；自动时间列插入时必然打点）"""
        return (
            self.default is _UNSET
            and self.default_factory is None
            and not self.autoincrement
            and not self.auto_now_add
        )

    def effective_default(self) -> Any:
        """运行时默认值（default 优先，其次 default_factory，否则 None）"""
        if self.default is not _UNSET:
            return self.default
        if self.default_factory is not None:
            return self.default_factory()
        return None

    def to_db_value(self, value: Any) -> Any:
        """写入数据库的参数值（JSON 列序列化；其余原样）"""
        if value is not None and self.is_json and not isinstance(value, str):
            return json.dumps(value, ensure_ascii=False)
        return value

    @property
    def is_json(self) -> bool:
        """是否 JSON 序列化列"""
        return self.category in _JSON_CATEGORIES

    # ---- 描述符协议 ----

    def __get__(self, instance: Any, owner: type[Model] | None = None) -> Any:
        if instance is None:
            # 类访问 → 查询列表达式（User.age > 18）
            return ColumnExpr(self.name, self.category)
        if self.name in instance.__dict__:
            return instance.__dict__[self.name]
        return None

    def __set__(self, instance: Any, value: Any) -> None:
        # 实例内存值保持原生类型（序列化仅在写库参数层：create/save/update）
        instance.__dict__[self.name] = value

    # ---- DDL 片段 ----

    def sql_type(self) -> str:
        """列类型定义（方言翻译前的统一记号，由 aCreateTable 翻译）"""
        if self.column_type:
            return self.column_type
        base = _CATEGORY_TO_SQL[self.category]
        if self.category == "str" and self.max_length:
            return f"VARCHAR({self.max_length})"
        return base

    def column_definition(self, *, nullable_override: bool | None = None) -> str:
        """单列 DDL 定义（统一记号）

        :param nullable_override: 覆写可空性渲染（如自动迁移为存量行回填
            而强制省略 NOT NULL）；None 表示按字段声明
        """
        parts = [self.sql_type()]
        if self.autoincrement:
            # 自增主键交给方言钩子（aCreateTable 翻译 AUTOINCREMENT 记号）
            parts = ["INTEGER PRIMARY KEY AUTOINCREMENT"]
        elif self.primary_key and not self._is_composite_pk():
            parts.append("PRIMARY KEY")
        emit_not_null = not self.nullable and not (self.primary_key and not self._is_composite_pk())
        if nullable_override is not None:
            emit_not_null = not nullable_override
        if emit_not_null:
            parts.append("NOT NULL")
        if self.unique and not self.primary_key:
            parts.append("UNIQUE")
        if self.default is not _UNSET and not self.autoincrement:
            parts.append(f"DEFAULT {self._sql_literal(self.default)}")
        if self.foreign_key:
            # 列级外键约束：格式 "表.列"（如 "users.id"）→ REFERENCES users(id)
            ref_table, _, ref_col = (self.foreign_key or "").partition(".")
            if ref_table and ref_col:
                parts.append(f"REFERENCES {ref_table}({ref_col})")
                if self.on_delete:
                    parts.append(f"ON DELETE {self.on_delete}")
        return " ".join(parts)

    def _is_composite_pk(self) -> bool:
        """{!--< internal-use >!--} 所属模型是否复合主键（inline PRIMARY KEY 仅单主键列合法）"""
        if self.owner is None:
            return False
        return sum(1 for f in self.owner._fields.values() if f.primary_key) > 1

    def _sql_literal(self, value: Any) -> str:
        """默认值的 DDL 字面量（仅声明性默认值，运行值走参数绑定）

        {!--< tips >!--}
        已知局限：反斜杠按字面渲染（仅 ``''`` 转义）。MySQL 默认
        sql_mode 下 ``\\`` 是字符串转义符，含反斜杠的声明默认值在 MySQL
        上的 DDL 语义会偏移；本层无方言信息（统一记号由 aCreateTable
        翻译），如需精确跨方言行为请避免在声明默认值中使用反斜杠。
        {!--< /tips >!--}
        """
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            # TRUE/FALSE 三方言通用（sqlite ≥3.23 / MySQL / PostgreSQL）——
            # 数字字面量 1/0 会被 PostgreSQL 的 BOOLEAN 列拒绝
            return "TRUE" if value else "FALSE"
        if isinstance(value, (int, float)):
            return str(value)
        if self.is_json:
            value = json.dumps(value, ensure_ascii=False)
        return "'" + str(value).replace("'", "''") + "'"


class ColumnExpr:
    """
    列查询表达式（模型类属性访问的返回值）

    支持比较运算符生成条件节点与 ``&`` / ``|`` 组合：
    ``(User.age > 18) & (User.name == "Alice")``

    {!--< internal-use >!--}
    由 Field.__get__ 在类访问时创建，模块作者无需直接实例化
    {!--< /internal-use >!--}
    """

    # __eq__ 被重载为条件构造（返回 Condition），本对象不支持哈希
    __hash__ = None  # type: ignore[assignment]

    def __init__(self, column: str, category: str = "str") -> None:
        """
        绑定列名与类型类别

        :param column: [str] 列名
        :param category: [str] 类型类别（``python_type_category`` 口径，默认 ``"str"``）
        """
        self.column = column
        self.category = category

    def _cond(self, op: str, value: Any) -> Condition:
        return Condition(self.column, op, value)

    def __gt__(self, other: Any) -> Condition:
        return self._cond(">", other)

    def __ge__(self, other: Any) -> Condition:
        return self._cond(">=", other)

    def __lt__(self, other: Any) -> Condition:
        return self._cond("<", other)

    def __le__(self, other: Any) -> Condition:
        return self._cond("<=", other)

    def __eq__(self, other: Any) -> Condition:  # type: ignore[override]
        return self._cond("=", other)

    def __ne__(self, other: Any) -> Condition:  # type: ignore[override]
        return self._cond("!=", other)

    def in_(self, values: list | tuple) -> Condition:
        """IN 条件（``User.id.in_([1, 2, 3])``）"""
        return self._cond("IN", list(values))


class Condition:
    """查询条件节点（叶子比较 / AND-OR 组合），编译为参数化 WHERE 片段"""

    def __init__(
        self,
        column: str | None = None,
        op: str | None = None,
        value: Any = None,
        combinator: str | None = None,
        left: Condition | None = None,
        right: Condition | None = None,
    ) -> None:
        """
        构造条件节点（叶子比较或 AND-OR 组合）

        :param column: [str | None] 叶子节点列名
        :param op: [str | None] 比较运算符（``=`` / ``!=`` / ``>`` / ``>=`` / ``<`` / ``<=`` / ``IN``）
        :param value: [Any] 比较值
        :param combinator: [str | None] 组合运算符（``"AND"`` / ``"OR"``）
        :param left: [Condition | None] 组合左子节点
        :param right: [Condition | None] 组合右子节点
        """
        self.column = column
        self.op = op
        self.value = value
        self.combinator = combinator
        self.left = left
        self.right = right

    def __bool__(self) -> bool:
        """禁用真值判断：条件对象只能传给 :meth:`Model.where` 等查询入口"""
        raise TypeError(
            "Condition cannot be used as a boolean — pass it to Model.where(...) "
            "instead (e.g. `User.where(User.age > 18).all()`, not `if User.age > 18:`)"
        )

    def __and__(self, other: Condition) -> Condition:
        # bool 守卫：虚拟类型经组合链漏入的真布尔（与条件入口同一指引文案）
        if isinstance(other, bool):
            raise TypeError(_BOOL_CONDITION_ERROR)
        return Condition(combinator="AND", left=self, right=other)

    def __or__(self, other: Condition) -> Condition:
        if isinstance(other, bool):
            raise TypeError(_BOOL_CONDITION_ERROR)
        return Condition(combinator="OR", left=self, right=other)

    def __rand__(self, other: Condition) -> Condition:
        if isinstance(other, bool):
            raise TypeError(_BOOL_CONDITION_ERROR)
        return Condition(combinator="AND", left=other, right=self)

    def __ror__(self, other: Condition) -> Condition:
        if isinstance(other, bool):
            raise TypeError(_BOOL_CONDITION_ERROR)
        return Condition(combinator="OR", left=other, right=self)

    def compile(self, dialect: SQLDialect | None = None) -> tuple[str, list[Any]]:
        """
        编译为 (WHERE 片段, 参数列表)；片段为空串表示无条件

        :param dialect: 方言（提供时标识符按方言引号引用，缺省为双引号记号）
        """
        if self.combinator:
            left, right = self.left, self.right
            if left is None or right is None:
                return "", []
            left_sql, left_params = left.compile(dialect)
            right_sql, right_params = right.compile(dialect)
            if not left_sql:
                return right_sql, right_params
            if not right_sql:
                return left_sql, left_params
            return f"({left_sql} {self.combinator} {right_sql})", [*left_params, *right_params]

        assert self.column is not None  # 叶子节点必有列名
        quoted = _quote_ident(self.column, dialect)
        if self.op == "IN":
            if not self.value:
                return "1=0", []  # 空集合 IN 恒假
            marks = ", ".join("?" for _ in self.value)
            return f"{quoted} IN ({marks})", list(self.value)
        if self.value is None:
            if self.op == "=":
                return f"{quoted} IS NULL", []
            if self.op == "!=":
                return f"{quoted} IS NOT NULL", []
        return f"{quoted} {self.op} ?", [self.value]


def _validate_column(name: str) -> str:
    """列名合法性校验（防注入；与 sql_base 的标识符校验同一口径）"""
    if not _IDENTIFIER_RE.fullmatch(name):
        raise ValueError(f"invalid column name: {name!r}")
    return name


def _quote_ident(name: str, dialect: SQLDialect | None = None) -> str:
    """
    标识符引用（优先方言引号；无方言时回落双引号记号，SQLite/Postgres 通用）
    """
    _validate_column(name)
    return dialect.quote(name) if dialect is not None else f'"{name}"'


class QuerySet(Generic[ModelT]):
    """
    链式查询集（惰性构建，await 终结符执行）

    ``User.where(...).order_by("-age").limit(10).all()``

    终结符返回值静态类型化：``all() -> list[User]`` / ``first() -> User | None``
    （模型实例可类型安全地访问声明字段）。

    注意：链式方法（where / order_by / limit / offset）**就地修改**当前实例
    并返回自身——复用中间 QuerySet 对象会让条件互相串染；需要分支查询时，
    请各自从 :meth:`Model.where` 重新构建。

    {!--< internal-use >!--}
    由 :meth:`Model.where` 创建；update / delete 亦经由 QuerySet 应用条件
    {!--< /internal-use >!--}
    """

    def __init__(self, model: type[ModelT], condition: Condition | None = None) -> None:
        """
        绑定目标模型与初始条件

        :param model: [type[ModelT]] 目标模型类
        :param condition: [Condition | None] 初始查询条件（None 为无条件）
        """
        self._model = model
        self._condition = condition
        self._order: list[str] = []
        self._limit: int | None = None
        self._offset: int | None = None

    def order_by(self, *fields: str) -> Self:
        """排序（``"age"`` 升序 / ``"-age"`` 降序）"""
        self._order.extend(fields)
        return self

    def limit(self, n: int) -> Self:
        """
        限制返回行数（就地修改并返回自身）

        :param n: [int] 最大返回行数
        :return: [Self] 查询集自身
        """
        self._limit = n
        return self

    def offset(self, n: int) -> Self:
        """
        设置结果偏移行数（就地修改并返回自身）

        :param n: [int] 跳过的行数
        :return: [Self] 查询集自身
        """
        self._offset = n
        return self

    # ---- SQL 构建 ----

    def _where_clause(self, dialect: SQLDialect | None = None) -> tuple[str, list[Any]]:
        if self._condition is None:
            return "", []
        sql, params = self._condition.compile(dialect)
        return (f" WHERE {sql}", params) if sql else ("", [])

    def _order_clause(self, dialect: SQLDialect | None = None) -> str:
        if not self._order:
            return ""
        parts = []
        for item in self._order:
            desc = item.startswith("-")
            name = _quote_ident(item[1:] if desc else item, dialect)
            parts.append(f"{name} DESC" if desc else f"{name} ASC")
        return " ORDER BY " + ", ".join(parts)

    def _limit_clause(self, params: list[Any]) -> str:
        clause = ""
        if self._limit is not None:
            clause += " LIMIT ?"
            params.append(self._limit)
        if self._offset is not None:
            clause += " OFFSET ?"
            params.append(self._offset)
        return clause

    # ---- 终结符 ----

    async def all(self) -> list[ModelT]:
        """执行查询，返回模型实例列表"""
        storage = self._model._get_storage()
        dialect = storage.dialect
        where_sql, where_params = self._where_clause(dialect)
        params: list[Any] = [*where_params]
        sql = (
            f"SELECT * FROM {_quote_ident(self._model.table_name(), dialect)}{where_sql}"
            f"{self._order_clause(dialect)}{self._limit_clause(params)}"
        )
        rows, cols = await storage._execute_query("select", sql, params)
        return [self._model._row_to_instance(dict(zip(cols or [], row, strict=False))) for row in rows]

    async def first(self) -> ModelT | None:
        """执行查询，返回首个实例（无结果为 None）

        在查询集**副本**上附加 ``LIMIT 1``，不修改原查询集——同一实例先
        ``first()`` 再 ``all()`` 仍返回全量结果。
        """
        clone = copy.copy(self)
        clone.limit(1)
        results = await clone.all()
        return results[0] if results else None

    async def count(self) -> int:
        """
        统计满足查询条件的总行数

        语义说明：count **不受 limit / offset 影响**——返回满足 where 条件的
        全部行数（"符合条件的有多少条"），而非分页窗口内的条数。
        """
        storage = self._model._get_storage()
        dialect = storage.dialect
        where_sql, where_params = self._where_clause(dialect)
        sql = f"SELECT COUNT(*) FROM {_quote_ident(self._model.table_name(), dialect)}{where_sql}"
        return int(await storage._execute_query("count", sql, where_params))

    async def update(self, **values: Any) -> int:
        """
        批量更新符合条件的行

        :return: 受影响行数
        """
        fields_map = self._model.columns()
        updates = {k: v for k, v in values.items() if k in fields_map}
        if not updates:
            return 0
        storage = self._model._get_storage()
        dialect = storage.dialect
        sets, params = [], []
        for name, value in updates.items():
            sets.append(f"{_quote_ident(name, dialect)} = ?")
            params.append(fields_map[name].to_db_value(value))
        where_sql, where_params = self._where_clause(dialect)
        sql = (
            f"UPDATE {_quote_ident(self._model.table_name(), dialect)} "
            f"SET {', '.join(sets)}{where_sql}"
        )
        return int(await storage._execute_query("dml", sql, [*params, *where_params]))

    async def delete(self) -> int:
        """
        删除符合条件的行

        :return: 受影响行数
        """
        storage = self._model._get_storage()
        dialect = storage.dialect
        where_sql, where_params = self._where_clause(dialect)
        sql = f"DELETE FROM {_quote_ident(self._model.table_name(), dialect)}{where_sql}"
        return int(await storage._execute_query("dml", sql, where_params))


class _RelatedMany(QuerySet[ModelT]):
    """
    {!--< internal-use >!--}
    has-many 关系查询集：在 :class:`QuerySet` 全部链式能力之上，
    附带 ``create`` 自动回填本表主键到对方外键列
    """

    def __init__(self, model: type[ModelT], condition: Condition | None, instance: Model, fk: str) -> None:
        """
        {!--< internal-use >!--}
        绑定 has-many 关系查询上下文

        :param model: [type[ModelT]] 对方模型类
        :param condition: [Condition | None] 外键等值条件
        :param instance: [Model] 本表实例（``create`` 回填主键的来源）
        :param fk: [str] 对方表外键列名
        """
        super().__init__(model, condition)
        self._owner = instance
        self._fk = fk

    def where(self, *conditions: Condition | bool) -> _RelatedMany[ModelT]:
        """
        追加对方表字段的条件过滤（与关系外键条件 AND 组合）

        条件同时接受 ``bool`` 注解形态（静态虚拟类型，见 :meth:`Model.where`）；
        运行时真 ``bool`` 入参抛 :exc:`TypeError`。

        :example:
        >>> await user.posts.where(Post.title == "hi").all()
        """
        for cond in conditions:
            validated = _condition_arg(cond)
            self._condition = (
                validated if self._condition is None else self._condition & validated
            )
        return self

    async def create(self, **kwargs: Any) -> ModelT:
        """
        创建对方表的一行并自动填入本实例主键

        :example:
        >>> await user.messages.create(content="hi")   # user_id 自动 = user.id
        """
        pks = type(self._owner)._pk_fields()
        if not pks:
            raise ValueError(
                f"{type(self._owner).__name__} has no primary key; "
                f"cannot backfill {self._fk!r} via relationship create"
            )
        if len(pks) > 1:
            raise ValueError(
                f"{type(self._owner).__name__} has a composite primary key; "
                f"relationship create backfills a single fk column only"
            )
        pk_value = self._owner.__dict__.get(pks[0].name)
        if pk_value is None:
            raise ValueError(
                f"{type(self._owner).__name__} has no primary key value; "
                f"cannot backfill {self._fk!r} via relationship create"
            )
        kwargs[self._fk] = pk_value
        return await self._model.create(**kwargs)


class _RelatedOne(Generic[ModelT]):
    """
    {!--< internal-use >!--}
    belongs-to 单条等待器：``author = await msg.author`` 即解析为对方实例或 None。
    外键值为 None 时以短路模式构造（await 直接返回 None，不发起查询）
    """

    __slots__ = ("_query", "_short_circuit")

    def __init__(self, query: QuerySet[ModelT], short_circuit: bool = False) -> None:
        """
        {!--< internal-use >!--}
        绑定 belongs-to 单条查询

        :param query: [QuerySet[ModelT]] 对方表查询集
        :param short_circuit: [bool] 短路模式（await 直接返回 None，不发起查询）
        """
        self._query = query
        self._short_circuit = short_circuit

    def __await__(self) -> Generator[Any, Any, ModelT | None]:
        if self._short_circuit:
            return _related_none().__await__()
        return self._query.first().__await__()


async def _related_none() -> None:
    """{!--< internal-use >!--} belongs-to 外键为 None 时的短路返回值"""
    return


class Relationship:
    """
    模型关系声明描述符（has-many / belongs-to）

    在模型类体中以类属性形式声明，实例上使用；方向按**外键列声明在哪张表**
    自动判定，惰性解析（首次访问时查注册表），无需预注册顺序：

    >>> class User(Model):
    ...     id: int = Field(primary_key=True, autoincrement=True)
    ...     name: str = Field(max_length=64)
    ...     messages = relationship("Message", foreign_key="user_id")   # has-many

    >>> class Message(Model):
    ...     id: int = Field(primary_key=True, autoincrement=True)
    ...     user_id: int = Field(foreign_key="users.id")
    ...     content: str = Field()
    ...     author = relationship("User", foreign_key="user_id")        # belongs-to

    {!--< tips >!--}
    1. 外键列声明在**对方表** → has-many：返回 :class:`QuerySet`，全部链式能力
       可用（``await user.messages.order_by("-id").limit(10).all()`` / ``.first()``
       / ``.count()`` / ``.delete()``），且 ``await user.messages.create(...)``
       自动回填本表主键到对方外键列
    2. 外键列声明在**本表** → belongs-to：``author = await msg.author`` 直接
       await 得到对方实例（无匹配返回 None；外键值为 None 时跳过查询返回 None）
    3. ``related`` 传类名字符串（按类名注册表惰性解析，两侧模型定义顺序无关）
       或直接传模型类
    4. 关系查询与对方模型走同一存储后端（不支持跨后端关联）
    {!--< /tips >!--}
    """

    def __init__(self, related: str | type[Model], foreign_key: str) -> None:
        """
        声明模型关系

        :param related: 对方模型（类名或类）
        :param foreign_key: 外键列名（本表或对方表，判定方向）
        """
        self._related_name = related.__name__ if isinstance(related, type) else related
        self._foreign_key = foreign_key
        self._resolved: type[Model] | None = related if isinstance(related, type) else None
        self.name: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    def _related_model(self, owner: type) -> type[Model]:
        """解析对方模型（类名字符串按注册表惰性查找）"""
        if self._resolved is not None:
            return self._resolved
        model = Model._model_registry.get(self._related_name)
        if model is None:
            raise ValueError(
                f"unknown related model {self._related_name!r} for "
                f"{owner.__name__}.{self.name} (import the model module first)"
            )
        self._resolved = model
        return model

    def __get__(self, instance: Model | None, owner: type | None = None) -> Any:
        if instance is None:
            return self  # 类访问返回描述符自身（供内省）

        host = type(instance)
        related = self._related_model(host)
        fk = self._foreign_key

        # 跨后端关系告警：两侧模型绑定不同存储后端时记录 warning
        # （外键值可能不匹配，查询结果为空或不一致）
        try:
            _host_storage = host._get_storage()
            _related_storage = related._get_storage()
            _host_dialect = getattr(getattr(_host_storage, "dialect", None), "name", "")
            _related_dialect = getattr(getattr(_related_storage, "dialect", None), "name", "")
            if _host_dialect and _related_dialect and _host_dialect != _related_dialect:
                from ..logger import logger as _logger

                _logger.warning(
                    f"relationship {host.__name__}.{self.name!r} spans storage "
                    f"backends ({_host_dialect} vs {_related_dialect}); related "
                    f"queries may return empty or inconsistent results"
                )
        except Exception:
            pass

        if fk in host._fields:
            # belongs-to：外键在本表 → 对方主键 = 本表外键值（单列外键仅锚单列主键）
            related_pks = related._pk_fields()
            if len(related_pks) > 1:
                raise ValueError(
                    f"relationship {host.__name__}.{self.name}: belongs-to does not "
                    f"support composite primary key on {related.__name__}"
                )
            if not related_pks:
                raise ValueError(f"{related.__name__} has no primary key for relationship {host.__name__}.{self.name}")
            related_pk = related_pks[0]
            own_value = instance.__dict__.get(fk)
            if own_value is None:
                # 外键为 None：短路返回 None，不发起查询
                return _RelatedOne(
                    QuerySet(related, ColumnExpr(related_pk.name)._cond("=", None)),
                    short_circuit=True,
                )
            return _RelatedOne(QuerySet(related, ColumnExpr(related_pk.name)._cond("=", own_value)))

        if fk not in related._fields:
            raise ValueError(
                f"foreign key column {fk!r} is declared on neither {host.__name__} "
                f"nor {related.__name__} (relationship {host.__name__}.{self.name})"
            )
        # has-many：外键在对方表 → 对方外键 = 本表主键值（单列外键仅锚单列主键）
        own_pks = host._pk_fields()
        if len(own_pks) > 1:
            raise ValueError(
                f"relationship {host.__name__}.{self.name}: has-many does not "
                f"support composite primary key on {host.__name__}"
            )
        if not own_pks:
            raise ValueError(f"{host.__name__} needs a primary key for relationship {self.name!r}")
        own_pk = own_pks[0]
        return _RelatedMany(related, ColumnExpr(fk)._cond("=", instance.__dict__.get(own_pk.name)), instance, fk)


def relationship(related: str | type[Model], foreign_key: str) -> Relationship:
    """
    声明模型关系（:class:`Relationship` 的工厂函数，与 ``Field(...)`` 同风格）

    :param related: 对方模型（类名字符串或类）
    :param foreign_key: 外键列名（声明在对方表为 has-many，本表为 belongs-to）
    :return: 关系描述符

    :example:
    >>> class User(Model):
    ...     messages = relationship("Message", foreign_key="user_id")
    >>> msgs = await user.messages.all()
    """
    return Relationship(related, foreign_key)


class Model:
    """
    模型基类（Active Record）

    继承并声明 :class:`Field` 类属性即可获得自动建表与 CRUD 能力：

    >>> class User(Model):
    ...     id: int = Field(primary_key=True, autoincrement=True)
    ...     name: str = Field(max_length=64)
    >>> await User.create_table()
    >>> user = await User.create(name="Alice")
    >>> user.name = "Bob"
    >>> await user.save()
    """

    __tablename__: ClassVar[str] = ""
    # 存储后端覆写（None → 全局 ErisPulse.Core.storage 单例；ORM 需 SQL 后端——
    # 方言与参数化查询漏斗均在 SQLStorageBase 上）
    __storage__: ClassVar[SQLStorageBase | None] = None

    _fields: ClassVar[dict[str, Field]] = {}
    # 关系解析注册表：{模型类名: 模型类}（__init_subclass__ 自动登记，
    # 供 Relationship 按类名字符串惰性解析，声明顺序无关）
    _model_registry: ClassVar[dict[str, type[Model]]] = {}
    # 联合唯一分组（__unique_together__ 归一化结果；create_table 建唯一索引）
    _unique_groups: ClassVar[tuple[tuple[str, ...], ...]] = ()

    @dataclass_transform(field_specifiers=(Field,))
    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        collected: dict[str, Field] = {}
        for klass in reversed(cls.__mro__):
            collected.update(
                {n: a for n, a in vars(klass).items() if isinstance(a, Field)}
            )
        cls._fields = collected
        pk_names = [n for n, f in collected.items() if f.primary_key]
        if any(collected[n].autoincrement for n in pk_names) and len(pk_names) > 1:
            raise ValueError(
                f"{cls.__name__}: autoincrement implies a single-column primary key; "
                f"got composite primary key fields {pk_names}"
            )
        cls._unique_groups = cls._normalize_unique_together(
            getattr(cls, "__unique_together__", None)
        )
        # 表名只取子类自身声明的 __tablename__；未声明时按本类名 snake_case 派生
        table = cls.__dict__.get("__tablename__") or _SNAKE_RE.sub("_", cls.__name__).lower()
        if not _IDENTIFIER_RE.fullmatch(table):
            raise ValueError(f"invalid table name: {table!r}")
        cls.__tablename__ = table
        # 注册表按类名索引（供 relationship 字符串解析）：跨模块同名类后者
        # 覆盖前者，重名告警提示 relationship 解析可能歧义
        existing = Model._model_registry.get(cls.__name__)
        if existing is not None and existing is not cls:
            from ..logger import logger as _logger

            _logger.warning(
                f"model registry name collision: '{cls.__name__}' declared by both "
                f"{existing.__module__}.{existing.__qualname__} and "
                f"{cls.__module__}.{cls.__qualname__}; relationship('{cls.__name__}') "
                f"now resolves to the latter"
            )
        Model._model_registry[cls.__name__] = cls

    @classmethod
    def _normalize_unique_together(cls, declared: Any) -> tuple[tuple[str, ...], ...]:
        """{!--< internal-use >!--}
        __unique_together__ 归一化为分组元组：字符串序列收单组，序列的序列
        按多组展开；字段名未声明时定义期报错
        """
        if declared is None:
            return ()
        if isinstance(declared, (str, bytes)) or not hasattr(declared, "__iter__"):
            raise ValueError(f"{cls.__name__}.__unique_together__ must be a sequence of field names or a sequence of such sequences")
        items = list(declared)
        groups = (
            [tuple(items)]
            if items and all(isinstance(i, str) for i in items)
            else [tuple(g) for g in items]
        )
        for group in groups:
            if not group or not all(isinstance(n, str) for n in group):
                raise ValueError(
                    f"{cls.__name__}.__unique_together__ groups must be non-empty sequences of field names"
                )
            unknown = [n for n in group if n not in cls._fields]
            if unknown:
                raise ValueError(
                    f"{cls.__name__}.__unique_together__ references unknown fields: {', '.join(unknown)}"
                )
        return tuple(groups)

    @classmethod
    def _pk_field(cls) -> Field | None:
        """首个主键字段（单主键模型；复合主键语义请用 :meth:`_pk_fields`）"""
        return next((f for f in cls._fields.values() if f.primary_key), None)

    @classmethod
    def _pk_fields(cls) -> list[Field]:
        """全部主键字段（按声明顺序；复合主键返回多列）"""
        return [f for f in cls._fields.values() if f.primary_key]

    # ---- 元信息 ----

    @classmethod
    def table_name(cls) -> str:
        """表名（snake_case 自动派生或 ``__tablename__`` 覆写；基类空串仅为占位，
        子类在 ``__init_subclass__`` 固化为具体表名）"""
        return cls.__tablename__

    @classmethod
    def columns(cls) -> dict[str, Field]:
        """字段声明表（{字段名: Field}）"""
        return cls._fields

    @classmethod
    def _get_storage(cls) -> SQLStorageBase:
        """解析存储后端（覆写优先，否则全局单例）"""
        if cls.__storage__ is not None:
            return cls.__storage__
        from ..storage import storage as global_storage

        return global_storage

    # ---- 实例化 ----

    def __init__(self, **kwargs: Any) -> None:
        """
        以字段关键字初始化实例（未提供的字段取 ``effective_default()``）

        :param kwargs: [Any] 字段名到初始值的映射
        :raises TypeError: 含未在模型中声明的字段名时
        """
        for name, field_obj in self._fields.items():
            if name in kwargs:
                setattr(self, name, kwargs.pop(name))
            else:
                setattr(self, name, field_obj.effective_default())
        if kwargs:
            unknown = ", ".join(sorted(kwargs))
            raise TypeError(f"unknown fields for {type(self).__name__}: {unknown}")

    @classmethod
    def _row_to_instance(cls, row: dict) -> Self:
        """行 dict → 实例（JSON 列反序列化；bool 类别跨后端归一化为 bool）"""
        for name, value in row.items():
            field_obj = cls._fields.get(name)
            if field_obj is None:
                continue
            if field_obj.is_json and isinstance(value, str):
                try:
                    row[name] = json.loads(value)
                except (ValueError, TypeError) as e:
                    from ..logger import logger as _logger

                    _logger.debug(
                        f"JSON column {cls.__name__}.{name} value is not valid "
                        f"JSON, keeping raw string: {e}"
                    )
            elif field_obj.category == "bool" and value is not None:
                # sqlite 无原生 BOOLEAN（存 0/1，读回 int）——统一转 bool，
                # 保证 `instance.active is True` 等跨后端一致的判等语义
                row[name] = bool(value)
        for name, field_obj in cls._fields.items():
            row.setdefault(name, field_obj.effective_default())
        instance = cls.__new__(cls)
        instance.__dict__.update(row)
        return instance

    def to_dict(self) -> dict:
        """导出行数据（JSON 列已反序列化）"""
        result = {}
        for name, field_obj in self._fields.items():
            value = self.__dict__.get(name)
            if field_obj.is_json and isinstance(value, str):
                try:
                    value = json.loads(value)
                except (ValueError, TypeError):
                    pass
            result[name] = value
        return result

    def __repr__(self) -> str:
        pairs = ", ".join(f"{n}={self.__dict__.get(n)!r}" for n in self._fields)
        return f"{type(self).__name__}({pairs})"

    # ---- 校验 ----

    def _validate(self) -> None:
        """写入前逐字段约束校验（共享校验器引擎），失败抛 ValueError"""
        errors: list[str] = []
        for name, field_obj in self._fields.items():
            raw = self.__dict__.get(name)
            value = raw
            if field_obj.is_json and isinstance(raw, str):
                try:
                    value = json.loads(raw)
                except (ValueError, TypeError):
                    value = raw
            errors.extend(
                validate_field_constraints(
                    name,
                    value,
                    required=field_obj.required,
                    choices=field_obj.choices,
                    min_value=field_obj.ge,
                    max_value=field_obj.le,
                    max_length=field_obj.max_length,
                )
            )
        if errors:
            raise ValueError(" ".join(errors))

    # ---- DDL ----

    @classmethod
    async def create_table(cls) -> bool:
        """
        自动建表 + 自动迁移（幂等）

        表不存在时 ``CREATE TABLE IF NOT EXISTS``；已存在时对比现有列与
        模型字段，为**新增字段**自动执行 ``ALTER TABLE ADD COLUMN``（阶段二
        自动迁移）：非主键、剔除 NOT NULL 约束（存量行回填 NULL），主键与
        类型变更不在自动迁移范围（需手工处理）。迁移列同步创建其声明的索引。

        :return: 是否成功
        """
        storage = cls._get_storage()
        cols = {name: f.column_definition() for name, f in cls._fields.items()}
        constraints = cls._table_constraints(storage.dialect)
        if not await storage.aHasTable(cls.table_name()):
            if not await storage.aCreateTable(cls.table_name(), cols, constraints or None):
                return False
        else:
            await cls._migrate_new_columns(storage)
        dialect = storage.dialect
        for name, field_obj in cls._fields.items():
            if field_obj.index:
                idx = cls._index_name(cls.table_name(), name)
                exists_sql, exists_params = dialect.has_index_sql(cls.table_name(), idx)
                row, _ = await storage._execute_query("one", exists_sql, exists_params)
                if row is None:
                    await storage._execute_query(
                        "dml", dialect.create_index_sql(cls.table_name(), idx, name), []
                    )
        await cls._create_unique_indexes(storage, dialect)
        return True

    @classmethod
    def _table_constraints(cls, dialect) -> list[str]:
        """{!--< internal-use >!--} 表级 DDL 约束片段（复合主键收敛为 ``PRIMARY KEY (a, b)``）"""
        pks = cls._pk_fields()
        if len(pks) <= 1:
            return []
        quoted = ", ".join(_quote_ident(f.name, dialect) for f in pks)
        return [f"PRIMARY KEY ({quoted})"]

    @classmethod
    async def _create_unique_indexes(cls, storage, dialect) -> None:
        """{!--< internal-use >!--}
        联合唯一分组建唯一索引（``CREATE UNIQUE INDEX``；存在性预检幂等，
        已存在的表无需重建即可补索引）
        """
        for group in cls._unique_groups:
            idx = cls._index_name(cls.table_name(), "_".join(group), prefix="uq")
            exists_sql, exists_params = dialect.has_index_sql(cls.table_name(), idx)
            row, _ = await storage._execute_query("one", exists_sql, exists_params)
            if row is not None:
                continue
            quoted_cols = ", ".join(_quote_ident(c, dialect) for c in group)
            await storage._execute_query(
                "dml",
                f"CREATE UNIQUE INDEX {dialect.quote(idx)} "
                f"ON {dialect.quote(cls.table_name())} ({quoted_cols})",
                [],
            )

    @classmethod
    def _index_name(cls, table: str, column: str, prefix: str = "idx") -> str:
        """{!--< internal-use >!--}
        索引名派生：``<prefix>_<表>_<列>``。超过 63 字符（PostgreSQL 标识符上限，
        超长会被静默截断导致存在性预检永不命中、每次建表重复 CREATE INDEX
        失败）时截断并追加稳定哈希后缀，保证跨运行确定性
        """
        name = f"{prefix}_{table}_{column}"
        if len(name) <= 63:
            return name
        suffix = hashlib.md5(name.encode("utf-8")).hexdigest()[:8]
        return f"{name[:54]}_{suffix}"

    @classmethod
    async def _migrate_new_columns(cls, storage) -> list[str]:
        """
        {!--< internal-use >!--}
        自动迁移：为表中新增的模型字段执行 ``ALTER TABLE ADD COLUMN``

        迁移列剔除 NOT NULL 约束（存量行回填 NULL），跳过主键（主键变更
        需重建表，不属于自动迁移范围）。

        :param storage: 存储实例
        :return: 本次新增的列名列表
        """
        existing = set(await storage.aGetTableColumns(cls.table_name()))
        if not existing:
            return []  # 列列举失败（存储未就绪等）时跳过迁移
        operations = []
        added: list[str] = []
        for name, field_obj in cls._fields.items():
            if name in existing or getattr(field_obj, "primary_key", False):
                continue
            # 迁移列强制可空（nullable_override=True），DDL 由 column_definition 生成
            ddl = field_obj.column_definition(nullable_override=True)
            operations.append(("add_column", (name, ddl)))
            added.append(name)
        if operations:
            await storage._run_alter(cls.table_name(), operations)
        return added

    @classmethod
    async def drop_table(cls) -> bool:
        """删表（危险操作，仅测试与显式维护场景使用）"""
        return await cls._get_storage().aDropTable(cls.table_name())

    @classmethod
    async def has_table(cls) -> bool:
        """表是否存在"""
        return await cls._get_storage().aHasTable(cls.table_name())

    # ---- CRUD：类操作 ----

    @classmethod
    def where(cls, *conditions: Condition | bool) -> QuerySet[Self]:
        """
        条件查询入口（``User.where(User.age > 18)`` → :class:`QuerySet`）

        多条件以 AND 连接；OR 用 ``(cond1) | (cond2)`` 组合。

        条件同时接受 ``bool`` 注解形态：字段按值类型注解（``age: int =
        Field(...)``）声明时，类访问比较（``User.age > 18``）在类型检查器视角
        为 ``bool``，运行时实际产物是 :class:`Condition`；运行时收到真
        ``bool``（携带不了列信息、无法编译为 SQL）时抛出 :exc:`TypeError`。
        IN 条件请用 :meth:`where_in`。
        """
        return QuerySet(cls, _combine(conditions))

    @classmethod
    def where_in(cls, field: str, values: list[Any] | tuple[Any, ...]) -> QuerySet[Self]:
        """
        IN 条件查询（``User.where_in("id", [1, 2, 3])`` → :class:`QuerySet`）

        值注解声明风格下 :meth:`Field.in_`（挂在运行时列表达式对象上）静态
        不可达（``int`` / ``str`` 上无此方法），本入口为类型检查友好的等价物；
        空集合编译为恒假片段（``1=0``）。

        :param field: 字段名（未声明时抛 :exc:`ValueError`）
        :param values: 取值集合
        """
        if field not in cls._fields:
            raise ValueError(f"unknown fields for {cls.__name__}.where_in: {field}")
        return QuerySet(cls, ColumnExpr(field)._cond("IN", list(values)))

    @classmethod
    def all(cls) -> QuerySet[Self]:
        """无条件查询集（等价 ``cls.where()``）"""
        return QuerySet(cls)

    @classmethod
    async def get(cls, **eq_kwargs: Any) -> Self | None:
        """
        等值查询首条（``User.get(id=1)``）；无结果返回 None

        :raises ValueError: 条件字段未在模型中声明时
        """
        unknown = [k for k in eq_kwargs if k not in cls._fields]
        if unknown:
            raise ValueError(f"unknown fields for {cls.__name__}.get: {', '.join(sorted(unknown))}")
        condition: Condition | None = None
        for name, value in eq_kwargs.items():
            cond = ColumnExpr(name)._cond("=", value)
            condition = cond if condition is None else condition & cond
        return await QuerySet(cls, condition).first()

    @classmethod
    async def create(cls, **kwargs: Any) -> Self:
        """
        插入一行并返回实例（自增主键自动回填）

        处于 ``storage.atransaction()`` 环境事务内时，INSERT 复用事务连接，
        随事务统一提交/回滚，不独立提交。

        :raises ValueError: 约束校验失败（必填缺失 / 枚举外 / 越界 / 超长）
        """
        instance = cls(**kwargs)
        instance._validate()
        await cls._insert_and_backfill(instance)
        return instance

    @classmethod
    async def _insert_and_backfill(cls, instance: Model) -> None:
        """
        {!--< internal-use >!--}
        INSERT 一行并按需回填自增主键到实例（:meth:`create` 与 :meth:`save` 共用）

        列参数构建（自增主键交由数据库、可空/有默认字段 None 跳过、JSON 序列化）
        与连接路由在此收敛：处于环境事务内复用事务连接，否则开事务专用连接
        自管提交（自增回填要求 INSERT 与 last-id 查询同连接）。

        :param instance: 已完成约束校验的待插入实例
        """
        storage = cls._get_storage()
        dialect = storage.dialect

        cols, params = [], []
        for name, field_obj in cls._fields.items():
            value = instance.__dict__.get(name)
            # 自动时间列：插入打点（auto_now 隐含 auto_now_add）
            if field_obj.auto_now_add:
                value = time.time()
                setattr(instance, name, value)
            # 自增主键由数据库生成
            if field_obj.autoincrement and value is None:
                continue
            if value is None:
                # 值为 None 且存在非 None 运行默认值：应用默认值并随 INSERT 写入；
                # 仅可空 / 无默认时省列交数据库 NULL 默认
                fallback = field_obj.effective_default()
                if fallback is not None:
                    setattr(instance, name, fallback)
                    value = fallback
                elif field_obj.nullable or field_obj.default is not _UNSET:
                    continue
            cols.append(name)
            params.append(field_obj.to_db_value(value))

        if not cols:
            # 全默认行（所有可写列均缺省）：空列 INSERT 各后端语法不一
            # （sqlite/pg 的 DEFAULT VALUES、mysql 的 () VALUES ()），统一显式写 NULL
            for name, field_obj in cls._fields.items():
                if field_obj.autoincrement:
                    continue
                cols.append(name)
                params.append(None)

        quoted = [_quote_ident(c, dialect) for c in cols]
        marks = ", ".join("?" for _ in cols)
        sql = f"INSERT INTO {_quote_ident(cls.table_name(), dialect)} ({', '.join(quoted)}) VALUES ({marks})"

        pk = cls._pk_field()
        needs_backfill = (
            pk is not None
            and pk.autoincrement
            and instance.__dict__.get(pk.name) is None
        )

        if not needs_backfill or storage.dialect is None:
            await storage._execute_query("dml", sql, params)
            return

        # 自增回填：INSERT 与 last-id 查询须同连接 → 事务连接承载
        assert pk is not None  # needs_backfill 隐含主键存在
        txn = _current_txn.get()
        if txn is not None and txn.conn is not None:
            # 环境事务内：直接复用事务连接，提交/回滚归外层事务
            await storage._execute_query("dml", sql, params, conn=txn.conn)
            row, _ = await storage._execute_query(
                "one", storage.dialect.last_insert_id_sql(), [], conn=txn.conn
            )
            if row:
                setattr(instance, pk.name, row[0])
            return

        conn = await storage._acquire_txn_conn()
        tx_handle = None
        try:
            # 接收句柄并回传给提交/回滚：asyncpg 等句柄式方言的提交
            # 依赖 handle（漏传 = 提交被跳过，连接释放即回滚）
            tx_handle = await storage._begin_txn(conn)
            await storage._execute_query("dml", sql, params, conn=conn)
            row, _ = await storage._execute_query(
                "one", storage.dialect.last_insert_id_sql(), [], conn=conn
            )
            await storage._commit_txn(conn, tx_handle)
        except Exception:
            await storage._rollback_txn(conn, tx_handle)
            raise
        finally:
            await storage._release_txn_conn(conn)
        if row:
            setattr(instance, pk.name, row[0])

    @classmethod
    async def count(cls, *conditions: Condition | bool) -> int:
        """行数统计（``await User.count(User.age > 18)``；bool 注解形态见 :meth:`where`）"""
        return await QuerySet(cls, _combine(conditions)).count()

    @classmethod
    async def delete_all(cls, *conditions: Condition | bool) -> int:
        """批量删除（``await User.delete_all(User.age > 18)``；无条件则全表删除）"""
        return await QuerySet(cls, _combine(conditions)).delete()

    @classmethod
    async def update_all(cls, *conditions: Condition | bool, **values: Any) -> int:
        """批量更新（``await User.update_all(User.age > 18, name="adult")``）"""
        return await QuerySet(cls, _combine(conditions)).update(**values)

    @classmethod
    async def get_or_create(
        cls, defaults: dict[str, Any] | None = None, **kwargs: Any
    ) -> tuple[Self, bool]:
        """
        查得即返回（ ``(实例, False)`` ）；无则以 ``kwargs + defaults`` 创建（ ``(实例, True)`` ）

        :param defaults: 仅创建路径补齐的非过滤字段
        :param kwargs: 等值过滤条件（同时作为创建值）
        :return: (实例, 是否新建)
        :raises ValueError: 条件字段未在模型中声明时

        并发竞争下两个协程可能同时走到创建分支——唯一约束（主键 / unique /
        ``__unique_together__``）会让后到者收到 :class:`StorageOperationError`；
        需要幂等语义时捕获后重查一次。
        """
        instance = await cls.get(**kwargs)
        if instance is not None:
            return instance, False
        return await cls.create(**{**kwargs, **(defaults or {})}), True

    @classmethod
    async def update_or_create(
        cls, defaults: dict[str, Any] | None = None, **kwargs: Any
    ) -> tuple[Self, bool]:
        """
        查得则更新 ``defaults`` 字段并保存；无则创建

        :param defaults: 查得路径的更新字段 / 创建路径的补齐字段（过滤条件字段除外）
        :param kwargs: 等值过滤条件（同时作为创建值）
        :return: (实例, 是否新建)
        :raises ValueError: 条件字段未在模型中声明时
        """
        instance = await cls.get(**kwargs)
        if instance is None:
            return await cls.create(**{**kwargs, **(defaults or {})}), True
        updates = {
            k: v for k, v in (defaults or {}).items() if k in cls._fields and k not in kwargs
        }
        for name, value in updates.items():
            setattr(instance, name, value)
        if updates:
            await instance.save()
        return instance, False

    # ---- CRUD：实例操作 ----

    async def save(self, update_fields: list[str] | None = None) -> int:
        """
        按主键更新本行（先约束校验）；主键缺失时退化为插入（自增主键同样回填到本实例）

        默认**整行覆盖**语义——更新除主键外的全部列、无脏检查；并发场景下会
        覆盖其他写入方对同一行的修改（丢失更新），且每次写全列。``update_fields``
        指定部分列更新白名单；乐观锁需自行以版本列条件实现。

        :param update_fields: 仅更新白名单列（主键列被忽略；空列表为无操作
            返回 0；模型需走插入路径时报错）
        :return: 受影响行数
        :raises ValueError: ``update_fields`` 含未声明字段 / 模型需插入 /
            复合主键字段值不全（复合主键无法退化为插入）
        """
        pk_fields = self._pk_fields()
        missing_pk = [f.name for f in pk_fields if self.__dict__.get(f.name) is None]
        if len(pk_fields) > 1 and missing_pk:
            raise ValueError(
                f"{type(self).__name__} composite primary key fields must all be "
                f"set to update: missing {', '.join(missing_pk)}"
            )
        self._validate()
        insert_path = not pk_fields or (len(pk_fields) == 1 and missing_pk)
        if update_fields is not None:
            unknown = [n for n in update_fields if n not in self._fields]
            if unknown:
                raise ValueError(
                    f"unknown fields for {type(self).__name__}.save update_fields: "
                    f"{', '.join(sorted(unknown))}"
                )
            if insert_path:
                raise ValueError(
                    f"{type(self).__name__} has no primary key value; "
                    f"update_fields requires an existing row"
                )
        if insert_path:
            await type(self)._insert_and_backfill(self)
            return 1
        pk_names = {f.name for f in pk_fields}
        targets = (
            [n for n in dict.fromkeys(update_fields) if n not in pk_names]
            if update_fields is not None
            else [n for n in self._fields if n not in pk_names]
        )
        if not targets:
            return 0
        storage = self._get_storage()
        dialect = storage.dialect
        sets, params = [], []
        for name in targets:
            field_obj = self._fields[name]
            value = self.__dict__.get(name)
            # 自动时间列：实例更新打点（QuerySet.update 批量路径不触发）
            if field_obj.auto_now:
                value = time.time()
                setattr(self, name, value)
            sets.append(f"{_quote_ident(name, dialect)} = ?")
            params.append(field_obj.to_db_value(value))
        where_sql = " AND ".join(f"{_quote_ident(f.name, dialect)} = ?" for f in pk_fields)
        sql = (
            f"UPDATE {_quote_ident(type(self).table_name(), dialect)} "
            f"SET {', '.join(sets)} WHERE {where_sql}"
        )
        params.extend(self.__dict__.get(f.name) for f in pk_fields)
        return int(await storage._execute_query("dml", sql, params))

    async def delete(self) -> int:
        """
        按主键删除本行（复合主键按全部主键列定位）

        :raises ValueError: 模型无主键或任一主键字段值为空时
        :return: 受影响行数
        """
        pk_fields = self._pk_fields()
        pk_values = [(f, self.__dict__.get(f.name)) for f in pk_fields]
        if not pk_fields or any(v is None for _, v in pk_values):
            raise ValueError(f"{type(self).__name__} has no primary key value to delete")
        storage = self._get_storage()
        dialect = storage.dialect
        where_sql = " AND ".join(f"{_quote_ident(f.name, dialect)} = ?" for f, _ in pk_values)
        sql = (
            f"DELETE FROM {_quote_ident(type(self).table_name(), dialect)} "
            f"WHERE {where_sql}"
        )
        return int(await storage._execute_query("dml", sql, [v for _, v in pk_values]))


# 条件入口的 bool 拒绝文案（真 bool 不携带列信息，无法编译为 SQL 条件）
_BOOL_CONDITION_ERROR = (
    "query condition must be an inline column comparison "
    "(e.g. User.where(User.age > 18)), not a plain bool: "
    "bool values carry no column info and cannot compile to SQL"
)


def _condition_arg(cond: Condition | bool) -> Condition:
    """条件入参校验收窄（bool 为静态虚拟类型，运行时拒绝）"""
    if isinstance(cond, bool):
        raise TypeError(_BOOL_CONDITION_ERROR)
    return cond


def _combine(conditions: tuple[Condition | bool, ...]) -> Condition | None:
    """多条件 AND 组合（类级 CRUD 快捷入口用）"""
    condition: Condition | None = None
    for cond in conditions:
        validated = _condition_arg(cond)
        condition = validated if condition is None else condition & validated
    return condition


__all__ = ["BaseModel", "ColumnExpr", "Condition", "Field", "Model", "QuerySet", "Relationship", "relationship"]

# 向后兼容/命名对齐别名：Bases 层 Base* 惯例
BaseModel = Model
