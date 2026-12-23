"""
入口脚本隐式归属单元测试

覆盖：__main__ 直接调用的注册型 API 在无 owner 上下文时归属入口 owner、
非入口脚本调用保持无归属、owner 上下文优先、入口处理器执行期的 owner 重注入与
派生任务归属、作用域模块维度豁免、孤儿扫描豁免与统一回收，以及 uninit 对
入口资源与路由注册表的回收。
"""

import asyncio
import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from ErisPulse.Core import ownership
from ErisPulse.Core.adapter import adapter
from ErisPulse.Core.constants import ENTRY_SCRIPT_OWNER
from ErisPulse.Core.Event import command, message, notice
from ErisPulse.Core.lifecycle import lifecycle
from ErisPulse.Core.router import router
from ErisPulse.Core.scope import scope
from ErisPulse.runtime import entry_owned, get_current_owner, owner_scope, registration_owner
from ErisPulse.runtime.tasks import get_owner_tasks, install_owner_task_factory

adapter_module = importlib.import_module("ErisPulse.Core.adapter")

ENTRY_REGISTRATIONS = '''
@command("entry_cmd")
async def entry_cmd(event):
    return None

@message.on_message()
async def on_msg(event):
    return None

@notice.on_friend_add()
async def on_friend(event):
    return None

@adapter.on("message")
async def direct(event):
    return None

@adapter.middleware
async def entry_middleware(data):
    return data

@lifecycle.on("entry.evt")
def on_evt(data):
    return None

lifecycle.register("entry.evt2", lambda data: None)

@router.get("EntryApi", "/ping")
async def ping(request):
    return {"ok": True}

router.register_http_route("EntryApi", "/health", lambda request: {"ok": 1}, methods=["GET"])

router.register_home_entry("entry", "/entry")
'''


def _as_entry(source: str, **names) -> dict:
    """以入口脚本身份执行 source（帧的 __name__ 为 __main__），返回其命名空间"""
    namespace = {"__name__": ENTRY_SCRIPT_OWNER, **names}
    exec(compile(source, "<entry>", "exec"), namespace)
    return namespace


@pytest.fixture(autouse=True)
def _clean_entry_owner():
    yield
    ownership.reclaim_sync(ENTRY_SCRIPT_OWNER)


class TestRegistrationOwner:
    """注册点归属解析：上下文优先，入口脚本直调兜底"""

    def test_entry_script_direct_call_resolves_to_entry_owner(self):
        def leaf():
            return registration_owner()

        # 读取点位于注册函数内、由入口脚本帧直接调用
        result = _as_entry("r = leaf()", leaf=leaf)

        assert result["r"] == ENTRY_SCRIPT_OWNER

    def test_call_outside_entry_script_stays_unowned(self):
        assert registration_owner() is None

    def test_owner_context_takes_precedence(self):
        result = _as_entry(
            "with owner_scope('OwnerMod'):\n    r = registration_owner()",
            owner_scope=owner_scope,
            registration_owner=registration_owner,
        )

        assert result["r"] == "OwnerMod"

    def test_non_framework_intermediate_frame_is_not_skipped(self):
        def leaf():
            return registration_owner(via_framework=1)

        # leaf 不属于框架：中间帧不在框架内，视为无归属
        result = _as_entry("r = leaf()", leaf=leaf)

        assert result["r"] is None

    def test_entry_owned_enters_scope_only_for_direct_entry_call(self):
        @entry_owned
        def owned():
            return get_current_owner()

        def via_helper():
            return owned()

        result = _as_entry("direct = owned()\nindirect = via_helper()", owned=owned, via_helper=via_helper)

        # 直接调用归属入口；经非入口脚本的函数转调不归属
        assert result["direct"] == ENTRY_SCRIPT_OWNER
        assert result["indirect"] is None

    def test_entry_owned_rejects_async_functions(self):
        async def async_reg():
            return None

        with pytest.raises(TypeError):
            entry_owned(async_reg)


class TestEntryRegistrations:
    """入口脚本顶层注册的归属、可见性与回收"""

    def _register(self):
        return _as_entry(
            ENTRY_REGISTRATIONS,
            command=command,
            message=message,
            notice=notice,
            adapter=adapter,
            lifecycle=lifecycle,
            router=router,
        )

    def test_entry_registrations_are_owned_by_entry_owner(self):
        self._register()

        counts = ownership.counts(ENTRY_SCRIPT_OWNER)

        assert counts["commands"] == 1
        assert counts["handlers_message"] == 1
        assert counts["handlers_notice"] == 1
        assert counts["adapter_handlers"] == 1
        assert counts["lifecycle_hooks"] == 2
        assert counts["routes_http"] == 2
        assert counts["home_entries"] == 1
        assert ENTRY_SCRIPT_OWNER not in {o["owner"] for o in ownership.orphans()}

    async def test_entry_registrations_are_reclaimable(self):
        self._register()

        result = await ownership.reclaim(ENTRY_SCRIPT_OWNER)

        assert result["commands"] == 1
        assert result["lifecycle_hooks"] == 2
        assert ownership.counts(ENTRY_SCRIPT_OWNER) == {}
        assert "EntryApi" not in router._http_routes

    def test_registration_outside_entry_script_stays_unowned(self):
        handler = lambda data: None
        lifecycle.register("entrytest.outside", handler)
        try:
            assert lifecycle._hooks["entrytest.outside"][0][2] is None
        finally:
            lifecycle.unregister("entrytest.outside", handler)

    async def test_entry_handler_runs_with_entry_owner_and_tracks_spawned_tasks(self):
        manager = adapter_module.AdapterManager()
        for table in (
            manager._adapters,
            manager._started_instances,
            manager._adapter_info,
            manager._onebot_handlers,
            manager._raw_handlers,
            manager._onebot_middlewares,
            manager._bots,
        ):
            table.clear()
        seen = {}
        release = asyncio.Event()

        async def worker():
            await release.wait()

        _as_entry(
            '''
@manager.on("notice")
async def handler(event):
    seen["owner"] = get_current_owner()
    seen["task"] = asyncio.create_task(worker())
''',
            manager=manager,
            seen=seen,
            asyncio=asyncio,
            worker=worker,
            get_current_owner=get_current_owner,
        )
        install_owner_task_factory(asyncio.get_running_loop())

        await manager.emit({
            "id": "entry-evt",
            "type": "notice",
            "detail_type": "friend_increase",
            "platform": "test",
            "self": {"user_id": "bot_x"},
            "user_id": "u1",
        })
        for _ in range(100):
            if "task" in seen:
                break
            await asyncio.sleep(0.01)

        assert seen["owner"] == ENTRY_SCRIPT_OWNER
        assert seen["task"] in get_owner_tasks(ENTRY_SCRIPT_OWNER)
        release.set()
        await seen["task"]

    def test_scope_module_dimension_skips_entry_owner(self, monkeypatch):
        monkeypatch.setattr(type(scope), "_compute_allowed", lambda self, *args: False)

        assert scope.is_allowed("onebot11", "bot_1", ENTRY_SCRIPT_OWNER) is True
        assert scope.is_allowed("onebot11", "bot_1", "SomeModule") is False


class TestUninitEntryCleanup:
    """uninit 回收入口资源；未启动监听时同样回收路由注册表"""

    @pytest.fixture(autouse=True)
    def _isolate_process_teardown(self, monkeypatch):
        """uninit 的进程级收尾（桥接循环 / 配置监视线程 / 全局任务取消 / 收件箱刷盘）在用例内置空"""
        import importlib

        from ErisPulse.Core.Bases.storage import AsyncBridge
        from ErisPulse.Core.config import ConfigManager
        from ErisPulse.runtime import tasks as tasks_module

        transcript_module = importlib.import_module("ErisPulse.Core.transcript")
        monkeypatch.setattr(AsyncBridge, "close", lambda self: None)
        monkeypatch.setattr(ConfigManager, "stop_all_watchers", classmethod(lambda cls: None))
        monkeypatch.setattr(tasks_module, "cancel_all_background_tasks", AsyncMock(return_value=0))
        monkeypatch.setattr(transcript_module.TranscriptManager, "aflush", AsyncMock(return_value=0))

    def test_reset_route_state_without_app_is_noop(self):
        manager = type(router)()
        manager._app = None

        manager._reset_route_state()

        assert manager._app is None

    async def test_uninit_reclaims_entry_owner_and_resets_router(self, monkeypatch):
        from ErisPulse.runtime.sdk_initializer import Uninitializer

        sdk = MagicMock()
        sdk.lifecycle.stop_timer.return_value = 0.0
        sdk.lifecycle.submit_event = AsyncMock()
        sdk.adapter.list_registered.return_value = []
        sdk.module.list_loaded.return_value = []
        sdk.router._server_task = None
        sdk.storage.aclose = AsyncMock()
        sdk.file.stop_cleanup_scheduler = AsyncMock()
        sdk.client = SimpleNamespace()
        reclaimed = []

        async def spy(owner):
            reclaimed.append(owner)
            return {}

        monkeypatch.setattr(ownership, "reclaim", spy)

        assert await Uninitializer(sdk).uninit() is True

        assert reclaimed == [ENTRY_SCRIPT_OWNER]
        sdk.router._reset_route_state.assert_called_once_with()
        sdk.router.stop.assert_not_called()

    async def test_uninit_stops_router_when_server_running(self):
        from ErisPulse.runtime.sdk_initializer import Uninitializer

        sdk = MagicMock()
        sdk.lifecycle.stop_timer.return_value = 0.0
        sdk.lifecycle.submit_event = AsyncMock()
        sdk.adapter.list_registered.return_value = []
        sdk.module.list_loaded.return_value = []
        sdk.router._server_task = object()
        sdk.router.stop = AsyncMock()
        sdk.storage.aclose = AsyncMock()
        sdk.file.stop_cleanup_scheduler = AsyncMock()
        sdk.client = SimpleNamespace()

        assert await Uninitializer(sdk).uninit() is True

        sdk.router.stop.assert_awaited_once_with()
        sdk.router._reset_route_state.assert_not_called()
