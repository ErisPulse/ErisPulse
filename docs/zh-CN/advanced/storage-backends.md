# 存储后端

> [!TIP]
> **什么时候需要读这篇**：切换 sqlite / mysql / postgres 或自定义存储后端时。不需要则跳过，不影响其它功能的使用。


ErisPulse 内置 SQLite 异步原生存储后端；MySQL / PostgreSQL 由独立官方后端包提供（2.13 起），安装后经 entry-points 自动发现。各后端**API 完全一致、切换零代码改动**：

| 后端 | 驱动 | 安装 | 特点 |
|------|------|------|------|
| SQLite（默认） | aiosqlite | 开箱即用（内置） | 零配置、单文件、WAL 并发 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（兼容入口 `pip install ErisPulse[mysql]`） | 适合已有 MySQL 基础设施、多实例共享 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（兼容入口 `pip install ErisPulse[postgres]`） | 事务能力强、JSONB 生态、高并发 |

{!--< tips >!--}
1. 异步是原生主接口（`aget/aset/atransaction/aExecute`），同步 API 为兼容层
2. 框架自身的配置持久化、会话收件箱、对话检查点等全部走同一存储后端——切换后端即整体迁移
3. MySQL 后端包依赖已包含 `cryptography`——MySQL 8 默认的 `caching_sha2_password` 认证必需，缺失时连接池初始化会失败
{!--< /tips >!--}

> [!IMPORTANT]
> `backend = "mysql"` / `"postgres"` 需要安装对应独立包。未安装时框架**明确报错并附安装指引，不会静默回落 sqlite**；配置取值与内置时期完全一致，已用 mysql / postgres 的用户升级后补装包即可，配置无需改动。旧导入路径 `ErisPulse.Core.storage.mysql` / `ErisPulse.Core.storage.postgres` 保留为兼容垫片（re-export 独立包符号，未安装时抛带安装指引的 ImportError）。

## 后端选择

在 `config/config.toml` 中配置：

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（默认）/ "mysql" / "postgres" / 已安装的外部存储后端
use_global_db = false     # 仅 SQLite：使用包内全局数据库 data/config.db
```

也支持环境变量覆盖（Docker / 12-factor）：

```bash
ERISPULSE_STORAGE_BACKEND=postgres
ERISPULSE_STORAGE_POSTGRES_HOST=db.example.com
ERISPULSE_STORAGE_POSTGRES_PASSWORD=secret
```

环境变量命名规则：配置路径大写、点号换下划线
（`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`）。

## 连接参数

各后端的配置项由后端的 `ConfigClass` 声明，配置里没写的项取声明默认值；完整带注释的各后端段见项目内的 `config/config.full.example`（只生成已安装后端的段）。MySQL / PostgreSQL 段需安装对应独立包后出现。

### SQLite（`ErisPulse.storage.sqlite`）

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # 日志模式：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # 同步级别：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # 写锁等待上限（毫秒，PRAGMA busy_timeout）
```

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `journal_mode` | `WAL` | 日志模式（不区分大小写）。`WAL` 支持并发读写；`DELETE` / `TRUNCATE` / `PERSIST` 为回滚日志，读写互斥；`MEMORY` / `OFF` 在进程崩溃时可能损坏数据库 |
| `synchronous_mode` | `NORMAL` | 同步级别（不区分大小写）。`NORMAL` 兼顾速度与安全；`FULL` / `EXTRA` 每次提交落盘，更安全但更慢；`OFF` 最快，断电可能损坏数据库 |
| `busy_timeout` | `5000` | 写锁等待上限（毫秒），调大可延长写锁排队耐心 |

三项均为建连接时应用的 PRAGMA：改动对之后新建的连接生效，已打开的连接保持旧值，配置热更新时输出重启提醒日志。

### MySQL（`ErisPulse.storage.mysql`）

```toml
[ErisPulse.storage.mysql]
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10
```

### PostgreSQL（`ErisPulse.storage.postgres`）

```toml
[ErisPulse.storage.postgres]
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

> [!NOTE]
> 连接参数变更后需重启框架生效（配置热更新时会输出重启提醒日志）。
> 连接池按事件循环惰性创建，创建瞬时失败（网络抖动 / 数据库重启窗口）自动指数退避重试。

## 连接失败行为

框架启动与运行**不依赖数据库可达**——MySQL / PostgreSQL 连接失败不会导致框架崩溃或无法启动：

1. 建池瞬时失败自动指数退避重试（默认 3 次）
2. 重试耗尽 → 记录 WARNING（含原因与冷却时长），框架照常启动 / 继续运行，仅存储操作暂不可用
3. 冷却期（默认 30 秒）内后续存储操作**快速失败**（不阻塞、不拖慢其余功能）
4. 冷却结束自动重连试探——数据库恢复后存储随之恢复，无需重启

日志示例：`mysql 连接池创建最终失败（已重试 3 次），30 秒后自动重连；期间存储操作将快速失败，框架其余功能不受影响`

## 进程退出

未调用 `sdk.uninit()` 就结束的进程（独立脚本、中断后的收尾）在解释器退出阶段自动关闭存储：先完成依赖存储的退出刷盘（收件箱缓冲），再停止全部数据库连接，最后停止后台桥接循环。SQLite 的连接线程不会随进程退出自动结束，框架因此在解释器回收线程之前完成这三步；`atexit` 回调晚于线程回收，不要在其中访问存储。

## 失败语义（2.12 起）

| 场景 | 行为 |
|------|------|
| 操作执行失败（写锁超时 / SQL 错误 / 约束冲突） | **抛 `StorageOperationError`**（写路径：aset / adelete / aclear / set_multi 及同步桥同路径）——不再静默 `False`，重要写入失败必须可见 |
| 连接级不可达（冷却期快速失败） | 返回 `False` / `None`（连接级不可达时快速失败，伴随 `storage.unreachable` / `storage.recovered` 事件） |
| 事务开启超时（>30s） | 抛 `StorageOperationError`（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`） |

重要写入请用 try/except 包裹并做补偿；事务块内只放纯 DB 操作。

## 异步原生 API

```python
# KV 操作
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()

# 表操作
await sdk.storage.aCreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
})
rows = await sdk.storage.Table("users").Select("name").ToDict().aExecute()

# 异步事务
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.Table("users").Insert({"name": "Alice"}).aExecute()
```

## 同步方法（慎用）

每个 a 前缀异步方法都有对应的同步形式（`aget`→`get`、`aset`→`set`、`atransaction`→`transaction`、`aExecute`→`Execute`），内部经后台事件循环桥接执行——**它们会阻塞调用方线程**：

- **在异步 handler 中调用会阻塞整个事件循环**直到存储操作完成：高频调用下表现为 handler 超时、事件处理停摆、web 卡顿，并可能连锁触发 `database is locked`（写等待超时）。框架对每个调用点输出限频告警（附 `文件:行号 (函数名)`），收到告警即应把对应调用迁移为 a 前缀异步方法
- 开发期可开启 `ErisPulse.framework.strict.sync_in_async = true`：同步调用不再放行，直接抛 `StrictModeError`（附调用点与迁移指引），当场暴露而不是上线后靠卡顿反推
- 运行期止损：异步上下文下的桥接等待默认上限 10s（`ErisPulse.framework.sync_in_async_bridge_wait`），超时后调用方按 fail-soft 语义拿到 `None` 返回；排队中的写操作**不丢弃**（仍在后台完成，事后失败以 WARNING 告警），同步事务的提交 / 连接归还同样会完成，事务开启超时则抛 `StorageOperationError`——但这是兜底，不是许可

**请确定你在做什么，否则不要使用同步形式。** 纯同步线程（无事件循环）中调用不受限，是合法场景（如同步入口脚本、桥接等待事务提交）。

`asyncio.to_thread` / 线程池执行同步驱动同理，且在特定场景下有奇效：**后端支持真并发连接时**（PostgreSQL / MySQL——每线程独立连接、服务端 MVCC 并发），把同步驱动挪出事件循环是合理手段。但 SQLite 下**不要**这么做——线程连接会与框架的 aiosqlite 连接互相争抢同一把写锁，竞态面反而扩大，并可能造成写入失败乃至数据丢失。

**MySQL / PostgreSQL 后端无需手动 to_thread**：框架对真并发后端（`_SUPPORTS_THREAD_BRIDGE` 能力）自动把异步上下文内的同步调用路由到有界线程池（每 worker 独立事件循环，互不排队），主循环阻塞时长即操作本身耗时；等待上限与 fail-soft 语义同上。SQLite 后端维持单桥接循环串行（写锁模型要求）。自定义后端按写锁模型声明该能力（单写引擎保持默认 False）。

完整方法对照见 [SQL 查询构建器](sql-builder.md)。

## 方言行为差异

方言差异全部收敛在框架内部，调用代码无需感知：

| 差异点 | SQLite | MySQL | PostgreSQL |
|------|------|------|------|
| 占位符 | `?` | `%s`（自动翻译） | `$1..$n`（自动翻译） |
| KV UPSERT | `INSERT OR REPLACE` | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT DO UPDATE` |
| KV 值列类型 | `TEXT` | `LONGTEXT` | `TEXT` |
| 自增主键 | 原生支持 | `AUTO_INCREMENT`（自动翻译） | `SERIAL`（自动翻译） |

建表列类型统一使用 SQLite 风格定义（如 `"INTEGER PRIMARY KEY AUTOINCREMENT"`、
`"TEXT NOT NULL"`、`"DOUBLE DEFAULT 0.0"`），由方言自动翻译为目标后端等价写法。

## SQLite "database is locked" 排查

框架 SQLite 后端默认启用：**WAL 日志模式**（读写不互斥）+ **busy_timeout**（写锁竞争自动等待，默认 5000ms，配置项见下）+ autocommit 连接 + 多事件循环各持共享连接 + **事务 `BEGIN IMMEDIATE`**（2.12 起——事务开始即取写锁，消除 deferred 事务「先读后写」升级时的 `SQLITE_BUSY_SNAPSHOT`，该 busy 不重试、`busy_timeout` 无法缓解，是高频读写混合下间歇性 locked 的框架内根因）。

2.12+ 纯框架使用（存储 / ORM / 混合双路径交错写）不应再出现 locked；仍遇到时按以下顺序排查：

| 场景 | 判定 | 处置 |
|------|------|------|
| 事务内慢操作 | `atransaction` 块内有慢活（外部 HTTP、大计算），持锁超过 busy_timeout——框架对持锁超过 1s（`STORAGE_TXN_SLOW_WARN_SECS`）的事务输出告警并附开启位置，可据此直接定位 | 事务块内只做库操作，慢操作移出 |
| 同步 API 阻塞事件循环 | 事件 handler 大量超时 + 按调用点的「存储同步 API 在异步上下文调用」告警 | 告警指出的调用点迁移为 a 前缀异步方法（`set` → `aset` 等） |
| 混用第二套 ORM | 同一进程内 sqlmodel / SQLAlchemy / 裸 sqlite3 自开连接写同一个库文件 | **同一库文件只用一套 ORM**（内置本就是异步原生），不要混用过渡 |
| 多进程同文件 | 多实例 / Dashboard / 数据库工具打开同一 sqlite | 各实例独立 `config/` 目录；管理工具用只读模式打开；高频写场景切 mysql / postgres（配置一改零代码迁移） |
| 旧版本框架 | `<2.12` 的 deferred 事务升级问题 | 升级框架 |

锁互斥矩阵（WAL 模式）：**读与读、读与写不互斥**；互斥只发生在**写与写**之间——事务专用连接（`BEGIN IMMEDIATE` 持锁至提交）与各事件循环的共享连接写操作竞争同一把写锁，长事务是写等待超时的首要嫌疑。

> `busy_timeout` 经 `ErisPulse.storage.sqlite.busy_timeout` 配置（毫秒，默认 5000）；调大可延长写锁排队耐心，改动需重启生效（PRAGMA 应用于连接建立时）。日志模式与同步级别分别经同节的 `journal_mode` / `synchronous_mode` 配置，见[连接参数](#连接参数)。

## 后端注册（可插拔）

后端通过注册表发现，不限于内置三种：

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # ['sqlite'] + 已安装后端包注册名（装齐官方包时 ['mysql', 'postgres', 'sqlite']）
```

| Item / 项 | Description / 说明 |
|---|---|
| 注册 / Register | 外部包在模块导入时调用 `register_storage_backend(name, cls)`；`ErisPulse.storage.backend` 填注册名即启用 |
| 发现 / Discovery | 外部包在 `pyproject.toml` 声明 entry-points 组 `erispulse.driver.storage`（驱动层命名规范：第二字段 driver、第三字段类目；旧组 `erispulse.storage.backends` 兼容扫描），框架创建存储实例前扫描并加载 |
| 驱动声明 / Driver | 方言以 `driver_module` 声明驱动导入名（空 = 零依赖内置驱动）。**驱动依赖由后端包自身的 `pyproject.toml` 声明、随包安装**——框架不在运行时安装任何依赖，缺失时直接报错并附安装指引 |
| 能力声明 / Capability | 后端以类属性声明能力，框架据此路由：`_SUPPORTS_THREAD_BRIDGE`（真并发后端，sync-in-async 走有界线程池）、`_SUPPORTS_CONN_ROUTING`（同步事务连接路由） |
| 配置声明 / ConfigClass | 后端以类属性 `ConfigClass`（`BaseConfig` 子类）声明配置项，配置节为 `ErisPulse.storage.<注册名>`：框架据此补默认值、在 `config.full.example` 生成后端段，面板与 CLI 经 `get_backend_schema(name)` / `get_backend_config_class(name)` 取声明渲染表单；未声明的后端没有配置项 |
| 翻译声明 / I18nClass | 后端以类属性 `I18nClass`（`BaseI18n` 子类）声明翻译键，注册时自动登记——未显式指定 `key` 的键取 `core.storage.cfg.<注册名>.<属性名>` 路径，i18n 域为 `storage.<注册名>`；`ConfigClass` 字段描述引用的键在此声明（与模块的 I18nClass 声明方式一致） |
| 未注册的后端 | 报错并列出当前可用后端 |

内置 sqlite 同样走这套注册表（导入时自注册）；mysql / postgres 由独立官方包（`ErisPulse-Storage-MySQL` / `ErisPulse-Storage-Postgres`）经 entry-points 同款注册，外部后端与内置后端地位相同。注册名须与方言名（`dialect.name`）一致：后端按方言名读取自己的配置节。

## 自定义 SQL 后端

纯 SQL 后端可继承共享基类，只需提供连接管理与方言执行漏斗：

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey
from ErisPulse.Core.Bases.sql_base import SQLDialect, SQLStorageBase

@dataclass
class MyStorageConfig(BaseConfig):
    """ErisPulse.storage.mydb 配置节：字段即配置项，配置里没写的项取字段默认值"""
    host: str = field(
        default="127.0.0.1",
        metadata={"description": {"i18n": "core.storage.cfg.mydb.host", "default": "主机地址"}},
    )
    port: int = 5432

class MyDialect(SQLDialect):
    name = "mydb"
    # 覆写：占位符翻译 / 标识符引用 / UPSERT / 类型映射 ...

class MyStorage(SQLStorageBase):
    dialect = MyDialect()
    ConfigClass = MyStorageConfig    # 注册名须与方言名一致，配置节按方言名读取

    class I18nClass(BaseI18n):       # 声明即注册：属性名 → core.storage.cfg.mydb.<属性名>
        host = I18nKey(default="主机地址", zh_CN="主机地址", zh_TW="主機位址", en="Host", ja="ホスト", ru="Хост")

    # __init__ 内读取配置：cfg = self._load_backend_config()  →  MyStorageConfig 实例

    async def _create_loop_resource(self): ...   # 连接池
    async def _destroy_loop_resource(self, r): ...
    async def _acquire_resource_conn(self, r): ...
    async def _release_resource_conn(self, r, c): ...
    async def _open_txn_conn(self): ...
    async def _close_txn_conn(self, c): ...
    async def _exec_query_on(self, kind, sql, params, conn): ...  # 执行漏斗
```

非 SQL 后端（如 Redis）继承 `BaseStorage` 实现 KV 异步接口后，
可直接使用 `KVQueryBuilder` 获得链式表查询能力（内存过滤，适合中小数据量）。

## 相关文档

- [SQL 查询构建器](sql-builder.md) - 链式查询语法与异步 API 对照
- [核心模块 API](../api-reference/core-modules.md) - Storage 模块完整 API
- [存储基类 API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - SQLStorageBase / SQLDialect 抽象接口
