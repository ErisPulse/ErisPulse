"""
生命周期管理单元测试

测试生命周期事件管理器的功能
"""

import asyncio
import importlib
from unittest.mock import patch

import pytest

from ErisPulse.Core.lifecycle import LifecycleManager, lifecycle

logger_module = importlib.import_module("ErisPulse.Core.logger")

# ==================== LifecycleManager 测试 ====================


class TestLifecycleManager:
    """生命周期管理器测试类"""

    @pytest.fixture
    def manager(self):
        """创建生命周期管理器实例"""
        manager = LifecycleManager()
        manager._hooks.clear()
        manager._timers.clear()
        return manager

    # ==================== 事件注册测试 ====================

    def test_register_handler(self, manager):
        """测试注册事件处理器"""
        called = []

        def test_handler(event_data):
            called.append(event_data)

        # 执行
        manager.on("test_event")(test_handler)

        # 验证
        assert "test_event" in manager._hooks
        assert len(manager._hooks["test_event"]) == 1

    def test_register_multiple_hooks(self, manager):
        """测试注册多个处理器到同一事件"""
        called = []

        def handler1(event_data):
            called.append(1)

        def handler2(event_data):
            called.append(2)

        # 执行
        manager.on("test_event")(handler1)
        manager.on("test_event")(handler2)

        # 验证
        assert len(manager._hooks["test_event"]) == 2

    def test_register_invalid_event_name(self, manager):
        """测试注册无效的事件名"""
        # 空字符串
        with pytest.raises(ValueError, match="非空字符串"):
            manager.on("")

        # None
        with pytest.raises(ValueError, match="非空字符串"):
            manager.on(None)

    # ==================== 计时器测试 ====================

    def test_start_timer(self, manager):
        """测试开始计时"""

        # 执行
        manager.start_timer("test_timer")

        # 验证
        assert "test_timer" in manager._timers
        assert isinstance(manager._timers["test_timer"], float)

    def test_get_duration(self, manager):
        """测试获取持续时间"""
        import time

        # 开始计时
        manager.start_timer("test_timer")

        # 等待一小段时间
        time.sleep(0.1)

        # 执行
        duration = manager.get_duration("test_timer")

        # 验证
        assert duration >= 0.1
        assert duration < 0.2

    def test_stop_timer(self, manager):
        """测试停止计时"""
        import time

        # 开始计时
        manager.start_timer("test_timer")

        # 等待一小段时间
        time.sleep(0.1)

        # 停止计时
        duration = manager.stop_timer("test_timer")

        # 验证
        assert duration >= 0.1
        assert "test_timer" not in manager._timers

    def test_stop_nonexistent_timer(self, manager):
        """测试停止不存在的计时器"""
        # 执行
        duration = manager.stop_timer("nonexistent")

        # 验证（返回0）
        assert duration == 0.0

    def test_get_duration_nonexistent_timer(self, manager):
        """测试获取不存在的计时器持续时间"""
        # 执行
        duration = manager.get_duration("nonexistent")

        # 验证（返回0）
        assert duration == 0.0

    # ==================== 事件提交测试 ====================

    @pytest.mark.asyncio
    async def test_submit_event_success(self, manager):
        """测试成功提交事件"""
        called = []

        def handler(event_data):
            called.append(event_data)

        # 注册处理器
        manager.on("test_event")(handler)

        # 执行
        await manager.submit_event("test_event", data={"test": True})

        # 验证
        assert len(called) == 1
        assert called[0]["event"] == "test_event"
        assert called[0]["data"]["test"] is True

    @pytest.mark.asyncio
    async def test_submit_event_with_custom_fields(self, manager):
        """测试提交带自定义字段的事件"""
        called = []

        def handler(event_data):
            called.append(event_data)

        # 注册处理器
        manager.on("custom_event")(handler)

        # 执行
        await manager.submit_event(
            "custom_event", source="TestModule", msg="自定义消息", data={"key": "value"}
        )

        # 验证
        assert len(called) == 1
        assert called[0]["event"] == "custom_event"
        assert called[0]["source"] == "TestModule"
        assert called[0]["msg"] == "自定义消息"
        assert called[0]["data"]["key"] == "value"
        assert "timestamp" in called[0]

    @pytest.mark.asyncio
    async def test_submit_event_wildcard_handler(self, manager):
        """测试通配符处理器"""
        called = []

        def wildcard_handler(event_data):
            called.append(("wildcard", event_data))

        # 注册通配符处理器
        manager.on("*")(wildcard_handler)

        # 执行
        await manager.submit_event("any_event")

        # 验证
        assert len(called) == 1
        assert called[0][0] == "wildcard"

    @pytest.mark.asyncio
    async def test_submit_event_parent_handler(self, manager):
        """测试父级事件处理器（点式结构）"""
        called = []

        def parent_handler(event_data):
            called.append(("parent", event_data))

        def specific_handler(event_data):
            called.append(("specific", event_data))

        # 注册父级和特定处理器
        manager.on("module")(parent_handler)
        manager.on("module.init")(specific_handler)

        # 执行
        await manager.submit_event("module.init")

        # 验证（父级和特定都会被触发）
        assert len(called) == 2
        assert any(c[0] == "parent" for c in called)
        assert any(c[0] == "specific" for c in called)

    @pytest.mark.asyncio
    async def test_submit_event_multiple_hooks(self, manager):
        """测试事件触发多个处理器"""
        called = []

        def handler1(event_data):
            called.append(1)

        def handler2(event_data):
            called.append(2)

        def handler3(event_data):
            called.append(3)

        # 注册多个处理器
        manager.on("test_event")(handler1)
        manager.on("test_event")(handler2)
        manager.on("test_event")(handler3)

        # 执行
        await manager.submit_event("test_event")

        # 验证（所有处理器都被调用）
        assert len(called) == 3
        assert 1 in called
        assert 2 in called
        assert 3 in called

    @pytest.mark.asyncio
    async def test_submit_event_async_handler(self, manager):
        """测试异步事件处理器"""
        called = []

        async def async_handler(event_data):
            await asyncio.sleep(0.01)
            called.append("async")

        # 注册异步处理器
        manager.on("async_event")(async_handler)

        # 执行
        await manager.submit_event("async_event")

        # 验证
        assert len(called) == 1
        assert called[0] == "async"

    @pytest.mark.asyncio
    async def test_submit_event_sync_handler(self, manager):
        """测试同步事件处理器"""
        called = []

        def sync_handler(event_data):
            called.append("sync")

        # 注册同步处理器
        manager.on("sync_event")(sync_handler)

        # 执行
        await manager.submit_event("sync_event")

        # 验证
        assert len(called) == 1
        assert called[0] == "sync"

    # ==================== 事件验证测试 ====================

    @pytest.mark.asyncio
    async def test_validate_event_missing_required_field(self, manager):
        """测试验证缺少必填字段的事件"""
        # Mock logger
        with patch.object(logger_module, "logger") as mock_logger:
            # 执行（缺少event字段）
            await manager.submit_event(None, data={})

            # 验证错误被记录
            assert mock_logger.error.called

    @pytest.mark.asyncio
    async def test_submit_event_with_handler_error(self, manager):
        """测试处理器执行错误"""
        error_handler_called = []
        normal_handler_called = []

        def error_handler(event_data):
            error_handler_called.append(1)
            raise Exception("Test error")

        def normal_handler(event_data):
            normal_handler_called.append(2)

        # 注册处理器
        manager.on("test_event")(error_handler)
        manager.on("test_event")(normal_handler)

        # Mock logger
        with patch.object(logger_module, "logger") as mock_logger:
            # 执行
            await manager.submit_event("test_event")

            # 验证
            # 错误被记录
            assert mock_logger.error.called
            # 正常处理器仍然被调用
            assert len(normal_handler_called) == 1

    # ==================== 一次性注册 & 监听者查询测试 ====================

    @pytest.mark.asyncio
    async def test_once_auto_unregisters_after_single_fire(self, manager):
        """once 注册的处理器只触发一次，之后自动注销"""
        called = []

        @manager.once("oneshot.event")
        async def handler(data):
            called.append(data)

        # 之前 has_handlers 应为 True
        assert manager.has_handlers("oneshot.event")
        await manager.emit("oneshot.event", {"n": 1})
        await manager.emit("oneshot.event", {"n": 2})

        assert [c["n"] for c in called] == [1]
        # 触发一次后自动注销
        assert not manager.has_handlers("oneshot.event")

    @pytest.mark.asyncio
    async def test_once_sync_handler(self, manager):
        """once 同样支持同步处理器"""
        called = []

        @manager.once("oneshot.sync")
        def handler(data):
            called.append(data)

        manager.emit_sync("oneshot.sync", "first")
        manager.emit_sync("oneshot.sync", "second")

        assert called == ["first"]

    def test_has_handlers_wildcard_parent_and_empty(self, manager):
        """has_handlers 覆盖通配符、父级事件与无监听者三种情形"""
        assert not manager.has_handlers("no.such.event")

        manager.register("config", lambda d: None)
        # 父级事件命中
        assert manager.has_handlers("config.set")
        # 精确命中
        assert manager.has_handlers("config")

        manager.register("*", lambda d: None)
        # 通配符命中任意事件
        assert manager.has_handlers("anything.at.all")

    def test_has_handlers_invalid_event(self, manager):
        """非法事件名返回 False 而非抛异常"""
        assert not manager.has_handlers("")
        assert not manager.has_handlers(None)  # type: ignore[arg-type]


# ==================== 全局生命周期实例测试 ====================


class TestGlobalLifecycle:
    """全局生命周期实例测试"""

    @pytest.fixture(autouse=True)
    def reset_global(self):
        """重置全局实例"""
        original_hooks = lifecycle._hooks.copy()
        lifecycle._hooks.clear()
        yield
        lifecycle._hooks.clear()
        lifecycle._hooks.update(original_hooks)

    def test_global_instance_exists(self):
        """测试全局实例存在"""
        assert lifecycle is not None
        assert isinstance(lifecycle, LifecycleManager)

    def test_standard_events_defined(self):
        """测试标准事件已定义"""
        assert "core" in lifecycle.STANDARD_EVENTS
        assert "module" in lifecycle.STANDARD_EVENTS
        assert "adapter" in lifecycle.STANDARD_EVENTS
        assert "server" in lifecycle.STANDARD_EVENTS


# ==================== 标准事件测试 ====================


class TestStandardEvents:
    """标准事件测试类"""

    @pytest.fixture
    def manager(self):
        """创建生命周期管理器实例"""
        manager = LifecycleManager()
        manager._hooks.clear()
        return manager

    @pytest.mark.asyncio
    async def test_core_init_events(self, manager):
        """测试核心初始化事件"""
        events = []

        @manager.on("core.init.start")
        async def on_start(data):
            events.append(("start", data))

        @manager.on("core.init.complete")
        async def on_complete(data):
            events.append(("complete", data))

        # 模拟核心初始化
        await manager.submit_event("core.init.start")
        await manager.submit_event(
            "core.init.complete", data={"duration": 1.5, "success": True}
        )

        # 验证
        assert len(events) == 2
        assert events[0][0] == "start"
        assert events[1][0] == "complete"

    @pytest.mark.asyncio
    async def test_module_events(self, manager):
        """测试模块生命周期事件"""
        events = []

        @manager.on("module.load")
        async def on_load(data):
            events.append(("load", data))

        @manager.on("module.init")
        async def on_init(data):
            events.append(("init", data))

        @manager.on("module.unload")
        async def on_unload(data):
            events.append(("unload", data))

        # 模拟模块生命周期
        await manager.submit_event(
            "module.load", data={"module_name": "TestModule", "success": True}
        )
        await manager.submit_event(
            "module.init", data={"module_name": "TestModule", "success": True}
        )
        await manager.submit_event(
            "module.unload", data={"module_name": "TestModule", "success": True}
        )

        # 验证
        assert len(events) == 3
        assert all(event[1]["data"]["module_name"] == "TestModule" for event in events)

    @pytest.mark.asyncio
    async def test_adapter_events(self, manager):
        """测试适配器生命周期事件"""
        events = []

        @manager.on("adapter.load")
        async def on_load(data):
            events.append(("load", data))

        @manager.on("adapter.start")
        async def on_start(data):
            events.append(("start", data))

        @manager.on("adapter.status.change")
        async def on_status_change(data):
            events.append(("status_change", data))

        @manager.on("adapter.stop")
        async def on_stop(data):
            events.append(("stop", data))

        @manager.on("adapter.stopped")
        async def on_stopped(data):
            events.append(("stopped", data))

        # 模拟适配器生命周期
        await manager.submit_event(
            "adapter.load", data={"platform": "test_platform", "success": True}
        )
        await manager.submit_event(
            "adapter.start", data={"platforms": ["test_platform"]}
        )
        await manager.submit_event(
            "adapter.status.change",
            data={"platform": "test_platform", "status": "started"},
        )
        await manager.submit_event("adapter.stop", data={})
        await manager.submit_event("adapter.stopped", data={})

        # 验证
        assert len(events) == 5

    @pytest.mark.asyncio
    async def test_server_events(self, manager):
        """测试服务器生命周期事件"""
        events = []

        @manager.on("server.start")
        async def on_start(data):
            events.append(("start", data))

        @manager.on("server.stop")
        async def on_stop(data):
            events.append(("stop", data))

        # 模拟服务器生命周期
        await manager.submit_event(
            "server.start",
            data={"base_url": "http://localhost:8000", "host": "0.0.0.0", "port": 8000},
        )
        await manager.submit_event("server.stop", data={})

        # 验证
        assert len(events) == 2
        assert events[0][1]["data"]["host"] == "0.0.0.0"
        assert events[0][1]["data"]["port"] == 8000


# ==================== Owner 追踪与清理测试 ====================


class TestLifecycleOwnerTracking:
    """生命周期钩子的 owner 追踪和按 owner 清理功能测试"""

    @pytest.fixture
    def manager(self):
        """创建生命周期管理器实例"""
        manager = LifecycleManager()
        manager._hooks.clear()
        manager._timers.clear()
        return manager

    def test_register_with_owner(self, manager):
        """测试注册钩子时自动标记 owner"""
        from ErisPulse.runtime.context import current_owner

        def handler(data):
            pass

        # 设置 owner 上下文后注册
        token = current_owner.set("TestModule")
        try:
            manager.register("test.event", handler)
        finally:
            current_owner.reset(token)

        # 验证 owner 被正确标记
        assert len(manager._hooks["test.event"]) == 1
        priority, func, owner, depends = manager._hooks["test.event"][0]
        assert owner == "TestModule"

    def test_register_without_owner(self, manager):
        """测试不在 owner 上下文中注册时 owner 为 None"""

        def handler(data):
            pass

        manager.register("test.event", handler)

        priority, func, owner, depends = manager._hooks["test.event"][0]
        assert owner is None

    def test_unregister_by_owner(self, manager):
        """测试按 owner 取消注册所有钩子"""
        from ErisPulse.runtime.context import current_owner

        def handler1(data):
            pass

        def handler2(data):
            pass

        def handler3(data):
            pass

        # 模拟模块 A 注册的钩子
        token = current_owner.set("ModuleA")
        try:
            manager.register("event.one", handler1)
            manager.register("event.two", handler2)
        finally:
            current_owner.reset(token)

        # 模拟框架自身注册的钩子（无 owner）
        manager.register("event.one", handler3)

        # 卸载模块 A
        removed = manager.unregister_by_owner("ModuleA")

        # 验证清理了 2 个钩子
        assert removed == 2
        # event.one 只剩无 owner 的 handler3
        assert len(manager._hooks["event.one"]) == 1
        assert manager._hooks["event.one"][0][1] is handler3
        # event.two 被完全移除
        assert "event.two" not in manager._hooks

    def test_unregister_by_owner_nonexistent(self, manager):
        """测试取消不存在的 owner 时返回 0"""
        removed = manager.unregister_by_owner("NonExistent")
        assert removed == 0

    @pytest.mark.asyncio
    async def test_emit_still_works_with_owner_tuples(self, manager):
        """测试触发事件时三元组格式正常工作"""
        results = []

        @manager.on("test.event")
        async def handler(data):
            results.append(data)

        await manager.emit("test.event", {"key": "value"})
        assert len(results) == 1
        assert results[0]["key"] == "value"


# ==================== 定向传播（emit to=）测试 ====================


class TestDirectedEmit:
    """emit(..., to=) 定向投递：仅分发给指定 owner 注册的处理器"""

    @pytest.fixture
    def manager(self):
        """创建生命周期管理器实例"""
        manager = LifecycleManager()
        manager._hooks.clear()
        manager._timers.clear()
        return manager

    @pytest.mark.asyncio
    async def test_to_delivers_only_to_owner_hooks(self, manager):
        """定向投递只触发目标 owner 的钩子，其它 owner 不感知"""
        from ErisPulse.runtime.context import current_owner

        got_a, got_b = [], []

        def make(reg_owner, sink):
            token = current_owner.set(reg_owner)
            try:
                manager.register("maintenance", lambda d: sink.append(d))
            finally:
                current_owner.reset(token)

        make("ModuleA", got_a)
        make("ModuleB", got_b)

        await manager.emit("maintenance", {"action": "reload"}, to="ModuleA")

        assert len(got_a) == 1
        assert got_b == []

    @pytest.mark.asyncio
    async def test_to_parent_prefix_with_owner(self, manager):
        """定向投递支持点式父级前缀匹配（按 owner 过滤）"""
        from ErisPulse.runtime.context import current_owner

        got = []
        token = current_owner.set("Chat")
        try:
            manager.register("message", lambda d: got.append(d))
        finally:
            current_owner.reset(token)

        await manager.emit("message.received", {"text": "hi"}, to="Chat")

        assert got == [{"text": "hi"}]

    @pytest.mark.asyncio
    async def test_to_wildcard_excluded(self, manager):
        """通配符 * 处理器不参与定向分发"""
        from ErisPulse.runtime.context import current_owner

        wildcard_called = []
        manager.register("*", lambda d: wildcard_called.append(d))

        got = []
        token = current_owner.set("Chat")
        try:
            manager.register("solo", lambda d: got.append(d))
        finally:
            current_owner.reset(token)

        await manager.emit("solo", {"n": 1}, to="Chat")

        assert got == [{"n": 1}]
        assert wildcard_called == []

    @pytest.mark.asyncio
    async def test_to_unknown_owner_silent(self, manager):
        """目标 owner 无已注册钩子时静默丢弃，data 原样返回"""
        from ErisPulse.runtime.context import current_owner

        got = []
        token = current_owner.set("Chat")
        try:
            manager.register("solo", lambda d: got.append(d))
        finally:
            current_owner.reset(token)

        result = await manager.emit("solo", {"n": 1}, to="Ghost")

        assert result == {"n": 1}
        assert got == []

    @pytest.mark.asyncio
    async def test_to_handler_chain_return_value(self, manager):
        """定向投递下处理器返回非 None 值继续沿链传递"""
        from ErisPulse.runtime.context import current_owner

        token = current_owner.set("Chat")
        try:
            @manager.on("chain")
            async def first(data):
                return {**data, "step": 1}

            @manager.on("chain")
            async def second(data):
                return {**data, "step": 2}
        finally:
            current_owner.reset(token)

        result = await manager.emit("chain", {}, to="Chat")

        assert result == {"step": 2}

    @pytest.mark.asyncio
    async def test_to_attaches_trace_id(self, manager):
        """定向投递时 dict 数据自动附加 _trace_id（不覆盖已有值）"""
        from ErisPulse.runtime.context import current_owner, current_trace_id

        got = []
        token = current_owner.set("Chat")
        try:
            manager.register("traced", lambda d: got.append(d))
        finally:
            current_owner.reset(token)

        tid = current_trace_id.set("trace-xyz")
        try:
            await manager.emit("traced", {"n": 1}, to="Chat")
            await manager.emit("traced", {"n": 2, "_trace_id": "keep"}, to="Chat")
        finally:
            current_trace_id.reset(tid)

        assert got[0]["_trace_id"] == "trace-xyz"
        assert got[1]["_trace_id"] == "keep"

    @pytest.mark.asyncio
    async def test_to_empty_rejected(self, manager):
        """to 为空字符串时抛 ValueError"""
        with pytest.raises(ValueError):
            await manager.emit("some.event", {}, to="")

        with pytest.raises(ValueError):
            manager.emit_sync("some.event", {}, to="")

    @pytest.mark.asyncio
    async def test_broadcast_without_to_unaffected(self, manager):
        """不带 to 的广播路径不受影响：无 owner 钩子照常触发"""
        got = []
        manager.register("solo", lambda d: got.append(d))

        await manager.emit("solo", {"n": 1})

        assert got == [{"n": 1}]

    def test_emit_sync_with_to(self, manager):
        """emit_sync 定向传播按 owner 过滤"""
        from ErisPulse.runtime.context import current_owner

        got_a, got_b = [], []

        def make(reg_owner, sink):
            token = current_owner.set(reg_owner)
            try:
                manager.register("sync.evt", lambda d: sink.append(d))
            finally:
                current_owner.reset(token)

        make("ModuleA", got_a)
        make("ModuleB", got_b)

        manager.emit_sync("sync.evt", {"n": 1}, to="ModuleB")

        assert got_b == [{"n": 1}]
        assert got_a == []

    @pytest.mark.asyncio
    async def test_submit_event_with_to(self, manager):
        """submit_event 透传 to= 给 emit"""
        from ErisPulse.runtime.context import current_owner

        got_a, got_b = [], []

        def make(reg_owner, sink):
            token = current_owner.set(reg_owner)
            try:
                manager.register("submit.evt", lambda d: sink.append(d))
            finally:
                current_owner.reset(token)

        make("ModuleA", got_a)
        make("ModuleB", got_b)

        await manager.submit_event("submit.evt", data={"k": "v"}, to="ModuleA")

        assert len(got_a) == 1
        assert got_a[0]["event"] == "submit.evt"
        assert got_a[0]["data"] == {"k": "v"}
        assert got_b == []

    @pytest.mark.asyncio
    async def test_submit_event_with_empty_to_rejected(self, manager):
        """submit_event 空字符串 to 同样抛 ValueError"""
        with pytest.raises(ValueError):
            await manager.submit_event("some.event", to="")


# ==================== 同步分发链上的异步依赖 ====================


class TestSyncDispatchWithAsyncDepends:
    """emit_sync 上声明了协程依赖的处理器整体调度到事件循环执行"""

    @pytest.fixture
    def manager(self):
        manager = LifecycleManager()
        manager._hooks.clear()
        manager._timers.clear()
        return manager

    @pytest.mark.asyncio
    async def test_sync_handler_with_async_dep_is_scheduled(self, manager):
        """同步处理器 + 协程依赖：处理器执行且拿到已解析的依赖值"""
        from ErisPulse.Core import Depends

        seen = []

        async def get_value(data):
            return 42

        def handler(data, value=Depends(get_value)):
            seen.append(value)

        manager.on("sync.dep")(handler)
        manager.emit_sync("sync.dep", {"k": 1})
        await asyncio.sleep(0.05)

        assert seen == [42]

    @pytest.mark.asyncio
    async def test_async_handler_with_async_dep_is_scheduled(self, manager):
        """协程处理器 + 协程依赖：处理器执行且拿到已解析的依赖值"""
        from ErisPulse.Core import Depends

        seen = []

        async def get_value(data):
            return "resolved"

        async def handler(data, value=Depends(get_value)):
            seen.append(value)

        manager.on("async.dep")(handler)
        manager.emit_sync("async.dep", {"k": 1})
        await asyncio.sleep(0.05)

        assert seen == ["resolved"]

    @pytest.mark.asyncio
    async def test_handler_own_type_error_is_logged_not_swallowed(self, manager):
        """处理器自身抛出的 TypeError 按处理器错误留痕，不与异步依赖混淆"""
        def bad_handler(data):
            raise TypeError("user bug")

        manager.on("bad.evt")(bad_handler)
        with patch.object(logger_module, "logger") as fake_logger:
            manager.emit_sync("bad.evt", {"k": 1})

        assert fake_logger.error.called
        logged = fake_logger.error.call_args[0][0]
        assert "user bug" in logged
