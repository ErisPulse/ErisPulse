"""
Event.get_file 事件附件直取单元测试

覆盖：ep: 段 / 平台 id 段 / 10002 段 / url 段 / bytes 段 / path 段、
inbound_pin 开关、空事件、越界 index、单段失败不炸整批、files 原始引用。
离线运行：桩适配器 + 桩 HTTP 客户端 + monkeypatch 文件配置，不触网、不读用户 config。
"""

import hashlib
import importlib
from pathlib import Path

import pytest

from ErisPulse.Core import adapter
from ErisPulse.Core import file as file_manager
from ErisPulse.Core.Bases.adapter import BaseAdapter
from ErisPulse.Core.Bases.errors import FileError
from ErisPulse.Core.Event.wrapper import Event

_PLATFORM = "getfileplat"


class _StubAdapter(BaseAdapter):
    """离线桩适配器：get_file 按 file_id / type 返回固定结果"""

    _platform = _PLATFORM

    def __init__(self):
        super().__init__()
        self.calls: list[tuple[str, dict]] = []

    async def call_api(self, endpoint: str, **params):
        self.calls.append((endpoint, params))
        if endpoint == "get_file":
            fid = params.get("file_id")
            if fid == "plat_unsupported":
                return self.make_error(retcode=10002, message="unsupported")
            typ = params.get("type", "url")
            payload = b"platform-bytes"
            data = {"name": "p.bin", "sha256": hashlib.sha256(payload).hexdigest()}
            if typ == "data":
                data["data"] = payload
            elif typ == "url":
                data["url"] = "https://files.example/p.bin"
            else:
                return self.make_error(retcode=10004, message="unsupported param")
            return self.make_response(data=data)
        return self.make_error(retcode=10002, message="unsupported")

    async def start(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass


@pytest.fixture
def file_cfg(tmp_path, monkeypatch):
    """隔离的文件配置（存储目录指向 tmp_path；file 模块与 frame_config 双点补丁）"""
    cfg = {
        "enabled": True,
        "dir": str(tmp_path / "files"),
        "quota_mb": 64,
        "ttl_hours": 168,
        "inbound_pin": False,
    }
    file_mod = importlib.import_module("ErisPulse.Core.file")
    monkeypatch.setattr(file_mod, "get_file_config", lambda: dict(cfg))
    frame_mod = importlib.import_module("ErisPulse.runtime.frame_config")
    monkeypatch.setattr(frame_mod, "get_file_config", lambda: dict(cfg))
    return cfg


@pytest.fixture
def stub():
    inst = _StubAdapter()
    saved = adapter._adapters.get(_PLATFORM)
    adapter._adapters[_PLATFORM] = inst
    yield inst
    if saved is not None:
        adapter._adapters[_PLATFORM] = saved
    else:
        adapter._adapters.pop(_PLATFORM, None)


class _StubClient:
    """离线桩 HTTP 客户端（记录调用，返回固定字节）"""

    def __init__(self, payload: bytes = b"downloaded", status: int = 200):
        self.payload = payload
        self.status = status
        self.urls: list[str] = []

    async def get(self, url, **kwargs):
        self.urls.append(url)
        payload, status = self.payload, self.status

        class _Resp:
            async def read(self):
                return payload

        _Resp.status = status
        return _Resp()


def _event(*segments) -> Event:
    return Event(
        {
            "id": "evt-1",
            "type": "message",
            "detail_type": "group",
            "platform": _PLATFORM,
            "self": {"platform": _PLATFORM, "user_id": "bot"},
            "group_id": "g1",
            "user_id": "u1",
            "message": list(segments),
        }
    )


def _seg(seg_type: str, **data) -> dict:
    return {"type": seg_type, "data": data}


class TestEpSegments:
    async def test_ep_id_data(self, file_cfg, stub):
        payload = b"ep-payload"
        fid = await file_manager.store(type="data", name="e.bin", data=payload)
        event = _event(_seg("image", file_id=fid))
        items = await event.get_file()
        assert isinstance(items, list) and len(items) == 1
        item = items[0]
        assert item["segment_type"] == "image"
        assert item["file_id"] == fid
        assert item["data"] == payload
        assert item["name"] == "e.bin"
        assert item["sha256"] == hashlib.sha256(payload).hexdigest()
        assert "error" not in item

    async def test_ep_id_path(self, file_cfg, stub):
        fid = await file_manager.store(type="data", name="e.bin", data=b"ep-path")
        event = _event(_seg("file", file_id=fid))
        item = await event.get_file(type="path", index=0)
        assert Path(item["path"]).read_bytes() == b"ep-path"
        assert item["file_id"] == fid

    async def test_ep_id_url_unsupported_is_error(self, file_cfg, stub):
        fid = await file_manager.store(type="data", name="e.bin", data=b"ep-url")
        event = _event(_seg("video", file_id=fid))
        item = await event.get_file(type="url", index=0)
        assert item["error"]
        assert "url" not in item
        assert item["file_id"] == fid

    async def test_ep_id_unknown_is_error(self, file_cfg, stub):
        event = _event(_seg("image", file_id="ep:" + "a" * 64))
        item = await event.get_file(index=0)
        assert item["error"]


class TestPlatformIdSegments:
    async def test_platform_id_url(self, file_cfg, stub):
        event = _event(_seg("image", file_id="plat_abc"))
        item = await event.get_file(type="url", index=0)
        assert item["url"] == "https://files.example/p.bin"
        assert item["file_id"] == "plat_abc"
        assert item["name"] == "p.bin"
        endpoint, params = stub.calls[-1]
        assert endpoint == "get_file"
        assert params["file_id"] == "plat_abc"
        assert params["type"] == "url"

    async def test_platform_id_data(self, file_cfg, stub):
        event = _event(_seg("audio", file_id="plat_abc"))
        item = await event.get_file(index=0)
        assert item["data"] == b"platform-bytes"
        assert item["sha256"] == hashlib.sha256(b"platform-bytes").hexdigest()
        assert item["file_id"] == "plat_abc"  # pin 默认关闭，不改写 id

    async def test_platform_id_10002_is_error_not_raise(self, file_cfg, stub):
        event = _event(_seg("file", file_id="plat_unsupported"))
        item = await event.get_file(index=0)
        assert item["error"]
        assert item["file_id"] == "plat_unsupported"
        assert "data" not in item

    async def test_platform_id_adapter_missing_is_error(self, file_cfg):
        event = _event(_seg("image", file_id="plat_abc"))
        item = await event.get_file(index=0)
        assert item["error"]


class TestUrlSegments:
    async def test_url_type_url_no_io(self, file_cfg, stub, monkeypatch):
        client = _StubClient()
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/a.png"))
        item = await event.get_file(type="url", index=0)
        assert item["url"] == "https://example.com/a.png"
        assert client.urls == []
        assert stub.calls == []
        assert item["file_id"] == ""

    async def test_url_type_data_downloads_via_client(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"url-bytes")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/a.png"))
        item = await event.get_file(index=0)
        assert item["data"] == b"url-bytes"
        assert item["sha256"] == hashlib.sha256(b"url-bytes").hexdigest()
        assert client.urls == ["https://example.com/a.png"]
        assert item["file_id"] == ""  # pin 默认关闭，不落盘

    async def test_url_type_path_stores_and_returns_path(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"url-to-path")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("file", file="https://example.com/f.bin", name="f.bin"))
        item = await event.get_file(type="path", index=0)
        assert Path(item["path"]).read_bytes() == b"url-to-path"
        assert item["file_id"].startswith("ep:")

    async def test_url_download_http_error_is_error(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"", status=404)
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/404"))
        item = await event.get_file(index=0)
        assert item["error"]
        assert "data" not in item


class TestBytesSegments:
    async def test_bytes_data(self, file_cfg, stub):
        event = _event(_seg("file", file=b"inline-bytes", name="i.bin"))
        item = await event.get_file(index=0)
        assert item["data"] == b"inline-bytes"
        assert item["name"] == "i.bin"
        assert item["sha256"] == hashlib.sha256(b"inline-bytes").hexdigest()
        assert item["file_id"] == ""

    async def test_bytes_path_stores(self, file_cfg, stub):
        event = _event(_seg("file", file=b"bytes-to-path"))
        item = await event.get_file(type="path", index=0)
        assert Path(item["path"]).read_bytes() == b"bytes-to-path"
        assert item["file_id"].startswith("ep:")

    async def test_bytes_url_unsupported_is_error(self, file_cfg, stub):
        event = _event(_seg("image", file=b"no-url"))
        item = await event.get_file(type="url", index=0)
        assert item["error"]
        assert "url" not in item


class TestPathSegments:
    async def test_path_data_reads_bytes(self, file_cfg, stub, tmp_path):
        src = tmp_path / "local.bin"
        src.write_bytes(b"local-bytes")
        event = _event(_seg("file", file=str(src)))
        item = await event.get_file(index=0)
        assert item["data"] == b"local-bytes"
        assert item["sha256"] == hashlib.sha256(b"local-bytes").hexdigest()
        assert item["file_id"] == ""

    async def test_path_path_returns_path(self, file_cfg, stub, tmp_path):
        src = tmp_path / "local.bin"
        src.write_bytes(b"x")
        event = _event(_seg("video", file=str(src)))
        item = await event.get_file(type="path", index=0)
        assert item["path"] == str(src)

    async def test_path_url_unsupported_is_error(self, file_cfg, stub, tmp_path):
        src = tmp_path / "local.bin"
        src.write_bytes(b"x")
        event = _event(_seg("file", file=str(src)))
        item = await event.get_file(type="url", index=0)
        assert item["error"]

    async def test_path_missing_data_is_error(self, file_cfg, stub, tmp_path):
        event = _event(_seg("file", file=str(tmp_path / "nope.bin")))
        item = await event.get_file(index=0)
        assert item["error"]


class TestInboundPin:
    async def test_pin_on_bytes_mints_ep_id(self, file_cfg, stub):
        file_cfg["inbound_pin"] = True
        payload = b"pin-me"
        event = _event(_seg("image", file=payload))
        item = await event.get_file(index=0)
        assert item["data"] == payload
        assert item["file_id"] == "ep:" + hashlib.sha256(payload).hexdigest()
        resolved = await file_manager.resolve(item["file_id"], "data")
        assert resolved["data"] == payload

    async def test_pin_off_no_store(self, file_cfg, stub):
        event = _event(_seg("image", file=b"no-pin"))
        item = await event.get_file(index=0)
        assert item["file_id"] == ""
        assert not Path(file_cfg["dir"]).exists() or not any(
            p.suffix != ".json" for p in Path(file_cfg["dir"]).iterdir()
        )

    async def test_pin_on_platform_id_rewrites_to_ep(self, file_cfg, stub):
        file_cfg["inbound_pin"] = True
        event = _event(_seg("audio", file_id="plat_abc"))
        item = await event.get_file(index=0)
        assert item["data"] == b"platform-bytes"
        assert item["file_id"] == "ep:" + hashlib.sha256(b"platform-bytes").hexdigest()

    async def test_pin_on_url_data_mints_ep_id(self, file_cfg, stub, monkeypatch):
        file_cfg["inbound_pin"] = True
        monkeypatch.setattr("ErisPulse.Core.client", _StubClient(payload=b"url-pin"))
        event = _event(_seg("image", file="https://example.com/p.png"))
        item = await event.get_file(index=0)
        assert item["file_id"] == "ep:" + hashlib.sha256(b"url-pin").hexdigest()

    async def test_pin_store_failure_keeps_item(self, file_cfg, stub, monkeypatch):
        file_cfg["inbound_pin"] = True

        async def _boom(**kwargs):
            raise FileError("store down")

        monkeypatch.setattr(file_manager, "store", _boom)
        event = _event(_seg("image", file=b"survivor"))
        item = await event.get_file(index=0)
        assert item["data"] == b"survivor"
        assert item["file_id"] == ""
        assert "error" not in item


class TestBatchAndIndex:
    async def test_empty_event(self, file_cfg, stub):
        event = _event({"type": "text", "data": {"text": "hi"}})
        assert await event.get_file() == []
        assert await event.get_file(index=0) is None

    async def test_index_out_of_range(self, file_cfg, stub):
        event = _event(_seg("image", file=b"a"))
        assert await event.get_file(index=1) is None
        assert await event.get_file(index=-1) is None

    async def test_index_returns_single_dict(self, file_cfg, stub):
        event = _event(_seg("image", file=b"a"), _seg("file", file=b"b"))
        item = await event.get_file(index=1)
        assert isinstance(item, dict)
        assert item["data"] == b"b"
        assert item["segment_type"] == "file"

    async def test_single_failure_does_not_break_batch(self, file_cfg, stub):
        event = _event(
            _seg("image", file_id="plat_unsupported"),
            _seg("file", file=b"good"),
            _seg("audio", file_id="ep:" + "b" * 64),
        )
        items = await event.get_file()
        assert len(items) == 3
        assert items[0]["error"]
        assert items[1]["data"] == b"good"
        assert "error" not in items[1]
        assert items[2]["error"]

    async def test_segment_without_source_is_error(self, file_cfg, stub):
        event = _event(_seg("image"))
        item = await event.get_file(index=0)
        assert item["error"]

    async def test_unknown_type_raises(self, file_cfg, stub):
        event = _event(_seg("image", file=b"a"))
        with pytest.raises(ValueError):
            await event.get_file(type="bogus")


class TestFilesProperty:
    def test_files_returns_raw_references(self, file_cfg, stub):
        media = _seg("image", file=b"a")
        text = {"type": "text", "data": {"text": "hi"}}
        event = _event(text, media)
        files = event.files
        assert files == [media]
        assert files[0] is media

    def test_files_empty_without_media(self, file_cfg, stub):
        assert _event().files == []
        assert _event({"type": "text", "data": {"text": "x"}}).files == []

    def test_files_covers_four_media_types(self, file_cfg, stub):
        segs = [_seg(t, file=b"x") for t in ("image", "audio", "video", "file")]
        event = _event(*segs)
        assert event.files == segs
