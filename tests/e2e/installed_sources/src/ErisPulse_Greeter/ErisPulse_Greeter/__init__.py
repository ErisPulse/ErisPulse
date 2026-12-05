"""
ErisPulse_Greeter v1：端到端场景用的已安装模块包（经 entry-points 发现）

包内含子模块 ``helper``——其 TAG 标明这份代码来自哪一份源（v1 / v2），
是判断「影子装载的是哪一版」的依据。
"""

from dataclasses import dataclass

from .helper import TAG
from ErisPulse import BaseConfig, BaseModule, Event, command, message


class Main(BaseModule):
    """Greeter 已安装版：收到 hello 开头的消息回复问候语"""

    VERSION = "installed-v1"

    @dataclass
    class ConfigClass(BaseConfig):
        """Greeter 模块配置"""

        greeting: str = "v1-default"

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.logger = self.sdk.logger.get_child("GreeterPkg")
        self.hits = 0

    @staticmethod
    def get_load_strategy():
        """随项目启动加载（不懒加载）"""
        from ErisPulse.loaders import ModuleLoadStrategy

        return ModuleLoadStrategy(lazy_load=False)

    async def on_load(self, event: dict) -> bool:
        """模块加载：注册消息处理器与命令"""
        module = self

        @message.on_message(pattern="hello*")
        async def hello_handler(event: Event):
            module.hits += 1
            await event.reply(f"{module.cfg.greeting}|{TAG}|{module.hits}")

        @command("pkggreet", help="回复当前版本号")
        async def pkg_command(event: Event):
            await event.reply(f"pkg:{module.VERSION}")

        from . import absimport

        self.abs_tag = absimport.ABS_TAG
        self.logger.info("GreeterPkg loaded")
        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        self.logger.info("GreeterPkg unloaded")
        return True
