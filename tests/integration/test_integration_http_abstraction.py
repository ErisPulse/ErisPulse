"""
HTTP 响应抽象集成测试

通过 FastAPI TestClient 验证处理器直接返回自有响应类、元组智能落型、
原生 FastAPI Response 逃生舱透传与 respond() 的端到端行为。
"""

from pathlib import Path

import pytest
from fastapi.responses import JSONResponse as NativeJSONResponse
from fastapi.testclient import TestClient

from ErisPulse.Core.Bases.http import (
    FileResponse,
    HtmlResponse,
    JsonResponse,
    RedirectResponse,
    StreamResponse,
    TextResponse,
)
from ErisPulse.Core.router import RouterManager


@pytest.fixture
def router_mgr():
    return RouterManager()


@pytest.fixture
def client(router_mgr):
    return TestClient(router_mgr.app)


class TestOwnedResponsesEndToEnd:
    """处理器直接返回自有响应类"""

    def test_json_response(self, router_mgr, client):
        async def handler():
            return JsonResponse({"ok": True}, status_code=201, headers={"X-Json": "1"})

        router_mgr.register_http_route("http_abs", "/json", handler, methods=["GET"])
        resp = client.get("/http_abs/json")
        assert resp.status_code == 201
        assert resp.json() == {"ok": True}
        assert resp.headers["x-json"] == "1"
        assert resp.headers["content-type"].startswith("application/json")

    def test_text_response(self, router_mgr, client):
        async def handler():
            return TextResponse("plain text", status_code=202, headers={"X-Text": "1"})

        router_mgr.register_http_route("http_abs", "/text", handler, methods=["GET"])
        resp = client.get("/http_abs/text")
        assert resp.status_code == 202
        assert resp.text == "plain text"
        assert resp.headers["x-text"] == "1"
        assert resp.headers["content-type"].startswith("text/plain")

    def test_html_response(self, router_mgr, client):
        async def handler():
            return HtmlResponse("<h1>Hello</h1>", headers={"X-Html": "1"})

        router_mgr.register_http_route("http_abs", "/html", handler, methods=["GET"])
        resp = client.get("/http_abs/html")
        assert resp.status_code == 200
        assert resp.text == "<h1>Hello</h1>"
        assert resp.headers["x-html"] == "1"
        assert resp.headers["content-type"].startswith("text/html")

    def test_redirect_response(self, router_mgr, client):
        async def handler():
            return RedirectResponse("/target", status_code=302, headers={"X-Redirect": "1"})

        router_mgr.register_http_route("http_abs", "/redirect", handler, methods=["GET"])
        resp = client.get("/http_abs/redirect", follow_redirects=False)
        assert resp.status_code == 302
        assert resp.headers["location"] == "/target"
        assert resp.headers["x-redirect"] == "1"

    def test_file_response(self, router_mgr, client, tmp_path: Path):
        target = tmp_path / "doc.txt"
        target.write_bytes(b"file-content")

        async def handler():
            return FileResponse(
                str(target),
                media_type="text/plain",
                filename="doc.txt",
                headers={"X-File": "1"},
            )

        router_mgr.register_http_route("http_abs", "/file", handler, methods=["GET"])
        resp = client.get("/http_abs/file")
        assert resp.status_code == 200
        assert resp.content == b"file-content"
        assert resp.headers["x-file"] == "1"
        assert resp.headers["content-type"].startswith("text/plain")
        assert "doc.txt" in resp.headers["content-disposition"]

    def test_stream_response_sync(self, router_mgr, client):
        async def handler():
            return StreamResponse(
                [b"sync-", b"stream"],
                media_type="application/octet-stream",
                status_code=206,
                headers={"X-Stream": "1"},
            )

        router_mgr.register_http_route("http_abs", "/stream", handler, methods=["GET"])
        resp = client.get("/http_abs/stream")
        assert resp.status_code == 206
        assert resp.content == b"sync-stream"
        assert resp.headers["x-stream"] == "1"
        assert resp.headers["content-type"].startswith("application/octet-stream")

    def test_stream_response_async(self, router_mgr, client):
        async def handler():
            async def gen():
                yield b"async-"
                yield b"stream"

            return StreamResponse(
                gen(),
                media_type="text/plain",
                status_code=200,
                headers={"X-Async-Stream": "1"},
            )

        router_mgr.register_http_route("http_abs", "/astream", handler, methods=["GET"])
        resp = client.get("/http_abs/astream")
        assert resp.status_code == 200
        assert resp.content == b"async-stream"
        assert resp.headers["x-async-stream"] == "1"


class TestTupleSmartCollapse:
    """元组约定按 body 类型智能落型"""

    def test_tuple_str(self, router_mgr, client):
        async def handler():
            return "hello", 201, {"X-Tuple": "1"}

        router_mgr.register_http_route("http_abs", "/tuple-str", handler, methods=["GET"])
        resp = client.get("/http_abs/tuple-str")
        assert resp.status_code == 201
        assert resp.text == "hello"
        assert resp.headers["x-tuple"] == "1"
        assert resp.headers["content-type"].startswith("text/plain")

    def test_tuple_bytes(self, router_mgr, client):
        async def handler():
            return b"\x00\x01raw", 202, {"X-Tuple": "2"}

        router_mgr.register_http_route("http_abs", "/tuple-bytes", handler, methods=["GET"])
        resp = client.get("/http_abs/tuple-bytes")
        assert resp.status_code == 202
        assert resp.content == b"\x00\x01raw"
        assert resp.headers["x-tuple"] == "2"

    def test_tuple_dict(self, router_mgr, client):
        async def handler():
            return {"ok": True}, 200, {"X-Tuple": "3"}

        router_mgr.register_http_route("http_abs", "/tuple-dict", handler, methods=["GET"])
        resp = client.get("/http_abs/tuple-dict")
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}
        assert resp.headers["x-tuple"] == "3"
        assert resp.headers["content-type"].startswith("application/json")


class TestEscapeHatchAndCompat:
    """原生 FastAPI Response 透传与裸返回行为不变"""

    def test_native_fastapi_response_passthrough(self, router_mgr, client):
        async def handler():
            return NativeJSONResponse(
                {"native": True}, status_code=203, headers={"X-Native": "1"}
            )

        router_mgr.register_http_route("http_abs", "/native", handler, methods=["GET"])
        resp = client.get("/http_abs/native")
        assert resp.status_code == 203
        assert resp.json() == {"native": True}
        assert resp.headers["x-native"] == "1"

    def test_bare_dict_unchanged(self, router_mgr, client):
        async def handler():
            return {"bare": 1}

        router_mgr.register_http_route("http_abs", "/bare-dict", handler, methods=["GET"])
        resp = client.get("/http_abs/bare-dict")
        assert resp.status_code == 200
        assert resp.json() == {"bare": 1}

    def test_bare_str_unchanged(self, router_mgr, client):
        async def handler():
            return "bare"

        router_mgr.register_http_route("http_abs", "/bare-str", handler, methods=["GET"])
        resp = client.get("/http_abs/bare-str")
        assert resp.status_code == 200
        assert resp.text == '"bare"'

    def test_respond_end_to_end(self, router_mgr, client):
        from ErisPulse import respond

        async def handler():
            return respond({"user_id": 1}, status_code=401, message="unauthorized")

        router_mgr.register_http_route("http_abs", "/respond", handler, methods=["GET"])
        resp = client.get("/http_abs/respond")
        assert resp.status_code == 401
        assert resp.json() == {"user_id": 1, "message": "unauthorized"}
