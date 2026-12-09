"""
存储后端声明式配置单元测试

覆盖后端注册表的 ConfigClass 收集（配置类 / schema / 默认值）、框架配置
storage 节的后端声明折叠（装配窗口时序、注册表版本驱动的快照重建）、内置
三后端的声明式配置解析、TOML 模板的字段描述语言解析，以及
config.full.example 的后端段生成。
"""

import importlib
import sys
import types
from dataclasses import dataclass, field
from unittest.mock import MagicMock, patch

import pytest

from ErisPulse.CLI.utils.scaffold_text import ScaffoldText
from ErisPulse.Core.Bases.config_schema import (
    BaseConfig,
    dataclass_to_defaults_dict,
    dataclass_to_toml_with_comments,
)
from ErisPulse.Core.Bases.sql_base import SQLDialect, SQLStorageBase
from ErisPulse.Core.constants import (
    DEFAULT_STORAGE_MYSQL_CHARSET,
    DEFAULT_STORAGE_MYSQL_POOL_MAX,
    DEFAULT_STORAGE_MYSQL_POOL_MIN,
    DEFAULT_STORAGE_MYSQL_PORT,
    DEFAULT_STORAGE_PG_POOL_MAX,
    DEFAULT_STORAGE_PG_PORT,
    SQLITE_BUSY_TIMEOUT_MS,
    SQLITE_DEFAULT_JOURNAL_MODE,
    SQLITE_DEFAULT_SYNCHRONOUS_MODE,
    SQLITE_JOURNAL_MODES,
    SQLITE_SYNCHRONOUS_MODES,
)
from ErisPulse.Core.i18n import i18n
from ErisPulse.Core.storage import (
    SQLiteStorage,
    StorageManager,
    backend_config_defaults,
    get_backend_config_class,
    get_backend_schema,
    get_registered_backends,
    register_storage_backend,
)
from ErisPulse.Core.storage.mysql import MySQLConfig, MySQLStorage
from ErisPulse.Core.storage.postgres import PostgresConfig, PostgresStorage
from ErisPulse.Core.storage.sqlite import SQLiteConfig
from ErisPulse.runtime import example_config

storage_module = importlib.import_module("ErisPulse.Core.storage")
frame_config = importlib.import_module("ErisPulse.runtime.frame_config")
sqlite_module = importlib.import_module("ErisPulse.Core.storage.sqlite")

BUILTIN_FIELDS = {
    "sqlite": {"journal_mode", "synchronous_mode", "busy_timeout"},
    "mysql": {"host", "port", "user", "password", "database", "charset", "pool_min", "pool_max"},
    "postgres": {"host", "port", "user", "password", "database", "pool_min", "pool_max"},
}


# ==================== 测试替身 ====================


class _ExtDialect(SQLDialect):
    name = "extdb"


@dataclass
class _ExtConfig(BaseConfig):
    dsn: str = "ext://localhost"
    pool_max: int = 4


@dataclass
class _ExtConfigV2(BaseConfig):
    dsn: str = "ext://v2"


class _ExtStorage(SQLStorageBase):
    dialect = _ExtDialect()
    ConfigClass = _ExtConfig


class _ExtStorageV2(SQLStorageBase):
    dialect = _ExtDialect()
    ConfigClass = _ExtConfigV2


def _raising_factory():
    raise RuntimeError("factory boom")


@pytest.fixture
def ext_backend():
    """注册外部后端桩；用例结束后移除并推进注册表版本（合并快照随之重建）"""
    register_storage_backend("extdb", _ExtStorage)
    yield "extdb"
    storage_module._REGISTRY.pop("extdb", None)
    storage_module._REGISTRY_REVISION += 1


def _view_storage_section(user_storage, *, invalidate: bool = True) -> dict:
    """用替身配置服务走完整快照路径，返回合并后的 storage 节"""
    service = MagicMock()
    service.getConfig.return_value = None if user_storage is None else {"storage": user_storage}
    with patch.object(frame_config, "_get_config_service", return_value=service):
        if invalidate:
            frame_config._invalidate_merged_snapshot()
        return frame_config.get_storage_config()


def _loads_toml(text: str) -> dict:
    try:
        import tomllib as _toml
    except ModuleNotFoundError:  # Python 3.10：tomllib 是 3.11+ 标准库
        import tomli as _toml

    return _toml.loads(text)


# ==================== 注册表 ====================


class TestBackendRegistry:
    """注册表对后端 ConfigClass 的收集"""

    def test_builtin_backends_declare_config_class(self):
        assert get_backend_config_class("sqlite") is StorageManager.ConfigClass
        assert get_backend_config_class("mysql") is MySQLStorage.ConfigClass
        assert get_backend_config_class("postgres") is PostgresStorage.ConfigClass
        # 配置容错别名同样可查
        assert get_backend_config_class("postgresql") is PostgresStorage.ConfigClass

    def test_unknown_or_undeclared_backend_returns_none(self):
        class _BareDialect(SQLDialect):
            name = "bare"

        class _BareStorage(SQLStorageBase):
            dialect = _BareDialect()

        assert get_backend_config_class("no-such-backend") is None
        assert get_backend_schema("no-such-backend") is None
        with patch.dict(storage_module._REGISTRY, {"bare": _BareStorage}):
            assert get_backend_config_class("bare") is None
            assert get_backend_schema("bare") is None
            assert "bare" not in backend_config_defaults()

    def test_schema_reflects_declared_fields(self):
        for name, expected in BUILTIN_FIELDS.items():
            schema = get_backend_schema(name)
            assert set(schema["fields"]) == expected
            assert schema["account_based"] is False
        mysql = get_backend_schema("mysql")["fields"]
        assert mysql["password"]["secret"] is True
        assert mysql["password"]["widget"] == "password"
        assert mysql["port"]["min"] == 1 and mysql["port"]["max"] == 65535
        # 字符集取值随服务端而定，用文本控件而非固定选项
        assert mysql["charset"]["widget"] == "text"
        # select 控件的选项即运行期校验的取值域
        sqlite_fields = get_backend_schema("sqlite")["fields"]
        assert sqlite_fields["journal_mode"]["options"] == list(SQLITE_JOURNAL_MODES)
        assert sqlite_fields["synchronous_mode"]["options"] == list(SQLITE_SYNCHRONOUS_MODES)

    def test_schema_description_is_i18n_dict(self):
        description = get_backend_schema("mysql")["fields"]["host"]["description"]
        assert description["i18n"] == "core.storage.cfg.mysql.host"
        assert description["default"] == "MySQL 主机地址"

    def test_defaults_equal_declaration_fold(self):
        defaults = backend_config_defaults()
        for name in BUILTIN_FIELDS:
            assert defaults[name] == dataclass_to_defaults_dict(get_backend_config_class(name))

    def test_defaults_return_copy(self):
        """返回值可修改：缓存不被调用方污染"""
        first = backend_config_defaults()
        first["sqlite"]["busy_timeout"] = -1
        assert backend_config_defaults()["sqlite"]["busy_timeout"] == SQLITE_BUSY_TIMEOUT_MS


def test_external_backend_appears_in_all_views(ext_backend):
    """外部后端注册后进入枚举、配置类、schema 与默认值"""
    assert ext_backend in get_registered_backends()
    assert get_backend_config_class(ext_backend) is _ExtConfig
    assert set(get_backend_schema(ext_backend)["fields"]) == {"dsn", "pool_max"}
    assert backend_config_defaults()[ext_backend] == {"dsn": "ext://localhost", "pool_max": 4}


def test_invalid_config_class_rejected_at_registration():
    """非 dataclass / 默认值无法求值的 ConfigClass 在注册期被拒，且不留注册表条目"""
    class _BadDialect(SQLDialect):
        name = "bad"

    class _NotDataclass(SQLStorageBase):
        dialect = _BadDialect()
        ConfigClass = object

    @dataclass
    class _BrokenFactory(BaseConfig):
        token: str = field(default_factory=_raising_factory)

    class _Broken(SQLStorageBase):
        dialect = _BadDialect()
        ConfigClass = _BrokenFactory

    revision_before = storage_module._REGISTRY_REVISION
    with pytest.raises(TypeError, match="must be a dataclass"):
        register_storage_backend("bad", _NotDataclass)
    with pytest.raises(TypeError, match="cannot be resolved"):
        register_storage_backend("bad", _Broken)

    # dataclass 实例同样不接受：ConfigClass 必须是类
    class _InstanceConfig(SQLStorageBase):
        dialect = _BadDialect()
        ConfigClass = _ExtConfig()

    with pytest.raises(TypeError, match="must be a dataclass"):
        register_storage_backend("bad", _InstanceConfig)
    assert "bad" not in get_registered_backends()
    # 拒绝发生在版本推进之前
    assert revision_before == storage_module._REGISTRY_REVISION


# ==================== I18nClass 自动注册 ====================


def test_i18n_class_auto_registered_at_registration():
    """注册时自动登记后端声明的 I18nClass（前缀生成与显式键两种形态）"""
    from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey

    class _ExtI18n(BaseI18n):
        dsn = I18nKey(default="数据源", zh_CN="数据源", en="DSN")
        ready = I18nKey(key="core.storage.registry_test.ready", default="就绪", zh_CN="就绪")

    @dataclass
    class _I18nConfig(BaseConfig):
        dsn: str = "ext://x"

    class _I18nDialect(SQLDialect):
        name = "i18nback"

    class _I18nStorage(SQLStorageBase):
        dialect = _I18nDialect()
        ConfigClass = _I18nConfig
        I18nClass = _ExtI18n

    register_storage_backend("i18nback", _I18nStorage)
    try:
        assert i18n.t("core.storage.cfg.i18nback.dsn") == "数据源"
        assert i18n.t("core.storage.registry_test.ready") == "就绪"
    finally:
        storage_module._REGISTRY.pop("i18nback", None)
        storage_module._REGISTRY_REVISION += 1
        i18n.unregister_domain("storage.i18nback")
    # 域清理后键不再解析为翻译文本
    assert i18n.t("core.storage.registry_test.ready") != "就绪"


def test_builtin_backend_keys_resolve_via_i18n_class():
    """内置后端的配置描述键由 I18nClass 提供，运行期可解析"""
    assert i18n.t("core.storage.cfg.sqlite.journal_mode").startswith("日志模式")
    assert i18n.t("core.storage.cfg.mysql.host") == "MySQL 主机地址"
    assert i18n.t("core.storage.cfg.postgres.pool_max") == "连接池最大连接数"
    assert i18n.t("core.storage.pragma_invalid", pragma="x", value="1", fallback="WAL").startswith("storage.sqlite.x")


# ==================== 框架配置 storage 节折叠 ====================


class TestStorageConfigFold:
    """框架配置 storage 节：节级静态项 + 已注册后端声明折叠"""

    def test_static_defaults_only_hold_section_keys(self):
        assert set(frame_config.DEFAULT_ERISPULSE_CONFIG["storage"]) == {"backend", "use_global_db"}

    def test_declared_defaults_present_for_registered_backends(self):
        section = _view_storage_section({})
        assert section["backend"] == "sqlite"
        assert section["use_global_db"] is False
        assert section["sqlite"] == {
            "journal_mode": SQLITE_DEFAULT_JOURNAL_MODE,
            "synchronous_mode": SQLITE_DEFAULT_SYNCHRONOUS_MODE,
            "busy_timeout": SQLITE_BUSY_TIMEOUT_MS,
        }
        assert section["mysql"]["pool_max"] == DEFAULT_STORAGE_MYSQL_POOL_MAX
        assert section["postgres"]["port"] == DEFAULT_STORAGE_PG_PORT

    def test_no_user_config_uses_declared_defaults(self):
        section = _view_storage_section(None)
        assert section["sqlite"]["journal_mode"] == SQLITE_DEFAULT_JOURNAL_MODE
        assert section["postgres"]["pool_max"] == DEFAULT_STORAGE_PG_POOL_MAX

    def test_partial_user_section_filled_field_wise(self):
        section = _view_storage_section({"backend": "mysql", "mysql": {"host": "10.0.0.1"}})
        assert section["backend"] == "mysql"
        # 用户值优先，仅补缺失字段
        assert section["mysql"]["host"] == "10.0.0.1"
        assert section["mysql"]["port"] == DEFAULT_STORAGE_MYSQL_PORT

    def test_non_dict_backend_section_replaced_by_defaults(self):
        section = _view_storage_section({"mysql": "oops"})
        assert section["mysql"]["port"] == DEFAULT_STORAGE_MYSQL_PORT

    def test_env_override_applies_to_declared_field(self, monkeypatch):
        """声明字段进入合并树后，环境变量覆盖对其生效"""
        monkeypatch.setenv("ERISPULSE_STORAGE_POSTGRES_POOL_MAX", "30")
        monkeypatch.setenv("ERISPULSE_STORAGE_MYSQL_HOST", "10.9.9.9")
        section = _view_storage_section({})
        assert section["postgres"]["pool_max"] == 30
        assert section["mysql"]["host"] == "10.9.9.9"

    def test_fold_keeps_user_values_and_input(self):
        source = {"backend": "mysql", "mysql": {"host": "10.0.0.1"}}
        folded = frame_config._fold_backend_defaults(source)
        assert source == {"backend": "mysql", "mysql": {"host": "10.0.0.1"}}
        assert folded["backend"] == "mysql"
        assert folded["mysql"]["host"] == "10.0.0.1"
        assert folded["mysql"]["port"] == DEFAULT_STORAGE_MYSQL_PORT
        assert folded["sqlite"]["busy_timeout"] == SQLITE_BUSY_TIMEOUT_MS

    def test_fold_without_storage_package(self, monkeypatch):
        """storage 包未导入时只返回节级键"""
        monkeypatch.setitem(sys.modules, frame_config._STORAGE_PACKAGE_NAME, None)
        assert frame_config._fold_backend_defaults({"backend": "sqlite"}) == {"backend": "sqlite"}
        assert frame_config._backend_registry_revision() == 0

    def test_fold_with_partially_initialized_package(self, monkeypatch):
        """storage 包导入中途（默认值读取函数尚未定义）不报错"""
        stub = types.ModuleType(frame_config._STORAGE_PACKAGE_NAME)
        monkeypatch.setitem(sys.modules, frame_config._STORAGE_PACKAGE_NAME, stub)
        assert frame_config._fold_backend_defaults({"backend": "sqlite"}) == {"backend": "sqlite"}

    def test_snapshot_rebuilt_once_storage_package_registers(self, monkeypatch):
        """装配窗口内的快照不含后端子表；storage 包注册后无需显式失效即重建。

        sys.modules 置 None 模拟包未导入：窗口内任何导入尝试都会报错，
        快照构建只能读取已导入模块。两次读取用同一份用户配置对象，
        快照重建只可能由注册表版本变化触发。
        """
        package_name = frame_config._STORAGE_PACKAGE_NAME
        assert package_name == "ErisPulse.Core.storage"
        service = MagicMock()
        service.getConfig.return_value = {"storage": {}}
        monkeypatch.setitem(sys.modules, package_name, None)
        with patch.object(frame_config, "_get_config_service", return_value=service):
            frame_config._invalidate_merged_snapshot()
            assert "sqlite" not in frame_config.get_storage_config()

            monkeypatch.undo()
            rebuilt = frame_config.get_storage_config()
        assert rebuilt["sqlite"]["journal_mode"] == SQLITE_DEFAULT_JOURNAL_MODE
        assert rebuilt["postgres"]["port"] == DEFAULT_STORAGE_PG_PORT
        frame_config._invalidate_merged_snapshot()

    def test_snapshot_follows_registry_revision(self, ext_backend):
        """后端注册、同名换配置类重注册后，快照按注册表版本重建"""
        assert frame_config.get_storage_config()["extdb"] == {"dsn": "ext://localhost", "pool_max": 4}
        register_storage_backend("extdb", _ExtStorageV2)
        assert frame_config.get_storage_config()["extdb"] == {"dsn": "ext://v2"}

    def test_update_writes_only_user_changes_not_backend_defaults(self):
        """update_erispulse_config 只落用户改动：后端声明默认值不写入配置"""
        service = MagicMock()
        service.getConfig.return_value = {}
        with patch.object(frame_config, "_get_config_service", return_value=service):
            frame_config.update_erispulse_config({"storage": {"backend": "postgres"}})
        frame_config._invalidate_merged_snapshot()
        paths = [call.args[0] for call in service.setConfig.call_args_list]
        assert "ErisPulse.storage.backend" in paths
        assert not any(path.startswith("ErisPulse.storage.postgres") for path in paths)


# ==================== 内置后端声明式配置解析 ====================


class TestBackendDeclarativeConfig:
    """内置三后端按 ConfigClass 解析配置段"""

    def test_load_backend_config_returns_declared_instance(self):
        assert isinstance(MySQLStorage._load_backend_config(MySQLStorage), MySQLConfig)
        assert isinstance(PostgresStorage._load_backend_config(PostgresStorage), PostgresConfig)
        assert isinstance(StorageManager._load_backend_config(StorageManager), SQLiteConfig)

    def test_backend_without_config_class_resolves_none(self):
        class _BareDialect(SQLDialect):
            name = "bare"

        class _BareStorage(SQLStorageBase):
            dialect = _BareDialect()

        assert _BareStorage._load_backend_config(_BareStorage) is None

    def test_mysql_connection_params_coerce_numeric_fields(self):
        cfg = MySQLConfig(port="3307", pool_min="2", pool_max="20")
        params = MySQLStorage._connection_params(cfg)
        assert (params["port"], params["pool_min"], params["pool_max"]) == (3307, 2, 20)
        assert params["charset"] == DEFAULT_STORAGE_MYSQL_CHARSET

    def test_postgres_connection_params_keys_follow_declaration(self):
        params = PostgresStorage._connection_params(PostgresConfig(port="5433"))
        assert params["port"] == 5433
        assert set(params) == BUILTIN_FIELDS["postgres"]

    def test_sqlite_resolve_pragmas_normalizes_case(self):
        cfg = SQLiteConfig(journal_mode=" delete ", synchronous_mode="full")
        assert SQLiteStorage._resolve_pragmas(cfg) == ("DELETE", "FULL")
        # SQLite 完整取值域均被接受
        cfg = SQLiteConfig(journal_mode="persist", synchronous_mode="extra")
        assert SQLiteStorage._resolve_pragmas(cfg) == ("PERSIST", "EXTRA")

    def test_sqlite_invalid_pragma_falls_back_with_warning(self):
        with patch.object(sqlite_module, "logger") as logger:
            result = SQLiteStorage._resolve_pragmas(SQLiteConfig(journal_mode="nope", synchronous_mode="NORMAL"))
        assert result == (SQLITE_DEFAULT_JOURNAL_MODE, "NORMAL")
        logger.warning.assert_called_once()
        # 告警指明具体配置项
        assert "journal_mode" in logger.warning.call_args.args[0]

    @pytest.fixture
    def sqlite_manager(self, tmp_path):
        StorageManager._instance = None
        manager = StorageManager.__new__(StorageManager)
        manager.db_path = str(tmp_path / "pragma.db")
        manager._init_db()
        manager._initialized = True
        yield manager
        StorageManager._instance = None

    def test_sqlite_pragmas_applied_per_connection(self, sqlite_manager):
        """新建连接按配置值应用 journal_mode / synchronous_mode（真实 SQLite 回读）"""

        async def _probe():
            conn = await sqlite_manager._create_loop_resource()
            try:
                values = []
                for pragma in ("journal_mode", "synchronous"):
                    row = await (await conn.execute(f"PRAGMA {pragma}")).fetchone()
                    values.append(row[0])
                return values
            finally:
                await conn.close()

        sqlite_manager._journal_mode = "WAL"
        sqlite_manager._synchronous_mode = "FULL"
        assert sqlite_manager._bridge_run(_probe()) == ["wal", 2]

    def test_sqlite_pragma_change_triggers_restart_warning(self, sqlite_manager, monkeypatch):
        runtime_module = importlib.import_module("ErisPulse.runtime")
        storage_section = {"backend": "sqlite", "sqlite": {"journal_mode": "DELETE", "synchronous_mode": "FULL"}}
        monkeypatch.setattr(runtime_module, "get_storage_config", lambda: storage_section)
        assert sqlite_manager._check_pragma_changed() is not None
        assert (sqlite_manager._journal_mode, sqlite_manager._synchronous_mode) == ("DELETE", "FULL")
        assert sqlite_manager._check_pragma_changed() is None


# ==================== TOML 模板字段描述语言解析 ====================


@dataclass
class _RenderNested(BaseConfig):
    label: str = field(
        default="n",
        metadata={"description": {"i18n": "test.storage_registry.nested", "default": "嵌套默认"}},
    )


@dataclass
class _RenderConfig(BaseConfig):
    name: str = field(
        default="x",
        metadata={"description": {"i18n": "test.storage_registry.name", "default": "默认文案"}},
    )
    nested: _RenderNested = field(default_factory=_RenderNested)
    items: "list[_RenderNested]" = field(default_factory=lambda: [_RenderNested()])


class TestTomlResolveI18n:
    """TOML 模板的字段描述语言解析（resolve_i18n）"""

    TRANSLATIONS = {
        "zh-CN": {
            "test.storage_registry.name": "中文名称",
            "test.storage_registry.nested": "中文嵌套",
        },
        "en": {
            "test.storage_registry.name": "English name",
            "test.storage_registry.nested": "English nested",
        },
    }

    @pytest.fixture(autouse=True)
    def _register_test_translations(self):
        for lang, table in self.TRANSLATIONS.items():
            i18n.register(lang, table, domain="test_storage_registry")
        yield
        i18n.unregister_domain("test_storage_registry")

    def test_default_uses_fallback_text(self):
        body = dataclass_to_toml_with_comments(_RenderConfig)
        assert "# 默认文案" in body
        assert "# 嵌套默认" in body

    @pytest.mark.parametrize("lang", ["zh-CN", "en"])
    def test_resolve_i18n_follows_current_language(self, lang):
        i18n.set_language(lang, persist=False)
        body = dataclass_to_toml_with_comments(_RenderConfig, resolve_i18n=True)
        table = self.TRANSLATIONS[lang]
        assert f"# {table['test.storage_registry.name']}" in body
        assert "# 默认文案" not in body
        # 嵌套子表与表数组块同样解析
        assert f"# {table['test.storage_registry.nested']}" in body

    def test_resolve_i18n_unregistered_key_falls_back_to_default(self):
        @dataclass
        class _Unregistered(BaseConfig):
            key: str = field(
                default="k",
                metadata={"description": {"i18n": "test.storage_registry.missing", "default": "兜底文案"}},
            )

        assert "# 兜底文案" in dataclass_to_toml_with_comments(_Unregistered, resolve_i18n=True)


# ==================== config.full.example 后端段 ====================


class TestFullExampleStorageSections:
    """config.full.example 的存储后端段由注册表声明渲染"""

    def test_storage_sections_rendered_from_declarations(self):
        text = example_config.render_full_example()
        storage = _loads_toml(text)["ErisPulse"]["storage"]
        assert storage["sqlite"] == {
            "journal_mode": "WAL",
            "synchronous_mode": "NORMAL",
            "busy_timeout": SQLITE_BUSY_TIMEOUT_MS,
        }
        assert storage["mysql"]["charset"] == DEFAULT_STORAGE_MYSQL_CHARSET
        assert storage["mysql"]["pool_min"] == DEFAULT_STORAGE_MYSQL_POOL_MIN
        assert storage["mysql"]["pool_max"] == DEFAULT_STORAGE_MYSQL_POOL_MAX
        assert storage["postgres"]["pool_max"] == DEFAULT_STORAGE_PG_POOL_MAX
        # 框架默认后端排最前
        headers = [line for line in text.splitlines() if line.startswith("[ErisPulse.storage.")]
        assert headers[0] == "[ErisPulse.storage.sqlite]"
        assert set(headers) == {f"[ErisPulse.storage.{name}]" for name in BUILTIN_FIELDS}

    def test_external_backend_section_rendered(self, ext_backend):
        text = example_config.render_full_example()
        assert "[ErisPulse.storage.extdb]" in text
        ext = _loads_toml(text)["ErisPulse"]["storage"]["extdb"]
        assert ext == {"dsn": "ext://localhost", "pool_max": 4}

    def test_field_comments_follow_language(self):
        """字段注释按当前语言解析"""
        i18n.set_language("en", persist=False)
        text = example_config.render_full_example(st=ScaffoldText(lang="en"))
        assert "# MySQL host" in text
        assert "[ErisPulse.storage.sqlite]" in text
