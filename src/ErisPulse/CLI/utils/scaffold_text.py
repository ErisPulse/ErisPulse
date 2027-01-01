"""
脚手架模板多语言文案

`epsdk create` 生成的模块/适配器模板里的注释、docstring 与日志消息
跟随脚手架用户的语言。本模块用独立类集中维护这些文案，避免散落在
``create.py`` 模板字符串里难以维护。

语言代码沿用 CLI i18n 的 5 种：zh-CN / zh-TW / en / ja / ru。
用户语言未知时回退英文（en）。

{!--< internal-use >!--}
{!--< /internal-use >!--}
"""

from typing import Any

# 支持的脚手架文案语言（与 CLI i18n 一致）
SCAFFOLD_LANGS: tuple[str, ...] = ("zh-CN", "zh-TW", "en", "ja", "ru")

# 缺省语言
DEFAULT_SCAFFOLD_LANG: str = "en"

# 每个文案键的默认值（英文），用作缺失语言时的兜底
_EN_FALLBACK: dict[str, str] = {
    # ---- 模块模板 ----
    "module.doc": "{name} module\n\nInherits from BaseModule with standardized lifecycle "
    "and event handling. Config is managed declaratively via ConfigClass (read live "
    "through self.cfg); translation keys are declared in I18nClass.",
    "module.meta_doc": "Returns module intro metadata (returns a ModuleMeta config class "
    "instance, aligned with get_load_strategy returning ModuleLoadStrategy).",
    "module.config_doc": "{name} module config",
    "module.config_hint": "Config class declared as a nested class (needs @dataclass); "
    "the framework auto-detects ConfigClass.",
    "module.i18n_hint": "I18nClass declares translation keys; the framework auto-registers "
    "them. Keys referenced by config description / command help must be declared here.",
    "module.config_updated_doc": "Called when module config hot-reloads",
    "module.on_load_doc": "Called when the module is loaded",
    "module.on_unload_doc": "Called when the module is unloaded (event['reason'] tells why: unload / reload / disable / cascade / dormant / load-failed)",
    "module.log.init_done": "{name} initialized",
    "module.log.loaded": "Module loaded: {event}",
    "module.log.unloaded": "Module unloaded: {event}",
    "module.log.config_updated": "Module config hot-reloaded",
    "module.log.private_message": "Received private message: {content}",
    "module.log.friend_add": "New friend added: {nickname}",
    "module.roll_hint": "Declarative args/options example: args= declares positional parameters, "
    "options= declares options; the framework parses, type-converts and injects them by name "
    "(types: str/int/float/bool/literal/duration/rest)",
    "module.signin_pattern": "signin*",
    # ---- 适配器模板 ----
    "adapter.doc": "{name} adapter\n\nInherits from BaseAdapter with declarative config "
    "(ConfigClass), SendDSL-style chained calls and bot status tracking.",
    "adapter.config_doc": "{name} adapter config",
    "adapter.config_hint": "Config class declared as a nested class (needs @dataclass); "
    "the framework auto-detects ConfigClass.",
    "adapter.i18n_hint": "I18nClass declares translation keys; the framework auto-registers "
    "them. Keys referenced by config description must be declared here.",
    "adapter.converter_doc": "{name} event converter\n\nConverts platform-native events to "
    "the OneBot12 standard format using BaseConverter helpers.",
    "adapter.dsl.send_doc": "Send message DSL\n\nAt / AtAll / Reply / Using / To are handled "
    "by the framework base class. Standard send methods (Text/Image/Voice/Video/File/Location) are "
    "inherited from the SendDSL base class, delegating to Raw_ob12 by default, so no need to "
    "re-implement. Use self._apply_modifiers(message) to merge modifiers into the message "
    "segments. Use self.send_context to get the send context (target_type, target_id, "
    "account_id).\n\nSupports chained calls:\n"
    'Send.To("group", "123").At("456").Reply("789").Text("hi")',
    "adapter.dsl.send_std_methods_hint": "Standard send methods (Text/Image/Voice/Video/File/Location) "
    "are inherited from the base class, delegating to Raw_ob12 by default.",
    "adapter.dsl.send_override_hint": "To use platform-specific logic, override a single method:",
    "adapter.dsl.send_extra_methods_hint": "You can add platform-specific send methods "
    "(recognized by event.supports()):",
    "adapter.dsl.request_doc": "Request action DSL\n\nAdapters should override accept / reject "
    "to implement platform-specific request handling logic. If the platform does not support "
    "request operations, this inner class may be omitted. The base class returns retcode=10002 "
    "(unsupported operation) by default.",
    "adapter.dsl.api_doc": "Standard API actions DSL\n\nProvides cross-platform OneBot12 "
    "standard actions (info queries / group management / message management / file operations). "
    "The default implementation delegates to call_api; adapters may override individual methods "
    'to map to platform-native APIs. Platform extension actions are invoked via call("prefix.action", **params).',
    "adapter.dsl.api_std_methods_hint": "Standard methods (get_user_info / get_group_info / "
    "delete_message, etc.) are inherited from the base class,",
    "adapter.dsl.api_override_hint": "delegating to call_api by default. Override individual "
    "methods for platform-specific logic:",
    "adapter.log.config_updated": "Adapter config hot-reloaded",
    "adapter.log.starting": "Starting adapter",
    "adapter.log.ws_registered": "WebSocket route registered",
    "adapter.log.bot_connected": "Bot connected",
    "adapter.log.connection_lost": "Connection lost",
    "adapter.log.bot_disconnected": "Bot disconnected",
    "adapter.log.shutdown": "Adapter shut down",
    "adapter.log.api_call_failed": "API call failed: {error}",
    # ---- 适配器通信模式模板（--template polling / webhook）----
    "adapter.polling.doc": "{name} adapter (HTTP polling mode)\n\nInherits from PollingAdapter: "
    "the base class manages the polling loop (start/shutdown, exponential backoff on fetch "
    "failure); you only implement fetch_events / convert_one and call_api.",
    "adapter.polling.fetch_doc": "Fetch a batch of platform-native events (one API call,\n"
    "e.g. getUpdates; return [] when nothing new; exceptions are handled by the base class backoff)",
    "adapter.polling.convert_one_doc": "Convert one raw event to the OneBot12 standard format\n"
    "(return None to skip events you do not care about)",
    "adapter.webhook.doc": "{name} adapter (HTTP webhook mode)\n\nInherits from WebhookAdapter: "
    "the base class registers the receive route on the framework router (POST /<platform>/webhook, "
    "auto-cleaned on unload); you only implement convert (and optionally verify_request) and call_api.",
    "adapter.webhook.convert_doc": "Convert one webhook payload to the OneBot12 standard format\n"
    "(return None to skip payloads you do not care about)",
    "adapter.webhook.verify_doc": "Callback verification hook (return False to reject with 403;\n"
    "defaults to accept-all — override for signature / token verification)",
    "adapter.account.doc": "{name} adapter (per-account connection mode)\n\nInherits from AccountAdapter: "
    "the base class starts one task per enabled account and handles reconnection backoff, task cleanup "
    "and offline reporting; you only implement open_account, run_account and call_api.",
    "adapter.account.ready_doc": "Optional hook: whether this account is ready to start "
    "(return False to skip it)",
    "adapter.account.open_doc": "Open the connection for one account: log in, detect the bot id, report online\n"
    "(raise to signal that this attempt failed; the base class retries with backoff)",
    "adapter.account.run_doc": "Receive events on this account's connection; return or raise when the link drops\n"
    "(the base class reconnects — no retry logic needed here)",
    "adapter.account.close_doc": "Optional hook: close the account-level connection "
    "(offline reporting is done by the base class)",
    "adapter.account.log.token_missing": "Account {name} has no token configured, skipped",
    # ---- init 生成物文案（config.toml / main.py / .gitignore / README 等）----
    "init.ssl_placeholder": "# Paste your certificate/key PEM content into this file, "
    "or fill ssl_cert/ssl_key inline in the config",
    "init.config_toml_header": "# ErisPulse configuration file\n"
    "# See config.full.example for the full configuration reference",
    "init.main_docstring": '"""\n{display_name} main program\n\n'
    'This main program file was generated automatically by ErisPulse\n"""',
    "init.gitignore_section_venv": "# Virtual environments and local env files",
    "init.gitignore_section_cache": "# Tool caches",
    "init.gitignore_section_runtime": "# ErisPulse runtime data (config and logs contain "
    "sensitive info, keep out of VCS)",
    "init.gitignore_section_editor": "# Editor and system files",
    "init.readme_body": "# {display_name}\n\nAn ErisPulse project.\n\n```bash\nepsdk run\n```\n",
    # ---- init 完整配置示例注释 ----
    "cfg.header.title": "# ErisPulse Full Configuration Example",
    "cfg.header.desc": "# This file shows all available config items and their defaults",
    "cfg.header.usage": "# To use: copy the items you need into config.toml and modify as needed",
    "cfg.section.server": "# ==================== Server ====================",
    "cfg.section.logger": "# ==================== Logging ====================",
    "cfg.section.storage": "# ==================== Storage ====================",
    "cfg.section.storage_backends": "# ---- Storage backend params (declared by each registered backend; only the one selected by \"backend\" takes effect) ----",
    "cfg.section.file": "# ==================== File (OB12 file model default backend) ====================",
    "cfg.section.event": "# ==================== Events ====================",
    "cfg.section.framework": "# ==================== Framework ====================",
    "cfg.section.transcript": "# ==================== Transcript (session inbox) ====================",
    "cfg.section.router": "# ==================== Router ====================",
    "cfg.section.adapter_status": "# ==================== Adapter Status ====================",
    "cfg.section.module_status": "# ==================== Module Status ====================",
    "cfg.section.components": "# ==================== Installed Components (declarative, auto-generated) ====================",
    "cfg.section.components_hint": "# Rendered from each installed adapter/module ConfigClass; example: fields only live here (not auto-persisted to config.toml)",
    "cfg.server.host": "Listen address",
    "cfg.server.port": "Listen port",
    "cfg.server.auto_start": "Auto start HTTP server (set false for pure WS/polling adapters)",
    "cfg.server.ssl_certfile": "SSL cert file path (empty = disabled)",
    "cfg.server.ssl_keyfile": "SSL key file path (empty = disabled)",
    "cfg.server.ssl_inline_hint": "# Default certs live in config/ssl/ (relative paths follow the project dir). "
    "Alternatively use inline PEM below (takes priority over paths):",
    "cfg.logger.level": "Log level: DEBUG/INFO/WARNING/ERROR",
    "cfg.logger.log_files": "Log file list, e.g. [\"logs/app.log\"] (mutually exclusive with log_dir, higher priority)",
    "cfg.logger.log_dir": "Log directory, e.g. \"logs\" (enables auto rotation)",
    "cfg.logger.log_rotation": "Rotation mode: \"size\" / \"date\" / \"none\"",
    "cfg.logger.log_max_size_mb": "size mode: max file size (MB)",
    "cfg.logger.log_backup_count": "Number of rotated log files to keep",
    "cfg.logger.log_rotation_when": "date mode: rotation period S/M/H/D/midnight",
    "cfg.logger.memory_limit": "In-memory log entries limit per module (0 = disable in-memory logs)",
    "cfg.logger.total_memory_limit": "Global in-memory log entries limit across all modules (0 = unlimited)",
    "cfg.storage.use_global_db": "Use global database",
    "cfg.storage.backend": "Storage backend name: \"sqlite\" (default) / \"mysql\" / \"postgres\" / installed external backends",
    "cfg.event.ignore_self": "Ignore self messages",
    "cfg.command.prefix": "Command prefix",
    "cfg.command.case_sensitive": "Case sensitive",
    "cfg.command.allow_space_prefix": "Allow spaces before prefix",
    "cfg.command.must_at_bot": "Must @bot to trigger",
    "cfg.command.ignore_other_mentions": "Ignore commands that open with a mention of another account (mention as command arguments is unaffected)",
    "cfg.framework.enable_lazy_loading": "Enable module lazy loading (default true)",
    "cfg.framework.plugins_dir": "Local plugins folder (relative to project root, string or list)",
    "cfg.framework.uninit_timeout": "Unified uninit/graceful-shutdown timeout (secs), covers:",
    "cfg.framework.uninit_timeout_line1": "#   - per-module on_unload / per-adapter shutdown force-kill timeout",
    "cfg.framework.uninit_timeout_line2": "#   - uninit() overall flow timeout",
    "cfg.framework.strict_mode": "Strict mode (reject loading modules/adapters not whitelisted)",
    "cfg.framework.strict_mode_exceptions": "Modules/adapters exempted in strict mode",
    "cfg.framework.handler_max_concurrency": "Max concurrent event handlers",
    "cfg.framework.handler_queue_max_pending": "Max pending handler tasks before dropping (event burst backpressure, 0 = unlimited)",
    "cfg.framework.serial_sessions": "Run message handlers of the same session strictly in arrival order (serial per-session queue)",
    "cfg.framework.serial_scope": "Serial queue key scope: \"user\" (per user in session) / \"session\" (whole group/channel)",
    "cfg.framework.serial_max_hold": "Force-release a serial turn after holding the session for this many seconds (0 = unlimited)",
    "cfg.framework.proactive_gc_interval": "Proactive GC interval (secs, 0 disables)",
    "cfg.framework.proactive_gc_generation": "Regular collection generation (0/1/2)",
    "cfg.framework.proactive_gc_full_every": "Full collection every N rounds (0 disables)",
    "cfg.framework.proactive_gc_memory_growth_mb": "Full collection memory growth threshold (0 = unlimited)",
    "cfg.framework.proactive_gc_idle_only": "Skip Python GC during event bursts",
    "cfg.framework.proactive_gc_gen0_min": "gen0 garbage minimum, skip if below",
    "cfg.framework.offline_bot_expiry": "Offline bot expiry cleanup (secs)",
    "cfg.framework.watch_ignore_dirs": "Hot-reload file-watch ignored dirs (commented out = built-in list)",
    "cfg.framework.watch_ignore_dirs_line1": "#   Non-empty list replaces the built-in list entirely; [] disables ignoring",
    "cfg.framework.watch_ignore_dirs_line2": "uncomment to override the built-in ignore list",
    "cfg.framework.watch_include_plugin_dirs": "CLI --reload delegates plugin dirs to the plugin hot-reload watcher",
    "cfg.framework.cross_account_policy": "Cross-account duplicate receipt policy for multi-account adapters: "
    '"off" = dispatch every copy (default) / "mark" = annotate later copies with multi_receipt field '
    'or "drop" = discard later copies at dispatch',
    "cfg.transcript.enabled": "Auto record inbound/outbound messages per session (history stays queryable when disabled)",
    "cfg.transcript.max_per_session": "Max records kept per session",
    "cfg.transcript.ttl_hours": "Global expiry (hours), lazily cleaned",
    "cfg.transcript.self_echo": "Inbound bot self-echo (self.user_id == user_id, e.g. OneBot report-self-message) handling: "
    "\"bot\" = record as bot with meta.self_echo / \"skip\" = don't record / \"user\" = record as user (legacy)",
    "cfg.section.records": "# ==================== Records (event ledger) ====================",
    "cfg.records.enabled": "Event ledger master switch (API calls / connection state / inbound non-message events)",
    "cfg.records.api": "Adapter API calls (action / status / duration / redacted param summary)",
    "cfg.records.connection": "Connection state (adapter and bot online/offline, WebSocket connect/disconnect)",
    "cfg.records.events": "Inbound non-message events (notice / request; message bodies live in the transcript)",
    "cfg.records.meta_events": "Archive meta heartbeat events (high volume, off by default)",
    "cfg.records.max_rows": "Max rows kept in the ledger (keeps newest; 0 = no row cap)",
    "cfg.records.ttl_hours": "Global expiry (hours, 0 = never), lazily cleaned",
}

# 多语言文案表（缺失语言时回退 _EN_FALLBACK）
_TRANSLATIONS: dict[str, dict[str, str]] = {
    "zh-CN": {
        "module.doc": "{name}模块\n\n继承自 BaseModule 基类，实现了标准化的模块生命周期管理和事件处理。"
        "使用声明式配置管理（ConfigClass），通过 self.cfg 实时读取配置；"
        "通过 I18nClass 声明翻译键。",
        "module.meta_doc": "返回模块介绍元信息（返回 ModuleMeta 配置类实例，与 get_load_strategy 返回 ModuleLoadStrategy 对齐）。",
        "module.config_doc": "{name} 模块配置",
        "module.config_hint": "配置类以嵌套类形式声明（需 @dataclass 装饰），框架自动识别 ConfigClass。",
        "module.i18n_hint": "I18nClass 声明翻译键，框架自动注册；配置描述/命令帮助引用的键必须在此声明。",
        "module.config_updated_doc": "模块配置热更新时调用",
        "module.on_load_doc": "模块被加载时调用",
        "module.on_unload_doc": "模块被卸载时调用（event['reason'] 标明来意：unload / reload / disable / cascade / dormant / load-failed）",
        "module.log.init_done": "{name} 初始化完成",
        "module.log.loaded": "模块已加载: {event}",
        "module.log.unloaded": "模块已卸载: {event}",
        "module.log.config_updated": "模块配置已热更新",
        "module.log.private_message": "收到私聊消息: {content}",
        "module.log.friend_add": "新好友添加: {nickname}",
        "module.roll_hint": "声明式参数与选项示例：args= 声明位置参数、options= 声明选项，"
        "框架自动解析、类型转换并按名注入处理器参数（类型：str/int/float/bool/literal/duration/rest）",
        "module.signin_pattern": "签到*",
        "adapter.doc": "{name} 适配器\n\n继承自 BaseAdapter 基类，使用声明式配置管理（ConfigClass），"
        "实现了 SendDSL 风格的链式调用接口和 Bot 状态追踪。",
        "adapter.config_doc": "{name} 适配器配置",
        "adapter.config_hint": "配置类以嵌套类形式声明（需 @dataclass 装饰），框架自动识别 ConfigClass。",
        "adapter.i18n_hint": "I18nClass 声明翻译键，框架自动注册；配置描述引用的键必须在此声明。",
        "adapter.converter_doc": "{name} 事件转换器\n\n使用 BaseConverter 辅助方法，将平台原生事件转换为 OneBot12 标准格式。",
        "adapter.dsl.send_doc": "Send 消息发送 DSL\n\nAt / AtAll / Reply / Using / To 由框架基类内置处理。"
        "标准发送方法（Text/Image/Voice/Video/File/Location）已从 SendDSL 基类继承，"
        "默认委托给 Raw_ob12，无需重复实现。"
        "使用 self._apply_modifiers(message) 合并修饰器到消息段。"
        "使用 self.send_context 获取发送上下文 (target_type, target_id, account_id)。\n\n"
        "支持链式调用:\n"
        'Send.To("group", "123").At("456").Reply("789").Text("hi")',
        "adapter.dsl.send_std_methods_hint": "标准发送方法（Text/Image/Voice/Video/File/Location）已从基类继承，默认委托给 Raw_ob12。",
        "adapter.dsl.send_override_hint": "如需平台特定逻辑，可覆盖单个方法：",
        "adapter.dsl.send_extra_methods_hint": "可添加平台特有的发送方法（会被 event.supports() 识别）：",
        "adapter.dsl.request_doc": "Request 请求操作 DSL\n\n适配器应重写 accept / reject 实现平台特定的请求处理逻辑。"
        "如果平台不支持请求操作，可不实现此内部类。"
        "基类默认返回 retcode=10002（不支持的操作）。",
        "adapter.dsl.api_doc": "标准 API 动作 DSL\n\n提供跨平台的 OneBot12 标准动作（信息查询/群管理/消息管理/文件操作）。"
        "默认实现委托给 call_api，适配器可覆盖单个方法映射到平台原生 API。"
        '平台扩展动作通过 call("prefix.action", **params) 调用。',
        "adapter.dsl.api_std_methods_hint": "标准方法（get_user_info / get_group_info / delete_message 等）已从基类继承，",
        "adapter.dsl.api_override_hint": "默认委托给 call_api。如需平台特定逻辑，可覆盖单个方法：",
        "adapter.log.config_updated": "适配器配置已热更新",
        "adapter.log.starting": "正在启动适配器",
        "adapter.log.ws_registered": "WebSocket 路由已注册",
        "adapter.log.bot_connected": "Bot 已连接",
        "adapter.log.connection_lost": "连接已断开",
        "adapter.log.bot_disconnected": "Bot 已断开",
        "adapter.log.shutdown": "适配器已关闭",
        "adapter.log.api_call_failed": "API 调用失败: {error}",
        "adapter.polling.doc": "{name} 适配器（HTTP 轮询模式）\n\n继承 PollingAdapter：轮询循环"
        "（start/shutdown、拉取失败指数退避）由基类管理，只需实现 fetch_events / convert_one 与 call_api。",
        "adapter.polling.fetch_doc": "拉取一批平台原生事件（一次 API 调用，如 getUpdates；\n无新事件返回空列表；抛出的异常由基类统一退避处理）",
        "adapter.polling.convert_one_doc": "单条原生事件转 OneBot12 标准格式\n（不关心的事件返回 None 跳过）",
        "adapter.webhook.doc": "{name} 适配器（HTTP 回调模式）\n\n继承 WebhookAdapter：接收路由"
        "（POST /<平台名>/webhook，卸载自动清理）由基类注册，只需实现 convert（可选覆写 verify_request）与 call_api。",
        "adapter.webhook.convert_doc": "单条回调载荷转 OneBot12 标准格式\n（不关心的载荷返回 None 跳过）",
        "adapter.webhook.verify_doc": "回调校验钩子（返回 False 时以 403 回绝；默认放行——\n需要签名 / Token 校验时覆写）",
        "adapter.account.doc": "{name} 适配器（按账户连接模式）\n\n继承 AccountAdapter：基类为每个启用的账户各起一个任务，负责重连退避、任务回收与下线上报；\n只需实现 open_account、run_account 与 call_api。",
        "adapter.account.ready_doc": "可选钩子：账户是否具备启动条件（返回 False 时跳过该账户）",
        "adapter.account.open_doc": "为单个账户建连：登录、探测 bot_id、上报上线\n（抛出异常表示本次建连失败，基类按退避重试）",
        "adapter.account.run_doc": "在该账户的连接上接收事件；连接断开时返回或抛出异常即可\n（重连由基类负责，这里不写重试）",
        "adapter.account.close_doc": "可选钩子：关闭账户级连接（下线上报由基类完成）",
        "adapter.account.log.token_missing": "账户 {name} 未配置 token，已跳过",
        "init.ssl_placeholder": "# 将你的证书/密钥 PEM 内容粘贴到本文件，或在配置中改用 ssl_cert/ssl_key 内联填写",
        "init.config_toml_header": "# ErisPulse 配置文件\n# 完整配置示例请参考 config.full.example",
        "init.main_docstring": '"""\n{display_name} 主程序\n\n这是 ErisPulse 自动生成的主程序文件\n"""',
        "init.gitignore_section_venv": "# 虚拟环境与本地环境",
        "init.gitignore_section_cache": "# 工具缓存",
        "init.gitignore_section_runtime": "# ErisPulse 运行时数据（配置与日志含敏感信息，不入库）",
        "init.gitignore_section_editor": "# 编辑器与系统文件",
        "init.readme_body": "# {display_name}\n\nErisPulse 项目。\n\n```bash\nepsdk run\n```\n",
    "cfg.header.title": "# ErisPulse 完整配置示例",
    "cfg.header.desc": "# 此文件展示所有可用配置项及其默认值",
    "cfg.header.usage": "# 如需使用，将所需配置复制到 config.toml 并按需修改",
    "cfg.section.server": "# ==================== 服务器 ====================",
    "cfg.section.logger": "# ==================== 日志 ====================",
    "cfg.section.storage": "# ==================== 存储 ====================",
    "cfg.section.storage_backends": "# ---- 存储后端参数（各已注册后端的声明式配置；仅 backend 选中的后端生效）----",
    "cfg.section.file": "# ==================== 文件（OB12 文件模型默认后端） ====================",
    "cfg.section.event": "# ==================== 事件系统 ====================",
    "cfg.section.framework": "# ==================== 框架 ====================",
    "cfg.section.transcript": "# ==================== 会话收件箱（transcript） ====================",
    "cfg.section.router": "# ==================== 路由增强 ====================",
    "cfg.section.adapter_status": "# ==================== 适配器状态 ====================",
    "cfg.section.module_status": "# ==================== 模块状态 ====================",
    "cfg.section.components": "# ==================== 已安装组件（声明式自动生成） ====================",
    "cfg.section.components_hint": "# 由各已安装适配器/模块的 ConfigClass 渲染；example: 字段仅记录于此（不会自动写入 config.toml）",
    "cfg.server.host": "监听地址",
    "cfg.server.port": "监听端口",
    "cfg.server.auto_start": "是否自动启动 HTTP 服务器 (纯 WS/轮询适配器可设 false)",
    "cfg.server.ssl_certfile": "SSL 证书路径（留空表示不启用）",
    "cfg.server.ssl_keyfile": "SSL 密钥路径（留空表示不启用）",
    "cfg.server.ssl_inline_hint": "# 默认证书放 config/ssl/ 目录（相对路径跟随项目运行目录）；也可用下方内联 PEM（优先于路径）：",
    "cfg.logger.level": "日志级别: DEBUG/INFO/WARNING/ERROR",
    "cfg.logger.log_files": "日志文件列表, 如 [\"logs/app.log\"]（与 log_dir 互斥，优先级更高）",
    "cfg.logger.log_dir": "日志目录, 如 \"logs\"（设置后自动分段轮转）",
    "cfg.logger.log_rotation": "分段方式: \"size\"(按大小) / \"date\"(按时间) / \"none\"",
    "cfg.logger.log_max_size_mb": "size 模式单文件上限（MB）",
    "cfg.logger.log_backup_count": "保留的历史日志文件数",
    "cfg.logger.log_rotation_when": "date 模式轮转周期: S/M/H/D/midnight",
    "cfg.logger.memory_limit": "单模块内存日志条数上限（0 = 关闭内存日志副本）",
    "cfg.logger.total_memory_limit": "全部模块内存日志总条数上限（0 = 不限，超限淘汰最旧记录）",
    "cfg.storage.use_global_db": "是否使用全局数据库",
    "cfg.storage.backend": "存储后端注册名: \"sqlite\"（默认）/ \"mysql\" / \"postgres\" / 已安装的外部后端",
    "cfg.event.ignore_self": "忽略自身消息",
    "cfg.command.prefix": "命令前缀",
    "cfg.command.case_sensitive": "区分大小写",
    "cfg.command.allow_space_prefix": "允许前缀前有空格",
    "cfg.command.must_at_bot": "必须艾特Bot才触发",
    "cfg.command.ignore_other_mentions": "以 @ 其它账户开头的命令不响应（命令参数里的 @ 不受影响）",
    "cfg.framework.enable_lazy_loading": "启用模块懒加载（默认 true）",
    "cfg.framework.plugins_dir": "本地插件文件夹（相对项目根目录，支持字符串或列表）",
    "cfg.framework.uninit_timeout": "反初始化/优雅收尾统一超时（秒），同时约束：",
    "cfg.framework.uninit_timeout_line1": "#   - 单个模块 on_unload / 单个适配器 shutdown 超时强杀",
    "cfg.framework.uninit_timeout_line2": "#   - uninit() 整体流程兜底超时",
    "cfg.framework.strict_mode": "严格模式（模块/适配器白名单外的拒绝加载）",
    "cfg.framework.strict_mode_exceptions": "严格模式下豁免的模块/适配器",
    "cfg.framework.handler_max_concurrency": "事件处理器同时并发数上限",
    "cfg.framework.handler_queue_max_pending": "待处理处理器任务数上限（洪峰背压，超限丢弃并告警，0 = 不限）",
    "cfg.framework.serial_sessions": "同会话消息事件按到达顺序串行执行（会话级串行队列）",
    "cfg.framework.serial_scope": "串行队列会话键口径：\"user\"（同用户） / \"session\"（同群/同频道全部用户）",
    "cfg.framework.serial_max_hold": "串行回合占用会话执行权的最长时间（秒，超时强制放行同会话后续事件；0 = 不限）",
    "cfg.framework.proactive_gc_interval": "主动 GC 间隔（秒，0 禁用）",
    "cfg.framework.proactive_gc_generation": "常规回收分代 (0/1/2)",
    "cfg.framework.proactive_gc_full_every": "每 N 轮一次全量回收（0 禁用）",
    "cfg.framework.proactive_gc_memory_growth_mb": "全量回收的内存增长门限（0 不设限）",
    "cfg.framework.proactive_gc_idle_only": "事件洪峰时跳过 Python GC",
    "cfg.framework.proactive_gc_gen0_min": "gen0 垃圾量下限，低于则跳过回收",
    "cfg.framework.offline_bot_expiry": "离线 Bot 过期清理（秒）",
    "cfg.framework.watch_ignore_dirs": "热重载文件监控忽略目录（注释掉 = 使用内置默认清单）",
    "cfg.framework.watch_ignore_dirs_line1": "#   非空列表 = 整体替换内置清单；[] = 不忽略任何目录",
    "cfg.framework.watch_ignore_dirs_line2": "取消注释以覆盖内置忽略清单",
    "cfg.framework.watch_include_plugin_dirs": "CLI --reload 将插件目录交给插件热重载监控处理",
    "cfg.framework.cross_account_policy": "多账户适配器的跨账户重复受理策略："
    "\"off\" = 每个副本照常分发（默认）/ \"mark\" = 后续副本注入 multi_receipt 字段"
    " / \"drop\" = 后续副本在分发入口丢弃",
    "cfg.transcript.enabled": "自动记录每会话入站/出站消息（关闭后停止写入，历史仍可查询）",
    "cfg.transcript.max_per_session": "每会话保留的最大条数",
    "cfg.transcript.ttl_hours": "全局过期时间（小时），过期记录惰性清理",
    "cfg.transcript.self_echo": "入站 bot 回声处理（self.user_id == user_id，如 OneBot report-self-message）："
    "\"bot\" = 记为 bot 并标记 meta.self_echo / \"skip\" = 不记录 / \"user\" = 记为 user（旧行为）",
    "cfg.section.records": "# ==================== 事件台账（records） ====================",
    "cfg.records.enabled": "事件台账总开关（API 调用 / 连接状态 / 入站非消息事件的统一落库）",
    "cfg.records.api": "适配器 API 调用记录（动作 / 状态 / 耗时 / 脱敏参数摘要）",
    "cfg.records.connection": "连接状态记录（适配器与 Bot 上下线、WebSocket 连接断开）",
    "cfg.records.events": "入站非消息事件记录（notice / request；消息正文在会话收件箱）",
    "cfg.records.meta_events": "meta 心跳类事件归档（量级大，默认关）",
    "cfg.records.max_rows": "全表保留行数上限（保留最新；0 = 不按条数裁剪）",
    "cfg.records.ttl_hours": "全局过期时间（小时，0 = 永不过期），过期记录惰性清理",
    },
    "zh-TW": {
        "module.doc": "{name}模組\n\n繼承自 BaseModule 基類，實現標準化的模組生命週期管理和事件處理。"
        "使用宣告式設定管理（ConfigClass），透過 self.cfg 即時讀取設定；"
        "透過 I18nClass 宣告翻譯鍵。",
        "module.meta_doc": "回傳模組介紹元資訊（回傳 ModuleMeta 設定類實例，與 get_load_strategy 回傳 ModuleLoadStrategy 對齊）。",
        "module.config_doc": "{name} 模組設定",
        "module.config_hint": "設定類以巢狀類別形式宣告（需 @dataclass 裝飾），框架自動識別 ConfigClass。",
        "module.i18n_hint": "I18nClass 宣告翻譯鍵，框架自動註冊；設定描述/命令說明引用的鍵必須在此宣告。",
        "module.config_updated_doc": "模組設定熱更新時呼叫",
        "module.on_load_doc": "模組被載入時呼叫",
        "module.on_unload_doc": "模組被卸載時呼叫（event['reason'] 標明來意：unload / reload / disable / cascade / dormant / load-failed）",
        "module.log.init_done": "{name} 初始化完成",
        "module.log.loaded": "模組已載入: {event}",
        "module.log.unloaded": "模組已卸載: {event}",
        "module.log.config_updated": "模組設定已熱更新",
        "module.log.private_message": "收到私聊訊息: {content}",
        "module.log.friend_add": "新好友添加: {nickname}",
        "module.roll_hint": "宣告式參數與選項範例：args= 宣告位置參數、options= 宣告選項，"
        "框架自動解析、類型轉換並按名注入處理器參數（類型：str/int/float/bool/literal/duration/rest）",
        "module.signin_pattern": "簽到*",
        "adapter.doc": "{name} 適配器\n\n繼承自 BaseAdapter 基類，使用宣告式設定管理（ConfigClass），"
        "實作 SendDSL 風格的鏈式呼叫介面和 Bot 狀態追蹤。",
        "adapter.config_doc": "{name} 適配器設定",
        "adapter.config_hint": "設定類以巢狀類別形式宣告（需 @dataclass 裝飾），框架自動識別 ConfigClass。",
        "adapter.i18n_hint": "I18nClass 宣告翻譯鍵，框架自動註冊；設定描述引用的鍵必須在此宣告。",
        "adapter.converter_doc": "{name} 事件轉換器\n\n使用 BaseConverter 輔助方法，將平台原生事件轉換為 OneBot12 標準格式。",
        "adapter.dsl.send_doc": "Send 訊息傳送 DSL\n\nAt / AtAll / Reply / Using / To 由框架基類內建處理。"
        "標準傳送方法（Text/Image/Voice/Video/File/Location）已從 SendDSL 基類繼承，"
        "預設委派給 Raw_ob12，無需重複實作。"
        "使用 self._apply_modifiers(message) 合併修飾器到訊息區段。"
        "使用 self.send_context 取得傳送上下文 (target_type, target_id, account_id)。\n\n"
        "支援鏈式呼叫:\n"
        'Send.To("group", "123").At("456").Reply("789").Text("hi")',
        "adapter.dsl.send_std_methods_hint": "標準傳送方法（Text/Image/Voice/Video/File/Location）已從基類繼承，預設委派給 Raw_ob12。",
        "adapter.dsl.send_override_hint": "如需平台特定邏輯，可覆寫單一方法：",
        "adapter.dsl.send_extra_methods_hint": "可新增平台特有的傳送方法（會被 event.supports() 識別）：",
        "adapter.dsl.request_doc": "Request 請求操作 DSL\n\n適配器應覆寫 accept / reject 實作平台特定的請求處理邏輯。"
        "如果平台不支援請求操作，可不實作此內部類別。"
        "基類預設回傳 retcode=10002（不支援的操作）。",
        "adapter.dsl.api_doc": "標準 API 動作 DSL\n\n提供跨平台的 OneBot12 標準動作（資訊查詢/群組管理/訊息管理/檔案操作）。"
        "預設實作委派給 call_api，適配器可覆寫單一方法對應到平台原生 API。"
        '平台擴充動作透過 call("prefix.action", **params) 呼叫。',
        "adapter.dsl.api_std_methods_hint": "標準方法（get_user_info / get_group_info / delete_message 等）已從基類繼承，",
        "adapter.dsl.api_override_hint": "預設委派給 call_api。如需平台特定邏輯，可覆寫單一方法：",
        "adapter.log.config_updated": "適配器設定已熱更新",
        "adapter.log.starting": "正在啟動適配器",
        "adapter.log.ws_registered": "WebSocket 路由已註冊",
        "adapter.log.bot_connected": "Bot 已連線",
        "adapter.log.connection_lost": "連線已斷開",
        "adapter.log.bot_disconnected": "Bot 已斷開",
        "adapter.log.shutdown": "適配器已關閉",
        "adapter.log.api_call_failed": "API 呼叫失敗: {error}",
        "adapter.polling.doc": "{name} 適配器（HTTP 輪詢模式）\n\n繼承 PollingAdapter：輪詢循環"
        "（start/shutdown、拉取失敗指數退避）由基類管理，只需實作 fetch_events / convert_one 與 call_api。",
        "adapter.polling.fetch_doc": "拉取一批平台原生事件（一次 API 呼叫，如 getUpdates；\n無新事件回傳空列表；拋出的例外由基類統一退避處理）",
        "adapter.polling.convert_one_doc": "單條原生事件轉 OneBot12 標準格式\n（不關心的事件回傳 None 跳過）",
        "adapter.webhook.doc": "{name} 適配器（HTTP 回呼模式）\n\n繼承 WebhookAdapter：接收路由"
        "（POST /<平台名>/webhook，卸載自動清理）由基類註冊，只需實作 convert（可選覆寫 verify_request）與 call_api。",
        "adapter.webhook.convert_doc": "單條回呼承載轉 OneBot12 標準格式\n（不關心的承載回傳 None 跳過）",
        "adapter.webhook.verify_doc": "回呼校驗鉤子（回傳 False 時以 403 回絕；預設放行——\n需要簽名 / Token 校驗時覆寫）",
        "adapter.account.doc": "{name} 適配器（按帳戶連線模式）\n\n繼承 AccountAdapter：基類為每個啟用的帳戶各起一個任務，負責重連退避、任務回收與下線上報；\n只需實作 open_account、run_account 與 call_api。",
        "adapter.account.ready_doc": "可選鉤子：帳戶是否具備啟動條件（返回 False 時跳過該帳戶）",
        "adapter.account.open_doc": "為單個帳戶建連：登入、探測 bot_id、上報上線\n（拋出例外表示本次建連失敗，基類按退避重試）",
        "adapter.account.run_doc": "在該帳戶的連線上接收事件；連線斷開時返回或拋出例外即可\n（重連由基類負責，這裡不寫重試）",
        "adapter.account.close_doc": "可選鉤子：關閉帳戶級連線（下線上報由基類完成）",
        "adapter.account.log.token_missing": "帳戶 {name} 未設定 token，已跳過",
        "init.ssl_placeholder": "# 將你的憑證/金鑰 PEM 內容貼入本檔案，或在設定中改用 ssl_cert/ssl_key 內聯填寫",
        "init.config_toml_header": "# ErisPulse 設定檔\n# 完整設定範例請參考 config.full.example",
        "init.main_docstring": '"""\n{display_name} 主程式\n\n這是 ErisPulse 自動產生的主程式檔案\n"""',
        "init.gitignore_section_venv": "# 虛擬環境與本地環境",
        "init.gitignore_section_cache": "# 工具快取",
        "init.gitignore_section_runtime": "# ErisPulse 執行時資料（設定與日誌含敏感資訊，不入庫）",
        "init.gitignore_section_editor": "# 編輯器與系統檔案",
        "init.readme_body": "# {display_name}\n\nErisPulse 專案。\n\n```bash\nepsdk run\n```\n",
    },
    "ja": {
        "module.doc": "{name} モジュール\n\nBaseModule を継承し、標準化されたライフサイクル管理とイベント処理を実装。"
        "設定は ConfigClass で宣言的に管理（self.cfg でリアルタイム参照）、翻訳キーは I18nClass で宣言。",
        "module.meta_doc": "モジュール紹介メタ情報を返します（get_load_strategy が ModuleLoadStrategy を返すのと同様、ModuleMeta 設定クラスを返します）。",
        "module.config_doc": "{name} モジュール設定",
        "module.config_hint": "設定クラスはネストクラスとして宣言（@dataclass 必須）。フレームワークが ConfigClass を自動認識します。",
        "module.i18n_hint": "I18nClass で翻訳キーを宣言すると自動登録されます。設定説明/コマンドヘルプで参照するキーはここで宣言してください。",
        "module.config_updated_doc": "モジュール設定のホットリロード時に呼び出されます",
        "module.on_load_doc": "モジュール読み込み時に呼び出されます",
        "module.on_unload_doc": "モジュールアンロード時に呼び出されます（event['reason'] に理由：unload / reload / disable / cascade / dormant / load-failed）",
        "module.log.init_done": "{name} の初期化が完了しました",
        "module.log.loaded": "モジュールをロードしました: {event}",
        "module.log.unloaded": "モジュールをアンロードしました: {event}",
        "module.log.config_updated": "モジュール設定をホットリロードしました",
        "module.log.private_message": "プライベートメッセージを受信しました: {content}",
        "module.log.friend_add": "新しい友達が追加されました: {nickname}",
        "module.roll_hint": "宣言的引数とオプションの例：args= で位置引数、options= でオプションを宣言。"
        "フレームワークが自動で解析・型変換し、名前付きでハンドラ引数に注入します（型: str/int/float/bool/literal/duration/rest）",
        "module.signin_pattern": "チェックイン*",
        "adapter.doc": "{name} アダプター\n\nBaseAdapter を継承し、宣言的な設定（ConfigClass）、SendDSL チェーン呼び出し、Bot 状態追跡を実装。",
        "adapter.config_doc": "{name} アダプター設定",
        "adapter.config_hint": "設定クラスはネストクラスとして宣言（@dataclass 必須）。フレームワークが ConfigClass を自動認識します。",
        "adapter.i18n_hint": "I18nClass で翻訳キーを宣言すると自動登録されます。設定説明で参照するキーはここで宣言してください。",
        "adapter.converter_doc": "{name} イベントコンバーター\n\nBaseConverter ヘルパーを使い、プラットフォームイベントを OneBot12 形式に変換します。",
        "adapter.dsl.send_doc": "Send メッセージ送信 DSL\n\nAt / AtAll / Reply / Using / To はフレームワークのベースクラスで処理されます。"
        "標準送信メソッド（Text/Image/Voice/Video/File/Location）は SendDSL ベースクラスから継承され、"
        "デフォルトでは Raw_ob12 に委譲されるため、再実装は不要です。"
        "self._apply_modifiers(message) でメッセージセグメントに修飾子をマージします。"
        "self.send_context で送信コンテキスト（target_type, target_id, account_id）を取得します。\n\n"
        "チェーン呼び出しに対応:\n"
        'Send.To("group", "123").At("456").Reply("789").Text("hi")',
        "adapter.dsl.send_std_methods_hint": "標準送信メソッド（Text/Image/Voice/Video/File/Location）はベースクラスから継承され、デフォルトで Raw_ob12 に委譲されます。",
        "adapter.dsl.send_override_hint": "プラットフォーム固有のロジックが必要な場合は、単一のメソッドをオーバーライドしてください：",
        "adapter.dsl.send_extra_methods_hint": "プラットフォーム固有の送信メソッドを追加できます（event.supports() で認識されます）：",
        "adapter.dsl.request_doc": "Request リクエスト操作 DSL\n\nアダプターは accept / reject をオーバーライドして、プラットフォーム固有のリクエスト処理を実装してください。"
        "プラットフォームがリクエスト操作をサポートしていない場合、この内部クラスは実装不要です。"
        "ベースクラスはデフォルトで retcode=10002（サポートされていない操作）を返します。",
        "adapter.dsl.api_doc": "標準 API アクション DSL\n\nクロスプラットフォームの OneBot12 標準アクション（情報取得/グループ管理/メッセージ管理/ファイル操作）を提供します。"
        "デフォルト実装は call_api に委譲します。アダプターは個別メソッドをオーバーライドしてプラットフォーム API にマッピングできます。"
        'プラットフォーム拡張アクションは call("prefix.action", **params) で呼び出します。',
        "adapter.dsl.api_std_methods_hint": "標準メソッド（get_user_info / get_group_info / delete_message など）はベースクラスから継承され、",
        "adapter.dsl.api_override_hint": "デフォルトでは call_api に委譲されます。プラットフォーム固有のロジックが必要な場合は、単一のメソッドをオーバーライドしてください：",
        "adapter.log.config_updated": "アダプター設定をホットリロードしました",
        "adapter.log.starting": "アダプターを起動しています",
        "adapter.log.ws_registered": "WebSocket ルートを登録しました",
        "adapter.log.bot_connected": "Bot に接続しました",
        "adapter.log.connection_lost": "接続が切断されました",
        "adapter.log.bot_disconnected": "Bot が切断されました",
        "adapter.log.shutdown": "アダプターを停止しました",
        "adapter.log.api_call_failed": "API 呼び出しに失敗: {error}",
        "adapter.polling.doc": "{name} アダプター（HTTP ポーリングモード）\n\nPollingAdapter を継承："
        "ポーリングループ（start/shutdown、取得失敗時の指数バックオフ）は基底クラスが管理し、"
        "fetch_events / convert_one と call_api のみ実装します。",
        "adapter.polling.fetch_doc": "プラットフォームのネイティブイベントを一批取得（getUpdates 等の API 呼び出し；\n新規なし時は空リスト；例外は基底クラスのバックオフで処理）",
        "adapter.polling.convert_one_doc": "ネイティブイベント 1 件を OneBot12 標準形式へ変換\n（不要なイベントは None を返してスキップ）",
        "adapter.webhook.doc": "{name} アダプター（HTTP Webhook モード）\n\nWebhookAdapter を継承："
        "受信ルート（POST /<プラットフォーム名>/webhook、アンロード時自動削除）は基底クラスが登録し、"
        "convert（必要なら verify_request をオーバーライド）と call_api のみ実装します。",
        "adapter.webhook.convert_doc": "Webhook ペイロード 1 件を OneBot12 標準形式へ変換\n（不要なペイロードは None を返してスキップ）",
        "adapter.webhook.verify_doc": "コールバック検証フック（False を返すと 403 で拒否；デフォルトは全許可——\n署名 / トークン検証が必要な場合にオーバーライド）",
        "adapter.account.doc": "{name} アダプター（アカウント別接続モード）\n\nAccountAdapter を継承：基底クラスが有効なアカウントごとにタスクを起動し、再接続バックオフ、\nタスク回収、オフライン報告を担当；open_account、run_account、call_api のみ実装します。",
        "adapter.account.ready_doc": "オプションのフック：このアカウントを起動できるか（False を返すとスキップ）",
        "adapter.account.open_doc": "1 アカウントの接続を確立：ログイン、bot_id の検出、オンライン報告\n（例外を送出すると今回の接続確立失敗を示し、基底クラスがバックオフで再試行）",
        "adapter.account.run_doc": "このアカウントの接続でイベントを受信；切断された場合は return するか例外を送出\n（再接続は基底クラスが担当——ここに再試行を書く必要はありません）",
        "adapter.account.close_doc": "オプションのフック：アカウント単位の接続を閉じる（オフライン報告は基底クラスが実行）",
        "adapter.account.log.token_missing": "アカウント {name} に token が設定されていないためスキップしました",
        "init.ssl_placeholder": "# 証明書/鍵の PEM 内容をこのファイルに貼り付けるか、設定で ssl_cert/ssl_key をインライン指定してください",
        "init.config_toml_header": "# ErisPulse 設定ファイル\n# 完全な設定例は config.full.example を参照してください",
        "init.main_docstring": '"""\n{display_name} メインプログラム\n\nこのメインプログラムファイルは ErisPulse が自動生成しました\n"""',
        "init.gitignore_section_venv": "# 仮想環境とローカル環境",
        "init.gitignore_section_cache": "# ツールキャッシュ",
        "init.gitignore_section_runtime": "# ErisPulse 実行時データ（設定とログに機密情報を含むためリポジトリに入れない）",
        "init.gitignore_section_editor": "# エディタとシステムファイル",
        "init.readme_body": "# {display_name}\n\nErisPulse プロジェクト。\n\n```bash\nepsdk run\n```\n",
    },
    "ru": {
        "module.doc": "{name} модуль\n\nНаследует BaseModule: стандартный жизненный цикл и обработка событий. "
        "Конфигурация объявляется через ConfigClass (чтение через self.cfg), ключи переводов — в I18nClass.",
        "module.meta_doc": "Возвращает мета-информацию модуля (экземпляр класса конфигурации ModuleMeta, аналогично get_load_strategy, возвращающему ModuleLoadStrategy).",
        "module.config_doc": "Конфигурация модуля {name}",
        "module.config_hint": "Класс конфигурации объявляется как вложенный (нужен @dataclass); фреймворк распознаёт ConfigClass.",
        "module.i18n_hint": "Ключи переводов объявляются в I18nClass и регистрируются автоматически; ключи из описания/справки должны быть здесь.",
        "module.config_updated_doc": "Вызывается при горячей перезагрузке конфигурации",
        "module.on_load_doc": "Вызывается при загрузке модуля",
        "module.on_unload_doc": "Вызывается при выгрузке модуля (event['reason'] указывает причину: unload / reload / disable / cascade / dormant / load-failed)",
        "module.log.init_done": "{name} инициализирован",
        "module.log.loaded": "Модуль загружен: {event}",
        "module.log.unloaded": "Модуль выгружен: {event}",
        "module.log.config_updated": "Конфигурация модуля перезагружена",
        "module.log.private_message": "Получено личное сообщение: {content}",
        "module.log.friend_add": "Добавлен новый друг: {nickname}",
        "module.roll_hint": "Пример декларативных аргументов и опций: args= объявляет позиционные параметры, "
        "options= — опции; фреймворк сам разбирает, преобразует типы и внедряет их в параметры обработчика по имени "
        "(типы: str/int/float/bool/literal/duration/rest)",
        "module.signin_pattern": "sign*",
        "adapter.doc": "{name} адаптер\n\nНаследует BaseAdapter: декларативная конфигурация (ConfigClass), "
        "цепочки SendDSL и отслеживание статуса бота.",
        "adapter.config_doc": "Конфигурация адаптера {name}",
        "adapter.config_hint": "Класс конфигурации объявляется как вложенный (нужен @dataclass); фреймворк распознаёт ConfigClass.",
        "adapter.i18n_hint": "Ключи переводов объявляются в I18nClass и регистрируются автоматически; ключи из описания должны быть здесь.",
        "adapter.converter_doc": "{name} конвертер событий\n\nИспользует вспомогательные методы BaseConverter для преобразования в OneBot12.",
        "adapter.dsl.send_doc": "Send — DSL отправки сообщений\n\nAt / AtAll / Reply / Using / To обрабатываются базовым классом фреймворка. "
        "Стандартные методы отправки (Text/Image/Voice/Video/File/Location) наследуются из базового класса SendDSL "
        "и по умолчанию делегируются Raw_ob12, повторная реализация не нужна. "
        "Используйте self._apply_modifiers(message) для слияния модификаторов в сегменты сообщения. "
        "Используйте self.send_context для получения контекста отправки (target_type, target_id, account_id).\n\n"
        "Поддерживается цепной вызов:\n"
        'Send.To("group", "123").At("456").Reply("789").Text("hi")',
        "adapter.dsl.send_std_methods_hint": "Стандартные методы отправки (Text/Image/Voice/Video/File/Location) наследуются из базового класса и по умолчанию делегируются Raw_ob12.",
        "adapter.dsl.send_override_hint": "Для платформо-специфичной логики переопределите отдельный метод:",
        "adapter.dsl.send_extra_methods_hint": "Можно добавить платформо-специфичные методы отправки (распознаются через event.supports()):",
        "adapter.dsl.request_doc": "Request — DSL операций запроса\n\nАдаптер должен переопределить accept / reject для реализации логики обработки запросов платформы. "
        "Если платформа не поддерживает операции запроса, этот внутренний класс можно не реализовывать. "
        "Базовый класс по умолчанию возвращает retcode=10002 (операция не поддерживается).",
        "adapter.dsl.api_doc": "DSL стандартных API-действий\n\nПредоставляет кроссплатформенные стандартные действия OneBot12 (информационные запросы / управление группами / управление сообщениями / работа с файлами). "
        "Реализация по умолчанию делегирует call_api; адаптер может переопределить отдельные методы для отображения на нативные API платформы. "
        'Расширенные действия платформы вызываются через call("prefix.action", **params).',
        "adapter.dsl.api_std_methods_hint": "Стандартные методы (get_user_info / get_group_info / delete_message и т. д.) наследуются из базового класса,",
        "adapter.dsl.api_override_hint": "по умолчанию делегируется call_api. Для платформо-специфичной логики переопределите отдельный метод:",
        "adapter.log.config_updated": "Конфигурация адаптера перезагружена",
        "adapter.log.starting": "Запуск адаптера",
        "adapter.log.ws_registered": "WebSocket маршрут зарегистрирован",
        "adapter.log.bot_connected": "Бот подключён",
        "adapter.log.connection_lost": "Соединение потеряно",
        "adapter.log.bot_disconnected": "Бот отключён",
        "adapter.log.shutdown": "Адаптер остановлен",
        "adapter.log.api_call_failed": "Ошибка вызова API: {error}",
        "adapter.polling.doc": "Адаптер {name} (режим HTTP-опроса)\n\nНаследует PollingAdapter: цикл опроса "
        "(start/shutdown, экспоненциальная задержка при ошибках) управляется базовым классом — "
        "реализуйте только fetch_events / convert_one и call_api.",
        "adapter.polling.fetch_doc": "Получить пакет нативных событий платформы (один вызов API,\n"
        "например getUpdates; пустой список при отсутствии нового; исключения обрабатывает базовый класс)",
        "adapter.polling.convert_one_doc": "Преобразовать одно нативное событие в формат OneBot12\n"
        "(верните None, чтобы пропустить событие)",
        "adapter.webhook.doc": "Адаптер {name} (режим HTTP-webhook)\n\nНаследует WebhookAdapter: маршрут приёма "
        "(POST /<платформа>/webhook, автоочистка при выгрузке) регистрируется базовым классом — "
        "реализуйте только convert (и при необходимости verify_request) и call_api.",
        "adapter.webhook.convert_doc": "Преобразовать одну полезную нагрузку webhook в формат OneBot12\n"
        "(верните None, чтобы пропустить)",
        "adapter.webhook.verify_doc": "Хук проверки колбэка (верните False для отказа с 403; по умолчанию "
        "все разрешены — переопределите для проверки подписи / токена)",
        "adapter.account.doc": "{name} адаптер (режим подключения per-account)\n\nНаследует AccountAdapter: "
        "базовый класс запускает по одной задаче на каждый включённый аккаунт и отвечает за переподключение, "
        "очистку задач и сообщение об отключении; реализуйте только open_account, run_account и call_api.",
        "adapter.account.ready_doc": "Необязательный хук: готов ли этот аккаунт к запуску "
        "(верните False, чтобы пропустить)",
        "adapter.account.open_doc": "Устанавливает соединение для одного аккаунта: вход, определение bot_id, "
        "сообщение о подключении\n(исключение означает, что попытка не удалась; базовый класс повторит с задержкой)",
        "adapter.account.run_doc": "Получает события на соединении этого аккаунта; вернитесь или выбросьте "
        "исключение при разрыве\n(переподключает базовый класс — логика повторных попыток здесь не нужна)",
        "adapter.account.close_doc": "Необязательный хук: закрывает соединение уровня аккаунта "
        "(об отключении сообщает базовый класс)",
        "adapter.account.log.token_missing": "У аккаунта {name} не задан token, аккаунт пропущен",
        "init.ssl_placeholder": "# Вставьте содержимое сертификата/ключа PEM в этот файл или укажите ssl_cert/ssl_key инлайн в конфигурации",
        "init.config_toml_header": "# Файл конфигурации ErisPulse\n# Полный пример конфигурации см. в config.full.example",
        "init.main_docstring": '"""\nГлавная программа {display_name}\n\nЭтот файл главной программы сгенерирован автоматически ErisPulse\n"""',
        "init.gitignore_section_venv": "# Виртуальные окружения и локальные файлы окружения",
        "init.gitignore_section_cache": "# Кэши инструментов",
        "init.gitignore_section_runtime": "# Данные времени выполнения ErisPulse (конфигурация и журналы содержат конфиденциальную информацию, не добавлять в репозиторий)",
        "init.gitignore_section_editor": "# Файлы редактора и системные файлы",
        "init.readme_body": "# {display_name}\n\nПроект ErisPulse.\n\n```bash\nepsdk run\n```\n",
    },
}


class ScaffoldText:
    """
    脚手架模板多语言文案

    按用户语言提供模板注释 / docstring / 日志文本。缺失语言回退英文。
    文案键集中定义在模块级 ``_TRANSLATIONS``，新增语言只需补充对应条目。
    """

    def __init__(self, lang: str | None = None):
        """
        :param lang: [str|None] 目标语言代码；None 时自动检测 CLI 当前语言
        """
        if lang is None:
            lang = self._detect_lang()
        self.lang: str = lang if lang in SCAFFOLD_LANGS else DEFAULT_SCAFFOLD_LANG

    @staticmethod
    def _detect_lang() -> str:
        """从 CLI i18n 检测当前语言，失败回退默认"""
        try:
            from ..i18n import i18n

            return i18n.get_language() or DEFAULT_SCAFFOLD_LANG
        except Exception:
            return DEFAULT_SCAFFOLD_LANG

    def t(self, key: str, **kwargs: Any) -> str:
        """
        获取指定文案键在目标语言下的文本

        :param key: 文案键（见 ``_TRANSLATIONS`` / ``_EN_FALLBACK``）
        :param kwargs: 填充占位符（如 ``name=``/``event=``/``content=``）
        :return: 文本；未知键返回键名
        """
        table = _TRANSLATIONS.get(self.lang) or {}
        text = table.get(key) or _EN_FALLBACK.get(key)
        if text is None:
            return key
        if kwargs:
            try:
                return text.format(**kwargs)
            except (KeyError, IndexError):
                return text
        return text

    def all(self) -> dict[str, str]:
        """返回当前语言下所有文案（未格式化）"""
        table = _TRANSLATIONS.get(self.lang) or {}
        merged = dict(_EN_FALLBACK)
        merged.update(table)
        return merged

    def initial_config_toml(self) -> str:
        """
        生成初始 config.toml 全文（注释跟随脚手架语言）

        init 建项与 ``doctor --fix`` 补建缺失配置共用的单一真相源，
        两处生成的文件内容保持一致。

        :return: 初始 config.toml 内容（含 server / logger 基础节）
        """
        return (
            self.t("init.config_toml_header")
            + "\n\n[ErisPulse.server]\n"
            + 'host = "0.0.0.0"\n'
            + "port = 8000\n\n"
            + "[ErisPulse.logger]\n"
            + 'level = "INFO"\n'
        )


__all__ = ["DEFAULT_SCAFFOLD_LANG", "SCAFFOLD_LANGS", "ScaffoldText"]
