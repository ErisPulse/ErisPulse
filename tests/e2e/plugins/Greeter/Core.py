"""
Greeter v1：端到端场景用的最小真实模块（按示例模块 examples/example-module 的结构编写）
"""

from dataclasses import dataclass, field

from ErisPulse import BaseConfig, BaseModule, Event, command, message
from ErisPulse.loaders import ModuleLoadStrategy


class Main(BaseModule):
    """Greeter：收到 hello 开头的消息回复问候语，并把命中次数写入 KV 存储"""

    VERSION = "v1"

    # 配置类以嵌套类形式声明（需 @dataclass 装饰），框架自动识别 ConfigClass
    @dataclass
    class ConfigClass(BaseConfig):
        """Greeter 模块配置"""

        greeting: str = field(default="v1-default", metadata={"description": "问候文案"})

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.logger = self.sdk.logger.get_child("Greeter")
        self.storage = self.sdk.storage
        self.hits = 0

    @staticmethod
    def get_load_strategy():
        """返回模块加载策略：随项目启动加载（不懒加载）"""
        return ModuleLoadStrategy(lazy_load=False)

    async def on_load(self, event: dict) -> bool:
        """模块加载：注册消息处理器、命令与 HTTP 路由"""
        module = self

        @message.on_message(pattern="hello*")
        async def hello_handler(event: Event):
            module.hits += 1
            await module.storage.aset("greeter:hits", module.hits)
            await event.reply(module.cfg.greeting)

        @command("greet", help="回复当前版本号")
        async def greet_command(event: Event):
            await event.reply(f"greet:{module.VERSION}")

        @module.sdk.router.get("/ping")
        async def ping(request):
            """HTTP 探针：返回当前版本号"""
            return {"ok": module.VERSION}

        self.logger.info("Greeter loaded")
        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        self.logger.info("Greeter unloaded")
        return True
