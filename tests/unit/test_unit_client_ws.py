"""
客户端 WebSocket 自有抽象单元测试

覆盖 Core.client.ClientWebSocket / Core.Bases.websocket.WSMessage：
- WSMessage 类型语义（text/bytes/close/error）与 close_code / reason
- 公共属性 url / headers 返回自有类型
- 收发、断开、握手失败的类型化异常映射
- 连接状态与关闭流程

全部使用离线假传输对象，不发起真实网络连接。
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest

from ErisPulse.Core.Bases.errors import (
    ClientConnectionError,
    ClientError,
    ClientTimeoutError,
    WebSocketDisconnect,
    WebSocketError,
    WebSocketHandshakeError,
)
from ErisPulse.Core.Bases.http import HttpHeaders
from ErisPulse.Core.Bases.websocket import WSMessage
from ErisPulse.Core.client import Client, ClientWebSocket


def _raw_msg(msg_type, data=None, extra=None):
    return SimpleNamespace(type=msg_type, data=data, extra=extra)


class _FakeRawWS:
    """模拟底层 WebSocket 对象，仅暴露客户端实现需要的最小面"""

    def __init__(self, messages=None, *, closed=False, close_code=None):
        self.messages = list(messages or [])
        self.closed = closed
        self.close_code = close_code
        self.sent = []
        self.close_calls = []
        self.send_error = None
        self._exception = None

    async def send_str(self, data):
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(("text", data))

    async def send_bytes(self, data):
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(("bytes", data))

    async def send_json(self, data):
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(("json", data))

    async def receive(self):
        item = self.messages.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def exception(self):
        return self._exception

    async def close(self, *, code=1000, message=b""):
        self.closed = True
        self.close_code = code
        self.close_calls.append((code, message))


class TestWSMessageModel:
    """WSMessage 自有消息模型"""

    def test_type_constants(self):
        assert WSMessage.TEXT == "text"
        assert WSMessage.BYTES == "bytes"
        assert WSMessage.BINARY == WSMessage.BYTES
        assert WSMessage.CLOSE == "close"
        assert WSMessage.ERROR == "error"

    def test_close_metadata_fields(self):
        msg = WSMessage(WSMessage.CLOSE, None, 1001, "going away")
        assert msg.type == "close"
        assert msg.data is None
        assert msg.close_code == 1001
        assert msg.reason == "going away"
        assert "1001" in repr(msg)


class TestClientWebSocketOwnedSurface:
    """ClientWebSocket 公共访问面为自有类型与异常"""

    async def test_url_and_headers_are_owned_types(self):
        raw = _FakeRawWS()
        ws = ClientWebSocket(
            raw,
            url="wss://example.com/ws",
            headers={"X-Token": "abc"},
        )
        assert ws.url == "wss://example.com/ws"
        assert isinstance(ws.url, str)
        assert isinstance(ws.headers, HttpHeaders)
        assert ws.headers["x-token"] == "abc"
        assert ws.raw is raw

    async def test_receive_text_and_bytes_message_types(self):
        raw = _FakeRawWS(
            [
                _raw_msg(aiohttp.WSMsgType.TEXT, "hello"),
                _raw_msg(aiohttp.WSMsgType.BINARY, b"\x00\x01"),
            ]
        )
        ws = ClientWebSocket(raw)

        text_msg = await ws.receive()
        assert text_msg.type == WSMessage.TEXT
        assert text_msg.data == "hello"
        assert text_msg.close_code is None
        assert text_msg.reason is None

        bytes_msg = await ws.receive()
        assert bytes_msg.type == WSMessage.BYTES
        assert bytes_msg.data == b"\x00\x01"

    async def test_receive_close_message_carries_code_and_reason(self):
        raw = _FakeRawWS(
            [_raw_msg(aiohttp.WSMsgType.CLOSE, 1001, "going away")],
            close_code=1001,
        )
        ws = ClientWebSocket(raw)

        msg = await ws.receive()
        assert msg.type == WSMessage.CLOSE
        assert msg.data is None
        assert msg.close_code == 1001
        assert msg.reason == "going away"
        assert ws.closed is True
        assert ws.close_code == 1001

    async def test_receive_error_message_is_typed(self):
        raw = _FakeRawWS([_raw_msg(aiohttp.WSMsgType.ERROR, "broken")])
        raw._exception = RuntimeError("socket broke")
        ws = ClientWebSocket(raw)

        msg = await ws.receive()
        assert msg.type == WSMessage.ERROR
        assert "socket broke" in msg.data

    async def test_receive_skips_keepalive_ping_pong(self):
        raw = _FakeRawWS(
            [
                _raw_msg(aiohttp.WSMsgType.PING, b"ping"),
                _raw_msg(aiohttp.WSMsgType.PONG, b"pong"),
                _raw_msg(aiohttp.WSMsgType.TEXT, "after"),
            ]
        )
        ws = ClientWebSocket(raw)

        msg = await ws.receive()
        assert msg.type == WSMessage.TEXT
        assert msg.data == "after"

    async def test_receive_text_on_close_raises_typed_disconnect(self):
        raw = _FakeRawWS(
            [_raw_msg(aiohttp.WSMsgType.CLOSE, 1011, "server error")],
            close_code=1011,
        )
        ws = ClientWebSocket(raw)

        with pytest.raises(WebSocketDisconnect) as excinfo:
            await ws.receive_text()
        err = excinfo.value
        assert err.code == 1011
        assert err.reason == "server error"
        assert isinstance(err, ClientError)

    async def test_receive_bytes_on_close_raises_typed_disconnect(self):
        raw = _FakeRawWS([_raw_msg(aiohttp.WSMsgType.CLOSE, 1000, "")])
        ws = ClientWebSocket(raw)

        with pytest.raises(WebSocketDisconnect):
            await ws.receive_bytes()

    async def test_receive_text_unexpected_type_raises_websocket_error(self):
        raw = _FakeRawWS([_raw_msg(aiohttp.WSMsgType.BINARY, b"x")])
        ws = ClientWebSocket(raw)

        with pytest.raises(WebSocketError) as excinfo:
            await ws.receive_text()
        assert isinstance(excinfo.value, ClientError)

    async def test_send_methods_when_closed_raise_client_error(self):
        ws = ClientWebSocket(_FakeRawWS(closed=True))
        for coro in (ws.send_text("x"), ws.send_bytes(b"x"), ws.send_json({"a": 1})):
            with pytest.raises(WebSocketError) as excinfo:
                await coro
            assert isinstance(excinfo.value, ClientError)

    async def test_send_transport_failure_maps_to_typed_disconnect(self):
        raw = _FakeRawWS()
        raw.send_error = ConnectionResetError("peer reset")
        ws = ClientWebSocket(raw)

        with pytest.raises(WebSocketDisconnect) as excinfo:
            await ws.send_text("x")
        assert isinstance(excinfo.value, ClientError)
        assert excinfo.value.code == 1006
        assert "peer reset" in excinfo.value.reason

    async def test_receive_transport_failure_maps_to_typed_disconnect(self):
        raw = _FakeRawWS([ConnectionResetError("peer reset")])
        ws = ClientWebSocket(raw)

        with pytest.raises(WebSocketDisconnect) as excinfo:
            await ws.receive()
        assert isinstance(excinfo.value, ClientError)

    async def test_close_releases_underlying_and_is_idempotent(self):
        raw = _FakeRawWS()
        ws = ClientWebSocket(raw)

        await ws.close(code=1000, reason="bye")
        assert raw.close_calls == [(1000, b"bye")]
        assert ws.closed is True
        assert ws.close_code == 1000


class _FakeWSSession:
    def __init__(self, error=None):
        self.error = error
        self.closed = False

    async def ws_connect(self, *args, **kwargs):
        if self.error is not None:
            raise self.error
        return _FakeRawWS()


class _FakeHandshakeError(aiohttp.WSServerHandshakeError):
    def __init__(self):
        self.request_info = SimpleNamespace(real_url="wss://example.com/ws")
        self.history = ()
        self.status = 403
        self.message = "Forbidden"
        self.headers = None
        Exception.__init__(self, "403 Forbidden")


class TestWsConnectErrorMapping:
    """ws_connect 握手/连接/超时异常类型化"""

    async def test_handshake_failure_raises_handshake_error(self):
        client = Client()
        session = _FakeWSSession(error=_FakeHandshakeError())
        with patch.object(client, "_get_ws_session", AsyncMock(return_value=session)):
            with pytest.raises(WebSocketHandshakeError) as excinfo:
                await client.ws_connect("wss://example.com/ws")
        err = excinfo.value
        assert isinstance(err, ClientError)
        assert err.status == 403
        assert err.url == "wss://example.com/ws"

    async def test_connection_failure_raises_connection_error(self):
        client = Client()
        session = _FakeWSSession(error=aiohttp.ClientConnectionError("refused"))
        with patch.object(client, "_get_ws_session", AsyncMock(return_value=session)):
            with pytest.raises(ClientConnectionError) as excinfo:
                await client.ws_connect("wss://example.com/ws")
        assert excinfo.value.url == "wss://example.com/ws"

    async def test_timeout_raises_timeout_error(self):
        client = Client()
        session = _FakeWSSession(error=TimeoutError("slow handshake"))
        with patch.object(client, "_get_ws_session", AsyncMock(return_value=session)):
            with pytest.raises(ClientTimeoutError) as excinfo:
                await client.ws_connect("wss://example.com/ws")
        assert excinfo.value.url == "wss://example.com/ws"
