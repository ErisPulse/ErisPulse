"""
ErisPulse HTTP/WS 客户端

基于 aiohttp 的统一 HTTP 和 WebSocket 客户端实现，提供完整的请求/响应/WS 抽象。
模块和适配器应优先使用此客户端发送 HTTP 请求和建立 WS 连接，而非自行导入 aiohttp。

底层 aiohttp 异常会在内部捕获并转换为 ErisPulse 异常体系，
确保业务代码不依赖任何特定 HTTP 库。

{!--< tips >!--}
1. 使用 sdk.client 获取全局客户端单例
2. 支持 get / post / put / delete / patch / request / ws_connect 等方法
3. aiohttp 异常自动转换为 ErisPulse 异常 (ClientError 体系)
4. 自动记录请求日志和统计信息
{!--< /tips >!--}
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Any

from .Bases.client import BaseClient, BaseClientWebSocket, BaseHttpResponse
from .Bases.errors import (
    ClientConnectionError,
    ClientError,
    ClientTimeoutError,
    WebSocketDisconnect,
    WebSocketError,
)
from .Bases.http import HttpHeaders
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

        :return: object 原生响应实例 (当前为 aiohttp.ClientResponse)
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
    客户端 WebSocket 连接 (基于 aiohttp)

    封装 aiohttp.ClientWebSocketResponse，提供统一的 WebSocket 客户端接口。
    通过 sdk.client.ws_connect() 获取实例。

    {!--< tips >!--}
    1. 使用 iter_text/iter_bytes/iter_json 自动过滤消息类型
    2. 使用 receive/iter_messages 处理原始消息类型 (如 CLOSE/ERROR)
    3. 通过 .raw 属性可访问底层 aiohttp.ClientWebSocketResponse
    {!--< /tips >!--}

    :example:
    >>> ws = await sdk.client.ws_connect("wss://example.com/ws")
    >>> async for text in ws.iter_text():
    ...     await ws.send_text(f"Echo: {text}")
    """

    __slots__ = ("_recv_lock",)

    def __init__(self, ws: Any) -> None:
        """
        :param ws: [Any] 底层 aiohttp WS 对象
        """
        super().__init__(ws)
        self._recv_lock = asyncio.Lock()

    @property
    def closed(self) -> bool:
        """
        连接是否已关闭

        :return: bool 是否已关闭
        """
        return self._ws.closed

    # ---- Send ----

    async def send_text(self, data: str) -> None:
        """
        发送文本消息

        :param data: str 文本内容
        :return: [None] 无返回值
        :raises WebSocketError: 连接已关闭
        """
        if self._ws.closed:
            raise WebSocketError(i18n.t("core.client.ws_closed"))
        await self._ws.send_str(data)

    async def send_bytes(self, data: bytes) -> None:
        """
        发送二进制消息

        :param data: bytes 二进制内容
        :return: [None] 无返回值
        :raises WebSocketError: 连接已关闭
        """
        if self._ws.closed:
            raise WebSocketError(i18n.t("core.client.ws_closed"))
        await self._ws.send_bytes(data)

    async def send_json(self, data: Any, mode: str = "text") -> None:
        """
        发送 JSON 消息

        :param data: Any 要序列化的数据
        :param mode: str 发送模式 ("text" 或 "binary") (默认: "text")
        :return: [None] 无返回值
        :raises WebSocketError: 连接已关闭
        """
        if self._ws.closed:
            raise WebSocketError(i18n.t("core.client.ws_closed"))
        if mode == "binary":
            payload = json.dumps(data).encode("utf-8")
            await self._ws.send_bytes(payload)
        else:
            await self._ws.send_json(data)

    # ---- Receive ----

    def _convert_ws_msg(self, msg: Any) -> WSMessage:
        """
        转换 aiohttp WSMessage 为 ErisPulse WSMessage

        {!--< internal-use >!--}
        :param msg: [Any] aiohttp WSMessage
        :return: [WSMessage] 统一消息对象
        {!--< /internal-use >!--}
        """
        import aiohttp

        if msg.type == aiohttp.WSMsgType.TEXT:
            return WSMessage(WSMessage.TEXT, msg.data)
        if msg.type == aiohttp.WSMsgType.BINARY:
            return WSMessage(WSMessage.BINARY, msg.data)
        if msg.type in (
            aiohttp.WSMsgType.CLOSE,
            aiohttp.WSMsgType.CLOSING,
            aiohttp.WSMsgType.CLOSED,
        ):
            return WSMessage(WSMessage.CLOSE, msg.data)
        if msg.type == aiohttp.WSMsgType.ERROR:
            return WSMessage(WSMessage.ERROR, str(self._ws.exception()))
        return WSMessage("unknown", msg.data)

    def _note_closed(self) -> None:
        """
        {!--< internal-use >!--}
        远端断开感知：aiohttp 被动关闭不会经 close()，在接收路径同步注销登记
        """
        if self._conn_id:
            from .connections import connections

            connections.unregister(self)

    async def receive(self) -> WSMessage:
        """
        接收原始消息

        :return: WSMessage 消息对象
        """
        async with self._recv_lock:
            msg = await self._ws.receive()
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
        import aiohttp

        async with self._recv_lock:
            msg = await self._ws.receive()
        if msg.type == aiohttp.WSMsgType.TEXT:
            return msg.data
        if msg.type in (
            aiohttp.WSMsgType.CLOSE,
            aiohttp.WSMsgType.CLOSING,
            aiohttp.WSMsgType.CLOSED,
        ):
            self._note_closed()
            code = msg.data if isinstance(msg.data, int) else WS_CLOSE_NORMAL
            raise WebSocketDisconnect(code=code)
        if msg.type == aiohttp.WSMsgType.ERROR:
            raise WebSocketError(str(self._ws.exception()))
        raise WebSocketError(i18n.t("core.client.ws_unexpected_type", type=msg.type))

    async def receive_bytes(self) -> bytes:
        """
        接收二进制消息

        :return: bytes 二进制内容
        :raises WebSocketDisconnect: 连接断开时
        :raises WebSocketError: 收到非二进制消息时
        """
        import aiohttp

        async with self._recv_lock:
            msg = await self._ws.receive()
        if msg.type == aiohttp.WSMsgType.BINARY:
            return msg.data
        if msg.type in (
            aiohttp.WSMsgType.CLOSE,
            aiohttp.WSMsgType.CLOSING,
            aiohttp.WSMsgType.CLOSED,
        ):
            self._note_closed()
            code = msg.data if isinstance(msg.data, int) else WS_CLOSE_NORMAL
            raise WebSocketDisconnect(code=code)
        if msg.type == aiohttp.WSMsgType.ERROR:
            raise WebSocketError(str(self._ws.exception()))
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
        await self._ws.close(code=code, message=reason)
        self._closed = True
        if self._conn_id:
            from .connections import connections

            connections.unregister(self)


class Client(BaseClient):
    """
    HTTP/WS 客户端 (基于 aiohttp)

    提供统一的异步 HTTP 请求和 WebSocket 连接接口。
    自动管理连接池和会话生命周期，底层 aiohttp 异常自动转换为 ErisPulse 异常。

    {!--< tips >!--}
    1. 通过 sdk.client 获取全局单例，也可自行实例化
    2. 使用 get/post/put/delete/patch 快捷方法或通用 request 方法
    3. 使用 ws_connect 建立 WebSocket 连接
    4. 支持 ErisPulse 异常体系，业务代码不依赖 aiohttp
    5. 所有请求自动通过 lifecycle 发送事件，可用于监控
    {!--< /tips >!--}

    :example:
    >>> resp = await sdk.client.get("https://httpbin.org/get")
    >>> data = await resp.json()
    >>>
    >>> ws = await sdk.client.ws_connect("wss://example.com/ws")
    >>> await ws.send_text("Hello")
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
        :return: aiohttp.FormData multipart 表单对象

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

            except asyncio.TimeoutError as e:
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
        timeout: float = DEFAULT_WS_CLIENT_CONNECT_TIMEOUT_SECS,
        track: bool = True,
        owner: str | None = None,
        **kwargs,
    ) -> ClientWebSocket:
        """
        建立 WebSocket 连接

        :param url: str WebSocket 服务器 URL
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :param heartbeat: float | None 心跳间隔秒数 (可选)
        :param timeout: float 连接超时秒数 (默认: DEFAULT_WS_CLIENT_CONNECT_TIMEOUT_SECS)
        :param track: bool 是否将连接自动登记进连接池（默认 True）
        :param owner: str | None 连接归属者（默认取当前 owner 上下文；
                      上下文不可用时建议显式传模块名，卸载时框架按其统一关闭）
        :param kwargs: 传递给底层 ws_connect 的额外参数
        :return: ClientWebSocket WebSocket 连接对象

        :raises ClientConnectionError: 连接失败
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
            ws_timeout = aiohttp.ClientWSTimeout(ws_close=timeout)  # pyright: ignore[reportCallIssue]
            ws = await session.ws_connect(
                url,
                headers=headers,
                heartbeat=heartbeat,
                timeout=ws_timeout,
                **kwargs,
            )

            await lifecycle.emit(
                EVENT_CLIENT_WS_CONNECT,
                {
                    "url": str(url),
                },
            )

            conn = ClientWebSocket(ws)
            if track:
                from .connections import connections

                connections.register(conn, kind="client", owner=owner or None, meta={"url": str(url)})

            logger.debug(i18n.t("core.client.ws_connect", url=url))
            return conn

        except ClientError:
            raise
        except Exception as e:
            if isinstance(e, aiohttp.ClientError):
                err = self._convert_aiohttp_exception(e)
                err.url = str(url)
                raise err from e
            raise ClientError(str(e), url=str(url)) from e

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
    "ClientWebSocket",
    "HttpClient",
    "HttpResponse",
]
