"""
ErisPulse 基础模块

提供平台适配器、模块、存储后端、路由和客户端的基类与抽象接口
"""

from .adapter import ApiDSL, SendDSL, RequestDSL, BaseAdapter
from .api_dsl import ApiManyBuilder, literal
from .adapter_patterns import (
    ACCOUNT_CONNECTING,
    ACCOUNT_FAILED,
    ACCOUNT_OFFLINE,
    ACCOUNT_ONLINE,
    ACCOUNT_RECONNECTING,
    AccountAdapter,
    AccountHandle,
    PollingAdapter,
    WebhookAdapter,
)
from .converter import BaseConverter
from .send_rules import SendContext
from .send_builder import BatchContext, ManyBuilder, SendBuilder, fanout
from .module import BaseModule, ModuleMeta
from .storage import AsyncBridge, BaseStorage, BaseQueryBuilder
from .sql_base import AlterTableBuilder, SQLDialect, SQLQueryBuilder, SQLStorageBase
from .kv_builder import KVQueryBuilder
from .errors import (
    AggregateTimeoutError,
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
    WebSocketDisconnect,
    WebSocketHandshakeError,
)
from .websocket import (
    ClientAddress,
    ConnectionState,
    WebSocketCloseCode,
    WebSocketConnectionBase,
    WSMessage,
)
from .sse import BaseSseStream, SseEvent, SseParser
from .http import (
    FileResponse,
    HtmlResponse,
    HttpHeaders,
    HttpResponse,
    JsonResponse,
    RedirectResponse,
    StreamResponse,
    TextResponse,
)
from .router import HttpRequest, WebSocketConnection, SseEmitter, respond
from .client import BaseClient, BaseHttpResponse, BaseClientWebSocket
from .client import BaseHttpClient  # 向后兼容别名（2.8.0 前类名）

# 配置 / i18n Schema 类型
from .config_schema import (
    AdapterConfig,
    BaseConfig,
    BotAccountConfig,
    I18nConfig,
)
from .model import BaseModel, ColumnExpr, Condition, Field, Model, QuerySet, relationship
from .i18n_schema import (
    BaseI18n,
    I18nKey,
    key,
)

__all__ = [
    # 配置 Schema 别名（= BaseConfig）
    "AdapterConfig",
    "ApiDSL",
    "ApiManyBuilder",  # API 批量扇出构建器类
    "literal",  # ToMany 下按字面传递参数值的标记
    "BaseAdapter",
    "BaseClientWebSocket",
    "BaseSseStream",
    "BaseConfig",
    "BaseConverter",
    "BaseClient",
    "BaseHttpClient",
    "BaseHttpResponse",
    # i18n 键声明 Schema 基类（命名对齐 BaseConfig）
    "BaseI18n",
    "BaseModel",
    "BaseModule",
    "BaseQueryBuilder",
    "BaseStorage",
    "BatchContext",
    "fanout",  # 扇出维度标记装饰器
    "BotAccountConfig",
    "ClientConnectionError",
    "ClientError",
    "ClientTimeoutError",
    "ClientAddress",
    "ConnectionNotFoundError",
    "ConnectionPermissionError",
    "ConnectionRegistryError",
    "ConnectionState",
    "Condition",
    "ColumnExpr",
    "ErisPulseError",
    "Field",
    "FileError",
    "FileResponse",
    "FileNotFoundError",
    "HTTPStatusError",
    "HtmlResponse",
    "HttpHeaders",
    "HttpRequest",
    "HttpResponse",
    "JsonResponse",
    # i18n 配置 Schema（控制显示语言）
    "I18nConfig",
    # i18n 单键声明
    "I18nKey",
    "AsyncBridge",
    "AggregateTimeoutError",
    "InteractionCancelled",
    "InteractionError",
    "KVQueryBuilder",
    "Model",
    "ModuleCallError",
    "ModuleCallTimeoutError",
    "ModuleError",
    "ModuleMeta",
    "ModuleNotAvailableError",
    "ACCOUNT_CONNECTING",
    "ACCOUNT_FAILED",
    "ACCOUNT_OFFLINE",
    "ACCOUNT_ONLINE",
    "ACCOUNT_RECONNECTING",
    "AccountAdapter",
    "AccountHandle",
    "PollingAdapter",
    "QuerySet",
    "RedirectResponse",
    "StreamResponse",
    "relationship",
    "respond",
    "TextResponse",
    "RequestDSL",
    "SendBuilder",
    "SendContext",
    "ManyBuilder",  # 一对多扇出构建器类
    "SendDSL",
    "ServiceNotProvidedError",
    "SessionOccupiedError",
    "ShadowError",
    "ShadowPromoteError",
    "ShadowSourceError",
    "ShadowStateError",
    "SseEmitter",
    "SseEvent",
    "SseParser",
    "StorageError",
    "StorageOperationError",
    "StorageUnreachableError",
    "StrictModeError",
    "WSMessage",
    "WebSocketCloseCode",
    "WebSocketConnection",
    "WebSocketConnectionBase",
    "WebSocketDisconnect",
    "WebSocketError",
    "WebSocketHandshakeError",
    "WebhookAdapter",
    # SQL 存储基类（自定义 SQL 后端扩展用）
    "AlterTableBuilder",
    "SQLDialect",
    "SQLQueryBuilder",
    "SQLStorageBase",
]
