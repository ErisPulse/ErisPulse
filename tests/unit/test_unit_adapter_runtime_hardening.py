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
                if instance.started:
                    break
                await asyncio.sleep(0.02)
            assert instance.started == 1
            assert instance in manager._started_instances

            assert manager.disable("rtplat") is True
            for _ in range(50):
                if instance.stopped:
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
