"""
ErisPulse 适配器通信模式基类

提供三类「半成品」基类，子类只实现平台特有的钩子，生命周期编排（后台任务
归属、重连退避、路由注册与按 owner 清理）由基类完成：

- :class:`AccountAdapter`——按账户组织的连接型适配器：每个账户一条连接、
  一个接收任务。子类实现 ``open_account``（建连）与 ``run_account``（收事件）
  两个钩子；重连退避、任务归属、启停、下线上报由基类完成
- :class:`PollingAdapter`——HTTP 轮询型平台（Telegram getUpdates 型）：
  子类实现 ``fetch_events`` / ``convert_one`` 两个钩子即可获得带指数退避的
  常驻轮询循环
- :class:`WebhookAdapter`——HTTP 回调型平台：子类实现 ``convert`` 钩子
  （可选覆写 ``verify_payload`` / ``verify_request`` 做签名 / Token 校验、
  ``handle_challenge`` 应答平台连接验证、``convert_events`` 拆分批量事件、
  ``build_response`` 自定义应答）即可获得自动注册与自动清理的回调接收路由

{!--< tips >!--}
1. 三个基类都不需要子类实现 start / shutdown（基类已管）
2. ``epsdk create adapter --template polling / webhook`` 可直接生成对应骨架
3. 多账户的连接型平台优先用 :class:`AccountAdapter`：账户遍历、每账户任务、
   重连、下线上报不再由适配器各写一遍
{!--< /tips >!--}
"""

import asyncio
import inspect
import json
import time
from abc import abstractmethod
from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import Any, ClassVar

from ..constants import (
    ACCOUNT_ADAPTER_RECONNECT_BASE_SECS,
    ACCOUNT_ADAPTER_RECONNECT_MAX_SECS,
    ACCOUNT_ADAPTER_SHUTDOWN_JOIN_TIMEOUT_SECS,
    ACCOUNT_ADAPTER_STABLE_SECS,
    HTTP_STATUS_BAD_REQUEST,
    HTTP_STATUS_FORBIDDEN,
    POLLING_ADAPTER_BACKOFF_BASE_SECS,
    POLLING_ADAPTER_BACKOFF_MAX_SECS,
    WEBHOOK_ADAPTER_PATH_PREFIX,
)
from ..i18n import i18n
from ..logger import logger
from .adapter import BaseAdapter
from .router import HttpRequest

# 账户连接状态
ACCOUNT_CONNECTING = "connecting"
ACCOUNT_ONLINE = "online"
ACCOUNT_RECONNECTING = "reconnecting"
ACCOUNT_OFFLINE = "offline"
ACCOUNT_FAILED = "failed"


@dataclass
class AccountHandle:
    """
    账户句柄：传给 :class:`AccountAdapter` 各钩子，标识「当前在为哪个账户工作」

    :param name: 账户名（配置键名）
    :param config: 账户配置对象（``AccountConfigClass`` 实例）
    """

    name: str
    config: Any
    adapter: "AccountAdapter" = field(repr=False)
    bot_id: str = ""

    @property
    def platform(self) -> str:
        """本适配器的平台名"""
        return self.adapter.platform

    async def emit(self, event: dict[str, Any]) -> None:
        """
        提交一条该账户收到的 OneBot12 事件

        事件的 ``platform`` 与 ``self.platform`` 取适配器注册时的平台名，
        转换器填写的值被覆盖；``self.user_id`` 取经 :meth:`set_bot_id` 登记
        的 bot_id，``self.account_id`` 取账户名，事件自带的值保留。

        :param event: 转换器产出的 OneBot12 事件字典
        """
        await self.adapter._emit_account_event(self, event)

    def set_bot_id(self, bot_id: str) -> None:
        """
        登记该账户的机器人用户 ID

        登记后经 :meth:`emit` 提交的事件 ``self.user_id`` 取该值；
        同时回写到适配器的 bot_id 注册表。

        :param bot_id: 平台侧的机器人用户 ID
        """
        self.bot_id = str(bot_id or "")
        self.adapter.update_bot_id(self.name, self.bot_id)


class AccountAdapter(BaseAdapter):
    """
    按账户组织的连接型适配器基类（抽象）

    每个启用的账户对应一条连接与一个接收任务。子类实现两个钩子：

    - :meth:`open_account`——为账户建连（登录、握手、探测 bot_id），完成后返回
    - :meth:`run_account`——在该账户的连接上接收并提交事件，连接断开时返回
      或抛出异常

    基类负责：遍历启用账户、每账户一个归属本平台的任务、连接断开后的指数退避
    重连、关闭时取消任务并上报下线。``run_account`` 内不需要写任何重试逻辑。

    账户的上线 / 心跳 / 下线沿用 :meth:`BaseAdapter.emit_meta`。

    {!--< tips >!--}
    1. ``open_account`` 抛出异常表示该账户无法启动：留痕后跳过，不影响其它账户
    2. 连接保持超过 ``ACCOUNT_ADAPTER_STABLE_SECS`` 秒后断开视为正常断线，
       重连退避从基数重新计起
    3. 账户配置缺少必填项时在 ``open_account`` 内抛出异常，或声明
       ``account_ready`` 返回 False 跳过
    {!--< /tips >!--}

    :example:
    >>> class TelegramAdapter(AccountAdapter):
    ...     async def open_account(self, account):
    ...         me = await self.call_api("getMe", _account_id=account.name)
    ...         account.set_bot_id(str(me["data"]["id"]))
    ...         await self.emit_meta("connect", account.bot_id)
    ...
    ...     async def run_account(self, account):
    ...         offset = 0
    ...         while True:
    ...             resp = await self.call_api("getUpdates", _account_id=account.name,
    ...                                          offset=offset)
    ...             for update in resp["data"]:
    ...                 offset = update["update_id"] + 1
    ...                 event = self.converter.convert(update)
    ...                 if event:
    ...                     await account.emit(event)
    """

    def __init__(self, sdk=None):
        super().__init__(sdk)
        # 账户名 -> 连接状态（ACCOUNT_* 之一）
        self._account_states: dict[str, str] = {}
        # 账户名 -> {"task": Task | None, "handle": AccountHandle}
        self._account_tasks: dict[str, dict[str, Any]] = {}
        self._accounts_running = False

    # ==================== 子类钩子 ====================

    def account_ready(self, account: AccountHandle) -> bool:
        """
        账户是否具备启动条件（可选覆写，默认放行）

        用于检查必填配置（如 ``account.config.token``）。返回 False 时该账户
        被跳过并留痕。

        :param account: 账户句柄
        :return: 是否启动该账户
        """
        return True

    @abstractmethod
    async def open_account(self, account: AccountHandle) -> None:
        """
        为账户建立连接（抽象，子类必须实现）

        完成登录、握手、bot_id 探测等一次性工作后返回。上线上报经
        ``await self.emit_meta("connect", account.bot_id)``。
        抛出异常表示该账户无法启动。

        :param account: 账户句柄
        """
        raise NotImplementedError(i18n.t("core.adapter.must_implement_open_account"))

    @abstractmethod
    async def run_account(self, account: AccountHandle) -> None:
        """
        在账户连接上接收并提交事件（抽象，子类必须实现）

        连接断开时返回或抛出异常，基类按退避策略重新调用
        :meth:`open_account` 与本方法。方法内不需要写重试。

        :param account: 账户句柄
        """
        raise NotImplementedError(i18n.t("core.adapter.must_implement_run_account"))

    async def close_account(self, account: AccountHandle) -> None:
        """
        账户收尾钩子（可选覆写，默认空实现）

        账户任务结束后调用，用于关闭账户级连接。下线上报由基类完成。

        :param account: 账户句柄
        """

    # ==================== 事件提交 ====================

    async def _emit_account_event(self, account: AccountHandle, event: dict[str, Any]) -> None:
        """
        {!--< internal-use >!--}
        补齐 ``platform`` / ``self`` 后提交事件

        ``platform`` 取适配器注册时的平台名（覆盖转换器填写的值）；
        ``self`` 事件自带时保留其内容，仅补缺失的键。

        :param account: 账户句柄
        :param event: OneBot12 事件字典
        """
        from ..adapter import adapter

        platform = self._platform or "unknown"
        self_info = event.get("self")
        if not isinstance(self_info, dict):
            self_info = {}
            event["self"] = self_info
        self_info["platform"] = platform
        if account.bot_id:
            self_info.setdefault("user_id", account.bot_id)
        self_info.setdefault("account_id", account.name)
        event["platform"] = platform
        await adapter.emit(event)

    # ==================== 生命周期 ====================

    async def start(self) -> None:
        """
        启动适配器：为每个具备启动条件的启用账户拉起连接任务后返回

        单个账户启动失败只影响该账户（状态记为 failed 并留痕）。
        未经适配器管理器注册（无平台名）时不启动任何账户：账户任务与钩子内
        登记的资源都以平台名为 owner，没有平台名就没有归属，无法回收。
        子类通常无需覆写；需要一次性初始化（如创建转换器）时可覆写并在
        ``await super().start()`` 前补充逻辑。
        """
        if not self._platform:
            logger.warning(i18n.t("core.adapter.account_adapter_unregistered"))
            return
        self._accounts_running = True
        for name, config in self.enabled_accounts.items():
            handle = AccountHandle(name=name, config=config, adapter=self)
            if not self.account_ready(handle):
                self._set_account_state(name, ACCOUNT_FAILED)
                logger.warning(
                    i18n.t("core.adapter.account_not_ready", platform=self._platform or "", name=name)
                )
                continue
            task = self.spawn_client_loop(self._supervise_account(handle), name=f"account:{name}")
            self._account_tasks[name] = {"task": task, "handle": handle}

    async def _supervise_account(self, account: AccountHandle) -> None:
        """
        {!--< internal-use >!--}
        账户任务的监督循环：建连 → 接收 → 断开后退避重连

        ``open_account`` 每次重连前重新调用；连续失败按指数退避，连接保持超过
        稳定阈值后退避归零。适配器停止时任务被取消，循环随之结束。
        """
        backoff = ACCOUNT_ADAPTER_RECONNECT_BASE_SECS
        name = account.name
        connected = False
        try:
            # 钩子执行期间 owner 上下文为平台名：钩子内登记的资源（track /
            # on_cleanup / spawn_background）自动归属本平台，适配器关闭时
            # 由框架按归属回收
            with self._account_owner_scope():
                while True:
                    connected = False
                    try:
                        self._set_account_state(name, ACCOUNT_CONNECTING)
                        await self.open_account(account)
                        connected = True
                        self._set_account_state(name, ACCOUNT_ONLINE)
                        started = time.monotonic()
                        await self.run_account(account)
                        stable = time.monotonic() - started >= ACCOUNT_ADAPTER_STABLE_SECS
                    except Exception as e:
                        stable = False
                        self._set_account_state(name, ACCOUNT_RECONNECTING)
                        logger.warning(
                            i18n.t(
                                "core.adapter.account_loop_failed",
                                platform=self._platform or "",
                                name=name,
                                error=e,
                                backoff=backoff,
                            )
                        )
                    else:
                        self._set_account_state(name, ACCOUNT_RECONNECTING)
                    await self._finish_account(account, connected=connected)
                    await asyncio.sleep(backoff)
                    backoff = ACCOUNT_ADAPTER_RECONNECT_BASE_SECS if stable else min(
                        backoff * 2, ACCOUNT_ADAPTER_RECONNECT_MAX_SECS
                    )
        except asyncio.CancelledError:
            # 取消可能落在建连、接收、收尾或退避等待任一阶段：统一在此收尾
            with self._account_owner_scope():
                await asyncio.shield(self._finish_account(account, connected=connected))
            self._set_account_state(name, ACCOUNT_OFFLINE)
            raise

    def _account_owner_scope(self):
        """{!--< internal-use >!--} 账户钩子执行期间的 owner 上下文（平台名；未注册时为空上下文）"""
        from ...runtime.context import owner_scope

        return owner_scope(self._platform or self.__class__.__name__)

    async def _finish_account(self, account: AccountHandle, *, connected: bool) -> None:
        """
        {!--< internal-use >!--}
        账户任务退出后的统一收尾：关闭连接、上报下线

        :param account: 账户句柄
        :param connected: 本次是否完成过建连；未建连成功的不上报下线
        """
        try:
            await self.close_account(account)
        except Exception as e:
            logger.warning(
                i18n.t(
                    "core.adapter.account_close_failed",
                    platform=self._platform or "",
                    name=account.name,
                    error=e,
                )
            )
        if connected and account.bot_id:
            try:
                await self.emit_meta("disconnect", account.bot_id)
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "core.adapter.account_offline_report_failed",
                        platform=self._platform or "",
                        name=account.name,
                        error=e,
                    )
                )

    def _set_account_state(self, name: str, state: str) -> None:
        """{!--< internal-use >!--} 更新账户连接状态"""
        self._account_states[name] = state

    async def shutdown(self) -> None:
        """
        关闭适配器：停止全部账户任务并等待退出

        逐个取消账户任务并等待；下线上报在各账户任务的收尾中完成，
        子类无需逐账户处理。
        """
        self._accounts_running = False
        tasks = [entry["task"] for entry in self._account_tasks.values() if entry["task"] is not None]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=ACCOUNT_ADAPTER_SHUTDOWN_JOIN_TIMEOUT_SECS)

    # ==================== 状态查询 ====================

    def account_states(self) -> dict[str, str]:
        """
        各账户的连接状态

        :return: ``{账户名: 状态}``，状态为 connecting / online / reconnecting /
                 offline / failed 之一；未启动的账户不在结果中
        """
        return dict(self._account_states)


class PollingAdapter(BaseAdapter):
    """
    HTTP 轮询型适配器基类（抽象）

    适用于"客户端定时拉取事件"的平台（Telegram getUpdates 型）。基类以
    spawn-返回式实现 ``start()``：经 :meth:`BaseAdapter.spawn_client_loop`
    拉起轮询循环后立即返回；循环内拉取失败自动留痕并指数退避（基数
    ``POLLING_ADAPTER_BACKOFF_BASE_SECS`` 秒、上限
    ``POLLING_ADAPTER_BACKOFF_MAX_SECS`` 秒），成功后归零重计。

    子类最小实现面：

    - :meth:`fetch_events`——拉一批平台原生事件
    - :meth:`convert_one`——单条原生事件转 OneBot12（返回 None 跳过）
    - :meth:`call_api`——平台 API 调用（BaseAdapter 既有抽象）

    {!--< tips >!--}
    1. 轮询间隔默认取类属性 ``poll_interval``（5 秒）；声明了含
       ``poll_interval`` 字段的 ConfigClass 时自动改用配置值
    2. ``shutdown()`` 无需子类处理：轮询循环经 owner（平台名）归属，
       适配器停止时框架自动取消
    3. 拉取与转换异常由基类统一捕获退避，循环内无需写 try/except
    {!--< /tips >!--}

    :example:
    >>> class TelegramAdapter(PollingAdapter):
    ...     poll_interval = 3.0
    ...
    ...     async def fetch_events(self):
    ...         resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
    ...         data = await resp.json()
    ...         return data.get("result", [])
    ...
    ...     def convert_one(self, raw):
    ...         return MyConverter().convert(raw)
    """

    # 轮询间隔（秒）。声明了含 poll_interval 字段的 ConfigClass 时，
    # 运行时以配置值为准（见 _resolve_poll_interval）
    poll_interval: float = 5.0

    async def start(self) -> None:
        """
        启动轮询适配器（spawn-返回式）

        拉起归属本平台的轮询循环后立即返回：启动即成功，平台不可达等
        拉取失败由循环内的指数退避处理，不阻塞框架启动链。

        子类通常无需覆写；需要一次性初始化（如登录）时可覆写并在
        ``await super().start()`` 前后补充逻辑。
        """
        self.spawn_client_loop(self._poll_loop(), name="poll_loop")

    async def _poll_loop(self) -> None:
        """
        常驻轮询循环：拉取 → 逐条转换上报 → 休眠

        {!--< internal-use >!--}
        拉取/转换异常统一捕获：WARNING 留痕 + 指数退避后重试；
        asyncio.CancelledError 原样上抛（owner 取消即停止）。
        {!--< /internal-use >!--}
        """
        backoff = POLLING_ADAPTER_BACKOFF_BASE_SECS
        while True:
            try:
                events = await self.fetch_events()
                for raw in events or []:
                    event = self.convert_one(raw)
                    if event is None:
                        continue
                    # 逐条隔离 emit：单条上报异常不丢弃余批（offset 已在
                    # fetch 推进的适配器会真丢事件），记 warning 继续本批
                    try:
                        await self.emit_event(event)
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        logger.warning(
                            i18n.t(
                                "core.adapter.polling_emit_failed",
                                platform=self._platform or self.__class__.__name__,
                                error=e,
                            )
                        )
                backoff = POLLING_ADAPTER_BACKOFF_BASE_SECS
                await asyncio.sleep(self._resolve_poll_interval())
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "core.adapter.polling_fetch_failed",
                        platform=self._platform or self.__class__.__name__,
                        error=e,
                        backoff=backoff,
                    )
                )
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, POLLING_ADAPTER_BACKOFF_MAX_SECS)

    def _resolve_poll_interval(self) -> float:
        """
        解析生效的轮询间隔

        优先取 ConfigClass 声明的 ``poll_interval`` 配置值（实时读取，
        热更新生效）；未声明或值非法（非正数）时回退类属性默认值。

        :return: 生效的轮询间隔（秒）
        """
        if self.ConfigClass is None:
            return self.poll_interval
        try:
            value = getattr(self.cfg, "poll_interval", None)
        except Exception:
            value = None
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
        return self.poll_interval

    @abstractmethod
    async def fetch_events(self) -> list[Any]:
        """
        拉取一批平台原生事件（抽象，子类必须实现）

        建议实现为一次平台 API 调用（如 getUpdates），返回本轮全部
        原生事件；无新事件时返回空列表。抛出的异常由基类统一退避处理。

        :return: 平台原生事件列表
        """

        raise NotImplementedError(i18n.t("core.adapter.must_implement_fetch_events"))

    @abstractmethod
    def convert_one(self, raw: Any) -> dict[str, Any] | None:
        """
        单条原生事件转 OneBot12 标准格式（抽象，子类必须实现）

        :param raw: fetch_events 返回的单条原生事件
        :return: OneBot12 事件字典；无法识别的事件返回 None（跳过不上报）
        """

        raise NotImplementedError(i18n.t("core.adapter.must_implement_convert_one"))

    async def shutdown(self) -> None:
        """
        关闭轮询适配器（默认空实现）

        轮询循环经 owner（平台名）归属：适配器停止时框架按归属自动取消，
        子类无需管理任务句柄；有平台侧会话需要显式登出时可覆写本方法。
        """


class WebhookAdapter(BaseAdapter):
    """
    HTTP 回调型适配器基类（抽象）

    适用于"平台主动推送回调"的平台。基类的 ``start()`` 在框架 router 上
    注册接收路由（最终路径 ``/{平台名}/webhook``，与 ws-server 模板的
    ``/{平台名}/ws`` 同一命名空间约定），注册包在 ``owner_scope`` 中使
    适配器卸载时按 owner 自动清理；回调处理器完成「挑战应答 → 校验 →
    解析 → 转换 → 上报」的固定编排。请求体先于校验读取（原始字节可供
    签名校验，``request.json()`` 仍可正常使用）。

    子类最小实现面：

    - :meth:`convert`——回调载荷转 OneBot12（返回 None 跳过）
    - :meth:`call_api`——平台 API 调用（BaseAdapter 既有抽象）
    - 可选覆写 :meth:`verify_request`——请求校验（默认放行；仅凭请求头 /
      查参数即可判定时使用）
    - 可选覆写 :meth:`verify_payload`——带原始请求体的校验（HMAC / 时间戳
      签名等需要原始字节的平台使用；返回 None 时回落到 ``verify_request``）
    - 可选覆写 :meth:`handle_challenge`——平台连接验证应答（飞书
      url_verification / 企微 echostr 等；返回非 None 即作为响应直接返回）
    - 可选覆写 :meth:`convert_events`——单次回调携带多条事件的拆分
      （默认调用 ``convert`` 得到单条）
    - 可选覆写 :meth:`build_response`——自定义应答体（默认 ``{"status": "ok"}``）

    {!--< tips >!--}
    1. ``shutdown()`` 无需子类处理：路由经 owner 归属自动清理
    2. 回调地址可经 ``sdk.adapter.get_connection_info(platform)`` 或
       ``sdk.router.get_module_urls(platform)`` 查询后填到平台后台
    3. 校验失败的请求返回 403，载荷解析失败返回 400；GET / HEAD 请求用于
       平台连通性探测与挑战应答（经 ``http_methods`` 声明，默认含三种方法）
    {!--< /tips >!--}

    :example:
    >>> class DiscordAdapter(WebhookAdapter):
    ...     def verify_request(self, request) -> bool:
    ...         return request.headers.get("x-signature") == self._sign()
    ...
    ...     def convert(self, payload):
    ...         return MyConverter().convert(payload)
    """

    # 回调路由接受的 HTTP 方法：POST 收事件，GET / HEAD 服务平台探测与挑战应答
    http_methods: ClassVar[tuple[str, ...]] = ("GET", "HEAD", "POST")

    async def start(self) -> None:
        """
        启动回调适配器：注册接收路由后返回

        路由注册在 ``owner_scope(平台名)`` 下进行（框架在启动链上本已注入
        owner，此处显式包住以保证脱离管理器直接调用 ``start()`` 时归属
        同样正确），适配器停止/卸载时按 owner 自动清理，无需子类注销。

        子类通常无需覆写；需要同时拉起辅助任务（如心跳）时可覆写并在
        ``await super().start()`` 前后补充逻辑。
        """
        from ...runtime.context import owner_scope
        from ..router import router

        namespace = self._platform or self._get_config_key()
        with owner_scope(namespace):
            router.register_http_route(
                module_name=namespace,
                path=WEBHOOK_ADAPTER_PATH_PREFIX,
                handler=self._webhook_handler,
                methods=list(self.http_methods),
            )
        logger.info(
            i18n.t(
                "core.adapter.webhook_route_registered",
                platform=namespace,
                path=f"/{namespace}{WEBHOOK_ADAPTER_PATH_PREFIX}",
            )
        )

    async def _webhook_handler(self, request: HttpRequest) -> Any:
        """
        回调接收处理器：挑战应答 → 校验 → 解析 → 转换 → 上报

        {!--< internal-use >!--}
        固定编排不允许子类干预顺序；自定义逻辑经 handle_challenge /
        verify_payload / verify_request / convert_events / build_response
        各钩子注入。校验失败返回 (denied, 403)，载荷非法返回 (bad request, 400)，
        默认返回 ``{"status": "ok"}``。
        {!--< /internal-use >!--}

        :param request: 框架注入的 HTTP 请求包装
        :return: HTTP 响应（dict 或 (body, status) 元组）
        """
        platform = self._platform or self.__class__.__name__
        try:
            body = await request.body()
        except Exception as e:
            logger.warning(
                i18n.t("core.adapter.webhook_bad_payload", platform=platform, error=e)
            )
            return {"status": "bad request"}, HTTP_STATUS_BAD_REQUEST

        # 平台连接验证 / 挑战应答：钩子给出响应即直接返回，不进入事件转换
        challenge = self.handle_challenge(request, body)
        if inspect.isawaitable(challenge):
            challenge = await challenge
        if challenge is not None:
            return challenge

        allowed = self.verify_payload(request, body)
        if inspect.isawaitable(allowed):
            allowed = await allowed
        if allowed is None:
            allowed = self.verify_request(request)
            if inspect.isawaitable(allowed):
                allowed = await allowed
        if not allowed:
            logger.warning(
                i18n.t("core.adapter.webhook_verify_rejected", platform=platform)
            )
            return {"status": "denied"}, HTTP_STATUS_FORBIDDEN

        try:
            payload = json.loads(body) if body else None
        except Exception as e:
            logger.warning(
                i18n.t("core.adapter.webhook_bad_payload", platform=platform, error=e)
            )
            return {"status": "bad request"}, HTTP_STATUS_BAD_REQUEST

        events = self.convert_events(payload)
        if inspect.isawaitable(events):
            events = await events
        for event in events or []:
            try:
                await self.emit_event(event)
            except Exception as e:
                # 逐条隔离上报：单条异常不丢弃同批其余事件
                logger.warning(
                    i18n.t("core.adapter.webhook_emit_failed", platform=platform, error=e)
                )
        return self.build_response(payload, events)

    def handle_challenge(self, request: HttpRequest, body: bytes) -> Any:
        """
        平台连接验证 / 挑战应答钩子（可选覆写，默认不处理）

        平台在配置回调地址时发送的验证请求（飞书 ``url_verification``、企业微信
        URL 校验等）：返回非 None 值即作为本次请求的响应直接返回（dict 或
        ``(body, status)`` 元组），返回 None 继续后续校验与事件转换。可为同步
        或异步方法。

        :param request: 框架注入的 HTTP 请求包装
        :param body: 原始请求体字节
        :return: 挑战应答；非挑战请求返回 None

        :example:
        >>> def handle_challenge(self, request, body):
        ...     if request.method == "POST":
        ...         payload = json.loads(body)
        ...         if payload.get("type") == "url_verification":
        ...             return {"challenge": payload.get("challenge")}
        ...     return None
        """
        return None

    def verify_payload(
        self, request: HttpRequest, body: bytes
    ) -> "bool | Awaitable[bool | None] | None":
        """
        带原始请求体的校验钩子（可选覆写）

        需要原始字节计算签名（HMAC-SHA256、时间戳 + nonce 防重放等）的平台
        使用本钩子；返回 None 时回落到 :meth:`verify_request`。可为同步或
        异步方法。

        :param request: 框架注入的 HTTP 请求包装（headers / query_params 可用）
        :param body: 原始请求体字节
        :return: 是否放行；None 表示交由 verify_request 判定
        """
        return None

    def verify_request(self, request: HttpRequest) -> "bool | Awaitable[bool]":
        """
        回调请求校验钩子（可选覆写，默认放行）

        用于签名 / Token 校验：返回 False 时基类直接以 403 回绝且不进入
        事件转换。默认实现恒放行（平台无校验要求时无需覆写）。可为同步或
        异步方法；需要原始请求体时改用 :meth:`verify_payload`。

        :param request: 框架注入的 HTTP 请求包装（headers / query_params 可用）
        :return: 是否放行

        :example:
        >>> def verify_request(self, request) -> bool:
        ...     cfg = self.cfg
        ...     if not cfg.token:
        ...         return True  # 未配置 Token 时放行
        ...     auth = request.headers.get("authorization", "")
        ...     return auth == f"Bearer {cfg.token}"
        """

        return True

    @abstractmethod
    def convert(self, payload: Any) -> dict[str, Any] | None:
        """
        回调载荷转 OneBot12 标准格式（抽象，子类必须实现）

        :param payload: 请求 JSON 载荷
        :return: OneBot12 事件字典；无法识别的载荷返回 None（跳过上报）
        """

        raise NotImplementedError(i18n.t("core.adapter.must_implement_convert"))

    def convert_events(
        self, payload: Any
    ) -> "list[dict[str, Any]] | Awaitable[list[dict[str, Any]] | None] | None":
        """
        单次回调拆分为多条事件（可选覆写）

        平台一次回调携带事件数组（飞书 v2 的 ``events`` 等）时覆写本钩子返回
        事件字典列表；默认调用 :meth:`convert` 得到单条（None 时视为无事件）。
        可为同步或异步方法。

        :param payload: 请求 JSON 载荷
        :return: OneBot12 事件字典列表；无事件返回空列表或 None
        """
        event = self.convert(payload)
        return [event] if event is not None else []

    def build_response(self, payload: Any, events: "list[dict[str, Any]] | None") -> Any:
        """
        自定义应答体（可选覆写，默认 ``{"status": "ok"}``）

        平台对回调响应体有要求（特定 JSON 结构 / 加密应答）时覆写；返回 dict
        或 ``(body, status)`` / ``(body, status, headers)`` 元组。

        :param payload: 请求 JSON 载荷
        :param events: 本次上报的事件列表
        :return: HTTP 响应
        """
        return {"status": "ok"}

    async def shutdown(self) -> None:
        """
        关闭回调适配器（默认空实现）

        接收路由经 owner（平台名）归属：适配器停止/卸载时框架按 owner
        自动清理，子类无需手动注销路由。
        """


__all__ = [
    "ACCOUNT_CONNECTING",
    "ACCOUNT_FAILED",
    "ACCOUNT_OFFLINE",
    "ACCOUNT_ONLINE",
    "ACCOUNT_RECONNECTING",
    "AccountAdapter",
    "AccountHandle",
    "PollingAdapter",
    "WebhookAdapter",
]
