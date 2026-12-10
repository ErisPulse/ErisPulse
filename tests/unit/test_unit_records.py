"""
事件台账单元测试

覆盖：
- api.call 归档（含脱敏摘要 / 拒绝路径 / ApiDSL 发射端到端）
- 入站事件归档（message 跳过、meta 心跳默认跳过、meta_events 开启后归档）
- 连接状态归档（适配器状态 / Bot 上下线 / WebSocket 连接断开）
- record 的有界化（detail 截断 / NUL 剥除 / 缓冲超限淘汰）
- 查询合并缓冲行（read-your-writes）与过滤（kind / platform / trace_id / 时间窗）
- enabled=false 全静默、保留策略裁剪
"""

import asyncio
import importlib
import os
import tempfile

import pytest

from ErisPulse.Core.Bases import BaseAdapter
from ErisPulse.Core.records import records
from ErisPulse.Core.storage import StorageManager

# importlib.import_module 返回真实子模块
# （Core.storage / Core.records 的包属性分别被 StorageManager / records 单例遮蔽）
_storage_module = importlib.import_module("ErisPulse.Core.storage")
_records_module = importlib.import_module("ErisPulse.Core.records")


@pytest.fixture
def temp_sm(monkeypatch):
    """用临时数据库替换全局 storage（records 为运行时导入）"""
    StorageManager._instance = None
    with tempfile.NamedTemporaryFile(mode="w", suffix=".db", delete=False) as f:
        temp_path = f.name
    try:
        manager = StorageManager.__new__(StorageManager)
        manager.db_path = temp_path
        manager._init_db()
        manager._initialized = True
        monkeypatch.setattr(_storage_module, "storage", manager)
        monkeypatch.setattr(_records_module, "storage", manager)
        records._table_ready = False
        records._append_count = 0
        records._next_retention_at = records._RETENTION_INTERVAL
        records._buffer.clear()
        records._flusher_started = False
        yield manager
    finally:
        # 取消可能仍存活的 flusher 后台任务：其落库失败路径会把行 requeue
        # 回共享缓冲（_buffer 为单例），跨测试污染后续 fixture 清空后的缓冲
        try:
            from ErisPulse.Core.Bases.storage import AsyncBridge
            from ErisPulse.runtime.tasks import cancel_owner_tasks

            AsyncBridge().run(cancel_owner_tasks("records", timeout=2))
        except Exception:
            pass
        StorageManager._instance = None
        records._buffer.clear()
        for ext in ["", "-wal", "-shm"]:
            fp = temp_path + ext
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except PermissionError:
                    pass


@pytest.fixture(autouse=True)
def enable_records(monkeypatch):
    """强制启用台账（不依赖外部配置文件）"""
    monkeypatch.setattr(
        type(records),
        "enabled",
        property(lambda self: True),
    )
    yield


@pytest.fixture(autouse=True)
def default_config(monkeypatch):
    """配置缺省（各开关回退默认值；开关类用例按需覆盖）"""
    monkeypatch.setattr(records, "_config", dict)
    yield


# ==================== api.call 归档 ====================


class TestApiCallRecords:
    def test_record_accepts_api_rows(self, temp_sm):
        records.record(
            "api",
            "get_user_info",
            direction="out",
            platform="onebot11",
            status="ok",
            duration_ms=12.3,
            detail={"params": {"user_id": "123"}},
            trace_id="t1",
        )
        rows = records.query(kind="api")
        assert len(rows) == 1
        row = rows[0]
        assert row["name"] == "get_user_info"
        assert row["direction"] == "out"
        assert row["status"] == "ok"
        assert row["duration_ms"] == 12.3
        assert row["detail"]["params"] == {"user_id": "123"}
        assert row["trace_id"] == "t1"

    def test_detail_truncated_and_nul_stripped(self, temp_sm):
        records.record(
            "api",
            "call\x00x",
            detail={"big": "x" * 5000},
        )
        records.flush()
        rows = records.query(kind="api")
        assert rows[0]["name"] == "callx"  # NUL 已剥除
        # 超限降级为可解析的单键结构，保留前缀内容
        assert "_truncated" in rows[0]["detail"]


class TestApiDslEmitsApiCall:
    """ApiDSL → api.call 生命周期 → 台账归档（端到端）"""

    class _Stub(BaseAdapter):
        _platform = "stubapi"

        async def start(self):
            pass

        async def shutdown(self):
            pass

        async def call_api(self, endpoint, **params):
            return {"status": "ok", "retcode": 0, "data": {}, "message_id": "m", "message": ""}

    @pytest.mark.asyncio
    async def test_call_archives_api_row(self, temp_sm):
        adapter = self._Stub()
        await adapter.Api.call("get_user_info", user_id="123", token="super-secret")
        await asyncio.sleep(0.05)  # fire 为后台发射，让事件循环跑一轮
        rows = records.query(kind="api")
        assert len(rows) == 1
        row = rows[0]
        assert row["name"] == "get_user_info"
        assert row["status"] == "ok"
        assert row["direction"] == "out"
        assert row["detail"]["params"]["token"] == "***"
        assert row["detail"]["params"]["user_id"] == "123"

    @pytest.mark.asyncio
    async def test_failed_call_archives_error(self, temp_sm):
        class _Fail(self._Stub):
            async def call_api(self, endpoint, **params):
                raise RuntimeError("boom")

        adapter = _Fail()
        with pytest.raises(RuntimeError):
            await adapter.Api.call("send_message", message="x")
        await asyncio.sleep(0.05)
        rows = records.query(kind="api")
        assert len(rows) == 1
        assert rows[0]["status"] == "failed"
        assert "boom" in rows[0]["detail"]["error"]


# ==================== 入站事件归档 ====================


class TestInboundEventRecords:
    def test_message_events_skipped(self, temp_sm):
        records._on_event_receive(
            {"platform": "p", "event_type": "message", "raw_event_type": "", "_trace_id": "t", "event": {"alt_message": "hi"}}
        )
        assert records.query(kind="event") == []

    def test_notice_event_archived_with_detail(self, temp_sm):
        records._on_event_receive(
            {
                "platform": "onebot11",
                "event_type": "notice",
                "raw_event_type": "group_increase",
                "_trace_id": "t2",
                "event": {
                    "detail_type": "group_increase",
                    "user_id": "u1",
                    "group_id": "g1",
                    "alt_message": "成员加入",
                    "token": "should-be-masked",
                },
            }
        )
        rows = records.query(kind="event")
        assert len(rows) == 1
        row = rows[0]
        assert row["direction"] == "in"
        assert row["name"] == "notice"
        assert row["detail"]["detail_type"] == "group_increase"
        assert row["detail"]["alt_message"] == "成员加入"
        assert row["detail"]["fields"]["token"] == "***"

    def test_meta_event_skipped_by_default(self, temp_sm):
        records._on_event_receive(
            {"platform": "p", "event_type": "meta", "raw_event_type": "heartbeat", "_trace_id": "t", "event": {}}
        )
        assert records.query(kind="event") == []

    def test_meta_event_archived_when_enabled(self, temp_sm, monkeypatch):
        monkeypatch.setattr(records, "_config", lambda: {"meta_events": True})
        records._on_event_receive(
            {"platform": "p", "event_type": "meta", "raw_event_type": "heartbeat", "_trace_id": "t", "event": {"detail_type": "heartbeat"}}
        )
        rows = records.query(kind="event")
        assert len(rows) == 1
        assert rows[0]["name"] == "meta"


# ==================== 连接状态归档 ====================


class TestConnectionRecords:
    def test_adapter_status_archived(self, temp_sm):
        records._on_connection({"platform": "onebot11", "status": "started"})
        rows = records.query(kind="connection")
        assert len(rows) == 1
        assert rows[0]["name"] == "started"
        assert rows[0]["platform"] == "onebot11"

    def test_bot_online_archives_bot_id(self, temp_sm):
        records._on_connection({"platform": "p", "bot_id": "b1", "status": "online"})
        rows = records.query(kind="connection")
        assert rows[0]["name"] == "online:b1"

    def test_websocket_disconnect_archives_reason(self, temp_sm):
        records._on_websocket(
            {"path": "/ws", "module_name": "demo", "reason": "client_disconnect"}
        )
        rows = records.query(kind="connection")
        assert rows[0]["name"] == "/ws"
        assert rows[0]["status"] == "client_disconnect"


# ==================== 开关与缓冲 ====================


class TestSwitchesAndBuffer:
    def test_disabled_records_nothing(self, temp_sm, monkeypatch):
        monkeypatch.setattr(
            type(records),
            "enabled",
            property(lambda self: False),
        )
        assert records.record("api", "x") is False
        assert records.query(kind="api") == []

    def test_api_switch_off_skips_api_rows(self, temp_sm, monkeypatch):
        monkeypatch.setattr(records, "_config", lambda: {"api": False})
        records._on_api_call({"action": "a", "platform": "p", "status": "ok"})
        assert records.query(kind="api") == []

    def test_buffer_overflow_drops_oldest(self, temp_sm, monkeypatch):

        monkeypatch.setattr(_records_module, "RECORDS_BUFFER_MAX_ROWS", 3)
        for i in range(5):
            records.record("api", f"n{i}")
        rows = records.query(kind="api")
        assert [r["name"] for r in rows] == ["n2", "n3", "n4"]

    def test_query_filters(self, temp_sm):
        records.record("api", "a1", platform="p1", trace_id="t1")
        records.record("event", "e1", platform="p2", trace_id="t2")
        records.record("connection", "c1", platform="p1")
        assert [r["name"] for r in records.query(kind="api")] == ["a1"]
        assert [r["name"] for r in records.query(platform="p1")] == ["a1", "c1"]
        assert [r["name"] for r in records.query(trace_id="t2")] == ["e1"]
        assert len(records.query(seconds=3600)) == 3
        assert records.query(seconds=-1) == []

    def test_retention_trims_and_expires(self, temp_sm, monkeypatch):
        monkeypatch.setattr(records, "_config", lambda: {"max_rows": 2, "ttl_hours": 0})
        monkeypatch.setattr(records, "_RETENTION_INTERVAL", 1)
        records._next_retention_at = 1
        for i in range(5):
            records.record("api", f"r{i}")

        async def _flush():
            await records.aflush()

        asyncio.run(_flush())
        # max_rows=2：仅保留最新两行
        names = [r["name"] for r in records.query(kind="api")]
        assert names == ["r3", "r4"]

    def test_query_order_stable_when_ts_equal(self, temp_sm, monkeypatch):
        """等 ts（Windows 时钟分辨率粗）时按插入序稳定排序，不翻车。"""
        monkeypatch.setattr(records, "_config", lambda: {"max_rows": 100, "ttl_hours": 0})
        import time as _time
        monkeypatch.setattr(_time, "time", lambda: 1700000000.0)
        for i in range(4):
            records.record("api", f"e{i}")

        async def _flush():
            await records.aflush()

        asyncio.run(_flush())
        names = [r["name"] for r in records.query(kind="api")]
        assert names == ["e0", "e1", "e2", "e3"]


# ==================== config.full.example 的 records 段 ====================


def test_full_example_contains_records_section():
    """config.full.example 含 records 配置节，字段与默认配置一致"""
    try:
        import tomllib as _toml
    except ModuleNotFoundError:  # Python 3.10：tomllib 是 3.11+ 标准库
        import tomli as _toml

    from ErisPulse.runtime import example_config
    from ErisPulse.runtime.frame_config import DEFAULT_ERISPULSE_CONFIG

    text = example_config.render_full_example()
    section = _toml.loads(text)["ErisPulse"]["records"]
    assert section == DEFAULT_ERISPULSE_CONFIG["records"]
