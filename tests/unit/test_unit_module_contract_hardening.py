"""
模块 / 服务契约加固单元测试

覆盖 2.13 收口的模块契约修复：
- 服务目录附带输入 JSON Schema；模块未加载时签名与加载后一致（跳过首个 self）；
  完整形态显式 schema 优先
- 服务契约解析失败按"不暴露服务"处理（收紧调用面），字符串形态按单服务解析
- module.call 的 timeout：未传取默认、显式 None 不限时
- 加载策略 depends 归一化：字符串不按字符拆分、非法类型按未声明处理
- 循环依赖拒绝加载：环成员及其下游不初始化，环外模块照常加载
- 加载失败路径（构造器抛异常 / SystemExit）回收归属资源
- purge 卸载清理派生状态；冷启动回放每轮注册只回放一次
"""

import asyncio
import importlib
import time
from types import SimpleNamespace
from typing import Literal
from unittest.mock import AsyncMock, patch

import pytest

from ErisPulse.Core.Bases import BaseModule, ModuleMeta
from ErisPulse.Core.Bases.errors import (
    ModuleCallTimeoutError,
    ServiceNotProvidedError,
)
from ErisPulse.Core.module import ModuleManager
from ErisPulse.loaders.module import ModuleLoader
from ErisPulse.loaders.strategy import ModuleLoadStrategy
from ErisPulse.runtime.context import current_owner, owner_scope
from ErisPulse.runtime.tasks import get_owner_tasks, spawn_background


@pytest.fixture
def manager(tmp_path, monkeypatch):
    """独立 ModuleManager + 用例私有配置文件（disable/enable 持久化隔离）"""
    from ErisPulse.Core.config import config as _config

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_config, "CONFIG_FILE", str(tmp_path / "config.toml"))
    with _config._lock:
        _config._cache.clear()
        _config._dirty_keys.clear()
        _config._flush_deadline = None
        _config._last_self_write_mtime = 0.0

    instance = ModuleManager()
    yield instance
    instance.clear()


async def _load(manager, name, cls):
    manager.register(name, cls)
    assert await manager.load(name) is True


# ==================== 服务目录：JSON Schema 与签名一致性 ====================


class _TypedSvc(BaseModule):
    """带类型注解的服务模块"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        return ModuleMeta(
            services=[
                "typed",
                {"name": "explicit", "schema": {"type": "object", "properties": {"x": {"type": "string"}}}},
            ]
        )

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    async def typed(self, city: str, days: int = 3, ratio: float | None = None, mode: Literal["a", "b"] = "a"):
        """查询天气

        :param city: 城市名
        """
        return city


class TestServiceCatalogSchema:
    """services() 的 input_schema 与签名"""

    def test_unloaded_module_signature_skips_self(self, manager):
        manager.register("TypedSvc", _TypedSvc)
        entry = manager.services("TypedSvc")["TypedSvc"][0]
        assert entry["name"] == "typed"
        assert entry["signature"].startswith("(city:")
        assert "self" not in entry["signature"]

    @pytest.mark.asyncio
    async def test_signature_consistent_between_loaded_and_unloaded(self, manager):
        manager.register("TypedSvc", _TypedSvc)
        before = manager.services("TypedSvc")["TypedSvc"][0]["signature"]
        await _load(manager, "TypedSvc", _TypedSvc)
        after = manager.services("TypedSvc")["TypedSvc"][0]["signature"]
        assert before == after

    def test_input_schema_from_annotations(self, manager):
        manager.register("TypedSvc", _TypedSvc)
        entry = manager.services("TypedSvc")["TypedSvc"][0]
        schema = entry["input_schema"]
        assert schema["type"] == "object"
        assert schema["required"] == ["city"]
        props = schema["properties"]
        assert props["city"] == {"type": "string", "description": "城市名"}
        assert props["days"] == {"type": "integer"}
        assert props["ratio"] == {"anyOf": [{"type": "number"}, {"type": "null"}]}
        assert props["mode"] == {"enum": ["a", "b"]}
        assert "self" not in props

    def test_explicit_schema_overrides_generated(self, manager):
        manager.register("TypedSvc", _TypedSvc)
        entry = manager.services("TypedSvc")["TypedSvc"][1]
        assert entry["name"] == "explicit"
        assert entry["input_schema"] == {
            "type": "object",
            "properties": {"x": {"type": "string"}},
        }


# ==================== 服务契约解析：失败收紧 ====================


class _BrokenMetaModule(BaseModule):
    """get_meta 抛异常的模块"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        raise RuntimeError("meta boom")

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    async def public_api(self):
        return "open"


class _StrServiceModule(BaseModule):
    """services 以单个字符串声明"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        return ModuleMeta(services="only_one")

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    async def only_one(self):
        return 1

    async def another(self):
        return 2


class _BadTypeServiceModule(BaseModule):
    """services 类型非法"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        return ModuleMeta(services=42)  # type: ignore[arg-type]

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    async def public_api(self):
        return "open"


class TestServicesResolveFailClosed:
    """契约解析失败时不放开全部公开方法"""

    def test_meta_exception_resolves_to_no_services(self, manager):
        manager.register("Broken", _BrokenMetaModule)
        assert manager._resolve_services("Broken") == []

    @pytest.mark.asyncio
    async def test_meta_exception_rejects_call(self, manager):
        await _load(manager, "Broken", _BrokenMetaModule)
        with pytest.raises(ServiceNotProvidedError):
            await manager.call("Broken", "public_api")

    @pytest.mark.asyncio
    async def test_invalid_services_type_rejects_call(self, manager):
        await _load(manager, "BadType", _BadTypeServiceModule)
        with pytest.raises(ServiceNotProvidedError):
            await manager.call("BadType", "public_api")

    @pytest.mark.asyncio
    async def test_string_services_is_single_service(self, manager):
        await _load(manager, "StrSvc", _StrServiceModule)
        assert await manager.call("StrSvc", "only_one") == 1
        with pytest.raises(ServiceNotProvidedError):
            await manager.call("StrSvc", "another")


# ==================== call timeout 语义 ====================


class _SlowModule(BaseModule):
    def __init__(self, sdk=None):
        self.sdk = sdk

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    async def slow(self):
        await asyncio.sleep(0.3)
        return "done"


class TestCallTimeoutSemantics:
    """未传 timeout 取默认；显式 None 不限时"""

    @pytest.mark.asyncio
    async def test_unset_timeout_uses_default(self, manager, monkeypatch):
        from ErisPulse.Core import constants

        monkeypatch.setattr(constants, "DEFAULT_MODULE_CALL_TIMEOUT_SECS", 0.05)
        await _load(manager, "Slow", _SlowModule)
        with pytest.raises(ModuleCallTimeoutError):
            await manager.call("Slow", "slow")

    @pytest.mark.asyncio
    async def test_none_timeout_is_unlimited(self, manager, monkeypatch):
        from ErisPulse.Core import constants

        monkeypatch.setattr(constants, "DEFAULT_MODULE_CALL_TIMEOUT_SECS", 0.05)
        await _load(manager, "Slow", _SlowModule)
        assert await manager.call("Slow", "slow", timeout=None) == "done"


# ==================== depends 归一化 ====================


class _DependsAsString(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(depends="DepA", lazy_load=False)

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True


class _DependsBadType(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(depends=5, lazy_load=False)  # type: ignore[arg-type]

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True


class _DependsDirtyList(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(depends=["DepA", "", 1, None, "DepB"], lazy_load=False)

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True


class TestDependsNormalization:
    """depends 字符串不按字符拆分；列表仅保留非空字符串；非法类型按未声明处理"""

    @staticmethod
    def _build(loader, cls, name):
        entry_point = SimpleNamespace(dist=None)
        return loader._build_module_info(entry_point, cls, name)

    def test_string_depends_is_single_name(self):
        info = self._build(ModuleLoader(), _DependsAsString, "DependsStr")
        assert info["meta"]["depends"] == ["DepA"]

    def test_invalid_depends_type_is_empty(self):
        info = self._build(ModuleLoader(), _DependsBadType, "DependsBad")
        assert info["meta"]["depends"] == []

    def test_list_depends_keeps_non_empty_strings_only(self):
        info = self._build(ModuleLoader(), _DependsDirtyList, "DependsList")
        assert info["meta"]["depends"] == ["DepA", "DepB"]


# ==================== 循环依赖拒绝加载 ====================


def _mock_module(name, depends):
    mock = SimpleNamespace()
    mock.moduleInfo = {
        "meta": {"name": name, "priority": 0, "depends": depends, "lazy_load": False}
    }
    return mock


class _RecordingManager:
    def __init__(self):
        self.loaded: list[str] = []

    async def load(self, name):
        self.loaded.append(name)
        return True

    def get(self, name):
        return object()


class TestCircularDependencyRejected:
    """环成员及其下游不初始化，环外模块照常加载"""

    @pytest.mark.asyncio
    async def test_unlabelled_sort_error_falls_back_to_declaration_order(self, monkeypatch):
        """排序抛出未标注环成员的 RuntimeError：按声明序兜底初始化全部模块"""
        def unlabelled_sort(modules, module_objs):
            raise RuntimeError("cycle")

        loader = ModuleLoader()
        monkeypatch.setattr(loader, "_topological_sort", unlabelled_sort)
        module_objs = {"A": _mock_module("A", []), "B": _mock_module("B", [])}
        recording = _RecordingManager()

        await loader.initialize_modules(["B", "A"], module_objs, recording, SimpleNamespace())

        assert recording.loaded == ["B", "A"]

    def test_topological_sort_error_carries_cycle_members(self):
        loader = ModuleLoader()
        module_objs = {
            "A": _mock_module("A", ["B"]),
            "B": _mock_module("B", ["A"]),
            "D": _mock_module("D", ["A"]),
            "C": _mock_module("C", []),
        }
        with pytest.raises(RuntimeError, match="循环依赖") as exc_info:
            loader._topological_sort(["A", "B", "C", "D"], module_objs)
        assert set(exc_info.value.cycle_members) == {"A", "B", "D"}

    @pytest.mark.asyncio
    async def test_initialize_skips_cycle_but_loads_others(self):
        loader = ModuleLoader()
        module_objs = {
            "A": _mock_module("A", ["B"]),
            "B": _mock_module("B", ["A"]),
            "C": _mock_module("C", []),
        }
        recording = _RecordingManager()
        await loader.initialize_modules(["A", "B", "C"], module_objs, recording, SimpleNamespace())
        assert recording.loaded == ["C"]


# ==================== 加载失败路径的资源回收 ====================


class _CtorRaises:
    """构造器内注册资源后抛异常（非 BaseModule 子类，允许注册）"""

    def __init__(self, sdk=None):
        from ErisPulse.Core.lifecycle import lifecycle

        lifecycle.register("hardening.ctor.event", lambda data: None)
        raise RuntimeError("ctor boom")

    async def on_load(self, event):
        return True


class _OnLoadSystemExit(BaseModule):
    def __init__(self, sdk=None):
        self.sdk = sdk

    async def on_load(self, event):
        with owner_scope("SysExitMod"):
            spawn_background(asyncio.Event().wait())
        raise SystemExit(3)

    async def on_unload(self, event):
        return True


class TestLoadFailureReclaimsResources:
    """构造器抛异常 / on_load 内 sys.exit() 后不残留归属资源"""

    @pytest.mark.asyncio
    async def test_constructor_exception_reclaims_registrations(self, manager):
        from ErisPulse.Core.ownership import ownership

        manager.register("CtorRaises", _CtorRaises)
        assert await manager.load("CtorRaises") is False
        assert ownership.counts("CtorRaises").get("lifecycle_hooks", 0) == 0

    @pytest.mark.asyncio
    async def test_on_load_system_exit_reclaims_tasks(self, manager):
        import ErisPulse.runtime.tasks as tasks_module

        tasks_module.install_owner_task_factory(asyncio.get_running_loop())
        manager.register("SysExitMod", _OnLoadSystemExit)
        assert await manager.load("SysExitMod") is False
        for _ in range(50):
            if not get_owner_tasks("SysExitMod"):
                break
            await asyncio.sleep(0.02)
        assert not get_owner_tasks("SysExitMod")


# ==================== purge 清理派生状态 / 回放只一次 ====================


class _ReplayModule(BaseModule):
    """声明冷启动回放的模块"""

    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(replay="5m", lazy_load=False)

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True


class TestPurgeAndReplay:
    def test_purge_clears_derived_state(self, manager):
        manager.register("PurgeMe", _ReplayModule)
        manager._module_services["PurgeMe"] = []
        manager._dormant_after["PurgeMe"] = 1.0
        manager._module_activity["PurgeMe"] = 1.0
        manager._last_errors["PurgeMe"] = {"error": "x"}
        manager._replayed.add("PurgeMe")

        manager._purge_module_stub("PurgeMe")

        assert "PurgeMe" not in manager._module_services
        assert "PurgeMe" not in manager._dormant_after
        assert "PurgeMe" not in manager._module_activity
        assert "PurgeMe" not in manager._last_errors
        assert "PurgeMe" not in manager._replayed

    def test_clear_resets_failure_and_replay_state(self, manager):
        manager._last_errors["X"] = {"error": "x"}
        manager._sleep_hint_logged.add("X")
        manager._replayed.add("X")
        manager.clear()
        assert not manager._last_errors
        assert not manager._sleep_hint_logged
        assert not manager._replayed

    @pytest.mark.asyncio
    async def test_replay_runs_once_per_registration(self, manager, monkeypatch):
        calls: list[str] = []

        async def fake_replay(name, window):
            calls.append(name)

        monkeypatch.setattr(manager, "_replay_events", fake_replay)
        manager.register("ReplayMod", _ReplayModule)

        assert await manager.load("ReplayMod") is True
        await asyncio.sleep(0.05)
        assert await manager.sleep("ReplayMod") is True
        assert await manager.load("ReplayMod") is True
        await asyncio.sleep(0.05)

        assert calls == ["ReplayMod"]


# ==================== 服务目录：Schema 分支与声明归一化 ====================


class TestServiceSchemaBranches:
    """输入 JSON Schema 生成的各类型分支；声明归一化的空项与重复项处理"""

    def test_input_schema_covers_scalar_container_enum_datetime(self, manager):
        import datetime
        import enum
        from typing import Any

        class Color(enum.Enum):
            RED = "red"
            BLUE = "blue"

        class _RichSvc(BaseModule):
            def __init__(self, sdk=None):
                self.sdk = sdk

            @staticmethod
            def get_meta():
                return ModuleMeta(services=["rich"])

            async def on_load(self, event):
                return True

            async def on_unload(self, event):
                return True

            def rich(
                self,
                flag: bool = False,
                raw: bytes = b"",
                items: list[int] | None = None,
                mapping: dict[str, int] | None = None,
                bare_list: list | None = None,
                color: Color | None = None,
                at: datetime.datetime | None = None,
                day: datetime.date | None = None,
                nothing: None = None,
                anything: Any = None,
                *args,
                **kwargs,
            ):
                return None

        manager.register("RichSvc", _RichSvc)
        props = manager.services("RichSvc")["RichSvc"][0]["input_schema"]["properties"]

        assert props["flag"] == {"type": "boolean"}
        assert props["raw"] == {"type": "string"}
        assert props["items"] == {
            "anyOf": [{"type": "array", "items": {"type": "integer"}}, {"type": "null"}]
        }
        assert props["mapping"] == {
            "anyOf": [
                {"type": "object", "additionalProperties": {"type": "integer"}},
                {"type": "null"},
            ]
        }
        assert props["bare_list"] == {"anyOf": [{"type": "array"}, {"type": "null"}]}
        assert props["color"] == {"anyOf": [{"enum": ["red", "blue"]}, {"type": "null"}]}
        assert props["at"] == {
            "anyOf": [{"type": "string", "format": "date-time"}, {"type": "null"}]
        }
        assert props["day"] == {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]}
        assert props["nothing"] == {"type": "null"}
        assert props["anything"] == {}
        assert "args" not in props and "kwargs" not in props

    def test_json_schema_of_bare_dict_and_unrecognized_origin(self, manager):
        """裸 dict 注解映射为 object；无法识别的 origin 退化为无约束"""
        import typing

        schema_of = ModuleManager._json_schema_of
        assert schema_of(dict) == {"type": "object"}
        assert schema_of(typing.Callable[[int], int]) == {}

    def test_input_schema_for_missing_or_unintrospectable_service(self, manager):
        """方法缺失 / 无签名 / 注解无法解析的服务：退化为无约束的对象 Schema"""

        class _OddSvc(BaseModule):
            def __init__(self, sdk=None):
                self.sdk = sdk

            @staticmethod
            def get_meta():
                return ModuleMeta(services=["ghost", "factory", "sketch"])

            async def on_load(self, event):
                return True

            async def on_unload(self, event):
                return True

            factory = staticmethod(dict)

            def sketch(self, x: "NotDefinedHere" = None):  # noqa: F821  注解故意不可解析
                return x

        manager.register("OddSvc", _OddSvc)
        entries = {e["name"]: e for e in manager.services("OddSvc")["OddSvc"]}
        empty = {"type": "object", "properties": {}}

        assert entries["ghost"]["signature"] == ""
        assert entries["ghost"]["input_schema"] == empty
        assert entries["factory"]["signature"] == "(...)"
        assert entries["factory"]["input_schema"] == empty
        assert entries["sketch"]["input_schema"] == {"type": "object", "properties": {"x": {}}}

    def test_services_declaration_skips_blank_and_duplicates(self, manager):
        """空项跳过、重名取首个声明"""

        class _DupSvc(BaseModule):
            def __init__(self, sdk=None):
                self.sdk = sdk

            @staticmethod
            def get_meta():
                return ModuleMeta(
                    services=[
                        "dup",
                        "dup",
                        {"name": "dup", "description": "later"},
                        "",
                        None,
                        "ok",
                    ]
                )

            async def on_load(self, event):
                return True

            async def on_unload(self, event):
                return True

            def dup(self):
                return None

            def ok(self):
                return None

        manager.register("DupSvc", _DupSvc)
        entries = manager.services("DupSvc")["DupSvc"]

        assert [e["name"] for e in entries] == ["dup", "ok"]
        assert entries[0]["description"] != "later"


# ==================== 加载失败：半卸载自身失败 / on_unload 超时 ====================


class _OnLoadRaises(BaseModule):
    def __init__(self, sdk=None):
        self.sdk = sdk

    async def on_load(self, event):
        raise RuntimeError("on_load boom")

    async def on_unload(self, event):
        raise RuntimeError("on_unload boom")


class _OnLoadSystemExit(BaseModule):
    def __init__(self, sdk=None):
        self.sdk = sdk

    async def on_load(self, event):
        raise SystemExit(1)

    async def on_unload(self, event):
        return True


@pytest.fixture
def tiny_uninit_timeout():
    """把优雅收尾超时调小（秒），退出时恢复"""
    from ErisPulse.Core.config import config as _config

    key = "ErisPulse.framework.uninit_timeout"
    previous = _config.getConfig(key, None)
    _config.setConfig(key, 0.2)
    try:
        yield
    finally:
        if previous is None:
            _config.delConfig(key)
        else:
            _config.setConfig(key, previous)


class TestLoadFailureHalfUnload:
    """加载失败后的半卸载：自身崩溃 / on_unload 超时都不改变失败结论"""

    @pytest.mark.asyncio
    async def test_half_unload_crash_does_not_mask_load_failure(self, manager, monkeypatch):
        async def crashing(module_name, instance):
            raise RuntimeError("half unload crashed")

        monkeypatch.setattr(manager, "_half_unload_failed_module", crashing)

        manager.register("LoadFail", _OnLoadRaises)
        assert await manager.load("LoadFail") is False

        manager.register("SysExitFail", _OnLoadSystemExit)
        assert await manager.load("SysExitFail") is False

    @pytest.mark.asyncio
    async def test_half_unload_on_unload_timeout_is_contained(
        self, manager, monkeypatch, tiny_uninit_timeout
    ):
        async def stuck_unload(event):
            await asyncio.Event().wait()

        monkeypatch.setattr(_OnLoadRaises, "on_unload", stuck_unload)
        manager.register("LoadFailStuck", _OnLoadRaises)

        started = time.monotonic()
        assert await manager.load("LoadFailStuck") is False
        assert time.monotonic() - started < 3


# ==================== disable：已加载模块的各卸载分支 ====================


class TestDisableLoadedModulePaths:
    """已加载模块的 disable：同步 on_unload 内联、异步 on_unload 超时、兜底回收留痕、嵌套级联"""

    @staticmethod
    def _mark_loaded(manager, name, instance):
        manager._modules[name] = instance
        manager._loaded_modules.add(name)

    @pytest.mark.asyncio
    async def test_sync_on_unload_runs_inline_under_owner(self, manager):
        seen: list[tuple[str | None, dict]] = []

        class _Plain:
            def __init__(self, sdk=None):
                self.sdk = sdk

            async def on_load(self, event):
                return True

            def on_unload(self, event):
                seen.append((current_owner.get(), dict(event)))
                return True

        manager.register("PlainSync", _Plain)
        self._mark_loaded(manager, "PlainSync", _Plain())

        assert manager.disable("PlainSync") is True
        await asyncio.sleep(0.05)

        assert seen == [("PlainSync", {"module_name": "PlainSync", "reason": "disable"})]
        assert "PlainSync" not in manager._loaded_modules

    @pytest.mark.asyncio
    async def test_async_on_unload_timeout_falls_back_to_task_cancel(
        self, manager, tiny_uninit_timeout
    ):
        class _Stuck(BaseModule):
            def __init__(self, sdk=None):
                self.sdk = sdk

            async def on_load(self, event):
                return True

            async def on_unload(self, event):
                await asyncio.Event().wait()

        manager.register("StuckUnload", _Stuck)
        self._mark_loaded(manager, "StuckUnload", _Stuck())
        with owner_scope("StuckUnload"):
            task = spawn_background(asyncio.Event().wait())

        assert manager.disable("StuckUnload") is True
        for _ in range(200):
            if task.done():
                break
            await asyncio.sleep(0.02)

        assert task.done()
        assert "StuckUnload" not in manager._loaded_modules

    @pytest.mark.asyncio
    async def test_fallback_cleanup_closes_connections_runs_hooks_and_nested(
        self, manager, monkeypatch
    ):
        from ErisPulse.Core.connections import connections
        from ErisPulse.Core.ownership import ownership
        from ErisPulse.runtime.owner_cleanup import off_cleanup, on_cleanup

        hooks: list[str] = []

        class _Conn:
            closed = 0

            async def close(self, force=True):
                self.closed += 1

        class _Plain:
            def __init__(self, sdk=None):
                self.sdk = sdk

            async def on_load(self, event):
                return True

        manager.register("ResMod", _Plain)
        self._mark_loaded(manager, "ResMod", _Plain())
        conn = _Conn()
        connections.register(conn, owner="ResMod")
        on_cleanup(lambda owner: hooks.append(owner), owner="ResMod")
        ownership.nest("ResMod", "ResMod.child")
        try:
            assert manager.disable("ResMod") is True
            for _ in range(200):
                if hooks and not ownership.nested_children("ResMod"):
                    break
                await asyncio.sleep(0.02)

            assert conn.closed == 1
            assert hooks == ["ResMod"]
            assert ownership.nested_children("ResMod") == frozenset()
        finally:
            off_cleanup(hooks.append)
            ownership.unnest("ResMod", "ResMod.child")


# ==================== 回滚后重放 on_load ====================


class TestRollbackReplayOnLoad:
    """回滚后重放 on_load：超时仅告警，回滚事件携带 success=False"""

    @pytest.mark.asyncio
    async def test_replay_timeout_is_contained(self):
        class _Stuck:
            async def on_load(self, event):
                await asyncio.Event().wait()

        loader = ModuleLoader()
        manager = SimpleNamespace(_shutdown_timeout=lambda: 0.2)
        loaders_module = importlib.import_module("ErisPulse.loaders.module")
        started = time.monotonic()
        with patch.object(loaders_module, "lifecycle") as lifecycle_mock:
            lifecycle_mock.submit_event = AsyncMock()
            await loader._replay_on_load("SlowMod", _Stuck(), manager)
        elapsed = time.monotonic() - started

        # 走的是超时分支（而非 on_load 抛错）：耗时抵达超时阈值后才返回
        assert 0.1 <= elapsed < 3
        assert lifecycle_mock.submit_event.await_args.kwargs["data"] == {
            "module_name": "SlowMod",
            "success": False,
        }

    @pytest.mark.asyncio
    async def test_replay_success_flags_event(self):
        class _Quick:
            async def on_load(self, event):
                return True

        loader = ModuleLoader()
        manager = SimpleNamespace(_shutdown_timeout=lambda: 1.0)
        loaders_module = importlib.import_module("ErisPulse.loaders.module")
        with patch.object(loaders_module, "lifecycle") as lifecycle_mock:
            lifecycle_mock.submit_event = AsyncMock()
            await loader._replay_on_load("QuickMod", _Quick(), manager)

        assert lifecycle_mock.submit_event.await_args.kwargs["data"]["success"] is True
