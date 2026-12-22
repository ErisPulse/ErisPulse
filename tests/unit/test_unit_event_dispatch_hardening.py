"""
事件分发链路加固单元测试

覆盖 2.13 收口的分发正确性修复：
- 同优先级并行副本按"组前基线"合并（未改字段不被回滚、字段删除可传播、
  非 message 事件不被插入空 message 键、嵌套字典在副本间隔离）
- 中间件异常不再从 emit() 外抛（留痕后按放行处理）
- 直连 adapter.on() 处理器：自消息忽略同样生效、各持一份顶层副本
- 事件幂等去重键带 Bot 维度且记录带存活时间
- 命令重名按 priority 决胜；处理器任务在创建瞬间登记归属 owner；
  wait_for 临时处理器携带调用方 owner
"""

import asyncio
import importlib
from unittest.mock import patch

import pytest

from ErisPulse.Core.Event.base import BaseEventHandler
from ErisPulse.Core.Event.wrapper import Event
from ErisPulse.runtime.context import owner_scope
from ErisPulse.runtime.tasks import get_owner_tasks

adapter_module = importlib.import_module("ErisPulse.Core.adapter")
base_module = importlib.import_module("ErisPulse.Core.Event.base")


def _new_manager() -> adapter_module.AdapterManager:
    """独立的适配器管理器实例（不触碰全局总线的处理器表）"""
    manager = adapter_module.AdapterManager()
    manager._adapters.clear()
    manager._started_instances.clear()
    manager._adapter_info.clear()
    manager._onebot_handlers.clear()
    manager._raw_handlers.clear()
    manager._onebot_middlewares.clear()
    manager._bots.clear()
    return manager


def _message_event(**extra):
    event = {
        "id": "evt-merge-1",
        "time": 1,
        "type": "message",
        "detail_type": "private",
        "platform": "test",
        "self": {"platform": "test", "user_id": "bot_x", "account_id": "acc_x"},
        "user_id": "u1",
        "message": [{"type": "text", "data": {"text": "hi"}}],
        "alt_message": "hi",
    }
    event.update(extra)
    return event


# ==================== 同优先级副本合并 ====================

class TestSamePriorityMerge:
    """同优先级并行处理器：合并以组前基线为准"""

    @pytest.mark.asyncio
    async def test_untouched_field_of_later_handler_not_rolled_back(self):
        """A 改字段、B 未触碰 → A 的修改保留，且不误报冲突"""
        seen_by_b = []

        async def handler_a(event):
            event["mark"] = "a"

        async def handler_b(event):
            seen_by_b.append(event.get("mark"))

        holder = BaseEventHandler("message")
        holder.register(handler_a)
        holder.register(handler_b)
        event = Event(_message_event())
        try:
            with patch.object(base_module, "logger") as mock_logger:
                await holder._process_event(event)
        finally:
            holder.unregister(handler_a)
            holder.unregister(handler_b)

        assert seen_by_b == [None], "B 的副本不应看到 A 的就地改写"
        assert event["mark"] == "a"
        assert not any(
            "mark" in str(call) for call in mock_logger.warning.call_args_list
        ), "仅一个处理器修改的字段不应报同优先级冲突"

    @pytest.mark.asyncio
    async def test_both_changed_last_writer_wins_with_conflict_warning(self):
        """两个处理器改同一字段 → 后者覆盖前者并告警冲突"""
        async def handler_first(event):
            event["mark"] = "first"

        async def handler_second(event):
            event["mark"] = "second"

        holder = BaseEventHandler("message")
        holder.register(handler_first)
        holder.register(handler_second)
        event = Event(_message_event())
        try:
            with patch.object(base_module, "logger") as mock_logger:
                await holder._process_event(event)
        finally:
            holder.unregister(handler_first)
            holder.unregister(handler_second)

        assert event["mark"] == "second"
        assert any(
            "mark" in str(call) for call in mock_logger.warning.call_args_list
        ), "同字段被两个处理器修改应告警"

    @pytest.mark.asyncio
    async def test_field_deletion_propagates(self):
        """处理器删除的字段在合并后不再出现在原事件上"""
        async def handler_delete(event):
            del event["alt_message"]

        async def handler_keep(event):
            return

        holder = BaseEventHandler("message")
        holder.register(handler_delete)
        holder.register(handler_keep)
        event = Event(_message_event())
        try:
            await holder._process_event(event)
        finally:
            holder.unregister(handler_delete)
            holder.unregister(handler_keep)

        assert "alt_message" not in event

    @pytest.mark.asyncio
    async def test_nested_dict_isolated_between_copies(self):
        """嵌套字典在副本间深拷贝隔离：B 读到原值，A 的就地改写合并回原事件"""
        seen_by_b = []

        async def handler_a(event):
            event["self"]["account_id"] = "changed-by-a"

        async def handler_b(event):
            seen_by_b.append(event["self"]["account_id"])

        holder = BaseEventHandler("message")
        holder.register(handler_a)
        holder.register(handler_b)
        event = Event(_message_event())
        try:
            await holder._process_event(event)
        finally:
            holder.unregister(handler_a)
            holder.unregister(handler_b)

        assert seen_by_b == ["acc_x"]
        assert event["self"]["account_id"] == "changed-by-a"

    @pytest.mark.asyncio
    async def test_non_message_event_not_given_empty_message_key(self):
        """notice 事件并行分发后不被插入空的 message 键"""
        async def handler_a(event):
            event["note"] = 1

        async def handler_b(event):
            return

        holder = BaseEventHandler("notice")
        holder.register(handler_a)
        holder.register(handler_b)
        event = Event({"id": "n1", "type": "notice", "detail_type": "friend_increase",
                       "platform": "test", "self": {"user_id": "bot_x"}, "user_id": "u1"})
        try:
            await holder._process_event(event)
        finally:
            holder.unregister(handler_a)
            holder.unregister(handler_b)

        assert "message" not in event
        assert event["note"] == 1

    @pytest.mark.asyncio
    async def test_stop_flag_merges_from_any_copy(self):
        """任一副本的阻断标记合并回原事件，低优先级组不再执行"""
        low_priority_seen = []

        async def handler_stop(event):
            event.done(claim=False)

        async def handler_plain(event):
            return

        async def handler_low(event):
            low_priority_seen.append(True)

        holder = BaseEventHandler("message")
        holder.register(handler_stop)
        holder.register(handler_plain)
        holder.register(handler_low, priority=-10)
        event = Event(_message_event())
        try:
            await holder._process_event(event)
        finally:
            holder.unregister(handler_stop)
            holder.unregister(handler_plain)
            holder.unregister(handler_low)

        assert event.is_stopped()
        assert low_priority_seen == []

    @pytest.mark.asyncio
    async def test_raw_payload_is_deep_copied_per_handler(self):
        """同优先级副本各自深拷贝 *_raw 载荷：只读处理器看不到并行处理器的改写"""
        seen = []

        async def writer(event):
            event["onebot_raw"]["touched_by"] = "writer"

        async def reader(event):
            await asyncio.sleep(0.02)
            seen.append(event["onebot_raw"].get("touched_by"))

        holder = BaseEventHandler("message")
        holder.register(writer)
        holder.register(reader)
        event = Event(_message_event(onebot_raw={"keep": True}))
        try:
            await holder._process_event(event)
        finally:
            holder.unregister(writer)
            holder.unregister(reader)

        assert seen == [None]
        assert event["onebot_raw"] == {"keep": True, "touched_by": "writer"}


# ==================== 中间件 / 直连处理器 ====================

class TestMiddlewareAndDirectHandlers:
    """中间件异常隔离与直连处理器语义"""

    @pytest.mark.asyncio
    async def test_middleware_exception_does_not_break_dispatch(self):
        """中间件抛异常 → 留痕后按放行处理，后续中间件与处理器照常执行"""
        manager = _new_manager()
        received = []

        async def broken_middleware(data):
            raise RuntimeError("middleware boom")

        async def marking_middleware(data):
            data["marked"] = True
            return data

        @manager.on("message")
        async def handler(data):
            received.append(data.get("marked"))

        manager.middleware(broken_middleware)
        manager.middleware(marking_middleware)

        with patch.object(adapter_module, "logger") as mock_logger:
            await manager.emit(_message_event(id="mw-err"))
            await asyncio.sleep(0.05)

        assert received == [True]
        assert any(
            "middleware boom" in str(call) for call in mock_logger.error.call_args_list
        )

    @pytest.mark.asyncio
    async def test_direct_handler_ignores_self_message_when_enabled(self):
        """直连处理器对机器人自身消息同样忽略（与模块级处理器口径一致）"""
        manager = _new_manager()
        received = []

        @manager.on("message")
        async def handler(data):
            received.append(data.get("user_id"))

        self_message = _message_event(id="self-1", user_id="bot_x")
        with patch.object(adapter_module, "get_event_config_value", return_value=True):
            await manager.emit(self_message)
            await asyncio.sleep(0.05)
        assert received == []

        with patch.object(adapter_module, "get_event_config_value", return_value=False):
            await manager.emit(_message_event(id="self-2", user_id="bot_x"))
            await asyncio.sleep(0.05)
        assert received == ["bot_x"]

    @pytest.mark.asyncio
    async def test_direct_handlers_get_independent_top_level_copies(self):
        """多个直连处理器各持一份顶层副本：并行改写互不泄露"""
        manager = _new_manager()
        seen = []

        @manager.on("message")
        async def writer(data):
            data["written"] = "by-writer"

        @manager.on("message")
        async def reader(data):
            await asyncio.sleep(0.02)
            seen.append(data.get("written"))

        await manager.emit(_message_event(id="copy-1"))
        await asyncio.sleep(0.1)

        assert seen == [None]

    @pytest.mark.asyncio
    async def test_direct_handler_outside_owner_scope_is_skipped(self, monkeypatch):
        """带 owner 的直连处理器：事件不在该 owner 作用域内时跳过分发"""
        manager = _new_manager()
        received = []

        with owner_scope("ScopedMod"):

            @manager.on("message")
            async def handler(data):
                received.append(data.get("id"))

        assert manager._onebot_handlers["message"][-1]["owner"] == "ScopedMod"

        scope_module = importlib.import_module("ErisPulse.Core.scope")
        monkeypatch.setattr(scope_module.scope, "is_allowed", lambda *args, **kwargs: False)
        await manager.emit(_message_event(id="scoped-1"))
        await asyncio.sleep(0.05)
        assert received == []

        monkeypatch.setattr(scope_module.scope, "is_allowed", lambda *args, **kwargs: True)
        await manager.emit(_message_event(id="scoped-2"))
        await asyncio.sleep(0.05)
        assert received == ["scoped-2"]


# ==================== 事件幂等去重 ====================

class TestDedupeKeyAndTtl:
    """去重键带 Bot 维度；记录带存活时间"""

    def test_key_includes_self_id(self):
        """同平台同事件 id、不同 Bot → 不互吞"""
        from ErisPulse.Core.adapter import adapter

        saved = adapter._event_dedupe_enabled
        adapter._event_dedupe_enabled = True
        adapter._seen_event_ids.clear()
        try:
            first = adapter._is_duplicate_event("777", "onebot11", {"self": {"user_id": "b1"}})
            other_bot = adapter._is_duplicate_event("777", "onebot11", {"self": {"user_id": "b2"}})
            repeat = adapter._is_duplicate_event("777", "onebot11", {"self": {"user_id": "b1"}})
        finally:
            adapter._event_dedupe_enabled = saved
            adapter._seen_event_ids.clear()

        assert first is False
        assert other_bot is False
        assert repeat is True

    def test_expired_record_lets_same_id_through(self):
        """登记超过存活时间的记录视为过期：同 id 事件重新分发"""
        from ErisPulse.Core.adapter import adapter

        saved = adapter._event_dedupe_enabled
        adapter._event_dedupe_enabled = True
        adapter._seen_event_ids.clear()
        try:
            adapter._is_duplicate_event("888", "onebot11", {"self": {"user_id": "b1"}})
            key = next(iter(adapter._seen_event_ids))
            adapter._seen_event_ids[key] -= 10_000
            assert adapter._is_duplicate_event("888", "onebot11", {"self": {"user_id": "b1"}}) is False
        finally:
            adapter._event_dedupe_enabled = saved
            adapter._seen_event_ids.clear()


# ==================== 命令重名 priority / 任务归属 ====================

class TestCommandPriorityAndTaskOwner:
    """命令重名按 priority 决胜；处理器任务创建即登记归属"""

    @pytest.fixture(autouse=True)
    def clean_state(self, _clean_event_command_state):
        yield
        from ErisPulse.Core.Event.command import command

        command.commands.pop("prio_cmd", None)
        command.aliases.pop("prio_cmd", None)

    def test_lower_priority_duplicate_is_skipped(self):
        """后注册者 priority 更低 → 不注册，既有命令保留"""
        from ErisPulse.Core.Event.command import command

        with owner_scope("ModHigh"):
            @command("prio_cmd", priority=5)
            async def high(event):
                return "high"

        with owner_scope("ModLow"):
            @command("prio_cmd", priority=1)
            async def low(event):
                return "low"

        assert command.commands["prio_cmd"]["owner"] == "ModHigh"
        assert command.commands["prio_cmd"]["priority"] == 5

    def test_higher_priority_duplicate_overrides(self):
        """后注册者 priority 更高 → 顶掉既有命令"""
        from ErisPulse.Core.Event.command import command

        with owner_scope("ModLow"):
            @command("prio_cmd", priority=1)
            async def low(event):
                return "low"

        with owner_scope("ModHigh"):
            @command("prio_cmd", priority=5)
            async def high(event):
                return "high"

        assert command.commands["prio_cmd"]["owner"] == "ModHigh"
        assert command.commands["prio_cmd"]["priority"] == 5

    def test_equal_priority_keeps_last_registration(self):
        """priority 相等 → 维持后注册者生效"""
        from ErisPulse.Core.Event.command import command

        with owner_scope("ModFirst"):
            @command("prio_cmd")
            async def first(event):
                return "first"

        with owner_scope("ModSecond"):
            @command("prio_cmd")
            async def second(event):
                return "second"

        assert command.commands["prio_cmd"]["owner"] == "ModSecond"

    @pytest.mark.asyncio
    async def test_handler_task_registered_under_owner_at_creation(self):
        """带 owner 分发的处理器任务创建瞬间即登记到该 owner 名下"""
        from ErisPulse.runtime.tasks import install_owner_task_factory

        install_owner_task_factory(asyncio.get_running_loop())
        manager = _new_manager()
        release = asyncio.Event()
        started = asyncio.Event()

        async def slow_handler(data):
            started.set()
            await release.wait()

        task = manager._dispatch_handler_task(
            slow_handler, {}, event_type="message", platform="test", owner="OwnerMod"
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=1)
            assert task in get_owner_tasks("OwnerMod")
        finally:
            release.set()
            await asyncio.wait_for(task, timeout=1)
        assert task not in get_owner_tasks("OwnerMod")

    @pytest.mark.asyncio
    async def test_wait_for_temp_handler_carries_owner(self):
        """wait_for 的临时处理器带调用方 owner，可被按 owner 注销"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import interaction

        event = Event(_message_event(id="wait-owner"))
        with owner_scope("WaiterMod"):
            waiter = asyncio.create_task(event.wait_for("notice", timeout=0.5))
        try:
            await asyncio.sleep(0.02)
            entries = adapter._onebot_handlers.get("notice", [])
            assert any(entry.get("owner") == "WaiterMod" for entry in entries)
        finally:
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiter
            adapter._onebot_handlers.get("notice", []).clear()
            interaction.clear()


# ==================== 慢处理器日志 ====================


class TestSlowHandlerLogging:
    """阈值读取失败回落模块常量；调用过 wait_reply 的慢处理器走白名单告警"""

    @staticmethod
    async def _dispatch(handler):
        holder = BaseEventHandler("notice")
        holder.register(handler)
        event = Event({"id": "n-slow", "type": "notice", "detail_type": "friend_increase",
                       "platform": "test", "self": {"user_id": "bot_x"}, "user_id": "u1"})
        try:
            await holder._process_event(event)
        finally:
            holder.unregister(handler)

    @pytest.mark.asyncio
    async def test_threshold_falls_back_when_config_unreadable(self, monkeypatch):
        real = base_module.get_framework_value

        def unreachable(key, default=None):
            if key == "handler_slow_threshold":
                raise RuntimeError("config down")
            return real(key, default)

        monkeypatch.setattr(base_module, "get_framework_value", unreachable)
        seen = []

        async def handler(event):
            seen.append(event["id"])

        await self._dispatch(handler)

        assert seen == ["n-slow"]

    @pytest.mark.asyncio
    async def test_wait_reply_slow_handler_warns_with_wait_key(self, monkeypatch):
        real = base_module.get_framework_value
        monkeypatch.setattr(
            base_module,
            "get_framework_value",
            lambda key, default=None: 0.0 if key == "handler_slow_threshold" else real(key, default),
        )
        keys = []
        real_t = base_module.i18n.t

        def spy_t(key, **kwargs):
            keys.append(key)
            return real_t(key, **kwargs)

        monkeypatch.setattr(base_module.i18n, "t", spy_t)
        monkeypatch.setattr(base_module.logger, "warning", lambda msg, *args, **kwargs: None)

        async def handler(event):
            base_module.handler_waits.get().append({"wait_key": "menu", "duration": 0.0})
            # > Windows 3.12 time.monotonic 粒度（15.6ms）：10ms 休眠可能在同一时钟滴答内
            # 结束，_elapsed 恰为 0.0 而不满足 _pure > 0.0 的告警条件
            await asyncio.sleep(0.05)

        await self._dispatch(handler)

        assert "core.event.slow_handler_wait" in keys
        assert "core.event.slow_handler" not in keys
