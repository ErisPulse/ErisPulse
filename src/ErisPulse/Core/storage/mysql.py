"""
ErisPulse MySQL 存储后端（aiomysql 异步原生实现）

通过 ``ErisPulse.storage.backend = "mysql"`` 启用，连接参数来自
``ErisPulse.storage.mysql`` 配置节。需安装可选依赖：
``pip install ErisPulse[mysql]``

{!--< tips >!--}
1. 连接池按事件循环惰性创建（同步桥接循环与用户异步循环各自独立）
2. 池连接 autocommit 模式；事务使用池内专用连接（BEGIN/COMMIT/ROLLBACK）
{!--< /tips >!--}
"""

import warnings
from dataclasses import dataclass, field
from typing import Any

from ..Bases.config_schema import BaseConfig
from ..Bases.errors import StorageUnreachableError
from ..Bases.i18n_schema import BaseI18n, I18nKey
from ..Bases.sql_base import SQLDialect, SQLStorageBase, _SingletonMixin
from ..constants import (
    DEFAULT_STORAGE_MYSQL_CHARSET,
    DEFAULT_STORAGE_MYSQL_DATABASE,
    DEFAULT_STORAGE_MYSQL_HOST,
    DEFAULT_STORAGE_MYSQL_PASSWORD,
    DEFAULT_STORAGE_MYSQL_POOL_MAX,
    DEFAULT_STORAGE_MYSQL_POOL_MIN,
    DEFAULT_STORAGE_MYSQL_PORT,
    DEFAULT_STORAGE_MYSQL_USER,
)
from ..i18n import i18n
from ..logger import logger

__all__ = ["MySQLConfig", "MySQLDialect", "MySQLStorage"]


class MySQLDialect(SQLDialect):
    """MySQL 方言实现"""

    name = "mysql"
    extra_name = "mysql"
    driver_module = "aiomysql"

    key_column_type = "VARCHAR(255)"
    value_column_type = "LONGTEXT"

    def translate_sql(self, sql: str) -> str:
        """{!--< internal-use >!--} ``?`` → ``%s``（PyMySQL 参数风格）"""
        return sql.replace("?", "%s")

    def quote(self, name: str) -> str:
        """{!--< internal-use >!--} 反引号引用（``key`` 为 MySQL 保留字，必须引用）"""
        return f"`{name}`"

    def upsert_kv_sql(self, table: str, key_col: str, value_col: str) -> str:
        """{!--< internal-use >!--} ON DUPLICATE KEY UPDATE 形式的 UPSERT"""
        return (
            f"INSERT INTO {table} ({key_col}, {value_col}) VALUES (?, ?) "
            f"ON DUPLICATE KEY UPDATE {value_col} = VALUES({value_col})"
        )

    def table_columns_sql(self, table_name: str) -> tuple[str, list[str]]:
        """{!--< internal-use >!--} information_schema 列举表现有列名"""
        return (
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = ?",
            [table_name],
        )

    def has_table_sql(self, table_name: str) -> tuple[str, list[str]]:
        """{!--< internal-use >!--} information_schema 查询当前数据库"""
        return (
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name = ?",
            [table_name],
        )

    def create_index_sql(self, table: str, index: str, column: str) -> str:
        """{!--< internal-use >!--} 裸 CREATE INDEX（MySQL 不支持 IF NOT EXISTS，幂等由 has_index_sql 预检承接）"""
        return f"CREATE INDEX {self.quote(index)} ON {self.quote(table)} ({self.quote(column)})"

    def has_index_sql(self, table: str, index: str) -> tuple[str, list[str]]:
        """{!--< internal-use >!--} information_schema 索引查询当前数据库"""
        return (
            "SELECT index_name FROM information_schema.statistics "
            "WHERE table_schema = DATABASE() AND table_name = ? AND index_name = ?",
            [table, index],
        )

    def autoincrement_column(self, base_type: str) -> str:
        """{!--< internal-use >!--} ``INT/BIGINT AUTO_INCREMENT PRIMARY KEY``"""
        base = "INT" if base_type.upper() in ("INTEGER", "INT") else base_type.upper()
        return f"{base} AUTO_INCREMENT PRIMARY KEY"
    def last_insert_id_sql(self) -> str:
        """{!--< internal-use >!--} 连接级 LAST_INSERT_ID()"""
        return "SELECT LAST_INSERT_ID()"

    _type_map: dict[str, str] = {
        "CLOB": "LONGTEXT",
        "NCLOB": "LONGTEXT",
    }

    def is_missing_table_error(self, exc: BaseException) -> bool:
        """{!--< internal-use >!--} MySQL 错误码 1146: ER_NO_SUCH_TABLE"""
        args = getattr(exc, "args", ())
        return bool(args) and args[0] == 1146


@dataclass
class MySQLConfig(BaseConfig):
    """
    MySQL 连接参数（声明式）

    配置节 ``[ErisPulse.storage.mysql]``；字段即表单，Dashboard / CLI
    按本类渲染，框架按本类合并默认值。
    """

    host: str = field(
        default=DEFAULT_STORAGE_MYSQL_HOST,
        metadata={
            "description": {"i18n": "core.storage.cfg.mysql.host", "default": "MySQL 主机地址"},
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
    port: int = field(
        default=DEFAULT_STORAGE_MYSQL_PORT,
        metadata={
            "description": {"i18n": "core.storage.cfg.mysql.port", "default": "MySQL 端口"},
            "ui": {"widget": "number", "group": "connection", "order": 2, "min": 1, "max": 65535},
        },
    )
    user: str = field(
        default=DEFAULT_STORAGE_MYSQL_USER,
        metadata={
            "description": {"i18n": "core.storage.cfg.mysql.user", "default": "MySQL 用户名"},
            "ui": {"widget": "text", "group": "connection", "order": 3},
        },
    )
    password: str = field(
        default=DEFAULT_STORAGE_MYSQL_PASSWORD,
        metadata={
            "description": {"i18n": "core.storage.cfg.mysql.password", "default": "MySQL 密码"},
            "secret": True,
            "ui": {"widget": "password", "group": "connection", "order": 4},
        },
    )
    database: str = field(
        default=DEFAULT_STORAGE_MYSQL_DATABASE,
        metadata={
            "description": {"i18n": "core.storage.cfg.mysql.database", "default": "MySQL 数据库名"},
            "ui": {"widget": "text", "group": "connection", "order": 5},
        },
    )
    charset: str = field(
        default=DEFAULT_STORAGE_MYSQL_CHARSET,
        metadata={
            "description": {"i18n": "core.storage.cfg.mysql.charset", "default": "MySQL 连接字符集（如 utf8mb4）"},
            "ui": {"widget": "text", "group": "connection", "order": 6},
        },
    )
    pool_min: int = field(
        default=DEFAULT_STORAGE_MYSQL_POOL_MIN,
        metadata={
            "description": {"i18n": "core.storage.cfg.mysql.pool_min", "default": "连接池最小连接数"},
            "ui": {"widget": "number", "group": "pool", "order": 7, "min": 0},
        },
    )
    pool_max: int = field(
        default=DEFAULT_STORAGE_MYSQL_POOL_MAX,
        metadata={
            "description": {"i18n": "core.storage.cfg.mysql.pool_max", "default": "连接池最大连接数"},
            "ui": {"widget": "number", "group": "pool", "order": 8, "min": 1},
        },
    )


class MySQLStorage(_SingletonMixin, SQLStorageBase):
    # 服务端 MVCC（真并发连接）：sync-in-async 调用走有界线程池而非单桥接循环
    _SUPPORTS_THREAD_BRIDGE = True
    """
    MySQL 存储管理器（aiomysql 异步原生实现）

    单例模式实现，接口与 SQLite 后端完全一致，可通过
    ``ErisPulse.storage.backend`` 配置项无感切换。

    {!--< tips >!--}
    1. 连接参数见 ``ErisPulse.storage.mysql`` 配置节
    2. 缺少驱动时提示安装 ``pip install ErisPulse[mysql]``
    {!--< /tips >!--}
    """

    dialect: SQLDialect = MySQLDialect()
    KV_TABLE_NAME = "config"
    ConfigClass = MySQLConfig

    class I18nClass(BaseI18n):
        """MySQL 后端配置项描述（``core.storage.cfg.mysql.*``，属性名即字段名）"""

        host = I18nKey(
            default="MySQL 主机地址",
            zh_CN="MySQL 主机地址",
            zh_TW="MySQL 主機位址",
            en="MySQL host",
            ja="MySQL ホスト",
            ru="Хост MySQL",
        )
        port = I18nKey(
            default="MySQL 端口",
            zh_CN="MySQL 端口",
            zh_TW="MySQL 連接埠",
            en="MySQL port",
            ja="MySQL ポート",
            ru="Порт MySQL",
        )
        user = I18nKey(
            default="MySQL 用户名",
            zh_CN="MySQL 用户名",
            zh_TW="MySQL 使用者名稱",
            en="MySQL user",
            ja="MySQL ユーザー名",
            ru="Пользователь MySQL",
        )
        password = I18nKey(
            default="MySQL 密码",
            zh_CN="MySQL 密码",
            zh_TW="MySQL 密碼",
            en="MySQL password",
            ja="MySQL パスワード",
            ru="Пароль MySQL",
        )
        database = I18nKey(
            default="MySQL 数据库名",
            zh_CN="MySQL 数据库名",
            zh_TW="MySQL 資料庫名稱",
            en="MySQL database name",
            ja="MySQL データベース名",
            ru="Имя базы данных MySQL",
        )
        charset = I18nKey(
            default="MySQL 连接字符集（如 utf8mb4）",
            zh_CN="MySQL 连接字符集（如 utf8mb4）",
            zh_TW="MySQL 連線字元集（如 utf8mb4）",
            en="MySQL connection charset (e.g. utf8mb4)",
            ja="MySQL 接続文字セット（例: utf8mb4）",
            ru="Кодировка соединения MySQL (например, utf8mb4)",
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

        self._mysql_config = self._connection_params(self._load_backend_config())
        # 事务连接 → 所属池映射：释放时归还原池。池在事务期间可能因连接损坏
        # 被删除重建，重新解析"当前池"会把旧池连接塞进新池（脏连接）或在
        # 冷却期抛错掩盖原 commit/rollback 异常
        self._txn_conn_resource: dict[Any, Any] = {}

        logger.info(
            i18n.t("core.storage.backend_init", backend="mysql")
        )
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
    def _connection_params(cfg: MySQLConfig) -> dict[str, Any]:
        """{!--< internal-use >!--} 由配置实例取建连参数（数值字段转 int）"""
        return {
            "host": cfg.host,
            "port": int(cfg.port),
            "user": cfg.user,
            "password": cfg.password,
            "database": cfg.database,
            "charset": cfg.charset,
            "pool_min": int(cfg.pool_min),
            "pool_max": int(cfg.pool_max),
        }

    def _check_config_changed(self) -> str | None:
        """{!--< internal-use >!--} mysql 连接配置变更检查"""
        current = self._connection_params(self._load_backend_config())
        if current != self._mysql_config:
            self._mysql_config = current
            return i18n.t("core.config.restart_required", key="storage.mysql")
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
        """{!--< internal-use >!--} 当前事件循环的连接池（autocommit 模式）"""
        aiomysql = self._require_driver()
        cfg = self._mysql_config
        try:
            return await aiomysql.create_pool(
                host=cfg["host"],
                port=cfg["port"],
                user=cfg["user"],
                password=cfg["password"],
                db=cfg["database"],
                charset=cfg["charset"],
                minsize=cfg["pool_min"],
                maxsize=cfg["pool_max"],
                autocommit=True,
            )
        except Exception as e:
            logger.error(i18n.t("core.storage.pool_init_failed", backend="mysql", error=e))
            raise

    async def _destroy_loop_resource(self, resource: Any) -> None:
        """{!--< internal-use >!--} 优雅关闭连接池"""
        resource.close()
        await resource.wait_closed()

    async def _acquire_resource_conn(self, resource: Any) -> Any:
        """{!--< internal-use >!--} 从池中获取连接"""
        return await resource.acquire()

    async def _release_resource_conn(self, resource: Any, conn: Any) -> None:
        """{!--< internal-use >!--} 归还连接到池"""
        resource.release(conn)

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
                resource.release(conn)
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

    # 事务控制

    async def _begin_txn(self, conn: Any) -> None:
        """{!--< internal-use >!--} BEGIN"""
        logger.trace(i18n.t("core.storage.transaction_begin"))
        await conn.begin()

    async def _commit_txn(self, conn: Any, handle: Any = None) -> None:
        """{!--< internal-use >!--} COMMIT"""
        logger.trace(i18n.t("core.storage.transaction_commit"))
        await conn.commit()

    async def _rollback_txn(self, conn: Any, handle: Any = None) -> None:
        """{!--< internal-use >!--} ROLLBACK"""
        logger.trace(i18n.t("core.storage.transaction_rollback", error=""))
        await conn.rollback()

    # 方言执行漏斗

    async def _exec_query_on(self, kind: str, sql: str, params: Any, conn: Any) -> Any:
        """
        {!--< internal-use >!--}
        MySQL 执行漏斗

        :param kind: "select" / "one" / "count" / "dml" / "dml_multi"
        :return: select/one 返回 (行, 列名列表或None)；其余返回受影响行数
        """
        sql = self.dialect.translate_sql(sql)
        cursor = await conn.cursor()
        try:
            if kind == "dml_multi":
                await cursor.executemany(sql, params)
                return cursor.rowcount

            # CREATE/DROP TABLE IF EXISTS 命中已有表时服务器回 NOTE 级警告，
            # aiomysql 依 DB-API 转为 Python Warning——属预期幂等行为，抑制之
            head = sql.lstrip()[:12].upper()
            if head.startswith(("CREATE TABLE", "DROP TABLE")):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    await cursor.execute(sql, params or None)
            else:
                await cursor.execute(sql, params or None)

            if kind == "dml":
                return cursor.rowcount

            description = cursor.description
            columns = [col[0] for col in description] if description else None
            if kind == "count":
                row = await cursor.fetchone()
                return row[0] if row else 0
            if kind == "one":
                return await cursor.fetchone(), columns
            rows = await cursor.fetchall()
            return rows, columns
        finally:
            await cursor.close()
