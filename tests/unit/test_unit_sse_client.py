"""
SSE 客户端抽象单元测试

覆盖 Core.Bases.sse 的 SseEvent / SseParser / BaseSseStream 与
Core.client 的 ClientSseStream / Client.sse：
- 解析边界：多行 data、跨 chunk 拆分、UTF-8 多字节拆分、注释/心跳行、
  空行分帧、event/id/retry 字段、CRLF/CR 行尾
- 异步上下文/迭代器生命周期、Last-Event-ID、错误映射、取消与关闭清理

全部使用离线假传输层，不发起真实网络请求。
"""

import asyncio

import pytest

from ErisPulse.Core.Bases.errors import (
    ClientConnectionError,
    ClientError,
    ClientTimeoutError,
    HTTPStatusError,
)
from ErisPulse.Core.Bases.http import HttpHeaders
from ErisPulse.Core.Bases.sse import BaseSseStream, SseEvent, SseParser
from ErisPulse.Core.client import Client, ClientSseStream


class TestSseEvent:
    def test_fields_and_defaults(self):
        event = SseEvent("update", "payload", "7", 1500)
        assert event.event == "update"
        assert event.data == "payload"
        assert event.id == "7"
        assert event.retry == 1500

        default = SseEvent()
        assert default.event == "message"
        assert default.data == ""
        assert default.id is None
        assert default.retry is None


class TestSseParser:
    def test_multiline_data_and_utf8_split_across_chunks(self):
        parser = SseParser()
        raw = "event: update\nid: 7\nretry: 1500\ndata: 你好\ndata: world\n\n".encode()
        events = []
        for index in range(0, len(raw), 3):
            events.extend(parser.feed(raw[index : index + 3]))
        assert events == [SseEvent("update", "你好\nworld", "7", 1500)]
        assert parser.last_event_id == "7"

    def test_comment_and_heartbeat_lines_are_ignored(self):
        parser = SseParser()
        events = parser.feed(b": ping\n: keepalive\n\ndata: hello\n\n")
        assert [e.data for e in events] == ["hello"]

    def test_blank_line_frames_events_and_resets_frame_fields(self):
        parser = SseParser()
        events = parser.feed(
            b"event: a\ndata: 1\nid: 10\nretry: 500\n\n"
            b"data: 2\n\ndata: 3\n\n"
        )
        assert events == [
            SseEvent("a", "1", "10", 500),
            SseEvent("message", "2", None, None),
            SseEvent("message", "3", None, None),
        ]
        assert parser.last_event_id == "10"

    def test_incomplete_event_without_blank_line_not_dispatched(self):
        parser = SseParser()
        assert parser.feed(b"data: pending\n") == []
        assert parser.flush() == []

    def test_field_value_parsing_rules(self):
        parser = SseParser()
        events = parser.feed(
            b"data:no-space\ndata:  two-spaces\ndata: colon:inside\n\n"
        )
        assert events == [SseEvent("message", "no-space\n two-spaces\ncolon:inside")]

    def test_empty_data_field_dispatches_empty_string(self):
        parser = SseParser()
        events = parser.feed(b"data:\n\n")
        assert events == [SseEvent("message", "")]

    def test_invalid_retry_and_nul_id_are_ignored(self):
        parser = SseParser()
        parser.feed(b"id: keep\n\n")
        events = parser.feed(b"id: bad\x00id\ndata: x\n\n")
        assert events[0].id is None
        assert parser.last_event_id == "keep"

        events = parser.feed(b"retry: abc\ndata: y\n\n")
        assert events[0].retry is None
        events = parser.feed(b"retry: 250\ndata: z\n\n")
        assert events[0].retry == 250

    def test_crlf_and_cr_line_endings_with_split_boundary(self):
        parser = SseParser()
        events = []
        chunks = [b"data: a\r", b"\ndata: b\r\rdata: c\n\n"]
        for chunk in chunks:
            events.extend(parser.feed(chunk))
        assert events == [SseEvent("message", "a\nb"), SseEvent("message", "c")]


class _FakeTransport:
    def __init__(
        self,
        chunks=(),
        *,
        status=200,
        reason="OK",
        headers=None,
        error=None,
    ):
        self._chunks = list(chunks)
        self.status = status
        self.reason = reason
        self.headers = HttpHeaders(headers or {"Content-Type": "text/event-stream"})
        self._error = error
        self.closed = False
        self.iterated = False

    async def iter_bytes(self):
        self.iterated = True
        for chunk in self._chunks:
            await asyncio.sleep(0)
            yield chunk
        if self._error is not None:
            await asyncio.sleep(0)
            raise self._error


class _FakeTransportCM:
    def __init__(self, transport):
        self.transport = transport
        self.entered = False
        self.exited = False

    async def __aenter__(self):
        self.entered = True
        return self.transport

    async def __aexit__(self, *args):
        self.exited = True
        self.transport.closed = True
        return False


def _install_transport(monkeypatch, client, cm, captured=None):
    def fake_open(url, **kwargs):
        if captured is not None:
            captured["url"] = url
            captured.update(kwargs)
        return cm

    monkeypatch.setattr(client, "_open_sse_transport", fake_open)


class TestClientSseStream:
    async def test_async_context_manager_iterates_owned_events(self, monkeypatch):
        client = Client()
        transport = _FakeTransport(
            [b"id: 1\nevent: update\ndata: hello\n\n", b"data: world\n\n"]
        )
        cm = _FakeTransportCM(transport)
        captured = {}
        _install_transport(monkeypatch, client, cm, captured)

        stream = client.sse(
            "https://example.com/events",
            last_event_id="0",
            headers={"X-Test": "1"},
        )
        assert isinstance(stream, ClientSseStream)
        assert isinstance(stream, BaseSseStream)

        async with stream as entered:
            assert entered is stream
            events = [event async for event in stream]

        assert events == [
            SseEvent("update", "hello", "1", None),
            SseEvent("message", "world", None, None),
        ]
        assert stream.closed is True
        assert stream.last_event_id == "1"
        assert cm.entered is True
        assert cm.exited is True
        assert captured["url"] == "https://example.com/events"
        assert captured["headers"]["Last-Event-ID"] == "0"
        assert captured["headers"]["X-Test"] == "1"

    async def test_existing_last_event_id_header_not_duplicated(self, monkeypatch):
        client = Client()
        transport = _FakeTransport([b"data: x\n\n"])
        cm = _FakeTransportCM(transport)
        captured = {}
        _install_transport(monkeypatch, client, cm, captured)

        async with client.sse(
            "https://example.com/events",
            headers={"last-event-id": "existing"},
            last_event_id="new",
        ) as stream:
            async for _ in stream:
                pass

        headers = captured["headers"]
        assert headers["last-event-id"] == "existing"
        assert "Last-Event-ID" not in headers

    async def test_http_error_status_maps_to_http_status_error(self, monkeypatch):
        client = Client()
        transport = _FakeTransport([], status=404, reason="Not Found")
        cm = _FakeTransportCM(transport)
        _install_transport(monkeypatch, client, cm)

        with pytest.raises(HTTPStatusError) as excinfo:
            async with client.sse("https://example.com/missing") as stream:
                async for _ in stream:
                    pass
        err = excinfo.value
        assert isinstance(err, ClientError)
        assert err.status == 404
        assert err.url == "https://example.com/missing"
        assert cm.exited is True

    async def test_transport_disconnect_maps_to_client_connection_error(
        self, monkeypatch
    ):
        client = Client()
        transport = _FakeTransport(
            [b"data: first\n\n"], error=ConnectionResetError("peer reset")
        )
        cm = _FakeTransportCM(transport)
        _install_transport(monkeypatch, client, cm)

        seen = []
        with pytest.raises(ClientConnectionError) as excinfo:
            async with client.sse("https://example.com/events") as stream:
                async for event in stream:
                    seen.append(event)
        assert [e.data for e in seen] == ["first"]
        assert excinfo.value.url == "https://example.com/events"
        assert cm.exited is True

    async def test_transport_timeout_maps_to_client_timeout_error(self, monkeypatch):
        client = Client()
        transport = _FakeTransport([], error=TimeoutError("read timeout"))
        cm = _FakeTransportCM(transport)
        _install_transport(monkeypatch, client, cm)

        with pytest.raises(ClientTimeoutError) as excinfo:
            async with client.sse("https://example.com/events") as stream:
                async for _ in stream:
                    pass
        assert excinfo.value.url == "https://example.com/events"

    async def test_early_break_in_context_closes_transport(self, monkeypatch):
        client = Client()
        transport = _FakeTransport([b"data: one\n\ndata: two\n\n"])
        cm = _FakeTransportCM(transport)
        _install_transport(monkeypatch, client, cm)

        async with client.sse("https://example.com/events") as stream:
            first = await stream.__anext__()
            assert first.data == "one"
        assert cm.exited is True
        assert stream.closed is True

    async def test_cancellation_closes_transport(self, monkeypatch):
        client = Client()
        started = asyncio.Event()
        release = asyncio.Event()

        class _SlowTransport(_FakeTransport):
            async def iter_bytes(self):
                yield b"data: first\n\n"
                started.set()
                await release.wait()

        transport = _SlowTransport([])
        cm = _FakeTransportCM(transport)
        _install_transport(monkeypatch, client, cm)

        async def consume():
            async with client.sse("https://example.com/events") as stream:
                async for _ in stream:
                    pass

        task = asyncio.create_task(consume())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert cm.exited is True

    async def test_aclose_is_idempotent(self, monkeypatch):
        client = Client()
        transport = _FakeTransport([b"data: one\n\n"])
        cm = _FakeTransportCM(transport)
        _install_transport(monkeypatch, client, cm)

        stream = client.sse("https://example.com/events")
        await stream.aclose()
        await stream.aclose()
        assert stream.closed is True

    async def test_id_only_frame_updates_last_event_id(self, monkeypatch):
        client = Client()
        transport = _FakeTransport([b"id: 9\n\n", b"data: next\n\n"])
        cm = _FakeTransportCM(transport)
        _install_transport(monkeypatch, client, cm)

        async with client.sse("https://example.com/events") as stream:
            events = [event async for event in stream]
        assert events == [SseEvent("message", "next", None, None)]
        assert stream.last_event_id == "9"

    def test_base_stream_contract_methods(self):
        stream = BaseSseStream()
        assert stream.__aiter__() is stream
        with pytest.raises(NotImplementedError):
            stream.closed  # type: ignore[attr-defined]


class TestSseThroughStreamTransport:
    """SSE 经真实流式传输建立连接（假会话，不触网）"""

    @pytest.mark.asyncio
    async def test_events_parsed_and_connection_closed(self, monkeypatch):
        captured = {}

        class _Content:
            async def iter_any(self):
                yield b"data: a\n\nda"
                yield b"ta: b\n\n"

        class _Response:
            status = 200
            reason = "OK"
            headers = {"Content-Type": "text/event-stream"}
            content = _Content()

        class _Context:
            exited = False

            async def __aenter__(self):
                return _Response()

            async def __aexit__(self, *args):
                _Context.exited = True
                return False

        class _Session:
            def request(self, method, url, **kwargs):
                captured.update({"method": method, "url": url, **kwargs})
                return _Context()

        async def _session():
            return _Session()

        client = Client()
        monkeypatch.setattr(client, "_get_http_session", _session)

        events = []
        async with client.sse(
            "http://example.com/events", params={"since": "1"}, timeout=5.0
        ) as stream:
            async for event in stream:
                events.append(event.data)

        assert events == ["a", "b"]
        assert _Context.exited is True
        assert captured["method"] == "GET"
        assert captured["url"] == "http://example.com/events"
        assert captured["params"] == {"since": "1"}
        assert captured["timeout"].total == 5.0
