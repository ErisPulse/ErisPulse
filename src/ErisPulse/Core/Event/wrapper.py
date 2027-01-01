"""
ErisPulse 事件包装类

提供便捷的事件访问方法

{!--< tips >!--}
1. 继承自dict，完全兼容字典访问
2. 提供便捷方法简化事件处理
3. 支持点式访问 event.platform
4. 支持适配器通过 register_event_mixin / register_event_method 注册平台专有方法
5. 建议在处理器参数中使用类型注解以获得 IDE 自动补全: async def handler(event: Event)
{!--< /tips >!--}
"""

import asyncio
import hashlib
import inspect
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, TypedDict

from ...runtime.context import (
    capture_context,
    current_correlation_id,
    current_owner,
    current_serial_turn,
    current_trace_id,
    handler_waits,
    restore_context,
)
from ...runtime.frame_config import get_file_value
from ...runtime.tasks import await_with_timeout
from ..adapter import adapter
from ..Bases.errors import AggregateTimeoutError
from ..constants import (
    CONFIRM_NO_WORDS,
    CONFIRM_YES_WORDS,
    DEFAULT_AGGREGATE_TIMEOUT_SECS,
    DEFAULT_FILE_INBOUND_PIN,
    DEFAULT_MAX_RETRIES,
    DEFAULT_SEND_METHOD,
    DEFAULT_WAIT_TIMEOUT_SECS,
    DETAIL_TYPE_FRIEND,
    DETAIL_TYPE_FRIEND_DECREASE,
    DETAIL_TYPE_FRIEND_INCREASE,
    DETAIL_TYPE_GROUP,
    DETAIL_TYPE_GROUP_MEMBER_DECREASE,
    DETAIL_TYPE_GROUP_MEMBER_INCREASE,
    DETAIL_TYPE_PRIVATE,
    EVENT_MEDIA_SEGMENT_TYPES,
    EVENT_TYPE_MESSAGE,
    EVENT_TYPE_META,
    EVENT_TYPE_NOTICE,
    EVENT_TYPE_REQUEST,
    FILE_ID_PREFIX,
    TEXT_METHOD_INDICATORS,
)
from ..file import file as file_manager
from ..i18n import i18n
from ..logger import logger
from .aggregation import aggregation

# Conversation 对话原语 / 消息事务 / 检查点 GC 已拆分至独立模块，
# 此处 re-export 保持既有导入路径不变
from .conversation import (  # re-export：拆分自本模块，保持既有导入路径不变
    Conversation,
    _conversation_resume_handlers,  # noqa: F401 （tests 直接从 wrapper 引用）
    _MessageTx,
    _rollback_receipts,  # noqa: F401 （tests 直接从 wrapper 引用）
)
from .interaction import interaction
from .serial import parked_wait
from .session_type import (
    get_send_type_and_target_id,
)


class EventData(TypedDict, total=False):
    """
    OneBot12 标准事件数据结构

    {!--< tips >!--}
    所有字段均为可选（total=False），实际字段取决于事件类型。
    详见 docs/zh-CN/standards/event-conversion.md（适配器标准化转换规范）
    {!--< /tips >!--}

    :ivar id: str 事件唯一标识符
    :ivar time: int Unix时间戳（秒级）
    :ivar type: str 事件类型（message/notice/request/meta）
    :ivar detail_type: str 事件详细类型（详见会话类型标准）
    :ivar sub_type: str 子类型
    :ivar platform: str 平台名称
    :ivar self: dict 机器人信息（含 platform, user_id）
    :ivar message_id: str 消息ID
    :ivar message: list 消息段数组
    :ivar alt_message: str 纯文本消息
    :ivar user_id: str 用户ID
    :ivar user_nickname: str 用户昵称
    :ivar group_id: str 群组ID
    :ivar guild_id: str 频道ID
    :ivar channel_id: str 子频道ID
    :ivar thread_id: str 主题ID
    :ivar operator_id: str 操作者ID
    :ivar comment: str 请求附言
    :ivar request_id: str 请求标识符
    """
    id: str
    time: int
    type: str
    detail_type: str
    sub_type: str
    platform: str
    self: dict
    message_id: str
    message: list
    alt_message: str
    user_id: str
    user_nickname: str
    group_id: str
    guild_id: str
    channel_id: str
    thread_id: str
    operator_id: str
    comment: str
    request_id: str


# ==================== 平台事件方法注册系统 ====================

# 注册表: {platform: {method_name: callable}}
# platform 为 "*" 时表示跨所有平台生效（通配符）
_platform_event_methods: dict[str, dict[str, Callable]] = {}

# owner 归属索引: {owner: {(platform, method_name)}}——注册发生在模块 owner
# 上下文（如模块 on_load）内时记录，模块卸载时按 owner 注销（作用域清理）
_event_method_owners: dict[str, "set[tuple[str, str]]"] = {}


def _record_event_method_owner(platform: str, name: str) -> None:
    """{!--< internal-use >!--} 记录事件方法注入的 owner 归属（非 owner 上下文不记录）"""
    try:
        from ...runtime.context import registration_owner

        owner = registration_owner(via_framework=1)
    except Exception:
        return
    if owner:
        _event_method_owners.setdefault(owner, set()).add((platform, name))


def _shadow_registration_blocked(what: str) -> bool:
    """
    {!--< internal-use >!--}
    当前注册上下文是否属于影子 owner：影子的平台事件方法注入不生效

    影子模块的 ``on_load`` 内调用 :func:`register_event_method` /
    :func:`register_event_mixin` 时，方法不进入平台注册表（否则真实事件上
    会出现来自未转正代码的方法），仅记 trace 日志。

    :param what: 被拒绝的注入描述（方法名或 mixin 类名），用于日志
    :return: 当前上下文为影子 owner 时 True
    """
    try:
        from ...runtime.context import current_owner
        from ..ownership import ownership

        if ownership.is_shadow(current_owner.get()):
            logger.trace(f"shadow event method injection skipped (not registered): {what}")
            return True
    except Exception:
        return False
    return False


def register_event_mixin(platform: str, mixin_cls: type) -> int:
    """
    注册一个类的所有公开方法到指定平台

    适配器可以创建一个 Mixin 类集中定义平台专有方法，
    然后通过此函数一次性注册。

    注册的方法会通过 Event.__getattribute__ 优先于内置方法生效，
    因此可以覆写 confirm / choose / collect / wait_reply 等内置交互式方法。

    :param platform: 平台名称（需与适配器注册名一致），传 "*" 表示对所有平台生效
    :param mixin_cls: 包含平台方法的类
    :return: 成功注册的方法数量

    :example:
    >>> class EmailEventMixin:
    ...     def get_subject(self):
    ...         return self.get("email_raw", {}).get("subject", "")
    ...     def get_from(self):
    ...         return self.get("email_raw", {}).get("from", "")
    >>> register_event_mixin("email", EmailEventMixin)
    2
    """
    if _shadow_registration_blocked(f"mixin {mixin_cls.__name__!r} -> {platform!r}"):
        return 0
    if platform not in _platform_event_methods:
        _platform_event_methods[platform] = {}

    registered = 0

    _DICT_BUILTINS = frozenset(
        ("get", "keys", "values", "items", "update", "pop", "popitem", "setdefault", "clear", "copy")
    )
    for name, func in inspect.getmembers(mixin_cls, predicate=inspect.isfunction):
        if name.startswith("_"):
            continue
        if name in _DICT_BUILTINS:
            # Event 继承自 dict：mixin 覆盖 dict 内建名会静默破坏整个字典接口
            logger.warning(
                i18n.t("core.event.mixin_builtin_conflict", platform=platform, method=name)
            )
        _platform_event_methods[platform][name] = func
        _record_event_method_owner(platform, name)
        registered += 1

    logger.trace(i18n.t("core.event.registered_extensions", platform=platform, count=registered))
    return registered


def register_event_method(platform: str):
    """
    装饰器：注册单个方法到指定平台

    适合少量方法或动态注册的场景。

    注册的方法会通过 Event.__getattribute__ 优先于内置方法生效，
    因此可以覆写 confirm / choose / collect / wait_reply 等内置交互式方法。

    :param platform: 平台名称（需与适配器注册名一致），传 "*" 表示对所有平台生效

    :example:
    >>> @register_event_method("email")
    ... def get_subject(self):
    ...     return self.get("email_raw", {}).get("subject", "")
    >>>
    >>> # 跨平台通配符
    >>> @register_event_method("*")
    ... def ai_chat(self, prompt):
    ...     return await self.reply(f"AI: {prompt}")
    """

    def decorator(func: Callable) -> Callable:
        if _shadow_registration_blocked(f"method {func.__name__!r} -> {platform!r}"):
            return func
        if platform not in _platform_event_methods:
            _platform_event_methods[platform] = {}

        name = func.__name__

        if name.startswith("_"):
            return func

        _platform_event_methods[platform][name] = func
        _record_event_method_owner(platform, name)
        logger.trace(i18n.t("core.event.registered_extension", platform=platform, name=name))
        return func

    return decorator


def unregister_event_method(platform: str, name: str) -> bool:
    """
    注销指定平台的单个扩展方法

    :param platform: 平台名称
    :param name: 方法名
    :return: 是否成功注销
    """
    if (
        platform in _platform_event_methods
        and name in _platform_event_methods[platform]
    ):
        del _platform_event_methods[platform][name]
        return True
    return False


def unregister_platform_event_methods(platform: str) -> int:
    """
    注销指定平台的全部扩展方法

    适配器关闭时应调用此方法清理注册的方法。

    :param platform: 平台名称
    :return: 被注销的方法数量
    """
    if platform in _platform_event_methods:
        count = len(_platform_event_methods[platform])
        del _platform_event_methods[platform]
        for owner_entries in _event_method_owners.values():
            for entry in [
                entry for entry in owner_entries if entry[0] == platform
            ]:
                owner_entries.discard(entry)
        logger.trace(i18n.t("core.event.unregistered_extensions", platform=platform, count=count))
        return count
    return 0


def unregister_event_methods_by_owner(owner: str) -> int:
    """
    注销指定 owner（模块）注册的全部平台事件方法

    模块在加载上下文（on_load）内通过 :func:`register_event_method` /
    :func:`register_event_mixin` 注入的方法，由框架在模块卸载时自动调用
    本方法清理（作用域清理）——避免旧闭包持有已卸载模块实例造成泄漏。

    :param owner: owner 名（模块名）
    :return: 被注销的方法数量
    """
    entries = _event_method_owners.pop(owner, None)
    if not entries:
        return 0
    removed = 0
    for platform, name in sorted(entries):
        if unregister_event_method(platform, name):
            removed += 1
    return removed


def get_platform_event_methods(platform: str) -> list[str]:
    """
    查询指定平台已注册的扩展方法名列表

    :param platform: 平台名称
    :return: 方法名列表
    """
    if platform in _platform_event_methods:
        return list(_platform_event_methods[platform].keys())
    return []


# ==================== 内置交互式方法实现 ====================


async def _builtin_wait_reply(
    event: "Event",
    prompt: str | None = None,
    timeout: float = DEFAULT_WAIT_TIMEOUT_SECS,
    callback: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
    validator: Callable[[dict[str, Any]], bool] | None = None,
    method: str = DEFAULT_SEND_METHOD,
    pattern: str | None = None,
    regex: str | None = None,
    cmdpass: bool | None = None,
    session: bool = False,
) -> Optional["Event"]:
    """
    内置 wait_reply 实现

    供覆写函数调用以复用内置等待逻辑。

    :param pattern: glob 通配符，回复文本不匹配时继续等待（超时返回 None）
    :param regex: 正则表达式，回复文本不匹配时继续等待（与 pattern 同时给定时须都匹配）
    :param cmdpass: 是否跳过命令匹配的三态（None=跟随全局配置，默认不跳过——
        等待期间命中已注册命令的消息放行给命令分发器执行；True=跳过命令匹配，
        等待期间消息一律作为回复消费）
    """
    from .command import command as command_handler

    result = await command_handler.wait_reply(
        event=event._event_data if isinstance(event, Event) else event,
        prompt=prompt,
        timeout=timeout,
        callback=callback,
        validator=validator,
        method=method,
        pattern=pattern,
        regex=regex,
        cmdpass=cmdpass,
        session=session,
    )

    if result:
        return Event(result)
    return None


async def _builtin_confirm(
    event: "Event",
    prompt: str | None = None,
    timeout: float = DEFAULT_WAIT_TIMEOUT_SECS,
    yes_words: set[str] | frozenset[str] | None = None,
    no_words: set[str] | frozenset[str] | None = None,
    method: str = DEFAULT_SEND_METHOD,
    hint: bool = False,
    *,
    session: bool = False,
    cmdpass: bool | None = None,
) -> bool | None:
    """
    内置 confirm 实现

    供覆写函数调用以复用内置确认逻辑。
    """
    _yes = frozenset(w.lower() for w in (yes_words or CONFIRM_YES_WORDS))
    _no = frozenset(w.lower() for w in (no_words or CONFIRM_NO_WORDS))
    _all = _yes | _no

    def validator(event_dict: dict[str, Any]) -> bool:
        from ..text_match import extract_text

        text = extract_text(event_dict).strip().lower()
        return text in _all

    actual_prompt = prompt
    if hint and prompt:
        from ..constants import CONFIRM_HINT_WORDS

        lang = i18n.get_language() or "zh-CN"
        yes_word, no_word = CONFIRM_HINT_WORDS.get(lang, CONFIRM_HINT_WORDS["en"])
        actual_prompt = i18n.t(
            "core.event.confirm_hint",
            prompt=prompt,
            yes=yes_word,
            no=no_word,
            default=f"{prompt} ({yes_word}/{no_word})",
        )

    result = await _builtin_wait_reply(
        event,
        prompt=actual_prompt,
        timeout=timeout,
        validator=validator,
        method=method,
        session=session,
        cmdpass=cmdpass,
    )

    if result is None:
        return None

    from ..text_match import extract_text

    text = extract_text(result).strip().lower()
    return text in _yes


def _format_options(
    options: list[str],
    fmt: str | Callable[[list[str]], str],
    method: str = DEFAULT_SEND_METHOD,
) -> str:
    """
    格式化选项列表为文本

    :param options: 选项列表
    :param fmt: 格式类型，支持 "auto"（根据 method 自动选择）、"list"、"inline"、"md"、"html" 或自定义函数
    :param method: 发送方法名，fmt="auto" 时用于推断合适的格式
    :return: 格式化后的选项文本
    """
    if callable(fmt):
        return fmt(options)

    # auto：根据 method 选择内置样式
    if fmt == "auto":
        method_lower = method.lower()
        if "md" in method_lower or "markdown" in method_lower:
            fmt = "md"
        elif "html" in method_lower or "h5" in method_lower:
            fmt = "html"
        else:
            fmt = "list"

    if fmt == "inline":
        return " | ".join(f"{i + 1}.{opt}" for i, opt in enumerate(options))
    if fmt == "md":
        # Markdown 无序列表样式
        return "\n".join(f"- {i + 1}. {opt}" for i, opt in enumerate(options))
    if fmt == "html":
        # Html 无序列表 + 手动编号（<ol> 在不同渲染器可能显示为罗马数字/字母）
        items = "".join(f"<li>{i + 1}. {opt}</li>" for i, opt in enumerate(options))
        return f"<ul>{items}</ul>"
    # 默认 "list"
    return "\n".join(f"{i + 1}. {opt}" for i, opt in enumerate(options))


def _merge_prompt_options(
    prompt: str,
    options_text: str,
    placeholder: str = "{options}",
) -> str:
    """
    将选项文本合并到提示消息中

    如果 prompt 包含占位符（默认 ``{options}``），则替换占位符；
    否则将选项追加到 prompt 末尾（用换行分隔）。

    :param prompt: 提示消息（可能包含占位符）
    :param options_text: 已格式化的选项文本
    :param placeholder: 占位符标记，prompt 中出现该标记的位置将被替换为选项文本
    :return: 合并后的完整提示消息
    """
    if placeholder and placeholder in prompt:
        return prompt.replace(placeholder, options_text)
    return f"{prompt}\n{options_text}" if prompt else options_text

def _is_text_method(method: str) -> bool:
    """
    判断发送方法是否为文本类（内容可拼接选项文本）

    通过大小写不敏感的子串匹配：方法名包含 text/md/markdown/html/h5 即视为文本类。
    设计原则是“只要不是明确的富媒体就合并”，减少拆分消息的情况。

    :param method: 发送方法名
    :return: True 表示该方法是文本类，选项可直接拼接到末尾
    """
    method_lower = method.lower()
    return any(ind in method_lower for ind in TEXT_METHOD_INDICATORS)


async def _builtin_choose(
    event: "Event",
    prompt: str,
    options: list[str],
    timeout: float = DEFAULT_WAIT_TIMEOUT_SECS,
    method: str = DEFAULT_SEND_METHOD,
    options_format: str | Callable[[list[str]], str] = "auto",
    merge_prompt: bool = False,
    placeholder: str = "{options}",
    *,
    session: bool = False,
    cmdpass: bool | None = None,
) -> int | None:
    """
    内置 choose 实现

    供覆写函数调用以复用内置选择逻辑。

    发送行为取决于 method 和 merge_prompt：
    - 文本类方法 (Text/Markdown/md/Html/h5 等): 选项默认拼接到 prompt 末尾，一条消息发送
    - 非文本方法 (Image/Voice 等) + merge_prompt=False: 先发富媒体 prompt，再发 Text 选项
    - 任意方法 + merge_prompt=True: 强制合并为一条消息发送（用用户指定的 method）
    - prompt 含占位符（默认 ``{options}``，可通过 placeholder 自定义）时，替换该位置；否则追加到末尾
    - options_format="auto" 时根据 method 自动选择内置样式（Markdown→无序列表，Html→有序列表）
    """
    if not options:
        raise ValueError(i18n.t("core.event.option_list_empty"))

    options_text = _format_options(options, options_format, method)

    index_map = {str(i + 1): i for i in range(len(options))}
    lower_text_map = {opt.lower(): i for i, opt in enumerate(options)}
    valid_inputs = set(index_map.keys()) | set(lower_text_map.keys())

    def validator(event_dict: dict[str, Any]) -> bool:
        from ..text_match import extract_text

        text = extract_text(event_dict).strip().lower()
        return text in valid_inputs

    if _is_text_method(method) or merge_prompt:
        # 文本类方法 或 强制合并：选项拼入 prompt，用用户指定的 method 一条消息发送
        full_prompt = _merge_prompt_options(prompt, options_text, placeholder) if prompt else options_text
        result = await _builtin_wait_reply(
            event,
            prompt=full_prompt,
            timeout=timeout,
            validator=validator,
            method=method,
            session=session,
            cmdpass=cmdpass,
        )
    else:
        # 非文本方法：先发 prompt（用用户的 method），再发选项（用 Text）
        if prompt:
            await event.reply(prompt, method=method)
        result = await _builtin_wait_reply(
            event,
            prompt=options_text,
            timeout=timeout,
            validator=validator,
            method=DEFAULT_SEND_METHOD,
            session=session,
            cmdpass=cmdpass,
        )

    if result is None:
        return None

    from ..text_match import extract_text

    text = extract_text(result).strip().lower()
    if text in index_map:
        return index_map[text]
    if text in lower_text_map:
        return lower_text_map[text]
    return None


async def _builtin_collect(
    event: "Event",
    fields: list[dict[str, Any]],
    timeout_per_field: float = 60.0,
    *,
    session: bool = False,
    cmdpass: bool | None = None,
) -> dict[str, str] | None:
    """
    内置 collect 实现

    供覆写函数调用以复用内置收集逻辑。
    每个 field 支持 `method` / `session` / `cmdpass` 键覆盖整体设置。
    """
    if not fields:
        return {}

    result = {}

    for field in fields:
        key = field.get("key")
        if not key:
            from ..logger import logger as _logger

            _logger.warning(i18n.t("core.event.collect_field_missing_key", field=field))
            continue

        prompt = field.get("prompt", i18n.t("core.event.collect_default_prompt", key=key))
        validator = field.get("validator")
        retry_prompt = field.get("retry_prompt", i18n.t("core.event.collect_invalid_retry"))
        max_retries = field.get("max_retries", DEFAULT_MAX_RETRIES)
        method = field.get("method", DEFAULT_SEND_METHOD)
        options = field.get("options")
        options_format = field.get("options_format", "auto")
        merge_prompt = field.get("merge_prompt", False)
        placeholder = field.get("placeholder", "{options}")
        field_session = field.get("session", session)
        field_cmdpass = field.get("cmdpass", cmdpass)

        if options:
            reply = await _builtin_choose(
                event,
                prompt=prompt,
                options=options,
                timeout=timeout_per_field,
                method=method,
                options_format=options_format,
                merge_prompt=merge_prompt,
                placeholder=placeholder,
                session=field_session,
                cmdpass=field_cmdpass,
            )
            if reply is None:
                return None
            result[key] = options[reply]
            continue

        reply = await _builtin_wait_reply(
            event,
            prompt=prompt,
            timeout=timeout_per_field,
            method=method,
            session=field_session,
            cmdpass=field_cmdpass,
        )

        if reply is None:
            return None

        if validator:
            retries = 0
            while not validator(reply):
                retries += 1
                if retries >= max_retries:
                    return None
                reply = await _builtin_wait_reply(
                    event,
                    prompt=retry_prompt,
                    timeout=timeout_per_field,
                    method=method,
                    session=field_session,
                    cmdpass=field_cmdpass,
                )
                if reply is None:
                    return None

        from ..text_match import extract_text

        result[key] = extract_text(reply).strip()

    return result


def _normalize_modifier(mod) -> tuple[str, tuple, dict]:
    """
    {!--< internal-use >!--}
    归一化修饰方法定义为 (name, args, kwargs)

    支持以下形式：
    - ``"Name"``                            → ``("Name", (), {})``
    - ``("Name",)``                         → ``("Name", (), {})``
    - ``("Name", arg1, arg2, ...)``         → ``("Name", (arg1, arg2, ...), {})``
    - ``("Name", (arg1, arg2), kwargs_dict)`` → 显式位置参数 + 关键字参数

    :param mod: str|tuple - 修饰方法定义（字符串或元组）
    :return: tuple - ``(方法名, 位置参数元组, 关键字参数字典)``
    """
    if isinstance(mod, str):
        return mod, (), {}
    name = mod[0]
    if len(mod) == 1:
        return name, (), {}
    if len(mod) == 3 and isinstance(mod[2], dict):
        args = mod[1] if isinstance(mod[1], (list, tuple)) else (mod[1],)
        return name, tuple(args), mod[2]
    return name, tuple(mod[1:]), {}


if TYPE_CHECKING:
    from .aggregation import AggregateResult


@dataclass
class Expectation:
    """
    等待期望描述（:meth:`Event.expect` 创建，传给 :meth:`Event.select` 做多路等待）

    本身不注册任何等待——仅在 ``select()`` 调用时统一注册，
    任一路命中即返回该路结果，其余自动取消。

    :attribute pattern: glob 文本过滤（``*`` / ``?`` / ``[seq]``）
    :attribute regex: 正则文本过滤（与 pattern 同时给定时须都匹配）
    :attribute validator: 回复校验函数（接收 Event，返回 bool）
    :attribute user: 限定回复者 user_id（None 不限定）
    :attribute session: 会话级等待（同会话任何人可命中，忽略 user）
    """

    pattern: str | None = None
    regex: str | None = None
    validator: Any = None
    user: str | None = None
    session: bool = False


class Event(dict):
    """
    事件包装类

    提供便捷的事件访问方法

    {!--< tips >!--}
    所有方法都是可选的，不影响原有字典访问方式
    {!--< /tips >!--}
    """

    def __init__(self, event_data: dict[str, Any]):
        """
        初始化事件包装器

        ``ErisPulse.file.inbound_pin = true`` 且存在运行中事件循环时，
        构造阶段即调度入站媒体预取后台任务（见 :meth:`_schedule_file_prefetch`）。

        :param event_data: 原始事件数据
        """
        super().__init__(event_data)
        self._event_data = event_data
        self._init_wrapper_state()
        self._schedule_file_prefetch()

    def _init_wrapper_state(self) -> None:
        """{!--< internal-use >!--} 初始化事件包装器的附件解析缓存字段"""
        self._file_records: list[dict[str, Any]] | None = None
        self._file_prefetch: asyncio.Task | None = None
        self._file_retry_done = False
        self._file_lock: asyncio.Lock | None = None

    @classmethod
    def _new_from(cls, source: dict[str, Any]) -> "Event":
        """
        {!--< internal-use >!--}
        由既有字典一次性构造事件副本（同优先级并行分发专用）

        直接以 ``dict.update`` 把源事件顶层条目复制进新实例，省去
        ``dict(source)`` 之后再经 ``__init__`` 的第二次整字典拷贝。

        :param source: 源事件数据
        :return: 顶层条目与源事件一致的新 Event 实例
        """
        instance = cls.__new__(cls)
        dict.__init__(instance)
        dict.update(instance, source)
        instance._event_data = instance
        instance._init_wrapper_state()
        instance._schedule_file_prefetch()
        return instance

    # ==================== 核心必填字段方法 ====================

    def get_id(self) -> str:
        """
        获取事件ID

        :return: 事件ID
        """
        return self.get("id", "")

    def get_time(self) -> int:
        """
        获取事件时间戳

        :return: Unix时间戳（秒级）
        """
        return self.get("time", 0)

    def get_datetime(self) -> datetime | None:
        """
        事件时间戳转为带时区的 datetime（UTC）

        :return: 对应 ``time`` 字段的 UTC datetime；时间戳缺失或非法时为 None

        :example:
        >>> event.get_datetime().astimezone()  # 转本地时区后展示
        """
        raw = self.get("time")
        if raw is None:
            return None
        try:
            return datetime.fromtimestamp(float(raw), tz=UTC)
        except (TypeError, ValueError, OSError, OverflowError):
            return None

    def get_type(self) -> str:
        """
        获取事件类型

        :return: 事件类型（message/notice/request/meta等）
        """
        return self.get("type", "")

    def get_detail_type(self) -> str:
        """
        获取事件详细类型

        :return: 事件详细类型（private/group/friend等）
        """
        return self.get("detail_type", "")

    def get_platform(self) -> str:
        """
        获取平台名称

        :return: 平台名称
        """
        return self.get("platform", "")

    # ==================== 机器人信息方法 ====================

    def get_self_platform(self) -> str:
        """
        获取机器人平台

        :return: 机器人平台名称
        """
        return (self.get("self") or {}).get("platform", "")

    def get_self_user_id(self) -> str:
        """
        获取机器人用户ID

        :return: 机器人用户ID
        """
        return (self.get("self") or {}).get("user_id", "")

    def get_self_bot_id(self) -> str:
        """
        获取入站 Bot 标识（作用域 / 身份 / 记录口径）

        优先返回 ``self.user_id``（平台 Bot 用户 ID，OneBot12 基线），
        ``self.account_id`` 仅在 ``user_id`` 缺失时回退（动态账户尚未取得
        平台 ID 前的账户名代位）。作用域绑定、身份准入、命令治理键、会话
        检查点与记录归因统一使用本口径，与管理面按 Bot 用户 ID 写入的绑定
        键一致。

        口径边界：入站判定用本方法；出站账户绑定（``Using`` / ``Api`` /
        ``get_file``）用 :meth:`get_self_account_id`（account_id 优先）。

        :return: 入站 Bot 标识

        :example:
        >>> event = Event({"self": {"user_id": "10001", "account_id": "main"}})
        >>> event.get_self_bot_id()
        '10001'
        >>> event.get_self_account_id()
        'main'
        """
        self_info = self.get("self") or {}
        return self_info.get("user_id", "") or self_info.get("account_id", "")

    def get_self_account_id(self) -> str:
        """
        获取机器人账户标识（多Bot模式，出站路由口径）

        优先返回 account_id（ErisPulse 扩展，动态账户未获取 user_id 前的
        账户名代位），若不存在则回退到 user_id（OneBot12 基线标准）。
        出站账户绑定（``Using`` / ``Api`` / ``get_file`` /
        ``current_event_account``）据此解析账户。

        口径边界：出站路由用本方法；入站判定（作用域 / 身份 / 自消息忽略 /
        记录）用 :meth:`get_self_bot_id`（user_id 优先）。

        :return: 机器人账户标识
        """
        self_info = (self.get("self") or {})
        return self_info.get("account_id", "") or self_info.get("user_id", "")

    def get_self_info(self) -> dict[str, Any]:
        """
        获取机器人完整信息

        :return: 机器人信息字典
        """
        return (self.get("self") or {})

    # ==================== 消息事件专用方法 ====================

    def get_message(self) -> list[dict[str, Any]]:
        """
        获取消息段数组

        :return: 消息段数组
        """
        return self.get("message", [])

    def get_alt_message(self) -> str:
        """
        获取消息备用文本

        :return: 消息备用文本
        """
        return self.get("alt_message", "")

    def get_text(self) -> str:
        """
        获取纯文本内容

        alt_message 优先（适配器提供的备用文本）；未提供时回退为消息段
        中全部 text 段的顺序拼接——适配器只填 message 段时不再静默返回空串。

        :return: 纯文本内容
        """
        alt = self.get_alt_message()
        if alt:
            return alt
        from ..text_match import extract_text

        return extract_text(self)

    def get_message_text(self) -> str:
        """
        获取纯文本内容（别名，回退口径同 :meth:`get_text`）

        :return: 纯文本内容
        """
        return self.get_text()

    # ==================== 事件附件直取 ====================

    @property
    def files(self) -> list[dict[str, Any]]:
        """
        当前事件 message 顶层媒体段的原始引用列表

        收集 image / audio / video / file 四类媒体段（类型集合见
        ``Core/constants.py`` 的 ``EVENT_MEDIA_SEGMENT_TYPES``）。
        不解析、不产生任何 I/O；元素为事件消息段字典本身。

        :return: 媒体段字典列表（无媒体段时为空列表）
        """
        return [
            seg
            for seg in self.get_message()
            if isinstance(seg, dict) and seg.get("type") in EVENT_MEDIA_SEGMENT_TYPES
        ]

    async def get_files(self, type: str = "data") -> list[dict[str, Any]]:
        """
        解析当前事件的全部媒体段并返回附件项列表

        每段解析为框架 ``ep:`` 资源（内容寻址存储），解析结果按事件实例缓存，
        重复调用不重复下载。``ErisPulse.file.inbound_pin = true`` 时事件构造
        即后台预取，本方法优先复用预取结果；预取失败的段在首次消费时按需
        重试一次。

        逐段来源解析：
        1. ``data.file_id`` 为 ``ep:`` 前缀 → 框架文件后端（``sdk.file``）解析
        2. ``data.file_id`` 为平台 id → 本事件适配器 ``adapter.Api.get_file``
           （失败时回退段内自带的 http(s) 源 URL；仍失败该项标 ``error``，不抛出）
        3. ``data.file`` 为 bytes → 直接存储
        4. ``data.file`` 为本地路径 → 读取后存储
        5. ``data.file`` 为 URL → 经框架 HTTP 客户端下载后存储

        :param type: 返回载荷（``data`` = 字节内容 / ``path`` = 本地路径 /
            ``url`` = 平台源 URL / ``ref`` = 仅 id 与元数据，默认 ``data``）
        :return: 附件项列表。每项恒含 ``segment_type`` / ``name`` / ``file_id``
            （``ep:`` 规范 id）/ ``source_file_id``（平台原始 id，可空）/
            ``sha256`` / ``size``，按 ``type`` 附 ``data`` / ``path`` / ``url``
            之一；无平台源 URL 或解析失败的项以 ``error``（str）留痕，不影响
            其余项
        :raises ValueError: ``type`` 不在 ``data`` / ``path`` / ``url`` / ``ref`` 内时

        :example:
        >>> files = await event.get_files()             # 全部附件的字节内容
        >>> paths = await event.get_files(type="path")  # 全部附件落盘为本地路径
        """
        if type not in ("data", "path", "url", "ref"):
            raise ValueError(f"unsupported get_files type: {type!r}")
        records = await self._get_file_records()
        return [await self._project_file_record(record, type) for record in records]

    async def get_file(self, type: str = "data") -> dict[str, Any] | None:
        """
        直取当前事件的首个附件

        等价于 ``(await self.get_files(type))[0]``，与 :meth:`get_files`
        共享同一份解析缓存与预取结果。

        :param type: 返回载荷（同 :meth:`get_files`）
        :return: 首个附件项；事件无媒体段时 None
        :raises ValueError: ``type`` 不在 ``data`` / ``path`` / ``url`` / ``ref`` 内时

        :example:
        >>> first = await event.get_file()          # 首个附件（无附件时 None）
        >>> url = await event.get_file(type="url")  # 首个附件的平台源 URL
        """
        files = await self.get_files(type)
        return files[0] if files else None

    def _schedule_file_prefetch(self) -> None:
        """{!--< internal-use >!--} 入站预取开关开启且存在运行中事件循环时调度后台预取"""
        if not self.files:
            return
        if not get_file_value("inbound_pin", DEFAULT_FILE_INBOUND_PIN):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._file_prefetch = loop.create_task(self._prefetch_files())

    async def _prefetch_files(self) -> None:
        """{!--< internal-use >!--} 后台解析全部媒体段并写入缓存（失败 warning 留痕）"""
        try:
            self._file_records = await self._resolve_file_segments(self.files)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"inbound media prefetch failed: {e!r}")

    async def _get_file_records(self) -> list[dict[str, Any]]:
        """{!--< internal-use >!--} 取解析缓存：复用预取 Future，失败段按需重试一次"""
        if self._file_records is not None and self._file_retry_done:
            return self._file_records
        if self._file_lock is None:
            self._file_lock = asyncio.Lock()
        async with self._file_lock:
            if self._file_records is None:
                if self._file_prefetch is not None:
                    try:
                        await self._file_prefetch
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        logger.warning(f"inbound media prefetch failed: {e!r}")
                if self._file_records is None:
                    self._file_records = await self._resolve_file_segments(self.files)
                    self._file_retry_done = True
            if not self._file_retry_done:
                self._file_retry_done = True
                if any("error" in record for record in self._file_records):
                    self._file_records = await self._resolve_file_segments(
                        self.files, previous=self._file_records
                    )
        records = self._file_records
        return records if records is not None else []

    async def _resolve_file_segments(
        self,
        segments: list[dict[str, Any]],
        previous: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """{!--< internal-use >!--} 逐段解析（``previous`` 中解析成功的段直接复用）"""
        records: list[dict[str, Any]] = []
        for index, segment in enumerate(segments):
            if previous is not None and index < len(previous) and "error" not in previous[index]:
                records.append(previous[index])
                continue
            records.append(await self._resolve_file_segment(segment))
        return records

    async def _resolve_file_segment(self, segment: dict[str, Any]) -> dict[str, Any]:
        """{!--< internal-use >!--} 解析单个媒体段为 ``ep:`` 资源记录（失败写入 error，不抛出）"""
        seg_type = str(segment.get("type", ""))
        raw_data = segment.get("data")
        data = raw_data if isinstance(raw_data, dict) else {}
        raw_file_id = str(data.get("file_id") or "")
        record: dict[str, Any] = {
            "segment_type": seg_type,
            "name": str(data.get("name") or ""),
            "file_id": "",
            "source_file_id": "" if raw_file_id.startswith(FILE_ID_PREFIX) else raw_file_id,
            "sha256": "",
            "size": 0,
            "url": self._segment_source_url(data),
        }
        try:
            if raw_file_id.startswith(FILE_ID_PREFIX):
                await self._adopt_framework_file(record, raw_file_id)
            elif raw_file_id:
                segment_url = record["url"]
                try:
                    await self._adopt_platform_file(record, raw_file_id)
                except Exception:
                    # 平台 id 解析失败时回退段内自带的 http(s) 源 URL
                    if not segment_url:
                        raise
                    record["url"] = segment_url
                    await self._adopt_segment_source(record, type="url", url=segment_url)
            else:
                payload = data.get("file")
                if isinstance(payload, (bytes, bytearray, memoryview)):
                    await self._adopt_segment_bytes(record, bytes(payload))
                elif isinstance(payload, str) and payload.startswith(("http://", "https://")):
                    record["url"] = payload
                    await self._adopt_segment_source(record, type="url", url=payload)
                elif isinstance(payload, str) and payload:
                    await self._adopt_segment_source(record, type="path", path=payload)
                else:
                    record["error"] = f"segment {seg_type!r} carries neither file_id nor file"
        except Exception as e:
            record["error"] = str(e)
        return record

    @staticmethod
    def _segment_source_url(data: dict[str, Any]) -> str:
        """{!--< internal-use >!--} 取消息段自带的平台源 URL（data.url / data.file）"""
        for key in ("url", "file"):
            value = data.get(key)
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                return value
        return ""

    async def _adopt_framework_file(self, record: dict[str, Any], file_id: str) -> None:
        """{!--< internal-use >!--} ``ep:`` 源经框架文件后端解析名称 / 摘要 / 大小"""
        info = await file_manager.resolve(file_id, "path")
        record["file_id"] = file_id
        record["name"] = str(info.get("name") or record["name"])
        record["sha256"] = str(info.get("sha256") or file_id[len(FILE_ID_PREFIX):])
        record["size"] = Path(str(info["path"])).stat().st_size

    async def _adopt_platform_file(self, record: dict[str, Any], file_id: str) -> None:
        """{!--< internal-use >!--} 平台 id 经本事件适配器 ``Api.get_file`` 解析并存入框架后端"""
        try:
            data = await self._call_adapter_get_file(file_id, "data")
        except Exception as data_error:
            try:
                data = await self._call_adapter_get_file(file_id, "url")
            except Exception:
                raise data_error from None
            url = str(data.get("url") or "")
            if not url:
                raise data_error from None
            record["url"] = url
            await self._adopt_segment_source(
                record, type="url", url=url, name=str(data.get("name") or "")
            )
            return
        payload = data.get("data")
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            raise ValueError("adapter get_file response missing 'data'")
        await self._adopt_segment_bytes(record, bytes(payload), name=str(data.get("name") or ""))

    async def _call_adapter_get_file(self, file_id: str, type: str) -> dict[str, Any]:
        """{!--< internal-use >!--} 调本事件适配器 ``Api.get_file``，非 ok 响应转 ValueError"""
        platform = self.get_platform()
        adapter_instance = getattr(adapter, platform, None) if platform else None
        if adapter_instance is None:
            available = list(adapter._adapters.keys()) if hasattr(adapter, "_adapters") else []
            raise ValueError(
                i18n.t("core.event.adapter_not_found", platform=platform, available=available)
            )
        api = adapter_instance.Api
        bot_id = self.get_self_account_id()
        if bot_id:
            api = api.Using(bot_id)
        response = await api.get_file(file_id, type)
        if not isinstance(response, dict) or response.get("status") != "ok":
            message = response.get("message") if isinstance(response, dict) else None
            retcode = response.get("retcode") if isinstance(response, dict) else None
            raise ValueError(str(message or f"get_file failed (retcode={retcode})"))
        data = response.get("data")
        return data if isinstance(data, dict) else {}

    async def _adopt_segment_bytes(
        self, record: dict[str, Any], content: bytes, name: str | None = None
    ) -> None:
        """{!--< internal-use >!--} 字节内容经 ``sdk.file.store`` 铸 ``ep:`` 资源并回填元数据"""
        final_name = name or record["name"] or record["segment_type"] or "file"
        file_id = await file_manager.store(type="data", name=final_name, data=content)
        record["file_id"] = file_id
        record["name"] = final_name
        record["sha256"] = hashlib.sha256(content).hexdigest()
        record["size"] = len(content)

    async def _adopt_segment_source(
        self,
        record: dict[str, Any],
        *,
        type: str,
        url: str | None = None,
        path: str | None = None,
        name: str | None = None,
    ) -> None:
        """{!--< internal-use >!--} url / path 来源经 ``sdk.file.store`` 落盘并回填元数据"""
        path_name = Path(path).name if type == "path" and path else ""
        final_name = name or record["name"] or path_name or record["segment_type"] or "file"
        file_id = await file_manager.store(type=type, name=final_name, url=url, path=path)
        info = await file_manager.resolve(file_id, "path")
        record["file_id"] = file_id
        record["name"] = str(info.get("name") or final_name)
        record["sha256"] = str(info.get("sha256") or file_id[len(FILE_ID_PREFIX):])
        record["size"] = Path(str(info["path"])).stat().st_size

    async def _platform_source_url(self, record: dict[str, Any]) -> str:
        """{!--< internal-use >!--} 取平台源 URL（消息段自带优先；平台 id 向适配器查询一次）"""
        url = str(record.get("url") or "")
        if url:
            return url
        file_id = str(record.get("source_file_id") or "")
        if not file_id or record.get("_url_queried"):
            return ""
        record["_url_queried"] = True
        try:
            data = await self._call_adapter_get_file(file_id, "url")
        except Exception as e:
            logger.debug(f"platform file url unavailable for {file_id!r}: {e!r}")
            return ""
        value = data.get("url")
        if isinstance(value, str) and value:
            record["url"] = value
            return value
        return ""

    async def _project_file_record(self, record: dict[str, Any], type: str) -> dict[str, Any]:
        """{!--< internal-use >!--} 按载荷类型把解析记录投影为附件项"""
        item: dict[str, Any] = {
            "segment_type": record["segment_type"],
            "name": record["name"],
            "file_id": record["file_id"],
            "source_file_id": record["source_file_id"],
            "sha256": record["sha256"],
            "size": record["size"],
        }
        if record.get("error"):
            item["error"] = str(record["error"])
            return item
        if type == "ref":
            return item
        if type == "url":
            url = await self._platform_source_url(record)
            if url:
                item["url"] = url
            else:
                item["error"] = f"url is not available for {record['segment_type']!r} segment"
            return item
        try:
            info = await file_manager.resolve(record["file_id"], type)
            item[type] = info[type]
            if info.get("sha256"):
                item["sha256"] = str(info["sha256"])
        except Exception as e:
            item["error"] = str(e)
        return item

    def has_mention(self) -> bool:
        """
        是否包含@消息

        :return: 是否包含@消息
        """
        message_segments = self.get_message()
        self_id = self.get_self_user_id()

        for segment in message_segments:
            if not isinstance(segment, dict):
                continue
            if segment.get("type") == "mention":
                data = segment.get("data")
                segment_user_id = data.get("user_id") if isinstance(data, dict) else None
                # 两侧 str() 归一：适配器透传平台原生 int 时不失配
                if (
                    segment_user_id is not None
                    and self_id is not None
                    and str(segment_user_id) == str(self_id)
                ):
                    return True
        return False

    def _scope_service(self):
        """{!--< internal-use >!--} 惰性获取作用域服务（避免模块顶层循环导入）"""
        from ..scope import scope

        return scope

    def get_mentions(self) -> list[str]:
        """
        获取所有被@的用户ID列表

        :return: 被@的用户ID列表
        """
        return self._scope_service().mention_ids_from_event(self)

    def get_leading_mentions(self) -> list[str]:
        """
        获取消息开头（首个非空文本段之前）被@的用户ID列表

        消息开头的 @ 是称呼形态（说给被点名者听）；命令文本开始后出现的 @
        是参数形态，不在本列表内。

        :return: 前导被@的用户ID列表
        """
        return self._scope_service().leading_mention_ids_from_event(self)

    def get_user_id(self) -> str:
        """
        获取发送者ID

        :return: 发送者用户ID
        """
        return self.get("user_id", "")

    def is_master(self) -> bool:
        """
        检查事件发送者是否为框架主人

        基于 ``ErisPulse.master.users`` 配置和运行时添加的主人列表判断。

        :return: 是否为框架主人

        :example:
        >>> if event.is_master():
        ...     await event.reply("主人你好")
        """
        from ..master import master

        return master.is_master(
            self.get_platform(),
            self.get_user_id(),
        )

    def get_user_nickname(self) -> str:
        """
        获取发送者昵称

        :return: 发送者昵称
        """
        return self.get("user_nickname", "")

    def get_group_id(self) -> str:
        """
        获取群组ID

        :return: 群组ID（群聊消息）
        """
        return self.get("group_id", "")

    def get_channel_id(self) -> str:
        """
        获取频道ID

        :return: 频道ID（频道消息）
        """
        return self.get("channel_id", "")

    def get_guild_id(self) -> str:
        """
        获取服务器ID

        :return: 服务器ID（服务器消息）
        """
        return self.get("guild_id", "")

    def get_thread_id(self) -> str:
        """
        获取话题/子频道ID

        :return: 话题ID（话题消息）
        """
        return self.get("thread_id", "")

    def get_target_id(self) -> str:
        """
        获取当前会话的目标ID（统一接口）

        根据事件类型自动返回对应的目标ID：
        群聊 → group_id，频道 → channel_id，私聊 → user_id，以此类推。

        :return: 目标ID字符串，无法确定时返回空字符串

        :example:
        >>> target = event.get_target_id()
        >>> # 群聊事件 → group_id
        >>> # 私聊事件 → user_id
        """
        for key in (
            "group_id",
            "channel_id",
            "guild_id",
            "thread_id",
            "user_id",
        ):
            value = self.get(key, "")
            if value:
                return str(value)
        return ""

    def get_session_id(self) -> str:
        """
        生成会话唯一标识

        格式: ``{platform}:{detail_type}:{target_id}``
        如: ``telegram:private:12345``、``qq:group:67890``

        用于存储、上下文管理等需要唯一标识会话的场景。

        :return: 会话标识字符串

        :example:
        >>> session_id = event.get_session_id()
        >>> # "qq:group:123456"
        """
        return f"{self.get_platform()}:{self.get_detail_type()}:{self.get_target_id()}"

    # ==================== 链路与聚合上下文 ====================

    @property
    def trace_id(self) -> str:
        """
        事件链路追踪 ID（trace-id）

        分发 / 处理期间为当前链路的 trace-id（与事件 ``id`` 一致，跨服恢复上下文时为
        发起链路的值）；不在链路上下文内时取事件 ``id``，仍为空时返回空字符串。

        :example:
        >>> logger.info(f"[{event.trace_id}] 处理中")
        """
        return current_trace_id.get() or str(self.get("id") or "")

    @property
    def correlation_id(self) -> str | None:
        """
        当前链路的聚合关联 ID

        ``aggregate()`` 等待期间与 ``restore_context()`` 恢复的上下文内有值；
        ``contribute()`` 未显式传 ``correlation_id`` 时以此兜底。无时为 None。
        """
        return current_correlation_id.get()

    @property
    def session_key(self) -> str:
        """
        会话域键（``platform:bot:send_type:target``，不含 user 维度）

        与会话级交互等待、``explain_trace`` 展示的聚合条目同一口径；同一会话
        （群 / 频道）内所有事件相同。发送目标类型缺失 ``detail_type`` 时按 ID 字段推断。
        """
        return interaction.make_session_key(self)

    def capture_context(self, correlation_id: str | None = None) -> dict[str, str]:
        """
        捕获当前链路上下文，供跨进程 / 跨服务器调用透传

        :func:`ErisPulse.runtime.context.capture_context` 的事件侧入口：返回纯字符串
        字典，可序列化进请求体；响应方经 :meth:`restore_context` 恢复后，其日志链路与
        ``contribute()`` 自动关联回本链路。

        :param correlation_id: 关联 ID；None 时取当前链路的 ``correlation_id``
        :return: ``trace_id`` / ``correlation_id`` / ``event_account`` / ``origin_owner``

        :example:
        >>> bundle = event.capture_context()
        >>> await rpc_client.send({"payload": data, "context": bundle})
        """
        return capture_context(correlation_id)

    def restore_context(self, bundle: "Mapping[str, str] | None"):
        """
        在当前任务内恢复链路上下文（:meth:`capture_context` 的逆操作）

        只恢复追踪 ID 与聚合关联 ID；归属与触发账户保持调用方自身上下文。``bundle``
        为 None / 空字典时为空操作，其中缺失或为空字符串的键保留调用方当前值。

        :param bundle: :meth:`capture_context` 的返回值
        :return: 异步上下文管理器

        :example:
        >>> with event.restore_context(request["context"]):
        ...     event.contribute("rpc", result)
        """
        return restore_context(bundle)

    @property
    def in_serial_turn(self) -> bool:
        """当前任务是否处于会话级串行回合内（开启 ``framework.serial_sessions`` 时的消息事件处理器为 True）"""
        return current_serial_turn.get() is not None

    @property
    def serial_depth(self) -> int | None:
        """
        当前串行回合所在会话的在途回合数（执行中与排队中）

        排队等待会话执行权时大于 1；不在串行回合内时为 None。
        """
        turn = current_serial_turn.get()
        if turn is None:
            return None
        return turn.depth()

    def aggregate_result(self, correlation_id: str | None = None) -> "AggregateResult | None":
        """
        读取某次聚合最近一次结算的结论（保留期内有效）

        :param correlation_id: 聚合关联 ID；None 时取当前链路的 ``correlation_id``
        :return: 聚合结论；不存在、缺少关联 ID 或已过保留期时为 None

        :example:
        >>> result = event.aggregate_result(cid)
        >>> if result is not None and result.complete:
        ...     await event.reply(f"已到齐：{dict(result.items())}")
        """
        cid = correlation_id or current_correlation_id.get()
        if not cid:
            return None
        return aggregation.get_result(cid)

    def pending_aggregates(self) -> list[dict[str, Any]]:
        """
        当前事件链路正在等待的聚合条目

        :return: 条目摘要列表（correlation_id / missing / received / owner / session_key）
        """
        return aggregation.pending_for_trace(self.trace_id)

    @property
    def interaction_owner(self) -> str | None:
        """
        当前会话被哪个模块占用（交互等待 / 会话租约的归属模块名）

        无模块在该会话上挂起等待或租约时为 None。

        :example:
        >>> owner = event.interaction_owner
        >>> if owner is not None and owner != "MyModule":
        ...     await event.reply(f"正在与 {owner} 交互中，请稍候")
        """
        return interaction.get_owner_of(self)

    def get_sender(self) -> dict[str, Any]:
        """
        获取发送者信息字典

        :return: 发送者信息字典
        """
        return {
            "user_id": self.get_user_id(),
            "nickname": self.get_user_nickname(),
            "group_id": self.get_group_id() if self.is_group_message() else None,
        }

    # ==================== 消息类型判断 ====================

    def is_message(self) -> bool:
        """
        是否为消息事件

        :return: 是否为消息事件
        """
        return self.get_type() == EVENT_TYPE_MESSAGE

    def is_meta(self) -> bool:
        """
        是否为元事件（Bot 上下线、心跳等）

        :return: 是否为元事件
        """
        return self.get_type() == EVENT_TYPE_META

    def is_private_message(self) -> bool:
        """
        是否为私聊消息

        :return: 是否为私聊消息
        """
        return self.is_message() and self.get_detail_type() == DETAIL_TYPE_PRIVATE

    def is_group_message(self) -> bool:
        """
        是否为群聊消息

        :return: 是否为群聊消息
        """
        return self.is_message() and self.get_detail_type() == DETAIL_TYPE_GROUP

    def is_at_message(self) -> bool:
        """
        是否为@消息

        :return: 是否为@消息
        """
        return self.has_mention()

    # ==================== 通知事件专用方法 ====================

    def get_operator_id(self) -> str:
        """
        获取操作者ID

        :return: 操作者ID
        """
        return self.get("operator_id", "")

    def get_operator_nickname(self) -> str:
        """
        获取操作者昵称

        :return: 操作者昵称
        """
        return self.get("operator_nickname", "")

    # ==================== 通知类型判断 ====================

    def is_notice(self) -> bool:
        """
        是否为通知事件

        :return: 是否为通知事件
        """
        return self.get_type() == EVENT_TYPE_NOTICE

    def is_group_member_increase(self) -> bool:
        """
        群成员增加

        :return: 是否为群成员增加事件
        """
        return (
            self.is_notice()
            and self.get_detail_type() == DETAIL_TYPE_GROUP_MEMBER_INCREASE
        )

    def is_group_member_decrease(self) -> bool:
        """
        群成员减少

        :return: 是否为群成员减少事件
        """
        return (
            self.is_notice()
            and self.get_detail_type() == DETAIL_TYPE_GROUP_MEMBER_DECREASE
        )

    def is_friend_add(self) -> bool:
        """
        好友添加

        :return: 是否为好友添加事件
        """
        return (
            self.is_notice() and self.get_detail_type() == DETAIL_TYPE_FRIEND_INCREASE
        )

    def is_friend_delete(self) -> bool:
        """
        好友删除

        :return: 是否为好友删除事件
        """
        return (
            self.is_notice() and self.get_detail_type() == DETAIL_TYPE_FRIEND_DECREASE
        )

    # ==================== 请求事件专用方法 ====================

    def get_comment(self) -> str:
        """
        获取请求附言

        :return: 请求附言
        """
        return self.get("comment", "")

    def get_request_id(self) -> str:
        """
        获取请求ID

        用于标识可操作的请求，配合 approve()/reject() 使用。

        :return: 请求ID，不存在时返回空字符串
        """
        return self.get("request_id", "")

    async def approve(self, comment: str | None = None) -> Any:
        """
        同意当前请求事件

        通过适配器的 Request DSL 执行同意操作。
        仅对请求类型事件（type == "request"）有效。

        :param comment: 附带备注信息（可选，部分平台支持）
        :return: 标准响应格式

        :raises ValueError: 当事件不是请求类型或缺少必要字段时

        :example:
        >>> @request.on_friend_request()
        ... async def handle_friend_request(event):
        ...     await event.approve()
        ...     # 带备注
        ...     await event.approve(comment="欢迎添加好友")
        """
        return await self._handle_request_action("accept", comment)

    async def reject(self, comment: str | None = None) -> Any:
        """
        拒绝当前请求事件

        通过适配器的 Request DSL 执行拒绝操作。
        仅对请求类型事件（type == "request"）有效。

        :param comment: 附带备注信息（可选，部分平台支持）
        :return: 标准响应格式

        :raises ValueError: 当事件不是请求类型或缺少必要字段时

        :example:
        >>> @request.on_group_request()
        ... async def handle_group_request(event):
        ...     await event.reject()
        """
        return await self._handle_request_action("reject", comment)

    async def _handle_request_action(self, action: str, comment: str | None = None) -> Any:
        """
        执行请求操作的内部方法

        :param action: 操作类型 ("accept" / "reject")
        :param comment: 附带备注
        :return: 标准响应格式
        :raises ValueError: 当缺少必要字段时
        """
        if not self.is_request():
            raise ValueError(
                i18n.t(
                    "core.event.not_request_type",
                    type=self.get_type(),
                    action=action,
                )
            )

        platform = self.get_platform()
        if not platform:
            raise ValueError(i18n.t("core.event.missing_platform"))

        adapter_instance = getattr(adapter, platform, None)
        if not adapter_instance:
            available = (
                list(adapter._adapters.keys()) if hasattr(adapter, "_adapters") else []
            )
            raise ValueError(
                i18n.t(
                    "core.event.adapter_not_found",
                    platform=platform,
                    available=available,
                )
            )

        request_id = self.get_request_id()
        if not request_id:
            raise ValueError(
                i18n.t("core.event.request_missing_id", action=action)
            )

        bot_id = (self.get("self") or {}).get("account_id", "") or (self.get("self") or {}).get(
            "user_id", ""
        )

        handler = adapter_instance.Request(request_id)

        if bot_id:
            handler = handler.Using(bot_id)

        method = getattr(handler, action)
        kwargs = {}
        if comment:
            kwargs["comment"] = comment
        return await method(**kwargs)

    # ==================== 请求类型判断 ====================

    def is_request(self) -> bool:
        """
        是否为请求事件

        :return: 是否为请求事件
        """
        return self.get_type() == EVENT_TYPE_REQUEST

    def is_friend_request(self) -> bool:
        """
        是否为好友请求

        :return: 是否为好友请求
        """
        return self.is_request() and self.get_detail_type() == DETAIL_TYPE_FRIEND

    def is_group_request(self) -> bool:
        """
        是否为群组请求

        :return: 是否为群组请求
        """
        return self.is_request() and self.get_detail_type() == DETAIL_TYPE_GROUP

    # ==================== 回复功能 ====================

    def _get_adapter_and_target(self) -> tuple[Any, str, str, str]:
        """
        获取适配器实例和目标信息

        使用会话类型管理模块自动处理类型转换和ID获取

        :return: (适配器实例, 发送目标类型, 目标ID, 账户ID)
        """
        platform = self.get_platform()
        if not platform:
            raise ValueError(
                i18n.t("core.event.missing_platform_with_id", event_id=self.get_id())
            )

        if not (adapter_instance := getattr(adapter, platform, None)):
            available = (
                list(adapter._adapters.keys()) if hasattr(adapter, "_adapters") else []
            )
            raise ValueError(
                i18n.t(
                    "core.event.adapter_not_found",
                    platform=platform,
                    available=available,
                )
            )

        # 使用会话类型管理模块获取发送类型和目标ID
        send_type, target_id = get_send_type_and_target_id(self, platform)

        if not target_id:
            raise ValueError(
                i18n.t(
                    "core.event.target_id_not_found",
                    platform=platform,
                    detail_type=self.get_detail_type(),
                    user_id=self.get_user_id(),
                    group_id=self.get_group_id(),
                )
            )

        bot_id = (self.get("self") or {}).get("account_id", "") or (self.get("self") or {}).get(
            "user_id", ""
        )

        return adapter_instance, send_type, target_id, bot_id

    async def reply(
        self,
        content: str,
        method: str | None = None,
        at_sender: bool = False,
        quote: bool = False,
        at_users: list[str] | None = None,
        reply_to: str | None = None,
        at_all: bool = False,
        via: list | None = None,
        **kwargs,
    ) -> Any:
        """
        通用回复方法

        基于适配器的Text方法，但可以通过method参数指定其他发送方法

        :param content: 发送内容（文本、URL等，取决于method参数）
        :param method: str - 适配器发送方法（默认: "Text"）
                       可选值: "Text", "Image", "Voice", "Video", "File" 等；
                       使用 via 时必须显式指定
        :param at_sender: 是否@发送者（自动从事件中提取 user_id）
        :param quote: 是否引用回复当前消息（自动从事件中提取 message_id）
        :param at_users: @用户列表（可选），如 ["user1", "user2"]
        :param reply_to: 回复消息ID（可选，手动指定）
        :param at_all: 是否@全体成员（可选），默认为 False
        :param via: list - 经由的平台修饰方法链（可选，默认: None），按顺序在发送方法前应用。
                    每个元素可为：
                    - ``"Name"``（无参）
                    - ``("Name", arg1, arg2, ...)``（位置参数）
                    - ``("Name", (arg1, ...), {kw: val})``（位置+关键字参数）
                    例如 ``[("Expire", 3600), ("ForMember", "uid")]`` 等价于
                    ``.Expire(3600).ForMember("uid")``。
                    当需要连续多个修饰方法、或 method 强依赖修饰方法时使用；
                    更复杂的场景建议用 :meth:`send_chain`
        :param kwargs: 额外参数，例如Mention方法的user_id
        :return: Any - 适配器发送方法的返回值

        :raises ValueError: 当适配器不支持指定的发送方法/修饰方法时

        :example:
        >>> # 简单回复
        >>> await event.reply("你好")
        >>>
        >>> # 回复并@发送者
        >>> await event.reply("你好", at_sender=True)
        >>>
        >>> # 回复并引用当前消息
        >>> await event.reply("收到", quote=True)
        >>>
        >>> # 发送图片
        >>> await event.reply("http://example.com/image.jpg", method="Image")
        >>>
        >>> # @指定用户
        >>> await event.reply("你好", at_users=["user123"])
        >>>
        >>> # @全体成员
        >>> await event.reply("公告", at_all=True)
        >>>
        >>> # 平台专有修饰方法链 + 看板发送
        >>> await event.reply("看板内容", method="Board",
        ...                   via=[("Expire", 3600), ("ForMember", "uid")])
        """
        if via and method is None:
            logger.warning(
                i18n.t(
                    "core.event.reply_via_without_method",
                    default_method=DEFAULT_SEND_METHOD,
                )
            )
        if method is None:
            method = DEFAULT_SEND_METHOD

        adapter_instance, detail_type, target_id, bot_id = (
            self._get_adapter_and_target()
        )

        # 构建发送链
        send_chain = adapter_instance.Send.To(detail_type, target_id)

        # 多Bot: 使用接收事件的Bot发送
        if bot_id:
            send_chain = send_chain.Using(bot_id)

        # 处理@发送者
        if at_sender:
            sender_id = self.get_user_id()
            if sender_id and hasattr(send_chain, "At"):
                send_chain = send_chain.At(sender_id)

        # 处理@用户
        if at_users:
            for user_id in at_users:
                if hasattr(send_chain, "At"):
                    send_chain = send_chain.At(user_id)

        # 处理@全体成员
        if at_all:
            if hasattr(send_chain, "AtAll"):
                send_chain = send_chain.AtAll()

        # 处理回复消息
        # quote=True 时自动获取当前消息ID
        if quote and not reply_to:
            reply_to = self.get("message_id", "")
        if reply_to:
            if hasattr(send_chain, "Reply"):
                send_chain = send_chain.Reply(reply_to)

        # 处理特殊方法（向后兼容）
        if method == "Mention" or method == "At":
            user_id = kwargs.get("user_id")
            if user_id is None:
                user_id = self.get_user_id()
            send_chain = send_chain.At(user_id)
            method = DEFAULT_SEND_METHOD

        # 应用用户自定义修饰方法（平台专有，如 Expire / ForMember）
        if via:
            for mod in via:
                name, m_args, m_kwargs = _normalize_modifier(mod)
                mod_attr = getattr(send_chain, name, None)
                if not mod_attr or not callable(mod_attr):
                    raise ValueError(
                        i18n.t("core.event.modifier_not_supported", name=name)
                    )
                send_chain = mod_attr(*m_args, **m_kwargs)
                if send_chain is None:
                    raise ValueError(
                        i18n.t("core.event.modifier_must_return_chain", name=name)
                    )

        # 调用指定方法
        send_method = getattr(send_chain, method, None)
        if not send_method or not callable(send_method):
            raise ValueError(
                i18n.t("core.event.method_not_supported", method=method)
            )

        result = send_method(content)
        return await result if inspect.isawaitable(result) else result

    # ==================== OB12 消息回复 ====================

    async def reply_ob12(self, message: list[dict[str, Any]] | dict[str, Any]) -> Any:
        """
        使用 OneBot12 消息段回复

        通过适配器的 Raw_ob12 方法发送 OneBot12 标准消息段，
        是 reply() 方法的 OB12 对应版本。

        :param message: OneBot12 消息段列表或单个消息段
            [
                {"type": "text", "data": {"text": "Hello"}},
                {"type": "image", "data": {"file": "https://..." }},
            ]
        :return: 适配器 Raw_ob12 的返回值（标准响应格式）

        :example:
        >>> # 简单文本回复
        >>> await event.reply_ob12([{"type": "text", "data": {"text": "收到"}}])
        >>>
        >>> # 配合 MessageBuilder 使用
        >>> from ErisPulse.Core import MessageBuilder
        >>> await event.reply_ob12(
        >>>     MessageBuilder()
        >>>         .reply(event.get_id())
        >>>         .text("收到你的消息")
        >>>         .build()
        >>> )
        >>>
        >>> # 发送复杂消息
        >>> await event.reply_ob12(
        >>>     MessageBuilder()
        >>>         .mention(event.get_user_id())
        >>>         .text("你好")
        >>>         .image("https://example.com/img.jpg")
        >>>         .build()
        >>> )
        """
        adapter_instance, detail_type, target_id, bot_id = (
            self._get_adapter_and_target()
        )
        send_chain = adapter_instance.Send.To(detail_type, target_id)
        if bot_id:
            send_chain = send_chain.Using(bot_id)
        return await send_chain.Raw_ob12(message)

    # ==================== 发送链获取 ====================

    def send_chain(self) -> Any:
        """
        获取已配置好目标和发送账号的发送链

        返回已设置 ``To``（目标）和 ``Using``（发送账号）的 SendDSL 实例，
        可自由追加修饰方法（At/Reply/平台专有修饰）和发送方法。

        适用于 :meth:`reply` 无法覆盖的场景：
        - 平台专有修饰方法（如云虎的 Expire/ExpireAt/ForMember）
        - 需要连续多个修饰方法
        - 无内容参数的动作型发送方法（如 DismissBoard）

        :return: SendDSL - 已设置目标和发送账号的发送链实例

        :raises ValueError: 当事件缺少 platform 字段或找不到对应适配器时

        :example:
        >>> # 平台专有修饰方法 + 看板发送
        >>> await event.send_chain().Expire(3600).Board("一小时后过期")
        >>>
        >>> # 连续多个修饰方法
        >>> await (event.send_chain()
        ...        .Expire(3600)
        ...        .ForMember("114514")
        ...        .Board("看板内容", content_type="markdown"))
        >>>
        >>> # 内置修饰方法同样可用
        >>> await event.send_chain().At("123").Reply("msg_id").Text("hi")
        >>>
        >>> # 无内容参数的动作型方法
        >>> await event.send_chain().DismissBoard()
        """
        adapter_instance, detail_type, target_id, bot_id = (
            self._get_adapter_and_target()
        )
        send_chain = adapter_instance.Send.To(detail_type, target_id)
        if bot_id:
            send_chain = send_chain.Using(bot_id)
        return send_chain

    # ==================== 平台能力查询 ====================

    def supports(self, method: str) -> bool:
        """
        检查当前事件所在平台是否支持某发送方法

        :param method: 发送方法名，如 "Image"、"Voice"、"Video"
        :return: 是否支持

        :example:
        >>> if event.supports("Image"):
        ...     await event.reply(url, method="Image")
        """
        platform = self.get_platform()
        try:
            return method in adapter.list_sends(platform)
        except (ValueError, AttributeError):
            return False

    def available_methods(self) -> list[str]:
        """
        列出当前平台所有可用发送方法

        :return: 发送方法名列表

        :example:
        >>> methods = event.available_methods()
        >>> # ["Text", "Image", "Voice", ...]
        """
        platform = self.get_platform()
        try:
            return adapter.list_sends(platform)
        except (ValueError, AttributeError):
            return []

    # ==================== 等待回复功能 ====================

    async def wait_reply(
        self,
        prompt: str | None = None,
        timeout: float = DEFAULT_WAIT_TIMEOUT_SECS,
        callback: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
        validator: Callable[[dict[str, Any]], bool] | None = None,
        method: str = DEFAULT_SEND_METHOD,
        pattern: str | None = None,
        regex: str | None = None,
        cmdpass: bool | None = None,
        session: bool = False,
    ) -> Optional["Event"]:
        """
        等待用户回复

        :param prompt: 提示消息，如果提供会发送给用户
        :param timeout: 等待超时时间(秒)
        :param callback: 回调函数，当收到回复时执行
        :param validator: 验证函数，用于验证回复是否有效
        :param method: 发送方法，默认为 "Text"（可选: "Image", "Markdown", "Html" 等）
        :param pattern: glob 通配符（``*`` / ``?`` / ``[seq]``），回复文本不匹配时继续等待
        :param regex: 正则表达式，回复文本不匹配时继续等待（与 pattern 同时给定时须都匹配）
        :param cmdpass: 是否跳过命令匹配的三态（None=跟随全局配置，默认不跳过——
            等待期间命中已注册命令的消息（如 /cancel）放行给命令分发器执行，
            等待继续挂起；True=跳过命令匹配，等待期间消息一律作为回复消费）
        :param session: 会话级等待——同会话任何人可命中（忽略 user 维度）
        :return: 用户回复的事件数据，如果超时则返回None

        :example:
        >>> reply = await event.wait_reply(prompt="请输入金额:", regex=r"\\\\d+\\\\s*元")
        """
        return await _builtin_wait_reply(
            self, prompt, timeout, callback, validator, method, pattern, regex, cmdpass, session
        )

    # ==================== 交互式对话方法 ====================

    async def confirm(
        self,
        prompt: str | None = None,
        timeout: float = DEFAULT_WAIT_TIMEOUT_SECS,
        yes_words: set[str] | frozenset[str] | None = None,
        no_words: set[str] | frozenset[str] | None = None,
        method: str = DEFAULT_SEND_METHOD,
        hint: bool = False,
        *,
        session: bool = False,
        cmdpass: bool | None = None,
    ) -> bool | None:
        """
        等待用户确认 (是/否)

        自动发送提示消息并等待用户回复，识别内置中英文确认词。
        内置确认词: 是/yes/y/确认/确定/好/ok/true/对/嗯/行/同意/没问题... (否/no/n/取消/不/不要/cancel/false/错/拒绝...)

        :param prompt: str - 提示消息（可选，发送后等待回复）
        :param timeout: float - 超时时间(秒)（默认: 60.0）
        :param yes_words: set[str] - 自定义确认词集合（默认: 内置 CONFIRM_YES_WORDS）
        :param no_words: set[str] - 自定义否定词集合（默认: 内置 CONFIRM_NO_WORDS）
        :param method: str - 发送方法（默认: "Text"，可选: "Image", "Markdown" 等）
        :param hint: bool - 是否在提示消息末尾自动追加确认词提示，如 "（是/否）"（默认: False）
        :param session: 会话级等待——同会话任何人可命中（忽略 user 维度）
        :param cmdpass: 等待期间是否跳过命令匹配的三态（语义同 :meth:`wait_reply`）
        :return: bool|None - True=确认, False=否定, None=超时

        :example:
        >>> if await event.confirm("确定要执行此操作吗？", hint=True):
        ...     await event.reply("已执行")
        >>> # 发送图片作为确认提示
        >>> if await event.confirm("https://example.com/image.jpg", method="Image"):
        ...     await event.reply("已确认")
        """
        return await _builtin_confirm(
            self, prompt, timeout, yes_words, no_words, method, hint, session=session, cmdpass=cmdpass
        )

    async def choose(
        self,
        prompt: str,
        options: list[str],
        timeout: float = DEFAULT_WAIT_TIMEOUT_SECS,
        method: str = DEFAULT_SEND_METHOD,
        options_format: str | Callable[[list[str]], str] = "auto",
        merge_prompt: bool = False,
        placeholder: str = "{options}",
        *,
        session: bool = False,
        cmdpass: bool | None = None,
    ) -> int | None:
        """
        等待用户从选项中选择

        自动发送编号选项列表，用户可回复编号或选项文本。

        发送行为取决于 method 和 merge_prompt：
        - 文本类方法 (Text/Markdown/md/Html/h5 等): 选项默认拼接到 prompt 末尾，一条消息发送
        - 非文本方法 (Image/Voice 等) + merge_prompt=False (默认): 先发富媒体 prompt，再发 Text 选项
        - 任意方法 + merge_prompt=True: 强制合并为一条消息发送（用用户指定的 method）
        - prompt 含占位符（默认 ``{options}``，可通过 placeholder 自定义）时，替换该位置；否则追加到末尾

        :param prompt: str - 提示消息（必须）。可含占位符指定选项插入位置
        :param options: list[str] - 选项列表（不能为空）
        :param timeout: float - 超时时间(秒)（默认: 60.0）
        :param method: str - 发送方法（默认: "Text"）
        :param options_format: str|callable - 选项格式（默认: "auto"，根据 method 自动选择内置样式）
            - "auto": 根据 method 自动选择（Markdown→无序列表，Html→有序列表，其他→纯文本列表）
            - "list": 每行一个，如 ``1. 选项A\n2. 选项B``
            - "inline": 单行展示，如 ``1.选项A | 2.选项B``
            - "md": Markdown 无序列表，如 ``- 1. 选项A\n- 2. 选项B``
            - "html": Html 有序列表，如 ``<ol><li>1. 选项A</li>...</ol>``
            - callable: 自定义函数，接收 ``list[str]`` 返回 ``str``
        :param merge_prompt: bool - 是否合并为一条消息（默认: False）
            合并时使用用户指定的 method（如 Markdown/Html/Image 等），尊重用户选择
        :param placeholder: str - 选项插入占位符（默认: ``{options}``），
            prompt 中出现该标记的位置将被替换为选项文本；设为空字符串则始终追加到末尾
        :param session: 会话级等待——同会话任何人可命中（忽略 user 维度）
        :param cmdpass: 等待期间是否跳过命令匹配的三态（语义同 :meth:`wait_reply`）
        :return: int|None - 选中选项的索引(0-based), 超时返回 None

        :raises ValueError: 当 options 为空时

        :example:
        >>> # 基本用法（prompt 和选项分两条消息）
        >>> choice = await event.choose("请选择颜色:", ["红", "绿", "蓝"])
        >>> # 合并模式：用 Markdown 一条消息发送
        >>> choice = await event.choose("请选择:", ["A", "B"],
        ...     method="Markdown", merge_prompt=True)
        >>> # 占位符：控制选项插入位置
        >>> choice = await event.choose(
        ...     "## 任务选择\n{options}\n请回复编号",
        ...     ["下载", "上传"], method="Markdown", merge_prompt=True)
        >>> # 自定义占位符
        >>> choice = await event.choose(
        ...     "请选择: [choices]",
        ...     ["A", "B"], placeholder="[choices]")
        """
        return await _builtin_choose(
            self,
            prompt,
            options,
            timeout,
            method,
            options_format,
            merge_prompt,
            placeholder,
            session=session,
            cmdpass=cmdpass,
        )

    async def collect(
        self,
        fields: list[dict[str, Any]],
        timeout_per_field: float = 60.0,
        *,
        session: bool = False,
        cmdpass: bool | None = None,
    ) -> dict[str, str] | None:
        """
        多步骤收集信息 (表单式)

        依次向用户发送提示消息并收集回复，每个字段可配置验证器和重试逻辑

        :param fields: list[dict] - 字段列表，每个字段为字典:
            - key: str - 字段键名（必须）
            - prompt: str - 提示消息（默认: "请输入 {key}"）
            - validator: callable - 验证函数，接收 Event 对象，返回 bool（可选）
            - retry_prompt: str - 验证失败时的重试提示（默认: "输入无效，请重新输入"）
            - max_retries: int - 最大重试次数（默认: 3）
            - method: str - 发送方法（默认: "Text"，可选: "Image", "Markdown" 等）
            - options: list[str] - 可选值列表，提供时该字段变为选择题（可选）
            - options_format: str|callable - 选项格式（默认: "auto"，详见 choose()）
            - merge_prompt: bool - 是否合并为一条消息（默认: False）
            - placeholder: str - 选项插入占位符（默认: "{options}"，详见 choose()）
            - session: bool - 该字段的会话级等待开关（默认: 跟随整体 ``session``）
            - cmdpass: bool|None - 该字段等待期间是否跳过命令匹配（默认: 跟随整体 ``cmdpass``）
        :param timeout_per_field: float - 每个字段的超时时间(秒)（默认: 60）
        :param session: 会话级等待——同会话任何人可命中（忽略 user 维度）
        :param cmdpass: 等待期间是否跳过命令匹配的三态（语义同 :meth:`wait_reply`）
        :return: dict|None - 收集到的数据字典, 任何步骤超时或重试耗尽返回 None

        :example:
        >>> data = await event.collect([
        ...     {"key": "name", "prompt": "请输入姓名"},
        ...     {"key": "age", "prompt": "请输入年龄",
        ...      "validator": lambda e: e.get("alt_message", "").strip().isdigit()},
        ...     {"key": "avatar", "prompt": "请发送头像图片", "method": "Image"},
        ... ])
        >>> if data:
        ...     await event.reply(f"姓名: {data['name']}, 年龄: {data['age']}")
        """
        return await _builtin_collect(
            self, fields, timeout_per_field, session=session, cmdpass=cmdpass
        )

    @staticmethod
    async def _timed_wait(awaitable: Awaitable[Any], wait_key: str) -> Any:
        """{!--< internal-use >!--} 交互等待计时：等待时长记入 handler 等待表，慢日志按等待时长扣除"""
        acc = handler_waits.get()
        if acc is None:
            return await awaitable
        t0 = time.monotonic()
        try:
            return await awaitable
        finally:
            acc.append(
                {
                    "owner": current_owner.get(),
                    "duration": time.monotonic() - t0,
                    "wait_key": wait_key,
                }
            )

    async def wait_for(
        self,
        event_type: str = "message",
        condition: Callable[["Event"], bool] | None = None,
        timeout: float = DEFAULT_WAIT_TIMEOUT_SECS,
    ) -> Optional["Event"]:
        """
        等待满足条件的任意事件

        不限于同一用户/会话，可监听任意类型事件

        :param event_type: str - 事件类型 (message/notice/request/meta 等，默认: message)
        :param condition: callable - 条件函数，接收 Event 对象，返回 bool（可选）
        :param timeout: float - 超时时间(秒)（默认: 60.0）
        :return: Event|None - 匹配的事件, 超时返回 None

        :example:
        >>> # 等待群成员加入通知
        >>> evt = await event.wait_for(
        ...     "notice",
        ...     condition=lambda e: e.get_detail_type() == "group_member_increase",
        ...     timeout=120,
        ... )
        >>>
        >>> # 等待任意消息包含特定关键词
        >>> evt = await event.wait_for(
        ...     condition=lambda e: "hello" in e.get_text(),
        ... )
        """
        loop = asyncio.get_running_loop()
        future = loop.create_future()

        async def _temp_handler(event_data):
            if future.done():
                return
            evt = event_data if isinstance(event_data, Event) else Event(event_data)
            try:
                if condition is None or condition(evt):
                    raw = (
                        event_data if isinstance(event_data, dict) else dict(event_data)
                    )
                    try:
                        future.set_result(raw)
                    except asyncio.InvalidStateError:
                        pass
            except Exception as _e:
                logger.trace(i18n.t("core.event.wait_handler_error", error=_e))

        # 临时处理器携带调用方的归属 owner，卸载时由 unregister_handlers_by_owner 移除
        handler_wrapper = {
            "func": _temp_handler,
            "platform": None,
            "owner": current_owner.get(),
        }
        adapter._onebot_handlers[event_type].append(handler_wrapper)

        try:
            raw_result = await self._timed_wait(
                parked_wait(await_with_timeout(future, timeout=timeout)),
                f"wait_for:{event_type}",
            )
            return Event(raw_result) if raw_result is not None else None
        except TimeoutError:
            return None
        finally:
            try:
                adapter._onebot_handlers[event_type].remove(handler_wrapper)
            except (ValueError, KeyError):
                pass

    def conversation(
        self, timeout: float = DEFAULT_WAIT_TIMEOUT_SECS
    ) -> "Conversation":
        """
        创建多轮对话上下文

        :param timeout: 默认超时时间(秒)
        :return: Conversation 对象

        :example:
        >>> conv = event.conversation(timeout=30)
        >>> await conv.say("欢迎！请问有什么需要帮助的？")
        >>> while conv.is_active:
        ...     resp = await conv.wait()
        ...     if resp is None:
        ...         await conv.say("会话超时，再见！")
        ...         break
        ...     if resp.get_text() == "退出":
        ...         await conv.say("再见！")
        ...         break
        """
        return Conversation(self, timeout=timeout)

    # ==================== 原始数据和元信息 ====================

    def get_raw(self) -> dict[str, Any]:
        """
        获取原始事件数据

        :return: dict - 原始事件数据字典
        """
        platform = self.get_platform()
        raw_key = f"{platform}_raw" if platform else "raw"
        return self.get(raw_key, {})

    def get_raw_type(self) -> str:
        """
        获取原始事件类型

        :return: str - 原始事件类型
        """
        platform = self.get_platform()
        raw_type_key = f"{platform}_raw_type" if platform else "raw_type"
        return self.get(raw_type_key, "")

    # ==================== 命令信息 ====================

    def get_command_name(self) -> str:
        """
        获取命令名称

        :return: str - 命令名称
        """
        return self.get("command", {}).get("name", "")

    def get_command_args(self) -> list[str]:
        """
        获取命令参数

        :return: 命令参数列表
        """
        return self.get("command", {}).get("args", [])

    def get_command_raw(self) -> str:
        """
        获取命令原始文本

        :return: 命令原始文本
        """
        return self.get("command", {}).get("raw", "")

    def get_command_info(self) -> dict[str, Any]:
        """
        获取完整命令信息

        :return: 命令信息字典
        """
        return self.get("command", {})

    def is_command(self) -> bool:
        """
        是否为命令

        :return: 是否为命令
        """
        return "command" in self and bool(self.get("command"))

    # ==================== 工具方法 ====================

    def remind(self, delay: float, text: str | None = None, *, callback: Any = None) -> Any:
        """
        会话定时提醒：delay 秒后无回复则提醒 / 执行回调

        挂在当前会话上的定时器——用户**在该会话回复后自动取消**
        （"如果没在时限内回复就提醒"）；也可 ``reminder.cancel()`` 手动取消；
        归属模块卸载 / 适配器关闭时随归属清理自动取消。

        :param delay: 延迟秒数
        :param text: 到期发送到当前会话的提醒文本（与 callback 二选一，同时给定时文本优先）
        :param callback: 到期执行的回调（同步或异步，接收当前 Event 为参数）
        :return: :class:`~ErisPulse.Core.Event.interaction.Reminder` 句柄；超过单会话上限时返回 None
        :raises ValueError: text 与 callback 均未提供时

        :example:
        >>> reminder = event.remind(300, "还在吗？不想聊就回复「退出」哦")
        >>> # 用户 5 分钟内回复 → 提醒自动取消；未回复 → 到期发送

        {!--< tips >!--}
        单会话同时最多挂 5 个活跃提醒（超出返回 None）。
        {!--< /tips >!--}
        """
        if text is None and callback is None:
            raise ValueError(i18n.t("core.interaction.remind_requires_action"))

        from .interaction import interaction

        event_ref = self

        async def _fire():
            if text is not None:
                await event_ref.reply(text)
            elif callback is not None:
                result = callback(event_ref)
                if asyncio.iscoroutine(result):
                    await result

        return interaction.add_reminder(self, delay, _fire, cancellable_by_reply=True)

    def escalate(self, delay: float, callback: Any) -> Any:
        """
        超时升级：delay 秒后执行升级回调（**不被用户回复取消**）

        与 :meth:`remind` 的差异：remind 是"没回复就提醒、回复即取消"，
        escalate 是"到点必达"的升级动作（如长时间无处理通知主人、转人工），
        仅手动 ``cancel()`` / 模块卸载 / 适配器关闭才取消。

        :param delay: 延迟秒数
        :param callback: 到期执行的回调（同步或异步，接收当前 Event 为参数）
        :return: :class:`~ErisPulse.Core.Event.interaction.Reminder` 句柄

        :example:
        >>> event.escalate(1800, lambda e: notify_master("工单 30 分钟未处理"))
        """
        from .interaction import interaction

        event_ref = self

        async def _fire():
            result = callback(event_ref)
            if asyncio.iscoroutine(result):
                await result

        return interaction.add_reminder(self, delay, _fire, cancellable_by_reply=False)

    async def history(self, n: int = 20) -> list[dict[str, Any]]:
        """
        查询当前会话的近期消息（会话收件箱）

        返回当前会话（platform:detail_type:target_id）最近的消息流，
        含用户与机器人双方，按时间升序。每条记录携带归因：``sender`` 为
        发送者标识（user_id / bot self_id，可用于区分群内不同成员），
        ``meta`` 为记录时刻的元数据（入站含 nickname / sub_type 等，出站
        含发送归属 module）。收件箱未启用或无记录时返回空列表。

        :param n: 返回的最大条数（默认 20）
        :return: 消息列表，每条含 role / text / ts / event_id / sender / meta

        :example:
        >>> messages = await event.history(10)
        >>> for m in messages:
        ...     print(m["role"], m.get("sender"), ":", m["text"])
        """
        from ..transcript import transcript

        return transcript.get(self, n)

    @staticmethod
    def expect(
        pattern: str | None = None,
        regex: str | None = None,
        validator: Any = None,
        user: str | None = None,
        session: bool = False,
    ) -> Expectation:
        """
        构造一条等待期望（不注册，传给 :meth:`select` 做多路等待）

        :param pattern: glob 文本过滤（``*`` / ``?`` / ``[seq]``）
        :param regex: 正则文本过滤（与 pattern 同时给定时须都匹配）
        :param validator: 回复校验函数（接收 Event，返回 bool）
        :param user: 限定回复者 user_id（None 不限定）
        :param session: 会话级等待——同会话任何人可命中（忽略 user）
        :return: 期望描述对象

        :example:
        >>> which, reply = await event.select(
        ...     event.expect(pattern="同意*", user="10001"),
        ...     event.expect(pattern="拒绝*", user="10002"),
        ...     timeout=60,
        ... )
        """
        return Expectation(
            pattern=pattern,
            regex=regex,
            validator=validator,
            user=user,
            session=session,
        )

    async def select(
        self, *expectations: Expectation, timeout: float | None = None
    ) -> "tuple[int | None, Event | None]":
        """
        多路等待：同时挂起多条期望，任一命中即返回该路结果（先到先得）

        典型场景：同时等待"管理员同意"与"用户回复"、多人协作投票等。
        未命中的等待在返回前自动取消；全部超时返回 ``(None, None)``。
        命中的事件已被框架认领（mark_processed），不会被低优先级处理器重复消费。

        :param expectations: :meth:`expect` 构造的期望描述（至少一条）
        :param timeout: 统一超时秒数（None 表示不限时）
        :return: ``(命中的期望下标, 回复事件)``；超时返回 ``(None, None)``
        :raises ValueError: 未提供任何期望时

        :example:
        >>> which, reply = await event.select(
        ...     event.expect(pattern="同意*", user="10001"),
        ...     event.expect(pattern="拒绝*", user="10002"),
        ...     timeout=60,
        ... )
        >>> if which is None:
        ...     await event.reply("超时未收到审批")
        >>> elif which == 0:
        ...     await event.reply("已同意")
        """
        if not expectations:
            raise ValueError(i18n.t("core.interaction.select_requires_expectations"))

        from ..text_match import compile_text_matcher
        from .interaction import interaction

        # 聚合等待：全部期望合并为单个条目 + 自定义 matcher（任一路命中即唤醒）。
        # 此前按路独立注册同键条目，后注册者会把先注册者以"冲突"静默取消，
        # 被取消路抛 InteractionCancelled 直接击穿 select——尤其同 user 多路
        # （派生键完全相同）必然触发。会话维度：任一路为 session 级则整条
        # 等待挂会话键（任何人的回复都可进入逐路判定），user 限定在各路
        # matcher 内自行把关
        session_scope = any(exp.session for exp in expectations)
        matched_index = [-1]

        def _branch_predicate(exp: Expectation):
            text_cond = compile_text_matcher(exp.pattern, exp.regex)

            def _match(evt: "Event") -> bool:
                if not exp.session and exp.user is not None:
                    # user_id 两侧 str() 归一，适配器透传平台原生 int 时不失配
                    evt_user = evt.get("user_id")
                    if evt_user is None or str(evt_user) != str(exp.user):
                        return False
                if text_cond is not None and not text_cond(evt):
                    return False
                if exp.validator is not None:
                    try:
                        if not exp.validator(evt):
                            return False
                    except Exception:
                        return False
                return True

            return _match

        predicates = [_branch_predicate(exp) for exp in expectations]

        def _combined_matcher(evt: "Event") -> bool:
            for index, predicate in enumerate(predicates):
                if predicate(evt):
                    matched_index[0] = index
                    return True
            return False

        loop = asyncio.get_running_loop()
        future = loop.create_future()

        # 按分支键集合登记：全部条目共享同一 future 与聚合 matcher——
        # 同键多路不再互踢；resolve 按键定位条目后由 matcher 逐路判定归属
        entries = []
        seen_keys: set[str] = set()

        def _register_variant(evt: "Event", is_session: bool) -> None:
            key = interaction.make_session_key(evt) if is_session else interaction.make_key(evt)
            if key in seen_keys:
                return
            seen_keys.add(key)
            entries.append(
                interaction.register(evt, future, session_scope=is_session, matcher=_combined_matcher)
            )

        if session_scope:
            _register_variant(self, True)
        _register_variant(self, False)
        for exp in expectations:
            if not exp.session and exp.user is not None:
                variant = Event(dict(self))
                variant["user_id"] = exp.user
                _register_variant(variant, False)

        try:
            done, _pending = await self._timed_wait(
                asyncio.wait([future], timeout=timeout), f"select:{len(expectations)}"
            )
        finally:
            # 无论命中 / 超时 / 被取消，未消费的等待统一清理（已命中的取消为幂等空操作）
            for entry in entries:
                interaction.cancel(entry.key)

        if not done:
            return None, None

        return matched_index[0], future.result()

    async def aggregate(
        self,
        *parts: str,
        correlation_id: str | None = None,
        timeout: float | None = DEFAULT_AGGREGATE_TIMEOUT_SECS,
        on_timeout: str = "partial",
    ) -> "AggregateResult":
        """
        跨事件聚合：挂起等待全部部分到齐，由发起方执行融合（只执行一次）

        按 ``correlation_id`` 关联分散在多个事件 / 异步链路中的结果：其他事件
        或跨服 RPC 响应方经 :meth:`contribute` 投递各自的部分，本方法等待全部
        期望部分到齐后返回 :class:`~ErisPulse.Core.Event.aggregation.AggregateResult`。
        与各部分到达顺序无关——先到的投递在等待方注册前暂存，注册时自动合并。

        等待期间归属模块被卸载 / 适配器关闭 / 同关联 ID 被新等待取代 / 框架
        清理时，条目被取消并唤醒等待方，返回 ``status="cancelled"`` 的结论。

        同一事件内多个并行处理器同时调用且不传 ``correlation_id`` 时默认回退到
        同一事件 ``id``，后者会以 ``conflict`` 取消前者；并行场景须显式传入不同
        关联 ID。

        :param parts: 期望的部分名（至少一个，部分名不可为空串）
        :param correlation_id: 聚合关联 ID；None 时取 ``current_correlation_id``
            上下文，仍为空时取当前事件 ``id``
        :param timeout: 超时秒数；None 表示不限时
        :param on_timeout: 超时行为——``"partial"``（默认）返回降级结论
            （``result.complete`` 为 False，``result.missing`` 列出缺失部分）；
            ``"error"`` 抛出 :class:`AggregateTimeoutError`
        :return: 聚合结论（含 ``parts`` / ``missing`` / ``status``）
        :raises ValueError: 未提供任何部分名 / 含空部分名 / 缺少关联 ID / ``on_timeout`` 非法时
        :raises AggregateTimeoutError: ``on_timeout="error"`` 且等待超时时

        :example:
        >>> # 消息 A（发起方）：等 AI 结果与跨服 RPC 结果到齐后融合
        >>> cid = f"merge:{event.get('group_id')}:{event.get('message_id')}"
        >>> result = await event.aggregate("ai", "rpc", correlation_id=cid, timeout=DEFAULT_AGGREGATE_TIMEOUT_SECS)
        >>> if result.complete:
        ...     await event.reply(f"{result['ai']} + {result['rpc']}")
        ... else:
        ...     await event.reply(f"未到齐（缺少 {','.join(result.missing)}）")
        """
        if not parts or any(not part for part in parts):
            raise ValueError(i18n.t("core.aggregation.requires_parts"))
        if on_timeout not in ("partial", "error"):
            raise ValueError(
                i18n.t("core.aggregation.invalid_on_timeout", value=on_timeout)
            )
        cid = correlation_id or current_correlation_id.get() or str(self.get("id") or "")
        if not cid:
            raise ValueError(i18n.t("core.aggregation.requires_correlation_id"))

        entry = aggregation.open(self, cid, parts)
        token = current_correlation_id.set(cid)
        try:
            if entry.settled and entry.result is not None:
                result = entry.result
            else:
                result = await self._timed_wait(
                    parked_wait(aggregation.wait(entry, timeout)), f"aggregate:{cid}"
                )
        finally:
            current_correlation_id.reset(token)
            aggregation.abandon(entry)
        if on_timeout == "error" and result.timed_out:
            raise AggregateTimeoutError(correlation_id=cid, missing=result.missing)
        return result

    def contribute(
        self,
        part: str,
        value: Any = None,
        *,
        correlation_id: str | None = None,
    ) -> bool:
        """
        投递跨事件聚合的一部分结果（只投递不等待）

        响应方（另一条消息的处理器 / 跨服 RPC 回调 / 定时任务）用本方法把结果
        交给发起方的聚合条目。等待方尚未注册时暂存（记录归属与事件平台，卸载 /
        停平台时一并清理），注册时自动合并；同一轮内同一部分重复投递返回 False；
        条目已结算后再次投递开启下一轮聚合（旧结论清除）。

        :param part: 部分名（与发起方 ``aggregate()`` 的期望部分名一致）
        :param value: 部分结果值
        :param correlation_id: 聚合关联 ID；None 时取 ``current_correlation_id``
            上下文（可经 ``restore_context(bundle)`` 恢复），仍为空时取当前事件 ``id``
        :return: 是否被接受
        :raises ValueError: 部分名为空 / 缺少关联 ID 时

        :example:
        >>> # 消息 B（响应方）：投递 RPC 结果，不等待
        >>> event.contribute("rpc", rpc_result, correlation_id=cid)
        """
        if not part:
            raise ValueError(i18n.t("core.aggregation.requires_parts"))
        cid = correlation_id or current_correlation_id.get() or str(self.get("id") or "")
        if not cid:
            raise ValueError(i18n.t("core.aggregation.requires_correlation_id"))

        platform = self.get("platform") or None
        return aggregation.contribute(cid, part, value, platform=platform)

    def message_tx(self) -> "_MessageTx":
        """
        开启消息事务

        事务内的所有出站发送（reply / Send DSL）自动记入回执账本；
        以异常退出事务时，已发送的消息按逆序自动撤回。

        撤回是**能力感知**的：适配器未实现 ``delete_message`` 时跳过撤回
        （账本仍正常记录），平台不支持撤回的消息不报错。

        :return: 异步上下文管理器

        :example:
        >>> async with event.message_tx():
        ...     await event.reply("正在处理，请稍候")
        ...     result = await do_something()
        ...     await event.reply(f"完成: {result}")
        >>> # do_something() 抛出异常时，前面两条消息自动撤回

        {!--< tips >!--}
        嵌套事务各自独立记账；事务外发送不记账（零开销）。
        {!--< /tips >!--}
        """
        return _MessageTx()

    def to_dict(self) -> dict[str, Any]:
        """
        转换为字典（过滤内部键）

        过滤以 ``_`` 开头的内部键（如 ``_processed``/``_propagation_stopped``），
        只返回事件数据。

        :return: 事件数据字典
        """
        return {k: v for k, v in self.items() if not k.startswith("_")}

    def is_processed(self) -> bool:
        """
        是否已被处理

        :return: 是否已被处理
        """
        return self.get("_processed", False)

    def mark_processed(self, claim: bool = True, stop: bool = True) -> None:
        """
        标记事件为已处理

        认领与阻断是两个**正交**的语义，可独立控制：

        - **认领（claim）**：标记事件已被本处理器处理（写入 ``_processed``）。
          命令分发器看到已认领的事件会跳过去重，避免同一消息被多个命令处理器
          重复处理。典型场景：命令匹配成功后认领，阻止命令分发器再介入。
        - **阻断（stop）**：阻止事件向更低优先级处理器传播（写入
          ``_propagation_stopped``）。低优先级处理器（如 ``on_message``）将不再
          看到该事件。典型场景：高优先级处理器已完整处理事件，不希望低优先级再执行。

        参数组合：
        - ``mark_processed()``：认领 + 阻断（默认）
        - ``mark_processed(stop=False)``：仅认领，不阻断 —— 事件继续流向低优先级观察者
        - ``mark_processed(claim=False)``：仅阻断，不认领 —— 低优先级不执行，但不做去重

        :param claim: 是否认领事件（标记已处理，命令分发去重）（默认 True）
        :param stop: 是否阻断向低优先级处理器传播（默认 True）

        :example:
        >>> event.mark_processed()            # 认领 + 阻断（默认）
        >>> event.mark_processed(stop=False)  # 仅认领，低优先级仍能看到
        >>> event.mark_processed(claim=False) # 仅阻断，不标记已处理
        """
        if claim:
            self["_processed"] = True
        if stop:
            self["_propagation_stopped"] = True

    def done(self, claim: bool = True, stop: bool = True) -> None:
        """
        标记事件完成（:meth:`mark_processed` 的别名）

        与 :meth:`mark_processed` 完全等价，提供更简洁的写法。

        :param claim: 是否认领事件（标记已处理，命令分发去重）（默认 True）
        :param stop: 是否阻断向低优先级处理器传播（默认 True）

        :example:
        >>> @command("help")
        ... async def help_cmd(event):
        ...     event.done()            # 认领 + 阻断（命令处理完的标准做法）
        >>>
        >>> @message.on_message(priority=50)
        ... async def observer(event):
        ...     event.done(stop=False)  # 仅认领，低优先级仍能看到（日志/统计）
        >>>
        >>> @message.on_message(priority=100)
        ... async def firewall(event):
        ...     if denied(event):
        ...         event.done(claim=False)  # 仅阻断，不标记已处理
        """
        self.mark_processed(claim=claim, stop=stop)

    def is_stopped(self) -> bool:
        """
        事件传播是否已被阻断（是否已停止向低优先级处理器传播）

        对应 ``done(stop=True)`` / ``mark_processed(stop=True)`` 的阻断效果。

        :return: 是否已阻断传播
        """
        return self.get("_propagation_stopped", False)

    # ==================== 魔术方法 ====================

    def __getattribute__(self, name: str) -> Any:
        """
        属性查找优先级:
        1. 当前平台的注册方法覆写（优先于内置方法）
        2. 通配符 "*" 平台的注册方法
        3. 内置方法/属性（正常解析）

        :param name: str - 属性名
        :return: Any - 属性值
        """
        platform = dict.get(self, "platform", "")
        # 不可哈希的 platform（适配器违规塞 None/dict）按缺失处理，不击穿属性查找
        if not isinstance(platform, str):
            platform = ""
        # 1. 当前平台特定方法
        platform_methods = _platform_event_methods.get(platform)
        if platform_methods and name in platform_methods:
            func = platform_methods[name]
            return func.__get__(self, type(self))
        # 2. 通配符方法
        wildcard_methods = _platform_event_methods.get("*")
        if wildcard_methods and name in wildcard_methods:
            func = wildcard_methods[name]
            return func.__get__(self, type(self))

        return object.__getattribute__(self, name)

    def __getattr__(self, name: str) -> Any:
        """
        属性查找优先级:
        1. 当前平台的扩展方法
        2. 通配符 "*" 平台的扩展方法
        3. 字典键访问（点式访问 event.platform 等）

        :param name: str - 属性名
        :return: Any - 属性值
        :raises AttributeError: 属性不存在
        """
        platform = dict.get(self, "platform", "")
        # 1. 当前平台特定方法
        if (
            platform_methods := _platform_event_methods.get(platform)
        ) and name in platform_methods:
            func = platform_methods[name]
            return func.__get__(self, type(self))

        # 2. 通配符方法
        if (
            wildcard_methods := _platform_event_methods.get("*")
        ) and name in wildcard_methods:
            func = wildcard_methods[name]
            return func.__get__(self, type(self))

        # 3. 兜底：字典键访问
        try:
            return self[name]
        except KeyError as _err:
            raise AttributeError(
                f"'{self.__class__.__name__}' object has no attribute '{name}'"
            ) from _err

    def __dir__(self) -> list[str]:
        """
        让 dir(event) 包含当前平台和通配符注册的扩展方法名
        """
        names = super().__dir__()
        # 添加当前平台的扩展方法名
        platform = dict.get(self, "platform", "")
        platform_methods = _platform_event_methods.get(platform)
        if platform_methods:
            names = list(names) + list(platform_methods.keys())
        # 添加通配符平台的扩展方法名
        wildcard_methods = _platform_event_methods.get("*")
        if wildcard_methods:
            names = list(names) + list(wildcard_methods.keys())
        return sorted(set(names))

    def __repr__(self) -> str:
        """
        字符串表示

        :return: 字符串表示
        """
        event_type = self.get_type()
        detail_type = self.get_detail_type()
        platform = self.get_platform()
        return (
            f"Event(type={event_type}, detail_type={detail_type}, platform={platform})"
        )


__all__ = [
    "CONFIRM_NO_WORDS",
    "CONFIRM_YES_WORDS",
    "Conversation",
    "Event",
    "Expectation",
    "_builtin_choose",
    "_builtin_collect",
    "_builtin_confirm",
    # 内置交互式方法实现（供平台 Mixin 覆写时调用）
    "_builtin_wait_reply",
    "get_platform_event_methods",
    "register_event_method",
    # 平台事件方法注册
    "register_event_mixin",
    "unregister_event_method",
    "unregister_platform_event_methods",
]
