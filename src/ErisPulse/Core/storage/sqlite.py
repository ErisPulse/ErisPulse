"""
ErisPulse SQLite 存储后端（aiosqlite 异步原生实现）

默认存储后端。数据库文件位于项目目录 ``config/config.db``；
启用 ``use_global_db`` 时使用包内全局数据库 ``data/config.db``。

{!--< tips >!--}
1. 非事务操作复用每事件循环的单个共享连接（autocommit 模式）
2. 事务使用专用连接（BEGIN/COMMIT/ROLLBACK），与共享连接互不干扰
3. 默认 WAL 日志模式 + NORMAL 同步级别 + busy_timeout（三项均可经
   ``ErisPulse.storage.sqlite`` 配置），支持多事件循环（如同步桥接循环）并发访问
{!--< /tips >!--}
"""

import sqlite3
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import aiosqlite

from ..Bases.config_schema import BaseConfig
from ..Bases.errors import StorageUnreachableError
from ..Bases.i18n_schema import BaseI18n, I18nKey
from ..Bases.sql_base import SQLDialect, SQLStorageBase, _SingletonMixin
from ..constants import (
    DEFAULT_USE_GLOBAL_DB,
    SQLITE_BUSY_TIMEOUT_MS,
    SQLITE_DEFAULT_JOURNAL_MODE,
    SQLITE_DEFAULT_SYNCHRONOUS_MODE,
    SQLITE_JOURNAL_MODES,
    SQLITE_SYNCHRONOUS_MODES,
)
from ..i18n import i18n
from ..logger import logger

__all__ = ["SQLiteConfig", "SQLiteDialect", "SQLiteStorage"]


class SQLiteDialect(SQLDialect):
    """SQLite 方言实现"""

    name = "sqlite"
    extra_name = "sqlite"
    # 驱动为零依赖内置 sqlite3（driver_module 为空，跳过安装路径）

    key_column_type = "TEXT"
    value_column_type = "TEXT"

    def autoincrement_column(self, base_type: str) -> str:
        """{!--< internal-use >!--} SQLite 原生支持 AUTOINCREMENT 后缀"""
        return f"{base_type} PRIMARY KEY AUTOINCREMENT"

    _type_map: dict[str, str] = {}

    def is_missing_table_error(self, exc: BaseException) -> bool:
        """{!--< internal-use >!--} sqlite3.OperationalError: no such table"""
        return isinstance(exc, sqlite3.OperationalError) and "no such table" in str(exc)

    def table_columns_sql(self, table_name: str) -> tuple[str, list[str]]:
        """{!--< internal-use >!--} PRAGMA 列举表现有列名（表名经标识符校验，直接内插）"""
        return f"PRAGMA table_info({table_name})", []


@dataclass
class SQLiteConfig(BaseConfig):
    """
    SQLite 后端参数（声明式）

    配置节 ``[ErisPulse.storage.sqlite]``。三项均为建连接时应用的 PRAGMA：
    改动对之后新建的连接生效，已打开的连接不随配置刷新。
    """

    journal_mode: str = field(
        default=SQLITE_DEFAULT_JOURNAL_MODE,
        metadata={
            "description": {
                "i18n": "core.storage.cfg.sqlite.journal_mode",
                "default": "日志模式（不区分大小写）。WAL 支持并发读写；DELETE / TRUNCATE / PERSIST 为回滚日志，读写互斥；MEMORY / OFF 在进程崩溃时可能损坏数据库",
            },
            "ui": {
                "widget": "select",
                "group": "connection",
                "order": 1,
                "options": list(SQLITE_JOURNAL_MODES),
            },
        },
    )
    synchronous_mode: str = field(
        default=SQLITE_DEFAULT_SYNCHRONOUS_MODE,
        metadata={
            "description": {
                "i18n": "core.storage.cfg.sqlite.synchronous_mode",
                "default": "同步级别（不区分大小写）。NORMAL 兼顾速度与安全；FULL / EXTRA 每次提交落盘，更安全但更慢；OFF 最快，断电可能损坏数据库",
            },
            "ui": {
                "widget": "select",
                "group": "connection",
                "order": 2,
                "options": list(SQLITE_SYNCHRONOUS_MODES),
            },
        },
    )
    busy_timeout: int = field(
        default=SQLITE_BUSY_TIMEOUT_MS,
        metadata={
            "description": {
                "i18n": "core.storage.cfg.sqlite.busy_timeout",
                "default": "写锁等待上限（毫秒，PRAGMA busy_timeout）",
            },
            "ui": {"widget": "number", "group": "connection", "order": 3, "min": 1},
        },
    )


class SQLiteStorage(_SingletonMixin, SQLStorageBase):
    """
    SQLite 存储管理器（aiosqlite 异步原生实现）

    单例模式实现，提供键值存储的增删改查、通用 SQL 链式查询和事务管理。

    支持两种数据库模式：
    1. 项目数据库（默认）：位于项目目录下的 config/config.db
    2. 全局数据库：位于包内的 data/config.db（``use_global_db`` 开启且文件存在时）

    {!--< tips >!--}
    1. 使用 get/set（或 aget/aset）方法操作键值存储项
    2. 使用 Table() 链式调用操作自定义表
    3. 使用 transaction/atransaction 上下文管理事务
    {!--< /tips >!--}
    """

    dialect: SQLDialect = SQLiteDialect()
    ConfigClass = SQLiteConfig

    class I18nClass(BaseI18n):
        """SQLite 后端翻译键：配置项描述（``core.storage.cfg.sqlite.*``）与运行时消息"""

        journal_mode = I18nKey(
            default="日志模式（不区分大小写）。WAL 支持并发读写；DELETE / TRUNCATE / PERSIST 为回滚日志，读写互斥；MEMORY / OFF 在进程崩溃时可能损坏数据库",
            zh_CN="日志模式（不区分大小写）。WAL 支持并发读写；DELETE / TRUNCATE / PERSIST 为回滚日志，读写互斥；MEMORY / OFF 在进程崩溃时可能损坏数据库",
            zh_TW="日誌模式（不區分大小寫）。WAL 支援並發讀寫；DELETE / TRUNCATE / PERSIST 為回滾日誌，讀寫互斥；MEMORY / OFF 在處理程序崩潰時可能損壞資料庫",
            en="Journal mode (case-insensitive). WAL allows concurrent reads and writes; DELETE / TRUNCATE / PERSIST use a rollback journal, so reads and writes exclude each other; MEMORY / OFF may corrupt the database if the process crashes",
            ja="ジャーナルモード（大文字小文字を区別しない）。WAL は読み書きの並行実行を許可。DELETE / TRUNCATE / PERSIST はロールバックジャーナルのため読み書きが排他。MEMORY / OFF はプロセスクラッシュ時にデータベースが破損する可能性あり",
            ru="Режим журнала (без учёта регистра). WAL допускает одновременные чтение и запись; DELETE / TRUNCATE / PERSIST используют журнал отката — чтение и запись исключают друг друга; MEMORY / OFF могут повредить базу данных при сбое процесса",
        )
        synchronous_mode = I18nKey(
            default="同步级别（不区分大小写）。NORMAL 兼顾速度与安全；FULL / EXTRA 每次提交落盘，更安全但更慢；OFF 最快，断电可能损坏数据库",
            zh_CN="同步级别（不区分大小写）。NORMAL 兼顾速度与安全；FULL / EXTRA 每次提交落盘，更安全但更慢；OFF 最快，断电可能损坏数据库",
            zh_TW="同步級別（不區分大小寫）。NORMAL 兼顧速度與安全；FULL / EXTRA 每次提交落盤，更安全但更慢；OFF 最快，斷電可能損壞資料庫",
            en="Synchronous level (case-insensitive). NORMAL balances speed and safety; FULL / EXTRA sync to disk on every commit, safer but slower; OFF is fastest but risks corruption on power loss",
            ja="同期レベル（大文字小文字を区別しない）。NORMAL は速度と安全性のバランス。FULL / EXTRA は毎コミットでディスクに同期し、より安全だが低速。OFF は最速ですが電源断で破損のリスクあり",
            ru="Уровень синхронизации (без учёта регистра). NORMAL — баланс скорости и надёжности; FULL / EXTRA записывают на диск при каждом коммите — надёжнее, но медленнее; OFF — быстрее всего, но есть риск повреждения при отключении питания",
        )
        busy_timeout = I18nKey(
            default="写锁等待上限（毫秒，PRAGMA busy_timeout）",
            zh_CN="写锁等待上限（毫秒，PRAGMA busy_timeout）",
            zh_TW="寫鎖等待上限（毫秒，PRAGMA busy_timeout）",
            en="Write-lock wait limit in milliseconds (PRAGMA busy_timeout)",
            ja="書き込みロック待機の上限（ミリ秒、PRAGMA busy_timeout）",
            ru="Предел ожидания блокировки записи в миллисекундах (PRAGMA busy_timeout)",
        )
        pragma_invalid = I18nKey(
            key="core.storage.pragma_invalid",
            default="storage.sqlite.{pragma} 配置值无效（{value}），已回退默认 {fallback}",
            zh_CN="storage.sqlite.{pragma} 配置值无效（{value}），已回退默认 {fallback}",
            zh_TW="storage.sqlite.{pragma} 配置值無效（{value}），已回退預設 {fallback}",
            en="Invalid storage.sqlite.{pragma} value ({value}), falling back to default {fallback}",
            ja="storage.sqlite.{pragma} の値が無効です（{value}）、既定値 {fallback} にフォールバックしました",
            ru="Недопустимое значение storage.sqlite.{pragma} ({value}), используется значение по умолчанию {fallback}",
        )
        busy_timeout_invalid = I18nKey(
            key="core.storage.busy_timeout_invalid",
            default="storage.sqlite.busy_timeout 配置无效（{value}），已回退默认 {fallback}ms",
            zh_CN="storage.sqlite.busy_timeout 配置无效（{value}），已回退默认 {fallback}ms",
            zh_TW="storage.sqlite.busy_timeout 配置無效（{value}），已回退預設 {fallback}ms",
            en="Invalid storage.sqlite.busy_timeout config ({value}), falling back to default {fallback}ms",
            ja="storage.sqlite.busy_timeout の設定が無効です（{value}）、既定値 {fallback}ms にフォールバックしました",
            ru="Недопустимое значение storage.sqlite.busy_timeout ({value}), используется значение по умолчанию {fallback}ms",
        )

    # 写锁等待上限（毫秒）——类属性为默认兜底（``__new__`` 绕过 ``__init__`` 的
    # 测试/派生路径无实例属性可用）；正常初始化时由
    # ``ErisPulse.storage.sqlite.busy_timeout`` 配置覆盖为实例属性
    _busy_timeout_ms: int = SQLITE_BUSY_TIMEOUT_MS
    # 日志模式与同步级别：同上，类属性兜底，初始化时按配置覆盖
    _journal_mode: str = SQLITE_DEFAULT_JOURNAL_MODE
    _synchronous_mode: str = SQLITE_DEFAULT_SYNCHRONOUS_MODE

    # 默认全局数据库放在包内的 data/config.db
    GLOBAL_DB_PATH = str(
        Path(__file__).resolve().parent.parent.parent / "data" / "config.db"
    )

    @staticmethod
    def _get_default_project_db_path() -> str:
        return str(Path.cwd() / "config" / "config.db")

    @property
    def DEFAULT_PROJECT_DB_PATH(self) -> str:
        return self._get_default_project_db_path()

    def __init__(self) -> None:
        # 避免重复初始化
        if getattr(self, "_initialized", False):
            return
        super().__init__()

        self._ensure_directories()

        # 根据配置决定使用哪个数据库
        from ...runtime import get_storage_config

        storage_config = get_storage_config()
        use_global_db = bool(storage_config.get("use_global_db", DEFAULT_USE_GLOBAL_DB))
        self._busy_timeout_ms = self._resolve_busy_timeout(storage_config)
        self._journal_mode, self._synchronous_mode = self._resolve_pragmas(self._load_backend_config())

        if use_global_db and Path(self.GLOBAL_DB_PATH).exists():
            self.db_path = self.GLOBAL_DB_PATH
        else:
            self.db_path = self.DEFAULT_PROJECT_DB_PATH

        logger.debug(i18n.t("core.storage.init_db", path=self.db_path))
        try:
            self._init_db()
        except StorageUnreachableError as e:
            # 数据库不可达（罕见）：框架照常启动（存储未就绪，操作快速失败）；
            # 已由 _get_loop_resource 记录 WARNING
            logger.error(i18n.t("core.storage.init_db_error", error=e))
            return

        self._last_use_global_db = use_global_db
        self._finish_init()
        # use_global_db 决定数据库文件路径，已打开的句柄无法运行时安全切换；
        # busy_timeout / journal_mode / synchronous_mode 应用于每连接 PRAGMA，已打开
        # 连接同样不随配置刷新；订阅配置变更，变化时告警需重启
        self._watch_storage_config(self._check_use_global_db_changed)
        self._watch_storage_config(self._check_busy_timeout_changed)
        self._watch_storage_config(self._check_pragma_changed)

    def _check_pragma_changed(self) -> str | None:
        """{!--< internal-use >!--} journal_mode / synchronous_mode 变更检查（新连接按新值应用）"""
        journal, sync = self._resolve_pragmas(self._load_backend_config())
        if journal == self._journal_mode and sync == self._synchronous_mode:
            return None
        self._journal_mode = journal
        self._synchronous_mode = sync
        return i18n.t("core.config.restart_required", key="storage.sqlite")

    def _check_use_global_db_changed(self) -> str | None:
        """{!--< internal-use >!--} use_global_db 配置变更检查"""
        from ...runtime import get_storage_config

        new_use_global = bool(
            get_storage_config().get("use_global_db", DEFAULT_USE_GLOBAL_DB)
        )
        if new_use_global != self._last_use_global_db:
            self._last_use_global_db = new_use_global
            return i18n.t("core.config.restart_required", key="storage.use_global_db")
        return None

    @staticmethod
    def _resolve_busy_timeout(storage_config: dict[str, Any]) -> int:
        """
        {!--< internal-use >!--}
        解析 busy_timeout 配置（``ErisPulse.storage.sqlite.busy_timeout``，毫秒）

        :param storage_config: ``ErisPulse.storage`` 配置节
        :return: 校验后的毫秒数（非法值回落默认并告警）
        """
        sqlite_config = storage_config.get("sqlite") or {}
        raw_busy = sqlite_config.get("busy_timeout", SQLITE_BUSY_TIMEOUT_MS)
        try:
            return max(1, int(raw_busy))
        except (TypeError, ValueError):
            logger.warning(
                i18n.t(
                    "core.storage.busy_timeout_invalid",
                    value=raw_busy,
                    fallback=str(SQLITE_BUSY_TIMEOUT_MS),
                )
            )
            return SQLITE_BUSY_TIMEOUT_MS

    @classmethod
    def _resolve_pragmas(cls, cfg: SQLiteConfig) -> tuple[str, str]:
        """
        {!--< internal-use >!--}
        由配置实例解析 (journal_mode, synchronous_mode)，非法值回落默认并告警

        :param cfg: 本后端的配置实例
        :return: 归一化（去空白、转大写）后的两个 PRAGMA 取值
        """
        return (
            cls._normalize_pragma("journal_mode", cfg.journal_mode, SQLITE_JOURNAL_MODES, SQLITE_DEFAULT_JOURNAL_MODE),
            cls._normalize_pragma(
                "synchronous_mode", cfg.synchronous_mode, SQLITE_SYNCHRONOUS_MODES, SQLITE_DEFAULT_SYNCHRONOUS_MODE
            ),
        )

    @staticmethod
    def _normalize_pragma(pragma: str, raw: Any, allowed: tuple[str, ...], fallback: str) -> str:
        """
        {!--< internal-use >!--}
        归一化单个 PRAGMA 取值（去空白、转大写；非法值回落默认并告警）

        :param pragma: 配置项名（``storage.sqlite`` 节内，告警定位用）
        :param raw: 配置原始值
        :param allowed: 合法取值域（大写）
        :param fallback: 非法时回落值
        :return: 合法取值
        """
        value = str(raw or "").strip().upper()
        if value in allowed:
            return value
        if value:
            logger.warning(
                i18n.t("core.storage.pragma_invalid", pragma=pragma, value=raw, fallback=fallback)
            )
        return fallback

    def _check_busy_timeout_changed(self) -> str | None:
        """{!--< internal-use >!--} busy_timeout 配置变更检查（新连接按新值应用，已打开连接需重启刷新）"""
        from ...runtime import get_storage_config

        new_busy = self._resolve_busy_timeout(get_storage_config())
        if new_busy != self._busy_timeout_ms:
            self._busy_timeout_ms = new_busy
            return i18n.t(
                "core.config.restart_required", key="storage.sqlite.busy_timeout"
            )
        return None

    def _ensure_directories(self) -> None:
        """{!--< internal-use >!--} 确保必要的目录存在"""
        try:
            Path(self._get_default_project_db_path()).parent.mkdir(
                parents=True, exist_ok=True
            )
        except Exception as e:
            logger.trace(i18n.t("core.storage.ensure_dir_failed", error=e))

    def _init_db(self) -> None:
        """
        {!--< internal-use >!--}
        初始化数据库（创建默认 config 键值表）

        :raises sqlite3.OperationalError: 数据库文件无法创建或打开时
        """
        try:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            logger.trace(i18n.t("core.storage.ensure_dir_failed", error=e))

        try:
            self._bridge_run(self._init_kv_table())
        except sqlite3.OperationalError as e:
            logger.error(i18n.t("core.storage.cannot_open_db", error=e))
            raise
        except Exception as e:
            logger.error(i18n.t("core.storage.init_db_error", error=e))
            raise

    # 连接管理

    async def _apply_pragmas(self, conn: aiosqlite.Connection) -> None:
        """{!--< internal-use >!--} 应用 PRAGMA（journal_mode / synchronous_mode / busy_timeout 均来自配置）"""
        await conn.execute(f"PRAGMA journal_mode={self._journal_mode}")
        await conn.execute(f"PRAGMA synchronous={self._synchronous_mode}")
        await conn.execute(f"PRAGMA busy_timeout={self._busy_timeout_ms}")

    async def _create_loop_resource(self) -> aiosqlite.Connection:
        """{!--< internal-use >!--} 当前事件循环的共享连接（autocommit 模式）"""
        conn = await aiosqlite.connect(self.db_path, isolation_level=None)
        try:
            await self._apply_pragmas(conn)
        except Exception:
            await conn.close()
            raise
        self._track_connection(conn)
        return conn

    async def _destroy_loop_resource(self, resource: aiosqlite.Connection) -> None:
        """{!--< internal-use >!--} 关闭共享连接"""
        await resource.close()

    async def _acquire_resource_conn(self, resource: aiosqlite.Connection) -> Any:
        """{!--< internal-use >!--} 共享连接直接复用（游标级并发安全）"""
        return resource

    async def _release_resource_conn(
        self, resource: aiosqlite.Connection, conn: Any
    ) -> None:
        """{!--< internal-use >!--} 共享连接无需归还"""

    async def _open_txn_conn(self) -> aiosqlite.Connection:
        """{!--< internal-use >!--} 事务使用专用连接（与共享连接互不干扰）"""
        conn = await aiosqlite.connect(self.db_path, isolation_level=None)
        try:
            await self._apply_pragmas(conn)
        except Exception:
            await conn.close()
            raise
        self._track_connection(conn)
        return conn

    async def _close_txn_conn(self, conn: aiosqlite.Connection) -> None:
        """{!--< internal-use >!--} 关闭事务专用连接"""
        await conn.close()

    def _track_connection(self, conn: aiosqlite.Connection) -> None:
        """{!--< internal-use >!--} 登记存活连接（弱引用），供退出阶段同步停止其工作线程"""
        conns = getattr(self, "_live_connections", None)
        if conns is None:
            conns = weakref.WeakSet()
            self._live_connections = conns
        conns.add(conn)
        self._register_live()

    def _stop_sync_resources(self) -> None:
        """{!--< internal-use >!--} 退出阶段不经事件循环，直接停止全部存活连接的工作线程"""
        for conn in list(getattr(self, "_live_connections", ())):
            conn.stop()

    # 事务控制

    async def _begin_txn(self, conn: Any) -> None:
        """
        {!--< internal-use >!--} BEGIN IMMEDIATE TRANSACTION

        IMMEDIATE 在事务开始时即取写锁（busy_timeout 正常生效），避免
        deferred 事务「先读后写」升级写锁时的 SQLITE_BUSY_SNAPSHOT——
        该 busy 错误不重试、直接抛 locked，WAL + busy_timeout 均无法缓解
        （高频读写混合下表现为间歇性 database is locked）。
        """
        logger.trace(i18n.t("core.storage.transaction_begin"))
        await conn.execute("BEGIN IMMEDIATE TRANSACTION")

    async def _commit_txn(self, conn: Any, handle: Any = None) -> None:
        """{!--< internal-use >!--} COMMIT"""
        logger.trace(i18n.t("core.storage.transaction_commit"))
        await conn.commit()

    async def _rollback_txn(self, conn: Any, handle: Any = None) -> None:
        """{!--< internal-use >!--} ROLLBACK"""
        logger.trace(i18n.t("core.storage.transaction_rollback", error=""))
        await conn.rollback()

    # 方言执行漏斗

    async def _exec_query_on(
        self, kind: str, sql: str, params: Any, conn: Any
    ) -> Any:
        """
        {!--< internal-use >!--}
        SQLite 执行漏斗

        :param kind: "select" / "one" / "count" / "dml" / "dml_multi"
        :return: select/one 返回 (行, 列名列表或None)；其余返回受影响行数
        """
        # SQLite 原生使用 ? 占位符，无需翻译
        if kind == "dml_multi":
            cursor = await conn.executemany(sql, params)
            return cursor.rowcount

        cursor = await conn.execute(sql, params)
        try:
            if kind == "dml":
                return cursor.rowcount

            description = cursor.description
            columns = (
                [col[0] for col in description] if description else None
            )
            if kind == "count":
                row = await cursor.fetchone()
                return row[0] if row else 0
            if kind == "one":
                return await cursor.fetchone(), columns
            rows = await cursor.fetchall()
            return rows, columns
        finally:
            await cursor.close()
