"""
场景：放弃影子——回收影子资源、解除绑定、清空账本，原模块不受影响

对应文档：advanced/shadow.md「快速上手 · dismiss_shadow」「五道隔离闸」
"""

PLUGINS = ["Greeter"]
SOURCES = {"shadows/GreeterV2": "shadow_sources/GreeterV2"}


async def scenario(ctx) -> None:
    sdk = ctx.sdk

    await sdk.module.shadow_start("Greeter", source=str(ctx.project / "shadows" / "GreeterV2"))
    await ctx.push("hello shadowing")
    await ctx.wait_for(lambda: len(ctx.outbound) >= 1 and sdk.module.shadow_diff("Greeter")["count"] >= 2)
    ctx.check("放弃前影子账本有记录", sdk.module.shadow_diff("Greeter")["count"] == 2, sdk.module.shadow_diff("Greeter"))

    ctx.check("放弃成功", await sdk.module.dismiss_shadow("Greeter") is True)
    ctx.check("放弃后影子绑定解除", sdk.module.list_shadows() == {}, sdk.module.list_shadows())
    ctx.check(
        "放弃后影子实例不再处于加载状态",
        not sdk.module.is_loaded("GreeterV2"),
        sdk.module.list_loaded(),
    )
    ctx.check("放弃后影子账本清空", sdk.module.shadow_diff("Greeter") == {"shadow_owner": None, "count": 0, "aligned": []})

    await ctx.push("/greet")
    ctx.check("放弃后命令仍由 v1 响应", await ctx.wait_sends(2) == ["v1-default", "greet:v1"], ctx.texts())
    await ctx.push("hello dismissed")
    ctx.check("放弃后消息处理器仍只有 v1 响应", await ctx.wait_sends(3) == ["v1-default", "greet:v1", "v1-default"])
    ctx.check("重复放弃返回 False", await sdk.module.dismiss_shadow("Greeter") is False)
