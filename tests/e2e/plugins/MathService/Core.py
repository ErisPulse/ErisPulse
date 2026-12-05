"""
MathService：模块通信场景的服务方——懒加载、声明 services 白名单

对应文档：advanced/module-communication.md「RPC：module.call」「服务契约：meta.services」
"""

from ErisPulse import BaseModule, ModuleMeta
from ErisPulse.loaders import ModuleLoadStrategy


class Main(BaseModule):
    """MathService：对外提供加法与乘法两个服务"""

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.load_count = 0
        self.last_owner = None
        self.targeted_hits = 0

    @staticmethod
    def get_load_strategy():
        """懒加载：随项目启动注册但不初始化，首次被调用时唤醒"""
        return ModuleLoadStrategy(lazy_load=True)

    @staticmethod
    def get_meta() -> ModuleMeta:
        """声明对外服务白名单：仅 add 与 multiply 可被 module.call 调用"""
        return ModuleMeta(
            name="数学服务",
            services=[
                "add",
                {"name": "multiply", "description": "两数相乘", "parameters": {"a": "被乘数"}},
            ],
        )

    async def on_load(self, event: dict) -> bool:
        """模块加载：记录加载次数，并注册一个生命周期钩子（用于定向事件场景）"""
        module = self
        self.load_count += 1

        @self.sdk.lifecycle.on("e2e.targeted")
        async def _on_targeted(data) -> None:
            module.targeted_hits += 1

        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        return True

    async def add(self, a: int, b: int) -> int:
        """
        两数相加

        :param a: 加数
        :param b: 被加数
        """
        from ErisPulse.runtime.context import get_current_owner

        self.last_owner = get_current_owner()
        return a + b

    async def multiply(self, a: int, b: int = 2) -> int:
        """两数相乘"""
        return a * b

    def sync_greet(self, name: str) -> str:
        """未在 services 声明的公开方法"""
        return f"hi {name}"

    def _internal_helper(self) -> str:
        """下划线私有方法"""
        return "secret"
