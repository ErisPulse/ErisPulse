"""存储驱动入口点组契约：erispulse.driver.storage 主组 + 旧组兼容扫描。"""

import importlib
from unittest.mock import MagicMock

import pytest

storage_pkg = importlib.import_module("ErisPulse.Core.storage")


@pytest.fixture
def scan_env(monkeypatch):
    """重置扫描幂等标记并隔离注册表，返回可配置的 entry_points 桩。"""
    monkeypatch.setattr(storage_pkg, "_ENTRYPOINTS_LOADED", False)
    registry_backup = dict(storage_pkg._REGISTRY)
    revision_backup = storage_pkg._REGISTRY_REVISION
    calls = []

    def fake_entry_points(group):
        calls.append(group)
        return []

    monkeypatch.setattr(storage_pkg.importlib.metadata, "entry_points", fake_entry_points)
    yield calls
    storage_pkg._REGISTRY.clear()
    storage_pkg._REGISTRY.update(registry_backup)
    storage_pkg._REGISTRY_REVISION = revision_backup


def test_driver_group_constants_declared():
    from ErisPulse.Core import constants

    assert constants.STORAGE_DRIVER_ENTRY_POINT_GROUP == "erispulse.driver.storage"
    assert constants.STORAGE_LEGACY_ENTRY_POINT_GROUP == "erispulse.storage.backends"
    assert "STORAGE_DRIVER_ENTRY_POINT_GROUP" in constants.__all__
    assert "STORAGE_LEGACY_ENTRY_POINT_GROUP" in constants.__all__


def test_scan_covers_driver_and_legacy_groups(scan_env, monkeypatch):
    drivers_mod = importlib.import_module("ErisPulse.Core.drivers")

    seen = []
    monkeypatch.setattr(
        drivers_mod.drivers, "discover", lambda cat, legacy_groups=(): seen.append((cat, legacy_groups))
    )
    storage_pkg._load_entrypoint_backends()
    assert seen and seen[0][0] == "storage"
    assert "erispulse.storage.backends" in seen[0][1]


def test_driver_group_entrypoint_loaded(scan_env, monkeypatch):
    ep = MagicMock()
    ep.name = "fake-driver-backend"

    class _EntryPoints:
        def select(self, group):
            return [ep] if group == "erispulse.driver.storage" else []

        def __iter__(self):
            return iter(())

    monkeypatch.setattr(
        storage_pkg.importlib.metadata, "entry_points", lambda *a, **k: _EntryPoints()
    )
    storage_pkg._load_entrypoint_backends()
    ep.load.assert_called_once()


def test_legacy_group_entrypoint_still_loaded(scan_env, monkeypatch):
    ep = MagicMock()
    ep.name = "legacy-backend"

    def fake_entry_points(group):
        return [ep] if group == "erispulse.storage.backends" else []

    monkeypatch.setattr(storage_pkg.importlib.metadata, "entry_points", fake_entry_points)
    storage_pkg._load_entrypoint_backends()
    ep.load.assert_called_once()
