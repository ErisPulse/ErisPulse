"""
ErisPulse 会话级串行执行队列

同一会话键的消息事件按到达顺序执行：下一个事件的处理器，在前一个事件的处理器
全部结束、或全部停在交互等待（``wait_reply`` / ``select`` / ``aggregate``）上之后
才开始。

{!--< tips >!--}
1. 默认关闭；``ErisPulse.framework.serial_sessions`` 开启后对全部消息事件生效，
   会话键口径由 ``ErisPulse.framework.serial_scope`` 指定
2. 处理器停在交互等待上时自动让出会话执行权，结果到达后重新排回——交互式流程
   不会被同会话的串行阻塞
3. 回合内并发执行的处理器各自持有成员资格，回合的桥接方在等待它们期间同样让出
{!--< /tips >!--}
"""

import asyncio
import math
from collections.abc import Awaitable, Iterable
from typing import Any

from ...runtime.context import current_owner, current_serial_turn
from ...runtime.frame_config import get_framework_value
from ...runtime.metrics import metrics
from ..constants import (
    DEFAULT_SERIAL_MAX_HOLD_SECS,
    DEFAULT_SERIAL_SCOPE,
    SERIAL_SCOPE_SESSION,
)
from ..i18n import i18n
from ..logger import logger
from ..scope import ScopeManager
from .session_type import get_send_type_and_target_id


class _Member:
    """{!--< internal-use >!--} 回合成员：回合内执行的一个任务，或其中派生并停在交互等待上的任务"""

    __slots__ = ("parked", "waiter")

    def __init__(self) -> None:
        self.parked: bool = False
        self.waiter: asyncio.Future[None] | None = None


class _SerialTurn:
    """{!--< internal-use >!--} 一个事件在其会话队列中的一轮执行"""

    __slots__ = (
        "_abort_exc",
        "_acquire_task",
        "_acquiring",
        "_closed",
        "_epoch",
        "_expected",
        "_hold_limit",
        "_hold_timer",
        "_lock",
        "_members",
        "_pending_dispatch",
        "_queue",
        "held",
        "key",
        "owner_task",
    )

    def __init__(
        self,
        queue: "SerialQueue",
        key: str,
        lock: asyncio.Lock,
        epoch: int = 0,
        pending_dispatch: bool = False,
    ) -> None:
        self.key = key
        self.owner_task: asyncio.Task[Any] | None = None
        self._queue = queue
        self._lock = lock
        self._epoch = epoch
        self._pending_dispatch = pending_dispatch
        # 回合成员表：task -> _Member
        self._members: dict[asyncio.Task[Any], _Member] = {}
        # 已派发、尚未进入回合的处理器任务
        self._expected: set[asyncio.Task[Any]] = set()
        self.held = False
        self._acquiring = False
        self._acquire_task: asyncio.Task[Any] | None = None
        self._closed = False
        self._abort_exc: BaseException | None = None
        self._hold_limit: float = 0.0
        self._hold_timer: asyncio.TimerHandle | None = None

    # ==================== 成员资格 ====================

    def expect(self, task: asyncio.Task[Any]) -> None:
        """{!--< internal-use >!--} 登记将要进入本回合的处理器任务（进入前即结束时回合不因其滞留）"""
        self._expected.add(task)
        task.add_done_callback(self._on_expected_done)

    def _on_expected_done(self, task: asyncio.Task[Any]) -> None:
        if task in self._expected:
            self._expected.discard(task)
            self._settle()

    def _enter(self) -> _Member:
        task = asyncio.current_task()
        if task is None:
            raise RuntimeError("serial turn requires a running task")
        self._expected.discard(task)
        member = self._members.get(task)
        if member is None:
            member = self._members[task] = _Member()
            task.add_done_callback(self._on_member_done)
        return member

    def _on_member_done(self, task: asyncio.Task[Any]) -> None:
        """{!--< internal-use >!--} 成员任务结束（含未显式 leave 的派生任务）：移除成员并重算回合状态"""
        member = self._members.pop(task, None)
        if member is None:
            return
        if member.waiter is not None and not member.waiter.done():
            member.waiter.cancel()
        self._settle()

    async def enter(self) -> None:
        """{!--< internal-use >!--} 作为回合成员进入：登记当前任务并等待回合持有会话执行权"""
        member = self._enter()
        task = asyncio.current_task()
        if self.owner_task is None and task is not None:
            self.owner_task = task
        self._ensure_acquiring()
        await self._wait_held(member)

    async def attach(self) -> bool:
        """{!--< internal-use >!--} 回合内并发执行的子任务进入成员资格；回合属主任务内联执行或回合已结束时返回 False"""
        if self._closed or asyncio.current_task() is self.owner_task:
            return False
        await self.enter()
        return True

    def leave(self) -> None:
        """{!--< internal-use >!--} 当前任务退出回合"""
        task = asyncio.current_task()
        if task is not None:
            member = self._members.pop(task, None)
            if member is not None and member.waiter is not None and not member.waiter.done():
                member.waiter.cancel()
        self._settle()

    # ==================== 派发占位 ====================

    def dispatch(self) -> None:
        """{!--< internal-use >!--} 事件派发决定完成（或事件丢弃）：清除待派发占位并重算回合状态"""
        if not self._pending_dispatch:
            return
        self._pending_dispatch = False
        self._settle()

    def depth(self) -> int:
        """{!--< internal-use >!--} 该回合所在会话键下的在途回合数（执行中与排队中）"""
        return self._queue._live.get(self.key, 0)

    # ==================== 让出与排回 ====================

    def park(self) -> "_Member | None":
        """{!--< internal-use >!--} 当前任务停在交互等待上：让出会话执行权；非回合成员或回合已结束时为 None"""
        task = asyncio.current_task()
        if task is None:
            return None
        member = self._members.get(task)
        if member is None:
            return None
        if not member.parked:
            member.parked = True
            self._settle()
        return member

    async def resume(self, member: "_Member | None") -> None:
        """{!--< internal-use >!--} 交互等待结束：重新排回会话队列，回合再次持有执行权后继续"""
        task = asyncio.current_task()
        if task is None or member is None or self._members.get(task) is not member:
            return
        if not self.held and not self._closed:
            if task.cancelling():
                # 任务正在被取消：不再排队，直接退出回合
                self.leave()
                return
            # 置回运行态后再排队等待会话执行权
            member.parked = False
            self._ensure_acquiring()
            try:
                await self._wait_held(member)
            except BaseException:
                self.leave()
                raise
            return
        member.parked = False

    # ==================== 会话执行权的获取与释放 ====================

    def _ensure_acquiring(self) -> None:
        """{!--< internal-use >!--} 回合未持有执行权且未在排队时，按调用先后排入会话锁等待队列"""
        if self.held or self._acquiring or self._closed:
            return
        self._acquiring = True
        owner_token = current_owner.set(None)
        try:
            self._acquire_task = asyncio.ensure_future(self._acquire())
        except BaseException:
            self._acquiring = False
            raise
        finally:
            current_owner.reset(owner_token)

    async def _acquire(self) -> None:
        try:
            await self._lock.acquire()
        except BaseException as e:
            self._acquiring = False
            self._acquire_task = None
            self._fail(e)
            return
        self._acquiring = False
        self._acquire_task = None
        if self._closed:
            self._lock.release()
            return
        self.held = True
        try:
            self._arm_hold_timer()
        except Exception as e:
            logger.warning(i18n.t("core.event.serial_hold_timer_failed", error=e))
        self._wake_all()
        self._settle()

    async def _wait_held(self, member: _Member) -> None:
        while not self.held and not self._closed:
            loop = asyncio.get_running_loop()
            waiter: asyncio.Future[None] = loop.create_future()
            member.waiter = waiter
            try:
                await waiter
            finally:
                member.waiter = None
        if not self.held:
            exc = self._abort_exc
            if exc is None or isinstance(exc, asyncio.CancelledError):
                raise asyncio.CancelledError()
            raise exc

    def _wake_all(self) -> None:
        for member in self._members.values():
            if member.waiter is not None and not member.waiter.done():
                member.waiter.set_result(None)

    def _abort_all(self, exc: BaseException) -> None:
        for member in list(self._members.values()):
            waiter = member.waiter
            if waiter is None or waiter.done():
                continue
            if isinstance(exc, asyncio.CancelledError):
                waiter.set_exception(asyncio.CancelledError())
            else:
                waiter.set_exception(exc)

    def _settle(self) -> None:
        """{!--< internal-use >!--} 回合的成员全部停在等待上时释放执行权；成员与待进入任务清空时结束回合"""
        if self._closed or self._pending_dispatch:
            return
        if self.held:
            if self._expected or any(not m.parked for m in self._members.values()):
                return
            self._release()
        if not self._members and not self._expected:
            self._close()

    def _release(self) -> None:
        self.held = False
        self._disarm_hold_timer()
        self._lock.release()
        self._wake_all()

    def _cancel_acquire_task(self) -> None:
        task = self._acquire_task
        self._acquire_task = None
        self._acquiring = False
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()

    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._pending_dispatch = False
        self._cancel_acquire_task()
        if self.held:
            self.held = False
            self._disarm_hold_timer()
            self._lock.release()
        self._wake_all()
        self._queue._forget(self)

    def _fail(self, exc: BaseException) -> None:
        """{!--< internal-use >!--} 回合等锁失败：中止回合并向等待成员传播失败（不当作已获取执行权）"""
        if self._closed:
            return
        self._closed = True
        self._abort_exc = exc
        self._pending_dispatch = False
        self._cancel_acquire_task()
        if self.held:
            self.held = False
            self._disarm_hold_timer()
            self._lock.release()
        self._abort_all(exc)
        self._queue._forget(self)

    # ==================== 占用上限 ====================

    def _read_max_hold(self) -> float:
        raw: Any = None
        try:
            raw = get_framework_value("serial_max_hold", DEFAULT_SERIAL_MAX_HOLD_SECS)
            max_hold = float(raw)
            if not math.isfinite(max_hold):
                raise ValueError("non-finite serial_max_hold")
        except Exception:
            logger.warning(
                i18n.t(
                    "core.event.serial_max_hold_invalid",
                    value=raw,
                    fallback=DEFAULT_SERIAL_MAX_HOLD_SECS,
                )
            )
            return float(DEFAULT_SERIAL_MAX_HOLD_SECS)
        return max_hold

    def _arm_hold_timer(self) -> None:
        self._disarm_hold_timer()
        max_hold = self._read_max_hold()
        self._hold_limit = max_hold
        if max_hold > 0:
            self._hold_timer = asyncio.get_running_loop().call_later(
                max_hold, self._on_hold_timeout
            )

    def _disarm_hold_timer(self) -> None:
        if self._hold_timer is not None:
            self._hold_timer.cancel()
            self._hold_timer = None

    def _on_hold_timeout(self) -> None:
        self._hold_timer = None
        if not self.held:
            return
        running = sum(1 for m in self._members.values() if not m.parked)
        if not running and not self._expected and not self._pending_dispatch:
            return
        metrics.inc("events.serial.hold_timeouts")
        logger.warning(
            i18n.t(
                "core.event.serial_hold_timeout",
                key=self.key,
                timeout=self._hold_limit,
                count=running or (1 if self._pending_dispatch else 0),
            )
        )
        # 强制放行同会话的后续事件；仍在运行的成员继续执行，之后停在等待上再排回
        self._release()


class SerialQueue:
    """{!--< internal-use >!--} 按会话键排队串行回合"""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        # 会话键下的在途回合数：归零即回收该键的锁
        self._live: dict[str, int] = {}
        # 世代号：reset 递增，旧世代回合的收尾不触碰新世代的计数与锁
        self._epoch: int = 0

    def begin(self, key: str, *, pending: bool = False) -> _SerialTurn:
        """
        为到达的事件开启回合，并立即排入该会话的等待队列（到达顺序即执行顺序）

        :param key: 会话键
        :param pending: 是否以待派发状态创建（派发决定完成前不自动结束回合）
        :return: 新回合
        """
        lock = self._locks.get(key)
        if lock is None:
            lock = self._locks[key] = asyncio.Lock()
        self._live[key] = self._live.get(key, 0) + 1
        turn = _SerialTurn(self, key, lock, self._epoch, pending)
        try:
            turn._ensure_acquiring()
        except BaseException:
            self._forget(turn)
            raise
        return turn

    def _forget(self, turn: _SerialTurn) -> None:
        if turn._epoch != self._epoch or self._locks.get(turn.key) is not turn._lock:
            return
        remaining = self._live.get(turn.key, 0) - 1
        if remaining > 0:
            self._live[turn.key] = remaining
        else:
            self._live.pop(turn.key, None)
            self._locks.pop(turn.key, None)

    def depth(self, key: str) -> int:
        """
        会话键下的在途回合数（执行中与排队中）

        :param key: 会话键
        :return: 在途回合数
        """
        return self._live.get(key, 0)

    def reset(self) -> int:
        """{!--< internal-use >!--} 丢弃全部队列状态；在途回合失去会话执行权，不再保序"""
        count = sum(self._live.values())
        self._epoch += 1
        self._locks.clear()
        self._live.clear()
        return count


async def _attached(coro: Awaitable[Any]) -> Any:
    turn = current_serial_turn.get()
    if turn is None:
        return await coro
    attached = await turn.attach()
    try:
        return await coro
    finally:
        if attached:
            turn.leave()


async def gather_serial(coros: Iterable[Awaitable[Any]]) -> list[Any]:
    """
    {!--< internal-use >!--}
    同一回合内并发执行多个协程（同优先级处理器组）

    不在串行回合内时等价于 ``asyncio.gather``。在回合内时各子任务先登记为回合
    成员、再让出桥接方的成员资格；处理器全部停在交互等待上时释放会话执行权。
    任一子任务异常或被取消时桥接方直接退出回合，不再重新排队等待会话执行权。

    :param coros: 协程序列
    :return: 各协程的返回值（顺序与入参一致）
    """
    coros = list(coros)
    turn = current_serial_turn.get()
    if turn is None or turn._closed:
        return await asyncio.gather(*coros)
    tasks = [asyncio.ensure_future(_attached(coro)) for coro in coros]
    for task in tasks:
        turn.expect(task)
    member = turn.park()
    try:
        results = await asyncio.gather(*tasks)
    except BaseException:
        turn.leave()
        raise
    await turn.resume(member)
    return results


async def parked_wait(awaitable: Awaitable[Any]) -> Any:
    """
    {!--< internal-use >!--}
    交互等待：等待期间让出会话执行权，结果到达 / 超时 / 取消后重新排回再继续

    不在串行回合内或调用任务不是回合成员时直接等待。

    :param awaitable: 交互等待（wait_reply / select / aggregate 等的等待对象）
    :return: 等待结果
    """
    turn = current_serial_turn.get()
    if turn is None:
        return await awaitable
    member = turn.park()
    if member is None:
        return await awaitable
    try:
        return await awaitable
    finally:
        await turn.resume(member)


def session_key_for(event: Any, scope: "str | None" = None) -> "str | None":
    """
    {!--< internal-use >!--}
    推导事件的串行会话键；缺少平台或会话维度时为 None（该事件不参与串行）

    键按到达时的原始事件计算（中间件改写前）；会话类型取标准发送类型
    （``private`` → ``user`` 等），缺失 ``detail_type`` 时按 ID 字段推断。

    :param event: 事件数据（Event 或 dict）
    :param scope: 会话键口径（``user`` / ``session``）；None 时读框架配置
    :return: 会话键字符串
    """
    platform = event.get("platform")
    if not platform:
        return None
    send_type, target_id = get_send_type_and_target_id(event, platform)
    if not target_id:
        return None
    bot_id = ScopeManager.bot_id_from_event(event)
    if scope is None:
        scope = get_framework_value("serial_scope", DEFAULT_SERIAL_SCOPE)
    if scope == SERIAL_SCOPE_SESSION:
        return f"{platform}:{bot_id}:{send_type}:{target_id}"
    user_id = event.get("user_id")
    if not user_id:
        return None
    return f"{platform}:{bot_id}:{send_type}:{target_id}:{user_id}"


serial_queue = SerialQueue()

__all__ = ["SerialQueue", "gather_serial", "parked_wait", "serial_queue", "session_key_for"]
