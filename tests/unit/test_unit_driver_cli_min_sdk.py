"""驱动 / CLI 扩展加载期 min_sdk_version 检查与脚手架地板单元测试。

覆盖：DriverLoader 与 DriverRegistry.discover 的三态检查
（缺声明放行 / 声明高于当前报错跳过 / 满足放行）、拒绝时导入期
自注册的回收、CLI 外部命令发现的三态检查、create 脚手架按类型
拆分的 min_sdk_version 地板与生成代码合法性（.format() + compile()）。
"""

import importlib.metadata
import logging
import types

import pytest

from ErisPulse.CLI.base import Command
from ErisPulse.CLI.cli import CLI
from ErisPulse.CLI.commands import create as create_cmd
from ErisPulse.Core.drivers import drivers
from ErisPulse.finders.driver import DriverFinder
from ErisPulse.loaders.driver import DriverLoader


class _FakeDriverEP:
    """驱动入口点替身：load() 触发自注册并返回带可选声明的模块对象"""

    def __init__(self, name: str, category: str, declaration: str | None = None):
        self.name = name
        self._category = category
        self._declaration = declaration

    def load(self):
        drivers.register(self._category, self.name, type("DummyStorage", (), {}))
        module = types.SimpleNamespace()
        if self._declaration is not None:
            module.min_sdk_version = self._declaration
        return module


@pytest.fixture
def driver_category():
    """独立类目，测试后从注册表清除"""
    category = "minsdktest"
    yield category
    drivers._by_category.pop(category, None)


def _patch_finder(monkeypatch, ep):
    monkeypatch.setattr(DriverFinder, "find_all", lambda self: [ep])


class TestDriverLoaderMinSdk:
    """DriverLoader 加载期 min_sdk_version 三态检查"""

    def test_no_declaration_loads(self, monkeypatch, driver_category):
        ep = _FakeDriverEP("nodecl", driver_category)
        _patch_finder(monkeypatch, ep)
        names = DriverLoader(driver_category).load()
        assert "nodecl" in names

    def test_satisfied_declaration_loads(self, monkeypatch, driver_category):
        ep = _FakeDriverEP("satisfied", driver_category, declaration="0.0.1")
        _patch_finder(monkeypatch, ep)
        names = DriverLoader(driver_category).load()
        assert "satisfied" in names

    def test_unsatisfied_declaration_skipped(self, monkeypatch, driver_category, caplog):
        ep = _FakeDriverEP("toohigh", driver_category, declaration="999.0.0")
        _patch_finder(monkeypatch, ep)
        with caplog.at_level(logging.ERROR):
            names = DriverLoader(driver_category).load()
        assert "toohigh" not in names
        assert "toohigh" not in drivers.list(driver_category)
        assert any("999.0.0" in r.message for r in caplog.records)

    def test_invalid_declaration_warns_but_loads(
        self, monkeypatch, driver_category, caplog
    ):
        ep = _FakeDriverEP("baddecl", driver_category, declaration="not-a-version")
        _patch_finder(monkeypatch, ep)
        with caplog.at_level(logging.WARNING):
            names = DriverLoader(driver_category).load()
        assert "baddecl" in names
        assert any("not-a-version" in r.message for r in caplog.records)

    def test_unsatisfied_does_not_affect_other_entries(
        self, monkeypatch, driver_category
    ):
        good = _FakeDriverEP("good", driver_category, declaration="0.0.1")
        bad = _FakeDriverEP("bad", driver_category, declaration="999.0.0")
        monkeypatch.setattr(DriverFinder, "find_all", lambda self: [bad, good])
        names = DriverLoader(driver_category).load()
        assert "good" in names
        assert "bad" not in names

    def test_rejected_overwrite_restores_previous_registration(
        self, monkeypatch, driver_category
    ):
        original = type("OriginalStorage", (), {})
        drivers.register(driver_category, "dup", original)
        ep = _FakeDriverEP("dup", driver_category, declaration="999.0.0")
        _patch_finder(monkeypatch, ep)
        DriverLoader(driver_category).load()
        assert drivers.get(driver_category, "dup") is original


class TestDriverRegistryDiscoverMinSdk:
    """DriverRegistry.discover（存储运行时加载路径）同口径检查"""

    def test_discover_skips_unsatisfied(self, monkeypatch, driver_category, caplog):
        ep = _FakeDriverEP("toohigh", driver_category, declaration="999.0.0")
        _patch_finder(monkeypatch, ep)
        with caplog.at_level(logging.ERROR):
            drivers.discover(driver_category)
        assert "toohigh" not in drivers.list(driver_category)
        assert any("999.0.0" in r.message for r in caplog.records)

    def test_discover_loads_satisfied(self, monkeypatch, driver_category):
        ep = _FakeDriverEP("satisfied", driver_category, declaration="0.0.1")
        _patch_finder(monkeypatch, ep)
        drivers.discover(driver_category)
        assert "satisfied" in drivers.list(driver_category)


def _command_class(name: str, declaration: str | None = None):
    attrs = {
        "name": name,
        "description": f"{name} command",
        "add_arguments": lambda self, parser: None,
        "execute": lambda self, args: None,
    }
    if declaration is not None:
        attrs["min_sdk_version"] = declaration
    return type(f"Cmd_{name}", (Command,), attrs)


class _FakeCliEP:
    """CLI 入口点替身：load() 返回 Command 子类或含 Command 子类的模块"""

    def __init__(self, name: str, loaded):
        self.name = name
        self._loaded = loaded

    def load(self):
        return self._loaded


@pytest.fixture
def cli():
    return CLI()


def _discover_with(cli, monkeypatch, eps):
    def fake_entry_points(*, group=None, **kwargs):
        if group == "erispulse.cli.commands":
            return eps
        return []

    monkeypatch.setattr(importlib.metadata, "entry_points", fake_entry_points)
    cli._discover_external_commands()


class TestCliExternalCommandMinSdk:
    """CLI 外部命令发现加载期 min_sdk_version 三态检查"""

    def test_no_declaration_registers(self, cli, monkeypatch):
        cls = _command_class("minsdk_nodecl")
        _discover_with(cli, monkeypatch, [_FakeCliEP("minsdk_nodecl", cls)])
        assert "minsdk_nodecl" in cli.registry.list_all()

    def test_satisfied_declaration_registers(self, cli, monkeypatch):
        cls = _command_class("minsdk_ok", declaration="0.0.1")
        _discover_with(cli, monkeypatch, [_FakeCliEP("minsdk_ok", cls)])
        assert "minsdk_ok" in cli.registry.list_all()

    def test_unsatisfied_declaration_skipped(self, cli, monkeypatch, caplog):
        cls = _command_class("minsdk_high", declaration="999.0.0")
        with caplog.at_level(logging.ERROR):
            _discover_with(cli, monkeypatch, [_FakeCliEP("minsdk_high", cls)])
        assert "minsdk_high" not in cli.registry.list_all()
        assert any("999.0.0" in r.message for r in caplog.records)

    def test_module_form_unsatisfied_skipped(self, cli, monkeypatch):
        cls = _command_class("minsdk_mod_high", declaration="999.0.0")
        module = types.SimpleNamespace(Cmd=cls)
        _discover_with(cli, monkeypatch, [_FakeCliEP("minsdk_mod_high", module)])
        assert "minsdk_mod_high" not in cli.registry.list_all()

    def test_unsatisfied_does_not_affect_other_commands(self, cli, monkeypatch):
        good = _command_class("minsdk_good", declaration="0.0.1")
        bad = _command_class("minsdk_bad", declaration="999.0.0")
        _discover_with(
            cli,
            monkeypatch,
            [_FakeCliEP("minsdk_bad", bad), _FakeCliEP("minsdk_good", good)],
        )
        assert "minsdk_good" in cli.registry.list_all()
        assert "minsdk_bad" not in cli.registry.list_all()


class TestScaffoldMinSdkFloors:
    """create 脚手架 min_sdk_version 地板按类型拆分"""

    def test_floor_constants_by_type(self):
        assert create_cmd._TEMPLATE_MIN_SDK_VERSION == "2.10.0"
        assert create_cmd._DRIVER_MIN_SDK_VERSION == "2.13.0.dev0"
        assert create_cmd._CLI_MIN_SDK_VERSION == "2.13.0.dev0"

    def test_driver_init_declares_min_sdk_and_compiles(self):
        code = create_cmd._DRIVER_INIT.format(
            name="MyDb", min_sdk=create_cmd._DRIVER_MIN_SDK_VERSION
        )
        compile(code, "<driver_init>", "exec")
        assert 'min_sdk_version = "2.13.0.dev0"' in code

    def test_driver_pyproject_dependency_floor(self):
        code = create_cmd._DRIVER_PYPROJECT.format(
            name="MyDb",
            description="d",
            author="a",
            email="a@e.st",
            homepage="https://example.com",
            pkg="mydb",
            command="mydb",
            min_sdk=create_cmd._DRIVER_MIN_SDK_VERSION,
        )
        assert '"ErisPulse>=2.13.0.dev0,<3"' in code

    def test_cli_command_declares_min_sdk_and_compiles(self):
        code = create_cmd._CLI_COMMAND.format(
            name="MyTool",
            pkg="mytool",
            command="mytool",
            class_name="MyToolCommand",
            min_sdk=create_cmd._CLI_MIN_SDK_VERSION,
        )
        compile(code, "<cli_command>", "exec")
        assert 'min_sdk_version = "2.13.0.dev0"' in code

    def test_module_adapter_floor_unchanged(self):
        from ErisPulse.CLI.utils.scaffold_text import ScaffoldText

        code = create_cmd._MODULE_CORE.format(
            name="MyModule",
            text=ScaffoldText("en").all(),
            min_sdk=create_cmd._TEMPLATE_MIN_SDK_VERSION,
        )
        compile(code, "<module_core>", "exec")
        assert 'min_sdk_version="2.10.0"' in code


class TestScaffoldGeneratedCodeRuns:
    """脚手架生成代码离线干跑（声明可被统一口径解析）"""

    def test_cli_declaration_resolvable(self):
        from ErisPulse.loaders.bases.loader import resolve_min_sdk_version

        code = create_cmd._CLI_COMMAND.format(
            name="MyTool",
            pkg="mytool",
            command="mytool",
            class_name="MyToolCommand",
            min_sdk=create_cmd._CLI_MIN_SDK_VERSION,
        )
        module = types.ModuleType("scaffold_cli_command")
        exec(compile(code, "<cli_command>", "exec"), module.__dict__)
        assert resolve_min_sdk_version(module.MyToolCommand) == "2.13.0.dev0"
