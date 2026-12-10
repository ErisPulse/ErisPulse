"""
ErisPulse 存储管理模块

提供键值存储、通用 SQL 链式查询和事务支持，用于管理框架运行时数据。
内置 sqlite 异步原生后端（aiosqlite，项目目录 config/config.db，默认）；
mysql / postgres 由独立官方后端包提供（ErisPulse-Storage-MySQL /
ErisPulse-Storage-Postgres，兼容入口 ``pip install ErisPulse[mysql]`` /
``ErisPulse[postgres]``），配置取值不变：
``ErisPulse.storage.backend`` 选后端，连接参数见 ``ErisPulse.storage.<后端名>``。

各后端 API 完全一致，切换后端无需修改调用代码。

后端可插拔：外部包经 entry-points 组 ``erispulse.driver.storage`` 注册
（旧组 ``erispulse.storage.backends`` 兼容扫描）
（模块导入时调用 :func:`register_storage_backend`，声明自己的驱动依赖与
ConfigClass），``ErisPulse.storage.backend`` 填注册名即启用——报错指引、
线程桥接、配置默认值合并与表单渲染等行为整套继承。
mysql / postgres 连接失败时快速失败（冷却后自动重连），不影响框架运行。
后端包未安装时明确报错并附安装指引，不静默回落 sqlite。

{!--< tips >!--}
1. 支持JSON序列化存储复杂数据类型
2. 提供事务支持确保数据一致性
3. 提供链式调用风格的通用 SQL 查询构建器
{!--< /tips >!--}
"""

import importlib.metadata
from dataclasses import is_dataclass
from typing import Any

from ..Bases.config_schema import dataclass_to_defaults_dict, get_config_schema
from ..Bases.sql_base import (
    AlterTableBuilder,
    SQLDialect,
    SQLQueryBuilder,
    SQLStorageBase,
)
from ..Bases.storage import BaseStorage
from ..constants import (
    DEFAULT_STORAGE_BACKEND,
    STORAGE_LEGACY_ENTRY_POINT_GROUP,
)
from ..drivers import drivers
from ..i18n import i18n
from ..logger import logger
from .sqlite import SQLiteDialect, SQLiteStorage

# 后端别名（配置容错）
_BACKEND_ALIASES = {"postgresql": "postgres"}

# 后端注册表：统一驱动注册表 storage 类目视图（内置 sqlite + 外部包经 entry-points 注册）
_REGISTRY: "dict[str, type[SQLStorageBase]]" = drivers.category("storage")
_ENTRYPOINTS_LOADED = False
# 注册表版本号：每次注册自增。runtime.frame_config 的配置合并快照以它判定重建
_REGISTRY_REVISION = 0


def register_storage_backend(name: str, storage_cls: "type[SQLStorageBase]") -> None:
    """
    注册存储后端（可插拔机制）

    外部包在模块导入时调用本函数自注册；``ErisPulse.storage.backend`` 填
    注册名即启用，线程桥接（``_SUPPORTS_THREAD_BRIDGE``）、配置默认值合并与
    表单渲染（``ConfigClass``）、翻译键注册（``I18nClass``）等行为整套继承，
    声明方式与模块 / 适配器一致。驱动依赖由后端包自身的 ``pyproject.toml``
    声明、随包安装，方言以 ``driver_module`` 声明驱动导入名（缺失时报错并附
    安装指引）。注册名须与 ``storage_cls.dialect.name`` 一致：后端按方言名
    读取 ``ErisPulse.storage.<方言名>`` 配置节。

    ``I18nClass``（``BaseI18n`` 子类）声明的翻译键在注册时自动登记：
    未显式指定 ``key`` 的键取 ``core.storage.cfg.<注册名>.<属性名>`` 路径，
    i18n 域为 ``storage.<注册名>``。

    :param name: 后端注册名（配置 ``storage.backend`` 用）
    :param storage_cls: 存储类（SQLStorageBase 子类）
    :raises TypeError: ``ConfigClass`` 不是 dataclass，或其字段默认值无法求值时
    """
    global _REGISTRY_REVISION
    config_class = getattr(storage_cls, "ConfigClass", None)
    if config_class is not None:
        if not (isinstance(config_class, type) and is_dataclass(config_class)):
            raise TypeError(
                f"storage backend {name!r}: ConfigClass must be a dataclass, got {config_class!r}"
            )
        # 注册成功的后端保证声明可折叠为默认值（配置合并快照在无异常隔离的路径读取）
        try:
            dataclass_to_defaults_dict(config_class)
        except Exception as e:
            raise TypeError(
                f"storage backend {name!r}: ConfigClass defaults cannot be resolved: {e!r}"
            ) from e
    i18n_class = getattr(storage_cls, "I18nClass", None)
    if i18n_class is not None:
        key_prefix = f"core.storage.cfg.{name.lower()}."
        i18n_class.register(prefix=key_prefix, domain=f"storage.{name.lower()}")
    _REGISTRY[name.lower()] = storage_cls
    _REGISTRY_REVISION += 1


def get_registered_backends() -> "list[str]":
    """
    列出已注册的后端名（交互式配置/向导的枚举来源）

    :return: 后端名列表（含内置与外部注册）
    """
    _load_entrypoint_backends()
    return sorted(_REGISTRY)


def get_backend_config_class(name: str) -> "type | None":
    """
    获取指定后端声明的配置类（``ConfigClass``）

    :param name: 后端注册名（配置 ``storage.backend`` 的取值）
    :return: ``ConfigClass``（dataclass）；后端未注册或未声明时返回 ``None``

    :example:
    >>> from ErisPulse.Core.storage import get_backend_config_class
    >>> get_backend_config_class("sqlite").__name__
    'SQLiteConfig'
    """
    _load_entrypoint_backends()
    key = _BACKEND_ALIASES.get(str(name or "").strip().lower(), str(name or "").strip().lower())
    storage_cls = _REGISTRY.get(key)
    if storage_cls is None:
        return None
    return getattr(storage_cls, "ConfigClass", None)


def get_backend_schema(name: str) -> "dict | None":
    """
    获取指定后端的配置字段 schema（配置界面渲染来源）

    schema 由后端声明的 ``ConfigClass`` 生成（字段名 / 类型 / 控件 / 分组 /
    描述），Dashboard 与 CLI 据此渲染表单，无需各自维护字段清单。后端未
    注册或未声明 ``ConfigClass`` 时返回 ``None``。

    :param name: 后端注册名（配置 ``storage.backend`` 的取值）
    :return: 配置 schema，或 ``None``

    :example:
    >>> from ErisPulse.Core.storage import get_backend_schema
    >>> get_backend_schema("sqlite")["fields"]["busy_timeout"]["widget"]
    'number'
    """
    config_class = get_backend_config_class(name)
    if config_class is None:
        return None
    return get_config_schema(config_class)


def backend_config_defaults() -> "dict[str, dict]":
    """
    各已注册后端的配置字段默认值（框架配置默认值合并的来源）

    只读取注册表，不触发 entry-points 装载：调用方需要外部后端时先调用
    :func:`get_registered_backends`。

    :return: ``{后端名: {字段名: 默认值}}``（新字典，调用方可修改）；
        未声明 ``ConfigClass`` 的后端不出现
    """
    return {
        name: dataclass_to_defaults_dict(storage_cls.ConfigClass)
        for name, storage_cls in _REGISTRY.items()
        if getattr(storage_cls, "ConfigClass", None) is not None
    }


def _load_entrypoint_backends() -> None:
    """{!--< internal-use >!--} 经 DriverFinder 扫描驱动组与旧组并加载外部后端包（幂等）"""
    global _ENTRYPOINTS_LOADED
    if _ENTRYPOINTS_LOADED:
        return
    _ENTRYPOINTS_LOADED = True
    from ...finders.driver import DriverFinder

    for ep in DriverFinder("storage").find_all():
        try:
            ep.load()
        except Exception as e:
            logger.warning(
                i18n.t("core.storage.backend_plugin_failed", name=ep.name, error=e)
            )
    try:
        legacy = importlib.metadata.entry_points(group=STORAGE_LEGACY_ENTRY_POINT_GROUP)
    except Exception:
        legacy = []
    for ep in legacy:
        try:
            ep.load()
        except Exception as e:
            logger.warning(
                i18n.t("core.storage.backend_plugin_failed", name=ep.name, error=e)
            )


# 内置 sqlite 后端注册
register_storage_backend("sqlite", SQLiteStorage)


def create_storage() -> SQLStorageBase:
    """
    根据配置创建存储后端实例

    读取 ``ErisPulse.storage.backend`` 配置项，从注册表实例化对应后端；
    创建前扫描 entry-points 装载外部后端包。驱动缺失时报错并附安装指引。

    :return: 存储后端实例
    :raises ValueError: 配置了未注册的后端名称时（附可用后端列表）

    :example:
    >>> storage = create_storage()
    """
    from ...runtime import get_storage_config

    _load_entrypoint_backends()

    backend = str(
        get_storage_config().get("backend", DEFAULT_STORAGE_BACKEND)
    ).lower()
    backend = _BACKEND_ALIASES.get(backend, backend)

    storage_cls = _REGISTRY.get(backend)
    if storage_cls is None:
        available = ", ".join(sorted(_REGISTRY))
        logger.error(
            i18n.t("core.storage.backend_unknown", backend=backend, available=available)
        )
        raise ValueError(
            i18n.t("core.storage.backend_unknown", backend=backend, available=available)
        )
    return storage_cls()


storage: SQLStorageBase = create_storage()

# 向后兼容别名：多后端重构前 SQLite 实现的原类名
StorageManager = SQLiteStorage

# mysql / postgres 旧导出符号：实现位于独立后端包，按需惰性 re-export
# 符号名 -> (包导入名, 后端注册名, 发行版名)
_LAZY_BACKEND_EXPORTS: dict[str, tuple[str, str, str]] = {
    "MySQLConfig": ("erispulse_storage_mysql", "mysql", "ErisPulse-Storage-MySQL"),
    "MySQLDialect": ("erispulse_storage_mysql", "mysql", "ErisPulse-Storage-MySQL"),
    "MySQLStorage": ("erispulse_storage_mysql", "mysql", "ErisPulse-Storage-MySQL"),
    "PostgresConfig": ("erispulse_storage_postgres", "postgres", "ErisPulse-Storage-Postgres"),
    "PostgresDialect": ("erispulse_storage_postgres", "postgres", "ErisPulse-Storage-Postgres"),
    "PostgresStorage": ("erispulse_storage_postgres", "postgres", "ErisPulse-Storage-Postgres"),
}


def __getattr__(name: str) -> Any:
    """{!--< internal-use >!--} mysql / postgres 旧符号的惰性 re-export（独立包未安装时抛带安装指引的 ImportError）"""
    target = _LAZY_BACKEND_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, backend, package = target
    try:
        module = importlib.import_module(module_name)
    except ImportError as e:
        raise ImportError(
            i18n.t(
                "core.storage.backend_package_missing",
                backend=backend,
                package=package,
                extra=backend,
            )
        ) from e
    return getattr(module, name)


__all__ = [
    "AlterTableBuilder",
    "BaseStorage",
    "MySQLConfig",
    "MySQLDialect",
    "MySQLStorage",
    "PostgresConfig",
    "PostgresDialect",
    "PostgresStorage",
    "SQLDialect",
    "SQLQueryBuilder",
    "SQLStorageBase",
    "SQLiteDialect",
    "SQLiteStorage",
    "StorageManager",
    "backend_config_defaults",
    "create_storage",
    "get_backend_config_class",
    "get_backend_schema",
    "get_registered_backends",
    "register_storage_backend",
    "storage",
]
