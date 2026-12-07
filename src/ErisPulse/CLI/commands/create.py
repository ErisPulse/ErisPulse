"""
Create 命令实现

脚手架工具，快速创建 Module / Adapter 项目模板
"""

import datetime
import shutil
import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path

from rich.prompt import IntPrompt, Prompt
from rich.text import Text

from ..base import Command
from ..console import console
from ..i18n import i18n
from ..utils.display import prompt_validated, section_header
from ..utils.scaffold_text import ScaffoldText

_LICENSE_TEMPLATE = """MIT License

Copyright (c) {year} {author}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

# 生成模块/适配器模板的最低 SDK 地板（写入模板 min_sdk_version 字段）。
# 模板示例使用根导入契约（2.10 特性）与 args=/options=（2.9 特性）；pip 默认不解析
# 预发布版本，该地板不得高于已发布的正式版本，否则生成的组件会因依赖装不上或
# 加载器按 PEP 440 拒载（与 CLI/constants.py 的 INIT_ERISPULSE_DEPENDENCY 同步升版）。
_TEMPLATE_MIN_SDK_VERSION = "2.10.0"

_MODULE_PYPROJECT = """[project]
name = "ErisPulse-{name}"
version = "1.0.0"
description = "{description}"
readme = "README.md"
requires-python = ">=3.10"
license = {{ file = "LICENSE" }}
authors = [ {{ name = "{author}", email = "{email}" }} ]

dependencies = [
]

[project.urls]
"homepage" = "{homepage}"

[project.entry-points]
"erispulse.module" = {{ "{name}" = "{name}:Main" }}

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["{name}"]
"""

_MODULE_INIT = """from .Core import Main
"""

# pack 转换用：entry-point 组与类名按插件类型动态生成
_PACK_PYPROJECT = """[project]
name = "{pypi_name}"
version = "1.0.0"
description = "{description}"
readme = "README.md"
requires-python = ">=3.10"
license = {{ file = "LICENSE" }}
authors = [ {{ name = "{author}", email = "{email}" }} ]

dependencies = [
]

[project.urls]
"homepage" = "{homepage}"

[project.entry-points]
"{group}" = {{ "{entry_key}" = "{name}:{class_name}" }}

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["{name}"]
"""

_MODULE_CORE = """from dataclasses import dataclass, field

from ErisPulse import (
    SDK,
    BaseConfig,
    BaseI18n,
    BaseModule,
    Event,
    I18nKey,
    ModuleMeta,
    command,
    i18n,
    message,
    notice,
)


class Main(BaseModule):
    \"\"\"
    {text[module.doc]}
    \"\"\"

    # {text[module.config_hint]}
    @dataclass
    class ConfigClass(BaseConfig):
        \"\"\"
        {text[module.config_doc]}

        :ivar advanced_threshold: 高级阈值（docstring :ivar: 声明即为字段描述，无需 metadata）
        \"\"\"

        # example 字段：默认不写入 config.toml（仅记录在 config.full.example，用户按需启用）
        advanced_threshold: int = field(
            default=100,
            metadata={{\"example\": True, \"min\": 0}},
        )

    # {text[module.i18n_hint]}
    class I18nClass(BaseI18n):
        \"\"\"{name} translation keys\"\"\"

        meta_description: I18nKey = I18nKey(
            key=\"module.{name}.meta.description\",
            default=\"{name} module\",
            zh_CN=\"{name} 模块\",
            en=\"{name} module\",
            ja=\"{name} モジュール\",
            ru=\"Модуль {name}\",
            zh_TW=\"{name} 模組\",
        )
        hello_help: I18nKey = I18nKey(
            key=\"module.{name}.command.hello.help\",
            default=\"Send a greeting message\",
            zh_CN=\"发送问候消息\",
            en=\"Send a greeting message\",
            ja=\"挨拶メッセージを送信\",
            ru=\"Отправить приветствие\",
            zh_TW=\"發送問候訊息\",
        )
        hello_reply: I18nKey = I18nKey(
            key=\"module.{name}.command.hello.reply\",
            default=\"Hello from {name}!\",
            zh_CN=\"来自 {name} 的问候！\",
            en=\"Hello from {name}!\",
            ja=\"{name} からの挨拶です！\",
            ru=\"Привет от {name}!\",
            zh_TW=\"來自 {name} 的問候！\",
        )
        roll_help: I18nKey = I18nKey(
            key=\"module.{name}.command.roll.help\",
            default=\"Roll dice: count [sides]\",
            zh_CN=\"掷骰子：次数 [面数]\",
            en=\"Roll dice: count [sides]\",
            ja=\"サイコロを振る: 回数 [面数]\",
            ru=\"Бросить кости: количество [граней]\",
            zh_TW=\"擲骰子：次數 [面數]\",
        )
        roll_reply: I18nKey = I18nKey(
            key=\"module.{name}.command.roll.reply\",
            default=\"Rolled {{count}}d{{sides}}, total: {{total}}{{detail}}\",
            zh_CN=\"掷了 {{count}} 次 {{sides}} 面骰，总点数：{{total}}{{detail}}\",
            en=\"Rolled {{count}}d{{sides}}, total: {{total}}{{detail}}\",
            ja=\"{{sides}}面ダイスを {{count}} 回振った合計: {{total}}{{detail}}\",
            ru=\"Бросков {{count}}d{{sides}}, сумма: {{total}}{{detail}}\",
            zh_TW=\"擲了 {{count}} 次 {{sides}} 面骰，總點數：{{total}}{{detail}}\",
        )
        roll_detail: I18nKey = I18nKey(
            key=\"module.{name}.command.roll.detail\",
            default=\" (verbose: {{count}} rolls of {{sides}}-sided dice)\",
            zh_CN=\"（详细模式：{{count}} 次 {{sides}} 面骰）\",
            en=\" (verbose: {{count}} rolls of {{sides}}-sided dice)\",
            ja=\"（詳細モード: {{sides}}面ダイスを {{count}} 回）\",
            ru=\" (подробно: {{count}} бросков {{sides}}-гранного кубика)\",
            zh_TW=\"（詳細模式：{{count}} 次 {{sides}} 面骰）\",
        )
        signin_reply: I18nKey = I18nKey(
            key=\"module.{name}.command.signin.reply\",
            default=\"Signed in!\",
            zh_CN=\"签到成功\",
            en=\"Signed in!\",
            ja=\"チェックイン完了！\",
            ru=\"Готово, вы отмечены!\",
            zh_TW=\"簽到成功\",
        )

    def __init__(self, sdk: SDK = None):
        # sdk 由框架在实例化时自动注入（无需手动导入兜底）
        self.sdk = sdk
        self.logger = self.sdk.logger.get_child(\"{name}\")
        self.storage = self.sdk.storage
        self.adapter = self.sdk.adapter
        self.client = self.sdk.client

        self.logger.info(\"{text[module.log.init_done]}\")

    @staticmethod
    def get_meta() -> ModuleMeta:
        \"\"\"
        {text[module.meta_doc]}
        \"\"\"
        return ModuleMeta(
            name=\"{name}\",
            # description 支持 i18n 字典（key 由 I18nClass 注册），也可用纯字符串
            description={{\"i18n\": \"module.{name}.meta.description\", \"default\": \"{name} module\"}},
            version=\"0.1.0\",
            author=\"ErisDev\",
            # 最低 SDK 版本（可选）：不满足时框架在加载期明确报错并跳过本模块
            min_sdk_version=\"{min_sdk}\",
            group=\"default\",
            tags=[\"{name}\"],
            # 对外服务白名单（可选）：声明后其他模块可经 sdk.module.call() 调用这些方法；
            # 缺省时公开方法全开放（限制由用户通过 scope.actions 配置）。
            # dict 形态可声明 description 与 parameters 参数提示（供 sdk.module.services()
            # 服务目录 / AI 智能体消费）；未声明的参数自动取方法 docstring 的 :param: 行
            # services=[
            #     "get_welcome_message",
            #     {{"name": "render", "description": "渲染", "parameters": {{"html": "HTML 文本"}}}},
            # ],
        )

    @staticmethod
    def get_load_strategy():
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(
            lazy_load=False,
            priority=100,
            # 依赖声明（可选）：缺失依赖的模块会被跳过加载；
            # 被依赖模块卸载/热重载时，本模块将级联卸载/重载
            # depends=[],
        )

    async def on_load(self, event: dict) -> bool:
        \"\"\"
        {text[module.on_load_doc]}

        :param event: event data
        :return: processing result
        \"\"\"
        await self._register_commands()
        await self._register_message_handlers()
        self.logger.info((\"{text[module.log.loaded]}\").format(event=event))
        return True

    async def on_unload(self, event: dict) -> bool:
        \"\"\"
        {text[module.on_unload_doc]}

        :param event: event data
        :return: processing result
        \"\"\"
        self.logger.info((\"{text[module.log.unloaded]}\").format(event=event))
        return True

    def on_config_update(self, old_config, new_config):
        \"\"\"{text[module.config_updated_doc]}\"\"\"
        self.logger.info(\"{text[module.log.config_updated]}\")

    async def _register_commands(self):
        # 命令权限（可选）：permission 为调用函数，返回 True 才执行命令；
        # master=True 限定框架主人（仅开发者默认值，用户可在统一覆写系统
        # ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false 覆写收紧或放开）；
        # 跨命令的用户黑白名单用覆写系统 ACL
        # （ErisPulse.event.overrides.acl 或 overrides.acl.set(name, allow/deny)，命令名支持 glob）；
        # 模块级可用性 / 事件准入 / 出站限制由作用域 scope 管理（用户可控）
        # 命令支持声明式参数与选项（args= / options=）：框架自动解析并按名注入处理器参数，
        # 用户输入错误自动回复本地化提示与用法（类型：str/int/float/bool/literal/duration/rest）
        @command(\"hello\", help=i18n.t(\"module.{name}.command.hello.help\"))
        async def hello_command(event: Event):
            await event.reply(i18n.t(\"module.{name}.command.hello.reply\"))

        # {text[module.roll_hint]}
        @command(
            \"roll\",
            args=\"<count:int> [sides:int=6]\",
            options={{\"verbose\": \"-v/--verbose\"}},
            help=i18n.t(\"module.{name}.command.roll.help\"),
        )
        async def roll_command(event: Event, count: int, sides: int = 6, verbose: bool = False):
            import random

            total = sum(random.randint(1, sides) for _ in range(count))
            detail = i18n.t(\"module.{name}.command.roll.detail\", count=count, sides=sides) if verbose else \"\"
            await event.reply(i18n.t(\"module.{name}.command.roll.reply\", count=count, sides=sides, total=total, detail=detail))

    async def _register_message_handlers(self):
        @message.on_private_message()
        async def private_message_handler(event: Event):
            self.logger.info((\"{text[module.log.private_message]}\").format(content=event.get_text()))

        @message.on_group_message()
        async def group_message_handler(event: Event):
            pass

        # 消息装饰器支持 pattern（glob 通配符）/ regex（正则），不匹配则不触发
        @message.on_message(pattern=\"{text[module.signin_pattern]}\")
        async def signin_handler(event: Event):
            await event.reply(i18n.t(\"module.{name}.command.signin.reply\"))

        @notice.on_friend_add()
        async def friend_add_handler(event: Event):
            self.logger.info((\"{text[module.log.friend_add]}\").format(nickname=event.get_user_nickname()))
"""

_ADAPTER_PYPROJECT = """[project]
name = "ErisPulse-{name}"
version = "1.0.0"
description = "{description}"
readme = "README.md"
requires-python = ">=3.10"
license = {{ file = "LICENSE" }}
authors = [ {{ name = "{author}", email = "{email}" }} ]

dependencies = [
]

[project.urls]
"homepage" = "{homepage}"

[project.entry-points]
"erispulse.adapter" = {{ "{entry_key}" = "{name}:{name}" }}

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["{name}"]
"""

_ADAPTER_INIT = """from .Core import {name}
from .Converter import {converter_name}

__all__ = [
    "{name}",
    "{converter_name}"
]
"""

_ADAPTER_CORE = """import asyncio
import json
from dataclasses import dataclass, field
from typing import ClassVar
from ErisPulse import BaseAdapter, BaseConfig, BaseI18n, I18nKey, router, i18n


class {name}(BaseAdapter):
    \"\"\"
    {text[adapter.doc]}
    \"\"\"

    # 依赖声明（可选，ErisPulse 2.9.0+）：
    # depends = {{"adapters": [], "modules": []}}   # 硬依赖：缺失时跳过启动
    # optional_modules = []                          # 软依赖：就绪/丢失时收到
    #                                               # on_dependency_ready/lost 回调
    depends: ClassVar[dict] = {{}}
    optional_modules: ClassVar[list] = []

    # 声明所需最低 SDK 版本：不满足时框架在加载期明确报错并跳过本适配器（可选）
    min_sdk_version = "{min_sdk}"

    # {text[adapter.config_hint]}
    @dataclass
    class ConfigClass(BaseConfig):
        \"\"\"
        {text[adapter.config_doc]}

        :ivar request_timeout: 请求超时秒数（docstring :ivar: 声明即为字段描述，无需 metadata）
        \"\"\"

        endpoint: str = field(
            default="https://api.example.com",
            metadata={{
                "description": {{"i18n": "adapter.{name}.endpoint", "default": "Platform API Endpoint"}},
                "required": False,
                "ui": {{"widget": "text", "group": "connection", "order": 1}},
            }},
        )
        token: str = field(
            default="",
            metadata={{
                "description": {{"i18n": "adapter.{name}.token", "default": "Platform Token"}},
                "required": True,
                "secret": True,
                "ui": {{"widget": "password", "group": "basic", "order": 2}},
            }},
        )
        # example 字段：默认不写入 config.toml（仅记录在 config.full.example，用户按需启用）
        request_timeout: int = field(
            default=30,
            metadata={{"example": True, "min": 1, "max": 300}},
        )

    # {text[adapter.i18n_hint]}
    class I18nClass(BaseI18n):
        \"\"\"{name} translation keys\"\"\"

        endpoint: I18nKey = I18nKey(
            key="adapter.{name}.endpoint",
            default="Platform API Endpoint",
            zh_CN="平台 API 地址",
            en="Platform API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
            zh_TW="API 位址",
        )
        token: I18nKey = I18nKey(
            key="adapter.{name}.token",
            default="Platform Token",
            zh_CN="平台 Token",
            en="Platform Token",
            ja="トークン",
            ru="Токен",
            zh_TW="權杖",
        )

    def __init__(self, sdk=None):
        super().__init__(sdk=sdk)
        self.logger = self._get_logger()
        self.converter = self._setup_converter()
        self.convert = self.converter.convert

    def on_config_update(self, old_config, new_config):
        \"\"\"Called when adapter config hot-reloads\"\"\"
        self.logger.info("{text[adapter.log.config_updated]}")

    def _setup_converter(self):
        from .Converter import {converter_name}
        return {converter_name}()

    class Send(BaseAdapter.Send):
        \"\"\"
        {text[adapter.dsl.send_doc]}
        \"\"\"

        def Raw_ob12(self, message, **kwargs):
            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs,
                )
            return asyncio.create_task(_do_send())

        # {text[adapter.dsl.send_std_methods_hint]}
        # {text[adapter.dsl.send_override_hint]}
        # def Text(self, text: str):
        #     return self.Raw_ob12([{{"type": "text", "data": {{"text": text}}}}])

        # {text[adapter.dsl.send_extra_methods_hint]}
        # def Sticker(self, sticker_id: str):
        #     return self.Raw_ob12([{{"type": "sticker", "data": {{"id": sticker_id}}}}])

    class Request(BaseAdapter.Request):
        \"\"\"
        {text[adapter.dsl.request_doc]}
        \"\"\"

        async def _do_accept(self, **kwargs):
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                approve=True,
                account_id=self._account_id,
                **kwargs,
            )
            return {{
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }}

        async def _do_reject(self, **kwargs):
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                approve=False,
                account_id=self._account_id,
                **kwargs,
            )
            return {{
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }}

    class Api(BaseAdapter.Api):
        \"\"\"
        {text[adapter.dsl.api_doc]}
        \"\"\"

        # {text[adapter.dsl.api_std_methods_hint]}
        # {text[adapter.dsl.api_override_hint]}
        # async def get_user_info(self, user_id: str) -> dict:
        #     raw = await self._adapter._request("GET", f"/users/{{user_id}}")
        #     return self._adapter.make_response(data={{...}}, raw=raw)

    async def start(self):
        \"\"\"Start the adapter\"\"\"
        cfg = self.cfg
        self.logger.info("{text[adapter.log.starting]}")

        router.register_websocket(
            module_name="{entry_key}",
            path="/ws",
            handler=self._ws_handler,
        )
        self.logger.info("{text[adapter.log.ws_registered]}")

    async def _ws_handler(self, websocket):
        bot_id = self._get_bot_id()

        # 连接已由框架自动登记进连接池（ErisPulse.connections）：
        # meta 供跨模块查看，join_group 后可被 connections.broadcast 定向推送
        websocket.meta["bot_id"] = bot_id
        websocket.join_group(f"bot:{{bot_id}}")

        await self.emit_meta("connect", bot_id, user_name="{name}")
        self.logger.info("{text[adapter.log.bot_connected]}")

        try:
            while True:
                data = await websocket.receive_text()
                raw = json.loads(data)
                event = self.convert(raw)
                if event:
                    await self.emit_event(event)
        except Exception as e:
            self.logger.warning("{text[adapter.log.connection_lost]}")
        finally:
            await self.emit_meta("disconnect", bot_id)
            self.logger.info("{text[adapter.log.bot_disconnected]}")

    async def shutdown(self):
        \"\"\"Shut down the adapter\"\"\"
        router.unregister_websocket("{entry_key}", "/ws")
        self.logger.info("{text[adapter.log.shutdown]}")

    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        \"\"\"Call platform API (account_id carries the framework account binding; single-account implementations may ignore it)\"\"\"
        from ErisPulse import client

        cfg = self.cfg
        headers = {{"Authorization": "Bearer " + cfg.token}}
        url = cfg.endpoint + endpoint

        try:
            resp = await client.post(
                url,
                json=params,
                headers=headers,
                timeout=30,
                max_retries=2,
            )
            result = await resp.json()
            return self.make_response(
                data=result.get("data"),
                message_id=result.get("data", {{}}).get("message_id", ""),
                raw=result,
            )
        except Exception as e:
            self.logger.error(("{text[adapter.log.api_call_failed]}").format(error=e))
            return self.make_error(message=str(e))
"""


_ADAPTER_CORE_POLLING = """import asyncio
from dataclasses import dataclass, field
from typing import ClassVar
from ErisPulse import PollingAdapter, BaseConfig, BaseI18n, I18nKey, client


class {name}(PollingAdapter):
    \"\"\"
    {text[adapter.polling.doc]}
    \"\"\"

    # 依赖声明（可选，ErisPulse 2.9.0+）：
    # depends = {{"adapters": [], "modules": []}}   # 硬依赖：缺失时跳过启动
    # optional_modules = []                          # 软依赖：就绪/丢失时收到
    #                                               # on_dependency_ready/lost 回调
    depends: ClassVar[dict] = {{}}
    optional_modules: ClassVar[list] = []

    # 声明所需最低 SDK 版本：不满足时框架在加载期明确报错并跳过本适配器（可选）
    min_sdk_version = "{min_sdk}"

    # 轮询间隔（秒）：声明了下方 ConfigClass.poll_interval 字段后以配置值为准
    poll_interval = 5.0

    # {text[adapter.config_hint]}
    @dataclass
    class ConfigClass(BaseConfig):
        \"\"\"
        {text[adapter.config_doc]}

        :ivar poll_interval: 轮询间隔秒数（热更新生效）
        \"\"\"

        endpoint: str = field(
            default="https://api.example.com",
            metadata={{
                "description": {{"i18n": "adapter.{name}.endpoint", "default": "Platform API Endpoint"}},
                "required": False,
                "ui": {{"widget": "text", "group": "connection", "order": 1}},
            }},
        )
        token: str = field(
            default="",
            metadata={{
                "description": {{"i18n": "adapter.{name}.token", "default": "Platform Token"}},
                "required": True,
                "secret": True,
                "ui": {{"widget": "password", "group": "basic", "order": 2}},
            }},
        )
        poll_interval: float = field(
            default=5.0,
            metadata={{
                "description": {{"i18n": "adapter.{name}.poll_interval", "default": "Polling interval (seconds)"}},
                "required": False,
                "min": 0.1,
                "ui": {{"widget": "number", "group": "connection", "order": 3}},
            }},
        )

    # {text[adapter.i18n_hint]}
    class I18nClass(BaseI18n):
        \"\"\"{name} translation keys\"\"\"

        endpoint: I18nKey = I18nKey(
            key="adapter.{name}.endpoint",
            default="Platform API Endpoint",
            zh_CN="平台 API 地址",
            en="Platform API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
            zh_TW="API 位址",
        )
        token: I18nKey = I18nKey(
            key="adapter.{name}.token",
            default="Platform Token",
            zh_CN="平台 Token",
            en="Platform Token",
            ja="トークン",
            ru="Токен",
            zh_TW="權杖",
        )
        poll_interval: I18nKey = I18nKey(
            key="adapter.{name}.poll_interval",
            default="Polling interval (seconds)",
            zh_CN="轮询间隔（秒）",
            en="Polling interval (seconds)",
            ja="ポーリング間隔（秒）",
            ru="Интервал опроса (сек)",
            zh_TW="輪詢間隔（秒）",
        )

    def __init__(self, sdk=None):
        super().__init__(sdk=sdk)
        self.logger = self._get_logger()
        self.converter = self._setup_converter()

    def on_config_update(self, old_config, new_config):
        \"\"\"Called when adapter config hot-reloads\"\"\"
        self.logger.info("{text[adapter.log.config_updated]}")

    def _setup_converter(self):
        from .Converter import {converter_name}
        return {converter_name}()

    # start() / shutdown() 由 PollingAdapter 基类管理：
    # start 拉起带指数退避的轮询循环后立即返回；shutdown 时框架按 owner 自动取消

    async def fetch_events(self):
        \"\"\"
        {text[adapter.polling.fetch_doc]}
        \"\"\"
        cfg = self.cfg
        # TODO: 替换为平台的增量拉取接口（如 Telegram getUpdates，配合 offset 去重）
        resp = await client.get(
            f"{{cfg.endpoint}}/getUpdates",
            headers={{"Authorization": "Bearer " + cfg.token}},
        )
        data = await resp.json()
        return data.get("events", [])

    def convert_one(self, raw):
        \"\"\"
        {text[adapter.polling.convert_one_doc]}
        \"\"\"
        # TODO: 按平台事件结构调整（Converter 模板已给出 message 型骨架）
        return self.converter.convert(raw)

    class Send(PollingAdapter.Send):
        \"\"\"
        {text[adapter.dsl.send_doc]}
        \"\"\"

        def Raw_ob12(self, message, **kwargs):
            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs,
                )
            return asyncio.create_task(_do_send())

        # {text[adapter.dsl.send_std_methods_hint]}
        # {text[adapter.dsl.send_override_hint]}
        # def Text(self, text: str):
        #     return self.Raw_ob12([{{"type": "text", "data": {{"text": text}}}}])

        # {text[adapter.dsl.send_extra_methods_hint]}
        # def Sticker(self, sticker_id: str):
        #     return self.Raw_ob12([{{"type": "sticker", "data": {{"id": sticker_id}}}}])

    # Request / Api 内部类继承基类默认实现即可；如需平台特定逻辑可按需覆盖

    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        \"\"\"Call platform API (account_id carries the framework account binding; single-account implementations may ignore it)\"\"\"
        cfg = self.cfg
        headers = {{"Authorization": "Bearer " + cfg.token}}
        url = cfg.endpoint + endpoint

        try:
            resp = await client.post(
                url,
                json=params,
                headers=headers,
                timeout=30,
                max_retries=2,
            )
            result = await resp.json()
            return self.make_response(
                data=result.get("data"),
                message_id=result.get("data", {{}}).get("message_id", ""),
                raw=result,
            )
        except Exception as e:
            self.logger.error(("{text[adapter.log.api_call_failed]}").format(error=e))
            return self.make_error(message=str(e))
"""


_ADAPTER_CORE_WEBHOOK = """import asyncio
from dataclasses import dataclass, field
from typing import ClassVar
from ErisPulse import WebhookAdapter, BaseConfig, BaseI18n, I18nKey, client


class {name}(WebhookAdapter):
    \"\"\"
    {text[adapter.webhook.doc]}
    \"\"\"

    # 依赖声明（可选，ErisPulse 2.9.0+）：
    # depends = {{"adapters": [], "modules": []}}   # 硬依赖：缺失时跳过启动
    # optional_modules = []                          # 软依赖：就绪/丢失时收到
    #                                               # on_dependency_ready/lost 回调
    depends: ClassVar[dict] = {{}}
    optional_modules: ClassVar[list] = []

    # 声明所需最低 SDK 版本：不满足时框架在加载期明确报错并跳过本适配器（可选）
    min_sdk_version = "{min_sdk}"

    # {text[adapter.config_hint]}
    @dataclass
    class ConfigClass(BaseConfig):
        \"\"\"
        {text[adapter.config_doc]}
        \"\"\"

        endpoint: str = field(
            default="https://api.example.com",
            metadata={{
                "description": {{"i18n": "adapter.{name}.endpoint", "default": "Platform API Endpoint"}},
                "required": False,
                "ui": {{"widget": "text", "group": "connection", "order": 1}},
            }},
        )
        token: str = field(
            default="",
            metadata={{
                "description": {{"i18n": "adapter.{name}.token", "default": "Verify Token (empty = accept all)"}},
                "required": False,
                "secret": True,
                "ui": {{"widget": "password", "group": "basic", "order": 2}},
            }},
        )

    # {text[adapter.i18n_hint]}
    class I18nClass(BaseI18n):
        \"\"\"{name} translation keys\"\"\"

        endpoint: I18nKey = I18nKey(
            key="adapter.{name}.endpoint",
            default="Platform API Endpoint",
            zh_CN="平台 API 地址",
            en="Platform API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
            zh_TW="API 位址",
        )
        token: I18nKey = I18nKey(
            key="adapter.{name}.token",
            default="Verify Token (empty = accept all)",
            zh_CN="校验 Token（留空放行全部请求）",
            en="Verify Token (empty = accept all)",
            ja="検証トークン（空なら全許可）",
            ru="Токен проверки (пусто = разрешить все)",
            zh_TW="校驗權杖（留空放行全部請求）",
        )

    def __init__(self, sdk=None):
        super().__init__(sdk=sdk)
        self.logger = self._get_logger()
        self.converter = self._setup_converter()

    def on_config_update(self, old_config, new_config):
        \"\"\"Called when adapter config hot-reloads\"\"\"
        self.logger.info("{text[adapter.log.config_updated]}")

    def _setup_converter(self):
        from .Converter import {converter_name}
        return {converter_name}()

    # start() / shutdown() 由 WebhookAdapter 基类管理：
    # start 在框架 router 上注册 POST /{entry_key}/webhook 接收路由（owner 归属，
    # 卸载自动清理）；回调地址经 sdk.adapter.get_connection_info("{entry_key}") 查询

    def verify_request(self, request) -> bool:
        \"\"\"
        {text[adapter.webhook.verify_doc]}
        \"\"\"
        cfg = self.cfg
        if not cfg.token:
            return True
        # TODO: 按平台校验方式调整（签名头 / query token / 时间戳防重放等）
        auth = request.headers.get("authorization", "")
        return auth == f"Bearer {{cfg.token}}"

    def convert(self, payload):
        \"\"\"
        {text[adapter.webhook.convert_doc]}
        \"\"\"
        # TODO: 按平台回调载荷结构调整（Converter 模板已给出 message 型骨架）
        return self.converter.convert(payload)

    class Send(WebhookAdapter.Send):
        \"\"\"
        {text[adapter.dsl.send_doc]}
        \"\"\"

        def Raw_ob12(self, message, **kwargs):
            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs,
                )
            return asyncio.create_task(_do_send())

        # {text[adapter.dsl.send_std_methods_hint]}
        # {text[adapter.dsl.send_override_hint]}
        # def Text(self, text: str):
        #     return self.Raw_ob12([{{"type": "text", "data": {{"text": text}}}}])

        # {text[adapter.dsl.send_extra_methods_hint]}
        # def Sticker(self, sticker_id: str):
        #     return self.Raw_ob12([{{"type": "sticker", "data": {{"id": sticker_id}}}}])

    # Request / Api 内部类继承基类默认实现即可；如需平台特定逻辑可按需覆盖

    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        \"\"\"Call platform API (account_id carries the framework account binding; single-account implementations may ignore it)\"\"\"
        cfg = self.cfg
        headers = {{"Authorization": "Bearer " + cfg.token}}
        url = cfg.endpoint + endpoint

        try:
            resp = await client.post(
                url,
                json=params,
                headers=headers,
                timeout=30,
                max_retries=2,
            )
            result = await resp.json()
            return self.make_response(
                data=result.get("data"),
                message_id=result.get("data", {{}}).get("message_id", ""),
                raw=result,
            )
        except Exception as e:
            self.logger.error(("{text[adapter.log.api_call_failed]}").format(error=e))
            return self.make_error(message=str(e))
"""

_ADAPTER_CORE_ACCOUNT = """import asyncio
from dataclasses import dataclass, field
from typing import ClassVar
from ErisPulse import AccountAdapter, BaseConfig, BaseI18n, BotAccountConfig, I18nKey, RequestDSL, SendDSL, client


class {name}(AccountAdapter):
    \"\"\"
    {text[adapter.account.doc]}
    \"\"\"

    # 依赖声明（可选，ErisPulse 2.9.0+）：
    # depends = {{"adapters": [], "modules": []}}   # 硬依赖：缺失时跳过启动
    # optional_modules = []                          # 软依赖：就绪/丢失时收到
    #                                               # on_dependency_ready/lost 回调
    depends: ClassVar[dict] = {{}}
    optional_modules: ClassVar[list] = []

    # 声明所需最低 SDK 版本：不满足时框架在加载期明确报错并跳过本适配器（可选）
    min_sdk_version = "{min_sdk}"

    # 单次 API 请求超时（秒）：行为参数以命名类属性声明，不散落硬编码
    HTTP_TIMEOUT_SECS: ClassVar[float] = 40.0

    # {text[adapter.config_hint]}
    @dataclass
    class ConfigClass(BaseConfig):
        \"\"\"
        {text[adapter.config_doc]}

        :ivar endpoint: 平台 API 地址（各账户共用）
        \"\"\"

        endpoint: str = field(
            default="https://api.example.com",
            metadata={{
                "description": {{"i18n": "adapter.{name}.endpoint", "default": "Platform API Endpoint"}},
                "required": False,
                "ui": {{"widget": "text", "group": "connection", "order": 1}},
            }},
        )

    # 账户配置类：每个机器人账户一份，账户由用户在 Dashboard/配置文件中添加，
    # 基类把启用的账户逐个交给 open_account / run_account
    @dataclass
    class AccountConfigClass(BotAccountConfig):
        \"\"\"
        单个机器人账户的配置

        :ivar token: 账户 Token（未配置的账户不会启动）
        :ivar poll_interval: 该账户两次拉取之间的间隔（秒）
        \"\"\"

        token: str = field(
            default="",
            metadata={{
                "description": {{"i18n": "adapter.{name}.token", "default": "Account Token"}},
                "required": True,
                "secret": True,
                "ui": {{"widget": "password", "group": "basic", "order": 1}},
            }},
        )
        poll_interval: float = field(
            default=2.0,
            metadata={{
                "description": {{"i18n": "adapter.{name}.poll_interval", "default": "Polling interval (seconds)"}},
                "required": False,
                "min": 0.1,
                "ui": {{"widget": "number", "group": "connection", "order": 2}},
            }},
        )

    # {text[adapter.i18n_hint]}
    class I18nClass(BaseI18n):
        \"\"\"{name} translation keys\"\"\"

        endpoint: I18nKey = I18nKey(
            key="adapter.{name}.endpoint",
            default="Platform API Endpoint",
            zh_CN="平台 API 地址",
            en="Platform API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
            zh_TW="API 位址",
        )
        token: I18nKey = I18nKey(
            key="adapter.{name}.token",
            default="Account Token",
            zh_CN="账户 Token",
            en="Account Token",
            ja="アカウントトークン",
            ru="Токен аккаунта",
            zh_TW="帳戶權杖",
        )
        poll_interval: I18nKey = I18nKey(
            key="adapter.{name}.poll_interval",
            default="Polling interval (seconds)",
            zh_CN="轮询间隔（秒）",
            en="Polling interval (seconds)",
            ja="ポーリング間隔（秒）",
            ru="Интервал опроса (сек)",
            zh_TW="輪詢間隔（秒）",
        )

    def __init__(self, sdk=None):
        super().__init__(sdk=sdk)
        self.logger = self._get_logger()
        self.converter = self._setup_converter()
        # 账户名 → 该账户的拉取游标（重连后接着上次的位置，不重复拉取）
        self._cursors: dict[str, int] = {{}}

    def on_config_update(self, old_config, new_config):
        \"\"\"Called when adapter config hot-reloads\"\"\"
        self.logger.info("{text[adapter.log.config_updated]}")

    def _setup_converter(self):
        from .Converter import {converter_name}
        return {converter_name}()

    # start() / shutdown() 由 AccountAdapter 基类管理，无需实现：
    # start 为每个启用的账户各起一个监督任务（断线指数退避重连），
    # 关闭时取消任务、执行 close_account 并上报下线

    def account_ready(self, account) -> bool:
        \"\"\"
        {text[adapter.account.ready_doc]}
        \"\"\"
        if not account.config.token:
            self.logger.warning(
                ("{text[adapter.account.log.token_missing]}").format(name=account.name)
            )
            return False
        return True

    async def open_account(self, account) -> None:
        \"\"\"
        {text[adapter.account.open_doc]}
        \"\"\"
        # TODO: 替换为平台的身份探测接口（从响应中取出机器人 ID）
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me.get("id", "")))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account) -> None:
        \"\"\"
        {text[adapter.account.run_doc]}
        \"\"\"
        cursor = self._cursors.get(account.name, 0)
        while True:
            # TODO: 替换为平台的增量拉取接口（长轮询挂起时长/游标字段按平台调整）
            events = await self.call_api(
                "/events",
                _account=account,
                params={{"after": cursor, "wait": 30}},
            )
            for raw in events:
                cursor = int(raw.get("id", cursor))
                event = self.converter.convert(raw)
                if event is not None:
                    # 事件的 self 字段（platform/user_id/account_id）由基类按账户补全
                    await account.emit(event)
            self._cursors[account.name] = cursor
            await asyncio.sleep(account.config.poll_interval)

    async def close_account(self, account) -> None:
        \"\"\"
        {text[adapter.account.close_doc]}
        \"\"\"
        self._cursors.pop(account.name, None)

    class Send(SendDSL):
        \"\"\"
        {text[adapter.dsl.send_doc]}
        \"\"\"

        def Raw_ob12(self, message, **kwargs):
            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs,
                )
            return asyncio.create_task(_do_send())

        # {text[adapter.dsl.send_std_methods_hint]}
        # {text[adapter.dsl.send_override_hint]}
        # def Text(self, text: str):
        #     return self.Raw_ob12([{{"type": "text", "data": {{"text": text}}}}])

    class Request(RequestDSL):
        \"\"\"
        {text[adapter.dsl.request_doc]}
        \"\"\"

        async def _do_accept(self, **kwargs):
            # TODO: 替换为平台的同意接口
            return await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                approve=True,
                _account_id=self._account_id,
                **kwargs,
            )

        async def _do_reject(self, **kwargs):
            # TODO: 替换为平台的拒绝接口
            return await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                approve=False,
                _account_id=self._account_id,
                **kwargs,
            )

    # Api 内部类继承基类默认实现即可；如需平台特定方法可按需覆盖

    async def call_api(self, endpoint: str, _account=None, _account_id=None, **params):
        \"\"\"Call platform API; _account/_account_id select the account (receive side passes _account, send side passes _account_id via DSL)\"\"\"
        if _account is not None:
            token = _account.config.token
        else:
            _, cfg = self._resolve_account(_account_id)
            token = cfg.token
        headers = {{"Authorization": "Bearer " + token}}
        url = self.cfg.endpoint + endpoint

        try:
            resp = await client.post(
                url,
                json={{k: v for k, v in params.items() if k != "params"}},
                params=params.get("params"),
                headers=headers,
                timeout=self.HTTP_TIMEOUT_SECS,
                max_retries=2,
            )
            result = await resp.json()
            return self.make_response(
                data=result.get("data"),
                message_id=result.get("data", {{}}).get("message_id", ""),
                raw=result,
            )
        except Exception as e:
            self.logger.error(("{text[adapter.log.api_call_failed]}").format(error=e))
            return self.make_error(message=str(e))
"""

# 适配器 --template 选项 → 核心模板映射（ws-server 保持既有默认行为）
_ADAPTER_CORE_TEMPLATES = {
    "ws-server": _ADAPTER_CORE,
    "polling": _ADAPTER_CORE_POLLING,
    "webhook": _ADAPTER_CORE_WEBHOOK,
    "account": _ADAPTER_CORE_ACCOUNT,
}


_ADAPTER_CONVERTER = """\"\"\"
{text[adapter.converter_doc]}
\"\"\"

from ErisPulse.Core.Bases import BaseConverter


class {converter_name}(BaseConverter):
    \"\"\"
    {converter_name} converter class

    Converts platform-specific event formats to the ErisPulse standard OneBot12 format.
    Inherits BaseConverter to reuse common field construction (build_base_event)
    and message-segment helpers (text/at/image).
    \"\"\"

    def __init__(self):
        super().__init__(platform="{entry_key}")

    def convert(self, raw_event: dict) -> dict | None:
        \"\"\"
        Convert a platform-native event to the OneBot12 standard format

        :param raw_event: raw platform event data
        :return: OneBot12 event dict, or None if unrecognized
        \"\"\"
        if not isinstance(raw_event, dict):
            return None

        event_type = raw_event.get("type", "")
        base = self.build_base_event(raw_event, event_type)

        if event_type == "message":
            base["type"] = "message"
            base["detail_type"] = "private" if raw_event.get("is_private") else "group"
            base["user_id"] = str(raw_event.get("sender_id", ""))
            base["message"] = [self.text(raw_event.get("content", ""))]
            base["alt_message"] = raw_event.get("content", "")
            return base

        return None
"""

_README_MODULE = """<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="{name}" />

# {name}

**{description}**

<p>
  <a href="https://pypi.org/project/ErisPulse-{name}/"><img src="https://img.shields.io/pypi/v/ErisPulse-{name}?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse-{name}/"><img src="https://img.shields.io/badge/Python-3.10+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://github.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/Powered_by-ErisPulse-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="ErisPulse"></a>
</p>

</div>

---

## 安装

```bash
epsdk install ErisPulse-{name}
```
"""

_README_ADAPTER = """<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="{name}" />

# {name}

**{description}**

<p>
  <a href="https://pypi.org/project/ErisPulse-{name}/"><img src="https://img.shields.io/pypi/v/ErisPulse-{name}?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse-{name}/"><img src="https://img.shields.io/badge/Python-3.10+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://github.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/Powered_by-ErisPulse-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="ErisPulse"></a>
</p>

</div>

---

## 安装

```bash
epsdk install ErisPulse-{name}
```

## 使用

在 `config.toml` 中启用适配器:

```toml
[ErisPulse.adapters.status]
{name_snake} = true
```

## 配置

```toml
[{name}]
mode = "server"

[{name}.server]
path = "/webhook"

[{name}.client]
url = "http://127.0.0.1:8080"
token = ""
```
"""


def _camel_to_snake(name: str) -> str:
    """
    将 PascalCase/CamelCase 名称转换为 snake_case

    :param name: [str] 原始名称
    :return: [str] 转换后的 snake_case 名称
    """
    import re

    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name)
    s = re.sub(r"(?<=[A-Z])([A-Z])(?=[a-z])", r"_\1", s)
    return s.lower().lstrip("_")


def _to_converter_name(name: str) -> str:
    """
    根据适配器名称生成转换器类名

    :param name: [str] 适配器名称
    :return: [str] 转换器类名（名称后追加 Converter）
    """
    return f"{name}Converter"


def _validate_name(name: str) -> bool:
    """
    校验项目/模块/适配器名称是否合法

    名称必须以字母开头，且只能包含字母、数字和下划线。

    :param name: [str] 待校验的名称
    :return: [bool] 合法返回 True，否则 False
    """
    if not name:
        return False
    if not name[0].isalpha():
        return False
    return all(c.isalnum() or c == "_" for c in name)


def _copy_erispulse_logo(project_dir: Path) -> None:
    """
    将 ErisPulseLogo.png 拷贝到项目的 .github/assets/ 目录

    :param project_dir: [Path] 项目根目录
    """
    import shutil

    logo_src = Path(__file__).parent.parent / "assets" / "ErisPulseLogo.png"
    if not logo_src.exists():
        return
    dest = project_dir / ".github" / "assets" / "ErisPulseLogo.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(logo_src, dest)


_PROJECT_GITIGNORE = (
    "# Python\n"
    "__pycache__/\n"
    "*.py[cod]\n"
    "*$py.class\n"
    "build/\n"
    "dist/\n"
    "*.egg-info/\n"
    ".eggs/\n"
    "\n"
    "# Virtual environments and local env files\n"
    ".venv/\n"
    "venv/\n"
    "env/\n"
    ".env\n"
    "\n"
    "# Tool caches\n"
    ".pytest_cache/\n"
    ".mypy_cache/\n"
    ".ruff_cache/\n"
    ".coverage\n"
    "coverage.xml\n"
    "htmlcov/\n"
    "\n"
    "# Library projects don't commit the lockfile (uv.lock is for local dev only)\n"
    "uv.lock\n"
    "\n"
    "# ErisPulse runtime data (config contains tokens, keep out of VCS)\n"
    "config/\n"
    "data/\n"
    "logs/\n"
    ".erispulse/\n"
    "\n"
    "# Editor and system files\n"
    ".idea/\n"
    ".vscode/\n"
    "*.swp\n"
    ".DS_Store\n"
)


def _write_project_gitignore(project_dir: Path) -> None:
    """
    为可发布项目写入 .gitignore（已存在则跳过）

    排除运行时产物（config/data/logs）、lockfile 与缓存；
    config.example.toml 等模板文件不在排除范围。

    :param project_dir: [Path] 项目根目录
    """
    gitignore_file = project_dir / ".gitignore"
    if gitignore_file.exists():
        return
    gitignore_file.write_text(_PROJECT_GITIGNORE, encoding="utf-8")


def _scaffold_text(name: str) -> dict:
    """
    构建当前语言的脚手架文案映射，并预填充 {name} 占位符

    :param name: [str] 模块/适配器名称
    :return: [dict] ScaffoldText.all() 的文案字典（含占位符替换）
    """
    st = ScaffoldText()
    return {
        key: (value.replace("{name}", name) if value else value)
        for key, value in st.all().items()
    }


class CreateCommand(Command):
    """
    create 命令

    脚手架工具，快速创建 Module / Adapter 项目模板
    """

    name = "create"
    description = i18n.t("cli.create.description")
    aliases = ["c", "new"]
    category = "project"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "create_type",
            nargs="?",
            choices=["module", "adapter", "pack"],
            help=i18n.t("cli.create.type_help"),
        )
        parser.add_argument("--name", "-n", help=i18n.t("cli.create.name_help"))
        parser.add_argument(
            "--description", "-d", help=i18n.t("cli.create.desc_help"), default=""
        )
        parser.add_argument(
            "--author", "-a", help=i18n.t("cli.create.author_help"), default=""
        )
        parser.add_argument(
            "--email", "-e", help=i18n.t("cli.create.email_help"), default=""
        )
        parser.add_argument(
            "--homepage", help=i18n.t("cli.create.homepage_help"), default=""
        )
        parser.add_argument(
            "--output", "-o", help=i18n.t("cli.create.output_help"), default="."
        )
        parser.add_argument(
            "--force", "-f", action="store_true", help=i18n.t("cli.create.force_help")
        )
        parser.add_argument(
            "--local",
            action="store_true",
            default=False,
            help=i18n.t("cli.create.local_help"),
        )
        parser.add_argument(
            "--template",
            choices=list(_ADAPTER_CORE_TEMPLATES),
            default="ws-server",
            help=i18n.t("cli.create.adapter_template_help"),
        )

    def execute(self, args: Namespace) -> None:
        create_type = getattr(args, "create_type", None)
        if not create_type:
            create_type = self._interactive_select_type()

        # pack：本地插件 → 可发布项目（无需组件名，直接进入转换流程）
        if create_type == "pack":
            self._create_pack(args)
            return

        default_name = "MyModule" if create_type == "module" else "MyAdapter"
        name = args.name
        # 名称校验：非法时保留输入并重新提示，而非直接退出
        if not (name and _validate_name(name)):
            name = prompt_validated(
                i18n.t("cli.create.name_prompt"),
                default=name or default_name,
                validate=_validate_name,
                error_msg=i18n.t("cli.create.name_error"),
            )

        if create_type == "module":
            self._create_module(args, name)
        else:
            self._create_adapter(args, name)

    def _interactive_select_type(self) -> str:
        """
        交互式选择创建类型（Module 或 Adapter）

        :return: [str] 返回 "module" 或 "adapter"
        """
        section_header(i18n.t("cli.create.select_type_title"))
        console.print(
            f"    [bold]1.[/] Module   [dim]{i18n.t('cli.create.select_type_module')}[/]"
        )
        console.print(
            f"    [bold]2.[/] Adapter  [dim]{i18n.t('cli.create.select_type_adapter')}[/]"
        )
        console.print(
            f"    [bold]3.[/] Pack     [dim]{i18n.t('cli.create.select_type_pack')}[/]"
        )
        console.print()
        choice = IntPrompt.ask(
            i18n.t("cli.create.select_prompt"), default=1, choices=["1", "2", "3"]
        )
        console.print()
        return ("module", "adapter", "pack")[choice - 1]

    def _ask_missing(
        self, args, field_name: str, prompt_text: str, default: str = ""
    ) -> str:
        """
        获取参数值，若缺失则交互式提示输入

        :param args: [Any] 解析后的命令参数对象
        :param field_name: [str] 参数字段名
        :param prompt_text: [str] 提示文本
        :param default: [str] 默认值 (默认: "")
        :return: [str] 获取到的参数值
        """
        val = getattr(args, field_name, None) or ""
        if not val:
            val = Prompt.ask(f"  {prompt_text}", default=default)
        return val

    def _create_pack(self, args):
        """
        将本地插件（plugins/ 目录）转换为可发布的标准项目结构

        交互式选择插件目录中的插件，识别类型（模块/适配器）后输入包元信息，
        输出含 pyproject.toml（entry-point 按插件类型生成）与插件源码的完整
        项目目录，可直接 ``pip install -e .`` 或打包发布。

        :param args: [Any] 解析后的命令参数对象
        :return: [None] 无返回值
        """
        from ErisPulse.loaders.plugin_folder import PluginFolderLoader

        # 1. 收集插件目录中的候选插件
        loader = PluginFolderLoader()
        candidates: list[tuple[str, Path]] = []
        for base in loader.get_plugins_dirs():
            if not base.is_dir():
                continue
            for entry in sorted(base.iterdir()):
                plugin_name = PluginFolderLoader._plugin_name_of(entry)
                if plugin_name is not None:
                    candidates.append((plugin_name, entry))

        if not candidates:
            console.print(f"[error]  {i18n.t('cli.create.pack_no_plugins')}")
            sys.exit(1)

        # 2. 选择插件：--name 直选，否则交互编号选择
        plugin_name = getattr(args, "name", None)
        selected = next((c for c in candidates if c[0] == plugin_name), None)
        if selected is None:
            if plugin_name:
                console.print(
                    f"[error]  {i18n.t('cli.create.pack_not_found', name=plugin_name)}"
                )
                sys.exit(1)
            console.print(Text(i18n.t("cli.create.pack_select_title"), style="bold"))
            for i, (name, path) in enumerate(candidates, start=1):
                console.print(f"    [bold]{i}.[/] {name}  [dim]{path}[/]")
            console.print()
            choice = IntPrompt.ask(
                i18n.t("cli.create.pack_select_prompt"),
                default=1,
                choices=[str(i) for i in range(1, len(candidates) + 1)],
            )
            selected = candidates[choice - 1]
            console.print()

        plugin_name, plugin_path = selected

        # 3. 导入插件并识别类型
        try:
            module_obj = loader._import_plugin(plugin_name, plugin_path)
        except Exception as e:
            console.print(f"[error]  {i18n.t('cli.create.failed', error=e)}")
            sys.exit(1)
        module_class = PluginFolderLoader._find_module_class(module_obj)
        adapter_class = PluginFolderLoader._find_adapter_class(module_obj)
        if module_class is not None:
            class_name = module_class.__name__
            group = "erispulse.module"
            kind_label = "module"
        elif adapter_class is not None:
            class_name = adapter_class.__name__
            group = "erispulse.adapter"
            kind_label = "adapter"
        else:
            console.print(
                f"[error]  {i18n.t('cli.create.pack_unknown_kind', name=plugin_name)}"
            )
            sys.exit(1)
        console.print(
            f"[success]  {i18n.t('cli.create.pack_detected', name=plugin_name, kind=kind_label, cls=class_name)}"
        )

        # 4. 元信息（项目名默认插件名，经组件名校验）
        project_name = prompt_validated(
            i18n.t("cli.create.pack_project_prompt"),
            default=plugin_name,
            validate=_validate_name,
            error_msg=i18n.t("cli.create.name_error"),
        )
        description = self._ask_missing(
            args,
            "description",
            i18n.t("cli.create.pack_desc_prompt"),
            i18n.t("cli.create.pack_desc_placeholder", name=project_name),
        )
        author = self._ask_missing(args, "author", i18n.t("cli.create.author_prompt"), "yourname")
        email = self._ask_missing(args, "email", i18n.t("cli.create.email_prompt"), "your@mail.com")
        homepage = self._ask_missing(
            args,
            "homepage",
            i18n.t("cli.create.homepage_prompt"),
            f"https://github.com/{author}/{project_name}",
        )
        entry_key = _camel_to_snake(project_name)

        output = Path(args.output)
        project_dir = output / project_name
        if project_dir.exists() and not args.force:
            console.print(
                f"[error]  {i18n.t('cli.create.dir_exists', dir=str(project_dir))}"
            )
            sys.exit(1)

        # 5. 生成项目：源码拷贝 + pyproject（entry-point 按类型）+ LICENSE/README
        try:
            pkg_dir = project_dir / project_name
            pkg_dir.mkdir(parents=True, exist_ok=True)

            if plugin_path.is_file():
                # 单文件插件 → 包内模块 + __init__ 导出
                (pkg_dir / "__init__.py").write_text(
                    f"from .{plugin_path.stem} import {class_name}\n",
                    encoding="utf-8",
                )
                shutil.copy2(plugin_path, pkg_dir / plugin_path.name)
            else:
                shutil.copytree(
                    plugin_path,
                    pkg_dir,
                    dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )

            (project_dir / "pyproject.toml").write_text(
                _PACK_PYPROJECT.format(
                    name=project_name,
                    pypi_name=f"ErisPulse-{project_name}",
                    description=description,
                    author=author,
                    email=email,
                    homepage=homepage,
                    group=group,
                    entry_key=entry_key,
                    class_name=class_name,
                ),
                encoding="utf-8",
            )
            (project_dir / "LICENSE").write_text(
                _LICENSE_TEMPLATE.format(
                    year=str(datetime.datetime.now().year), author=author
                ),
                encoding="utf-8",
            )
            readme_tpl = _README_MODULE if module_class is not None else _README_ADAPTER
            readme_kwargs = {"name": project_name, "description": description}
            if module_class is None:
                readme_kwargs["name_snake"] = entry_key
            (project_dir / "README.md").write_text(
                readme_tpl.format(**readme_kwargs),
                encoding="utf-8",
            )
            _write_project_gitignore(project_dir)

            console.print()
            console.print(
                f"[success]  {i18n.t('cli.create.pack_created', name=plugin_name, dir=str(project_dir))}[/]"
            )
            console.print()
            console.print(Text(i18n.t("cli.create.project_structure"), style="bold"))
            console.print(f"    {project_name}/")
            console.print("    ├── pyproject.toml")
            console.print("    ├── LICENSE")
            console.print("    ├── README.md")
            console.print("    ├── .gitignore")
            console.print(f"    └── {project_name}/  [dim]({plugin_path})[/]")
            console.print()
            console.print(Text(i18n.t("cli.create.next_steps"), style="bold"))
            console.print(f"    · {i18n.t('cli.create.cd_to', dir=project_name)}")
            console.print(f"    · {i18n.t('cli.create.install_dev')}")
            console.print(f"    · {i18n.t('cli.create.run_test')}")
            console.print(f"    · {i18n.t('cli.create.pack_remove_hint', name=plugin_name)}")

        except Exception as e:
            console.print(f"[error]  {i18n.t('cli.create.failed', error=e)}")
            sys.exit(1)

    def _create_module(self, args, name: str):
        """
        创建 Module 项目脚手架

        :param args: [Any] 解析后的命令参数对象
        :param name: [str] 模块名称
        :return: [None] 无返回值
        """
        # --local：创建本地插件（plugins/ 目录结构，免打包安装）
        if getattr(args, "local", False):
            self._create_module_local(args, name)
            return

        description = self._ask_missing(
            args,
            "description",
            i18n.t("cli.create.module_desc_prompt"),
            i18n.t("cli.create.module_desc_placeholder", name=name),
        )
        author = self._ask_missing(
            args, "author", i18n.t("cli.create.author_prompt"), "yourname"
        )
        email = self._ask_missing(
            args, "email", i18n.t("cli.create.email_prompt"), "your@mail.com"
        )
        homepage = self._ask_missing(
            args,
            "homepage",
            i18n.t("cli.create.homepage_prompt"),
            f"https://github.com/{author}/{name}",
        )

        output = Path(args.output)
        project_dir = output / name

        if project_dir.exists() and not args.force:
            console.print(
                f"[error]  {i18n.t('cli.create.dir_exists', dir=str(project_dir))}"
            )
            sys.exit(1)

        try:
            project_dir.mkdir(parents=True, exist_ok=True)
            pkg_dir = project_dir / name
            pkg_dir.mkdir(exist_ok=True)

            (pkg_dir / "__init__.py").write_text(_MODULE_INIT, encoding="utf-8")
            (pkg_dir / "Core.py").write_text(
                _MODULE_CORE.format(name=name, text=_scaffold_text(name), min_sdk=_TEMPLATE_MIN_SDK_VERSION),
                encoding="utf-8",
            )
            (project_dir / "pyproject.toml").write_text(
                _MODULE_PYPROJECT.format(
                    name=name,
                    description=description,
                    author=author,
                    email=email,
                    homepage=homepage,
                ),
                encoding="utf-8",
            )
            (project_dir / "LICENSE").write_text(
                _LICENSE_TEMPLATE.format(
                    year=str(datetime.datetime.now().year), author=author
                ),
                encoding="utf-8",
            )
            (project_dir / "README.md").write_text(
                _README_MODULE.format(name=name, description=description),
                encoding="utf-8",
            )
            _write_project_gitignore(project_dir)

            console.print()
            console.print(
                f"[success]  {i18n.t('cli.create.module_created', name=name)}[/]"
            )
            console.print()
            console.print(Text(i18n.t("cli.create.project_structure"), style="bold"))
            console.print(f"    {name}/")
            console.print("    ├── pyproject.toml")
            console.print("    ├── LICENSE")
            console.print("    ├── README.md")
            console.print("    ├── .gitignore")
            console.print(f"    └── {name}/")
            console.print("        ├── __init__.py")
            console.print("        └── Core.py")
            console.print()
            console.print(Text(i18n.t("cli.create.next_steps"), style="bold"))
            console.print(f"    · {i18n.t('cli.create.cd_to', dir=name)}")
            console.print(
                f"    · {i18n.t('cli.create.edit_module', file=name + '/Core.py')}"
            )
            console.print(f"    · {i18n.t('cli.create.install_dev')}")
            console.print(f"    · {i18n.t('cli.create.run_test')}")

        except Exception as e:
            console.print(f"[error]  {i18n.t('cli.create.failed', error=e)}")
            sys.exit(1)

    def _create_module_local(self, args, name: str):
        """
        创建本地插件（--local）：生成 plugins/ 目录结构，免打包安装

        :param args: [Any] 解析后的命令参数对象
        :param name: [str] 模块名称
        :return: [None] 无返回值
        """
        output = Path(args.output)
        plugins_dir = output / "plugins"
        plugin_dir = plugins_dir / name

        if plugin_dir.exists() and not args.force:
            console.print(
                f"[error]  {i18n.t('cli.create.dir_exists', dir=str(plugin_dir))}"
            )
            sys.exit(1)

        try:
            plugin_dir.mkdir(parents=True, exist_ok=True)

            (plugin_dir / "__init__.py").write_text(_MODULE_INIT, encoding="utf-8")
            (plugin_dir / "Core.py").write_text(
                _MODULE_CORE.format(name=name, text=_scaffold_text(name), min_sdk=_TEMPLATE_MIN_SDK_VERSION),
                encoding="utf-8",
            )

            console.print()
            console.print(
                f"[success]  {i18n.t('cli.create.module_created', name=name)}[/]"
            )
            console.print()
            console.print(Text(i18n.t("cli.create.local_structure"), style="bold"))
            console.print("    plugins/")
            console.print(f"    └── {name}/")
            console.print("        ├── __init__.py")
            console.print("        └── Core.py")
            console.print()
            console.print(Text(i18n.t("cli.create.next_steps"), style="bold"))
            console.print(f"    · {i18n.t('cli.create.cd_to', dir=str(plugin_dir))}")
            console.print(
                f"    · {i18n.t('cli.create.edit_module', file=str(plugin_dir) + '/Core.py')}"
            )
            console.print(f"    · {i18n.t('cli.create.local_tip')}")

        except Exception as e:
            console.print(f"[error]  {i18n.t('cli.create.failed', error=e)}")
            sys.exit(1)

    def _create_adapter_local(self, args, name: str):
        """
        创建本地适配器插件（--local）：生成 plugins/ 目录结构，免打包安装

        :param args: [Any] 解析后的命令参数对象
        :param name: [str] 适配器名称
        :return: [None] 无返回值
        """
        output = Path(args.output)
        plugins_dir = output / "plugins"
        plugin_dir = plugins_dir / name

        if plugin_dir.exists() and not args.force:
            console.print(
                f"[error]  {i18n.t('cli.create.dir_exists', dir=str(plugin_dir))}"
            )
            sys.exit(1)

        try:
            plugin_dir.mkdir(parents=True, exist_ok=True)

            converter_name = _to_converter_name(name)
            entry_key = _camel_to_snake(name)
            template = getattr(args, "template", None) or "ws-server"
            core_template = _ADAPTER_CORE_TEMPLATES[template]

            (plugin_dir / "__init__.py").write_text(
                _ADAPTER_INIT.format(name=name, converter_name=converter_name),
                encoding="utf-8",
            )
            (plugin_dir / "Core.py").write_text(
                core_template.format(
                    name=name,
                    converter_name=converter_name,
                    entry_key=entry_key,
                    text=_scaffold_text(name),
                    min_sdk=_TEMPLATE_MIN_SDK_VERSION,
                ),
                encoding="utf-8",
            )
            (plugin_dir / "Converter.py").write_text(
                _ADAPTER_CONVERTER.format(
                    name=name,
                    converter_name=converter_name,
                    entry_key=entry_key,
                    text=_scaffold_text(name),
                ),
                encoding="utf-8",
            )

            console.print()
            console.print(
                f"[success]  {i18n.t('cli.create.adapter_created', name=name)}[/]"
            )
            console.print(
                f"[dim]    {i18n.t('cli.create.template_used', template=i18n.t('cli.create.template_' + template.replace('-', '_')))}[/]"
            )
            console.print()
            console.print(Text(i18n.t("cli.create.local_structure"), style="bold"))
            console.print("    plugins/")
            console.print(f"    └── {name}/")
            console.print("        ├── __init__.py")
            console.print("        ├── Core.py")
            console.print("        └── Converter.py")
            console.print()
            console.print(Text(i18n.t("cli.create.next_steps"), style="bold"))
            console.print(f"    · {i18n.t('cli.create.cd_to', dir=str(plugin_dir))}")
            console.print(
                f"    · {i18n.t('cli.create.edit_adapter', file=str(plugin_dir) + '/Core.py')}"
            )
            console.print(
                f"    · {i18n.t('cli.create.edit_converter', file=str(plugin_dir) + '/Converter.py')}"
            )
            console.print(f"    · {i18n.t('cli.create.local_tip')}")

        except Exception as e:
            console.print(f"[error]  {i18n.t('cli.create.failed', error=e)}")
            sys.exit(1)

    def _create_adapter(self, args, name: str):
        """
        创建 Adapter 项目脚手架

        :param args: [Any] 解析后的命令参数对象
        :param name: [str] 适配器名称
        :return: [None] 无返回值
        """
        # --local：创建本地适配器插件（plugins/ 目录结构，免打包安装）
        if getattr(args, "local", False):
            self._create_adapter_local(args, name)
            return

        description = self._ask_missing(
            args,
            "description",
            i18n.t("cli.create.adapter_desc_prompt"),
            i18n.t("cli.create.adapter_desc_placeholder", name=name),
        )
        author = self._ask_missing(
            args, "author", i18n.t("cli.create.author_prompt"), "yourname"
        )
        email = self._ask_missing(
            args, "email", i18n.t("cli.create.email_prompt"), "your@mail.com"
        )
        homepage = self._ask_missing(
            args,
            "homepage",
            i18n.t("cli.create.homepage_prompt"),
            f"https://github.com/{author}/{name}",
        )

        converter_name = _to_converter_name(name)
        entry_key = _camel_to_snake(name)
        template = getattr(args, "template", None) or "ws-server"
        core_template = _ADAPTER_CORE_TEMPLATES[template]
        output = Path(args.output)
        project_dir = output / name

        if project_dir.exists() and not args.force:
            console.print(
                f"[error]  {i18n.t('cli.create.dir_exists', dir=str(project_dir))}"
            )
            sys.exit(1)

        try:
            project_dir.mkdir(parents=True, exist_ok=True)
            pkg_dir = project_dir / name
            pkg_dir.mkdir(exist_ok=True)

            (pkg_dir / "__init__.py").write_text(
                _ADAPTER_INIT.format(name=name, converter_name=converter_name),
                encoding="utf-8",
            )
            (pkg_dir / "Core.py").write_text(
                core_template.format(
                    name=name,
                    converter_name=converter_name,
                    entry_key=entry_key,
                    text=_scaffold_text(name),
                    min_sdk=_TEMPLATE_MIN_SDK_VERSION,
                ),
                encoding="utf-8",
            )
            (pkg_dir / "Converter.py").write_text(
                _ADAPTER_CONVERTER.format(
                    name=name,
                    converter_name=converter_name,
                    entry_key=entry_key,
                    text=_scaffold_text(name),
                ),
                encoding="utf-8",
            )
            (project_dir / "pyproject.toml").write_text(
                _ADAPTER_PYPROJECT.format(
                    name=name,
                    description=description,
                    author=author,
                    email=email,
                    homepage=homepage,
                    entry_key=entry_key,
                ),
                encoding="utf-8",
            )
            (project_dir / "LICENSE").write_text(
                _LICENSE_TEMPLATE.format(
                    year=str(datetime.datetime.now().year), author=author
                ),
                encoding="utf-8",
            )
            (project_dir / "README.md").write_text(
                _README_ADAPTER.format(
                    name=name, description=description, name_snake=entry_key
                ),
                encoding="utf-8",
            )
            _write_project_gitignore(project_dir)

            console.print()
            console.print(
                f"[success]  {i18n.t('cli.create.adapter_created', name=name)}[/]"
            )
            console.print(
                f"[dim]    {i18n.t('cli.create.template_used', template=i18n.t('cli.create.template_' + template.replace('-', '_')))}[/]"
            )
            console.print()
            console.print(Text(i18n.t("cli.create.project_structure"), style="bold"))
            console.print(f"    {name}/")
            console.print("    ├── pyproject.toml")
            console.print("    ├── LICENSE")
            console.print("    ├── README.md")
            console.print("    ├── .gitignore")
            console.print(f"    └── {name}/")
            console.print("        ├── __init__.py")
            console.print("        ├── Core.py")
            console.print("        └── Converter.py")
            console.print()
            console.print(Text(i18n.t("cli.create.next_steps"), style="bold"))
            console.print(f"    · {i18n.t('cli.create.cd_to', dir=name)}")
            console.print(
                f"    · {i18n.t('cli.create.edit_adapter', file=name + '/Core.py')}"
            )
            console.print(
                f"    · {i18n.t('cli.create.edit_converter', file=name + '/Converter.py')}"
            )
            console.print(f"    · {i18n.t('cli.create.install_dev')}")
            console.print(f"    · {i18n.t('cli.create.run_test')}")

        except Exception as e:
            console.print(f"[error]  {i18n.t('cli.create.failed', error=e)}")
            sys.exit(1)
