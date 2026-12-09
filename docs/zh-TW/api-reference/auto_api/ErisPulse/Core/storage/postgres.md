# `ErisPulse.Core.storage.postgres` 模块

---

## 模块概述


ErisPulse PostgreSQL 存储后端（asyncpg 异步原生实现）

通过 ``ErisPulse.storage.backend = "postgres"``（或 "postgresql"）启用，
连接参数来自 ``ErisPulse.storage.postgres`` 配置节。需安装可选依赖：
``pip install ErisPulse[postgres]``

> **提示**
> 1. 连接池按事件循环惰性创建（同步桥接循环与用户异步循环各自独立）
> 2. 事务使用 ``conn.transaction()`` 句柄管理（asyncpg 推荐方式）

---

## 类列表


### `class PostgresDialect(SQLDialect)`

PostgreSQL 方言实现


#### 方法列表


##### `translate_sql(sql: str) -> str`

**内部方法** ``?`` → ``$1..$n``（asyncpg 序号参数风格）

---


##### `upsert_kv_sql(table: str, key_col: str, value_col: str) -> str`

**内部方法** ON CONFLICT DO UPDATE 形式的 UPSERT

---


##### `table_columns_sql(table_name: str) -> tuple[str, list[str]]`

**内部方法** information_schema 列举表现有列名

---


##### `has_table_sql(table_name: str) -> tuple[str, list[str]]`

**内部方法** information_schema 查询当前 schema

---


##### `has_index_sql(table: str, index: str) -> tuple[str, list[str]]`

**内部方法** pg_indexes 查询当前 schema

---


##### `autoincrement_column(base_type: str) -> str`

**内部方法** ``SERIAL/BIGSERIAL PRIMARY KEY``

---


##### `last_insert_id_sql() -> str`

**内部方法** 连接级 lastval()

---


##### `is_missing_table_error(exc: BaseException) -> bool`

**内部方法** asyncpg UndefinedTableError（按类名判定，避免强依赖驱动）

---


### `class PostgresConfig(BaseConfig)`

PostgreSQL 连接参数（声明式）

配置节 ``[ErisPulse.storage.postgres]``；字段即表单，Dashboard / CLI
按本类渲染，框架按本类合并默认值。


### `class PostgresStorage(_SingletonMixin, SQLStorageBase)`

PostgresStorage 类提供相关功能。


#### 嵌套类


##### `class I18nClass(BaseI18n)`

PostgreSQL 后端配置项描述（``core.storage.cfg.postgres.*``，属性名即字段名）


#### 方法列表


##### `_connection_params(cfg: PostgresConfig) -> dict[str, Any]`（staticmethod）

**内部方法** 由配置实例取建连参数（数值字段转 int）

---


##### `_check_config_changed() -> str | None`

**内部方法** postgres 连接配置变更检查

---


##### `_init_db() -> None`

**内部方法** 初始化数据库（创建默认 config 键值表）

---


##### `async _create_loop_resource() -> Any`

**内部方法** 当前事件循环的连接池

---


##### `async _destroy_loop_resource(resource: Any) -> None`

**内部方法** 优雅关闭连接池

---


##### `async _acquire_resource_conn(resource: Any) -> Any`

**内部方法** 从池中获取连接

---


##### `async _release_resource_conn(resource: Any, conn: Any) -> None`

**内部方法** 归还连接到池

---


##### `async _open_txn_conn() -> Any`

**内部方法** 事务使用池内专用连接（获取与释放在同一事件循环上）

---


##### `async _close_txn_conn(conn: Any) -> None`

**内部方法** 归还事务专用连接到其所属池（不重解析当前池）

---


##### `async _begin_txn(conn: Any) -> Any`

**内部方法** 开启事务，返回 transaction 句柄

---


##### `async _commit_txn(conn: Any, handle: Any = None) -> None`

**内部方法** COMMIT

---


##### `async _rollback_txn(conn: Any, handle: Any = None) -> None`

**内部方法** ROLLBACK

---


##### `_sanitize_params(params: Any) -> Any`（staticmethod）

**内部方法**
剥离字符串参数中的 NUL 字节（0x00）

PostgreSQL 的 text/varchar 不接受 0x00，收到即整条语句报
``invalid byte sequence for encoding "UTF8": 0x00``；而同一条消息
写入 sqlite / mysql 正常。协议侧透传的原始内容（如个别平台的二进制
残片）可能带 NUL，在进入驱动前统一剥除，避免整行业务数据写失败。

- **params**: 参数列表，或 ``dml_multi`` 的参数行列表

**返回值**: 清理后的参数（无 NUL 时原对象返回，避免多余分配）

---


##### `async _exec_query_on(kind: str, sql: str, params: Any, conn: Any) -> Any`

**内部方法**
PostgreSQL 执行漏斗

- **kind**: "select" / "one" / "count" / "dml" / "dml_multi"

**返回值**: select/one 返回 (行, 列名列表或None)；其余返回受影响行数

---

