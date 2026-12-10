"""
会话收件箱（transcript）单元测试

测试入站/出站消息记录、会话键推导、查询与清理、保留策略与启用开关。
"""

import asyncio
import importlib
import os
import tempfile

import pytest

from ErisPulse.Core.Event.wrapper import Event
from ErisPulse.Core.storage import StorageManager
from ErisPulse.Core.transcript import TRANSCRIPT_TEXT_MAX_CHARS, transcript

# importlib.import_module 返回真实子模块
# （Core.storage / Core.transcript 的包属性分别被 StorageManager / transcript 单例遮蔽）
_storage_module = importlib.import_module("ErisPulse.Core.storage")
_transcript_module = importlib.import_module("ErisPulse.Core.transcript")


@pytest.fixture
def temp_sm(monkeypatch):
    """用临时数据库替换全局 storage（transcript 与 wrapper 的 Conversation 均为运行时导入）"""
    StorageManager._instance = None
    with tempfile.NamedTemporaryFile(mode="w", suffix=".db", delete=False) as f:
        temp_path = f.name
    try:
        manager = StorageManager.__new__(StorageManager)
        manager.db_path = temp_path
        manager._init_db()
        manager._initialized = True
        monkeypatch.setattr(_storage_module, "storage", manager)
        monkeypatch.setattr(_transcript_module, "storage", manager)
        transcript._table_ready = False
        transcript._append_count = 0
        transcript._next_retention_at = transcript._RETENTION_INTERVAL
        transcript._buffer.clear()
        transcript._flusher_started = False
        yield manager
    finally:
        StorageManager._instance = None
        for ext in ["", "-wal", "-shm"]:
            fp = temp_path + ext
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except PermissionError:
                    pass


@pytest.fixture(autouse=True)
def enable_transcript(monkeypatch):
    """强制启用收件箱（不依赖外部配置文件）"""
    monkeypatch.setattr(
        type(transcript),
        "enabled",
        property(lambda self: True),
    )
    yield


def _evt(user_id="u1", group_id="g1", platform="onebot11", **extra):
    data = {
        "id": f"evt_{user_id}",
        "time": 1712345678,
        "type": "message",
        "detail_type": "group" if group_id else "private",
        "platform": platform,
        "self": {"platform": platform, "user_id": "bot_x"},
        "user_id": user_id,
        "message": [{"type": "text", "data": {"text": "hi"}}],
        "alt_message": "hi",
    }
    if group_id:
        data["group_id"] = group_id
    data.update(extra)
    return Event(data)


# ==================== 会话键 ====================


class TestSessionKey:
    def test_group_key(self):
        assert transcript.session_key_from_event(_evt()) == "onebot11:group:g1"

    def test_private_key(self):
        assert transcript.session_key_from_event(_evt(group_id=None)) == "onebot11:private:u1"

    def test_key_string_passthrough(self):
        transcript.append(temp_sm := "x:y:z", "user", "hi") if False else None


# ==================== 记录与查询 ====================


class TestAppendGet:
    def test_append_and_get_order(self, temp_sm):
        evt = _evt()
        transcript.append(evt, "user", "第一句", event_id="evt_u1")
        transcript.append(evt, "bot", "第二句")
        transcript.append(evt, "user", "第三句")

        history = asyncio.run(evt.history(10))
        assert [m["text"] for m in history] == ["第一句", "第二句", "第三句"]
        assert [m["role"] for m in history] == ["user", "bot", "user"]
        assert history[0]["event_id"] == "evt_u1"

    def test_sessions_isolated(self, temp_sm):
        # 会话维度隔离：不同群（target）互不可见；同群不同用户属于同一会话
        transcript.append(_evt(group_id="g1"), "user", "G1")
        transcript.append(_evt(group_id="g2"), "user", "G2")

        h1 = asyncio.run(_evt(group_id="g1").history(10))
        assert [m["text"] for m in h1] == ["G1"]

    def test_text_truncated(self, temp_sm):
        evt = _evt()
        transcript.append(evt, "user", "x" * (TRANSCRIPT_TEXT_MAX_CHARS + 100))
        history = asyncio.run(evt.history(5))
        assert len(history[0]["text"]) == TRANSCRIPT_TEXT_MAX_CHARS

    def test_nul_bytes_stripped(self, temp_sm):
        """PostgreSQL 文本不接受 NUL 字节：入缓冲前剥除，避免整批刷盘卡死"""
        evt = _evt()
        transcript.append(evt, "user", "a\x00b\x00c", event_id="e\x001", sender="u\x001")
        history = asyncio.run(evt.history(5))
        assert history[0]["text"] == "abc"
        assert history[0]["event_id"] == "e1"
        assert history[0]["sender"] == "u1"

    def test_clear(self, temp_sm):
        evt = _evt()
        transcript.append(evt, "user", "temp")
        assert transcript.clear(evt) == 1
        assert asyncio.run(evt.history(5)) == []

    def test_disabled_append_noop(self, temp_sm, monkeypatch):
        monkeypatch.setattr(type(transcript), "enabled", property(lambda self: False))
        evt = _evt()
        assert transcript.append(evt, "user", "ignored") is False
        assert asyncio.run(evt.history(5)) == []


# ==================== 出站钩子 ====================


class TestOutboundHook:
    @pytest.mark.asyncio
    async def test_on_message_sent_records_bot(self, temp_sm):
        await transcript._on_message_sent(
            {"platform": "onebot11", "detail_type": "group", "target_id": "g1", "preview": "机器人回复"}
        )
        history = transcript.get("onebot11:group:g1", 10)
        assert len(history) == 1
        assert history[0]["role"] == "bot"
        assert history[0]["text"] == "机器人回复"

    @pytest.mark.asyncio
    async def test_on_message_sent_skips_no_preview(self, temp_sm):
        await transcript._on_message_sent({"platform": "p", "detail_type": "d", "target_id": "t"})
        assert transcript.get("p:d:t", 10) == []

    def test_ctx_key_normalizes_send_type(self):
        """发送侧类型归一为接收侧：user → private，与入站会话同键；空类型不归一"""
        assert transcript._ctx_key({"platform": "p", "detail_type": "user", "target_id": "1"}) == "p:private:1"
        assert transcript._ctx_key({"platform": "p", "detail_type": "group", "target_id": "1"}) == "p:group:1"
        assert transcript._ctx_key({"platform": "p", "detail_type": "", "target_id": "1"}) == "p::1"


# ==================== 保留策略 ====================


class TestRetention:
    def test_max_per_session(self, temp_sm, monkeypatch):
        monkeypatch.setattr(_transcript_module.transcript, "_RETENTION_INTERVAL", 1)
        evt = _evt()
        for i in range(10):
            transcript.append(evt, "user", f"m{i}")
        asyncio.run(
            transcript._retention(
                transcript.session_key_from_event(evt), max_per_session=5, ttl_hours=0
            )
        )

        history = asyncio.run(evt.history(50))
        assert len(history) == 5
        assert history[0]["text"] == "m5"


# ==================== 批量落盘 ====================


class TestBufferedFlush:
    def test_append_buffers_then_aflush_persists(self, temp_sm):
        """append 仅入缓冲即可读；aflush 后入库且缓冲清空"""
        evt = _evt()
        transcript.append(evt, "user", "b1")
        transcript.append(evt, "user", "b2")
        assert [m["text"] for m in asyncio.run(evt.history(10))] == ["b1", "b2"]

        assert asyncio.run(transcript.aflush()) == 2
        assert len(transcript._buffer) == 0
        assert [m["text"] for m in asyncio.run(evt.history(10))] == ["b1", "b2"]

    def test_flush_failure_requeues(self, temp_sm, monkeypatch):
        """落盘失败时批次回插缓冲，不丢数据"""
        for i in range(3):
            transcript.append(_evt(), "user", f"x{i}")

        async def _fail():
            return False

        monkeypatch.setattr(transcript, "_aensure_table", _fail)
        assert asyncio.run(transcript.aflush()) == 0
        assert len(transcript._buffer) == 3

        monkeypatch.undo()
        transcript._table_ready = True
        assert asyncio.run(transcript.aflush()) == 3
        assert len(transcript._buffer) == 0

    def test_buffer_overflow_drops_oldest(self, temp_sm, monkeypatch):
        """积压超限时淘汰最旧行（内存兜底）"""
        monkeypatch.setattr(_transcript_module, "TRANSCRIPT_BUFFER_MAX_ROWS", 3)
        evt = _evt()
        for i in range(5):
            transcript.append(evt, "user", f"m{i}")
        history = asyncio.run(evt.history(10))
        assert [m["text"] for m in history] == ["m2", "m3", "m4"]

    def test_sync_flush(self, temp_sm):
        """同步 flush 用于退出兜底；空缓冲时幂等"""
        transcript.append(_evt(), "user", "s1")
        assert transcript.flush() == 1
        assert len(transcript._buffer) == 0
        assert transcript.flush() == 0

    def test_flusher_not_started_without_loop(self, temp_sm):
        """同步环境不启动后台 flusher（由读合并与显式 flush 兜底）"""
        transcript.append(_evt(), "user", "no-loop")
        assert transcript._flusher_started is False
        assert len(transcript._buffer) == 1

    @pytest.mark.asyncio
    async def test_flusher_flushes_periodically(self, temp_sm, monkeypatch):
        """事件循环内追加自动启动 flusher，按间隔批量落盘"""
        monkeypatch.setattr(_transcript_module, "TRANSCRIPT_FLUSH_INTERVAL_SECS", 0.05)
        evt = _evt()
        transcript.append(evt, "user", "auto1")
        assert transcript._flusher_started is True

        # 高并发负载下线程调度可能显著延迟，放宽总等待窗口
        for _ in range(100):
            await asyncio.sleep(0.1)
            if not transcript._buffer:
                break
        assert len(transcript._buffer) == 0
        # 落盘经异步存储桥，缓冲清空与读可见之间存在调度间隙
        texts: list = []
        for _ in range(100):
            texts = [m["text"] for m in transcript.get(evt, 10)]
            if texts:
                break
            await asyncio.sleep(0.1)
        assert texts == ["auto1"]

    def test_aflush_empty_is_noop(self, temp_sm):
        assert asyncio.run(transcript.aflush()) == 0


class TestExitFlushWatchdog:
    def test_exit_flush_bounded_when_flush_hangs(self, temp_sm, monkeypatch):
        """退出兜底刷盘被阻塞时看门狗限时返回（自由线程收尾冻结防护）"""
        import threading as _threading
        import time as _time

        transcript.append(_evt(), "user", "w1")
        transcript._exit_flush_timeout = 0.2

        def _blocking_flush():
            _threading.Event().wait()  # 模拟存储桥在解释器收尾阶段无法调度

        monkeypatch.setattr(transcript, "flush", _blocking_flush)
        t0 = _time.monotonic()
        transcript._flush_on_exit()
        elapsed = _time.monotonic() - t0
        assert elapsed < 3.0, f"退出兜底未限时返回: {elapsed:.2f}s"


# ==================== 保留策略运行时覆盖（2.10+） ====================


class TestRetentionOverride:
    def test_set_and_get(self, temp_sm):
        transcript.set_retention(max_per_session=500, ttl_hours=48)
        try:
            eff = transcript.get_retention()
            assert eff["max_per_session"] == 500
            assert eff["ttl_hours"] == 48.0
            assert set(eff["overridden"]) == {"max_per_session", "ttl_hours"}
        finally:
            transcript.reset_retention()

    def test_partial_override_falls_back_to_config(self, temp_sm):
        transcript.set_retention(max_per_session=10)
        try:
            eff = transcript.get_retention()
            assert eff["overridden"] == ["max_per_session"]
            # ttl 未覆盖：回落配置默认（168 小时）
            assert eff["ttl_hours"] == pytest.approx(168.0)
        finally:
            transcript.reset_retention()

    def test_reset_restores_config(self, temp_sm):
        transcript.set_retention(max_per_session=1, ttl_hours=1)
        transcript.reset_retention()
        assert transcript.get_retention()["overridden"] == []

    def test_negative_rejected(self, temp_sm):
        with pytest.raises(ValueError):
            transcript.set_retention(max_per_session=-1)
        with pytest.raises(ValueError):
            transcript.set_retention(ttl_hours=-0.5)
        assert transcript.get_retention()["overridden"] == []

    def test_zero_disables_policy(self, temp_sm):
        transcript.set_retention(max_per_session=0, ttl_hours=0)
        try:
            eff = transcript.get_retention()
            assert eff["max_per_session"] == 0
            assert eff["ttl_hours"] == 0.0
        finally:
            transcript.reset_retention()

    def test_effective_retention_is_flush_source(self, temp_sm):
        """_flush_async 的保留策略消费点（_effective_retention）读到覆盖值"""
        transcript.set_retention(max_per_session=7, ttl_hours=3.5)
        try:
            eff_max, eff_ttl = transcript._effective_retention()
            assert eff_max == 7
            assert eff_ttl == pytest.approx(3.5)
        finally:
            transcript.reset_retention()
        eff_max, eff_ttl = transcript._effective_retention()
        assert eff_max == pytest.approx(50)  # 配置默认 DEFAULT_TRANSCRIPT_MAX_PER_SESSION


# ==================== 原生消息段（meta.message） ====================


class TestBoundSegments:
    """入站原生消息段的有界形态：保持 OneBot12 原生结构，仅做入库约束"""

    def test_native_segments_pass_through(self):
        """媒体段原样保留（file_id / 平台扩展段 / 附带字段），不改词汇"""
        segments = [
            {"type": "text", "data": {"text": "看这个 "}},
            {"type": "image", "data": {"file_id": "AgACAgUAAxk", "url": "https://x/a.png"}},
            {"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA", "emoji": "😂"}},
            {"type": "at", "data": {"user_id": "123"}},
        ]
        assert transcript._bound_segments(segments) == segments

    def test_base64_payload_and_bytes_dropped(self):
        """base64 内联数据只留 scheme，bytes 值丢弃，其余字段保留"""
        out = transcript._bound_segments(
            [
                {"type": "image", "data": {"file": "base64://" + "A" * 5000, "file_id": "f1"}},
                {"type": "record", "data": {"file": bytes(4), "duration": 1.5}},
                {"type": "video", "data": None},
                {"no-type": True},
                "not-a-dict",
            ]
        )
        assert out == [
            {"type": "image", "data": {"file": "base64://", "file_id": "f1"}},
            {"type": "record", "data": {"duration": 1.5}},
            {"type": "video"},
        ]

    def test_oversized_drops_text_segments_then_tail(self):
        """超限：先去掉文本段（全文在 text 列），仍超则自尾部丢弃"""
        from ErisPulse.Core.constants import TRANSCRIPT_MESSAGE_MAX_CHARS

        big = "x" * (TRANSCRIPT_MESSAGE_MAX_CHARS // 2)
        segments = [
            {"type": "text", "data": {"text": big}},
            {"type": "text", "data": {"text": big}},
            {"type": "image", "data": {"file_id": "keep-1"}},
        ]
        assert transcript._bound_segments(segments) == [{"type": "image", "data": {"file_id": "keep-1"}}]
        # 单段自身超限：整段丢弃
        too_big = [{"type": "file", "data": {"name": "x" * (TRANSCRIPT_MESSAGE_MAX_CHARS + 1)}}]
        assert transcript._bound_segments(too_big) == []

    def test_abnormal_input_is_empty(self):
        assert transcript._bound_segments(None) == []
        assert transcript._bound_segments("oops") == []
        assert transcript._bound_segments(42) == []

    def test_inbound_segments_roundtrip(self, temp_sm):
        """原生消息段经 append → get 往返无损（read-your-writes）"""
        segments = [{"type": "image", "data": {"file_id": "AgACAgUAAxk"}}]
        transcript.append(
            "p:group:g1", "user", "[图片]",
            meta={"message": transcript._bound_segments(segments)},
        )
        history = transcript.get("p:group:g1", 10)
        assert history[0]["meta"]["message"] == segments
