"""
ErisPulse SSE 客户端抽象

提供后端无关的 SSE (Server-Sent Events) 事件模型、增量解析器与流抽象：
- ``SseEvent``：统一事件模型（event / data / id / retry）
- ``SseParser``：text/event-stream 增量解析（跨 chunk 行重组、多行 data 拼接、
  注释与心跳行忽略、UTF-8 增量解码、空行分帧）
- ``BaseSseStream``：异步上下文管理器与异步迭代器契约

{!--< tips >!--}
1. 通过 ``sdk.client.sse(url)`` 获取客户端 SSE 流
2. 事件数据为 UTF-8 文本；多行 ``data:`` 以换行符拼接
3. ``last_event_id`` 记录流上最后出现的有效事件 ID，可用于断线重连的
   ``Last-Event-ID`` 请求头
{!--< /tips >!--}
"""

from __future__ import annotations

import codecs
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

__all__ = [
    "BaseSseStream",
    "SseEvent",
    "SseParser",
]


@dataclass(frozen=True)
class SseEvent:
    """
    SSE 事件模型

    不依赖底层 HTTP 库的事件类型。``event`` 默认值为 SSE 协议的 ``message``。

    :example:
    >>> event = SseEvent("update", "hello", id="7", retry=1500)
    >>> event.event, event.data, event.id, event.retry
    ('update', 'hello', '7', 1500)
    """

    event: str = "message"
    data: str = ""
    id: str | None = None
    retry: int | None = None


class SseParser:
    """
    text/event-stream 增量解析器

    接受任意切分的字节块或文本块，按行重组并输出完整事件：

    {!--< tips >!--}
    1. 支持 LF / CRLF / CR 行尾，跨 chunk 的 CRLF 拆分在下一块继续识别
    2. 注释行（以 ``:`` 开头）与未知字段忽略
    3. ``data:`` 多行以 ``\\n`` 拼接；空行触发事件分发，无 data 的块不分发
    4. ``id:`` 记录最近有效事件 ID（含 NUL 字符的值忽略）
    5. ``retry:`` 仅接受 ASCII 数字，非法值忽略
    6. 字节输入按 UTF-8 增量解码，跨 chunk 的多字节字符可正确还原
    {!--< /tips >!--}

    :example:
    >>> parser = SseParser()
    >>> parser.feed(b"event: update\\ndata: hello\\n\\n")
    [SseEvent(event='update', data='hello', id=None, retry=None)]
    """

    __slots__ = (
        "_data_lines",
        "_decoder",
        "_event_id",
        "_event_retry",
        "_event_type",
        "_last_id",
        "_line_buffer",
        "_started",
    )

    def __init__(self) -> None:
        self._decoder: Any = codecs.getincrementaldecoder("utf-8-sig")(errors="replace")
        self._line_buffer = ""
        self._event_type: str | None = None
        self._data_lines: list[str] = []
        self._event_id: str | None = None
        self._event_retry: int | None = None
        self._last_id: str | None = None
        self._started = False

    @property
    def last_event_id(self) -> str | None:
        """
        流上最近一次有效 ``id:`` 字段值

        :return: str | None 事件 ID
        """
        return self._last_id

    def feed(self, chunk: bytes | bytearray | str) -> list[SseEvent]:
        """
        传入一块数据并返回本次解析完成的事件列表

        :param chunk: bytes | bytearray | str 增量数据块
        :return: list[SseEvent] 本次分发的事件列表
        """
        if isinstance(chunk, str):
            text = chunk
            if not self._started:
                self._started = True
                text = text.removeprefix("\ufeff")
        else:
            text = self._decoder.decode(bytes(chunk))
        if not text:
            return []

        buffer = self._line_buffer + text
        self._line_buffer = ""
        events: list[SseEvent] = []
        index = 0
        length = len(buffer)
        while index < length:
            newline = buffer.find("\n", index)
            carriage = buffer.find("\r", index)
            if newline == -1 and carriage == -1:
                self._line_buffer = buffer[index:]
                break
            if carriage != -1 and (newline == -1 or carriage < newline):
                if carriage == length - 1:
                    self._line_buffer = buffer[index:]
                    break
                line = buffer[index:carriage]
                if buffer[carriage + 1] == "\n":
                    index = carriage + 2
                else:
                    index = carriage + 1
            else:
                line = buffer[index:newline]
                index = newline + 1
            event = self._process_line(line)
            if event is not None:
                events.append(event)
        return events

    def flush(self) -> list[SseEvent]:
        """
        结束输入：刷新解码器与尾行缓冲，不补发缺少空行终止的未完成事件

        :return: list[SseEvent] 尾部补全行触发的事件列表
        """
        events: list[SseEvent] = []
        tail = self._decoder.decode(b"", final=True)
        if tail:
            events.extend(self.feed(tail))
        remaining = self._line_buffer
        self._line_buffer = ""
        remaining = remaining.removesuffix("\r")
        if remaining:
            event = self._process_line(remaining)
            if event is not None:
                events.append(event)
        self._reset_frame()
        return events

    def _process_line(self, line: str) -> SseEvent | None:
        if line == "":
            return self._dispatch()
        if line.startswith(":"):
            return None
        if ":" in line:
            field, value = line.split(":", 1)
            value = value.removeprefix(" ")
        else:
            field, value = line, ""

        if field == "event":
            self._event_type = value
        elif field == "data":
            self._data_lines.append(value)
        elif field == "id":
            if "\x00" not in value:
                self._event_id = value
                self._last_id = value
        elif field == "retry":
            if value.isascii() and value.isdigit():
                self._event_retry = int(value)
        return None

    def _dispatch(self) -> SseEvent | None:
        event_type = self._event_type or "message"
        data_lines = self._data_lines
        event_id = self._event_id
        event_retry = self._event_retry
        self._reset_frame()
        if not data_lines:
            return None
        return SseEvent(
            event=event_type,
            data="\n".join(data_lines),
            id=event_id,
            retry=event_retry,
        )

    def _reset_frame(self) -> None:
        self._event_type = None
        self._data_lines = []
        self._event_id = None
        self._event_retry = None


class BaseSseStream(AsyncIterator[SseEvent]):
    """
    SSE 客户端流抽象基类

    同时实现异步上下文管理器与异步迭代器协议，单次迭代按顺序产出
    :class:`SseEvent`。具体实现由 Core.client.ClientSseStream 提供。

    :example:
    >>> async with sdk.client.sse("https://example.com/events") as stream:
    ...     async for event in stream:
    ...         print(event.event, event.data)
    """

    @property
    def closed(self) -> bool:
        """
        流是否已关闭

        :return: bool 是否已关闭
        """
        raise NotImplementedError

    @property
    def last_event_id(self) -> str | None:
        """
        已接收事件的最近有效事件 ID

        :return: str | None 事件 ID
        """
        raise NotImplementedError

    def __aiter__(self) -> BaseSseStream:
        """
        返回异步迭代器（自身）

        :return: BaseSseStream 流对象
        """
        return self

    async def __anext__(self) -> SseEvent:
        """
        读取下一个 SSE 事件

        :return: SseEvent 事件对象
        :raises StopAsyncIteration: 流结束
        """
        raise NotImplementedError

    async def aclose(self) -> None:
        """
        关闭流并释放底层连接（幂等）
        """
        raise NotImplementedError

    async def __aenter__(self) -> BaseSseStream:
        """
        异步上下文入口

        :return: BaseSseStream 流对象
        """
        return self

    async def __aexit__(self, *args: Any) -> None:
        """
        异步上下文出口：关闭流

        :param args: Any 上下文异常信息（不使用）
        :return: None 无返回值
        """
        await self.aclose()
