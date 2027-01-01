"""
ErisPulse 标准 API 动作 DSL 模块

提供 ApiDSL——OneBot12 标准 API 动作的强类型 DSL 基类，由适配器基类的
``Api`` 内嵌类继承使用；``ErisPulse.Core.Bases.adapter`` 对其 re-export，
既有导入路径（``ErisPulse.Core.Bases.adapter.ApiDSL`` / ``ErisPulse.Core.Bases.ApiDSL``）不变。

{!--< tips >!--}
1. 标准方法默认委托给 ``adapter.call_api(action_name, ...)``，适配器可按需覆盖
2. 使用 ``adapter.Api.Using("bot1").get_user_info("123")`` 指定 Bot 账号
3. 平台扩展动作通过 ``call("prefix.action", **params)`` 调用
{!--< /tips >!--}
"""

import asyncio
import inspect
import itertools
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable
from typing import TYPE_CHECKING, Any, Self

from ...runtime.context import current_trace_id, get_current_event_account, get_current_owner
from ...runtime.metrics import metrics
from ..constants import (
    FILE_ID_PREFIX,
    RECORDS_PARAM_MAX_CHARS,
    RECORDS_PARAM_MAX_COUNT,
    RETCODE_BAD_REQUEST,
    RETCODE_NOT_IMPLEMENTED,
    RETCODE_SDK_FAILURE,
    RETCODE_UNSUPPORTED_PARAM,
)
from ..file import file as file_manager
from ..i18n import i18n
from ..lifecycle import lifecycle
from ..logger import logger
from .errors import FileError, FileNotFoundError
from .send_builder import BatchContext, _BatchDriver, _BatchOptions
from .send_rules import _invoke_callback, _is_success, apply_send_rules

if TYPE_CHECKING:
    from .adapter import BaseAdapter

# api.call 参数摘要的敏感键模式：命中即以掩码替换值（不截断展示原文）
_SECRET_PARAM_RE = re.compile(
    r"token|password|passwd|secret|authorization|credential|api_?key|access_?key",
    re.IGNORECASE,
)


def _code_string_constants(code) -> set:
    """递归收集代码对象引用的字符串常量（探测 **params 内的字段消费）"""
    out = set()
    for const in code.co_consts:
        if isinstance(const, str):
            out.add(const)
        elif hasattr(const, "co_consts"):
            out |= _code_string_constants(const)
    return out


def _call_account_mode(adapter) -> str:
    """
    探测适配器 call_api 消费账户字段的方式

    返回 ``account_id``（标准名）/ ``_account_id``（旧名）/ ``none``（不消费），
    结果按适配器类缓存。签名只有 ``**params`` 的适配器继续扫描函数体常量，
    覆盖在内部 ``params.pop("account_id")`` 的实现。

    :param adapter: 适配器实例
    :return: 账户字段名模式
    """
    cls = adapter.__class__
    mode = getattr(cls, "_ep_call_account_mode", None)
    if mode is not None:
        return mode
    mode = "none"
    try:
        fn = cls.call_api
        names = set(inspect.signature(fn).parameters)
        if "account_id" in names:
            mode = "account_id"
        elif "_account_id" in names:
            mode = "_account_id"
        else:
            consts = _code_string_constants(fn.__code__)
            if "account_id" in consts:
                mode = "account_id"
            elif "_account_id" in consts:
                mode = "_account_id"
    except (TypeError, ValueError, AttributeError) as e:
        adapter._get_logger().debug(f"call_api account probe failed on {cls.__name__}: {e!r}")
    try:
        cls._ep_call_account_mode = mode
    except Exception as e:
        adapter._get_logger().debug(f"account mode cache write failed on {cls.__name__}: {e!r}")
    return mode


def _warn_account_unconsumed(adapter) -> None:
    """适配器不消费账户字段时提示一次（每个适配器类仅一次）"""
    cls = adapter.__class__
    if getattr(cls, "_ep_account_warned", False):
        return
    try:
        cls._ep_account_warned = True
        adapter._get_logger().warning(
            i18n.t(
                "core.adapter.call_api_account_unconsumed",
                platform=getattr(adapter, "_platform", "") or cls.__name__,
            )
        )
    except Exception as e:
        adapter._get_logger().debug(f"account unconsumed warning failed: {e!r}")


def _adapt_account_param(adapter, params: dict) -> dict:
    """
    按适配器实现改写标准账户字段名（兼容旧适配器）

    - 标准实现（消费 ``account_id``）：原样传递
    - 旧实现（只有 ``_account_id``）：改写为旧名，``Using()`` 继续生效
    - 完全不消费：剔除字段避免泄漏到平台参数，并提示一次 WARNING

    :param adapter: 适配器实例
    :param params: 已合并 api_context 的动作参数
    :return: 改写后的参数
    """
    if "account_id" not in params:
        return params
    mode = _call_account_mode(adapter)
    if mode == "_account_id":
        params["_account_id"] = params.pop("account_id")
    elif mode == "none":
        params.pop("account_id", None)
        _warn_account_unconsumed(adapter)
    return params


class ApiDSL:
    """
    标准 API 动作 DSL 基类

    提供 OneBot12 标准动作的强类型方法，模块开发者只需面向标准接口编程，
    由适配器负责映射到平台原生 API。

    与 SendDSL（消息发送）、RequestDSL（请求操作）并行。覆盖 OneBot12 标准
    动作中的用户 / 群组 / 频道（Guild）/ 消息管理 / 元（Meta）常规接口，以及
    文件资源动作（upload_file / get_file 框架默认可用，分片委托适配器实现）；
    唯一例外是 ``send_message``——由 ``SendDSL.Raw_ob12`` 承担，不在本类重复。

    {!--< tips >!--}
    1. 标准方法默认委托给 ``adapter.call_api(action_name, ...)``，适配器可按需覆盖
    2. 使用 ``adapter.Api.Using("bot1").get_user_info("123")`` 指定 Bot 账号
    3. 平台扩展动作通过 ``call("prefix.action", **params)`` 调用
    4. 所有方法返回标准 API 响应格式（status / retcode / data / message_id / message）
    5. 适配器可覆盖单个标准方法以映射到平台 API，无需全部实现
    6. 分片动作按阶段拆分为 prepare / transfer / finish 三个方法（见各自文档）
    7. 多账号 / 多参数批量调用用 ``ToMany()``：动作参数中的列表值展开为多次调用
    {!--< /tips >!--}
    """

    def __init__(
        self,
        adapter: "BaseAdapter",
        account_id: str | None = None,
    ):
        """
        初始化标准 API 动作 DSL

        :param adapter: 所属适配器实例
        :param account_id: 执行操作的 Bot 账号（可选）
        """
        self._adapter = adapter
        self._account_id = account_id

    def Using(self, account_id: str | int) -> "Self":
        """
        指定执行操作的 Bot 账号

        :param account_id: 账号标识
        :return: 新的 ApiDSL 实例

        :example:
        >>> info = await adapter.myplatform.Api.Using("bot1").get_user_info("123")
        """
        return self.__class__(self._adapter, str(account_id))

    def ToMany(self) -> "ApiManyBuilder":
        """
        进入批量扇出构建模式，返回 :class:`ApiManyBuilder`

        ``Using`` 每调用一次是一个执行账号；动作调用中取值为列表 / 元组的关键字参数
        展开为多个取值，与账号维度做笛卡尔积逐条调用。每次调用经 ``_api_call`` 标准
        链路（作用域判定、影子拦截、指标、``api.call``）。列表值需按字面传递时用
        :func:`literal` 标记。

        :return: :class:`ApiManyBuilder` 实例

        :example:
        >>> await (adapter.Api.ToMany()
        ...         .Using("bot1").Using("bot2")
        ...         .Concurrency(4)
        ...         .get_user_info(user_id=["1", "2", "3"])   # 2 账号 × 3 用户 = 6 次
        ...         .get_group_list())                         # 2 账号 = 2 次
        """
        return ApiManyBuilder(self)

    @property
    def api_context(self) -> dict:
        """
        获取当前 API 操作上下文

        account_id 优先取显式 ``Using()`` 指定值；未指定时兜底当前事件分发
        链路的触发账户（无事件上下文时为 None）。

        :return: 包含 account_id 的字典
        """
        account_id = self._account_id
        if account_id is None:
            account_id = get_current_event_account() or None
        return {
            "account_id": account_id,
        }

    def _merge_context(self, params: dict) -> dict:
        """
        将 api_context 合并到参数字典

        优先级：业务参数显式传入的 account_id > ``Using()`` > 事件分发链路兜底。

        :param params: 业务参数
        :return: 合并后的参数字典
        """
        merged = dict(params)
        if "account_id" in merged:
            return merged
        account_id = self.api_context.get("account_id")
        if account_id is not None:
            merged["account_id"] = account_id
        return merged

    def _redact_params(self, params: dict[str, Any]) -> dict[str, str]:
        """
        {!--< internal-use >!--}
        API 调用参数的有界脱敏摘要（api.call 载荷用）

        键名保留、值转字符串并截断（:data:`RECORDS_PARAM_MAX_CHARS`）、最多收录
        :data:`RECORDS_PARAM_MAX_COUNT` 个；键名命中敏感模式（token / password /
        secret / authorization / credential / api_key 等）时值以掩码替换。

        :param params: 动作参数（已合并账户字段）
        :return: 脱敏后的键值摘要
        """
        summary: dict[str, str] = {}
        for key, value in list(params.items())[:RECORDS_PARAM_MAX_COUNT]:
            text = "***" if _SECRET_PARAM_RE.search(str(key)) else str(value)
            summary[str(key)] = text[:RECORDS_PARAM_MAX_CHARS]
        return summary

    def _emit_api_call(
        self,
        action: str,
        params: dict[str, Any],
        status: str,
        started: float,
        error: str = "",
    ) -> None:
        """
        {!--< internal-use >!--}
        发射 ``api.call`` 生命周期事件（观测类后台发射，无监听者时零开销）

        载荷为事件台账（``Core/records``）与审计类钩子的统一数据源：
        ``{action, platform, status, duration_ms, params, trace_id, module, error?}``。

        :param action: 动作名
        :param params: 动作参数（载荷内做脱敏摘要）
        :param status: ok / failed / denied
        :param started: 调用起点（``time.perf_counter()``）
        :param error: 失败原因（仅 failed 时非空）
        """
        if not lifecycle.has_handlers("api.call"):
            return
        payload: dict[str, Any] = {
            "action": action,
            "platform": getattr(self._adapter, "_platform", "") or "",
            "status": status,
            "duration_ms": round((time.perf_counter() - started) * 1000.0, 1),
            "params": self._redact_params(params),
            "trace_id": current_trace_id.get() or "",
            "module": get_current_owner() or "",
        }
        if error:
            payload["error"] = error[:RECORDS_PARAM_MAX_CHARS]
        lifecycle.fire("api.call", payload)

    async def _api_call(
        self,
        action: str,
        *,
        _default: "Callable[[dict[str, Any]], Awaitable[dict[str, Any]]] | None" = None,
        **params: Any,
    ) -> dict[str, Any]:
        """
        {!--< internal-use >!--}
        API 动作统一授权入口

        先经作用域出站维度检查（scope.actions.<owner>.api）：
        模块被限制时直接返回标准拒绝响应，不发起网络请求；
        owner 为空（框架层调用）或未配置限制时正常委托 ``call_api``。
        name 传标准动作名，支持动作级细粒度规则（如仅放行 get_* 查询类）。
        传入 ``_default`` 时以框架默认实现替代 ``call_api``（授权 / 影子
        拦截 / 观测事件路径不变）。
        调用完成（含拒绝与失败）后发射 ``api.call`` 生命周期事件。

        :param action: OneBot12 标准动作名或平台扩展动作名
        :param _default: 框架默认实现（接收合并后的参数字典，返回标准响应）
        :param params: 动作参数（已合并 api_context）
        :return: 标准 API 响应
        """
        from ..scope import scope as _scope

        # 延迟导入：_action_denied_response 定义在 adapter.py（供三个 DSL 共用），避免模块级循环导入
        from .adapter import _action_denied_response

        if not _scope.is_action_allowed(get_current_owner() or "", "api", name=action):
            self._emit_api_call(action, params, "denied", time.perf_counter())
            return await _action_denied_response(self._adapter, "api")

        # 影子模块 Api 拦截（方向十一）：影子 owner 的 API 调用不触网，记入
        # 影子账本；返回成功形状的假响应（数据体为 None，真实调用不可得）
        _shadow_owner = get_current_owner()
        if _shadow_owner:
            from ..ownership import ownership as _ownership

            if _ownership.is_shadow(_shadow_owner):
                from ..shadow import shadow_ledger

                shadow_ledger.record(
                    _shadow_owner,
                    {
                        "kind": "api",
                        "platform": getattr(self._adapter, "_platform", "") or "",
                        "method": action,
                        "params": {
                            k: str(v)[:120] for k, v in list(params.items())[:8]
                        },
                        "trace_id": current_trace_id.get(),
                    },
                )
                return self._adapter.make_response(
                    message="shadow (not called)",
                )

        params = _adapt_account_param(self._adapter, params)
        try:
            metrics.inc("adapter.api.total")
            metrics.inc(f"adapter.api.{action}")
        except Exception as e:
            logger.debug(f"api metrics inc failed: {e!r}")

        started = time.perf_counter()
        try:
            if _default is not None:
                response = await _default(params)
            else:
                response = await self._adapter.call_api(action, **params)
        except Exception as e:
            self._emit_api_call(action, params, "failed", started, error=str(e))
            raise
        self._emit_api_call(
            action,
            params,
            str(response.get("status", "ok")) if isinstance(response, dict) else "ok",
            started,
        )
        return response

    # ==================== 用户相关动作 ====================

    async def get_self_info(self) -> dict[str, Any]:
        """
        获取机器人自身信息

        :return: 标准响应，data 包含 user_id / user_name / user_displayname

        :example:
        >>> result = await adapter.myplatform.Api.get_self_info()
        >>> my_name = result["data"]["user_name"]
        """
        return await self._api_call("get_self_info", **self._merge_context({}))

    async def get_user_info(self, user_id: str) -> dict[str, Any]:
        """
        获取用户信息

        :param user_id: 用户 ID（可以是好友，也可以是陌生人）
        :return: 标准响应，data 包含 user_id / user_name / user_displayname / user_remark

        :example:
        >>> result = await adapter.myplatform.Api.get_user_info("123456")
        >>> user_name = result["data"]["user_name"]
        """
        return await self._api_call("get_user_info", **self._merge_context({"user_id": str(user_id)}))

    async def get_friend_list(self) -> dict[str, Any]:
        """
        获取好友列表

        :return: 标准响应，data 为好友信息列表

        :example:
        >>> result = await adapter.myplatform.Api.get_friend_list()
        >>> friends = result["data"]
        """
        return await self._api_call("get_friend_list", **self._merge_context({}))

    # ==================== 群组相关动作 ====================

    async def get_group_info(self, group_id: str) -> dict[str, Any]:
        """
        获取群信息

        :param group_id: 群 ID
        :return: 标准响应，data 包含 group_id / group_name

        :example:
        >>> result = await adapter.myplatform.Api.get_group_info("123456")
        >>> group_name = result["data"]["group_name"]
        """
        return await self._api_call("get_group_info", **self._merge_context({"group_id": str(group_id)}))

    async def get_group_list(self) -> dict[str, Any]:
        """
        获取群列表

        :return: 标准响应，data 为群信息列表

        :example:
        >>> result = await adapter.myplatform.Api.get_group_list()
        >>> groups = result["data"]
        """
        return await self._api_call("get_group_list", **self._merge_context({}))

    async def get_group_member_info(self, group_id: str, user_id: str) -> dict[str, Any]:
        """
        获取群成员信息

        :param group_id: 群 ID
        :param user_id: 用户 ID
        :return: 标准响应，data 包含 user_id / user_name / user_displayname

        :example:
        >>> result = await adapter.myplatform.Api.get_group_member_info("123", "456")
        >>> member = result["data"]
        """
        return await self._api_call(
            "get_group_member_info", **self._merge_context({"group_id": str(group_id), "user_id": str(user_id)})
        )

    async def get_group_member_list(self, group_id: str) -> dict[str, Any]:
        """
        获取群成员列表

        :param group_id: 群 ID
        :return: 标准响应，data 为群成员信息列表

        :example:
        >>> result = await adapter.myplatform.Api.get_group_member_list("123456")
        >>> members = result["data"]
        """
        return await self._api_call("get_group_member_list", **self._merge_context({"group_id": str(group_id)}))

    async def set_group_name(self, group_id: str, group_name: str) -> dict[str, Any]:
        """
        设置群名称

        :param group_id: 群 ID
        :param group_name: 新群名称
        :return: 标准响应

        :example:
        >>> await adapter.myplatform.Api.set_group_name("123456", "新群名")
        """
        return await self._api_call(
            "set_group_name", **self._merge_context({"group_id": str(group_id), "group_name": group_name})
        )

    async def leave_group(self, group_id: str) -> dict[str, Any]:
        """
        退出群

        :param group_id: 群 ID
        :return: 标准响应

        :example:
        >>> await adapter.myplatform.Api.leave_group("123456")
        """
        return await self._api_call("leave_group", **self._merge_context({"group_id": str(group_id)}))

    # ==================== 频道（Guild）相关动作 ====================

    async def get_guild_info(self, guild_id: str) -> dict[str, Any]:
        """
        获取频道（服务器）信息

        :param guild_id: 频道 ID
        :return: 标准响应，data 包含 guild_id / guild_name

        :example:
        >>> result = await adapter.myplatform.Api.get_guild_info("100001")
        >>> guild_name = result["data"]["guild_name"]
        """
        return await self._api_call("get_guild_info", **self._merge_context({"guild_id": str(guild_id)}))

    async def get_guild_list(self) -> dict[str, Any]:
        """
        获取频道（服务器）列表

        :return: 标准响应，data 为 list[get_guild_info 响应]

        :example:
        >>> result = await adapter.myplatform.Api.get_guild_list()
        >>> guilds = result["data"]
        """
        return await self._api_call("get_guild_list", **self._merge_context({}))

    async def set_guild_name(self, guild_id: str, guild_name: str) -> dict[str, Any]:
        """
        设置频道（服务器）名称

        :param guild_id: 频道 ID
        :param guild_name: 新的频道名称
        :return: 标准响应

        :example:
        >>> await adapter.myplatform.Api.set_guild_name("100001", "新频道名")
        """
        return await self._api_call(
            "set_guild_name",
            **self._merge_context({"guild_id": str(guild_id), "guild_name": guild_name}),
        )

    async def get_guild_member_info(self, guild_id: str, user_id: str) -> dict[str, Any]:
        """
        获取频道（服务器）成员信息

        :param guild_id: 频道 ID
        :param user_id: 用户 ID
        :return: 标准响应，data 包含 user_id / user_name / user_displayname

        :example:
        >>> result = await adapter.myplatform.Api.get_guild_member_info("100001", "123456")
        >>> display_name = result["data"]["user_displayname"]
        """
        return await self._api_call(
            "get_guild_member_info",
            **self._merge_context({"guild_id": str(guild_id), "user_id": str(user_id)}),
        )

    async def get_guild_member_list(self, guild_id: str) -> dict[str, Any]:
        """
        获取频道（服务器）成员列表

        :param guild_id: 频道 ID
        :return: 标准响应，data 为 list[get_guild_member_info 响应]

        :example:
        >>> result = await adapter.myplatform.Api.get_guild_member_list("100001")
        >>> members = result["data"]
        """
        return await self._api_call("get_guild_member_list", **self._merge_context({"guild_id": str(guild_id)}))

    async def leave_guild(self, guild_id: str) -> dict[str, Any]:
        """
        退出频道（服务器）

        :param guild_id: 频道 ID
        :return: 标准响应

        :example:
        >>> await adapter.myplatform.Api.leave_guild("100001")
        """
        return await self._api_call("leave_guild", **self._merge_context({"guild_id": str(guild_id)}))

    async def get_channel_info(self, guild_id: str, channel_id: str) -> dict[str, Any]:
        """
        获取频道下的子频道信息

        :param guild_id: 频道（服务器）ID
        :param channel_id: 子频道 ID
        :return: 标准响应，data 包含 channel_id / channel_name

        :example:
        >>> result = await adapter.myplatform.Api.get_channel_info("100001", "200001")
        >>> channel_name = result["data"]["channel_name"]
        """
        return await self._api_call(
            "get_channel_info",
            **self._merge_context({"guild_id": str(guild_id), "channel_id": str(channel_id)}),
        )

    async def get_channel_list(self, guild_id: str, *, joined_only: bool = False) -> dict[str, Any]:
        """
        获取频道下的子频道列表

        :param guild_id: 频道（服务器）ID
        :param joined_only: 仅返回已加入的子频道（默认 False）
        :return: 标准响应，data 为 list[get_channel_info 响应]

        :example:
        >>> result = await adapter.myplatform.Api.get_channel_list("100001")
        >>> channels = result["data"]
        """
        return await self._api_call(
            "get_channel_list",
            **self._merge_context({"guild_id": str(guild_id), "joined_only": bool(joined_only)}),
        )

    async def set_channel_name(self, guild_id: str, channel_id: str, channel_name: str) -> dict[str, Any]:
        """
        设置子频道名称

        :param guild_id: 频道（服务器）ID
        :param channel_id: 子频道 ID
        :param channel_name: 新的子频道名称
        :return: 标准响应

        :example:
        >>> await adapter.myplatform.Api.set_channel_name("100001", "200001", "新子频道名")
        """
        return await self._api_call(
            "set_channel_name",
            **self._merge_context(
                {"guild_id": str(guild_id), "channel_id": str(channel_id), "channel_name": channel_name}
            ),
        )

    async def get_channel_member_info(self, guild_id: str, channel_id: str, user_id: str) -> dict[str, Any]:
        """
        获取子频道成员信息

        :param guild_id: 频道（服务器）ID
        :param channel_id: 子频道 ID
        :param user_id: 用户 ID
        :return: 标准响应，data 包含 user_id / user_name / user_displayname

        :example:
        >>> result = await adapter.myplatform.Api.get_channel_member_info("100001", "200001", "123456")
        """
        return await self._api_call(
            "get_channel_member_info",
            **self._merge_context({"guild_id": str(guild_id), "channel_id": str(channel_id), "user_id": str(user_id)}),
        )

    async def get_channel_member_list(self, guild_id: str, channel_id: str) -> dict[str, Any]:
        """
        获取子频道成员列表

        :param guild_id: 频道（服务器）ID
        :param channel_id: 子频道 ID
        :return: 标准响应，data 为 list[get_channel_member_info 响应]

        :example:
        >>> result = await adapter.myplatform.Api.get_channel_member_list("100001", "200001")
        >>> members = result["data"]
        """
        return await self._api_call(
            "get_channel_member_list",
            **self._merge_context({"guild_id": str(guild_id), "channel_id": str(channel_id)}),
        )

    async def leave_channel(self, guild_id: str, channel_id: str) -> dict[str, Any]:
        """
        退出子频道

        :param guild_id: 频道（服务器）ID
        :param channel_id: 子频道 ID
        :return: 标准响应

        :example:
        >>> await adapter.myplatform.Api.leave_channel("100001", "200001")
        """
        return await self._api_call(
            "leave_channel",
            **self._merge_context({"guild_id": str(guild_id), "channel_id": str(channel_id)}),
        )

    # ==================== 消息管理动作 ====================

    async def delete_message(self, message_id: str) -> dict[str, Any]:
        """
        撤回 / 删除消息

        :param message_id: 消息 ID
        :return: 标准响应

        :example:
        >>> await adapter.myplatform.Api.delete_message("msg_123456")
        """
        return await self._api_call("delete_message", **self._merge_context({"message_id": str(message_id)}))

    # ==================== 文件相关动作 ====================

    async def upload_file(
        self,
        *,
        type: str,
        name: str,
        url: str | None = None,
        path: str | None = None,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        sha256: str | None = None,
    ) -> dict[str, Any]:
        """
        上传文件到资源库（OB12 文件资源模型）

        先透传适配器实现；适配器返回 ``10002 Unsupported Action`` 时由框架
        默认文件后端（``sdk.file``）兜底存储，返回 ``ep:<sha256>`` 形态的
        file_id（同内容同 id）。无需任何能力声明标记。
        ``ErisPulse.file.enabled = false`` 时仅透传适配器。

        :param type: 上传方式（``url`` / ``path`` / ``data``）
        :param name: 文件名（如 ``foo.jpg``）
        :param url: 文件 URL（``type="url"`` 时必须传入）
        :param path: 文件路径（``type="path"`` 时必须传入）
        :param data: 文件数据（``type="data"`` 时必须传入）
        :param headers: 下载 URL 时附加的 HTTP 请求头（可选）
        :param sha256: 文件数据的 SHA256 校验和（可选）
        :return: 标准响应，data 包含 file_id

        :example:
        >>> result = await adapter.Api.upload_file(type="url", name="logo.jpg", url="https://example.com/logo.jpg")
        >>> file_id = result["data"]["file_id"]
        """
        params: dict[str, Any] = {"type": type, "name": name}
        if url is not None:
            params["url"] = url
        if path is not None:
            params["path"] = path
        if data is not None:
            params["data"] = data
        if headers is not None:
            params["headers"] = headers
        if sha256 is not None:
            params["sha256"] = sha256
        merged = self._merge_context(params)
        if not file_manager.enabled:
            return await self._api_call("upload_file", **merged)
        response = await self._api_call("upload_file", **merged)
        if isinstance(response, dict) and response.get("retcode") == RETCODE_NOT_IMPLEMENTED:
            return await self._upload_file_default(merged)
        return response

    async def get_file(self, file_id: str, type: str | None = None) -> dict[str, Any]:
        """
        从资源库获取文件（OB12 文件资源模型）

        ``ep:`` 前缀的框架 file_id 由框架默认文件后端解析（不论当前适配器）；
        平台原生 id 透传产生它的适配器实现，适配器不支持时返回 10002
        （框架无法解析平台 id，不兜底）。不支持指定获取方式时返回 10004
        （不产出不可访问的 URL / 路径；框架本地后端支持 ``path`` / ``data``）。

        ``type`` 缺省语义按 file_id 来源对齐：框架 ``ep:`` id 默认 ``data``
        （本地后端不产出 URL，默认即可取到内容）；平台原生 id 默认 ``url``
        （保持平台动作既有契约）。显式传入 ``type="url"`` 解析 ``ep:`` id
        仍返回 10004。

        :param file_id: 文件 ID
        :param type: 获取方式（``url`` / ``path`` / ``data``）；缺省按来源取默认值
        :return: 标准响应，data 包含 name / sha256 / url 或 path 或 data

        :example:
        >>> result = await adapter.myplatform.Api.get_file("file_abc", "url")
        >>> download_url = result["data"]["url"]
        >>> content = await adapter.Api.get_file("ep:...")  # 框架 id 默认 data
        """
        fid = str(file_id)
        is_framework = fid.startswith(FILE_ID_PREFIX)
        resolved_type = type if type is not None else ("data" if is_framework else "url")
        merged = self._merge_context({"file_id": fid, "type": resolved_type})
        if is_framework:
            return await self._api_call("get_file", _default=self._get_file_default, **merged)
        return await self._api_call("get_file", **merged)

    async def _upload_file_default(self, params: dict[str, Any]) -> dict[str, Any]:
        """
        {!--< internal-use >!--}
        upload_file 的框架默认实现（FileManager 存储，签发 ep: file_id）

        :param params: 动作参数（type / name / url / path / data / headers / sha256）
        :return: 标准响应；参数错误 10001，存储失败 34600
        """
        try:
            file_id = await file_manager.store(
                type=str(params.get("type", "")),
                name=str(params.get("name", "")),
                url=params.get("url"),
                path=params.get("path"),
                data=params.get("data"),
                headers=params.get("headers"),
                sha256=params.get("sha256"),
            )
        except (ValueError, FileNotFoundError) as e:
            return self._adapter.make_error(retcode=RETCODE_BAD_REQUEST, message=str(e))
        except FileError as e:
            return self._adapter.make_error(retcode=RETCODE_SDK_FAILURE, message=str(e))
        return self._adapter.make_response(data={"file_id": file_id})

    async def _get_file_default(self, params: dict[str, Any]) -> dict[str, Any]:
        """
        {!--< internal-use >!--}
        get_file 的框架默认实现（ep: file_id 由 FileManager 解析）

        :param params: 动作参数（file_id / type）
        :return: 标准响应；后端禁用 10002，获取方式不支持 10004，
            文件不存在 10001，解析失败 34600
        """
        if not file_manager.enabled:
            return self._adapter.make_error(
                retcode=RETCODE_NOT_IMPLEMENTED, message=i18n.t("core.file.disabled")
            )
        try:
            data = await file_manager.resolve(
                str(params.get("file_id", "")), str(params.get("type", "data"))
            )
        except ValueError as e:
            return self._adapter.make_error(retcode=RETCODE_UNSUPPORTED_PARAM, message=str(e))
        except FileNotFoundError as e:
            return self._adapter.make_error(retcode=RETCODE_BAD_REQUEST, message=str(e))
        except FileError as e:
            return self._adapter.make_error(retcode=RETCODE_SDK_FAILURE, message=str(e))
        return self._adapter.make_response(data=data)

    # ==================== 文件分片动作（大文件） ====================

    async def upload_file_fragmented_prepare(self, name: str, total_size: int) -> dict[str, Any]:
        """
        分片上传 · 准备阶段（OB12 文件资源模型，10002 时框架默认实现兜底）

        分片上传三步：``prepare`` → ``transfer``（循环，逐片调用）→ ``finish``。
        本方法为第一阶段，创建传输会话并返回 ``file_id``（后续阶段使用）。

        :param name: 文件名（如 ``foo.jpg``）
        :param total_size: 完整文件大小（字节）
        :return: 标准响应，data 包含 file_id（仅供传输阶段使用）

        :example:
        >>> r = await adapter.Api.upload_file_fragmented_prepare("foo.jpg", 1048576)
        >>> file_id = r["data"]["file_id"]
        """
        merged = self._merge_context({"stage": "prepare", "name": name, "total_size": int(total_size)})
        response = await self._api_call("upload_file_fragmented", **merged)
        if response.get("retcode") == RETCODE_NOT_IMPLEMENTED:
            return await self._upload_file_fragmented_default(merged)
        return response

    async def upload_file_fragmented_transfer(self, file_id: str, offset: int, data: bytes) -> dict[str, Any]:
        """
        分片上传 · 传输阶段（OB12 文件资源模型，10002 时框架默认实现兜底）

        将文件按字节偏移逐片写入：``offset`` 从 0 开始，每片长度为 ``len(data)``。

        :param file_id: prepare 阶段返回的文件 ID
        :param offset: 本次分片的字节偏移
        :param data: 本次分片数据
        :return: 标准响应

        :example:
        >>> await adapter.Api.upload_file_fragmented_transfer(file_id, 0, chunk)
        >>> await adapter.Api.upload_file_fragmented_transfer(file_id, len(chunk), next_chunk)
        """
        merged = self._merge_context(
            {"stage": "transfer", "file_id": file_id, "offset": int(offset), "data": data}
        )
        response = await self._api_call("upload_file_fragmented", **merged)
        if response.get("retcode") == RETCODE_NOT_IMPLEMENTED:
            return await self._upload_file_fragmented_default(merged)
        return response

    async def upload_file_fragmented_finish(self, file_id: str, sha256: str) -> dict[str, Any]:
        """
        分片上传 · 完成阶段（OB12 文件资源模型，10002 时框架默认实现兜底）

        :param file_id: prepare 阶段返回的文件 ID
        :param sha256: **整个文件**的 SHA256（全小写十六进制）
        :return: 标准响应，data 包含 file_id（供以后使用）

        :example:
        >>> await adapter.Api.upload_file_fragmented_finish(file_id, sha256_hex)
        """
        merged = self._merge_context({"stage": "finish", "file_id": file_id, "sha256": sha256})
        response = await self._api_call("upload_file_fragmented", **merged)
        if response.get("retcode") == RETCODE_NOT_IMPLEMENTED:
            return await self._upload_file_fragmented_default(merged)
        return response

    async def get_file_fragmented_prepare(self, file_id: str) -> dict[str, Any]:
        """
        分片下载 · 准备阶段（OB12 文件资源模型，10002 时框架默认实现兜底）

        分片下载两步：``prepare``（获取文件元信息）→ ``transfer``（循环取片）。

        :param file_id: 文件 ID
        :return: 标准响应，data 包含 name / total_size / sha256

        :example:
        >>> r = await adapter.Api.get_file_fragmented_prepare("file_abc")
        >>> meta = r["data"]
        """
        merged = self._merge_context({"stage": "prepare", "file_id": file_id})
        response = await self._api_call("get_file_fragmented", **merged)
        if response.get("retcode") == RETCODE_NOT_IMPLEMENTED:
            return await self._get_file_fragmented_default(merged)
        return response

    async def get_file_fragmented_transfer(self, file_id: str, offset: int, size: int) -> dict[str, Any]:
        """
        分片下载 · 传输阶段（OB12 文件资源模型，10002 时框架默认实现兜底）

        按 ``offset`` 取一片，``size`` 为本次请求的字节数（最后一片可小于 size）。

        :param file_id: 文件 ID
        :param offset: 本次分片的字节偏移
        :param size: 本次请求大小（字节）
        :return: 标准响应，data 包含 data（本次分片字节）

        :example:
        >>> while offset < total_size:
        ...     r = await adapter.Api.get_file_fragmented_transfer(file_id, offset, 65536)
        ...     offset += len(r["data"]["data"])
        """
        merged = self._merge_context(
            {"stage": "transfer", "file_id": file_id, "offset": int(offset), "size": int(size)}
        )
        response = await self._api_call("get_file_fragmented", **merged)
        if response.get("retcode") == RETCODE_NOT_IMPLEMENTED:
            return await self._get_file_fragmented_default(merged)
        return response

    async def _upload_file_fragmented_default(self, params: "dict[str, Any]") -> "dict[str, Any]":
        """{!--< internal-use >!--} 分片上传的框架默认实现（会话缓冲 + 内容寻址存储）"""
        stage = params.get("stage")
        try:
            if stage == "prepare":
                session = file_manager.frag_prepare(params.get("name", ""), params.get("total_size", 0))
                return self._adapter.make_response(data={"file_id": session})
            if stage == "transfer":
                file_manager.frag_transfer(
                    params.get("file_id", ""), params.get("offset", 0), params.get("data", b"")
                )
                return self._adapter.make_response(data={})
            if stage == "finish":
                fid = await file_manager.frag_finish(params.get("file_id", ""), params.get("sha256", ""))
                return self._adapter.make_response(data={"file_id": fid})
        except (ValueError, FileError, FileNotFoundError) as e:
            return self._adapter.make_error(retcode=RETCODE_BAD_REQUEST, message=str(e))
        return self._adapter.make_error(
            retcode=RETCODE_UNSUPPORTED_PARAM, message=f"unknown stage: {stage!r}"
        )

    async def _get_file_fragmented_default(self, params: "dict[str, Any]") -> "dict[str, Any]":
        """{!--< internal-use >!--} 分片下载的框架默认实现（仅解析框架 ep: id）"""
        fid = str(params.get("file_id", ""))
        if not fid.startswith(FILE_ID_PREFIX):
            return self._adapter.make_error(
                retcode=RETCODE_NOT_IMPLEMENTED,
                message=i18n.t("core.file.action_unsupported", action="get_file_fragmented"),
            )
        try:
            if params.get("stage") == "prepare":
                return self._adapter.make_response(data=await file_manager.frag_get_prepare(fid))
            chunk = await file_manager.frag_get_transfer(
                fid, params.get("offset", 0), params.get("size", 0)
            )
            return self._adapter.make_response(data={"data": chunk})
        except (FileError, FileNotFoundError) as e:
            return self._adapter.make_error(retcode=RETCODE_BAD_REQUEST, message=str(e))

    # ==================== 元（Meta）动作 ====================

    async def get_latest_events(self, limit: int = 0, timeout: int = 0) -> dict[str, Any]:
        """
        获取最新事件（仅 HTTP 通信方式必须支持）

        :param limit: 最多返回事件数量（0 = 不限制）
        :param timeout: 长轮询等待秒数（0 = 短轮询，不等待）
        :return: 标准响应，data 为事件对象数组（从旧到新，不含元事件）
        """
        return await self._api_call(
            "get_latest_events",
            **self._merge_context({"limit": int(limit), "timeout": int(timeout)}),
        )

    async def get_supported_actions(self) -> dict[str, Any]:
        """
        获取实现支持的动作列表

        :return: 标准响应，data 为动作名字符串数组（可能不含 get_latest_events）
        """
        return await self._api_call("get_supported_actions", **self._merge_context({}))

    async def get_status(self) -> dict[str, Any]:
        """
        获取运行状态

        :return: 标准响应，data 包含 good / bots
            - good: 各模块是否均正常（bool）
            - bots: 机器人账号状态列表，每项含 self{platform, user_id} 与 online
        """
        return await self._api_call("get_status", **self._merge_context({}))

    async def get_version(self) -> dict[str, Any]:
        """
        获取实现版本信息

        :return: 标准响应，data 包含 impl / version / onebot_version
        """
        return await self._api_call("get_version", **self._merge_context({}))

    # ==================== 通用扩展动作 ====================

    async def call(self, action: str, **params: Any) -> dict[str, Any]:
        """
        调用平台扩展动作（逃生舱）

        用于调用 OneBot12 标准之外的平台扩展动作。
        建议使用 ``{prefix}.{action}`` 命名（如 ``telegram.send_sticker``），
        遵循 OneBot12 扩展规则。

        :param action: 动作名称（标准动作名或 ``{prefix}.{action}`` 扩展动作名）
        :param params: 动作参数
        :return: 标准响应格式

        :example:
        >>> # 调用平台扩展动作
        >>> result = await adapter.myplatform.Api.call("telegram.send_sticker", sticker_id="CAACAgIAAxkBAA...")
        >>>
        >>> # 也可用于调用标准动作（等价于直接调用对应方法）
        >>> result = await adapter.myplatform.Api.call("get_user_info", user_id="123")
        """
        return await self._api_call(action, **self._merge_context(params))


# ==================== 批量扇出（ToMany）====================


class _Literal:
    """{!--< internal-use >!--} 按字面传递的参数值（ToMany 下不作为扇出维度展开）"""

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value


def literal(value: Any) -> _Literal:
    """
    标记参数值在 :meth:`ApiDSL.ToMany` 下按字面传递（列表 / 元组不展开为扇出维度）

    :param value: 参数值
    :return: 传给动作参数的标记对象，执行时还原为原值

    :example:
    >>> await adapter.Api.ToMany().call("set_names", group_id="1", names=literal(["a", "b"]))
    """
    return _Literal(value)


class ApiManyBuilder(_BatchOptions):
    """
    API 批量扇出构建器（多账号 × 多参数）

    通过 :meth:`ApiDSL.ToMany` 进入。``Using`` 每调用一次是一个执行账号；每个动作
    调用中取值为列表 / 元组的关键字参数展开为该参数的多个取值，与账号维度做笛卡尔积
    逐条调用（账号维度在最内层）。每次调用经 ``_api_call`` 标准链路（作用域判定、
    影子拦截、指标、``api.call``）。平台扩展动作同样经 ``call(action, **params)`` 捕获。

    结果按动作调用顺序排列；``Retry`` / ``Timeout`` 作用于每次调用，
    ``Hook`` / ``OnError`` / ``OnProgress`` 按整批触发一次。

    :example:
    >>> await (adapter.Api.ToMany()
    ...         .Using("bot1").Using("bot2")
    ...         .Concurrency(4)
    ...         .get_user_info(user_id=["1", "2", "3"])    # 2 账号 × 3 用户 = 6 次
    ...         .get_group_list())                          # 2 账号 = 2 次
    >>> # 返回 8 项标准响应；异常的调用为 None，详见 BatchContext.errors
    """

    def __init__(self, api: "ApiDSL"):
        """
        从 ApiDSL 实例构建批量扇出器

        :param api: 进入 ToMany 前的 ApiDSL 实例（沿用其账号作为未指定账号时的缺省）
        """
        self._api_cls = type(api)
        self._adapter = api._adapter
        self._account_id = api._account_id
        self._init_options()
        # 账号维度：Using 链的取值（按首次出现顺序，已去重）
        self._accounts: list[str] = []
        # 动作调用队列：[(方法名, 位置参数, 关键字参数), ...]
        self._actions: list[tuple[str, tuple, dict]] = []

    # ==================== 捕获：账号 / 动作 ====================

    def Using(self, account_id: str | int) -> Self:
        """
        追加一个执行账号（可链式多次调用：多账号扇出）

        :param account_id: 账号标识
        :return: 构建器实例自身
        """
        account = str(account_id)
        if account not in self._accounts:
            self._accounts.append(account)
        return self

    def UsingEach(self, accounts: "Iterable[str | int]") -> Self:
        """
        按序列追加执行账号

        :param accounts: 账号序列（None 项跳过）
        """
        for account in accounts:
            if account is not None:
                self.Using(account)
        return self

    def __getattr__(self, name: str):
        """
        捕获动作调用

        任何非下划线、非已定义方法的属性访问都被视为 API 动作，返回一个函数；调用后把
        (方法名, 参数) 存入动作队列，返回 self 以继续链式。
        """
        if name.startswith("_") or name == "run":
            raise AttributeError(name)

        def _capture(*args, **kwargs):
            self._actions.append((name, args, kwargs))
            return self

        return _capture

    # ==================== 执行 ====================

    def run(self) -> asyncio.Task:
        """
        执行整批 API 调用

        :return: ``asyncio.Task``，await 后返回每条标准响应的列表（按动作调用顺序，
            每个动作内按参数组合顺序、账号在最内层）
        """
        return self.start()

    def _build_plan(self) -> list:
        """
        {!--< internal-use >!--}
        本批的调用计划：每项为 ``{动作名: (位置参数, 关键字参数), "Using": ((账号,), {})}``
        """
        if self._accounts:
            accounts: list[str | None] = list(self._accounts)
        else:
            accounts = [self._account_id]
        plan: list[dict[str, Any]] = []
        for name, args, kwargs in self._actions:
            names = [key for key, value in kwargs.items() if isinstance(value, (list, tuple))]
            fixed = {
                key: (value.value if isinstance(value, _Literal) else value)
                for key, value in kwargs.items()
                if key not in names
            }
            combos: Any = itertools.product(*(kwargs[key] for key in names)) if names else [()]
            for combo in combos:
                params = {**fixed, **dict(zip(names, combo, strict=True))}
                for account in accounts:
                    job: dict[str, Any] = {name: (args, params)}
                    if account is not None:
                        job["Using"] = ((account,), {})
                    plan.append(job)
        return plan

    async def _run(self) -> list:
        plan = self._build_plan()
        total = len(plan)
        ctx = BatchContext(
            task_id=uuid.uuid4().hex[:12],
            total=total,
            results=[None] * total,
            errors=[None] * total,
            plan=plan,
        )
        item_rules = self._item_rules()
        on_progress = self._rules.get("on_progress")
        platform = getattr(self._adapter, "_platform", "") or ""

        async def _exec_one(idx: int):
            job = ctx.plan[idx]
            name, (args, params) = next((k, v) for k, v in job.items() if k != "Using")
            account = job["Using"][0][0] if "Using" in job else None
            inst = self._api_cls(self._adapter, account)
            method = getattr(inst, name, None)
            if not callable(method):
                ctx.errors[idx] = AttributeError(
                    i18n.t("core.apibuilder.action_not_callable", action=name)
                )
                ctx.completed += 1
                ctx.failed += 1
                await _invoke_callback(on_progress, ctx)
                return

            # 每次调用只带重试 / 超时规则，经 _api_call 标准链路发出
            async def _invoke():
                result = method(*args, **params)
                if asyncio.isfuture(result) or asyncio.iscoroutine(result):
                    return await result
                return result

            def _factory():
                return asyncio.ensure_future(_invoke())

            try:
                result = await apply_send_rules(
                    _factory,
                    rules=item_rules,
                    send_ctx={"platform": platform, "method": name, "bot_id": account or ""},
                )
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
