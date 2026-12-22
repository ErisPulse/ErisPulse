"""
归属权 / 生命周期加固单元测试

覆盖 2.13 收口的归属权修复：
- ownership.counts 对适配器直连处理器、日志订阅、对话恢复工厂、i18n 词条的
  计数口径（此前三项恒为 0、i18n 按 domain 误记）
- 孤儿扫描识别对话检查点 GC 这一框架自有 owner
- 适配器停止时释放 track() 登记资源（与模块卸载对等）
- 路由端点在注册 owner 的归属上下文内执行；连接归属取注册 owner
- 生命周期钩子在注册 owner 的归属上下文内执行
- module.disable() 与 unload 对等：未加载模块的注册资源被回收、无 on_unload
  模块的后台任务被取消
- 影子模块：事务内的写不进真库；unbind 清理影子命令目录与启用状态键；
  转正失败保留影子绑定与账本
- on_config_update 异步回调被调度执行且带 owner；提醒任务与对话恢复带归属
"""

import asyncio
import importlib

import pytest

from ErisPulse.Core.Event.wrapper import Event
from ErisPulse.runtime.context import current_owner, owner_scope
from ErisPulse.runtime.resource_track import get_owner_tracked, release_owner_tracked, track
from ErisPulse.runtime.tasks import get_owner_tasks, spawn_background

adapter_module = importlib.import_module("ErisPulse.Core.adapter")
router_module = importlib.import_module("ErisPulse.Core.router")
lifecycle_module = importlib.import_module("ErisPulse.Core.lifecycle")
command_module = importlib.import_module("ErisPulse.Core.Event.command")
conversation_module = importlib.import_module("ErisPulse.Core.Event.conversation")
shadow_module = importlib.import_module("ErisPulse.Core.shadow")
interaction_module = importlib.import_module("ErisPulse.Core.Event.interaction")


class _Releasable:
    """ownership.track 契约的最小资源"""

    def __init__(self):
        self.released = False

    def release(self):
        self.released = True


@pytest.fixture(autouse=True)
def clean_state(_clean_event_command_state):
    """命令 / 事件系统共享清理 + 本文件涉及的归属表"""
    from ErisPulse.Core import i18n as i18n_service
    from ErisPulse.Core import logger as logger_service

    def _extras() -> None:
        command_module.command._shadow_catalog.clear()
        conversation_module._conversation_resume_handlers.clear()
        i18n_service._domain_owners.pop("hardening_i18n_domain", None)
        i18n_service.unregister_domain("hardening_i18n_domain")
        for hid, (_cb, _lvl, h_owner) in list(logger_service._log_handlers.items()):
            if h_owner and h_owner.startswith("Hard"):
                logger_service._log_handlers.pop(hid, None)
        interaction_module.interaction.clear()

    _extras()
    yield
    _extras()


def _message_event(**extra):
    event = {
        "id": "evt-own-1",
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


# ==================== counts 口径 ====================

class TestOwnershipCounts:
    """ownership.counts 对各类资源的计数"""

    def test_adapter_direct_handlers_counted(self):
        from ErisPulse.Core.ownership import ownership

        with owner_scope("HardAdapterOwner"):
            @adapter_module.adapter.on("message")
            async def handler(data):
                return None

        try:
            assert ownership.counts("HardAdapterOwner").get("adapter_handlers") == 1
        finally:
            adapter_module.adapter.unregister_handlers_by_owner("HardAdapterOwner")
        assert ownership.counts("HardAdapterOwner").get("adapter_handlers", 0) == 0

    def test_log_handler_counted_by_tuple_owner(self):
        from ErisPulse.Core import logger as logger_service
        from ErisPulse.Core.ownership import ownership

        with owner_scope("HardLogOwner"):
            @logger_service.handler("hard_log_cb")
            def callback(record):
                return None

        try:
            assert ownership.counts("HardLogOwner").get("log_handlers") == 1
        finally:
            logger_service.unregister_by_owner("HardLogOwner")
        assert ownership.counts("HardLogOwner").get("log_handlers", 0) == 0

    def test_resume_handler_counted_by_tuple_owner(self):
        from ErisPulse.Core.ownership import ownership

        with owner_scope("HardResumeOwner"):
            @conversation_module.Conversation.register_resume_handler()
            def factory(event):
                return None

        assert ownership.counts("HardResumeOwner").get("resume_handlers") == 1

    def test_i18n_keys_attributed_to_owner_not_domain(self):
        """显式自定义 domain 的词条归注册它的 owner，domain 名不再成为假孤儿"""
        from ErisPulse.Core import i18n as i18n_service
        from ErisPulse.Core.ownership import ownership

        with owner_scope("HardI18nOwner"):
            i18n_service.register(
                "zh-CN", {"hardening.key": "x"}, domain="hardening_i18n_domain"
            )

        assert ownership.counts("HardI18nOwner").get("i18n_keys") == 1
        assert "hardening_i18n_domain" not in ownership.counts()
        owners = [item["owner"] for item in ownership.orphans()]
        assert "hardening_i18n_domain" not in owners


class TestFrameworkOwners:
    """孤儿扫描对框架自有 owner 的识别"""

    def test_conversation_gc_owner_not_reported_as_orphan(self):
        from ErisPulse.Core.constants import CONVERSATION_CHECKPOINT_GC_OWNER
        from ErisPulse.Core.ownership import ownership

        with owner_scope(CONVERSATION_CHECKPOINT_GC_OWNER):
            track(_Releasable())
        try:
            owners = [item["owner"] for item in ownership.orphans()]
            assert CONVERSATION_CHECKPOINT_GC_OWNER not in owners
        finally:
            asyncio.run(release_owner_tracked(CONVERSATION_CHECKPOINT_GC_OWNER))


# ==================== 适配器清理 ====================

class TestAdapterCleanupReleasesTracked:
    """适配器停止 / 重载时释放 track() 登记资源"""

    @pytest.mark.asyncio
    async def test_cleanup_adapter_resources_releases_tracked(self):
        from ErisPulse.Core.Bases import BaseAdapter

        class _Stub(BaseAdapter):
            async def start(self):
                return None

            async def shutdown(self):
                return None

            async def call_api(self, endpoint, **params):
                return {}

        manager = adapter_module.AdapterManager()
        manager._adapters.clear()
        manager.register("hardplat", _Stub)
        resource = _Releasable()
        with owner_scope("hardplat"):
            track(resource)
        assert get_owner_tracked("hardplat")

        await manager._cleanup_adapter_resources("hardplat")

        assert resource.released is True
        assert not get_owner_tracked("hardplat")


# ==================== 路由端点归属 ====================

class TestRouterEndpointOwner:
    """路由端点与连接在注册 owner 的归属上下文内"""

    def test_owner_for_namespace(self):
        manager = router_module.RouterManager()
        with owner_scope("HardRouteOwner"):
            assert manager._owner_for_namespace("hard_ns") == "HardRouteOwner"
            manager._track_owner_namespace("hard_ns")
        # 请求期无上下文：回查注册期记录的归属映射
        assert manager._owner_for_namespace("hard_ns") == "HardRouteOwner"
        assert manager._owner_for_namespace("unknown_ns") == "unknown_ns"

    @pytest.mark.asyncio
    async def test_registered_http_route_runs_under_owner(self):
        manager = router_module.RouterManager()
        seen = []

        async def handler():
            seen.append(current_owner.get())
            return {"ok": True}

        with owner_scope("HardRouteOwner"):
            manager.register_http_route(
                "hard_ns", "/owner-probe", handler, methods=["GET"]
            )
        try:
            route = next(
                r for r in manager.app.router.routes
                if getattr(r, "path", "") == "/hard_ns/owner-probe"
            )
            await route.endpoint()
        finally:
            manager.unregister_all_by_namespace("hard_ns")

        assert seen == ["HardRouteOwner"]

    def test_bind_endpoint_owner_keeps_sync_and_async(self):
        manager = router_module.RouterManager()
        seen = []

        async def async_endpoint():
            seen.append(("async", current_owner.get()))
            return 1

        def sync_endpoint():
            seen.append(("sync", current_owner.get()))
            return 2

        bound_async = manager._bind_endpoint_owner(async_endpoint, "HardBind")
        bound_sync = manager._bind_endpoint_owner(sync_endpoint, "HardBind")
        assert asyncio.run(bound_async()) == 1
        assert bound_sync() == 2
        assert seen == [("async", "HardBind"), ("sync", "HardBind")]

    def test_bind_endpoint_without_owner_returns_endpoint(self):
        manager = router_module.RouterManager()

        def endpoint():
            return "raw"

        assert manager._bind_endpoint_owner(endpoint, "") is endpoint


# ==================== 生命周期钩子归属 ====================

class TestLifecycleHookOwner:
    """生命周期钩子在注册 owner 的归属上下文内执行"""

    @pytest.mark.asyncio
    async def test_hook_runs_under_owner(self):
        seen = []

        async def hook(data):
            seen.append(current_owner.get())

        with owner_scope("HardHookOwner"):
            lifecycle_module.lifecycle.register("hard.own.hook", hook)
        try:
            await lifecycle_module.lifecycle.emit("hard.own.hook", {})
        finally:
            lifecycle_module.lifecycle.unregister_by_owner("HardHookOwner")

        assert seen == ["HardHookOwner"]

    def test_sync_hook_runs_under_owner(self):
        seen = []

        def hook(data):
            seen.append(current_owner.get())
            return data

        with owner_scope("HardHookOwner"):
            lifecycle_module.lifecycle.register("hard.own.sync", hook)
        try:
            lifecycle_module.lifecycle.emit_sync("hard.own.sync", {})
        finally:
            lifecycle_module.lifecycle.unregister_by_owner("HardHookOwner")

        assert seen == ["HardHookOwner"]

    @pytest.mark.asyncio
    async def test_async_hook_via_emit_sync_is_scheduled_with_owner(self):
        """同步入口触发异步钩子：调度到事件循环时带上注册 owner"""
        seen = []

        async def hook(data):
            seen.append(current_owner.get())

        with owner_scope("HardSyncAsyncOwner"):
            lifecycle_module.lifecycle.register("hard.own.sync_async", hook)
        try:
            lifecycle_module.lifecycle.emit_sync("hard.own.sync_async", {})
            for _ in range(50):
                if seen:
                    break
                await asyncio.sleep(0.02)
        finally:
            lifecycle_module.lifecycle.unregister_by_owner("HardSyncAsyncOwner")

        assert seen == ["HardSyncAsyncOwner"]


# ==================== module.disable 对等 unload ====================

class TestDisableEquivalentToUnload:
    """disable 与 unload 对等回收运行期资源"""

    def test_disable_unloaded_module_reclaims_registrations(self):
        from ErisPulse.Core.Bases.module import BaseModule
        from ErisPulse.Core.module import ModuleManager

        class _Mod(BaseModule):
            pass

        manager = ModuleManager()
        manager.register("hard_lazy_mod", _Mod)
        with owner_scope("hard_lazy_mod"):
            @command_module.command("hard_lazy_cmd")
            async def lazy_cmd(event):
                return None
        assert "hard_lazy_cmd" in command_module.command.commands

        assert manager.disable("hard_lazy_mod") is True

        assert "hard_lazy_cmd" not in command_module.command.commands

    @pytest.mark.asyncio
    async def test_disable_without_on_unload_cancels_owner_tasks(self):
        """未定义 on_unload 的模块（非 BaseModule 子类）禁用时同样回收运行期资源"""
        from ErisPulse.Core.module import ModuleManager

        class _PlainMod:
            def __init__(self, sdk=None):
                self.sdk = sdk

            async def on_load(self, event):
                return True

        manager = ModuleManager()
        manager.register("hard_task_mod", _PlainMod)
        manager._modules["hard_task_mod"] = _PlainMod()
        manager._loaded_modules.add("hard_task_mod")

        with owner_scope("hard_task_mod"):
            task = spawn_background(asyncio.Event().wait())
        assert task in get_owner_tasks("hard_task_mod")

        assert manager.disable("hard_task_mod") is True
        for _ in range(50):
            if task not in get_owner_tasks("hard_task_mod"):
                break
            await asyncio.sleep(0.02)

        assert task not in get_owner_tasks("hard_task_mod")
        assert task.done()


# ==================== 影子模块 ====================

class TestShadowHardening:
    """影子写隔离 / 解绑清理 / 转正失败保留状态"""

    @pytest.mark.asyncio
    async def test_shadow_write_inside_transaction_stays_in_overlay(self):
        from ErisPulse.Core.ownership import ownership
        from ErisPulse.Core.shadow import shadow_manager
        from ErisPulse.Core.storage import storage as storage_service

        ownership.register_shadow("hard_shadow")
        try:
            async with storage_service.atransaction() as txn:
                with owner_scope("hard_shadow"):
                    await storage_service.aset("hard_txn_key", "shadow_value", conn=txn)
            # 真库不落影子写
            assert await storage_service.aget("hard_txn_key") is None
            # 影子视角读到自己事务内的写
            with owner_scope("hard_shadow"):
                assert await storage_service.aget("hard_txn_key") == "shadow_value"
        finally:
            ownership.unregister_shadow("hard_shadow")
            shadow_manager._overlays.pop("hard_shadow", None)

    def test_unbind_clears_shadow_catalog_and_status_key(self):
        from ErisPulse.Core.config import config as config_service
        from ErisPulse.Core.constants import CONFIG_KEY_MODULES_STATUS
        from ErisPulse.Core.ownership import ownership
        from ErisPulse.Core.shadow import shadow_manager

        shadow_owner = "hard_shadow_unbind"
        ownership.register_shadow(shadow_owner)
        shadow_manager.bind("hard_real", shadow_owner)
        command_module.command._shadow_catalog["hard_shadow_cmd"] = {"owner": shadow_owner}
        config_service.setConfig(
            f"{CONFIG_KEY_MODULES_STATUS}.{shadow_owner}", False
        )
        shadow_manager._status_keys_written.add(shadow_owner)

        real = shadow_manager.unbind(shadow_owner)

        assert real == "hard_real"
        assert "hard_shadow_cmd" not in command_module.command._shadow_catalog
        # start 写入的启用状态键随解绑一并清理
        assert config_service.getConfig(
            f"{CONFIG_KEY_MODULES_STATUS}.{shadow_owner}", "still-there"
        ) == "still-there"
        assert ownership.is_shadow(shadow_owner) is False

    def test_unbind_tolerates_cleanup_failures(self, monkeypatch):
        """影子命令目录与启用状态键清理失败：不阻断解绑，状态键失败留痕"""
        from ErisPulse.Core.config import config as config_service
        from ErisPulse.Core.ownership import ownership
        from ErisPulse.Core.shadow import shadow_manager

        shadow_owner = "hard_shadow_cleanup_fail"
        ownership.register_shadow(shadow_owner)
        shadow_manager.bind("hard_real", shadow_owner)
        shadow_manager._status_keys_written.add(shadow_owner)

        class _BrokenCatalog(dict):
            def items(self):
                raise RuntimeError("catalog down")

        def failing_delete(key):
            raise RuntimeError("config locked")

        warnings = []
        monkeypatch.setattr(command_module.command, "_shadow_catalog", _BrokenCatalog())
        monkeypatch.setattr(config_service, "delConfig", failing_delete)
        monkeypatch.setattr(shadow_module.logger, "warning", lambda msg, *a, **k: warnings.append(str(msg)))

        real = shadow_manager.unbind(shadow_owner)

        assert real == "hard_real"
        assert shadow_owner not in shadow_manager._status_keys_written
        assert len(warnings) == 1
        assert ownership.is_shadow(shadow_owner) is False


# ==================== 回调 / 提醒 / 对话恢复归属 ====================

class TestCallbackOwnerContext:
    """on_config_update 异步回调、提醒任务、对话恢复的归属"""

    @pytest.mark.asyncio
    async def test_async_on_config_update_is_scheduled_with_owner(self):
        from ErisPulse.Core.Bases.config_schema import _notify_instance_config_update

        seen = []

        class _Inst:
            ConfigClass = None

            async def on_config_update(self, old, new):
                seen.append((current_owner.get(), new))

        _notify_instance_config_update(
            _Inst(), {"a": 1}, {"a": 2},
            i18n_key="core.module.config_update_failed",
            log_params={"name": "HardCfgMod"},
            owner="HardCfgMod",
        )
        for _ in range(50):
            if seen:
                break
            await asyncio.sleep(0.02)

        assert seen == [("HardCfgMod", {"a": 2})]

    def test_callback_log_failure_is_swallowed(self, monkeypatch):
        """回调异常留痕时日志 / 翻译自身出错：不向外抛"""
        import ErisPulse.Core.Bases.config_schema as schema_module
        from ErisPulse.Core.Bases.config_schema import _notify_instance_config_update

        class _Inst:
            ConfigClass = None

            def on_config_update(self, old, new):
                raise RuntimeError("boom")

        def broken_t(key, **kwargs):
            raise RuntimeError("i18n down")

        monkeypatch.setattr(schema_module.i18n, "t", broken_t)

        _notify_instance_config_update(
            _Inst(), None, {"a": 2},
            i18n_key="core.module.config_update_failed",
            log_params={"name": "HardLogFail"},
        )

    def test_sync_on_config_update_runs_with_owner(self):
        from ErisPulse.Core.Bases.config_schema import _notify_instance_config_update

        seen = []

        class _Inst:
            ConfigClass = None

            def on_config_update(self, old, new):
                seen.append(current_owner.get())

        _notify_instance_config_update(
            _Inst(), None, {"a": 2},
            i18n_key="core.module.config_update_failed",
            log_params={"name": "HardCfgSync"},
            owner="HardCfgSync",
        )
        assert seen == ["HardCfgSync"]

    @pytest.fixture
    def logged_errors(self, monkeypatch):
        """收集经 ErisPulse 日志器 error 级别输出的消息"""
        from ErisPulse.Core.logger import logger as ep_logger

        errors: list[str] = []
        monkeypatch.setattr(ep_logger, "error", lambda msg, *a, **k: errors.append(str(msg)))
        return errors

    def test_sync_callback_exception_is_logged_not_raised(self, logged_errors):
        from ErisPulse.Core.Bases.config_schema import _notify_instance_config_update

        class _Inst:
            ConfigClass = None

            def on_config_update(self, old, new):
                raise RuntimeError("sync boom")

        _notify_instance_config_update(
            _Inst(), {"a": 1}, {"a": 2},
            i18n_key="core.module.config_update_failed",
            log_params={"name": "HardCfgFail"},
            owner="HardCfgFail",
        )

        assert len(logged_errors) == 1
        assert "sync boom" in logged_errors[0]

    @pytest.mark.asyncio
    async def test_async_callback_exception_is_logged(self, logged_errors):
        from ErisPulse.Core.Bases.config_schema import _notify_instance_config_update

        class _Inst:
            ConfigClass = None

            async def on_config_update(self, old, new):
                raise RuntimeError("async boom")

        _notify_instance_config_update(
            _Inst(), {"a": 1}, {"a": 2},
            i18n_key="core.module.config_update_failed",
            log_params={"name": "HardCfgAsyncFail"},
            owner="HardCfgAsyncFail",
        )
        for _ in range(50):
            if logged_errors:
                break
            await asyncio.sleep(0.02)

        assert len(logged_errors) == 1
        assert "async boom" in logged_errors[0]

    def test_async_callback_without_loop_is_closed_and_logged(self, logged_errors, monkeypatch):
        """无可用事件循环：回调协程就地关闭（不留 never awaited），失败留痕"""
        import ErisPulse.runtime.tasks as tasks_module
        from ErisPulse.Core.Bases.config_schema import _notify_instance_config_update

        class _Inst:
            ConfigClass = None
            returned = None

            def on_config_update(self, old, new):
                self.returned = self._work()
                return self.returned

            async def _work(self):
                return None

        scheduled = []

        def no_loop(coro):
            scheduled.append(coro)
            raise RuntimeError("no running event loop")

        monkeypatch.setattr(tasks_module, "spawn_background", no_loop)
        inst = _Inst()

        _notify_instance_config_update(
            inst, None, {"a": 2},
            i18n_key="core.module.config_update_failed",
            log_params={"name": "HardCfgNoLoop"},
            owner="HardCfgNoLoop",
        )

        assert inst.returned is not None
        assert inst.returned.cr_frame is None
        # 调度失败的包装协程同样被关闭，不留 never awaited
        assert [coro.cr_frame for coro in scheduled] == [None]
        assert logged_errors and "no running event loop" in logged_errors[-1]

    @pytest.mark.asyncio
    async def test_reminder_task_registered_under_owner(self):
        install = importlib.import_module("ErisPulse.runtime.tasks").install_owner_task_factory
        install(asyncio.get_running_loop())

        async def action():
            return None

        with owner_scope("HardRemindOwner"):
            reminder = interaction_module.interaction.add_reminder(
                _message_event(), 0.5, action
            )
        try:
            assert reminder is not None
            assert reminder.task in get_owner_tasks("HardRemindOwner")
        finally:
            if reminder is not None and reminder.task is not None:
                reminder.task.cancel()

    @pytest.mark.asyncio
    async def test_conversation_resume_runs_under_owner(self):
        event = Event(_message_event())
        conv = event.conversation()
        conv._alive = True
        conv._current_branch = "menu"

        @conv.branch("menu")
        async def _branch(c, e): ...

        await conv.save()
        seen = []

        # 恢复工厂只对已注册模块的 owner 生效（归属兜底）：临时登记模块类
        from ErisPulse.Core.module import module as module_manager

        module_manager._module_classes["HardResumeCtx"] = object()
        try:
            with owner_scope("HardResumeCtx"):
                @conversation_module.Conversation.register_resume_handler()
                def factory(e):
                    seen.append(current_owner.get())
                    c = e.conversation()
                    c._alive = True
                    c._current_branch = "menu"

                    @c.branch("menu")
                    async def _b(cc, ee): ...

                    return c

            resumed = await conversation_module.Conversation.try_auto_resume(
                Event(_message_event())
            )
        finally:
            module_manager._module_classes.pop("HardResumeCtx", None)
        await asyncio.sleep(0.05)

        assert resumed is True
        assert seen == ["HardResumeCtx"]
