"""
ErisPulse 自有 HTTP 响应模型与路由边界翻译单元测试

覆盖响应模型构造、元组塌缩、自有响应到后端响应转换、原生响应透传、
respond() 返回类型与聚合导出。
"""

import json
from collections.abc import Mapping
from pathlib import Path

import pytest
from fastapi import Response as FastAPIResponse
from fastapi.responses import (
    FileResponse as FastAPIFileResponse,
)
from fastapi.responses import (
    HTMLResponse as FastAPIHtmlResponse,
)
from fastapi.responses import (
    JSONResponse as FastAPIJSONResponse,
)
from fastapi.responses import (
    PlainTextResponse as FastAPIPlainTextResponse,
)
from fastapi.responses import (
    RedirectResponse as FastAPIRedirectResponse,
)
from fastapi.responses import (
    StreamingResponse as FastAPIStreamingResponse,
)

from ErisPulse.Core.Bases import http as http_models
from ErisPulse.Core.Bases.http import (
    FileResponse,
    HtmlResponse,
    HttpHeaders,
    HttpResponse,
    JsonResponse,
    RedirectResponse,
    StreamResponse,
    TextResponse,
)
from ErisPulse.Core.router import _to_http_response


class TestResponseModels:
    """响应模型构造与语义字段"""

    def test_base_response_fields_and_bytes(self):
        resp = HttpResponse(
            b"\x00\x01",
            status_code=201,
            headers={"X-A": "1"},
            media_type="application/octet-stream",
        )
        assert resp.status_code == 201
        assert resp.headers == {"X-A": "1"}
        assert resp.media_type == "application/octet-stream"
        assert resp.content == b"\x00\x01"
        assert resp.to_bytes() == b"\x00\x01"

    def test_base_response_defaults(self):
        resp = HttpResponse(b"raw")
        assert resp.status_code == 200
        assert resp.headers == {}
        assert resp.media_type is None
        assert resp.to_bytes() == b"raw"

    def test_base_response_rejects_non_bytes_body(self):
        with pytest.raises(TypeError):
            HttpResponse("not-bytes")  # type: ignore[arg-type]

    def test_json_response(self):
        resp = JsonResponse({"a": 1}, status_code=201, headers={"X-J": "1"})
        assert resp.content == {"a": 1}
        assert resp.status_code == 201
        assert resp.headers == {"X-J": "1"}
        assert resp.media_type == "application/json"
        assert json.loads(resp.to_bytes()) == {"a": 1}

    def test_text_response(self):
        resp = TextResponse("你好", status_code=202, headers={"X-T": "1"})
        assert resp.text == "你好"
        assert resp.status_code == 202
        assert resp.headers == {"X-T": "1"}
        assert resp.media_type == "text/plain"
        assert resp.to_bytes() == "你好".encode()

    def test_html_response(self):
        resp = HtmlResponse("<h1>hi</h1>", status_code=203, headers={"X-H": "1"})
        assert resp.html == "<h1>hi</h1>"
        assert resp.status_code == 203
        assert resp.headers == {"X-H": "1"}
        assert resp.media_type == "text/html"
        assert resp.to_bytes() == b"<h1>hi</h1>"

    def test_redirect_response_default_and_custom_status(self):
        default = RedirectResponse("/next")
        assert default.url == "/next"
        assert default.status_code == 307
        assert default.headers == {}

        custom = RedirectResponse("/moved", status_code=301, headers={"X-R": "1"})
        assert custom.url == "/moved"
        assert custom.status_code == 301
        assert custom.headers == {"X-R": "1"}

    def test_file_response(self):
        resp = FileResponse(
            "/tmp/demo.txt",
            media_type="text/plain",
            filename="demo.txt",
            headers={"X-F": "1"},
        )
        assert resp.path == "/tmp/demo.txt"
        assert resp.media_type == "text/plain"
        assert resp.filename == "demo.txt"
        assert resp.headers == {"X-F": "1"}
        assert resp.status_code == 200

    def test_stream_response_accepts_sync_and_async(self):
        sync_stream = [b"a", b"b"]
        sync_resp = StreamResponse(
            sync_stream,
            media_type="application/octet-stream",
            status_code=206,
            headers={"X-S": "1"},
        )
        assert sync_resp.stream is sync_stream
        assert sync_resp.media_type == "application/octet-stream"
        assert sync_resp.status_code == 206
        assert sync_resp.headers == {"X-S": "1"}

        async def gen():
            yield b"a"

        async_stream = gen()
        async_resp = StreamResponse(async_stream)
        assert async_resp.stream is async_stream
        assert async_resp.status_code == 200

    def test_headers_input_is_copied(self):
        headers = {"X-A": "1"}
        resp = JsonResponse({}, headers=headers)
        headers["X-B"] = "2"
        assert resp.headers == {"X-A": "1"}


class TestHttpHeaders:
    """客户端自有只读大小写不敏感头映射"""

    def test_case_insensitive_lookup_and_equality(self):
        headers = HttpHeaders({"Content-Type": "application/json", "X-Custom": "yes"})
        assert isinstance(headers, Mapping)
        assert headers["content-type"] == "application/json"
        assert headers["CONTENT-TYPE"] == "application/json"
        assert headers.get("x-custom") == "yes"
        assert "X-CUSTOM" in headers
        assert headers == {"content-type": "application/json", "x-custom": "yes"}

    def test_read_only(self):
        headers = HttpHeaders({"X-A": "1"})
        with pytest.raises(TypeError):
            headers["X-B"] = "2"  # type: ignore[index]


class TestRootExports:
    """响应类聚合导出"""

    def test_root_and_bases_exports(self):
        import ErisPulse
        from ErisPulse.Core import Bases

        for name in (
            "JsonResponse",
            "TextResponse",
            "HtmlResponse",
            "RedirectResponse",
            "FileResponse",
            "StreamResponse",
        ):
            assert getattr(ErisPulse, name) is getattr(http_models, name)
            assert name in ErisPulse.__all__
            assert getattr(Bases, name) is getattr(http_models, name)
        assert Bases.HttpResponse is HttpResponse
        assert "HttpResponse" in Bases.__all__


class TestResponseBoundaryTranslation:
    """自有响应对象 → FastAPI 响应单一转换"""

    def test_json_response_translation(self):
        converted = _to_http_response(
            JsonResponse({"ok": True}, status_code=201, headers={"X-A": "1"})
        )
        assert isinstance(converted, FastAPIJSONResponse)
        assert converted.status_code == 201
        assert converted.headers["x-a"] == "1"
        assert converted.media_type == "application/json"
        assert json.loads(converted.body) == {"ok": True}

    def test_text_response_translation(self):
        converted = _to_http_response(
            TextResponse("hello", status_code=202, headers={"X-T": "1"})
        )
        assert isinstance(converted, FastAPIPlainTextResponse)
        assert converted.status_code == 202
        assert converted.headers["x-t"] == "1"
        assert converted.media_type == "text/plain"
        assert converted.body == b"hello"

    def test_html_response_translation(self):
        converted = _to_http_response(
            HtmlResponse("<h1>x</h1>", status_code=203, headers={"X-H": "1"})
        )
        assert isinstance(converted, FastAPIHtmlResponse)
        assert converted.status_code == 203
        assert converted.headers["x-h"] == "1"
        assert converted.media_type == "text/html"
        assert converted.body == b"<h1>x</h1>"

    def test_redirect_response_translation(self):
        converted = _to_http_response(
            RedirectResponse("/next", status_code=301, headers={"X-R": "1"})
        )
        assert isinstance(converted, FastAPIRedirectResponse)
        assert converted.status_code == 301
        assert converted.headers["x-r"] == "1"
        assert converted.headers["location"] == "/next"

    def test_file_response_translation(self, tmp_path: Path):
        target = tmp_path / "demo.txt"
        target.write_bytes(b"file-body")
        converted = _to_http_response(
            FileResponse(
                str(target),
                media_type="text/plain",
                filename="demo.txt",
                headers={"X-F": "1"},
            )
        )
        assert isinstance(converted, FastAPIFileResponse)
        assert converted.status_code == 200
        assert converted.headers["x-f"] == "1"
        assert converted.media_type == "text/plain"
        assert converted.filename == "demo.txt"

    def test_stream_response_translation(self):
        stream = [b"a", b"b"]
        converted = _to_http_response(
            StreamResponse(
                stream,
                media_type="application/octet-stream",
                status_code=206,
                headers={"X-S": "1"},
            )
        )
        assert isinstance(converted, FastAPIStreamingResponse)
        assert converted.status_code == 206
        assert converted.headers["x-s"] == "1"
        assert converted.media_type == "application/octet-stream"

    def test_base_response_translation(self):
        converted = _to_http_response(
            HttpResponse(b"\x00\x01", status_code=202, headers={"X-B": "1"})
        )
        assert isinstance(converted, FastAPIResponse)
        assert converted.status_code == 202
        assert converted.headers["x-b"] == "1"
        assert converted.body == b"\x00\x01"

    def test_native_fastapi_response_passthrough(self):
        native = FastAPIJSONResponse(
            {"native": True}, status_code=203, headers={"X-Native": "1"}
        )
        assert _to_http_response(native) is native


class TestTupleConvention:
    """元组返回按 body 类型塌缩为自有响应后走同一转换"""

    def test_tuple_str_to_text_response(self):
        converted = _to_http_response(("hello", 201, {"X-T": "1"}))
        assert isinstance(converted, FastAPIPlainTextResponse)
        assert converted.status_code == 201
        assert converted.headers["x-t"] == "1"
        assert converted.media_type == "text/plain"
        assert converted.body == b"hello"

    def test_tuple_bytes_to_raw_response(self):
        converted = _to_http_response((b"\x00\x01", 202, {"X-B": "2"}))
        assert isinstance(converted, FastAPIResponse)
        assert not isinstance(converted, FastAPIJSONResponse)
        assert converted.status_code == 202
        assert converted.headers["x-b"] == "2"
        assert converted.body == b"\x00\x01"

    def test_tuple_bytearray_to_raw_response(self):
        converted = _to_http_response((bytearray(b"raw"), 200))
        assert isinstance(converted, FastAPIResponse)
        assert converted.body == b"raw"

    def test_tuple_dict_to_json_response(self):
        converted = _to_http_response(({"error": "unauthorized"}, 401, {"X-E": "1"}))
        assert isinstance(converted, FastAPIJSONResponse)
        assert converted.status_code == 401
        assert converted.headers["x-e"] == "1"
        assert json.loads(converted.body) == {"error": "unauthorized"}

    def test_tuple_list_to_json_response(self):
        converted = _to_http_response(([1, 2, 3], 200))
        assert isinstance(converted, FastAPIJSONResponse)
        assert json.loads(converted.body) == [1, 2, 3]

    def test_tuple_other_json_fallback(self):
        converted = _to_http_response((123, 200))
        assert isinstance(converted, FastAPIJSONResponse)
        assert json.loads(converted.body) == 123

    def test_non_tuple_values_pass_through(self):
        payload = {"data": 1}
        assert _to_http_response(payload) is payload
        assert _to_http_response("plain") == "plain"


class TestRespondHelper:
    """respond() 返回自有 JsonResponse，message 仅按既有规则合并"""

    def test_respond_returns_owned_json_response(self):
        from ErisPulse import respond

        resp = respond({"user_id": 1}, status_code=201, message="ok", headers={"X-R": "1"})
        assert isinstance(resp, JsonResponse)
        assert resp.content == {"user_id": 1, "message": "ok"}
        assert resp.status_code == 201
        assert resp.headers == {"X-R": "1"}

    def test_respond_message_only_body(self):
        from ErisPulse import respond

        assert respond(message="unauthorized", status_code=401).content == {
            "message": "unauthorized"
        }
        assert respond({"data": 1}).content == {"data": 1}
