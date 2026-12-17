"""
ErisPulse 路由抽象基类

提供 HTTP 请求、WebSocket 连接与 SSE 事件发送的服务端抽象接口，
使模块和适配器无需直接依赖底层 web 框架即可处理网络请求。

{!--< tips >!--}
1. HttpRequest / WebSocketConnection / SseEmitter 为 ErisPulse 自有抽象类型，后端无关
2. 路由边界层负责把自有抽象翻译到当前 web 栈；底层原生对象仅通过 .raw 访问（逃生舱，非稳定契约）
3. 服务端 WebSocket 收发使用 str/bytes/dict 语义方法与 WSMessage 载荷模型，断开抛出 ErisPulse.WebSocketDisconnect
4. SSE 事件经 SseEmitter 发送，request 属性为 HttpRequest
5. 路由注册 API (sdk.router.get/post/ws/sse 等) 无需任何类型注解即可自动注入抽象类型
{!--< /tips >!--}
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Iterator
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from starlette.applications import Starlette
    from starlette.datastructures import URL, Address, FormData, Headers, QueryParams, State
    from starlette.requests import Request

from ..constants import WS_CLOSE_NORMAL
from ..i18n import i18n
from .errors import WebSocketDisconnect, WebSocketError
from .http import HttpHeaders, JsonResponse
from .websocket import (
    ClientAddress,
    ConnectionState,
    WebSocketCloseCode,
    WebSocketConnectionBase,
    WSMessage,
    _ConnectionIdentity,
)


class HttpRequest:
    """
    HTTP 请求抽象封装

    模块可使用此类处理 HTTP 请求，无需直接依赖 FastAPI。

    {!--< tips >!--}
    通过 .raw 属性可访问底层框架原生 Request 对象（逃生舱，非稳定契约）
    {!--< /tips >!--}

    :example:
    >>> @sdk.router.get("MyModule", "/api/data")
    ... async def get_data(request: HttpRequest):
    ...     body = await request.json()
    ...     return {"method": request.method, "body": body}
    """

    __slots__ = ("_request",)

    def __init__(self, request):
        """
        :param request: object 底层框架 Request 对象
        """
        self._request = request

    # ---- Properties ----

    @property
    def method(self) -> str:
        """
        HTTP 方法

        :return: str HTTP 方法名 (GET, POST, PUT, DELETE 等)
        """
        return self._request.method

    @property
    def url(self) -> URL:
        """
        完整请求 URL

        :return: object URL 对象 (支持 str() 转换)
        """
        return self._request.url

    @property
    def base_url(self) -> URL:
        """
        基础 URL

        :return: object URL 对象
        """
        return self._request.base_url

    @property
    def headers(self) -> Headers:
        """
        请求头 (大小写不敏感)

        :return: object Headers 对象 (支持 .get(key) 和 in 操作符)
        """
        return self._request.headers

    @property
    def query_params(self) -> QueryParams:
        """
        查询参数

        :return: object QueryParams 对象 (支持 .get(key) 和 .items())
        """
        return self._request.query_params

    @property
    def path_params(self) -> dict[str, Any]:
        """
        路径参数

        :return: dict[str, Any] 路径参数字典
        """
        return self._request.path_params

    @property
    def cookies(self) -> dict[str, str]:
        """
        Cookie 字典

        :return: dict[str, str] Cookie 键值对
        """
        return self._request.cookies

    @property
    def client(self) -> Address:
        """
        客户端地址

        :return: object | None 包含 .host 和 .port 属性的地址对象
        """
        return self._request.client

    @property
    def state(self) -> State:
        """
        请求级状态存储

        :return: object 状态对象 (支持属性读写)
        """
        return self._request.state

    @property
    def app(self) -> Starlette:
        """
        ASGI 应用实例

        :return: object 应用实例
        """
        return self._request.app

    @property
    def session(self) -> dict[str, Any]:
        """
        会话数据

        :return: dict[str, Any] 会话数据 (需要 SessionMiddleware)

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        return self._request.session

    @property
    def auth(self) -> Any:
        """
        认证信息

        :return: Any 认证数据 (需要 AuthenticationMiddleware)

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        return self._request.auth

    @property
    def user(self) -> Any:
        """
        用户信息

        :return: Any 用户数据 (需要 AuthenticationMiddleware)

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        return self._request.user

    @property
    def raw(self) -> Request:
        """
        底层框架原生 Request 对象（逃生舱，非稳定契约）

        :return: object 原生请求实例
        """
        return self._request

    # ---- Methods ----

    async def body(self) -> bytes:
        """
        读取请求体原始字节

        :return: bytes 请求体内容
        """
        return await self._request.body()

    async def json(self) -> Any:
        """
        解析请求体为 JSON

        :return: Any 解析后的 JSON 数据
        """
        return await self._request.json()

    async def form(self, **kwargs) -> FormData:
        """
        解析表单数据

        :param max_files: int 最大文件数 (默认: 1000)
        :param max_fields: int 最大字段数 (默认: 1000)
        :return: object FormData 对象
        """
        return await self._request.form(**kwargs)

    async def stream(self) -> AsyncIterator[bytes]:
        """
        流式读取请求体

        :return: async generator 逐块返回请求体字节
        """
        return self._request.stream()

    async def close(self) -> None:
        """
        关闭请求资源
        """
        await self._request.close()

    async def is_disconnected(self) -> bool:
        """
        检查客户端是否已断开连接

        :return: bool 是否已断开
        """
        return await self._request.is_disconnected()

    def url_for(self, name: str, /, **path_params: Any) -> str:
        """
        根据路由名反向生成 URL

        :param name: str 路由名称
        :param path_params: Any 路径参数
        :return: object URL 对象
        """
        return self._request.url_for(name, **path_params)

    # ---- Mapping protocol ----

    def __getitem__(self, key: str) -> Any:
        return self._request[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._request)

    def __len__(self) -> int:
        return len(self._request)


class WebSocketConnection(WebSocketConnectionBase):
    """
    服务端 WebSocket 连接抽象

    ErisPulse 自有连接类型：内部持有当前 web 栈连接并做边界翻译，
    公共方法、属性与异常均为自有类型。断开连接统一抛出
    :class:`~ErisPulse.Core.Bases.errors.WebSocketDisconnect`。

    {!--< tips >!--}
    1. 通过 .raw 属性可访问底层框架原生 WebSocket 对象（逃生舱，非稳定契约）
    2. 处理器标注原生 WebSocket 类型时由边界层透传原生对象（逃生舱）
    3. 使用 @ws.on_disconnect 和 @ws.on_error 注册生命周期回调
    4. 语义收发：send_text/bytes/json、receive_text/bytes/json、iter_*；
       载荷模型 WSMessage 与 receive_message/iter_messages
    5. close 默认校验归属权限，框架内部路径用 close(force=True) 绕过
    {!--< /tips >!--}

    :example:
    >>> @sdk.router.ws("MyModule", "/ws/chat")
    ... async def chat(ws: WebSocketConnection):
    ...     @ws.on_disconnect
    ...     async def on_close(ws, reason="unknown"):
    ...         print(f"Disconnected: {reason}")
    ...     async for msg in ws.iter_text():
    ...         await ws.send_text(f"Echo: {msg}")
    """

    __slots__ = ("_close_code", "_close_reason", "_closed", "_fallback_state")

    def __init__(
        self,
        websocket,
        *,
        connection_id: str = "",
        namespace: str = "",
        owner: str = "",
        kind: str = "server",
    ):
        """
        :param websocket: object 底层框架 WebSocket 对象（边界翻译源）
        :param connection_id: str 连接池分配的连接 id（未登记时为空串）
        :param namespace: str 服务端路由命名空间
        :param owner: str 归属 owner（模块名 / 平台名）
        :param kind: str 连接种类（默认 "server"）
        """
        super().__init__(
            websocket,
            connection_id=connection_id,
            namespace=namespace,
            owner=owner,
            kind=kind,
        )
        self._closed = False
        self._close_code: int | None = None
        self._close_reason: str | None = None
        self._fallback_state: dict[str, Any] = {}

    # ---- Server-specific properties ----

    @property
    def url(self) -> str:
        """
        连接 URL 字符串

        :return: str 完整连接 URL
        """
        return str(self._ws.url)

    @property
    def base_url(self) -> str:
        """
        基础 URL 字符串

        :return: str 基础 URL
        """
        return str(self._ws.base_url)

    @property
    def headers(self) -> HttpHeaders:
        """
        请求头（只读、大小写不敏感）

        :return: HttpHeaders 请求头映射
        """
        return HttpHeaders(self._ws.headers)

    @property
    def query_params(self) -> dict[str, str]:
        """
        查询参数

        :return: dict[str, str] 查询参数键值对
        """
        return dict(self._ws.query_params)

    @property
    def path_params(self) -> dict[str, Any]:
        """
        路径参数

        :return: dict[str, Any] 路径参数字典
        """
        return dict(self._ws.path_params)

    @property
    def cookies(self) -> dict[str, str]:
        """
        Cookie 字典

        :return: dict[str, str] Cookie 键值对
        """
        return dict(self._ws.cookies)

    @property
    def client(self) -> ClientAddress | None:
        """
        客户端地址

        :return: ClientAddress | None 客户端主机与端口
        """
        raw_client = getattr(self._ws, "client", None)
        if raw_client is None:
            return None
        return ClientAddress(
            host=str(getattr(raw_client, "host", "")),
            port=getattr(raw_client, "port", None),
        )

    @property
    def state(self) -> ConnectionState:
        """
        连接级状态存储（属性与字典访问透传到底层状态字典）

        :return: ConnectionState 状态对象
        """
        raw_state = getattr(self._ws, "state", None)
        if isinstance(raw_state, dict):
            return ConnectionState(raw_state)
        backing = getattr(raw_state, "_state", None)
        if isinstance(backing, dict):
            return ConnectionState(backing)
        scope = getattr(self._ws, "scope", None)
        if isinstance(scope, dict):
            state_dict = scope.setdefault("state", {})
            if isinstance(state_dict, dict):
                return ConnectionState(state_dict)
        return ConnectionState(self._fallback_state)

    @property
    def app(self) -> Any:
        """
        底层 ASGI 应用实例（逃生舱，非稳定契约）

        :return: Any 应用实例
        """
        return self._ws.app

    @property
    def session(self) -> dict[str, Any]:
        """
        会话数据（需会话中间件支持）

        :return: dict[str, Any] 会话数据
        """
        return self._ws.session

    @property
    def auth(self) -> Any:
        """
        认证信息（需认证中间件支持）

        :return: Any 认证数据
        """
        return self._ws.auth

    @property
    def user(self) -> Any:
        """
        用户信息（需认证中间件支持）

        :return: Any 用户数据
        """
        return self._ws.user

    # ---- Connection state ----

    @property
    def closed(self) -> bool:
        """
        连接是否已关闭

        :return: bool 是否已关闭（本地关闭、收到断开事件或后端状态为断开）
        """
        if self._closed:
            return True
        return self._backend_disconnected()

    @property
    def close_code(self) -> int | None:
        """
        最近一次关闭码

        :return: int | None 关闭码；尚未关闭时为 None
        """
        return self._close_code

    @property
    def close_reason(self) -> str | None:
        """
        最近一次关闭原因

        :return: str | None 关闭原因；尚未关闭或未提供时为 None/空串
        """
        return self._close_reason

    def _backend_disconnected(self) -> bool:
        """
        后端连接状态是否处于断开

        {!--< internal-use >!--}
        :return: bool 是否断开
        """
        for attr in ("client_state", "application_state"):
            state = getattr(self._ws, attr, None)
            if state is not None and getattr(state, "name", "") == "DISCONNECTED":
                return True
        return False

    def _mark_closed(self, code: int, reason: str | None) -> None:
        """
        记录关闭状态

        {!--< internal-use >!--}
        :param code: int 关闭码
        :param reason: str | None 关闭原因
        :return: None 无返回值
        """
        self._closed = True
        self._close_code = int(code)
        self._close_reason = reason or ""

    def _translate_backend_exception(
        self, exc: BaseException, *, receiving: bool
    ) -> BaseException | None:
        """
        将底层 web 栈异常翻译为 ErisPulse 自有异常

        {!--< internal-use >!--}
        无法识别的异常返回 None，由调用方原样抛出。

        :param exc: BaseException 底层异常
        :param receiving: bool 是否为接收路径
        :return: BaseException | None 翻译后的自有异常或 None
        """
        if isinstance(exc, (WebSocketDisconnect, WebSocketError)):
            return exc
        try:
            from starlette.websockets import WebSocketDisconnect as NativeDisconnect
            from starlette.websockets import WebSocketDisconnected as NativeDisconnected
        except Exception:
            return None
        if isinstance(exc, NativeDisconnect):
            code = int(
                getattr(exc, "code", int(WebSocketCloseCode.NORMAL))
                or int(WebSocketCloseCode.NORMAL)
            )
            reason = str(getattr(exc, "reason", "") or "")
            self._mark_closed(code, reason)
            return WebSocketDisconnect(code, reason)
        if isinstance(exc, NativeDisconnected):
            if self._closed or self._backend_disconnected():
                code = (
                    self._close_code
                    if self._close_code is not None
                    else int(WebSocketCloseCode.NORMAL)
                )
                if receiving:
                    return WebSocketDisconnect(code, self._close_reason or "")
                return WebSocketError(i18n.t("core.router.ws_closed"))
            return WebSocketError(i18n.t("core.router.ws_not_connected"))
        return None

    async def _receive_operation(self, operation: Callable[[], Awaitable[Any]]) -> Any:
        """
        执行后端接收操作并翻译异常

        {!--< internal-use >!--}
        :param operation: Callable[[], Awaitable[Any]] 后端接收操作
        :return: Any 后端接收结果
        :raises WebSocketDisconnect: 连接断开时
        """
        if self._closed:
            code = (
                self._close_code
                if self._close_code is not None
                else int(WebSocketCloseCode.NORMAL)
            )
            raise WebSocketDisconnect(code, self._close_reason or "")
        try:
            return await operation()
        except Exception as exc:
            translated = self._translate_backend_exception(exc, receiving=True)
            if translated is None:
                raise
            raise translated from exc

    async def _send_operation(self, operation: Callable[[], Awaitable[Any]]) -> None:
        """
        执行后端发送操作并翻译异常

        {!--< internal-use >!--}
        :param operation: Callable[[], Awaitable[Any]] 后端发送操作
        :return: None 无返回值
        :raises WebSocketError: 连接已关闭或后端状态异常时
        """
        if self._closed:
            raise WebSocketError(i18n.t("core.router.ws_closed"))
        try:
            await operation()
        except Exception as exc:
            translated = self._translate_backend_exception(exc, receiving=False)
            if translated is None:
                raise
            raise translated from exc

    # ---- Connection lifecycle ----

    async def accept(
        self,
        subprotocol: str | None = None,
        headers: Iterable[tuple[bytes, bytes]] | None = None,
    ) -> None:
        """
        接受 WebSocket 连接

        :param subprotocol: str | None 子协议 (可选)
        :param headers: Iterable[tuple[bytes, bytes]] | None 额外响应头 (可选)
        :raises WebSocketDisconnect: 连接断开时
        :raises WebSocketError: 连接已关闭时
        """
        if self._closed:
            raise WebSocketError(i18n.t("core.router.ws_closed"))
        try:
            await self._ws.accept(subprotocol=subprotocol, headers=headers)
        except Exception as exc:
            translated = self._translate_backend_exception(exc, receiving=False)
            if translated is None:
                raise
            raise translated from exc

    async def _close(self, code: int = WS_CLOSE_NORMAL, reason: str | None = None) -> None:
        """
        实际关闭动作（权限校验见基类 close）

        :param code: int 关闭码 (默认: 1000)
        :param reason: str | None 关闭原因 (可选)
        """
        if self._closed:
            return
        self._mark_closed(code, reason)
        try:
            await self._ws.close(code=code, reason=reason)
        except Exception as exc:
            translated = self._translate_backend_exception(exc, receiving=False)
            if translated is None:
                raise
            if self._closed:
                return
            raise translated from exc

    # ---- Receive ----

    async def receive_text(self) -> str:
        """
        接收文本消息

        :return: str 文本内容
        :raises WebSocketDisconnect: 连接断开时（含关闭码与原因）
        """
        return await self._receive_operation(self._ws.receive_text)

    async def receive_bytes(self) -> bytes:
        """
        接收二进制消息

        :return: bytes 二进制内容
        :raises WebSocketDisconnect: 连接断开时（含关闭码与原因）
        """
        return await self._receive_operation(self._ws.receive_bytes)

    async def receive_json(self, mode: str = "text") -> Any:
        """
        接收 JSON 消息

        :param mode: str 接收模式 ("text" 或 "binary") (默认: "text")
        :return: Any 解析后的 JSON 数据
        :raises WebSocketDisconnect: 连接断开时（含关闭码与原因）
        """
        return await self._receive_operation(lambda: self._ws.receive_json(mode=mode))

    async def receive_message(self) -> WSMessage:
        """
        接收下一条消息载荷（自有 WSMessage 模型）

        :return: WSMessage 消息对象（TEXT / BINARY / CLOSE / ERROR）
        :raises WebSocketDisconnect: 连接已断开时
        """
        if self._closed:
            code = (
                self._close_code
                if self._close_code is not None
                else int(WebSocketCloseCode.NORMAL)
            )
            raise WebSocketDisconnect(code, self._close_reason or "")
        while True:
            try:
                message = await self._ws.receive()
            except Exception as exc:
                translated = self._translate_backend_exception(exc, receiving=True)
                if translated is None:
                    raise
                raise translated from exc
            message_type = message.get("type")
            if message_type == "websocket.receive":
                text = message.get("text")
                if text is not None:
                    return WSMessage(WSMessage.TEXT, text)
                data = message.get("bytes")
                if data is not None:
                    return WSMessage(WSMessage.BINARY, data)
                continue
            if message_type == "websocket.disconnect":
                code = int(
                    message.get("code", int(WebSocketCloseCode.NO_STATUS_RECEIVED))
                )
                reason = str(message.get("reason") or "")
                self._mark_closed(code, reason)
                return WSMessage(WSMessage.CLOSE, code, reason=reason)
            if message_type == "websocket.connect":
                continue
            return WSMessage(WSMessage.ERROR, message)

    async def iter_messages(self) -> AsyncIterator[WSMessage]:
        """
        迭代消息载荷直到收到 CLOSE 或 ERROR

        :return: AsyncIterator[WSMessage] 逐条返回消息对象
        """
        while True:
            msg = await self.receive_message()
            if msg.type in (WSMessage.CLOSE, WSMessage.ERROR):
                break
            yield msg

    # ---- Send ----

    async def send_text(self, data: str) -> None:
        """
        发送文本消息

        :param data: str 文本内容
        :raises WebSocketError: 连接已关闭时
        """
        await self._send_operation(lambda: self._ws.send_text(data))

    async def send_bytes(self, data: bytes) -> None:
        """
        发送二进制消息

        :param data: bytes 二进制内容
        :raises WebSocketError: 连接已关闭时
        """
        await self._send_operation(lambda: self._ws.send_bytes(data))

    async def send_json(self, data: Any, mode: str = "text") -> None:
        """
        发送 JSON 消息

        :param data: Any 要序列化的数据
        :param mode: str 发送模式 ("text" 或 "binary") (默认: "text")
        :raises WebSocketError: 连接已关闭时
        """
        await self._send_operation(lambda: self._ws.send_json(data, mode=mode))

    # ---- Low-level (escape hatch) ----

    async def receive(self) -> dict:
        """
        低级 ASGI receive（逃生舱，非稳定契约）

        :return: dict 后端 ASGI 消息

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        return await self._receive_operation(self._ws.receive)

    async def send(self, message: dict) -> None:
        """
        低级 ASGI send（逃生舱，非稳定契约）

        :param message: dict 后端 ASGI 消息

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        await self._send_operation(lambda: self._ws.send(message))

    # ---- Mapping protocol ----

    def __getitem__(self, key: str) -> Any:
        return self._ws[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._ws)

    def __len__(self) -> int:
        return len(self._ws)


class SseEmitter(_ConnectionIdentity):
    """
    SSE (Server-Sent Events) 事件发送器 — 服务器无关的 SSE 协议实现

    封装 SSE 协议的格式化细节，通过回调函数与服务器层解耦，
    公共面不依赖具体 web 框架类型。

    自动生成事件 ID，支持自定义事件类型和重试间隔。
    连接经连接池登记后可被广播 / 分组 / 跨模块查看
    （kind 为 ``"sse"``，``send`` 即广播的目标方法）。

    {!--< tips >!--}
    1. 由框架自动创建，模块开发者只需在 handler 中接收 sse 参数
    2. ``send()`` 方法自动处理 JSON 序列化（非 str 数据转为 JSON）
    3. 通过 ``request`` 属性可访问客户端请求（HttpRequest：query params、headers 等）
    4. 调用 ``close()`` 优雅关闭连接（默认校验归属权限）
    {!--< /tips >!--}

    :example:
    >>> @sdk.router.sse("MyModule", "/events")
    ... async def event_stream(sse: SseEmitter):
    ...     sse.join_group("dashboard")
    ...     while True:
    ...         await sse.send({"msg": "hello"}, event="update")
    ...         await asyncio.sleep(1)
    """

    __slots__ = ("_closed", "_id_counter", "_on_close", "_on_send", "_request")

    def __init__(
        self,
        on_send: Callable[[str], Awaitable[None]],
        on_close: Callable[[], Awaitable[None]] | None = None,
        request: HttpRequest | None = None,
        *,
        connection_id: str = "",
        namespace: str = "",
        owner: str = "",
    ):
        """
        :param on_send: Callable[[str], Awaitable[None]] 回调函数，接收格式化后的 SSE 文本并发送到底层传输层
        :param on_close: Callable[[], Awaitable[None]] | None 可选回调函数，连接关闭时调用
        :param request: HttpRequest | None 可选，客户端请求抽象
        :param connection_id: str 连接池分配的连接 id（未登记时为空串）
        :param namespace: str 服务端路由命名空间
        :param owner: str 归属 owner（模块名 / 平台名）
        """
        super().__init__(
            connection_id=connection_id,
            namespace=namespace,
            owner=owner,
            kind="sse",
        )
        if request is not None and not isinstance(request, HttpRequest):
            request = HttpRequest(request)
        self._on_send = on_send
        self._on_close = on_close
        self._request: HttpRequest | None = request
        self._closed = False
        self._id_counter = 1

    @property
    def request(self) -> HttpRequest | None:
        """
        客户端请求抽象（HttpRequest）

        可用于读取查询参数、请求头等客户端信息。

        :return: HttpRequest | None 请求抽象实例或 None
        """
        return self._request

    @property
    def closed(self) -> bool:
        """
        连接是否已关闭

        :return: bool
        """
        return self._closed

    async def send(
        self,
        data: Any = None,
        event: str | None = None,
        id: str | None = None,
        retry: int | None = None,
    ) -> None:
        """
        发送一个 SSE 事件

        根据 SSE 协议自动格式化输出：
        - ``event:`` 行（指定事件类型）
        - ``id:`` 行（事件 ID，自动生成递增 ID）
        - ``retry:`` 行（客户端重连间隔，毫秒）
        - ``data:`` 行（事件数据，多行自动拆分）
        - 末尾双换行结束一个事件

        :param data: 事件数据。非 str 类型自动 JSON 序列化。为 None 时仅发送事件类型
        :param event: 可选事件类型名
        :param id: 可选事件 ID，不传则自动生成
        :param retry: 可选重试间隔（毫秒）

        :raises RuntimeError: 连接已关闭时抛出

        :example:
        >>> await sse.send({"msg": "hello"})
        >>> await sse.send("plain text", event="notice")
        >>> await sse.send({"error": "boom"}, event="error", id="err-1")
        """
        import json as _json

        if self._closed:
            raise RuntimeError(i18n.t("core.router.sse_closed"))

        payload_parts = []

        if event is not None:
            payload_parts.append(f"event: {event}")

        eid = id if id is not None else str(self._id_counter)
        payload_parts.append(f"id: {eid}")
        self._id_counter += 1

        if retry is not None:
            payload_parts.append(f"retry: {retry}")

        if data is not None:
            if not isinstance(data, str):
                data = _json.dumps(data, ensure_ascii=False)
            payload_parts.extend(
                f"data: {line}"
                for line in data.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            )

        payload_parts.append("")
        payload = "\n".join(payload_parts) + "\n"

        await self._on_send(payload)

    async def close(self, *, force: bool = False) -> None:
        """
        关闭 SSE 连接（默认校验归属权限）

        非 owner 模块关闭他人连接时抛出
        :class:`~ErisPulse.Core.Bases.errors.ConnectionPermissionError`；
        运行时上下文为空（框架内部路径 / 未归因代码）时放行。
        安全方法，可多次调用。第一次调用时触发 ``on_close`` 回调。

        :param force: bool 跳过权限校验（框架内部回收路径使用）
        :raises ConnectionPermissionError: 跨 owner 关闭且未 force 时
        """
        if not force:
            self._check_close_permission()
        if self._closed:
            return
        self._closed = True
        if self._on_close is not None:
            await self._on_close()


def respond(
    data: Any = None,
    *,
    status_code: int = 200,
    message: str | None = None,
    headers: dict[str, str] | None = None,
) -> JsonResponse:
    """
    构造 JSON 响应（HTTP 路由推荐返回方式）

    返回 ErisPulse 自有 :class:`JsonResponse`，由路由边界层翻译为当前
    web 栈响应，与后端无关。``message`` 仅合并进 dict 响应体：data 为
    dict 时浅拷贝后写入 ``message`` 键，其余情况构造 ``{"message": ...}``；
    未传 message 且 data 非 None 时响应体即为 data。

    :param data: Any 响应体数据（dict 原样作为响应体；None 且无 message 时为空对象）
    :param status_code: int HTTP 状态码 (默认: 200)
    :param message: str | None 附加的业务消息，写入响应体 ``message`` 键
    :param headers: dict[str, str] | None 额外响应头
    :return: JsonResponse 可直接作为 handler 返回值

    :example:
    >>> @router.post("MyModule", "/login")
    ... async def login(request: HttpRequest):
    ...     if not valid(request):
    ...         return respond(message="unauthorized", status_code=401)
    ...     return respond({"user_id": 1}, message="ok")
    """
    if message is not None:
        body = dict(data) if isinstance(data, dict) else {}
        body["message"] = message
    elif data is None:
        body = {}
    else:
        body = data
    return JsonResponse(content=body, status_code=status_code, headers=headers)


__all__ = [
    "HttpRequest",
    "JsonResponse",
    "SseEmitter",
    "WebSocketConnection",
    "respond",
]
