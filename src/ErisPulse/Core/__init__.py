"""
ErisPulse 核心模块

提供了一系列用于构建和管理应用的核心组件，包括适配器、模块、存储、配置、路由和生命周期管理等。
"""

from .lifecycle import lifecycle, LifecycleManager
from .adapter import adapter, AdapterManager
from .Bases import (
    BaseAdapter,
    BaseModule,
    ModuleMeta,
    PollingAdapter,
    AccountAdapter,
    ACCOUNT_CONNECTING,
    ACCOUNT_FAILED,
    ACCOUNT_OFFLINE,
    ACCOUNT_ONLINE,
    ACCOUNT_RECONNECTING,
    AccountHandle,
    WebhookAdapter,
    ApiDSL,
    SendDSL,
    SendContext,
    SendBuilder,
    BatchContext,
    ManyBuilder,
    fanout,
    ApiManyBuilder,
    literal,
    RequestDSL,
    BaseStorage,
    BaseQueryBuilder,
    KVQueryBuilder,
    BaseModel,
    Model,
    Field,
    QuerySet,
    Condition,
    ColumnExpr,
    relationship,
)
from .Bases.sql_base import AlterTableBuilder, SQLDialect, SQLQueryBuilder, SQLStorageBase
from .Bases import HttpRequest, WebSocketConnection, WebSocketConnectionBase, WSMessage
from .Bases import ClientAddress, ConnectionState, WebSocketCloseCode
from .Bases import (
    AggregateTimeoutError,
    WebSocketDisconnect,
    ErisPulseError,
    ClientError,
    ClientConnectionError,
    ClientTimeoutError,
    ConnectionNotFoundError,
    ConnectionPermissionError,
    ConnectionRegistryError,
    FileError,
    FileNotFoundError,
    HTTPStatusError,
    InteractionCancelled,
    InteractionError,
    ModuleCallError,
    ModuleCallTimeoutError,
    ModuleError,
    ModuleNotAvailableError,
    ServiceNotProvidedError,
    SessionOccupiedError,
    ShadowError,
    ShadowPromoteError,
    ShadowSourceError,
    ShadowStateError,
    StorageError,
    StorageOperationError,
    StorageUnreachableError,
    StrictModeError,
    WebSocketError,
    WebSocketHandshakeError,
)
from .Bases import BaseClient, BaseHttpResponse, BaseClientWebSocket, BaseSseStream, SseEvent, SseParser
from .Bases.client import BaseHttpClient  # 向后兼容别名
from .Bases import (
    FileResponse,
    HtmlResponse,
    HttpHeaders,
    JsonResponse,
    RedirectResponse,
    StreamResponse,
    TextResponse,
)
from .Bases.router import SseEmitter, respond
from .client import Client, ClientSseStream, HttpResponse, ClientWebSocket
from .client import HttpClient  # 向后兼容别名
from .connections import BroadcastResult, ConnectionManager, connections
from .storage import storage, StorageManager
from .file import FileManager, file
from .logger import logger, Logger, LoggerChild
from .module import module, ModuleManager
from .router import router, RouterManager, RouteGroup
from .config import config, ConfigManager, quote_config_path
from .i18n import i18n, I18nManager
from .master import master, MasterManager, MasterProvider
from .ownership import OwnershipManager, ownership
from .shadow import ShadowLedger, ShadowManager, ShadowOverlay, shadow_ledger, shadow_manager
from .di import Depends
from .scope import scope, ScopeManager
from .text_match import compile_entry_matcher, compile_text_matcher, extract_text
from .transcript import transcript, TranscriptManager
from .records import records, RecordsManager
from .drivers import drivers, DriverRegistry

from . import Event
from .Event.message_builder import MessageBuilder

# 收件箱出站自动记录（message.sent 钩子；内部幂等，未启用时跳过注册）
transcript.attach()

# 事件台账（api.call / 入站事件 / 连接状态订阅；内部幂等，enabled 判定在回调内）
records.attach()

# i18n ⇄ config/lifecycle 的装配点：语言来源经 config 注入、语言缓存失效与
# 语言变更事件经 config 代为订阅/转发——i18n 自身零 config/lifecycle 依赖
# （断开 config ⇄ i18n 与 i18n ⇄ lifecycle 顶层互引环）
i18n.set_language_source(lambda: config.getConfig("ErisPulse.i18n.language", None))
try:
    from .i18n import on_language_config_changed as _i18n_invalidate

    lifecycle.on("config.set")(_i18n_invalidate)
    lifecycle.on("config.updated")(_i18n_invalidate)
    i18n.set_event_emitter(lifecycle.emit_sync)
except Exception:
    # 装配窗口内 lifecycle 未就绪：语言缓存改由指纹/下次读取兜底
    pass

env = storage

client = Client()

__all__ = [
    "AdapterManager",  # 适配器管理器类
    "AlterTableBuilder",  # ALTER TABLE 构建器
    "ApiDSL",  # 标准 API 动作 DSL 类
    "ApiManyBuilder",  # API 批量扇出构建器类
    "literal",  # ToMany 下按字面传递参数值的标记
    "BaseAdapter",  # 适配器基类
    "BaseClient",  # HTTP 客户端基类
    "BaseClientWebSocket",  # WebSocket 客户端基类
    "BaseSseStream",  # SSE 客户端流基类
    "BaseHttpClient",  # HTTP 客户端基类（向后兼容别名）
    "BaseHttpResponse",  # HTTP 响应基类
    "BaseModule",  # 模块基类
    "BaseQueryBuilder",  # 查询构建器基类
    "BaseModel",  # ORM 模型基类（= Model）
    "Model",  # ORM 模型基类（Active Record）
    "QuerySet",  # ORM 查询集（Model.where() 返回值，链式查询）
    "Condition",  # ORM 查询条件节点
    "ColumnExpr",  # ORM 列查询表达式（模型类属性访问返回值）
    "relationship",  # ORM 关系声明（has-many / belongs-to）
    "Field",  # ORM 字段声明描述符
    "BaseStorage",  # 存储基类
    "BatchContext",  # 批量发送上下文类
    "Client",  # HTTP 客户端类
    "ClientConnectionError",  # HTTP 连接错误基类
    "ClientError",  # HTTP 错误基类
    "ClientTimeoutError",  # HTTP 超时错误基类
    "ClientAddress",  # 客户端地址抽象
    "ConnectionState",  # 连接级状态存储
    "WebSocketCloseCode",  # WebSocket 关闭码常量
    "ClientWebSocket",  # WebSocket 客户端类
    "ClientSseStream",  # SSE 客户端流类
    "ConfigManager",  # 配置管理器类
    "ConnectionManager",  # 连接注册表管理器类
    "connections",  # 连接注册表单例（连接池）
    "BroadcastResult",  # 广播结果类
    "ConnectionRegistryError",  # 连接注册表异常基类
    "ConnectionNotFoundError",  # 连接不存在异常
    "ConnectionPermissionError",  # 连接关闭权限异常
    "SseEmitter",  # SSE 事件发送器类
    "SseEvent",  # SSE 客户端事件模型
    "SseParser",  # SSE 客户端增量解析器
    "respond",  # HTTP JSON 响应构造帮助函数（返回自有 JsonResponse）
    "JsonResponse",  # JSON 响应语义模型
    "TextResponse",  # 纯文本响应语义模型
    "HtmlResponse",  # HTML 响应语义模型
    "RedirectResponse",  # 重定向响应语义模型
    "FileResponse",  # 文件响应语义模型
    "StreamResponse",  # 流式响应语义模型
    "HttpHeaders",  # 只读大小写不敏感头映射
    "AggregateTimeoutError",  # 跨事件聚合等待超时异常
    "Depends",  # 依赖注入声明标记
    "ErisPulseError",  # ErisPulse 错误基类
    "Event",  # 事件模块包
    "FileError",  # 文件资源异常基类
    "FileNotFoundError",  # 文件不存在异常
    "FileManager",  # 文件资源管理器类
    "HTTPStatusError",  # HTTP 状态错误基类
    "HttpClient",  # HTTP 客户端类（向后兼容别名）
    "HttpRequest",  # HTTP 请求类
    "HttpResponse",  # HTTP 响应类
    "I18nManager",  # 国际化管理器类
    "InteractionCancelled",  # 交互会话取消异常
    "InteractionError",  # 交互会话异常基类
    "KVQueryBuilder",  # KV 查询构建器
    "ModuleCallError",  # 模块间调用异常基类
    "ModuleCallTimeoutError",  # 模块间调用超时异常
    "ModuleError",  # 模块系统异常基类
    "ModuleNotAvailableError",  # 目标模块不可用异常
    "ServiceNotProvidedError",  # 服务未提供异常
    "SessionOccupiedError",  # 会话被占用异常
    "ShadowError",  # 影子模块异常基类
    "ShadowStateError",  # 影子模块状态不满足异常
    "ShadowSourceError",  # 影子源不可用异常
    "ShadowPromoteError",  # 影子模块转正失败异常
    "LifecycleManager",  # 生命周期管理器类
    "Logger",  # 日志类
    "LoggerChild",  # 日志子类
    "MasterManager",  # 框架主人管理器类
    "MasterProvider",  # 主人自定义身份源检查函数类型
    "MessageBuilder",  # 消息构建器类
    "ModuleManager",  # 模块管理器类
    "ModuleMeta",  # 模块介绍元信息声明类
    "RequestDSL",  # 请求消息 DSL 类
    "RouteGroup",  # 路由分组类
    "RouterManager",  # 路由管理器类
    "ScopeManager",  # 作用域管理器类
    "SendBuilder",  # 批量发送构建器类
    "SendContext",  # 发送任务实时上下文类
    "ManyBuilder",  # 一对多扇出构建器类
    "SendDSL",  # 发送消息 DSL 类
    "fanout",  # 扇出维度标记装饰器
    "SQLDialect",  # SQL 方言基类
    "SQLQueryBuilder",  # SQL 查询构建器（方言无关）
    "SQLStorageBase",  # SQL 存储后端共享基类
    "StorageError",  # 存储异常基类
    "StorageOperationError",  # 存储操作执行失败异常
    "StorageUnreachableError",  # 存储后端不可达异常
    "StorageManager",  # 存储管理器类（SQLite 后端向后兼容别名）
    "StrictModeError",  # 严格模式致命异常
    "TranscriptManager",  # 会话收件箱管理器类
    "RecordsManager",  # 事件台账管理器类
    "WSMessage",  # WebSocket 消息类
    "WebSocketConnection",  # WebSocket 连接类
    "WebSocketConnectionBase",  # WebSocket 连接基类
    "WebSocketDisconnect",  # WebSocket 断开连接异常类
    "WebSocketError",  # WebSocket 错误基类
    "WebSocketHandshakeError",  # WebSocket 握手失败异常类
    "adapter",  # 适配器模块单例
    "client",  # HTTP 客户端别名
    "config",  # 配置模块单例
    "quote_config_path",  # 引号感知的点分配置路径构造
    "compile_entry_matcher",  # 统一匹配条目编译
    "compile_text_matcher",  # 统一文本匹配（pattern/regex）
    "env",  # 存储管理器别名（= storage，v1 遗留名）
    "extract_text",  # 事件纯文本提取
    "file",  # 文件资源模块单例（OB12 文件模型默认后端）
    "i18n",  # 国际化模块单例
    "lifecycle",  # 生命周期模块单例
    "logger",  # 日志模块单例
    "master",  # 框架主人模块单例
    "ownership",  # 归属权统一门面单例
    "OwnershipManager",  # 归属权管理器类
    "shadow_manager",  # 影子模块管理器单例（装配 / 转正 / 放弃 / 对比）
    "ShadowManager",  # 影子模块管理器类
    "shadow_ledger",  # 影子账本单例（promote/dismiss 历史与 diff 数据源）
    "ShadowLedger",  # 影子账本类
    "ShadowOverlay",  # 影子事件副本包装类
    "module",  # 模块模块单例
    "router",  # 路由模块单例
    "scope",  # 作用域模块单例
    "storage",  # 存储模块单例
    "transcript",  # 会话收件箱模块单例
    "records",  # 事件台账模块单例
    "drivers",  # 统一驱动注册表单例
    "DriverRegistry",  # 驱动注册表类
    "PollingAdapter",  # 轮询型适配器半成品基类
    "AccountAdapter",    "ACCOUNT_CONNECTING",
    "ACCOUNT_FAILED",
    "ACCOUNT_OFFLINE",
    "ACCOUNT_ONLINE",
    "ACCOUNT_RECONNECTING",
  # 按账户组织的连接型适配器半成品基类
    "AccountHandle",  # AccountAdapter 钩子收到的账户句柄
    "WebhookAdapter",  # 回调型适配器半成品基类
]
