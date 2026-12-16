"""
ErisPulse 基础模块

提供平台适配器、模块、存储后端、路由和客户端的基类与抽象接口
"""

from .adapter import ApiDSL, SendDSL, RequestDSL, BaseAdapter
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
from .send_builder import SendBuilder, BatchContext
from .module import BaseModule, ModuleMeta
from .storage import AsyncBridge, BaseStorage, BaseQueryBuilder
from .sql_base import AlterTableBuilder, SQLDialect, SQLQueryBuilder, SQLStorageBase
from .kv_builder import KVQueryBuilder
from .errors import (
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
)
from .websocket import WebSocketConnectionBase, WSMessage
from .router import HttpRequest, WebSocketConnection, SseEmitter, respond
from . import responses as _http_responses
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
    "BaseAdapter",
    "BaseClientWebSocket",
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
    "BotAccountConfig",
    "ClientConnectionError",
    "ClientError",
    "ClientTimeoutError",
    "ConnectionNotFoundError",
    "ConnectionPermissionError",
    "ConnectionRegistryError",
    "Condition",
    "ColumnExpr",
    "ErisPulseError",
    "Field",
    "FileError",
    "FileNotFoundError",
    "HTTPStatusError",
    "HttpRequest",
    # i18n 配置 Schema（控制显示语言）
    "I18nConfig",
    # i18n 单键声明
    "I18nKey",
    "AsyncBridge",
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
    "relationship",
    "respond",
    "RequestDSL",
    "SendBuilder",
    "SendContext",
    "SendDSL",
    "ServiceNotProvidedError",
    "SessionOccupiedError",
    "ShadowError",
    "ShadowPromoteError",
    "ShadowSourceError",
    "ShadowStateError",
    "SseEmitter",
    "StorageError",
    "StorageOperationError",
    "StorageUnreachableError",
    "StrictModeError",
    "WSMessage",
    "WebSocketConnection",
    "WebSocketConnectionBase",
    "WebSocketDisconnect",
    "WebSocketError",
    "WebhookAdapter",
    # SQL 存储基类（自定义 SQL 后端扩展用）
    "AlterTableBuilder",
    "SQLDialect",
    "SQLQueryBuilder",
    "SQLStorageBase",
    # HTTP 响应类（惰性解析）
    "FileResponse",
    "HTMLResponse",
    "JSONResponse",
    "PlainTextResponse",
    "RedirectResponse",
    "StreamingResponse",
]


def __getattr__(name: str):
    """
    惰性解析 HTTP 响应类

    :param name: str 属性名
    :return: Any fastapi.responses 中对应响应类
    :raises AttributeError: 未知属性时抛出
    """
    if name in _http_responses._HTTP_RESPONSE_NAMES:
        return getattr(_http_responses, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
