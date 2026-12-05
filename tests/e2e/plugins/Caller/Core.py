"""
Caller：模块通信场景的调用方——在命令里通过 module.call 调用 MathService

对应文档：advanced/module-communication.md「RPC：module.call」「出站审计」
"""

from ErisPulse import BaseModule, Event, command
from ErisPulse.Core import (
    ModuleCallError,
    ModuleNotAvailableError,
    ServiceNotProvidedError,
)


class Main(BaseModule):
    """Caller：各命令分别探测 module.call 的一种契约行为"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_load_strategy():
        """随项目启动加载（不懒加载）"""
        from ErisPulse.loaders import ModuleLoadStrategy

        return ModuleLoadStrategy(lazy_load=False)

    async def on_load(self, event: dict) -> bool:
        """模块加载：注册探测命令"""
        module = self

        async def _probe(event: Event, label: str, coro_factory) -> None:
            try:
                result = await module.sdk.module.call("MathService", *coro_factory())
                await event.reply(f"{label}=ok:{result}")
            except ServiceNotProvidedError:
                await event.reply(f"{label}=ServiceNotProvidedError")
            except ModuleNotAvailableError:
                await event.reply(f"{label}=ModuleNotAvailableError")
            except ModuleCallError as error:
                await event.reply(f"{label}=ModuleCallError:{type(error).__name__}")
            except Exception as error:
                await event.reply(f"{label}={type(error).__name__}")

        @command("sum", help="白名单服务 add")
        async def sum_command(event: Event):
            await _probe(event, "add", lambda: ("add", 2, 40))

        @command("mul", help="白名单服务 multiply（带默认参数）")
        async def mul_command(event: Event):
            await _probe(event, "multiply", lambda: ("multiply", 5))

        @command("greet", help="未在 services 声明的公开同步方法")
        async def greet_command(event: Event):
            await _probe(event, "undeclared", lambda: ("sync_greet", "bob"))

        @command("secret", help="下划线私有方法")
        async def secret_command(event: Event):
            await _probe(event, "private", lambda: ("_internal_helper",))

        @command("ghost", help="不存在的方法")
        async def ghost_command(event: Event):
            await _probe(event, "missing", lambda: ("no_such_method",))

        @command("whoami", help="服务方观测到的调用归属")
        async def whoami_command(event: Event):
            await _probe(event, "add", lambda: ("add", 0, 0))
            owner = getattr(module.sdk.module.get("MathService"), "last_owner", None)
            await event.reply(f"owner={owner}")

        @command("callmissing", help="目标模块不存在")
        async def call_missing_command(event: Event):
            try:
                await module.sdk.module.call("NoSuchModule", "add", 1, 2)
                await event.reply("nomodule=ok")
            except ModuleCallError as error:
                await event.reply(f"nomodule={type(error).__name__}")

        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        return True
