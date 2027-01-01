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
        assert key == "test:bot_x:user:u1:u1"

    def test_session_scope_key(self):
        evt = _msg("hi", detail_type="group", group_id="g9", user_id="u1")
        key = session_key_for(evt, scope="session")
        assert key == "test:bot_x:group:g9"

    def test_missing_platform_returns_none(self):
        assert session_key_for({"user_id": "u1"}, scope="user") is None

    def test_private_and_group_same_numeric_id_get_distinct_user_keys(self):
        private_evt = _msg("hi", user_id="123")
        group_evt = _msg(
            "hi", detail_type="group", group_id="123", user_id="123"
        )
        assert session_key_for(private_evt, scope="user") != session_key_for(
            group_evt, scope="user"
        )

    def test_missing_detail_type_infers_group_consistently(self):
        explicit = _msg(
            "hi", detail_type="group", group_id="g1", user_id="u1"
        )
        inferred = dict(explicit)
        inferred.pop("detail_type")
        assert session_key_for(explicit, scope="session") == session_key_for(
            inferred, scope="session"
        )
        assert session_key_for(explicit, scope="user") == session_key_for(
            inferred, scope="user"
        )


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

    @pytest.mark.asyncio
    async def test_acquire_failure_aborts_waiters_instead_of_granting(self):
        order: list[str] = []
        turn0 = serial_queue.begin("k")
        turn1 = serial_queue.begin("k")

        async def run0():
            await turn0.enter()
            order.append("t0:start")
            await asyncio.sleep(0.05)
            order.append("t0:end")
            turn0.leave()

        async def run1():
            await turn1.enter()
            order.append("t1:entered")
            turn1.leave()

        t0 = asyncio.create_task(run0())
        t1 = asyncio.create_task(run1())
        turn0.expect(t0)
        turn1.expect(t1)
        await asyncio.sleep(0.01)
        acquire_task = turn1._acquire_task
        assert acquire_task is not None
        acquire_task.cancel()
        results = await asyncio.gather(t0, t1, return_exceptions=True)
        assert isinstance(results[1], asyncio.CancelledError)
        assert "t1:entered" not in order
        assert turn1._closed is True
        assert order[-1] == "t0:end"
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_acquire_task_not_registered_to_handler_owner(self):
        from ErisPulse.runtime.tasks import get_owner_tasks, install_owner_task_factory

        install_owner_task_factory(asyncio.get_running_loop())
        with owner_scope("T_AcquireOwner"):
            turn = serial_queue.begin("k-owner")
            acquire_task = turn._acquire_task
        assert acquire_task is not None
        assert acquire_task not in get_owner_tasks("T_AcquireOwner")
        turn.dispatch()
        await asyncio.sleep(0)

    @pytest.mark.asyncio
    async def test_reset_old_turn_forget_does_not_corrupt_new_generation(self):
        order: list[str] = []
        gate = asyncio.Event()
        turn1 = serial_queue.begin("k")

        async def run1():
            await turn1.enter()
            await gate.wait()
            turn1.leave()

        t1 = asyncio.create_task(run1())
        turn1.expect(t1)
        await asyncio.sleep(0.01)
        serial_queue.reset()

        turn2 = serial_queue.begin("k")

        async def run2():
            await turn2.enter()
            order.append("t2:enter")
            await asyncio.sleep(0.05)
            order.append("t2:end")
            turn2.leave()

        t2 = asyncio.create_task(run2())
        turn2.expect(t2)
        await asyncio.sleep(0.01)
        gate.set()
        await t1
        assert serial_queue.depth("k") == 1

        turn3 = serial_queue.begin("k")

        async def run3():
            await turn3.enter()
            order.append("t3:enter")
            turn3.leave()

        t3 = asyncio.create_task(run3())
        turn3.expect(t3)
        await asyncio.sleep(0.01)
        assert "t3:enter" not in order
        await asyncio.gather(t2, t3)
        assert order == ["t2:enter", "t2:end", "t3:enter"]
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_invalid_max_hold_falls_back_without_deadlock(self):
        order: list[str] = []
        with patch.object(
            serial_module,
            "get_framework_value",
            lambda k, d=None: ["bad"] if k == "serial_max_hold" else d,
        ):
            turn1 = serial_queue.begin("k")
            turn2 = serial_queue.begin("k")

            async def run(turn, name):
                await turn.enter()
                order.append(name)
                turn.leave()

            t1 = asyncio.create_task(run(turn1, "t1"))
            t2 = asyncio.create_task(run(turn2, "t2"))
            turn1.expect(t1)
            turn2.expect(t2)
            await asyncio.wait_for(asyncio.gather(t1, t2), timeout=1.0)
        assert order == ["t1", "t2"]
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_gather_serial_on_closed_turn_is_passthrough(self):
        turn = serial_queue.begin("k")
        turn._close()
        token = current_serial_turn.set(turn)
        try:
            assert await gather_serial([asyncio.sleep(0, result=1)]) == [1]
        finally:
            current_serial_turn.reset(token)
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_dispatch_pending_turn_cancels_queued_acquire(self):
        gate = asyncio.Event()
        turn0 = serial_queue.begin("k")

        async def run0():
            await turn0.enter()
            await gate.wait()
            turn0.leave()

        t0 = asyncio.create_task(run0())
        turn0.expect(t0)
        await asyncio.sleep(0.01)
        turn1 = serial_queue.begin("k", pending=True)
        await asyncio.sleep(0)
        acquire_task = turn1._acquire_task
        assert acquire_task is not None and not acquire_task.done()
        turn1.dispatch()
        await asyncio.sleep(0)
        assert acquire_task.done()
        gate.set()
        await t0
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_pending_turn_keeps_arrival_order_when_dispatch_is_slower(self):
        order: list[str] = []
        turn1 = serial_queue.begin("k", pending=True)
        turn2 = serial_queue.begin("k", pending=True)

        async def dispatch(turn, name, delay):
            await asyncio.sleep(delay)
            await turn.enter()
            order.append(name)
            turn.leave()
            turn.dispatch()

        d1 = asyncio.create_task(dispatch(turn1, "first", 0.05))
        d2 = asyncio.create_task(dispatch(turn2, "second", 0.0))
        await asyncio.gather(d1, d2)
        assert order == ["first", "second"]
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_gather_serial_child_cancel_does_not_requeue_bridge(self):
        order: list[str] = []
        child_gate = asyncio.Event()
        next_gate = asyncio.Event()
        child_tasks: list[asyncio.Task] = []
        turn1 = serial_queue.begin("k")
        turn2 = serial_queue.begin("k")

        async def bad_child():
            current = asyncio.current_task()
            assert current is not None
            child_tasks.append(current)
            await parked_wait(child_gate.wait())

        async def bridge():
            await turn1.enter()
            token = current_serial_turn.set(turn1)
            try:
                await gather_serial([bad_child()])
            finally:
                current_serial_turn.reset(token)
                turn1.leave()

        async def next_turn():
            await turn2.enter()
            order.append("t2:hold")
            await next_gate.wait()
            order.append("t2:done")
            turn2.leave()

        bt = asyncio.create_task(bridge())
        turn1.expect(bt)
        nt = asyncio.create_task(next_turn())
        turn2.expect(nt)
        await asyncio.sleep(0.02)
        assert "t2:hold" in order
        child_tasks[0].cancel()
        await asyncio.sleep(0.02)
        assert bt.done()
        next_gate.set()
        await asyncio.gather(bt, nt, return_exceptions=True)
        assert serial_queue.depth("k") == 0

    @pytest.mark.asyncio
    async def test_park_from_non_member_task_returns_none(self):
        turn = serial_queue.begin("k")

        async def member():
            await turn.enter()
            await asyncio.sleep(0.05)
            turn.leave()

        t = asyncio.create_task(member())
        turn.expect(t)
        await asyncio.sleep(0.01)

        async def outsider():
            token = current_serial_turn.set(turn)
            try:
                return await parked_wait(asyncio.sleep(0, result=7))
            finally:
                current_serial_turn.reset(token)

        assert await asyncio.create_task(outsider()) == 7
        await t
        assert serial_queue.depth("k") == 0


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

        async def _wait_for(pred, timeout=3.0):
            deadline = asyncio.get_running_loop().time() + timeout
            while not pred():
                if asyncio.get_running_loop().time() > deadline:
                    return
                await asyncio.sleep(0.01)

        try:
            await adapter_module.adapter.emit(_msg("first", evt_id="w-first"))
            await _wait_for(lambda: "first:wait" in order)
            assert order == ["first:wait"]
            await adapter_module.adapter.emit(_msg("second", evt_id="w-second"))
            await _wait_for(lambda: len(order) >= 3)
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
