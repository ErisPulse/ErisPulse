"""
本地插件目录卫生单元测试

覆盖：插件顶层模块名与标准库 / 另一来源已导入模块重名时拒绝加载（不遮蔽、
不覆盖 sys.modules）、插件自身此前的导入不算冲突、同目录辅助模块的识别，
以及辅助模块随插件 purge 卸载 / 重载清理一并移除。
"""

import importlib.util
import sys
from types import SimpleNamespace

import pytest

from ErisPulse.Core.module import ModuleManager
from ErisPulse.loaders.module import ModuleLoader
from ErisPulse.loaders.plugin_folder import PluginFolderLoader

PLUGIN_CORE = """from ErisPulse.Core.Bases import BaseModule


class Main(BaseModule):
    def __init__(self, sdk=None):
        self.sdk = sdk

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True
"""

DICE_WITH_HELPER = "import _utils\n" + PLUGIN_CORE

TOUCHED_MODULES = ("json", "hygiene_foreign", "hygiene_outside", "utils", "dice", "_utils")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _import_from_file(name, path, text):
    """按显式路径写入并导入模块（模拟另一来源的已导入模块）"""
    _write(path, text)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def plugins(tmp_path, monkeypatch):
    """空 plugins/ 目录作为工作目录下的插件目录"""
    directory = tmp_path / "plugins"
    directory.mkdir()
    monkeypatch.chdir(tmp_path)
    return directory


@pytest.fixture(autouse=True)
def _restore_modules():
    """用例前后还原被触碰的 sys.modules 条目"""
    saved = {name: sys.modules.get(name) for name in TOUCHED_MODULES}
    yield
    for name, module in saved.items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module


class TestNameConflict:
    """插件顶层模块名与其它来源重名时拒绝加载"""

    def test_stdlib_name_is_rejected_without_shadowing(self, plugins):
        json_module = sys.modules["json"]
        _write(plugins / "json.py", PLUGIN_CORE)

        results = PluginFolderLoader().discover()

        assert "json" not in results
        assert sys.modules["json"] is json_module

    def test_imported_foreign_module_is_rejected_for_single_file(self, plugins, tmp_path):
        foreign = _import_from_file("hygiene_foreign", tmp_path / "site" / "hygiene_foreign.py", "X = 1\n")
        _write(plugins / "hygiene_foreign.py", PLUGIN_CORE)

        results = PluginFolderLoader().discover()

        assert "hygiene_foreign" not in results
        assert sys.modules["hygiene_foreign"] is foreign

    def test_imported_foreign_module_is_rejected_for_package(self, plugins, tmp_path):
        foreign = _import_from_file("hygiene_foreign", tmp_path / "site" / "hygiene_foreign.py", "X = 1\n")
        _write(plugins / "hygiene_foreign" / "__init__.py", PLUGIN_CORE)

        results = PluginFolderLoader().discover()

        assert "hygiene_foreign" not in results
        assert sys.modules["hygiene_foreign"] is foreign

    def test_own_cached_import_is_not_a_conflict(self, plugins):
        _write(plugins / "dice.py", PLUGIN_CORE)
        loader = PluginFolderLoader()

        first = loader.discover()
        second = loader.discover()

        assert first["dice"] is second["dice"]
        assert loader._import_name_conflict("dice", plugins / "dice.py") is None


@pytest.fixture
def helper_on_path(plugins, monkeypatch):
    """插件目录进入 sys.path：单文件插件才能 import 同目录的辅助模块"""
    monkeypatch.syspath_prepend(str(plugins))
    yield plugins
    # 临时目录的查找器不留在导入缓存里
    sys.path_importer_cache.pop(str(plugins), None)


class TestHelperModules:
    """同目录辅助模块的识别与随插件清理"""

    def test_helper_modules_lists_sibling_helpers_only(self, helper_on_path, tmp_path):
        _write(helper_on_path / "dice.py", DICE_WITH_HELPER)
        _write(helper_on_path / "_utils.py", "VALUE = 1\n")
        # 非 _ 前缀的顶层 .py 按插件候选命名，不视为辅助模块
        _import_from_file("utils", helper_on_path / "utils.py", "VALUE = 2\n")
        _import_from_file("hygiene_outside", tmp_path / "outside.py", "VALUE = 3\n")
        loader = PluginFolderLoader()
        loader.discover()

        assert loader.helper_modules(helper_on_path) == ["_utils"]
        assert loader.helper_modules(None) == []
        assert loader.helper_modules(tmp_path / "missing") == []

    def test_reload_purge_removes_plugin_and_helpers(self, helper_on_path):
        _write(helper_on_path / "dice.py", DICE_WITH_HELPER)
        _write(helper_on_path / "_utils.py", "VALUE = 1\n")
        module_loader = ModuleLoader()
        module_loader._plugin_loader.discover()
        assert "_utils" in sys.modules

        helper_names = module_loader._plugin_helper_modules("dice")
        module_loader._purge_plugin_modules("dice", helper_names)

        assert helper_names == ["_utils"]
        assert "dice" not in sys.modules
        assert "_utils" not in sys.modules
        # 路径记录注销后不再识别辅助模块
        assert module_loader._plugin_helper_modules("dice") == []

    def test_manager_purge_removes_helpers(self, helper_on_path, monkeypatch):
        _write(helper_on_path / "dice.py", DICE_WITH_HELPER)
        _write(helper_on_path / "_utils.py", "VALUE = 1\n")
        module_loader = ModuleLoader()
        info = module_loader._plugin_loader.discover()["dice"].moduleInfo
        manager = ModuleManager()
        manager._module_classes["dice"] = info["module_class"]
        manager._module_info["dice"] = info
        monkeypatch.setattr(
            manager, "sdk_ref", lambda: SimpleNamespace(_module_loader=module_loader)
        )

        manager._purge_module_stub("dice")

        assert "dice" not in sys.modules
        assert "_utils" not in sys.modules

    def test_manager_purge_without_plugin_loader_only_removes_plugin(self, helper_on_path, monkeypatch):
        _write(helper_on_path / "dice.py", DICE_WITH_HELPER)
        _write(helper_on_path / "_utils.py", "VALUE = 1\n")
        module_loader = ModuleLoader()
        info = module_loader._plugin_loader.discover()["dice"].moduleInfo
        manager = ModuleManager()
        manager._module_classes["dice"] = info["module_class"]
        manager._module_info["dice"] = {"meta": {"source": "plugin_folder", "top_level": ["dice"]}}
        monkeypatch.setattr(manager, "sdk_ref", lambda: SimpleNamespace())

        manager._purge_module_stub("dice")

        assert "dice" not in sys.modules
        assert "_utils" in sys.modules
