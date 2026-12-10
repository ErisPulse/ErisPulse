"""
ErisPulse 事件台账模块

API 调用 / 入站非消息事件 / 连接状态的统一落库与查询，存储于独立表
``records``，供面板时间线与审计类消费方一次查询出完整时间线。

三类记录来源（经 lifecycle 订阅，装配见 :meth:`RecordsManager.attach`）：

1. ``api.call``——适配器 API 调用的统一出口（动作 / 状态 / 耗时 / 脱敏参数摘要）
2. ``adapter.event.receive``——入站非消息事件（notice / request 等；消息类
   事件在会话收件箱，此处不重复归档；meta 心跳类默认不归档）
3. ``adapter.status.change`` / ``adapter.bot.online`` / ``adapter.bot.offline`` /
   ``server.websocket.connect`` / ``server.websocket.disconnect``——连接状态

写入路径为"内存缓冲 + 后台批量落盘"（与会话收件箱同构）：``record`` 仅入队
（微秒级，不阻塞调用热路径），后台任务按时间阈值批量事务提交；查询接口自动
合并未落盘的缓冲行（同进程读你的写）。

配置节 ``ErisPulse.records``：enabled / api / connection / events / meta_events /
max_rows / ttl_hours。参数摘要与 detail 均为有界脱敏形态（键名保留、值截断、
敏感键掩码），不落原始参数全文。

{!--< tips >!--}
1. API 参数只留脱敏摘要，不落原始值——排障需要全文时在适配器侧日志查
2. 消息正文全文在会话收件箱（transcript），台账只留事件的有界摘要
3. 心跳类 meta 事件默认不归档（量大且无排障价值），按配置开启
{!--< /tips >!--}
"""

import asyncio
import json
import re
import threading
import time
from collections import deque
from typing import Any

from ..runtime.frame_config import get_erispulse_config
from ..runtime.tasks import spawn_background
from .Bases.storage import _PreJoinExitHooks
from .constants import (
    DEFAULT_RECORDS_API,
    DEFAULT_RECORDS_CONNECTION,
    DEFAULT_RECORDS_ENABLED,
    DEFAULT_RECORDS_EVENTS,
    DEFAULT_RECORDS_MAX_ROWS,
    DEFAULT_RECORDS_META_EVENTS,
    DEFAULT_RECORDS_TTL_HOURS,
    RECORDS_BUFFER_MAX_ROWS,
    RECORDS_DETAIL_MAX_CHARS,
    RECORDS_EVENT_FIELDS_MAX_COUNT,
    RECORDS_EVENT_TEXT_MAX_CHARS,
    RECORDS_EXIT_FLUSH_TIMEOUT_SECS,
    RECORDS_FLUSH_INTERVAL_SECS,
    RECORDS_FLUSH_MAX_BATCH,
    RECORDS_OWNER,
    RECORDS_PARAM_MAX_CHARS,
    RECORDS_RETENTION_INTERVAL,
    RECORDS_TABLE,
)
from .i18n import i18n
from .lifecycle import lifecycle
from .logger import logger
from .storage import storage

__all__ = ["RecordsManager", "records"]

# 事件体摘要中的敏感键模式：命中即掩码（与 ApiDSL 参数摘要同一契约口径）
_SECRET_FIELD_RE = re.compile(
    r"token|password|passwd|secret|authorization|credential|api_?key|access_?key",
    re.IGNORECASE,
)


class RecordsManager:
    """
    事件台账管理器

    以 ``kind + name + ts`` 为骨架记录框架运行事件（API 调用 / 入站事件 /
    连接状态），支持全表行数上限与 TTL 双重保留策略。查询接口自动合并
    未落盘的缓冲行。
    """

    # 保留策略：每 N 次落盘触发一次裁剪
    _RETENTION_INTERVAL = RECORDS_RETENTION_INTERVAL
    # 退出兜底刷盘的看门狗上限（秒）：超时放弃，保证进程退出不被存储桥阻塞
    _exit_flush_timeout: float = RECORDS_EXIT_FLUSH_TIMEOUT_SECS

    def __init__(self):
        self._table_ready: bool = False
        self._append_count: int = 0
        self._attached: bool = False
        self._next_retention_at: int = self._RETENTION_INTERVAL
        self._buffer: deque[dict[str, Any]] = deque()
        self._buffer_lock = threading.Lock()
        self._flusher_started: bool = False
        self._flushing: bool = False
        self._exit_flush_registered: bool = False
        self._hooks_registered: bool = False
        self._cfg_cache: dict[str, Any] | None = None

    # ==================== 配置 ====================

    def _config(self) -> dict[str, Any]:
        """{!--< internal-use >!--} 读取 records 配置节（轻量缓存，配置事件失效）"""
        if self._cfg_cache is not None:
            return self._cfg_cache
        try:
            cfg = get_erispulse_config().get("records", {})
            cfg = cfg if isinstance(cfg, dict) else {}
        except Exception:
            cfg = {}
        self._cfg_cache = cfg
        self._ensure_hooks()
        return cfg

    def _invalidate_config_cache(self, data: Any = None) -> None:
        """{!--< internal-use >!--} records 相关配置写入 / 配置重载时失效缓存"""
        key = data.get("key") if isinstance(data, dict) else None
        key = key if isinstance(key, str) else ""
        if not key or key.startswith("ErisPulse.records"):
            self._cfg_cache = None

    def _ensure_hooks(self) -> None:
        """{!--< internal-use >!--} 惰性注册配置失效监听与退出刷盘（各一次）"""
        if self._hooks_registered:
            return
        self._hooks_registered = True
        lifecycle.on("config.set")(self._invalidate_config_cache)
        lifecycle.on("config.updated")(self._invalidate_config_cache)
        if not self._exit_flush_registered:
            self._exit_flush_registered = True
            # 登记在存储退出钩子序列内：刷盘须早于存储连接停止
            try:
                _PreJoinExitHooks.register_flusher(self._flush_on_exit)
            except Exception as e:
                logger.debug(f"records exit flush registration failed: {e!r}")

    def _flush_on_exit(self) -> None:
        """
        {!--< internal-use >!--}
        进程退出兜底：同步刷掉未落盘缓冲

        以看门狗线程限时执行——解释器收尾阶段存储同步桥的后台线程可能已
        无法调度，超时即放弃（至多丢一批缓冲），保证退出必然完成。
        """

        def _run():
            try:
                self.flush()
            except Exception as e:
                logger.trace(f"records exit flush failed: {e!r}")

        watchdog = threading.Thread(
            target=_run, daemon=True, name="records-exit-flush"
        )
        watchdog.start()
        watchdog.join(timeout=self._exit_flush_timeout)

    @property
    def enabled(self) -> bool:
        """是否启用事件台账（ErisPulse.records.enabled）"""
        return bool(self._config().get("enabled", DEFAULT_RECORDS_ENABLED))

    # ==================== 生命周期订阅 ====================

    def attach(self) -> None:
        """
        订阅台账数据源事件（Core 装配点调用；幂等）

        覆盖三类数据源：``api.call``（API 调用统一出口）、
        ``adapter.event.receive``（入站事件）、连接状态事件族。未启用时
        同样注册——enabled 判定在回调内，配置热开启即时生效。

        :example:
        >>> records.attach()
        """
        if self._attached:
            return
        self._attached = True
        for event_name, handler in (
            ("api.call", self._on_api_call),
            ("adapter.event.receive", self._on_event_receive),
            ("adapter.status.change", self._on_connection),
            ("adapter.bot.online", self._on_connection),
            ("adapter.bot.offline", self._on_connection),
            ("server.websocket.connect", self._on_websocket),
            ("server.websocket.disconnect", self._on_websocket),
        ):
            try:
                lifecycle.register(event_name, handler)
            except Exception as e:
                logger.debug(f"records subscribe {event_name} failed: {e!r}")

    def _on_api_call(self, data: Any) -> None:
        """{!--< internal-use >!--} api.call 钩子：归档 API 调用（ErisPulse.records.api）"""
        if not self.enabled or not isinstance(data, dict):
            return
        if not bool(self._config().get("api", DEFAULT_RECORDS_API)):
            return
        detail: dict[str, Any] = {}
        if data.get("params"):
            detail["params"] = data.get("params")
        if data.get("error"):
            detail["error"] = str(data.get("error"))
        self.record(
            "api",
            str(data.get("action") or ""),
            direction="out",
            platform=str(data.get("platform") or ""),
            status=str(data.get("status") or ""),
            duration_ms=data.get("duration_ms"),
            detail=detail,
            trace_id=str(data.get("trace_id") or ""),
        )

    def _on_event_receive(self, data: Any) -> None:
        """{!--< internal-use >!--} adapter.event.receive 钩子：归档入站非消息事件"""
        if not self.enabled or not isinstance(data, dict):
            return
        if not bool(self._config().get("events", DEFAULT_RECORDS_EVENTS)):
            return
        event_type = str(data.get("event_type") or "")
        # 消息类事件在会话收件箱（transcript）归档，台账不重复落库
        if event_type == "message":
            return
        # meta 心跳类量级大且无排障价值：默认不归档，配置显式开启才落库
        if event_type == "meta" and not bool(
            self._config().get("meta_events", DEFAULT_RECORDS_META_EVENTS)
        ):
            return
        body = data.get("event")
        detail = self._event_detail(body if isinstance(body, dict) else {})
        self.record(
            "event",
            event_type or str(data.get("raw_event_type") or ""),
            direction="in",
            platform=str(data.get("platform") or ""),
            status="ok",
            detail=detail,
            trace_id=str(data.get("_trace_id") or ""),
        )

    def _event_detail(self, body: dict[str, Any]) -> dict[str, Any]:
        """
        {!--< internal-use >!--}
        入站事件的有界摘要（detail 用）

        保留定位字段（detail_type / sub_type / 目标 ID）与 alt 文本截断；
        其余字段做脱敏采样（键名保留、值截断、敏感键掩码、数量封顶）。
        """
        detail: dict[str, Any] = {}
        for key in ("detail_type", "sub_type", "user_id", "group_id", "self_id"):
            value = body.get(key)
            if value not in (None, ""):
                detail[key] = str(value)[:RECORDS_PARAM_MAX_CHARS]
        alt = str(body.get("alt_message") or "")
        if alt:
            detail["alt_message"] = alt[:RECORDS_EVENT_TEXT_MAX_CHARS]
        known = set(detail) | {"message", "alt_message", "platform", "time", "id", "type"}
        sampled: dict[str, str] = {}
        for key, value in body.items():
            if len(sampled) >= RECORDS_EVENT_FIELDS_MAX_COUNT:
                break
            if key in known or key.startswith("_"):
                continue
            text = "***" if _SECRET_FIELD_RE.search(key) else str(value)
            sampled[str(key)] = text[:RECORDS_PARAM_MAX_CHARS]
        if sampled:
            detail["fields"] = sampled
        return detail

    def _on_connection(self, data: Any) -> None:
        """{!--< internal-use >!--} 适配器状态 / Bot 上下线钩子：归档连接记录"""
        if not self.enabled or not isinstance(data, dict):
            return
        if not bool(self._config().get("connection", DEFAULT_RECORDS_CONNECTION)):
            return
        name = str(data.get("status") or "")
        if data.get("bot_id"):
            name = f"{name}:{data.get('bot_id')}" if name else str(data.get("bot_id"))
        detail = {
            k: str(v)[:RECORDS_PARAM_MAX_CHARS]
            for k, v in data.items()
            if k not in ("platform", "status") and v not in (None, "") and not k.startswith("_")
        }
        self.record(
            "connection",
            name,
            platform=str(data.get("platform") or ""),
            status=str(data.get("status") or ""),
            detail=detail,
        )

    def _on_websocket(self, data: Any) -> None:
        """{!--< internal-use >!--} WebSocket 连接 / 断开钩子：归档连接记录"""
        if not self.enabled or not isinstance(data, dict):
            return
        if not bool(self._config().get("connection", DEFAULT_RECORDS_CONNECTION)):
            return
        detail = {
            k: str(v)[:RECORDS_PARAM_MAX_CHARS]
            for k, v in data.items()
            if v not in (None, "") and not k.startswith("_")
        }
        self.record(
            "connection",
            str(data.get("path") or ""),
            platform=str(data.get("module_name") or ""),
            status=str(data.get("reason") or "connected"),
            detail=detail,
        )

    # ==================== 存储 ====================

    def _ensure_table(self) -> bool:
        """{!--< internal-use >!--} 惰性建表"""
        if self._table_ready:
            return True
        try:
            if not storage.HasTable(RECORDS_TABLE):
                storage.CreateTable(
                    RECORDS_TABLE,
                    {
                        "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
                        "kind": "TEXT NOT NULL",
                        "direction": "TEXT DEFAULT ''",
                        "platform": "TEXT DEFAULT ''",
                        "name": "TEXT DEFAULT ''",
                        "status": "TEXT DEFAULT ''",
                        "duration_ms": "REAL DEFAULT 0",
                        "detail": "TEXT DEFAULT '{}'",
                        "trace_id": "TEXT DEFAULT ''",
                        "ts": "REAL NOT NULL",
                    },
                )
            self._table_ready = True
            return True
        except Exception as e:
            # warning 起步：建表失败意味着后续写入持续失败（缓冲回插挤占
            # 内存），必须可见；刷盘间隔天然限频
            logger.warning(i18n.t("core.records.table_failed", error=e))
            return False

    async def _aensure_table(self) -> bool:
        """{!--< internal-use >!--} 惰性建表（异步路径，flusher 使用）"""
        if self._table_ready:
            return True
        try:
            if not await storage.aHasTable(RECORDS_TABLE):
                await storage.aCreateTable(
                    RECORDS_TABLE,
                    {
                        "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
                        "kind": "TEXT NOT NULL",
                        "direction": "TEXT DEFAULT ''",
                        "platform": "TEXT DEFAULT ''",
                        "name": "TEXT DEFAULT ''",
                        "status": "TEXT DEFAULT ''",
                        "duration_ms": "REAL DEFAULT 0",
                        "detail": "TEXT DEFAULT '{}'",
                        "trace_id": "TEXT DEFAULT ''",
                        "ts": "REAL NOT NULL",
                    },
                )
            # 查询 / 保留策略索引；方言不支持时跳过（debug 留痕）
            try:
                for idx_sql in (
                    f"CREATE INDEX IF NOT EXISTS idx_records_kind_ts ON {RECORDS_TABLE} (kind, ts)",
                    f"CREATE INDEX IF NOT EXISTS idx_records_trace ON {RECORDS_TABLE} (trace_id)",
                ):
                    await storage._execute_query("dml", idx_sql, [])
            except Exception as e:
                logger.debug(f"records index creation skipped: {e!r}")
            self._table_ready = True
            return True
        except Exception as e:
            logger.warning(i18n.t("core.records.table_failed", error=e))
            return False

    async def _retention(self, max_rows: int, ttl_hours: float) -> None:
        """{!--< internal-use >!--} 保留策略：全表行数上限（保留最新）+ 全局 TTL"""
        try:
            if max_rows > 0:
                # 派生表包裹 LIMIT 子查询：MySQL/MariaDB 不支持 IN 子查询内直接 LIMIT
                await storage.Table(RECORDS_TABLE).Delete().Where(
                    "id NOT IN (SELECT id FROM (SELECT id FROM "
                    + RECORDS_TABLE
                    + " ORDER BY id DESC LIMIT ?) AS _keep)",
                    max_rows,
                ).aExecute()
            if ttl_hours > 0:
                cutoff = time.time() - ttl_hours * 3600.0
                await storage.Table(RECORDS_TABLE).Delete().Where("ts < ?", cutoff).aExecute()
        except Exception as e:
            logger.trace(i18n.t("core.records.retention_failed", error=e))

    def _effective_retention(self) -> tuple[int, float]:
        """{!--< internal-use >!--} 生效保留策略（配置读取）"""
        cfg = self._config()
        try:
            max_rows = int(cfg.get("max_rows", DEFAULT_RECORDS_MAX_ROWS))
        except (TypeError, ValueError):
            max_rows = DEFAULT_RECORDS_MAX_ROWS
        try:
            ttl_hours = float(cfg.get("ttl_hours", DEFAULT_RECORDS_TTL_HOURS))
        except (TypeError, ValueError):
            ttl_hours = DEFAULT_RECORDS_TTL_HOURS
        return max_rows, ttl_hours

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
            spawn_background(self._flush_loop(), owner=RECORDS_OWNER)
        except Exception:
            with self._buffer_lock:
                self._flusher_started = False

    async def _flush_loop(self) -> None:
        """{!--< internal-use >!--} 周期刷盘循环：按时间阈值批量提交，积压时连续排空"""
        while True:
            await asyncio.sleep(RECORDS_FLUSH_INTERVAL_SECS)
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
                logger.warning(i18n.t("core.records.flush_loop_error", error=e))

    def _take_batch(self) -> list[dict[str, Any]]:
        """{!--< internal-use >!--} 从缓冲头部取一批待落盘行"""
        with self._buffer_lock:
            n = min(len(self._buffer), RECORDS_FLUSH_MAX_BATCH)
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
                await storage.Table(RECORDS_TABLE).InsertMulti(rows).aExecute()
        except asyncio.CancelledError:
            self._requeue(rows)
            raise
        except Exception as e:
            self._requeue(rows)
            # warning 起步：数据写入失败必须可见（刷盘间隔天然限频）
            logger.warning(i18n.t("core.records.append_failed", error=e))
            return False

        self._append_count += len(rows)
        while self._append_count >= self._next_retention_at:
            self._next_retention_at = self._append_count + self._RETENTION_INTERVAL
            max_rows, ttl_hours = self._effective_retention()
            await self._retention(max_rows, ttl_hours)
        return True

    def _requeue(self, rows: list[dict[str, Any]]) -> None:
        """{!--< internal-use >!--} 落盘失败 / 被取消时把批次回插缓冲头部（保证不丢）"""
        with self._buffer_lock:
            self._buffer.extendleft(reversed(rows))

    async def aflush(self) -> int:
        """
        异步刷掉当前全部未落盘缓冲

        :return: 实际落盘的记录数

        :example:
        >>> await records.aflush()
        """
        count = 0
        while True:
            with self._buffer_lock:
                pending = len(self._buffer)
            if not pending:
                break
            if not await self._flush_async():
                break
            count += min(pending, RECORDS_FLUSH_MAX_BATCH)
        return count

    def flush(self) -> int:
        """
        同步刷掉当前全部未落盘缓冲（进程退出兜底 / 手动调用）

        :return: 实际落盘的记录数

        :example:
        >>> records.flush()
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
                        storage.Table(RECORDS_TABLE).InsertMulti(rows).Execute()
                except Exception as e:
                    self._requeue(rows)
                    # warning 起步：数据写入失败必须可见
                    logger.warning(i18n.t("core.records.append_failed", error=e))
                    break
                count += len(rows)
            return count
        finally:
            self._flushing = False

    # ==================== 写入与查询 ====================

    def record(
        self,
        kind: str,
        name: str,
        *,
        direction: str = "",
        platform: str = "",
        status: str = "",
        duration_ms: Any = None,
        detail: dict[str, Any] | None = None,
        trace_id: str = "",
    ) -> bool:
        """
        记录一条台账（仅入内存缓冲即返回，由后台任务批量落盘）

        :param kind: 记录类别（"api" / "event" / "connection"）
        :param name: 动作名或事件类型
        :param direction: 方向（"in" / "out"；连接类为空）
        :param platform: 平台名
        :param status: 结果状态（ok / failed / denied 等）
        :param duration_ms: 耗时（毫秒；不适用时 None）
        :param detail: 有界摘要（自动序列化、脱敏键已在来源侧处理）
        :param trace_id: 链路 ID
        :return: 是否接受（未启用时返回 False；缓冲超限时淘汰最旧行）

        :example:
        >>> records.record("api", "get_user_info", direction="out", status="ok")
        """
        if not self.enabled:
            return False

        # PostgreSQL 文本不接受 NUL 字节：含毒行会让整批刷盘永久失败，入缓冲前剥除
        name = str(name or "").replace("\x00", "")
        platform = str(platform or "").replace("\x00", "")
        trace_id = str(trace_id or "").replace("\x00", "")
        status = str(status or "").replace("\x00", "")

        detail_text = "{}"
        try:
            detail_text = json.dumps(detail or {}, ensure_ascii=False, default=str)
        except Exception:
            detail_text = "{}"
        detail_text = detail_text.replace("\x00", "")
        if len(detail_text) > RECORDS_DETAIL_MAX_CHARS:
            # 截断不得切烂 JSON 结构：降级为单键字符串（仍可解析、保留前缀内容）
            detail_text = json.dumps(
                {"_truncated": detail_text[:RECORDS_DETAIL_MAX_CHARS]},
                ensure_ascii=False,
            )

        with self._buffer_lock:
            if len(self._buffer) >= RECORDS_BUFFER_MAX_ROWS:
                self._buffer.popleft()  # 存储不可用时的积压保护：淘汰最旧行
            self._buffer.append(
                {
                    "kind": str(kind or ""),
                    "direction": str(direction or ""),
                    "platform": platform,
                    "name": name,
                    "status": status,
                    "duration_ms": float(duration_ms) if duration_ms is not None else 0.0,
                    "detail": detail_text,
                    "trace_id": trace_id,
                    "ts": time.time(),
                }
            )
        self._ensure_flusher()
        return True

    def _merged(
        self,
        rows: list[dict[str, Any]],
        *,
        kind: str | None = None,
        platform: str | None = None,
        trace_id: str | None = None,
        since_ts: float | None = None,
        limit: int,
    ) -> list[dict[str, Any]]:
        """
        {!--< internal-use >!--} 合并数据库行与未落盘缓冲行（read-your-writes）
        """
        merged = list(rows)
        with self._buffer_lock:
            buffered = list(self._buffer)
        for r in buffered:
            if kind is not None and r.get("kind") != kind:
                continue
            if platform is not None and r.get("platform") != platform:
                continue
            if trace_id is not None and r.get("trace_id") != trace_id:
                continue
            if since_ts is not None and float(r.get("ts") or 0.0) <= since_ts:
                continue
            merged.append(r)
        merged.sort(
            key=lambda r: (
                float(r.get("ts") or 0.0),
                r.get("id") if r.get("id") is not None else float("inf"),
            )
        )
        if limit > 0 and len(merged) > limit:
            merged = merged[-limit:]
        return merged

    @staticmethod
    def _parse_detail(raw: Any) -> dict[str, Any]:
        """{!--< internal-use >!--} detail JSON 文本 → 字典（损坏回退空表）"""
        if isinstance(raw, dict):
            return raw
        try:
            parsed = json.loads(str(raw or "{}"))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def query(
        self,
        *,
        kind: str | None = None,
        platform: str | None = None,
        trace_id: str | None = None,
        seconds: float | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """
        查询台账（按时间升序，含未落盘的缓冲行）

        :param kind: 类别过滤（"api" / "event" / "connection"；None 不过滤）
        :param platform: 平台名过滤（None 不过滤）
        :param trace_id: 链路 ID 过滤（None 不过滤）
        :param seconds: 回溯时长（秒；None 全表）
        :param limit: 最大返回条数（返回最新的 limit 条）
        :return: 记录列表（kind / direction / platform / name / status /
                 duration_ms / detail / trace_id / ts）

        :example:
        >>> records.query(kind="api", seconds=3600)
        >>> records.query(trace_id="abc123", limit=50)
        """
        cutoff = time.time() - max(0.0, float(seconds)) if seconds is not None else None
        rows: list[dict[str, Any]] = []
        if self._ensure_table():
            try:
                query: Any = storage.Table(RECORDS_TABLE).Select(
                    "id", "kind", "direction", "platform", "name", "status",
                    "duration_ms", "detail", "trace_id", "ts",
                )
                if kind is not None:
                    query = query.Where("kind = ?", kind)
                if platform is not None:
                    query = query.Where("platform = ?", platform)
                if trace_id is not None:
                    query = query.Where("trace_id = ?", trace_id)
                if cutoff is not None:
                    query = query.Where("ts > ?", cutoff)
                result: Any = (
                    query.OrderBy("ts", desc=True)
                    .OrderBy("id", desc=True)
                    .Limit(max(1, int(limit)))
                    .ToDict()
                    .Execute()
                )
                rows = result if isinstance(result, list) else []
            except Exception as e:
                logger.trace(i18n.t("core.records.get_failed", error=e))
                rows = []
        return [
            {
                "kind": r.get("kind", ""),
                "direction": r.get("direction", ""),
                "platform": r.get("platform", ""),
                "name": r.get("name", ""),
                "status": r.get("status", ""),
                "duration_ms": r.get("duration_ms", 0.0),
                "detail": self._parse_detail(r.get("detail")),
                "trace_id": r.get("trace_id", ""),
                "ts": r.get("ts", 0.0),
            }
            for r in self._merged(
                rows, kind=kind, platform=platform, trace_id=trace_id,
                since_ts=cutoff, limit=max(1, int(limit)),
            )
            if isinstance(r, dict)
        ]


records: RecordsManager = RecordsManager()
