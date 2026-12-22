"""
OneBot12 文件模型框架默认实现单元测试

覆盖：upload(bytes) → ep: id → get_file(data) 闭环、内容寻址去重、
配额 / 单文件大小上限 / TTL 清理、ep: 解析与平台 id 透传分流、10002 / 10004 路径、
原生能力适配器透传守护、URL 下载桩 client（不触网）。
"""

import asyncio
import hashlib
import json
import time
from types import SimpleNamespace

import pytest

from ErisPulse.Core import file as file_manager
from ErisPulse.Core.Bases.adapter import BaseAdapter
from ErisPulse.Core.Bases.errors import FileError, FileNotFoundError
from ErisPulse.Core.file import (
    BaseFileBackend,
    LocalFileBackend,
    get_registered_file_backends,
    register_file_backend,
)


class _PlainAdapter(BaseAdapter):
    """无原生文件能力的适配器（call_api 记录调用）"""

    _platform = "plain"

    def __init__(self):
        super().__init__()
        self.calls: list[tuple[str, dict]] = []

    async def call_api(self, endpoint: str, **params):
        self.calls.append((endpoint, params))
        if endpoint in ("upload_file", "get_file"):
            return self.make_error(retcode=10002, message="unsupported")
        return self.make_response(data={"echo": endpoint})

    async def start(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass


class _NativeAdapter(_PlainAdapter):
    """原生文件能力适配器（call_api 返回成功即透传，无需声明标记）"""

    _platform = "native"

    async def call_api(self, endpoint: str, **params):
        self.calls.append((endpoint, params))
        if endpoint == "upload_file":
            return self.make_response(data={"file_id": "native_file_1"})
        if endpoint == "get_file":
            return self.make_response(data={"name": "n.bin", "url": "https://platform.example/n.bin"})
        return self.make_response(data={"echo": endpoint})


@pytest.fixture
def file_cfg(tmp_path, monkeypatch):
    """隔离的文件配置（存储目录指向 tmp_path，不读用户 config）"""
    import importlib

    cfg = {
        "enabled": True,
        "dir": str(tmp_path / "files"),
        "quota_mb": 64,
        "ttl_hours": 168,
        "inbound_pin": False,
    }
    file_mod = importlib.import_module("ErisPulse.Core.file")
    monkeypatch.setattr(file_mod, "get_file_config", lambda: dict(cfg))
    return cfg


@pytest.fixture
def plain():
    return _PlainAdapter()


@pytest.fixture
def native():
    return _NativeAdapter()


class TestUploadResolveLoop:
    async def test_bytes_upload_then_get_data(self, file_cfg, plain):
        payload = b"hello ob12 file model"
        r = await plain.Api.upload_file(type="data", name="a.txt", data=payload)
        assert r["status"] == "ok"
        fid = r["data"]["file_id"]
        assert fid == "ep:" + hashlib.sha256(payload).hexdigest()
        assert plain.calls and plain.calls[0][0] == "upload_file"  # 先试适配器，10002 后兜底

        g = await plain.Api.get_file(fid, "data")
        assert g["status"] == "ok"
        assert g["data"]["data"] == payload
        assert g["data"]["name"] == "a.txt"
        assert g["data"]["sha256"] == hashlib.sha256(payload).hexdigest()

    async def test_get_path(self, file_cfg, plain):
        from pathlib import Path

        r = await plain.Api.upload_file(type="data", name="p.bin", data=b"xyz")
        g = await plain.Api.get_file(r["data"]["file_id"], "path")
        assert g["status"] == "ok"
        assert Path(g["data"]["path"]).read_bytes() == b"xyz"

    async def test_content_addressed_dedup(self, file_cfg, plain):
        r1 = await plain.Api.upload_file(type="data", name="one.bin", data=b"same")
        r2 = await plain.Api.upload_file(type="data", name="two.bin", data=b"same")
        assert r1["data"]["file_id"] == r2["data"]["file_id"]
        from pathlib import Path

        blobs = [p for p in Path(file_cfg["dir"]).iterdir() if p.suffix != ".json"]
        assert len(blobs) == 1

    async def test_path_upload(self, file_cfg, plain, tmp_path):
        src = tmp_path / "src.bin"
        src.write_bytes(b"from path")
        r = await plain.Api.upload_file(type="path", name="src.bin", path=str(src))
        assert r["status"] == "ok"
        g = await plain.Api.get_file(r["data"]["file_id"], "data")
        assert g["data"]["data"] == b"from path"

    async def test_path_missing_rejected(self, file_cfg, plain, tmp_path):
        r = await plain.Api.upload_file(type="path", name="x", path=str(tmp_path / "nope"))
        assert r["status"] == "failed"
        assert r["retcode"] == 10001

    async def test_path_directory_rejected(self, file_cfg, plain, tmp_path):
        r = await plain.Api.upload_file(type="path", name="x", path=str(tmp_path))
        assert r["status"] == "failed"

    async def test_sha256_mismatch_rejected(self, file_cfg, plain):
        r = await plain.Api.upload_file(type="data", name="x", data=b"abc", sha256="0" * 64)
        assert r["status"] == "failed"

    async def test_missing_source_rejected(self, file_cfg, plain):
        r = await plain.Api.upload_file(type="data", name="x")
        assert r["status"] == "failed"
        assert r["retcode"] == 10001

    async def test_unknown_upload_type_rejected(self, file_cfg, plain):
        r = await plain.Api.upload_file(type="ftp", name="x")
        assert r["status"] == "failed"
        assert r["retcode"] == 10001


class TestUrlDownload:
    async def test_url_upload_uses_client(self, file_cfg, plain, monkeypatch):
        seen = {}

        class _Resp:
            status = 200

            async def read(self):
                return b"downloaded"

        class _StubClient:
            async def get(self, url, *, headers=None, **kwargs):
                seen["url"] = url
                seen["headers"] = headers
                return _Resp()

        monkeypatch.setattr("ErisPulse.Core.client", _StubClient())
        r = await plain.Api.upload_file(
            type="url", name="d.bin", url="https://example.com/d.bin", headers={"X-Token": "t"}
        )
        assert r["status"] == "ok"
        assert seen["url"] == "https://example.com/d.bin"
        assert seen["headers"] == {"X-Token": "t"}
        g = await plain.Api.get_file(r["data"]["file_id"], "data")
        assert g["data"]["data"] == b"downloaded"

    async def test_url_http_error_fails(self, file_cfg, plain, monkeypatch):
        class _Resp:
            status = 404

            async def read(self):
                return b""

        class _StubClient:
            async def get(self, url, **kwargs):
                return _Resp()

        monkeypatch.setattr("ErisPulse.Core.client", _StubClient())
        r = await plain.Api.upload_file(type="url", name="d.bin", url="https://example.com/404")
        assert r["status"] == "failed"


class TestRouting:
    async def test_platform_id_passthrough_native(self, file_cfg, native):
        r = await native.Api.get_file("platform_abc", "url")
        assert r["data"]["url"] == "https://platform.example/n.bin"
        assert native.calls[-1][0] == "get_file"
        assert native.calls[-1][1]["file_id"] == "platform_abc"

    async def test_platform_id_unsupported_without_native(self, file_cfg, plain):
        r = await plain.Api.get_file("platform_abc", "url")
        assert r["status"] == "failed"
        assert r["retcode"] == 10002
        assert plain.calls[-1][0] == "get_file"

    async def test_ep_id_resolved_even_on_native_adapter(self, file_cfg, native):
        r = await file_manager.store(type="data", name="e.bin", data=b"ep-native")
        g = await native.Api.get_file(r, "data")
        assert g["status"] == "ok"
        assert g["data"]["data"] == b"ep-native"
        assert native.calls == []

    async def test_ep_url_type_unsupported(self, file_cfg, plain):
        r = await plain.Api.upload_file(type="data", name="u.bin", data=b"url?")
        g = await plain.Api.get_file(r["data"]["file_id"], "url")
        assert g["status"] == "failed"
        assert g["retcode"] == 10004
        assert "url" not in (g["data"] or {})

    async def test_unknown_get_type_unsupported(self, file_cfg, plain):
        r = await plain.Api.upload_file(type="data", name="u.bin", data=b"t?")
        g = await plain.Api.get_file(r["data"]["file_id"], "bogus")
        assert g["status"] == "failed"
        assert g["retcode"] == 10004

    async def test_unknown_ep_id_bad_request(self, file_cfg, plain):
        g = await plain.Api.get_file("ep:" + "f" * 64, "data")
        assert g["status"] == "failed"
        assert g["retcode"] == 10001

    async def test_native_upload_passthrough_unchanged(self, file_cfg, native):
        payload = b"native bytes"
        r = await native.Api.upload_file(type="data", name="n.bin", data=payload)
        assert r["data"]["file_id"] == "native_file_1"
        endpoint, params = native.calls[-1]
        assert endpoint == "upload_file"
        assert params["type"] == "data"
        assert params["name"] == "n.bin"
        assert params["data"] == payload

    async def test_disabled_falls_back_to_passthrough(self, file_cfg, plain):
        file_cfg["enabled"] = False
        r = await plain.Api.upload_file(type="data", name="x", data=b"off")
        assert plain.calls[-1][0] == "upload_file"
        assert r["retcode"] == 10002  # 禁用时不兜底，返回适配器自身结果
        fid = "ep:" + hashlib.sha256(b"off").hexdigest()
        g = await plain.Api.get_file(fid, "data")
        assert g["status"] == "failed"
        assert g["retcode"] == 10002


class TestQuotaAndTtl:
    async def test_single_file_over_quota_rejected(self, file_cfg, plain):
        file_cfg["quota_mb"] = 0.001  # 1048 字节
        r = await plain.Api.upload_file(type="data", name="big", data=b"x" * 2048)
        assert r["status"] == "failed"

    async def test_lru_eviction_on_quota(self, file_cfg, plain):
        file_cfg["quota_mb"] = 0.001  # 1048 字节
        r1 = await plain.Api.upload_file(type="data", name="a", data=b"a" * 600)
        r2 = await plain.Api.upload_file(type="data", name="b", data=b"b" * 600)
        assert r2["status"] == "ok"
        g1 = await plain.Api.get_file(r1["data"]["file_id"], "data")
        assert g1["status"] == "failed"
        g2 = await plain.Api.get_file(r2["data"]["file_id"], "data")
        assert g2["status"] == "ok"

    async def test_ttl_cleanup(self, file_cfg, plain, tmp_path):
        from pathlib import Path

        file_cfg["ttl_hours"] = 1
        r = await plain.Api.upload_file(type="data", name="old", data=b"expire me")
        digest = r["data"]["file_id"].removeprefix("ep:")
        meta_path = Path(file_cfg["dir"]) / f"{digest}.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["accessed"] = time.time() - 2 * 3600
        meta_path.write_text(json.dumps(meta), encoding="utf-8")

        removed = await file_manager.cleanup()
        assert removed >= 1
        with pytest.raises(FileNotFoundError):
            await file_manager.resolve(r["data"]["file_id"], "data")

    async def test_ttl_zero_never_expires(self, file_cfg, plain):
        from pathlib import Path

        file_cfg["ttl_hours"] = 0
        r = await plain.Api.upload_file(type="data", name="keep", data=b"keep me")
        digest = r["data"]["file_id"].removeprefix("ep:")
        meta_path = Path(file_cfg["dir"]) / f"{digest}.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["accessed"] = time.time() - 10000 * 3600
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        await file_manager.cleanup()
        g = await plain.Api.get_file(r["data"]["file_id"], "data")
        assert g["status"] == "ok"


class TestManagerAndRegistry:
    def test_local_registered(self):
        assert "local" in get_registered_file_backends()

    def test_register_custom_backend(self):
        class _Custom(LocalFileBackend):
            pass

        register_file_backend("unit_custom", _Custom)
        assert "unit_custom" in get_registered_file_backends()

    async def test_store_resolve_direct(self, file_cfg):
        fid = await file_manager.store(type="data", name="m.bin", data=b"manager")
        assert fid.startswith("ep:")
        info = await file_manager.resolve(fid, "data")
        assert info["data"] == b"manager"
        assert info["name"] == "m.bin"

    async def test_resolve_rejects_platform_id(self, file_cfg):
        with pytest.raises(FileError):
            await file_manager.resolve("platform_id", "data")

    async def test_disabled_store_raises(self, file_cfg):
        file_cfg["enabled"] = False
        with pytest.raises(FileError):
            await file_manager.store(type="data", name="x", data=b"off")

    def test_backend_base_is_abstract(self):
        with pytest.raises(TypeError):
            BaseFileBackend()  # type: ignore[abstract]


class TestConfigIntegration:
    def test_frame_defaults_contain_file_section(self):
        from ErisPulse.runtime.frame_config import DEFAULT_ERISPULSE_CONFIG, get_file_config

        assert DEFAULT_ERISPULSE_CONFIG["file"]["enabled"] is True
        cfg = get_file_config()
        for key in (
            "enabled",
            "dir",
            "quota_mb",
            "max_file_mb",
            "ttl_hours",
            "cleanup_interval",
            "inbound_pin",
        ):
            assert key in cfg

    def test_full_example_contains_file_section(self):
        from ErisPulse.runtime.example_config import render_full_example

        text = render_full_example()
        assert "[ErisPulse.file]" in text
        assert "quota_mb" in text

    def test_sdk_facade_exposes_file(self):
        from ErisPulse import sdk

        assert sdk.file is file_manager


class TestMaxFileSize:
    async def test_over_limit_rejected(self, file_cfg):
        file_cfg["max_file_mb"] = 0.001  # 1048 字节
        with pytest.raises(FileError):
            await file_manager.store(type="data", name="big.bin", data=b"x" * 2048)

    async def test_at_limit_passes(self, file_cfg):
        file_cfg["max_file_mb"] = 1 / 1024  # 1024 字节
        fid = await file_manager.store(type="data", name="edge.bin", data=b"x" * 1024)
        assert fid == "ep:" + hashlib.sha256(b"x" * 1024).hexdigest()

    async def test_zero_means_unlimited(self, file_cfg):
        file_cfg["max_file_mb"] = 0.001
        with pytest.raises(FileError):
            await file_manager.store(type="data", name="big.bin", data=b"x" * 2048)
        file_cfg["max_file_mb"] = 0
        fid = await file_manager.store(type="data", name="big.bin", data=b"x" * 2048)
        assert fid.startswith("ep:")

    async def test_default_64mb_applies_without_config_key(self, file_cfg):
        file_cfg.pop("max_file_mb", None)
        with pytest.raises(FileError):
            await file_manager.store(
                type="data", name="huge.bin", data=b"x" * (64 * 1024 * 1024 + 1)
            )

    async def test_adapter_upload_over_limit_failed(self, file_cfg, plain):
        file_cfg["max_file_mb"] = 0.001
        r = await plain.Api.upload_file(type="data", name="big", data=b"x" * 2048)
        assert r["status"] == "failed"

    async def test_path_over_limit_rejected(self, file_cfg, tmp_path):
        file_cfg["max_file_mb"] = 1 / 1024  # 1024 字节
        src = tmp_path / "big.bin"
        src.write_bytes(b"x" * 2048)
        with pytest.raises(FileError):
            await file_manager.store(type="path", name="big.bin", path=str(src))

    async def test_url_stream_over_limit_rejected_early(self, file_cfg, monkeypatch):
        file_cfg["max_file_mb"] = 1 / 1024  # 1024 字节
        yielded: list[int] = []

        class _StreamResp:
            status = 200
            headers: dict[str, str] = {}

            async def iter_bytes(self):
                for chunk in (b"x" * 600, b"y" * 600, b"z" * 600):
                    yielded.append(len(chunk))
                    yield chunk

        class _StreamCM:
            async def __aenter__(self):
                return _StreamResp()

            async def __aexit__(self, *args):
                return False

        class _StubClient:
            def stream(self, method, url, *, headers=None, timeout=None, **kwargs):
                return _StreamCM()

        monkeypatch.setattr("ErisPulse.Core.client", _StubClient())
        with pytest.raises(FileError):
            await file_manager.store(
                type="url", name="big.bin", url="https://example.com/big.bin"
            )
        # 达到上限后立即中止，不读取后续分片
        assert len(yielded) == 2

    async def test_url_content_length_over_limit_rejected_before_read(
        self, file_cfg, monkeypatch
    ):
        file_cfg["max_file_mb"] = 1 / 1024  # 1024 字节
        read_called = False

        class _StreamResp:
            status = 200
            headers = {"Content-Length": "4096"}

            async def iter_bytes(self):
                nonlocal read_called
                read_called = True
                yield b"x" * 4096

        class _StreamCM:
            async def __aenter__(self):
                return _StreamResp()

            async def __aexit__(self, *args):
                return False

        class _StubClient:
            def stream(self, method, url, *, headers=None, timeout=None, **kwargs):
                return _StreamCM()

        monkeypatch.setattr("ErisPulse.Core.client", _StubClient())
        with pytest.raises(FileError):
            await file_manager.store(
                type="url", name="big.bin", url="https://example.com/big.bin"
            )
        assert read_called is False


class TestGetFileDefaultType:
    async def test_ep_default_type_is_data(self, file_cfg, plain):
        upload = await plain.Api.upload_file(
            type="data", name="default.bin", data=b"default-data"
        )
        got = await plain.Api.get_file(upload["data"]["file_id"])
        assert got["status"] == "ok"
        assert got["data"]["data"] == b"default-data"

    async def test_explicit_ep_url_still_unsupported(self, file_cfg, plain):
        upload = await plain.Api.upload_file(
            type="data", name="u.bin", data=b"explicit"
        )
        got = await plain.Api.get_file(upload["data"]["file_id"], "url")
        assert got["status"] == "failed"
        assert got["retcode"] == 10004

    async def test_platform_default_type_remains_url(self, file_cfg):
        seen: dict = {}

        class _Recorder(_PlainAdapter):
            _platform = "rec"

            async def call_api(self, endpoint: str, **params):
                seen.update(params)
                return self.make_response(data={"url": "https://platform.example/f"})

        adapter = _Recorder()
        result = await adapter.Api.get_file("platform_file")
        assert result["status"] == "ok"
        assert seen["type"] == "url"


class TestCleanupScheduler:
    async def test_scheduler_runs_and_stops(self, file_cfg, monkeypatch):
        calls: list[int] = []

        async def fake_cleanup() -> int:
            calls.append(1)
            return 0

        monkeypatch.setattr(file_manager, "cleanup", fake_cleanup)
        file_cfg["cleanup_interval"] = 0.01
        try:
            assert file_manager.start_cleanup_scheduler() is True
            assert file_manager.start_cleanup_scheduler() is False
            await asyncio.sleep(0.05)
        finally:
            await file_manager.stop_cleanup_scheduler()
        assert len(calls) >= 1
        assert file_manager._cleanup_task is None

    async def test_interval_zero_disables_scheduler(self, file_cfg):
        file_cfg["cleanup_interval"] = 0
        assert file_manager.start_cleanup_scheduler() is False
        assert file_manager._cleanup_task is None


class TestDownloadStreaming:
    """client.stream 流式下载路径与无 stream 时的回退（假客户端，不触网）"""

    @staticmethod
    def _stream_client(chunks, *, status=200, headers=None):
        captured = {}

        class _Resp:
            reason = "OK"

            def iter_bytes(self):
                async def _gen():
                    for chunk in chunks:
                        yield chunk

                return _gen()

        _Resp.status = status
        _Resp.headers = headers if headers is not None else {}

        class _Context:
            closed = False

            async def __aenter__(self):
                return _Resp()

            async def __aexit__(self, *args):
                _Context.closed = True
                return False

        class _Client:
            def stream(self, method, url, *, headers=None, timeout=None, **kwargs):
                captured.update({"method": method, "url": url, "headers": headers})
                return _Context()

        return _Client(), _Context, captured

    @staticmethod
    def _plain_client(payload, *, status=200, headers=None):
        class _Resp:
            reason = "OK"

            async def read(self):
                return payload

        _Resp.status = status
        _Resp.headers = headers if headers is not None else {}

        class _Client:
            async def get(self, url, *, headers=None, timeout=None, **kwargs):
                return _Resp()

        return _Client()

    async def test_url_stream_success_skips_empty_chunks(self, file_cfg, monkeypatch):
        client, context, captured = self._stream_client([b"ab", b"", b"cd"])
        monkeypatch.setattr("ErisPulse.Core.client", client)

        fid = await file_manager.store(
            type="url", name="s.bin", url="https://example.com/s.bin", headers={"X-T": "1"}
        )

        assert fid == "ep:" + hashlib.sha256(b"abcd").hexdigest()
        assert context.closed is True
        assert captured == {
            "method": "GET",
            "url": "https://example.com/s.bin",
            "headers": {"X-T": "1"},
        }

    async def test_url_stream_http_error_fails(self, file_cfg, monkeypatch):
        client, _context, _captured = self._stream_client([b""], status=503)
        monkeypatch.setattr("ErisPulse.Core.client", client)

        with pytest.raises(FileError, match="503"):
            await file_manager.store(type="url", name="e.bin", url="https://example.com/e.bin")

    async def test_url_fallback_declared_length_over_limit(self, file_cfg, monkeypatch):
        """客户端无 stream：按 Content-Length（大小写混合键）在读响应体前拒绝"""
        file_cfg["max_file_mb"] = 1 / 1024  # 1024 字节
        read = {"called": False}

        class _Resp:
            status = 200
            reason = "OK"
            headers = {"Content-Length": "4096"}

            async def read(self):
                read["called"] = True
                return b"x" * 4096

        class _Client:
            async def get(self, url, *, headers=None, timeout=None, **kwargs):
                return _Resp()

        monkeypatch.setattr("ErisPulse.Core.client", _Client())

        with pytest.raises(FileError):
            await file_manager.store(type="url", name="big.bin", url="https://example.com/big.bin")
        assert read["called"] is False

    async def test_url_fallback_payload_over_limit(self, file_cfg, monkeypatch):
        """客户端无 stream 且未声明长度：读取后超过上限拒绝"""
        file_cfg["max_file_mb"] = 1 / 1024  # 1024 字节
        monkeypatch.setattr(
            "ErisPulse.Core.client", self._plain_client(b"x" * 2048)
        )

        with pytest.raises(FileError):
            await file_manager.store(type="url", name="big.bin", url="https://example.com/big.bin")

    async def test_url_fallback_client_error_becomes_file_error(self, file_cfg, monkeypatch):
        """客户端无 stream 且请求抛 ClientError：留痕后统一转 FileError"""
        from ErisPulse.Core.Bases.errors import ClientConnectionError

        class _Client:
            async def get(self, url, *, headers=None, timeout=None, **kwargs):
                raise ClientConnectionError("connection refused")

        monkeypatch.setattr("ErisPulse.Core.client", _Client())

        with pytest.raises(FileError, match="connection refused"):
            await file_manager.store(type="url", name="down.bin", url="https://example.com/down.bin")

    def test_parse_content_length_edge_cases(self):
        from ErisPulse.Core.file import FileManager

        parse = FileManager._parse_content_length
        assert parse(None) is None
        assert parse({"content-length": "12"}) == 12
        assert parse({"Content-Length": "34"}) == 34
        assert parse({"Content-Length": "abc"}) is None
        assert parse({}) is None
        assert parse(42) is None  # 既无 get 也无 items 的响应头对象

    def test_max_file_bytes_invalid_value_falls_back_to_default(self, file_cfg):
        from ErisPulse.Core.constants import DEFAULT_FILE_MAX_FILE_MB
        from ErisPulse.Core.file import FileManager

        file_cfg["max_file_mb"] = "not-a-number"
        assert FileManager._max_file_bytes(file_manager) == int(
            DEFAULT_FILE_MAX_FILE_MB * 1024 * 1024
        )
        file_cfg["max_file_mb"] = -1
        assert FileManager._max_file_bytes(file_manager) == 0

    def test_path_read_rejects_growth_during_read(self):
        """stat 时未超限、读取中超过上限：提前拒绝"""
        from ErisPulse.Core.file import FileManager

        class _File:
            def __init__(self):
                self.chunks = [b"x" * 2048]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size):
                return self.chunks.pop(0) if self.chunks else b""

        class _GrowingPath:
            def stat(self):
                return SimpleNamespace(st_size=1)

            def open(self, mode):
                return _File()

        with pytest.raises(FileError):
            FileManager._read_path_limited(_GrowingPath(), 1024)  # type: ignore[arg-type]

    def test_path_read_open_failure_is_file_error(self):
        from ErisPulse.Core.file import FileManager

        class _UnreadablePath:
            def stat(self):
                return SimpleNamespace(st_size=1)

            def open(self, mode):
                raise PermissionError("denied")

        with pytest.raises(FileError):
            FileManager._read_path_limited(_UnreadablePath(), 0)  # type: ignore[arg-type]

    async def test_store_never_hands_oversized_payload_to_backend(self, file_cfg, monkeypatch):
        """来源获取环节之后的终检：超限载荷不进入后端"""
        file_cfg["max_file_mb"] = 1 / 1024  # 1024 字节

        async def _oversized(**kwargs):
            return b"x" * 2048

        monkeypatch.setattr(file_manager, "_acquire", _oversized)

        with pytest.raises(FileError):
            await file_manager.store(type="data", name="big.bin", data=b"")


class TestFragmentedDownloadBackendFallback:
    """分片下载：不支持 path 方式的后端回退到全量 data；路径失效转 FileError"""

    @staticmethod
    def _install_backend(monkeypatch, *, path: str | None, data: bytes, support_path=True):
        from ErisPulse.Core.file import FileManager

        class _Backend:
            async def store(self, *, data, name):
                raise NotImplementedError

            async def resolve(self, file_id, type):
                if type == "path":
                    if not support_path:
                        raise ValueError("unsupported get_file type: 'path'")
                    return {"name": "f.bin", "sha256": "0" * 64, "path": path}
                return {"name": "f.bin", "sha256": "0" * 64, "data": data}

            async def cleanup(self):
                return 0

        monkeypatch.setattr(file_manager, "_backend_instance", _Backend())
        return FileManager

    async def test_data_only_backend_prepare_and_transfer(self, file_cfg, monkeypatch):
        self._install_backend(monkeypatch, path=None, data=b"0123456789", support_path=False)
        fid = "ep:" + "0" * 64

        info = await file_manager.frag_get_prepare(fid)
        assert info == {"name": "f.bin", "total_size": 10, "sha256": "0" * 64}
        assert await file_manager.frag_get_transfer(fid, 2, 4) == b"2345"

    async def test_data_only_backend_rejects_out_of_range_offset(self, file_cfg, monkeypatch):
        self._install_backend(monkeypatch, path=None, data=b"0123", support_path=False)
        fid = "ep:" + "0" * 64

        with pytest.raises(FileError):
            await file_manager.frag_get_transfer(fid, 99, 4)

    async def test_missing_blob_prepare_is_file_error(self, file_cfg, tmp_path, monkeypatch):
        self._install_backend(monkeypatch, path=str(tmp_path / "gone.bin"), data=b"")
        fid = "ep:" + "0" * 64

        with pytest.raises(FileError):
            await file_manager.frag_get_prepare(fid)

    async def test_path_backend_rejects_out_of_range_offset(self, file_cfg, tmp_path, monkeypatch):
        blob = tmp_path / "blob.bin"
        blob.write_bytes(b"0123")
        self._install_backend(monkeypatch, path=str(blob), data=b"")
        fid = "ep:" + "0" * 64

        with pytest.raises(FileError):
            await file_manager.frag_get_transfer(fid, 5, 4)

    async def test_path_backend_read_failure_is_file_error(self, file_cfg, tmp_path, monkeypatch):
        import pathlib

        blob = tmp_path / "blob.bin"
        blob.write_bytes(b"0123")
        self._install_backend(monkeypatch, path=str(blob), data=b"")
        real_open = pathlib.Path.open

        def failing_open(self, *args, **kwargs):
            if self == blob:
                raise PermissionError("denied")
            return real_open(self, *args, **kwargs)

        monkeypatch.setattr(pathlib.Path, "open", failing_open)

        with pytest.raises(FileError):
            await file_manager.frag_get_transfer("ep:" + "0" * 64, 0, 4)


class TestCleanupSchedulerBranches:
    """周期清理循环的各分支：禁用 / 非法间隔 / 置零退出 / 关闭跳过 / 异常留痕 / 取消"""

    @staticmethod
    def _capture_log(monkeypatch, name):
        from ErisPulse.Core.file import logger

        messages: list[str] = []
        monkeypatch.setattr(logger, name, lambda msg, *a, **k: messages.append(str(msg)))
        return messages

    async def test_disabled_backend_does_not_start(self, file_cfg):
        file_cfg["enabled"] = False
        assert file_manager.start_cleanup_scheduler() is False
        assert file_manager._cleanup_task is None

    def test_no_running_loop_does_not_start(self, file_cfg):
        assert file_manager.start_cleanup_scheduler() is False
        assert file_manager._cleanup_task is None

    async def test_invalid_interval_falls_back_to_default(self, file_cfg):
        file_cfg["cleanup_interval"] = "not-a-number"
        assert file_manager.start_cleanup_scheduler() is True
        try:
            assert file_manager._cleanup_task is not None
        finally:
            await file_manager.stop_cleanup_scheduler()

    async def test_stop_cancels_sleeping_task_and_is_idempotent(self, file_cfg):
        file_cfg["cleanup_interval"] = 3600
        assert file_manager.start_cleanup_scheduler() is True
        task = file_manager._cleanup_task
        await asyncio.sleep(0)

        await file_manager.stop_cleanup_scheduler()
        await file_manager.stop_cleanup_scheduler()

        assert task.cancelled()
        assert file_manager._cleanup_task is None

    async def test_interval_reset_to_zero_stops_loop(self, file_cfg, monkeypatch):
        """运行期间把间隔置 0：下一轮退出并清空任务引用"""
        calls: list[int] = []

        async def fake_cleanup() -> int:
            calls.append(1)
            file_cfg["cleanup_interval"] = 0
            return 0

        monkeypatch.setattr(file_manager, "cleanup", fake_cleanup)
        file_cfg["cleanup_interval"] = 0.01
        assert file_manager.start_cleanup_scheduler() is True

        await asyncio.wait_for(file_manager._cleanup_task, timeout=5)

        assert calls == [1]
        assert file_manager._cleanup_task is None

    async def test_invalid_interval_during_loop_uses_default(self, file_cfg, monkeypatch):
        """循环内读到非法间隔：按默认间隔继续，不退出"""
        state = {"round": 0}

        async def fake_cleanup() -> int:
            state["round"] += 1
            file_cfg["cleanup_interval"] = "later-invalid"
            return 0

        monkeypatch.setattr(file_manager, "cleanup", fake_cleanup)
        file_cfg["cleanup_interval"] = 0.01
        assert file_manager.start_cleanup_scheduler() is True
        try:
            for _ in range(200):
                if state["round"]:
                    break
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.03)
            assert file_manager._cleanup_task is not None
            assert not file_manager._cleanup_task.done()
        finally:
            await file_manager.stop_cleanup_scheduler()

    async def test_disabled_during_loop_skips_cleanup(self, file_cfg, monkeypatch):
        calls: list[int] = []

        async def fake_cleanup() -> int:
            calls.append(1)
            file_cfg["enabled"] = False
            return 0

        monkeypatch.setattr(file_manager, "cleanup", fake_cleanup)
        file_cfg["cleanup_interval"] = 0.01
        assert file_manager.start_cleanup_scheduler() is True
        try:
            for _ in range(200):
                if file_cfg["enabled"] is False:
                    break
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.05)
            assert calls == [1]
        finally:
            await file_manager.stop_cleanup_scheduler()

    async def test_removed_files_logged_and_cleanup_error_logged(self, file_cfg, monkeypatch):
        debug = self._capture_log(monkeypatch, "debug")
        warnings = self._capture_log(monkeypatch, "warning")
        state = {"round": 0}

        async def fake_cleanup() -> int:
            state["round"] += 1
            if state["round"] == 1:
                return 2
            raise RuntimeError("disk hiccup")

        monkeypatch.setattr(file_manager, "cleanup", fake_cleanup)
        file_cfg["cleanup_interval"] = 0.01
        assert file_manager.start_cleanup_scheduler() is True
        try:
            for _ in range(200):
                if warnings:
                    break
                await asyncio.sleep(0.01)
            assert debug and "2" in debug[0]
            assert warnings and "disk hiccup" in warnings[0]
        finally:
            await file_manager.stop_cleanup_scheduler()

    async def test_cancellation_inside_cleanup_ends_loop(self, file_cfg, monkeypatch):
        async def fake_cleanup() -> int:
            raise asyncio.CancelledError()

        monkeypatch.setattr(file_manager, "cleanup", fake_cleanup)
        file_cfg["cleanup_interval"] = 0.01
        assert file_manager.start_cleanup_scheduler() is True
        task = file_manager._cleanup_task

        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=5)

        assert task.cancelled()
        assert file_manager._cleanup_task is None
