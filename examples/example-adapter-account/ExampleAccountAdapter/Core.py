import asyncio
from dataclasses import dataclass, field
from typing import ClassVar

# 推荐根导入（2.10+）：常用符号直接从 ErisPulse 根包导入
from ErisPulse import (
    AccountAdapter,
    BaseConfig,
    BotAccountConfig,
    RequestDSL,
    SendDSL,
    client,
)


class ExampleAccountAdapter(AccountAdapter):
    """
    按账户组织的连接型适配器示例

    演示接入「每个机器人账户各自连接」的平台（Telegram / Discord / Kook 型）：

    - 每个启用的账户对应一条连接与一个接收任务，由基类创建和回收
    - 只需实现 open_account（为账户建连）与 run_account（在连接上收事件）
    - 连接断开后的指数退避重连、关闭时的任务取消与下线上报由基类完成
    - 事件所属账户（``self`` 字段）由基类按账户补全，转换器与接收循环都不需要填
    """

    # 依赖声明（可选，2.8.0+）
    depends: ClassVar[dict] = {}
    optional_modules: ClassVar[list] = []

    # 全局配置类以嵌套类形式声明（需 @dataclass 装饰），框架自动识别 ConfigClass
    @dataclass
    class ConfigClass(BaseConfig):
        """
        ExampleAccountAdapter 配置

        :ivar endpoint: 平台 API 地址
        """

        endpoint: str = field(
            default="https://api.example.com",
            metadata={
                "description": {"i18n": "ExampleAccountAdapter.endpoint", "default": "平台 API 地址"},
                "required": False,
                "ui": {"widget": "text", "group": "connection", "order": 1},
            },
        )

    # 账户配置类：每个账户一份，账户由用户在 Dashboard 添加
    @dataclass
    class AccountConfigClass(BotAccountConfig):
        """
        单个机器人账户的配置

        :ivar token: 账户 Token
        :ivar poll_interval: 该账户两次拉取之间的间隔（秒）
        """

        token: str = field(
            default="",
            metadata={
                "description": {"i18n": "ExampleAccountAdapter.token", "default": "账户 Token"},
                "required": True,
                "secret": True,
                "ui": {"widget": "password", "group": "basic", "order": 1},
            },
        )
        poll_interval: float = field(
            default=2.0,
            metadata={
                "description": {"i18n": "ExampleAccountAdapter.poll_interval", "default": "拉取间隔（秒）"},
                "required": False,
                "min": 0.1,
                "ui": {"widget": "number", "group": "connection", "order": 2},
            },
        )

    # 长轮询的服务端挂起时长（秒）与单次 HTTP 请求的超时（秒）
    LONG_POLL_TIMEOUT_SECS: ClassVar[float] = 30.0
    HTTP_TIMEOUT_SECS: ClassVar[float] = 40.0

    def __init__(self, sdk=None):
        super().__init__(sdk=sdk)
        self.logger = self._get_logger()
        self.converter = self._setup_converter()
        # 账户名 → 该账户的拉取游标（重连后接着上次的位置，不重复拉取）
        self._cursors: dict[str, int] = {}

    def _setup_converter(self):
        """实例化事件转换器（见 Converter.py）"""
        from .Converter import ExampleAccountConverter

        return ExampleAccountConverter(self.platform or "example_account")

    # start() / shutdown() 由 AccountAdapter 基类管理，无需实现

    def account_ready(self, account) -> bool:
        """账户缺少 Token 时不启动；返回 False 时基类留痕并跳过该账户"""
        return bool(account.config.token)

    async def open_account(self, account) -> None:
        """
        为账户建连：探测机器人身份并上报上线

        抛出异常表示该账户本次建连失败，基类留痕后按退避重试。
        """
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me.get("id", "")))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account) -> None:
        """
        在账户连接上接收事件

        连接断开时返回或抛出异常即可，重连由基类负责；这里不写重试逻辑。
        """
        cursor = self._cursors.get(account.name, 0)
        while True:
            events = await self.call_api(
                "/events",
                _account=account,
                params={"after": cursor, "wait": self.LONG_POLL_TIMEOUT_SECS},
            )
            if not isinstance(events, list):
                raise ConnectionError(f"unexpected events payload for account {account.name}")
            for raw in events:
                cursor = int(raw.get("id", cursor))
                event = self.converter.convert(raw)
                if event is not None:
                    await account.emit(event)
            self._cursors[account.name] = cursor
            await asyncio.sleep(account.config.poll_interval)

    async def close_account(self, account) -> None:
        """账户收尾：清除该账户的拉取游标"""
        self._cursors.pop(account.name, None)

    class Send(SendDSL):
        """
        Send 消息发送 DSL

        At/AtAll/Reply 由框架基类处理；标准发送方法（Text/Image 等）默认
        委托 Raw_ob12，这里只需实现 Raw_ob12。
        """

        def Raw_ob12(self, message, **kwargs):
            """发送 OneBot12 格式消息段（必须实现）"""

            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    "/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs,
                )

            return asyncio.create_task(_do_send())

    class Request(RequestDSL):
        """
        Request 请求操作 DSL：处理好友申请等请求事件
        """

        async def accept(self, request_id: str = "", **kwargs):
            """同意请求：request_id 取自事件的 request_id 字段"""
            return await self._adapter.call_api(
                "/requests/approve",
                request_id=request_id or self._request_id,
                _account_id=self._account_id,
            )

        async def reject(self, reason: str = "", **kwargs):
            """拒绝请求"""
            return await self._adapter.call_api(
                "/requests/reject",
                request_id=self._request_id,
                reason=reason,
                _account_id=self._account_id,
            )

    async def call_api(self, endpoint: str, _account=None, _account_id=None, **params):
        """
        调用平台 API（发送消息等出站动作的统一入口）

        :param endpoint: 以 ``/`` 开头的平台接口路径
        :param _account: 账户句柄（接收侧调用时传入）
        :param _account_id: 账户名或机器人 ID（发送侧调用时由 DSL 传入）
        :param params: 平台参数；``params`` 键为查询参数，其余为请求体
        """
        if _account is not None:
            account_name, token = _account.name, _account.config.token
        else:
            account_name, cfg = self._resolve_account(_account_id)
            token = cfg.token
        headers = {"Authorization": "Bearer " + token}
        url = self.cfg.endpoint + endpoint
        try:
            resp = await client.post(
                url,
                json=params.get("json", {k: v for k, v in params.items() if k != "params"}),
                params=params.get("params"),
                headers=headers,
                timeout=self.HTTP_TIMEOUT_SECS,
            )
            result = await resp.json()
            if endpoint == "/me":
                return result.get("data", {})
            if endpoint == "/events":
                return result.get("data", [])
            data = result.get("data") or {}
            return self.make_response(
                data=data,
                message_id=data.get("message_id", ""),
                raw=result,
            )
        except Exception as e:
            self.logger.error(f"账户 {account_name} API 调用失败: {e}")
            return self.make_error(message=str(e))
