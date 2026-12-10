"""媒体源 ep: 归一单元测试：file 子系统只持有 id 到资源的映射，不参与发送编排。

覆盖：ep: 经映射归一为本地资源进直传段、url/path/bytes 原样透传、
发送路径不触发 upload_file、ep: 解析失败快速失败、四种媒体段类型。
"""

import hashlib
from pathlib import Path

import pytest

from ErisPulse.Core import file as file_manager
from ErisPulse.Core.Bases.adapter import BaseAdapter, SendDSL


class _SendAdapter(BaseAdapter):
    """记录 Raw_ob12 消息段与 call_api 调用的桩适配器"""

    _platform = "sendstub"

    def __init__(self, native: bool):
        super().__init__()
        self.native = native
        self.calls: list[tuple[str, dict]] = []
        self.sent: list[list[dict]] = []

    async def call_api(self, endpoint: str, **params):
        self.calls.append((endpoint, params))
        if endpoint == "upload_file":
            if self.native:
                return self.make_response(data={"file_id": "platform_file_1"})
            return self.make_error(retcode=10002, message="unsupported")
        return self.make_response(data={"echo": endpoint})

    class Send(SendDSL):
        def Raw_ob12(self, message, **kwargs):
            import asyncio

            adapter = self._adapter
            adapter.sent.append(message if isinstance(message, list) else [message])

            async def _ok():
                return adapter.make_response(data={"message_id": "m1"})

            return asyncio.ensure_future(_ok())

    async def start(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass


@pytest.fixture
def file_cfg(tmp_path, monkeypatch):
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
def native():
    return _SendAdapter(native=True)


@pytest.fixture
def plain():
    return _SendAdapter(native=False)


class TestMappingOnly:
    async def test_ep_id_resolved_to_local_resource(self, file_cfg, plain):
        payload = b"img bytes"
        fid = await file_manager.store(type="data", name="a.png", data=payload)
        r = await plain.Send.To("user", "1").Image(fid)
        assert r["status"] == "ok"
        seg = plain.sent[-1][0]
        assert seg["type"] == "image"
        assert Path(seg["data"]["file"]).read_bytes() == payload
        assert "file_id" not in seg["data"]

    async def test_send_never_uploads_even_on_native_adapter(self, file_cfg, native):
        fid = await file_manager.store(type="data", name="a.png", data=b"img")
        r = await native.Send.To("user", "1").Image(fid)
        assert r["status"] == "ok"
        assert native.calls == []
        assert "file_id" not in native.sent[-1][0]["data"]

    async def test_url_passthrough_unchanged(self, file_cfg, plain):
        r = await plain.Send.To("user", "1").Image("https://example.com/i.png")
        assert r["status"] == "ok"
        assert plain.sent[-1][0]["data"]["file"] == "https://example.com/i.png"
        assert plain.calls == []

    async def test_path_passthrough_unchanged(self, file_cfg, plain, tmp_path):
        src = tmp_path / "p.png"
        src.write_bytes(b"path")
        r = await plain.Send.To("user", "1").Image(str(src))
        assert r["status"] == "ok"
        assert plain.sent[-1][0]["data"]["file"] == str(src)

    async def test_bytes_passthrough_unchanged(self, file_cfg, plain):
        r = await plain.Send.To("user", "1").Image(b"raw")
        assert r["status"] == "ok"
        assert plain.sent[-1][0]["data"]["file"] == b"raw"

    async def test_filename_preserved(self, file_cfg, plain):
        fid = await file_manager.store(type="data", name="d.pdf", data=b"pdf")
        r = await plain.Send.To("user", "1").File(fid, filename="d.pdf")
        assert r["status"] == "ok"
        seg = plain.sent[-1][0]
        assert seg["type"] == "file"
        assert seg["data"]["filename"] == "d.pdf"

    async def test_voice_video_segment_types(self, file_cfg, plain):
        await plain.Send.To("user", "1").Voice(b"v")
        assert plain.sent[-1][0]["type"] == "audio"
        await plain.Send.To("user", "1").Video(b"v")
        assert plain.sent[-1][0]["type"] == "video"


class TestFailureSemantics:
    async def test_unknown_ep_id_fails_fast(self, file_cfg, native):
        r = await native.Send.To("user", "1").Image("ep:" + "f" * 64)
        assert r["status"] == "failed"
        assert r["retcode"] == 10001
        assert native.sent == []

    async def test_disabled_file_rejects_ep_id(self, file_cfg, native):
        file_cfg["enabled"] = False
        fid = "ep:" + hashlib.sha256(b"x").hexdigest()
        r = await native.Send.To("user", "1").Image(fid)
        assert r["status"] == "failed"
        assert native.sent == []
