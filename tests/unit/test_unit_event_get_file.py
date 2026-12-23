"""
Event 事件附件直取单元测试（files / get_files / get_file 三件套）

覆盖：ep: 段 / 平台 id 段 / 10002 段 / url 段 / bytes 段 / path 段、
平台 id 解析失败回退段内 URL、
返回项恒含 ep: 规范 id 与 source_file_id、data/path/url/ref 四种载荷、
同事件实例缓存、inbound_pin 到达预取（Future 共享与失败重试）、
空事件、单段失败不炸整批、files 原始引用。
离线运行：桩适配器 + 桩 HTTP 客户端 + monkeypatch 文件配置，不触网、不读用户 config。
"""

import asyncio
import hashlib
import importlib
from pathlib import Path

import pytest

from ErisPulse.Core import adapter
from ErisPulse.Core import file as file_manager
from ErisPulse.Core.Bases.adapter import BaseAdapter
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
        if endpoint != "get_file":
            return self.make_error(retcode=10002, message="unsupported")
        fid = params.get("file_id")
        typ = params.get("type", "url")
        if fid == "plat_unsupported":
            return self.make_error(retcode=10002, message="unsupported")
        if fid == "plat_url_only":
            if typ != "url":
                return self.make_error(retcode=10004, message="unsupported param")
            return self.make_response(
                data={"name": "u.bin", "url": "https://files.example/u.bin"}
            )
        payload = b"platform-bytes"
        data = {"name": "p.bin", "sha256": hashlib.sha256(payload).hexdigest()}
        if typ == "data":
            data["data"] = payload
        elif typ == "url":
            data["url"] = "https://files.example/p.bin"
        else:
            return self.make_error(retcode=10004, message="unsupported param")
        return self.make_response(data=data)

    async def start(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass


@pytest.fixture
def file_cfg(tmp_path, monkeypatch):
    """隔离的文件配置（存储目录指向 tmp_path；file / frame_config / wrapper 三点补丁）"""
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
    # 事件包装器经单值入口读预取开关（无整树快照开销），补丁需同时覆盖 get_file_value
    monkeypatch.setattr(frame_mod, "get_file_value", lambda key, default=None: cfg.get(key, default))
    wrapper_mod = importlib.import_module("ErisPulse.Core.Event.wrapper")
    monkeypatch.setattr(wrapper_mod, "get_file_value", lambda key, default=None: cfg.get(key, default))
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
    """离线桩 HTTP 客户端（记录调用，按状态序列返回固定字节）"""

    def __init__(self, payload: bytes = b"downloaded", statuses: list[int] | None = None):
        self.payload = payload
        self.statuses = list(statuses or [200])
        self.urls: list[str] = []

    async def get(self, url, **kwargs):
        self.urls.append(url)
        if len(self.statuses) > 1:
            status = self.statuses.pop(0)
        else:
            status = self.statuses[0]
        payload = self.payload

        class _Resp:
            def __init__(self, status: int, payload: bytes):
                self.status = status
                self._payload = payload

            async def read(self):
                return self._payload

        return _Resp(status, payload)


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


def _ep(payload: bytes) -> str:
    return "ep:" + hashlib.sha256(payload).hexdigest()


def _item_keys() -> set[str]:
    return {"segment_type", "name", "file_id", "source_file_id", "sha256", "size"}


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


class TestGetFiles:
    async def test_ep_source_data(self, file_cfg, stub):
        payload = b"ep-payload"
        fid = await file_manager.store(type="data", name="e.bin", data=payload)
        items = await _event(_seg("image", file_id=fid)).get_files()
        assert len(items) == 1
        item = items[0]
        assert item["segment_type"] == "image"
        assert item["name"] == "e.bin"
        assert item["file_id"] == fid
        assert item["source_file_id"] == ""
        assert item["sha256"] == hashlib.sha256(payload).hexdigest()
        assert item["size"] == len(payload)
        assert item["data"] == payload
        assert "error" not in item

    async def test_bytes_source_mints_ep(self, file_cfg, stub):
        item = (await _event(_seg("file", file=b"inline-bytes", name="i.bin")).get_files())[0]
        assert item["file_id"] == _ep(b"inline-bytes")
        assert item["source_file_id"] == ""
        assert item["data"] == b"inline-bytes"
        assert item["size"] == len(b"inline-bytes")
        assert item["sha256"] == hashlib.sha256(b"inline-bytes").hexdigest()
        assert item["name"] == "i.bin"

    async def test_url_source_data(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"url-bytes")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        item = (await _event(_seg("image", file="https://example.com/a.png")).get_files())[0]
        assert item["data"] == b"url-bytes"
        assert item["file_id"] == _ep(b"url-bytes")
        assert item["size"] == len(b"url-bytes")
        assert client.urls == ["https://example.com/a.png"]

    async def test_path_source_data(self, file_cfg, stub, tmp_path):
        src = tmp_path / "local.bin"
        src.write_bytes(b"local-bytes")
        item = (await _event(_seg("file", file=str(src))).get_files())[0]
        assert item["data"] == b"local-bytes"
        assert item["file_id"] == _ep(b"local-bytes")
        assert item["name"] == "local.bin"

    async def test_platform_source_data(self, file_cfg, stub):
        item = (await _event(_seg("audio", file_id="plat_abc")).get_files())[0]
        assert item["data"] == b"platform-bytes"
        assert item["file_id"] == _ep(b"platform-bytes")
        assert item["source_file_id"] == "plat_abc"
        assert item["name"] == "p.bin"
        types = [params.get("type") for _, params in stub.calls]
        assert types == ["data"]

    async def test_empty_event(self, file_cfg, stub):
        event = _event(_seg("text", text="hi"))
        assert await event.get_files() == []
        assert await event.get_file() is None

    async def test_unknown_type_raises(self, file_cfg, stub):
        event = _event(_seg("image", file=b"a"))
        with pytest.raises(ValueError):
            await event.get_files(type="bogus")
        with pytest.raises(ValueError):
            await event.get_file(type="bogus")


class TestGetFile:
    async def test_get_file_returns_first(self, file_cfg, stub):
        event = _event(_seg("image", file=b"first"), _seg("file", file=b"second"))
        first = await event.get_file()
        assert first is not None
        assert first["data"] == b"first"
        assert first["segment_type"] == "image"

    async def test_get_file_none_without_media(self, file_cfg, stub):
        assert await _event().get_file() is None


class TestPathPayload:
    async def test_url_source_path(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"url-to-path")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("file", file="https://example.com/f.bin", name="f.bin"))
        item = (await event.get_files(type="path"))[0]
        assert Path(item["path"]).read_bytes() == b"url-to-path"
        assert item["file_id"] == _ep(b"url-to-path")
        assert item["size"] == len(b"url-to-path")
        assert "data" not in item and "url" not in item

    async def test_platform_id_path_from_data_resolution(self, file_cfg, stub):
        item = (await _event(_seg("video", file_id="plat_abc")).get_files(type="path"))[0]
        assert Path(item["path"]).read_bytes() == b"platform-bytes"
        assert item["source_file_id"] == "plat_abc"
        types = [params.get("type") for _, params in stub.calls]
        assert types == ["data"]

    async def test_ep_source_path(self, file_cfg, stub):
        fid = await file_manager.store(type="data", name="e.bin", data=b"ep-path")
        item = (await _event(_seg("file", file_id=fid)).get_files(type="path"))[0]
        assert Path(item["path"]).read_bytes() == b"ep-path"
        assert item["file_id"] == fid


class TestUrlPayload:
    async def test_url_source_url(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"u")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/a.png"))
        item = (await event.get_files(type="url"))[0]
        assert item["url"] == "https://example.com/a.png"
        assert item["file_id"] == _ep(b"u")
        assert "data" not in item

    async def test_platform_id_url_from_adapter_once(self, file_cfg, stub):
        event = _event(_seg("image", file_id="plat_abc"))
        item = (await event.get_files(type="url"))[0]
        assert item["url"] == "https://files.example/p.bin"
        assert item["file_id"].startswith("ep:")
        assert item["source_file_id"] == "plat_abc"
        await event.get_files(type="url")
        url_calls = [
            params
            for endpoint, params in stub.calls
            if endpoint == "get_file" and params.get("type") == "url"
        ]
        assert len(url_calls) == 1

    async def test_platform_url_only_adapter_falls_back_to_url_transfer(
        self, file_cfg, stub, monkeypatch
    ):
        client = _StubClient(payload=b"from-url")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file_id="plat_url_only"))
        item = (await event.get_files(type="url"))[0]
        assert item["url"] == "https://files.example/u.bin"
        assert item["file_id"] == _ep(b"from-url")
        assert client.urls == ["https://files.example/u.bin"]

    async def test_bytes_source_url_is_error(self, file_cfg, stub):
        item = (await _event(_seg("image", file=b"no-url")).get_files(type="url"))[0]
        assert item["error"]
        assert "url" not in item
        assert item["file_id"] == _ep(b"no-url")

    async def test_ep_source_url_is_error(self, file_cfg, stub):
        fid = await file_manager.store(type="data", name="e.bin", data=b"ep-url")
        item = (await _event(_seg("video", file_id=fid)).get_files(type="url"))[0]
        assert item["error"]
        assert "url" not in item
        assert item["file_id"] == fid


class TestRefPayload:
    async def test_ref_carries_no_payload(self, file_cfg, stub):
        event = _event(_seg("image", file=b"ref-bytes", name="r.bin"))
        item = (await event.get_files(type="ref"))[0]
        assert "data" not in item and "path" not in item and "url" not in item
        assert item["file_id"] == _ep(b"ref-bytes")
        assert item["name"] == "r.bin"
        assert item["sha256"] == hashlib.sha256(b"ref-bytes").hexdigest()
        assert item["size"] == len(b"ref-bytes")
        assert "error" not in item

    async def test_ref_platform_source_id(self, file_cfg, stub):
        item = (await _event(_seg("audio", file_id="plat_abc")).get_files(type="ref"))[0]
        assert item["source_file_id"] == "plat_abc"
        assert item["file_id"] == _ep(b"platform-bytes")

    async def test_item_keys_always_present(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"k")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(
            _seg("image", file=b"a"),
            _seg("audio", file_id="plat_abc"),
            _seg("video", file="https://example.com/v.mp4"),
        )
        items = await event.get_files(type="ref")
        assert len(items) == 3
        for item in items:
            assert _item_keys() <= set(item)
            assert item["file_id"].startswith("ep:")
            assert item["sha256"]
            assert item["size"] > 0
            assert "error" not in item


class TestCache:
    async def test_repeated_calls_do_not_redownload(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"cache")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/c.png"))
        await event.get_files()
        await event.get_files(type="path")
        await event.get_file()
        assert client.urls == ["https://example.com/c.png"]

    async def test_platform_calls_cached(self, file_cfg, stub):
        event = _event(_seg("audio", file_id="plat_abc"))
        await event.get_files()
        await event.get_files(type="data")
        assert len([1 for endpoint, _ in stub.calls if endpoint == "get_file"]) == 1


class TestInboundPrefetch:
    async def test_prefetch_shares_future_between_calls(self, file_cfg, stub, monkeypatch):
        file_cfg["inbound_pin"] = True
        client = _StubClient(payload=b"prefetch")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/p.png"))
        assert event._file_prefetch is not None
        first, second = await asyncio.gather(event.get_files(), event.get_files())
        assert client.urls == ["https://example.com/p.png"]
        assert first[0]["data"] == b"prefetch"
        assert second[0]["file_id"] == first[0]["file_id"]

    async def test_prefetch_failure_retried_on_consumption(
        self, file_cfg, stub, monkeypatch
    ):
        file_cfg["inbound_pin"] = True
        client = _StubClient(payload=b"retry", statuses=[404, 200])
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/r.png"))
        item = (await event.get_files())[0]
        assert item["data"] == b"retry"
        assert len(client.urls) == 2

    async def test_prefetch_failure_retried_only_once(self, file_cfg, stub, monkeypatch):
        file_cfg["inbound_pin"] = True
        client = _StubClient(payload=b"", statuses=[404])
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/r.png"))
        first = (await event.get_files())[0]
        second = (await event.get_files())[0]
        assert first["error"] and second["error"]
        assert len(client.urls) == 2

    async def test_prefetch_off_no_io_at_construction(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"lazy")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/o.png"))
        assert event._file_prefetch is None
        assert client.urls == []
        item = (await event.get_files())[0]
        assert item["data"] == b"lazy"
        assert client.urls == ["https://example.com/o.png"]

    def test_prefetch_skipped_without_running_loop(self, file_cfg, monkeypatch):
        file_cfg["inbound_pin"] = True
        client = _StubClient(payload=b"no-loop")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(_seg("image", file="https://example.com/n.png"))
        assert event._file_prefetch is None
        assert client.urls == []


class TestPlatformIdUrlFallback:
    async def test_10002_with_segment_url_downloads(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"cdn-bytes")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(
            _seg("image", file_id="plat_unsupported", url="https://cdn.example/a.png")
        )
        item = (await event.get_files())[0]
        assert item["data"] == b"cdn-bytes"
        assert item["file_id"] == _ep(b"cdn-bytes")
        assert item["source_file_id"] == "plat_unsupported"
        assert item["size"] == len(b"cdn-bytes")
        assert "error" not in item
        assert client.urls == ["https://cdn.example/a.png"]

    async def test_10002_with_segment_file_url_downloads(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"cdn-file-bytes")
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(
            _seg("file", file_id="plat_unsupported", file="https://cdn.example/f.bin")
        )
        item = (await event.get_files(type="path"))[0]
        assert Path(item["path"]).read_bytes() == b"cdn-file-bytes"
        assert item["file_id"] == _ep(b"cdn-file-bytes")
        assert client.urls == ["https://cdn.example/f.bin"]

    async def test_10002_without_url_keeps_error_in_batch(self, file_cfg, stub):
        event = _event(
            _seg("image", file_id="plat_unsupported"),
            _seg("file", file=b"good"),
        )
        items = await event.get_files()
        assert len(items) == 2
        assert items[0]["error"]
        assert items[0]["source_file_id"] == "plat_unsupported"
        assert "data" not in items[0]
        assert items[1]["data"] == b"good"
        assert "error" not in items[1]

    async def test_fallback_download_failure_marks_error(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"", statuses=[404])
        monkeypatch.setattr("ErisPulse.Core.client", client)
        event = _event(
            _seg("image", file_id="plat_unsupported", url="https://cdn.example/404.png")
        )
        item = (await event.get_files())[0]
        assert item["error"]
        assert "data" not in item


class TestFailures:
    async def test_single_failure_does_not_break_batch(self, file_cfg, stub):
        event = _event(
            _seg("image", file_id="plat_unsupported"),
            _seg("file", file=b"good"),
            _seg("audio", file_id="ep:" + "b" * 64),
        )
        items = await event.get_files()
        assert len(items) == 3
        assert items[0]["error"]
        assert items[1]["data"] == b"good"
        assert "error" not in items[1]
        assert items[2]["error"]
        for item in items:
            assert _item_keys() <= set(item)

    async def test_platform_10002_marks_error(self, file_cfg, stub):
        item = (await _event(_seg("file", file_id="plat_unsupported")).get_files())[0]
        assert item["error"]
        assert item["source_file_id"] == "plat_unsupported"
        assert "data" not in item

    async def test_segment_without_source_is_error(self, file_cfg, stub):
        item = (await _event(_seg("image")).get_files())[0]
        assert item["error"]
        assert item["file_id"] == ""

    async def test_adapter_missing_is_error(self, file_cfg):
        item = (await _event(_seg("image", file_id="plat_abc")).get_files())[0]
        assert item["error"]

    async def test_http_error_is_error(self, file_cfg, stub, monkeypatch):
        client = _StubClient(payload=b"", statuses=[404])
        monkeypatch.setattr("ErisPulse.Core.client", client)
        item = (await _event(_seg("image", file="https://example.com/404")).get_files())[0]
        assert item["error"]
        assert "data" not in item

    async def test_missing_local_path_is_error(self, file_cfg, stub, tmp_path):
        item = (
            await _event(_seg("file", file=str(tmp_path / "nope.bin"))).get_files()
        )[0]
        assert item["error"]
