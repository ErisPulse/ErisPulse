"""
适配器运行时加固单元测试

覆盖 2.13 收口的适配器 / 路由修复：
- enable / disable 同步运行态：启用即启动已注册实例、禁用即停止运行实例
- 适配器实例化在平台名的归属上下文内进行（构造期注册的处理器归属本平台）
- 单平台 shutdown 取消该平台名下在途的处理器任务
- 注销单条 HTTP 路由时清理路径级中间件登记与限流窗口记录
"""

import asyncio
import importlib
import time
from unittest.mock import Mock, patch

import pytest

from ErisPulse.Core.Bases import BaseAdapter
from ErisPulse.runtime.context import owner_scope
from ErisPulse.runtime.tasks import get_owner_tasks, install_owner_task_factory

adapter_module = importlib.import_module("ErisPulse.Core.adapter")
router_module = importlib.import_module("ErisPulse.Core.router")


class _Stub(BaseAdapter):
    def __init__(self, sdk=None):
        super().__init__(sdk)
        self.started = 0
        self.stopped = 0

    async def start(self):
        self.started += 1

    async def shutdown(self):
        self.stopped += 1

    async def call_api(self, endpoint, **params):
        return {}


def _new_manager() -> adapter_module.AdapterManager:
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
        "id": "evt-adapter-rt",
        "time": 1,
        "type": "message",
        "detail_type": "private",
        "platform": "test",
        "self": {"platform": "test", "user_id": "bot_x"},
        "user_id": "u1",
        "message": [{"type": "text", "data": {"text": "hi"}}],
        "alt_message": "hi",
    }
    event.update(extra)
    return event


class TestEnableDisableRuntimeSync:
    """enable / disable 写配置后同步运行态"""

    @pytest.mark.asyncio
    async def test_enable_starts_and_disable_stops_instance(self):
        manager = _new_manager()
        with patch.object(adapter_module, "config", Mock()):
            manager.register("rtplat", _Stub)
            instance = manager._adapters["rtplat"]
            assert manager.enable("rtplat") is True
            for _ in range(50):
                if instance.started and instance in manager._started_instances:
                    break
                await asyncio.sleep(0.02)
            assert instance.started == 1
            assert instance in manager._started_instances

            assert manager.disable("rtplat") is True
            # shutdown 经 await_with_timeout 包装在独立任务里执行：stub 计数递增
            # 与调用方把实例移出 _started_instances 不在同一轮事件循环，须等两者
            # 同时成立，避免轮询任务抢先观测到 stopped == 1 而误判
            for _ in range(50):
                if instance.stopped and instance not in manager._started_instances:
                    break
                await asyncio.sleep(0.02)
            assert instance.stopped == 1
            assert instance not in manager._started_instances

    def test_enable_without_running_loop_only_writes_config(self):
        """无事件循环：仅写配置，不留下未执行的协程"""
        manager = _new_manager()
        with patch.object(adapter_module, "config", Mock()) as mock_config:
            manager.register("rtplat2", _Stub)
            assert manager.enable("rtplat2") is True
            assert mock_config.setConfig.called
        instance = manager._adapters["rtplat2"]
        assert instance.started == 0


class TestAdapterInstanceOwner:
    """适配器实例化在平台名的归属上下文内"""

    def test_constructor_registrations_owned_by_platform(self):
        class _Registering(BaseAdapter):
            def __init__(self, sdk=None):
                super().__init__(sdk)
                self._handlers = []

                @adapter_module.adapter.on("message")
                async def handler(data):
                    return None

                self._handlers.append(handler)

            async def start(self):
                return None

            async def shutdown(self):
                return None

            async def call_api(self, endpoint, **params):
                return {}

        manager = _new_manager()
        manager.register("ownplat", _Registering)
        try:
            wrappers = [
                w
                for handlers in adapter_module.adapter._onebot_handlers.values()
                for w in handlers
                if w.get("owner") == "ownplat"
            ]
            assert len(wrappers) == 1
        finally:
            adapter_module.adapter.unregister_handlers_by_owner("ownplat")


class TestSinglePlatformShutdownDrainsOwnedHandlers:
    """单平台 shutdown 取消该平台名下在途处理器任务"""

    @pytest.mark.asyncio
    async def test_inflight_handler_task_cancelled_on_platform_shutdown(self):
        install_owner_task_factory(asyncio.get_running_loop())
        manager = _new_manager()
        manager.register("platx", _Stub)
        instance = manager._adapters["platx"]
        manager._started_instances.add(instance)

        started = asyncio.Event()
        release = asyncio.Event()

        with owner_scope("platx"):
            @manager.on("message")
            async def slow_handler(data):
                started.set()
                await release.wait()

        await manager.emit(_message_event())
        await asyncio.wait_for(started.wait(), timeout=1)
        owned = get_owner_tasks("platx")
        assert owned

        await manager.shutdown("platx")
        await asyncio.sleep(0.05)

        assert all(task.done() for task in owned)
        release.set()


class TestUnregisterHttpRouteState:
    """注销单条路由清理路径级状态"""

    def test_route_middlewares_and_rate_limit_state_cleared(self):
        import time

        manager = router_module.RouterManager()

        async def handler():
            return {"ok": True}

        manager.register_http_route(
            "ownmod", "/probe", handler, methods=["GET"], rate_limit="10/minute"
        )
        full_path = "/ownmod/probe"
        assert full_path in manager._route_middlewares
        key = f"route:{full_path}:203.0.113.7"
        manager._rate_limit_store[key] = [time.monotonic()]
        manager._rate_limit_windows[key] = 60

        assert manager.unregister_http_route("ownmod", "/probe") is True

        assert full_path not in manager._route_middlewares
        assert key not in manager._rate_limit_store
        assert key not in manager._rate_limit_windows


class TestRuntimeFailureBranches:
    """适配器运行期的失败分支：EventMixin 注册异常、关闭 / 排水超时、登记资源释放失败、调度失败"""

    def test_event_mixin_registration_failure_is_contained(self):
        class _MixinBoom(_Stub):
            def _ensure_event_mixin_registered(self):
                raise RuntimeError("mixin boom")

        manager = _new_manager()
        manager.register("mixinplat", _MixinBoom)

        assert "mixinplat" in manager._adapters

    @pytest.mark.asyncio
    async def test_stop_adapter_shutdown_timeout_still_cleans_up(self, monkeypatch):
        class _Stuck(_Stub):
            async def shutdown(self):
                await asyncio.Event().wait()

        manager = _new_manager()
        manager.register("stuckstop", _Stuck)
        instance = manager._adapters["stuckstop"]
        manager._started_instances.add(instance)
        monkeypatch.setattr(manager, "_shutdown_timeout", lambda: 0.05)

        started = time.monotonic()
        await manager._stop_adapter("stuckstop")

        assert time.monotonic() - started < 3
        assert instance not in manager._started_instances

    @pytest.mark.asyncio
    async def test_stop_adapter_returns_when_shutdown_swallows_cancel(self, monkeypatch):
        """适配器 shutdown 吞掉取消：到点即返回，不再被关闭链路拖住"""
        release = asyncio.Event()
        cancelled = []

        class _StubbornShutdown(_Stub):
            async def shutdown(self):
                while not release.is_set():
                    try:
                        await release.wait()
                    except asyncio.CancelledError:
                        cancelled.append(True)
                return "survived"

        manager = _new_manager()
        manager.register("stubbornstop", _StubbornShutdown)
        instance = manager._adapters["stubbornstop"]
        manager._started_instances.add(instance)
        monkeypatch.setattr(manager, "_shutdown_timeout", lambda: 0.05)

        try:
            started = time.monotonic()
            await manager._stop_adapter("stubbornstop")
            elapsed = time.monotonic() - started
            # 取消投递需一次循环轮转才落到吞取消协程的 except 分支
            await asyncio.sleep(0)
            await asyncio.sleep(0)

            assert elapsed < 1.0
            assert cancelled == [True]
            assert instance not in manager._started_instances
        finally:
            release.set()
            await asyncio.sleep(0)

    @pytest.mark.asyncio
    async def test_drain_timeout_with_uncancellable_task(self):
        manager = _new_manager()
        release = asyncio.Event()
        cancellations = []

        async def stubborn():
            # 吞掉每一次取消并继续等待：排水超时后仍存活，直到 release 置位
            while not release.is_set():
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    cancellations.append(True)
            return "survived"

        task = asyncio.get_running_loop().create_task(stubborn())
        await asyncio.sleep(0)  # 让 Task 先进入等待点，取消才会落在 await 上而非启动前
        manager._pending_handler_tasks.add(task)
        try:
            started = time.monotonic()
            await manager._drain_pending_handler_tasks(timeout=0.2)
            elapsed = time.monotonic() - started

            # 排水到点即返回，不被吞掉取消的 Task 拖住
            assert 0.1 <= elapsed < 3
            assert cancellations == [True]
            assert not task.done()
            assert manager._pending_handler_tasks == set()
        finally:
            release.set()
            assert await asyncio.wait_for(task, timeout=3) == "survived"

    @pytest.mark.asyncio
    async def test_drain_retrieves_failed_task_exception(self, caplog):
        """排水取回已结束任务的异常：失败处理器不在 GC 时再报 never retrieved"""
        import gc
        import logging

        async def failing():
            raise RuntimeError("handler boom")

        manager = _new_manager()
        task = asyncio.get_running_loop().create_task(failing())
        await asyncio.sleep(0)  # 让任务以异常结束
        manager._pending_handler_tasks.add(task)

        await manager._drain_pending_handler_tasks(timeout=1)

        assert task.done() and not task.cancelled()
        with caplog.at_level(logging.ERROR, logger="asyncio"):
            del task
            gc.collect()
        assert not [record for record in caplog.records if "never retrieved" in record.getMessage()]

    @pytest.mark.asyncio
    async def test_tracked_release_failure_is_contained(self, monkeypatch):
        async def boom(platform):
            raise RuntimeError("release boom")

        monkeypatch.setattr(adapter_module, "release_owner_tracked", boom)
        manager = _new_manager()

        await manager._cleanup_adapter_resources("ghostplat")

    @pytest.mark.asyncio
    async def test_start_platform_guards(self):
        manager = _new_manager()
        assert await manager._start_platform("missing") is False

        manager.register("rtp", _Stub)
        instance = manager._adapters["rtp"]
        manager._started_instances.add(instance)

        assert await manager._start_platform("rtp") is True
        assert instance.started == 0

    @pytest.mark.asyncio
    async def test_start_platform_failure_rolls_back(self):
        class _Boom(_Stub):
            async def start(self):
                raise RuntimeError("start boom")

        manager = _new_manager()
        manager.register("boomstart", _Boom)
        instance = manager._adapters["boomstart"]

        assert await manager._start_platform("boomstart") is False
        assert instance not in manager._started_instances
        assert instance.stopped == 1

    @pytest.mark.asyncio
    async def test_restart_stops_then_starts(self):
        manager = _new_manager()
        manager.register("rtrestart", _Stub)
        instance = manager._adapters["rtrestart"]
        manager._started_instances.add(instance)

        with patch.object(adapter_module, "config", Mock()):
            assert await manager.restart("rtrestart") is True

        assert instance.stopped == 1
        assert instance.started == 1
        assert instance in manager._started_instances

    @pytest.mark.asyncio
    async def test_runtime_change_schedule_failure_closes_coroutine(self, monkeypatch):
        async def change():
            return None

        def no_schedule(coro):
            raise RuntimeError("no loop")

        monkeypatch.setattr(adapter_module, "spawn_background", no_schedule)
        manager = _new_manager()
        coro = change()

        manager._schedule_runtime_change(coro, platform="p", action="start")

        assert coro.cr_frame is None

    @pytest.mark.asyncio
    async def test_middleware_cancellation_propagates(self):
        async def cancelling(data):
            raise asyncio.CancelledError()

        manager = _new_manager()
        manager._onebot_middlewares.append(cancelling)
        try:
            with pytest.raises(asyncio.CancelledError):
                await manager.emit(_message_event())
        finally:
            manager._onebot_middlewares.remove(cancelling)

    def test_ignored_self_message_requires_self_mapping(self):
        manager = _new_manager()

        assert manager._is_ignored_self_message({"self": "bot", "user_id": "bot"}) is False
        assert manager._is_ignored_self_message("not-a-dict") is False
