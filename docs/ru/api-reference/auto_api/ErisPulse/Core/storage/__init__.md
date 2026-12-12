# `ErisPulse.Core.storage.__init__` 模块

---

## 模块概述


ErisPulse 存储管理模块

提供键值存储、通用 SQL 链式查询和事务支持，用于管理框架运行时数据。
内置 sqlite 异步原生后端（aiosqlite，项目目录 config/config.db，默认）；
mysql / postgres 由独立官方后端包提供（ErisPulse-Storage-MySQL /
ErisPulse-Storage-Postgres，兼容入口 ``pip install ErisPulse[mysql]`` /
``ErisPulse[postgres]``），配置取值不变：
``ErisPulse.storage.backend`` 选后端，连接参数见 ``ErisPulse.storage.<后端名>``。

各后端 API 完全一致，切换后端无需修改调用代码。

后端可插拔：外部包经 entry-points 组 ``erispulse.driver.storage`` 注册
（旧组 ``erispulse.storage.backends`` 兼容扫描）
（模块导入时调用 :func:`register_storage_backend`，声明自己的驱动依赖与
ConfigClass），``ErisPulse.storage.backend`` 填注册名即启用——报错指引、
线程桥接、配置默认值合并与表单渲染等行为整套继承。
mysql / postgres 连接失败时快速失败（冷却后自动重连），不影响框架运行。
后端包未安装时明确报错并附安装指引，不静默回落 sqlite。

> **提示**
> 1. 支持JSON序列化存储复杂数据类型
> 2. 提供事务支持确保数据一致性
> 3. 提供链式调用风格的通用 SQL 查询构建器

---

## 函数列表


### `register_storage_backend(name: str, storage_cls: 'type[SQLStorageBase]') -> None`

注册存储后端（可插拔机制）

外部包在模块导入时调用本函数自注册；``ErisPulse.storage.backend`` 填
注册名即启用，线程桥接（``_SUPPORTS_THREAD_BRIDGE``）、配置默认值合并与
表单渲染（``ConfigClass``）、翻译键注册（``I18nClass``）等行为整套继承，
声明方式与模块 / 适配器一致。驱动依赖由后端包自身的 ``pyproject.toml``
声明、随包安装，方言以 ``driver_module`` 声明驱动导入名（缺失时报错并附
安装指引）。注册名须与 ``storage_cls.dialect.name`` 一致：后端按方言名
读取 ``ErisPulse.storage.<方言名>`` 配置节。

``I18nClass``（``BaseI18n`` 子类）声明的翻译键在注册时自动登记：
未显式指定 ``key`` 的键取 ``core.storage.cfg.<注册名>.<属性名>`` 路径，
i18n 域为 ``storage.<注册名>``。

- **name**: 后端注册名（配置 ``storage.backend`` 用）
- **storage_cls**: 存储类（SQLStorageBase 子类）

**异常**: `TypeError` - ``ConfigClass`` 不是 dataclass，或其字段默认值无法求值时

---


### `get_registered_backends() -> 'list[str]'`

列出已注册的后端名（交互式配置/向导的枚举来源）

**返回值**: 后端名列表（含内置与外部注册）

---


### `get_backend_config_class(name: str) -> 'type | None'`

获取指定后端声明的配置类（``ConfigClass``）

- **name**: 后端注册名（配置 ``storage.backend`` 的取值）

**返回值**: ``ConfigClass``（dataclass）；后端未注册或未声明时返回 ``None``

**示例**:

```python
from ErisPulse.Core.storage import get_backend_config_class
get_backend_config_class("sqlite").__name__
'SQLiteConfig'
```

---


### `get_backend_schema(name: str) -> 'dict | None'`

获取指定后端的配置字段 schema（配置界面渲染来源）

schema 由后端声明的 ``ConfigClass`` 生成（字段名 / 类型 / 控件 / 分组 /
描述），Dashboard 与 CLI 据此渲染表单，无需各自维护字段清单。后端未
注册或未声明 ``ConfigClass`` 时返回 ``None``。

- **name**: 后端注册名（配置 ``storage.backend`` 的取值）

**返回值**: 配置 schema，或 ``None``

**示例**:

```python
from ErisPulse.Core.storage import get_backend_schema
get_backend_schema("sqlite")["fields"]["busy_timeout"]["widget"]
'number'
```

---


### `backend_config_defaults() -> 'dict[str, dict]'`

各已注册后端的配置字段默认值（框架配置默认值合并的来源）

只读取注册表，不触发 entry-points 装载：调用方需要外部后端时先调用
:func:`get_registered_backends`。

**返回值**: ``{后端名: {字段名: 默认值}}``（新字典，调用方可修改）；

    未声明 ``ConfigClass`` 的后端不出现

---


### `_load_entrypoint_backends() -> None`

**内部方法** 经统一驱动发现扫描驱动组与旧组并加载外部后端包（幂等）

---


### `create_storage() -> SQLStorageBase`

根据配置创建存储后端实例

读取 ``ErisPulse.storage.backend`` 配置项，从注册表实例化对应后端；
创建前扫描 entry-points 装载外部后端包。驱动缺失时报错并附安装指引。

**返回值**: 存储后端实例

**异常**: `ValueError` - 配置了未注册的后端名称时（附可用后端列表）

**示例**:

```python
storage = create_storage()
```

---


### `__getattr__(name: str) -> Any`

**内部方法** mysql / postgres 旧符号的惰性 re-export（独立包未安装时抛带安装指引的 ImportError）

---

