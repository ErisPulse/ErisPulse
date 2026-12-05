"""
ScopeOther：作用域场景用的最小真实模块——收到 echo 回显，并记录被调用的次数

对应文档：advanced/scope.md。模块名即 owner，作用域按模块名 / 身份 / 出站三个维度过滤。
"""

from ErisPulse import BaseModule, Event, command, message


class Main(BaseModule):
    """ScopeOther：echo 命令与 echo* 消息处理器"""

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.hits = 0

    @staticmethod
    def get_load_strategy():
        """随项目启动加载（不懒加载）"""
        from ErisPulse.loaders import ModuleLoadStrategy

        return ModuleLoadStrategy(lazy_load=False)

    async def on_load(self, event: dict) -> bool:
        """模块加载：注册命令与消息处理器"""
        module = self

        @command("other", help="回显文本（ScopeOther）")
        async def echo_command(event: Event):
            module.hits += 1
            await event.reply(f"other:{event.get('alt_message', '')[6:].strip()}")

        @message.on_message(pattern="echo*")
        async def echo_handler(event: Event):
            module.hits += 1
            await event.reply("handler-echo")

        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        return True
