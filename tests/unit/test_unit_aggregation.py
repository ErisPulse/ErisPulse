"""
跨事件聚合原语单元测试

覆盖 AggregateResult 结论对象、AggregationManager 的开启 / 投递 / 结算 /
超时 / 取消与保留清理，Event.aggregate / Event.contribute 的关联 ID 解析
与归属取消，以及 explain_trace 的聚合等待展示和运行时上下文透传辅助。
"""

import asyncio

import pytest

from ErisPulse.Core.Bases.errors import AggregateTimeoutError, InteractionError
from ErisPulse.Core.Event.aggregation import (
    AGGREGATE_STATUS_CANCELLED,
    AGGREGATE_STATUS_COMPLETED,
    AGGREGATE_STATUS_TIMEOUT,
    AggregateResult,
    aggregation,
)
from ErisPulse.Core.Event.wrapper import Event
from ErisPulse.runtime.context import (
    capture_context,
    current_correlation_id,
    current_owner,
    current_trace_id,
    handler_waits,
    owner_scope,
    restore_context,
)
from ErisPulse.runtime.metrics import metrics


def _evt(**extra):
    data = {
        "id": "evt-agg-1",
        "time": 1,
        "type": "message",
        "detail_type": "private",
        "platform": "test",
        "self": {"platform": "test", "user_id": "bot_x"},
        "user_id": "u1",
        "message": [{"type": "text", "data": {"text": "hi"}}],
        "alt_message": "hi",
    }
    data.update(extra)
    return data


@pytest.fixture(autouse=True)
def clean_state():
    aggregation.clear()
    yield
    aggregation.clear()


# ==================== 结论对象 ====================


class TestAggregateResult:
    def test_completed_view(self):
        result = AggregateResult("c1", {"ai": 1, "rpc": 2}, (), AGGREGATE_STATUS_COMPLETED)
        assert result.complete is True
        assert result.timed_out is False
        assert result.cancelled is False
        assert result["ai"] == 1
        assert result.get("rpc") == 2
        assert result.get("missing", "x") == "x"
        assert "ai" in result
        assert "missing" not in result
        assert sorted(result.keys()) == ["ai", "rpc"]
        assert dict(result.items()) == {"ai": 1, "rpc": 2}
        assert result.as_dict() == {
            "correlation_id": "c1",
            "parts": {"ai": 1, "rpc": 2},
            "missing": [],
            "status": "completed",
            "reason": "",
        }
        assert "c1" in repr(result)

    def test_timeout_and_cancelled_flags(self):
        timeout = AggregateResult("c2", {"ai": 1}, ("rpc",), AGGREGATE_STATUS_TIMEOUT)
        assert timeout.timed_out and not timeout.complete and not timeout.cancelled
        assert timeout.missing == ("rpc",)
        cancelled = AggregateResult(
            "c3", {}, ("ai",), AGGREGATE_STATUS_CANCELLED, "owner_unload"
        )
        assert cancelled.cancelled and cancelled.reason == "owner_unload"

    def test_timeout_error_is_interaction_error(self):
        err = AggregateTimeoutError(correlation_id="c4", missing=["rpc"])
        assert isinstance(err, InteractionError)
        assert err.correlation_id == "c4"
        assert err.missing == ("rpc",)
        assert "c4" in str(err)


# ==================== Event.aggregate / contribute ====================


class TestAggregateFlow:
    @pytest.mark.asyncio
    async def test_contribute_before_wait_is_buffered(self):
        event_a = Event(_evt(id="evt-a"))
        event_b = Event(_evt(id="evt-b"))
        assert event_b.contribute("rpc", 20, correlation_id="c-pre") is True
        assert event_a.contribute("ai", 10, correlation_id="c-pre") is True

        result = await event_a.aggregate("ai", "rpc", correlation_id="c-pre", timeout=1.0)
        assert result.complete
        assert result.status == AGGREGATE_STATUS_COMPLETED
        assert result.parts == {"rpc": 20, "ai": 10}
        assert result.missing == ()

    @pytest.mark.asyncio
    async def test_out_of_order_contributions_complete_wait(self):
        event_a = Event(_evt(id="evt-wait"))
        event_b = Event(_evt(id="evt-b"))
        task = asyncio.create_task(
            event_a.aggregate("ai", "rpc", correlation_id="c-order", timeout=2.0)
        )
        await asyncio.sleep(0.01)
        assert aggregation.counts()["inflight"] == 1

        # 先到的 rpc 与后到的 ai 均并入同一条目，不依赖到达顺序
        assert event_b.contribute("rpc", "R", correlation_id="c-order") is True
        assert event_b.contribute("ai", "A", correlation_id="c-order") is True
        result = await task
        assert result.complete
        assert result.parts == {"rpc": "R", "ai": "A"}
        assert aggregation.counts()["inflight"] == 0

    @pytest.mark.asyncio
    async def test_duplicate_same_round_contribution_rejected(self):
        event = Event(_evt(id="evt-dup"))
        task = asyncio.create_task(
            event.aggregate("ai", "rpc", correlation_id="c-dup", timeout=1.0)
        )
        await asyncio.sleep(0.01)
        assert event.contribute("ai", 1, correlation_id="c-dup") is True
        assert event.contribute("ai", 2, correlation_id="c-dup") is False
        assert event.contribute("rpc", "R", correlation_id="c-dup") is True
        result = await task
        assert result.complete
        assert result.parts == {"ai": 1, "rpc": "R"}

    @pytest.mark.asyncio
    async def test_responder_first_next_round_with_reused_cid(self):
        event = Event(_evt(id="evt-round"))
        first = await event.aggregate(
            "ai", correlation_id="c-round", timeout=0.01
        )
        assert first.timed_out
        assert event.contribute("ai", 1, correlation_id="c-round") is True
        round1 = await event.aggregate(
            "ai", correlation_id="c-round", timeout=1.0
        )
        assert round1.complete and round1["ai"] == 1

        # 结算后响应方先于发起方投递：进入下一轮而不是被拒绝
        assert event.contribute("ai", 2, correlation_id="c-round") is True
        assert aggregation.get_result("c-round") is None
        round2 = await event.aggregate(
            "ai", correlation_id="c-round", timeout=1.0
        )
        assert round2.complete and round2["ai"] == 2
        assert aggregation.get_result("c-round")["ai"] == 2

    @pytest.mark.asyncio
    async def test_conflict_takeover_inherits_received_parts(self):
        event = Event(_evt(id="evt-carry"))
        task1 = asyncio.create_task(
            event.aggregate("ai", "rpc", correlation_id="c-carry", timeout=2.0)
        )
        await asyncio.sleep(0.01)
        assert event.contribute("ai", "A", correlation_id="c-carry") is True
        task2 = asyncio.create_task(
            event.aggregate("ai", "rpc", correlation_id="c-carry", timeout=2.0)
        )
        result1 = await task1
        assert result1.cancelled and result1.reason == "conflict"
        assert event.contribute("rpc", "R", correlation_id="c-carry") is True
        result2 = await task2
        assert result2.complete
        assert result2.parts == {"ai": "A", "rpc": "R"}

    @pytest.mark.asyncio
    async def test_result_mutation_does_not_pollute_retained(self):
        event = Event(_evt(id="evt-mut"))
        event.contribute("ai", 1, correlation_id="c-mut")
        result = await event.aggregate("ai", correlation_id="c-mut", timeout=1.0)
        result.parts["ai"] = 999
        retained = aggregation.get_result("c-mut")
        assert retained is not None and retained["ai"] == 1
        retained.parts["ai"] = 123
        again = aggregation.get_result("c-mut")
        assert again is not None and again["ai"] == 1

    @pytest.mark.asyncio
    async def test_timeout_returns_partial_result(self):
        event = Event(_evt(id="evt-timeout"))
        before_created = metrics.snapshot().get("events.aggregate.created", 0)
        before_timed_out = metrics.snapshot().get("events.aggregate.timed_out", 0)

        async def _contrib():
            await asyncio.sleep(0.01)
            event.contribute("ai", "fast", correlation_id="c-timeout")

        contributor = asyncio.create_task(_contrib())
        result = await event.aggregate(
            "ai", "rpc", correlation_id="c-timeout", timeout=0.05
        )
        await contributor
        assert not result.complete
        assert result.timed_out
        assert result.parts == {"ai": "fast"}
        assert result.missing == ("rpc",)

        snap = metrics.snapshot()
        assert snap.get("events.aggregate.created", 0) == before_created + 1
        assert snap.get("events.aggregate.timed_out", 0) == before_timed_out + 1
        retained = aggregation.get_result("c-timeout")
        assert retained is not None and retained.timed_out

    @pytest.mark.asyncio
    async def test_timeout_with_on_timeout_error_raises(self):
        event = Event(_evt(id="evt-to-err"))
        with pytest.raises(AggregateTimeoutError) as exc_info:
            await event.aggregate(
                "ai", "rpc", correlation_id="c-to-err", timeout=0.01, on_timeout="error"
            )
        assert exc_info.value.correlation_id == "c-to-err"
        assert exc_info.value.missing == ("ai", "rpc")

    @pytest.mark.asyncio
    async def test_unlimited_timeout_waits_for_all_parts(self):
        event = Event(_evt(id="evt-none"))
        task = asyncio.create_task(
            event.aggregate("ai", correlation_id="c-none", timeout=None)
        )
        await asyncio.sleep(0.01)
        assert not task.done()
        event.contribute("ai", 5, correlation_id="c-none")
        result = await task
        assert result.complete and result["ai"] == 5

    @pytest.mark.asyncio
    async def test_extra_part_is_kept(self):
        event = Event(_evt(id="evt-extra"))
        event.contribute("meta", 99, correlation_id="c-extra")
        event.contribute("ai", 1, correlation_id="c-extra")
        result = await event.aggregate("ai", correlation_id="c-extra", timeout=1.0)
        assert result.complete
        assert result.parts == {"meta": 99, "ai": 1}
        assert result.missing == ()

    @pytest.mark.asyncio
    async def test_conflict_cancels_previous_waiter(self):
        event = Event(_evt(id="evt-conflict"))
        task1 = asyncio.create_task(
            event.aggregate("ai", correlation_id="c-conflict", timeout=2.0)
        )
        await asyncio.sleep(0.01)
        task2 = asyncio.create_task(
            event.aggregate("ai", correlation_id="c-conflict", timeout=2.0)
        )
        result1 = await task1
        assert result1.cancelled
        assert result1.reason == "conflict"

        event.contribute("ai", 7, correlation_id="c-conflict")
        result2 = await task2
        assert result2.complete and result2["ai"] == 7

    @pytest.mark.asyncio
    async def test_handler_waits_recorded_for_slow_log(self):
        event = Event(_evt(id="evt-waits"))
        token = handler_waits.set([])
        try:
            await event.aggregate("ai", correlation_id="c-waits", timeout=0.01)
            recorded = handler_waits.get() or []
        finally:
            handler_waits.reset(token)
        assert recorded and recorded[-1]["wait_key"] == "aggregate:c-waits"
        assert recorded[-1]["duration"] >= 0

    @pytest.mark.asyncio
    async def test_caller_cancellation_settles_entry(self):
        event = Event(_evt(id="evt-cancel"))
        task = asyncio.create_task(
            event.aggregate("ai", correlation_id="c-cancel", timeout=5.0)
        )
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert aggregation.counts()["inflight"] == 0
        retained = aggregation.get_result("c-cancel")
        assert retained is not None and retained.cancelled


# ==================== 关联 ID 与参数校验 ====================


class TestAggregateValidation:
    @pytest.mark.asyncio
    async def test_requires_parts(self):
        event = Event(_evt(id="evt-v1"))
        with pytest.raises(ValueError):
            await event.aggregate(correlation_id="c-v1", timeout=0.01)
        with pytest.raises(ValueError):
            await event.aggregate("ai", "", correlation_id="c-v1", timeout=0.01)
        with pytest.raises(ValueError):
            aggregation.open(event, "c-v1", [""])
        assert aggregation.counts()["inflight"] == 0

    @pytest.mark.asyncio
    async def test_rejects_invalid_on_timeout(self):
        event = Event(_evt(id="evt-v2"))
        with pytest.raises(ValueError):
            await event.aggregate("ai", correlation_id="c-v2", on_timeout="bogus")

    @pytest.mark.asyncio
    async def test_requires_correlation_id(self):
        event = Event({"platform": "test"})
        with pytest.raises(ValueError):
            await event.aggregate("ai")
        with pytest.raises(ValueError):
            event.contribute("ai", 1)

    def test_contribute_requires_part(self):
        event = Event(_evt(id="evt-v3"))
        with pytest.raises(ValueError):
            event.contribute("", 1, correlation_id="c-v3")

    @pytest.mark.asyncio
    async def test_defaults_to_current_correlation_id_context(self):
        event = Event(_evt(id="evt-v4"))
        token = current_correlation_id.set("c-ctx-default")
        try:
            event.contribute("ai", 3)
            result = await event.aggregate("ai", timeout=0.1)
        finally:
            current_correlation_id.reset(token)
        assert result.complete and result["ai"] == 3
        assert result.correlation_id == "c-ctx-default"

    @pytest.mark.asyncio
    async def test_event_id_default_correlation_id(self):
        event = Event(_evt(id="evt-self-id"))
        task = asyncio.create_task(event.aggregate("ai", timeout=0.05))
        await asyncio.sleep(0.01)
        event.contribute("ai", 8)
        result = await task
        assert result.complete
        assert result.correlation_id == "evt-self-id"


# ==================== 取消与清理 ====================


class TestAggregateCancellation:
    @pytest.mark.asyncio
    async def test_cancel_by_owner(self):
        event = Event(_evt(id="evt-own"))

        async def _wait():
            with owner_scope("AggOwner"):
                return await event.aggregate("ai", correlation_id="c-own", timeout=5.0)

        task = asyncio.create_task(_wait())
        await asyncio.sleep(0.01)
        assert aggregation.counts()["owners"].get("AggOwner") == 1
        assert aggregation.cancel_by_owner("AggOwner") == 1
        result = await task
        assert result.cancelled
        assert result.reason == "owner_unload"
        assert aggregation.counts()["inflight"] == 0

    @pytest.mark.asyncio
    async def test_cancel_by_platform(self):
        event = Event(_evt(id="evt-plat", platform="plat_x"))
        task = asyncio.create_task(
            event.aggregate("ai", correlation_id="c-plat", timeout=5.0)
        )
        await asyncio.sleep(0.01)
        assert aggregation.cancel_by_platform("plat_x") == 1
        result = await task
        assert result.cancelled and result.reason == "platform_stop"

    @pytest.mark.asyncio
    async def test_cancel_by_owner_clears_buffered_incoming(self):
        event = Event(_evt(id="evt-buf-own"))
        with owner_scope("BufOwner"):
            assert event.contribute("rpc", 1, correlation_id="c-buf-own") is True
        assert aggregation.counts()["buffered"] == 1
        assert aggregation.cancel_by_owner("BufOwner") == 1
        assert aggregation.counts()["buffered"] == 0

    @pytest.mark.asyncio
    async def test_cancel_by_platform_clears_buffered_incoming(self):
        event = Event(_evt(id="evt-buf-plat", platform="plat_buf"))
        assert event.contribute("rpc", 1, correlation_id="c-buf-plat") is True
        assert aggregation.counts()["buffered"] == 1
        assert aggregation.cancel_by_platform("plat_buf") == 1
        assert aggregation.counts()["buffered"] == 0

    @pytest.mark.asyncio
    async def test_reclaim_settles_aggregate_before_cancelling_owner_task(self):
        from ErisPulse.Core.ownership import ownership
        from ErisPulse.runtime.tasks import install_owner_task_factory

        install_owner_task_factory(asyncio.get_running_loop())
        event = Event(_evt(id="evt-reclaim-order"))

        async def waiter():
            with owner_scope("ReclaimOrderMod"):
                return await event.aggregate(
                    "ai", correlation_id="c-reclaim-order", timeout=5.0
                )

        token = current_owner.set("ReclaimOrderMod")
        try:
            task = asyncio.create_task(waiter())
        finally:
            current_owner.reset(token)
        await asyncio.sleep(0.01)
        await ownership.reclaim("ReclaimOrderMod")
        retained = aggregation.get_result("c-reclaim-order")
        assert retained is not None
        assert retained.cancelled and retained.reason == "owner_unload"
        await asyncio.gather(task, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_cancel_manual_and_clear(self):
        event = Event(_evt(id="evt-clr"))
        task = asyncio.create_task(
            event.aggregate("ai", correlation_id="c-clr", timeout=5.0)
        )
        await asyncio.sleep(0.01)
        assert aggregation.cancel("c-clr") is True
        result = await task
        assert result.cancelled and result.reason == "cancelled"
        assert aggregation.cancel("c-clr") is False

        event.contribute("ai", 1, correlation_id="c-clr-2")
        assert aggregation.counts()["buffered"] == 1
        assert aggregation.clear() == 0
        assert aggregation.counts() == {
            "inflight": 0,
            "buffered": 0,
            "retained": 0,
            "owners": {},
        }

    def test_sweep_expired(self):
        event = Event(_evt(id="evt-sweep"))
        event.contribute("ai", 1, correlation_id="c-sweep")
        assert aggregation.counts()["buffered"] == 1
        removed = aggregation.sweep_expired(now=1e18)
        assert removed == 1
        assert aggregation.counts()["buffered"] == 0

    @pytest.mark.asyncio
    async def test_metrics_completed_counter(self):
        event = Event(_evt(id="evt-metric"))
        before = metrics.snapshot().get("events.aggregate.completed", 0)
        event.contribute("ai", 1, correlation_id="c-metric")
        result = await event.aggregate("ai", correlation_id="c-metric", timeout=1.0)
        assert result.complete
        assert metrics.snapshot().get("events.aggregate.completed", 0) == before + 1


# ==================== 上下文透传 ====================


class TestContextPassThrough:
    def test_capture_and_restore(self):
        event = Event(_evt(id="evt-ctx"))
        with owner_scope("OriginMod"):
            with restore_context({"trace_id": "tr-1", "correlation_id": "c-ctx"}):
                assert current_trace_id.get() == "tr-1"
                assert current_correlation_id.get() == "c-ctx"
                bundle = capture_context()
        assert bundle["trace_id"] == "tr-1"
        assert bundle["correlation_id"] == "c-ctx"
        assert bundle["origin_owner"] == "OriginMod"
        assert current_trace_id.get() is None
        assert current_correlation_id.get() is None
        assert event.contribute("ai", 1, correlation_id="c-ctx") is True

    def test_capture_override_and_empty_bundle(self):
        assert capture_context(correlation_id="cid-override")["correlation_id"] == "cid-override"
        with restore_context(None):
            assert current_correlation_id.get() is None
            assert current_trace_id.get() is None

    def test_restore_none_and_partial_bundle_preserve_outer_context(self):
        trace_token = current_trace_id.set("tr-outer")
        corr_token = current_correlation_id.set("cid-outer")
        try:
            with restore_context(None):
                assert current_trace_id.get() == "tr-outer"
                assert current_correlation_id.get() == "cid-outer"
            with restore_context({}):
                assert current_trace_id.get() == "tr-outer"
                assert current_correlation_id.get() == "cid-outer"
            with restore_context({"correlation_id": "cid-x", "trace_id": ""}):
                assert current_correlation_id.get() == "cid-x"
                assert current_trace_id.get() == "tr-outer"
            assert current_trace_id.get() == "tr-outer"
            assert current_correlation_id.get() == "cid-outer"
        finally:
            current_correlation_id.reset(corr_token)
            current_trace_id.reset(trace_token)

    def test_restore_does_not_override_owner(self):
        with owner_scope("LocalOwner"):
            with restore_context({"trace_id": "tr-2", "origin_owner": "Eve"}):
                assert current_owner.get() == "LocalOwner"

    @pytest.mark.asyncio
    async def test_restore_context_routes_contribution(self):
        waiter_event = Event(_evt(id="evt-origin"))
        responder_event = Event(_evt(id="evt-rpc"))
        task = asyncio.create_task(
            waiter_event.aggregate("rpc", correlation_id="c-rpc", timeout=1.0)
        )
        await asyncio.sleep(0.01)
        with restore_context({"correlation_id": "c-rpc"}):
            assert responder_event.contribute("rpc", "ok") is True
        result = await task
        assert result.complete and result["rpc"] == "ok"


# ==================== explain_trace 可观测 ====================


class TestExplainTraceAggregate:
    @pytest.mark.asyncio
    async def test_explain_trace_shows_waiting_aggregate(self):
        from ErisPulse.runtime.troubleshoot import explain_trace

        event = Event(_evt(id="evt-trace-wait"))
        task = asyncio.create_task(
            event.aggregate("ai", "rpc", correlation_id="c-trace", timeout=5.0)
        )
        await asyncio.sleep(0.01)
        report = explain_trace("evt-trace-wait")
        assert report["aggregates"]
        item = report["aggregates"][0]
        assert item["correlation_id"] == "c-trace"
        assert item["missing"] == ["ai", "rpc"]
        assert any("c-trace" in reason for reason in report["reasons"])
        assert "c-trace" in report["conclusion"]

        aggregation.cancel("c-trace")
        await task
        assert explain_trace("evt-trace-wait")["aggregates"] == []

    def test_explain_trace_without_aggregate(self):
        from ErisPulse.runtime.troubleshoot import explain_trace

        report = explain_trace("evt-nothing")
        assert report["aggregates"] == []


# ==================== 框架默认配置 ====================


class TestSerialAggregateDefaults:
    def test_framework_defaults_expose_serial_fields(self):
        from ErisPulse.runtime.frame_config_schema import framework_defaults

        defaults = framework_defaults()
        assert defaults["serial_sessions"] is False
        assert defaults["serial_scope"] == "user"
        assert defaults["serial_max_hold"] == 300.0
