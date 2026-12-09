"""
存储后端拆包单元测试

覆盖 mysql / postgres 旧符号的模块级惰性 re-export、旧导入路径兼容垫片
的符号同一性、独立包未安装时带安装指引的 ImportError、未注册后端报错
附可用后端列表，以及后端未注册时配置折叠与 full.example 不生成其段。
"""

import importlib
import sys
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("erispulse_storage_mysql")
pytest.importorskip("erispulse_storage_postgres")

storage_module = importlib.import_module("ErisPulse.Core.storage")
frame_config = importlib.import_module("ErisPulse.runtime.frame_config")


class TestLazyReexport:
    """旧符号经模块级 __getattr__ 从独立包惰性 re-export"""

    def test_lazy_symbols_match_package(self):
        import erispulse_storage_mysql as mysql_pkg
        import erispulse_storage_postgres as pg_pkg

        assert storage_module.MySQLStorage is mysql_pkg.MySQLStorage
        assert storage_module.MySQLDialect is mysql_pkg.MySQLDialect
        assert storage_module.MySQLConfig is mysql_pkg.MySQLConfig
        assert storage_module.PostgresStorage is pg_pkg.PostgresStorage
        assert storage_module.PostgresDialect is pg_pkg.PostgresDialect
        assert storage_module.PostgresConfig is pg_pkg.PostgresConfig

    def test_shim_paths_reexport_same_symbols(self):
        from ErisPulse.Core.storage.mysql import MySQLConfig, MySQLDialect, MySQLStorage
        from ErisPulse.Core.storage.postgres import PostgresConfig, PostgresDialect, PostgresStorage

        assert MySQLStorage is storage_module.MySQLStorage
        assert MySQLDialect is storage_module.MySQLDialect
        assert MySQLConfig is storage_module.MySQLConfig
        assert PostgresStorage is storage_module.PostgresStorage
        assert PostgresDialect is storage_module.PostgresDialect
        assert PostgresConfig is storage_module.PostgresConfig

    def test_unknown_attribute_raises_attribute_error(self):
        with pytest.raises(AttributeError):
            storage_module.NoSuchBackendSymbol

    def test_missing_package_raises_import_error_with_guidance(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "erispulse_storage_mysql", None)
        with pytest.raises(ImportError, match="ErisPulse-Storage-MySQL"):
            storage_module.__getattr__("MySQLStorage")
        monkeypatch.setitem(sys.modules, "erispulse_storage_postgres", None)
        with pytest.raises(ImportError, match="ErisPulse-Storage-Postgres"):
            storage_module.__getattr__("PostgresStorage")

    def test_shim_import_fails_with_guidance_when_package_missing(self, monkeypatch):
        shim = importlib.import_module("ErisPulse.Core.storage.mysql")
        monkeypatch.setitem(sys.modules, "erispulse_storage_mysql", None)
        try:
            with pytest.raises(ImportError, match="ErisPulse-Storage-MySQL"):
                importlib.reload(shim)
        finally:
            monkeypatch.undo()
            importlib.reload(shim)


class TestBackendUnknown:
    """未注册后端报错附可用后端列表（不静默回落 sqlite）"""

    def test_unknown_backend_error_lists_available(self, monkeypatch):
        runtime_module = importlib.import_module("ErisPulse.runtime")
        monkeypatch.setattr(runtime_module, "get_storage_config", lambda: {"backend": "no-such-backend"})
        with pytest.raises(ValueError) as excinfo:
            storage_module.create_storage()
        message = str(excinfo.value)
        assert "no-such-backend" in message
        assert "sqlite" in message

    def test_uninstalled_backend_config_raises_not_fallback(self, monkeypatch):
        runtime_module = importlib.import_module("ErisPulse.runtime")
        monkeypatch.setattr(runtime_module, "get_storage_config", lambda: {"backend": "mysql"})
        monkeypatch.delitem(storage_module._REGISTRY, "mysql")
        with pytest.raises(ValueError, match="mysql"):
            storage_module.create_storage()


class TestUninstalledBackendViews:
    """后端未注册时配置折叠与 full.example 不生成其段、不报错"""

    def test_fold_and_example_skip_unregistered_backends(self, monkeypatch):
        from ErisPulse.runtime import example_config

        monkeypatch.delitem(storage_module._REGISTRY, "mysql")
        monkeypatch.delitem(storage_module._REGISTRY, "postgres")
        monkeypatch.setattr(storage_module, "_REGISTRY_REVISION", storage_module._REGISTRY_REVISION + 1)
        service = MagicMock()
        service.getConfig.return_value = {"storage": {}}
        with patch.object(frame_config, "_get_config_service", return_value=service):
            frame_config._invalidate_merged_snapshot()
            section = frame_config.get_storage_config()
            assert "mysql" not in section
            assert "postgres" not in section
            assert section["sqlite"]["journal_mode"] == "WAL"
            text = example_config.render_full_example()
            assert "[ErisPulse.storage.mysql]" not in text
            assert "[ErisPulse.storage.postgres]" not in text
            assert "[ErisPulse.storage.sqlite]" in text
        frame_config._invalidate_merged_snapshot()
