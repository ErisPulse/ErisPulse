"""
SendDSL 批量构建系统

提供 :class:`SendBuilder`（``Build()``，多对一：多条消息发往一个目标）与
:class:`ManyBuilder`（``ToMany()``，一对多：同一组消息发往多个发送目标）；
:class:`~ErisPulse.Core.Bases.api_dsl.ApiManyBuilder`（``Api.ToMany()``，多账号 × 多参数批量调用）
复用本模块的执行选项与执行引擎。
每条发送各自应用 Timeout/Retry（失败继续、重试失败的），整批层面统一
Hook/OnError/OnProgress；每条发送都经 SendDSL 的标准出站链路发出（作用域出站判定、
影子拦截、message.sending / message.sent、消息事务回执、收件箱记录）。

一对多模式下，带 :func:`fanout` 标记的链式方法每调用一次就是该维度的一个取值
（相同取值去重），最后按所有维度的笛卡尔积逐条发送。

多对一：``adapter.Send.To("user", "123").Build().Text("...").Image("...")``
一对多：``adapter.Send.ToMany().To("group", "1").To("group", "2").Using("bot1").Using("bot2").Text("公告")``
执行：``await builder.send_all()``（默认并行，``.Sequential()`` 切换串行）

{!--< tips >!--}
1. Build() / ToMany() 之前的 At/AtAll/Reply/规则会继承到整批
2. 默认并行执行，需要保证消息顺序时调用 .Sequential()；.Concurrency(n) 限制并发数，.Interval(秒) 限制发送间隔
3. 失败的条目会自动重试（沿用 Retry 规则），其他条目继续发送；.FailFast() 在出现失败后不再发送剩余条目
4. 一对多的结果按发送目标分组：第 t 个发送目标的第 i 条意图位于 results[t * 意图数 + i]
5. 每个扇出维度 X 都自动有 XEach(iterable) 按序列延长该维度；ToEach 接受事件（取其发送目标与出站账户）
{!--< /tips >!--}
"""

import asyncio
import itertools
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Self, TypeAlias

from ..constants import (
    SEND_BUILDER_DEFAULT_CONCURRENCY,
    SEND_BUILDER_DEFAULT_INTERVAL_SECS,
)
from ..i18n import i18n
from ..logger import logger
from .send_rules import _invoke_callback, _is_success

if TYPE_CHECKING:
    from .adapter import SendDSL

# 扇出维度标记的属性名：带该标记的 SendDSL 链式方法在 ToMany 模式下按维度收集取值
_FANOUT_ATTR = "__erispulse_fanout__"

# 一次链式调用：(位置参数, 关键字参数)
_Call: TypeAlias = tuple[tuple[Any, ...], dict[str, Any]]


def fanout(name: str | None = None) -> Callable:
    """
    将 SendDSL 链式方法标记为一对多扇出维度

    被标记的方法在 :meth:`SendDSL.ToMany` 模式下每调用一次就是该维度的一个取值，
    按所有维度的笛卡尔积逐条发送；方法须返回 ``Self``。``To`` / ``Using`` /
    ``Account`` 已内置标记，适配器自定义的链式方法加上本装饰器即成为新维度。

    :param name: 所属维度名；None 时取方法名。别名方法传入同一维度名即归入同一条链
        （``Account`` 与 ``Using`` 同链）
    :return: 原方法（附加标记）

    :example:
    >>> class MySend(SendDSL):
    ...     @fanout()
    ...     def Region(self, region: str) -> Self:
    ...         self._region = region
    ...         return self
    >>> await adapter.Send.ToMany().Region("cn").Region("us").Text("公告").send_all()
    """

    def decorate(method: Callable) -> Callable:
        setattr(method, _FANOUT_ATTR, name or getattr(method, "__name__", ""))
        return method

    return decorate


def _fanout_dimension_of(method: Any) -> str | None:
    """{!--< internal-use >!--} 返回链式方法所属的扇出维度名；未标记时为 None"""
    dimension = getattr(method, _FANOUT_ATTR, None)
    return str(dimension) if dimension else None


@dataclass
class BatchContext:
    """
    批量发送的实时执行上下文

    在批量执行过程中持续更新，并传递给 OnProgress / OnError 回调。

    :ivar task_id: 批次唯一标识
    :ivar total: 批次总条数
    :ivar completed: 已完成条数（成功 + 失败，不含 FailFast 跳过的）
    :ivar succeeded: 成功条数
    :ivar failed: 失败条数
    :ivar stage: 批次阶段：
        ``"pending"``（待执行）、``"sending"``（执行中）、
        ``"success"``（全部成功）、``"partial"``（部分成功）、
        ``"failed"``（全部失败）
    :ivar results: 每条结果（按发送目标分组、组内按意图顺序），失败的为 None
    :ivar errors: 每条错误（顺序与 results 一致），成功的为 None
    :ivar started_at: 开始时间戳
    :ivar finished_at: 结束时间戳，未结束时为 None
    :ivar extra: 预留扩展字段（FailFast 跳过条目数记于 ``skipped``）
    :ivar plan: 每个发送目标对应的链式调用组合（``{维度名: (位置参数, 关键字参数)}``），
        第 t 个发送目标的第 i 条意图对应 ``results[t * 意图数 + i]``；
        多对一模式下为进入 Build 前的目标与账号
    """

    task_id: str
    total: int = 0
    completed: int = 0
    succeeded: int = 0
    failed: int = 0
    stage: str = "pending"
    results: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    started_at: float = field(default_factory=time.monotonic)
    finished_at: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    plan: list = field(default_factory=list)

    @property
    def elapsed(self) -> float:
        """已耗时（秒）"""
        end = self.finished_at if self.finished_at is not None else time.monotonic()
        return max(0.0, end - self.started_at)

    def to_dict(self) -> dict[str, Any]:
        """转为可序列化字典（用于日志/上报）"""
        return {
            "task_id": self.task_id,
            "total": self.total,
            "completed": self.completed,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "stage": self.stage,
            "elapsed": self.elapsed,
            "results": self.results,
            "errors": [repr(e) if e is not None else None for e in self.errors],
            "extra": dict(self.extra),
            "plan": [
                {name: {"args": list(args), "kwargs": dict(kwargs)} for name, (args, kwargs) in job.items()}
                for job in self.plan
            ],
        }


@dataclass
class _Segment:
    """{!--< internal-use >!--} 一段链：各维度的取值（段内相乘）"""

    order: list[str] = field(default_factory=list)
    chains: dict[str, list[_Call]] = field(default_factory=dict)
    seen: dict[str, set] = field(default_factory=dict)

    def add(self, dimension: str, call: _Call) -> None:
        """{!--< internal-use >!--} 取值去重后追加到维度链（保留首次出现顺序）"""
        args, kwargs = call
        key = (args, tuple(sorted(kwargs.items())))
        seen = self.seen.setdefault(dimension, set())
        if key in seen:
            return
        seen.add(key)
        if dimension not in self.chains:
            self.order.append(dimension)
        self.chains.setdefault(dimension, []).append(call)

    @property
    def active(self) -> bool:
        """{!--< internal-use >!--} 是否记录了任一取值"""
        return bool(self.chains)

    def combos(self) -> list[dict[str, _Call]]:
        """{!--< internal-use >!--} 段内各维度取值的笛卡尔积（维度按首次出现顺序）；无取值时为单个空组合"""
        if not self.chains:
            return [{}]
        return [
            dict(zip(self.order, combo, strict=True))
            for combo in itertools.product(*(self.chains[name] for name in self.order))
        ]


class _BatchOptions:
    """{!--< internal-use >!--} 批量执行选项与整批回调（SendBuilder / ManyBuilder / ApiManyBuilder 共用）"""

    def _init_options(self, rules: dict | None = None) -> None:
        # 规则字典：retry / timeout 作用于每条调用；hooks / on_error / on_progress 为整批回调
        self._rules: dict[str, Any] = dict(rules) if rules else {}
        if self._rules.get("hooks"):
            self._rules["hooks"] = list(self._rules["hooks"])
        # 执行模式：默认并行
        self._sequential: bool = False
        # 并发上限：0 表示不限
        self._concurrency: int = SEND_BUILDER_DEFAULT_CONCURRENCY
        # 相邻两次调用的启动间隔（秒）：0 表示不限
        self._interval: float = SEND_BUILDER_DEFAULT_INTERVAL_SECS
        # 出现失败后不再执行剩余条目
        self._fail_fast: bool = False
        # 整批延迟
        self._defer: float = float(self._rules.get("defer", 0.0) or 0.0)

    # ==================== 执行模式 ====================

    def Sequential(self) -> Self:
        """
        切换为串行执行（按发送目标、意图顺序依次执行）

        保证到达顺序，但总耗时为各条耗时之和。

        :return: 构建器实例自身
        """
        self._sequential = True
        return self

    def Parallel(self) -> Self:
        """
        切换为并行执行（默认）

        并发执行所有条目，总耗时约等于最慢的一条。不保证到达顺序。

        :return: 构建器实例自身
        """
        self._sequential = False
        return self

    def Concurrency(self, limit: int) -> Self:
        """
        限制并行执行时的并发数

        仅对并行模式生效；串行模式恒为 1。

        :param limit: 同时在途的调用上限（<= 0 表示不限）
        """
        self._concurrency = max(0, int(limit))
        return self

    def Interval(self, seconds: float) -> Self:
        """
        设置相邻两次调用的启动间隔

        任意两次调用的启动时间相差不少于该间隔（并行模式下同样生效）。

        :param seconds: 间隔秒数（<= 0 表示不限）
        """
        self._interval = max(0.0, float(seconds))
        return self

    def FailFast(self) -> Self:
        """
        出现失败后不再执行剩余条目

        在途的调用等待完成，未执行条目的结果为 None，跳过条数记于
        ``BatchContext.extra["skipped"]``。
        """
        self._fail_fast = True
        return self

    # ==================== 批量规则 ====================

    def Retry(self, times: int = 1) -> Self:
        """
        设置每条调用的失败重试次数（作用于每条，非整批重试）

        :param times: 重试次数（不含首次），默认 1
        """
        self._rules["retry"] = max(1, int(times) + 1)
        return self

    def Timeout(self, seconds: float) -> Self:
        """
        设置每条调用的单次超时时间

        :param seconds: 超时秒数
        """
        self._rules["timeout"] = max(0.0, float(seconds))
        return self

    def Defer(self, seconds: float = 1.0) -> Self:
        """
        延迟执行整批

        :param seconds: 延迟秒数
        """
        self._defer = max(0.0, float(seconds))
        return self

    def Hook(self, callback: Callable) -> Self:
        """
        附加整批成功后的回调

        仅当批次全部成功时触发一次，回调签名为 ``callback(results: list)``。

        :param callback: 回调函数（同步或协程），接收结果列表
        """
        self._rules.setdefault("hooks", []).append(callback)
        return self

    def OnError(self, callback: Callable) -> Self:
        """
        设置批次失败回调

        批次存在任意失败条目时触发一次，回调签名为 ``callback(ctx: BatchContext)``。

        :param callback: 回调函数（同步或协程）
        """
        self._rules["on_error"] = callback
        return self

    def OnProgress(self, callback: Callable) -> Self:
        """
        设置批次进度回调

        每条完成时触发，回调签名为 ``callback(ctx: BatchContext)``。

        :param callback: 回调函数（同步或协程）
        """
        self._rules["on_progress"] = callback
        return self

    def start(self) -> asyncio.Task:
        """
        执行整批

        :return: ``asyncio.Task``，await 后返回每条结果的列表
        """
        try:
            return asyncio.create_task(self._run())
        except RuntimeError:
            return asyncio.ensure_future(self._run())

    async def _run(self) -> list:
        raise NotImplementedError

    def _item_rules(self) -> dict[str, Any]:
        """{!--< internal-use >!--} 每条调用的规则：只带重试 / 超时；整批回调不随单条触发"""
        item_rules: dict[str, Any] = {"retry": self._rules.get("retry", 1)}
        if self._rules.get("timeout"):
            item_rules["timeout"] = self._rules["timeout"]
        return item_rules


class _BatchDriver:
    """{!--< internal-use >!--} 批量执行引擎：按选项调度各条执行并维护 BatchContext"""

    @staticmethod
    async def drive(
        ctx: BatchContext,
        exec_one: Callable[[int], Awaitable[Any]],
        *,
        sequential: bool,
        concurrency: int,
        interval: float,
        fail_fast: bool,
    ) -> None:
        # 启动间隔闸门：任意两次调用的启动时间相差不小于设定间隔
        _gate = asyncio.Lock()
        _next_start = 0.0

        async def _admit() -> None:
            nonlocal _next_start
            if interval <= 0:
                return
            async with _gate:
                wait = _next_start - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                _next_start = time.monotonic() + interval

        pending = iter(range(ctx.total))
        skipped = 0

        async def _worker() -> None:
            nonlocal skipped
            while True:
                try:
                    idx = next(pending)
                except StopIteration:
                    return
                if fail_fast and ctx.failed > 0:
                    skipped += 1
                    continue
                await _admit()
                await exec_one(idx)

        if sequential:
            workers = 1
        else:
            workers = concurrency if concurrency > 0 else max(ctx.total, 1)
        await asyncio.gather(*[_worker() for _ in range(workers)])
        if skipped:
            ctx.extra["skipped"] = skipped

    @staticmethod
    async def finish(ctx: BatchContext, rules: dict[str, Any]) -> None:
        # 结果判定
        if ctx.total == 0 or ctx.failed == 0:
            ctx.stage = "success"
        elif ctx.succeeded == 0:
            ctx.stage = "failed"
        else:
            ctx.stage = "partial"
        ctx.finished_at = time.monotonic()

        # 通知最终阶段（success/partial/failed）
        await _invoke_callback(rules.get("on_progress"), ctx)

        # Hook（全部成功）
        if ctx.stage == "success":
            for hook in rules.get("hooks", []) or []:
                try:
                    ret = hook(ctx.results)
                    if asyncio.iscoroutine(ret):
                        await ret
                except Exception as exc:

                    logger.warning(i18n.t("core.sendbuilder.hook_error", error=repr(exc)))

        # OnError（存在失败）
        if ctx.failed > 0 and rules.get("on_error") is not None:
            await _invoke_callback(rules["on_error"], ctx)

    @staticmethod
    async def begin(ctx: BatchContext, rules: dict[str, Any], defer: float) -> None:
        if defer > 0:
            await asyncio.sleep(defer)
        ctx.stage = "sending"
        await _invoke_callback(rules.get("on_progress"), ctx)


class _BatchBase(_BatchOptions):
    """{!--< internal-use >!--} 批量构建器公共部分：修饰器、执行引擎对接"""

    def __init__(self, send_dsl: "SendDSL"):
        """
        从 SendDSL 实例构建批量发送器

        :param send_dsl: 进入 Build / ToMany 前的 SendDSL 实例（继承其修饰器与规则）
        """
        self._adapter = send_dsl._adapter
        self._target_type = send_dsl._target_type
        self._target_id = send_dsl._target_id
        self._account_id = send_dsl._account_id
        # 修饰器（作用于整批所有消息）
        self._at_user_ids: list[str] = list(send_dsl._at_user_ids)
        self._reply_message_id: str | None = send_dsl._reply_message_id
        self._at_all: bool = send_dsl._at_all
        self._init_options(send_dsl._rules)
        # 发送意图队列：[(method_name, args, kwargs), ...]
        self._intents: list[tuple[str, tuple, dict]] = []

    # ==================== 修饰器（作用于整批）====================

    def At(self, user_id: str) -> Self:
        """
        @指定用户（作用于整批所有消息）

        :param user_id: 要@的用户ID
        :return: 构建器实例自身
        """
        self._at_user_ids.append(user_id)
        return self

    def AtAll(self) -> Self:
        """@全体成员（作用于整批所有消息）"""
        self._at_all = True
        return self

    def Reply(self, message_id: str) -> Self:
        """
        回复指定消息（作用于整批所有消息）

        :param message_id: 要回复的消息ID
        """
        self._reply_message_id = message_id
        return self

    # ==================== 执行 ====================

    def send_all(self) -> asyncio.Task:
        """
        执行整批发送

        根据执行模式（默认并行 / .Sequential() 串行）发送所有意图，
        失败的条目自动重试（沿用 Retry 规则），其他条目继续发送。

        :return: ``asyncio.Task``，await 后返回每条结果的列表（第 t 个发送目标的
            第 i 条意图位于 ``t * 意图数 + i``）
        """
        return self.start()

    async def _run(self) -> list:
        plan = self._build_plan()
        n_intents = len(self._intents)
        ctx = BatchContext(
            task_id=uuid.uuid4().hex[:12],
            total=len(plan) * n_intents,
            results=[None] * (len(plan) * n_intents),
            errors=[None] * (len(plan) * n_intents),
            plan=plan,
        )
        item_rules = self._item_rules()
        on_progress = self._rules.get("on_progress")

        async def _exec_one(idx: int):
            job = ctx.plan[idx // n_intents]
            method_name, args, kwargs = self._intents[idx % n_intents]
            try:
                send_inst = self._make_send_instance(job)
            except Exception as exc:
                ctx.errors[idx] = exc
                ctx.completed += 1
                ctx.failed += 1
                await _invoke_callback(on_progress, ctx)
                return
            method = self._resolve_method(send_inst, method_name)
            if method is None:
                ctx.errors[idx] = AttributeError(
                    i18n.t(
                        "core.adapter.send_method_not_implemented",
                        platform=self._adapter.__class__.__name__,
                        method=method_name,
                    )
                )
                ctx.completed += 1
                ctx.failed += 1
                await _invoke_callback(on_progress, ctx)
                return

            # 每条发送只带重试 / 超时规则，经 SendDSL 标准出站链路发出
            send_inst._rules = item_rules
            try:
                result = await self._await_send(method(*args, **kwargs))
                ctx.results[idx] = result
                if _is_success(result):
                    ctx.succeeded += 1
                else:
                    ctx.failed += 1
                    ctx.errors[idx] = result
            except asyncio.CancelledError:
                ctx.errors[idx] = asyncio.CancelledError()
                ctx.failed += 1
                ctx.completed += 1
                raise
            except BaseException as exc:
                ctx.results[idx] = None
                ctx.errors[idx] = exc
                ctx.failed += 1
            ctx.completed += 1
            await _invoke_callback(on_progress, ctx)

        await _BatchDriver.begin(ctx, self._rules, self._defer)
        await _BatchDriver.drive(
            ctx,
            _exec_one,
            sequential=self._sequential,
            concurrency=self._concurrency,
            interval=self._interval,
            fail_fast=self._fail_fast,
        )
        await _BatchDriver.finish(ctx, self._rules)
        return ctx.results

    # ==================== 内部工具 ====================

    def _build_plan(self) -> list:
        """{!--< internal-use >!--} 本批的发送目标列表，每项为 ``{维度名: (位置参数, 关键字参数)}``"""
        raise NotImplementedError

    def _make_send_instance(self, job: dict) -> "SendDSL":
        """{!--< internal-use >!--} 创建某个发送目标对应的 SendDSL 实例（每条发送独立实例）"""
        raise NotImplementedError

    def _send_cls(self) -> type:
        """
        {!--< internal-use >!--}
        适配器的 Send 类

        优先使用适配器实例上的 Send（支持实例级覆盖），回退到类属性。
        """
        sample = getattr(self._adapter, "Send", None)
        if sample is not None:
            return sample if isinstance(sample, type) else type(sample)
        return self._adapter.__class__.Send

    def _apply_shared(self, inst: "SendDSL") -> "SendDSL":
        """{!--< internal-use >!--} 应用作用于整批的修饰器"""
        inst._at_user_ids = list(self._at_user_ids)
        inst._at_all = self._at_all
        inst._reply_message_id = self._reply_message_id
        return inst

    @staticmethod
    def _resolve_method(send_inst: "SendDSL", method_name: str) -> Callable | None:
        """
        {!--< internal-use >!--}
        在 SendDSL 实例上解析发送方法（大小写不敏感）

        解析结果为经标准出站链路包装的方法。

        :return: 可调用的发送方法；下划线开头或未实现时为 None
        """
        if method_name.startswith("_"):
            return None
        try:
            method = getattr(send_inst, method_name)
        except AttributeError:
            return None
        return method if callable(method) else None

    @staticmethod
    async def _await_send(result: Any) -> Any:
        """{!--< internal-use >!--} 等待调用方法的返回值（Task / 协程 / 同步值）"""
        if asyncio.isfuture(result) or asyncio.iscoroutine(result):
            return await result
        return result


class SendBuilder(_BatchBase):
    """
    批量发送构建器（多对一）

    通过 :meth:`SendDSL.Build` 进入。在此模式下，发送方法（Text/Image 等）不再立即
    执行，而是累积为发送意图，最后通过 :meth:`send_all` 统一执行：多条消息发往
    进入前的同一个目标。

    规则统一作用于整批：
    - ``Timeout`` / ``Retry``：应用到每条发送（失败继续，重试失败的）
    - ``Hook``：整批全部成功后触发一次，接收 ``results`` 列表
    - ``OnError``：批次存在失败时触发一次，接收 :class:`BatchContext`
    - ``OnProgress``：每条完成时触发，接收 :class:`BatchContext`

    :example:
    >>> results = await (adapter.Send.To("user", "123")
    ...                  .Build()
    ...                  .Text("第一句")
    ...                  .Image("pic.jpg")
    ...                  .Retry(2)
    ...                  .send_all())
    >>> # results = [Text结果, Image结果]
    """

    def __getattr__(self, name: str):
        """
        捕获发送方法为意图

        任何非下划线、非已定义方法的属性访问，都会被视为发送方法，
        返回一个函数；调用后把 (方法名, 参数) 存入意图队列，返回 self 以继续链式。
        """
        if name.startswith("_"):
            raise AttributeError(name)
        # 防御：双下划线魔法方法等
        if name == "send_all":
            raise AttributeError(name)

        def _capture(*args, **kwargs):
            self._intents.append((name, args, kwargs))
            return self

        return _capture

    def _build_plan(self) -> list:
        job: dict[str, _Call] = {}
        if self._target_id is not None:
            job["To"] = ((self._target_type, self._target_id), {})
        if self._account_id is not None:
            job["Using"] = ((self._account_id,), {})
        return [job]

    def _make_send_instance(self, job: dict) -> "SendDSL":
        inst = self._send_cls()(
            self._adapter, self._target_type, self._target_id, self._account_id
        )
        return self._apply_shared(inst)


class ManyBuilder(_BatchBase):
    """
    一对多扇出构建器

    通过 :meth:`SendDSL.ToMany` 进入。带 :func:`fanout` 标记的链式方法（``To`` /
    ``Using`` / ``Account`` 与适配器自定义维度）每调用一次就是该维度的一个取值，
    相同取值去重；``send_all`` 按所有维度的笛卡尔积逐条发送，每个发送目标各发送
    全部意图。``Also()`` 分隔链段：段内相乘、段间取并集，用于表达指定配对而非全部
    组合。``At`` / ``AtAll`` / ``Reply`` 与规则作用于全部发送目标。

    每个维度 ``X`` 自动有 ``XEach(iterable)``：按序列顺序延长该维度。

    :example:
    >>> await (adapter.Send.ToMany()
    ...         .To("group", "1").To("group", "2")     # To 链：2 个目标
    ...         .Using("bot1").Using("bot2")           # Using 链：2 个账号
    ...         .AtAll()
    ...         .Text("公告").Image("pic.jpg")         # 2 消息
    ...         .send_all())
    >>> # 2 目标 × 2 账号 × 2 消息 = 8 条
    >>> # 指定配对：g1 走 bot1、g2 走 bot2
    >>> await (adapter.Send.ToMany()
    ...         .To("g1").Using("bot1").Also().To("g2").Using("bot2")
    ...         .Text("公告").send_all())
    """

    def __init__(self, send_dsl: "SendDSL"):
        super().__init__(send_dsl)
        # 已闭合的链段：Also() 分割，或事件 / 带账号条目产生的成对绑定
        self._closed: list[_Segment] = []
        # 当前链段
        self._open = _Segment()
        # 维度全局首次出现顺序：回放链式方法的顺序
        self._dim_order: list[str] = []

    # ==================== 捕获：维度 / 共享修饰 / 意图 ====================

    def Also(self) -> Self:
        """
        结束当前链段、开始新链段

        段内各维度取值相乘；段与段之间取并集（相同发送目标去重）。用于表达指定
        配对（目标 ↔ 账号、自定义维度间的组合）而非全部组合。

        :example:
        >>> await (adapter.Send.ToMany()
        ...         .To("g1").Using("bot1")     # 链段 1
        ...         .Also()
        ...         .To("g2").Using("bot2")     # 链段 2
        ...         .Text("公告").send_all())
        """
        if self._open.active:
            self._closed.append(self._open)
            self._open = _Segment()
        return self

    def __getattr__(self, name: str):
        """
        按定义分类捕获链式调用

        - ``XEach``（X 为已标记的扇出维度）：按序列延长维度 X，返回 self
        - 带 :func:`fanout` 标记的方法：记为该维度的一个取值，返回 self
        - 其它：视为发送意图（与 :class:`SendBuilder` 一致）
        """
        if name.startswith("_"):
            raise AttributeError(name)
        if name == "send_all":
            raise AttributeError(name)
        send_cls = self._send_cls()
        if name.endswith("Each") and len(name) > 4:
            dimension = name[:-4]
            if self._dimension_of(send_cls, dimension) is not None:
                def _extend(items: Iterable[Any]):
                    for item in items:
                        self._append_item(dimension, item)
                    return self

                return _extend
        dimension = self._dimension_of(send_cls, name)
        if dimension is not None:
            def _record(*args, **kwargs):
                self._append_value(dimension, args, kwargs)
                return self

            return _record

        def _capture(*args, **kwargs):
            self._intents.append((name, args, kwargs))
            return self

        return _capture

    @staticmethod
    def _dimension_of(send_cls: type, name: str) -> str | None:
        """{!--< internal-use >!--} Send 类上该方法所属的扇出维度名；未标记时为 None"""
        attr = getattr(send_cls, name, None)
        if not callable(attr):
            return None
        return _fanout_dimension_of(attr)

    def _append_value(self, dimension: str, args: tuple, kwargs: dict) -> None:
        """{!--< internal-use >!--} 记录当前链段的一个维度取值；``To`` / ``Using`` 按其调用规则归一后去重"""
        if dimension == "To":
            call = self._normalize_to(args, kwargs)
        elif dimension == "Using":
            call = self._normalize_using(args, kwargs)
        else:
            call = (args, kwargs)
        self._register_dim(dimension)
        self._open.add(dimension, call)

    def _register_dim(self, dimension: str) -> None:
        """{!--< internal-use >!--} 登记维度的全局首次出现顺序"""
        if dimension not in self._dim_order:
            self._dim_order.append(dimension)

    def _add_group(self, group: dict[str, _Call]) -> None:
        """{!--< internal-use >!--} 记录一个已闭合的链段（事件 / 带账号条目：若干维度取值成对绑定）"""
        segment = _Segment()
        for name, call in group.items():
            self._register_dim(name)
            segment.add(name, call)
        self._closed.append(segment)

    def _append_item(self, dimension: str, item: Any) -> None:
        """{!--< internal-use >!--} ``XEach`` 的单个条目

        ``ToEach`` 接受 ``(类型, ID)`` / ``(类型, ID, 账号)`` 元组、含 target_type /
        target_id / account_id 键的字典、单个 ID、事件（取其发送目标与出站账户）；
        带账号的条目与事件绑定 ``To`` 与 ``Using`` 两个维度。其它维度的条目为
        位置参数元组或单个值。
        """
        if dimension != "To":
            self._append_value(dimension, item if isinstance(item, tuple) else (item,), {})
            return
        if self._is_event(item):
            from ..Event.session_type import get_send_type_and_target_id
            from ..scope import ScopeManager

            target_type, target_id = get_send_type_and_target_id(item, item.get("platform"))
            if not target_id:
                raise ValueError(i18n.t("core.sendbuilder.invalid_target", value=repr(item)))
            group: dict[str, _Call] = {"To": ((target_type, str(target_id)), {})}
            account = ScopeManager.account_id_from_event(item)
            if account:
                group["Using"] = ((account,), {})
            self._add_group(group)
            return
        account = None
        if hasattr(item, "get"):
            call = self._normalize_to(
                (), {"target_type": item.get("target_type"), "target_id": item.get("target_id")}
            )
            account = item.get("account_id")
        elif isinstance(item, tuple) and len(item) == 3:
            call = self._normalize_to(item[:2], {})
            account = item[2]
        else:
            call = self._normalize_to(item if isinstance(item, tuple) else (item,), {})
        if account is None:
            self._append_value("To", *call)
        else:
            self._add_group({"To": call, "Using": ((str(account),), {})})

    @staticmethod
    def _is_event(item: Any) -> bool:
        """{!--< internal-use >!--} 条目是否为事件（含 ``get`` 且未直接给出目标字段）"""
        return hasattr(item, "get") and "target_id" not in item and "target_type" not in item

    @staticmethod
    def _normalize_to(args: tuple, kwargs: dict) -> _Call:
        """{!--< internal-use >!--} ``To`` 取值归一：类型推断与转换规则同 ``SendDSL.To``，ID 转字符串"""
        target_type = args[0] if len(args) > 0 else kwargs.get("target_type")
        target_id = args[1] if len(args) > 1 else kwargs.get("target_id")
        if target_id is None and len(args) == 1:
            target_type, target_id = None, args[0]
        if target_id is None or target_id == "":
            raise ValueError(
                i18n.t("core.sendbuilder.invalid_target", value=repr((*args, kwargs)))
            )
        if target_type is None:
            target_type = "user"
        from ..Event.session_type import convert_to_send_type

        return ((convert_to_send_type(str(target_type)), str(target_id)), {})

    @staticmethod
    def _normalize_using(args: tuple, kwargs: dict) -> _Call:
        """{!--< internal-use >!--} ``Using`` 取值归一：账号转字符串"""
        account = args[0] if len(args) == 1 else (kwargs.get("account_id") if not args else None)
        if account is None:
            raise ValueError(
                i18n.t("core.sendbuilder.invalid_account", value=repr((*args, kwargs)))
            )
        return ((str(account),), {})

    # ==================== 计划与实例 ====================

    def _build_plan(self) -> list:
        """
        {!--< internal-use >!--}
        本批的发送目标列表

        每个链段内各维度取值做笛卡尔积（维度按段内首次调用顺序，先声明的变得最慢）；
        链段按闭合顺序排列，当前链段在最后；段与段之间取并集，相同发送目标去重。
        """
        segments = [s for s in (*self._closed, self._open) if s.active]
        if not segments:
            return [{}]
        plan: list[dict[str, _Call]] = []
        seen: set[frozenset] = set()
        for segment in segments:
            for combo in segment.combos():
                key = frozenset(
                    (name, args, tuple(sorted(kwargs.items())))
                    for name, (args, kwargs) in combo.items()
                )
                if key in seen:
                    continue
                seen.add(key)
                plan.append(combo)
        return plan

    def _make_send_instance(self, job: dict) -> "SendDSL":
        """
        {!--< internal-use >!--}
        创建某个发送目标对应的 SendDSL 实例

        ``To`` / ``Using`` 取值直接落为实例的目标与账号；其余维度按全局首次调用顺序
        在该实例上依次回放对应的链式方法（须返回 SendDSL 实例）；最后应用整批修饰器。
        """
        target_type, target_id = self._target_type, self._target_id
        account_id = self._account_id
        if "To" in job:
            target_type, target_id = job["To"][0]
        if "Using" in job:
            account_id = job["Using"][0][0]
        send_cls = self._send_cls()
        inst = send_cls(self._adapter, target_type, target_id, account_id)
        order = self._dim_order
        for name, (args, kwargs) in sorted(job.items(), key=lambda item: order.index(item[0])):
            if name in ("To", "Using"):
                continue
            result = getattr(inst, name)(*args, **kwargs)
            if not isinstance(result, send_cls):
                raise TypeError(
                    i18n.t("core.sendbuilder.dimension_return_invalid", method=name)
                )
            inst = result
        return self._apply_shared(inst)


__all__ = [
    "BatchContext",
    "ManyBuilder",
    "SendBuilder",
    "fanout",
]
