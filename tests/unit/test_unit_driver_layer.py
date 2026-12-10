"""统一驱动层：注册表类目视图 + 类目参数化发现/加载。"""

import importlib

from ErisPulse.Core import drivers
from ErisPulse.finders.driver import DriverFinder
from ErisPulse.loaders.driver import DriverLoader

# Core.storage 属性被单例遮蔽，取真实子模块须 importlib
storage_mod = importlib.import_module("ErisPulse.Core.storage")
file_mod = importlib.import_module("ErisPulse.Core.file")


def test_storage_registry_is_driver_category_view():
    assert storage_mod._REGISTRY is drivers.category("storage")


def test_file_default_impl_is_not_a_driver_category():
    """文件模型是 OB12 标准动作的框架默认实现，不得归入驱动类目。"""
    assert "file" not in drivers.categories()
    assert all(file_mod._REGISTRY is not drivers.category(c) for c in drivers.categories())
    assert "local" in file_mod.get_registered_file_backends()


def test_register_and_list_by_category():
    class _Dummy:
        pass

    drivers.register("testcat", "Foo", _Dummy)
    assert drivers.get("testcat", "foo") is _Dummy
    assert "foo" in drivers.list("testcat")
    assert "testcat" in drivers.categories()


def test_finder_group_is_category_parameterized():
    assert DriverFinder("storage").get_group_name() == "erispulse.driver.storage"
    assert DriverFinder("future").get_group_name() == "erispulse.driver.future"


def test_loader_returns_registered_storage_backends():
    names = DriverLoader("storage", legacy_groups=("erispulse.storage.backends",)).load()
    assert "sqlite" in names
