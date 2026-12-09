"""
ErisPulse 会话收件箱（transcript）

提供每会话近期消息流的统一记录与查询，作为上下文记忆类模块
（AI 对话、防复读、行为分析等）的公共底座：

- **入站**：消息事件进入分发管线时自动记录（role="user"；bot 回声按
  ``self_echo`` 配置处理——默认记 role="bot" 并在 meta 标记 self_echo）；
- **出站**：机器人发送的文本类消息经 ``message.sent`` 钩子自动记录（role="bot"）；
- **存储**：独立 SQLite 表（经 storage），写入走内存缓冲 + 后台批量落盘
  （默认每 1 秒或满 64 条一事务提交），查询自动合并未落盘的缓冲行；
  每会话条数上限 + 全局 TTL 自动清理；
- **查询**：``event.history(n)`` 或 ``sdk.transcript.get(event, n)``，
  每条记录携带归因（``sender`` 发送者标识与 ``meta`` 记录时刻元数据）。

{!--< tips >!--}
配置（``ErisPulse.transcript``）::

    [ErisPulse.transcript]
    enabled = true          # 是否启用（关闭后停止写入，历史仍可查询）
    max_per_session = 50    # 每会话保留的最大条数
    ttl_hours = 168         # 全局过期时间（小时），过期记录惰性清理
    self_echo = "bot"       # 入站 bot 回声（self.user_id == user_id）处理：bot / skip / user

持久性说明：追加先进内存缓冲，由后台任务批量落盘（延迟至多
``TRANSCRIPT_FLUSH_INTERVAL_SECS`` 秒）；正常退出（``sdk.uninit`` / 进程
退出阶段）会强制刷盘。进程被硬崩溃 / 强杀时，最近一批未落盘记录（约 1 秒内）
可能丢失。

使用方式::

    from ErisPulse.Core import transcript

    # 查询当前会话最近 20 条消息（含用户与机器人）
    messages = await event.history(20)   # 或 transcript.get(event, 20)
    for m in messages:
        print(m["role"], m["text"])
{!--< /tips >!--}
"""

import asyncio
import json
import threading
import time
from collections import deque
from typing import Any

from .Bases.storage import _PreJoinExitHooks
from .constants import (
    DEFAULT_TRANSCRIPT_ENABLED,
    DEFAULT_TRANSCRIPT_MAX_PER_SESSION,
    DEFAULT_TRANSCRIPT_SELF_ECHO,
    DEFAULT_TRANSCRIPT_TTL_HOURS,
    TRANSCRIPT_BUFFER_MAX_ROWS,
    TRANSCRIPT_EXIT_FLUSH_TIMEOUT_SECS,
    TRANSCRIPT_FLUSH_INTERVAL_SECS,
    TRANSCRIPT_FLUSH_MAX_BATCH,
    TRANSCRIPT_MESSAGE_MAX_CHARS,
    TRANSCRIPT_OUTBOUND_META_KEYS,
    TRANSCRIPT_OWNER,
    TRANSCRIPT_RETENTION_INTERVAL,
    TRANSCRIPT_TABLE,
    TRANSCRIPT_TEXT_MAX_CHARS,
)
from .Event.session_type import convert_to_receive_type, get_target_id
from .i18n import i18n
from .logger import logger
from .storage import storage

# 入站/出站文本预览的最大保留长度（字符）







class TranscriptManager:
    """
    会话收件箱管理器

    以 ``platform:detail_type:target_id`` 为会话键记录消息流，
    存储于独立 SQLite 表，支持条数上限与 TTL 双重保留策略。

    写入路径为"内存缓冲 + 后台批量落盘"：``append`` 仅入队（微秒级，
    不阻塞分发热路径），后台任务按条数 / 时间阈值批量事务提交；
    查询接口自动合并未落盘的缓冲行（同进程读你的写）。
    """

    # 保留策略：每 N 次追加触发一次过期清理
    _RETENTION_INTERVAL = TRANSCRIPT_RETENTION_INTERVAL
    # 退出兜底刷盘的看门狗上限（秒）：超时放弃，保证进程退出不被存储桥阻塞
    _exit_flush_timeout: float = TRANSCRIPT_EXIT_FLUSH_TIMEOUT_SECS

    def __init__(self):
        self._table_ready: bool = False
        self._append_count: int = 0
        self._attached: bool = False
        self._next_retention_at: int = self._RETENTION_INTERVAL
        # 批量落盘状态
        self._buffer: deque[dict[str, Any]] = deque()
        self._buffer_lock = threading.Lock()
        self._flusher_started: bool = False
        self._flushing: bool = False
        self._exit_flush_registered: bool = False
        self._hooks_registered: bool = False
        self._cfg_cache: dict[str, Any] | None = None
        # 运行时保留策略覆盖（set_retention 写入；优先于配置，重启失效）
        self._retention_override: dict[str, float | int] = {}
        self._retention_lock = threading.Lock()

    # ==================== 配置 ====================

    def _config(self) -> dict[str, Any]:
        """{!--< internal-use >!--} 读取 transcript 配置节（轻量缓存，配置事件失效）"""
        if self._cfg_cache is not None:
            return self._cfg_cache
        try:
            from ..runtime.frame_config import get_erispulse_config

            cfg = get_erispulse_config().get("transcript", {})
            cfg = cfg if isinstance(cfg, dict) else {}
        except Exception:
            cfg = {}
        self._cfg_cache = cfg
        self._ensure_hooks()
        return cfg

    def _invalidate_config_cache(self, data: Any = None) -> None:
        """{!--< internal-use >!--} transcript 相关配置写入 / 配置重载时失效缓存"""
        try:
            key = data.get("key", "") if isinstance(data, dict) else ""
            if not key or key.startswith("ErisPulse.transcript"):
                self._cfg_cache = None
        except Exception:
            pass

    def _ensure_hooks(self) -> None:
        """{!--< internal-use >!--} 惰性注册配置失效监听与退出刷盘（各一次）"""
        if self._hooks_registered:
            return
        self._hooks_registered = True
        try:
            from .lifecycle import lifecycle

            lifecycle.on("config.set")(self._invalidate_config_cache)
            lifecycle.on("config.updated")(self._invalidate_config_cache)
        except Exception:
            pass
        if not self._exit_flush_registered:
            self._exit_flush_registered = True
            # 登记在存储退出钩子序列内：刷盘须早于存储连接停止
            try:
                _PreJoinExitHooks.register_flusher(self._flush_on_exit)
            except Exception as e:
                logger.debug(f"transcript exit flush registration failed: {e!r}")

    def _flush_on_exit(self) -> None:
        """
        {!--< internal-use >!--}
        进程退出兜底：同步刷掉未落盘缓冲（镜像 config._flush_on_exit）

        以看门狗线程限时执行——解释器收尾阶段存储同步桥的后台线程可能已
        无法调度（自由线程构建下尤其如此），直接在主线程走同步桥可能
        永久阻塞、令进程退出挂死；超时即放弃（至多丢一批缓冲），保证
        退出必然完成。缓冲为空时刷盘立即返回，无任何开销。
        """
        def _run():
            try:
                self.flush()
            except Exception:
                pass

        watchdog = threading.Thread(
            target=_run, daemon=True, name="transcript-exit-flush"
        )
        watchdog.start()
        watchdog.join(timeout=self._exit_flush_timeout)

    @property
    def enabled(self) -> bool:
        """是否启用自动记录（ErisPulse.transcript.enabled）"""
        return bool(self._config().get("enabled", DEFAULT_TRANSCRIPT_ENABLED))

    @property
    def self_echo(self) -> str:
        """
        入站 bot 回声消息的处理模式（ErisPulse.transcript.self_echo）

        - ``"bot"``：仍记录，但 role="bot"、sender=self_id、meta.self_echo=True（默认）
        - ``"skip"``：不记录
        - ``"user"``：记 role="user"（旧行为，兼容逃生口）

        非法取值按 ``"bot"`` 处理。
        """
        mode = str(self._config().get("self_echo", DEFAULT_TRANSCRIPT_SELF_ECHO) or "")
        return mode if mode in ("bot", "skip", "user") else DEFAULT_TRANSCRIPT_SELF_ECHO

    # ==================== 保留策略（运行时覆盖） ====================

    def set_retention(
        self,
        *,
        max_per_session: int | None = None,
        ttl_hours: float | None = None,
    ) -> None:
        """
        运行时覆盖保留策略（优先于 ``ErisPulse.transcript.*`` 配置）

        覆盖仅驻内存、重启后失效（恢复配置值）。调大 / 关闭限制前请确认知悉：
        ``transcript`` 表会随消息量无限增长——磁盘写满、查询变慢，且把历史
        整段载入内存的下游消费者（对话恢复 / 面板全量拉取）内存压力上升；
        写缓冲有硬上限不受影响。详见 docs advanced/transcript.md 风险专节。

        :param max_per_session: int | None 单会话保留条数；0 = 关闭该策略
        :param ttl_hours: float | None 全局保留时长（小时）；0 = 关闭该策略
        :raises ValueError: 传入负数时

        :example:
        >>> transcript.set_retention(max_per_session=500, ttl_hours=24 * 30)
        """
        with self._retention_lock:
            if max_per_session is not None:
                if isinstance(max_per_session, bool) or not isinstance(max_per_session, int):
                    raise ValueError("max_per_session 必须为 int")
                if max_per_session < 0:
                    raise ValueError("max_per_session 不能为负数")
                if max_per_session == 0:
                    logger.warning(
                        i18n.t("core.transcript.retention_disabled", kind="max_per_session")
                    )
                self._retention_override["max_per_session"] = max_per_session
            if ttl_hours is not None:
                if isinstance(ttl_hours, bool) or not isinstance(ttl_hours, (int, float)):
                    raise ValueError("ttl_hours 必须为数值")
                if ttl_hours < 0:
                    raise ValueError("ttl_hours 不能为负数")
                if ttl_hours == 0:
                    logger.warning(
                        i18n.t("core.transcript.retention_disabled", kind="ttl_hours")
                    )
                self._retention_override["ttl_hours"] = float(ttl_hours)

    def get_retention(self) -> dict[str, Any]:
        """
        查询当前生效的保留策略

        :return: dict 含 ``max_per_session`` / ``ttl_hours`` 生效值与
                 ``overridden``（被运行时覆盖的键列表）

        :example:
        >>> transcript.get_retention()
        {'max_per_session': 500, 'ttl_hours': 168.0, 'overridden': ['max_per_session']}
        """
        eff_max, eff_ttl = self._effective_retention()
        with self._retention_lock:
            overridden = sorted(self._retention_override.keys())
        return {
            "max_per_session": eff_max,
            "ttl_hours": eff_ttl,
            "overridden": overridden,
        }

    def reset_retention(self) -> None:
        """
        清除运行时覆盖，恢复按 ``ErisPulse.transcript.*`` 配置生效
        """
        with self._retention_lock:
            self._retention_override.clear()

    def _effective_retention(self) -> tuple[int, float]:
        """{!--< internal-use >!--} 生效保留策略：运行时覆盖优先，否则读配置"""
        with self._retention_lock:
            override = dict(self._retention_override)
        cfg = self._config()
        raw_max = override.get("max_per_session")
        if raw_max is None:
            raw_max = cfg.get("max_per_session", DEFAULT_TRANSCRIPT_MAX_PER_SESSION)
        raw_ttl = override.get("ttl_hours")
        if raw_ttl is None:
            raw_ttl = cfg.get("ttl_hours", DEFAULT_TRANSCRIPT_TTL_HOURS)
        return int(raw_max), float(raw_ttl)

    # ==================== 会话键 ====================

    @staticmethod
    def session_key_from_event(event: Any) -> str:
        """
        从事件推导会话键（platform:detail_type:target_id）

        target 语义与交互会话等待键一致（复用 session_type 的目标推导，
        私聊为 user_id，群聊 / 频道等对应目标 ID）。

        :param event: 事件数据（Event 或 dict）
        :return: 会话键字符串
        """
        platform = str(event.get("platform") or "")
        detail_type = str(event.get("detail_type") or "")
        target_id = str(get_target_id(event, event.get("platform")) or "")
        return f"{platform}:{detail_type}:{target_id}"

    @staticmethod
    def _ctx_key(ctx: dict[str, Any]) -> str:
        """{!--< internal-use >!--} 从 message.sent 发送上下文推导会话键（发送侧类型归一为接收侧，与入站同键）"""
        detail_type = str(ctx.get("detail_type") or "")
        if detail_type:
            detail_type = convert_to_receive_type(detail_type)
        return f"{ctx.get('platform') or ''}:{detail_type}:{ctx.get('target_id') or ''}"

    @staticmethod
    def _bound_segments(segments: Any) -> list[dict[str, Any]]:
        """
        {!--< internal-use >!--}
        入站原生消息段的有界形态（``meta.message`` 契约）

        段结构与键名保持 OneBot12 原生形态（``[{"type": ..., "data": {...}}]``，
        媒体段以 ``file_id`` 引用资源，``file_id`` 的解析走标准 ``get_file``），
        仅做入库约束：非 dict 段或无 ``type`` 的段丢弃；``base64://`` 字符串只留
        scheme（载荷不入库）；bytes 等不可序列化值丢弃；序列化后超过
        :data:`TRANSCRIPT_MESSAGE_MAX_CHARS` 时先去掉文本段（全文在 ``text`` 列），
        仍超则自尾部丢弃至达标。任何输入形态异常按空列表处理（不影响消息文本
        记录）。

        :param segments: 事件的 ``message`` 数组
        :return: 可直接入库的原生消息段列表（可能为空）
        """
        try:
            if not isinstance(segments, (list, tuple)):
                return []

            def _clean(value: Any) -> Any:
                if isinstance(value, (bytes, bytearray)):
                    return None
                if isinstance(value, str):
                    # base64 内联数据可能是任意大的二进制：只保留 scheme 标识
                    return "base64://" if value.startswith("base64://") else value
                if isinstance(value, dict):
                    cleaned = {}
                    for key, item in value.items():
                        item_value = _clean(item)
                        if item_value is not None:
                            cleaned[str(key)] = item_value
                    return cleaned
                if isinstance(value, (list, tuple)):
                    return [
                        _clean(item)
                        for item in value
                        if _clean(item) is not None
                    ]
                if value is None or isinstance(value, (bool, int, float)):
                    return value
                return str(value)

            result: list[dict[str, Any]] = []
            for seg in segments:
                if not isinstance(seg, dict) or not isinstance(seg.get("type"), str):
                    continue
                item: dict[str, Any] = {"type": seg["type"]}
                data = _clean(seg.get("data"))
                if isinstance(data, dict):
                    item["data"] = data
                result.append(item)

            def _size(items: list[dict[str, Any]]) -> int:
                return len(json.dumps(items, ensure_ascii=False, default=str))

            if result and _size(result) > TRANSCRIPT_MESSAGE_MAX_CHARS:
                result = [seg for seg in result if seg.get("type") != "text"]
            while result and _size(result) > TRANSCRIPT_MESSAGE_MAX_CHARS:
                result.pop()
            return result
        except Exception:
            return []

    # ==================== 存储 ====================

    def _ensure_table(self) -> bool:
        """{!--< internal-use >!--} 惰性建表（含旧表 sender / meta 列迁移）"""
        if self._table_ready:
            return True
        try:
            if not storage.HasTable(TRANSCRIPT_TABLE):
                storage.CreateTable(
                    TRANSCRIPT_TABLE,
                    {
                        "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
                        "session_key": "TEXT NOT NULL",
                        "event_id": "TEXT DEFAULT ''",
                        "role": "TEXT NOT NULL",
                        "sender": "TEXT DEFAULT ''",
                        "text": "TEXT DEFAULT ''",
                        "meta": "TEXT DEFAULT '{}'",
                        "ts": "REAL NOT NULL",
                    },
                )
            else:
                self._migrate_add_sender()
                self._migrate_add_meta()
            self._table_ready = True
            return True
        except Exception as e:
            # warning 起步：建表/迁移失败意味着后续写入持续失败（缓冲回插
            # 挤占内存），必须可见；刷盘间隔天然限频
            logger.warning(i18n.t("core.transcript.table_failed", error=e))
            return False

    async def _aensure_table(self) -> bool:
        """{!--< internal-use >!--} 惰性建表（异步路径，flusher 使用）"""
        if self._table_ready:
            return True
        try:
            if not await storage.aHasTable(TRANSCRIPT_TABLE):
                await storage.aCreateTable(
                    TRANSCRIPT_TABLE,
                    {
                        "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
                        "session_key": "TEXT NOT NULL",
                        "event_id": "TEXT DEFAULT ''",
                        "role": "TEXT NOT NULL",
                        "sender": "TEXT DEFAULT ''",
                        "text": "TEXT DEFAULT ''",
                        "meta": "TEXT DEFAULT '{}'",
                        "ts": "REAL NOT NULL",
                    },
                )
            else:
                await self._amigrate_add_sender()
                await self._amigrate_add_meta()
            # 查询/保留策略索引：retention 的 session_key 裁剪与 TTL 删除
            # 均为按列过滤，无索引时全表扫描；方言不支持时跳过（debug 留痕）
            try:
                for idx_sql in (
                    f"CREATE INDEX IF NOT EXISTS idx_transcript_session ON {TRANSCRIPT_TABLE} (session_key)",
                    f"CREATE INDEX IF NOT EXISTS idx_transcript_ts ON {TRANSCRIPT_TABLE} (ts)",
                ):
                    await storage._execute_query("dml", idx_sql, [])
            except Exception as e:
                logger.debug(f"transcript index creation skipped: {e!r}")
            self._table_ready = True
            return True
        except Exception as e:
            # warning 起步：建表/迁移失败意味着后续写入持续失败（缓冲回插
            # 挤占内存），必须可见；刷盘间隔天然限频
            logger.warning(i18n.t("core.transcript.table_failed", error=e))
            return False

    def _migrate_add_sender(self) -> None:
        """
        {!--< internal-use >!--} 旧表缺 sender 列时自动补列（2.8.0 新增）

        探测失败不区分「列缺失」与「存储瞬时不可用」：一律尝试 ALTER，
        ALTER 失败直接上抛（交由 ``_ensure_table`` 记 warning 返回 False，
        下轮刷盘重试）——否则会误置 ready，此后含 sender 列的 INSERT
        持续静默失败。
        """
        try:
            # 探测：sender 列可查询即无需迁移（避免 duplicate column 告警）
            storage.Table(TRANSCRIPT_TABLE).Select("sender").Limit(1).Execute()
            return
        except Exception:
            pass
        storage.AlterTable(TRANSCRIPT_TABLE).AddColumn("sender", "TEXT DEFAULT ''").Execute()

    async def _amigrate_add_sender(self) -> None:
        """
        {!--< internal-use >!--} 异步路径的 sender 列迁移探测（列缺失时回退同步 ALTER）

        与同步版同语义：探测失败同样尝试 ALTER，失败上抛待下轮重试。
        """
        try:
            columns = await storage.aGetTableColumns(TRANSCRIPT_TABLE)
            if "sender" in columns:
                return
        except Exception:
            pass  # 列探测不可用：继续尝试 ALTER（失败上抛）
        storage.AlterTable(TRANSCRIPT_TABLE).AddColumn("sender", "TEXT DEFAULT ''").Execute()

    def _migrate_add_meta(self) -> None:
        """
        {!--< internal-use >!--} 旧表缺 meta 列时自动补列（2.11.1 新增）

        ALTER 失败上抛（同步版语义见 ``_migrate_add_sender``）。
        """
        try:
            # 探测：meta 列可查询即无需迁移（避免 duplicate column 告警）
            storage.Table(TRANSCRIPT_TABLE).Select("meta").Limit(1).Execute()
            return
        except Exception:
            pass
        storage.AlterTable(TRANSCRIPT_TABLE).AddColumn("meta", "TEXT DEFAULT '{}'").Execute()

    async def _amigrate_add_meta(self) -> None:
        """
        {!--< internal-use >!--} 异步路径的 meta 列迁移探测（列缺失时回退同步 ALTER）

        与同步版同语义：探测失败同样尝试 ALTER，失败上抛待下轮重试。
        """
        try:
            columns = await storage.aGetTableColumns(TRANSCRIPT_TABLE)
            if "meta" in columns:
                return
        except Exception:
            pass  # 列探测不可用：继续尝试 ALTER（失败上抛）
        storage.AlterTable(TRANSCRIPT_TABLE).AddColumn("meta", "TEXT DEFAULT '{}'").Execute()

    async def _retention(self, session_key: str, max_per_session: int, ttl_hours: float) -> None:
        """{!--< internal-use >!--} 保留策略：每会话条数上限 + 全局 TTL（惰性触发，覆盖库与内存缓冲）

        异步执行（刷盘协程内调用）——同步桥接路径会阻塞主事件循环。
        """
        try:
            # 内存缓冲同会话裁剪：保持最旧淘汰语义与库内一致
            with self._buffer_lock:
                if max_per_session > 0:
                    session_rows = [r for r in self._buffer if r.get("session_key") == session_key]
                    overflow = len(session_rows) - max_per_session
                    if overflow > 0:
                        drop_ids = {id(r) for r in session_rows[:overflow]}
                        self._buffer = deque(r for r in self._buffer if id(r) not in drop_ids)
            table = storage.Table(TRANSCRIPT_TABLE)
            # 派生表包裹 LIMIT 子查询：MySQL/MariaDB 不支持 IN 子查询内直接 LIMIT
            await table.Delete().Where("session_key = ?", session_key).Where(
                "id NOT IN (SELECT id FROM (SELECT id FROM "
                + TRANSCRIPT_TABLE
                + " WHERE session_key = ? ORDER BY id DESC LIMIT ?) AS _keep)",
                session_key,
                max_per_session,
            ).aExecute()
            if ttl_hours > 0:
                cutoff = time.time() - ttl_hours * 3600.0
                await storage.Table(TRANSCRIPT_TABLE).Delete().Where("ts < ?", cutoff).aExecute()
        except Exception as e:
            logger.trace(i18n.t("core.transcript.retention_failed", error=e))

    # ==================== 批量落盘 ====================

    def _ensure_flusher(self) -> None:
        """{!--< internal-use >!--} 首次在事件循环内追加时启动后台刷盘任务"""
        if self._flusher_started:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return  # 无运行中的循环（同步测试环境）：保持缓冲，由读合并 / 显式 flush 兜底
        with self._buffer_lock:
            if self._flusher_started:
                return
            self._flusher_started = True
        try:
            from ..runtime.tasks import spawn_background

            spawn_background(self._flush_loop(), owner=TRANSCRIPT_OWNER)
        except Exception:
            with self._buffer_lock:
                self._flusher_started = False

    async def _flush_loop(self) -> None:
        """{!--< internal-use >!--} 周期刷盘循环：按时间阈值批量提交，积压时连续排空"""
        while True:
            await asyncio.sleep(TRANSCRIPT_FLUSH_INTERVAL_SECS)
            try:
                while True:
                    with self._buffer_lock:
                        pending = len(self._buffer)
                    if not pending:
                        break
                    if not await self._flush_async():
                        break  # 本轮失败（如存储冷却期），下个周期重试
            except asyncio.CancelledError:
                raise
            except Exception as e:
                # 刷盘循环自身的意外异常（非存储失败——那类已由 _flush_async
                # 返回 False 吸收）：留痕防静默停摆可见性缺失，下轮继续
                logger.warning(i18n.t("core.transcript.flush_loop_error", error=e))

    def _take_batch(self) -> list[dict[str, Any]]:
        """{!--< internal-use >!--} 从缓冲头部取一批待落盘行"""
        with self._buffer_lock:
            n = min(len(self._buffer), TRANSCRIPT_FLUSH_MAX_BATCH)
            return [self._buffer.popleft() for _ in range(n)]

    async def _flush_async(self) -> bool:
        """
        {!--< internal-use >!--} 异步批量落盘一批缓冲行（单事务原子提交）

        :return: 是否成功（失败时批次已回插缓冲头部，等待下轮重试）
        """
        rows = self._take_batch()
        if not rows:
            return True
        try:
            if not await self._aensure_table():
                self._requeue(rows)
                return False
            async with storage.atransaction():
                await storage.Table(TRANSCRIPT_TABLE).InsertMulti(rows).aExecute()
        except asyncio.CancelledError:
            self._requeue(rows)
            raise
        except Exception as e:
            self._requeue(rows)
            # warning 起步：数据写入失败必须可见（刷盘间隔天然限频）
            logger.warning(i18n.t("core.transcript.append_failed", error=e))
            return False

        self._append_count += len(rows)
        while self._append_count >= self._next_retention_at:
            self._next_retention_at = self._append_count + self._RETENTION_INTERVAL
            eff_max, eff_ttl = self._effective_retention()
            # 批内全部会话逐一裁剪（此前仅队尾会话生效，混批时中间会话
            # 的每会话上限延迟到其下次充当队尾）
            for key in dict.fromkeys(
                str(r["session_key"]) for r in rows if r.get("session_key")
            ):
                await self._retention(key, eff_max, eff_ttl)
        return True

    def _requeue(self, rows: list[dict[str, Any]]) -> None:
        """{!--< internal-use >!--} 落盘失败 / 被取消时把批次回插缓冲头部（保证不丢）"""
        with self._buffer_lock:
            self._buffer.extendleft(reversed(rows))

    async def aflush(self) -> int:
        """
        异步刷掉当前全部未落盘缓冲（框架卸载时调用）

        :return: 实际落盘的记录数

        :example:
        >>> await transcript.aflush()
        """
        count = 0
        while True:
            with self._buffer_lock:
                pending = len(self._buffer)
            if not pending:
                break
            if not await self._flush_async():
                break
            count += min(pending, TRANSCRIPT_FLUSH_MAX_BATCH)
        return count

    def flush(self) -> int:
        """
        同步刷掉当前全部未落盘缓冲（进程退出兜底 / 手动调用）

        :return: 实际落盘的记录数

        :example:
        >>> transcript.flush()
        """
        if self._flushing:
            return 0
        self._flushing = True
        try:
            count = 0
            while True:
                rows = self._take_batch()
                if not rows:
                    break
                try:
                    if not self._ensure_table():
                        self._requeue(rows)
                        break
                    with storage.transaction():
                        storage.Table(TRANSCRIPT_TABLE).InsertMulti(rows).Execute()
                except Exception as e:
                    self._requeue(rows)
                    # warning 起步：数据写入失败必须可见
                    logger.warning(i18n.t("core.transcript.append_failed", error=e))
                    break
                count += len(rows)
            return count
        finally:
            self._flushing = False

    # ==================== 公共 API ====================

    @staticmethod
    def _dump_meta(meta: dict[str, Any] | None) -> str:
        """{!--< internal-use >!--} 序列化 meta 为 JSON 文本（None / 非法输入回退 "{}"）"""
        if not isinstance(meta, dict) or not meta:
            return "{}"
        try:
            return json.dumps(meta, ensure_ascii=False)
        except Exception:
            return "{}"

    @staticmethod
    def _parse_meta(raw: Any) -> dict[str, Any]:
        """{!--< internal-use >!--} 解析 meta 列（JSON 文本）；损坏 / 旧数据回退空 dict"""
        if isinstance(raw, dict):
            return raw
        if not raw:
            return {}
        try:
            parsed = json.loads(str(raw))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def append(
        self,
        session: Any,
        role: str,
        text: str,
        event_id: str = "",
        sender: str = "",
        meta: dict[str, Any] | None = None,
    ) -> bool:
        """
        记录一条消息到会话收件箱

        仅入内存缓冲即返回（微秒级，不阻塞分发热路径）；由后台任务批量
        落盘（延迟至多 ``TRANSCRIPT_FLUSH_INTERVAL_SECS`` 秒），查询接口
        会自动合并未落盘的缓冲行。

        :param session: 事件数据（Event / dict，自动推导会话键）或会话键字符串
        :param role: 消息角色（"user" / "bot"）
        :param text: 消息文本（超长自动截断）
        :param event_id: 关联的事件 ID（可选）
        :param sender: 发送者标识（user_id，可选，回放时还原消息来源）
        :param meta: 记录时刻的归因元数据（可选，白名单契约；如入站的
                     nickname/self_id/sub_type/message_id、原生消息段 message、
                     出站的 module），非法输入按空元数据处理
        :return: 是否接受（未启用时返回 False；缓冲超限时淘汰最旧行）

        :example:
        >>> transcript.append(event, "user", "你好")
        >>> transcript.append(event, "user", "你好", meta={"nickname": "小王"})
        """
        if not self.enabled:
            return False

        key = session if isinstance(session, str) else self.session_key_from_event(session)
        if len(text) > TRANSCRIPT_TEXT_MAX_CHARS:
            text = text[:TRANSCRIPT_TEXT_MAX_CHARS]

        # PostgreSQL 文本不接受 NUL 字节（\x00）：含毒行会让整批刷盘永久失败
        # 并按刷盘间隔反复告警（刷屏），入缓冲前统一剥除
        key = key.replace("\x00", "")
        text = text.replace("\x00", "")
        event_id = str(event_id or "").replace("\x00", "")
        sender = str(sender or "").replace("\x00", "")

        with self._buffer_lock:
            if len(self._buffer) >= TRANSCRIPT_BUFFER_MAX_ROWS:
                self._buffer.popleft()  # 存储不可用时的积压保护：淘汰最旧行
            self._buffer.append(
                {
                    "session_key": key,
                    "event_id": str(event_id or ""),
                    "role": role,
                    "sender": str(sender or ""),
                    "text": text,
                    # meta 以序列化文本入缓冲行：与落盘行结构一致，flusher 零转换
                    "meta": self._dump_meta(meta),
                    "ts": time.time(),
                }
            )
        self._ensure_flusher()
        return True

    def _merged(
        self,
        rows: list[dict[str, Any]],
        *,
        session_key: str | None = None,
        event_id: str | None = None,
        since_ts: float | None = None,
        limit: int,
    ) -> list[dict[str, Any]]:
        """
        {!--< internal-use >!--} 合并数据库行与未落盘缓冲行（read-your-writes）

        :param rows: 数据库查询结果（任意顺序）
        :param session_key: 会话键过滤（None 不过滤）
        :param event_id: 链路 ID 过滤（None 不过滤）
        :param since_ts: 时间下界过滤（None 不过滤）
        :param limit: 返回最新 ``limit`` 条（时间升序输出）
        """
        merged = list(rows)
        with self._buffer_lock:
            buffered = list(self._buffer)
        for r in buffered:
            if session_key is not None and r.get("session_key") != session_key:
                continue
            if event_id is not None and r.get("event_id") != event_id:
                continue
            if since_ts is not None and float(r.get("ts") or 0.0) <= since_ts:
                continue
            merged.append(r)
        merged.sort(key=lambda r: float(r.get("ts") or 0.0))
        if limit > 0 and len(merged) > limit:
            merged = merged[-limit:]
        return merged

    def get(self, session: Any, n: int = 20) -> list[dict[str, Any]]:
        """
        查询会话近期消息（按时间升序，含未落盘的缓冲行）

        :param session: 事件数据或会话键字符串
        :param n: 返回的最大条数
        :return: 消息列表，每条含 role / text / ts / event_id / sender / meta；
                 无记录时返回空列表（旧表缺 sender/meta 列时对应回退 "" / {}）

        :example:
        >>> messages = transcript.get(event, 20)
        >>> for m in messages:
        ...     print(m["role"], m.get("sender"), ":", m["text"])
        """
        key = session if isinstance(session, str) else self.session_key_from_event(session)
        rows: list[dict[str, Any]] = []
        if self._ensure_table():
            try:
                result: Any = (
                    storage.Table(TRANSCRIPT_TABLE)
                    .Select("role", "text", "ts", "event_id", "sender", "meta", "session_key")
                    .Where("session_key = ?", key)
                    .OrderBy("ts", desc=True)
                    .Limit(max(1, int(n)))
                    .ToDict()
                    .Execute()
                )
                rows = result if isinstance(result, list) else []
            except Exception as e:
                logger.trace(i18n.t("core.transcript.get_failed", error=e))
                rows = []
        return [
            {
                "role": r.get("role", ""),
                "text": r.get("text", ""),
                "ts": r.get("ts", 0.0),
                "event_id": r.get("event_id", ""),
                "sender": r.get("sender", ""),
                "meta": self._parse_meta(r.get("meta")),
            }
            for r in self._merged(rows, session_key=key, limit=max(1, int(n)))
            if isinstance(r, dict)
        ]

    def recent(
        self, seconds: float, limit: int = 200, session_key: str | None = None
    ) -> list[dict[str, Any]]:
        """
        查询最近一段时间内的消息（按时间升序，含未落盘缓冲行）

        ``session_key=None`` 时为跨会话全局时间窗查询（冷启动回放
        ``get_load_strategy(replay=...)`` 的数据源）；给定 ``session_key``
        时仅返回该会话的行（服务端过滤，避免全局拉取后客户端逐条比对）。
        每条记录额外携带 ``session_key``，用于还原消息来源会话。
        窗口内记录超过 ``limit`` 时返回最新的 ``limit`` 条。

        :param seconds: 回溯时长（秒）
        :param limit: 最大返回条数（防止模块冷启动被打爆）
        :param session_key: 会话键过滤（``platform:detail_type:target_id``，
                            与 ``session_key_from_event()`` 产出一致）；
                            None 不过滤（跨会话语义）；空串等价不过滤（容错）
        :return: 消息列表（role / text / ts / sender / meta / session_key）

        :example:
        >>> transcript.recent(300)  # 最近 5 分钟（全部会话）
        >>> transcript.recent(3600, session_key="onebot11:group:123")  # 单会话
        """
        cutoff = time.time() - max(0.0, float(seconds))
        filter_key = session_key or None  # "" 容错等价不过滤
        rows: list[dict[str, Any]] = []
        if self._ensure_table():
            try:
                query: Any = (
                    storage.Table(TRANSCRIPT_TABLE)
                    .Select("role", "text", "ts", "sender", "meta", "session_key")
                    .Where("ts > ?", cutoff)
                )
                if filter_key is not None:
                    query = query.Where("session_key = ?", filter_key)
                result: Any = (
                    query.OrderBy("ts", desc=True)
                    .Limit(max(1, int(limit)))
                    .ToDict()
                    .Execute()
                )
                rows = result if isinstance(result, list) else []
            except Exception as e:
                logger.trace(i18n.t("core.transcript.get_failed", error=e))
                rows = []
        return [
            {
                "role": r.get("role", ""),
                "text": r.get("text", ""),
                "ts": r.get("ts", 0.0),
                "sender": r.get("sender", ""),
                "meta": self._parse_meta(r.get("meta")),
                "session_key": r.get("session_key", ""),
            }
            for r in self._merged(
                rows, session_key=filter_key, since_ts=cutoff, limit=max(1, int(limit))
            )
            if isinstance(r, dict)
        ]

    def clear(self, session: Any) -> int:
        """
        清空指定会话的收件箱（同时清除未落盘缓冲中的该会话记录）

        :param session: 事件数据或会话键字符串
        :return: 删除的记录数

        :example:
        >>> transcript.clear(event)
        """
        key = session if isinstance(session, str) else self.session_key_from_event(session)
        buffered = 0
        with self._buffer_lock:
            remaining = deque()
            for r in self._buffer:
                if r.get("session_key") == key:
                    buffered += 1
                else:
                    remaining.append(r)
            self._buffer = remaining
        try:
            result = (
                storage.Table(TRANSCRIPT_TABLE)
                .Delete()
                .Where("session_key = ?", key)
                .Execute()
            )
            # Delete 链返回受影响行数 int；isinstance 守卫类型收窄
            db_deleted = int(result) if isinstance(result, int) and result else 0
        except Exception as e:
            logger.trace(i18n.t("core.transcript.clear_failed", error=e))
            db_deleted = 0
        return db_deleted + buffered

    # ==================== 出站自动记录 ====================

    def attach(self) -> bool:
        """
        挂接出站自动记录（message.sent 钩子，框架初始化时调用）

        重复调用安全；未启用时跳过注册（运行时改为启用需重启或重新 attach）。

        :return: 是否成功挂接
        """
        if self._attached:
            return True
        try:
            from .lifecycle import lifecycle

            lifecycle.register("message.sent", self._on_message_sent)
            self._attached = True
            return True
        except Exception as e:
            logger.trace(i18n.t("core.transcript.attach_failed", error=e))
            return False

    async def _on_message_sent(self, data: Any) -> None:
        """{!--< internal-use >!--} message.sent 钩子：记录机器人出站文本"""
        if not self.enabled or not isinstance(data, dict):
            return
        preview = data.get("preview")
        if not preview:
            return
        target_id = data.get("target_id") or ""
        if not target_id:
            return
        # 出站归档 send_ctx 元数据：白名单键显式拷贝（TRANSCRIPT_OUTBOUND_
        # META_KEYS），未来 send_ctx 新增字段不无感入库；module 标识发送
        # 归属模块（区分"我发的"与"本实例其它模块代发的"），缺失时兜底空串
        meta = {k: data.get(k) for k in TRANSCRIPT_OUTBOUND_META_KEYS}
        meta["module"] = str(data.get("module") or "")
        # event_id 落 trace_id：影子 diff（方向十一）按链路 ID 对齐
        # 影子意向发送与真实发送时间线
        self.append(
            self._ctx_key(data),
            "bot",
            str(preview),
            event_id=str(data.get("trace_id") or ""),
            sender=str(data.get("bot_id") or ""),
            meta=meta,
        )

    def get_by_trace(self, trace_id: str, limit: int = 20) -> "list[dict[str, Any]]":
        """
        按链路 ID 查询出站记录（影子模块 diff 对齐用，方向十一，含未落盘缓冲行）

        :param trace_id: 事件链路 ID（事件 ``id``）
        :param limit: 返回的最大条数
        :return: 消息列表（role / text / ts / event_id / sender / meta），时间升序

        :example:
        >>> transcript.get_by_trace("evt-abc123")
        """
        if not trace_id:
            return []
        rows: list[dict[str, Any]] = []
        if self._ensure_table():
            try:
                result: Any = (
                    storage.Table(TRANSCRIPT_TABLE)
                    .Select("role", "text", "ts", "event_id", "sender", "meta", "session_key")
                    .Where("event_id = ?", str(trace_id))
                    .OrderBy("ts", desc=True)
                    .Limit(max(1, int(limit)))
                    .ToDict()
                    .Execute()
                )
                rows = result if isinstance(result, list) else []
            except Exception as e:
                logger.trace(i18n.t("core.transcript.get_failed", error=e))
                rows = []
        return [
            {
                "role": r.get("role", ""),
                "text": r.get("text", ""),
                "ts": r.get("ts", 0.0),
                "event_id": r.get("event_id", ""),
                "sender": r.get("sender", ""),
                "meta": self._parse_meta(r.get("meta")),
            }
            for r in self._merged(rows, event_id=str(trace_id), limit=max(1, int(limit)))
            if isinstance(r, dict)
        ]


transcript: TranscriptManager = TranscriptManager()

__all__ = ["TranscriptManager", "transcript"]
