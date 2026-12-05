"""
ErisPulse_Greeter v2（whl 内的新版）：与 v1 的差异是 TAG、默认文案与命令回复
"""

from .helper import TAG
from dataclasses import dataclass

from ErisPulse import BaseConfig, BaseModule, Event, command, message


class Main(BaseModule):
    """Greeter 新版：收到 hello 开头的消息回复问候语，并多回一条"""

    VERSION = "whl-v2"

    @dataclass
    class ConfigClass(BaseConfig):
        """Greeter 模块配置（默认文案与 v1 不同，用于验证配置继承）"""

        greeting: str = "v2-default"

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.logger = self.sdk.logger.get_child("GreeterPkgV2")
        self.hits = 0

    async def on_load(self, event: dict) -> bool:
        """模块加载：注册消息处理器与命令"""
        module = self

        @message.on_message(pattern="hello*")
        async def hello_handler(event: Event):
            module.hits += 1
            await event.reply(f"{module.cfg.greeting}|{TAG}|{module.hits}")
            await event.reply("v2-extra")

        @command("pkggreet", help="回复当前版本号")
        async def pkg_command(event: Event):
            await event.reply(f"pkg:{module.VERSION}")

        from . import absimport

        self.abs_tag = absimport.ABS_TAG
        self.logger.info("GreeterPkgV2 loaded")
        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        self.logger.info("GreeterPkgV2 unloaded")
        return True
