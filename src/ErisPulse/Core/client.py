"""
ErisPulse HTTP/WS/SSE 客户端

基于 aiohttp 的统一 HTTP、WebSocket 与 SSE 客户端实现，提供完整的
请求/响应/WS/SSE 抽象。模块和适配器应优先使用此客户端发送 HTTP 请求、
建立 WS/SSE 连接，而非自行导入 aiohttp。

底层 aiohttp 异常会在内部捕获并转换为 ErisPulse 异常体系，
确保业务代码不依赖任何特定 HTTP 库。

{!--< tips >!--}
1. 使用 sdk.client 获取全局客户端单例
2. 支持 get / post / put / delete / patch / request / ws_connect / sse 等方法
3. aiohttp 异常自动转换为 ErisPulse 异常 (ClientError 体系)
4. 自动记录请求日志和统计信息
{!--< /tips >!--}
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from .Bases.client import BaseClient, BaseClientWebSocket, BaseHttpResponse
from .Bases.errors import (
    ClientConnectionError,
    ClientError,
    ClientTimeoutError,
    HTTPStatusError,
    WebSocketDisconnect,
    WebSocketError,
    WebSocketHandshakeError,
)
from .Bases.http import HttpHeaders
from .Bases.sse import BaseSseStream, SseEvent, SseParser
from .Bases.websocket import WSMessage
from .constants import (
    CLIENT_LATENCY_SAMPLES_MAX,
    DEFAULT_HTTP_CLIENT_CONNECT_TIMEOUT_SECS,
    DEFAULT_HTTP_CLIENT_MAX_RETRIES,
    DEFAULT_HTTP_CLIENT_RETRY_DELAY_SECS,
    DEFAULT_HTTP_CLIENT_TIMEOUT_SECS,
    DEFAULT_HTTP_CLIENT_USER_AGENT,
    DEFAULT_WS_CLIENT_CONNECT_TIMEOUT_SECS,
    DEFAULT_WS_CLIENT_HEARTBEAT_SECS,
    EVENT_CLIENT_REQUEST_FAILED,
    EVENT_CLIENT_REQUEST_SUCCESS,
    EVENT_CLIENT_WS_CONNECT,
    WS_CLOSE_ABNORMAL,
    WS_CLOSE_NORMAL,
)
from .i18n import i18n
from .lifecycle import lifecycle
from .logger import logger


class HttpResponse(BaseHttpResponse):
    """
    HTTP 响应封装

    提供统一的响应访问接口，并自动读取与缓存响应体，避免重复读取。
    公共访问面均为 ErisPulse 自有类型：``headers`` 为只读大小写不敏感
    映射、``url`` 为字符串、``content`` 为原始字节。

    {!--< tips >!--}
    1. 标准面：``status`` / ``reason`` / ``headers`` / ``content_type`` /
       ``charset`` / ``url`` / ``content`` 与 ``read()`` / ``text()`` /
       ``json()``
    2. 通过 .raw 属性可访问底层原生响应对象（逃生舱，非稳定契约）
    {!--< /tips >!--}

    :example:
    >>> resp = await sdk.client.get("https://httpbin.org/get")
    >>> print(resp.status)
    >>> data = await resp.json()
    """

    __slots__ = ("_body", "_body_read", "_headers", "_released", "_response")

    def __init__(self, response: Any) -> None:
        """
        :param response: [Any] 底层框架 Response 对象
        """
        self._response = response
        self._body: bytes | None = None
        self._body_read = False
        self._released = False
        self._headers: HttpHeaders | None = None

    @property
    def status(self) -> int:
        """
        HTTP 状态码

        :return: int 状态码 (如 200, 404)
        """
        return self._response.status

    @property
    def reason(self) -> str | None:
        """
        状态描述

        :return: str | None 状态原因短语
        """
        return self._response.reason

    @property
    def headers(self) -> HttpHeaders:
        """
        响应头（ErisPulse 自有只读大小写不敏感映射）

        :return: HttpHeaders 响应头映射
        """
        if self._headers is None:
            self._headers = HttpHeaders(self._response.headers)
        return self._headers

    @property
    def content(self) -> bytes:
        """
        响应体原始字节

        经 ``client.request`` 返回时已预读并缓存；尚未读取时为空字节串。

        :return: bytes 响应体原始字节
        """
        return self._body if self._body is not None else b""

    @property
    def content_type(self) -> str | None:
        """
        Content-Type 值

        :return: str | None 内容类型
        """
        return self._response.content_type

    @property
    def charset(self) -> str | None:
        """
        字符编码

        :return: str | None 编码名称
        """
        return self._response.charset

    @property
    def url(self) -> str:
        """
        响应 URL 字符串 (可能因重定向而与请求 URL 不同)

        :return: str 最终 URL
        """
        return str(self._response.url)

    @property
    def raw(self) -> Any:
        """
        底层框架原生 Response 对象（逃生舱，非稳定契约）

        :return: object 原生响应实例
        """
        return self._response

    async def read(self) -> bytes:
        """
        读取响应体原始字节 (自动缓存)

        :return: bytes 响应体内容
        """
        if not self._body_read:
            self._body = await self._response.read()
            self._body_read = True
        assert self._body is not None
        return self._body

    async def _eager_read(self) -> None:
        """{!--< internal-use >!--} 预读响应体入缓存（不重复读取）"""
        if not self._body_read:
            self._body = await self._response.read()
            self._body_read = True

    async def text(self, encoding: str | None = None) -> str:
        """
        解码响应体为文本

        :param encoding: [str | None] 指定编码；缺省用响应自身编码，再缺省 utf-8
        :return: [str] 响应体文本
        """
        if encoding:
            body = await self.read()
            return body.decode(encoding)
        body = await self.read()
        return body.decode(self._response.get_encoding() or "utf-8")

    async def json(self, **kwargs: Any) -> Any:
        """
        解析响应体为 JSON

        :param kwargs: [Any] 透传 json.loads 的关键字参数
        :return: [Any] 解析结果
        """
        import json as _json

        body = await self.read()
        return _json.loads(body, **kwargs)

    async def __aenter__(self) -> HttpResponse:
        """
        异步上下文入口

        :return: [HttpResponse] 自身
        """
        return self

    async def __aexit__(self, *args: Any) -> None:
        """
        异步上下文出口：释放底层响应连接（幂等）

        :param args: [Any] 上下文异常信息（不使用）
        :return: [None] 无返回值
        """
        if not self._released:
            self._response.release()
            self._released = True


class ClientWebSocket(BaseClientWebSocket):
    """
    客户端 WebSocket 连接

    提供统一的 WebSocket 客户端接口。公共属性与消息模型均为 ErisPulse
    自有类型，连接、握手与断开异常统一映射到 ClientError 家族。
    通过 sdk.client.ws_connect() 获取实例。

    {!--< tips >!--}
    1. 使用 iter_text/iter_bytes/iter_json 自动过滤消息类型
    2. 使用 receive/iter_messages 处理原始消息类型 (如 CLOSE/ERROR)
    3. 通过 .raw 属性可访问底层原生对象（逃生舱，非稳定契约）
    {!--< /tips >!--}

    :example:
    >>> ws = await sdk.client.ws_connect("wss://example.com/ws")
    >>> async for text in ws.iter_text():
    ...     await ws.send_text(f"Echo: {text}")
    """

    __slots__ = ("_close_code", "_close_reason", "_recv_lock")

    def __init__(
        self,
        ws: Any,
        *,
        url: str | None = None,
        headers: Mapping[str, str] | HttpHeaders | None = None,
    ) -> None:
        """
        :param ws: [Any] 底层框架 WebSocket 对象
        :param url: str | None 握手请求 URL
        :param headers: Mapping[str, str] | HttpHeaders | None 握手请求头快照
        """
        super().__init__(ws, url=url, headers=headers)
        self._recv_lock = asyncio.Lock()
        self._close_code: int | None = None
        self._close_reason: str = ""

    @property
    def closed(self) -> bool:
        """
        连接是否已关闭

        :return: bool 是否已关闭
        """
        return bool(getattr(self._ws, "closed", False)) or self._closed

    @property
    def close_code(self) -> int | None:
        """
        连接关闭码

        :return: int | None 关闭码（未知或未关闭时为 None）
        """
        if self._close_code is not None:
            return self._close_code
        code = getattr(self._ws, "close_code", None)
        return code if isinstance(code, int) else None

    def _translate_ws_error(self, exc: Exception) -> ClientError:
        """
        {!--< internal-use >!--}
        将底层 WebSocket 传输异常转换为 ErisPulse ClientError 家族
        """
        if isinstance(exc, ClientError):
            return exc
        import aiohttp

        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
            return ClientTimeoutError(str(exc))
        if isinstance(exc, aiohttp.WSServerHandshakeError):
            return WebSocketHandshakeError(
                str(exc),
                status=getattr(exc, "status", None),
                url=self.url or None,
            )
        if isinstance(exc, (aiohttp.ClientConnectionError, ConnectionError, OSError)):
            return WebSocketDisconnect(
                code=self.close_code or WS_CLOSE_ABNORMAL,
                reason=str(exc),
            )
        if isinstance(exc, aiohttp.ClientError):
            return ClientError(str(exc))
        return ClientError(str(exc))

    # ---- Send ----

    async def send_text(self, data: str) -> None:
        """
        发送文本消息

        :param data: str 文本内容
        :return: [None] 无返回值
        :raises WebSocketError: 连接已关闭
        :raises WebSocketDisconnect: 发送过程中连接断开
        """
        if self.closed:
            raise WebSocketError(i18n.t("core.client.ws_closed"))
        try:
            await self._ws.send_str(data)
        except Exception as e:
            raise self._translate_ws_error(e) from e

    async def send_bytes(self, data: bytes) -> None:
        """
        发送二进制消息

        :param data: bytes 二进制内容
        :return: [None] 无返回值
        :raises WebSocketError: 连接已关闭
        :raises WebSocketDisconnect: 发送过程中连接断开
        """
        if self.closed:
            raise WebSocketError(i18n.t("core.client.ws_closed"))
        try:
            await self._ws.send_bytes(data)
        except Exception as e:
            raise self._translate_ws_error(e) from e

    async def send_json(self, data: Any, mode: str = "text") -> None:
        """
        发送 JSON 消息

        :param data: Any 要序列化的数据
        :param mode: str 发送模式 ("text" 或 "binary") (默认: "text")
        :return: [None] 无返回值
        :raises WebSocketError: 连接已关闭
        :raises WebSocketDisconnect: 发送过程中连接断开
        """
        if self.closed:
            raise WebSocketError(i18n.t("core.client.ws_closed"))
        try:
            if mode == "binary":
                payload = json.dumps(data).encode("utf-8")
                await self._ws.send_bytes(payload)
            else:
                await self._ws.send_json(data)
        except Exception as e:
            raise self._translate_ws_error(e) from e

    # ---- Receive ----

    def _convert_ws_msg(self, msg: Any) -> WSMessage:
        """
        转换底层 WS 消息为 ErisPulse WSMessage

        {!--< internal-use >!--}
        :param msg: [Any] 底层 WS 消息
        :return: [WSMessage] 统一消息对象
        {!--< /internal-use >!--}
        """
        import aiohttp

        if msg.type == aiohttp.WSMsgType.TEXT:
            return WSMessage(WSMessage.TEXT, msg.data)
        if msg.type == aiohttp.WSMsgType.BINARY:
            return WSMessage(WSMessage.BYTES, msg.data)
        if msg.type in (
            aiohttp.WSMsgType.CLOSE,
            aiohttp.WSMsgType.CLOSING,
            aiohttp.WSMsgType.CLOSED,
        ):
            code = msg.data if isinstance(msg.data, int) else getattr(self._ws, "close_code", None)
            if not isinstance(code, int):
                code = None
            reason = getattr(msg, "extra", None)
            if not isinstance(reason, str):
                reason = self._close_reason
            self._close_code = code
            self._close_reason = reason
            return WSMessage(WSMessage.CLOSE, None, code, reason)
        if msg.type == aiohttp.WSMsgType.ERROR:
            exc = self._ws.exception()
            detail = str(exc) if exc is not None else str(getattr(msg, "data", ""))
            return WSMessage(WSMessage.ERROR, detail)
        return WSMessage(
            WSMessage.ERROR,
            i18n.t("core.client.ws_unexpected_type", type=msg.type),
        )

    def _note_closed(self) -> None:
        """
        {!--< internal-use >!--}
        远端断开感知：被动关闭不经 close()，在接收路径同步注销登记
        """
        self._closed = True
        if self._conn_id:
            from .connections import connections

            connections.unregister(self)

    async def receive(self) -> WSMessage:
        """
        接收原始消息

        :return: WSMessage 消息对象（type / data / close_code / reason）
        """
        import aiohttp

        while True:
            try:
                async with self._recv_lock:
                    msg = await self._ws.receive()
            except Exception as e:
                raise self._translate_ws_error(e) from e
            if msg.type in (aiohttp.WSMsgType.PING, aiohttp.WSMsgType.PONG):
                continue
            converted = self._convert_ws_msg(msg)
            if converted.type == WSMessage.CLOSE:
                self._note_closed()
            return converted

    async def receive_text(self) -> str:
        """
        接收文本消息

        :return: str 文本内容
        :raises WebSocketDisconnect: 连接断开时
        :raises WebSocketError: 收到非文本消息时
        """
        msg = await self.receive()
        if msg.type == WSMessage.TEXT:
            return msg.data
        if msg.type == WSMessage.CLOSE:
            raise WebSocketDisconnect(
                code=msg.close_code if msg.close_code is not None else WS_CLOSE_NORMAL,
                reason=msg.reason or "",
            )
        if msg.type == WSMessage.ERROR:
            raise WebSocketError(str(msg.data))
        raise WebSocketError(i18n.t("core.client.ws_unexpected_type", type=msg.type))

    async def receive_bytes(self) -> bytes:
        """
        接收二进制消息

        :return: bytes 二进制内容
        :raises WebSocketDisconnect: 连接断开时
        :raises WebSocketError: 收到非二进制消息时
        """
        msg = await self.receive()
        if msg.type == WSMessage.BYTES:
            return msg.data
        if msg.type == WSMessage.CLOSE:
            raise WebSocketDisconnect(
                code=msg.close_code if msg.close_code is not None else WS_CLOSE_NORMAL,
                reason=msg.reason or "",
            )
        if msg.type == WSMessage.ERROR:
            raise WebSocketError(str(msg.data))
        raise WebSocketError(i18n.t("core.client.ws_unexpected_type", type=msg.type))

    async def receive_json(self, mode: str = "text") -> Any:
        """
        接收 JSON 消息

        :param mode: str 接收模式 ("text" 或 "binary") (默认: "text")
        :return: Any 解析后的 JSON 数据
        :raises WebSocketDisconnect: 连接断开时
        """
        if mode == "binary":
            data = await self.receive_bytes()
            return json.loads(data)
        text = await self.receive_text()
        return json.loads(text)

    # ---- Close ----

    async def _close(self, code: int = WS_CLOSE_NORMAL, reason: str | None = None) -> None:
        """
        实际关闭动作（权限校验见基类 close）

        :param code: int 关闭码 (默认: 1000)
        :param reason: str | None 关闭原因 (可选)
        """
        try:
            message = (reason or "").encode("utf-8")
            await self._ws.close(code=code, message=message)
        except Exception as e:
            raise self._translate_ws_error(e) from e
        self._closed = True
        self._close_code = code
        self._close_reason = reason or ""
        if self._conn_id:
            from .connections import connections

            connections.unregister(self)


class _AiohttpSseTransport:
    """
    {!--< internal-use >!--}
    将底层流式 HTTP 响应适配为 SSE 传输面（状态 / 头 / 字节块迭代）
    """

    __slots__ = ("_headers", "_response")

    def __init__(self, response: Any) -> None:
        self._response = response
        self._headers: HttpHeaders | None = None

    @property
    def status(self) -> int:
        """
        HTTP 状态码

        :return: int 状态码
        """
        return int(self._response.status)

    @property
    def reason(self) -> str | None:
        """
        状态描述

        :return: str | None 原因短语
        """
        reason = self._response.reason
        return str(reason) if reason is not None else None

    @property
    def headers(self) -> HttpHeaders:
        """
        响应头（自有只读映射）

        :return: HttpHeaders 响应头
        """
        if self._headers is None:
            self._headers = HttpHeaders(self._response.headers)
        return self._headers

    async def iter_bytes(self) -> AsyncIterator[bytes]:
        """
        按到达顺序迭代响应体字节块

        :return: AsyncIterator[bytes] 字节块迭代器
        """
        async for chunk in self._response.content.iter_any():
            yield chunk


class ClientSseStream(BaseSseStream):
    """
    SSE 客户端事件流

    同时是异步上下文管理器与异步迭代器，按顺序产出 :class:`SseEvent`。
    通过 sdk.client.sse() 获取实例；退出 ``async with`` 或调用 ``aclose()``
    会关闭底层连接，取消迭代同样触发连接清理。

    :example:
    >>> async with sdk.client.sse("https://example.com/events") as stream:
    ...     async for event in stream:
    ...         print(event.event, event.data)
    """

    __slots__ = ("_closed", "_event_iter", "_last_event_id", "_parser", "_url")

    def __init__(
        self,
        url: str,
        event_iter: AsyncIterator[SseEvent],
        *,
        last_event_id: str | None = None,
        parser: SseParser | None = None,
    ) -> None:
        """
        :param url: str SSE 端点 URL
        :param event_iter: AsyncIterator[SseEvent] 事件异步迭代器
        :param last_event_id: str | None 初始事件 ID（断线重连位置）
        :param parser: SseParser | None 流使用的增量解析器（用于跟踪事件 ID）
        """
        self._url = str(url)
        self._event_iter = event_iter
        self._closed = False
        self._last_event_id = last_event_id
        self._parser = parser

    @property
    def url(self) -> str:
        """
        流端点 URL

        :return: str URL 字符串
        """
        return self._url

    @property
    def closed(self) -> bool:
        """
        流是否已关闭

        :return: bool 是否已关闭
        """
        return self._closed

    @property
    def last_event_id(self) -> str | None:
        """
        已接收事件的最近有效事件 ID

        :return: str | None 事件 ID
        """
        if self._parser is not None and self._parser.last_event_id is not None:
            return self._parser.last_event_id
        return self._last_event_id

    def __aiter__(self) -> ClientSseStream:
        """
        返回异步迭代器（自身）

        :return: ClientSseStream 流对象
        """
        return self

    async def __anext__(self) -> SseEvent:
        """
        读取下一个 SSE 事件

        :return: SseEvent 事件对象
        :raises StopAsyncIteration: 流结束
        """
        if self._closed:
            raise StopAsyncIteration
        try:
            event = await self._event_iter.__anext__()
        except StopAsyncIteration:
            await self.aclose()
            raise
        except asyncio.CancelledError:
            await self.aclose()
            raise
        except Exception:
            await self.aclose()
            raise
        if event.id is not None:
            self._last_event_id = event.id
        return event

    async def aclose(self) -> None:
        """
        关闭流并释放底层连接（幂等）
        """
        if self._closed:
            return
        self._closed = True
        aclose = getattr(self._event_iter, "aclose", None)
        if aclose is not None:
            await aclose()

    async def __aenter__(self) -> ClientSseStream:
        """
        异步上下文入口

        :return: ClientSseStream 流对象
        """
        return self

    async def __aexit__(self, *args: Any) -> None:
        """
        异步上下文出口：关闭流

        :param args: Any 上下文异常信息（不使用）
        :return: None 无返回值
        """
        await self.aclose()


class Client(BaseClient):
    """
    HTTP/WS/SSE 客户端

    提供统一的异步 HTTP 请求、WebSocket 连接与 SSE 事件流接口。
    自动管理连接池和会话生命周期，底层异常自动转换为 ErisPulse 异常。

    {!--< tips >!--}
    1. 通过 sdk.client 获取全局单例，也可自行实例化
    2. 使用 get/post/put/delete/patch 快捷方法或通用 request 方法
    3. 使用 ws_connect 建立 WebSocket 连接、sse 建立 SSE 事件流
    4. 支持 ErisPulse 异常体系，业务代码不依赖底层请求库
    5. 所有请求自动通过 lifecycle 发送事件，可用于监控
    {!--< /tips >!--}

    :example:
    >>> resp = await sdk.client.get("https://httpbin.org/get")
    >>> data = await resp.json()
    >>>
    >>> ws = await sdk.client.ws_connect("wss://example.com/ws")
    >>> await ws.send_text("Hello")
    >>>
    >>> async with sdk.client.sse("https://example.com/events") as stream:
    ...     async for event in stream:
    ...         print(event.data)
    """

    @staticmethod
    def _convert_aiohttp_exception(exc: Exception) -> ClientError:
        import aiohttp

        if isinstance(exc, asyncio.TimeoutError):
            return ClientTimeoutError(str(exc))
        if isinstance(exc, aiohttp.ClientConnectorError):
            return ClientConnectionError(str(exc))
        if isinstance(exc, aiohttp.ClientConnectionError):
            return ClientConnectionError(str(exc))
        if isinstance(exc, aiohttp.ClientError):
            return ClientError(str(exc))
        return ClientError(str(exc))

    def __init__(
        self,
        *,
        timeout: float | None = None,
        connect_timeout: float | None = None,
        max_retries: int | None = None,
        retry_delay: float | None = None,
        headers: dict[str, str] | None = None,
        user_agent: str | None = None,
        proxy: str | None = None,
    ) -> None:
        """
        :param timeout: float | None 请求总超时 (秒) (默认: 30)
        :param connect_timeout: float | None 连接超时 (秒) (默认: 10)
        :param max_retries: int 最大重试次数 (默认: 1)
        :param retry_delay: float 重试间隔 (秒) (默认: 1)
        :param headers: dict[str, str] 全局默认请求头 (可选)
        :param user_agent: str User-Agent 字符串 (可选)
        :param proxy: str | None 代理 URL（如 http://127.0.0.1:7890），为 None 时自动检测环境变量
        """
        self._timeout = (
            timeout if timeout is not None else DEFAULT_HTTP_CLIENT_TIMEOUT_SECS
        )
        self._connect_timeout = (
            connect_timeout
            if connect_timeout is not None
            else DEFAULT_HTTP_CLIENT_CONNECT_TIMEOUT_SECS
        )
        self._max_retries = (
            max_retries if max_retries is not None else DEFAULT_HTTP_CLIENT_MAX_RETRIES
        )
        self._retry_delay = (
            retry_delay
            if retry_delay is not None
            else DEFAULT_HTTP_CLIENT_RETRY_DELAY_SECS
        )
        self._default_headers = dict(headers or {})
        if user_agent or DEFAULT_HTTP_CLIENT_USER_AGENT:
            self._default_headers.setdefault(
                "User-Agent", user_agent or DEFAULT_HTTP_CLIENT_USER_AGENT
            )
        self._session = None
        self._ws_session = None
        self._session_lock = asyncio.Lock()
        self._proxy = proxy  # None = 自动从环境变量检测
        self._stats = {
            "total_requests": 0,
            "total_errors": 0,
            "total_bytes_sent": 0,
            "total_bytes_received": 0,
        }
        # 请求延迟采样（秒）：有界窗口，stats 据此计算分位
        self._latency_samples: deque[float] = deque(maxlen=CLIENT_LATENCY_SAMPLES_MAX)

    def _build_session_kwargs(self, timeout):
        """构建 aiohttp.ClientSession 参数，自动注入代理"""
        kwargs = {
            "timeout": timeout,
            "headers": self._default_headers,
            "trust_env": True,
        }
        if self._proxy is not None:
            kwargs["proxy"] = self._proxy
        return kwargs

    # ---- Session 管理 ----

    async def _get_ws_session(self):
        async with self._session_lock:
            if self._ws_session is None or self._ws_session.closed:
                import aiohttp

                kwargs = self._build_session_kwargs(aiohttp.ClientTimeout())
                self._ws_session = aiohttp.ClientSession(**kwargs)
            return self._ws_session

    async def _drain_sessions(self):
        async with self._session_lock:
            old_session = self._session
            old_ws = self._ws_session
            self._session = None
            self._ws_session = None
        if old_session and not old_session.closed:
            try:
                await old_session.close()
            except Exception as e:
                logger.debug(i18n.t("core.client.old_session_close_failed", error=e))
        if old_ws and not old_ws.closed:
            try:
                await old_ws.close()
            except Exception as e:
                logger.debug(i18n.t("core.client.old_session_close_failed", error=e))

    async def _get_http_session(self):
        async with self._session_lock:
            if self._session is None or self._session.closed:
                import aiohttp

                timeout = aiohttp.ClientTimeout(
                    total=self._timeout,
                    connect=self._connect_timeout,
                )
                kwargs = self._build_session_kwargs(timeout)
                self._session = aiohttp.ClientSession(**kwargs)
            return self._session

    async def close(self) -> None:
        """
        关闭 HTTP 与 WebSocket 会话并清空引用（幂等）

        :return: [None] 无返回值
        """
        async with self._session_lock:
            old_session = self._session
            old_ws = self._ws_session
            self._session = None
            self._ws_session = None
        if old_session and not old_session.closed:
            await old_session.close()
        if old_ws and not old_ws.closed:
            await old_ws.close()

    # ---- 核心请求方法 ----

    def _build_form_data(self, data: Any, files: dict[str, Any]) -> Any:
        """
        从 data 和 files 构建 multipart/form-data 请求体

        :param data: Any 表单数据 (dict 时合并进 FormData)
        :param files: dict[str, Any] 文件字段
        :return: 构建完成的 multipart/form-data 请求体对象

        :raises ValueError: data 为非 dict 类型且不为 None
        """
        import aiohttp

        form = aiohttp.FormData()

        if isinstance(data, dict):
            for key, value in data.items():
                form.add_field(key, value)
        elif data is not None:
            raise ValueError(i18n.t("core.client.files_with_non_dict_data"))

        for field_name, file_spec in files.items():
            if isinstance(file_spec, (tuple, list)):
                if len(file_spec) == 2:
                    filename, file_obj = file_spec
                    form.add_field(field_name, file_obj, filename=filename)
                elif len(file_spec) >= 3:
                    filename, file_obj, content_type = file_spec[:3]
                    form.add_field(
                        field_name, file_obj,
                        filename=filename, content_type=content_type,
                    )
            else:
                form.add_field(field_name, file_spec)

        return form

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        data: Any = None,
        json: Any = None,
        files: dict[str, Any] | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        **kwargs,
    ) -> HttpResponse:
        """
        发送 HTTP 请求

        :param method: str HTTP 方法 (GET, POST, PUT, DELETE, PATCH 等)
        :param url: str 请求 URL
        :param params: dict[str, str] | None 查询参数 (可选)
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :param data: Any 请求体 (表单或原始数据) (可选)
        :param json: Any JSON 请求体 (可选)
        :param files: dict[str, Any] | None 文件上传字段 (可选, 自动构建 multipart/form-data)
        :param timeout: float | None 本次请求超时 (秒) (可选, 覆盖默认值)
        :param max_retries: int | None 本次最大重试次数 (可选, 覆盖默认值)
        :param kwargs: 传递给底层请求的额外参数
        :return: HttpResponse 响应对象

        :raises ClientConnectionError: 连接失败
        :raises ClientTimeoutError: 请求超时
        :raises ClientError: 其他客户端错误

        :example:
        >>> resp = await client.request("GET", "https://httpbin.org/get", params={"q": "test"})
        """
        import aiohttp

        retries = max_retries if max_retries is not None else self._max_retries

        if files is not None:
            data = self._build_form_data(data, files)

        last_exc: ClientError | None = None
        last_cause: BaseException | None = None
        start = time.monotonic()
        for attempt in range(retries + 1):
            start = time.monotonic()
            try:
                session = await self._get_http_session()

                request_timeout = None
                if timeout is not None:
                    request_timeout = aiohttp.ClientTimeout(
                        total=timeout,
                        connect=self._connect_timeout,
                    )

                async with session.request(
                    method,
                    url,
                    params=params,
                    headers=headers,
                    data=data,
                    json=json if files is None else None,
                    timeout=request_timeout,
                    **kwargs,
                ) as resp:
                    response = HttpResponse(resp)
                    await response._eager_read()
                    response._released = True
                    elapsed = time.monotonic() - start

                    self._stats["total_requests"] += 1
                    self._latency_samples.append(elapsed)
                    lifecycle.fire(
                        EVENT_CLIENT_REQUEST_SUCCESS,
                        {
                            "method": method,
                            "url": str(url),
                            "status": resp.status,
                            "elapsed": elapsed,
                        },
                    )

                    return response

            except TimeoutError as e:
                last_exc = self._convert_aiohttp_exception(e)
                last_cause = e
                self._stats["total_errors"] += 1
                elapsed = time.monotonic() - start
                if attempt < retries:
                    logger.debug(
                        i18n.t(
                            "core.client.timeout_retry",
                            method=method,
                            url=url,
                            attempt=attempt + 1,
                            total=retries + 1,
                        )
                    )
                    await asyncio.sleep(self._retry_delay)
                else:
                    logger.error(
                        i18n.t(
                            "core.client.timeout_final",
                            method=method,
                            url=url,
                            elapsed=f"{elapsed:.3f}",
                        )
                    )
            except aiohttp.ClientConnectionError as e:
                last_exc = self._convert_aiohttp_exception(e)
                last_cause = e
                self._stats["total_errors"] += 1
                elapsed = time.monotonic() - start
                if attempt < retries:
                    logger.debug(
                        i18n.t(
                            "core.client.conn_broken_retry",
                            method=method,
                            url=url,
                            attempt=attempt + 1,
                            total=retries + 1,
                        )
                    )
                    await self._drain_sessions()
                    await asyncio.sleep(self._retry_delay)
                else:
                    logger.error(
                        i18n.t(
                            "core.client.conn_final_failed",
                            method=method,
                            url=url,
                            elapsed=f"{elapsed:.3f}",
                        )
                    )
            except aiohttp.ClientError as e:
                last_exc = self._convert_aiohttp_exception(e)
                last_cause = e
                self._stats["total_errors"] += 1
                elapsed = time.monotonic() - start
                if attempt < retries:
                    logger.debug(
                        i18n.t(
                            "core.client.request_failed_retry",
                            method=method,
                            url=url,
                            attempt=attempt + 1,
                            total=retries + 1,
                            error=e,
                        )
                    )
                    await asyncio.sleep(self._retry_delay)
                else:
                    logger.error(
                        i18n.t(
                            "core.client.request_final_failed",
                            method=method,
                            url=url,
                            elapsed=f"{elapsed:.3f}",
                            error=e,
                        )
                    )
            except ClientError:
                raise
            except Exception as e:
                last_exc = ClientError(str(e))
                last_cause = e
                self._stats["total_errors"] += 1
                elapsed = time.monotonic() - start
                if attempt < retries:
                    logger.debug(
                        i18n.t(
                            "core.client.request_failed_retry",
                            method=method,
                            url=url,
                            attempt=attempt + 1,
                            total=retries + 1,
                            error=e,
                        )
                    )
                    await asyncio.sleep(self._retry_delay)
                else:
                    logger.error(
                        i18n.t(
                            "core.client.request_final_failed",
                            method=method,
                            url=url,
                            elapsed=f"{elapsed:.3f}",
                            error=e,
                        )
                    )

        # 循环至少进入一次（range(retries+1) 且 retries>=0），所以 last_exc 必然被赋值
        assert last_exc is not None
        # 结构化上下文附加：让业务方可捕获 e.url / e.method / e.attempts
        if isinstance(last_exc, ClientError):
            if last_exc.url is None:
                last_exc.url = str(url)
            if last_exc.method is None:
                last_exc.method = method
            if last_exc.attempts is None:
                last_exc.attempts = retries + 1

        lifecycle.fire(
            EVENT_CLIENT_REQUEST_FAILED,
            {
                "method": method,
                "url": str(url),
                "error": str(last_exc),
                "attempts": retries + 1,
                "elapsed": time.monotonic() - start,
            },
        )
        raise last_exc from last_cause

    # ---- WebSocket 连接 ----

    async def ws_connect(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        heartbeat: float | None = DEFAULT_WS_CLIENT_HEARTBEAT_SECS,
        timeout: float | None = None,
        track: bool = True,
        owner: str | None = None,
        **kwargs,
    ) -> ClientWebSocket:
        """
        建立 WebSocket 连接

        :param url: str WebSocket 服务器 URL
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :param heartbeat: float | None 心跳间隔秒数 (可选)
        :param timeout: float | None 连接超时秒数 (默认: DEFAULT_WS_CLIENT_CONNECT_TIMEOUT_SECS)
        :param track: bool 是否将连接自动登记进连接池（默认 True）
        :param owner: str | None 连接归属者（默认取当前 owner 上下文；
                      上下文不可用时建议显式传模块名，卸载时框架按其统一关闭）
        :param kwargs: 传递给底层 ws_connect 的额外参数
        :return: ClientWebSocket WebSocket 连接对象

        :raises ClientConnectionError: 连接失败
        :raises ClientTimeoutError: 握手超时
        :raises WebSocketHandshakeError: 握手被拒绝
        :raises ClientError: 其他客户端错误

        :example:
        >>> ws = await sdk.client.ws_connect("wss://example.com/ws", heartbeat=30)
        >>> ws.id  # 已登记，可被 connections 查询/广播
        >>> async for text in ws.iter_text():
        ...     await ws.send_text(f"Echo: {text}")
        """
        import aiohttp

        try:
            session = await self._get_ws_session()
            ws_timeout = aiohttp.ClientWSTimeout(
                ws_close=timeout if timeout is not None else DEFAULT_WS_CLIENT_CONNECT_TIMEOUT_SECS  # pyright: ignore[reportCallIssue]
            )
            ws = await session.ws_connect(
                url,
                headers=headers,
                heartbeat=heartbeat,
                timeout=ws_timeout,
                **kwargs,
            )
        except ClientError:
            raise
        except aiohttp.WSServerHandshakeError as e:
            raise WebSocketHandshakeError(
                str(e),
                status=getattr(e, "status", None),
                url=str(url),
            ) from e
        except TimeoutError as e:
            err = ClientTimeoutError(str(e))
            err.url = str(url)
            err.method = "GET"
            raise err from e
        except aiohttp.ClientConnectionError as e:
            err = ClientConnectionError(str(e))
            err.url = str(url)
            err.method = "GET"
            raise err from e
        except aiohttp.ClientError as e:
            err = self._convert_aiohttp_exception(e)
            err.url = str(url)
            err.method = "GET"
            raise err from e
        except Exception as e:
            raise ClientError(str(e), url=str(url)) from e

        await lifecycle.emit(
            EVENT_CLIENT_WS_CONNECT,
            {
                "url": str(url),
            },
        )

        conn = ClientWebSocket(ws, url=str(url), headers=HttpHeaders(headers or {}))
        if track:
            from .connections import connections

            connections.register(conn, kind="client", owner=owner or None, meta={"url": str(url)})

        logger.debug(i18n.t("core.client.ws_connect", url=url))
        return conn

    # ---- SSE 客户端 ----

    @asynccontextmanager
    async def _open_stream(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Any]:
        """{!--< internal-use >!--} 建立流式 HTTP 响应并产出字节块迭代传输对象"""
        import aiohttp

        session = await self._get_http_session()
        request_timeout = None
        if timeout is not None:
            request_timeout = aiohttp.ClientTimeout(
                total=timeout,
                connect=self._connect_timeout,
            )
        async with session.request(
            method,
            url,
            params=params,
            headers=headers,
            timeout=request_timeout,
            **kwargs,
        ) as response:
            yield _AiohttpSseTransport(response)

    @asynccontextmanager
    async def _open_sse_transport(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Any]:
        """
        {!--< internal-use >!--}
        建立 SSE 流式 HTTP 传输并产出适配后的传输对象
        """
        async with self._open_stream(
            "GET",
            url,
            params=params,
            headers=headers,
            timeout=timeout,
            **kwargs,
        ) as transport:
            yield transport

    @asynccontextmanager
    async def stream(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Any]:
        """
        建立流式 HTTP 响应（按块读取，不在内存中预读完整响应体）

        返回异步上下文管理器，退出上下文时关闭底层连接。产出的响应对象提供
        ``status`` / ``reason`` / ``headers`` 与 ``iter_bytes()`` 异步迭代器，
        便于下载大文件时边读边做大小限制 / 流式落盘。

        :param method: str HTTP 方法（GET / POST 等）
        :param url: str 请求 URL
        :param params: dict[str, str] | None 查询参数（可选）
        :param headers: dict[str, str] | None 额外请求头（可选）
        :param timeout: float | None 本次请求超时秒数（可选）
        :param kwargs: 传递给底层流式请求的额外参数
        :return: 异步上下文管理器，产出流式响应对象

        :raises ClientConnectionError: 连接失败
        :raises ClientTimeoutError: 请求超时
        :raises ClientError: 其他客户端错误

        :example:
        >>> async with sdk.client.stream("GET", "https://example.com/big.bin") as resp:
        ...     async for chunk in resp.iter_bytes():
        ...         process(chunk)
        """
        stream_cm = self._open_stream(
            method,
            url,
            params=params,
            headers=headers,
            timeout=timeout,
            **kwargs,
        )
        try:
            transport = await stream_cm.__aenter__()
        except ClientError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception as e:
            err = self._translate_stream_exception(e)
            if err.url is None:
                err.url = str(url)
            if err.method is None:
                err.method = method
            raise err from e
        try:
            yield transport
        finally:
            await stream_cm.__aexit__(None, None, None)

    def _translate_stream_exception(self, exc: Exception) -> ClientError:
        """
        {!--< internal-use >!--}
        将 SSE 传输异常转换为 ErisPulse ClientError 家族
        """
        if isinstance(exc, ClientError):
            return exc
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
            return ClientTimeoutError(str(exc))
        if isinstance(exc, (ConnectionError, OSError)):
            return ClientConnectionError(str(exc))
        import aiohttp

        if isinstance(exc, aiohttp.ClientConnectorError):
            return ClientConnectionError(str(exc))
        if isinstance(exc, aiohttp.ClientConnectionError):
            return ClientConnectionError(str(exc))
        if isinstance(exc, aiohttp.ClientError):
            return ClientError(str(exc))
        return ClientError(str(exc))

    async def _sse_event_stream(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        parser: SseParser | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[SseEvent]:
        """
        {!--< internal-use >!--}
        SSE 事件异步生成器：打开流式传输、增量解析并产出 SseEvent
        """
        parser = parser if parser is not None else SseParser()
        try:
            async with self._open_sse_transport(
                url,
                params=params,
                headers=headers,
                timeout=timeout,
                **kwargs,
            ) as transport:
                status = int(transport.status)
                if status >= 400:
                    err = HTTPStatusError(status, transport.reason or "")
                    err.url = str(url)
                    err.method = "GET"
                    raise err
                async for chunk in transport.iter_bytes():
                    if not chunk:
                        continue
                    for event in parser.feed(chunk):
                        yield event
                for event in parser.flush():
                    yield event
        except ClientError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception as e:
            err = self._translate_stream_exception(e)
            if err.url is None:
                err.url = str(url)
            if err.method is None:
                err.method = "GET"
            raise err from e

    def sse(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        last_event_id: str | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> ClientSseStream:
        """
        建立 SSE (Server-Sent Events) 事件流

        返回异步上下文管理器与异步迭代器：进入 ``async with`` 后按顺序迭代
        :class:`SseEvent`；退出上下文或取消迭代会关闭底层连接。
        非 2xx（>= 400）响应抛 :class:`HTTPStatusError`，传输失败抛
        :class:`ClientConnectionError` / :class:`ClientTimeoutError` 等
        ClientError 家族异常。

        :param url: str SSE 端点 URL
        :param params: dict[str, str] | None 查询参数 (可选)
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :param last_event_id: str | None 断线重连的 Last-Event-ID 请求头 (可选)
        :param timeout: float | None 本次请求超时秒数 (可选)
        :param kwargs: 传递给底层流式请求的额外参数
        :return: ClientSseStream SSE 事件流对象

        :example:
        >>> async with sdk.client.sse("https://example.com/events") as stream:
        ...     async for event in stream:
        ...         print(event.event, event.data)
        """
        request_headers = dict(headers or {})
        if last_event_id is not None and not any(
            key.lower() == "last-event-id" for key in request_headers
        ):
            request_headers["Last-Event-ID"] = str(last_event_id)
        parser = SseParser()
        event_iter = self._sse_event_stream(
            url,
            params=params,
            headers=request_headers,
            timeout=timeout,
            parser=parser,
            **kwargs,
        )
        return ClientSseStream(
            url,
            event_iter,
            last_event_id=last_event_id,
            parser=parser,
        )

    # ---- 快捷方法 ----

    async def get(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        **kwargs,
    ) -> HttpResponse:
        """
        发送 GET 请求

        :param url: str 请求 URL
        :param params: dict[str, str] | None 查询参数 (可选)
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :return: HttpResponse 响应对象

        :example:
        >>> resp = await client.get("https://httpbin.org/get", params={"q": "test"})
        >>> data = await resp.json()
        """
        return await self.request("GET", url, params=params, headers=headers, **kwargs)

    async def post(
        self,
        url: str,
        *,
        data: Any = None,
        json: Any = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        **kwargs,
    ) -> HttpResponse:
        """
        发送 POST 请求

        :param url: str 请求 URL
        :param data: Any 请求体 (表单或原始数据) (可选)
        :param json: Any JSON 请求体 (可选)
        :param files: dict[str, Any] | None 文件上传字段 (可选, 自动构建 multipart/form-data)
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :return: HttpResponse 响应对象

        :example:
        >>> resp = await client.post("https://httpbin.org/post", json={"key": "value"})
        """
        return await self.request(
            "POST", url, data=data, json=json, files=files, headers=headers, **kwargs
        )

    async def put(
        self,
        url: str,
        *,
        data: Any = None,
        json: Any = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        **kwargs,
    ) -> HttpResponse:
        """
        发送 PUT 请求

        :param url: str 请求 URL
        :param data: Any 请求体 (可选)
        :param json: Any JSON 请求体 (可选)
        :param files: dict[str, Any] | None 文件上传字段 (可选, 自动构建 multipart/form-data)
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :return: HttpResponse 响应对象
        """
        return await self.request(
            "PUT", url, data=data, json=json, files=files, headers=headers, **kwargs
        )

    async def delete(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        **kwargs,
    ) -> HttpResponse:
        """
        发送 DELETE 请求

        :param url: str 请求 URL
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :return: HttpResponse 响应对象
        """
        return await self.request("DELETE", url, headers=headers, **kwargs)

    async def patch(
        self,
        url: str,
        *,
        data: Any = None,
        json: Any = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        **kwargs,
    ) -> HttpResponse:
        """
        发送 PATCH 请求

        :param url: str 请求 URL
        :param data: Any 请求体 (可选)
        :param json: Any JSON 请求体 (可选)
        :param files: dict[str, Any] | None 文件上传字段 (可选, 自动构建 multipart/form-data)
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :return: HttpResponse 响应对象
        """
        return await self.request(
            "PATCH", url, data=data, json=json, files=files, headers=headers, **kwargs
        )

    # ---- 统计 ----

    @property
    def stats(self) -> dict[str, int | float]:
        """
        请求统计

        :return: dict 统计数据（total_requests / total_errors 等，含
            latency_p50_ms / latency_p95_ms 请求延迟分位；无采样时为 0）
        """
        out: dict[str, int | float] = dict(self._stats)
        if self._latency_samples:
            ordered = sorted(self._latency_samples)

            def _pct(p: float) -> float:
                idx = min(int(p * (len(ordered) - 1)), len(ordered) - 1)
                return round(ordered[idx] * 1000, 2)

            out["latency_p50_ms"] = _pct(0.50)
            out["latency_p95_ms"] = _pct(0.95)
        else:
            out["latency_p50_ms"] = 0
            out["latency_p95_ms"] = 0
        return out

    def reset_stats(self) -> None:
        """
        重置统计数据
        """
        self._stats = {
            "total_requests": 0,
            "total_errors": 0,
            "total_bytes_sent": 0,
            "total_bytes_received": 0,
        }
        self._latency_samples.clear()

    # ---- 上下文管理 ----

    async def __aenter__(self) -> Client:
        """
        异步上下文入口

        :return: [Client] 自身
        """
        return self

    async def __aexit__(self, *args: Any) -> None:
        """
        异步上下文出口：关闭会话

        :param args: [Any] 上下文异常信息（不使用）
        :return: [None] 无返回值
        """
        await self.close()


# 向后兼容别名：2.8.0 前类名为 HttpClient
HttpClient = Client

__all__ = [
    "Client",
    "ClientSseStream",
    "ClientWebSocket",
    "HttpClient",
    "HttpResponse",
]
