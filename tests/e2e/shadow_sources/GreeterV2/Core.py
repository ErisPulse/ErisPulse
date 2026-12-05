"""
Greeter v2：影子场景用的新版模块源（放在 plugins 目录之外，作为影子源装载）

与 v1 的差异：版本号、多回一条消息、读 / 写 / 删 KV、认领并阻断事件、
注册 HTTP 路由、注入平台事件方法——覆盖影子文档「五道隔离闸」的可观测行为。
"""

from dataclasses import dataclass, field

from ErisPulse import BaseConfig, BaseModule, Event, command, message, register_event_method


class Main(BaseModule):
    """Greeter v2：普通模块写法，零影子感知"""

    VERSION = "v2"

    @dataclass
    class ConfigClass(BaseConfig):
        """Greeter 模块配置（默认文案与 v1 不同，用于验证影子继承原模块配置）"""

        greeting: str = field(default="v2-default", metadata={"description": "问候文案"})

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.logger = self.sdk.logger.get_child("GreeterV2")
        self.storage = self.sdk.storage
        self.hits = 0

    async def on_load(self, event: dict) -> bool:
        """模块加载：注册消息处理器、命令、HTTP 路由与平台事件方法"""
        module = self

        @message.on_message(pattern="hello*", priority=100)
        async def hello_handler(event: Event):
            module.hits += 1
            seen_hits = await module.storage.aget("greeter:hits")
            await event.reply(module.cfg.greeting)
            await event.reply(f"v2-extra:hits={seen_hits}")
            await module.storage.aset("greeter:shadow_marker", "written-by-v2")
            if module.hits == 1:
                await module.storage.adelete("greeter:hits")
            event.mark_processed()

        @command("greet", help="回复当前版本号")
        async def greet_command(event: Event):
            await event.reply(f"greet:{module.VERSION}")

        @module.sdk.router.get("/ping")
        async def ping(request):
            """HTTP 探针：返回当前版本号"""
            return {"ok": module.VERSION}

        @register_event_method("LoopbackAdapter")
        def v2_injected(self) -> str:
            """平台事件扩展方法：返回注入方版本号"""
            return "v2"

        self.logger.info("GreeterV2 loaded")
        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        self.logger.info("GreeterV2 unloaded")
        return True
