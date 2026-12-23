"""
ErisPulse HTTP 客户端抽象基类

定义 HTTP 客户端、响应和客户端 WebSocket 连接的抽象接口，
使模块和适配器无需直接依赖 aiohttp。
具体实现由 Core.client 模块提供（基于 aiohttp）。

{!--< tips >!--}
1. 支持 get / post / put / delete / patch / request / stream 等常用方法
2. 支持 ws_connect 建立 WebSocket 连接、sse 建立 SSE 事件流
3. 自动记录请求日志和统计信息
4. 推荐所有模块和适配器使用此客户端发送 HTTP 请求、建立 WS/SSE 连接
{!--< /tips >!--}
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from typing import Any

from .errors import WebSocketDisconnect
from .http import HttpHeaders
from .sse import BaseSseStream
from .websocket import WebSocketConnectionBase, WSMessage


class BaseHttpResponse:
    """
    HTTP 响应抽象基类

    定义统一的响应访问接口，具体实现由 Core.client.HttpResponse 提供。

    {!--< tips >!--}
    1. 标准面：``status`` / ``reason`` / ``headers`` / ``content_type`` /
       ``charset`` / ``url`` / ``content``（bytes）与 ``read()`` / ``text()`` /
       ``json()``，均为 ErisPulse 自有类型
    2. 通过 .raw 属性可访问底层原生响应对象（逃生舱，非稳定契约）
    {!--< /tips >!--}

    :example:
    >>> resp = await sdk.client.get("https://httpbin.org/get")
    >>> print(resp.status)
    >>> data = await resp.json()
    """

    @property
    def status(self) -> int:
        """
        HTTP 状态码

        :return: int 状态码 (如 200, 404)
        """
        raise NotImplementedError

    @property
    def reason(self) -> str | None:
        """
        状态描述

        :return: str | None 状态原因短语
        """
        raise NotImplementedError

    @property
    def headers(self) -> HttpHeaders:
        """
        响应头

        :return: HttpHeaders 只读大小写不敏感的响应头映射
        """
        raise NotImplementedError

    @property
    def content(self) -> bytes:
        """
        响应体原始字节

        :return: bytes 响应体内容
        """
        raise NotImplementedError

    @property
    def content_type(self) -> str | None:
        """
        Content-Type 值

        :return: str | None 内容类型
        """
        raise NotImplementedError

    @property
    def url(self) -> str:
        """
        响应 URL 字符串 (可能因重定向而与请求 URL 不同)

        :return: str 最终 URL
        """
        raise NotImplementedError

    @property
    def raw(self) -> Any:
        """
        底层框架原生 Response 对象（逃生舱，非稳定契约）

        :return: object 原生响应实例
        """
        raise NotImplementedError

    async def read(self) -> bytes:
        """
        读取响应体原始字节

        :return: bytes 响应体内容
        """
        raise NotImplementedError

    async def text(self, encoding: str | None = None) -> str:
        """
        读取响应体为文本

        :param encoding: str | None 指定编码 (可选, 默认自动检测)
        :return: str 文本内容
        """
        raise NotImplementedError

    async def json(self, **kwargs: Any) -> Any:
        """
        解析响应体为 JSON

        :param kwargs: [Any] 传递给解析器的额外参数
        :return: Any 解析后的数据
        """
        raise NotImplementedError


class BaseClientWebSocket(WebSocketConnectionBase):
    """
    客户端 WebSocket 连接抽象基类

    扩展 WebSocketConnectionBase，增加客户端特有的消息类型处理和连接状态。

    {!--< tips >!--}
    1. 通过 sdk.client.ws_connect() 获取实例
    2. 使用 receive() / iter_messages() 处理原始消息类型
    3. 使用 receive_text() / iter_text() 等高级方法自动过滤消息类型
    4. ``closed`` / ``close_code`` 暴露连接状态与关闭码
    {!--< /tips >!--}

    :example:
    >>> ws = await sdk.client.ws_connect("wss://example.com/ws")
    >>> async for msg in ws.iter_messages():
    ...     if msg.type == WSMessage.TEXT:
    ...         await ws.send_text(f"Echo: {msg.data}")
    """

    __slots__ = ("_closed",)

    def __init__(
        self,
        ws: Any,
        *,
        connection_id: str = "",
        namespace: str = "",
        owner: str = "",
        kind: str = "client",
        url: str | None = None,
        headers: Mapping[str, str] | HttpHeaders | None = None,
    ) -> None:
        """
        :param ws: [Any] 底层框架 WebSocket 对象
        :param connection_id: str 连接池分配的连接 id（未登记时为空串）
        :param namespace: str 服务端路由命名空间（客户端出站连接为空）
        :param owner: str 归属 owner（模块名 / 平台名），拥有关闭权
        :param kind: str 连接种类（默认 "client"）
        :param url: str | None 连接 URL（握手请求 URL）
        :param headers: Mapping[str, str] | HttpHeaders | None 握手请求头快照
        """
        super().__init__(
            ws,
            connection_id=connection_id,
            namespace=namespace,
            owner=owner,
            kind=kind,
            url=url,
            headers=headers,
        )
        self._closed = False

    @property
    def closed(self) -> bool:
        """
        连接是否已关闭

        :return: bool 是否已关闭
        """
        raise NotImplementedError

    @property
    def close_code(self) -> int | None:
        """
        连接关闭码

        :return: int | None 关闭码（未知或未关闭时为 None）
        """
        raise NotImplementedError

    async def receive(self) -> WSMessage:
        """
        接收原始消息

        :return: WSMessage 消息对象（type / data / close_code / reason）
        """
        raise NotImplementedError

    async def iter_messages(self) -> AsyncIterator[WSMessage]:
        """
        迭代原始消息直到断开

        自动在收到 CLOSE 或 ERROR 消息时停止迭代。

        :return: async generator 逐条返回 WSMessage

        :example:
        >>> async for msg in ws.iter_messages():
        ...     if msg.type == WSMessage.TEXT:
        ...         print(msg.data)
        ...     elif msg.type == WSMessage.CLOSE:
        ...         break
        """
        try:
            while True:
                msg = await self.receive()
                if msg.type in (WSMessage.CLOSE, WSMessage.ERROR):
                    break
                yield msg
        except WebSocketDisconnect:
            pass


class BaseClient:
    """
    HTTP 客户端抽象基类

    定义统一的异步 HTTP 请求和 WebSocket 连接接口，
    具体实现由 Core.client.Client 提供。

    {!--< tips >!--}
    1. 通过 sdk.client 获取全局单例，也可自行实例化
    2. 使用 get/post/put/delete/patch 快捷方法或通用 request 方法
    3. 使用 ws_connect 建立 WebSocket 连接
    4. 推荐所有模块和适配器使用此客户端发送 HTTP 请求
    {!--< /tips >!--}

    :example:
    >>> resp = await sdk.client.get("https://httpbin.org/get")
    >>> data = await resp.json()
    >>>
    >>> ws = await sdk.client.ws_connect("wss://example.com/ws")
    >>> await ws.send_text("Hello")
    """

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
    ) -> BaseHttpResponse:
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
        :return: BaseHttpResponse 响应对象
        """
        raise NotImplementedError

    async def ws_connect(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        heartbeat: float | None = None,
        timeout: float | None = None,
        track: bool = True,
        owner: str | None = None,
        **kwargs,
    ) -> BaseClientWebSocket:
        """
        建立 WebSocket 连接

        :param url: str WebSocket 服务器 URL
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :param heartbeat: float | None 心跳间隔秒数 (可选)
        :param timeout: float | None 握手超时秒数 (可选)
        :param track: bool 是否登记进连接池 (默认: True)
        :param owner: str | None 连接归属者 (默认: 当前 owner 上下文)
        :param kwargs: 传递给底层 WS 连接的额外参数
        :return: BaseClientWebSocket WebSocket 连接对象

        :raises ClientConnectionError: 连接失败
        :raises ClientTimeoutError: 握手超时
        :raises WebSocketHandshakeError: 握手被拒绝
        :raises ClientError: 其他客户端错误

        :example:
        >>> ws = await sdk.client.ws_connect("wss://example.com/ws")
        >>> async for text in ws.iter_text():
        ...     await ws.send_text(f"Echo: {text}")
        """
        raise NotImplementedError

    def stream(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> Any:
        """
        建立流式 HTTP 响应

        返回异步上下文管理器，产出的响应对象提供 ``status`` / ``reason`` /
        ``headers`` 与 ``iter_bytes()`` 异步迭代器；退出上下文时关闭底层连接。

        :param method: str HTTP 方法（GET / POST 等）
        :param url: str 请求 URL
        :param params: dict[str, str] | None 查询参数 (可选)
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :param timeout: float | None 本次请求超时秒数 (可选)
        :param kwargs: 传递给底层流式请求的额外参数
        :return: 异步上下文管理器，产出流式响应对象

        :example:
        >>> async with sdk.client.stream("GET", "https://example.com/big.bin") as resp:
        ...     async for chunk in resp.iter_bytes():
        ...         process(chunk)
        """
        raise NotImplementedError

    def sse(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        last_event_id: str | None = None,
        timeout: float | None = None,
        **kwargs,
    ) -> BaseSseStream:
        """
        建立 SSE (Server-Sent Events) 事件流

        返回异步上下文管理器与异步迭代器：在 ``async with`` 中按顺序产出
        :class:`SseEvent`，退出上下文时关闭底层连接。

        :param url: str SSE 端点 URL
        :param params: dict[str, str] | None 查询参数 (可选)
        :param headers: dict[str, str] | None 额外请求头 (可选)
        :param last_event_id: str | None 断线重连的 Last-Event-ID 请求头 (可选)
        :param timeout: float | None 本次请求超时秒数 (可选)
        :param kwargs: 传递给底层流式请求的额外参数
        :return: BaseSseStream SSE 事件流对象

        :example:
        >>> async with sdk.client.sse("https://example.com/events") as stream:
        ...     async for event in stream:
        ...         print(event.event, event.data)
        """
        raise NotImplementedError

    async def get(self, url: str, **kwargs) -> BaseHttpResponse:
        """
        发送 GET 请求

        :param url: str 请求 URL
        :return: BaseHttpResponse 响应对象
        """
        return await self.request("GET", url, **kwargs)

    async def post(self, url: str, **kwargs) -> BaseHttpResponse:
        """
        发送 POST 请求

        :param url: str 请求 URL
        :return: BaseHttpResponse 响应对象
        """
        return await self.request("POST", url, **kwargs)

    async def put(self, url: str, **kwargs) -> BaseHttpResponse:
        """
        发送 PUT 请求

        :param url: str 请求 URL
        :return: BaseHttpResponse 响应对象
        """
        return await self.request("PUT", url, **kwargs)

    async def delete(self, url: str, **kwargs) -> BaseHttpResponse:
        """
        发送 DELETE 请求

        :param url: str 请求 URL
        :return: BaseHttpResponse 响应对象
        """
        return await self.request("DELETE", url, **kwargs)

    async def patch(self, url: str, **kwargs) -> BaseHttpResponse:
        """
        发送 PATCH 请求

        :param url: str 请求 URL
        :return: BaseHttpResponse 响应对象
        """
        return await self.request("PATCH", url, **kwargs)

    async def close(self) -> None:
        """
        关闭客户端会话并释放资源
        """
        raise NotImplementedError

    @property
    def stats(self) -> dict[str, int | float]:
        """
        请求统计

        :return: dict 统计数据（含 latency_p50_ms / latency_p95_ms 延迟分位）
        """
        raise NotImplementedError

    def reset_stats(self) -> None:
        """
        重置统计数据
        """
        raise NotImplementedError


# 向后兼容别名：2.8.0 前类名为 BaseHttpClient
BaseHttpClient = BaseClient

__all__ = [
    "BaseClient",
    "BaseClientWebSocket",
    "BaseHttpClient",
    "BaseHttpResponse",
]
