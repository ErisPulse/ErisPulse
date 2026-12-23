"""OB12 分片动作框架默认实现单元测试：prepare/transfer/finish 闭环与分片下载。

覆盖：10002 兜底闭环、sha256 校验、偏移连续性、总大小一致、会话未知/过期、
原生适配器透传、分片下载 meta 与切片、禁用快速失败。
"""

import hashlib
import time

import pytest

from ErisPulse.Core import file as file_manager
from ErisPulse.Core.Bases.adapter import BaseAdapter


class _PlainAdapter(BaseAdapter):
    """无原生文件能力的适配器（分片动作返回 10002）"""

    _platform = "plainfrag"

    def __init__(self):
        super().__init__()
        self.calls: list[tuple[str, dict]] = []

    async def call_api(self, endpoint: str, **params):
        self.calls.append((endpoint, params))
        if endpoint in ("upload_file_fragmented", "get_file_fragmented"):
            return self.make_error(retcode=10002, message="unsupported")
        return self.make_response(data={"echo": endpoint})

    async def start(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass


class _NativeAdapter(_PlainAdapter):
    """原生分片能力适配器（透传守护）"""

    _platform = "nativefrag"

    async def call_api(self, endpoint: str, **params):
        self.calls.append((endpoint, params))
        if endpoint == "upload_file_fragmented":
            stage = params.get("stage")
            if stage == "prepare":
                return self.make_response(data={"file_id": "native_sess"})
            if stage == "finish":
                return self.make_response(data={"file_id": "native_file"})
            return self.make_response(data={})
        if endpoint == "get_file_fragmented":
            return self.make_response(data={"name": "n.bin", "total_size": 3, "sha256": "x"})
        return self.make_response(data={"echo": endpoint})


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
def plain():
    return _PlainAdapter()


@pytest.fixture
def native():
    return _NativeAdapter()


class TestUploadFragmentedLoop:
    async def test_closed_loop(self, file_cfg, plain):
        payload = b"0123456789abcdef"
        p = await plain.Api.upload_file_fragmented_prepare("f.bin", len(payload))
        assert p["status"] == "ok"
        sess = p["data"]["file_id"]
        t1 = await plain.Api.upload_file_fragmented_transfer(sess, 0, payload[:8])
        assert t1["status"] == "ok"
        t2 = await plain.Api.upload_file_fragmented_transfer(sess, 8, payload[8:])
        assert t2["status"] == "ok"
        f = await plain.Api.upload_file_fragmented_finish(sess, hashlib.sha256(payload).hexdigest())
        assert f["status"] == "ok"
        fid = f["data"]["file_id"]
        assert fid == "ep:" + hashlib.sha256(payload).hexdigest()
        g = await plain.Api.get_file(fid, "data")
        assert g["data"]["data"] == payload

    async def test_sha256_mismatch_rejected(self, file_cfg, plain):
        p = await plain.Api.upload_file_fragmented_prepare("f.bin", 4)
        sess = p["data"]["file_id"]
        await plain.Api.upload_file_fragmented_transfer(sess, 0, b"abcd")
        f = await plain.Api.upload_file_fragmented_finish(sess, "0" * 64)
        assert f["status"] == "failed"

    async def test_finish_failure_keeps_session_for_retry(self, file_cfg, plain):
        payload = b"retry-after-failure"
        p = await plain.Api.upload_file_fragmented_prepare("f.bin", len(payload))
        sess = p["data"]["file_id"]
        await plain.Api.upload_file_fragmented_transfer(sess, 0, payload)
        failed = await plain.Api.upload_file_fragmented_finish(sess, "0" * 64)
        assert failed["status"] == "failed"
        retried = await plain.Api.upload_file_fragmented_finish(
            sess, hashlib.sha256(payload).hexdigest()
        )
        assert retried["status"] == "ok"
        assert retried["data"]["file_id"] == "ep:" + hashlib.sha256(payload).hexdigest()

    async def test_prepare_over_max_file_rejected(self, file_cfg, plain):
        file_cfg["max_file_mb"] = 1 / 1024  # 1024 字节
        p = await plain.Api.upload_file_fragmented_prepare("big.bin", 2048)
        assert p["status"] == "failed"

    async def test_non_contiguous_offset_rejected(self, file_cfg, plain):
        p = await plain.Api.upload_file_fragmented_prepare("f.bin", 8)
        sess = p["data"]["file_id"]
        t = await plain.Api.upload_file_fragmented_transfer(sess, 4, b"abcd")
        assert t["status"] == "failed"

    async def test_size_mismatch_rejected(self, file_cfg, plain):
        p = await plain.Api.upload_file_fragmented_prepare("f.bin", 8)
        sess = p["data"]["file_id"]
        await plain.Api.upload_file_fragmented_transfer(sess, 0, b"abcd")
        f = await plain.Api.upload_file_fragmented_finish(sess, hashlib.sha256(b"abcd").hexdigest())
        assert f["status"] == "failed"

    async def test_unknown_session_rejected(self, file_cfg, plain):
        t = await plain.Api.upload_file_fragmented_transfer("epfrag:nope", 0, b"x")
        assert t["status"] == "failed"
        f = await plain.Api.upload_file_fragmented_finish("epfrag:nope", "0" * 64)
        assert f["status"] == "failed"

    async def test_session_expires(self, file_cfg, plain, monkeypatch):
        import importlib

        file_mod = importlib.import_module("ErisPulse.Core.file")
        monkeypatch.setattr(file_mod, "FILE_FRAG_SESSION_TTL_SECS", 0.0)
        p = await plain.Api.upload_file_fragmented_prepare("f.bin", 4)
        sess = p["data"]["file_id"]
        time.sleep(0.01)
        t = await plain.Api.upload_file_fragmented_transfer(sess, 0, b"abcd")
        assert t["status"] == "failed"

    async def test_disabled_fails(self, file_cfg, plain):
        file_cfg["enabled"] = False
        p = await plain.Api.upload_file_fragmented_prepare("f.bin", 4)
        assert p["status"] == "failed"


class TestGetFragmented:
    async def test_prepare_and_transfer(self, file_cfg, plain):
        payload = b"0123456789"
        fid = await file_manager.store(type="data", name="g.bin", data=payload)
        p = await plain.Api.get_file_fragmented_prepare(fid)
        assert p["status"] == "ok"
        assert p["data"]["total_size"] == len(payload)
        assert p["data"]["sha256"] == hashlib.sha256(payload).hexdigest()
        t = await plain.Api.get_file_fragmented_transfer(fid, 2, 4)
        assert t["status"] == "ok"
        assert t["data"]["data"] == payload[2:6]

    async def test_platform_id_not_framework_resolved(self, file_cfg, plain):
        p = await plain.Api.get_file_fragmented_prepare("platform_abc")
        assert p["status"] == "failed"
        assert p["retcode"] == 10002


class TestNativePassthrough:
    async def test_native_prepare_passthrough(self, file_cfg, native):
        p = await native.Api.upload_file_fragmented_prepare("f.bin", 4)
        assert p["data"]["file_id"] == "native_sess"
        assert native.calls[-1][0] == "upload_file_fragmented"

    async def test_native_finish_passthrough(self, file_cfg, native):
        f = await native.Api.upload_file_fragmented_finish("native_sess", "0" * 64)
        assert f["data"]["file_id"] == "native_file"
