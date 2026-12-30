"""
ErisPulse 路由系统

提供统一的HTTP和WebSocket路由管理，支持多适配器路由注册和生命周期管理。
增强功能: 装饰器路由、路由中间件、自动文档、路由限流、分组/版本管理、CORS/安全头

{!--< tips >!--}
1. 使用 @http / @get / @post / @ws 装饰器快速注册路由
2. module_name 为必填第一个参数，决定路径前缀
3. 支持 route group 进行版本管理和路由分组
4. 支持 CORS 和安全响应头配置化
{!--< /tips >!--}
"""

from __future__ import annotations

import asyncio
import errno
import functools
import inspect
import ipaddress
import socket
import time
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, TypeAlias, cast

if TYPE_CHECKING:
    # 仅用于类型检查；运行时由 _load_web_stack() 懒加载注入到模块全局。
    import ssl

    import uvicorn
    from fastapi import FastAPI, Request, Response
    from fastapi import WebSocket as _NativeWebSocket
    from fastapi import WebSocketDisconnect as _NativeWebSocketDisconnect
    from fastapi.responses import (
        FileResponse,
        HTMLResponse,
        JSONResponse,
        PlainTextResponse,
        RedirectResponse,
        StreamingResponse,
    )
    from fastapi.routing import APIRoute, APIWebSocketRoute
    from starlette.routing import WebSocketRoute

from ..runtime.context import current_owner, entry_owned, owner_scope
from ..runtime.metrics import metrics as runtime_metrics
from ..runtime.tasks import await_with_timeout
from .Bases import http as _http
from .Bases.errors import WebSocketDisconnect
from .Bases.router import HttpRequest, SseEmitter, WebSocketConnection
from .connections import connections
from .constants import (
    CONFIG_KEY_ROUTER_CORS,
    CONFIG_KEY_ROUTER_SECURITY,
    DEFAULT_CORS_HEADERS,
    DEFAULT_CORS_MAX_AGE_SECS,
    DEFAULT_CORS_METHODS,
    DEFAULT_CORS_ORIGINS,
    DEFAULT_HTTP_METHODS,
    DEFAULT_RATE_LIMIT_CLEANUP_INTERVAL_SECS,
    DEFAULT_RATE_LIMIT_MAX_REQUESTS,
    DEFAULT_RATE_LIMIT_WINDOW_SECS,
    DEFAULT_SECURITY_HEADERS,
    DEFAULT_SERVER_HOST,
    DEFAULT_SERVER_PORT,
    DEFAULT_WS_AUTO_ACCEPT,
    FALLBACK_IPV4,
    FALLBACK_IPV6_HOST,
    ROUTER_PORT_PROBE_TIMEOUT_SECS,
    ROUTER_RELOAD_STARTUP_TIMEOUT_SECS,
    ROUTER_STARTUP_POLL_INTERVAL_SECS,
    SERVER_SHUTDOWN_TIMEOUT_SECS,
    UVICORN_COMPAT_RANGE,
    WILDCARD_IPV4,
    WILDCARD_IPV6,
    WS_CLOSE_INTERNAL_ERROR,
    WS_CLOSE_POLICY_VIOLATION,
)
from .di import extract_depends, resolve_depends
from .Event.aggregation import aggregation
from .i18n import i18n
from .lifecycle import lifecycle
from .logger import logger

# Web 栈是否已懒加载完成
_WEB_STACK_LOADED: bool = False


def _to_http_response(result: Any) -> Any:
    """
    {!--< internal-use >!--}
    HTTP handler 返回值统一后处理

    元组约定 ``(body, status_code[, headers])`` 先按 body 类型塌缩为自有响应
    （str→TextResponse、bytes/bytearray→HttpResponse、dict/list→JsonResponse，
    其余按 JsonResponse 处理），再与处理器直接返回的自有响应一样由
    :meth:`RouterManager._to_fastapi_response` 转换为当前 web 栈响应。
    原生框架 Response 与其余返回值原样透传。

    :param result: Any handler 原始返回值
    :return: Any 转换后的后端响应对象或原样透传的返回值
    """
    if (
        isinstance(result, tuple)
        and 2 <= len(result) <= 3
        and isinstance(result[1], int)
        and not isinstance(result[1], bool)
    ):
        body = result[0]
        status_code = result[1]
        headers = result[2] if len(result) == 3 else None
        if isinstance(body, _http.HttpResponse):
            body.status_code = status_code
            if headers:
                body.headers.update(headers)
            result = body
        elif isinstance(body, str):
            result = _http.TextResponse(
                body, status_code=status_code, headers=headers
            )
        elif isinstance(body, (bytes, bytearray)):
            result = _http.HttpResponse(
                bytes(body), status_code=status_code, headers=headers
            )
        elif isinstance(body, (dict, list)):
            result = _http.JsonResponse(
                body, status_code=status_code, headers=headers
            )
        else:
            result = _http.JsonResponse(
                body, status_code=status_code, headers=headers
            )
    if isinstance(result, _http.HttpResponse):
        return RouterManager._to_fastapi_response(result)
    return result


def _load_web_stack() -> None:
    """懒加载 FastAPI / Uvicorn / Starlette

    {!--< internal-use >!--}
    将 web 栈依赖推迟到路由实际服务时才导入。幂等：重复调用仅做一次实际导入。

    :return: None 无返回值
    {!--< /internal-use >!--}
    """
    global _WEB_STACK_LOADED
    if _WEB_STACK_LOADED:
        return

    import uvicorn as _uvicorn
    from fastapi import (
        FastAPI as _FastAPI,
    )
    from fastapi import (
        Request as _Request,
    )
    from fastapi import (
        Response as _Response,
    )
    from fastapi import (
        WebSocket as _NativeWebSocket,
    )
    from fastapi import (
        WebSocketDisconnect as _NativeWebSocketDisconnect,
    )
    from fastapi.responses import (
        FileResponse as _FileResponse,
    )
    from fastapi.responses import (
        HTMLResponse as _HTMLResponse,
    )
    from fastapi.responses import (
        JSONResponse as _JSONResponse,
    )
    from fastapi.responses import (
        PlainTextResponse as _PlainTextResponse,
    )
    from fastapi.responses import (
        RedirectResponse as _RedirectResponse,
    )
    from fastapi.responses import (
        StreamingResponse as _StreamingResponse,
    )
    from fastapi.routing import APIRoute as _APIRoute
    from fastapi.routing import APIWebSocketRoute as _APIWebSocketRoute
    from starlette.routing import WebSocketRoute as _WebSocketRoute

    _g = globals()
    _g["uvicorn"] = _uvicorn
    _g["FastAPI"] = _FastAPI
    _g["Request"] = _Request
    _g["Response"] = _Response
    _g["_NativeWebSocket"] = _NativeWebSocket
    _g["_NativeWebSocketDisconnect"] = _NativeWebSocketDisconnect
    _g["FileResponse"] = _FileResponse
    _g["HTMLResponse"] = _HTMLResponse
    _g["JSONResponse"] = _JSONResponse
    _g["PlainTextResponse"] = _PlainTextResponse
    _g["RedirectResponse"] = _RedirectResponse
    _g["StreamingResponse"] = _StreamingResponse
    _g["APIRoute"] = _APIRoute
    _g["APIWebSocketRoute"] = _APIWebSocketRoute
    _g["WebSocketRoute"] = _WebSocketRoute
    _WEB_STACK_LOADED = True
    logger.trace(i18n.t("core.router.web_stack_loaded"))


def _web_stack_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """装饰器：在被装饰方法执行前确保 web 栈已加载

    {!--< internal-use >!--}
    自动适配同步与异步方法。
    {!--< /internal-use >!--}

    :param fn: [Callable] 被装饰的方法
    :return: [Callable] 包装后的方法
    """

    if inspect.iscoroutinefunction(fn):

        @functools.wraps(fn)
        async def _async_wrapper(self, *args: Any, **kwargs: Any) -> Any:
            _load_web_stack()
            return await fn(self, *args, **kwargs)

        return _async_wrapper

    @functools.wraps(fn)
    def _sync_wrapper(self, *args: Any, **kwargs: Any) -> Any:
        _load_web_stack()
        return fn(self, *args, **kwargs)

    return _sync_wrapper


_REQUEST_LIKE_NAMES = frozenset({"request", "req"})


HTTPHandler: TypeAlias = Callable
WebSocketHandler: TypeAlias = Callable[[WebSocketConnection], Awaitable[Any]]
RoutePath: TypeAlias = str

class FuncMiddleware:
    """
    函数式路由中间件包装

    {!--< internal-use >!--}
    {!--< /internal-use >!--}
    """

    def __init__(self, before: Callable | None = None, after: Callable | None = None) -> None:
        """
        初始化函数式中间件包装

        :param before: Callable | None 前置处理函数，签名 (request) -> request | Response (默认: None)
        :param after: Callable | None 后置处理函数，签名 (request, response) -> response | None (默认: None)
        :return: None 无返回值
        """
        self._before = before
        self._after = after


class RouteGroup:
    """
    路由分组

    {!--< tips >!--}
    通过 sdk.router.group() 创建，支持版本前缀和嵌套分组
    {!--< /tips >!--}

    :example:
    >>> api = sdk.router.group("MyModule", "/api", version="1", tags=["API"])
    >>> @api.get("/users")
    ... async def users(request):
    ...     return {"users": []}
    """

    def __init__(
        self,
        module_name: str,
        prefix: str,
        version: str | None = None,
        tags: list[str] | None = None,
        middlewares: list | None = None,
        router: RouterManager | None = None,
    ) -> None:
        """
        初始化路由分组

        :param module_name: str 模块名称 (路径前缀)
        :param prefix: str 路由前缀
        :param version: str | None 版本号 (可选, 如 "1")
        :param tags: list[str] | None API 文档标签 (可选)
        :param middlewares: list | None 分组级中间件 (可选)；元素为前置/后置
                            中间件函数或 FuncMiddleware 实例，组内 HTTP 路由注册时
                            按传入顺序登记到各路由完整路径；路由显式传入
                            middlewares 时以路由级为准（替换而非合并）
        :param router: RouterManager | None 路由管理器实例
        :return: None 无返回值
        """
        self._module_name = module_name
        self._prefix = prefix
        self._version = version
        self._tags = tags or []
        self._middlewares = middlewares or []
        self._router = router

    def _resolve_path(self, path: str) -> str:
        """
        解析完整路径（版本前缀 + 分组前缀 + 子路径，经模块名标准化）

        :param path: str 组内子路径
        :return: str 标准化后的完整路径

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        parts = []
        if self._version:
            parts.append(f"v{self._version}")
        p = self._prefix.strip("/")
        if p:
            parts.append(p)
        sub = path.strip("/")
        if sub:
            parts.append(sub)
        assert self._router is not None
        return self._router._normalize_path(self._module_name, "/" + "/".join(parts))

    def http(self, path: str, methods: list[str] | None = None, **kwargs: Any) -> Callable:
        """
        HTTP 路由装饰器

        :param path: str 路由路径
        :param methods: list[str] | None HTTP 方法列表 (默认: ["POST"])
        :param kwargs: 可选路由参数，透传 :meth:`RouterManager.http`
                       (summary / description / tags / response_model /
                       deprecated / rate_limit / middlewares)；tags 与 middlewares
                       未显式传入时自动补充分组值，显式传入时以路由级为准
        :return: Callable 装饰器
        """
        resolved = self._resolve_path(path)
        kw = dict(kwargs)
        if self._tags and "tags" not in kw:
            kw["tags"] = self._tags
        if self._middlewares and "middlewares" not in kw:
            kw["middlewares"] = self._middlewares
        assert self._router is not None
        return self._router._http_decorate(resolved, self._module_name, methods, **kw)

    def get(self, path: str, **kwargs: Any) -> Callable:
        """
        GET 路由装饰器

        :param path: str 路由路径
        :param kwargs: 透传 :meth:`http` 的可选路由参数
        :return: Callable 装饰器
        """
        return self.http(path, methods=["GET"], **kwargs)

    def post(self, path: str, **kwargs: Any) -> Callable:
        """
        POST 路由装饰器

        :param path: str 路由路径
        :param kwargs: 透传 :meth:`http` 的可选路由参数
        :return: Callable 装饰器
        """
        return self.http(path, methods=["POST"], **kwargs)

    def put(self, path: str, **kwargs: Any) -> Callable:
        """
        PUT 路由装饰器

        :param path: str 路由路径
        :param kwargs: 透传 :meth:`http` 的可选路由参数
        :return: Callable 装饰器
        """
        return self.http(path, methods=["PUT"], **kwargs)

    def delete(self, path: str, **kwargs: Any) -> Callable:
        """
        DELETE 路由装饰器

        :param path: str 路由路径
        :param kwargs: 透传 :meth:`http` 的可选路由参数
        :return: Callable 装饰器
        """
        return self.http(path, methods=["DELETE"], **kwargs)

    def ws(self, path: str, **kwargs: Any) -> Callable:
        """
        WebSocket 路由装饰器

        :param path: str 路由路径
        :param kwargs: WebSocket 注册参数：auth_handler (Callable 认证函数, 可选)、
                       auto_accept (bool 是否自动 accept, 默认: True)、
                       track (bool 连接登记, 默认: True；False 时连接不登记进连接池)
        :return: Callable 装饰器
        """
        resolved = self._resolve_path(path)
        assert self._router is not None
        return self._router._ws_decorate(resolved, self._module_name, **kwargs)

    def sse(self, path: str, **kwargs: Any) -> Callable:
        """
        SSE (Server-Sent Events) 路由装饰器

        :param path: str 路由路径
        :param kwargs: SSE 注册参数：track (bool 连接登记, 默认: True)、
                       summary / description / tags / response_model / deprecated
        :return: Callable 装饰器
        """
        resolved = self._resolve_path(path)
        assert self._router is not None
        return self._router._sse_decorate(resolved, self._module_name, **kwargs)

    def group(self, prefix: str, **kwargs: Any) -> RouteGroup:
        """
        创建嵌套分组

        :param prefix: str 子路由前缀
        :param kwargs: 嵌套分组可选参数：version (str)、tags (list[str])、
                       middlewares (list)，缺省继承当前分组值
        :return: RouteGroup 嵌套分组实例

        :example:
        >>> api = sdk.router.group("MyModule", "/api", version="1")
        >>> users = api.group("/users")
        >>> @users.get("/")
        ... async def list_users(request):
        ...     ...
        """
        new_prefix = f"{self._prefix.rstrip('/')}/{prefix.strip('/')}"
        return RouteGroup(
            self._module_name,
            new_prefix,
            version=kwargs.pop("version", self._version),
            tags=kwargs.pop("tags", self._tags),
            middlewares=kwargs.pop("middlewares", self._middlewares),
            router=self._router,
        )


class RouterManager:
    """
    路由管理器

    {!--< tips >!--}
    核心功能:
    - HTTP/WebSocket 路由注册
    - 路由中间件 (前/后置处理)
    - 自动 OpenAPI 文档 (/docs, /redoc)
    - 路由限流 (rate_limit 参数)
    - 路由分组/版本管理
    - CORS / 安全头配置化
    {!--< /tips >!--}
    """

    # 惰性解析缓存，见 self._erispulse_version()
    ERISPULSE_VERSION: str | None = None

    @staticmethod
    def _erispulse_version() -> str:
        """
        惰性获取 SDK 版本号（首次访问经包元数据读取，缓存于类属性 ERISPULSE_VERSION）

        {!--< internal-use >!--}
        包元数据缺失时返回 "UnknownVersion"。
        {!--< /internal-use >!--}

        :return: str SDK 版本号
        """
        if RouterManager.ERISPULSE_VERSION is None:
            import importlib.metadata

            try:
                RouterManager.ERISPULSE_VERSION = importlib.metadata.version("ErisPulse")
            except importlib.metadata.PackageNotFoundError:
                RouterManager.ERISPULSE_VERSION = "UnknownVersion"
        return RouterManager.ERISPULSE_VERSION

    def __init__(self) -> None:
        """
        初始化路由管理器

        {!--< tips >!--}
        首次访问 ``app`` 属性时才创建 FastAPI 实例并注册核心路由。
        {!--< /tips >!--}

        :return: None 无返回值
        """
        self._app: FastAPI | None = None
        # HTTP路由：{module_name: {path: {method: handler}}}
        self._http_routes: dict[str, dict[str, dict[str, Callable]]] = defaultdict(dict)
        self._websocket_routes: dict[
            str, dict[str, tuple[Callable, Callable | None, bool, bool]]
        ] = defaultdict(dict)
        self._sse_routes: dict[str, dict[str, Callable]] = defaultdict(dict)
        # 路由对象索引: {(namespace, full_path): [(kind, route 对象), ...]}
        # kind ∈ {"http", "ws", "sse"}。注销按对象同一性（id）精确删除；
        # 无索引条目时按 path 过滤兜底
        self._route_objects: dict[tuple[str, str], list[tuple[str, Any]]] = defaultdict(list)
        # 资源归属者 -> 其注册的命名空间集合。
        # 注册时 current_owner 已设置则自动记录归属，供按 owner 兜底清理
        self._owner_namespaces: dict[str, set[str]] = defaultdict(set)
        self.base_url = ""
        self._server_task: asyncio.Task | None = None
        self._uvicorn_server: uvicorn.Server | None = None
        # 最近一次 start() 的服务器参数（reload() 缺省参数的沿用来源）
        self._server_params: dict[str, Any] = {}
        self._local_ips: list[dict[str, str]] = []
        self._route_middlewares: dict[str, list] = defaultdict(list)
        self._global_middlewares: list = []
        # 中间件归属记录：注册期间若 current_owner 已设置，记录 (owner, 中间件, 路径模式)，
        # 供按 owner 兜底清理（模块卸载/热重载等场景）
        self._middleware_records: list[dict] = []
        self._rate_limit_store: dict[str, list[float]] = {}
        self._rate_limit_windows: dict[str, int] = {}
        self._rate_limit_cleanup_task: asyncio.Task | None = None
        self._middleware_installed = False
        self._home_entries: list[dict] = []
        # CORS / 安全头在服务启动时写入 FastAPI 中间件，运行时无法安全热切换；
        # 订阅配置变更，变化时告警提示需重启
        self._last_router_middleware_config: dict | None = None
        try:
            from .lifecycle import lifecycle

            lifecycle.register("config.updated", self._on_router_config_changed)
            lifecycle.register("config.set", self._on_router_config_changed)
        except Exception as e:
            logger.trace(
                i18n.t("core.router.config_hook_register_failed", error=e)
            )

    @property
    def app(self) -> FastAPI:
        """
        FastAPI 应用实例（惰性创建，首次访问时加载 web 栈并注册核心路由）

        :return: FastAPI 应用实例
        """
        if self._app is None:
            _load_web_stack()
            self._app = FastAPI(
                title="ErisPulse Router",
                description=i18n.t("core.router.app_description"),
                version=self._erispulse_version(),
            )
            self._setup_core_routes()
            self._setup_error_pages()
        return self._app

    def _normalize_path(self, prefix: str, path: str) -> str:
        """
        标准化路径，确保格式正确

        :param prefix: str 路径前缀（如模块名）
        :param path: str 路径部分
        :return: str 标准化后的完整路径

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        # 去除首尾斜杠并合并
        parts = [part.strip("/") for part in [prefix, path] if part.strip("/")]
        return "/" + "/".join(parts)

    def _track_owner_namespace(self, namespace: str) -> None:
        """
        {!--< internal-use >!--}
        若当前处于加载上下文（current_owner 已设置），记录 owner -> namespace
        归属映射，供 :meth:`unregister_all_by_owner` 按归属清理。

        :param namespace: str 注册路由的命名空间
        :return: None 无返回值
        {!--< /internal-use >!--}
        """
        owner = current_owner.get()
        if owner is not None:
            self._owner_namespaces[owner].add(namespace)

    def _owner_for_namespace(self, namespace: str) -> str:
        """
        {!--< internal-use >!--}
        取命名空间对应的注册 owner

        注册期处于归属上下文时取该 owner（模块名 / 适配器平台名，可能与
        命名空间不同）；不在上下文时（如路由恢复）回查归属映射；均缺失时
        以命名空间自身为 owner。

        :param namespace: str 路由命名空间
        :return: str 注册 owner
        {!--< /internal-use >!--}
        """
        current = current_owner.get()
        if current:
            return current
        for owner, namespaces in (self._owner_namespaces or {}).items():
            if namespace in namespaces:
                return owner
        return namespace

    @staticmethod
    def _bind_endpoint_owner(endpoint: Callable, owner: str) -> Callable:
        """
        {!--< internal-use >!--}
        让路由端点在注册 owner 的归属上下文内执行

        请求期没有加载上下文，端点内的 ``current_owner`` 为空：处理器派生的
        后台任务、登记资源与出站调用都会失去归属。绑定后端点在 ``owner_scope``
        内执行；异步端点保持异步，同步端点保持同步（仍由 web 栈调度到线程池）。

        :param endpoint: Callable 已包装的路由端点
        :param owner: str 注册 owner
        :return: Callable 带归属上下文的端点
        {!--< /internal-use >!--}
        """
        if not owner:
            return endpoint

        if inspect.iscoroutinefunction(endpoint):

            @functools.wraps(endpoint)
            async def _owned_async(*args, **kwargs):
                with owner_scope(owner):
                    return await endpoint(*args, **kwargs)

            return _owned_async

        @functools.wraps(endpoint)
        def _owned_sync(*args, **kwargs):
            with owner_scope(owner):
                return endpoint(*args, **kwargs)

        return _owned_sync

    @staticmethod
    def _middleware_response(result: Any) -> Any | None:
        """
        将中间件返回的响应对象归一为当前 web 栈响应

        :param result: Any 中间件返回值：原生框架 Response 原样返回，
                       自有 HttpResponse 转换后返回，其余类型返回 None
        :return: Any | None 当前 web 栈响应；None 表示返回值不是响应对象
        """
        if isinstance(result, Response):
            return result
        if isinstance(result, _http.HttpResponse):
            return RouterManager._to_fastapi_response(result)
        return None

    @staticmethod
    def _to_fastapi_response(response: _http.HttpResponse) -> Any:
        """
        将 ErisPulse 自有响应对象转换为当前 web 栈（FastAPI）响应

        保留状态码、响应头与媒体类型；文件/流式响应透传对应载荷。

        :param response: _http.HttpResponse 自有响应对象
        :return: Any FastAPI 响应实例

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        _load_web_stack()
        headers = response.headers or None
        if isinstance(response, _http.JsonResponse):
            return JSONResponse(
                content=response.content,
                status_code=response.status_code,
                headers=headers,
                media_type=response.media_type,
            )
        if isinstance(response, _http.TextResponse):
            return PlainTextResponse(
                content=response.text,
                status_code=response.status_code,
                headers=headers,
                media_type=response.media_type,
            )
        if isinstance(response, _http.HtmlResponse):
            return HTMLResponse(
                content=response.html,
                status_code=response.status_code,
                headers=headers,
                media_type=response.media_type,
            )
        if isinstance(response, _http.RedirectResponse):
            return RedirectResponse(
                url=response.url,
                status_code=response.status_code,
                headers=headers,
            )
        if isinstance(response, _http.FileResponse):
            return FileResponse(
                path=response.path,
                status_code=response.status_code,
                headers=headers,
                media_type=response.media_type,
                filename=response.filename,
            )
        if isinstance(response, _http.StreamResponse):
            return StreamingResponse(
                content=response.stream,
                status_code=response.status_code,
                headers=headers,
                media_type=response.media_type,
            )
        return Response(
            content=response.content,
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )

    # 自动注入

    @_web_stack_required
    def _make_http_endpoint(self, handler: Callable) -> Callable:
        """
        根据处理器签名创建 FastAPI 兼容的 HTTP 端点

        自动检测第一个参数的类型注解：
        - fastapi.Request → 直接透传
        - HttpRequest / 无注解且名称类似 request → 注入 HttpRequest 包装
        - 其他类型 / 非请求参数名 → 不注入

        返回值支持 ErisPulse 自有响应对象（JsonResponse / TextResponse /
        HtmlResponse / RedirectResponse / FileResponse / StreamResponse /
        HttpResponse），由路由边界统一翻译为当前 web 栈响应。元组约定
        ``(body, status_code)`` / ``(body, status_code, headers)`` 按 body
        类型智能落型（str→文本、bytes/bytearray→原始字节、dict/list→JSON）。
        dict/str 裸返回与原生框架 Response 原样透传（原生透传为逃生舱）。

        :param handler: Callable 用户 HTTP 处理函数
        :return: Callable FastAPI 兼容的端点函数

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        sig = inspect.signature(handler)
        params = list(sig.parameters.values())

        if not params:
            # 无参处理器：仅包一层元组返回约定处理（同步保持同步，走线程池）
            if inspect.iscoroutinefunction(handler):

                @functools.wraps(handler)
                async def wrapper_bare(**kwargs):
                    result = handler(**kwargs)
                    if inspect.isawaitable(result):
                        result = await result
                    return _to_http_response(result)

                cast("Any", wrapper_bare).__signature__ = sig
                return wrapper_bare

            @functools.wraps(handler)
            def wrapper_bare_sync(**kwargs):
                return _to_http_response(handler(**kwargs))

            cast("Any", wrapper_bare_sync).__signature__ = sig
            return wrapper_bare_sync

        first_param = params[0]

        # 跳过 *args / **kwargs
        if first_param.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            return handler

        first_ann = first_param.annotation

        # 用户显式使用 FastAPI Request → 直接透传
        if first_ann is Request:
            return handler

        # 判断是否需要注入
        should_wrap = False
        if first_ann is HttpRequest:
            should_wrap = True
        elif first_param.name in _REQUEST_LIKE_NAMES:
            # 无注解或其它注解但名称类似 request → 注入
            should_wrap = True

        if not should_wrap:
            # 不注入 request 的处理器：仅包一层元组返回约定处理。
            # 同步处理器保持同步包装（FastAPI 会走线程池，不阻塞事件循环）
            if inspect.iscoroutinefunction(handler):

                @functools.wraps(handler)
                async def wrapper_plain(**kwargs):
                    result = handler(**kwargs)
                    if inspect.isawaitable(result):
                        result = await result
                    return _to_http_response(result)

                cast("Any", wrapper_plain).__signature__ = sig.replace(
                    parameters=params,
                    return_annotation=sig.return_annotation,
                )
                return wrapper_plain

            @functools.wraps(handler)
            def wrapper_plain_sync(**kwargs):
                return _to_http_response(handler(**kwargs))

            cast("Any", wrapper_plain_sync).__signature__ = sig.replace(
                parameters=params,
                return_annotation=sig.return_annotation,
            )
            return wrapper_plain_sync

        # 构建新签名：第一个参数注解替换为 FastAPI Request
        first_name = first_param.name
        new_params = [
            first_param.replace(annotation=Request),
            *params[1:],
        ]

        @functools.wraps(handler)
        async def wrapper(**kwargs):
            raw_request = kwargs.pop(first_name, None)
            http_request = HttpRequest(raw_request)
            result = handler(http_request, **kwargs)
            if inspect.isawaitable(result):
                result = await result
            return _to_http_response(result)

        cast("Any", wrapper).__signature__ = sig.replace(
            parameters=new_params,
            return_annotation=sig.return_annotation,
        )
        return wrapper

    @_web_stack_required
    def _make_ws_handler(self, handler: Callable) -> Callable:
        """
        根据处理器签名创建 WebSocket 处理器包装

        - 原生 WebSocket 注解（逃生舱）→ 提取 .raw 透传
        - WebSocketConnection / 无注解 → 直接传递 WebSocketConnection

        :param handler: Callable 用户 WebSocket 处理函数
        :return: Callable 接收 WebSocketConnection 的协程包装

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        sig = inspect.signature(handler)
        params = list(sig.parameters.values())

        extract_raw = False
        has_first = False
        if params and params[0].kind not in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            has_first = True
            first_ann = params[0].annotation
            if first_ann is not inspect.Parameter.empty and first_ann is _NativeWebSocket:
                extract_raw = True

        if not has_first:
            # 无参数处理器
            async def _wrapper(ws_conn, *, _h=handler):
                result = _h()
                if inspect.isawaitable(result):
                    await result

            return _wrapper

        if extract_raw:

            async def _wrapper(ws_conn, *, _h=handler):
                result = _h(ws_conn.raw)
                if inspect.isawaitable(result):
                    await result

            return _wrapper

        async def _wrapper(ws_conn, *, _h=handler):
            result = _h(ws_conn)
            if inspect.isawaitable(result):
                await result

        return _wrapper

    @_web_stack_required
    def _make_ws_auth_handler(self, auth_handler: Callable) -> Callable:
        """
        根据签名创建 WebSocket 认证处理器包装

        :param auth_handler: Callable 用户认证函数（返回 bool 或 awaitable bool）
        :return: Callable 接收 WebSocketConnection 的协程包装

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        sig = inspect.signature(auth_handler)
        params = list(sig.parameters.values())

        extract_raw = False
        has_first = False
        if params and params[0].kind not in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            has_first = True
            first_ann = params[0].annotation
            if first_ann is not inspect.Parameter.empty and first_ann is _NativeWebSocket:
                extract_raw = True

        if not has_first:

            async def _wrapper(ws_conn, *, _h=auth_handler):
                result = _h()
                if inspect.isawaitable(result):
                    return await result
                return result

            return _wrapper

        if extract_raw:

            async def _wrapper(ws_conn, *, _h=auth_handler):
                result = _h(ws_conn.raw)
                if inspect.isawaitable(result):
                    return await result
                return result

            return _wrapper

        async def _wrapper(ws_conn, *, _h=auth_handler):
            result = _h(ws_conn)
            if inspect.isawaitable(result):
                return await result
            return result

        return _wrapper

    @_web_stack_required
    def _make_sse_endpoint(
        self,
        handler: Callable,
        module_name: str = "",
        track: bool = True,
        owner: str | None = None,
    ) -> Callable:
        """
        根据处理器签名创建 SSE 端点包装器

        自动检测处理器是否需要 HttpRequest 参数。
        为处理器创建 SseEmitter 实例，通过回调桥接 SSE 协议到当前 web 栈流式响应。
        track=True 时连接自动登记进连接池（kind="sse"），断开时自动注销。
        处理器任务在注册 owner 的归属上下文内创建，连接归属同一 owner；
        响应流结束（客户端断开）时未结束的处理器任务被取消。

        :param handler: Callable 用户 SSE 处理函数
        :param module_name: str 注册路由的命名空间（连接归属，默认: ""）
        :param track: bool 是否将连接登记进连接池（默认: True）
        :param owner: str | None 注册 owner（缺省取命名空间）
        :return: Callable 当前 web 栈兼容的 SSE 端点协程函数

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        sig = inspect.signature(handler)
        params = list(sig.parameters.values())

        wants_request = False
        if params:
            first = params[0]
            if first.annotation in (HttpRequest, Request):
                wants_request = True
            elif first.annotation is SseEmitter:
                wants_request = False
            elif first.name in _REQUEST_LIKE_NAMES:
                wants_request = True

        # 依赖注入声明（Depends）：注册期提取，上下文为处理器第一参（HttpRequest / SseEmitter）
        _depends = extract_depends(handler)
        _owner = owner or module_name

        async def wrapper(request: Request):
            queue: asyncio.Queue = asyncio.Queue()
            is_closed = False

            async def on_send(payload: str):
                if not is_closed:
                    await queue.put(payload)

            async def on_close():
                nonlocal is_closed
                if not is_closed:
                    is_closed = True
                    await queue.put(None)

            http_request = HttpRequest(request)
            if wants_request:
                sse = SseEmitter(
                    on_send=on_send, on_close=on_close, request=http_request
                )
                dep_kwargs = await resolve_depends(_depends, http_request)
                with owner_scope(_owner):
                    handler_task = asyncio.create_task(handler(http_request, sse, **dep_kwargs))
            else:
                sse = SseEmitter(
                    on_send=on_send, on_close=on_close, request=http_request
                )
                dep_kwargs = await resolve_depends(_depends, sse)
                with owner_scope(_owner):
                    handler_task = asyncio.create_task(handler(sse, **dep_kwargs))

            if track:
                # 连接归属取注册 owner；适配器以平台名为 owner 注册的路由由 close_owner(platform) 命中
                connections.register(
                    sse, namespace=module_name, kind="sse", owner=_owner
                )

            async def generator():
                try:
                    yield ":ok\n\n"
                    while True:
                        payload = await queue.get()
                        if payload is None:
                            break
                        yield payload
                finally:
                    # 覆盖正常关闭与客户端断开（GeneratorExit）两条路径：注销连接并取消处理器任务
                    if track:
                        connections.unregister(sse)
                    if not handler_task.done():
                        handler_task.cancel()

            try:
                return StreamingResponse(
                    generator(),
                    media_type="text/event-stream",
                    headers={
                        "Cache-Control": "no-cache",
                        "Connection": "keep-alive",
                        "X-Accel-Buffering": "no",
                    },
                )
            except Exception:
                handler_task.cancel()
                if track:
                    connections.unregister(sse)
                raise

        return wrapper

    @_web_stack_required
    def _create_sse_route(
        self,
        full_path: str,
        module_name: str,
        handler: Callable,
        track: bool = True,
        **kwargs: Any,
    ) -> None:
        """
        {!--< internal-use >!--}
        在当前 app 实例上创建 SSE 路由（纯路由创建，不做重复检查、不写记录）

        由 ``_register_sse_endpoint``（新注册）与 ``_restore_routes_from_records``（恢复）共用。

        :param full_path: str 完整路由路径
        :param module_name: str 命名空间
        :param handler: Callable 用户 SSE 处理函数
        :param track: bool 是否将连接登记进连接池（默认: True）
        :param kwargs: API 文档参数（summary / description / tags / response_model / deprecated，其余键忽略）
        :return: None 无返回值
        {!--< internal-use >!--}
        """
        endpoint = self._make_sse_endpoint(
            handler,
            module_name=module_name,
            track=track,
            owner=self._owner_for_namespace(module_name),
        )
        route = APIRoute(
            path=full_path,
            endpoint=endpoint,
            methods=["GET"],
            name=f"{module_name}_{full_path.replace('/', '_')}_sse",
            **{
                k: v
                for k, v in kwargs.items()
                if k
                in ("summary", "description", "tags", "response_model", "deprecated")
            },
        )
        self._mount_route(route)
        self._save_route_object(module_name, full_path, "sse", route)

    def _register_sse_endpoint(
        self,
        full_path: str,
        module_name: str,
        handler: Callable,
        track: bool = True,
        **kwargs: Any,
    ) -> None:
        """
        SSE 路由注册内部实现

        {!--< internal-use >!--}
        包含重复检查、owner 追踪、记录写入；路由创建委托 :meth:`_create_sse_route`。

        :param full_path: str 完整路由路径
        :param module_name: str 命名空间
        :param handler: Callable 用户 SSE 处理函数
        :param track: bool 是否将连接登记进连接池（默认: True）
        :param kwargs: API 文档参数，透传 :meth:`_create_sse_route`
        :return: None 无返回值
        :raises ValueError: 路径已注册时
        {!--< /internal-use >!--}
        """
        if full_path in self._sse_routes.get(module_name, {}):
            raise ValueError(
                i18n.t(
                    "core.router.sse_path_exists", path=full_path, module=module_name
                )
            )

        self._track_owner_namespace(module_name)
        self._create_sse_route(full_path, module_name, handler, track=track, **kwargs)
        self._sse_routes[module_name][full_path] = handler

        logger.trace(
            i18n.t("core.router.register_sse", module=module_name, path=full_path)
        )

    @staticmethod
    async def _run_ws_hooks(
        ws_conn: WebSocketConnection, hook_type: str, **kwargs: Any
    ) -> None:
        """
        执行 WebSocket 生命周期钩子（单个钩子异常仅记日志，不中断其余钩子）

        :param ws_conn: WebSocketConnection 连接实例
        :param hook_type: str 钩子类型（"disconnect" / "error"）
        :param kwargs: 透传给钩子的关键字参数（如 reason / error）
        :return: None 无返回值

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        hooks = (
            ws_conn._on_disconnect_handlers
            if hook_type == "disconnect"
            else ws_conn._on_error_handlers
        )
        for hook in hooks:
            try:
                result = hook(ws_conn, **kwargs)
                if inspect.isawaitable(result):
                    await result
            except Exception as e:
                logger.trace(i18n.t("core.router.ws_hook_error", error=e))

    def _setup_core_routes(self) -> None:
        """
        设置系统核心路由（/health、/metrics、/ping、/robots.txt、/）

        :return: None 无返回值

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """

        @self.app.get("/health")
        async def health_check() -> dict[str, Any]:
            """
            各核心组件运行状态

            storage 取已初始化且未处于建池失败冷却期；status 在任一适配器已启动
            且存储可用时为 ok，否则为 degraded。

            :return: [dict] 包含 status/router/storage/adapter/module 布尔状态
            """
            from . import adapter, module, storage

            counters = runtime_metrics.snapshot()
            storage_ok = storage._health_ok()
            adapter_ok = len(adapter._started_instances) > 0
            try:
                aggregates_inflight = aggregation.counts().get("inflight", 0)
            except Exception:
                aggregates_inflight = 0
            return {
                "status": "ok" if adapter_ok and storage_ok else "degraded",
                "router": self._uvicorn_server is not None,
                "storage": storage_ok,
                "adapter": adapter_ok,
                "module": len(module._loaded_modules) > 0,
                "instance_id": runtime_metrics.instance_id,
                "uptime_seconds": round(runtime_metrics.uptime_seconds, 1),
                "events_received": counters.get("events.received_total", 0),
                "aggregates_inflight": aggregates_inflight,
            }

        @self.app.get("/metrics", include_in_schema=False)
        async def metrics_endpoint() -> Any:
            """
            Prometheus 文本格式指标（默认关闭）

            由 ``ErisPulse.server.metrics_enabled`` 配置开关控制；输出事件
            接收计数（含按类型）与进程运行时长。无鉴权，公网部署时建议由
            反向代理限制访问。

            :return: Response 文本格式指标
            """
            from fastapi import Response

            from .config import config as config_mgr

            enabled = bool(
                config_mgr.getConfig("ErisPulse.server.metrics_enabled", False)
            )
            if not enabled:
                return Response(status_code=404)
            return Response(
                content=runtime_metrics.render_prometheus(),
                media_type="text/plain; version=0.0.4; charset=utf-8",
            )

        @self.app.get("/ping")
        async def ping() -> dict[str, Any]:
            """
            连通性检查端点

            :return: dict[str, Any] 包含响应状态和时间戳
            """
            return {"pong": True, "timestamp": datetime.now(UTC).isoformat()}

        @self.app.get("/robots.txt", include_in_schema=False)
        async def robots_txt():
            """
            禁止爬虫/AI 爬虫收录路由

            {!--< internal-use >!--}

            :return: [PlainTextResponse] robots.txt 规则
            """
            from fastapi.responses import PlainTextResponse

            return PlainTextResponse(
                "User-agent: *\n"
                "Disallow: /\n"
                "\n"
                "User-agent: GPTBot\n"
                "Disallow: /\n"
                "\n"
                "User-agent: CCBot\n"
                "Disallow: /\n"
                "\n"
                "User-agent: Claude-Web\n"
                "Disallow: /\n"
                "\n"
                "User-agent: anthropic-ai\n"
                "Disallow: /\n"
                "\n"
                "User-agent: Google-Extended\n"
                "Disallow: /\n"
                "\n"
                "User-agent: FacebookBot\n"
                "Disallow: /\n"
                "\n"
                "User-agent: Bytespider\n"
                "Disallow: /\n"
                "\n"
                "User-agent: Baiduspider\n"
                "Disallow: /\n"
                "\n"
                "User-agent: YandexBot\n"
                "Disallow: /\n"
                "\n"
                "User-agent: Sogou\n"
                "Disallow: /\n"
            )

        @self.app.get("/", include_in_schema=False)
        async def root_page(request: Request) -> HTMLResponse:
            from .assets import render_root_page

            entries: list[dict] = []
            for entry in self._home_entries:
                name = entry["name"]
                if isinstance(name, dict) and "i18n" in name:
                    name = i18n.t(name["i18n"], default=name.get("default", ""))
                entries.append({
                    "name": name,
                    "url": entry["url"],
                    "icon_svg": entry.get("icon_svg", ""),
                })
            html = render_root_page(
                version=self._erispulse_version(),
                sub_text=i18n.t("core.router.root_page_text"),
                docs_link=i18n.t("core.router.link_docs"),
                community_link=i18n.t("core.router.link_community"),
                entries=entries or None,
            )
            return HTMLResponse(content=html)

    def _setup_error_pages(self) -> None:
        """
        设置错误页面

        {!--< internal-use >!--}
        为 GET 请求添加 ErisPulse 主题化错误页面。
        POST 等非 GET 请求仍然返回 JSON 格式的错误响应。
        所有错误码共用同一套 HTML 模板（``render_error_page``），仅注入不同的标题/描述。

        :return: None 无返回值
        {!--< /internal-use >!--}
        """
        from http import HTTPStatus
        from typing import NamedTuple

        from .assets import render_error_page

        def _html(code: int, title: str, desc: str = "") -> str:
            return render_error_page(
                code=code,
                title=title,
                home_link=i18n.t("core.router.error_page_home"),
                desc=desc or None,
            )

        class _Spec(NamedTuple):
            code: int | type[Exception]
            title_key: str
            desc_key: str
            log_error: bool = False

        # 一张声明式表：code → 标题/描述 i18n key；JSON message 从 HTTPStatus 标准短语派生
        specs = [
            _Spec(404, "core.router.error_404_title", "core.router.error_404_desc"),
            _Spec(403, "core.router.error_403_title", "core.router.error_403_desc"),
            _Spec(500, "core.router.error_500_title", "core.router.error_500_desc", log_error=True),
            _Spec(502, "core.router.error_500_title", "core.router.error_502_desc"),
            _Spec(503, "core.router.error_500_title", "core.router.error_503_desc"),
            _Spec(Exception, "core.router.error_generic_title", "core.router.error_generic_desc", log_error=True),
        ]

        def _make_error_handler(spec: _Spec):
            code = spec.code if isinstance(spec.code, int) else 500
            phrase = HTTPStatus(code).phrase

            async def _handler(request: Request, exc):
                if spec.log_error:
                    logger.error(i18n.t("core.router.unhandled_exception", error=exc))
                if request.method == "GET" and "text/html" in request.headers.get(
                    "accept", ""
                ):
                    return HTMLResponse(
                        content=_html(code, i18n.t(spec.title_key), i18n.t(spec.desc_key)),
                        status_code=code,
                    )
                return JSONResponse(
                    status_code=code,
                    content={"status": "error", "code": code, "message": phrase},
                )

            return _handler

        for spec in specs:
            self.app.exception_handler(spec.code)(_make_error_handler(spec))

    @_web_stack_required
    def _restore_routes_from_records(self) -> None:
        """
        将内部记录中已有的路由重新注册到当前 FastAPI 实例

        :return: None 无返回值

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        restored_http = 0
        for module_name, paths in self._http_routes.items():
            for full_path, method_map in paths.items():
                methods = list(method_map.keys())
                if not methods:
                    continue
                handler = method_map[methods[0]]
                endpoint = self._bind_endpoint_owner(
                    self._make_http_endpoint(handler), self._owner_for_namespace(module_name)
                )
                route = APIRoute(
                    path=full_path,
                    endpoint=endpoint,
                    methods=methods,
                    name=f"{module_name}_{full_path.replace('/', '_')}",
                )
                self.app.router.routes.append(route)
                restored_http += 1

        restored_ws = 0
        for module_name, paths in self._websocket_routes.items():
            for full_path, (handler, auth_handler, auto_accept, track) in paths.items():
                # 直接在 FastAPI 上注册，跳过重复检查（记录已存在）
                wrapped_handler = self._make_ws_handler(handler)
                wrapped_auth = (
                    self._make_ws_auth_handler(auth_handler) if auth_handler else None
                )

                _ws_endpoint = self._make_ws_endpoint_fn(
                    full_path,
                    module_name,
                    wrapped_handler,
                    wrapped_auth,
                    auto_accept,
                    track,
                )

                self.app.add_api_websocket_route(
                    path=full_path,
                    endpoint=_ws_endpoint,
                    name=f"{module_name}_{full_path.replace('/', '_')}",
                )
                restored_ws += 1

        restored_sse = 0
        for module_name, paths in self._sse_routes.items():
            for full_path, handler in paths.items():
                self._create_sse_route(full_path, module_name, handler)
                restored_sse += 1

        if restored_http or restored_ws or restored_sse:
            logger.trace(
                i18n.t(
                    "core.router.routes_restored",
                    http=restored_http,
                    ws=restored_ws,
                    sse=restored_sse,
                )
            )

    # 路由中间件

    @_web_stack_required
    def _ensure_middleware_installed(self) -> None:
        """
        确保 FastAPI 级中间件已安装（幂等；app 已启动后安装失败仅记日志跳过）

        :return: None 无返回值

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if self._middleware_installed:
            return
        self._middleware_installed = True

        # 如果 app 已启动过（middleware_stack 已构建），无法再添加中间件
        # 此时跳过，已有的中间件仍会生效
        try:

            @self.app.middleware("http")
            async def route_middleware_pipeline(request: Request, call_next):
                path = request.url.path
                # 请求关联 ID：优先沿用客户端 X-Request-ID（分布式追踪），否则生成
                request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())

                logger.trace(
                    i18n.t(
                        "core.router.middleware_request",
                        method=request.method,
                        path=path,
                    )
                )

                # 钩子: HTTP请求接收（后台发射，不阻塞请求路径）
                lifecycle.fire(
                    "server.request",
                    {
                        "method": request.method,
                        "path": path,
                        "client_ip": request.client.host if request.client else None,
                        "request_id": request_id,
                    },
                )

                for mw in self._global_middlewares:
                    if mw._before:
                        result = (
                            await mw._before(request)
                            if inspect.iscoroutinefunction(mw._before)
                            else mw._before(request)
                        )
                        short_circuit = self._middleware_response(result)
                        if short_circuit is not None:
                            logger.trace(
                                i18n.t("core.router.middleware_short_circuit", path=path)
                            )
                            return short_circuit

                for pattern, mws in self._route_middlewares.items():
                    if self._match_path(pattern, path):
                        for mw in mws:
                            if mw._before:
                                result = (
                                    await mw._before(request)
                                    if inspect.iscoroutinefunction(mw._before)
                                    else mw._before(request)
                                )
                                short_circuit = self._middleware_response(result)
                                if short_circuit is not None:
                                    logger.trace(
                                        i18n.t("core.router.middleware_short_circuit", path=path)
                                    )
                                    return short_circuit

                logger.trace(
                    i18n.t(
                        "core.router.handler_called",
                        method=request.method,
                        path=path,
                    )
                )
                response = await call_next(request)

                # 钩子: HTTP响应发送（后台发射，不阻塞请求路径）
                lifecycle.fire(
                    "server.response",
                    {
                        "method": request.method,
                        "path": path,
                        "status_code": response.status_code,
                        "client_ip": request.client.host if request.client else None,
                        "request_id": request_id,
                    },
                )

                for pattern, mws in reversed(list(self._route_middlewares.items())):
                    if self._match_path(pattern, path):
                        for mw in reversed(mws):
                            if mw._after:
                                resp = (
                                    await mw._after(request, response)
                                    if inspect.iscoroutinefunction(mw._after)
                                    else mw._after(request, response)
                                )
                                if resp is not None:
                                    response = self._middleware_response(resp) or resp

                for mw in reversed(self._global_middlewares):
                    if mw._after:
                        resp = (
                            await mw._after(request, response)
                            if inspect.iscoroutinefunction(mw._after)
                            else mw._after(request, response)
                        )
                        if resp is not None:
                            response = self._middleware_response(resp) or resp

                # 回写关联 ID 到响应头，便于客户端/日志串联追踪
                response.headers["X-Request-ID"] = request_id
                return response
        except RuntimeError:
            logger.trace(i18n.t("core.router.middleware_skip"))

    def middleware(self, *paths: str) -> Callable:
        """
        路由中间件装饰器

        :param paths: str 路径匹配模式 (支持通配符), 留空则为全局中间件
        :return: Callable 装饰器

        {!--< tips >!--}
        前置中间件签名: (request) -> request | Response，返回 Response 即短路，后续中间件与处理器不再执行
        后置中间件签名: (request, response) -> response | None，返回 Response 替换响应，返回 None 保持原响应
        根据函数参数数量自动判断是前置还是后置
        paths 参数为 glob 模式路径匹配，如 "/MyModule/*"，而非 (module_name, pattern)
        {!--< /tips >!--}

        :example:
        >>> @sdk.router.middleware()
        ... async def log_all(request):
        ...     return request
        >>>
        >>> @sdk.router.middleware("/MyModule/api/*")
        ... async def auth_check(request):
        ...     return request
        """
        self._ensure_middleware_installed()

        def decorator(func):
            sig = inspect.signature(func)
            params = list(sig.parameters.keys())
            is_after = len(params) >= 2 and "response" in params
            mw = FuncMiddleware(after=func) if is_after else FuncMiddleware(before=func)

            owner = current_owner.get()
            if paths:
                for p in paths:
                    self._route_middlewares[p].append(mw)
            else:
                self._global_middlewares.append(mw)
            if owner is not None:
                self._middleware_records.append(
                    {"owner": owner, "middleware": mw, "paths": tuple(paths) if paths else None}
                )
            return func

        return entry_owned(decorator)

    @entry_owned
    def add_middleware(
        self, before: Callable | None = None, after: Callable | None = None, *paths: str
    ) -> None:
        """
        添加中间件函数

        :param before: Callable | None 前置中间件 (可选)
        :param after: Callable | None 后置中间件 (可选)
        :param paths: str 路径匹配模式, 留空为全局
        :return: None 无返回值
        """
        self._ensure_middleware_installed()
        mw = FuncMiddleware(before=before, after=after)
        owner = current_owner.get()
        if paths:
            for p in paths:
                self._route_middlewares[p].append(mw)
        else:
            self._global_middlewares.append(mw)
        if owner is not None:
            self._middleware_records.append(
                {"owner": owner, "middleware": mw, "paths": tuple(paths) if paths else None}
            )

    @entry_owned
    def register_home_entry(self, name: str | dict, url: str, icon_svg: str = "") -> None:
        """
        在根路由页面注册一个入口按钮

        :param name: str | dict 按钮显示文本。纯文本直接传入字符串；
                      也可传入 i18n 字典格式: {"i18n": "key", "default": "兜底"}
        :param url: str 按钮链接地址
        :param icon_svg: str 可选 SVG 图标标记 (默认: "")
        :return: None 无返回值

        :example:
        >>> # 纯文本
        >>> router.register_home_entry(name="Dashboard", url="/Dashboard")
        >>>
        >>> # i18n 字典格式
        >>> router.register_home_entry(
        ...     name={"i18n": "core.router.entry_dashboard", "default": "Dashboard"},
        ...     url="/Dashboard",
        ... )
        >>>
        >>> # 带 SVG 图标
        >>> router.register_home_entry(
        ...     name="控制台",
        ...     url="/console",
        ...     icon_svg='<svg width=\"18\" height=\"18\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\"><path d=\"M4 17l6-6-6-6\"/></svg>',
        ... )
        """
        # 记录注册归属：模块加载期间注册的入口按钮在模块卸载时自动移除
        self._home_entries.append(
            {
                "name": name,
                "url": url,
                "icon_svg": icon_svg,
                "owner": current_owner.get(),
            }
        )

    def unregister_home_entries_by_owner(self, owner: str) -> int:
        """
        移除指定归属者注册的全部首页入口按钮

        :param owner: str 归属者（模块名或适配器平台名）
        :return: int 移除的入口数量
        """
        before = len(self._home_entries)
        self._home_entries = [e for e in self._home_entries if e.get("owner") != owner]
        return before - len(self._home_entries)

    @staticmethod
    def _match_path(pattern: str, path: str) -> bool:
        """
        通配符路径匹配

        :param pattern: str 匹配模式
        :param path: str 实际路径
        :return: bool 是否匹配

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if pattern == "*":
            return True
        if pattern.endswith("/**"):
            prefix = pattern[:-3]
            return path == prefix or path.startswith(prefix + "/")
        if pattern.endswith("/*"):
            prefix = pattern[:-2]
            return path.startswith(prefix + "/")
        return pattern == path

    # 路由对象索引存取（按对象同一性精确注销的支撑，见 _route_objects）

    def _shadow_registration(self) -> bool:
        """
        {!--< internal-use >!--}
        当前注册上下文是否属于影子 owner（影子 owner 的路由只登记不挂载）

        :return: bool 是否影子注册上下文
        """
        try:
            from ..runtime.context import get_current_owner
            from .ownership import ownership as _ownership

            return _ownership.is_shadow(get_current_owner())
        except Exception:
            return False

    def _mount_route(self, route: Any) -> Any:
        """
        {!--< internal-use >!--}
        把 route 挂载到 Starlette app（全路由唯一挂载点）

        影子 owner 注册的路由只登记不挂载：route 由调用方经
        ``_save_route_object`` 留档，counts 审计可见、reclaim 可清，
        但对真实流量不可达。

        :param route: Any APIRoute / WebSocketRoute 路由对象
        :return: Any 传入的路由对象（供 WS 等调用方留存）
        """
        if self._shadow_registration():
            logger.trace(
                f"shadow route registered (not mounted): {getattr(route, 'path', '?')}"
            )
            return route
        self.app.router.routes.append(route)
        return route

    def _save_route_object(self, namespace: str, full_path: str, kind: str, route: Any) -> None:
        """
        {!--< internal-use >!--}
        记录 route 对象引用（kind ∈ {"http", "ws", "sse"}）

        :param namespace: str 命名空间
        :param full_path: str 完整路由路径
        :param kind: str 路由类型
        :param route: Any 路由对象
        :return: None 无返回值
        """
        self._route_objects[(namespace, full_path)].append((kind, route))

    def _take_saved_routes(self, namespace: str, full_path: str, kind: str) -> list[Any]:
        """
        {!--< internal-use >!--}
        取出指定类型的已保存 route 对象（其它类型的索引条目保留）

        :param namespace: str 命名空间
        :param full_path: str 完整路由路径
        :param kind: str 路由类型
        :return: list[Any] 取出的路由对象列表（无记录时为空列表）
        """
        entries = self._route_objects.get((namespace, full_path))
        if not entries:
            return []
        taken = [route for entry_kind, route in entries if entry_kind == kind]
        remaining = [(entry_kind, route) for entry_kind, route in entries if entry_kind != kind]
        if remaining:
            self._route_objects[(namespace, full_path)] = remaining
        else:
            self._route_objects.pop((namespace, full_path), None)
        return taken

    # 装饰器路由

    @_web_stack_required
    def _http_decorate(
        self, full_path: str, module_name: str, methods: list[str] | None = None, **kwargs: Any
    ) -> Callable:
        """
        HTTP 路由装饰器内部实现

        :param full_path: str 完整路由路径
        :param module_name: str 命名空间
        :param methods: list[str] | None HTTP 方法列表（默认: ["POST"]）
        :param kwargs: 可选路由参数（summary / description / tags / response_model /
                       deprecated / rate_limit / middlewares，其余键忽略）；
                       middlewares 为前置/后置中间件函数或 FuncMiddleware 实例列表，
                       按传入顺序登记到本路由完整路径（走既有路径中间件管线）
        :return: Callable 装饰器（注册路由后原样返回被装饰函数）

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """

        def decorator(func):
            resolved_methods = methods or DEFAULT_HTTP_METHODS
            route_kwargs = {}
            for k in ("summary", "description", "tags", "response_model", "deprecated"):
                if k in kwargs and kwargs[k] is not None:
                    route_kwargs[k] = kwargs[k]

            route = APIRoute(
                path=full_path,
                endpoint=self._bind_endpoint_owner(
                    self._make_http_endpoint(func), self._owner_for_namespace(module_name)
                ),
                methods=resolved_methods,
                name=f"{module_name}_{full_path.replace('/', '_')}",
                **route_kwargs,
            )
            self._mount_route(route)
            self._save_route_object(module_name, full_path, "http", route)

            for m in resolved_methods:
                self._http_routes[module_name].setdefault(full_path, {})[m] = func

            self._track_owner_namespace(module_name)

            middlewares = kwargs.get("middlewares")
            if middlewares:
                for item in middlewares:
                    if isinstance(item, FuncMiddleware):
                        self.add_middleware(item._before, item._after, full_path)
                    else:
                        self.middleware(full_path)(item)

            rate_limit = kwargs.get("rate_limit")
            if rate_limit:
                self._apply_rate_limit(full_path, rate_limit)

            logger.trace(
                i18n.t(
                    "core.router.register_http",
                    module=module_name,
                    path=full_path,
                    methods=resolved_methods,
                )
            )
            return func

        return entry_owned(decorator)

    def _ws_decorate(self, full_path: str, module_name: str, **kwargs: Any) -> Callable:
        """
        WebSocket 路由装饰器内部实现

        :param full_path: str 完整路由路径
        :param module_name: str 命名空间
        :param kwargs: WebSocket 注册参数（auth_handler / auto_accept / track，其余键忽略）
        :return: Callable 装饰器（注册路由后原样返回被装饰函数）

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """

        def decorator(func):
            auth_handler = kwargs.get("auth_handler")
            auto_accept = kwargs.get("auto_accept", DEFAULT_WS_AUTO_ACCEPT)
            track = kwargs.get("track", True)
            self._register_ws_endpoint(
                full_path, module_name, func, auth_handler, auto_accept, track
            )
            return func

        return entry_owned(decorator)

    def _resolve_namespace(self, module_name_or_path: str, path: str | None) -> tuple[str, str]:
        """
        {!--< internal-use >!--}
        解析装饰器路由的命名空间与路径

        - 双参形态 ``@router.get("MyModule", "/path")``：显式命名空间，规则不变
        - 单参形态 ``@router.get("/path")`` / ``@router.ws("api")``：命名空间
          自动归属当前 owner（模块/适配器加载上下文），与其余触发器
          （命令 / 事件处理器）的归属规则一致

        :param module_name_or_path: str 双参时为模块名，单参时为路径
        :param path: str | None 双参路径；单参形态为 None
        :return: tuple[str, str] (namespace, path)
        :raises ValueError: 单参形态且无归属上下文时
        """
        if path is not None:
            return module_name_or_path, path
        owner = current_owner.get()
        if not owner:
            raise ValueError(
                i18n.t("core.router.namespace_required", path=module_name_or_path)
            )
        return owner, module_name_or_path

    def http(
        self,
        module_name_or_path: str,
        path: str | None = None,
        methods: list[str] | None = None,
        **kwargs: Any,
    ) -> Callable:
        """
        HTTP 路由装饰器

        支持两种形态（推荐单参，与命令/事件触发器一致）：
        - ``@router.http("/api/data")``：命名空间自动归属当前模块（加载上下文）
        - ``@router.http("MyModule", "/api/data")``：显式命名空间

        :param module_name_or_path: str 模块名称或路由路径（单参形态）
        :param path: str | None 路由路径（双参形态时传入）
        :param methods: list[str] | None HTTP 方法列表 (默认: ["POST"])
        :param kwargs: 可选路由参数，支持键：rate_limit (str|dict 限流规则)、
                       summary (str API 摘要)、description (str API 描述)、
                       tags (list[str] API 标签)、response_model (type 响应模型)、
                       deprecated (bool 是否废弃)、middlewares (list 路由级中间件，
                       元素为前置/后置中间件函数或 FuncMiddleware 实例，
                       按传入顺序登记到本路由完整路径)
        :return: Callable 装饰器

        :example:
        >>> # 单参（推荐）：自动归属 模块名/api/data
        >>> @sdk.router.http("/api/data", methods=["GET", "POST"])
        ... async def handle_data(request):
        ...     return {"ok": True}

        >>> # 双参：显式指定模块名
        >>> @sdk.router.http("MyModule", "/api/data", methods=["GET", "POST"])
        ... async def handle_data(request):
        ...     return {"ok": True}
        """
        namespace, resolved_path = self._resolve_namespace(module_name_or_path, path)
        full_path = self._normalize_path(namespace, resolved_path)
        return self._http_decorate(full_path, namespace, methods, **kwargs)

    def get(self, module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable:
        """
        GET 路由装饰器

        单参形态 ``@router.get("/path")`` 命名空间自动归属当前模块；
        双参形态 ``@router.get("MyModule", "/path")`` 显式指定。

        :param module_name_or_path: str 模块名称或路由路径（单参形态）
        :param path: str | None 路由路径（双参形态时传入）
        :param kwargs: 透传 :meth:`http` 的可选路由参数
        :return: Callable 装饰器
        """
        namespace, resolved_path = self._resolve_namespace(module_name_or_path, path)
        return self.http(namespace, resolved_path, methods=["GET"], **kwargs)

    def post(self, module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable:
        """
        POST 路由装饰器（单参/双参形态见 :meth:`get`）

        :param module_name_or_path: str 模块名称或路由路径（单参形态）
        :param path: str | None 路由路径（双参形态时传入）
        :param kwargs: 透传 :meth:`http` 的可选路由参数
        :return: Callable 装饰器
        """
        namespace, resolved_path = self._resolve_namespace(module_name_or_path, path)
        return self.http(namespace, resolved_path, methods=["POST"], **kwargs)

    def put(self, module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable:
        """
        PUT 路由装饰器（单参/双参形态见 :meth:`get`）

        :param module_name_or_path: str 模块名称或路由路径（单参形态）
        :param path: str | None 路由路径（双参形态时传入）
        :param kwargs: 透传 :meth:`http` 的可选路由参数
        :return: Callable 装饰器
        """
        namespace, resolved_path = self._resolve_namespace(module_name_or_path, path)
        return self.http(namespace, resolved_path, methods=["PUT"], **kwargs)

    def delete(self, module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable:
        """
        DELETE 路由装饰器（单参/双参形态见 :meth:`get`）

        :param module_name_or_path: str 模块名称或路由路径（单参形态）
        :param path: str | None 路由路径（双参形态时传入）
        :param kwargs: 透传 :meth:`http` 的可选路由参数
        :return: Callable 装饰器
        """
        namespace, resolved_path = self._resolve_namespace(module_name_or_path, path)
        return self.http(namespace, resolved_path, methods=["DELETE"], **kwargs)

    def ws(self, module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable:
        """
        WebSocket 路由装饰器

        单参形态 ``@router.ws("api")`` 命名空间自动归属当前模块（实际路径
        ``模块名/api``）；双参形态 ``@router.ws("MyModule", "/api")`` 显式指定。

        :param module_name_or_path: str 模块名称或 WebSocket 路径（单参形态）
        :param path: str | None WebSocket 路径（双参形态时传入）
        :param kwargs: WebSocket 注册参数：auth_handler (Callable 认证函数, 可选)、
                       auto_accept (bool 是否自动 accept, 默认: True)、
                       track (bool 连接登记, 默认: True；False 时连接不登记进连接池)
        :return: Callable 装饰器

        {!--< tips >!--}
        推荐单参注册与 auth_handler 进行连接确认，而非关闭 auto_accept。
        仅在需要完全控制连接流程时才设置 auto_accept=False。
        {!--< /tips >!--}

        :example:
        >>> # 单参（推荐）：自动归属 模块名/chat
        >>> @sdk.router.ws("chat")
        ... async def chat(websocket):
        ...     websocket.join_group("chat")
        ...     await websocket.send_text("Hello!")

        >>> # 双参：显式指定模块名
        >>> @sdk.router.ws("MyModule", "/ws/chat")
        ... async def chat(websocket):
        ...     await websocket.send_text("Hello!")
        """
        namespace, resolved_path = self._resolve_namespace(module_name_or_path, path)
        full_path = self._normalize_path(namespace, resolved_path)
        return self._ws_decorate(full_path, namespace, **kwargs)

    def sse(self, module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable:
        """
        SSE (Server-Sent Events) 路由装饰器

        单参形态 ``@router.sse("/events")`` 命名空间自动归属当前模块；
        双参形态 ``@router.sse("MyModule", "/events")`` 显式指定。

        :param module_name_or_path: str 模块名称或 SSE 端点路径（单参形态）
        :param path: str | None SSE 端点路径（双参形态时传入）
        :param kwargs: SSE 注册参数：track (bool 连接登记, 默认: True)、
                       summary (str API 摘要)、description (str API 描述)、
                       tags (list[str] API 标签)、response_model (type 响应模型)、
                       deprecated (bool 是否废弃)
        :return: Callable 装饰器

        :example:
        >>> # 单参（推荐）：自动归属 模块名/events
        >>> @sdk.router.sse("/events")
        ... async def event_stream(sse):
        ...     sse.join_group("dashboard")
        ...     while True:
        ...         await sse.send({"msg": "hello"})
        ...         await asyncio.sleep(1)

        >>> # 双参：显式指定模块名
        >>> @sdk.router.sse("MyModule", "/logs")
        ... async def log_stream(request, sse):
        ...     token = request.query_params.get("token")
        ...     while True:
        ...         line = await get_next_log(token)
        ...         await sse.send(line, event="log")
        """
        namespace, resolved_path = self._resolve_namespace(module_name_or_path, path)
        full_path = self._normalize_path(namespace, resolved_path)
        return self._sse_decorate(full_path, namespace, **kwargs)

    def _sse_decorate(self, full_path: str, module_name: str, **kwargs: Any) -> Callable:
        """
        SSE 路由装饰器内部实现

        :param full_path: str 完整路由路径
        :param module_name: str 命名空间
        :param kwargs: SSE 注册参数，透传 :meth:`_register_sse_endpoint`
        :return: Callable 装饰器（注册路由后原样返回被装饰函数）

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """

        def decorator(func):
            self._register_sse_endpoint(full_path, module_name, func, **kwargs)
            return func

        return entry_owned(decorator)

    # 传统注册 API

    @entry_owned
    @_web_stack_required
    def register_http_route(
        self,
        module_name: str,
        path: str,
        handler: Callable,
        methods: list[str] | None = None,
        rate_limit: str | dict | None = None,
        summary: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        response_model: type | None = None,
        deprecated: bool | None = None,
    ) -> None:
        """
        注册HTTP路由

        :param module_name: str 模块名称
        :param path: str 路由路径
        :param handler: Callable 处理函数
        :param methods: list[str] | None HTTP方法列表(默认["POST"])
        :param rate_limit: str | dict | None 限流规则 (可选, 如 "10/minute")
        :param summary: str | None API 摘要 (可选)
        :param description: str | None API 描述 (可选)
        :param tags: list[str] | None API 标签 (可选)
        :param response_model: type | None 响应模型 (可选)
        :param deprecated: bool | None 是否废弃 (可选)
        :return: None 无返回值

        :raises ValueError: 当路径和方法都已注册时抛出
        """
        if methods is None:
            methods = ["POST"]
        full_path = self._normalize_path(module_name, path)

        # 检查是否有冲突的方法
        conflicting_methods = [
            method
            for method in methods
            if full_path in self._http_routes[module_name]
            and method in self._http_routes[module_name][full_path]
        ]

        if conflicting_methods:
            raise ValueError(
                i18n.t(
                    "core.router.method_conflict",
                    path=full_path,
                    methods=conflicting_methods,
                )
            )

        self._track_owner_namespace(module_name)

        route_kwargs = {
            k: v
            for k, v in [
                ("summary", summary),
                ("description", description),
                ("tags", tags),
                ("response_model", response_model),
                ("deprecated", deprecated),
            ]
            if v is not None
        }

        # 创建路由（端点绑定注册 owner）
        route = APIRoute(
            path=full_path,
            endpoint=self._bind_endpoint_owner(
                self._make_http_endpoint(handler), self._owner_for_namespace(module_name)
            ),
            methods=methods,
            name=f"{module_name}_{path.replace('/', '_')}_{methods[0].lower()}",
            **route_kwargs,
        )
        self._mount_route(route)
        self._save_route_object(module_name, full_path, "http", route)

        # 按方法存储处理器
        if full_path not in self._http_routes[module_name]:
            self._http_routes[module_name][full_path] = {}

        for method in methods:
            self._http_routes[module_name][full_path][method] = handler

        if rate_limit:
            self._apply_rate_limit(full_path, rate_limit)

        logger.trace(
            i18n.t(
                "core.router.register_http",
                module=module_name,
                path=full_path,
                methods=methods,
            )
        )

    def register_webhook(self, *args: Any, **kwargs: Any) -> None:
        """
        注册 HTTP 路由（适配器旧接口别名，原样转发 :meth:`register_http_route`）

        :param args: 位置参数，同 :meth:`register_http_route`（module_name, path, handler, ...）
        :param kwargs: 关键字参数，同 :meth:`register_http_route`
        :return: None 无返回值

        :raises ValueError: 当路径和方法都已注册时抛出
        """
        return self.register_http_route(*args, **kwargs)

    @_web_stack_required
    def unregister_http_route(self, module_name: str, path: str) -> bool:
        """
        取消注册HTTP路由

        :param module_name: str 模块名称
        :param path: str 路由路径
        :return: bool 是否成功取消注册
        """
        try:
            full_path = self._normalize_path(module_name, path)

            http_routes = self._http_routes.get(module_name)
            if http_routes is None or full_path not in http_routes:
                logger.trace(
                    "\n"
                    + i18n.t("core.router.unregister_not_exist", path=full_path)
                    + "\n"
                )
                return False

            # 获取所有方法
            methods = list(http_routes[full_path].keys())
            logger.trace(
                i18n.t("core.router.unregister_http", path=full_path, methods=methods)
            )
            del http_routes[full_path]

            # 路由级状态随路由一并清理：路径级中间件登记与限流窗口记录
            self._route_middlewares.pop(full_path, None)
            rate_prefix = f"route:{full_path}:"
            for key in [k for k in self._rate_limit_store if k.startswith(rate_prefix)]:
                self._rate_limit_store.pop(key, None)
                self._rate_limit_windows.pop(key, None)

            # 从路由列表中移除匹配的路由（有对象索引时按对象同一性精确删除，
            # 无索引条目时按 path 过滤兜底）
            saved_ids = {id(r) for r in self._take_saved_routes(module_name, full_path, "http")}
            if saved_ids:
                self.app.router.routes = [
                    route
                    for route in self.app.router.routes
                    if not (isinstance(route, APIRoute) and id(route) in saved_ids)
                ]
            else:
                self.app.router.routes = [
                    route
                    for route in self.app.router.routes
                    if not (isinstance(route, APIRoute) and route.path == full_path)
                ]

            return True
        except Exception as e:
            logger.error(i18n.t("core.router.unregister_http_failed", error=e))
            return False

    @_web_stack_required
    def _make_ws_endpoint_fn(
        self,
        full_path: str,
        module_name: str,
        wrapped_handler: Callable,
        wrapped_auth: Callable | None,
        auto_accept: bool,
        track: bool = True,
    ) -> Callable[[_NativeWebSocket], Awaitable[None]]:
        """
        {!--< internal-use >!--}
        构建 WebSocket 端点处理函数（注册与恢复路由共用同一实现）

        :param full_path: str 完整路由路径
        :param module_name: str 模块名
        :param wrapped_handler: Callable 已包装的 WebSocket 处理器
        :param wrapped_auth: Callable | None 已包装的鉴权处理器（可为 None）
        :param auto_accept: bool 是否自动 accept 连接
        :param track: bool 是否将连接自动登记进连接池（ErisPulse.connections）
        :return: Callable[[_NativeWebSocket], Awaitable[None]] WebSocket 端点协程函数
        {!--< internal-use >!--}
        """
        # 连接与处理器执行的归属取注册 owner；适配器以平台名为 owner 注册的路由由 close_owner(platform) 命中
        _owner = self._owner_for_namespace(module_name)

        async def _endpoint(websocket: _NativeWebSocket) -> None:
            if auto_accept:
                await websocket.accept()

            ws_conn = WebSocketConnection(websocket)
            if track:
                connections.register(
                    ws_conn, namespace=module_name, kind="server", owner=_owner
                )

            try:
                if wrapped_auth:
                    with owner_scope(_owner):
                        auth_ok = await wrapped_auth(ws_conn)
                    if not auth_ok:
                        await websocket.close(code=WS_CLOSE_POLICY_VIOLATION)
                        return

                # 钩子: WebSocket连接建立
                logger.trace(i18n.t("core.router.ws_connected", path=full_path))
                await lifecycle.emit(
                    "server.websocket.connect",
                    {
                        "path": full_path,
                        "module_name": module_name,
                        "client_ip": websocket.client.host
                        if websocket.client
                        else None,
                    },
                )

                with owner_scope(_owner):
                    await wrapped_handler(ws_conn)

            except (WebSocketDisconnect, _NativeWebSocketDisconnect):
                await self._run_ws_hooks(
                    ws_conn, "disconnect", reason="client_disconnect"
                )
                # 钩子: WebSocket客户端断开
                await lifecycle.emit(
                    "server.websocket.disconnect",
                    {
                        "path": full_path,
                        "module_name": module_name,
                        "reason": "client_disconnect",
                    },
                )
                logger.trace(i18n.t("core.router.client_disconnect", path=full_path))
            except asyncio.CancelledError:
                await self._run_ws_hooks(ws_conn, "disconnect", reason="cancelled")
                await lifecycle.emit(
                    "server.websocket.disconnect",
                    {
                        "path": full_path,
                        "module_name": module_name,
                        "reason": "cancelled",
                    },
                )
                logger.trace(i18n.t("core.router.ws_cancelled", path=full_path))
                raise
            except Exception as e:
                await self._run_ws_hooks(ws_conn, "error", error=str(e))
                await self._run_ws_hooks(ws_conn, "disconnect", reason="error")
                # 钩子: WebSocket异常断开
                await lifecycle.emit(
                    "server.websocket.disconnect",
                    {
                        "path": full_path,
                        "module_name": module_name,
                        "reason": "error",
                        "error": str(e),
                    },
                )
                logger.error(i18n.t("core.router.ws_error", error=e))
                try:
                    await websocket.close(code=WS_CLOSE_INTERNAL_ERROR)
                except Exception:
                    pass
            finally:
                # 连接池注销幂等：认证拒绝 / 正常断开 / 异常断开统一走这里
                if track:
                    connections.unregister(ws_conn)

        return _endpoint

    def _register_ws_endpoint(
        self,
        full_path: str,
        module_name: str,
        handler: Callable[[WebSocketConnection], Awaitable[Any]],
        auth_handler: Callable[[WebSocketConnection], Awaitable[bool]] | None = None,
        auto_accept: bool = DEFAULT_WS_AUTO_ACCEPT,
        track: bool = True,
    ) -> None:
        """
        WebSocket 路由注册内部实现

        :param full_path: str 完整路由路径
        :param module_name: str 命名空间
        :param handler: Callable 用户 WebSocket 处理函数
        :param auth_handler: Callable | None 认证函数（返回 False 时关闭连接）
        :param auto_accept: bool 是否自动 accept 连接
        :param track: bool 是否将连接登记进连接池
        :return: None 无返回值
        :raises ValueError: 路径已注册时

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if full_path in self._websocket_routes[module_name]:
            raise ValueError(i18n.t("core.router.ws_path_exists", path=full_path))

        self._track_owner_namespace(module_name)

        wrapped_handler = self._make_ws_handler(handler)
        wrapped_auth = (
            self._make_ws_auth_handler(auth_handler) if auth_handler else None
        )

        websocket_endpoint = self._make_ws_endpoint_fn(
            full_path, module_name, wrapped_handler, wrapped_auth, auto_accept, track
        )

        ws_route = APIWebSocketRoute(
            path=full_path,
            endpoint=websocket_endpoint,
            name=f"{module_name}_{full_path.replace('/', '_')}",
        )
        self._mount_route(ws_route)
        self._save_route_object(module_name, full_path, "ws", ws_route)
        self._websocket_routes[module_name][full_path] = (
            handler,
            auth_handler,
            auto_accept,
            track,
        )

        logger.trace(
            i18n.t(
                "core.router.register_ws",
                module=module_name,
                path=full_path,
                auth=i18n.t("core.router.auth_required_tag") if auth_handler else "",
            )
        )

    @entry_owned
    @_web_stack_required
    def register_websocket(
        self,
        module_name: str,
        path: str,
        handler: Callable[[WebSocketConnection], Awaitable[Any]],
        auth_handler: Callable[[WebSocketConnection], Awaitable[bool]] | None = None,
        auto_accept: bool = DEFAULT_WS_AUTO_ACCEPT,
        track: bool = True,
    ) -> None:
        """
        注册WebSocket路由

        :param module_name: str 模块名称
        :param path: str WebSocket路径
        :param handler: Callable[[WebSocketConnection], Awaitable[Any]] 主处理函数
        :param auth_handler: Callable[[WebSocketConnection], Awaitable[bool]] | None 认证函数
        :param auto_accept: bool 是否自动调用 websocket.accept()，默认 True
        :param track: bool 是否将连接自动登记进连接池（默认 True；
                      登记后可经 ``connections`` 广播 / 分组 / 跨模块查看）
        :return: None 无返回值

        {!--< tips >!--}
        推荐使用 auth_handler 进行连接确认，而非关闭 auto_accept。
        auth_handler 在连接建立后执行，返回 False 会自动关闭连接。
        仅在需要完全控制连接流程时才设置 auto_accept=False。
        {!--< /tips >!--}

        :raises ValueError: 当路径已注册时抛出
        """
        full_path = self._normalize_path(module_name, path)
        self._register_ws_endpoint(
            full_path, module_name, handler, auth_handler, auto_accept, track
        )

    @_web_stack_required
    def unregister_websocket(self, module_name: str, path: str) -> bool:
        """
        取消注册WebSocket路由

        有对象索引时按对象同一性精确删除并回收索引条目，
        无索引条目时按 path 过滤兜底。

        :param module_name: str 模块名称
        :param path: str WebSocket路径
        :return: bool 是否成功取消注册
        """
        try:
            full_path = self._normalize_path(module_name, path)

            # 检查 WebSocket 路由是否存在于我们的内部记录中
            if (
                ws_routes := self._websocket_routes.get(module_name)
            ) and full_path in ws_routes:
                logger.trace(i18n.t("core.router.unregister_ws", path=full_path))
                del ws_routes[full_path]

                # 从 FastAPI 路由列表中移除对应的 WebSocket 路由
                saved_ids = {
                    id(r) for r in self._take_saved_routes(module_name, full_path, "ws")
                }
                if saved_ids:
                    self.app.router.routes = [
                        route
                        for route in self.app.router.routes
                        if not (
                            isinstance(route, WebSocketRoute) and id(route) in saved_ids
                        )
                    ]
                else:
                    self.app.router.routes = [
                        route
                        for route in self.app.router.routes
                        if not (
                            isinstance(route, WebSocketRoute) and route.path == full_path
                        )
                    ]
                return True

            logger.trace(
                "\n" + i18n.t("core.router.unregister_not_exist", path=full_path) + "\n"
            )
            return False
        except Exception as e:
            logger.error(i18n.t("core.router.unregister_ws_failed", error=e))
            return False

    @entry_owned
    def register_sse(
        self,
        module_name: str,
        path: str,
        handler: Callable,
        **kwargs: Any,
    ) -> None:
        """
        注册 SSE (Server-Sent Events) 路由

        SSE 路由为 HTTP GET 端点，返回 ``text/event-stream`` 流式响应。
        处理器接收 ``SseEmitter`` 实例（以及可选的 ``HttpRequest``），
        通过 ``sse.send()`` 推送事件，调用 ``sse.close()`` 断开连接。

        :param module_name: str 模块名称
        :param path: str SSE 端点路径
        :param handler: Callable 事件处理器, 签名: ``async def handler(sse)`` 或 ``async def handler(request, sse)``
        :param kwargs: SSE 注册参数：track (bool 连接登记, 默认: True)、
                       summary / description / tags / response_model / deprecated
        :return: None 无返回值

        :raises ValueError: 当路径已注册时抛出

        :example:
        >>> async def event_stream(sse):
        ...     for i in range(10):
        ...         await sse.send({"count": i})
        ...         await asyncio.sleep(1)
        >>> router.register_sse("MyModule", "/events", event_stream)
        """
        full_path = self._normalize_path(module_name, path)
        self._register_sse_endpoint(full_path, module_name, handler, **kwargs)

    @_web_stack_required
    def unregister_sse(self, module_name: str, path: str) -> bool:
        """
        取消注册 SSE 路由

        :param module_name: str 模块名称
        :param path: str SSE 路径
        :return: bool 是否成功取消注册
        """
        try:
            full_path = self._normalize_path(module_name, path)

            if (
                sse_routes := self._sse_routes.get(module_name)
            ) and full_path in sse_routes:
                logger.trace(i18n.t("core.router.unregister_sse", path=full_path))
                del sse_routes[full_path]

                saved_ids = {
                    id(r) for r in self._take_saved_routes(module_name, full_path, "sse")
                }
                if saved_ids:
                    self.app.router.routes = [
                        route
                        for route in self.app.router.routes
                        if not (isinstance(route, APIRoute) and id(route) in saved_ids)
                    ]
                else:
                    self.app.router.routes = [
                        route
                        for route in self.app.router.routes
                        if not (
                            isinstance(route, APIRoute)
                            and route.path == full_path
                            and "GET" in (route.methods or set())
                        )
                    ]
                return True

            logger.trace(
                "\n" + i18n.t("core.router.unregister_not_exist", path=full_path) + "\n"
            )
            return False
        except Exception as e:
            logger.error(i18n.t("core.router.unregister_sse_failed", error=e))
            return False

    @_web_stack_required
    def unregister_all_by_namespace(self, namespace: str) -> dict[str, int]:
        """
        清理指定命名空间下的所有路由

        :param namespace: str 命名空间（适配器名或模块名）
        :return: dict 清理统计 {"http_count": int, "websocket_count": int, "sse_count": int}
        """
        result = {"http_count": 0, "websocket_count": 0, "sse_count": 0}

        # 清理 HTTP 路由（有对象索引时按对象同一性精确删除，
        # 无索引条目时按 path 过滤兜底）
        if namespace in self._http_routes:
            paths = list(self._http_routes[namespace].keys())
            for path in paths:
                self._http_routes[namespace].pop(path, None)
                result["http_count"] += 1
            saved_ids = {
                id(route)
                for path in paths
                for route in self._take_saved_routes(namespace, path, "http")
            }
            if saved_ids:
                self.app.router.routes = [
                    route
                    for route in self.app.router.routes
                    if not (isinstance(route, APIRoute) and id(route) in saved_ids)
                ]
            else:
                self.app.router.routes = [
                    route
                    for route in self.app.router.routes
                    if not (isinstance(route, APIRoute) and route.path in paths)
                ]
            if namespace in self._http_routes:
                del self._http_routes[namespace]

        if namespace in self._websocket_routes:
            paths = list(self._websocket_routes[namespace].keys())
            for path in paths:
                self._websocket_routes[namespace].pop(path, None)
                result["websocket_count"] += 1
            saved_ids = {
                id(route)
                for path in paths
                for route in self._take_saved_routes(namespace, path, "ws")
            }
            if saved_ids:
                self.app.router.routes = [
                    route
                    for route in self.app.router.routes
                    if not (isinstance(route, WebSocketRoute) and id(route) in saved_ids)
                ]
            else:
                self.app.router.routes = [
                    route
                    for route in self.app.router.routes
                    if not (isinstance(route, WebSocketRoute) and route.path in paths)
                ]
            if namespace in self._websocket_routes:
                del self._websocket_routes[namespace]

        if namespace in self._sse_routes:
            paths = list(self._sse_routes[namespace].keys())
            for path in paths:
                self._sse_routes[namespace].pop(path, None)
                result["sse_count"] += 1
            saved_ids = {
                id(route)
                for path in paths
                for route in self._take_saved_routes(namespace, path, "sse")
            }
            if saved_ids:
                self.app.router.routes = [
                    route
                    for route in self.app.router.routes
                    if not (isinstance(route, APIRoute) and id(route) in saved_ids)
                ]
            else:
                self.app.router.routes = [
                    route
                    for route in self.app.router.routes
                    if not (
                        isinstance(route, APIRoute)
                        and "GET" in (route.methods or set())
                        and route.path in paths
                    )
                ]
            if namespace in self._sse_routes:
                del self._sse_routes[namespace]

        if (
            result["http_count"] > 0
            or result["websocket_count"] > 0
            or result["sse_count"] > 0
        ):
            logger.info(
                i18n.t(
                    "core.router.namespace_cleaned",
                    namespace=namespace,
                    http=result["http_count"],
                    ws=result["websocket_count"],
                    sse=result["sse_count"],
                )
            )

        # 同步清理 owner 索引：该命名空间已被整体清理，移除其在所有 owner 下的归属记录
        for owner_ns in self._owner_namespaces.values():
            owner_ns.discard(namespace)

        return result

    def unregister_all_by_owner(self, owner: str) -> dict[str, int]:
        """
        清理指定归属者注册的所有路由 / 中间件 / 首页入口

        与 :meth:`unregister_all_by_namespace` 不同，本方法基于注册期间
        通过 ``current_owner`` 自动追踪的归属关系进行清理，适用于"以平台名
        为 owner、却用更细颗粒度命名空间（如 ``onebot11_default``）注册路由"
        的适配器热重载场景，也用于模块卸载时的兜底清理（覆盖中间件与
        首页入口等不携带命名空间的资源）。

        :param owner: str 归属者（适配器平台名或模块名）
        :return: dict 清理统计 {"http_count", "websocket_count", "sse_count", "middleware_count", "home_entry_count"}
        """
        result = {"http_count": 0, "websocket_count": 0, "sse_count": 0}
        for namespace in self._owner_namespaces.pop(owner, set()):
            sub = self.unregister_all_by_namespace(namespace)
            for key in result:
                result[key] += sub[key]

        # 兜底清理该归属者注册的中间件（闭包持有模块代码，卸载后不应继续执行）
        removed_mw = 0
        remaining_records: list[dict] = []
        for record in self._middleware_records:
            if record["owner"] != owner:
                remaining_records.append(record)
                continue
            removed_mw += 1
            mw = record["middleware"]
            paths = record["paths"]
            if paths is None:
                try:
                    self._global_middlewares.remove(mw)
                except ValueError:
                    pass
            else:
                for p in paths:
                    try:
                        self._route_middlewares[p].remove(mw)
                    except (ValueError, KeyError):
                        pass
        self._middleware_records = remaining_records
        for p in [p for p, mws in self._route_middlewares.items() if not mws]:
            self._route_middlewares.pop(p, None)
        result["middleware_count"] = removed_mw

        # 兜底清理该归属者注册的首页入口按钮
        result["home_entry_count"] = self.unregister_home_entries_by_owner(owner)
        return result

    def list_namespaces(self) -> dict[str, dict[str, list[str]]]:
        """
        列出所有已注册的命名空间及其路由

        :return: dict {namespace: {"http": [paths], "websocket": [paths], "sse": [paths]}}

        :example:
        >>> router.list_namespaces()
        {
            "onebot11": {
                "http": ["/onebot11/webhook", "/onebot11/callback"],
                "websocket": ["/onebot11/ws"],
                "sse": ["/onebot11/events"]
            }
        }
        """
        result = {}

        for namespace, routes in self._http_routes.items():
            if namespace not in result:
                result[namespace] = {"http": [], "websocket": [], "sse": []}
            result[namespace]["http"] = list(routes.keys())

        for namespace, routes in self._websocket_routes.items():
            if namespace not in result:
                result[namespace] = {"http": [], "websocket": [], "sse": []}
            result[namespace]["websocket"] = list(routes.keys())

        for namespace, routes in self._sse_routes.items():
            if namespace not in result:
                result[namespace] = {"http": [], "websocket": [], "sse": []}
            result[namespace]["sse"] = list(routes.keys())

        return result

    def get_module_routes(self, module_name: str) -> dict[str, list[dict]]:
        """
        获取指定命名空间的详细路由信息

        与 list_namespaces() 不同，此方法返回每个路由的详细信息：
        - HTTP 路由包含路径和 HTTP 方法列表
        - WebSocket 路由包含路径和是否需要认证
        - SSE 路由包含路径和流式标记

        :param module_name: str 模块/平台名称
        :return: {"http": [...], "websocket": [...], "sse": [...]}
           http: [{"path": str, "methods": [str]}]
           websocket: [{"path": str, "auth": bool}]
           sse: [{"path": str, "streaming": true}]

        :example:
        >>> router.get_module_routes("onebot11")
        {
            "http": [{"path": "/onebot11/webhook", "methods": ["POST"]}],
            "websocket": [{"path": "/onebot11/ws", "auth": true}],
            "sse": [{"path": "/onebot11/events", "streaming": true}]
        }
        """
        result: dict[str, list[dict]] = {"http": [], "websocket": [], "sse": []}

        for path, method_map in self._http_routes.get(module_name, {}).items():
            result["http"].append(
                {
                    "path": path,
                    "methods": sorted(method_map.keys()),
                }
            )

        for path, (_, auth_handler, _, _) in self._websocket_routes.get(
            module_name, {}
        ).items():
            result["websocket"].append(
                {
                    "path": path,
                    "auth": auth_handler is not None,
                }
            )

        for path in self._sse_routes.get(module_name, {}):
            result["sse"].append({"path": path, "streaming": True})

        return result

    def get_module_urls(self, module_name: str) -> dict[str, Any]:
        """
        获取指定命名空间的完整连接 URL

        在 get_module_routes() 的基础上拼接 base_url，生成可直接使用的完整 URL。
        HTTP 路由使用 base_url 前缀，WebSocket 路由自动将 http/https 转换为 ws/wss，
        SSE 路由使用 base_url 前缀（HTTP）。

        :param module_name: str 模块/平台名称
        :return: {
            "base_url": str,
            "http": [{"path": str, "method": str, "url": str}],
            "websocket": [{"path": str, "url": str}],
            "sse": [{"path": str, "url": str}]
        }

        :example:
        >>> # 假设 base_url = "http://localhost:8080"
        >>> router.get_module_urls("onebot11")
        {
            "base_url": "http://localhost:8080",
            "http": [
                {"path": "/onebot11/webhook", "method": "POST",
                 "url": "http://localhost:8080/onebot11/webhook"}
            ],
            "websocket": [
                {"path": "/onebot11/ws",
                 "url": "ws://localhost:8080/onebot11/ws"}
            ],
            "sse": [
                {"path": "/onebot11/events",
                 "url": "http://localhost:8080/onebot11/events"}
            ]
        }
        """
        base = getattr(self, "base_url", "")
        result: dict[str, Any] = {
            "base_url": base,
            "http": [],
            "websocket": [],
            "sse": [],
        }

        for path, method_map in self._http_routes.get(module_name, {}).items():
            url = f"{base}{path}" if base else path
            for method in method_map:
                result["http"].append(
                    {
                        "path": path,
                        "method": method,
                        "url": url,
                    }
                )

        if base:
            ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
        else:
            ws_base = ""

        for path in self._websocket_routes.get(module_name, {}):
            ws_url = f"{ws_base}{path}" if ws_base else path
            result["websocket"].append(
                {
                    "path": path,
                    "url": ws_url,
                }
            )

        for path in self._sse_routes.get(module_name, {}):
            url = f"{base}{path}" if base else path
            result["sse"].append(
                {
                    "path": path,
                    "url": url,
                }
            )

        return result

    def get_module_urls_matching(self, prefix: str) -> dict[str, Any]:
        """
        获取指定前缀的所有命名空间的聚合连接 URL

        适配器多账户场景下，路由可能注册为 ``yunhu_bot1``、``yunhu_bot2`` 等命名空间。
        此方法按前缀匹配聚合所有相关命名空间的路由信息。

        :param prefix: str 命名空间前缀（如 "yunhu"，匹配 prefix 本身及 prefix_* 命名空间）
        :return: {
            "base_url": str,
            "http": [{"path": str, "method": str, "url": str, "namespace": str}],
            "websocket": [{"path": str, "url": str, "namespace": str}],
            "sse": [{"path": str, "url": str, "namespace": str}]
        }

        :example:
        >>> # 命名空间: yunhu_bot1, yunhu_bot2, onebot11
        >>> router.get_module_urls_matching("yunhu")
        {
            "base_url": "http://localhost:8080",
            "http": [
                {"path": "/yunhu_bot1/webhook", "method": "POST",
                 "url": "http://localhost:8080/yunhu_bot1/webhook",
                 "namespace": "yunhu_bot1"},
                {"path": "/yunhu_bot2/webhook", "method": "POST",
                 "url": "http://localhost:8080/yunhu_bot2/webhook",
                 "namespace": "yunhu_bot2"}
            ],
            "websocket": [],
            "sse": []
        }
        """
        base = getattr(self, "base_url", "")
        result: dict[str, Any] = {
            "base_url": base,
            "http": [],
            "websocket": [],
            "sse": [],
        }

        if base:
            ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
        else:
            ws_base = ""

        matched = [
            ns
            for ns in set(
                list(self._http_routes.keys())
                + list(self._websocket_routes.keys())
                + list(self._sse_routes.keys())
            )
            if ns == prefix or ns.startswith(f"{prefix}_")
        ]

        for ns in matched:
            for path, method_map in self._http_routes.get(ns, {}).items():
                url = f"{base}{path}" if base else path
                for method in method_map:
                    result["http"].append(
                        {"path": path, "method": method, "url": url, "namespace": ns}
                    )

            for path in self._websocket_routes.get(ns, {}):
                ws_url = f"{ws_base}{path}" if ws_base else path
                result["websocket"].append(
                    {"path": path, "url": ws_url, "namespace": ns}
                )

            for path in self._sse_routes.get(ns, {}):
                url = f"{base}{path}" if base else path
                result["sse"].append({"path": path, "url": url, "namespace": ns})

        return result

    # 路由分组

    def group(self, module_name: str, prefix: str, **kwargs: Any) -> RouteGroup:
        """
        创建路由分组

        :param module_name: str 模块名称 (必填)
        :param prefix: str 路由前缀
        :param kwargs: 分组可选参数：version (str 版本号)、tags (list[str] API 标签)、
                       middlewares (list 分组中间件)，透传 :class:`RouteGroup`
        :return: RouteGroup 路由分组实例

        :example:
        >>> api = sdk.router.group("MyModule", "/api", version="1")
        >>> @api.get("/users")
        ... async def users(request):
        ...     return {"users": []}
        """
        return RouteGroup(module_name, prefix, router=self, **kwargs)

    # 路由限流

    @_web_stack_required
    def _rate_limit_client_ip(self, request: Request) -> str:
        """
        限流键客户端地址

        默认取直连地址（``request.client.host``）；配置
        ``ErisPulse.router.rate_limit_trust_proxy`` 为 true 后取
        ``X-Forwarded-For`` 首个地址（仅在可信反向代理后启用，避免伪造）。

        :param request: Request 请求对象
        :return: str 用于限流键的客户端地址
        """
        from .config import config as config_mgr

        if config_mgr.getConfig("ErisPulse.router.rate_limit_trust_proxy", False):
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                first = forwarded.split(",")[0].strip()
                if first:
                    return first
        return request.client.host if request.client else "unknown"

    def _apply_rate_limit(self, full_path: str, limit: str | dict) -> None:
        """
        为路由应用限流（以路径级前置中间件实现，超限返回 429）

        :param full_path: str 完整路由路径
        :param limit: str | dict 限流规则（见 :meth:`_parse_rate_limit`）
        :return: None 无返回值

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        max_requests, window = self._parse_rate_limit(limit)

        self._ensure_middleware_installed()

        async def rate_limit_check(request: Request):
            client_ip = self._rate_limit_client_ip(request)
            key = f"route:{full_path}:{client_ip}"
            now = time.monotonic()

            if key not in self._rate_limit_store:
                self._rate_limit_store[key] = []
                self._rate_limit_windows[key] = window

            self._rate_limit_store[key] = [
                t for t in self._rate_limit_store[key] if now - t < window
            ]

            if len(self._rate_limit_store[key]) >= max_requests:
                retry_after = window - (now - self._rate_limit_store[key][0])
                from fastapi.responses import JSONResponse

                logger.trace(
                    i18n.t(
                        "core.router.rate_limited",
                        path=full_path,
                        client_ip=client_ip,
                        retry_after=int(retry_after),
                    )
                )
                return JSONResponse(
                    {"error": "Rate limit exceeded", "retry_after": int(retry_after)},
                    status_code=429,
                    headers={"Retry-After": str(int(retry_after))},
                )

            self._rate_limit_store[key].append(now)
            return request

        mw = FuncMiddleware(before=rate_limit_check)
        self._route_middlewares[full_path].append(mw)

    @staticmethod
    def _parse_rate_limit(limit: str | dict) -> tuple[int, int]:
        """
        解析限流规则

        :param limit: str|dict 限流规则（"10/minute" 形式或 {"requests": int, "window": 秒}）
        :return: tuple[int, int] (max_requests, window_seconds)；未识别的时间单位按 60 秒处理

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if isinstance(limit, dict):
            return int(limit.get("requests", DEFAULT_RATE_LIMIT_MAX_REQUESTS)), int(
                limit.get("window", DEFAULT_RATE_LIMIT_WINDOW_SECS)
            )

        parts = limit.split("/")
        count = int(parts[0])
        unit = parts[1].lower() if len(parts) > 1 else "m"

        multipliers = {
            "s": 1,
            "second": 1,
            "seconds": 1,
            "m": 60,
            "minute": 60,
            "minutes": 60,
            "h": 3600,
            "hour": 3600,
            "hours": 3600,
        }
        return count, multipliers.get(unit, 60)

    # CORS / 安全头

    def setup_cors(
        self,
        allow_origins: list[str] | None = None,
        allow_methods: list[str] | None = None,
        allow_headers: list[str] | None = None,
        allow_credentials: bool = False,
        max_age: int = DEFAULT_CORS_MAX_AGE_SECS,
        expose_headers: list[str] | None = None,
    ) -> None:
        """
        配置 CORS

        :param allow_origins: list[str] | None 允许的来源 (默认: ["*"])
        :param allow_methods: list[str] | None 允许的方法 (默认: ["*"])
        :param allow_headers: list[str] | None 允许的头 (默认: ["*"])
        :param allow_credentials: bool 允许凭据 (默认: False)
        :param max_age: int 预检缓存时间秒数 (默认: 600)
        :param expose_headers: list[str] | None 暴露的响应头 (可选)
        :return: None 无返回值

        :example:
        >>> sdk.router.setup_cors(
        ...     allow_origins=["https://example.com"],
        ...     allow_methods=["GET", "POST"],
        ... )
        """
        from fastapi.middleware.cors import CORSMiddleware

        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=allow_origins or DEFAULT_CORS_ORIGINS,
            allow_methods=allow_methods or DEFAULT_CORS_METHODS,
            allow_headers=allow_headers or DEFAULT_CORS_HEADERS,
            allow_credentials=allow_credentials,
            max_age=max_age,
            expose_headers=expose_headers or [],
        )
        logger.info(i18n.t("core.router.cors_configured"))

    @_web_stack_required
    def setup_security_headers(self, headers: dict[str, str] | None = None) -> None:
        """
        配置安全响应头

        :param headers: dict[str, str] | None 自定义安全头 (可选, 会合并默认值)
        :return: None 无返回值

        :example:
        >>> sdk.router.setup_security_headers({
        ...     "Strict-Transport-Security": "max-age=31536000",
        ... })
        """
        defaults = DEFAULT_SECURITY_HEADERS
        final = {**defaults, **(headers or {})}

        @self.app.middleware("http")
        async def add_security_headers(request: Request, call_next):
            response = await call_next(request)
            for k, v in final.items():
                response.headers[k] = v
            return response

        logger.info(i18n.t("core.router.security_headers_configured"))

    def disable_docs(self) -> None:
        """
        关闭 API 文档端点（生产环境推荐）

        :return: None 无返回值

        :example:
        >>> sdk.router.disable_docs()
        """
        self.app.docs_url = None
        self.app.redoc_url = None
        self.app.openapi_url = None

    def set_docs_info(self, title: str | None = None, description: str | None = None) -> None:
        """
        更新 API 文档信息

        :param title: str | None 文档标题 (可选)
        :param description: str | None 文档描述 (可选)
        :return: None 无返回值
        """
        if title:
            self.app.title = title
        if description:
            self.app.description = description

    def _apply_config(self) -> None:
        """
        从配置文件自动应用 CORS 和安全头（失败记 warning，不中断启动）

        :return: None 无返回值

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        try:
            from .config import config

            cors = config.getConfig(CONFIG_KEY_ROUTER_CORS)
            if cors and cors.get("enabled"):
                self.setup_cors(
                    allow_origins=cors.get("allow_origins", ["*"]),
                    allow_methods=cors.get("allow_methods", ["*"]),
                    allow_headers=cors.get("allow_headers", ["*"]),
                    allow_credentials=cors.get("allow_credentials", False),
                    max_age=cors.get("max_age", DEFAULT_CORS_MAX_AGE_SECS),
                )

            security = config.getConfig(CONFIG_KEY_ROUTER_SECURITY)
            if security and security.get("enabled"):
                self.setup_security_headers(security.get("headers"))
        except Exception as e:
            logger.warning(i18n.t("core.router.apply_config_failed", error=e))

    def _on_router_config_changed(self, _data: dict) -> None:
        """
        router 中间件配置变更回调：CORS/安全头需重启进程才能生效，变化时告警

        :param _data: dict 配置事件数据（未使用）
        :return: None 无返回值
        """
        try:
            from .config import config

            cors = config.getConfig(CONFIG_KEY_ROUTER_CORS) or {}
            security = config.getConfig(CONFIG_KEY_ROUTER_SECURITY) or {}
        except Exception as e:
            logger.warning(i18n.t("core.router.apply_config_failed", error=e))
            return
        new_snapshot = {"cors": cors, "security": security}
        if (
            self._last_router_middleware_config is not None
            and new_snapshot != self._last_router_middleware_config
        ):
            try:
                logger.warning(
                    i18n.t(
                        "core.config.restart_required",
                        key="router.cors / router.security",
                    )
                )
            except Exception:
                pass
        self._last_router_middleware_config = new_snapshot

    # ==================== 服务器管理 ====================

    def get_app(self) -> FastAPI:
        """
        获取FastAPI应用实例

        :return: FastAPI 应用实例
        """
        return self.app

    def _get_local_ips(self) -> None:
        """
        获取本机局域网IP地址（写入 _local_ips；失败仅记日志）

        :return: None 无返回值

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        self._local_ips = []

        try:
            seen = set()
            for family, _, _, _, sockaddr in socket.getaddrinfo(
                socket.gethostname(), None
            ):
                ip = sockaddr[0]
                if not isinstance(ip, str):
                    continue
                if "%" in ip:
                    ip = ip.split("%")[0]
                if ip in seen:
                    continue
                seen.add(ip)

                try:
                    ip_obj = ipaddress.ip_address(ip)
                    if not ip_obj.is_loopback and ip_obj.is_private:
                        self._local_ips.append(
                            {
                                "type": f"lan_v{6 if family == socket.AF_INET6 else 4}",
                                "ip": ip,
                            }
                        )
                except ValueError:
                    continue
        except Exception as e:
            logger.trace(i18n.t("core.router.get_local_ip_failed", error=e))

    @staticmethod
    def _build_ssl_context_from_pem(cert_pem: str, key_pem: str) -> ssl.SSLContext:
        """
        {!--< internal-use >!--}
        从 PEM 文本内容构建 SSLContext

        证书/密钥写入临时文件（load_cert_chain 需要文件路径），加载完成后
        立即删除临时文件——PEM 内容不落盘残留。

        :param cert_pem: str 证书 PEM 文本
        :param key_pem: str 密钥 PEM 文本
        :return: ssl.SSLContext 已加载证书链的 TLS 服务端上下文
        """
        import ssl
        import tempfile
        from pathlib import Path

        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cert_path = key_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".pem", delete=False, encoding="utf-8"
            ) as f:
                f.write(cert_pem)
                cert_path = f.name
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".pem", delete=False, encoding="utf-8"
            ) as f:
                f.write(key_pem)
                key_path = f.name
            ctx.load_cert_chain(cert_path, key_path)
            return ctx
        finally:
            for p in (cert_path, key_path):
                if p:
                    try:
                        Path(p).unlink(missing_ok=True)
                    except Exception as e:
                        logger.debug(f"temp cert file cleanup failed ({p}): {e!r}")

    def _create_uvicorn_server(
        self, config: uvicorn.Config
    ) -> tuple[uvicorn.Server, Callable[[], Any]]:
        """
        构建 uvicorn.Server 并解析内嵌启动入口（私有接口缺失时告警回退）

        {!--< internal-use >!--}
        内嵌启动优先调用私有方法 ``Server._serve()``（不执行 ``serve()`` 的
        ``capture_signals``，进程信号仍由 SDK 管理），该接口自 uvicorn
        0.34.0 引入且属私有 API。兼容性按能力探测判定（仅检查接口是否存在、
        不比较版本）；缺失时告警并回退公开 ``serve()``（服务期间进程信号由
        uvicorn 暂时接管）。已验证范围见 :data:`UVICORN_COMPAT_RANGE`（与
        pyproject.toml 锁定一致）。
        {!--< /internal-use >!--}

        :param config: uvicorn.Config 已构建的服务器配置
        :return: tuple[uvicorn.Server, Callable[[], Any]] ``(server, serve_entry)``
                 二元组——Server 实例与启动协程工厂（调用即返回待调度协程，
                 供 ``asyncio.create_task`` 使用）
        """
        server = uvicorn.Server(config)
        serve_entry = getattr(server, "_serve", None)
        if not callable(serve_entry):
            logger.warning(
                i18n.t(
                    "core.router.uvicorn_serve_missing",
                    version=getattr(uvicorn, "__version__", "unknown"),
                    constraint=UVICORN_COMPAT_RANGE,
                )
            )
            serve_entry = server.serve
        return server, serve_entry

    @_web_stack_required
    async def start(
        self,
        host: str = DEFAULT_SERVER_HOST,
        port: int = DEFAULT_SERVER_PORT,
        ssl_certfile: str | None = None,
        ssl_keyfile: str | None = None,
        *,
        ssl_cert: str | None = None,
        ssl_key: str | None = None,
    ) -> None:
        """
        启动路由服务器

        SSL 支持两种配置方式（内容优先于路径）：

        - 路径方式：``ssl_certfile`` / ``ssl_keyfile`` 传入证书/密钥文件路径
        - 内容方式：``ssl_cert`` / ``ssl_key`` 直接传入 PEM 文本内容
          （适合容器/无文件系统场景，框架落盘临时文件构建 SSLContext 后即删除）

        :param host: str 监听地址(默认"0.0.0.0")
        :param port: int 监听端口(默认8000)
        :param ssl_certfile: str | None SSL证书路径
        :param ssl_keyfile: str | None SSL密钥路径
        :param ssl_cert: str | None SSL证书 PEM 文本内容（优先于 ssl_certfile）
        :param ssl_key: str | None SSL密钥 PEM 文本内容（优先于 ssl_keyfile）
        :return: None 无返回值

        :raises RuntimeError: 当服务器已在运行时抛出

        .. note::
            端口被占用时不视为致命错误：服务器不启动，但机器人继续运行。
        """
        try:
            if self._server_task and not self._server_task.done():
                raise RuntimeError(i18n.t("core.router.already_running"))

            self._ensure_middleware_installed()
            self._get_local_ips()
            self._apply_config()

            # 记录本次启动参数（reload() 缺省参数的沿用来源）
            self._server_params = {
                "host": host,
                "port": port,
                "ssl_certfile": ssl_certfile,
                "ssl_keyfile": ssl_keyfile,
                "ssl_cert": ssl_cert,
                "ssl_key": ssl_key,
            }

            # 先同步探测端口是否可用；被占用时跳过服务器启动
            # （uvicorn 绑定失败会执行 sys.exit(3)，SystemExit 会经事件循环取消所有任务）
            try:
                self._check_port_available(host, port)
            except RuntimeError:
                # 端口被占用：记录后跳过服务器启动，不中断初始化
                logger.error(i18n.t("core.router.port_in_use", host=host, port=port))
                logger.warning(i18n.t("core.router.start_skipped_port_in_use"))
                return

            # 内联 PEM 内容优先于路径：临时落盘构建 SSLContext 后立即删除
            ssl_context = None
            if ssl_cert and ssl_key:
                try:
                    ssl_context = self._build_ssl_context_from_pem(ssl_cert, ssl_key)
                    logger.debug(i18n.t("core.router.ssl_inline_applied"))
                except Exception as e:
                    logger.error(i18n.t("core.router.ssl_inline_invalid", error=e))
            use_https = bool(ssl_context or ssl_certfile)

            config = uvicorn.Config(
                self.app,
                host=host,
                port=port,
                log_level="warning",
                ssl_certfile=None if ssl_context else ssl_certfile,
                ssl_keyfile=None if ssl_context else ssl_keyfile,
                ssl_context_factory=(
                    lambda _config, _default_factory, _ctx=ssl_context: _ctx
                )
                if ssl_context
                else None,
            )
            self._uvicorn_server, serve_entry = self._create_uvicorn_server(config)

            self.base_url = f"http{'s' if use_https else ''}://{host}:{port}"
            display_url = self._format_display_url(self.base_url)
            http_count = sum(len(paths) for paths in self._http_routes.values())
            ws_count = sum(len(paths) for paths in self._websocket_routes.values())
            sse_count = sum(len(paths) for paths in self._sse_routes.values())
            logger.info(i18n.t("core.router.starting", url=display_url))
            logger.info(
                i18n.t(
                    "core.router.routes_summary",
                    http=http_count,
                    ws=ws_count,
                    sse=sse_count,
                )
            )
            logger.debug(
                i18n.t(
                    "core.router.routes_registered",
                    count=http_count + ws_count + sse_count,
                    routes=[
                        cast("Any", r).path
                        for r in self.app.router.routes
                        if hasattr(r, "path")
                    ],
                )
            )

            self._server_task = asyncio.create_task(serve_entry())

            # 启动限流存储定期清理任务
            self._start_rate_limit_cleanup()

            # 确保异步异常处理器已注册到当前事件循环
            from ..runtime.exceptions import setup_exception_handling

            setup_exception_handling()

            await lifecycle.submit_event(
                "server.start",
                msg=i18n.t("core.router.started"),
                data={
                    "base_url": self.base_url,
                    "host": host,
                    "port": port,
                    "success": True,
                },
            )
        except Exception as e:
            await lifecycle.submit_event(
                "server.start",
                msg=i18n.t("core.router.start_failed_msg"),
                data={
                    "base_url": self.base_url,
                    "host": host,
                    "port": port,
                    "success": False,
                    "error": str(e),
                },
            )
            # 端口被占用：非致命
            if isinstance(e, OSError) and e.errno == errno.EADDRINUSE:
                logger.error(i18n.t("core.router.port_in_use", host=host, port=port))
                logger.warning(i18n.t("core.router.start_skipped_port_in_use"))
                return
            logger.error(i18n.t("core.router.start_failed", error=e))
            raise

    async def _stop_uvicorn_listener(self) -> None:
        """
        仅停止 uvicorn 监听（不清理路由等应用状态，供 reload 复用）

        与 :meth:`stop` 的区别：stop 面向完整关停（路由 / 限流任务 / 命名
        空间一并清理），本方法只停服务器进程本体，模块注册的路由全部保留。

        :return: None 无返回值

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if self._uvicorn_server:
            self._uvicorn_server.should_exit = True
        if self._server_task:
            try:
                await await_with_timeout(
                    self._server_task, timeout=SERVER_SHUTDOWN_TIMEOUT_SECS
                )
            except TimeoutError:
                # 到点即返回：helper 已发起取消并消费迟到结果，不再无界等待退出
                pass
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
        self._server_task = None
        self._uvicorn_server = None

    async def _launch_uvicorn(self, params: dict[str, Any]) -> bool:
        """
        以给定参数构建并启动 uvicorn 服务器（reload 复用）

        内联 PEM 优先于证书路径（与 :meth:`start` 同口径）；启动后等待
        uvicorn 完成监听绑定，启动失败（端口被抢占、绑定异常）返回 False。

        :param params: dict[str, Any] 服务器参数（host / port / ssl_certfile / ssl_keyfile
                       / ssl_cert / ssl_key）
        :return: bool 服务器是否成功进入监听状态

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        ssl_context = None
        if params.get("ssl_cert") and params.get("ssl_key"):
            try:
                ssl_context = self._build_ssl_context_from_pem(
                    params["ssl_cert"], params["ssl_key"]
                )
                logger.debug(i18n.t("core.router.ssl_inline_applied"))
            except Exception as e:
                logger.error(i18n.t("core.router.ssl_inline_invalid", error=e))
                return False
        use_https = bool(ssl_context or params.get("ssl_certfile"))

        config = uvicorn.Config(
            self.app,
            host=params["host"],
            port=params["port"],
            log_level="warning",
            ssl_certfile=None if ssl_context else params.get("ssl_certfile"),
            ssl_keyfile=None if ssl_context else params.get("ssl_keyfile"),
            ssl_context_factory=(
                lambda _config, _default_factory, _ctx=ssl_context: _ctx
            )
            if ssl_context
            else None,
        )
        self._uvicorn_server, serve_entry = self._create_uvicorn_server(config)
        self.base_url = f"http{'s' if use_https else ''}://{params['host']}:{params['port']}"
        self._server_task = asyncio.create_task(serve_entry())

        # 等待监听就绪（绑定失败会令 serve 任务以异常结束）
        loop = asyncio.get_running_loop()
        deadline = loop.time() + ROUTER_RELOAD_STARTUP_TIMEOUT_SECS
        while loop.time() < deadline:
            if self._uvicorn_server.started:
                return True
            if self._server_task.done():
                return False
            await asyncio.sleep(ROUTER_STARTUP_POLL_INTERVAL_SECS)
        return bool(self._uvicorn_server.started)

    @_web_stack_required
    async def reload(
        self,
        host: str | None = None,
        port: int | None = None,
        ssl_certfile: str | None = None,
        ssl_keyfile: str | None = None,
        *,
        ssl_cert: str | None = None,
        ssl_key: str | None = None,
    ) -> bool:
        """
        运行时热重载路由服务器（host / port / SSL），无需进程重启

        复用同一 FastAPI 应用实例，模块已注册的 http / ws / sse 路由全部
        保留。参数缺省时沿用当前生效配置（``start()`` 记录的参数）。

        切换顺序保证 **返回 False = 旧服务保持可用**：先验证新 SSL 配置
        可构建，再停止旧监听并以新参数重建；新监听启动失败（端口被抢占、
        绑定异常）时以旧配置重新拉起服务。

        :param host: str | None 监听地址（缺省沿用当前值）
        :param port: int | None 监听端口（缺省沿用当前值）
        :param ssl_certfile: str | None SSL证书路径（缺省沿用当前值）
        :param ssl_keyfile: str | None SSL密钥路径（缺省沿用当前值）
        :param ssl_cert: str | None SSL证书 PEM 文本内容（优先于 ssl_certfile）
        :param ssl_key: str | None SSL密钥 PEM 文本内容（优先于 ssl_keyfile）
        :return: bool 重载是否成功；False 时旧配置服务保持可用

        :example:
        >>> await router.reload(port=9000)  # 修改监听端口
        >>> await router.reload(ssl_cert=new_pem, ssl_key=new_key)  # 热更换证书
        """
        if not _WEB_STACK_LOADED:
            logger.warning(i18n.t("core.router.reload_keep_old", error="web stack not loaded"))
            return False
        if not self._server_task or self._server_task.done() or not self._uvicorn_server:
            logger.warning(i18n.t("core.router.reload_not_running"))
            return False

        current = self._server_params
        new_params = {
            "host": host if host is not None else current.get("host", DEFAULT_SERVER_HOST),
            "port": port if port is not None else current.get("port", DEFAULT_SERVER_PORT),
            "ssl_certfile": (
                ssl_certfile if ssl_certfile is not None else current.get("ssl_certfile")
            ),
            "ssl_keyfile": (
                ssl_keyfile if ssl_keyfile is not None else current.get("ssl_keyfile")
            ),
            "ssl_cert": ssl_cert if ssl_cert is not None else current.get("ssl_cert"),
            "ssl_key": ssl_key if ssl_key is not None else current.get("ssl_key"),
        }

        # 先验证：内联 PEM 能否构建 SSLContext（无副作用，失败即回绝）
        if new_params["ssl_cert"] and new_params["ssl_key"]:
            try:
                self._build_ssl_context_from_pem(new_params["ssl_cert"], new_params["ssl_key"])
            except Exception as e:
                logger.error(i18n.t("core.router.ssl_inline_invalid", error=e))
                logger.warning(i18n.t("core.router.reload_keep_old", error="invalid ssl cert"))
                return False

        # 停止旧监听（路由全部保留）
        await self._stop_uvicorn_listener()

        # 新端点探测：被占用则回退旧配置（旧监听已释放，探测结果可信）
        try:
            self._check_port_available(new_params["host"], new_params["port"])
        except RuntimeError as e:
            logger.error(str(e))
            logger.warning(i18n.t("core.router.reload_keep_old", error="port in use"))
            await self._launch_uvicorn(current)
            return False

        if not await self._launch_uvicorn(new_params):
            # 新配置启动失败（启动窗口期端口被抢占等）→ 以旧配置恢复服务
            logger.warning(i18n.t("core.router.reload_keep_old", error="startup failed"))
            await self._launch_uvicorn(current)
            return False

        self._server_params = new_params
        logger.info(i18n.t("core.router.reloaded", url=self._format_display_url(self.base_url)))
        return True

    def _check_port_available(self, host: str, port: int) -> None:
        """
        检测端口是否被占用（有进程正在监听）

        以 ``connect`` 探测端口是否有活跃监听者；``TIME_WAIT`` 残留不视为占用。

        :param host: str 监听地址
        :param port: int 监听端口
        :return: None 无返回值

        :raises RuntimeError: 当端口被占用时抛出，携带友好的错误提示
        """
        # 0.0.0.0 / :: 表示监听所有接口，用回环地址探测
        probe_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
        if ":" in probe_host and probe_host != "127.0.0.1":
            family = socket.AF_INET6
        else:
            family = socket.AF_INET
        probe = socket.socket(family, socket.SOCK_STREAM)
        probe.settimeout(ROUTER_PORT_PROBE_TIMEOUT_SECS)
        try:
            result = probe.connect_ex((probe_host, port))
        finally:
            probe.close()
        if result == 0:
            raise RuntimeError(
                i18n.t("core.router.port_in_use", host=host, port=port)
            )

    def _start_rate_limit_cleanup(self) -> None:
        """
        {!--< internal-use >!--}
        启动限流存储的定期清理后台任务

        定期扫描 _rate_limit_store，移除窗口已过期的 IP 记录。

        :return: None 无返回值
        """
        self._stop_rate_limit_cleanup()

        # 无运行中事件循环（同步上下文/测试）时跳过，不创建协程
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return

        cleanup_interval = DEFAULT_RATE_LIMIT_CLEANUP_INTERVAL_SECS

        async def _cleanup_loop():
            while True:
                try:
                    await asyncio.sleep(cleanup_interval)
                    self._cleanup_expired_rate_limits()
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.trace(
                        i18n.t("core.router.rate_limit_cleanup_failed", error=e)
                    )
                    continue

        self._rate_limit_cleanup_task = asyncio.create_task(_cleanup_loop())

    def _stop_rate_limit_cleanup(self) -> None:
        """
        {!--< internal-use >!--}
        停止限流存储定期清理任务（幂等）

        :return: None 无返回值
        """
        if (
            self._rate_limit_cleanup_task is not None
            and not self._rate_limit_cleanup_task.done()
        ):
            self._rate_limit_cleanup_task.cancel()
        self._rate_limit_cleanup_task = None

    def _cleanup_expired_rate_limits(self) -> int:
        """
        {!--< internal-use >!--}
        清除过期的限流记录

        扫描 _rate_limit_store，移除所有时间戳均已超出限流窗口的条目。

        :return: int 被清除的条目数
        """
        if not self._rate_limit_store:
            return 0
        now = time.monotonic()
        removed = 0
        for key in list(self._rate_limit_store.keys()):
            timestamps = self._rate_limit_store[key]
            # 按 key 所属路由的限流窗口清理
            window = self._rate_limit_windows.get(key, DEFAULT_RATE_LIMIT_WINDOW_SECS)
            # 仅保留窗口内的时间戳
            fresh = [t for t in timestamps if now - t < window]
            if fresh:
                self._rate_limit_store[key] = fresh
            else:
                del self._rate_limit_store[key]
                self._rate_limit_windows.pop(key, None)
                removed += 1
        return removed

    def _clear_registration_state(self) -> None:
        """
        {!--< internal-use >!--}
        清空服务端连接登记与路由 / 中间件 / 归属注册表

        各步独立容错：单步失败记 warning 并继续后续步骤。
        客户端出站连接不受影响（仅清 kind="server" / "sse"）。

        :return: None 无返回值
        {!--< /internal-use >!--}
        """
        steps: tuple[tuple[str, Callable[[], Any]], ...] = (
            ("connections.server", lambda: connections.clear(kind="server")),
            ("connections.sse", lambda: connections.clear(kind="sse")),
            ("http_routes", self._http_routes.clear),
            ("websocket_routes", self._websocket_routes.clear),
            ("sse_routes", self._sse_routes.clear),
            ("route_objects", self._route_objects.clear),
            ("owner_namespaces", self._owner_namespaces.clear),
            ("rate_limit_store", self._rate_limit_store.clear),
            ("rate_limit_windows", self._rate_limit_windows.clear),
            ("route_middlewares", self._route_middlewares.clear),
            ("global_middlewares", self._global_middlewares.clear),
            ("middleware_records", self._middleware_records.clear),
            ("home_entries", self._home_entries.clear),
        )
        for name, step in steps:
            try:
                step()
            except Exception as e:
                logger.warning(f"router stop cleanup step failed ({name}): {e}")

    async def stop(self) -> None:
        """
        停止服务器并清理所有路由

        :return: None 无返回值
        """
        if hasattr(self, "_uvicorn_server") and self._uvicorn_server:
            self._uvicorn_server.should_exit = True

        if self._server_task:
            logger.debug(i18n.t("core.router.stopping"))
            try:
                await await_with_timeout(
                    self._server_task, timeout=SERVER_SHUTDOWN_TIMEOUT_SECS
                )
                logger.debug(i18n.t("core.router.stopped_normal"))
            except asyncio.CancelledError:
                logger.info(i18n.t("core.router.stopped_cancelled"))
            except TimeoutError:
                # 到点即返回：helper 已发起取消并消费迟到结果，不再无界等待退出
                logger.warning(i18n.t("core.router.stop_timeout"))
            except Exception as e:
                # websockets InvalidState：uvicorn 关停时对已关闭连接发送 close 帧的已知竞态，记 debug
                if type(e).__module__ == "websockets.exceptions" and type(e).__qualname__ == "InvalidState":
                    logger.debug(i18n.t("core.router.stop_ws_close_race", error=str(e)))
                else:
                    logger.error(i18n.t("core.router.stop_error", error=e), exc_info=True)
            finally:
                self._server_task = None
                self._uvicorn_server = None

        self._reset_route_state()

        await lifecycle.submit_event(
            "server.stop", msg=i18n.t("core.router.server_stopped")
        )

    def _reset_route_state(self) -> None:
        """
        {!--< internal-use >!--}
        回收路由注册表：限流清理任务、连接登记、路由 / 中间件 / 归属索引，并重建核心路由

        未启动监听（仅注册路由 / 嵌入式宿主自行挂载 app）时由 ``sdk.uninit()``
        直接调用；app 从未创建时无已挂载路由，跳过重建。
        """
        logger.debug(i18n.t("core.router.clearing_routes"))
        # 停止限流清理任务
        self._stop_rate_limit_cleanup()
        # 服务端连接登记与注册表回收（含 SSE 记录与路由对象索引），各步独立容错
        self._clear_registration_state()
        self._middleware_installed = False

        if self._app is not None:
            self._app.router.routes.clear()
            self._setup_core_routes()

    def _format_display_url(self, url: str) -> str:
        """
        格式化URL显示

        :param url: str 原始URL
        :return: str 格式化后的URL
        """
        # 提取URL组件
        protocol = url.split("://", maxsplit=1)[0] if "://" in url else "http"
        host_with_path = url.split("://")[1] if "://" in url else url
        host = host_with_path.split("/")[0]
        path = "/" + host_with_path.split("/", 1)[1] if "/" in host_with_path else ""
        port = (
            host.rsplit(":", 1)[-1]
            if ":" in host and not host.startswith("[")
            else str(DEFAULT_SERVER_PORT)
        )

        # 特定地址直接返回
        if not any(x in host for x in [WILDCARD_IPV4, WILDCARD_IPV6]):
            return url

        # 无本地IP或通配符地址
        if not self._local_ips:
            fallback = FALLBACK_IPV4 if WILDCARD_IPV4 in host else FALLBACK_IPV6_HOST
            return f"{url}\n  └─ {i18n.t('core.router.accessible')}: http://{fallback}:{port}{path}"

        # 树状显示
        lines = [url]
        lan_v4 = [ip["ip"] for ip in self._local_ips if ip["type"] == "lan_v4"]
        lan_v6 = [ip["ip"] for ip in self._local_ips if ip["type"] == "lan_v6"]

        if lan_v4:
            lines.append(
                f"  {'└─' if not lan_v6 else '├─'} {i18n.t('core.router.lan_ipv4')}: {protocol}://{lan_v4[0]}:{port}{path}"
            )
        if lan_v6:
            lines.append(
                f"  └─ {i18n.t('core.router.lan_ipv6')}: {protocol}://[{lan_v6[0]}]:{port}{path}"
            )

        return "\n".join(lines)


router: RouterManager = RouterManager()

__all__ = [
    "HTTPHandler",
    "HttpRequest",
    "RouteGroup",
    "RoutePath",
    "RouterManager",
    "WebSocketConnection",
    "WebSocketDisconnect",
    "WebSocketHandler",
    "router",
]
