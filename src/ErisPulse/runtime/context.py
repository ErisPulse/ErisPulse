"""
ErisPulse 运行时上下文

提供 contextvars 基础设施，用于追踪事件处理器、路由等资源的归属者。
在模块/适配器加载期间设置当前 owner，使资源注册能自动标记来源，
从而支持按模块精确清理（热禁用、热重载）。

{!--< tips >!--}
使用方式::

    from ErisPulse.runtime.context import owner_scope, get_current_owner
    # 或通过 SDK：sdk.context.owner_scope(...) / sdk.context.get_current_owner()

    # 在指定 owner 上下文下执行代码块（自动复位）
    with owner_scope("Dashboard"):
        # 注册的 handler 会自动打上 owner="Dashboard"
        pass

    # 读取当前 owner
    owner = get_current_owner()  # 返回 "Dashboard" 或 None
{!--< /tips >!--}
"""

import functools
import inspect
import sys
import types
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, ParamSpec, TypeVar, cast

from ..Core.constants import ENTRY_SCRIPT_OWNER

#: 当前资源归属者（模块名或适配器平台名）。
#: 在模块/适配器加载期间由框架设置，事件处理器注册时读取。
#: 值为 None 表示当前不在任何模块/适配器的加载上下文中。
current_owner: ContextVar[str | None] = ContextVar("current_owner", default=None)

#: 当前跨模块调用的调用方身份（模块名或适配器平台名）。
#:
#: 生命周期
#:   由 ``Core/module.py:ModuleManager.call`` 在执行目标模块方法期间注入：
#:   调用发生时捕获 ``current_owner``（即调用方），目标方法执行期间
#:   ``current_owner`` 归因到目标模块（日志/出站发送归属谁的代码归因谁），
#:   而 ``current_caller`` 保留调用方身份，供被调方识别"谁在调用我"。
#:
#: 用途
#:   工具模块（定时任务 / 注册表等）经 ``module.call`` 被调用时，
#:   通过 ``get_current_caller()`` 获取调用来源模块，为托管资源正确记名
#:   （``on_cleanup`` 在 owner 上下文缺失时同样回退读取此值）。
current_caller: ContextVar[str | None] = ContextVar("current_caller", default=None)

#: 当前 handler / Task 执行期间累计的 wait_reply 调用记录。
#:
#: 生命周期
#:   由 ``Core/adapter.py:_dispatch_handler_task`` 在 Task 入口初始化为空 list，
#:   由 ``Core/Event/base.py:_invoke_handler`` 在每个 handler 入口切换为局部 list（结束后回填外层），
#:   由 ``Core/Event/command.py:wait_reply`` 在每次等待用户回复时追加一条记录。
#:
#: 记录格式
#:   ``{"owner": str|None, "duration": float, "wait_key": str}``
#:
#: 用途
#:   slow-log 判定时读取此列表，将其中累计的 ``duration`` 从总耗时中扣除，
#:   避免"等待用户回复"被误报为慢处理器。
handler_waits: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "handler_waits", default=None
)

#: 当前事件的处理链路追踪 ID（trace-id）。
#:
#: 生命周期
#:   由 ``Core/adapter.py:emit`` 在事件入站时从 ``event["id"]`` 取得（缺失则生成），
#:   随事件分发复制到各 handler Task 的上下文；
#:   出站发送（``Core/Bases/adapter.py`` Send 钩子）与 lifecycle 钩子数据自动携带。
#:
#: 用途
#:   一条消息被多个模块接力处理时，入站 → 处理 → 出站全链路可用同一 ID 串联
#:   （日志、send_ctx、lifecycle data 中的 ``trace_id`` 字段）。
current_trace_id: ContextVar[str | None] = ContextVar("current_trace_id", default=None)

#: 当前事件处理链路的触发账户标识。
#:
#: 由 ``Core/adapter.py:emit`` 在事件入站时写入（出站账户口径 ``self.account_id
#: or self.user_id``，见 ``Core/scope.py:account_id_from_event``），随事件分发
#: 复制到各 handler Task 的上下文；Send / Api 链路未显式指定账户时据此兜底
#: 绑定，使模块处理事件时无需显式 ``.Using()`` 即可回复到正确的接收账户。
current_event_account: ContextVar[str] = ContextVar("current_event_account", default="")

#: 消息回执账本（message transaction）。
#:
#: 生命周期
#:   由 ``Event.message_tx()`` 上下文管理器置为空 list，
#:   由 ``Core/Bases/adapter.py`` Send 钩子在每次成功发送（响应含非空
#:   ``message_id``）时追加一条回执，``message_tx`` 退出异常时逆序撤回。
#:
#: 记录格式
#:   ``{"platform": str, "bot_id": str, "message_id": str, "trace_id": str|None}``
#:
#: 用途
#:   消息事务：handler 中途失败时自动撤回本次事务内已发送的消息
#:   （能力感知：适配器未实现 delete_message 时跳过）。
send_receipts: ContextVar[list[dict[str, str]] | None] = ContextVar(
    "send_receipts", default=None
)

#: 当前跨事件聚合的关联 ID。
#:
#: 生命周期
#:   由 :func:`restore_context` 恢复，并在 ``Event.aggregate()`` 等待期间持有；
#:   :func:`capture_context` 读取后随外部调用透传。
#:
#: 用途
#:   跨服 RPC 响应方恢复后，``Event.contribute()`` / ``Event.aggregate()`` 未传
#:   ``correlation_id`` 时据此关联回原聚合条目。
current_correlation_id: ContextVar[str | None] = ContextVar(
    "current_correlation_id", default=None
)

#: 当前会话串行回合（:class:`ErisPulse.Core.Event.serial._SerialTurn`）。
#:
#: 生命周期
#:   由 ``Core/adapter.py:_dispatch_handler_task`` 在串行消息事件的 handler Task
#:   入口写入，Task 退出回合时复位。
#:
#: 用途
#:   交互等待（wait_reply / select / wait_for / aggregate）在等待期间据此让出
#:   会话执行权、结果到达后重新排回。
current_serial_turn: ContextVar[Any | None] = ContextVar(
    "current_serial_turn", default=None
)


@contextmanager
def owner_scope(owner: str | None):
    """
    在指定 owner 上下文下执行代码块（退出时自动复位 current_owner）

    模块/适配器在非加载场景下注册资源（命令/事件处理器/路由/生命周期钩子）时，
    可用本上下文管理器让资源自动归属到指定 owner，从而被作用域过滤与按 owner 清理识别。
    比手写 ``token = current_owner.set(...); try/finally: reset`` 更简洁安全。

    :param owner: 资源归属者（模块名或适配器平台名），None 表示清除当前 owner

    :example:
    >>> with owner_scope("MyModule"):
    ...     @command("hello")
    ...     async def hello(event): ...
    """
    token = current_owner.set(owner)
    try:
        yield
    finally:
        current_owner.reset(token)


_P = ParamSpec("_P")
_T = TypeVar("_T")


def bind_owner(fn: Callable[_P, _T]) -> Callable[_P, _T]:
    """
    将函数绑定到**创建时**的 owner 上下文（"谁创建谁运行"）

    装饰/包装瞬间捕获 ``current_owner``，此后无论谁、从哪个线程或事件循环
    调用返回的包装函数，都以原 owner 身份执行（进入时 set、退出时 reset）。

    用于回调与线程入口：新线程默认空上下文，Timer 线程 / watcher 线程等
    无上下文的触发路径 ``current_owner`` 为 None，其内创建的任务不进
    归属表、模块卸载时不取消（跨 loop 残留的来源之一）——经本函数包装后
    归属随身携带，不再流失。``owner_scope`` 作用于代码块，本函数把上下文
    "缝进"函数本身。

    ``async`` 函数保持 ``async``，且 owner 跨全部 ``await`` 生效；普通函数
    仅在调用同步执行期间生效（返回 awaitable 但非 coroutine function 的
    函数，其 awaitable 执行阶段不携带 owner）。

    :param fn: 待绑定的同步/异步函数
    :return: 同签名包装函数（调用期间 current_owner = 包装时捕获值）

    :example:
    >>> # 回调交给无线程上下文的调度器 / 线程池前，先把归属缝进函数：
    >>> scheduler.submit(bind_owner(self._poll))
    """
    bound_owner = current_owner.get()

    if inspect.iscoroutinefunction(fn):

        @functools.wraps(fn)
        async def _async_bound(*args: _P.args, **kwargs: _P.kwargs) -> Any:
            token = current_owner.set(bound_owner)
            try:
                return await fn(*args, **kwargs)
            finally:
                current_owner.reset(token)

        return cast("Callable[_P, _T]", _async_bound)

    @functools.wraps(fn)
    def _bound(*args: _P.args, **kwargs: _P.kwargs) -> Any:
        token = current_owner.set(bound_owner)
        try:
            return fn(*args, **kwargs)
        finally:
            current_owner.reset(token)

    return cast("Callable[_P, _T]", _bound)


def get_current_owner() -> str | None:
    """
    获取当前资源归属者（模块名或适配器平台名）

    在事件处理器 / 命令 / 钩子执行期间，框架已注入对应模块或适配器的 owner，
    可用于日志归因、权限判断等。

    :return: 当前 owner，不在任何加载/执行上下文时返回 None

    :example:
    >>> owner = get_current_owner()
    """
    return current_owner.get()


def get_current_caller() -> str | None:
    """
    获取当前跨模块调用的调用方身份（模块名或适配器平台名）

    经 ``sdk.module.call()`` 被调用期间，``current_owner`` 已归因到目标
    模块（自己的代码归属自己），而调用方身份保留在本上下文中——被调方
    可据此识别"谁在调用我"。直接属性访问（``sdk.Cron.once(...)``）不经
    此上下文，此时调用方身份即 ``get_current_owner()``。

    :return: 调用方身份，非 ``module.call`` 调用链或框架层调用时返回 None

    :example:
    >>> caller = get_current_caller()  # "OrderModule" 或 None
    """
    return current_caller.get()


def get_handler_waits() -> list[dict[str, Any]] | None:
    """
    获取当前 handler 的 wait_reply 调用记录（slow-log 归因用）

    :return: 记录列表或 None（不在 handler / Task 上下文内）
    """
    return handler_waits.get()


def get_current_event_account() -> str:
    """
    获取当前事件处理链路的触发账户标识

    在事件分发 / handler 执行期间可读取，Send / Api 链路未显式指定账户时
    据此兜底绑定；不在事件处理上下文内（如后台定时任务）返回空字符串。

    :return: 当前触发账户标识或空字符串

    :example:
    >>> account = get_current_event_account()
    """
    return current_event_account.get()


def get_current_trace_id() -> str | None:
    """
    获取当前事件处理链路的追踪 ID（trace-id）

    在事件分发 / handler 执行 / 出站发送期间可读取，用于跨模块日志关联；
    不在事件处理上下文内（如后台定时任务）返回 None。

    :return: 当前 trace-id 或 None

    :example:
    >>> trace_id = get_current_trace_id()
    """
    return current_trace_id.get()


def get_send_receipts() -> list[dict[str, str]] | None:
    """
    获取当前消息事务的回执账本

    仅在 ``Event.message_tx()`` 事务内返回非 None；
    可用于查看本次事务已发送了哪些消息。

    :return: 回执记录列表或 None（不在事务内）

    :example:
    >>> receipts = get_send_receipts()
    """
    return send_receipts.get()


# ==================== 链路上下文的捕获与恢复 ====================


def capture_context(correlation_id: "str | None" = None) -> "dict[str, str]":
    """
    捕获当前链路上下文，供跨进程 / 跨服务器调用透传

    返回纯字符串字典，可直接序列化进请求体或消息。响应方用
    :func:`restore_context` 恢复后，其日志、台账与 ``aggregate()`` 投递即与
    发起链路关联。

    :param correlation_id: 关联 ID；None 时取 ``current_correlation_id``
    :return: ``trace_id``（链路追踪 ID）、``correlation_id``（聚合关联 ID）、
             ``event_account``（触发账户）、``origin_owner``（发起方归属），
             缺失项为空字符串

    :example:
    >>> bundle = capture_context(correlation_id=cid)
    >>> await remote.call(payload, context=bundle)  # 业务自定协议携带
    """
    return {
        "trace_id": current_trace_id.get() or "",
        "correlation_id": correlation_id or current_correlation_id.get() or "",
        "event_account": current_event_account.get() or "",
        "origin_owner": current_owner.get() or "",
    }


@contextmanager
def restore_context(bundle: "Mapping[str, str] | None"):
    """
    在当前任务内恢复链路上下文（:func:`capture_context` 的逆操作）

    只恢复追踪 ID 与聚合关联 ID：归属（owner）与触发账户保持调用方自身的
    上下文不变，资源归属与出站路由不受外来数据影响。bundle 为 None 或空字典时
    为空操作；bundle 中缺失或为空字符串的键保留调用方当前值。

    :param bundle: :func:`capture_context` 的返回值；None 时为空操作

    :example:
    >>> with restore_context(request["context"]):
    ...     event.contribute("rpc", result)
    """
    if not bundle:
        yield
        return
    trace_token = None
    trace_id = bundle.get("trace_id")
    if trace_id:
        trace_token = current_trace_id.set(trace_id)
    correlation_token = None
    correlation = bundle.get("correlation_id")
    if correlation:
        correlation_token = current_correlation_id.set(correlation)
    try:
        yield
    finally:
        if correlation_token is not None:
            current_correlation_id.reset(correlation_token)
        if trace_token is not None:
            current_trace_id.reset(trace_token)


# ==================== 入口脚本的隐式归属 ====================

_FRAMEWORK_ROOT = __name__.split(".", 1)[0]


def _in_framework(frame: "types.FrameType | None") -> bool:
    """{!--< internal-use >!--} 帧所属模块是否位于框架包内"""
    if frame is None:
        return False
    return (frame.f_globals.get("__name__") or "").split(".", 1)[0] == _FRAMEWORK_ROOT


def registration_owner(*, via_framework: int = 0) -> "str | None":
    """
    注册点归属解析：当前 owner 上下文优先；无上下文且注册入口由入口脚本
    （``__main__``）直接调用时归属入口 owner

    模块 / 适配器加载与处理器执行期间 ``current_owner`` 已注入，返回值与直接
    读取一致。入口脚本顶层直接注册（嵌入式写法）时无 owner 上下文，资源归属
    入口 owner，可经 ``ownership.reclaim`` 回收，并随 ``sdk.uninit()`` 清理。

    :param via_framework: 读取点与调用方之间允许的框架内中间帧数（注册经装饰器
        闭包等一层框架函数转调时为 1）；中间帧不属于框架时视为无归属
    :return: owner 名；无 owner 上下文且调用方不是入口脚本时为 None
    """
    owner = current_owner.get()
    if owner is not None:
        return owner
    frame = sys._getframe(1)
    if frame is None:
        return None
    for _ in range(via_framework):
        frame = frame.f_back
        if frame is None or not _in_framework(frame):
            return None
    caller = frame.f_back
    if caller is not None and caller.f_globals.get("__name__") == ENTRY_SCRIPT_OWNER:
        return ENTRY_SCRIPT_OWNER
    return None


def entry_owned(fn: Callable[_P, _T]) -> Callable[_P, _T]:
    """
    装饰注册入口（直接调用的注册函数，或供用户应用的装饰器闭包）：调用方为
    入口脚本且无 owner 上下文时，在入口 owner 上下文内执行

    入口内各登记点读取 ``current_owner`` 即得到入口 owner，无需逐点改写。

    :param fn: 同步的注册入口函数
    :return: 包装后的函数（签名不变）
    """
    if inspect.iscoroutinefunction(fn):
        raise TypeError("entry_owned only supports sync functions")

    @functools.wraps(fn)
    def _owned(*args: _P.args, **kwargs: _P.kwargs) -> _T:
        owner = registration_owner()
        if owner is None:
            return fn(*args, **kwargs)
        with owner_scope(owner):
            return fn(*args, **kwargs)

    return _owned


__all__ = [
    "bind_owner",
    "capture_context",
    "current_caller",
    "current_correlation_id",
    "current_owner",
    "current_serial_turn",
    "current_trace_id",
    "entry_owned",
    "get_current_caller",
    "get_current_owner",
    "get_current_trace_id",
    "get_handler_waits",
    "get_send_receipts",
    "handler_waits",
    "owner_scope",
    "registration_owner",
    "restore_context",
    "send_receipts",
]
