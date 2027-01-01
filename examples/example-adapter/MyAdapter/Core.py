import asyncio
from dataclasses import dataclass, field
from typing import ClassVar

# 推荐根导入（2.10+）：常用符号直接从 ErisPulse 根包导入，
# 深路径（ErisPulse.Core.* 等）仍保持兼容
from ErisPulse import BaseAdapter, BaseConfig, BaseI18n, I18nKey, RequestDSL, SendDSL


class MyAdapter(BaseAdapter):
    """
    MyAdapter适配器示例

    演示了如何使用框架提供的配置管理、Meta 事件和响应标准化功能，
    大幅减少样板代码。

    主要特性：
    - 声明 ConfigClass 即可自动加载/生成配置
    - 声明 I18nClass 即可自动注册翻译键到 i18n 系统
    - At/AtAll/Reply 由框架 SendDSL 基类内置
    - emit_meta() 一行发送 meta 事件
    - make_response() / make_error() 构造标准化响应
    - _resolve_account() 自动解析多账户
    - Api 内部类提供跨平台标准动作（get_user_info / get_group_list 等）
    """

    # 依赖声明（可选，2.8.0+）：
    # depends = {"adapters": ["onebot11"], "modules": []}   # 硬依赖：缺失时跳过启动
    # optional_modules = ["TranslateEngine"]                 # 软依赖：就绪/丢失时收到
    #                                                        # on_dependency_ready/lost 回调
    depends: ClassVar[dict] = {}
    optional_modules: ClassVar[list] = []

    # 全局配置类以嵌套类形式声明（需 @dataclass 装饰），框架自动识别 ConfigClass
    @dataclass
    class ConfigClass(BaseConfig):
        """MyAdapter 全局配置"""

        api_endpoint: str = field(
            default="https://api.example.com",
            metadata={
                "description": {"i18n": "MyAdapter.api_endpoint", "default": "API 地址"},
                "required": False,
                "ui": {"widget": "text", "group": "connection", "order": 1},
            },
        )
        mode: str = field(
            default="server",
            metadata={
                "description": {"i18n": "MyAdapter.mode", "default": "运行模式（server 或 client）"},
                "required": False,
                "ui": {
                    "widget": "select",
                    "group": "connection",
                    "order": 2,
                    "options": [
                        {"label": "服务器模式", "value": "server"},
                        {"label": "客户端模式", "value": "client"},
                    ],
                },
            },
        )
        token: str = field(
            default="",
            metadata={
                "description": {"i18n": "MyAdapter.token", "default": "平台 Token"},
                "required": True,
                "secret": True,
                "ui": {"widget": "password", "group": "basic", "order": 3},
            },
        )
        # example 字段：默认不写入 config.toml（不落盘），仅记录在 config.full.example
        # 运行时走默认值，用户在示例文件中按需复制到 config.toml 后生效
        request_timeout: int = field(
            default=30,
            metadata={"example": True, "min": 1, "max": 300},
        )

    # 翻译键集合以嵌套类形式声明，框架自动识别 I18nClass 并注册到 i18n 系统
    # 这里集中声明 ConfigClass 中引用的 i18n 键（以及其他业务用到的键）的多语言译文
    class I18nClass(BaseI18n):
        """MyAdapter 翻译键声明"""

        api_endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
            zh_TW="API 位址",
        )
        mode: I18nKey = I18nKey(
            default="Run mode (server or client)",
            zh_CN="运行模式（server 或 client）",
            en="Run mode (server or client)",
            ja="実行モード（server または client）",
            ru="Режим работы (server или client)",
            zh_TW="執行模式（server 或 client）",
        )
        token: I18nKey = I18nKey(
            default="Platform Token",
            zh_CN="平台 Token",
            en="Platform Token",
            ja="プラットフォームトークン",
            ru="Токен платформы",
            zh_TW="平台權杖",
        )

    # 多账户配置类同样以嵌套类形式声明（多账户时取消注释）
    # @dataclass
    # class AccountConfigClass(BotAccountConfig):
    #     """MyAdapter 多账户配置（可选）"""
    #     bot_id: str = field(default="", metadata={"description": "Bot ID", "required": True, "ui": {"widget": "text", "group": "basic", "order": 1}})
    #     bot_token: str = field(default="", metadata={"description": "Bot Token", "required": True, "secret": True, "ui": {"widget": "password", "group": "basic", "order": 2}})

    def on_config_update(self, old_config, new_config):
        """配置热更新回调"""
        self.logger.info("适配器配置已更新")
        if old_config:
            self.logger.info(f"旧配置: {old_config}")
        self.logger.info(f"新配置: {new_config}")

    class Request(RequestDSL):
        """
        请求操作 DSL 实现

        可用属性：
        - self._request_id: 请求ID
        - self._account_id: Bot 账号
        - self._adapter: 适配器实例（可调用 call_api）
        """

        async def _do_accept(self, **kwargs):
            """同意请求"""

            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=True,
                **kwargs,
            )
            return self._adapter.make_response(
                data=result,
                message=result.get("message", ""),
            )

        async def _do_reject(self, **kwargs):
            """拒绝请求"""

            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=False,
                **kwargs,
            )
            return self._adapter.make_response(
                data=result,
                message=result.get("message", ""),
            )

    class Api(BaseAdapter.Api):
        """
        标准 API 动作 DSL

        提供跨平台的 OneBot12 标准动作（get_user_info / get_group_info 等）。
        默认实现委托给 call_api，适配器可覆盖单个方法映射到平台原生 API。
        平台扩展动作通过 call("prefix.action", **params) 调用。
        """

        async def get_user_info(self, user_id: str) -> dict:
            """
            获取用户信息（覆盖示例）

            将平台原生用户信息格式映射到 OneBot12 标准字段。
            如不覆盖，默认实现会调用 call_api("get_user_info", user_id=user_id)。
            """
            result = await self._adapter.call_api(
                "get_user_info",
                user_id=user_id,
                account_id=self._account_id,
            )
            return result

        # 文件动作（OB12 文件资源模型）：基类默认先透传 call_api("upload_file" / "get_file")，
        # 适配器返回 10002（不支持的动作）时由框架默认文件后端（sdk.file）兜底——
        # upload_file 存储并签发 ep:<sha256> file_id，get_file 解析 ep: 前缀 id
        # （平台原生 id 不兜底，仍透传产生它的适配器）。ErisPulse.file.enabled = false 时仅透传。
        # 平台有原生文件接口时覆盖以下方法映射；无原生接口则无需实现，走 10002 透传兜底。
        # async def upload_file(self, *, type: str, name: str, url=None, path=None,
        #                       data=None, headers=None, sha256=None) -> dict:
        #     return await self._adapter.call_api(
        #         "upload_file", type=type, name=name, url=url, path=path,
        #         data=data, headers=headers, sha256=sha256, account_id=self._account_id,
        #     )   # data 含 file_id；平台不支持时 return self._adapter.make_error(retcode=10002)
        #
        # async def get_file(self, file_id: str, type: str = "url") -> dict:
        #     return await self._adapter.call_api(
        #         "get_file", file_id=file_id, type=type, account_id=self._account_id,
        #     )   # data 含 name / sha256 / url|path|data；平台不支持时 retcode=10002

    class Send(SendDSL):
        """
        Send消息发送DSL

        At/AtAll/Reply 由框架基类处理，无需手动管理状态。
        标准发送方法（Text/Image/Voice/Video/File）已从 SendDSL 基类继承，
        默认委托给 Raw_ob12，无需重复实现。
        使用 self._apply_modifiers(message) 合并修饰器到消息段。
        使用 self.send_context 获取发送上下文字典。
        """

        def Raw_ob12(self, message, **kwargs):
            """发送 OneBot12 格式消息（必须实现）"""

            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs,
                )

            return asyncio.create_task(_do_send())

        # 标准方法 Text/Image/Voice/Video/File/Location 已从 SendDSL 基类继承，
        # 默认委托给 Raw_ob12，无需重复实现。
        # 如需平台特定逻辑，可覆盖单个方法：
        # def Text(self, text: str):
        #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])

        # 添加平台特有的发送方法（会被 event.supports() / available_methods() 识别）：
        def Sticker(self, sticker_id: str):
            """发送平台特有贴纸（示例：平台特有方法）"""
            return self.Raw_ob12([{"type": "sticker", "data": {"id": sticker_id}}])

        # 一对多扇出的自定义维度：带 @fanout 标记的链式方法在 Send.ToMany() 下
        # 每调用一次是该维度的一个取值，框架按各维度笛卡尔积在每个发送目标上回放该调用
        # （from ErisPulse import fanout；方法须返回 Self，状态挂实例上供 Raw_ob12 读取）：
        # @fanout()
        # def Region(self, region: str) -> "Self":
        #     self._region = region
        #     return self

        def Example(self, text: str):
            """发送示例消息（继承自BaseAdapter.Send）"""
            return super().Example(text)

    # 批量调用由框架的 Api.ToMany() 承担（多账号 × 列表值参数逐条回调 call_api），适配器无需实现
    async def call_api(self, endpoint: str, **params):
        """
        调用平台API

        使用 make_response / make_error 构造标准化响应
        """
        try:
            raise NotImplementedError(f"需要实现平台特定的API调用: {endpoint}")
        except Exception as e:
            return self.make_error(message=str(e))

    async def start(self):
        """启动适配器"""
        cfg = self.cfg
        self.logger.info(f"启动MyAdapter，配置模式: {cfg.mode}")

        # 连接池示例（2.10+）：
        # - 服务端 WS：router.ws(...) 的 handler 拿到的连接已自动登记进
        #   ErisPulse.connections（owner=本适配器名），handler 内
        #   websocket.join_group("bot:xxx") 后即可被任意模块 connections.broadcast 定向推送
        # - 出站 WS：client.ws_connect(url) 同样自动登记，适配器停止时框架统一关闭
        # Bot 上线示例（使用 emit_meta 一行完成）
        # await self.emit_meta("connect", "bot_id_here", user_name="MyBot")

        raise NotImplementedError("需要实现适配器启动逻辑")

    async def shutdown(self):
        """关闭适配器"""
        self.logger.info("关闭MyAdapter")

        # Bot 下线示例
        # await self.emit_meta("disconnect", "bot_id_here")

        raise NotImplementedError("需要实现适配器关闭逻辑")
