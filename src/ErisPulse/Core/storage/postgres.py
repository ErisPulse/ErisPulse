"""
ErisPulse PostgreSQL 存储后端兼容垫片

实现位于独立包 ``ErisPulse-Storage-Postgres``（导入名 ``erispulse_storage_postgres``）；
本模块 re-export 其符号，保留 ``ErisPulse.Core.storage.postgres`` 旧导入路径。
独立包未安装时导入本模块抛 ImportError 并附安装指引。
"""

from ..i18n import i18n

try:
    from erispulse_storage_postgres import PostgresConfig, PostgresDialect, PostgresStorage
except ImportError as e:
    raise ImportError(
        i18n.t(
            "core.storage.backend_package_missing",
            backend="postgres",
            package="ErisPulse-Storage-Postgres",
            extra="postgres",
        )
    ) from e

__all__ = ["PostgresConfig", "PostgresDialect", "PostgresStorage"]
