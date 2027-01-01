"""
ErisPulse 适配器基础模块

提供适配器和消息发送DSL的基类实现

{!--< tips >!--}
1. 用于实现与不同平台的交互接口
2. 提供统一的消息发送DSL风格接口
{!--< /tips >!--}
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any, ClassVar, Self, cast

from ...runtime.context import get_current_event_account
from ..config import config as config_mgr
from ..config import quote_config_path
from ..constants import (
    DEFAULT_SEND_METHOD,
    DEFAULT_SEND_TARGET_TYPE,
    FILE_ID_PREFIX,
    LOG_MESSAGE_TRUNCATE_CHARS,
    RETCODE_BAD_REQUEST,
    RETCODE_NOT_IMPLEMENTED,
    RETCODE_OK,
    RETCODE_PERMISSION_DENIED,
    RETCODE_SDK_FAILURE,
    STATUS_FAILED,
    STATUS_OK,
)
from ..file import file as file_manager
from ..i18n import i18n
from ..lifecycle import lifecycle
from ..logger import EVENT, logger

# ApiDSL 定义于 .api_dsl，此处 re-export
from .api_dsl import ApiDSL
from .errors import FileError

# fanout 标记的维度方法在 _CHAIN_MODIFIER_NAMES 之外，经标记识别不触发发送包装
from .send_builder import ManyBuilder, SendBuilder, _fanout_dimension_of, fanout

_CHAIN_MODIFIER_NAMES = frozenset(
    {
        "At",
        "AtAll",
        "Reply",
        "To",
        "Using",
        "Account",
        # 发送规则装饰器（返回 self，不触发包装）
        "Hook",
        "Retry",
        "Timeout",
        "Defer",
        "Priority",
        "PriorityThreshold",
        "OnProgress",
        "OnError",
        # 批量构建模式入口（返回 SendBuilder，不触发包装）
        "Build",
        # 一对多扇出构建入口（返回 ManyBuilder，不触发包装）
        "ToMany",
    }
)


def _action_denied_response(adapter: "BaseAdapter", action: str):
    """
    {!--< internal-use >!--}
    构造"出站动作被控制面禁用"的标准失败响应（已完成的 task）

    被禁用的出站调用不发起任何网络请求，直接返回该响应。
    SendDSL / ApiDSL / RequestDSL 在授权闸口处调用。

    :param adapter: 适配器实例（用于 make_error 构造标准响应）
    :param action: 被禁用的动作类型（send / api / request）
    :return: asyncio.Task（已完成，值为标准错误响应）
    """
    logger.warning(i18n.t("core.adapter.action_denied", action=action))
    try:
        response = adapter.make_error(
            retcode=RETCODE_PERMISSION_DENIED,
            message=i18n.t("core.adapter.action_denied_short", action=action),
        )
    except Exception:
        response = {
            "status": STATUS_FAILED,
            "retcode": RETCODE_PERMISSION_DENIED,
            "data": None,
            "message_id": "",
            "message": f"action '{action}' denied",
        }
    return asyncio.ensure_future(_noop_async(response))


async def _noop_async(value):
    """{!--< internal-use >!--} 立即返回值的协程（用于构造已完成 task）"""
    return value


# SendDSL._rules 中的键名集合，用于判断是否启用了发送规则
_RULE_KEYS = frozenset(
    {
        "hooks",
        "retry",
        "timeout",
        "defer",
        "priority",
        "drop_if_busy",
        "priority_threshold",
        "on_progress",
        "on_error",
    }
)


def _has_rules(send_dsl: "SendDSL") -> bool:
    """
    判断 SendDSL 实例是否附加了发送规则

    :param send_dsl: SendDSL 实例
    :return: 是否存在任意已设置的规则
    """
    rules = getattr(send_dsl, "_rules", None)
    if not rules:
        return False
    for key in _RULE_KEYS:
        val = rules.get(key)
        if key == "hooks":
            if val:
                return True
        elif val is not None and val is not False:
            return True
    return False


def _copy_rules(rules: dict) -> dict:
    """
    复制规则字典（深拷贝可变值，如 hooks 列表）

    用于 To/Using/Account 创建新实例时避免共享可变状态。
    标量值（retry/timeout/defer 等）浅拷贝即可，
    仅 hooks 列表需要创建新列表。

    :param rules: 原始规则字典
    :return: 独立的规则字典副本
    """
    copied = dict(rules)
    hooks = copied.get("hooks")
    if hooks:
        copied["hooks"] = list(hooks)
    return copied


def _wrap_to_task(result: Any):
    """
    将任意返回值包装为 Task（用于重试路径的兼容处理）

    :param result: 原始方法返回值
    :return: asyncio.Task
    """
    if asyncio.iscoroutine(result):
        return asyncio.ensure_future(result)

    async def _const():
        return result

    return asyncio.ensure_future(_const())


def _append_send_receipt(ledger: list, response: Any, ctx: dict) -> None:
    """
    {!--< internal-use >!--}
    从发送响应提取回执并记入消息事务账本

    仅当响应为 dict 且含非空 ``message_id`` 时记录（标准 API 响应格式）；
    消息事务撤回时按账本逆序调用适配器 ``delete_message``。

    :param ledger: 当前事务的账本列表（send_receipts ContextVar 值）
    :param response: 发送方法返回的响应（标准格式为 dict）
    :param ctx: 发送上下文（platform / bot_id / trace_id 等）
    """
    if not isinstance(response, dict):
        return
    message_id = response.get("message_id")
    if not message_id:
        data = response.get("data")
        if isinstance(data, dict):
            message_id = data.get("message_id")
    if not message_id:
        return
    ledger.append(
        {
            "platform": str(ctx.get("platform") or ""),
            "bot_id": str(ctx.get("bot_id") or ""),
            "message_id": str(message_id),
            "trace_id": ctx.get("trace_id"),
        }
    )


def _wrap_send_method(method_name: str, original_method: Callable, send_dsl: "SendDSL"):
    """
    为发送方法注入生命周期钩子

    仅对返回 Task/Awaitable 的发送方法生效，链式修饰方法（返回 SendDSL）不受影响。
    不改变原方法的返回值类型或执行行为，仅在 Task 上添加回调来触发钩子。
    """

    def hooked(*args, **kwargs):
        # 嵌套委托防护：若当前已在规则包装执行中（如 Text 内部调用 Raw_ob12），
        # 内层调用不重复应用规则与生命周期事件，直接返回原始结果
        already_wrapping = getattr(send_dsl, "_in_rule_wrap", False)

        if already_wrapping:
            return original_method(*args, **kwargs)

        # 出站动作权限（scope.actions.<owner>.send）：owner 为空（框架层调用）
        # 恒放行；仅用户显式限制时返回标准拒绝响应，不发起网络调用。
        # name 传发送方法名，支持方法级细粒度规则（如仅放行 Text、禁 File）
        from ...runtime.context import get_current_owner
        from ..scope import scope as _scope

        _owner = get_current_owner()
        if not _scope.is_action_allowed(_owner or "", "send", name=method_name):
            return _action_denied_response(send_dsl._adapter, "send")

        # 影子模块出站拦截：影子 owner 的发送不触网，记入影子
        # 账本供 diff 对比；返回成功形状的假响应（已完成 Task）保持 await 语义
        if _owner:
            from ..ownership import ownership as _ownership

            if _ownership.is_shadow(_owner):
                from ...runtime.context import current_trace_id
                from ..shadow import shadow_ledger

                _preview = ""
                if args:
                    _preview = str(args[0])
                    if len(_preview) > LOG_MESSAGE_TRUNCATE_CHARS:
                        _preview = _preview[:LOG_MESSAGE_TRUNCATE_CHARS] + "..."
                shadow_ledger.record(
                    _owner,
                    {
                        "kind": "send",
                        "platform": getattr(send_dsl._adapter, "_platform", "") or "",
                        "method": method_name,
                        "detail_type": send_dsl._target_type or "",
                        "target_id": send_dsl._target_id or "",
                        "bot_id": send_dsl._account_id or "",
                        "trace_id": current_trace_id.get(),
                        "preview": _preview,
                    },
                )
                try:
                    fake = send_dsl._adapter.make_response(
                        message="shadow (not sent)",
                    )
                except Exception:
                    fake = {
                        "status": STATUS_OK,
                        "retcode": RETCODE_OK,
                        "data": None,
                        "message_id": "",
                        "message": "shadow (not sent)",
                    }
                return asyncio.ensure_future(_noop_async(fake))

        # 标记进入规则包装执行，防止内部委托方法（Text → Raw_ob12）重复包装
        send_dsl._in_rule_wrap = True
        try:
            result = original_method(*args, **kwargs)
        finally:
            send_dsl._in_rule_wrap = False

        if isinstance(result, SendDSL):
            return result

        def _ensure_marked_task(call_result):
            """{!--< internal-use >!--}
            协程（async def 发送方法）包装为委托标记内的 Task：方法体执行期间
            内部委托（Text → Raw_ob12）不重复包装，钩子 / 规则路径与 Task 返回共用
            """
            if not asyncio.iscoroutine(call_result):
                return call_result

            async def _await_in_wrap():
                send_dsl._in_rule_wrap = True
                try:
                    return await call_result
                finally:
                    send_dsl._in_rule_wrap = False

            return asyncio.ensure_future(_await_in_wrap())

        result = _ensure_marked_task(result)

        # 非 Task 同步返回值：直接记入消息事务账本后原样返回
        if not isinstance(result, asyncio.Task):
            from ...runtime.context import send_receipts as _sr

            _sync_ledger = _sr.get()
            if _sync_ledger is not None:
                _append_send_receipt(
                    _sync_ledger,
                    result,
                    {
                        "platform": getattr(send_dsl._adapter, "_platform", "") or "",
                        "method": method_name,
                        "detail_type": send_dsl._target_type or "",
                        "target_id": send_dsl._target_id or "",
                        "bot_id": send_dsl._account_id or "",
                    },
                )
            return result

        platform = getattr(send_dsl._adapter, "_platform", "") or ""

        # 链路追踪：出站发送携带当前事件的 trace-id（不在事件上下文内时为 None）
        from ...runtime.context import current_caller, current_owner, current_trace_id, send_receipts

        _trace_id = current_trace_id.get()
        # 消息事务账本：仅在 message_tx 事务内记账（None = 事务外零开销）
        _ledger = send_receipts.get()

        # 消息文本预览（截断）：供收件箱（transcript）/ 审计类钩子使用；
        # 具名调用（无位置参数）回退到首个字符串型关键字参数
        _preview = ""
        if args:
            _preview = str(args[0])
        else:
            for _arg_value in kwargs.values():
                if isinstance(_arg_value, str):
                    _preview = _arg_value
                    break
        if len(_preview) > LOG_MESSAGE_TRUNCATE_CHARS:
            _preview = _preview[:LOG_MESSAGE_TRUNCATE_CHARS] + "..."

        send_ctx = {
            "platform": platform,
            "method": method_name,
            "detail_type": send_dsl._target_type or "",
            "target_id": send_dsl._target_id or "",
            "bot_id": send_dsl._account_id or "",
            "trace_id": _trace_id,
            # 消息文本预览（截断），供收件箱 / 审计类钩子使用
            "preview": _preview,
            # 发送归属模块（owner > caller > ""）：module.call 执行期间 / 事件处理器
            # 分发期间框架已注入 current_owner；无模块上下文（框架直发）时为空串
            "module": (current_owner.get() or current_caller.get() or ""),
        }

        # 循环依赖：Core/adapter.py 顶层导入本模块（BaseAdapter）
        from ..adapter import _msg_logger

        if _msg_logger.should_log(EVENT):
            target_type = send_dsl._target_type or ""
            target_id = send_dsl._target_id or ""
            log_target = f"{target_type}/{target_id}" if target_type and target_id else target_id or "?"
            _trace_tag = f" [trace:{_trace_id}]" if _trace_id else ""
            if method_name in ("Text", "Markdown", "Html") and args:
                content = str(args[0])
                if len(content) > LOG_MESSAGE_TRUNCATE_CHARS:
                    content = content[:LOG_MESSAGE_TRUNCATE_CHARS] + "..."
                _msg_logger.event(f"[Send] {platform}/{method_name} -> {log_target}{_trace_tag}: {content}")
            else:
                _msg_logger.event(f"[Send] {platform}/{method_name} -> {log_target}{_trace_tag}")

        # 生命周期监听者预检：无监听时不创建钩子 Task、不调度 emit

        _has_sending_hooks = lifecycle.has_handlers("message.sending")
        _has_sent_hooks = lifecycle.has_handlers("message.sent")

        async def _emit_hooks():
            await lifecycle.emit("message.sending", send_ctx)

        async def _emit_hooks_done(_):
            await lifecycle.emit("message.sent", send_ctx)

        # fire-and-forget：交给事件循环调度，无需保留引用
        if _has_sending_hooks:
            from ...runtime.tasks import spawn_background

            spawn_background(_emit_hooks())

        # 消息事务：发送完成（含重试终态）后从响应提取 message_id 记入账本
        # （调用点与函数体均带 _ledger 非空守卫）
        def _record_receipt(t: "asyncio.Task") -> None:
            if _ledger is None:
                return
            try:
                _append_send_receipt(_ledger, t.result(), send_ctx)
            except Exception:
                pass

        # 若附加了发送规则，用规则执行器统一包装 Task
        if _has_rules(send_dsl):
            from .send_rules import apply_send_rules

            # 任务工厂：首次返回已创建的 result，后续重试重新调用 original_method
            call_args = (args, kwargs)
            first_called = {"done": False}

            def _base_task_factory():
                if not first_called["done"]:
                    first_called["done"] = True
                    return result
                # 重试：重新调用原始发送方法（重试子任务不重复触发生命周期事件，
                # 仅最终包装任务完成时统一触发 message.sent）
                send_dsl._in_rule_wrap = True
                try:
                    retry_result = original_method(*call_args[0], **call_args[1])
                finally:
                    send_dsl._in_rule_wrap = False
                retry_result = _ensure_marked_task(retry_result)
                if not isinstance(retry_result, asyncio.Task):
                    retry_result = asyncio.ensure_future(_wrap_to_task(retry_result))
                return retry_result

            wrapped = apply_send_rules(
                _base_task_factory,
                rules=send_dsl._rules,
                send_ctx=send_ctx,
            )
            # message.sent 绑定到包装任务完成（覆盖整体重试流程），
            # 不绑定首次内部 result
            if _has_sent_hooks:
                from ...runtime.tasks import spawn_background

                wrapped.add_done_callback(
                    lambda t: spawn_background(_emit_hooks_done(t))
                )
            if _ledger is not None:
                wrapped.add_done_callback(_record_receipt)
            return wrapped

        # 无规则：message.sent 在单次发送完成后触发
        if _has_sent_hooks:
            from ...runtime.tasks import spawn_background

            result.add_done_callback(
                lambda t: spawn_background(_emit_hooks_done(t))
            )
        if _ledger is not None:
            result.add_done_callback(_record_receipt)
        return result

    return hooked


class SendDSL:
    """
    消息发送DSL基类

    用于实现 Send.To(...).Func(...) 风格的链式调用接口

    内置支持 At/AtAll/Reply 修饰器，适配器子类无需重复实现。
    内置标准发送方法（Text/Image/Voice/Video/File/Location），默认委托给 Raw_ob12，
    适配器只需实现 Raw_ob12 即可获得全部标准发送能力，也可覆盖单个方法以提供平台特定逻辑。
    通过 send_context 属性可显式获取发送上下文（目标类型、目标ID、发送账号）。
    通过 _apply_modifiers() 方法可自动将修饰器状态合并到消息段。

    {!--< tips >!--}
    1. 适配器必须实现 Raw_ob12（OneBot12 消息段 → 平台 API 的统一入口）
    2. 标准发送方法（Text/Image/Voice/Video/File/Location）已内置并委托给 Raw_ob12，无需子类重复实现
    3. 子类可覆盖标准方法以提供平台特定逻辑，也可添加平台特有方法（如 Sticker）
    4. At/AtAll/Reply 已内置实现，无需子类覆盖
    5. 使用 self.send_context 获取发送上下文
    6. 使用 self._apply_modifiers(message) 合并修饰器到消息段
    7. 链式修饰方法（To/Using/At/Hook/Retry 等）返回 Self，使 IDE 能在链式调用中补全子类方法
    8. 一对多扇出发送使用 ToMany()：带 @fanout 标记的链式方法（To / Using / Account 与
       适配器自定义维度）每调用一次是一个取值，按笛卡尔积逐条经标准出站链路发出
    {!--< /tips >!--}
    """

    def __init__(
        self,
        adapter: "BaseAdapter",
        target_type: str | None = None,
        target_id: str | None = None,
        account_id: str | None = None,
        rules: dict | None = None,
    ) -> None:
        """
        初始化DSL发送器

        :param adapter: 所属适配器实例
        :param target_type: 目标类型(可选)
        :param target_id: 目标ID(可选)
        :param account_id: 发送账号(可选)
        :param rules: 已附加的发送规则字典(可选，用于 To/Using/Account 传播)
        """
        self._adapter = adapter
        self._target_type = target_type
        self._target_id = target_id
        self._target_to = target_id
        self._account_id = account_id
        self._at_user_ids: list[str] = []
        self._reply_message_id: str | None = None
        self._at_all: bool = False
        # 发送规则字典（超时/重试/回调/延迟/优先级/进度上下文）；
        # hooks 列表经 _copy_rules 深拷贝，实例间不共享
        self._rules: dict = _copy_rules(rules) if rules else {}
        # 防止嵌套方法委托（如 Text → Raw_ob12）重复应用规则的标记
        self._in_rule_wrap: bool = False
        # 发送方法包装缓存（实例级）：{方法名: (原方法, 包装方法)}；
        # 同名方法重复访问返回同一 wrapped callable，
        # 原方法变化（实例覆盖/热重载）时重建
        self._send_wrap_cache: dict = {}

    def _wrapped_send_method(self, name: str, attr: Callable) -> Callable:
        """
        获取（或构建并缓存）发送方法的 hooked 包装

        缓存键为方法名，值记录 ``(原方法, 包装方法)`` 二元组。原方法比对用
        底层函数对象（``__func__``——bound method 每次访问都是新对象，直接
        ``is`` 比较恒不相等）；不一致时（实例覆盖 / 热重载后类方法变化）
        自动重建，保持归因语义。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :param name: 发送方法名
        :param attr: 本次属性访问解析到的原方法
        :return: 包装后的发送方法（同一实例同一方法恒返回同一 callable）
        """
        origin = getattr(attr, "__func__", attr)
        cache = self.__dict__.get("_send_wrap_cache")
        if cache is not None:
            entry = cache.get(name)
            if entry is not None and entry[0] is origin:
                return entry[1]
        wrapped = _wrap_send_method(name, attr, self)
        if cache is None:
            cache = {}
            self.__dict__["_send_wrap_cache"] = cache
        cache[name] = (origin, wrapped)
        return wrapped

    def _clear_send_wrap_cache(self) -> None:
        """
        清空发送方法包装缓存

        发送规则装饰器（Hook/Retry/Timeout 等）变更 ``_rules`` 后调用，
        确保后续访问基于最新规则状态重新构建（包装闭包虽在调用期动态读
        ``_rules``，清缓存维持"注册变化即重建"的显式不变量）。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        self.__dict__.pop("_send_wrap_cache", None)

    def __getattribute__(self, name):
        attr = object.__getattribute__(self, name)

        if name.startswith("_") or not callable(attr):
            return attr

        if name in _CHAIN_MODIFIER_NAMES or _fanout_dimension_of(attr) is not None:
            return attr

        return object.__getattribute__(self, "_wrapped_send_method")(name, attr)

    def __getattr__(self, name: str):
        """
        动态属性访问处理，实现大小写不敏感调用

        1. 如果找到匹配的方法（忽略大小写），返回该方法
        2. 如果没找到，打印警告并抛出 AttributeError

        :param name: 属性名
        :return: 匹配的方法或属性
        :raises AttributeError: 当属性不存在时抛出
        """
        for attr_name in dir(self.__class__):
            if attr_name.startswith("_"):
                continue

            if attr_name.lower() == name.lower():
                attr = getattr(self.__class__, attr_name)
                if callable(attr):
                    resolved = attr.__get__(self, self.__class__)
                    if attr_name not in _CHAIN_MODIFIER_NAMES:
                        return self._wrapped_send_method(attr_name, resolved)
                    return resolved
                return attr

        logger.warning(
            i18n.t(
                "core.adapter.send_method_not_implemented",
                platform=self._adapter.__class__.__name__,
                name=name,
                available=", ".join(self.list_sends()),
            )
        )

        raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

    def list_sends(self) -> list[str]:
        """
        列出本平台可用的发送方法名（排查「方法不存在」的指路牌）

        :return: 可用发送方法名列表（排除链式修饰方法）
        """
        names: list[str] = []
        for attr_name in dir(self.__class__):
            if attr_name.startswith("_") or attr_name in _CHAIN_MODIFIER_NAMES:
                continue
            attr = getattr(self.__class__, attr_name, None)
            if callable(attr) and _fanout_dimension_of(attr) is None:
                names.append(attr_name)
        return names

    def At(self, user_id: str) -> "Self":
        """
        @指定用户（可链式多次调用）

        :param user_id: 要@的用户ID
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> await adapter.Send.To("group", "123").At("456").Text("Hello")
        >>> await adapter.Send.To("group", "123").At("456").At("789").Text("@多人")
        """
        self._at_user_ids.append(user_id)
        return self

    def AtAll(self) -> "Self":
        """
        @全体成员

        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> await adapter.Send.To("group", "123").AtAll().Text("公告")
        """
        self._at_all = True
        return self

    def Reply(self, message_id: str) -> "Self":
        """
        回复指定消息

        :param message_id: 要回复的消息ID
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> await adapter.Send.To("group", "123").Reply("msg_456").Text("回复内容")
        """
        self._reply_message_id = message_id
        return self

    def _apply_modifiers(self, message) -> list[dict]:
        """
        将 At/AtAll/Reply 修饰器应用到消息段

        修饰器按以下顺序添加到消息段前：
        1. mention_all (@全体)
        2. mention (@用户，按调用顺序)
        3. reply (回复)

        :param message: OneBot12 消息段（dict 或 list[dict]）
        :return: 合并后的消息段列表

        :example:
        >>> segments = self._apply_modifiers([
        >>>     {"type": "text", "data": {"text": "Hello"}}
        >>> ])
        """
        if isinstance(message, dict):
            segments = [message]
        else:
            segments = list(message)

        modifier_segments = []

        if self._at_all:
            modifier_segments.append({"type": "mention_all", "data": {}})

        modifier_segments.extend({"type": "mention", "data": {"user_id": uid}} for uid in self._at_user_ids)

        if self._reply_message_id:
            modifier_segments.append({"type": "reply", "data": {"message_id": self._reply_message_id}})

        return modifier_segments + segments

    @property
    def send_context(self) -> dict:
        """
        获取当前发送上下文（目标信息 + 发送账号）

        :return: 包含 target_type, target_id, account_id 的字典

        :example:
        >>> ctx = self.send_context
        >>> # {"target_type": "group", "target_id": "123", "account_id": "bot1"}
        >>> await self._api_call(
        >>>     endpoint="/send_message",
        >>>     message=segments,
        >>>     **self.send_context,
        >>>     **kwargs
        >>> )
        """
        # 显式 .Using() 优先；未指定时兜底绑定当前事件分发链路的触发账户
        # （处理事件时发送无需显式 Using；定时器等无事件上下文场景为 None）
        account_id = self._account_id
        if account_id is None:
            account_id = get_current_event_account() or None
        return {
            "target_type": self._target_type,
            "target_id": self._target_id,
            "account_id": account_id,
        }

    def Raw_ob12(self, message: "dict | list[dict]", **kwargs: Any) -> Awaitable[Any]:
        """
        发送 OneBot12 格式消息段（必须由适配器子类重写）

        :param message: OneBot12 消息段列表或单个消息段
        :param kwargs: 其他参数
        :return: asyncio.Task
        """

        logger.error(
            i18n.t(
                "core.adapter.raw_ob12_not_implemented",
                platform=self._adapter.__class__.__name__,
            )
        )

        async def _not_impl():
            return {
                "status": STATUS_FAILED,
                "retcode": RETCODE_NOT_IMPLEMENTED,
                "data": None,
                "message_id": "",
                "message": i18n.t(
                    "core.adapter.raw_ob12_not_implemented_short",
                    platform=self._adapter.__class__.__name__,
                ),
            }

        try:
            return asyncio.create_task(_not_impl())
        except RuntimeError:
            return asyncio.ensure_future(_not_impl())

    # ==================== 标准发送方法 ====================
    # 这些方法提供类型签名供 IDE 补全，默认实现委托给 Raw_ob12。
    # 适配器子类可覆盖以提供平台特定逻辑，无需覆盖时自动走 Raw_ob12。

    def Text(self, text: str) -> Awaitable[Any]:
        """
        发送文本消息

        默认实现委托给 :meth:`Raw_ob12`，适配器可覆盖以提供平台特定逻辑。

        :param text: 文本内容
        :return: asyncio.Task，await 后返回标准响应格式

        :example:
        >>> await adapter.Send.To("user", "123").Text("Hello")
        """
        return self.Raw_ob12([{"type": "text", "data": {"text": text}}])

    async def _send_direct(self, seg_type: str, file: str | bytes, name: str | None = None):
        """
        媒体直传段：ep: 源经框架文件映射归一为本地资源，其余源原样透传

        上传与平台媒体语义归适配器；本方法只消费 id 到资源的映射。

        {!--< internal-use >!--}
        :param seg_type: OB12 消息段类型（image / audio / video / file）
        :param file: 媒体源（URL、路径、二进制或 ep: 框架 file_id）
        :param name: 文件名（可选）
        :return: 发送结果协程
        """
        source: str | bytes = file
        if isinstance(file, str) and file.startswith(FILE_ID_PREFIX):
            try:
                info = await file_manager.resolve(file, "path")
            except FileError as e:
                return self._adapter.make_error(retcode=RETCODE_BAD_REQUEST, message=str(e))
            source = info["path"]
        data: dict[str, Any] = {"file": source}
        if name is not None:
            data["filename"] = name
        return await self.Raw_ob12([{"type": seg_type, "data": data}])

    def Image(self, file: str | bytes) -> Awaitable[Any]:
        """
        发送图片消息

        默认发 ``data.file`` 直传扩展段；``ep:`` 源经框架文件映射归一为本地资源。
        上传与平台媒体语义归适配器，可覆盖本方法。

        :param file: 图片（URL、路径、二进制或 ep: 框架 file_id）
        :return: asyncio.Task，await 后返回标准响应格式

        :example:
        >>> await adapter.Send.To("user", "123").Image("https://example.com/img.png")
        """
        return self._send_direct("image", file)

    def Voice(self, file: str | bytes) -> Awaitable[Any]:
        """
        发送语音消息（OneBot12 ``audio`` 段）

        默认发 ``data.file`` 直传扩展段；``ep:`` 源经框架文件映射归一为本地资源。
        上传与平台媒体语义归适配器，可覆盖本方法。

        :param file: 语音（URL、路径、二进制或 ep: 框架 file_id）
        :return: asyncio.Task，await 后返回标准响应格式

        :example:
        >>> await adapter.Send.To("user", "123").Voice("https://example.com/voice.mp3")
        """
        return self._send_direct("audio", file)

    def Video(self, file: str | bytes) -> Awaitable[Any]:
        """
        发送视频消息

        默认发 ``data.file`` 直传扩展段；``ep:`` 源经框架文件映射归一为本地资源。
        上传与平台媒体语义归适配器，可覆盖本方法。

        :param file: 视频（URL、路径、二进制或 ep: 框架 file_id）
        :return: asyncio.Task，await 后返回标准响应格式

        :example:
        >>> await adapter.Send.To("user", "123").Video("https://example.com/video.mp4")
        """
        return self._send_direct("video", file)

    def File(self, file: str | bytes, filename: str | None = None) -> Awaitable[Any]:
        """
        发送文件

        默认发 ``data.file`` 直传扩展段；``ep:`` 源经框架文件映射归一为本地资源。
        上传与平台媒体语义归适配器，可覆盖本方法。

        :param file: 文件（URL、路径、二进制或 ep: 框架 file_id）
        :param filename: 文件名（可选，部分平台需要）
        :return: asyncio.Task，await 后返回标准响应格式

        :example:
        >>> await adapter.Send.To("user", "123").File("https://example.com/doc.pdf")
        """
        return self._send_direct("file", file, filename)

    def Location(
        self,
        latitude: float,
        longitude: float,
        title: str = "",
        content: str = "",
    ) -> Awaitable[Any]:
        """
        发送位置消息

        默认实现委托给 :meth:`Raw_ob12`，适配器可覆盖以提供平台特定逻辑。

        :param latitude: 纬度
        :param longitude: 经度
        :param title: 位置标题（可选）
        :param content: 位置地址内容（可选）
        :return: asyncio.Task，await 后返回标准响应格式

        :example:
        >>> await adapter.Send.To("group", "123").Location(39.9, 116.4, "北京")
        """
        data: dict = {"latitude": latitude, "longitude": longitude}
        if title:
            data["title"] = title
        if content:
            data["content"] = content
        return self.Raw_ob12([{"type": "location", "data": data}])

    @fanout()
    def To(self, target_type: str | None = None, target_id: str | int | None = None) -> "Self":
        """
        设置消息目标

        支持自动类型转换（遵循 :ref:`session-type` 规范）：
        - 如果 ``target_type`` 是接收类型（如 ``"private"``），自动转换为对应的发送类型（``"user"``）
        - 如果只提供 ``target_id``（字符串或数字）但未指定类型，默认推断为 ``"user"``
        - 发送类型（``"user"``/``"group"``/``"channel"``/``"guild"``/``"thread"``）保持原样

        :param target_type: 目标类型（接收类型或发送类型均可，None 时自动推断）
        :param target_id: 目标ID（可选）
        :return: SendDSL 实例

        :example:
        >>> # 标准用法（直接指定发送类型）
        >>> adapter.Send.To("user", "123").Text("Hello")
        >>> # 自动转换 private → user
        >>> adapter.Send.To("private", "123").Text("Hello")
        >>> # 简化形式（默认推断为 user）
        >>> adapter.Send.To("123").Text("Hello")
        """

        # 处理简化形式：只提供一个参数作为 target_id
        if target_id is None and target_type is not None:
            target_id = target_type
            target_type = None

        # 如果没有明确指定 target_type，尝试推断
        if target_type is None:
            if target_id is not None:
                target_type = DEFAULT_SEND_TARGET_TYPE

        # 按会话类型规范自动转换：接收类型 → 发送类型
        # （例如 "private" → "user"，其他类型保持原样）
        from ..Event.session_type import convert_to_send_type

        target_type = convert_to_send_type(target_type)

        instance = self.__class__(
            self._adapter,
            target_type,
            str(target_id) if target_id is not None else None,
            str(self._account_id) if self._account_id is not None else None,
        )
        if self._rules:
            instance._rules = _copy_rules(self._rules)
        return instance

    @fanout()
    def Using(self, account_id: str | int) -> "Self":
        """
        设置发送账号

        :param _account_id: 发送账号
        :return: SendDSL实例

        :example:
        >>> adapter.Send.Using("bot1").To("123").Text("Hello")
        >>> adapter.Send.To("123").Using("bot1").Text("Hello")  # 支持乱序
        """
        instance = self.__class__(
            self._adapter,
            self._target_type,
            self._target_id,
            str(account_id),
        )
        if self._rules:
            instance._rules = _copy_rules(self._rules)
        return instance

    @fanout("Using")
    def Account(self, account_id: str | int) -> "Self":
        """
        设置发送账号

        :param _account_id: 发送账号
        :return: SendDSL实例

        :example:
        >>> adapter.Send.Account("bot1").To("123").Text("Hello")
        >>> adapter.Send.To("123").Account("bot1").Text("Hello")  # 支持乱序
        """
        instance = self.__class__(
            self._adapter,
            self._target_type,
            self._target_id,
            str(account_id),
        )
        if self._rules:
            instance._rules = _copy_rules(self._rules)
        return instance

    # ==================== 发送规则装饰器 ====================

    def Hook(self, callback: Callable) -> "Self":
        """
        附加发送成功后的回调钩子

        仅当发送最终成功（包括重试成功）时执行，失败/超时/取消不触发。
        可链式多次调用以添加多个 Hook，按添加顺序依次执行。

        :param callback: 回调函数，签名为 ``callback(result)``，可为同步或协程函数
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> await adapter.Send.To("user", "123").Hook(lambda r: print("发送成功！")).Text("你好")
        >>>
        >>> async def on_success(result):
        ...     print(f"消息ID: {result.get('message_id')}")
        >>> await adapter.Send.To("user", "123").Hook(on_success).Text("异步回调")
        """
        self._rules.setdefault("hooks", []).append(callback)
        self._clear_send_wrap_cache()
        return self

    def Retry(self, times: int = 1) -> "Self":
        """
        设置失败自动重试次数

        含首次发送共尝试 ``times + 1`` 次。重试触发条件：
        - 发送抛出异常
        - 发送超时（配合 :meth:`Timeout` 使用）
        - 发送返回 ``status == "failed"`` 的响应

        :param times: 重试次数（不含首次发送），默认 1
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> # 首次失败后重试2次，共3次尝试
        >>> await adapter.Send.To("user", "123").Retry(2).Text("带重试")
        """
        self._rules["retry"] = max(1, int(times) + 1)
        self._clear_send_wrap_cache()
        return self

    def Timeout(self, seconds: float) -> "Self":
        """
        设置单次发送超时时间

        超时后取消当前尝试。若同时设置了 :meth:`Retry`，超时也会触发重试。

        :param seconds: 超时秒数
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> await adapter.Send.To("user", "123").Timeout(10).Text("带超时")
        """
        self._rules["timeout"] = max(0.0, float(seconds))
        self._clear_send_wrap_cache()
        return self

    def Defer(self, seconds: float = 1.0) -> "Self":
        """
        延迟发送

        在实际发起发送前等待 ``seconds`` 秒。用于延迟提醒、定时消息等场景。
        注意：此延迟为进程内定时，重启进程会丢失，不提供持久化。

        :param seconds: 延迟秒数，默认 1.0
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> # 5秒后发送
        >>> await adapter.Send.To("user", "123").Defer(5).Text("迟到消息")
        """
        self._rules["defer"] = max(0.0, float(seconds))
        self._clear_send_wrap_cache()
        return self

    def Priority(self, level: int = 0, *, drop_if_busy: bool = False) -> "Self":
        """
        设置消息优先级

        优先级会被记录到 :class:`SendContext` 的 ``extra["priority"]``，
        供业务层监控或自定义调度使用。

        当 ``drop_if_busy=True`` 时，启用积压丢弃：若当前在途发送任务数
        超过阈值（默认 64，可通过 :meth:`PriorityThreshold` 调整），
        直接放弃本次发送（返回 ``stage="dropped"``），避免队列堆积。

        :param level: 优先级数值，越大越优先（默认 0）
        :param drop_if_busy: 是否在队列积压时丢弃本消息（默认 False）
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> # 低优先级消息，积压时自动丢弃
        >>> await adapter.Send.To("user", "123").Priority(-1, drop_if_busy=True).Text("可放弃的通知")
        """
        self._rules["priority"] = int(level)
        if drop_if_busy:
            self._rules["drop_if_busy"] = True
        self._clear_send_wrap_cache()
        return self

    def PriorityThreshold(self, threshold: int) -> "Self":
        """
        设置优先级丢弃的积压阈值（全局生效）

        配合 :meth:`Priority` 的 ``drop_if_busy=True`` 使用。

        :param threshold: 在途发送任务数阈值，超过则丢弃新消息
        :return: SendDSL实例自身，支持链式调用
        """
        from .send_rules import _PriorityQueue

        _PriorityQueue.set_threshold(threshold)
        self._clear_send_wrap_cache()
        return self

    def OnProgress(self, callback: Callable) -> "Self":
        """
        设置进度回调

        在发送的各个阶段（pending/sending/retrying/success/failed/timeout/cancelled/dropped）
        调用，传入实时更新的 :class:`SendContext`。可据此实现监控、日志、介入决策。

        :param callback: 回调函数，签名为 ``callback(ctx: SendContext)``，
            可为同步或协程函数
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> def on_progress(ctx):
        ...     print(f"阶段: {ctx.stage}, 尝试: {ctx.attempt + 1}/{ctx.max_attempts}")
        ...     if ctx.stage == "failed":
        ...         print(f"错误: {ctx.error!r}")
        >>> task = adapter.Send.To("user", "123").Retry(3).Timeout(10).OnProgress(on_progress).Text("监控")
        """
        self._rules["on_progress"] = callback
        self._clear_send_wrap_cache()
        return self

    def OnError(self, callback: Callable) -> "Self":
        """
        设置错误回调

        当发送最终失败（重试耗尽仍失败、超时、取消）时调用一次，
        传入最终的 :class:`SendContext`（``ctx.error`` 为异常对象，超时时为
        :class:`asyncio.TimeoutError`）。

        与 :meth:`OnProgress` 的区别：OnProgress 在每个阶段都触发，
        OnError 仅在最终失败时触发一次。

        :param callback: 回调函数，签名为 ``callback(ctx: SendContext)``，
            可为同步或协程函数
        :return: SendDSL实例自身，支持链式调用

        :example:
        >>> async def on_error(ctx):
        ...     await admin_notify(f"发送失败: {ctx.target_id} {ctx.error!r}")
        >>> await adapter.Send.To("user", "123").Retry(2).OnError(on_error).Text("带错误处理")
        """
        self._rules["on_error"] = callback
        self._clear_send_wrap_cache()
        return self

    # ==================== 批量构建模式 ====================

    def Build(self) -> "SendBuilder":
        """
        进入批量构建模式，返回 :class:`SendBuilder`

        在构建模式下，发送方法（Text/Image 等）不再立即执行，而是累积为发送意图，
        最后通过 ``send_all()`` 统一执行。规则统一作用于整批。

        进入 Build 之前的 At/AtAll/Reply 修饰器和已设置的规则会继承到整批。

        :return: :class:`SendBuilder` 实例

        :example:
        >>> # 构建多条消息，统一发送
        >>> results = await (
        ...     adapter.Send.To("user", "123").Build().Text("第一句").Image("pic.jpg").Text("第二句").send_all()
        ... )
        >>> # results = [Text结果, Image结果, Text结果]
        >>>
        >>> # 串行执行 + 重试失败的
        >>> await (
        ...     adapter.Send.To("group", "456")
        ...     .Build()
        ...     .Sequential()
        ...     .Retry(2)
        ...     .Text("保证顺序1")
        ...     .Text("保证顺序2")
        ...     .send_all()
        ... )
        """
        return SendBuilder(self)

    def ToMany(self) -> "ManyBuilder":
        """
        进入一对多扇出构建模式，返回 :class:`ManyBuilder`

        ``Build`` 是多条消息发往一个目标（多对一）；本入口是同一组消息发往多个发送
        目标（一对多）。带 :func:`~ErisPulse.Core.Bases.fanout` 标记的链式方法
        （``To`` / ``Using`` / ``Account`` 与适配器自定义维度）每调用一次就是该维度
        的一个取值（相同取值去重），``send_all`` 按所有维度的笛卡尔积逐条发送；每个
        发送目标的第 i 条意图位于 ``results[t * 意图数 + i]``。每条发送经与单条发送
        相同的标准出站链路（作用域出站判定、影子拦截、生命周期事件、消息事务回执）。

        ``To`` / ``Using`` 在本模式之外保持单目标语义。账号取值优先级：``Using`` 链的
        取值 > 进入前的 ``Using`` > 当前事件账户。At/AtAll/Reply 修饰器与规则作用于
        全部发送目标。

        :return: :class:`ManyBuilder` 实例

        :example:
        >>> await (adapter.Send.ToMany()
        ...         .To("group", "123").To("user", "456")   # To 链：2 个目标
        ...         .Using("bot1").Using("bot2")           # Using 链：2 个账号
        ...         .Text("公告")
        ...         .send_all())
        >>> # 2 目标 × 2 账号 × 1 消息 = 4 条
        """
        return ManyBuilder(self)


class RequestDSL:
    """
    请求操作 DSL 基类

    用于对请求事件（好友请求、群邀请等）执行同意/拒绝操作。
    采用与 Send 一致的工厂实例模式：``adapter.Request("req_id").accept()``

    适配器只需在内部类中重写 ``accept`` / ``reject`` 即可。

    {!--< tips >!--}
    1. 使用 ``adapter.Request(request_id).accept()`` 同意请求
    2. 使用 ``adapter.Request(request_id).reject()`` 拒绝请求
    3. 适配器重写 ``accept`` / ``reject`` 实现平台逻辑
    4. 基类默认返回 ``retcode=10002``（不支持的操作）
    {!--< /tips >!--}
    """

    def __init__(
        self,
        adapter: "BaseAdapter",
        request_id: str | None = None,
        account_id: str | None = None,
    ) -> None:
        """
        初始化请求操作 DSL

        :param adapter: 所属适配器实例
        :param request_id: 请求ID
        :param account_id: 执行操作的 Bot 账号
        """
        self._adapter = adapter
        self._request_id = request_id
        self._account_id = account_id

    def __call__(self, request_id: str) -> "Self":
        """
        设置请求ID，返回新的 RequestDSL 实例

        使得 ``adapter.Request("req_id")`` 可以直接调用

        :param request_id: 请求ID
        :return: 新的 RequestDSL 实例
        """
        return self.__class__(self._adapter, request_id, self._account_id)

    def Using(self, account_id: str | int) -> "Self":
        """
        指定执行操作的 Bot 账号

        :param account_id: 账号标识
        :return: 新的 RequestDSL 实例

        :example:
        >>> adapter.Request("req_123").Using("bot1").accept()
        """
        return self.__class__(self._adapter, self._request_id, str(account_id))

    def _guard_request(self):
        """
        {!--< internal-use >!--}
        请求操作授权闸口（scope.actions.<owner>.request）

        :return: None 表示放行；否则为已完成的标准拒绝响应 task
        """
        from ...runtime.context import get_current_owner
        from ..scope import scope as _scope

        if not _scope.is_action_allowed(get_current_owner() or "", "request"):
            return _action_denied_response(self._adapter, "request")
        return None

    def accept(self, **kwargs: Any) -> Awaitable[Any]:
        """
        同意请求

        :param kwargs: 平台扩展参数（如 comment 备注）
        :return: asyncio.Task，await 后返回标准响应格式

        :example:
        >>> result = await adapter.Request("req_123").accept()
        >>> result = await adapter.Request("req_123").accept(comment="欢迎")
        """
        denied = self._guard_request()
        if denied is not None:
            return denied
        return self._create_task(self._do_accept(**kwargs))

    def reject(self, **kwargs: Any) -> Awaitable[Any]:
        """
        拒绝请求

        :param kwargs: 平台扩展参数（如 comment 拒绝理由）
        :return: asyncio.Task，await 后返回标准响应格式

        :example:
        >>> result = await adapter.Request("req_123").reject()
        >>> result = await adapter.Request("req_123").reject(comment="暂不添加")
        """
        denied = self._guard_request()
        if denied is not None:
            return denied
        return self._create_task(self._do_reject(**kwargs))

    async def _do_accept(self, **kwargs) -> dict[str, Any]:
        """
        同意请求的具体实现（适配器子类重写）

        :param kwargs: 平台扩展参数
        :return: 标准响应格式
        """
        return self._not_implemented_response("accept")

    async def _do_reject(self, **kwargs) -> dict[str, Any]:
        """
        拒绝请求的具体实现（适配器子类重写）

        :param kwargs: 平台扩展参数
        :return: 标准响应格式
        """
        return self._not_implemented_response("reject")

    def _not_implemented_response(self, action: str) -> dict[str, Any]:
        """
        生成「未实现」的标准错误响应

        :param action: 操作名称（accept/reject）
        :return: 标准错误响应字典
        """

        platform_name = self._adapter.__class__.__name__
        logger.warning(
            i18n.t(
                "core.adapter.request_not_implemented",
                platform=platform_name,
                action=action,
                request_id=self._request_id,
            )
        )
        return {
            "status": STATUS_FAILED,
            "retcode": RETCODE_NOT_IMPLEMENTED,
            "data": None,
            "message_id": "",
            "message": i18n.t(
                "core.adapter.request_op_not_implemented",
                platform=platform_name,
                action=action,
            ),
        }

    def _create_task(self, coro) -> Awaitable[Any]:
        """创建 asyncio.Task"""
        try:
            return asyncio.create_task(coro)
        except RuntimeError:
            return asyncio.ensure_future(coro)

    @property
    def request_context(self) -> dict:
        """
        获取当前请求操作上下文

        account_id 优先取显式 ``Using()`` 指定值；未指定时兜底当前事件分发
        链路的触发账户（无事件上下文时为 None）。

        :return: 包含 request_id, account_id 的字典
        """
        account_id = self._account_id
        if account_id is None:
            account_id = get_current_event_account() or None
        return {
            "request_id": self._request_id,
            "account_id": account_id,
        }


class BaseAdapter(ABC):
    """
    适配器基类

    提供与外部平台交互的标准接口，子类必须实现必要方法

    {!--< tips >!--}
    1. 必须实现call_api, start和shutdown方法
    2. Send 子类只需实现 Raw_ob12，即可获得全部标准发送方法（Text/Image/Voice/Video/File/Location）
    3. 可以自定义Request类实现平台特定的请求操作逻辑
    4. 通过on装饰器注册事件处理器
    5. 支持OneBot12协议的事件处理
    6. 通过 ConfigClass / AccountConfigClass 声明配置类，框架自动管理配置
    7. 通过 self.cfg / self.accounts 访问类型安全的配置对象（实时读取）
    8. 通过 self.emit_meta() 发送 meta 事件
    9. 通过 self.make_response() / self.make_error() 构造标准化响应
    10. 通过 I18nClass 声明翻译键集合，框架自动注册到 i18n 系统
    {!--< /tips >!--}
    """

    ConfigClass: type | None = None
    AccountConfigClass: type | None = None
    I18nClass: type | None = None
    EventMixin: type | None = None

    # ==================== 依赖声明（2.8.0+，可选） ====================
    # 硬依赖：缺失时不启动本适配器（警告并跳过）。
    #   depends = {"adapters": ["onebot11"], "modules": ["SomeModule"]}
    # 声明了模块硬依赖的适配器会在模块初始化完成后再启动。
    depends: ClassVar[dict[str, list[str]]] = {}
    # 软依赖：缺失不影响启动；依赖模块加载/卸载时收到回调通知（可选功能模式）。
    #   optional_modules = ["TranslateEngine"]
    optional_modules: ClassVar[list[str]] = []

    _platform: str = ""
    _sdk: Any = None

    class Request(RequestDSL):
        """
        请求操作 DSL 实现

        适配器子类重写 ``accept`` / ``reject`` 以实现平台特定逻辑。

        {!--< tips >!--}
        1. 默认实现返回 ``retcode=10002``（不支持的操作）
        2. 适配器应重写 ``accept`` / ``reject`` 方法
        3. 通过 ``self._api_call()`` 调用平台 API
        4. 通过 ``self._request_id`` 获取请求标识
        5. 通过 ``self._account_id`` 获取 Bot 账号
        {!--< /tips >!--}
        """

    class Api(ApiDSL):
        """
        标准 API 动作 DSL 实现

        提供跨平台的 OneBot12 标准动作接口（信息查询、群管理、消息撤回、文件操作等）。

        {!--< tips >!--}
        1. 默认实现委托给 ``adapter.call_api(action_name, ...)``，零配置可用
        2. 适配器可覆盖单个标准方法以映射到平台原生 API
        3. 平台扩展动作通过 ``call("prefix.action", **params)`` 调用
        4. 使用 ``adapter.Api.Using("bot1")`` 指定 Bot 账号
        {!--< /tips >!--}
        """

    class Send(SendDSL):
        """
        消息发送DSL实现

        {!--< tips >!--}
        1. 必须重写 Raw_ob12 方法（OneBot12 消息段 → 平台 API）
        2. 标准方法（Text/Image/Voice/Video/File/Location）已从 SendDSL 基类继承，默认委托 Raw_ob12
        3. 如需平台特定逻辑，可覆盖单个标准方法（如 Text）
        4. 可添加平台特有的发送方法（如 Sticker）
        {!--< /tips >!--}
        """

        def Example(self, text: str) -> Awaitable[Any]:
            """
            示例消息发送方法

            :param text: 文本内容
            :return: 异步任务
            :example:
            >>> await adapter.Send.To("123").Example("Hello")
            """
            mock_response = {
                "status": STATUS_OK,
                "retcode": RETCODE_OK,
                "data": {"message_id": "1234567890", "time": 1755801512},
                "message_id": "1234567890",
                "message": "",
                "echo": None,
                "example_raw": {
                    "result": "success",
                },
            }

            async def _send_example():

                logger.info(i18n.t("core.adapter.send_example", text=text))
                return mock_response

            return asyncio.create_task(_send_example())

        def Raw_ob12(self, message: "dict | list[dict]", **kwargs: Any) -> Awaitable[Any]:
            """
            发送 OneBot12 格式消息段（必须由适配器子类重写）

            此方法是反向转换（OneBot12 → 平台）的统一入口，适配器必须重写此方法。
            未重写时，基类默认实现会记录错误日志并返回标准错误响应。

            推荐使用框架提供的辅助方法：
            - self._apply_modifiers(message) - 合并 At/AtAll/Reply 修饰器到消息段
            - self.send_context - 获取发送上下文 (target_type, target_id, account_id)

            :param message: OneBot12 格式的消息段数组或单个消息段
                [
                    {"type": "text", "data": {"text": "Hello"}},
                    {"type": "image", "data": {"file": "https://..."}},
                ]
            :param kwargs: 其他参数
            :return: asyncio.Task，await 后返回标准响应格式

            :example:
            >>> # 用户调用
            >>> await adapter.Send.To("user", "123").Raw_ob12([
            >>>     {"type": "text", "data": {"text": "Hello"}},
            >>>     {"type": "image", "data": {"file": "https://..."}}
            >>> ])
            >>>
            >>> # 适配器子类重写示例（推荐：使用框架辅助方法）
            >>> def Raw_ob12(self, message: dict, **kwargs):
            >>>     async def _do_send():
            >>>         segments = self._apply_modifiers(message)
            >>>         return await self._api_call(
            >>>             endpoint="/send_message",
            >>>             message=segments,
            >>>             **self.send_context,
            >>>             **kwargs
            >>>         )
            >>>     return asyncio.create_task(_do_send())
            """

            async def _send_raw():

                logger.error(
                    i18n.t(
                        "core.adapter.raw_ob12_not_implemented",
                        platform=self._adapter.__class__.__name__,
                    )
                )
                return {
                    "status": STATUS_FAILED,
                    "retcode": RETCODE_NOT_IMPLEMENTED,
                    "data": None,
                    "message_id": "",
                    "message": i18n.t(
                        "core.adapter.raw_ob12_not_implemented_short",
                        platform=self._adapter.__class__.__name__,
                    ),
                }

            try:
                return asyncio.create_task(_send_raw())
            except RuntimeError:
                return asyncio.ensure_future(_send_raw())

    def __init__(self, sdk: Any = None) -> None:
        """
        初始化适配器（绑定 SDK、实例化 Send/Request/Api、注册 i18n 键与配置模板）

        :param sdk: [Any] ErisPulse SDK 实例（提供时注入 ``self.sdk`` 与
            子 logger；None 用于无 SDK 场景）
        """
        super().__init__()
        self._sdk = sdk
        if sdk:
            self.sdk = sdk
            self.logger = sdk.logger.get_child(self.__class__.__name__, relative=False)

        # Send/Request/Api 嵌套类实例化后绑定为同名实例属性（cast 标注实例类型）
        self.Send = cast("SendDSL", self.__class__.Send(self))  # pyright: ignore[reportAttributeAccessIssue]
        self.Request = cast("RequestDSL", self.__class__.Request(self))  # pyright: ignore[reportAttributeAccessIssue]
        self.Api = cast("ApiDSL", self.__class__.Api(self))  # pyright: ignore[reportAttributeAccessIssue]

        self._config_instance = None
        self._accounts_data = None
        # 运行期 bot_id 注册表（bot_id → 账户名）：事件到达即回填，
        # 解析链第一优先级使用；持久化经 update_bot_id 落配置
        self._bot_id_registry: dict[str, str] = {}

        # 注册 I18nClass 中声明的翻译键（在生成配置之前）
        self._ensure_i18n_registered()
        # EventMixin 的注册由 AdapterManager 在注入 _platform 后调用

        # 初始化时确保配置模板存在
        if self.ConfigClass is not None:
            self._ensure_config_exists()
            # 向后兼容：子类可覆写 _load_config() 实现自定义加载
            custom_cfg = self._load_config()
            if custom_cfg is not None:
                self._config_instance = custom_cfg
        if self.AccountConfigClass is not None:
            # 不自动生成 "default" 账户：未添加账户时 accounts 为空字典
            # 向后兼容：子类可覆写 _load_accounts() 实现自定义加载
            custom = self._load_accounts()
            if custom is not None:
                self._accounts_data = custom
            else:
                self._accounts_data = self.accounts

    def _load_accounts(self) -> dict | None:
        """
        {!--< internal-use >!--}
        加载账户配置（可被子类覆写）

        子类可覆写此方法实现自定义账户加载逻辑（如全局配置合并、旧格式迁移等）。
        返回 None 时使用默认配置存储读取逻辑。

        :return: 账户配置字典，或 None 表示使用默认逻辑
        """
        return None

    def _load_config(self):
        """
        {!--< internal-use >!--}
        加载适配器配置（可被子类覆写）

        子类可覆写此方法实现自定义配置加载逻辑（如旧格式迁移等）。
        返回 None 时使用默认配置存储读取逻辑。

        :return: 配置实例，或 None 表示使用默认逻辑
        """
        return

    @abstractmethod
    async def call_api(self, endpoint: str, **params: Any) -> Any:
        """
        调用平台API的抽象方法

        :param endpoint: API端点
        :param params: API参数
        :return: API调用结果
        :raises NotImplementedError: 必须由子类实现
        """

        raise NotImplementedError(i18n.t("core.adapter.must_implement_call_api"))

    @abstractmethod
    async def start(self) -> None:
        """
        启动适配器的抽象方法

        :raises NotImplementedError: 必须由子类实现
        """

        raise NotImplementedError(i18n.t("core.adapter.must_implement_start"))

    @abstractmethod
    async def shutdown(self) -> None:
        """
        关闭适配器的抽象方法

        :raises NotImplementedError: 必须由子类实现
        """

        raise NotImplementedError(i18n.t("core.adapter.must_implement_shutdown"))

    @property
    def cfg(self) -> Any:
        """
        类型安全的配置对象（实时读取）

        每次访问都从配置存储读取最新值，确保用户修改配置后立即生效。
        返回的 dataclass 实例是只读快照，修改它不会回写存储。

        :return: AdapterConfig / BaseConfig 实例
        :raises AttributeError: 未声明 ConfigClass 时抛出

        {!--< tips >!--}
        推荐使用 ``self.cfg`` 而非 ``self.config``，
        后者已弃用且可能被子类属性覆盖产生冲突。
        {!--< /tips >!--}
        """
        if self.ConfigClass is None:
            raise AttributeError(i18n.t("core.adapter.config_class_not_declared"))

        from .config_schema import dict_to_dataclass

        # EventMixin 注册由 AdapterManager.register() 在注入 _platform 后执行

        data = config_mgr.getConfig(self._get_config_key())
        if data is None:
            # 配置不存在时生成默认模板后重试
            self._ensure_config_exists()
            data = config_mgr.getConfig(self._get_config_key()) or {}
        return dict_to_dataclass(self.ConfigClass, data)

    @cfg.setter
    def cfg(self, value: Any) -> None:
        """设置配置实例，同时同步写入配置存储（保证实时性）"""
        self._config_instance = value
        if value is not None:
            from dataclasses import asdict

            key = type(self).__name__
            try:
                key = self._get_config_key()
                config_mgr.setConfig(key, asdict(value))
            except Exception as e:
                logger.warning(i18n.t("core.config.cfg_persist_failed", key=key, error=e))

    @property
    def config(self) -> Any:
        """
        ``self.cfg`` 的兼容别名

        功能与 ``self.cfg`` 完全一致，推荐新代码使用 ``self.cfg``。
        """
        return self.cfg

    @config.setter
    def config(self, value: Any) -> None:
        """``self.cfg`` 赋值的兼容别名（写入行为与 :meth:`cfg` setter 一致）"""
        self.cfg = value

    @property
    def accounts(self) -> dict:
        """
        类型安全的账户配置字典（实时读取）

        每次访问都从配置存储读取最新值，确保用户修改账户配置后立即生效。

        :return: 账户配置字典 {name: config_instance}
        :raises AttributeError: 未声明 AccountConfigClass 时抛出
        """
        if self.AccountConfigClass is None:
            raise AttributeError(i18n.t("core.adapter.account_config_not_declared"))

        from .config_schema import dict_to_dataclass, validate_config

        key = quote_config_path(self._get_config_key(), "accounts")
        # 未创建任何账户时返回空字典（不自动生成 "default" 账户模板）
        data = config_mgr.getConfig(key) or {}

        # 旧版配置 .bots 键名：accounts 缺失且存量 .bots 非空时
        # 一次性迁移到 accounts 并清空 .bots
        if not data:
            legacy_key = quote_config_path(self._get_config_key(), "bots")
            legacy = config_mgr.getConfig(legacy_key)
            if isinstance(legacy, dict) and legacy:
                config_mgr.setConfig(key, legacy, immediate=True)
                config_mgr.setConfig(legacy_key, {}, immediate=True)
                self._get_logger().info(
                    i18n.t(
                        "core.adapter.legacy_bots_migrated",
                        key=key,
                        count=len(legacy),
                    )
                )
                data = legacy

        accounts = {}
        for name, account_data in data.items():
            if not isinstance(account_data, dict):
                continue
            instance = dict_to_dataclass(self.AccountConfigClass, account_data)
            errors = validate_config(
                instance,
                quote_config_path(self._get_config_key(), "accounts", name),
            )
            if errors:
                self._get_logger().error(
                    i18n.t("core.adapter.account_config_invalid", name=name, error=", ".join(errors))
                )
                continue
            accounts[name] = instance

        return accounts

    @accounts.setter
    def accounts(self, value: Any) -> None:
        """设置账户配置字典，同时同步写入配置存储"""
        self._accounts_data = value
        if value is not None:
            from dataclasses import asdict

            key = quote_config_path(self._get_config_key(), "accounts")
            try:
                config_mgr.setConfig(key, {name: asdict(cfg) for name, cfg in value.items()})
            except Exception as e:
                self._get_logger().warning(
                    i18n.t(
                        "core.adapter.accounts_set_failed",
                        key=key,
                        error=str(e),
                    )
                )

    @property
    def enabled_accounts(self) -> dict:
        """
        仅返回 enabled=True 的账户

        :return: 启用的账户配置字典
        """
        return {k: v for k, v in self.accounts.items() if v.enabled}

    @property
    def platform(self) -> str:
        """
        获取平台名称

        :return: 平台名称字符串
        """
        return self._platform

    def _get_config_key(self) -> str:
        """
        配置键名（默认用类名，可被子类覆写）

        :return: 配置键名字符串
        """
        return self.__class__.__name__

    def _get_logger(self):
        """
        {!--< internal-use >!--}
        获取 logger，兼容 sdk 未注入的场景

        logger 经函数内导入，``patch("ErisPulse.Core.logger.logger")``
        可拦截其输出。
        """
        if hasattr(self, "logger"):
            return self.logger
        from ..logger import logger

        return logger

    def _ensure_config_exists(self):
        """
        确保全局配置模板存在，不存在则生成默认配置

        {!--< internal-use >!--}
        会先行调用 _ensure_i18n_registered() 注册声明的翻译键，
        确保配置描述引用的 i18n 键在生成模板时已可用。
        {!--< /internal-use >!--}
        """
        # 先行注册 i18n 键（在生成配置之前），保证配置描述中的 i18n 键可用
        self._ensure_i18n_registered()

        if self.ConfigClass is None:
            return
        from .config_schema import dataclass_to_toml_with_comments

        key = self._get_config_key()
        data = config_mgr.getConfig(key)

        if data is None:
            # 模板以带注释文本直接落盘（注释保留写入），字段描述对用户可见
            toml_str = dataclass_to_toml_with_comments(self.ConfigClass)
            config_mgr.setConfigTemplate(key, toml_str, immediate=True)
            self._get_logger().info(i18n.t("core.adapter.config_template_generated", key=key, toml=toml_str))

    def _ensure_i18n_registered(self):
        """
        注册 I18nClass 中声明的翻译键到 i18n 系统

        使用适配器配置键名（默认为类名）作为键名前缀和 domain，便于统一卸载。
        方法是幂等的，多次调用不会产生副作用（重复注册会覆盖旧值）。

        {!--< internal-use >!--}
        由 __init__() 在生成配置之前隐式调用。
        {!--< /internal-use >!--}
        """
        if self.I18nClass is None:
            return
        from .i18n_schema import BaseI18n

        if not isinstance(self.I18nClass, type) or not issubclass(self.I18nClass, BaseI18n):
            # 非法声明静默跳过
            return

        prefix = f"{self._get_config_key()}."
        domain = self._get_config_key()
        try:
            self.I18nClass.register(prefix=prefix, domain=domain)
        except Exception:
            # i18n 注册失败记 debug 日志，不中断初始化
            self._get_logger().debug(
                i18n.t("core.adapter.i18n_register_failed", adapter=self.__class__.__name__),
                exc_info=True,
            )

    def _ensure_event_mixin_registered(self):
        """
        注册 EventMixin 中声明的事件扩展方法

        适配器声明 ``EventMixin`` 时，框架自动将其注册到适配器的平台
        （即 ``self._platform``），而不是通配符。

        {!--< internal-use >!--}
        由 __init__() 隐式调用。
        {!--< /internal-use >!--}
        """
        if self.EventMixin is None:
            return
        if not isinstance(self.EventMixin, type):
            return

        from ..Event import register_event_mixin

        platform = self._platform or "*"
        try:
            register_event_mixin(platform, self.EventMixin)
        except Exception:
            self._get_logger().debug(
                i18n.t("core.adapter.eventmixin_register_failed", adapter=self.__class__.__name__),
                exc_info=True,
            )

    def update_bot_id(self, account_name: str, bot_id: str) -> None:
        """
        运行期识别 bot_id 并持久化到账户配置

        适配器在连接建立 / 事件到达时调用（协议事件的 self.user_id 即 bot_id）。
        框架维护 bot_id → 账户名注册表（本进程解析链第一优先级），并在配置值
        变化时把 ``accounts.<账户名>.bot_id`` 写入配置存储（无损路径）——
        重启后账户实例重建即自带 bot_id，解析不再依赖账户活动回填。

        :param account_name: 账户名（accounts 配置键）
        :param bot_id: 协议侧机器人标识
        """
        bot_id = str(bot_id or "")
        if not account_name or not bot_id:
            return
        old = self._bot_id_registry.get(bot_id)
        if old == account_name:
            return
        if old is not None:
            self._get_logger().warning(
                i18n.t("core.adapter.bot_id_changed", old_account=old, account=account_name, bot_id=bot_id)
            )
        else:
            self._get_logger().info(
                i18n.t("core.adapter.bot_id_recognized", account=account_name, bot_id=bot_id)
            )
        self._bot_id_registry[bot_id] = account_name
        # 快照同步（accounts property 重建实例，setattr 仅对当前快照有效）
        account = (self._accounts_data or {}).get(account_name)
        if account is not None and getattr(account, "bot_id", None) != bot_id:
            account.bot_id = bot_id
        # 配置持久化（仅值变化时写一次；无损路径保留注释与顺序）
        key = quote_config_path(self._get_config_key(), "accounts", account_name)
        current = config_mgr.getConfig(key)
        if isinstance(current, dict) and current.get("bot_id") != bot_id:
            config_mgr.setConfig(quote_config_path(key, "bot_id"), bot_id)

    def _resolve_account(self, account_id: str | None = None) -> tuple:
        """
        解析目标账户

        - account_id 为 None → 返回第一个启用的账户
        - account_id 匹配账户名 → 返回该账户
        - account_id 匹配 bot_id 等字段 → 返回该账户
        - account_id 非 None 但无法匹配 → 记录 WARNING 并返回第一个启用的账户
        - 没有任何启用账户 → 抛出 ValueError

        匹配字段优先级：账户名 > dataclass 中名为 bot_id 的字段 > 任意 str 类型字段

        :param account_id: 账户标识（账户名、bot_id 等）
        :return: (账户名, 账户配置实例) 元组
        :raises ValueError: 未找到可用账户时抛出
        """
        from dataclasses import fields as dc_fields

        # 单账户适配器（未声明 AccountConfigClass 或未填充 _accounts_data）
        if self._accounts_data is None:
            return None, None

        accounts = self._accounts_data

        if account_id is not None:
            if account_id in accounts:
                return account_id, accounts[account_id]

            # 运行期注册表反查（事件到达即回填，覆盖快照未刷新 / 重启窗口）
            reg_name = self._bot_id_registry.get(str(account_id))
            if reg_name and reg_name in accounts:
                return reg_name, accounts[reg_name]

            for name, cfg in accounts.items():
                if hasattr(cfg, "bot_id") and cfg.bot_id == account_id:
                    return name, cfg

            for name, cfg in accounts.items():
                for f in dc_fields(cfg):
                    if f.name in ("enabled", "name"):
                        continue
                    val = getattr(cfg, f.name)
                    if isinstance(val, str) and val == account_id:
                        return name, cfg

        for name, cfg in accounts.items():
            if cfg.enabled:
                if account_id is not None:
                    self._get_logger().warning(
                        i18n.t(
                            "core.adapter.account_unresolved_fallback",
                            platform=getattr(self, "_platform", "")
                            or self.__class__.__name__,
                            account_id=account_id,
                            account=name,
                        )
                    )
                return name, cfg

        raise ValueError(i18n.t("core.adapter.account_not_found", account_id=account_id))

    def spawn_client_loop(self, coro: Any, *, name: str = "client_loop") -> Any:
        """
        拉起客户端连接循环（归属本平台的后台任务）

        客户端模式适配器（WebSocket 客户端 / HTTP 长轮询等）的常驻连接
        循环经本方法调度：任务归属 ``self._platform``——适配器 ``shutdown``
        时框架按归属自动取消，无需自己管理任务句柄；循环异常自动留痕
        （连接断开重连等预期异常请在循环内自行捕获）。

        与 ``start()`` 的两种正确写法配合：

        - ``start()`` 内 ``self.spawn_client_loop(self._connect_loop())`` 后
          **立即返回**（spawn-返回式：启动即成功，连接失败由循环内重试）
        - ``start()`` 内 ``await self._connect_loop()`` **常驻不返回**
          （常驻式：连接断开抛异常触发框架的退避重试链）

        {!--< tips >!--}
        两种写法都正确；混用（spawn 后又 await 同一循环）才是错误。
        spawn-返回式适合需要快速返回启动确认的场景，常驻式适合
        「连接即启动语义」的简单实现。
        {!--< /tips >!--}

        :param coro: 连接循环协程（如 ``self._connect_loop()``）
        :param name: 任务名（日志留痕用）
        :return: 创建的 asyncio.Task（通常可忽略；临时事件循环场景为 None）
        """
        from ...runtime.tasks import spawn_background
        from ..logger import logger

        async def _guarded_loop():
            try:
                await coro
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(
                    i18n.t(
                        "core.adapter.client_loop_crashed",
                        platform=self._platform or "unknown",
                        name=name,
                        error=e,
                    )
                )

        # owner 取 self._platform；空 platform 时传 None，
        # spawn_background 回退当前 owner 上下文
        return spawn_background(_guarded_loop(), owner=self._platform or None)

    async def emit_event(self, event: dict[str, Any]) -> None:
        """
        上报接收事件的便捷方法（与 :meth:`emit_meta` 对称）

        适配器收到平台原生事件并经 :meth:`convert` 转为 OneBot12 格式后，
        经本方法提交给框架分发（含幂等去重、trace-id 串联、处理器并发
        调度）。事件须携带 ``platform`` 字段（服务端模式通常为
        ``self._platform`` 或按连接归属填写）。

        :param event: 符合 OneBot12 标准的事件数据
        """
        # 循环依赖：Core/adapter.py 顶层导入本模块（BaseAdapter）
        from ..adapter import adapter

        event.setdefault("platform", self._platform or "unknown")
        await adapter.emit(event)

    async def emit_meta(self, detail_type: str, bot_id: str, **extra_info: Any) -> None:
        """
        发送 meta 事件的便捷方法

        :param detail_type: "connect" | "disconnect" | "heartbeat"
        :param bot_id: Bot 用户 ID
        :param extra_info: 扩展字段（user_name, nickname, avatar 等）
        :raises RuntimeError: 平台名（_platform）未注入时
        """
        if not self._platform:
            raise RuntimeError(i18n.t("core.adapter.platform_not_injected"))

        # 循环依赖：Core/adapter.py 顶层导入本模块（BaseAdapter）
        from ..adapter import adapter

        await adapter.emit(
            {
                "type": "meta",
                "detail_type": detail_type,
                "platform": self._platform,
                "self": {
                    "platform": self._platform,
                    "user_id": str(bot_id),
                    **extra_info,
                },
            }
        )

    def make_response(
        self,
        *,
        status: str = STATUS_OK,
        retcode: int = RETCODE_OK,
        data: Any = None,
        message_id: str = "",
        message: str = "",
        raw: Any = None,
    ) -> dict:
        """
        构造标准化响应

        :param status: 状态码（"ok" | "failed"）
        :param retcode: 返回码
        :param data: 响应数据
        :param message_id: 消息 ID
        :param message: 响应消息
        :param raw: 原始平台响应
        :return: 标准响应字典
        """
        resp = {
            "status": status,
            "retcode": retcode,
            "data": data,
            "message_id": message_id,
            "message": message,
        }
        if self._platform:
            resp[f"{self._platform}_raw"] = raw
        return resp

    def make_error(
        self,
        retcode: int = RETCODE_SDK_FAILURE,
        message: str = "",
        raw: Any = None,
    ) -> dict:
        """
        构造错误响应

        :param retcode: 错误码
        :param message: 错误消息
        :param raw: 原始平台响应
        :return: 标准错误响应字典
        """
        return self.make_response(
            status="failed",
            retcode=retcode,
            message=message,
            raw=raw,
        )

    def on_config_update(self, old_config: Any, new_config: Any) -> None:  # noqa: B027
        """
        配置变更回调（可选实现）

        子类可覆写此方法以响应配置热更新。默认实现为空操作。

        :param old_config: 变更前的配置实例
        :param new_config: 变更后的配置实例
        """

    async def on_dependency_ready(self, module_name: str) -> None:  # noqa: B027
        """
        软依赖模块就绪回调（可选实现）

        当 ``optional_modules`` 中声明的模块被加载（含启动晚于适配器、
        热重载后再加载）时调用。子类可覆写以启用对应可选功能。

        :param module_name: 就绪的模块名

        :example:
        >>> optional_modules = ["TranslateEngine"]
        >>> async def on_dependency_ready(self, module_name):
        ...     if module_name == "TranslateEngine":
        ...         self._translate = self.sdk.TranslateEngine
        """

    async def on_dependency_lost(self, module_name: str) -> None:  # noqa: B027
        """
        软依赖模块丢失回调（可选实现）

        当 ``optional_modules``（或模块硬依赖）中声明的模块被卸载/禁用时
        调用。子类可覆写以降级对应功能（如关闭翻译、清理缓存引用）。

        :param module_name: 丢失的模块名
        """

    async def emit(self, *args: Any, **kwargs: Any) -> Any:
        """
        已弃用的事件上报入口（请改用 :meth:`emit_event` / :meth:`emit_meta`）

        :param args: [Any] 任意位置参数（不被消费）
        :param kwargs: [Any] 任意关键字参数（不被消费）
        :raises NotImplementedError: 任何调用均抛出
        """
        raise NotImplementedError(i18n.t("core.adapter.emit_deprecated"))

    def send(self, target_type: str, target_id: str, message: Any, **kwargs: Any) -> asyncio.Task:
        """
        发送消息的便捷方法，返回一个 asyncio Task

        :param target_type: 目标类型
        :param target_id: 目标ID
        :param message: 消息内容
        :param kwargs: 其他参数
            - method: 发送方法名(默认为"Text")
        :return: asyncio.Task 对象，用户可以自主决定是否等待

        :raises AttributeError: 当发送方法不存在时抛出

        :example:
        >>> task = adapter.send("user", "123", "Hello")
        >>> # 用户可以选择等待: result = await task
        >>> # 或者不等待让其在后台执行
        >>> await adapter.send("group", "456", "Hello", method="Markdown")  # 直接等待
        """

        async def _send_wrapper():
            method_name = kwargs.pop("method", DEFAULT_SEND_METHOD)
            method = getattr(self.Send.To(target_type, target_id), method_name, None)  # pyright: ignore[reportArgumentType]
            if not method:
                raise AttributeError(i18n.t("core.adapter.send_method_missing", name=method_name))
            return await method(message, **kwargs)

        try:
            return asyncio.create_task(_send_wrapper())
        except RuntimeError:
            return asyncio.ensure_future(_send_wrapper())


__all__ = [
    "ApiDSL",
    "BaseAdapter",
    "RequestDSL",
    "SendDSL",
]
