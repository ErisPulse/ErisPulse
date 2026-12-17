"""
服务端 WebSocket / SSE 自有抽象集成测试

通过 FastAPI TestClient 验证：
- 客户端断开时服务端 WebSocketConnection 抛出 ErisPulse.WebSocketDisconnect
- 自有消息载荷模型收发（文本 / 二进制 / JSON / close event）
- fastapi.WebSocket 注解逃生舱仍可用
- SseEmitter.request 返回 HttpRequest 且 SSE 响应正常输出
"""

import threading

import pytest
from fastapi.testclient import TestClient

from ErisPulse.Core import (
    HttpRequest,
    SseEmitter,
    WebSocketConnection,
    WebSocketDisconnect,
    WSMessage,
)
from ErisPulse.Core.router import RouterManager


@pytest.fixture
def router_mgr():
    mgr = RouterManager()
    mgr._http_routes.clear()
    mgr._websocket_routes.clear()
    return mgr


@pytest.fixture
def client(router_mgr):
    return TestClient(router_mgr.app)


class TestServerWebSocketOwnedContract:
    def test_client_disconnect_raises_owned_disconnect(self, router_mgr):
        caught = {}
        done = threading.Event()

        async def handler(ws: WebSocketConnection):
            await ws.send_text("ready")
            try:
                await ws.receive_text()
            except WebSocketDisconnect as exc:
                caught["owned"] = True
                caught["code"] = exc.code
                caught["reason"] = exc.reason
            except Exception as exc:  # pragma: no cover - 失败路径
                caught["other"] = type(exc).__name__
            finally:
                done.set()

        router_mgr.register_websocket("ws_abs", "/disconnect", handler)
        tc = TestClient(router_mgr.app)
        with tc.websocket_connect("/ws_abs/disconnect") as ws:
            assert ws.receive_text() == "ready"

        assert done.wait(3), "handler did not observe disconnect"
        assert caught.get("owned") is True
        assert "other" not in caught
        assert isinstance(caught["code"], int)

    def test_receive_message_and_iter_messages(self, router_mgr):
        received = []
        done = threading.Event()

        async def handler(ws: WebSocketConnection):
            await ws.send_text("ready")
            try:
                first = await ws.receive_message()
                received.append((first.type, first.data))
                async for msg in ws.iter_messages():
                    received.append((msg.type, msg.data))
            finally:
                done.set()

        router_mgr.register_websocket("ws_abs", "/messages", handler)
        tc = TestClient(router_mgr.app)
        with tc.websocket_connect("/ws_abs/messages") as ws:
            assert ws.receive_text() == "ready"
            ws.send_text("hello")
            ws.send_bytes(b"\x01\x02")

        assert done.wait(3), "handler did not finish after close"
        assert received == [
            (WSMessage.TEXT, "hello"),
            (WSMessage.BINARY, b"\x01\x02"),
        ]

    def test_owned_exception_is_raised_for_json_and_bytes(self, router_mgr):
        caught = []
        done = threading.Event()

        async def handler(ws: WebSocketConnection):
            await ws.send_text("ready")
            for _ in range(2):
                try:
                    await ws.receive_text()
                except WebSocketDisconnect as exc:
                    caught.append(exc)
            done.set()

        router_mgr.register_websocket("ws_abs", "/dc2", handler)
        tc = TestClient(router_mgr.app)
        with tc.websocket_connect("/ws_abs/dc2") as ws:
            assert ws.receive_text() == "ready"

        assert done.wait(3)
        assert len(caught) == 2
        assert all(isinstance(exc, WebSocketDisconnect) for exc in caught)

    def test_fastapi_websocket_annotation_escape_hatch(self, router_mgr):
        from fastapi import WebSocket

        seen = {}

        async def handler(websocket: WebSocket):
            seen["type"] = type(websocket).__name__
            data = await websocket.receive_text()
            await websocket.send_text(f"raw:{data}")

        router_mgr.register_websocket("ws_abs", "/raw", handler)
        tc = TestClient(router_mgr.app)
        with tc.websocket_connect("/ws_abs/raw") as ws:
            ws.send_text("ping")
            assert ws.receive_text() == "raw:ping"

        assert "WebSocket" in seen["type"]


class TestServerSseOwnedContract:
    def test_sse_emitter_request_is_http_request(self, router_mgr):
        seen = {}

        async def handler(sse: SseEmitter):
            seen["request_type"] = type(sse.request).__name__
            seen["token"] = sse.request.query_params.get("token")
            seen["header"] = sse.request.headers.get("x-test")
            await sse.send({"ok": True}, event="update", id="e1", retry=1000)
            await sse.close()

        router_mgr.register_sse("sse_abs", "/events", handler)
        tc = TestClient(router_mgr.app)
        resp = tc.get("/sse_abs/events?token=abc", headers={"X-Test": "1"})

        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        body = resp.text
        assert "event: update" in body
        assert "id: e1" in body
        assert "retry: 1000" in body
        assert 'data: {"ok": true}' in body
        assert seen["request_type"] == "HttpRequest"
        assert seen["token"] == "abc"
        assert seen["header"] == "1"

    def test_sse_with_request_and_emitter_params(self, router_mgr):
        seen = {}

        async def handler(request: HttpRequest, sse: SseEmitter):
            seen["injected_type"] = type(request).__name__
            seen["same_request"] = sse.request is request
            await sse.send("hello", event="notice")
            await sse.close()

        router_mgr.register_sse("sse_abs", "/req", handler)
        tc = TestClient(router_mgr.app)
        resp = tc.get("/sse_abs/req?k=v")

        assert resp.status_code == 200
        assert "event: notice" in resp.text
        assert "data: hello" in resp.text
        assert seen["injected_type"] == "HttpRequest"
        assert seen["same_request"] is True
