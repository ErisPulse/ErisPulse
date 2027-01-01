"""
ErisPulse 内部常量定义

集中管理框架中使用的硬编码常量，便于统一维护和修改。

{!--< tips >!--}
1. 修改常量前请仔细阅读注释，确认影响范围
2. 带"运行时行为"标注的常量修改后会直接影响运行时逻辑
3. 带"仅显示"标注的常量修改后仅影响显示/日志输出
4. 带"配置默认值"标注的常量只在首次写入配置时生效，已有配置不会被覆盖
{!--< /tips >!--}
"""

from typing import Any, Final

# ==============================================================================
# 适配器重试策略
#
# 控制适配器启动失败后的重连行为。
# 使用位置: Core/adapter.py -> _run_adapter()
# ==============================================================================

# 逐次递增的重试等待时间（秒）。
# 列表索引对应重试次数（第1次等60秒，第2次等600秒...）。
# 超出列表长度后使用 ADAPTER_RETRY_FIXED_DELAY_SECS。
# 修改影响: 适配器启动失败后的重连速度。设为空列表则每次使用 fixed_delay。
ADAPTER_RETRY_BACKOFF_INTERVALS: Final[list] = [60, 10 * 60, 30 * 60, 60 * 60]

# shutdown() 取消适配器后台启动任务后的等待退出超时（秒）。
# 使用位置: Core/adapter.py -> AdapterManager.shutdown()。
# 修改影响: 调大→shutdown 更久等待卡住的 start()；调小→超时后带残留任务继续
#           关闭流程（start 与 shutdown 可能短暂并发）。
ADAPTER_START_TASK_JOIN_TIMEOUT_SECS: Final[float] = 5.0

# 超出退避列表后的固定重试间隔（秒），默认 3 小时。
# 修改影响: 长时间连接失败时的重连频率。
ADAPTER_RETRY_FIXED_DELAY_SECS: Final[int] = 3 * 60 * 60

# ==============================================================================
# 路由服务器默认值
#
# 控制内置 HTTP/WebSocket 服务器的监听地址和行为。
# 使用位置: Core/router.py -> start(), stop(), _format_url_for_display()
# ==============================================================================

# 路由服务器默认监听地址。
# 修改影响: 服务器可访问范围。"0.0.0.0" 表示所有网卡，"127.0.0.1" 仅本机。
DEFAULT_SERVER_HOST: Final[str] = "0.0.0.0"

# 路由服务器默认监听端口。
# 修改影响: 客户端（如 SandboxAdapter WebUI）需要对应修改连接端口。
DEFAULT_SERVER_PORT: Final[int] = 8000

# 是否在初始化时自动启动 HTTP 路由服务器。
# 修改影响: 设为 False 时跳过 router.start()，适用于纯 WebSocket/轮询适配器。
DEFAULT_SERVER_AUTO_START: Final[bool] = True

# 路由服务器关闭时的超时时间（秒）。
# 修改影响: Ctrl+C 后等待 uvicorn 关闭的耐心时间。超时后强制终止。
SERVER_SHUTDOWN_TIMEOUT_SECS: Final[float] = 5.0
# RouterManager.reload() 热重载时等待新 uvicorn 实例完成启动的超时上限；
# 超时视为启动失败并回退旧配置（修改影响：过大延长失败感知，过小误判慢启动）
ROUTER_RELOAD_STARTUP_TIMEOUT_SECS: Final[float] = 10.0

# 等待新 uvicorn 实例进入 started 状态的轮询间隔（秒）。
# 使用位置: Core/router.py -> _wait_server_started()（reload 启动就绪轮询）
# 修改影响: 调小缩短启动感知延迟但增加空转 CPU，调大则最长多等一个间隔才判就绪。
ROUTER_STARTUP_POLL_INTERVAL_SECS: Final[float] = 0.05

# 端口占用探测的连接超时（秒）。
# 使用位置: Core/router.py -> 端口探测（启动前/重启前判断端口是否可绑定）
# 修改影响: 调小在负载高的机器上会把"端口空闲"误判为超时，调大拖慢每次探测。
ROUTER_PORT_PROBE_TIMEOUT_SECS: Final[float] = 0.5

# 内嵌 uvicorn 所依赖的已验证版本范围（与 pyproject.toml 的依赖约束保持一致）。
# 使用位置: Core/router.py -> _create_uvicorn_server() 接口缺失告警的文案。
# 修改影响: 内嵌启动走私有接口 Server._serve()（0.34.0 引入），兼容性按能力
# 探测判定（不比较版本）；缺失时经此文案告警并回退公开 serve()。收紧
# pyproject 上限时需同步本值。
UVICORN_COMPAT_RANGE: Final[str] = ">=0.35.0,<1.0"

# ==============================================================================
# 配置键模板
#
# TOML 配置文件中的键路径模板。用 .format() 拼接平台名/模块名。
# 使用位置: Core/adapter.py -> _config_register(), is_enabled(), enable(), disable(), list_items()
#            Core/module.py  -> _config_register(), is_enabled(), enable(), disable(), list_items()
# ==============================================================================

# 配置文件根键名。
# 修改影响: 整个 ErisPulse 配置树的顶层命名空间。已有配置文件不会自动迁移。
CONFIG_ROOT_KEY: Final[str] = "ErisPulse"

# 适配器启用状态的配置键前缀。
# 例如: ErisPulse.adapters.status.kook = true
# 修改影响: 适配器启用/禁用状态的读写路径。已有配置不会自动迁移。
CONFIG_KEY_ADAPTER_STATUS: Final[str] = "ErisPulse.adapters.status"
CONFIG_KEY_ADAPTER_STATUS_OF: Final[str] = "ErisPulse.adapters.status.{}"  # .format(platform)

# 适配器生命周期状态值（adapter.status.change 事件的 data.status 与 get_status 返回）。
# 使用位置: Core/adapter.py 提交状态事件与查询运行状态。
# 修改影响: Dashboard / 外部监听 adapter.status.change 的下游需同步。
ADAPTER_STATUS_STARTING: Final[str] = "starting"
ADAPTER_STATUS_STARTED: Final[str] = "started"
ADAPTER_STATUS_START_FAILED: Final[str] = "start_failed"
ADAPTER_STATUS_STOPPING: Final[str] = "stopping"
ADAPTER_STATUS_STOPPED: Final[str] = "stopped"
ADAPTER_STATUS_STOP_FAILED: Final[str] = "stop_failed"
ADAPTER_STATUS_SKIPPED_DEPENDENCY: Final[str] = "skipped-dependency"
ADAPTER_STATUS_DISABLED: Final[str] = "disabled"

# Bot 在线状态值（adapter.bot.online / bot.offline 事件的 data.status 与 _bots 记录）。
# 使用位置: Core/adapter.py 的 Bot 状态登记与离线标记。
BOT_STATUS_ONLINE: Final[str] = "online"
BOT_STATUS_OFFLINE: Final[str] = "offline"

# 模块启用状态的配置键前缀。
# 例如: ErisPulse.modules.status.Dashboard = true
# 修改影响: 模块启用/禁用状态的读写路径。
CONFIG_KEY_MODULES_STATUS: Final[str] = "ErisPulse.modules.status"
CONFIG_KEY_MODULE_STATUS_OF: Final[str] = "ErisPulse.modules.status.{}"  # .format(module_name)

# 路由 CORS 配置键。
# 修改影响: CORS 中间件配置的读取路径。
CONFIG_KEY_ROUTER_CORS: Final[str] = "ErisPulse.router.cors"

# 路由安全头配置键。
# 修改影响: 安全响应头配置的读取路径。
CONFIG_KEY_ROUTER_SECURITY: Final[str] = "ErisPulse.router.security"



# ==============================================================================
# 配置管理器
#
# 控制配置文件的读写行为和缓存策略。
# 使用位置: Core/config.py -> ConfigManager.__init__()
# ==============================================================================

# 默认配置文件路径（相对于工作目录）。
# 修改影响: 配置文件的读写位置。仅在 ConfigManager 未指定路径时生效。
DEFAULT_CONFIG_FILE_PATH: Final[str] = "config/config.toml"

# 配置缓存过期时间（秒）。
# 修改影响: 内存中缓存的配置值多久后重新从文件读取。设大减少磁盘IO，设小实时性更高。
CONFIG_CACHE_TIMEOUT_SECS: Final[int] = 60

# 配置延迟写入间隔（秒）。
# 修改影响: setConfig() 后多久才真正写入磁盘。设大减少磁盘写入频率，设小数据安全性更高。
CONFIG_WRITE_DELAY_SECS: Final[int] = 5

# 配置延迟写入刷盘失败后的重试退避（秒）。
# 使用位置: Core/config.py -> watcher 调度（_watch_loop）
# 修改影响: watcher 发现脏键仍在（刷盘失败被吞异常保留）时按此间隔补写；调小重试更频繁。
CONFIG_WRITE_RETRY_DELAY_SECS: Final[float] = 1.0

# 声明式配置模板中嵌套表（含表数组元素）的最大展开层数。
# 使用位置: Core/Bases/config_schema.py（dataclass_to_toml_with_comments）
# 修改影响: 嵌套 dataclass / 表数组按层递归渲染模板，达到该层数后不再向下
#           展开；自引用类型（如树形配置）据此终止递归。
CONFIG_TEMPLATE_NESTED_TABLE_MAX_DEPTH: Final[int] = 3

# 运行状态目录名（项目根下）：存放机器本地运行状态——配置目录实例锁、CLI
# 运行状态文件（runtime.json）等；不入版本库（项目模板 .gitignore 忽略本目录）。
# 使用位置: Core/config.py（实例锁路径推导）、CLI/commands/run.py（runtime.json）。
RUNTIME_STATE_DIR_NAME: Final[str] = ".erispulse"

# 多实例检测锁文件名（位于 RUNTIME_STATE_DIR_NAME 目录下，进程独占持有，
# 退出由 OS 自动释放）。
# 使用位置: Core/config.py -> ConfigManager._acquire_instance_lock()
# 修改影响: 检测"多个 ErisPulse 实例共享同一配置目录"所用的锁文件路径——
#           路径由配置文件父目录的上一级（项目根）+ RUNTIME_STATE_DIR_NAME
#           推导，两个实例须解析到同一路径才能互相检测。
#           变更后旧版本实例不再能被新版本检测到（跨版本互检失效）。
#           2.10 及以前位于 config/ 目录（.erispulse_config.lock），升级后
#           由框架自动清除残留。
CONFIG_LOCK_FILE_NAME: Final[str] = "config.lock"

# 配置写入的进程间排他锁文件名（位于 RUNTIME_STATE_DIR_NAME 目录下，仅在一次
# 配置落盘的读取-合并-写入期间持有，写完即释放）。
# 使用位置: Core/config.py -> ConfigManager._write_lock()（_flush_config /
#           setConfigTemplate 的落盘临界区）。
# 修改影响: 多进程（多实例 / CLI 子进程）并发写同一 config.toml 时的互斥——
#           路径推导同 CONFIG_LOCK_FILE_NAME；变更后新旧版本进程互不互斥。
CONFIG_WRITE_LOCK_FILE_NAME: Final[str] = "config.write.lock"

# 配置写入锁的等待上限（秒）：超时后放弃等待、无锁继续写入并记 WARNING。
# 使用位置: Core/config.py -> ConfigManager._write_lock()
# 修改影响: 调大——他进程长时间持锁时本次落盘阻塞更久（watcher 线程或调用
#           setConfig(immediate=True) 的线程）；调小——并发写互斥保障变弱。
CONFIG_WRITE_LOCK_TIMEOUT_SECS: Final[float] = 5.0

# 配置写入锁的轮询间隔（秒）：非阻塞加锁失败后到下一次尝试的等待。
# 使用位置: Core/config.py -> ConfigManager._write_lock()
# 修改影响: 跨进程写锁的获取延迟与空转开销。
CONFIG_WRITE_LOCK_RETRY_SECS: Final[float] = 0.02

# ==============================================================================
# 日志系统
#
# 控制日志的输出格式、存储限制和级别。
# 使用位置: Core/logger.py -> Logger.__init__()
# ==============================================================================

# Python logging 模块的 logger 名称。
# 修改影响: 日志过滤时的 logger 名。第三方日志处理器需对应修改。
LOGGER_NAME: Final[str] = "ErisPulse"

# 内存中保留的最大日志条数（单模块队列上限）。0 = 关闭内存日志副本。
# 修改影响: WebUI 日志查看器的历史深度。设大占用更多内存，设小丢失更多历史。
DEFAULT_LOG_MEMORY_LIMIT: Final[int] = 1000

# 内存日志的全局总条数上限（跨全部模块队列）。0 = 不限。
# 超限时按"条数最多的模块队列 popleft"轮转淘汰最旧记录，防多模块场景下
# 各队列独立上限叠加造成内存无上界。
# 使用位置: Core/logger.py -> Logger（set_total_memory_limit / _save_in_memory）。
# 修改影响: 内存日志总占用上界与 Dashboard 可回溯的历史深度。
DEFAULT_LOG_TOTAL_MEMORY_LIMIT: Final[int] = 5000

# 日志初始级别（启动时默认值）。
# 运行时会被配置文件中的 ErisPulse.logger.level 覆盖。
# 修改影响: 仅影响未配置日志级别时的默认行为。
DEFAULT_LOG_LEVEL: Final[str] = "INFO"

# 日志目录的默认分段方式。
# 可选值: "size"（按大小）/ "date"（按时间）/ "none"（不分段）。
# 修改影响: log_dir 模式下的日志轮转策略。
DEFAULT_LOG_ROTATION: Final[str] = "size"

# size 分段模式下单个日志文件的大小上限（MB）。
# 修改影响: 触发轮转的阈值；超过后旧日志轮转为 .1/.2 备份。
DEFAULT_LOG_MAX_SIZE_MB: Final[float] = 10.0

# 分段模式下保留的历史日志文件数量。
# 修改影响: 超出数量的最旧备份会被删除；增大占用更多磁盘。
DEFAULT_LOG_BACKUP_COUNT: Final[int] = 5

# date 分段模式的轮转周期（logging TimedRotatingFileHandler 的 when 参数）。
# 可选值: "S"/"M"/"H"/"D"/"midnight"。默认 "midnight"（每天零点轮转）。
# 修改影响: 按时间分段的粒度。
DEFAULT_LOG_ROTATION_WHEN: Final[str] = "midnight"

# Rich 控制台日志的时间戳格式（strftime 语法）。
# 修改影响: 终端日志输出的时间显示样式。
LOG_TIME_FORMAT: Final[str] = "[%H:%M:%S]"

# 非 JSON 模式下日志文件的统一行格式。
# 消息体自带 [模块] 前缀；文件用完整日期+时间，跨天运行也可定位。
# 使用位置: Core/logger.py 的文件日志格式化器（_make_file_formatter）。
# 修改影响: 日志文件每行的呈现结构。
LOG_FILE_FORMAT: Final[str] = "%(asctime)s [%(levelname)s] %(message)s"

# 非 JSON 模式下日志文件的日期时间格式（strftime 语法）。
# 使用位置: Core/logger.py 的文件日志格式化器。
# 修改影响: 日志文件每行的时间显示样式。
LOG_FILE_DATEFMT: Final[str] = "%Y-%m-%d %H:%M:%S"

# Rich 日志配色主题。
# 键为 Rich 样式名（Theme key），值为 rich 样式字符串。
# 修改影响: 终端中各级别日志的显示颜色。
# 设计原则: 参考 Rust env_logger 风格，每种级别使用独立语义色。
LOG_RICH_THEME: Final[dict] = {
    "log.time": "dim",  # 时间戳
    "logging.level.trace": "dim",  # TRACE（最低可见度）
    "logging.level.debug": "white",  # DEBUG
    "logging.level.event": "cyan",  # EVENT
    "logging.level.info": "green",  # INFO
    "logging.level.warning": "yellow",  # WARNING
    "logging.level.error": "red",  # ERROR
    "logging.level.critical": "black on red",  # CRITICAL（红底黑字）
}

# ==============================================================================
# SQLite 存储引擎
#
# 控制 SQLite 数据库的性能和行为。
# 使用位置: Core/storage.py -> SQLiteKVStore._connect(), _init_db()
# ==============================================================================

# WAL (Write-Ahead Logging) 模式，允许读写并发。
# 修改影响: 设为 DELETE 模式可提升单线程写入性能，但会阻塞读操作。
# 配置项: ErisPulse.storage.sqlite.journal_mode（默认值即本常量）。
SQLITE_DEFAULT_JOURNAL_MODE: Final[str] = "WAL"
# journal_mode 配置项的合法取值域（SQLite PRAGMA 取值；表单选项与运行期校验同源）
SQLITE_JOURNAL_MODES: Final[tuple[str, ...]] = (
    "WAL", "DELETE", "TRUNCATE", "PERSIST", "MEMORY", "OFF",
)

# 同步模式。NORMAL 在 WAL 模式下安全且更快。
# 修改影响: 设为 FULL 更安全（断电不丢数据），但写入更慢。
# 配置项: ErisPulse.storage.sqlite.synchronous_mode（默认值即本常量）。
SQLITE_DEFAULT_SYNCHRONOUS_MODE: Final[str] = "NORMAL"
# synchronous_mode 配置项的合法取值域（SQLite PRAGMA 取值；表单选项与运行期校验同源）
SQLITE_SYNCHRONOUS_MODES: Final[tuple[str, ...]] = (
    "NORMAL", "FULL", "EXTRA", "OFF",
)

# SQLite 写锁等待上限（毫秒，PRAGMA busy_timeout）。
# 使用位置: Core/storage/sqlite.py -> _apply_pragmas()（每个连接应用）。
# 配置项: ErisPulse.storage.sqlite.busy_timeout。
# 修改影响: 调大延长写锁排队耐心（长事务并发下减少 database is locked，
# 单次写等待上限变长）；改动需重启生效（已打开连接的 PRAGMA 不随配置刷新）。
SQLITE_BUSY_TIMEOUT_MS: Final[int] = 5000

# KV 存储的默认表名。
# 修改影响: 数据库中的表名。已有数据库不会自动重命名。
DEFAULT_KV_TABLE_NAME: Final[str] = "config"

# 是否默认使用全局数据库（框架安装目录下的 data/config.db）。
# 配置默认值。True = 全局共享，False = 项目级（当前工作目录下 config/config.db）。
# 修改影响: 数据存储位置。
DEFAULT_USE_GLOBAL_DB: Final[bool] = False

# 默认存储后端（sqlite / mysql / postgres）。
# 配置默认值，对应 ErisPulse.storage.backend。
# 修改影响: 框架运行时数据的存储介质；切换后端需迁移数据。
DEFAULT_STORAGE_BACKEND: Final[str] = "sqlite"

# MySQL 后端默认连接参数（ErisPulse.storage.mysql 配置节）。
# 使用位置: ErisPulse-Storage-MySQL 后端包（erispulse_storage_mysql）ConfigClass 声明。
# 修改影响: 未显式配置时使用的连接默认值。
DEFAULT_STORAGE_MYSQL_HOST: Final[str] = "127.0.0.1"
DEFAULT_STORAGE_MYSQL_PORT: Final[int] = 3306
DEFAULT_STORAGE_MYSQL_USER: Final[str] = "erispulse"
DEFAULT_STORAGE_MYSQL_PASSWORD: Final[str] = ""
DEFAULT_STORAGE_MYSQL_DATABASE: Final[str] = "erispulse"
DEFAULT_STORAGE_MYSQL_CHARSET: Final[str] = "utf8mb4"
DEFAULT_STORAGE_MYSQL_POOL_MIN: Final[int] = 1
DEFAULT_STORAGE_MYSQL_POOL_MAX: Final[int] = 10

# PostgreSQL 后端默认连接参数（ErisPulse.storage.postgres 配置节）。
# 使用位置: ErisPulse-Storage-Postgres 后端包（erispulse_storage_postgres）ConfigClass 声明。
# 修改影响: 未显式配置时使用的连接默认值。
DEFAULT_STORAGE_PG_HOST: Final[str] = "127.0.0.1"
DEFAULT_STORAGE_PG_PORT: Final[int] = 5432
DEFAULT_STORAGE_PG_USER: Final[str] = "erispulse"
DEFAULT_STORAGE_PG_PASSWORD: Final[str] = ""
DEFAULT_STORAGE_PG_DATABASE: Final[str] = "erispulse"
DEFAULT_STORAGE_PG_POOL_MIN: Final[int] = 1
DEFAULT_STORAGE_PG_POOL_MAX: Final[int] = 10

# ==============================================================================
# 文件资源模型默认值（ErisPulse.file 配置节）
#
# OB12 文件模型的框架默认后端（FileManager / LocalFileBackend）。
# 使用位置: Core/file.py（FileConfig 声明与 LocalFileBackend 行为）、
#           runtime/frame_config.py（DEFAULT_ERISPULSE_CONFIG.file 节）
# ==============================================================================

# 框架签发 file_id 的前缀（ep:<sha256>）；平台原生 id 不带前缀。
# 使用位置: Core/file.py LocalFileBackend、Core/Bases/api_dsl.py get_file 分流。
FILE_ID_PREFIX: Final[str] = "ep:"

# 默认文件后端注册名。
# 使用位置: Core/file.py FileManager._backend()。
DEFAULT_FILE_BACKEND: Final[str] = "local"

# 文件默认后端总开关（false 时 upload_file / get_file 回到适配器透传）。
# 配置默认值，对应 ErisPulse.file.enabled。
DEFAULT_FILE_ENABLED: Final[bool] = True

# 本地文件后端存储目录（相对项目根目录）。
# 配置默认值，对应 ErisPulse.file.dir。
# 修改影响: 文件落盘位置；已有文件不随配置迁移。
DEFAULT_FILE_DIR: Final[str] = "config/files"

# 本地文件后端目录容量上限（MB，0 = 不限；超限按最久未访问淘汰）。
# 配置默认值，对应 ErisPulse.file.quota_mb。
# 修改影响: 磁盘占用上限与淘汰频率。
DEFAULT_FILE_QUOTA_MB: Final[int] = 512

# 单文件大小上限（MB，0 = 不限；超限拒绝存储）。
# 配置默认值，对应 ErisPulse.file.max_file_mb。
# 使用位置: Core/file.py FileManager.store()。
# 修改影响: 单个入站附件 / 上传可落盘的大小上限。
DEFAULT_FILE_MAX_FILE_MB: Final[float] = 64.0

# 周期清理间隔（秒，0 = 关闭周期清理；惰性清理仍生效）。
# 配置默认值，对应 ErisPulse.file.cleanup_interval。
# 使用位置: Core/file.py FileManager.start_cleanup_scheduler()。
# 修改影响: 后台清走过期 / 超配额文件的频率。
DEFAULT_FILE_CLEANUP_INTERVAL_SECS: Final[float] = 3600.0

# 文件过期时间（小时，0 = 永不过期；按最后访问时间惰性清理）。
# 配置默认值，对应 ErisPulse.file.ttl_hours。
# 修改影响: 文件可解析的时间窗口。
DEFAULT_FILE_TTL_HOURS: Final[int] = 168

# 入站媒体到达预取开关：事件构造时若有运行中事件循环，后台解析全部媒体段
# 并存入框架文件后端（ep: 资源），get_files / get_file 优先复用预取结果。
# 配置默认值，对应 ErisPulse.file.inbound_pin。
# 使用位置: Core/Event/wrapper.py -> Event._schedule_file_prefetch()。
DEFAULT_FILE_INBOUND_PIN: Final[bool] = False

# URL 方式上传时的下载超时（秒）。
# 使用位置: Core/file.py FileManager._acquire()。
# 修改影响: 慢速源站的单次下载等待上限。
FILE_DOWNLOAD_TIMEOUT_SECS: Final[float] = 30.0

# 分片上传会话存活上限（秒，自创建起算；过期会话惰性淘汰）。
# 使用位置: Core/file.py FileManager.frag_prepare / frag_transfer / frag_finish。
# 修改影响: 大文件慢速传输的会话保留窗口；过短会使长传输中途失效。
FILE_FRAG_SESSION_TTL_SECS: Final[float] = 3600.0

# 分片上传并发会话上限（超限淘汰最旧会话）。
# 使用位置: Core/file.py FileManager.frag_prepare。
# 修改影响: 分片上传的内存驻留上限（会话缓冲计入进程内存）。
FILE_FRAG_MAX_SESSIONS: Final[int] = 64

# ==============================================================================
# 存储连接失败重试与冷却
#
# 控制建池失败时的重试与快速失败行为（sql_base 建池快速失败与自动重连）。
# 使用位置: Core/Bases/sql_base.py -> _get_loop_resource()
# ==============================================================================

# 建池瞬时失败的指数退避重试次数。
# 修改影响: 数据库不可达时单次操作的最大重试次数。
STORAGE_POOL_CREATE_RETRIES: Final[int] = 3

# 建池重试的退避基数（秒），实际退避 = 基数 × 尝试序号。
# 修改影响: 每次重试的等待时长。
STORAGE_POOL_CREATE_BACKOFF_SECS: Final[float] = 1.5

# 重试耗尽后的冷却期（秒）：期间后续存储操作快速失败，冷却结束自动重连试探。
# 修改影响: 连接不可达时存储恢复探测的频率。
STORAGE_POOL_FAIL_COOLDOWN_SECS: Final[float] = 30.0

# aclose() 关闭其它事件循环（如同步桥接循环）上连接资源的等待超时（秒）。
# 使用位置: Core/Bases/sql_base.py -> aclose()。
# 修改影响: 调大→关闭时更久等待远端连接释放；调小→超时放弃（引用已解除，
#           连接留待 GC 兜底）。
STORAGE_CLOSE_OTHER_LOOP_TIMEOUT_SECS: Final[float] = 5.0

# 异步关停噪音折叠状态表的容量上限：超过即淘汰最旧条目，防超长驻留进程下无界增长。
# 使用位置: runtime/exceptions.py -> _fold_async_noise()。
# 修改影响: 调大→更多噪音键去重记忆；调小→极端噪音种类下折叠去重效果减弱。
EXCEPTION_NOISE_STATE_MAX_ENTRIES: Final[int] = 128

# 出站规则优先级阈值的默认值：在途规则数达到阈值后，后续同优先级规则
# 后写胜出（防规则堆积时行为不可预测）。
# 使用位置: Core/Bases/send_rules.py -> SendRuleGate._threshold 类属性默认
# 值（可被 rules["priority_threshold"] 配置覆写）。
SEND_RULE_PRIORITY_THRESHOLD: Final[int] = 64

# ==============================================================================
# 适配器通信模式基类（PollingAdapter / WebhookAdapter）
#
# 控制半成品基类的轮询退避与回调路由路径。
# 使用位置: Core/Bases/adapter_patterns.py
# ==============================================================================

# PollingAdapter 轮询循环拉取失败后的指数退避基数（秒）。
# 每次失败等待 等待时长×2（1s → 2s → 4s...），成功后归零重计。
# 修改影响: 平台 API 不可用时的轮询重试频率。
POLLING_ADAPTER_BACKOFF_BASE_SECS: Final[float] = 1.0

# PollingAdapter 轮询退避的等待上限（秒）。
# 修改影响: 平台长时间不可用时的最大重试间隔。
POLLING_ADAPTER_BACKOFF_MAX_SECS: Final[float] = 60.0

# WebhookAdapter 在平台命名空间下注册回调路由的路径段（最终完整路径为
# ``/{平台名}/webhook``，与 WS 模板的 ``/{平台名}/ws`` 同一约定）。
# 修改影响: 平台侧配置回调地址时需要同步变更。
WEBHOOK_ADAPTER_PATH_PREFIX: Final[str] = "/webhook"

# AccountAdapter 账户连接任务退出后的重连等待基数（秒）。
# 连续失败按 基数×2 递增（1s → 2s → 4s...），连接保持超过稳定阈值后归零重计。
# 使用位置: Core/Bases/adapter_patterns.py -> AccountAdapter._supervise_account
# 修改影响: 平台断线或鉴权失败时的账户重连频率。
ACCOUNT_ADAPTER_RECONNECT_BASE_SECS: Final[float] = 1.0

# AccountAdapter 账户重连等待的上限（秒）。
# 使用位置: Core/Bases/adapter_patterns.py -> AccountAdapter._supervise_account
# 修改影响: 平台长时间不可用时的最大重连间隔。
ACCOUNT_ADAPTER_RECONNECT_MAX_SECS: Final[float] = 60.0

# AccountAdapter 判定连接「稳定」的持续时长（秒）：连接保持超过该时长后
# 退出，重连退避归零。
# 使用位置: Core/Bases/adapter_patterns.py -> AccountAdapter._supervise_account
# 修改影响: 调小后频繁但规律的断线（如服务端定时重置连接）不再累积退避。
ACCOUNT_ADAPTER_STABLE_SECS: Final[float] = 30.0

# AccountAdapter 关闭时等待各账户任务退出的时长（秒），超时后放弃等待继续收尾。
# 使用位置: Core/Bases/adapter_patterns.py -> AccountAdapter.shutdown
ACCOUNT_ADAPTER_SHUTDOWN_JOIN_TIMEOUT_SECS: Final[float] = 5.0

# ==============================================================================
# 路由限流
#
# 控制路由限流（rate-limit）的默认参数。
# 使用位置: Core/router.py -> _parse_rate_limit()
# ==============================================================================

# 默认限流时间窗口（秒）。
# 修改影响: 限流计数器的统计周期。
DEFAULT_RATE_LIMIT_WINDOW_SECS: Final[int] = 60

# 默认限流窗口内最大请求数。
# 修改影响: 触发 429 响应的阈值。
DEFAULT_RATE_LIMIT_MAX_REQUESTS: Final[int] = 10

# 未指定 HTTP 方法时的默认值。
# 使用位置: Core/router.py -> register_http()
# 修改影响: 路由注册时的默认 HTTP 方法。
DEFAULT_HTTP_METHODS: Final[list] = ["POST"]

# WebSocket 路由是否默认自动接受连接。
# 使用位置: Core/router.py -> register_websocket(), _register_ws_endpoint(), _ws_decorate()
# 修改影响: 设为 False 则需在 handler 中手动 accept。
DEFAULT_WS_AUTO_ACCEPT: Final[bool] = True

# ==============================================================================
# CORS 中间件
#
# 控制跨域资源共享的默认策略。
# 使用位置: Core/router.py -> setup_cors(), _apply_config()
# ==============================================================================

# 默认允许的来源、方法、头。
# 修改影响: 未显式配置 CORS 时的跨域访问策略。["*"] 表示允许所有。
DEFAULT_CORS_ORIGINS: Final[list] = ["*"]
DEFAULT_CORS_METHODS: Final[list] = ["*"]
DEFAULT_CORS_HEADERS: Final[list] = ["*"]

# CORS 预检请求的缓存时间（秒）。
# 修改影响: 浏览器缓存 OPTIONS 响应的时长。设大减少预检请求，设小 CORS 变更更快生效。
DEFAULT_CORS_MAX_AGE_SECS: Final[int] = 600

# ==============================================================================
# 安全响应头
#
# 控制 HTTP 响应的默认安全头。
# 使用位置: Core/router.py -> setup_security_headers()
# ==============================================================================

# 默认安全头字典。
# 修改影响: 所有 HTTP 响应携带的安全头。可被 setup_security_headers(headers=...) 合并覆盖。
DEFAULT_SECURITY_HEADERS: Final[dict] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-XSS-Protection": "1; mode=block",
}

# ==============================================================================
# WebSocket 关闭码
#
# RFC 6455 标准关闭码，用于 WebSocket 异常断开。
# 使用位置: Core/router.py -> websocket_endpoint(), _global_ws_handler()
# ==============================================================================

# 1008: 策略违规（如认证失败、路径非法）。
# 修改影响: 客户端收到此关闭码时的错误处理逻辑。
WS_CLOSE_POLICY_VIOLATION: Final[int] = 1008

# 1011: 服务器内部错误。
# 修改影响: 客户端收到此关闭码时的重连策略。
WS_CLOSE_INTERNAL_ERROR: Final[int] = 1011

# ==============================================================================
# 网络地址常量
#
# 用于 URL 显示格式化和本地 IP 发现。
# 使用位置: Core/router.py -> _format_url_for_display(), _discover_local_ips()
# ==============================================================================

# 通配符地址（监听所有网卡）。
WILDCARD_IPV4: Final[str] = "0.0.0.0"
WILDCARD_IPV6: Final[str] = "[::]"

# 当无法发现本地 IP 时的回退地址。
# 修改影响: 控制台显示的局域网访问地址。
FALLBACK_IPV4: Final[str] = "127.0.0.1"
FALLBACK_IPV6_HOST: Final[str] = "localhost"

# ==============================================================================
# 生命周期管理
#
# 控制框架初始化/反初始化的计时和事件来源标识。
# 使用位置: sdk.py -> init(), uninit()
#            Core/lifecycle.py -> submit_event()
# ==============================================================================

# 事件默认来源标识符。
# 修改影响: lifecycle.submit_event() 的 source 默认值。影响事件溯源。
DEFAULT_EVENT_SOURCE: Final[str] = "ErisPulse"

# 生命周期事件名（2.8.0 新增事件的发射点/STANDARD_EVENTS/测试共用）。
# 使用位置: 各发射点（Core/Bases/sql_base.py、Core/client.py、Core/module.py、
#           Core/i18n/__init__.py、sdk.py）+ LifecycleManager.STANDARD_EVENTS 登记 +
#           tests/unit/test_unit_storage_failover.py 注册断言。
# 修改影响: 事件名是对外契约，变更会静默破坏外部监听者——发射点常量化后
#           改名只需动这里，但仍需同步文档（advanced/lifecycle.md）。
EVENT_CORE_INIT_STAGE: Final[str] = "core.init.stage"
EVENT_MODULE_RELOAD: Final[str] = "module.reload"
EVENT_MODULE_ROLLBACK: Final[str] = "module.rollback"
EVENT_ADAPTER_RELOAD: Final[str] = "adapter.reload"
EVENT_ADAPTER_ROLLBACK: Final[str] = "adapter.rollback"
EVENT_STORAGE_READY: Final[str] = "storage.ready"
EVENT_STORAGE_UNREACHABLE: Final[str] = "storage.unreachable"
EVENT_STORAGE_RECOVERED: Final[str] = "storage.recovered"
EVENT_CLIENT_REQUEST_SUCCESS: Final[str] = "client.request.success"
EVENT_CLIENT_REQUEST_FAILED: Final[str] = "client.request.failed"
EVENT_CLIENT_WS_CONNECT: Final[str] = "client.ws.connect"
EVENT_I18N_LANGUAGE_CHANGED: Final[str] = "i18n.language.changed"

# 中间件事件否决钩子（2.9.0 新增）：中间件显式返回 False 丢弃事件时发射，
# data 携带 middleware（中间件名）/ platform / event_type / detail_type / event（完整事件载荷）。
# 使用位置: Core/adapter.py -> _emit_dispatch() 中间件链。
# 修改影响: 事件名是对外契约，变更会静默破坏外部监听者——仍需同步文档（advanced/lifecycle.md）。
EVENT_ADAPTER_EVENT_BLOCKED: Final[str] = "adapter.event.blocked"

# 影子 whl 摄取限制：文件本体 / 解包总大小 / 解包条目（zip 炸弹防护）。
# 使用位置: Core/shadow.py -> ShadowManager.ingest_whl()
# 修改影响: 放宽会增大解包内存与磁盘占用，收紧会拒绝大体积合法 whl。
SHADOW_WHL_MAX_BYTES: Final[int] = 50 * 1024 * 1024
SHADOW_EXTRACT_MAX_BYTES: Final[int] = 200 * 1024 * 1024
SHADOW_EXTRACT_MAX_ENTRIES: Final[int] = 2000

# 影子「转正并持久化」单次 pip 安装的超时（秒）。
# 使用位置: Core/shadow.py -> ShadowManager._run_pip_persist()
# 修改影响: 设大容忍慢网络下载，设小加速失败暴露。
SHADOW_PIP_TIMEOUT_SECS: Final[int] = 300

# 影子「转正并持久化」的任务状态保留条数上限（内存环形，超出丢弃最旧）。
# 使用位置: Core/shadow.py -> ShadowManager.persist_status()
SHADOW_PERSIST_TASKS_MAX: Final[int] = 100

# 连接池生命周期事件（2.10.0 新增）：连接登记/注销/加入分组/移出分组时发射。
# 使用位置: Core/connections.py -> register(), unregister(), assign(), dismiss()（连接侧
#           join_group/leave_group 亦经 assign/dismiss 路径）。
# 修改影响: 事件名是对外契约，变更会静默破坏外部监听者——需同步文档
#           （advanced/lifecycle.md 与 advanced/connections.md）。
EVENT_CONNECTION_REGISTERED: Final[str] = "connection.registered"
EVENT_CONNECTION_UNREGISTERED: Final[str] = "connection.unregistered"
EVENT_CONNECTION_GROUP_JOINED: Final[str] = "connection.group.joined"
EVENT_CONNECTION_GROUP_LEFT: Final[str] = "connection.group.left"

# 反初始化时等待事件处理完成的缓冲时间（秒）。
# 修改影响: 设大确保异步事件处理完成，设小加速关闭流程。过小可能丢失事件。
UNINIT_SETTLE_DELAY_SECS: Final[float] = 0.1

# 硬重启调度前的缓冲时间（秒）：让"重启中"的响应先送达再退出进程。
# 使用位置: sdk.py -> hard_restart() 的 _do_hard_restart()。
# 修改影响: 设大→硬重启响应更可靠但退出更慢；设小→响应可能来不及发出。
SDK_HARD_RESTART_SETTLE_DELAY_SECS: Final[float] = 0.5

# 优雅关闭总超时时间（秒），超过此时间未完成则强制终止。
# 用于防止模块 on_unload() 卡死阻塞 Docker/容器重启。
# 0 表示不设超时（无限等待）。
# 修改影响: 设小可能导致模块 on_unload 被强制中断。设大可能导致容器关闭超时。
DEFAULT_UNINIT_TIMEOUT_SECS: Final[int] = 30

# 生命周期计时器名称（用于性能分析）。
# 修改影响: 生命周期事件中的计时器标识。仅影响日志和 WebUI 显示。
LIFECYCLE_TIMER_CORE_INIT: Final[str] = "core.init"
LIFECYCLE_TIMER_CORE_UNINIT: Final[str] = "core.uninit"

# ==============================================================================
# 命令系统默认值
#
# 控制命令解析和匹配的行为。
# 使用位置: Core/Event/command.py -> CommandHandler.__init__()
#            runtime/frame_config.py -> DEFAULT_ERISPULSE_CONFIG
# ==============================================================================

# 命令前缀字符。
# 配置默认值，可被 ErisPulse.event.command.prefix 覆盖。
# 修改影响: 用户触发命令的前缀。例如 "/" -> /help, "!" -> !help。
DEFAULT_COMMAND_PREFIX: Final[str] = "/"

# 命令是否区分大小写。
# 配置默认值，可被 ErisPulse.event.command.case_sensitive 覆盖。
# 修改影响: True 时 /Help 和 /help 是不同命令，False 时不区分。
DEFAULT_COMMAND_CASE_SENSITIVE: Final[bool] = True

# 是否允许前缀和命令名之间有空格。
# 配置默认值。True 时 "/ help" 等同于 "/help"。
DEFAULT_COMMAND_ALLOW_SPACE_PREFIX: Final[bool] = False

# 群聊中是否必须 @机器人 才触发命令。
# 配置默认值。True 时群消息中 /help 需要 @Bot /help 才生效，私聊不受影响。
DEFAULT_COMMAND_MUST_AT_BOT: Final[bool] = False

# 群聊中消息以点名其它账户开头时是否不匹配命令。
# 配置默认值，可被 ErisPulse.event.command.ignore_other_mentions 覆盖。
# 修改影响: True 时 "@他人 /help" 形态（消息以 @ 开头且被点名的不是本账户）的
# 消息不匹配命令；点名本账户、命令文本之后的参数形态 @（如 "/ban @某人"）、
# 未点名、广播式 @（mention 段无 user_id）照常匹配，私聊不受影响。
DEFAULT_COMMAND_IGNORE_OTHER_MENTIONS: Final[bool] = True

# 命令命中后是否阻断向低优先级处理器（如 on_message）传播。
# 配置默认值，可被 ErisPulse.event.command.block 覆盖。
# 使用位置: Core/Event/command.py 命令命中认领处（mark_processed 的 stop 参数）。
# 修改影响: False 时命中命令的消息仍会被低优先级观察者（日志/审计）看到；
# 注意认领（claim）不受此开关影响——命中命令永远不会被消息处理器重复消费。
DEFAULT_COMMAND_BLOCK: Final[bool] = True

# wait_reply 命中用户回复后是否阻断向低优先级处理器传播。
# 配置默认值，可被 ErisPulse.event.wait_reply.block 覆盖。
# 使用位置: Core/Event/interaction.py 回复命中认领处（mark_processed 的 stop 参数）。
# 修改影响: False 时被等待方消费的回复仍会被低优先级观察者看到；认领不受影响。
DEFAULT_WAIT_REPLY_BLOCK: Final[bool] = True

# wait_reply 等待期间是否跳过命令匹配（cmdpass=True 时等待吞掉一切文本）。
# 交互式对话机制原本未考虑命令交互——等待期间 /cancel 这类命令永远无法
# 命中；默认 False 补全该能力：命中已注册命令的消息放行给命令分发器执行
# （等待继续挂起，命令执行完用户仍可继续回复）。需要"等待吞一切"旧行为的
# 场景可配置 ErisPulse.event.wait_reply.cmdpass = true；单次等待可用
# wait_reply(cmdpass=...) 三态覆盖（None=跟随全局）。
# 使用位置: Core/Event/interaction.py -> resolve() 命令穿透判定。
DEFAULT_WAIT_REPLY_CMDPASS: Final[bool] = False

# activate_on 懒激活失败后的重试冷却期（秒）。
# 失败后保留触发器 stub，冷却期内重复触发短路返回（避免每次事件都重复
# 尝试失败的初始化），冷却结束后再次触发自动重试——补全失败后的恢复路径。
# 使用位置: loaders/module.py -> LazyModule._activate()。
ACTIVATE_RETRY_COOLDOWN_SECS: Final[float] = 30.0

# 是否忽略自身发送的消息。
# 配置默认值。设为 False 会导致命令系统处理自己发出的消息（通常不期望）。
DEFAULT_MESSAGE_IGNORE_SELF: Final[bool] = True

# duration 类型支持的单位 → 秒权重（单位大小写不敏感；组合形式如 1h30m 逐段累加）。
# 修改影响: <timeout:duration> / [timeout:duration=30s] 可解析的单位集合；
#           命令治理（cooldown=，2.9 后续特性）声明复用同一时长语法，改动需同步评估。
COMMAND_ARG_DURATION_UNITS: Final[dict] = {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}

# 命令治理 / 处理器节流共用的键粒度白名单。
# 使用位置: Core/Event/command.py（cooldown_key= / rate_limit_key=）与
# Core/Event/throttle.py（throttle_key=）；修改影响三者的注册期校验
GOVERNANCE_KEY_KINDS: Final[frozenset] = frozenset({"user", "session", "global"})

# 命令治理 / 处理器节流状态表的单表容量上限：超过后机会式清扫已失效条目
# （冷却过期、限流窗口清空、配额周期切换、节流间隔已过），防止 7x24 常驻
# 进程下状态表随 用户数x时间 无界增长。
# 使用位置: Core/Event/governance.py（GovernanceGate._maybe_sweep 及各 check_*）
#           Core/Event/throttle.py（节流条件闭包内的 _last_pass 清扫）。
# 修改影响: 调大→更多内存驻留；调小→清扫更频繁，过小可能导致边沿回复
#           （*_reply=）在极端容量压力下重复触发一次。
GOVERNANCE_STATE_MAX_ENTRIES: Final[int] = 4096

# 用量配额（usage_limit=）持久化的存储键前缀。完整键为
# f"{GOVERNANCE_USAGE_KEY_PREFIX}{chr(0)}{键粒度标识}"，NUL 分隔。
# 使用位置: Core/Event/governance.py（usage 配额读写两处）。
# 修改影响: 变更后旧计数键不再被读取（存量配额清零重新计数）。
GOVERNANCE_USAGE_KEY_PREFIX: Final[str] = "erispulse.usage"

# 用量配额持久化读/写兜底的 wait_for 超时（秒）：存储桥接 loop 不可用
# （如裸 asyncio.run 测试场景）时限时回退内存计数，避免分发路径卡死。
# 使用位置: Core/Event/governance.py（usage 配额 aget / aset 两处）。
# 修改影响: 调大→存储异常时命令分发最多多等该时长；调小→更容易降级内存计数。
GOVERNANCE_USAGE_STORAGE_TIMEOUT_SECS: Final[float] = 1.0

# ==============================================================================
# 事件处理器默认值
#
# 控制事件处理器注册和等待回复的默认参数。
# 使用位置: Core/Event/base.py -> BaseEventHandler.register(), __call__()
#            Core/Event/command.py -> wait_reply()
#            Core/Event/wrapper.py -> Event 多个等待方法
# ==============================================================================

# 处理器默认优先级（数值越大越先执行）。
# 修改影响: 未指定 priority 的处理器的执行顺序。
DEFAULT_HANDLER_PRIORITY: Final[int] = 0

# 命令分发器优先级（远高于默认值，确保命令在消息处理器之前执行）。
# 修改影响: 命令 /xxx 总是优先于 on_message / on_group_message 等处理器触发。
DEFAULT_COMMAND_DISPATCHER_PRIORITY: Final[int] = 100

# 事件驱动懒激活（activate_on）stub 处理器优先级：极低，确保它在同类事件的所有普通处理器之后运行。
# 这样外层 _process_event 的分组循环在 stub 之前已按优先级处理完其它处理器，
# 激活期间注册的真实处理器不会被外层循环二次处理（已验证 groupby 迭代语义）。
# 修改影响: 使用 activate_on 的模块的激活时机——数值越小，真实处理器越先于 stub 被处理。
ACTIVATION_STUB_PRIORITY: Final[int] = -1_000_000_000

# 等待用户回复的默认超时时间（秒）。
# 使用位置: command.wait_reply(), Event.wait_reply(), Event.wait_for() 等 8 处。
# 修改影响: 所有等待用户交互的默认超时。设大用户有更多反应时间，设小释放资源更快。
DEFAULT_WAIT_TIMEOUT_SECS: Final[float] = 60.0

# 等待回复时的默认最大重试次数。
# 使用位置: Core/Event/wrapper.py -> Conversation 字段重试。
# 修改影响: 验证器拒绝回复后的重试次数。
DEFAULT_MAX_RETRIES: Final[int] = 3

# 交互会话互斥租约（InteractionLease）的默认存活时间（秒）。
# 使用位置: Core/Event/interaction.py -> InteractionManager.acquire()
# 修改影响: acquire() 未显式传 ttl 时租约自动过期的时长。过期后其他模块可再次 acquire。
DEFAULT_INTERACTION_LEASE_TTL_SECS: Final[float] = 3600.0

# 对话检查点（Conversation 自动存档）的默认过期时间（秒）。
# 使用位置: Core/Event/wrapper.py -> Conversation.save()/resume()
# 修改影响: 重启恢复时超过该时长的检查点被视为过期丢弃。可通过
# ErisPulse.interaction.checkpoint_ttl 配置覆盖。
DEFAULT_INTERACTION_CHECKPOINT_TTL_SECS: Final[float] = 86400.0

# 过期对话检查点主动清理的周期（秒）。
# 使用位置: Core/Event/conversation.py -> _checkpoint_gc_loop()（惰性启动的周期任务，
# wrapper.py re-export 保持既有导入路径）。
# 修改影响: 补全"仅在 resume 时惰性清理"的缺口——长期未恢复的过期存档
# 按该周期被主动删除，不再永久驻留存储。
CONVERSATION_CHECKPOINT_GC_INTERVAL_SECS: Final[float] = 3600.0

# 过期对话检查点 GC 周期任务在框架后台任务表中的 owner 名。
# 使用位置: Core/Event/conversation.py -> _start_checkpoint_gc()（经
# runtime.tasks.spawn_background 调度，uninit 兜底可取消）。
# 修改影响: 独立命名避免落在分发期 owner 上下文上被模块卸载误杀；
# 变更后仅影响任务登记键，无持久化语义。
CONVERSATION_CHECKPOINT_GC_OWNER: Final[str] = "ErisPulse.conversation_gc"

# ==============================================================================
# 会话收件箱（transcript）
# ==============================================================================

# 会话收件箱的存储表名。
# 使用位置: Core/transcript.py
# 修改影响: 变更后旧表数据不再被读取（需手动迁移）。
TRANSCRIPT_TABLE: Final[str] = "transcript"

# 会话收件箱是否默认启用。
# 使用位置: Core/transcript.py
# 修改影响: 关闭后入站/出站消息不再自动记录。可通过 ErisPulse.transcript.enabled 覆盖。
DEFAULT_TRANSCRIPT_ENABLED: Final[bool] = True

# 每会话保留的最大消息条数。
# 使用位置: Core/transcript.py -> retention
# 修改影响: 单会话收件箱的内存/存储占用上限。可通过 ErisPulse.transcript.max_per_session 覆盖。
DEFAULT_TRANSCRIPT_MAX_PER_SESSION: Final[int] = 50

# 会话收件箱全局过期时间（小时）。
# 使用位置: Core/transcript.py -> retention
# 修改影响: 超过时长的消息记录在惰性清理时删除。可通过 ErisPulse.transcript.ttl_hours 覆盖。
DEFAULT_TRANSCRIPT_TTL_HOURS: Final[float] = 168.0

# 入站 bot 回声消息（self.user_id == user_id）的记录模式。
# 使用位置: Core/transcript.py -> self_echo（Core/adapter.py 入站记录点消费）
# 修改影响: "bot"=记 role="bot"+meta.self_echo（默认）；"skip"=不记录；"user"=记 role="user"（旧行为）。
#           可通过 ErisPulse.transcript.self_echo 覆盖。
DEFAULT_TRANSCRIPT_SELF_ECHO: Final[str] = "bot"

# 会话收件箱批量落盘的单批最大行数：缓冲达到该条数时 flusher 立即提交一个事务。
# 使用位置: Core/transcript.py -> _take_batch / _flush_loop
# 修改影响: 调大 → 单事务写放大更小，但两次落盘间隔内硬崩溃可能丢失更多记录。
TRANSCRIPT_FLUSH_MAX_BATCH: Final[int] = 64

# 会话收件箱批量落盘的刷盘间隔（秒）：后台 flusher 的周期，也是正常追加到落盘的最大延迟。
# 使用位置: Core/transcript.py -> _flush_loop
# 修改影响: 调大 → 每消息摊销写成本更低，但硬崩溃时的丢失时间窗变长。
TRANSCRIPT_FLUSH_INTERVAL_SECS: Final[float] = 1.0

# 会话收件箱内存缓冲的积压上限（行）：存储不可用期间超出即淘汰最旧行，为内存兜底。
# 使用位置: Core/transcript.py -> append
# 修改影响: 调大 → 存储恢复后可回补更多记录，但积压期内存占用更高。
TRANSCRIPT_BUFFER_MAX_ROWS: Final[int] = 4096

# 会话收件箱退出兜底刷盘的看门狗上限（秒）。
# 使用位置: Core/transcript.py -> _flush_on_exit（atexit）
# 修改影响: 解释器收尾阶段存储桥无法调度时（自由线程构建），超时放弃刷盘以保证进程退出；
#           调大 → 退出兜底更执着但极端场景退出延迟变长。
TRANSCRIPT_EXIT_FLUSH_TIMEOUT_SECS: Final[float] = 5.0

# 出站消息（message.sent）归档 meta 的字段白名单：仅这些 send_ctx 键入库，
# 未来 send_ctx 新增字段不会无感写入收件箱（保持表结构与归因语义稳定）。
# 使用位置: Core/transcript.py -> _on_message_sent()
# 修改影响: 增删键直接决定出站记录的 meta 内容；module 键标识发送归属模块。
#           出站原生消息段（meta.message）待文件资源模型批次随 send_ctx 一并设计。
TRANSCRIPT_OUTBOUND_META_KEYS: Final[tuple[str, ...]] = (
    "platform",
    "method",
    "detail_type",
    "target_id",
    "bot_id",
    "trace_id",
    "preview",
    "module",
)

# 入站原生消息段（transcript meta.message）序列化后的最大字符数。
# 使用位置: Core/transcript.py -> _bound_segments（Core/adapter.py 入站记录点消费）。
# 修改影响: 超限时段列表先去掉文本段（全文在 text 列）、再自尾部丢弃至达标；
#           调大 → 媒体引用保留更全，但含媒体消息的单行体积变大。
TRANSCRIPT_MESSAGE_MAX_CHARS: Final[int] = 4000

# ==============================================================================
# 事件台账（records）：API 调用 / 入站非消息事件 / 连接状态的统一落库
# ==============================================================================

# 事件台账的存储表名。
# 使用位置: Core/records.py
# 修改影响: 变更后旧表数据不再被读取（需手动迁移）。
RECORDS_TABLE: Final[str] = "records"

# 事件台账是否默认启用。
# 使用位置: Core/records.py
# 修改影响: 关闭后 api / connection / 入站事件均不落库。可通过 ErisPulse.records.enabled 覆盖。
DEFAULT_RECORDS_ENABLED: Final[bool] = True

# API 调用（api.call）是否落库。
# 使用位置: Core/records.py -> api.call 消费端
# 修改影响: 可通过 ErisPulse.records.api 覆盖。
DEFAULT_RECORDS_API: Final[bool] = True

# 连接状态（适配器 / Bot 上下线、WebSocket 连接断开）是否落库。
# 使用位置: Core/records.py -> connection 消费端
# 修改影响: 可通过 ErisPulse.records.connection 覆盖。
DEFAULT_RECORDS_CONNECTION: Final[bool] = True

# 入站非消息事件（notice / request 等）是否落库。
# 使用位置: Core/records.py -> 事件消费端
# 修改影响: 消息类事件不在此归档（属会话收件箱）；可通过 ErisPulse.records.events 覆盖。
DEFAULT_RECORDS_EVENTS: Final[bool] = True

# meta 心跳类入站事件（心跳 / 元事件）是否落库。默认关闭：量级大且无排障价值。
# 使用位置: Core/records.py -> 事件消费端
# 修改影响: 可通过 ErisPulse.records.meta_events 覆盖。
DEFAULT_RECORDS_META_EVENTS: Final[bool] = False

# 事件台账全表保留的最大行数（保留最新）。0 = 不按条数裁剪（仍受 TTL 约束）。
# 使用位置: Core/records.py -> retention
# 修改影响: 台账磁盘占用上限。可通过 ErisPulse.records.max_rows 覆盖。
DEFAULT_RECORDS_MAX_ROWS: Final[int] = 5000

# 事件台账全局过期时间（小时），惰性清理。0 = 永不过期（仅按条数裁剪）。
# 使用位置: Core/records.py -> retention
# 修改影响: 可通过 ErisPulse.records.ttl_hours 覆盖。
DEFAULT_RECORDS_TTL_HOURS: Final[float] = 72.0

# 事件台账批量落盘的单批最大行数。
# 使用位置: Core/records.py -> _take_batch / _flush_loop
# 修改影响: 与 TRANSCRIPT_FLUSH_MAX_BATCH 同语义。
RECORDS_FLUSH_MAX_BATCH: Final[int] = 64

# 事件台账批量落盘的刷盘间隔（秒）。
# 使用位置: Core/records.py -> _flush_loop
# 修改影响: 与 TRANSCRIPT_FLUSH_INTERVAL_SECS 同语义。
RECORDS_FLUSH_INTERVAL_SECS: Final[float] = 1.0

# 事件台账内存缓冲的积压上限（行）。
# 使用位置: Core/records.py -> record
# 修改影响: 与 TRANSCRIPT_BUFFER_MAX_ROWS 同语义。
RECORDS_BUFFER_MAX_ROWS: Final[int] = 4096

# 事件台账退出兜底刷盘的看门狗上限（秒）。
# 使用位置: Core/records.py -> _flush_on_exit
# 修改影响: 与 TRANSCRIPT_EXIT_FLUSH_TIMEOUT_SECS 同语义。
RECORDS_EXIT_FLUSH_TIMEOUT_SECS: Final[float] = 5.0

# 事件台账后台刷盘任务的归属 owner。
# 使用位置: Core/records.py -> _ensure_flusher / Core/constants.py -> FRAMEWORK_OWNERS
# 修改影响: 归属审计将其识别为框架自有 owner（不计孤儿泄漏）。
RECORDS_OWNER: Final[str] = "records"

# 事件台账保留裁剪的触发间隔：每 N 行落盘触发一次全表裁剪。
# 使用位置: Core/records.py -> _flush_async
# 修改影响: 与 TRANSCRIPT_RETENTION_INTERVAL 同语义。
RECORDS_RETENTION_INTERVAL: Final[int] = 32

# api.call 归档的参数摘要：单值最大字符数（超出截断）。
# 使用位置: Core/Bases/api_dsl.py -> api.call 载荷构造
# 修改影响: 调大 → 排障信息更全，但落库体积与敏感面变大。
RECORDS_PARAM_MAX_CHARS: Final[int] = 120

# api.call 归档的参数摘要：最多收录的参数个数。
# 使用位置: Core/Bases/api_dsl.py -> api.call 载荷构造
# 修改影响: 与 RECORDS_PARAM_MAX_CHARS 共同约束单条记录体积。
RECORDS_PARAM_MAX_COUNT: Final[int] = 8

# 事件台账 detail JSON 的最大字符数（超出整体截断，追加截断标记）。
# 使用位置: Core/records.py -> record / _flush_async
# 修改影响: 单条记录 detail 体积上限。
RECORDS_DETAIL_MAX_CHARS: Final[int] = 2000

# 入站事件归档时 alt 文本 / 详情文本的最大保留字符数。
# 使用位置: Core/records.py -> 事件消费端
# 修改影响: 消息正文全文在会话收件箱，台账只留有界摘要。
RECORDS_EVENT_TEXT_MAX_CHARS: Final[int] = 500

# 入站事件归档的 meta 字段摘要：最多收录的事件体键数（脱敏后取前 N 个）。
# 使用位置: Core/records.py -> 事件消费端
# 修改影响: 约束非消息事件 detail 的体积。
RECORDS_EVENT_FIELDS_MAX_COUNT: Final[int] = 8

# 公共卸载入口（module/adapter 的 unload()）限时等待热重载互斥锁的上限（秒）。
# 使用位置: Core/module.py -> ModuleManager.unload()；Core/adapter.py ->
# AdapterManager.unload()（经 runtime/reload_ops.run_reload_exclusive_bounded）。
# 修改影响: 调大 → 外部卸载更倾向与进行中的重载完全串行，但重载长时间卡死时
#           调用方等待更久；调小 → 极端场景更早降级为直接执行（回到无锁行为）。
UNLOAD_LOCK_WAIT_TIMEOUT_SECS: Final[float] = 30.0


# 模块间调用（module.call）的默认超时（秒）。
# 使用位置: Core/module.py -> ModuleManager.call()
# 修改影响: 调用目标方法未在时限内返回时抛出 ModuleCallTimeoutError。
DEFAULT_MODULE_CALL_TIMEOUT_SECS: Final[float] = 30.0

# module.call() 的 timeout 参数"未传"哨兵：区分"未传（取默认超时）"与
# "显式传 None（不限时）"。
# 使用位置: Core/module.py -> ModuleManager.call()
# 修改影响: 仅作为默认值比较对象，不对外暴露语义。
MODULE_CALL_TIMEOUT_UNSET: Final[Any] = object()

# 事件幂等去重的 LRU 容量（记录最近 N 个已分发事件的 id）。
# 使用位置: Core/adapter.py -> AdapterManager._is_duplicate_event()
# 修改影响: 平台重连重推同 id 事件的去重窗口——容量越大可回溯越久，内存占用略增。
DEFAULT_EVENT_DEDUPE_CAPACITY: Final[int] = 4096

# 事件幂等去重记录的存活时间（秒）：同一 (平台, Bot, 事件 id) 在窗口内再次到达
# 视为重推而丢弃，超过窗口后同 id 事件重新分发（平台回收事件 id / 时钟回拨场景）。
# 使用位置: Core/adapter.py -> AdapterManager._is_duplicate_event()
# 修改影响: 调大→更长的重推去重窗口；调小→重连较慢时重推事件可能重复分发。
DEFAULT_EVENT_DEDUPE_TTL_SECS: Final[float] = 600.0

# 事件幂等去重开关默认值（ErisPulse.framework.event_dedupe）。
# 使用位置: Core/adapter.py -> _dedupe_enabled()；runtime/frame_config.py 声明默认。
# 修改影响: 关闭后连接重推的重复事件会重复分发（模块需自行处理重放）。
DEFAULT_EVENT_DEDUPE_ENABLED: Final[bool] = True

# 跨账户重复受理关联（cross-account receipt）的判定窗口（秒）：
# 同平台 + 同会话 + 同发送者 + 同 alt_message 内容在窗口内再次到达（无论经哪个
# self_id）视为同一物理消息的重复受理。
# 使用位置: Core/adapter.py -> AdapterManager._cross_receipt_check()
# 修改影响: 调大→更长的重复判定窗口（更少漏判，误吞同内容连发的风险略增）；
# 调小→反之。
DEFAULT_CROSS_RECEIPT_WINDOW_SECS: Final[float] = 3.0

# 跨账户重复受理关联的 LRU 容量（记录最近 N 个首受理消息的内容键）。
# 使用位置: Core/adapter.py -> AdapterManager._cross_receipt_check()
# 修改影响: 容量越大可回溯越久（洪峰下不易被挤出），内存占用略增。
DEFAULT_CROSS_RECEIPT_CAPACITY: Final[int] = 512

# 跨账户重复受理的默认策略：off（不关联）/ mark（后续副本注入 multi_receipt
# 字段后照常分发）/ drop（后续副本直接丢弃）。
# 使用位置: Core/adapter.py -> AdapterManager._cross_receipt_check()；
# 配置键 ErisPulse.framework.cross_account_policy。
# 修改影响: 改为 mark/drop 即全局默认启用关联（当前默认 off 保持既有行为）。
DEFAULT_CROSS_RECEIPT_POLICY: Final[str] = "off"

# 文本匹配正则编译的 LRU 缓存容量（pattern/regex → 编译结果）。
# 使用位置: Core/text_match.py -> _compile_regex() 装饰器。
# 修改影响: 调大→更多正则驻留缓存（重复编译更少）；调小→冷 pattern 反复重编译。
TEXT_MATCH_CACHE_SIZE: Final[int] = 1024

# 作用域判定缓存的默认容量（模块/身份/出站三维判定结果 LRU）。
# 使用位置: Core/scope.py -> ScopeManager（DEFAULT_CACHE_SIZE 的唯一真相源）。
# 修改影响: 调大→判定缓存命中率更高（内存略增）；调小→更频繁重算作用域判定。
SCOPE_DEFAULT_CACHE_SIZE: Final[int] = 1024

# 单会话同时挂起的 remind 定时器上限。
# 使用位置: Core/Event/interaction.py -> InteractionManager.add_reminder()
# 修改影响: 超出上限的新 remind 被拒绝（返回取消句柄为 None），防止定时器滥用。
DEFAULT_MAX_SESSION_REMINDERS: Final[int] = 5

# 事件处理器执行耗时警告阈值（秒）。
# 使用位置: Core/adapter.py -> emit() 中的 handler 执行监控；Core/Event/base.py
#           -> 处理器看门狗与慢日志；Core/lifecycle.py -> 生命周期钩子慢日志。
# 修改影响: 当单个处理器执行超过此时间时记录 WARNING 日志。
# 配置项: framework.handler_slow_threshold（运行时可覆盖本默认值）。
# 默认从 1.0 调至 10.0：AI 模块的单次 LLM 往返常达 5~30s，1s 阈值在多群洪峰下
# 产生纯噪声刷屏；10s 以上基本只剩真正的阻塞与卡死。
HANDLER_SLOW_THRESHOLD_SECS: Final[float] = 10.0

# 平台标识的回退值。
# 当事件数据缺少 platform 字段时使用。
# 修改影响: 日志和事件处理中的平台标识显示。
UNKNOWN_PLATFORM: Final[str] = "unknown"

# ==============================================================================
# OneBot12 事件类型
#
# OB12 标准事件的 type 字段值。
# 使用位置: Core/Event/base.py, message.py, notice.py, request.py, meta.py
#            Core/Event/wrapper.py -> Event.is_message() 等类型判断方法
# ==============================================================================

# 消息事件（私聊、群聊等用户消息）。
EVENT_TYPE_MESSAGE: Final[str] = "message"

# 通知事件（好友变动、群成员变动等系统通知）。
EVENT_TYPE_NOTICE: Final[str] = "notice"

# 请求事件（好友请求、群邀请等需要确认的事件）。
EVENT_TYPE_REQUEST: Final[str] = "request"

# 元事件（连接、断开、心跳等适配器生命周期事件）。
EVENT_TYPE_META: Final[str] = "meta"

# 事件 message 顶层媒体段类型集合（事件附件直取的收集范围）。
# 使用位置: Core/Event/wrapper.py -> Event.files / Event.get_file()。
# 修改影响: 增减元素即改变事件附件直取覆盖的消息段类型。
EVENT_MEDIA_SEGMENT_TYPES: Final[frozenset[str]] = frozenset({"image", "audio", "video", "file"})

# ==============================================================================
# OneBot12 事件 detail_type
#
# OB12 标准事件的 detail_type 字段值。
# 用于事件处理器的条件过滤和类型判断。
# 使用位置: Core/Event/message.py  -> on_private_message(), on_group_message()
#            Core/Event/notice.py   -> on_friend_add(), on_group_increase() 等
#            Core/Event/request.py  -> on_friend_request(), on_group_request()
#            Core/Event/meta.py     -> on_connect(), on_disconnect(), on_heartbeat()
#            Core/Event/wrapper.py  -> Event.is_private(), is_group() 等方法
#            Core/Event/command.py  -> must_at_bot 检查
#            Core/Bases/adapter.py  -> Send.To() 私聊/群聊判断
# ==============================================================================

DETAIL_TYPE_PRIVATE: Final[str] = "private"  # 私聊消息
DETAIL_TYPE_USER: Final[str] = "user"  # 用户类型（用于 command.py 中与 "private" 同义检查）
DETAIL_TYPE_GROUP: Final[str] = "group"  # 群聊消息 / 群请求
DETAIL_TYPE_FRIEND: Final[str] = "friend"  # 好友请求
DETAIL_TYPE_FRIEND_INCREASE: Final[str] = "friend_increase"  # 好友添加通知
DETAIL_TYPE_FRIEND_DECREASE: Final[str] = "friend_decrease"  # 好友删除通知
DETAIL_TYPE_GROUP_MEMBER_INCREASE: Final[str] = "group_member_increase"  # 群成员增加通知
DETAIL_TYPE_GROUP_MEMBER_DECREASE: Final[str] = "group_member_decrease"  # 群成员减少通知
DETAIL_TYPE_CONNECT: Final[str] = "connect"  # 适配器连接上线（元事件）
DETAIL_TYPE_DISCONNECT: Final[str] = "disconnect"  # 适配器断开连接（元事件）
DETAIL_TYPE_HEARTBEAT: Final[str] = "heartbeat"  # 适配器心跳（元事件）

# ==============================================================================
# OneBot12 协议常量
#
# OB12 标准返回码和状态值。
# 使用位置: Core/Bases/adapter.py -> SendDSL._not_impl() 等错误响应
# ==============================================================================

# 方法未实现时的返回码。
RETCODE_NOT_IMPLEMENTED: Final[int] = 10002

# 请求参数错误（缺失必填参数 / 引用的资源不存在）的返回码。
# 使用位置: Core/Bases/api_dsl.py 文件动作默认实现的失败响应。
RETCODE_BAD_REQUEST: Final[int] = 10001

# 动作已实现但不支持所请求参数取值（如 get_file 的获取方式）的返回码。
# 使用位置: Core/Bases/api_dsl.py get_file 默认实现的失败响应。
RETCODE_UNSUPPORTED_PARAM: Final[int] = 10004

# ==============================================================================
# ErisPulse 框架扩展返回码（34xxx 平台错误段低三位自定义）
#
# 与 OneBot12 返回码体系对齐：3xxxx 为"动作执行错误"，规范允许实现自定义其
# 低三位。34xxx = Platform Error（机器人平台错误），框架自身的拦截/通用失败
# 落在 346xx 子段，不占用已定义的 31xxx～36xxx 大类语义：
#   34600 = SDK 通用失败（make_error 默认）；34601 = 控制面权限拒绝
# （文档: docs/zh-CN/standards/api-response.md §5.3）
# ==============================================================================

# 框架通用失败（make_error 默认返回码）。
RETCODE_SDK_FAILURE: Final[int] = 34600

# 出站动作被控制面禁用时的返回码。
RETCODE_PERMISSION_DENIED: Final[int] = 34601

# 失败状态标识。
STATUS_FAILED: Final[str] = "failed"

# 成功状态标识和返回码。
STATUS_OK: Final[str] = "ok"
RETCODE_OK: Final[int] = 0

# ==============================================================================
# 消息发送默认值
#
# 控制 SendDSL 的默认行为。
# 使用位置: Core/Bases/adapter.py -> SendDSL.ByMethod(), SendDSL._send()
#            Core/Event/wrapper.py -> Event._send_by_platform() 等
# ==============================================================================

# 默认发送方法名（OB12 消息段类型）。
# 修改影响: 未指定 method 时默认发送文本消息。
DEFAULT_SEND_METHOD: Final[str] = "Text"

# 文本类发送方法特征（大小写不敏感子串匹配）：方法名包含这些子串即为文本类，
# 选项文本可直接拼接到末尾。设计原则：只要不是明确的富媒体就合并。
# 使用位置: Core/Event/wrapper.py -> _is_text_method()
TEXT_METHOD_INDICATORS: Final[tuple[str, ...]] = ("text", "markdown", "md", "html", "h5")

# 默认发送目标类型（当无法从事件推断时的回退值）。
# 修改影响: Send.To() 未指定类型时的目标推断。
DEFAULT_SEND_TARGET_TYPE: Final[str] = "user"

# SendBuilder 并发上限默认值：0 表示不限。
# 使用位置: Core/Bases/send_builder.py -> SendBuilder._run()（并行模式的工作协程数）。
# 修改影响: 所有未显式调用 .Concurrency() 的批量发送的默认并发数。
SEND_BUILDER_DEFAULT_CONCURRENCY: Final[int] = 0

# SendBuilder 发送启动间隔默认值（秒）：0 表示不限。
# 使用位置: Core/Bases/send_builder.py -> SendBuilder._run()（相邻两次发送的启动间隔）。
# 修改影响: 所有未显式调用 .Interval() 的批量发送的默认发送节奏。
SEND_BUILDER_DEFAULT_INTERVAL_SECS: Final[float] = 0.0

# Conversation 存储键前缀（用于持久化会话上下文）。
# 修改影响: SQLite 中存储会话数据的键名格式。已有数据不会自动迁移。
CONVERSATION_KEY_PREFIX: Final[str] = "conversation"

# ==============================================================================
# 确认词汇集
#
# 用于 Event.confirm() 判断用户回复是"肯定"还是"否定"，以及命令参数
# bool 类型（args= 声明）的取值判定。
# 使用位置: Core/Event/wrapper.py -> _builtin_confirm()；Core/Event/command_args.py -> _bool_value()
# 修改影响: 用户用自然语言回复时的匹配结果、/cmd <flag:bool> 的可接受输入。支持 zh/en/ja/ru 语言。
# ==============================================================================

CONFIRM_YES_WORDS: Final[frozenset] = frozenset(
    {
        # 中文
        "是",
        "是的",
        "确认",
        "确定",
        "好",
        "好的",
        "好呀",
        "对",
        "真的",
        "嗯",
        "嗯嗯",
        "行",
        "同意",
        "没问题",
        "可以",
        "当然",
        "当然可以",
        # 英文
        "yes",
        "y",
        "ok",
        "okay",
        "true",
        "sure",
        "fine",
        "alright",
        "yeah",
        "yep",
        "confirm",
        "confirmed",
        "agree",
        "correct",
        # 日文
        "はい",
        "いいよ",
        "了解",
        "確定",
        "可能",
        "可能です",
        "もちろんです",
        "そう",
        "そうです",
        "うん",
        # 俄文
        "да",
        "конечно",
        "хорошо",
        "ок",
        "согласен",
        "верно",
        "подтвердить",
        "подтверждаю",
    }
)
CONFIRM_NO_WORDS: Final[frozenset] = frozenset(
    {
        # 中文
        "否",
        "取消",
        "不",
        "不要",
        "不行",
        "不用",
        "不是",
        "不是的",
        "别",
        "错",
        "不对",
        "拒绝",
        "不可以",
        "算了",
        "不需要",
        # 英文
        "no",
        "n",
        "cancel",
        "false",
        "nope",
        "nah",
        "stop",
        "decline",
        "declined",
        "disagree",
        "incorrect",
        "wrong",
        "deny",
        # 日文
        "いいえ",
        "いや",
        "だめ",
        "ううん",
        "無理",
        "却下",
        "不可",
        "キャンセル",
        "違う",
        "そうではない",
        # 俄文
        "нет",
        "отмена",
        "отказ",
        "невозможно",
        "нельзя",
        "не согласен",
        "неверно",
        "отклонить",
    }
)

# 各语言的代表性确认词，用于 confirm(hint=True) 时生成提示文本。
# 使用位置: Core/Event/wrapper.py -> _builtin_confirm()
CONFIRM_HINT_WORDS: Final[dict[str, tuple[str, str]]] = {
    "zh-CN": ("是", "否"),
    "zh-TW": ("是", "否"),
    "en": ("yes", "no"),
    "ja": ("はい", "いいえ"),
    "ru": ("да", "нет"),
}

# ==============================================================================
# 适配器 EventMixin 注册规则
#
# 适配器声明 EventMixin 时，框架自动注册到自身平台（_platform）。
# 模块不使用 EventMixin，模块如需跨平台事件扩展请使用旧有的 register_event_mixin() API。
# 使用位置: Core/Bases/adapter.py -> _ensure_event_mixin_registered()
# ==============================================================================

# 适配器声明 EventMixin 时默认注册到的平台标识。
# "_self" 是特殊值，表示使用适配器自身的 _platform 属性。
# 修改影响: 适配器的 EventMixin 默认注册到哪个平台。
ADAPTER_EVENT_MIXIN_PLATFORM: Final[str] = "_self"

# ==============================================================================
# 框架管理默认值
#
# 控制模块/适配器的注册和加载行为。
# 使用位置: Core/module.py  -> _config_register()
#            Core/adapter.py -> _config_register()
#            Core/Bases/module.py -> BaseModule.get_load_strategy()
# ==============================================================================

# 适配器注册时的默认启用状态。
# 配置默认值。True 表示新注册的适配器默认启用；改为 False 则需手动 enable()。
DEFAULT_ADAPTER_ENABLED: Final[bool] = True

# 模块注册时的默认启用状态。
# 配置默认值。True 表示新注册的模块默认启用；改为 False 则需手动 enable()。
DEFAULT_MODULE_ENABLED: Final[bool] = True

# 模块默认加载优先级（数值越大越先加载）。
# 使用位置: BaseModule.get_load_strategy() 返回值。
# 修改影响: 模块加载顺序。0 = 普通，正数 = 优先加载，负数 = 延后加载。
DEFAULT_MODULE_PRIORITY: Final[int] = 0

# 是否默认启用懒加载。
# 配置默认值，可被 ErisPulse.framework.enable_lazy_loading 覆盖。
# True 时模块在首次被访问时才加载，False 时框架启动时立即加载。
DEFAULT_LAZY_LOADING_ENABLED: Final[bool] = True

# 严格模式默认级别。
# 配置默认值，可被 ErisPulse.framework.strict_mode 覆盖。
# 0 = 宽松（违规仅警告，未继承基类的组件仍尝试加载）
# 1 = 严格-跳过（拒绝未继承基类的组件，继续启动其余）
# 2 = 严格-致命（收集所有违规后中止整个启动）
# 修改影响: 模块/适配器加载失败或不合规时的处理策略。
DEFAULT_STRICT_MODE: Final[int] = 0

# ==============================================================================
# 国际化 (i18n) 默认值
#
# 控制框架内置国际化模块的语言检测行为。
# 使用位置: Core/i18n/__init__.py -> _get_effective_language()
# ==============================================================================

# 默认语言代码。设为 "auto" 表示自动检测系统语言。
# 也可设为具体语言代码: "zh-CN", "zh-TW", "en", "ja", "ru"
# 配置默认值，可被 ErisPulse.i18n.language 覆盖。
# 修改影响: 框架所有内置文本的显示语言。
DEFAULT_I18N_LANGUAGE: Final[str] = "auto"

# ==============================================================================
# HTTP 客户端默认值
#
# 控制内置 HTTP 客户端的超时、重试和连接行为。
# 使用位置: Core/Bases/client.py -> Client.__init__()
# ==============================================================================

# HTTP 客户端请求总超时（秒）。
# 修改影响: 超过此时间的请求将被中止。
DEFAULT_HTTP_CLIENT_TIMEOUT_SECS: Final[float] = 30.0

# 存储事务开启兜底超时（秒）。
# 使用位置: Core/Bases/storage.py _AsyncTransaction.start()。
# 修改影响: 超过此时长仍拿不到事务连接/写锁则抛 StorageOperationError——
# 兜底双层保险（内层为 SQLite busy_timeout 5s），防止事务无限死等。
STORAGE_TXN_BEGIN_TIMEOUT_SECS: Final[float] = 30.0

# 事务提交/回滚兜底超时（秒）。
# 使用位置: Core/Bases/storage.py -> _AsyncTransaction.finish()。
# 修改影响: 连接半死（TCP 未断无读超时）时 commit 挂起的上限；超时转
# StorageOperationError 并释放连接，不再无限占用池连接。
STORAGE_TXN_COMMIT_TIMEOUT_SECS: Final[float] = 30.0

# 模块异步初始化后台线程的等待兜底（秒）。
# 使用位置: loaders/module.py -> LazyModule._init_in_background_thread()。
# 修改影响: 模块 _initialize() 卡死时调用方线程（可能是主事件循环线程）
# 阻塞的上限；超时后调用方继续（初始化仍在后台进行，完成前模块不可用），
# 防止无界等待死锁整个事件循环。
# 配置文件监听轮询间隔（秒）。
# 使用位置: Core/config.py -> watcher 循环。
# 日志文件目录默认值（ErisPulse.logger.log_dir）。
# 使用位置: runtime/frame_config.py 默认声明；Core/logger.py -> _setup_config。
# 修改影响: "logs" = 默认开启文件日志（ep logs 可用、排障有据可查）；
# 设为 "" 关闭文件输出（仅控制台）。
DEFAULT_LOG_DIR: Final[str] = "logs"

CONFIG_WATCH_INTERVAL_SECS: Final[float] = 5.0

# 配置 flush 语法错误告警冷却期（秒）。
# 使用位置: Core/config.py -> malformed sentinel 判定。
CONFIG_MALFORMED_WARN_COOLDOWN_SECS: Final[float] = 30.0

# 插件目录默认名（ErisPulse.framework.plugins_dir）。
# 使用位置: loaders/plugin_folder.py / runtime/{frame_config,plugin_reload,dev_watch}.py。
DEFAULT_PLUGINS_DIR_NAME: Final[str] = "plugins"

# collect 多字段收集的每字段默认等待超时（秒）。
# 使用位置: Core/Event/wrapper.py -> _builtin_collect。
DEFAULT_COLLECT_TIMEOUT_PER_FIELD_SECS: Final[float] = 60.0

# 影子覆盖层单实例的最大条目数（_data + 墓碑合计，LRU 淘汰最旧）。
# 使用位置: Core/shadow.py -> ShadowOverlay。修改影响: 影子试运行高频写时
# 覆盖层内存上限；超出后最旧的覆盖值/墓碑回退真库语义。
SHADOW_OVERLAY_MAX_ENTRIES: Final[int] = 1024

# 影子账本每个 owner 的最大保留条数（内存环形，超出丢弃最旧）。
# 使用位置: Core/shadow.py -> ShadowLedger.record。
SHADOW_LEDGER_MAX_PER_OWNER: Final[int] = 500

# 影子源包的 sys.modules 键前缀：影子以 ``前缀 + owner`` 为模块键导入，
# 与同名的已安装包（键为包名）互不覆盖。
# 使用位置: loaders/plugin_folder.py -> _load_shadow_plugin。
# 修改影响: 前缀变更后，进程内已装载的影子其模块键不再被 purge 清理命中
# （purge 按 top_level 精确匹配），仅在升级重启前存在残留。
SHADOW_MODULE_PREFIX: Final[str] = "_eris_shadow_"

# 会话收件箱单条文本的最大保留字符数（超出截断）。
# 使用位置: Core/transcript.py -> append。
TRANSCRIPT_TEXT_MAX_CHARS: Final[int] = 2000

# 会话收件箱保留策略的触发间隔（每 N 行追加执行一次裁剪）。
# 使用位置: Core/transcript.py -> _flush_async。
TRANSCRIPT_RETENTION_INTERVAL: Final[int] = 32

# 会话收件箱后台刷盘任务的归属 owner 名。
# 使用位置: Core/transcript.py -> _ensure_flusher（刷盘任务的归属）。
TRANSCRIPT_OWNER: Final[str] = "transcript"

# 框架自有 owner：不对应任何模块 / 适配器、由框架内部服务使用的 owner 名。
# 使用位置: Core/ownership.py -> orphans（这些 owner 名下的资源不算泄漏）。
# 修改影响: 从此集合移除某名字后，该名字名下仍在册的资源会被孤儿扫描报为泄漏。
FRAMEWORK_OWNERS: Final[frozenset[str]] = frozenset(
    {TRANSCRIPT_OWNER, RECORDS_OWNER, CONVERSATION_CHECKPOINT_GC_OWNER}
)

# 入口脚本（__main__）的归属 owner 名。
# 使用位置: runtime/context.py -> registration_owner / entry_owned（入口脚本顶层直接调用
#   注册型 API 且无 owner 上下文时的归属）；Core/ownership.py -> orphans（存活 owner，
#   不算孤儿）；runtime/sdk_initializer.py -> uninit（随反初始化回收）；Core/scope.py ->
#   is_allowed（入口脚本资源不参与模块维度过滤）。
# 修改影响: 改名后既有入口脚本资源的归属随之变化；与模块 / 适配器注册名重名时归属冲突。
ENTRY_SCRIPT_OWNER: Final[str] = "__main__"

# 内存快照标签缓存上限（防动态 label 无界增长）。
# 使用位置: runtime/memory.py -> snapshot。
MEMORY_SNAPSHOT_LABELS_MAX: Final[int] = 128

MODULE_ASYNC_INIT_WAIT_TIMEOUT_SECS: Final[float] = 60.0

# 内存追踪（tracemalloc）默认开关（ErisPulse.framework.memory_tracing）。
# 使用位置: runtime/memory.py -> ensure_tracing()（proactive_gc 每轮惰性启用）。
# 修改影响: 开启后 tracemalloc 追踪 Python 分配（traced_mb 有值、增长门限不再
# 误用 RSS），带来约 2 倍分配路径 CPU 开销——排障时开启，常态关闭。
DEFAULT_MEMORY_TRACING: Final[bool] = False

# 内存快照 top 分配点数量（tracemalloc statistics('lineno') 的归因条数）。
# 使用位置: runtime/memory.py -> snapshot(detail=True)。
MEMORY_SNAPSHOT_TOP_SITES: Final[int] = 10

# 长事务持锁观测阈值（秒）。
# 使用位置: Core/Bases/storage.py -> _AsyncTransaction.finish()（提交/回滚后统计持锁时长）。
# 修改影响: 调小更早暴露慢事务（日志噪声增多），调大减少噪声；仅观测不阻断。
# 配置项: framework.txn_slow_warn（运行时可覆盖本默认值）。
# 默认从 1.0 调至 3.0：远端数据库（MySQL/PostgreSQL）一次批量写入加网络往返
# 常超过 1s，1s 阈值在正常负载下持续告警；3s 以上才指向真正的长事务。
STORAGE_TXN_SLOW_WARN_SECS: Final[float] = 3.0

# 存储同步 API 在异步上下文调用的按调用点限频警告冷却期（秒）。
# 使用位置: Core/Bases/storage.py -> _warn_sync_in_async()。
# 修改影响: 调小同一调用点警告更频繁（噪声增多），调大更安静。
STORAGE_SYNC_IN_ASYNC_WARN_COOLDOWN_SECS: Final[float] = 60.0

# sync-in-async 严格模式默认关闭（False = 仅告警）。
# 使用位置: Core/Bases/storage.py -> _warn_sync_in_async（运行时经
# framework.strict_sync_in_async 配置覆盖，热更新生效）
# 修改影响: 开启后异步上下文调用同步存储 API 直接抛 StrictModeError
# （消息含调用点与 a 前缀方法指引）——开发期开启可当场暴露新增的阻塞式调用。
STRICT_SYNC_IN_ASYNC_DEFAULT: Final[bool] = False

# sync-in-async 桥接等待上限（秒；仅异步上下文调用生效，纯同步线程不受限）。
# 使用位置: Core/Bases/storage.py -> _bridge_run（运行时经
# framework.sync_in_async_bridge_wait 配置覆盖，热更新生效）
# 修改影响: 超过上限即取消桥接任务并按 fail-soft 语义返回（None/False）——
# 把"无限冻结事件循环"收敛为有界等待；0 = 不设限（旧行为）。
SYNC_IN_ASYNC_BRIDGE_WAIT_SECS: Final[float] = 10.0

# sync-in-async 线程桥接池大小（仅 _SUPPORTS_THREAD_BRIDGE=True 的后端使用，
# 当前为 MySQL / PostgreSQL——服务端 MVCC 支持真并发连接；SQLite 单写锁不走此路径）。
# 使用位置: Core/Bases/storage.py -> _THREAD_BRIDGE_POOL（线程池容量）
# 修改影响: 调大提升异步上下文同步调用的并发吞吐，代价是每 worker 线程各自
#           持有一条后端连接（连接数 = 池大小 × 每循环连接池）。
STORAGE_THREAD_BRIDGE_POOL_SIZE: Final[int] = 4

# sync-in-async 调用点登记表容量上限（防止动态拼接调用点导致的登记表无界增长）。
# 使用位置: Core/Bases/storage.py -> _warn_sync_in_async()。
# 修改影响: 仅影响同时跟踪的调用点数量，超出后最旧条目淘汰（其再次触发会重新警告一次）。
STORAGE_SYNC_WARN_SITES_CAPACITY: Final[int] = 64

# HTTP 客户端连接超时（秒）。
# 修改影响: 建立 TCP 连接的最大等待时间。
DEFAULT_HTTP_CLIENT_CONNECT_TIMEOUT_SECS: Final[float] = 10.0

# HTTP 客户端延迟采样窗口（条数）。
# 使用位置: Core/client.py 请求延迟分位统计（stats() 的 latency_p50/p95）。
# 修改影响: 越大分位越平滑、内存略增；增减只影响统计精度，不影响行为。
CLIENT_LATENCY_SAMPLES_MAX: Final[int] = 256

# HTTP 客户端默认最大重试次数。
# 修改影响: 请求失败后的自动重试次数。0 = 不重试。
DEFAULT_HTTP_CLIENT_MAX_RETRIES: Final[int] = 1

# HTTP 客户端重试间隔（秒）。
# 修改影响: 每次重试之间的等待时间。
DEFAULT_HTTP_CLIENT_RETRY_DELAY_SECS: Final[float] = 1.0

# HTTP 客户端默认 User-Agent。
# 修改影响: 所有出站 HTTP 请求的默认 User-Agent 头。
DEFAULT_HTTP_CLIENT_USER_AGENT: Final[str] = ""

# ==============================================================================
# WebSocket 客户端默认值
#
# 控制内置 WebSocket 客户端的心跳和连接行为。
# 使用位置: Core/client.py -> Client.ws_connect()
# ==============================================================================

# WebSocket 客户端默认心跳间隔（秒）。
# 修改影响: 发送心跳 ping 的频率。None 表示不发送心跳。
DEFAULT_WS_CLIENT_HEARTBEAT_SECS: Final[float | None] = None

# WebSocket 客户端默认连接超时（秒）。
# 修改影响: 建立 WS 连接的最大等待时间。
DEFAULT_WS_CLIENT_CONNECT_TIMEOUT_SECS: Final[float] = 10.0

# ==============================================================================
# 连接池与广播（2.10.0 新增）
#
# 控制 Core/connections.py 连接注册表的广播推送行为。
# 使用位置: Core/connections.py -> ConnectionManager.broadcast()
# ==============================================================================

# 单条连接广播推送的默认超时（秒）。
# 广播对每条目标连接的 send 独立计时（非总时长）；超时的连接计入
# BroadcastResult.failed 而不影响其他连接。
# 修改影响: 设大→慢连接更可能送达但拉长广播总耗时；设小→慢连接更快判失败。
DEFAULT_BROADCAST_TIMEOUT_SECS: Final[float] = 10.0

# 广播推送的最大并发 Task 数。
# 广播按此并发上限对目标连接并行 send（信号量限流）。
# 修改影响: 设大提高广播吞吐但增加瞬时 IO 压力；设小降低压力但拉长总耗时。
DEFAULT_BROADCAST_CONCURRENCY: Final[int] = 64

# 连接 id 的随机段长度（hex 字符数），形如 "{namespace}:{hex}"。
# 修改影响: 仅影响 id 可读性与碰撞概率，无需同步外部系统。
CONNECTION_ID_HEX_CHARS: Final[int] = 8

# 单条连接关闭的兜底超时（秒）：close_owner 批量回收时防止单条卡连接拖垮卸载链。
# 使用位置: Core/connections.py -> ConnectionManager.close_owner()
# 修改影响: 设大→卸载更耐心等待慢连接；设小→超时后放弃等待（连接由底层自行收尾）。
DEFAULT_CONNECTION_CLOSE_TIMEOUT_SECS: Final[float] = 5.0

# ==============================================================================
# 存储嵌套键安全限制
#
# 控制点分隔嵌套键路径中数字段作为列表索引处理时的安全上限。
# 使用位置: Core/storage.py -> StorageManager._set_nested_value()
# ==============================================================================

# 嵌套键路径中允许作为列表索引的数字段最大值。
# 点分隔键路径的每一段本质上都是字典键；仅当容器本身已经是列表时，
# 才会按数组索引处理。超过此值的索引会被安全跳过，避免分配超大列表导致 OOM。
# 修改影响: 运行时行为。storage.set() 写入超大列表索引时的安全阈值。
STORAGE_MAX_LIST_INDEX: Final[int] = 10000

# ==============================================================================
# 性能优化与主动 GC
#
# 控制事件处理器并发上限、后台资源回收节奏和内存释放策略。
# 使用位置: Core/adapter.py -> emit(), shutdown()
#            Core/lifecycle.py -> register()
#            sdk.py -> _do_uninit()
# ==============================================================================

# 事件处理器最大并发 Task 数。
# 运行时行为。每个事件匹配的处理器在独立 Task 中执行，此值限制同时运行的 Task 数量。
# 修改影响: 设大提高并发吞吐但增加内存占用，设小限制资源消耗但可能降低事件处理速度。
DEFAULT_HANDLER_MAX_CONCURRENCY: Final[int] = 64

# 事件洪峰入队背压：单平台待处理 handler Task 数上限（在途已创建未完成的 Task）。
# 运行时行为。超过上限时新事件的 handler Task 直接丢弃（不创建），记折叠 WARNING
# 并累计丢弃计数（troubleshoot 可见）。可经 ErisPulse.framework.handler_queue_max_pending
# 配置覆盖，0 = 不限。
# 使用位置: Core/adapter.py -> AdapterManager._dispatch_handler_task()。
# 修改影响: 设大→洪峰期可积压更多 Task（内存峰值更高）；设小→更早丢弃洪峰事件。
HANDLER_QUEUE_MAX_PENDING: Final[int] = 4096

# 入队背压丢弃 WARNING 的折叠窗口（秒）：窗口内的连续丢弃只记一次告警（计数仍累计）。
# 使用位置: Core/adapter.py -> AdapterManager._record_handler_queue_drop()。
# 修改影响: 设小→洪峰期告警更密集；设大→告警更稀疏（可能掩盖持续过载）。
HANDLER_QUEUE_OVERFLOW_WARN_INTERVAL_SECS: Final[float] = 5.0

# 会话级串行执行的默认开关（ErisPulse.framework.serial_sessions）。
# 运行时行为。开启后同一会话键的消息事件按到达顺序执行：下一个事件的处理器在
# 前一个事件的处理器全部结束、或全部停在交互等待上之后才开始。
# 使用位置: Core/adapter.py -> AdapterManager._emit_dispatch()（每次派发读取）。
# 修改影响: 关闭→同会话事件并发处理；开启→同会话消息保序，会话内不再并发，
#           慢处理器会推迟同会话的后续消息。
DEFAULT_SERIAL_SESSIONS: Final[bool] = False

# 会话串行的会话键口径（ErisPulse.framework.serial_scope）。
# 使用位置: Core/Event/serial.py -> session_key_for()。
# 修改影响: user = 平台:Bot:用户:目标，同一用户在同一会话内保序；session =
#           平台:Bot:会话类型:目标，同群 / 同频道内全部用户共用一个队列；非法值按 user 处理。
DEFAULT_SERIAL_SCOPE: Final[str] = "user"
SERIAL_SCOPE_USER: Final[str] = "user"
SERIAL_SCOPE_SESSION: Final[str] = "session"

# 会话串行时一个回合连续占用会话执行权的最长时间（秒）。
# 使用位置: Core/Event/serial.py -> _SerialTurn._arm_hold_timer()、_on_hold_timeout()。
# 修改影响: 处理器既未结束也未停在交互等待上时，超过该时长强制放行同会话的后续
#           事件并告警（此后该事件不再保序）；0 = 不设上限，卡死的处理器会永久
#           阻塞该会话。
DEFAULT_SERIAL_MAX_HOLD_SECS: Final[float] = 300.0

# 跨事件聚合等待全部部分到齐的默认时限（秒）。
# 使用位置: Core/Event/wrapper.py -> Event.aggregate() 的 timeout 默认值。
# 修改影响: 设大→慢伙伴有更充裕的到达时间；设小→更快降级，但慢响应会被判为未到齐。
DEFAULT_AGGREGATE_TIMEOUT_SECS: Final[float] = 60.0

# 聚合条目结束（到齐 / 超时 / 取消）后保留结论的时长（秒）：迟到的参与者在此期间
# 仍能读到结果，逾期清理。
# 使用位置: Core/Event/aggregation.py -> AggregationManager.sweep_expired()。
# 修改影响: 设大→迟到参与者更可能读到结论，条目驻留更久；设小→更早回收。
AGGREGATE_RESULT_RETENTION_SECS: Final[float] = 60.0

# 路由限流存储的自动清理间隔（秒）。
# 运行时行为。后台定期扫描 _rate_limit_store，清除过期的 IP 记录。
# 修改影响: 设大减少 CPU 开销但内存占用更久，设小更积极回收内存。
DEFAULT_RATE_LIMIT_CLEANUP_INTERVAL_SECS: Final[int] = 300

# 离线 Bot 信息的自动过期时间（秒）。
# 运行时行为。Bot 标记为 offline 后，经过此时间会被自动清除。
# 修改影响: 设大保留更多历史 Bot 信息，设小更快回收内存。0 表示不过期。
DEFAULT_OFFLINE_BOT_EXPIRY_SECS: Final[int] = 3600

# 主动 GC（垃圾回收）间隔（秒）。
# 运行时行为。SDK 初始化后启动定期 GC 后台任务，按此间隔触发 Python GC 和内部资源回收。
# 修改影响: 设大减少 CPU 中断但内存峰值更高，设小更频繁回收但增加开销。0 表示禁用。
DEFAULT_PROACTIVE_GC_INTERVAL_SECS: Final[int] = 300

# 主动 GC 分代（generation）。
# 运行时行为。gc.collect(generation) 只回收指定代及更年轻的对象：0=最年轻代（最轻量），
# 1=中年代，2=最老代（覆盖最全，等价于全量 gc.collect()）。默认 0 使常规轮次保持轻量；
# 深度回收由 proactive_gc_full_every 周期性触发。
# 修改影响: 设低减少单次扫描开销但回收不彻底，设高（2）覆盖更全但单次更重。
DEFAULT_PROACTIVE_GC_GENERATION: Final[int] = 0

# 主动 GC 全量收集周期（每 N 轮做一次全量 gc.collect()）。
# 运行时行为。0 表示禁用（仅按 generation 回收），N>0 表示每 N 轮额外触发一次全量回收。
# 全量回收受 proactive_gc_memory_growth_mb 内存增长门限约束，无增长时跳过。
# 修改影响: 设低（如 5）确保周期性深度回收，设高或 0 减少长尾暂停。
DEFAULT_PROACTIVE_GC_FULL_EVERY: Final[int] = 20

# 主动 GC 全量回收的内存增长门限（MB）。
# 运行时行为。周期性全量回收前，对比上次全量后的内存基线（优先 tracemalloc，其次 RSS），
# 仅当增长超过此值才真正触发 gc.collect()，避免内存稳定时空转。0 表示不设门限（每轮都回收）。
# 修改影响: 设小更频繁深度回收（更多暂停），设大更保守（内存峰值略高但 CPU 开销更低）。
DEFAULT_PROACTIVE_GC_MEMORY_GROWTH_MB: Final[int] = 32

# 主动 GC 空闲门控（仅在事件处理器空闲时执行 Python GC）。
# 运行时行为。开启后，若 adapter 存在未完成的 pending handler task（事件洪峰），
# 本轮跳过 Python GC，避免 GC 停顿与消息处理竞争。内部资源回收不受影响。
# 修改影响: 开启降低洪峰期延迟，但可能推迟内存回收。
DEFAULT_PROACTIVE_GC_IDLE_ONLY: Final[bool] = False

# 主动 GC 常规轮次的 gen0 垃圾量下限。
# 运行时行为。gc.get_count()[0] 低于此值时跳过 Python GC（无意义空转），
# 高于此值才按 generation 回收。0 表示始终回收。
# 修改影响: 设高（如 700=跟随 Python 自动回收节奏）更多轮次被跳过，设低更积极回收。
DEFAULT_PROACTIVE_GC_GEN0_MIN: Final[int] = 500

# shutdown 时等待在途事件处理器完成的最长时间（秒）。
# 运行时行为。适配器关闭时取消所有 pending handler tasks 后等待它们退出的耐心时间。
# 修改影响: 设大确保处理器完整结束，设小加速关闭流程。
DEFAULT_HANDLER_DRAIN_TIMEOUT_SECS: Final[float] = 5.0

# 按 owner 取消后台任务时等待任务回收的超时（秒）。
# 运行时行为。模块卸载 / 适配器关闭时兜底取消名下后台任务后等待其退出的时间上限；
# 超时即返回不再阻塞（吞掉取消的任务会残留到自行结束或进程退出）。
# 修改影响: 设大确保任务彻底回收，设小加速卸载流程。
DEFAULT_OWNER_CANCEL_TIMEOUT_SECS: Final[float] = 5.0

# 主循环注册前的后台任务待发队列上限。
# 使用位置: runtime/tasks.py（spawn_background / run_main_loop 无可运行循环时入队，
# register_main_loop 冲队列；队列满时丢弃新任务并告警）。
# 修改影响: 设大容忍更长的启动前突发（内存占用上升），设小更早暴露调度异常。
PENDING_TASK_QUEUE_MAX: Final[int] = 1024

# 归属清理钩子中单个异步回调的执行超时（秒）。
# 使用位置: runtime/owner_cleanup.py（run_owner_cleanups 触发外部工具模块
# 登记的 on_cleanup 钩子时，对异步回调施加 wait_for 超时保护）。
# 修改影响: 设大容忍慢清理（拖长卸载流程），设小加速卸载（超时钩子被放弃并告警）。
CLEANUP_CALLBACK_TIMEOUT_SECS: Final[float] = 10.0

# 合作式登记资源（ownership.track）中单个异步 release() 的执行超时（秒）。
# 使用位置: runtime/resource_track.py（release_owner_tracked 释放归属资源时，
# 对返回 awaitable 的 release() 施加 wait_for 超时保护）。
# 修改影响: 设大容忍慢释放（拖长卸载/重载流程），设小加速回收（超时资源被放弃并告警）。
TRACKED_RELEASE_TIMEOUT_SECS: Final[float] = 10.0

# 模块注册来源标识：本地插件文件夹（plugins/ 目录）。
# 使用位置: loaders/plugin_folder.py（构造 meta.source）与 Core/module.py
# （purge 卸载时仅对本地插件清理 sys.modules）。
# 修改影响: 必须与 plugin_folder.py 写入的 source 值保持一致。
MODULE_SOURCE_PLUGIN_FOLDER: Final[str] = "plugin_folder"

# 适配器注册来源标识：本地插件文件夹（plugins/ 目录）。
# 使用位置: loaders/plugin_folder.py（构造 adapterInfo meta.source）与
# loaders/adapter.py（热重载路由：仅本地插件适配器可经 reload_adapter 热重载）。
# 修改影响: 必须与 plugin_folder.py 写入的 source 值保持一致。
ADAPTER_SOURCE_PLUGIN_FOLDER: Final[str] = "adapter_plugin_folder"

# 模块注册来源标识：运行时注册（代码内 sdk.module.register()，无 entry-point
# 与插件目录来源）。
# 使用位置: Core/module.py（register() 为未携带 info 的模块合成 meta.source）
# 与 loaders/module.py（reload_module 三路分派：plugin_folder / runtime /
# PyPI entry-point；runtime 路径按定义模块重导 + 按类名重取）。
# 修改影响: 必须与 Core/module.py register() 写入的 source 值保持一致。
MODULE_SOURCE_RUNTIME: Final[str] = "runtime"

# 模块热重载语法预检的源文件数上限。
# 使用位置: loaders/module.py（reload 在卸载前对目标源码树逐文件 ast.parse
# 预检；超过上限的包跳过预检并记 debug，避免大型依赖树拖慢重载）。
# 修改影响: 设大扩大预检覆盖面（重载变慢），设小加速重载（大包跳过预检）。
MODULE_RELOAD_PRECHECK_MAX_FILES: Final[int] = 500

# 懒加载休眠清扫器的扫描间隔（秒）。
# 使用位置: Core/module.py（_dormancy_sweep_loop 循环间隔；清扫器仅在存在
# dormant_after 声明的模块时启动）。
# 修改影响: 设小休眠判定更及时（空转开销略增），设大更省但归眠延迟增大
# （实际归眠时点 = 阈值 + 最多一个扫描间隔）。
MODULE_DORMANCY_SWEEP_INTERVAL_SECS: Final[float] = 60.0

# 休眠归眠（module.sleep）等待热重载互斥锁的超时（秒）。
# 使用位置: Core/module.py -> ModuleManager.sleep()（归眠与重载互斥）。
# 修改影响: 只限锁等待（不限 on_unload 执行时长）；超时本轮跳过、下个
# 清扫周期重试——防止清扫器卡死在长时间的重载/restart 之后。
MODULE_DORMANCY_SLEEP_LOCK_TIMEOUT_SECS: Final[float] = 30.0

# ==============================================================================
# 文件监控 / 热重载触发
#
# 控制文件监控（PollingObserver）与热重载去抖的默认行为。
# 使用位置: runtime/file_watcher.py、runtime/plugin_reload.py、CLI/commands/run.py
# ==============================================================================

# 文件监控默认忽略的目录名集合（按目录名匹配，任意层级生效）。
# 防止 .venv/.git/__pycache__ 等目录被纳入轮询（每秒全树 stat 开销）以及
# 运行中 uv sync / pip install 改写依赖文件触发误重载。
# 使用位置: runtime/file_watcher.py -> PollingObserver（默认忽略清单）；
#           CLI/commands/run.py 与 runtime/plugin_reload.py 经配置解析后传入。
# 修改影响: 这些目录下的 .py 变更不再触发任何文件事件；用户可经
#           ErisPulse.framework.watch_ignore_dirs 配置整体替换（[] = 不忽略）。
FILE_WATCHER_IGNORED_DIRS: Final[frozenset] = frozenset(
    {
        ".venv",
        "venv",
        ".git",
        "__pycache__",
        "node_modules",
        ".erispulse",
        ".idea",
        ".vscode",
        ".tox",
        ".eggs",
    }
)

# 文件监控轮询间隔（秒）。
# 使用位置: runtime/file_watcher.py（PollingObserver 默认值）、
#           runtime/plugin_reload.py（PluginReloadWatcher 默认值）。
# 修改影响: 文件变更的感知延迟与轮询开销。
FILE_WATCH_POLL_INTERVAL_SECS: Final[float] = 1.0

# 文件变更触发重载的去抖窗口（秒）：首个事件立即触发，窗口内的后续变更
# 合并入队、窗口静默后统一补发一次（不丢弃）。
# 使用位置: runtime/plugin_reload.py（_PluginChangeHandler）、CLI/commands/run.py。
# 修改影响: 连续保存时的重载频率——窗口内的批量保存合并为一次补发。
FILE_RELOAD_DEBOUNCE_SECS: Final[float] = 1.0

# 插件热重载失败后的单次重试等待（秒）：等待编辑器完成原子保存（temp+rename）
# 的半写窗口后复查 mtime，未变化则放弃。
# 使用位置: runtime/plugin_reload.py（_PluginChangeHandler._drain）。
# 修改影响: 半写文件触发预检拒绝后的自愈速度。
PLUGIN_RELOAD_RETRY_DELAY_SECS: Final[float] = 0.5

# 已安装发行版热重载的默认轮询间隔（秒）。
# 使用位置: runtime/package_reload.py（framework.auto_reload.interval 的默认值）。
# 修改影响: 升级生效延迟与轮询开销（mtime/size 快扫，仅在命中时计算 sha256）。
AUTO_RELOAD_POLL_INTERVAL_SECS: Final[float] = 2.0

# 同一发行版两次自动重载触发的最小间隔（秒）。
# 使用位置: runtime/package_reload.py（PackageReloadWatcher._loop）。
# 修改影响: pip 升级分批写入文件时的连环重载防护——冷却内不重复触发。
AUTO_RELOAD_TRIGGER_COOLDOWN_SECS: Final[float] = 5.0

# ==============================================================================
# 进程 / 版本 / 日志展示常量
#
# 跨模块共享的进程级契约与展示阈值。
# ==============================================================================

# 硬重启退出码（跨进程契约）。
# 子进程 hard_restart 后以此码退出，父进程（CLI run 命令）据此判断"需重启"而非"崩溃"。
# 修改影响: 必须同步 sdk.py 与 CLI/commands/run.py，否则硬重启会被误判为崩溃。
HARD_RESTART_EXIT_CODE: Final[int] = 42

# 监督者标记环境变量名。
# 当子进程由监督者（CLI run 命令）启动时注入，SDK 据此判断"是否有父进程会在
# 退出码 42 时重新拉起我"。未设置时 hard_restart() 走 self-respawn（自行拉起新进程）。
# 修改影响: 必须同步 sdk.py 与 CLI/commands/run.py。
ENV_SUPERVISED: Final[str] = "ERISPULSE_SUPERVISED"

# 脚本模式热重载环境变量名。
# CLI 以子进程运行脚本时注入；SDK 在 ``sdk.run()`` 内据此挂载细粒度
# watcher，并把组件重载能力写入 runtime.json 供父进程握手去重。
# 修改影响: 必须同步 CLI/constants.py 与 CLI/commands/run.py。
ENV_SCRIPT_RELOAD: Final[str] = "ERISPULSE_SCRIPT_RELOAD"

# 版本元数据缺失时的回退字符串。
# 使用位置: sdk.py / ErisPulse/__init__.py / Core/router.py 的版本探测兜底。
UNKNOWN_VERSION: Final[str] = "UnknownVersion"

# AsyncBridge 桥接线程停止时的 join 等待上限（秒）。
# 使用位置: Core/Bases/storage.py 的 AsyncBridge 停止路径（stop 信号发出后等
# 线程退出）；超时未退不阻塞调用方，线程随进程收尾。
# 修改影响: 调小会放大"桥接线程未及退出"窗口，调大会拖慢存储关闭。
STORAGE_BRIDGE_JOIN_TIMEOUT_SECS: Final[float] = 5.0

# 日志中消息内容截断阈值（字符数）。
# 使用位置: Core/adapter.py（接收日志）与 Core/Bases/adapter.py（发送日志）。
# 修改影响: 改一处不改另一处会使收发日志截断长度不一致。
LOG_MESSAGE_TRUNCATE_CHARS: Final[int] = 50

# ==============================================================================
# 入口点 / 网络 / 协议常量
#
# 跨模块共享的入口点组名与网络协议字面量。
# ==============================================================================

# 模块入口点组名（跨模块契约）。
# 使用位置: loaders/module.py / finders/module.py / CLI/commands/create.py / CLI/commands/types.py
MODULE_ENTRY_POINT_GROUP: Final[str] = "erispulse.module"

# 适配器入口点组名（跨模块契约）。
# 使用位置: loaders/adapter.py / finders/adapter.py / CLI/commands/create.py / CLI/commands/types.py
ADAPTER_ENTRY_POINT_GROUP: Final[str] = "erispulse.adapter"

# 驱动入口点组前缀（第二字段 driver，第三字段类目）。
# 使用位置: finders/driver.py DriverFinder；完整组 = 前缀 + "." + 类目。
DRIVER_ENTRY_POINT_PREFIX: Final[str] = "erispulse.driver"

# 存储驱动入口点组名（驱动层命名规范：第二字段 driver，第三字段类目）。
# 使用位置: Core/storage/__init__.py _load_entrypoint_backends
STORAGE_DRIVER_ENTRY_POINT_GROUP: Final[str] = "erispulse.driver.storage"

# 存储后端旧入口点组名（兼容扫描，新包一律用 STORAGE_DRIVER_ENTRY_POINT_GROUP）。
# 使用位置: Core/storage/__init__.py _load_entrypoint_backends
STORAGE_LEGACY_ENTRY_POINT_GROUP: Final[str] = "erispulse.storage.backends"

# WebSocket 正常关闭码（RFC 6455）。
WS_CLOSE_NORMAL: Final[int] = 1000

# WebSocket 异常断开关闭码（RFC 6455，无关闭帧时使用）。
# 使用位置: Core/client.py ClientWebSocket 收发异常映射
WS_CLOSE_ABNORMAL: Final[int] = 1006

# PyPI JSON API URL 模板。
# 使用位置: CLI/utils/package_manager.py（单包查询与 SDK 自更新检查）。
PYPI_PACKAGE_JSON_URL_TEMPLATE: Final[str] = "https://pypi.org/pypi/{package}/json"

# 常用 HTTP 状态码（router 错误页与限流响应统一引用，避免字面量散落）。
HTTP_STATUS_BAD_REQUEST: Final[int] = 400
HTTP_STATUS_FORBIDDEN: Final[int] = 403
HTTP_STATUS_NOT_FOUND: Final[int] = 404
HTTP_STATUS_TOO_MANY_REQUESTS: Final[int] = 429
HTTP_STATUS_INTERNAL_ERROR: Final[int] = 500
HTTP_STATUS_BAD_GATEWAY: Final[int] = 502
HTTP_STATUS_SERVICE_UNAVAILABLE: Final[int] = 503

# SSE 响应媒体类型与必需头。
DEFAULT_SSE_MEDIA_TYPE: Final[str] = "text/event-stream"
DEFAULT_SSE_HEADERS: Final[dict[str, str]] = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

__all__ = [
    "ACTIVATION_STUB_PRIORITY",
    "ADAPTER_EVENT_MIXIN_PLATFORM",
    "ADAPTER_RETRY_BACKOFF_INTERVALS",
    "ADAPTER_RETRY_FIXED_DELAY_SECS",
    "ADAPTER_SOURCE_PLUGIN_FOLDER",
    "ADAPTER_STATUS_DISABLED",
    "ADAPTER_STATUS_SKIPPED_DEPENDENCY",
    "ADAPTER_STATUS_STARTED",
    "ADAPTER_STATUS_STARTING",
    "ADAPTER_STATUS_START_FAILED",
    "ADAPTER_STATUS_STOPPED",
    "ADAPTER_STATUS_STOPPING",
    "ADAPTER_STATUS_STOP_FAILED",
    "AGGREGATE_RESULT_RETENTION_SECS",
    "BOT_STATUS_OFFLINE",
    "BOT_STATUS_ONLINE",
    "CLEANUP_CALLBACK_TIMEOUT_SECS",
    "DEFAULT_AGGREGATE_TIMEOUT_SECS",
    "DEFAULT_SERIAL_MAX_HOLD_SECS",
    "DEFAULT_SERIAL_SCOPE",
    "DEFAULT_SERIAL_SESSIONS",
    "ENTRY_SCRIPT_OWNER",
    "SERIAL_SCOPE_SESSION",
    "SERIAL_SCOPE_USER",
    "TRACKED_RELEASE_TIMEOUT_SECS",
    "COMMAND_ARG_DURATION_UNITS",
    "GOVERNANCE_KEY_KINDS",
    "GOVERNANCE_STATE_MAX_ENTRIES",
    "GOVERNANCE_USAGE_KEY_PREFIX",
    "GOVERNANCE_USAGE_STORAGE_TIMEOUT_SECS",
    "TEXT_MATCH_CACHE_SIZE",
    "SCOPE_DEFAULT_CACHE_SIZE",
    "ADAPTER_ENTRY_POINT_GROUP",
    "MODULE_ENTRY_POINT_GROUP",
    "STORAGE_DRIVER_ENTRY_POINT_GROUP",
    "STORAGE_LEGACY_ENTRY_POINT_GROUP",
    "DRIVER_ENTRY_POINT_PREFIX",
    "PYPI_PACKAGE_JSON_URL_TEMPLATE",
    "DEFAULT_COMMAND_BLOCK",
    "DEFAULT_WAIT_REPLY_BLOCK",
    "DEFAULT_SSE_HEADERS",
    "DEFAULT_SSE_MEDIA_TYPE",
    "HTTP_STATUS_BAD_GATEWAY",
    "HTTP_STATUS_BAD_REQUEST",
    "HTTP_STATUS_FORBIDDEN",
    "HTTP_STATUS_INTERNAL_ERROR",
    "HTTP_STATUS_NOT_FOUND",
    "HTTP_STATUS_SERVICE_UNAVAILABLE",
    "HTTP_STATUS_TOO_MANY_REQUESTS",
    "STORAGE_POOL_CREATE_BACKOFF_SECS",
    "STORAGE_POOL_CREATE_RETRIES",
    "STORAGE_POOL_FAIL_COOLDOWN_SECS",
    "TRANSCRIPT_TABLE",
    "WS_CLOSE_NORMAL",
    "WS_CLOSE_ABNORMAL",
    "SDK_HARD_RESTART_SETTLE_DELAY_SECS",
    "ADAPTER_START_TASK_JOIN_TIMEOUT_SECS",
    "STORAGE_CLOSE_OTHER_LOOP_TIMEOUT_SECS",
    "EXCEPTION_NOISE_STATE_MAX_ENTRIES",
    "SEND_RULE_PRIORITY_THRESHOLD",
    "SEND_BUILDER_DEFAULT_CONCURRENCY",
    "SEND_BUILDER_DEFAULT_INTERVAL_SECS",
    "CONFIG_CACHE_TIMEOUT_SECS",
    "CONFIG_KEY_ADAPTER_STATUS",
    "CONFIG_KEY_ADAPTER_STATUS_OF",
    "CONFIG_KEY_MODULES_STATUS",
    "CONFIG_KEY_MODULE_STATUS_OF",
    "CONFIG_KEY_ROUTER_CORS",
    "CONFIG_KEY_ROUTER_SECURITY",
    "CONFIG_LOCK_FILE_NAME",
    "CONFIG_WRITE_LOCK_FILE_NAME",
    "CONFIG_WRITE_LOCK_TIMEOUT_SECS",
    "CONFIG_WRITE_LOCK_RETRY_SECS",
    "CONFIG_ROOT_KEY",
    "CONFIG_WRITE_DELAY_SECS",
    "CONFIG_WRITE_RETRY_DELAY_SECS",
    "CONFIG_TEMPLATE_NESTED_TABLE_MAX_DEPTH",
    "RUNTIME_STATE_DIR_NAME",
    "CONFIRM_HINT_WORDS",
    "CONFIRM_NO_WORDS",
    "CONFIRM_YES_WORDS",
    "CONVERSATION_KEY_PREFIX",
    "CONVERSATION_CHECKPOINT_GC_OWNER",
    "DEFAULT_ADAPTER_ENABLED",
    "DEFAULT_COMMAND_ALLOW_SPACE_PREFIX",
    "DEFAULT_COMMAND_CASE_SENSITIVE",
    "DEFAULT_COMMAND_DISPATCHER_PRIORITY",
    "DEFAULT_COMMAND_IGNORE_OTHER_MENTIONS",
    "DEFAULT_COMMAND_MUST_AT_BOT",
    "DEFAULT_COMMAND_PREFIX",
    "DEFAULT_CONFIG_FILE_PATH",
    "DEFAULT_CORS_HEADERS",
    "DEFAULT_CORS_MAX_AGE_SECS",
    "DEFAULT_CORS_METHODS",
    "DEFAULT_CORS_ORIGINS",
    "DEFAULT_EVENT_SOURCE",
    "EVENT_ADAPTER_EVENT_BLOCKED",
    "EVENT_CLIENT_REQUEST_FAILED",
    "EVENT_CLIENT_REQUEST_SUCCESS",
    "EVENT_CLIENT_WS_CONNECT",
    "EVENT_CONNECTION_GROUP_JOINED",
    "EVENT_CONNECTION_GROUP_LEFT",
    "EVENT_CONNECTION_REGISTERED",
    "EVENT_CONNECTION_UNREGISTERED",
    "EVENT_CORE_INIT_STAGE",
    "EVENT_I18N_LANGUAGE_CHANGED",
    "EVENT_ADAPTER_RELOAD",
    "EVENT_ADAPTER_ROLLBACK",
    "EVENT_MODULE_RELOAD",
    "EVENT_MODULE_ROLLBACK",
    "EVENT_STORAGE_READY",
    "EVENT_STORAGE_RECOVERED",
    "EVENT_STORAGE_UNREACHABLE",
    "DEFAULT_HANDLER_DRAIN_TIMEOUT_SECS",
    "DEFAULT_HANDLER_MAX_CONCURRENCY",
    "DEFAULT_HANDLER_PRIORITY",
    "HANDLER_QUEUE_MAX_PENDING",
    "HANDLER_QUEUE_OVERFLOW_WARN_INTERVAL_SECS",
    "DEFAULT_BROADCAST_CONCURRENCY",
    "DEFAULT_BROADCAST_TIMEOUT_SECS",
    "CONNECTION_ID_HEX_CHARS",
    "CLIENT_LATENCY_SAMPLES_MAX",
    "STORAGE_TXN_BEGIN_TIMEOUT_SECS",
    "DEFAULT_CONNECTION_CLOSE_TIMEOUT_SECS",
    "DEFAULT_HTTP_CLIENT_CONNECT_TIMEOUT_SECS",
    "DEFAULT_HTTP_CLIENT_MAX_RETRIES",
    "DEFAULT_HTTP_CLIENT_RETRY_DELAY_SECS",
    "DEFAULT_HTTP_CLIENT_TIMEOUT_SECS",
    "DEFAULT_HTTP_CLIENT_USER_AGENT",
    "DEFAULT_HTTP_METHODS",
    "DEFAULT_I18N_LANGUAGE",
    "DEFAULT_KV_TABLE_NAME",
    "DEFAULT_LAZY_LOADING_ENABLED",
    "DEFAULT_LOG_BACKUP_COUNT",
    "DEFAULT_LOG_LEVEL",
    "DEFAULT_LOG_MAX_SIZE_MB",
    "DEFAULT_LOG_MEMORY_LIMIT",
    "DEFAULT_LOG_TOTAL_MEMORY_LIMIT",
    "DEFAULT_LOG_ROTATION",
    "DEFAULT_LOG_ROTATION_WHEN",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_MESSAGE_IGNORE_SELF",
    "DEFAULT_MODULE_ENABLED",
    "DEFAULT_MODULE_PRIORITY",
    "DEFAULT_OFFLINE_BOT_EXPIRY_SECS",
    "DEFAULT_OWNER_CANCEL_TIMEOUT_SECS",
    "PENDING_TASK_QUEUE_MAX",
    "SHADOW_EXTRACT_MAX_BYTES",
    "SHADOW_EXTRACT_MAX_ENTRIES",
    "SHADOW_PERSIST_TASKS_MAX",
    "SHADOW_PIP_TIMEOUT_SECS",
    "SHADOW_WHL_MAX_BYTES",
    "DEFAULT_PROACTIVE_GC_FULL_EVERY",
    "DEFAULT_PROACTIVE_GC_GEN0_MIN",
    "DEFAULT_PROACTIVE_GC_GENERATION",
    "DEFAULT_PROACTIVE_GC_IDLE_ONLY",
    "DEFAULT_PROACTIVE_GC_INTERVAL_SECS",
    "DEFAULT_PROACTIVE_GC_MEMORY_GROWTH_MB",
    "DEFAULT_RATE_LIMIT_CLEANUP_INTERVAL_SECS",
    "DEFAULT_RATE_LIMIT_MAX_REQUESTS",
    "DEFAULT_RATE_LIMIT_WINDOW_SECS",
    "DEFAULT_SECURITY_HEADERS",
    "DEFAULT_SEND_METHOD",
    "DEFAULT_SEND_TARGET_TYPE",
    "DEFAULT_SERVER_AUTO_START",
    "DEFAULT_SERVER_HOST",
    "DEFAULT_SERVER_PORT",
    "DEFAULT_STRICT_MODE",
    "DEFAULT_UNINIT_TIMEOUT_SECS",
    "DEFAULT_USE_GLOBAL_DB",
    "DEFAULT_STORAGE_BACKEND",
    "FILE_ID_PREFIX",
    "DEFAULT_FILE_BACKEND",
    "DEFAULT_FILE_ENABLED",
    "DEFAULT_FILE_DIR",
    "DEFAULT_FILE_QUOTA_MB",
    "DEFAULT_FILE_MAX_FILE_MB",
    "DEFAULT_FILE_CLEANUP_INTERVAL_SECS",
    "DEFAULT_FILE_TTL_HOURS",
    "DEFAULT_FILE_INBOUND_PIN",
    "FILE_DOWNLOAD_TIMEOUT_SECS",
    "FILE_FRAG_SESSION_TTL_SECS",
    "FILE_FRAG_MAX_SESSIONS",
    "DEFAULT_STORAGE_MYSQL_CHARSET",
    "DEFAULT_STORAGE_MYSQL_DATABASE",
    "DEFAULT_STORAGE_MYSQL_HOST",
    "DEFAULT_STORAGE_MYSQL_PASSWORD",
    "DEFAULT_STORAGE_MYSQL_POOL_MAX",
    "DEFAULT_STORAGE_MYSQL_POOL_MIN",
    "DEFAULT_STORAGE_MYSQL_PORT",
    "DEFAULT_STORAGE_MYSQL_USER",
    "DEFAULT_STORAGE_PG_DATABASE",
    "DEFAULT_STORAGE_PG_HOST",
    "DEFAULT_STORAGE_PG_PASSWORD",
    "DEFAULT_STORAGE_PG_POOL_MAX",
    "DEFAULT_STORAGE_PG_POOL_MIN",
    "DEFAULT_STORAGE_PG_PORT",
    "DEFAULT_STORAGE_PG_USER",
    "DEFAULT_WAIT_REPLY_CMDPASS",
    "ACTIVATE_RETRY_COOLDOWN_SECS",
    "DEFAULT_WAIT_TIMEOUT_SECS",
    "DEFAULT_INTERACTION_CHECKPOINT_TTL_SECS",
    "CONVERSATION_CHECKPOINT_GC_INTERVAL_SECS",
    "DEFAULT_INTERACTION_LEASE_TTL_SECS",
    "DEFAULT_TRANSCRIPT_ENABLED",
    "DEFAULT_TRANSCRIPT_MAX_PER_SESSION",
    "DEFAULT_TRANSCRIPT_TTL_HOURS",
    "DEFAULT_TRANSCRIPT_SELF_ECHO",
    "TRANSCRIPT_FLUSH_MAX_BATCH",
    "TRANSCRIPT_FLUSH_INTERVAL_SECS",
    "TRANSCRIPT_BUFFER_MAX_ROWS",
    "TRANSCRIPT_EXIT_FLUSH_TIMEOUT_SECS",
    "TRANSCRIPT_OUTBOUND_META_KEYS",
    "TRANSCRIPT_MESSAGE_MAX_CHARS",
    "RECORDS_TABLE",
    "DEFAULT_RECORDS_ENABLED",
    "DEFAULT_RECORDS_API",
    "DEFAULT_RECORDS_CONNECTION",
    "DEFAULT_RECORDS_EVENTS",
    "DEFAULT_RECORDS_META_EVENTS",
    "DEFAULT_RECORDS_MAX_ROWS",
    "DEFAULT_RECORDS_TTL_HOURS",
    "RECORDS_FLUSH_MAX_BATCH",
    "RECORDS_FLUSH_INTERVAL_SECS",
    "RECORDS_BUFFER_MAX_ROWS",
    "RECORDS_EXIT_FLUSH_TIMEOUT_SECS",
    "RECORDS_OWNER",
    "RECORDS_RETENTION_INTERVAL",
    "RECORDS_PARAM_MAX_CHARS",
    "RECORDS_PARAM_MAX_COUNT",
    "RECORDS_DETAIL_MAX_CHARS",
    "RECORDS_EVENT_TEXT_MAX_CHARS",
    "RECORDS_EVENT_FIELDS_MAX_COUNT",
    "UNLOAD_LOCK_WAIT_TIMEOUT_SECS",
    "DEFAULT_MODULE_CALL_TIMEOUT_SECS",
    "MODULE_CALL_TIMEOUT_UNSET",
    "DEFAULT_EVENT_DEDUPE_CAPACITY",
    "DEFAULT_EVENT_DEDUPE_ENABLED",
    "DEFAULT_EVENT_DEDUPE_TTL_SECS",
    "DEFAULT_CROSS_RECEIPT_WINDOW_SECS",
    "DEFAULT_CROSS_RECEIPT_CAPACITY",
    "DEFAULT_CROSS_RECEIPT_POLICY",
    "DEFAULT_MAX_SESSION_REMINDERS",
    "DEFAULT_WS_AUTO_ACCEPT",
    "DEFAULT_WS_CLIENT_CONNECT_TIMEOUT_SECS",
    "DEFAULT_WS_CLIENT_HEARTBEAT_SECS",
    "DETAIL_TYPE_CONNECT",
    "DETAIL_TYPE_DISCONNECT",
    "DETAIL_TYPE_FRIEND",
    "DETAIL_TYPE_FRIEND_DECREASE",
    "DETAIL_TYPE_FRIEND_INCREASE",
    "DETAIL_TYPE_GROUP",
    "DETAIL_TYPE_GROUP_MEMBER_DECREASE",
    "DETAIL_TYPE_GROUP_MEMBER_INCREASE",
    "DETAIL_TYPE_HEARTBEAT",
    "DETAIL_TYPE_PRIVATE",
    "DETAIL_TYPE_USER",
    "ENV_SUPERVISED",
    "ENV_SCRIPT_RELOAD",
    "EVENT_MEDIA_SEGMENT_TYPES",
    "EVENT_TYPE_MESSAGE",
    "EVENT_TYPE_META",
    "EVENT_TYPE_NOTICE",
    "EVENT_TYPE_REQUEST",
    "FALLBACK_IPV4",
    "FALLBACK_IPV6_HOST",
    "HANDLER_SLOW_THRESHOLD_SECS",
    "HARD_RESTART_EXIT_CODE",
    "LIFECYCLE_TIMER_CORE_INIT",
    "LIFECYCLE_TIMER_CORE_UNINIT",
    "LOGGER_NAME",
    "LOG_FILE_DATEFMT",
    "LOG_FILE_FORMAT",
    "LOG_MESSAGE_TRUNCATE_CHARS",
    "LOG_RICH_THEME",
    "LOG_TIME_FORMAT",
    "MODULE_DORMANCY_SWEEP_INTERVAL_SECS",
    "MODULE_DORMANCY_SLEEP_LOCK_TIMEOUT_SECS",
    "MODULE_RELOAD_PRECHECK_MAX_FILES",
    "MODULE_SOURCE_PLUGIN_FOLDER",
    "MODULE_SOURCE_RUNTIME",
    "FILE_WATCHER_IGNORED_DIRS",
    "FILE_WATCH_POLL_INTERVAL_SECS",
    "FILE_RELOAD_DEBOUNCE_SECS",
    "PLUGIN_RELOAD_RETRY_DELAY_SECS",
    "AUTO_RELOAD_POLL_INTERVAL_SECS",
    "AUTO_RELOAD_TRIGGER_COOLDOWN_SECS",
    "POLLING_ADAPTER_BACKOFF_BASE_SECS",
    "POLLING_ADAPTER_BACKOFF_MAX_SECS",
    "WEBHOOK_ADAPTER_PATH_PREFIX",
    "ACCOUNT_ADAPTER_RECONNECT_BASE_SECS",
    "ACCOUNT_ADAPTER_RECONNECT_MAX_SECS",
    "ACCOUNT_ADAPTER_STABLE_SECS",
    "ACCOUNT_ADAPTER_SHUTDOWN_JOIN_TIMEOUT_SECS",
    "RETCODE_NOT_IMPLEMENTED",
    "RETCODE_BAD_REQUEST",
    "RETCODE_UNSUPPORTED_PARAM",
    "RETCODE_OK",
    "RETCODE_PERMISSION_DENIED",
    "RETCODE_SDK_FAILURE",
    "SERVER_SHUTDOWN_TIMEOUT_SECS",
    "ROUTER_RELOAD_STARTUP_TIMEOUT_SECS",
    "ROUTER_STARTUP_POLL_INTERVAL_SECS",
    "ROUTER_PORT_PROBE_TIMEOUT_SECS",
    "SQLITE_BUSY_TIMEOUT_MS",
    "SQLITE_DEFAULT_JOURNAL_MODE",
    "SQLITE_DEFAULT_SYNCHRONOUS_MODE",
    "SQLITE_JOURNAL_MODES",
    "SQLITE_SYNCHRONOUS_MODES",
    "STORAGE_SYNC_IN_ASYNC_WARN_COOLDOWN_SECS",
    "STRICT_SYNC_IN_ASYNC_DEFAULT",
    "SYNC_IN_ASYNC_BRIDGE_WAIT_SECS",
    "STORAGE_THREAD_BRIDGE_POOL_SIZE",
    "STORAGE_SYNC_WARN_SITES_CAPACITY",
    "STORAGE_TXN_SLOW_WARN_SECS",
    "STORAGE_TXN_COMMIT_TIMEOUT_SECS",
    "MODULE_ASYNC_INIT_WAIT_TIMEOUT_SECS",
    "CONFIG_WATCH_INTERVAL_SECS",
    "DEFAULT_LOG_DIR",
    "CONFIG_MALFORMED_WARN_COOLDOWN_SECS",
    "DEFAULT_PLUGINS_DIR_NAME",
    "DEFAULT_COLLECT_TIMEOUT_PER_FIELD_SECS",
    "DEFAULT_MEMORY_TRACING",
    "SHADOW_OVERLAY_MAX_ENTRIES",
    "SHADOW_LEDGER_MAX_PER_OWNER",
    "SHADOW_MODULE_PREFIX",
    "TRANSCRIPT_TEXT_MAX_CHARS",
    "TRANSCRIPT_RETENTION_INTERVAL",
    "TRANSCRIPT_OWNER",
    "FRAMEWORK_OWNERS",
    "MEMORY_SNAPSHOT_LABELS_MAX",
    "MEMORY_SNAPSHOT_TOP_SITES",
    "STATUS_FAILED",
    "STATUS_OK",
    "STORAGE_MAX_LIST_INDEX",
    "TEXT_METHOD_INDICATORS",
    "UNINIT_SETTLE_DELAY_SECS",
    "UNKNOWN_PLATFORM",
    "UNKNOWN_VERSION",
    "STORAGE_BRIDGE_JOIN_TIMEOUT_SECS",
    "UVICORN_COMPAT_RANGE",
    "WILDCARD_IPV4",
    "WILDCARD_IPV6",
    "WS_CLOSE_INTERNAL_ERROR",
    "WS_CLOSE_POLICY_VIOLATION",
]
