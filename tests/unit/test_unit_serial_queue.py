"""
会话级串行执行队列单元测试

覆盖 SerialQueue 的同会话 FIFO / 不同会话并发、parked_wait 交互等待让出与
排回、gather_serial 同优先级处理器组桥接让出、占用上限强制放行，以及
适配器派发链路（framework.serial_sessions）的端到端接线。
"""

import asyncio
import importlib
from unittest.mock import patch

import pytest

from ErisPulse.Core.Event.interaction import interaction
from ErisPulse.Core.Event.serial import (
    gather_serial,
    parked_wait,
    serial_queue,
    session_key_for,
)
from ErisPulse.Core.Event.wrapper import Event
from ErisPulse.runtime.context import current_serial_turn, owner_scope
from ErisPulse.runtime.metrics import metrics

adapter_module = importlib.import_module("ErisPulse.Core.adapter")
serial_module = importlib.import_module("ErisPulse.Core.Event.serial")


@pytest.fixture(autouse=True)
def clean_serial():
    serial_queue.reset()
    interaction.clear()
    yield
    serial_queue.reset()
    interaction.clear()


def _msg(text: str, *, user_id: str = "u1", evt_id: str | None = None, **extra):
    data = {
        "id": evt_id or f"evt-{text}-{user_id}",
        "time": 1,
        "type": "message",
        "detail_type": "private",
        "platform": "test",
        "self": {"platform": "test", "user_id": "bot_x"},
        "user_id": user_id,
        "message": [{"type": "text", "data": {"text": text}}],
        "alt_message": text,
    }
    data.update(extra)
    return data


def _enable_serial(monkeypatch, scope: str = "user", max_hold: float = 300.0):
    def _adapter_fw(key, default=None):
        if key == "serial_sessions":
            return True
        return default

    def _serial_fw(key, default=None):
        if key == "serial_scope":
            return scope
        if key == "serial_max_hold":
            return max_hold
        return default

    monkeypatch.setattr(adapter_module, "get_framework_value", _adapter_fw)
    monkeypatch.setattr(serial_module, "get_framework_value", _serial_fw)


# ==================== 会话键 ====================


class TestSessionKey:
    def test_user_scope_key(self):
        key = session_key_for(_msg("hi"), scope="user")
        assert key == "test:bot_x:u1:u1"

    def test_session_scope_key(self):
        evt = _msg("hi", detail_type="group", group_id="g9", user_id="u1")
        key = session_key_for(evt, scope="session")
        assert key is not None and "g9" in key
        assert "u1" not in key

    def test_missing_platform_returns_none(self):
        assert session_key_for({"user_id": "u1"}, scope="user") is None


# ==================== 队列原语 ====================


class TestSerialPrimitives:
    @pytest.mark.asyncio
    async def test_same_key_is_fifo(self):
        order: list[str] = []
        turn1 = serial_queue.begin("k")
        turn2 = serial_queue.begin("k")

        async def run1():
            await turn1.enter()
            order.append("t1:start")
            await asyncio.sleep(0.05)
            order.append("t1:end")
            turn1.leave()

        async def run2():
            await turn2.enter()
            order.append("t2:start")
            order.append("t2:end")
            turn2.leave()

        t1 = asyncio.create_task(run1())
        t2 = asyncio.create_task(run2())
        turn1.expect(t1)
        turn2.expect(t2)
        await asyncio.gather(t1, t2)
        assert order == ["t1:start", "t1:end", "t2:start", "t2:end"]
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_different_keys_run_concurrently(self):
        order: list[str] = []
        turn1 = serial_queue.begin("k1")
        turn2 = serial_queue.begin("k2")

        async def run1():
            await turn1.enter()
            order.append("t1:start")
            await asyncio.sleep(0.05)
            order.append("t1:end")
            turn1.leave()

        async def run2():
            await turn2.enter()
            order.append("t2:start")
            order.append("t2:end")
            turn2.leave()

        t1 = asyncio.create_task(run1())
        t2 = asyncio.create_task(run2())
        turn1.expect(t1)
        turn2.expect(t2)
        await asyncio.gather(t1, t2)
        assert order[:3] == ["t1:start", "t2:start", "t2:end"]
        assert order[-1] == "t1:end"

    @pytest.mark.asyncio
    async def test_parked_wait_yields_and_reacquires(self):
        order: list[str] = []
        turn1 = serial_queue.begin("k")
        turn2 = serial_queue.begin("k")

        async def run1():
            await turn1.enter()
            token = current_serial_turn.set(turn1)
            try:
                order.append("t1:hold")
                await parked_wait(asyncio.sleep(0.05))
                order.append("t1:resume")
            finally:
                current_serial_turn.reset(token)
                turn1.leave()

        async def run2():
            await turn2.enter()
            order.append("t2:run")
            turn2.leave()

        t1 = asyncio.create_task(run1())
        t2 = asyncio.create_task(run2())
        turn1.expect(t1)
        turn2.expect(t2)
        await asyncio.gather(t1, t2)
        assert order == ["t1:hold", "t2:run", "t1:resume"]

    @pytest.mark.asyncio
    async def test_parked_wait_outside_turn_is_passthrough(self):
        assert await parked_wait(asyncio.sleep(0, result=42)) == 42

    @pytest.mark.asyncio
    async def test_gather_serial_bridge_yields_for_parked_children(self):
        order: list[str] = []
        gate = asyncio.Event()
        turn1 = serial_queue.begin("k")
        turn2 = serial_queue.begin("k")

        async def child1():
            order.append("c1:start")
            await parked_wait(gate.wait())
            order.append("c1:done")

        async def child2():
            order.append("c2:start")
            order.append("c2:done")

        async def bridge():
            await turn1.enter()
            token = current_serial_turn.set(turn1)
            try:
                await gather_serial([child1(), child2()])
            finally:
                current_serial_turn.reset(token)
                turn1.leave()

        async def next_turn():
            await turn2.enter()
            order.append("t2:run")
            turn2.leave()

        bridge_task = asyncio.create_task(bridge())
        next_task = asyncio.create_task(next_turn())
        turn1.expect(bridge_task)
        turn2.expect(next_task)
        await asyncio.sleep(0.05)
        # 子处理器停在交互等待上时，桥接方让出会话执行权，后续事件得以进入
        assert "t2:run" in order
        assert "c1:done" not in order
        gate.set()
        await asyncio.gather(bridge_task, next_task)
        assert order[-1] == "c1:done"
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_gather_serial_outside_turn_equals_gather(self):
        async def value(x):
            await asyncio.sleep(0)
            return x

        assert await gather_serial([value(1), value(2)]) == [1, 2]

    @pytest.mark.asyncio
    async def test_hold_timeout_force_releases(self):
        order: list[str] = []
        before = metrics.snapshot().get("events.serial.hold_timeouts", 0)
        with patch.object(
            serial_module,
            "get_framework_value",
            lambda k, d=None: 0.03 if k == "serial_max_hold" else d,
        ):
            turn1 = serial_queue.begin("k")
            turn2 = serial_queue.begin("k")

            async def run1():
                await turn1.enter()
                order.append("t1:start")
                await asyncio.sleep(0.2)
                order.append("t1:end")
                turn1.leave()

            async def run2():
                await turn2.enter()
                order.append("t2:start")
                turn2.leave()

            t1 = asyncio.create_task(run1())
            t2 = asyncio.create_task(run2())
            turn1.expect(t1)
            turn2.expect(t2)
            await asyncio.sleep(0.12)
            assert "t2:start" in order
            assert "t1:end" not in order
            await asyncio.gather(t1, t2)
        after = metrics.snapshot().get("events.serial.hold_timeouts", 0)
        assert after == before + 1
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_reset_discards_state(self):
        gate = asyncio.Event()
        turn1 = serial_queue.begin("k")
        turn2 = serial_queue.begin("k")
        t1 = asyncio.create_task(gate.wait())
        t2 = asyncio.create_task(gate.wait())
        turn1.expect(t1)
        turn2.expect(t2)
        await asyncio.sleep(0)
        assert serial_queue.depth("k") == 2
        assert serial_queue.reset() == 2
        assert serial_queue.depth("k") == 0
        t1.cancel()
        t2.cancel()
        await asyncio.gather(t1, t2, return_exceptions=True)
        await asyncio.sleep(0)


# ==================== 适配器派发接入 ====================


class TestAdapterSerialDispatch:
    @pytest.mark.asyncio
    async def test_same_user_events_run_in_arrival_order(self, monkeypatch):
        _enable_serial(monkeypatch)
        order: list[str] = []

        with owner_scope("T_SerialOrder"):

            @adapter_module.adapter.on("message")
            async def handler(data):
                text = data.get("alt_message")
                order.append(f"start:{text}")
                if text == "first":
                    await asyncio.sleep(0.08)
                order.append(f"end:{text}")

        try:
            await adapter_module.adapter.emit(_msg("first", evt_id="s-first"))
            await adapter_module.adapter.emit(_msg("second", evt_id="s-second"))
            await asyncio.sleep(0.25)
        finally:
            adapter_module.adapter.unregister_handlers_by_owner("T_SerialOrder")
        assert order == ["start:first", "end:first", "start:second", "end:second"]

    @pytest.mark.asyncio
    async def test_different_users_run_concurrently(self, monkeypatch):
        _enable_serial(monkeypatch)
        order: list[str] = []

        with owner_scope("T_SerialConcurrent"):

            @adapter_module.adapter.on("message")
            async def handler(data):
                text = data.get("alt_message")
                order.append(f"start:{text}")
                if text == "slow":
                    await asyncio.sleep(0.08)
                order.append(f"end:{text}")

        try:
            await adapter_module.adapter.emit(
                _msg("slow", user_id="u1", evt_id="c-1")
            )
            await adapter_module.adapter.emit(
                _msg("fast", user_id="u2", evt_id="c-2")
            )
            await asyncio.sleep(0.25)
        finally:
            adapter_module.adapter.unregister_handlers_by_owner("T_SerialConcurrent")
        assert order[:3] == ["start:slow", "start:fast", "end:fast"]
        assert order[-1] == "end:slow"

    @pytest.mark.asyncio
    async def test_wait_reply_yields_session_without_deadlock(self, monkeypatch):
        _enable_serial(monkeypatch)
        order: list[str] = []

        with owner_scope("T_SerialWaitReply"):

            @adapter_module.adapter.on("message")
            async def handler(data):
                evt = Event(data)
                text = evt.get("alt_message")
                if text == "first":
                    order.append("first:wait")
                    reply = await evt.wait_reply(timeout=1.0)
                    order.append(
                        "first:got:" + (str(reply.get("alt_message")) if reply else "None")
                    )
                else:
                    order.append("second:seen")

        try:
            await adapter_module.adapter.emit(_msg("first", evt_id="w-first"))
            await asyncio.sleep(0.05)
            assert order == ["first:wait"]
            await adapter_module.adapter.emit(_msg("second", evt_id="w-second"))
            await asyncio.sleep(0.15)
        finally:
            interaction.clear()
            adapter_module.adapter.unregister_handlers_by_owner("T_SerialWaitReply")
        assert order[0] == "first:wait"
        assert "second:seen" in order[1:]
        assert order[-1] == "first:got:second"

    @pytest.mark.asyncio
    async def test_disabled_by_default_keeps_concurrency(self):
        order: list[str] = []

        with owner_scope("T_SerialDefaultOff"):

            @adapter_module.adapter.on("message")
            async def handler(data):
                text = data.get("alt_message")
                order.append(f"start:{text}")
                if text == "first":
                    await asyncio.sleep(0.08)
                order.append(f"end:{text}")

        try:
            await adapter_module.adapter.emit(_msg("first", evt_id="d-first"))
            await adapter_module.adapter.emit(_msg("second", evt_id="d-second"))
            await asyncio.sleep(0.25)
        finally:
            adapter_module.adapter.unregister_handlers_by_owner("T_SerialDefaultOff")
        assert order[:3] == ["start:first", "start:second", "end:second"]
        assert order[-1] == "end:first"
