"""
服务端 WebSocket / SSE 自有抽象单元测试

覆盖：
- WebSocketConnection 属性翻译为 ErisPulse 自有类型
- 后端断开异常统一翻译为 ErisPulse.WebSocketDisconnect
- 消息载荷模型 WSMessage 与 receive_message / iter_messages
- 关闭码常量 WebSocketCloseCode
- SseEmitter.request 为 HttpRequest 抽象
"""

from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect as NativeDisconnect
from starlette.websockets import WebSocketDisconnected as NativeDisconnected

from ErisPulse.Core import (
    ClientAddress,
    ConnectionState,
    HttpRequest,
    SseEmitter,
    WebSocketCloseCode,
    WebSocketConnection,
    WSMessage,
)
from ErisPulse.Core.Bases.errors import WebSocketDisconnect, WebSocketError
from ErisPulse.Core.Bases.http import HttpHeaders


class _FakeRaw:
    """模拟底层 WebSocket 对象"""

    def __init__(self):
        self.url = "ws://example.com/mod/ws?token=abc"
        self.base_url = "http://example.com/"
        self.headers = {"X-Test": "yes"}
        self.query_params = {"token": "abc"}
        self.path_params = {"room": "1"}
        self.cookies = {"sid": "s1"}
        self.client = SimpleNamespace(host="127.0.0.1", port=12345)
        self.state = {"shared": "v"}
        self.app = object()
        self.session = {"user": "u1"}
        self.auth = {"principal": "p1"}
        self.user = {"name": "bob"}
        self.accept_calls = []
        self.close_calls = []
        self.sends = []
        self.events = []

    async def accept(self, subprotocol=None, headers=None):
        self.accept_calls.append((subprotocol, headers))

    async def close(self, code=1000, reason=None):
        self.close_calls.append((code, reason))

    async def send_text(self, data):
        self.sends.append(("text", data))

    async def send_bytes(self, data):
        self.sends.append(("bytes", data))

    async def send_json(self, data, mode="text"):
        self.sends.append(("json", data, mode))

    async def receive(self):
        if not self.events:
            raise NativeDisconnect(1000, "eof")
        return self.events.pop(0)


class _TextRaw(_FakeRaw):
    def __init__(self, text_values):
        super().__init__()
        self._text_values = list(text_values)

    async def receive_text(self):
        item = self._text_values.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def receive_bytes(self):
        item = self._text_values.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def receive_json(self, mode="text"):
        item = self._text_values.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _FailingSendRaw(_FakeRaw):
    async def send_text(self, data):
        raise NativeDisconnected("Cannot call send once a close message has been sent.")


class TestOwnedTypesExports:
    def test_router_disconnect_is_owned_exception(self):
        import importlib

        core_router = importlib.import_module("ErisPulse.Core.router")

        assert core_router.WebSocketDisconnect is WebSocketDisconnect
        assert issubclass(core_router.WebSocketDisconnect, WebSocketError)

    def test_close_codes(self):
        assert int(WebSocketCloseCode.NORMAL) == 1000
        assert int(WebSocketCloseCode.POLICY_VIOLATION) == 1008
        assert int(WebSocketCloseCode.INTERNAL_ERROR) == 1011
        assert int(WebSocketCloseCode.GOING_AWAY) == 1001

    def test_ws_message_reason_default(self):
        msg = WSMessage(WSMessage.CLOSE, 1001)
        assert msg.reason is None
        msg2 = WSMessage(WSMessage.CLOSE, 1001, reason="bye")
        assert msg2.data == 1001
        assert msg2.reason == "bye"


class TestPropertiesTranslation:
    def test_properties_are_owned_values(self):
        raw = _FakeRaw()
        ws = WebSocketConnection(raw)

        assert ws.url == "ws://example.com/mod/ws?token=abc"
        assert isinstance(ws.url, str)
        assert ws.base_url == "http://example.com/"
        assert isinstance(ws.headers, HttpHeaders)
        assert ws.headers["x-test"] == "yes"
        assert ws.query_params == {"token": "abc"}
        assert isinstance(ws.query_params, dict)
        assert ws.path_params == {"room": "1"}
        assert ws.cookies == {"sid": "s1"}
        assert isinstance(ws.client, ClientAddress)
        assert ws.client.host == "127.0.0.1"
        assert ws.client.port == 12345
        assert ws.raw is raw
        assert ws.app is raw.app

    def test_state_is_owned_and_write_through(self):
        raw = _FakeRaw()
        ws = WebSocketConnection(raw)
        assert isinstance(ws.state, ConnectionState)
        assert ws.state["shared"] == "v"
        ws.state.user_id = "u-1"
        assert ws.state["user_id"] == "u-1"
        assert raw.state["user_id"] == "u-1"

    def test_state_none_fallback_is_owned(self):
        ws = WebSocketConnection(SimpleNamespace())
        assert isinstance(ws.state, ConnectionState)
        ws.state.k = 1
        assert ws.state["k"] == 1

    def test_middleware_values_delegate(self):
        raw = _FakeRaw()
        ws = WebSocketConnection(raw)
        assert ws.session == {"user": "u1"}
        assert ws.auth == {"principal": "p1"}
        assert ws.user == {"name": "bob"}


class TestDisconnectTranslation:
    async def test_receive_text_translates_native_disconnect(self):
        ws = WebSocketConnection(_TextRaw([NativeDisconnect(1001, "bye")]))
        with pytest.raises(WebSocketDisconnect) as exc_info:
            await ws.receive_text()
        err = exc_info.value
        assert not isinstance(err, NativeDisconnect)
        assert err.code == 1001
        assert err.reason == "bye"
        assert ws.closed is True
        assert ws.close_code == 1001
        assert ws.close_reason == "bye"

    async def test_receive_bytes_translates_native_disconnect(self):
        ws = WebSocketConnection(_TextRaw([NativeDisconnect(1006, "abnormal")]))
        with pytest.raises(WebSocketDisconnect) as exc_info:
            await ws.receive_bytes()
        assert exc_info.value.code == 1006
        assert exc_info.value.reason == "abnormal"

    async def test_receive_json_translates_native_disconnect(self):
        ws = WebSocketConnection(_TextRaw([NativeDisconnect(1011, "boom")]))
        with pytest.raises(WebSocketDisconnect) as exc_info:
            await ws.receive_json()
        assert exc_info.value.code == 1011
        assert exc_info.value.reason == "boom"

    async def test_repeated_receive_after_disconnect_raises_owned(self):
        ws = WebSocketConnection(_TextRaw([NativeDisconnect(1000, "normal")]))
        with pytest.raises(WebSocketDisconnect):
            await ws.receive_text()
        with pytest.raises(WebSocketDisconnect) as exc_info:
            await ws.receive_text()
        assert exc_info.value.code == 1000
        assert exc_info.value.reason == "normal"

    async def test_iter_text_stops_on_native_disconnect(self):
        ws = WebSocketConnection(
            _TextRaw(["a", NativeDisconnect(1000, "bye"), "never"])
        )
        assert [x async for x in ws.iter_text()] == ["a"]

    async def test_send_after_close_raises_owned_websocket_error(self):
        ws = WebSocketConnection(_FailingSendRaw())
        with pytest.raises(WebSocketError) as exc_info:
            await ws.send_text("x")
        assert not isinstance(exc_info.value, NativeDisconnected)


class TestOwnedOperations:
    async def test_send_methods_and_accept_and_close(self):
        raw = _FakeRaw()
        ws = WebSocketConnection(raw)

        await ws.accept(subprotocol="chat", headers=[(b"x-test", b"1")])
        await ws.send_text("hi")
        await ws.send_bytes(b"\x01")
        await ws.send_json({"a": 1})
        await ws.close(
            code=int(WebSocketCloseCode.POLICY_VIOLATION), reason="policy"
        )

        assert raw.accept_calls == [("chat", [(b"x-test", b"1")])]
        assert raw.sends == [("text", "hi"), ("bytes", b"\x01"), ("json", {"a": 1}, "text")]
        assert raw.close_calls == [(1008, "policy")]
        assert ws.closed is True
        assert ws.close_code == 1008
        assert ws.close_reason == "policy"

    async def test_receive_message_maps_payload_model(self):
        raw = _FakeRaw()
        raw.events = [
            {"type": "websocket.connect"},
            {"type": "websocket.receive", "text": "hello"},
            {"type": "websocket.receive", "bytes": b"\x01\x02"},
            {"type": "websocket.disconnect", "code": 1001, "reason": "bye"},
        ]
        ws = WebSocketConnection(raw)

        first = await ws.receive_message()
        assert first.type == WSMessage.TEXT
        assert first.data == "hello"

        remaining = [msg async for msg in ws.iter_messages()]
        assert len(remaining) == 1
        assert remaining[0].type == WSMessage.BINARY
        assert remaining[0].data == b"\x01\x02"

        # iter_messages 在 CLOSE 处停止但连接状态已记录
        assert ws.closed is True
        assert ws.close_code == 1001
        assert ws.close_reason == "bye"

    async def test_receive_message_returns_close_event(self):
        raw = _FakeRaw()
        raw.events = [
            {"type": "websocket.disconnect", "code": 1000, "reason": "done"}
        ]
        ws = WebSocketConnection(raw)
        msg = await ws.receive_message()
        assert msg.type == WSMessage.CLOSE
        assert msg.data == 1000
        assert msg.reason == "done"

    async def test_receive_message_after_disconnect_raises_owned(self):
        raw = _FakeRaw()
        raw.events = [
            {"type": "websocket.disconnect", "code": 1000, "reason": "done"}
        ]
        ws = WebSocketConnection(raw)
        await ws.receive_message()
        with pytest.raises(WebSocketDisconnect) as exc_info:
            await ws.receive_message()
        assert exc_info.value.code == 1000
        assert exc_info.value.reason == "done"


class TestSseEmitterAbstraction:
    async def test_request_is_wrapped_as_http_request(self):
        sent = []
        closed = []

        async def on_send(payload):
            sent.append(payload)

        async def on_close():
            closed.append(True)

        fake_request = SimpleNamespace(
            query_params={"token": "abc"},
            headers={"X-Test": "1"},
        )
        sse = SseEmitter(
            on_send=on_send,
            on_close=on_close,
            request=fake_request,
        )
        assert isinstance(sse.request, HttpRequest)
        assert sse.request.query_params.get("token") == "abc"

        await sse.send({"ok": True}, event="update", id="e1")
        await sse.close()
        assert any("event: update" in p for p in sent)
        assert sse.closed is True
        assert closed == [True]

    def test_request_none_and_http_request_passthrough(self):
        async def on_send(payload):
            pass

        sse_none = SseEmitter(on_send=on_send)
        assert sse_none.request is None

        req = HttpRequest(SimpleNamespace(query_params={}, headers={}))
        sse_req = SseEmitter(on_send=on_send, request=req)
        assert sse_req.request is req

    async def test_send_after_close_raises_runtime_error(self):
        async def on_send(payload):
            pass

        sse = SseEmitter(on_send=on_send)
        await sse.close()
        with pytest.raises(RuntimeError):
            await sse.send("x")

    def test_root_exports_owned_ws_types(self):
        import ErisPulse

        assert ErisPulse.WebSocketCloseCode is WebSocketCloseCode
        assert ErisPulse.ClientAddress is ClientAddress
        assert ErisPulse.ConnectionState is ConnectionState
        assert ErisPulse.WebSocketDisconnect is WebSocketDisconnect
        for name in ("WebSocketCloseCode", "ClientAddress", "ConnectionState"):
            assert name in ErisPulse.__all__
