# `ErisPulse.Core.Bases.sse` 模块

---

## 模块概述


ErisPulse SSE 客户端抽象

提供后端无关的 SSE (Server-Sent Events) 事件模型、增量解析器与流抽象：
- ``SseEvent``：统一事件模型（event / data / id / retry）
- ``SseParser``：text/event-stream 增量解析（跨 chunk 行重组、多行 data 拼接、
  注释与心跳行忽略、UTF-8 增量解码、空行分帧）
- ``BaseSseStream``：异步上下文管理器与异步迭代器契约

> **提示**
> 1. 通过 ``sdk.client.sse(url)`` 获取客户端 SSE 流
> 2. 事件数据为 UTF-8 文本；多行 ``data:`` 以换行符拼接
> 3. ``last_event_id`` 记录流上最后出现的有效事件 ID，可用于断线重连的
> ``Last-Event-ID`` 请求头

---

## 类列表


### `class SseEvent`

SSE 事件模型

不依赖底层 HTTP 库的事件类型。``event`` 默认值为 SSE 协议的 ``message``。

**示例**:

```python
event = SseEvent("update", "hello", id="7", retry=1500)
event.event, event.data, event.id, event.retry
('update', 'hello', '7', 1500)
```


### `class SseParser`

text/event-stream 增量解析器

接受任意切分的字节块或文本块，按行重组并输出完整事件：

> **提示**
> 1. 支持 LF / CRLF / CR 行尾，跨 chunk 的 CRLF 拆分在下一块继续识别
> 2. 注释行（以 ``:`` 开头）与未知字段忽略
> 3. ``data:`` 多行以 ``\n`` 拼接；空行触发事件分发，无 data 的块不分发
> 4. ``id:`` 记录最近有效事件 ID（含 NUL 字符的值忽略）
> 5. ``retry:`` 仅接受 ASCII 数字，非法值忽略
> 6. 字节输入按 UTF-8 增量解码，跨 chunk 的多字节字符可正确还原

**示例**:

```python
parser = SseParser()
parser.feed(b"event: update\ndata: hello\n\n")
[SseEvent(event='update', data='hello', id=None, retry=None)]
```


#### 方法列表


##### `last_event_id -> str | None`（property）

流上最近一次有效 ``id:`` 字段值

**返回值** (`str | None`): 事件 ID

---


##### `feed(chunk: bytes | bytearray | str) -> list[SseEvent]`

传入一块数据并返回本次解析完成的事件列表

- **chunk** (`bytes | bytearray | str`): 增量数据块

**返回值** (`list[SseEvent]`): 本次分发的事件列表

---


##### `flush() -> list[SseEvent]`

结束输入：刷新解码器与尾行缓冲，不补发缺少空行终止的未完成事件

**返回值** (`list[SseEvent]`): 尾部补全行触发的事件列表

---


### `class BaseSseStream(AsyncIterator[SseEvent])`

SSE 客户端流抽象基类

同时实现异步上下文管理器与异步迭代器协议，单次迭代按顺序产出
:class:`SseEvent`。具体实现由 Core.client.ClientSseStream 提供。

**示例**:

```python
async with sdk.client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
```


#### 方法列表


##### `closed -> bool`（property）

流是否已关闭

**返回值** (`bool`): 是否已关闭

---


##### `last_event_id -> str | None`（property）

已接收事件的最近有效事件 ID

**返回值** (`str | None`): 事件 ID

---


##### `__aiter__() -> BaseSseStream`

返回异步迭代器（自身）

**返回值** (`BaseSseStream`): 流对象

---


##### `async __anext__() -> SseEvent`

读取下一个 SSE 事件

**返回值** (`SseEvent`): 事件对象

**异常**: `StopAsyncIteration` - 流结束

---


##### `async aclose() -> None`

关闭流并释放底层连接（幂等）

---


##### `async __aenter__() -> BaseSseStream`

异步上下文入口

**返回值** (`BaseSseStream`): 流对象

---


##### `async __aexit__(*args: Any) -> None`

异步上下文出口：关闭流

- **args** (`Any`): 上下文异常信息（不使用）

**返回值**: None 无返回值

---

