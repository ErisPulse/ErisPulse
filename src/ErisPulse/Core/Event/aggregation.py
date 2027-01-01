"""
ErisPulse 跨事件聚合原语

把分散在多个事件 / 异步链路中的结果按 ``correlation_id`` 汇聚到同一聚合条目：
发起方挂起等待全部部分到齐后自行执行融合（只执行一次，与各部分到达顺序无关），
响应方只投递不等待。

{!--< tips >!--}
1. ``await event.aggregate("ai", "rpc", correlation_id=cid, timeout=DEFAULT_AGGREGATE_TIMEOUT_SECS)``：挂起等待
   全部部分到齐；超时返回降级结果（``result.complete`` 为 False，``result.missing``
   列出缺失部分），``on_timeout="error"`` 时抛出 :class:`AggregateTimeoutError`
2. ``event.contribute("rpc", value, correlation_id=cid)``：只投递不等待；先于等待
   注册的投递会暂存，等待方注册时自动合并
3. 聚合条目按归属（owner）与平台（platform）登记，模块卸载 / 适配器关闭 / 框架
   关闭时自动取消并唤醒等待方（``result.cancelled`` 为 True，``result.reason``
   给出取消原因）
4. 跨服调用用 :func:`ErisPulse.runtime.context.capture_context` /
   :func:`~ErisPulse.runtime.context.restore_context` 携带 ``correlation_id``
{!--< /tips >!--}
"""

import asyncio
import time
from collections.abc import ItemsView, KeysView, Sequence
from typing import Any

from ...runtime.context import current_owner, current_trace_id
from ...runtime.metrics import metrics
from ..constants import AGGREGATE_RESULT_RETENTION_SECS
from ..i18n import i18n
from ..logger import logger
from .interaction import (
    REASON_CANCELLED,
    REASON_CLEARED,
    REASON_CONFLICT,
    REASON_OWNER_UNLOAD,
    REASON_PLATFORM_STOP,
    interaction,
)

# 聚合结论状态
AGGREGATE_STATUS_COMPLETED = "completed"
AGGREGATE_STATUS_TIMEOUT = "timeout"
AGGREGATE_STATUS_CANCELLED = "cancelled"

# 先到暂存与结算结论的容量上限：超出时淘汰最早的条目
_MAX_BUFFERED = 4096
_MAX_RETAINED = 4096


class AggregateResult:
    """
    跨事件聚合结论

    :attribute correlation_id: 聚合关联 ID
    :attribute parts: 已到达的部分（部分名 → 值）
    :attribute missing: 期望但未到达的部分名（超时 / 取消时非空）
    :attribute status: ``completed``（到齐）/ ``timeout``（超时）/ ``cancelled``（取消）
    :attribute reason: 取消原因（仅 ``status == "cancelled"`` 时有值）
    """

    __slots__ = ("correlation_id", "missing", "parts", "reason", "status")

    def __init__(
        self,
        correlation_id: str,
        parts: dict[str, Any],
        missing: Sequence[str],
        status: str = AGGREGATE_STATUS_COMPLETED,
        reason: str = "",
    ) -> None:
        self.correlation_id = correlation_id
        self.parts: dict[str, Any] = parts
        self.missing: tuple[str, ...] = tuple(missing)
        self.status = status
        self.reason = reason

    @property
    def complete(self) -> bool:
        """期望部分是否全部到齐"""
        return self.status == AGGREGATE_STATUS_COMPLETED

    @property
    def timed_out(self) -> bool:
        """是否因等待超时结束"""
        return self.status == AGGREGATE_STATUS_TIMEOUT

    @property
    def cancelled(self) -> bool:
        """是否因取消结束（归属卸载 / 平台关闭 / 冲突 / 全量清理 / 调用方取消）"""
        return self.status == AGGREGATE_STATUS_CANCELLED

    def __getitem__(self, part: str) -> Any:
        return self.parts[part]

    def get(self, part: str, default: Any = None) -> Any:
        """
        读取某部分的值

        :param part: 部分名
        :param default: 部分缺失时的返回值
        :return: 部分值；缺失时返回 default
        """
        return self.parts.get(part, default)

    def __contains__(self, part: object) -> bool:
        return part in self.parts

    def keys(self) -> KeysView[str]:
        """
        已到达的部分名视图

        :return: 部分名视图
        """
        return self.parts.keys()

    def items(self) -> ItemsView[str, Any]:
        """
        已到达的（部分名, 值）视图

        :return: （部分名, 值）视图
        """
        return self.parts.items()

    def as_dict(self) -> dict[str, Any]:
        """
        转换为纯字典（parts / missing 为副本，可直接序列化或记日志）

        :return: 含 correlation_id / parts / missing / status / reason 的字典
        """
        return {
            "correlation_id": self.correlation_id,
            "parts": dict(self.parts),
            "missing": list(self.missing),
            "status": self.status,
            "reason": self.reason,
        }

    def __repr__(self) -> str:
        return (
            f"<AggregateResult cid={self.correlation_id!r} status={self.status!r} "
            f"parts={sorted(self.parts)} missing={list(self.missing)}>"
        )


def _clone_result(result: AggregateResult) -> AggregateResult:
    """{!--< internal-use >!--} 复制结论对象与 parts 字典，避免调用方修改污染保留结论"""
    return AggregateResult(
        result.correlation_id,
        dict(result.parts),
        result.missing,
        result.status,
        result.reason,
    )


class _Entry:
    """{!--< internal-use >!--} 聚合等待条目（等待全部期望部分到齐）"""

    __slots__ = (
        "correlation_id",
        "created_at",
        "expected",
        "future",
        "owner",
        "parts",
        "platform",
        "result",
        "session_key",
        "settled",
        "trace_id",
    )

    def __init__(
        self,
        correlation_id: str,
        expected: tuple[str, ...],
        owner: str | None,
        platform: str | None,
        trace_id: str,
        session_key: str,
        created_at: float,
    ) -> None:
        self.correlation_id = correlation_id
        self.expected = expected
        self.owner = owner
        self.platform = platform
        self.trace_id = trace_id
        self.session_key = session_key
        self.created_at = created_at
        self.parts: dict[str, Any] = {}
        self.future: asyncio.Future[Any] | None = None
        self.settled: bool = False
        self.result: AggregateResult | None = None


class _Incoming:
    """{!--< internal-use >!--} 先于等待方注册到达的部分暂存（带归属与平台，卸载 / 停平台时清理）"""

    __slots__ = ("created_at", "owner", "parts", "platform")

    def __init__(
        self,
        created_at: float,
        owner: str | None = None,
        platform: str | None = None,
    ) -> None:
        self.created_at = created_at
        self.owner = owner
        self.platform = platform
        self.parts: dict[str, Any] = {}


class AggregationManager:
    """
    跨事件聚合管理器（模块级单例 ``aggregation``）

    维护三类索引：当前等待中的聚合条目（按 correlation_id 唯一）、尚未等到
    等待方的先到部分暂存、结算后的结论保留（供迟到的参与者读取）。
    活跃条目同时维护 owner / platform 反向索引，支持按维度精确取消；先到暂存
    同样记录归属与平台，随卸载 / 停平台清理。先到暂存与结算结论各设容量上限，
    超出时淘汰最早的条目。
    """

    def __init__(self) -> None:
        # 活跃等待条目：correlation_id -> _Entry
        self._waiting: dict[str, _Entry] = {}
        # 先到部分暂存：correlation_id -> _Incoming
        self._incoming: dict[str, _Incoming] = {}
        # 结算结论保留：correlation_id -> (AggregateResult, settled_at)
        self._settled: dict[str, tuple[AggregateResult, float]] = {}
        # 反向索引：owner -> {correlation_id} / platform -> {correlation_id}
        self._by_owner: dict[str, set[str]] = {}
        self._by_platform: dict[str, set[str]] = {}

    @property
    def inflight(self) -> int:
        """当前等待中的聚合条目数（O(1)，不触发过期清理）"""
        return len(self._waiting)

    # ==================== 索引维护 ====================

    def _index_add(self, entry: _Entry) -> None:
        """{!--< internal-use >!--} 将条目加入反向索引"""
        if entry.owner is not None:
            self._by_owner.setdefault(entry.owner, set()).add(entry.correlation_id)
        if entry.platform is not None:
            self._by_platform.setdefault(entry.platform, set()).add(entry.correlation_id)

    def _index_remove(self, entry: _Entry) -> None:
        """{!--< internal-use >!--} 将条目从反向索引移除"""
        if entry.owner is not None:
            keys = self._by_owner.get(entry.owner)
            if keys is not None:
                keys.discard(entry.correlation_id)
                if not keys:
                    del self._by_owner[entry.owner]
        if entry.platform is not None:
            keys = self._by_platform.get(entry.platform)
            if keys is not None:
                keys.discard(entry.correlation_id)
                if not keys:
                    del self._by_platform[entry.platform]

    @staticmethod
    def _evict_oldest(table: dict[str, Any], limit: int) -> None:
        """{!--< internal-use >!--} 淘汰超出容量上限的最早条目（dict 插入序即时间序）"""
        while len(table) > limit:
            table.pop(next(iter(table)), None)

    # ==================== 清理 ====================

    def sweep_expired(self, now: float | None = None) -> int:
        """
        清理超过保留时长的先到暂存与结算结论

        两张表均按时间序存入，从表头弹出过期条目遇到未过期即停（O(过期数)）。

        :param now: 参考时刻（monotonic 秒）；None 时取当前时刻
        :return: 移除的条目数
        """
        now = time.monotonic() if now is None else now
        retention = float(AGGREGATE_RESULT_RETENTION_SECS)
        removed = 0
        while self._incoming:
            cid, inc = next(iter(self._incoming.items()))
            if now - inc.created_at <= retention:
                break
            del self._incoming[cid]
            removed += 1
        while self._settled:
            cid, (_res, settled_at) = next(iter(self._settled.items()))
            if now - settled_at <= retention:
                break
            del self._settled[cid]
            removed += 1
        return removed

    # ==================== 等待方：开启与结算 ====================

    def open(
        self,
        event: Any,
        correlation_id: str,
        expected: Sequence[str],
        owner: str | None = None,
    ) -> _Entry:
        """
        开启聚合条目并登记等待方

        同一 ``correlation_id`` 已有活跃条目时，旧条目按 ``conflict`` 取消并唤醒
        其等待方，旧条目已收到的部分由新条目继承；已结算的旧结论被清除。
        先到的部分暂存在注册时自动合并。全部期望部分已就绪时立即结算。

        :param event: 发起等待的事件（取 trace_id / 会话键，用于诊断）
        :param correlation_id: 聚合关联 ID
        :param expected: 期望的部分名序列（不可为空，部分名不可为空串）
        :param owner: 归属者（模块名）；None 时取 current_owner 上下文
        :return: 新建的聚合条目
        :raises ValueError: 未提供任何期望部分或含空部分名时
        """
        expected_tuple = tuple(dict.fromkeys(expected))
        if not expected_tuple or any(not part for part in expected_tuple):
            raise ValueError(i18n.t("core.aggregation.requires_parts"))
        self.sweep_expired()
        now = time.monotonic()
        carry_parts: dict[str, Any] = {}
        old = self._waiting.get(correlation_id)
        if old is not None:
            carry_parts = dict(old.parts)
            self._settle(old, AGGREGATE_STATUS_CANCELLED, REASON_CONFLICT)
        self._settled.pop(correlation_id, None)
        if owner is None:
            owner = current_owner.get()
        platform = event.get("platform") if isinstance(event, dict) else None
        try:
            event_id = str(event.get("id") or "") if isinstance(event, dict) else ""
        except Exception:
            event_id = ""
        trace_id = event_id or (current_trace_id.get() or "")
        try:
            session_key = interaction.make_session_key(event)
        except Exception:
            session_key = ""
        entry = _Entry(
            correlation_id,
            expected_tuple,
            owner,
            platform,
            trace_id,
            session_key,
            now,
        )
        entry.future = asyncio.get_running_loop().create_future()
        incoming = self._incoming.pop(correlation_id, None)
        for part, value in carry_parts.items():
            entry.parts.setdefault(part, value)
        if incoming is not None:
            for part, value in incoming.parts.items():
                entry.parts.setdefault(part, value)
        self._waiting[correlation_id] = entry
        self._index_add(entry)
        metrics.inc("events.aggregate.created")
        if all(part in entry.parts for part in entry.expected):
            self._settle(entry, AGGREGATE_STATUS_COMPLETED)
        return entry

    def _settle(self, entry: _Entry, status: str, reason: str = "") -> AggregateResult:
        """{!--< internal-use >!--} 结算条目：生成结论、投递等待方并记账"""
        if entry.settled and entry.result is not None:
            return entry.result
        entry.settled = True
        self._waiting.pop(entry.correlation_id, None)
        self._index_remove(entry)
        missing = tuple(p for p in entry.expected if p not in entry.parts)
        result = AggregateResult(
            entry.correlation_id, dict(entry.parts), missing, status, reason
        )
        entry.result = result
        # 保留结论存独立副本并刷新到表尾（维持缺插入序 = 时间序）；对外 get_result 再复制
        self._settled.pop(entry.correlation_id, None)
        self._settled[entry.correlation_id] = (_clone_result(result), time.monotonic())
        self._evict_oldest(self._settled, _MAX_RETAINED)
        if status == AGGREGATE_STATUS_COMPLETED:
            metrics.inc("events.aggregate.completed")
        elif status == AGGREGATE_STATUS_TIMEOUT:
            metrics.inc("events.aggregate.timed_out")
        elif status == AGGREGATE_STATUS_CANCELLED:
            metrics.inc("events.aggregate.cancelled")
        fut = entry.future
        if fut is not None and not fut.done():
            fut.set_result(result)
        return result

    async def wait(self, entry: _Entry, timeout: float | None) -> AggregateResult:
        """
        等待聚合条目结算

        到齐 / 超时 / 被取消均以结论对象返回；调用方任务被取消时条目按
        ``cancelled`` 收尾并向上传播 ``CancelledError``（条目已因归属卸载 /
        平台关闭 / 冲突等先行结算时保留对应结论，可用 :meth:`get_result` 读取）。

        :param entry: :meth:`open` 返回的条目
        :param timeout: 超时秒数；None 表示不限时
        :return: 聚合结论
        """
        if entry.settled and entry.result is not None:
            return entry.result
        fut = entry.future
        if fut is None:
            return self._settle(entry, AGGREGATE_STATUS_CANCELLED, REASON_CANCELLED)
        try:
            done, _pending = await asyncio.wait({fut}, timeout=timeout)
        except BaseException:
            if not entry.settled:
                self._settle(entry, AGGREGATE_STATUS_CANCELLED, REASON_CANCELLED)
            raise
        if not done and not entry.settled:
            self._settle(entry, AGGREGATE_STATUS_TIMEOUT)
        if entry.result is None:
            return self._settle(entry, AGGREGATE_STATUS_CANCELLED, REASON_CANCELLED)
        return entry.result

    def abandon(self, entry: _Entry) -> None:
        """{!--< internal-use >!--} 等待方退出兜底：条目仍未结算时按 cancelled 收尾"""
        if not entry.settled:
            self._settle(entry, AGGREGATE_STATUS_CANCELLED, REASON_CANCELLED)

    # ==================== 响应方：投递 ====================

    def contribute(
        self,
        correlation_id: str,
        part: str,
        value: Any = None,
        *,
        owner: str | None = None,
        platform: str | None = None,
    ) -> bool:
        """
        投递聚合的一部分结果（只投递不等待）

        等待方尚未注册时暂存该部分（保留时长见 ``AGGREGATE_RESULT_RETENTION_SECS``，
        同时记录归属与平台，卸载 / 停平台时一并清理），等待方注册时自动合并；
        同一轮内重复投递同一部分返回 False；条目已结算后再次投递开启下一轮
        聚合（旧结论清除）。

        :param correlation_id: 聚合关联 ID
        :param part: 部分名
        :param value: 部分结果值
        :param owner: 归属者；None 时取 current_owner 上下文
        :param platform: 平台名称（事件投递时由 Event.contribute 带入）
        :return: 是否被接受（False = 同一轮重复部分 / 参数为空）
        """
        if not correlation_id or not part:
            return False
        now = time.monotonic()
        self.sweep_expired(now)
        entry = self._waiting.get(correlation_id)
        if entry is not None:
            if entry.settled or part in entry.parts:
                return False
            entry.parts[part] = value
            if all(p in entry.parts for p in entry.expected):
                self._settle(entry, AGGREGATE_STATUS_COMPLETED)
            return True
        # 已结算后再次投递视为下一轮聚合的先到部分，旧结论清除
        self._settled.pop(correlation_id, None)
        incoming = self._incoming.get(correlation_id)
        if incoming is None:
            incoming = _Incoming(
                now,
                owner=owner if owner is not None else current_owner.get(),
                platform=platform,
            )
            self._incoming[correlation_id] = incoming
            self._evict_oldest(self._incoming, _MAX_BUFFERED)
        else:
            if incoming.owner is None and owner is not None:
                incoming.owner = owner
            if incoming.owner is None:
                incoming.owner = current_owner.get()
            if incoming.platform is None and platform is not None:
                incoming.platform = platform
        if part in incoming.parts:
            return False
        incoming.parts[part] = value
        return True

    # ==================== 取消与查询 ====================

    def cancel(self, correlation_id: str, reason: str = REASON_CANCELLED) -> bool:
        """
        取消指定聚合条目的等待

        :param correlation_id: 聚合关联 ID
        :param reason: 取消原因
        :return: 是否存在并取消了条目
        """
        entry = self._waiting.get(correlation_id)
        if entry is None:
            return False
        self._settle(entry, AGGREGATE_STATUS_CANCELLED, reason)
        return True

    def cancel_by_owner(self, owner: str) -> int:
        """
        按归属者取消所有挂起的聚合等待并清理归属该者的先到暂存（模块卸载链路调用）

        :param owner: 归属者（模块名）
        :return: 清除的条目数量（等待条目 + 先到暂存条目）
        """
        count = 0
        for cid in list(self._by_owner.get(owner, ())):
            entry = self._waiting.get(cid)
            if entry is not None:
                self._settle(entry, AGGREGATE_STATUS_CANCELLED, REASON_OWNER_UNLOAD)
                count += 1
        for cid in [
            cid for cid, inc in self._incoming.items() if inc.owner == owner
        ]:
            del self._incoming[cid]
            count += 1
        if count:
            logger.trace(
                i18n.t("core.aggregation.cancelled_owner", owner=owner, count=count)
            )
        return count

    def cancel_by_platform(self, platform: str) -> int:
        """
        按平台取消所有挂起的聚合等待并清理归属该平台的先到暂存（适配器关闭链路调用）

        :param platform: 平台名称
        :return: 清除的条目数量（等待条目 + 先到暂存条目）
        """
        count = 0
        for cid in list(self._by_platform.get(platform, ())):
            entry = self._waiting.get(cid)
            if entry is not None:
                self._settle(entry, AGGREGATE_STATUS_CANCELLED, REASON_PLATFORM_STOP)
                count += 1
        for cid in [
            cid for cid, inc in self._incoming.items() if inc.platform == platform
        ]:
            del self._incoming[cid]
            count += 1
        if count:
            logger.trace(
                i18n.t(
                    "core.aggregation.cancelled_platform",
                    platform=platform,
                    count=count,
                )
            )
        return count

    def clear(self) -> int:
        """
        清除全部聚合状态（框架关闭 / 全量清理链路调用）

        :return: 被取消的活跃条目数量
        """
        count = len(self._waiting)
        for entry in list(self._waiting.values()):
            self._settle(entry, AGGREGATE_STATUS_CANCELLED, REASON_CLEARED)
        self._incoming.clear()
        self._settled.clear()
        return count

    def get_result(self, correlation_id: str) -> AggregateResult | None:
        """
        读取最近一次结算的聚合结论（保留期内有效）

        迟到的参与者 / 排查侧据此查看聚合是到齐、超时还是被取消；返回结论对象
        的 ``parts`` 为副本，修改不影响保留结论。

        :param correlation_id: 聚合关联 ID
        :return: 聚合结论；不存在或已过保留期时返回 None
        """
        self.sweep_expired()
        item = self._settled.get(correlation_id)
        return _clone_result(item[0]) if item is not None else None

    def counts(self) -> dict[str, Any]:
        """
        获取聚合状态统计（诊断用）

        :return: 含 inflight / buffered / retained / owners 计数的字典

        :example:
        >>> sdk.aggregation.counts()
        {'inflight': 1, 'buffered': 0, 'retained': 3, 'owners': {'Chat': 1}}
        """
        self.sweep_expired()
        owners: dict[str, int] = {}
        for entry in self._waiting.values():
            if entry.owner is not None:
                owners[entry.owner] = owners.get(entry.owner, 0) + 1
        return {
            "inflight": len(self._waiting),
            "buffered": len(self._incoming),
            "retained": len(self._settled),
            "owners": owners,
        }

    def pending_for_trace(self, trace_id: str) -> list[dict[str, Any]]:
        """
        查询某条事件链路正在等待的聚合条目（explain_trace 诊断用）

        :param trace_id: 事件链路 ID
        :return: 条目摘要列表（correlation_id / missing / received / owner / session_key）
        """
        pending: list[dict[str, Any]] = []
        if not trace_id:
            return pending
        for entry in self._waiting.values():
            if entry.trace_id != trace_id:
                continue
            pending.append(
                {
                    "correlation_id": entry.correlation_id,
                    "missing": [p for p in entry.expected if p not in entry.parts],
                    "received": sorted(entry.parts.keys()),
                    "owner": entry.owner,
                    "session_key": entry.session_key,
                }
            )
        return pending

    def __repr__(self) -> str:
        return (
            f"<AggregationManager inflight={len(self._waiting)} "
            f"buffered={len(self._incoming)} owners={len(self._by_owner)}>"
        )


aggregation: AggregationManager = AggregationManager()

__all__ = [
    "AGGREGATE_STATUS_CANCELLED",
    "AGGREGATE_STATUS_COMPLETED",
    "AGGREGATE_STATUS_TIMEOUT",
    "AggregateResult",
    "AggregationManager",
    "aggregation",
]
