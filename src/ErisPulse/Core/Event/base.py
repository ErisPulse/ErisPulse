"""
ErisPulse 事件处理基础模块

提供事件处理的核心功能，包括事件注册和处理

{!--< tips >!--}
1. 所有事件处理都基于OneBot12标准事件格式
2. 通过适配器系统进行事件分发和接收
{!--< /tips >!--}
"""

import asyncio
import copy
import inspect
import time as _time
from collections.abc import Callable
from itertools import groupby
from typing import Any

from ...runtime import get_event_config_value
from ...runtime.context import current_owner, handler_waits, owner_scope, registration_owner
from ...runtime.frame_config import get_framework_value
from ..adapter import adapter
from ..constants import (
    DEFAULT_HANDLER_PRIORITY,
    EVENT_TYPE_MESSAGE,
    HANDLER_SLOW_THRESHOLD_SECS,
    UNKNOWN_PLATFORM,
)
from ..di import extract_depends, resolve_depends
from ..i18n import i18n
from ..lifecycle import lifecycle
from ..logger import TRACE, logger
from .serial import gather_serial
from .wrapper import Event


async def _invoke_handler(handler_info: dict, event: Event) -> None:
    """
    {!--< internal-use >!--}
    执行单个事件处理器

    :param handler_info: 处理器信息字典
    :param event: 事件对象
    """
    handler = handler_info["func"]
    # 处理器名 + 定义位置标注（模块:行号）：模块作者自定的方法名（如
    # Main._handle_message）不带位置时易与框架内部函数混淆，看不出归属
    from ...runtime.diagnostics import handler_source_loc

    _hname = (
        getattr(handler, "__qualname__", getattr(handler, "__name__", str(handler)))
        + handler_source_loc(handler)
    )
    _owner = handler_info.get("owner") or current_owner.get()

    # 慢日志阈值：framework.handler_slow_threshold（热路径单值读取，缺省回落
    # 模块常量）；看门狗、结束统计与等待白名单判定共用同一口径
    try:
        _slow_threshold = float(
            get_framework_value("handler_slow_threshold", HANDLER_SLOW_THRESHOLD_SECS)
        )
    except Exception:
        _slow_threshold = HANDLER_SLOW_THRESHOLD_SECS

    # 影子模块隔离（方向十一）：影子 handler 收到的是事件的定向拷贝副本（带
    # _shadow 标记）——影子对副本的改写（含嵌套 message 段等内层结构）/
    # mark_processed / stop 不会传播回原事件（多处理器路径的外层副本与合并
    # 循环因此对本 handler 变为 no-op）。仅影子路径付出拷贝成本：顶层浅拷贝
    # + message 段与平台原生负载逐段深拷贝（整事件通用 deepcopy 会把
    # 含 base64 的事件放大到 MB 级，定向拷贝隔离语义不变）
    try:
        from ..ownership import ownership as _ownership
    except Exception:
        _ownership = None
    if _ownership is not None and _ownership.is_shadow(_owner):
        shadow_data = dict(event)
        shadow_data["message"] = [
            copy.deepcopy(seg) if isinstance(seg, dict) else seg
            for seg in shadow_data.get("message", [])
        ]
        for raw_key in [k for k in shadow_data if k.endswith("_raw")]:
            if isinstance(shadow_data[raw_key], dict):
                shadow_data[raw_key] = copy.deepcopy(shadow_data[raw_key])
        event = Event(shadow_data)
        event["_shadow"] = True

    # 切换到本 handler 的局部 wait 记录器。
    # 结束后把局部记录回填给外层 Task 级记录器（若有），便于统一判定 slow-log。
    _outer_waits = handler_waits.get()
    _local_waits: list[dict] = []
    _wait_token = handler_waits.set(_local_waits)

    _t = _time.monotonic()
    # 执行前归属（看门狗消息用）：注册 owner > 分发期上下文。
    # 命令 owner 在 handler 执行中才写入事件（如命令分发器），结束统计另行归因
    _pre_owner = handler_info.get("owner") or current_owner.get()
    _owner_tag_pre = f" owner={_pre_owner}" if _pre_owner else " owner=<unknown>"

    # 看门狗：处理器执行中超过阈值时采样其协程栈，直接定位业务代码的等待点
    # （结束统计只有总耗时；等 AI / HTTP / 卡死时用户需要知道"停在哪个文件哪一行"）。
    # 采样目标是外层分发 Task（current_task），其协程栈覆盖本函数与业务 handler；
    # call_later 定时器比新建 Task 轻，handler 正常快速完成时仅付出一次 cancel
    from ...runtime.diagnostics import deepest_user_frame

    _dispatch_task = asyncio.current_task()
    _watchdog_handle = None
    if _dispatch_task is not None:

        def _slow_watchdog() -> None:
            # 处理器仍在执行（未 done）→ 协程栈正挂在 await 点上，采样即所得
            if _dispatch_task.done():
                return
            logger.warning(
                i18n.t(
                    "core.event.handler_still_running",
                    handler=_hname,
                    threshold=_slow_threshold,
                    loc=deepest_user_frame(_dispatch_task) or "<unknown>",
                    owner=_owner_tag_pre,
                )
            )

        _watchdog_handle = asyncio.get_running_loop().call_later(
            _slow_threshold, _slow_watchdog
        )

    # 注入 owner 上下文：handler 执行期间 current_owner = 模块 owner，
    # 使其内部发起的出站调用（Send / Api / Request）能被作用域权限识别与按 owner 清理
    _owner_token = current_owner.set(_owner) if _owner else None
    if _owner:
        # 活跃度埋点（懒加载休眠清扫判定）：owner 已定位，一次字典写入
        try:
            from ..module import module as _module_manager

            _module_manager.touch_activity(_owner)
        except Exception:
            pass
    try:
        # 依赖注入解析（Depends）：上下文为 Event；依赖异常走本函数统一错误路径
        _depends = handler_info.get("depends")
        if inspect.iscoroutinefunction(handler):
            if _depends:
                await handler(event, **await resolve_depends(_depends, event))
            else:
                await handler(event)
        else:
            handler(event, **(await resolve_depends(_depends, event)) if _depends else {})
    except Exception as e:
        # 单行错误 + 用户代码帧定位（不刷屏：不输出完整堆栈，仅指向出错位置）
        _loc = ""
        try:
            from ...runtime.diagnostics import extract_user_frame

            _frames = (extract_user_frame(e).get("frames") or [])
            if _frames:
                _f = _frames[-1]
                _loc = i18n.t(
                    "core.event.handler_error_loc",
                    file=_f["file"],
                    line=_f["lineno"],
                    func=_f["func"],
                )
        except Exception:
            pass
        logger.error(
            i18n.t(
                "core.event.handler_error",
                handler=_hname,
                type=event.get("type", "") if isinstance(event, dict) else "",
                owner=_owner or "<unknown>",
                error=e,
            )
            + _loc
        )
        return
    finally:
        if _watchdog_handle is not None:
            _watchdog_handle.cancel()
        if _owner_token is not None:
            current_owner.reset(_owner_token)
        _elapsed = _time.monotonic() - _t
        handler_waits.reset(_wait_token)
        if isinstance(_outer_waits, list):
            _outer_waits.extend(_local_waits)

    _wait_total = sum(w.get("duration", 0.0) for w in _local_waits)
    _pure = max(0.0, _elapsed - _wait_total)

    # 归属信息（结束后计算：同时附加到日志，便于排查具体业务模块）。
    # 优先级：注册 owner > 实际执行的命令所属模块 > 分发期平台上下文。
    # 命令分发类处理器自身无注册 owner，但其内部实际执行了某模块的命令时
    # （含懒加载模块经 activate_on 占位命令首令激活，命令 owner 在执行中
    # 写入事件），归因到该命令所属模块——耗时主体是它，不应显示为
    # <unknown> 或平台名；同时附上命令名，结束统计直接给出"哪个命令慢"
    _warn_owner = handler_info.get("owner")
    if not _warn_owner and isinstance(event, dict):
        _warn_owner = (event.get("command") or {}).get("owner")
    _warn_owner = _warn_owner or _owner
    _owner_tag = f" owner={_warn_owner}" if _warn_owner else " owner=<unknown>"
    _cmd_name = (event.get("command") or {}).get("name") if isinstance(event, dict) else None
    _cmd_tag = f" [command={_cmd_name}]" if _cmd_name else ""

    if _local_waits:
        # 该 handler 调用过 wait_reply —— 在白名单内：
        # 真正的 CPU/IO 慢才需要 WARNING；纯等待用户回复一律降级到 DEBUG。
        _wait_keys = ",".join(w.get("wait_key", "") for w in _local_waits)
        if _pure > _slow_threshold:
            logger.warning(
                i18n.t(
                    "core.event.slow_handler_wait",
                    handler=_hname,
                    elapsed=f"{_elapsed:.4f}",
                    wait=f"{_wait_total:.4f}",
                    pure=f"{_pure:.4f}",
                    waits=_wait_keys,
                    owner=_owner_tag,
                    cmd=_cmd_tag,
                )
            )
        elif logger.should_log(TRACE):
            logger.trace(
                i18n.t(
                    "core.event.trace_handler_wait",
                    handler=_hname,
                    elapsed=f"{_elapsed:.4f}",
                    wait=f"{_wait_total:.4f}",
                    pure=f"{_pure:.4f}",
                    owner=_owner_tag,
                    cmd=_cmd_tag,
                )
            )
    elif _elapsed > _slow_threshold:
        logger.warning(
            i18n.t("core.event.slow_handler", handler=_hname, elapsed=f"{_elapsed:.4f}", owner=_owner_tag, cmd=_cmd_tag)
        )


class BaseEventHandler:
    """
    基础事件处理器

    提供事件处理的基本功能，包括处理器注册和注销

    内部维护与适配器事件总线的连接状态（_linked_to_adapter_bus），
    确保 _process_event 在适配器总线被清空（如 shutdown/restart）后能重新挂载。
    """

    def __init__(self, event_type: str, module_name: str | None = None):
        """
        初始化事件处理器

        :param event_type: 事件类型
        :param module_name: 模块名称
        """
        self.event_type = event_type
        self.module_name = module_name
        self.handlers: list[dict] = []
        self._handler_map = {}  # 用于快速查找处理器

        # 是否已将 self._process_event 挂载到适配器事件总线（adapter._onebot_handlers）。
        #
        # 当 adapter.shutdown() 或 adapter.clear() 清空事件总线后，
        # 需要通过 _clear_handlers() 将此标记重置为 False，
        # 以便下次 register() 时重新调用 adapter.on() 挂载 _process_event。
        self._linked_to_adapter_bus: bool = False

    def register(
        self,
        handler: Callable,
        priority: int = DEFAULT_HANDLER_PRIORITY,
        condition: Callable | None = None,
        scope_exempt: bool = False,
    ) -> None:
        """
        注册事件处理器

        :param handler: 事件处理器函数
        :param priority: 处理器优先级，数值越大优先级越高
        :param condition: 处理器条件函数，返回True时才会执行处理器
        :param scope_exempt: 是否豁免作用域过滤（框架级处理器专用，默认 False）。
                             为 True 时不参与模块作用域判断，始终执行。
        """
        owner = registration_owner(via_framework=1)
        handler_info = {
            "func": handler,
            "priority": priority,
            "condition": condition,
            "module": self.module_name,
            "owner": owner,
            "scope_exempt": scope_exempt,
            "depends": extract_depends(handler),
        }
        self.handlers.append(handler_info)
        self._handler_map[id(handler)] = handler_info
        self.handlers.sort(key=lambda x: x["priority"], reverse=True)

        if self.event_type and not self._linked_to_adapter_bus:
            # 框架级事件总线处理器：豁免作用域过滤，内部再按 owner 逐个过滤
            adapter.on(self.event_type, scope_exempt=True)(self._process_event)
            self._linked_to_adapter_bus = True
        logger.trace(
            i18n.t(
                "core.event.handler_registered",
                event_type=self.event_type,
                module=self.module_name,
                owner=owner or "N/A",
            )
        )

    def unregister(self, handler: Callable) -> bool:
        """
        注销事件处理器

        :param handler: 要注销的事件处理器
        :return: 是否成功注销
        """
        handler_id = id(handler)
        if handler_id in self._handler_map:
            self.handlers = [h for h in self.handlers if h["func"] != handler]
            del self._handler_map[handler_id]
            return True
        return False

    async def dispatch_to_owner(self, owner: str, event: "Event") -> int:
        """
        {!--< internal-use >!--}
        回放分发：将合成事件只投递给指定归属者（模块）的处理器

        用于冷启动事件回放（``get_load_strategy(replay=...)``）——
        新装模块通过回放快速获得会话上下文，其他模块不受回放影响。

        :param owner: 归属者（模块名）
        :param event: 合成事件（带 ``replayed: True`` 标志）
        :return: 实际投递的处理器数量
        """
        delivered = 0
        for handler_info in list(self.handlers):
            if handler_info.get("owner") != owner:
                continue
            cond = handler_info.get("condition")
            if cond is not None:
                try:
                    if not cond(event):
                        continue
                except Exception:
                    continue
            await _invoke_handler(handler_info, event)
            delivered += 1
        return delivered

    def unregister_by_owner(self, owner: str) -> int:
        """
        {!--< internal-use >!--}
        按归属者精确移除事件处理器

        :param owner: 归属者（模块名）
        :return: 移除的处理器数量
        """
        before = len(self.handlers)
        self.handlers = [h for h in self.handlers if h.get("owner") != owner]
        self._handler_map = {id(h["func"]): h for h in self.handlers}
        removed = before - len(self.handlers)
        if removed > 0:
            logger.trace(
                i18n.t(
                    "core.event.handlers_cleaned",
                    count=removed,
                    event_type=self.event_type,
                    owner=owner,
                )
            )
        return removed

    def __call__(self, priority: int = DEFAULT_HANDLER_PRIORITY, condition: Callable | None = None):
        """
        装饰器方式注册事件处理器

        :param priority: 处理器优先级，数值越大优先级越高
        :param condition: 处理器条件函数
        :return: 装饰器函数
        """

        def decorator(func: Callable):
            self.register(func, priority, condition)
            return func

        return decorator

    def _bus_has_self(self) -> bool | None:
        """检查适配器总线上是否已挂本分发器；无法判定时返回 None。

        adapter.on 的 wrapper 是 functools.wraps(_process_event) 的闭包：
        __wrapped__ 与闭包 cell 都指向绑定方法，绑定方法 __func__ 即
        self._process_event（未绑定函数对象）。
        """
        try:
            handlers = adapter._onebot_handlers.get(self.event_type) or []
        except Exception:
            return None
        # _process_event 是绑定方法：每次属性访问生成新对象，is 比较必失败；
        # 绑定方法对「同一实例 + 同一底层函数」相等（==），据此比对
        target = self._process_event
        for wrapper in handlers:
            func = wrapper.get("func") if isinstance(wrapper, dict) else wrapper
            if func is None:
                continue
            if func == target:
                return True
            wrapped = getattr(func, "__wrapped__", None)
            if wrapped == target:
                return True
            for cell in getattr(func, "__closure__", None) or ():
                if getattr(cell, "cell_contents", None) == target:
                    return True
        return False

    def ensure_bus_link(self) -> bool:
        """
        开机自检自愈：WS 重连走适配器 shutdown 时总线被清空，
        但本标记仍是 True、模块处理器列表非空——总线空了却无人重新挂载，
        notice 等事件从此永久失聪（此前只有整机重启才会自愈）。

        自检"有处理器但总线无本分发器"即重新挂载并返回 True（发生过自愈）。
        开销：一次布尔判断 + 标记为真时的一次总线查表；在 _process_event 入口
        与适配器 start 后调用均可。
        """
        if not self.handlers or not self.event_type:
            return False
        if not self._linked_to_adapter_bus:
            return self._ensure_bus_link_force()
        state = self._bus_has_self()
        if state is False:
            return self._ensure_bus_link_force()
        return False

    def _ensure_bus_link_force(self) -> bool:
        try:
            adapter.on(self.event_type, scope_exempt=True)(self._process_event)
        except Exception:
            return False
        self._linked_to_adapter_bus = True
        logger.warning(
            i18n.t("core.event.bus_link_restored", event_type=self.event_type)
        )
        return True

    async def _process_event(self, event: dict[str, Any]):
        """
        处理事件

        {!--< internal-use >!--}
        同优先级处理器并行执行，不同优先级按顺序串行执行。
        同优先级处理器的修改冲突采用后者覆盖前者的策略。

        :param event: 事件数据
        """
        # 自检自愈：总线被清空而标记未重置的场景，本调用点兜底恢复
        self.ensure_bus_link()
        if not isinstance(event, Event):
            event = Event(event)

        # 事件链路追踪（TRACE 关闭时不收集，省去每 handler 的字典构造）
        _trace_chain: list[dict] | None = [] if logger.should_log(TRACE) else None
        _trace_start = _time.monotonic()

        # 钩子: 事件预处理（后台发射，不阻塞分发）
        lifecycle.fire(
            "event.pre_process",
            {
                "event_type": self.event_type,
                "platform": event.get("platform", UNKNOWN_PLATFORM),
                "detail_type": event.get("detail_type", "unknown"),
            },
        )

        # 忽略自己发送的消息（入站 Bot 口径：self.user_id 优先，
        # account_id 仅在 user_id 缺失时代位）
        if self.event_type == EVENT_TYPE_MESSAGE:
            _self_id = event.get_self_bot_id()
            if _self_id and str(_self_id) == str(event.get("user_id")):
                if get_event_config_value("message", "ignore_self", True):
                    return

        # 作用域上下文（每个事件只计算一次）：平台 + Bot 标识 + 会话标识
        from ..scope import scope as _scope

        scope_platform = event.get("platform", UNKNOWN_PLATFORM)
        scope_bot = event.get_self_bot_id()
        scope_bot_alias = _scope.bot_id_alias_from_event(event)
        scope_session = _scope.session_id_from_event(event)

        # 事件准入兜底（scope 身份维度）：适配器分发入口已丢弃未授权事件，
        # 此处防御性双保险（覆盖直接调用 _process_event 的场景）
        _access_user = event.get("user_id")
        if not _scope.is_identity_allowed(
            scope_platform,
            scope_bot or None,
            scope_session or None,
            str(_access_user) if _access_user else None,
            bot_id_alias=scope_bot_alias or None,
        ):
            return

        # 分发期 owner 兜底：框架内部处理器（无注册 owner）执行期间的
        # current_owner 至少归因到平台名，慢日志/出站调用不再显示 <unknown>；
        # 模块处理器在 _invoke_handler 中会以注册 owner 覆盖本值
        with owner_scope(scope_platform):
            for _priority, group_iter in groupby(self.handlers, key=lambda h: h["priority"]):
                group = list(group_iter)

                # 过滤出满足条件的处理器（条件函数 + 作用域模块维度 + 事件作用域文本过滤）。
                # 条件函数逐个异常隔离：一个坏模块的条件崩溃只影响自身命中与否，
                # 不得拖死同优先级组的其它处理器（含命令分发器）
                def _condition_ok(h: dict) -> bool:
                    condition = h.get("condition")
                    if not condition:
                        return True
                    try:
                        return bool(condition(event))
                    except Exception as _cond_err:
                        _h_qualname = getattr(
                            h["func"], "__qualname__", getattr(h["func"], "__name__", str(h["func"]))
                        )
                        logger.error(
                            i18n.t(
                                "core.event.condition_error",
                                handler=_h_qualname,
                                error=_cond_err,
                            )
                        )
                        return False

                active = [
                    h
                    for h in group
                    if _condition_ok(h)
                    and self._is_scope_allowed(
                        h, scope_platform, scope_bot, scope_session, scope_bot_alias
                    )
                    and self._is_scope_handler_ok(h, event)
                ]
                if not active:
                    continue

                # 单个处理器：直接传原事件（零拷贝）
                if len(active) == 1:
                    _h0 = active[0]
                    _h_name = getattr(_h0["func"], "__qualname__", getattr(_h0["func"], "__name__", str(_h0["func"])))
                    _t0 = _time.monotonic()
                    await _invoke_handler(_h0, event)
                    _elapsed_0 = _time.monotonic() - _t0
                    if _trace_chain is not None:
                        _trace_chain.append(
                            {
                                "handler": _h_name,
                                "priority": _priority,
                                "elapsed_ms": round(_elapsed_0 * 1000, 2),
                                "processed": event.is_processed(),
                            }
                        )
                    if event.is_stopped():
                        break
                    continue

                # 同优先级处理器各自使用独立副本并行执行（顶层条目复制 +
                # 嵌套字典 / 列表逐值深拷贝；message 与 *_raw 仅在源事件含该键时拷贝）
                copies: list[Event] = []
                for _ in active:
                    copy_evt = Event._new_from(event)
                    for key, value in list(copy_evt.items()):
                        if key == "message" or key.endswith("_raw"):
                            continue
                        if isinstance(value, (dict, list)):
                            copy_evt[key] = copy.deepcopy(value)
                    if "message" in copy_evt:
                        copy_evt["message"] = [
                            copy.deepcopy(seg) if isinstance(seg, dict) else seg
                            for seg in copy_evt["message"]
                        ]
                    for raw_key in [k for k in copy_evt if k.endswith("_raw")]:
                        if isinstance(copy_evt[raw_key], (dict, list)):
                            copy_evt[raw_key] = copy.deepcopy(copy_evt[raw_key])
                    copies.append(copy_evt)
                # 合并基线：组执行前原事件的顶层条目；仅副本相对基线的变化合并回原事件
                _merge_baseline: dict[str, Any] = dict(event)
                _multi_t = _time.monotonic()
                await gather_serial(
                    _invoke_handler(h, c) for h, c in zip(active, copies, strict=False)
                )
                _multi_elapsed = _time.monotonic() - _multi_t

                # 记录多处理器链路（并行执行，统一计时）
                for h in active:
                    _h_name = getattr(h["func"], "__qualname__", getattr(h["func"], "__name__", str(h["func"])))
                    if _trace_chain is not None:
                        _trace_chain.append(
                            {
                                "handler": _h_name,
                                "priority": _priority,
                                "elapsed_ms": round(_multi_elapsed * 1000, 2),
                                "processed": False,
                            }
                        )

                # 各副本相对基线的变更（含字段删除）按处理器顺序应用到原事件，同字段后者覆盖前者
                # 同优先级冲突另行检测；_processed / _propagation_stopped 随同一合并循环传播
                _modified_tracker: dict[str, list[dict]] = {}  # field -> [{handler_info}]
                for h_info, copy_evt in zip(active, copies, strict=False):
                    _h_name = getattr(
                        h_info["func"],
                        "__qualname__",
                        getattr(h_info["func"], "__name__", str(h_info["func"])),
                    )
                    _h_owner = h_info.get("owner", "<unknown>")
                    for key, value in copy_evt.items():
                        if key not in _merge_baseline or value != _merge_baseline[key]:
                            event[key] = value
                            _modified_tracker.setdefault(key, []).append(
                                {
                                    "handler": _h_name,
                                    "owner": _h_owner,
                                }
                            )
                    for key in _merge_baseline:
                        if key not in copy_evt:
                            event.pop(key, None)
                            _modified_tracker.setdefault(key, []).append(
                                {
                                    "handler": _h_name,
                                    "owner": _h_owner,
                                }
                            )

                # 冲突告警：同一 field 被多个同优先级 handler 修改
                for field, mods in _modified_tracker.items():
                    if len(mods) > 1:
                        for i in range(len(mods) - 1):
                            _a, _b = mods[i], mods[i + 1]
                            logger.warning(
                                i18n.t(
                                    "core.event.same_priority_conflict",
                                    field=field,
                                    handler_a=_a["handler"],
                                    owner_a=_a["owner"],
                                    handler_b=_b["handler"],
                                    owner_b=_b["owner"],
                                    priority=_priority,
                                )
                            )

                if event.is_stopped():
                    break

            # 输出事件链路追踪日志
            if _trace_chain:
                _total = _time.monotonic() - _trace_start
                _chain_str = " → ".join(
                    f"{c['handler']}({c['elapsed_ms']}ms)" + ("[short-circuit]" if c["processed"] else "")
                    for c in _trace_chain
                )
                logger.trace(
                    i18n.t(
                        "core.event.trace_chain",
                        event_type=self.event_type,
                        platform=event.get("platform", "?"),
                        detail_type=event.get("detail_type", "?"),
                        chain=_chain_str,
                        total=f"{_total * 1000:.2f}",
                    )
                )

    @staticmethod
    def _is_scope_allowed(
        handler_info: dict,
        platform: str,
        bot_id: str,
        session_id: str,
        bot_id_alias: str = "",
    ) -> bool:
        """
        {!--< internal-use >!--}
        判断处理器是否通过模块作用域检查

        框架级处理器（``scope_exempt`` 或 owner 为空）始终放行；
        模块级处理器按 owner 与当前事件所属平台/Bot/会话判定。
        ``bot_id_alias``（旧口径账户名）仅在 Bot 级主键未命中时回退生效。

        :param handler_info: 处理器信息字典
        :param platform: 事件平台名称
        :param bot_id: 事件 Bot 标识（可能为空字符串）
        :param session_id: 事件会话标识（群 / 频道 / 私聊，可能为空字符串）
        :param bot_id_alias: Bot 级别名键（可能为空字符串）
        :return: 是否允许执行
        """
        if handler_info.get("scope_exempt"):
            return True
        owner = handler_info.get("owner")
        if not owner:
            return True
        from ..scope import scope

        return scope.is_allowed(
            platform,
            bot_id or None,
            owner,
            session_id or None,
            bot_id_alias=bot_id_alias or None,
        )

    def _is_scope_handler_ok(self, handler_info: dict, event) -> bool:
        """
        {!--< internal-use >!--}
        判断处理器是否通过事件覆写过滤（event.overrides.<本事件类型>.<module>）

        框架级处理器（scope_exempt 或 owner 为空）始终放行；
        模块级处理器按其 owner 在**所属事件类型**的覆写节中的
        detail_types / pattern / regex 条件过滤（与代码内条件 AND，需同时满足）。

        :param handler_info: 处理器信息字典
        :param event: 事件对象
        :return: 是否允许执行
        """
        if handler_info.get("scope_exempt"):
            return True
        owner = handler_info.get("owner")
        if not owner:
            return True
        from . import overrides

        condition = overrides.condition_for(self.event_type, owner)
        if condition is None:
            return True
        return condition(event)

    def _clear_handlers(self):
        """
        {!--< internal-use >!--}
        清除所有已注册的事件处理器，并断开与适配器事件总线的连接

        断开连接后，下次调用 register() 时会自动重新挂载 _process_event 到适配器总线，
        以适配 shutdown/restart 等场景下适配器总线被清空的情况。

        :return: 被清除的处理器数量
        """
        count = len(self.handlers)
        self.handlers.clear()
        self._handler_map.clear()
        self._linked_to_adapter_bus = False
        return count
