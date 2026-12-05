"""
DiConsumer：依赖注入场景用的真实模块——按文档 event-handling.md「依赖注入（Depends）」的写法

覆盖：Depends(同步依赖) / Depends(异步依赖) / 请求级缓存 / use_cache=False /
Depends.module 语法糖 / 依赖异常传播 / 事件处理器注入 / 异步与同步生命周期钩子注入。
各命令把探测结果写到实例属性上，由场景读取断言。
"""

from ErisPulse import BaseModule, Event, command, message
from ErisPulse.Core import Depends

_calls: list[str] = []


def get_sync(event) -> str:
    """同步依赖"""
    _calls.append("sync")
    return "sync"


async def get_async(event) -> str:
    """异步依赖"""
    _calls.append("async")
    return "async"


def get_uncached(event) -> int:
    """关闭缓存的依赖：每次注入都重新调用"""
    _calls.append("uncached")
    return len(_calls)


def boom(event):
    """抛异常的依赖"""
    raise RuntimeError("dep exploded")


class Main(BaseModule):
    """DiConsumer：每条命令探测依赖注入的一个行为"""

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.hits: dict[str, int] = {}
        self.results: dict[str, object] = {}

    @staticmethod
    def get_load_strategy():
        """随项目启动加载（不懒加载）"""
        from ErisPulse.loaders import ModuleLoadStrategy

        return ModuleLoadStrategy(lazy_load=False)

    async def on_load(self, event: dict) -> bool:
        """模块加载：注册命令、事件处理器与生命周期钩子"""
        module = self
        module.results["load_event_keys"] = sorted(event.keys())

        def _bump(name: str) -> None:
            module.hits[name] = module.hits.get(name, 0) + 1

        @command("di_sync")
        async def di_sync(event: Event, value=Depends(get_sync)):
            _bump("di_sync")
            await event.reply(f"sync={value}")

        @command("di_async")
        async def di_async(event: Event, value=Depends(get_async)):
            _bump("di_async")
            await event.reply(f"async={value}")

        @command("di_cache")
        async def di_cache(event: Event, a=Depends(get_sync), b=Depends(get_sync), n=Depends(get_uncached), m=Depends(get_uncached, use_cache=False)):
            _bump("di_cache")
            module.results["cache"] = {"a": a, "b": b, "n": n, "m": m, "calls": list(_calls)}
            await event.reply("cache=ok")

        @command("di_module")
        async def di_module(event: Event, total=Depends.module("MathService", "add", 2, 40)):
            _bump("di_module")
            await event.reply(f"module={total}")

        @command("di_boom")
        async def di_boom(event: Event, value=Depends(boom)):
            _bump("di_boom")
            await event.reply(f"boom={value}")

        @command("di_ctx")
        async def di_ctx(event: Event, text=Depends(lambda e: e.get("alt_message", ""))):
            _bump("di_ctx")
            await event.reply(f"ctx={text}")

        @message.on_message(pattern="di_msg*")
        async def di_msg(event: Event, value=Depends(get_async)):
            _bump("di_msg")
            await event.reply(f"msg={value}")

        @module.sdk.lifecycle.on("e2e.di_async_hook")
        async def on_async_hook(data, value=Depends(get_sync)):
            _bump("async_hook")
            module.results["async_hook"] = value

        @module.sdk.lifecycle.on("e2e.di_sync_hook")
        def on_sync_hook(data, value=Depends.module("MathService", "add", 1, 1)):
            _bump("sync_hook")
            module.results["sync_hook"] = value

        @module.sdk.lifecycle.on("e2e.di_plain_sync_hook")
        def on_plain_sync_hook(data, value=Depends(get_sync)):
            _bump("plain_sync_hook")
            module.results["plain_sync_hook"] = value

        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        return True
