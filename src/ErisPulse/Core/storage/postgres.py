"""
ErisPulse PostgreSQL 存储后端（asyncpg 异步原生实现）

通过 ``ErisPulse.storage.backend = "postgres"``（或 "postgresql"）启用，
连接参数来自 ``ErisPulse.storage.postgres`` 配置节。需安装可选依赖：
``pip install ErisPulse[postgres]``

{!--< tips >!--}
1. 连接池按事件循环惰性创建（同步桥接循环与用户异步循环各自独立）
2. 事务使用 ``conn.transaction()`` 句柄管理（asyncpg 推荐方式）
{!--< /tips >!--}
"""

import re
from dataclasses import dataclass, field
from typing import Any

from ..Bases.config_schema import BaseConfig
from ..Bases.errors import StorageUnreachableError
from ..Bases.i18n_schema import BaseI18n, I18nKey
from ..Bases.sql_base import SQLDialect, SQLStorageBase, _SingletonMixin
from ..constants import (
    DEFAULT_STORAGE_PG_DATABASE,
    DEFAULT_STORAGE_PG_HOST,
    DEFAULT_STORAGE_PG_PASSWORD,
    DEFAULT_STORAGE_PG_POOL_MAX,
    DEFAULT_STORAGE_PG_POOL_MIN,
    DEFAULT_STORAGE_PG_PORT,
    DEFAULT_STORAGE_PG_USER,
)
from ..i18n import i18n
from ..logger import logger

__all__ = ["PostgresConfig", "PostgresDialect", "PostgresStorage"]


class PostgresDialect(SQLDialect):
    """PostgreSQL 方言实现"""

    name = "postgres"
    extra_name = "postgres"
    driver_module = "asyncpg"

    key_column_type = "TEXT"
    value_column_type = "TEXT"

    def translate_sql(self, sql: str) -> str:
        """{!--< internal-use >!--} ``?`` → ``$1..$n``（asyncpg 序号参数风格）"""
        counter = 0

        def _replace(_match: re.Match[str]) -> str:
            nonlocal counter
            counter += 1
            return f"${counter}"

        return re.sub(r"\?", _replace, sql)

    def upsert_kv_sql(self, table: str, key_col: str, value_col: str) -> str:
        """{!--< internal-use >!--} ON CONFLICT DO UPDATE 形式的 UPSERT"""
        return (
            f"INSERT INTO {table} ({key_col}, {value_col}) VALUES (?, ?) "
            f"ON CONFLICT ({key_col}) DO UPDATE SET {value_col} = EXCLUDED.{value_col}"
        )

    def table_columns_sql(self, table_name: str) -> tuple[str, list[str]]:
        """{!--< internal-use >!--} information_schema 列举表现有列名"""
        return (
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = ?",
            [table_name],
        )

    def has_table_sql(self, table_name: str) -> tuple[str, list[str]]:
        """{!--< internal-use >!--} information_schema 查询当前 schema"""
        return (
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = current_schema() AND table_name = ?",
            [table_name],
        )

    def has_index_sql(self, table: str, index: str) -> tuple[str, list[str]]:
        """{!--< internal-use >!--} pg_indexes 查询当前 schema"""
        return (
            "SELECT indexname FROM pg_indexes "
            "WHERE schemaname = current_schema() AND tablename = ? AND indexname = ?",
            [table, index],
        )

    def autoincrement_column(self, base_type: str) -> str:
        """{!--< internal-use >!--} ``SERIAL/BIGSERIAL PRIMARY KEY``"""
        base = "BIGSERIAL" if base_type.upper().startswith("BIG") else "SERIAL"
        return f"{base} PRIMARY KEY"
    def last_insert_id_sql(self) -> str:
        """{!--< internal-use >!--} 连接级 lastval()"""
        return "SELECT lastval()"

    _type_map: dict[str, str] = {
        "DOUBLE": "DOUBLE PRECISION",
        "CLOB": "TEXT",
        "NCLOB": "TEXT",
        "NVARCHAR": "VARCHAR",
        "NCHAR": "CHAR",
        "TINYINT": "SMALLINT",
        "DATETIME": "TIMESTAMP",
        "LONGTEXT": "TEXT",
        "MEDIUMTEXT": "TEXT",
    }

    def is_missing_table_error(self, exc: BaseException) -> bool:
        """{!--< internal-use >!--} asyncpg UndefinedTableError（按类名判定，避免强依赖驱动）"""
        return type(exc).__name__ == "UndefinedTableError"


@dataclass
class PostgresConfig(BaseConfig):
    """
    PostgreSQL 连接参数（声明式）

    配置节 ``[ErisPulse.storage.postgres]``；字段即表单，Dashboard / CLI
    按本类渲染，框架按本类合并默认值。
    """

    host: str = field(
        default=DEFAULT_STORAGE_PG_HOST,
        metadata={
            "description": {"i18n": "core.storage.cfg.postgres.host", "default": "PostgreSQL 主机地址"},
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
    port: int = field(
        default=DEFAULT_STORAGE_PG_PORT,
        metadata={
            "description": {"i18n": "core.storage.cfg.postgres.port", "default": "PostgreSQL 端口"},
            "ui": {"widget": "number", "group": "connection", "order": 2, "min": 1, "max": 65535},
        },
    )
    user: str = field(
        default=DEFAULT_STORAGE_PG_USER,
        metadata={
            "description": {"i18n": "core.storage.cfg.postgres.user", "default": "PostgreSQL 用户名"},
            "ui": {"widget": "text", "group": "connection", "order": 3},
        },
    )
    password: str = field(
        default=DEFAULT_STORAGE_PG_PASSWORD,
        metadata={
            "description": {"i18n": "core.storage.cfg.postgres.password", "default": "PostgreSQL 密码"},
            "secret": True,
            "ui": {"widget": "password", "group": "connection", "order": 4},
        },
    )
    database: str = field(
        default=DEFAULT_STORAGE_PG_DATABASE,
        metadata={
            "description": {"i18n": "core.storage.cfg.postgres.database", "default": "PostgreSQL 数据库名"},
            "ui": {"widget": "text", "group": "connection", "order": 5},
        },
    )
    pool_min: int = field(
        default=DEFAULT_STORAGE_PG_POOL_MIN,
        metadata={
            "description": {"i18n": "core.storage.cfg.postgres.pool_min", "default": "连接池最小连接数"},
            "ui": {"widget": "number", "group": "pool", "order": 6, "min": 0},
        },
    )
    pool_max: int = field(
        default=DEFAULT_STORAGE_PG_POOL_MAX,
        metadata={
            "description": {"i18n": "core.storage.cfg.postgres.pool_max", "default": "连接池最大连接数"},
            "ui": {"widget": "number", "group": "pool", "order": 7, "min": 1},
        },
    )


class PostgresStorage(_SingletonMixin, SQLStorageBase):
    # 服务端 MVCC（真并发连接）：sync-in-async 调用走有界线程池而非单桥接循环
    _SUPPORTS_THREAD_BRIDGE = True
    """
    PostgreSQL 存储管理器（asyncpg 异步原生实现）

    单例模式实现，接口与 SQLite / MySQL 后端完全一致，可通过
    ``ErisPulse.storage.backend`` 配置项无感切换。

    {!--< tips >!--}
    1. 连接参数见 ``ErisPulse.storage.postgres`` 配置节
    2. 缺少驱动时提示安装 ``pip install ErisPulse[postgres]``
    {!--< /tips >!--}
    """

    dialect: SQLDialect = PostgresDialect()
    KV_TABLE_NAME = "config"
    ConfigClass = PostgresConfig

    class I18nClass(BaseI18n):
        """PostgreSQL 后端配置项描述（``core.storage.cfg.postgres.*``，属性名即字段名）"""

        host = I18nKey(
            default="PostgreSQL 主机地址",
            zh_CN="PostgreSQL 主机地址",
            zh_TW="PostgreSQL 主機位址",
            en="PostgreSQL host",
            ja="PostgreSQL ホスト",
            ru="Хост PostgreSQL",
        )
        port = I18nKey(
            default="PostgreSQL 端口",
            zh_CN="PostgreSQL 端口",
            zh_TW="PostgreSQL 連接埠",
            en="PostgreSQL port",
            ja="PostgreSQL ポート",
            ru="Порт PostgreSQL",
        )
        user = I18nKey(
            default="PostgreSQL 用户名",
            zh_CN="PostgreSQL 用户名",
            zh_TW="PostgreSQL 使用者名稱",
            en="PostgreSQL user",
            ja="PostgreSQL ユーザー名",
            ru="Пользователь PostgreSQL",
        )
        password = I18nKey(
            default="PostgreSQL 密码",
            zh_CN="PostgreSQL 密码",
            zh_TW="PostgreSQL 密碼",
            en="PostgreSQL password",
            ja="PostgreSQL パスワード",
            ru="Пароль PostgreSQL",
        )
        database = I18nKey(
            default="PostgreSQL 数据库名",
            zh_CN="PostgreSQL 数据库名",
            zh_TW="PostgreSQL 資料庫名稱",
            en="PostgreSQL database name",
            ja="PostgreSQL データベース名",
            ru="Имя базы данных PostgreSQL",
        )
        pool_min = I18nKey(
            default="连接池最小连接数",
            zh_CN="连接池最小连接数",
            zh_TW="連線池最小連線數",
            en="Connection pool minimum size",
            ja="接続プールの最小接続数",
            ru="Минимальный размер пула соединений",
        )
        pool_max = I18nKey(
            default="连接池最大连接数",
            zh_CN="连接池最大连接数",
            zh_TW="連線池最大連線數",
            en="Connection pool maximum size",
            ja="接続プールの最大接続数",
            ru="Максимальный размер пула соединений",
        )

    def __init__(self) -> None:
        if getattr(self, "_initialized", False):
            return
        super().__init__()

        self._pg_config = self._connection_params(self._load_backend_config())
        # 事务连接 → 所属池映射：释放时归还原池（防池失效重建后 release 进新池）
        self._txn_conn_resource: dict[Any, Any] = {}

        logger.info(i18n.t("core.storage.backend_init", backend="postgres"))
        try:
            self._init_db()
        except StorageUnreachableError as e:
            # 数据库不可达：框架照常启动（存储未就绪，操作快速失败），
            # 冷却结束后自动重连；已由 _get_loop_resource 记录 WARNING
            logger.error(i18n.t("core.storage.init_db_error", error=e))
            return
        self._finish_init()
        # 连接参数无法运行时热切换，变更时告警需重启
        self._watch_storage_config(self._check_config_changed)

    @staticmethod
    def _connection_params(cfg: PostgresConfig) -> dict[str, Any]:
        """{!--< internal-use >!--} 由配置实例取建连参数（数值字段转 int）"""
        return {
            "host": cfg.host,
            "port": int(cfg.port),
            "user": cfg.user,
            "password": cfg.password,
            "database": cfg.database,
            "pool_min": int(cfg.pool_min),
            "pool_max": int(cfg.pool_max),
        }

    def _check_config_changed(self) -> str | None:
        """{!--< internal-use >!--} postgres 连接配置变更检查"""
        current = self._connection_params(self._load_backend_config())
        if current != self._pg_config:
            self._pg_config = current
            return i18n.t("core.config.restart_required", key="storage.postgres")
        return None

    def _init_db(self) -> None:
        """{!--< internal-use >!--} 初始化数据库（创建默认 config 键值表）"""
        try:
            self._bridge_run(self._init_kv_table())
        except Exception as e:
            logger.error(i18n.t("core.storage.init_db_error", error=e))
            raise

    # 驱动管理

    # 连接池管理

    async def _create_loop_resource(self) -> Any:
        """{!--< internal-use >!--} 当前事件循环的连接池"""
        asyncpg = self._require_driver()
        cfg = self._pg_config
        try:
            return await asyncpg.create_pool(
                host=cfg["host"],
                port=cfg["port"],
                user=cfg["user"],
                password=cfg["password"],
                database=cfg["database"],
                min_size=cfg["pool_min"],
                max_size=cfg["pool_max"],
            )
        except Exception as e:
            logger.error(
                i18n.t("core.storage.pool_init_failed", backend="postgres", error=e)
            )
            raise

    async def _destroy_loop_resource(self, resource: Any) -> None:
        """{!--< internal-use >!--} 优雅关闭连接池"""
        await resource.close()

    async def _acquire_resource_conn(self, resource: Any) -> Any:
        """{!--< internal-use >!--} 从池中获取连接"""
        return await resource.acquire()

    async def _release_resource_conn(self, resource: Any, conn: Any) -> None:
        """{!--< internal-use >!--} 归还连接到池"""
        await resource.release(conn)

    async def _open_txn_conn(self) -> Any:
        """{!--< internal-use >!--} 事务使用池内专用连接（获取与释放在同一事件循环上）"""
        resource = await self._get_loop_resource()
        conn = await resource.acquire()
        self._txn_conn_resource[conn] = resource
        return conn

    async def _close_txn_conn(self, conn: Any) -> None:
        """{!--< internal-use >!--} 归还事务专用连接到其所属池（不重解析当前池）"""
        resource = self._txn_conn_resource.pop(conn, None)
        if resource is not None:
            try:
                await resource.release(conn)
            except Exception:
                # 归还失败（连接状态未知）：直接丢弃，池侧按断连淘汰
                try:
                    await conn.close()
                except Exception as e:
                    logger.debug(
                        i18n.t("core.storage.txn_conn_release_failed", error=e)
                    )
            return
        try:
            await conn.close()
        except Exception as e:
            logger.debug(i18n.t("core.storage.txn_conn_release_failed", error=e))

    # 事务控制（asyncpg 推荐使用 transaction() 句柄）

    async def _begin_txn(self, conn: Any) -> Any:
        """{!--< internal-use >!--} 开启事务，返回 transaction 句柄"""
        logger.trace(i18n.t("core.storage.transaction_begin"))
        tx = conn.transaction()
        await tx.start()
        return tx

    async def _commit_txn(self, conn: Any, handle: Any = None) -> None:
        """{!--< internal-use >!--} COMMIT"""
        logger.trace(i18n.t("core.storage.transaction_commit"))
        if handle is not None:
            await handle.commit()

    async def _rollback_txn(self, conn: Any, handle: Any = None) -> None:
        """{!--< internal-use >!--} ROLLBACK"""
        logger.trace(i18n.t("core.storage.transaction_rollback", error=""))
        if handle is not None:
            await handle.rollback()

    # 方言执行漏斗

    @staticmethod
    def _sanitize_params(params: Any) -> Any:
        """
        {!--< internal-use >!--}
        剥离字符串参数中的 NUL 字节（0x00）

        PostgreSQL 的 text/varchar 不接受 0x00，收到即整条语句报
        ``invalid byte sequence for encoding "UTF8": 0x00``；而同一条消息
        写入 sqlite / mysql 正常。协议侧透传的原始内容（如个别平台的二进制
        残片）可能带 NUL，在进入驱动前统一剥除，避免整行业务数据写失败。

        :param params: 参数列表，或 ``dml_multi`` 的参数行列表
        :return: 清理后的参数（无 NUL 时原对象返回，避免多余分配）
        """
        if not params:
            return params

        def clean(value: Any) -> Any:
            if isinstance(value, str) and "\x00" in value:
                return value.replace("\x00", "")
            return value

        if isinstance(params, (list, tuple)):
            if params and isinstance(params[0], (list, tuple)):
                # 保留行容器类型（dml_multi 实参为 tuple 行）
                return [type(row)(clean(item) for item in row) for row in params]
            return [clean(item) for item in params]
        return params

    async def _exec_query_on(self, kind: str, sql: str, params: Any, conn: Any) -> Any:
        """
        {!--< internal-use >!--}
        PostgreSQL 执行漏斗

        :param kind: "select" / "one" / "count" / "dml" / "dml_multi"
        :return: select/one 返回 (行, 列名列表或None)；其余返回受影响行数
        """
        sql = self.dialect.translate_sql(sql)
        params = self._sanitize_params(params)

        if kind == "dml_multi":
            await conn.executemany(sql, params)
            return len(params)

        if kind == "select":
            records = await conn.fetch(sql, *params)
            rows = [tuple(record.values()) for record in records]
            columns = list(records[0].keys()) if records else None
            return rows, columns

        if kind == "one":
            record = await conn.fetchrow(sql, *params)
            if record is None:
                return None, None
            return tuple(record.values()), list(record.keys())

        if kind == "count":
            record = await conn.fetchrow(sql, *params)
            return record[0] if record else 0

        # dml：asyncpg execute 返回状态串（如 "UPDATE 3" / "CREATE TABLE"）
        status = await conn.execute(sql, *params)
        try:
            return int(status.rsplit(" ", 1)[-1])
        except (ValueError, AttributeError):
            return 0
