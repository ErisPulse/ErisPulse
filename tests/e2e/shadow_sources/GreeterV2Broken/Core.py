"""
Greeter v2（损坏版）：on_load 抛异常，用于验证影子转正失败后的自动回滚
"""

from dataclasses import dataclass

from ErisPulse import BaseConfig, BaseModule


class Main(BaseModule):
    """Greeter v2 损坏版：加载即失败"""

    VERSION = "v2-broken"

    @dataclass
    class ConfigClass(BaseConfig):
        """Greeter 模块配置"""

        greeting: str = "v2-broken-default"

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.logger = self.sdk.logger.get_child("GreeterV2Broken")

    async def on_load(self, event: dict) -> bool:
        """模块加载：直接抛异常"""
        raise RuntimeError("v2 broken on_load")

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        return True
