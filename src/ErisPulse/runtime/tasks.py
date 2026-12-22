"""
后台任务管理工具

提供 fire-and-forget 模式的任务调度，避免被 GC 回收，并支持按
资源归属者（模块名/适配器平台名）跟踪与取消任务。

{!--< tips >!--}
1. ``spawn_background(coro)`` 调度一个不关心返回值的协程
2. 任务自动归属到当前 ``owner_scope`` 上下文（模块/适配器），卸载时可由框架兜底取消
3. ``cancel_owner_tasks(owner)`` 取消并等待指定归属者的全部后台任务与定时器
4. ``cancel_all_background_tasks()`` 供 ``sdk.uninit()`` 兜底清理
5. ``install_owner_task_factory()``（随启动自动安装）：事件循环级任务工厂，
   owner 上下文内**任何** ``asyncio.create_task``（含第三方库）自动归属、卸载兜底取消
6. ``run_main_loop(coro)`` 从子线程安全投递到主循环并阻塞取结果；
   ``spawn_later(delay, coro_fn)`` 归属化的延迟调度（裸 ``loop.call_later`` 不归属）
7. ``spawn_thread(name, target)`` 归属化的线程启动（观测面；线程不可强杀，
   退出清理靠 ``on_cleanup`` 约定）
8. ``await_with_timeout(awaitable, timeout)`` 到点即返回的带超时等待
   （替代会等吞取消协程真正退出的 ``asyncio.wait_for``）
{!--< /tips >!--}
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
import threading
import weakref
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, TypeVar, cast

from ..Core.constants import (
    DEFAULT_OWNER_CANCEL_TIMEOUT_SECS,
    PENDING_TASK_QUEUE_MAX,
)
from .context import current_owner

_T = TypeVar("_T")

# 模块级后台任务引用集合。Task 完成后会通过 done_callback 自动从集合中移除。
# 这样可保证 fire-and-forget 调度的任务在执行期间不会被 Python GC 回收。
_background_tasks: set[asyncio.Task[Any]] = set()

# 按资源归属者索引的后台任务表：
#   key   = owner（模块名/适配器平台名），None 表示无归属上下文的任务
#   value = 该 owner 名下所有未完成的后台任务（Task 或调度回主循环的 Future）
# 卸载模块/关闭适配器时按 owner 兜底取消，防止任务持有实例引用导致无法回收。
_owner_tasks: dict[str | None, set[Any]] = {}

# 按资源归属者索引的定时器句柄表（loop.call_later 产生的 TimerHandle 不经过
# task factory，是任务归属体系的盲区；spawn_later 经此登记后随卸载兜底取消）。
_owner_timers: dict[str | None, set[asyncio.TimerHandle]] = {}

# 按资源归属者索引的存活线程表（线程无法强杀，登记仅作观测与审计；
# 线程自然退出后经包装 target 自动移除）。
_owner_threads: dict[str | None, set[threading.Thread]] = {}

# 三张归属表的登记/弹出锁：登记点可从任意线程（config-watcher、桥接线程、
# 用户线程）调用，get→建→赋值的 check-then-act 交错会覆盖对方登记的
# set（任务归属登记丢失 = 卸载兜底取消失效 = 热重载任务残留）
_OWNER_TABLES_LOCK = threading.Lock()

# 主事件循环注册表：由 ``sdk.run()`` / ``sdk.init()`` 在启动时注册。
# 后台线程（如 config watcher）在无事件循环时，可通过它把协程调度回主循环，
# 避免在临时事件循环中执行业务代码导致的 "Future attached to a different loop"。
_MAIN_LOOP: asyncio.AbstractEventLoop | None = None
_MAIN_LOOP_LOCK = threading.Lock()

# 主循环注册前的待发队列：(协程, owner)。主循环可用后由
# register_main_loop 统一冲队列；队列满时丢弃新任务并告警。
_PENDING_TASKS: deque[tuple[Awaitable[Any], str | None]] = deque()
_PENDING_LOCK = threading.Lock()


def _close_awaitable(awaitable: Any) -> None:
    """{!--< internal-use >!--} 关闭未执行的协程，避免 never awaited 警告"""
    close = getattr(awaitable, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _enqueue_pending(awaitable: Awaitable[Any], owner: str | None) -> bool:
    """{!--< internal-use >!--} 入队待发任务；队列满时丢弃并告警"""
    size = 0
    with _PENDING_LOCK:
        if len(_PENDING_TASKS) >= PENDING_TASK_QUEUE_MAX:
            full = True
        else:
            _PENDING_TASKS.append((awaitable, owner))
            full = False
            size = len(_PENDING_TASKS)
    if full:
        try:
            from ..Core.i18n import i18n as _i18n
            from ..Core.logger import logger

            logger.warning(
                _i18n.t(
                    "runtime.tasks.queue_full",
                    limit=PENDING_TASK_QUEUE_MAX,
                    owner=owner or "-",
                )
            )
        except Exception:
            pass
        _close_awaitable(awaitable)
        return False
    try:
        from ..Core.i18n import i18n as _i18n
        from ..Core.logger import logger

        logger.debug(
            _i18n.t(
                "runtime.tasks.queued_pending",
                owner=owner or "-",
                count=size,
            )
        )
    except Exception:
        pass
    return True


def _take_pending_for_owner(owner: str | None) -> list[Awaitable[Any]]:
    """{!--< internal-use >!--} 取出并移除指定 owner 的待发任务"""
    removed: list[Awaitable[Any]] = []
    with _PENDING_LOCK:
        kept: deque[tuple[Awaitable[Any], str | None]] = deque()
        for awaitable, item_owner in _PENDING_TASKS:
            if item_owner == owner:
                removed.append(awaitable)
            else:
                kept.append((awaitable, item_owner))
        _PENDING_TASKS.clear()
        _PENDING_TASKS.extend(kept)
    return removed


def _drain_pending(loop: asyncio.AbstractEventLoop) -> None:
    """{!--< internal-use >!--} 把待发队列冲入主循环"""
    with _PENDING_LOCK:
        pending = list(_PENDING_TASKS)
        _PENDING_TASKS.clear()
    if not pending:
        return
    try:
        current_loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    drained = 0
    for awaitable, owner in pending:
        try:
            if current_loop is loop:
                task = loop.create_task(
                    cast("Coroutine[Any, Any, Any]", awaitable)
                )
                _background_tasks.add(task)
                task.add_done_callback(_background_tasks.discard)
                _track_owner_task(owner, task)
            else:
                future = asyncio.run_coroutine_threadsafe(
                    cast("Coroutine[Any, Any, Any]", awaitable), loop
                )
                _track_owner_task(owner, future)
            drained += 1
        except Exception:
            _close_awaitable(awaitable)
    if drained:
        try:
            from ..Core.i18n import i18n as _i18n
            from ..Core.logger import logger

            logger.debug(
                _i18n.t("runtime.tasks.pending_drained", count=drained)
            )
        except Exception:
            pass


def register_main_loop(loop: asyncio.AbstractEventLoop) -> None:
    """
    注册当前主事件循环

    供后台线程将协程调度回主循环使用（见 ``spawn_background``）。

    {!--< internal-use >!--}
    由 SDK 启动流程调用；重复注册会覆盖为最新循环。
    {!--< /internal-use >!--}

    :param loop: 正在运行的主事件循环
    """
    global _MAIN_LOOP
    with _MAIN_LOOP_LOCK:
        _MAIN_LOOP = loop
    install_owner_task_factory(loop)
    _drain_pending(loop)


def _get_main_loop() -> asyncio.AbstractEventLoop | None:
    """
    线程安全地读取已注册的主事件循环

    {!--< internal-use >!--}
    仅供 ``spawn_background`` 等内部调度使用。
    {!--< /internal-use >!--}

    :return: 已注册的主事件循环，未注册时返回 None
    """
    with _MAIN_LOOP_LOCK:
        return _MAIN_LOOP


def _track_owner_task(owner: str | None, task: Any) -> None:
    """
    将任务登记到归属者索引

    {!--< internal-use >!--}
    {!--< /internal-use >!--}

    :param owner: 资源归属者（模块名/适配器平台名），None 表示无归属
    :param task: 已调度的 Task 或 Future
    """
    with _OWNER_TABLES_LOCK:
        tasks = _owner_tasks.get(owner)
        if tasks is None:
            tasks = _owner_tasks[owner] = set()
        tasks.add(task)
        try:
            task.add_done_callback(tasks.discard)
        except Exception:
            # concurrent.futures.Future 支持 add_done_callback；防御异常实现
            tasks.discard(task)


def get_owner_tasks(owner: str | None) -> set[Any]:
    """
    获取指定归属者名下未完成的后台任务集合

    用于调试与泄漏可见性：模块/适配器卸载后若仍有存活任务，
    可通过此接口检查（正常情况下框架已在卸载时兜底取消）。

    :param owner: 资源归属者（模块名/适配器平台名），None 表示无归属任务
    :return: 未完成任务集合的浅拷贝
    """
    with _OWNER_TABLES_LOCK:
        return set(_owner_tasks.get(owner, ()))


async def cancel_owner_tasks(owner: str | None, *, timeout: float = DEFAULT_OWNER_CANCEL_TIMEOUT_SECS) -> int:
    """
    取消并等待指定归属者的全部后台任务

    模块卸载 / 适配器关闭时由框架调用，兜底清理模块在 ``on_unload``
    中未自行取消的任务，防止任务持有实例引用导致模块无法被回收
    （热重载泄漏的常见根因）。

    正在执行本取消逻辑的任务自身会被**排除**：``uninit()`` 的兜底取消
    由 ``_do_hard_restart`` 等任务驱动，若把当前任务也取消，Python 3.13
    的取消传播会沿其正在等待的 ``gather`` 结构回环（当前任务 -> gather
    -> 再取消当前任务），触发 ``RecursionError`` 且后续清理（如
    ``os._exit``）永远无法执行。

    :param owner: 资源归属者（模块名/适配器平台名）
    :param timeout: 等待任务回收的超时秒数，超时后不再阻塞
    :return: 发起取消的任务数
    """
    # 该归属者名下的未触发定时器一并取消（TimerHandle.cancel 幂等且立即生效）
    pending_removed = _take_pending_for_owner(owner)
    for awaitable in pending_removed:
        _close_awaitable(awaitable)

    with _OWNER_TABLES_LOCK:
        timers = _owner_timers.pop(owner, None)
        tasks = _owner_tasks.pop(owner, None)
    if timers:
        for handle in timers:
            try:
                handle.cancel()
            except Exception:
                pass
        timers.clear()

    if not tasks:
        return len(pending_removed)

    # 防自取消：排除当前正在执行取消逻辑的任务（见 docstring——
    # 取消自身会经 gather 取消传播形成递归环，RecursionError 后续清理全部中断）
    current = asyncio.current_task()
    try:
        current_loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    # 跨 loop 分区：异环任务的 cancel/gather 非线程安全（gather 混入异环
    # Task 会抛 RuntimeError），须移出 gather 队列、经所属循环的
    # call_soon_threadsafe 尽力取消并逐个告警（跨 loop 残留可见性）。
    # concurrent.futures.Future（run_coroutine_threadsafe 产物）无 get_loop，
    # 其 cancel() 本身线程安全，直接取消、同样不进 gather（gather 对其抛
    # TypeError）。
    pending: list[Any] = []
    cross_loop: list[tuple[Any, asyncio.AbstractEventLoop]] = []
    threaded: list[Any] = []
    for task in tasks:
        if task.done() or task is current:
            continue
        get_loop = getattr(task, "get_loop", None)
        task_loop = get_loop() if callable(get_loop) else None
        if task_loop is None:
            threaded.append(task)
        elif current_loop is not None and task_loop is not current_loop:
            cross_loop.append((task, cast(asyncio.AbstractEventLoop, task_loop)))
        else:
            pending.append(task)

    cancelled = len(pending_removed)
    for task in pending:
        try:
            task.cancel()
            cancelled += 1
        except Exception:
            pass

    for task in threaded:
        try:
            task.cancel()
            cancelled += 1
        except Exception:
            pass

    for task, task_loop in cross_loop:
        try:
            task_loop.call_soon_threadsafe(task.cancel)
            cancelled += 1
        except Exception:
            pass
        _warn_cross_loop_residual(owner, task, task_loop)

    if pending:
        # 到点即返回：吞掉取消的任务不阻塞卸载 / 关闭链路
        done, _still_running = await asyncio.wait(pending, timeout=timeout)
        for task in done:
            if not task.cancelled():
                task.exception()
    return cancelled


async def cancel_all_background_tasks(*, timeout: float = DEFAULT_OWNER_CANCEL_TIMEOUT_SECS) -> int:
    """
    取消并等待全部后台任务

    供 ``sdk.uninit()`` 在清理阶段兜底调用，确保框架退出时没有
    悬挂的 fire-and-forget 任务（如 message.sending 钩子、异步
    生命周期处理器调度等）。

    :param timeout: 等待任务回收的超时秒数
    :return: 发起取消的任务数
    """
    total = 0
    # 无归属上下文（None 键）的任务同样会被遍历清理
    with _OWNER_TABLES_LOCK:
        owners = list(_owner_tasks.keys()) + list(_owner_timers.keys())
    for owner in owners:
        total += await cancel_owner_tasks(owner, timeout=timeout)

    with _PENDING_LOCK:
        pending = list(_PENDING_TASKS)
        _PENDING_TASKS.clear()
    if pending:
        try:
            from ..Core.i18n import i18n as _i18n
            from ..Core.logger import logger

            logger.warning(
                _i18n.t("runtime.tasks.pending_at_exit", count=len(pending))
            )
        except Exception:
            pass
        for awaitable, _ in pending:
            _close_awaitable(awaitable)
        total += len(pending)
    return total


def _consume_late_task_result(task: asyncio.Future[Any]) -> None:
    """{!--< internal-use >!--} 超时放弃等待后的收尾：消费迟到异常，避免 GC 时告警"""
    if not task.cancelled():
        task.exception()


async def await_with_timeout(awaitable: Awaitable[_T], timeout: float | None) -> _T:
    """
    带超时等待单个可等待对象；到点即返回，不随吞掉取消的内部协程阻塞

    与 ``asyncio.wait_for`` 的差异：``wait_for`` 超时后会一直等待被取消的
    协程真正结束——用户钩子 / 适配器关闭逻辑一旦吞掉 ``CancelledError``，
    “带超时”的等待会无限阻塞关闭 / 卸载 / 重载链路。本函数超时后发起取消
    并立即抛出 ``TimeoutError``，被放弃的任务由完成回调消费迟到异常。

    :param awaitable: 协程 / Future / Task
    :param timeout: 超时秒数（``None`` 等价于不限时）
    :return: 可等待对象的返回值
    :raises TimeoutError: 超过 ``timeout`` 仍未完成（已对其发起取消）
    """
    task = asyncio.ensure_future(awaitable)
    try:
        done, _still_running = await asyncio.wait({task}, timeout=timeout)
    except asyncio.CancelledError:
        # 调用方被取消：同步取消内部任务，不等它退出
        if not task.done():
            task.cancel()
            task.add_done_callback(_consume_late_task_result)
        raise
    if task not in done:
        task.cancel()
        task.add_done_callback(_consume_late_task_result)
        raise TimeoutError
    return task.result()


def spawn_background(coro: Awaitable[_T] | Coroutine[Any, Any, _T], *, owner: str | None = None) -> asyncio.Task[_T] | concurrent.futures.Future[_T] | None:
    """
    调度一个 fire-and-forget 后台任务

    优先在当前线程的事件循环中调度；如果当前线程没有运行中的事件循环
    （如配置监听后台线程），则优先调度回主事件循环（若已注册且正在运行），
    否则放入待发队列，由 :func:`register_main_loop` 在主循环可用时统一冲队列。

    任务会自动归属到当前 ``owner_scope`` 上下文（模块名/适配器平台名），
    卸载/关闭时框架按归属兜底取消；也可通过 ``owner`` 参数显式指定。

    内部将协程包装为 :class:`asyncio.Task`，并把引用保留到模块级集合中，
    直到任务结束自动清理。避免直接调用 ``loop.create_task`` / ``asyncio.ensure_future``
    后由于引用丢失被 GC 提前回收（``RUF006`` 警告对应的真实风险）。

    :param coro: 待执行的协程或可等待对象
    :param owner: 显式指定资源归属者；缺省时从当前 owner 上下文捕获
    :return: 创建出的 :class:`asyncio.Task` / 调度回主循环的
             :class:`concurrent.futures.Future`；入队待发时返回 ``None``
    :example:
    >>> spawn_background(some_async_work())
    """
    task_owner = owner if owner is not None else current_owner.get()
    coro = cast('Coroutine[Any, Any, Any]', coro)

    main_loop = _get_main_loop()
    try:
        current_loop: asyncio.AbstractEventLoop | None = (
            asyncio.get_running_loop()
        )
    except RuntimeError:
        current_loop = None

    # 从非主循环线程（如同步桥接线程 / config watcher）调度时，优先投递回
    # 主事件循环：桥接循环可能按次运行（run_until_complete 用完即停），
    # 其上排队的后台任务会被孤立而永不执行；业务协程也理应回到主循环。
    if (
        main_loop is not None
        and main_loop.is_running()
        and current_loop is not None
        and current_loop is not main_loop
    ):
        try:
            future = asyncio.run_coroutine_threadsafe(coro, main_loop)
            _track_owner_task(task_owner, future)
            return future
        except RuntimeError:
            pass

    if current_loop is not None:
        task = current_loop.create_task(coro)
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)
        _track_owner_task(task_owner, task)
        return task

    # 当前线程没有运行中事件循环：优先调度回运行中的主循环
    if main_loop is not None and main_loop.is_running():
        try:
            future = asyncio.run_coroutine_threadsafe(coro, main_loop)
            _track_owner_task(task_owner, future)
            return future
        except RuntimeError:
            pass

    # 无可用主循环：放入待发队列，由 register_main_loop 统一冲队列
    _enqueue_pending(coro, task_owner)
    return None


def run_main_loop(
    coro: Coroutine[Any, Any, _T], *, timeout: float | None = None
) -> _T | None:
    """
    从子线程安全投递协程到主循环并阻塞等待结果

    跨线程投递的标准工具：在主循环内调用时直接报错（应 ``await``）；
    在其它线程（含其它事件循环的线程）调用时经
    ``asyncio.run_coroutine_threadsafe`` 投递回已注册的主循环并阻塞取结果。
    广播、推送、连接操作等凡从子线程触达主循环资源的场景都应基于它，
    不再手写 ``run_coroutine_threadsafe``。

    主循环尚未注册或未运行时，协程进入待发队列并返回 ``None``；主循环
    可用后由 :func:`register_main_loop` 统一冲队列。

    :param coro: 待执行的协程对象
    :param timeout: 阻塞等待结果的超时秒数；None 表示无限等待
    :return: 协程的返回值；入队待发时返回 ``None``
    :raises RuntimeError: 在主循环内同步调用（应改为 await），
                         或超时未完成（:class:`TimeoutError`）

    :example:
    >>> # 在子线程里向某分组广播：
    >>> run_main_loop(connections.broadcast({"type": "ping"}, group="room:1"), timeout=5)
    """
    main_loop = _get_main_loop()
    try:
        current_loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    if current_loop is not None and (main_loop is None or current_loop is main_loop):
        raise RuntimeError(
            "run_main_loop() 在主循环内同步调用；请直接 await 该协程，"
            "或改用 spawn_background() fire-and-forget"
        )

    if main_loop is not None and main_loop.is_running():
        future = asyncio.run_coroutine_threadsafe(coro, main_loop)
        return future.result(timeout)

    _enqueue_pending(coro, None)
    return None


def _warn_coro_fn_failed(error: Exception) -> None:
    """{!--< internal-use >!--} spawn_later 触发回调失败留痕（不中断事件循环回调调度）"""
    try:
        from ..Core.i18n import i18n as _i18n
        from ..Core.logger import logger

        logger.warning(_i18n.t("runtime.tasks.spawn_later_failed", error=error))
    except Exception:
        pass


def _warn_cross_loop_residual(
    owner: str | None,
    task: Any,
    task_loop: asyncio.AbstractEventLoop | None = None,
) -> None:
    """{!--< internal-use >!--} 归属取消遇到异环任务时留痕（跨 loop 残留可见性）"""
    try:
        from ..Core import i18n as _i18n
        from ..Core import logger

        task_name = getattr(task, "get_name", lambda: repr(task))()
        logger.warning(
            _i18n.t(
                "runtime.tasks.cross_loop_task_residual",
                owner=owner or "-",
                task=f"{task_name} @ loop {id(task_loop):#x}",
            )
        )
    except Exception:
        pass


def spawn_later(
    delay: float,
    coro_fn: Callable[[], Awaitable[Any]],
    *args: Any,
    owner: str | None = None,
) -> asyncio.TimerHandle:
    """
    归属化的延迟调度（``loop.call_later`` 的 owner 感知包装）

    裸 ``loop.call_later`` 产生的 TimerHandle 不经过任务工厂，是归属权
    体系的盲区；本函数把句柄登记到 owner 名下，模块卸载时随
    ``cancel_owner_tasks`` 兜底取消，触发后经 ``spawn_background`` 调度
    协程（同样归属该 owner）。

    :param delay: 延迟秒数
    :param coro_fn: 返回可等待对象的工厂函数（在触发瞬间调用；
                    传协程工厂而非协程对象，可避免取消后 "never awaited" 警告）
    :param args: 传给 ``coro_fn`` 的位置参数
    :param owner: 显式指定资源归属者；缺省时从当前 owner 上下文捕获
    :return: :class:`asyncio.TimerHandle`（可提前 ``handle.cancel()``）

    :example:
    >>> spawn_later(30, lambda: cleanup_expired(), owner="MyModule")
    """
    task_owner = owner if owner is not None else current_owner.get()

    def _fire() -> None:
        try:
            try:
                result = coro_fn(*args)
            except Exception as e:
                _warn_coro_fn_failed(e)
                return
            if not inspect.isawaitable(result):
                # 工厂未返回可等待对象：留痕并忽略，避免 asyncio 回调栈噪声
                _warn_coro_fn_failed(TypeError("coro_fn did not return an awaitable"))
                return
            spawn_background(result, owner=task_owner)
        finally:
            timers = _owner_timers.get(task_owner)
            if timers is not None:
                timers.discard(handle)

    main_loop = _get_main_loop()
    try:
        loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is None:
        loop = main_loop

    if loop is None:
        # 无可用事件循环：降级为线程型定时器（同样登记归属，cancel 语义一致）
        def _fire_threaded() -> None:
            try:
                result = coro_fn(*args)
                if inspect.isawaitable(result):
                    spawn_background(result, owner=task_owner)
                else:
                    _warn_coro_fn_failed(TypeError("coro_fn did not return an awaitable"))
            except Exception as e:
                _warn_coro_fn_failed(e)
            finally:
                timers = _owner_timers.get(task_owner)
                if timers is not None:
                    timers.discard(timer)

        timer = threading.Timer(delay, _fire_threaded)
        timer.daemon = True
        with _OWNER_TABLES_LOCK:
            timers = _owner_timers.setdefault(task_owner, set())
            # 线程型兜底定时器鸭子类型兼容（有 .cancel()），登记进同一归属表
            timers.add(cast(asyncio.TimerHandle, timer))
        timer.start()
        return cast(asyncio.TimerHandle, timer)

    handle = loop.call_later(delay, _fire)
    with _OWNER_TABLES_LOCK:
        timers = _owner_timers.setdefault(task_owner, set())
        timers.add(handle)
    return handle


def spawn_thread(
    name: str,
    target: Callable[..., Any],
    *args: Any,
    owner: str | None = None,
    daemon: bool = True,
) -> threading.Thread:
    """
    归属化的线程启动（观测面）

    线程无法被框架强制终止：登记使 ``ownership.counts()`` / 泄漏审计
    可见该归属者的存活线程，退出清理由业务在 ``on_cleanup`` 中自行约定
    （与框架内部 config-watcher / file-watcher 的兜底风格一致）。

    :param name: 线程名（自动加 ``erispulse:`` 前缀便于辨识）
    :param target: 线程入口函数
    :param args: 传给 ``target`` 的位置参数
    :param owner: 显式指定资源归属者；缺省时从当前 owner 上下文捕获
    :param daemon: 是否守护线程 (默认: True，随主进程退出)
    :return: 已启动的 :class:`threading.Thread`

    线程入口以创建时捕获的 owner 上下文执行（新线程默认空上下文，
    不绑定则线程内创建的任务 owner=None 不进归属表，卸载时成残留）。

    :example:
    >>> spawn_thread("poller", poll_loop, owner="MyAdapter")
    """
    task_owner = owner if owner is not None else current_owner.get()

    def _runner() -> None:
        token = current_owner.set(task_owner)
        try:
            target(*args)
        finally:
            current_owner.reset(token)
            threads = _owner_threads.get(task_owner)
            if threads is not None:
                threads.discard(thread)

    thread = threading.Thread(target=_runner, name=f"erispulse:{name}", daemon=daemon)
    with _OWNER_TABLES_LOCK:
        threads = _owner_threads.setdefault(task_owner, set())
        threads.add(thread)
    thread.start()
    return thread


def get_owner_timers(owner: str | None) -> set[asyncio.TimerHandle]:
    """
    获取指定归属者名下未触发的定时器句柄集合

    :param owner: 资源归属者（模块名/适配器平台名）
    :return: 未触发句柄集合的浅拷贝
    """
    with _OWNER_TABLES_LOCK:
        return set(_owner_timers.get(owner, ()))


def get_owner_threads(owner: str | None) -> set[threading.Thread]:
    """
    获取指定归属者名下存活的线程集合

    :param owner: 资源归属者（模块名/适配器平台名）
    :return: 存活线程集合的浅拷贝
    """
    with _OWNER_TABLES_LOCK:
        return {t for t in _owner_threads.get(owner, ()) if t.is_alive()}


__all__ = [
    "await_with_timeout",
    "cancel_all_background_tasks",
    "install_owner_task_factory",
    "cancel_owner_tasks",
    "get_owner_tasks",
    "get_owner_threads",
    "get_owner_timers",
    "register_main_loop",
    "run_main_loop",
    "spawn_background",
    "spawn_later",
    "spawn_thread",
]


# ==================== Owner 感知的 Task Factory ====================
#
# asyncio 官方扩展点（loop.set_task_factory）：事件循环上**任何**任务创建
# （含第三方库 aiohttp / APScheduler 等内部 create_task）都会经过这里。
# 创建瞬间读取 current_owner——owner_scope 上下文内的任务自动登记到归属表，
# 卸载时随 cancel_owner_tasks 兜底取消；无归属上下文（框架自身）的任务
# 不登记、行为与默认完全一致。

_FACTORY_INSTALLED_LOOPS: weakref.WeakSet[asyncio.AbstractEventLoop] = weakref.WeakSet()


def _owner_aware_task_factory(loop: asyncio.AbstractEventLoop, coro: Any, **kwargs: Any) -> asyncio.Task[Any]:
    """{!--< internal-use >!--} 任务创建钩子：归属上下文内的任务自动登记（供卸载兜底取消）

    ``**kwargs`` 必须保留并向 :class:`asyncio.Task` 透传：Python 3.13 起
    事件循环以 ``factory(loop, coro, **kwargs)`` 调用任务工厂（携带 context）。

    ``loop`` 必须显式回传给 Task：Python 3.14.6 之前的 3.14 系列版本``Task(loop=None)`` 不再可靠
    解析当前循环，配合 ``eager_start=True``（aiohttp 等库的请求路径会传）会以
    ``AttributeError: 'NoneType' object has no attribute 'is_running'`` 失败。
    """
    task = asyncio.Task(coro, loop=loop, **kwargs)
    owner = current_owner.get()
    if owner is not None:
        _track_owner_task(owner, task)
    return task


def install_owner_task_factory(loop: asyncio.AbstractEventLoop) -> bool:
    """
    为事件循环安装 owner 感知的任务工厂（幂等）

    安装后，`owner_scope` 上下文内通过 `asyncio.create_task` / `ensure_future`
    创建的**所有**任务（包括第三方库内部创建的）自动登记到当前归属者名下，
    模块卸载 / 适配器关闭时随 `cancel_owner_tasks` 兜底取消。无归属上下文
    （owner=None）的任务不受影响。

    由 `register_main_loop` 在框架启动时自动调用。

    :param loop: 目标事件循环
    :return: 是否实际安装（重复调用返回 False）
    """
    if loop in _FACTORY_INSTALLED_LOOPS:
        return False
    # 协议标注（typeshed _TaskFactory）未覆盖 3.13 的 **kwargs 调用形态，
    # 运行时签名以 3.11–3.15 实际调用约定为准，此处断言绕开协议收窄
    loop.set_task_factory(cast(Any, _owner_aware_task_factory))
    _FACTORY_INSTALLED_LOOPS.add(loop)
    return True
