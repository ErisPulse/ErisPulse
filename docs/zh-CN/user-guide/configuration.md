# 配置文件说明

> [!NOTE]
> **L1 核心必读**——首页"阅读路径"中的五篇核心文档之一，模块开发必备。

> 这篇讲框架自身的配置文件 `config/config.toml`：每个配置节管什么、哪些支持热更新、如何用环境变量覆盖。第三方模块的配置项请参考模块自己的文档。

ErisPulse 使用 TOML 格式的配置文件 `config/config.toml` 来管理项目配置。

## 配置文件位置

配置文件位于项目根目录的 `config/` 文件夹中：

```
project/
├── config/
│   └── config.toml
├── main.py
```

### 多实例提示与锁文件

框架启动时会在项目根的运行状态目录 **`.erispulse/`** 下创建 `config.lock` 锁文件并持有到进程退出（用于检测多实例共享配置目录；2.10 及以前位于 `config/` 目录的 `.erispulse_config.lock` 会在升级后首次启动时自动清除）。如果日志出现「检测到配置文件可能正被另一个 ErisPulse 实例同时使用」的告警，说明有**两个以上的 ErisPulse 进程在写同一份配置**（典型场景：多个容器挂载了同一个宿主机 `config/` 目录）——并发写入会互相覆盖，请为每个实例使用独立的配置目录。

### 敏感配置不入库

配置文件含令牌（token / API key）等敏感信息：框架初始化与 `epsdk init` 会自动在 `config/` 目录生成 `.gitignore`（内容仅一行 `*`——**目录内全部文件不入版本库，忽略文件自身也在排除范围内**）；已存在的 `.gitignore` 不会被覆盖。`.erispulse/` 运行状态目录（实例锁、CLI 运行状态文件）同属机器本地状态，项目模板的 `.gitignore` 已默认忽略。

## 配置加载错误处理

框架在加载 `config.toml` 时会区分三种错误状态，并给出**可操作的诊断信息**，而不是静默回退到默认配置：

| 错误状态 | 触发条件 | 框架行为 |
|---------|---------|---------|
| 文件缺失 | `config.toml` 不存在 | 正常首次启动，静默使用空配置（不报警告） |
| TOML 语法错误 | 文件存在但格式非法（如少了引号、括号未闭合） | 输出**出错行号/列号与原因**，并**保留上次有效配置继续运行**（本次文件修改不生效） |
| 权限/其他错误 | 无读权限、IO 错误等 | 输出**明确原因**，并**保留上次有效配置继续运行** |

> **注意"上次有效配置"≠ 默认配置**：文件损坏时框架沿用**本次启动前最后一份解析成功的配置**（运行中热更新改坏文件则沿用旧值），而不是把所有配置项重置为出厂默认。故障处置时不要假设"配置已被重置"。

例如，当你不慎把配置写成了 `port = 8000`（少了引号的字符串）时，日志会输出类似：

```
[ERROR] [Config] 配置文件 config/config.toml 语法错误（第 3 行 第 1 列）: ...
[WARNING] [Config] 配置文件读取失败。继续使用上次有效配置运行，本次文件修改未生效——请修复后重新加载或重启
```

这样你可以在**默认 INFO 级别**下立刻定位问题，而不会困惑"为什么我改的配置没生效"。

> **运行中改坏配置文件？** 如果你在机器人运行期间手动编辑 `config.toml` 引入了语法错误，框架在下次写入（合并配置）时会输出「配置文件已损坏（语法错误，第 X 行），无法合并写入——请先修复配置文件后重启」，而不是令人困惑的「写入失败」。待写入的配置项会被保留，不会丢失。

## 注释保留与最小化落盘

config.toml 中的**注释与键顺序在框架写入后完整保留**：无论是代码 `setConfig()`、
CLI 配置向导保存还是适配器/模块首次生成配置模板，框架都只改动涉及的键，
你写的注释、整理的顺序不会被抹掉或重排（基于 tomlclass 无损 TOML 引擎，
未触碰的内容逐字节保真，文件原有的 CRLF/LF 行尾风格也不会被改变）。

框架对落盘内容保持克制：

- **框架默认配置不自动落盘**：`gc`、`scope`、`transcript` 等内置默认值仅驻内存，
  config.toml 只包含你显式设置的键，保持最小化。完整可配置项参考项目内的
  `config/config.full.example`，按需复制到 config.toml 修改即可（未配置项一律走内置默认值，行为不变）
- **`config.full.example` 自动维护**：无论是否执行过 `epsdk init`，只要启动框架
  （`epsdk run` / `main.py`），都会在 `config/config.full.example` 缺失时自动生成
  完整配置参考；文件首行为框架自维护标记，生成器内容更新（如新增配置项、新装
  组件）时启动会刷新一次，删除/改动首行即转为手动接管、框架不再覆盖
- **适配器/模块配置模板**：首次初始化时以带注释的模板落盘（字段描述即注释）；
  声明为 `example` 标志的字段不落盘，仅记录在 config.full.example 供参考
- **声明式注释回读**：配置文件里的注释本身就是文档——`ep doctor` 与配置校验
  失败提示会引用该字段在文件中的注释原文（即使你手动改过注释，提示跟随文件
  现状），报错时无需再翻文档查找字段含义

## 环境变量覆盖

框架支持用环境变量**覆盖** `ErisPulse.*` 配置项（适合 Docker / 容器化 / CI 部署，无需修改 `config.toml`）。

命名规则：把点分路径 `ErisPulse.<section>.<key>` 改为全大写、`.` 替换为 `_`，并加上 `ERISPULSE_` 前缀：

| 配置项 | 环境变量 | 示例值 |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

行为说明：
- **优先级最高**：环境变量覆盖「配置文件」与「默认值」，按原值类型自动转换（`bool` / `int` / `float` / 逗号分隔的 `list` / 字符串）
- **不持久化**：覆盖只在运行期生效，不会写回 `config.toml`
- **支持热更新**：运行中修改环境变量后，配合配置监听的重载即可生效

```bash
# Docker 部署示例：不修改 config.toml，直接覆盖端口
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> 注：`ErisPulse.server.port` 这类框架配置走 `get_server_config()` 等 API 读取，均受环境变量覆盖影响。

### 模块配置的环境变量绑定（2.9.0+）

模块自己的声明式配置（`ConfigClass`）支持字段级环境变量绑定——在 `field(metadata=...)` 中声明 `env`：

```python
@dataclass
class MyConfig(BaseConfig):
    api_key: str = field(default="", metadata={
        "description": "API 密钥",
        "env": "MYMODULE_API_KEY",   # 环境变量绑定
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

行为说明：

- **优先级**：环境变量 > `config.toml` > 声明默认值（配置文件热更新后同样保持此优先级）
- **类型转换**：环境变量值按字段注解自动转换——`str` 原样、`int` / `float` / `bool`（`true` / `1` / `yes` / `on`）自动转换、`list` / `dict` 走 JSON 解析；转换失败时忽略该覆盖（回退配置文件 / 默认值）并输出告警
- **声明一处、处处生效**：配置读取、热更新、校验使用同一管道；配置面板 Schema 会标注 `env` 名，`config.toml` 模板注释也会提示可用的环境变量（模板不写入环境变量的实际值，避免泄露）
- **完全兼容**：未声明 `env` 的字段行为不变；直接实例化 ConfigClass（不经框架配置管道）不受环境变量影响

```bash
# Docker 部署示例：不修改 config.toml，直接注入模块密钥
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **配置类 vs 模型字段怎么选？** 配置类管"模块怎么运转"（行为参数、热更新），
> ORM 的 `Field()` 管"用户产生了什么数据"（数据库表、查询）。两者共享同一套
> 约束词表与校验器引擎；对照表见
> [数据模型层 · 两种声明何时用哪个](../developer-guide/orm.md#两种声明何时用哪个)。

## 配置热更新

从 2.7.0 起，框架对配置热更新做了**系统化支持**。外部修改 `config.toml` 后（后台 watcher 每 5 秒检测一次），或代码调用 `setConfig()` 后，各组件自动响应：

| 组件 | 支持热更新的配置 | 行为 |
|------|----------------|------|
| **日志 Logger** | `logger.level` / `log_files` / `log_dir`（含分段参数）/ `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | 自动重新应用（带变更检测） |
| **命令系统 CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | 下一条消息即生效 |
| **适配器并发** | `framework.handler_max_concurrency` | 失效缓存信号量，按新值重建 |
| **主动 GC** | `framework.proactive_gc_*` | 配置变更即时重启 GC 任务，支持运行时调整/禁用/重新启用 |
| **事件去重/跨账户** | `framework.event_dedupe` / `cross_account_policy` | 惰性缓存失效，下一次事件按新值重读 |
| **会话账户绑定** | `framework.session_accounts` | 每事件实时读取，变更即时生效 |
| **内存追踪** | `framework.memory_tracing` | 下一次主动 GC 轮生效（tracemalloc 无法安全热重置帧数） |
| **慢日志 / 存储调优 / 会话串行** | `framework.handler_slow_threshold` / `txn_begin_timeout` / `txn_commit_timeout` / `txn_slow_warn` / `sync_warn_cooldown` / `sync_in_async_bridge_wait` / `cross_receipt_window` / `serial_sessions` / `serial_scope` / `serial_max_hold` | 每次使用时实时读取，变更即时生效 |
| **主人系统 Master** | `master.users` | 每次 `is_master()` 检查实时读取，无需重启 |
| **模块/适配器配置** | 各自的配置项 | 触发 `on_config_update(old, new)` 回调 |

**需重启的配置**（无法安全热切换，变更时会输出告警"需重启进程后生效"）：

| 配置 | 原因 |
|------|------|
| `router.cors.*` / `router.security.*` | 中间件在服务启动时写入 FastAPI，运行时无法安全热切换 |
| `storage.use_global_db` | SQLite 文件句柄已在运行时打开，切换路径不安全 |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | 经 PRAGMA 应用于连接建立时：之后新建的连接按新值，已打开的连接不随配置刷新 |

> **中途编辑保存出错？** 若编辑 `config.toml` 时出现瞬时语法错误，框架会**保留上次有效配置**并输出诊断日志，不会把空配置广播给各组件（避免 `on_config_update` 收到空值误回退默认）。

### 热更新链路内部拆解

「改了配置，各组件怎么知道的？」——背后是一条检测 → 重载 → 广播的链路：

```mermaid
flowchart TD
    A["外部编辑 config.toml"] --> B{"谁先发现？"}
    B -->|"后台 watcher 线程<br/>每 5 秒轮询 mtime"| C["_check_file_change 判定变更"]
    B -->|"代码读取配置时<br/>缓存超 60 秒"| C
    C --> D["_load_config 重新解析 TOML"]
    D --> E{"解析成功？"}
    E -->|"否（语法错误）"| F["保留上次有效配置<br/>不广播，打诊断日志"]
    E -->|"是"| G["lifecycle.emit config.updated<br/>携带 old_config / new_config"]
    G --> H["各组件监听者响应<br/>（logger / scope / 命令 / GC ...）"]
```

**两条检测路径**（取其一即可，均能兜底）：

| 路径 | 机制 | 触发时机 |
|------|------|---------|
| 后台 watcher | daemon 线程 `config-watcher` 每 **5 秒** `wait` 轮询文件 `mtime` | 外部改文件后最多 5 秒内 |
| 惰性检测 | 任何 `getConfig()` 读取时，若缓存超过 **60 秒**则先查文件 | 下次读配置时 |

> **框架不会误伤自己**：`setConfig()` 写盘时会记录「自身写入的 mtime」，watcher 对比时把它排除，只把**外部编辑**视为变更。

**两类配置变更事件：**

| 事件 | 触发者 | 数据 | 典型场景 |
|------|--------|------|---------|
| `config.set` | 代码 / Dashboard 调 `setConfig()` | `{key, old_value, new_value}` | 单键写入（模板生成、状态记录、运行时改配置） |
| `config.updated` | 外部编辑后 watcher/惰性检测捕获 | `{old_config, new_config, config_file}` | 手改 `config.toml` |

> `setConfig()` 默认**延迟 5 秒落盘**（合并多次写入），`immediate=True` 立即写。watcher 检测到外部修改后只更新内存缓存，**不会**把外部改动回写文件。

**自动响应方清单**（两类事件通常会都订阅，响应内容一致）：

| 组件 | 监听 | 响应 |
|------|------|------|
| Logger | `config.set` + `config.updated` | 级别/文件/目录分段/内存上限/格式/屏蔽等级重新应用（带变更检测，无变化不动） |
| Scope | `config.updated` | 作用域绑定缓存重建 |
| 命令系统 | `config.updated` | 前缀/大小写/空格前缀/点名归属（`must_at_bot`、`ignore_other_mentions`）解析参数刷新，下一条消息生效 |
| 适配器并发 | `config.set` + `config.updated` | `handler_max_concurrency` 失效重建信号量 |
| 主动 GC | `config.set` + `config.updated` | `proactive_gc_*` 即时重启 GC 后台任务 |
| 适配器 | 路由到 `on_config_update` | 各适配器 `on_config_update(old, new)` 回调 |
| 模块 | 路由到 `on_config_update` | 各模块 `on_config_update(old, new)` 回调 |
| 存储 | `config.updated` | `use_global_db` 变更**仅告警**（需重启） |
| 路由 | `config.updated` | `cors.*` / `security.*` 变更**仅告警**（需重启） |


## 配置读取与删除 API

### getAllConfig：全量配置快照

替代直接读取私有 `_cache`（外部读私有属性不受版本兼容保护）：

```python
config = sdk.config.getAllConfig()     # 深拷贝快照，原地修改不影响框架状态
config["ErisPulse"]["server"]["port"]
```

视图口径与 `getConfig` 一致：未落盘的 `setConfig` / `delete` 均已反映，
与延迟刷盘后的文件内容严格一致。

### delConfig：删除配置键

`setConfig(key, None)` 只是置空、键仍保留在文件中；`delConfig` 会把键从文件中**移除**：

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # 延迟写入
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # 立即落盘
```

- 支持点分路径；键不存在时返回 `False`
- 落盘走注释保留路径，文件其余内容与顺序不受影响
- 复用 `config.set` 事件广播（`new_value=None`）：适配器 / 模块的
  `on_config_update` 等现有监听方零改动即可感知删除

## 完整配置示例

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users 支持两种写法（二选一）：
#   全局主人（所有平台生效）：users = ["123456", "789012"]
#   按平台指定主人：users = { yunhu = ["123456"], telegram = ["789012"] }
users = {}

[ErisPulse.logger]
level = "INFO"
format = "rich"
log_files = []
log_dir = "logs"
log_rotation = "size"
log_max_size_mb = 10
log_backup_count = 5
log_rotation_when = "midnight"
memory_limit = 1000
exclude_levels = []

[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []

[ErisPulse.storage]
backend = "sqlite"
use_global_db = false

[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true

[ErisPulse.event.message]
ignore_self = true

[ErisPulse.i18n]
language = "auto"
```

## 服务器配置

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = "/path/to/cert.pem"
ssl_keyfile = "/path/to/key.pem"
# 容器 / 无文件挂载场景可内联 PEM 内容（优先级高于 certfile/keyfile 路径）
# ssl_cert = """-----BEGIN CERTIFICATE-----
# ...
# -----END CERTIFICATE-----"""
# ssl_key = """-----BEGIN PRIVATE KEY-----
# ...
# -----END PRIVATE KEY-----"""
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| host | string | 0.0.0.0 | 监听地址，0.0.0.0 表示所有接口 |
| port | integer | 8000 | 监听端口号 |
| auto_start | boolean | true | 是否在 `sdk.init()` 时自动启动路由服务器。设为 `false` 可跳过路由服务器启动（纯事件/无 WebUI 场景） |
| ssl_certfile | string | 空 | SSL 证书文件路径 |
| ssl_keyfile | string | 空 | SSL 私钥文件路径 |
| ssl_cert | string | 空 | **内联 PEM 证书内容**（非路径）。与 `ssl_key` 成对使用时优先于 `ssl_certfile`/`ssl_keyfile`；框架临时落盘构建 SSL 上下文后立即删除临时文件 |
| ssl_key | string | 空 | **内联 PEM 私钥内容**（非路径），语义同上 |

> **端口占用不是致命错误**：启动时若检测到 `port` 已被占用，框架会跳过路由服务器启动并告警，**适配器与模块照常运行**（仅 HTTP/WS/SSE 路由与 WebUI 不可用）。排查"机器人能跑但 WebUI 打不开"时先确认端口。

## 主人系统配置

主人系统用于识别「框架主人」账号（如 Bot 管理员）。`master.users` 支持三种写法：

```toml
[ErisPulse.master]
# 写法一：全局主人（所有平台生效，含之后新增的平台）
users = ["123456", "789012"]

# 写法二：仅按平台指定主人（dict）
# users = { yunhu = ["123456"], telegram = ["789012"] }

# 写法三：全局 + 平台专属共存——dict 中的 global 键为全局主人桶
# users = { global = ["123456"], yunhu = ["789012"] }
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| users | array / object | 空 | 主人账号列表。`list` 形式为全局主人（所有平台生效）；`dict` 形式按平台指定（键为平台名，`global` 键为全局主人桶），值为该平台的主人账号列表 |

> **关于新平台**：`list` 形式与 `dict` 中的 `global` 桶都是"定义一次、全平台生效"，
> 之后接入新平台无需再改配置；平台专属条目则只对同名（含前缀/通配宽容匹配）平台生效。
> `master.add(None, uid)` 持久化时写入 `global` 桶，已有平台条目不受影响。

代码中通过 `master.is_master(event)` 或 `master.is_master(platform, user_id)` 检查，每次调用实时读取配置（支持热更新，无需重启）：

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("主人你好")
```

### 判定链与运行时增删

主人判定链为 **配置主人 → 运行时记录 → provider 链**：

```python
from ErisPulse.Core import master

master.is_master(event)                      # 从事件判定
master.is_master("yunhu", "123")             # 显式判定
master.add("yunhu", "123")                   # 运行时添加（默认持久化；persist=False 仅内存）
master.remove("yunhu", "123")                # 移除（默认持久化）
master.list()                                # 汇总：{"global": [...], "<platform>": [...]}
```

### 自定义身份源（provider）

除配置外，还可注册自定义身份源：`fn(platform, user_id) -> bool`，
内置身份源（配置 + 运行时记录）未命中时依次尝试，任一 provider 放行即认定为主人。
适合对接适配器管理员接口、数据库角色等外部身份体系。

注册入口 `master.provider` 支持装饰器 / 函数式两种写法，
注销统一走被注册函数上的 `fn.unregister()`：

```python
from ErisPulse.Core import master

# 写法一：装饰器（常驻身份源，推荐）
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # 自定义判定逻辑

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # 不再需要时注销

# 写法二：函数式（模块加载期注册 / 卸载期注销）
fn = master.provider(admin_provider)
fn.unregister()
```

> provider 异常会被捕获并跳过，不阻断身份判定链。
> 绑定实例方法无法挂载 `unregister`，需要注册/注销配对的场景请用**模块级函数**。

### 用户优先：主人生效范围由用户最终决定

命令的 `master=True` 只是**开发者默认**：用户可在
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false`
覆写收紧或放开（见[统一事件覆写配置](#统一事件覆写配置eventoverrides)，用户显式配置即生效）。

## 日志配置

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # 显式日志文件列表（与 log_dir 互斥，优先级更高）
log_dir = "logs"                  # 日志目录（设置后自动分段轮转）
log_rotation = "size"         # 分段方式: "size" / "date" / "none"
log_max_size_mb = 10          # size 模式单文件上限（MB）
log_backup_count = 5          # 保留的历史日志文件数
log_rotation_when = "midnight"  # date 模式轮转周期: S/M/H/D/midnight
memory_limit = 1000             # 单模块内存日志条数上限（0 = 关闭内存日志副本）
total_memory_limit = 5000       # 全部模块内存日志总条数上限（0 = 不限）
exclude_levels = ["EVENT"]
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| level | string | INFO | 日志级别：TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL（TRACE 为最低级别，输出框架内部详细调试信息） |
| format | string | rich | 日志输出格式：`rich`（彩色，默认）、`plain`（纯文本无颜色，适合日志采集/管道重定向）、`json`（JSON 结构化，适合 ELK 等） |
| log_files | array | 空 | 日志输出文件列表（显式路径，不分段） |
| log_dir | string | "logs" | 日志输出目录（自动创建）。设置后写入目录内 `erispulse.log` 并按 `log_rotation` 自动分段；与 `log_files` 互斥，`log_files` 优先 |
| log_rotation | string | size | 分段方式：`size`（按大小）/ `date`（按时间）/ `none`（不分段） |
| log_max_size_mb | float | 10 | size 模式单文件大小上限（MB），超过后轮转为 `.1`/`.2` 备份 |
| log_backup_count | integer | 5 | 保留的历史日志文件数，超出的最旧备份自动删除 |
| log_rotation_when | string | midnight | date 模式轮转周期：`S`/`M`/`H`/`D`/`midnight`（默认每天零点） |
| memory_limit | integer | 1000 | 单模块内存中保存的日志条数；`0` 表示关闭内存日志副本（不再写入内存，已有记录保留） |
| total_memory_limit | integer | 5000 | 全部模块内存日志总条数上限；`0` 表示不限。超限时按轮转策略淘汰最旧记录（优先削减条数最多的模块队列），与单模块 `memory_limit` 独立生效 |
| exclude_levels | array | 空 | 屏蔽指定日志等级。被屏蔽等级的日志**完全丢弃**（不写内存、不推送给 Dashboard 等订阅器、不打印、不写文件）。支持热更新 |

也可在代码中动态切换：

```python
from ErisPulse.Core import logger

# 按大小分段：单文件 10MB，保留 5 份
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# 按时间分段：每天零点轮转，保留 7 份
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` 及分段相关配置需要 ErisPulse **2.8.0+**。

> **隐私保护**：消息收发内容以 **EVENT 等级**（数值 21）记录。设置 `exclude_levels = ["EVENT"]` 即可让后台（如 Dashboard 日志面板）无法看到各群/私聊的消息内容，同时不影响其它等级日志。

除配置文件（支持热更新）外，也可在运行时以代码切换同等能力——做
`/privacy on|off` 类管理命令时不必写配置：

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # 运行时屏蔽某等级（同 exclude_levels 配置语义）
logger.allow_level("EVENT")          # 恢复该等级
logger.list_excluded_levels()        # 查看当前被屏蔽的等级
logger.set_format("json")            # 输出切 JSON 行协议（与 format 配置键同效）
```

> [!NOTE]
> `exclude_levels` 本特性需要 ErisPulse **2.8.0+**。

## 框架配置

```toml
[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enable_lazy_loading | boolean | true | 是否启用模块懒加载 |
| uninit_timeout | integer | 30 | 优雅关闭的总超时时间（秒），超过后强制终止。0 表示不设超时 |
| strict_mode | integer | 0 | 严格模式级别，见下方「严格模式」说明 |
| handler_max_concurrency | integer | 64 | 事件处理器最大并发 Task 数，设大提高吞吐但增加内存占用 |
| handler_queue_max_pending | integer | 4096 | 事件洪峰入队背压：单平台待处理 handler Task 数上限，超限时新事件的处理器 Task 直接丢弃并记 WARNING（丢弃计数可在 troubleshoot 排查中查看）；`0` 表示不限 |
| serial_sessions | boolean | false | 会话级串行队列开关：开启后同一会话键的消息事件按到达顺序执行（前一事件处理器全部结束或全部停在交互等待上，下一事件才开始）；交互等待自动让出执行权，不会死锁；热更新生效（下一事件读取） |
| serial_scope | string | "user" | 串行队列会话键口径：`user` = `platform:bot:send_type:target:user`（同用户会话内保序）；`session` = `platform:bot:send_type:target`（同群 / 同频道全部用户共用一个队列）；`send_type` 为标准发送目标类型（私聊 `user`、群 `group` 等），非法值按 `user` 处理；热更新生效 |
| serial_max_hold | number | 300 | 串行回合连续占用会话执行权的上限（秒）：处理器既未结束也未停在交互等待上超过该时长时强制放行同会话后续事件并告警（此后该事件不再保序）；`0` 表示不限；非数值 / 非有限值回落默认值并告警；热更新生效 |
| offline_bot_expiry | integer | 3600 | 离线 Bot 记录自动过期时间（秒），0 表示不过期 |
| plugins_dir | string / list | "plugins" | 本地插件文件夹（相对项目根目录）；新增/删除/修改插件文件会被热重载 watcher 自动发现 |
| watch_ignore_dirs | list | 内置清单 | 热重载文件监控忽略的目录名（`.venv`/`.git`/`__pycache__` 等）；非空列表**整体替换**内置清单，`[]` 表示不忽略任何目录 |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` 是否把插件目录交给插件热重载 watcher 精确处理（单模块重载），并从全量监控中排除 |
| event_dedupe | boolean | true | 事件幂等去重：相同事件 id 的重复投递（连接层重推 / 网关重发）只分发一次 |
| cross_account_policy | string | "off" | 跨账户重复受理策略：同一物理消息经多个账户先后到达时的处理——`off` 不关联（事件照常逐一分发，默认）；`mark` 副本注入顶层 `multi_receipt` 字段（指向首个受理事件）后照常分发，模块读取该字段自行裁决；`drop` 副本在分发入口直接丢弃（框架层去重，模块无感）。mention 目标命中接收账户自身（`user_id` / `account_id`）的副本不参与关联（at 点名优待）；策略支持热更新，变更即时生效 |
| session_accounts | table | {} | 会话账户绑定：`{"平台名": {"会话ID": "账户bot_id"}}`，把会话精确绑定到唯一归属账户——绑定会话仅归属账户分发，其他账户副本丢弃（独立于 `cross_account_policy` 生效，配置即开启；at 点名优待保留）。会话 ID 推荐 `"group:123"` 前缀格式（隔离同数值的私聊会话），裸键 `"123"` 兼容写法匹配全部会话类型；实时读配置，热更新生效 |
| memory_tracing | boolean | false | 内存追踪（tracemalloc）：开启后 `/metrics` 与内存快照可输出 traced 内存与 top 分配点，增长门限不再误用 RSS；约 2 倍分配路径 CPU 开销——排障时开启，常态关闭；热更新，下一次主动 GC 轮生效 |
| handler_slow_threshold | number | 10 | 慢日志阈值（秒）：单个事件处理器 / 生命周期钩子执行超过该时长记 WARNING（`wait_reply` 等待时间不计入），不中断执行；热更新生效 |
| cross_receipt_window | number | 3 | 跨账户重复受理判定窗口（秒）：同平台 + 同会话 + 同发送者 + 同内容在窗口内再次到达（无论经哪个 `self_id`）视为同一物理消息的重复受理，供 `cross_account_policy` 关联 / 丢弃；热更新生效 |
| txn_begin_timeout | number | 30 | 存储事务开启兜底超时（秒）：超过该时长仍拿不到事务连接或写锁则释放已获取的连接并抛 `StorageOperationError`（内层为 SQLite `busy_timeout`）；热更新生效 |
| txn_commit_timeout | number | 30 | 存储事务提交 / 回滚兜底超时（秒）：连接半死（TCP 未断无读超时）时 commit 挂起的上限，超时转 `StorageOperationError` 并释放连接；热更新生效 |
| txn_slow_warn | number | 3 | 长事务持锁告警阈值（秒）：事务持锁超过该时长输出告警并附开启位置，仅观测不阻断；热更新生效 |
| sync_warn_cooldown | number | 60 | 「存储同步 API 在异步上下文调用」告警的汇总窗口（秒）：按调用点累计次数，每个窗口输出一条汇总（总次数与 Top 调用点）；`framework.strict.sync_in_async = true` 时不汇总，直接抛 `StrictModeError`；热更新生效 |
| sync_in_async_bridge_wait | number | 10 | 异步上下文调用同步存储 API 时的桥接等待上限（秒）：超过即取消桥接任务并返回 `None` / `False`（纯同步线程不受限）；`0` 表示不设限；热更新生效 |

会话账户绑定示例（推荐前缀键格式）：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### 已安装发行版热重载配置（auto_reload）

监控已加载模块 / 适配器的来源发行版文件，pip 升级或修改包文件后自动重载对应组件。初始化完成后也可随时调用 `await sdk.enable_hot_reload()`（显式传参覆盖配置；已在运行返回 `False`，先 `await sdk.disable_hot_reload()` 再启用可更换参数）。

```toml
[ErisPulse.framework.auto_reload]
enabled = false
interval = 2.0
allow = []
deny = []
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enabled | boolean | false | 初始化时自动启用热重载监控：`true` 时 `init` 按 `interval` / `allow` / `deny` 启用 |
| interval | number | 2.0 | 轮询间隔（秒），对本地插件面与发行版面同时生效：mtime / size 快扫，仅在命中时计算 sha256 确认 |
| allow | list | [] | 监控白名单：组件名或发行版名，支持 glob；为空表示除 `deny` 外的全部已加载组件 |
| deny | list | [] | 监控黑名单：优先于 `allow`，命中名单的组件 / 发行版不监控 |

- 仅监控经 entry-points 安装的组件（带发行版信息）；运行时注册的组件不在监控面，本地插件目录的变化由 `plugins_dir` 文件监控负责
- 重载失败不回滚签名快照——文件再次变化时自然重试，失败以 WARNING 留痕
- 轮询为本地文件扫描，不产生网络请求；本节在初始化时读取，修改后需重启生效

### 主动 GC 配置

SDK 初始化完成后启动主动 GC 后台任务，周期性执行 Python GC 与内部资源回收（离线 Bot 清理等）。全部参数均支持热更新，变更时即时重启任务。

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | 回收间隔（秒），支持小数。0 表示禁用主动 GC |
| proactive_gc_generation | integer | 0 | 常规轮次回收分代（0/1/2，钳制到 0..2）。注意 `gc.collect(2)` 等价于全量回收，默认 0 保持轻量；深度回收由 `proactive_gc_full_every` 周期性触发 |
| proactive_gc_full_every | integer | 20 | 每 N 轮做一次全量回收，0 表示禁用周期性全量。全量回收受 `proactive_gc_memory_growth_mb` 门限约束 |
| proactive_gc_memory_growth_mb | integer | 32 | 全量回收的内存增长门限（MB）：对比上次全量后的内存基线（优先 tracemalloc，其次 RSS），仅当增长达到此值才执行全量回收。0 表示不设门限 |
| proactive_gc_idle_only | boolean | false | 开启后，事件洪峰（存在未完成的 pending handler）时本轮跳过 Python GC，避免停顿与消息处理竞争；内部资源回收不受影响 |
| proactive_gc_gen0_min | integer | 500 | 常规轮次触发回收的 gen0 垃圾量下限：`gc.get_count()[0]` 低于此值直接跳过（空转轮次近乎零开销）。0 表示始终回收 |

> **2.7.1 变更**：默认 `proactive_gc_generation` 由 `2` 调整为 `0`，默认 `proactive_gc_full_every` 由 `0` 调整为 `20`。此前 `generation=2` 意味着每轮都做最重的全量回收；新默认在保持回收覆盖的同时显著降低空转开销。显式配置的旧值仍按字面语义生效。

### 严格模式

严格模式控制模块/适配器在加载阶段不合规或失败时的处理策略。现代模块/适配器都应继承对应的基类（`BaseModule`/`BaseAdapter`），未继承基类的组件会影响框架的上下文系统与兜底清理，可能导致资源泄露。

> **2.5.2 变更**：默认级别从 `1`（跳过）调整为 `0`（宽松），以减少新用户初次使用时遇到的加载问题。未继承基类的组件将以 WARNING 提示并尝试加载，而非直接拒绝。如需恢复旧行为，请显式设置 `strict_mode = 1`。

| 级别 | 名称 | 行为 |
|------|------|------|
| 0 | 宽松（默认） | 违规仅警告，未继承基类的组件仍会尝试加载（兼容旧组件） |
| 1 | 严格-跳过 | 拒绝未继承基类的组件并跳过，其余正常启动 |
| 2 | 严格-致命 | 收集所有违规后统一报告并中止整个启动 |

各级别下，「加载/注册/初始化阶段报错」这类组件自身崩溃始终会被跳过；区别在于：

- **0 → 1**：唯一行为变化是「未继承基类」从「仍加载」变为「跳过」。
- **1 → 2**：所有违规（未继承基类、加载失败、注册失败、初始化失败等）升级为致命，会在启动检查点收集后一次性输出违规清单并中止。

#### 豁免清单

如果某些组件确实暂时无法迁移（例如依赖的旧模块），可以将其加入豁免清单，被列名的组件即使不合规也会按宽松模式对待，继续加载：

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> 当某个组件被严格模式拒绝时，日志会明确提示如何恢复加载（加入豁免清单或调低级别）。

#### 与 CLI 的联动

`epsdk run` 的启动前自检（配置文件可解析性、组件必填配置完整性）默认跟随本配置：非 0 时检查失败即拒绝启动，0 时仅警告继续。也可以不改配置临时切换：`epsdk run --strict` 本次将自检与严格级别同时开启（级别只升不降，经 `ERISPULSE_FRAMEWORK_STRICT_MODE` 环境变量传导到运行进程），`--no-strict` 本次临时压到宽松并仅警告。

## 存储配置

存储引擎支持三种异步后端，**API 完全一致、配置一键切换**。SQLite 内置；MySQL / PostgreSQL 自 2.13 起由独立官方后端包提供，`ErisPulse[mysql]` / `ErisPulse[postgres]` extras 保留为兼容入口：

| 后端 | 驱动 | 安装 | 特点 |
|------|------|------|------|
| SQLite（默认） | aiosqlite | 开箱即用（内置） | 零配置、单文件、WAL 并发 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（或 `pip install ErisPulse[mysql]`） | 已有 MySQL 基础设施、多实例共享 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（或 `pip install ErisPulse[postgres]`） | 事务能力强、高并发 |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（默认）/ "mysql" / "postgres" / 已安装的外部存储后端
use_global_db = false     # 仅 SQLite：使用包内全局数据库 data/config.db

[ErisPulse.storage.sqlite]     # 仅 backend = "sqlite" 时生效
journal_mode = "WAL"           # 日志模式：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # 同步级别：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # 写锁等待上限（毫秒，PRAGMA busy_timeout）

[ErisPulse.storage.mysql]      # backend = "mysql" 时生效（需安装 ErisPulse-Storage-MySQL）
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # backend = "postgres" 时生效（需安装 ErisPulse-Storage-Postgres）
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

各后端的配置项由后端自身声明，没写的项取默认值；连接参数的逐项说明见[存储后端](../advanced/storage-backends.md#连接参数)。

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| backend | string | sqlite | 存储后端注册名：内置 `sqlite`；`mysql` / `postgres` 安装对应独立包后可用；或已安装的外部存储后端。切换零代码改动；指向未安装后端时明确报错，不静默回落 sqlite |
| use_global_db | boolean | false | 仅 SQLite：是否使用包内全局数据库而非项目独立数据库 |
| storage.sqlite.journal_mode | string | WAL | 仅 SQLite：日志模式（不区分大小写），`WAL` 支持并发读写；其余取值与风险见[存储后端](../advanced/storage-backends.md#连接参数) |
| storage.sqlite.synchronous_mode | string | NORMAL | 仅 SQLite：同步级别（不区分大小写），`NORMAL` 兼顾速度与安全 |
| storage.sqlite.busy_timeout | int | 5000 | 仅 SQLite：写锁等待上限（毫秒，PRAGMA busy_timeout）；调大延长写锁排队耐心，改动需重启生效 |
| storage.mysql.* | table | 见上 | MySQL 连接参数（host / port / user / password / database / charset / pool_min / pool_max）；需安装 ErisPulse-Storage-MySQL |
| storage.postgres.* | table | 见上 | PostgreSQL 连接参数（host / port / user / password / database / pool_min / pool_max）；需安装 ErisPulse-Storage-Postgres |

也支持环境变量覆盖（Docker / 12-factor）：`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`。

> [!TIP]
> - 连接参数变更后需重启框架生效；连接池创建瞬时失败会自动指数退避重试
> - 已用 mysql / postgres 的用户升级到 2.13 后需补装对应独立包（或经 extras 安装），配置取值不变
> - 切换后端前可用验证脚本自检：`python tests/devs/test_storage_backend_verify.py --backend mysql`
> - 事务 / 方言差异 / 自定义后端等完整说明见[存储后端](../advanced/storage-backends.md)

## 文件资源配置（file）

OneBot12 文件模型（`upload_file` / `get_file`）的框架默认后端（`sdk.file`，内置 local 后端）：

```toml
[ErisPulse.file]
enabled = true
dir = "config/files"
quota_mb = 512
max_file_mb = 64.0
ttl_hours = 168
cleanup_interval = 3600
inbound_pin = false
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enabled | boolean | true | 框架默认文件后端总开关（false 时文件动作回到适配器透传） |
| dir | string | config/files | 本地后端存储目录（内容寻址 sha256 去重；相对项目根目录） |
| quota_mb | int | 512 | 目录容量上限（MB，0 = 不限；超限按最久未访问淘汰） |
| max_file_mb | float | 64.0 | 单文件大小上限（MB，0 = 不限；超限拒绝存储，防大附件 / 大媒体瞬间打满配额） |
| ttl_hours | int | 168 | 文件过期时间（小时，自最后访问起算；0 = 永不过期，惰性清理） |
| cleanup_interval | float | 3600.0 | 后台周期清理间隔（秒，0 = 关闭周期清理；惰性清理仍按文件操作触发） |
| inbound_pin | boolean | false | 入站媒体到达预取（事件构造时后台解析全部媒体段并存入框架文件后端、签发 `ep:` file_id；默认关闭，关闭时在 `event.get_files()` / `event.get_file()` 消费时按需解析） |

> - 框架签发的 `file_id` 形如 `ep:<sha256>`（同内容同 id）；`ep:` 前缀的 id 由框架解析，平台原生 id 由产生它的适配器解析
> - 文件动作先透传适配器；适配器返回 `10002` 时框架兜底，原生实现返回成功则照旧透传（无需能力声明标记）
> - 各项取值在每次文件操作时读取，热更新即时生效；`dir` 变更后已有文件不随配置迁移
> - 动作契约与返回码见 [API 动作标准 §3.5](../standards/api-action-spec.md)

## Web 服务与路由配置

Web 服务器与路由（`[ErisPulse.server]` / `[ErisPulse.router]`）的完整配置项——host / port / auto_start / ssl、CORS 与安全头（`router.cors.*` / `router.security.*`，变更需重启）、接口限流（`router.rate_limit.*`，`rate_limit_trust_proxy` 决定限流以代理头还是对端地址为限流键，反代部署时务必核对）——见[路由系统](../advanced/router.md)与[部署指南](deployment.md)。

## 交互会话配置

交互等待 / 会话互斥租约的参数（`[ErisPulse.interaction]`，含 `checkpoint_ttl` 对话检查点过期时长）见 [Conversation 多轮对话](../advanced/conversation.md)与[交互会话系统](../advanced/interaction.md)。

## 事件配置

### 命令配置

```toml
[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| prefix | string | / | 命令前缀 |
| case_sensitive | boolean | true | 是否区分大小写（`/Help` 与 `/help` 是否为不同命令） |
| allow_space_prefix | boolean | false | 是否允许空格作为前缀 |
| must_at_bot | boolean | false | 是否必须@机器人才能触发命令（私聊不受限制） |
| ignore_other_mentions | boolean | true | 消息以 @ 其它账户开头时不匹配命令，只看消息开头的 @（首个文本段之前的 mention 段）：`@实例B /help` 不触发本实例，而 `/ban @某人` 这类把 @ 当命令参数的消息不受影响。判定本账户取 `self.user_id` 与 `self.account_id` 两个身份；点名集合只含带 `user_id` 的 mention 段（`@全体成员` 等广播式 @ 不计入），未点名、点名本账户的消息照常匹配；事件未携带 `self` 字段（适配器未产出）时不做此判定，保持放行；私聊不受限制 |

### 消息配置

```toml
[ErisPulse.event.message]
ignore_self = true
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| ignore_self | boolean | true | 是否忽略机器人自己的消息 |

> 事件去重共三层，各管一类重复：`event_dedupe`（framework，相同事件 id 的重复投递）→ `ignore_self`（本节，机器人自身消息）→ `cross_account_policy`（framework，多账户同群的内容级副本）。分层职责详见[适配器核心概念](../developer-guide/adapters/core-concepts.md)。

## 会话收件箱配置（transcript）

```toml
[ErisPulse.transcript]
enabled = true
max_per_session = 50
ttl_hours = 168.0
self_echo = "bot"
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enabled | boolean | true | 是否自动记录入站/出站消息（关闭后停止写入，历史仍可查询） |
| max_per_session | int | 50 | 单会话保留条数（0 = 关闭该会话裁剪） |
| ttl_hours | float | 168.0 | 全局保留时长（小时，0 = 永不清理） |
| self_echo | string | bot | 入站 bot 回声（`self.user_id == user_id`，如 OneBot `report-self-message`）处理：`bot` = 记为 bot 并标记 `meta.self_echo`；`skip` = 不记录；`user` = 记为 user（旧行为） |

> 保留策略的风险与审计见 [会话收件箱](../advanced/transcript.md)；归因字段（`sender` / `meta`）与出站归属（`meta.module`）同见该文档。

## 事件台账配置（records）

```toml
[ErisPulse.records]
enabled = true
api = true
connection = true
events = true
meta_events = false
max_rows = 5000
ttl_hours = 72.0
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enabled | boolean | true | 事件台账总开关（关闭后 API / 连接 / 入站事件均不落库） |
| api | boolean | true | 适配器 API 调用记录（动作 / 状态 / 耗时 / 脱敏参数摘要） |
| connection | boolean | true | 连接状态记录（适配器与 Bot 上下线、WebSocket 连接断开） |
| events | boolean | true | 入站非消息事件记录（notice / request 等；消息正文在收件箱） |
| meta_events | boolean | false | meta 心跳类事件归档（量级大，默认关） |
| max_rows | int | 5000 | 全表保留行数上限（保留最新；0 = 不按条数裁剪） |
| ttl_hours | float | 72.0 | 全局过期时长（小时，0 = 永不过期） |

> 表结构、脱敏契约与面板时间线对接见 [事件台账](../advanced/records.md)。

## 国际化配置

```toml
[ErisPulse.i18n]
language = "auto"
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| language | string | auto | 框架内置文本的显示语言。设为 `auto` 自动检测系统语言，也可设为具体代码：`zh-CN`、`zh-TW`、`en`、`ja`、`ru` |

## 模块配置

每个模块可以在配置文件中定义自己的配置：

```toml
[MyModule]
api_url = "https://api.example.com"
timeout = 30
enabled = true
```

在模块中读取和写入配置：

```python
from ErisPulse import sdk

# 读取配置
config = sdk.config.getConfig("MyModule", {})
api_url = config.get("api_url", "https://default.api.com")

# 运行时写入配置（延迟保存）
sdk.config.setConfig("MyModule.timeout", 60)

# 立即保存到文件
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)
```

> `setConfig` 默认采用延迟写入（约每 5 秒批量保存到文件），设置 `immediate=True` 可立即持久化。配置变更会触发 `config.set` 生命周期事件。

## 作用域配置（scope）

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

作用域声明"**什么范围内生效**"——某平台 / Bot / 会话里哪些模块可用（① 模块维度）、
某用户 / 群 / Bot / 适配器的事件收不收（② 身份维度）、
模块能发起哪些出站调用（③ 出站维度）：

```toml
[ErisPulse.scope]
default_allow = true        # 全局兜底（false = 隐式拒绝严格模式；不影响出站维度）
cache_size = 1024           # LRU 缓存大小

# ① 模块维度（优先级：会话 > Bot > 平台；条目支持精确 / glob / re: 正则）
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# 子级绑定写 merge = true 时与低优先级逐条目并集（默认整体覆盖）
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② 身份维度（优先级：用户 > 会话 > Bot > 适配器；每级只写 allow 或 deny 之一）
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # 该平台所有事件在入口丢弃
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # 用户键支持 glob / re: 正则
deny = ["u_bad", "spam_*"]

# ③ 出站维度（默认全允许；规则为内联表，条目支持精确 / glob / re: 正则）
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # 全禁发送
api = { allow = ["get_*"] }               # 仅允许查询类标准 API
request = { deny = true }                 # 禁止处理请求
```

| 配置项 | 类型 | 说明 |
|---------|------|------|
| `scope.default_allow` | boolean | 全局兜底：模块/身份未命中规则的放行/拒绝（`true`） |
| `scope.cache_size` | integer | LRU 缓存大小（默认 1024） |
| `scope.platforms / bots / sessions` | table | ① 模块三级绑定：`{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② 身份四级绑定：`{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<动作>` | table | ③ 出站规则：`{allow=[...], deny=true|[...]}`（动作取 send / api / request） |

> 详解与运行时 API（维度化 `sdk.scope.set_module()` / `set_identity()` /
> `set_action()`，判定 `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`，
> 以及字典式兜底 `get()` / `set()` / `delete()`）详见[作用域（scope）](../advanced/scope.md)。

## 统一事件覆写配置（event.overrides）

统一覆写系统：按**事件类型**覆写任意模块处理器的行为，不改模块代码。
OneBot12 标准类型（meta / message / notice / request）与扩展类型（command）
各自拥有专属的可覆写参数：

```toml
[ErisPulse.event.overrides]

# message：文本触发条件（与代码内条件 AND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta：detail_type 白名单（条目支持精确 / glob / re: 正则）
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command（扩展类型）：实现参数覆写（用户优先；禁用统一走 acl deny）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # 覆写为仅框架主人（false 则放开开发者的主人限制）
hidden = true               # 帮助列表中隐藏
aliases = ["rs"]            # 生效别名

# acl（command 专属）：命令用户黑白名单（命令名与用户标识条目均支持精确 / glob / re: 正则）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]  # 用户标识 "platform:user_id"，glob 如 onebot11:u_vip*
deny = ["onebot11:u_bad"]

# ACL 兜底：未配置 ACL 的命令放行（true）/ 严格拒绝（false）
acl_default_allow = true
```

| 配置项 | 类型 | 说明 |
|---------|------|------|
| `event.overrides.message.<module>` | table | 文本条件：`{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | 模块级参数覆写（`hidden = true` 等标量） |
| `event.overrides.command.<module>.<command>` | table | 命令级覆写（命令级优先） |
| `event.overrides.acl.<命令名>` | table | 用户黑白名单：`{allow=[...], deny=[...]}`（用户标识条目支持精确 / glob / `re:` 正则） |
| `event.overrides.acl_default_allow` | boolean | ACL 兜底：未配置 ACL 的命令放行（`true`）/ 严格拒绝（`false`） |

> 运行时 API（`from ErisPulse.Core.Event import overrides` 后按类型子命名空间调用
> `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` 等，
> 或经 `sdk.Event.overrides` 访问）
> 见 [事件处理入门 · 事件覆写](../getting-started/event-handling.md#事件覆写不改模块代码覆写任意事件类型的行为)。

## 下一步

- **按 L1 路径继续**：下一篇 [异常捕获](../advanced/errors.md)，学会写不拖垮框架的错误处理
- **不想手写 TOML**：用 `epsdk config` 交互式向导填写声明式配置项，见 [CLI 命令参考 · config](cli-reference.md#config)
- **部署时不想改配置文件**：用环境变量覆盖配置项，配合 [部署指南](deployment.md) 的 Docker 用法