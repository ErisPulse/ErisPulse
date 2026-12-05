"""
场景：最小真实项目跑通基础收发

对应文档：getting-started/first-bot.md、getting-started/event-handling.md（监听消息 / 基本命令）
"""

PLUGINS = ["Greeter"]


async def scenario(ctx) -> None:
    sdk = ctx.sdk

    ctx.check("项目启动后插件模块已加载", sdk.module.is_loaded("Greeter"))
    ctx.check("回环适配器已启动", bool(ctx.loopback is not None and ctx.loopback.started))

    await ctx.push("hello world")
    ctx.check("消息处理器回复问候语", await ctx.wait_sends(1) == ["v1-default"])

    await ctx.push("/greet")
    ctx.check("命令处理器回复", await ctx.wait_sends(2) == ["v1-default", "greet:v1"])

    await ctx.push("goodbye")
    await ctx.wait_for(lambda: False, timeout=0.3)
    ctx.check("未命中 pattern 的消息不触发处理器", len(ctx.outbound) == 2)

    hits = await sdk.storage.aget("greeter:hits")
    ctx.check("处理器写入的 KV 已落库", hits == 1, hits)
