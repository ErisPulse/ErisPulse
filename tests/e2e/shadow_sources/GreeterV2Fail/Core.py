"""
Greeter v2（转正失败版）：源目录内存在 FAIL_ON_LOAD 标记文件时 on_load 抛异常

用于验证「影子装载成功、转正时初始化失败 → 自动回滚旧实例继续服务」。
"""

from dataclasses import dataclass
from pathlib import Path

from ErisPulse import BaseConfig, BaseModule, Event, command, message


class Main(BaseModule):
    """Greeter v2 转正失败版"""

    VERSION = "v2-fail"

    @dataclass
    class ConfigClass(BaseConfig):
        """Greeter 模块配置"""

        greeting: str = "v2-fail-default"

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.logger = self.sdk.logger.get_child("GreeterV2Fail")

    async def on_load(self, event: dict) -> bool:
        """模块加载：存在标记文件时初始化失败"""
        if (Path(__file__).resolve().parent / "FAIL_ON_LOAD").exists():
            raise RuntimeError("v2 initialization failed (FAIL_ON_LOAD present)")
        module = self

        @message.on_message(pattern="hello*")
        async def hello_handler(event: Event):
            await event.reply(f"{module.VERSION}-extra")

        @command("greet", help="回复当前版本号")
        async def greet_command(event: Event):
            await event.reply(f"greet:{module.VERSION}")

        self.logger.info("GreeterV2Fail loaded")
        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        self.logger.info("GreeterV2Fail unloaded")
        return True
