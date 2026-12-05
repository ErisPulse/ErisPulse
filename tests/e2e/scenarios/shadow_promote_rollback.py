"""
场景：影子转正失败自动回滚——新版在转正时初始化失败，旧实例继续服务

对应文档：advanced/shadow.md「转正与回滚」
"""

PLUGINS = ["Greeter"]
SOURCES = {"shadows/GreeterV2Fail": "shadow_sources/GreeterV2Fail"}


async def scenario(ctx) -> None:
    sdk = ctx.sdk

    await ctx.push("/greet")
    ctx.check("基线：命令由 v1 响应", await ctx.wait_sends(1) == ["greet:v1"])

    owner = await sdk.module.shadow_start("Greeter", source=str(ctx.project / "shadows" / "GreeterV2Fail"))
    ctx.check("影子装载成功", owner == "GreeterV2Fail", owner)

    # 转正时新版初始化失败
    (ctx.project / "shadows" / "GreeterV2Fail" / "FAIL_ON_LOAD").write_text("", encoding="utf-8")
    ctx.check("转正失败返回 False", await sdk.module.promote_shadow("Greeter") is False)

    ctx.check("回滚后 v1 仍处于加载状态", sdk.module.is_loaded("Greeter"), sdk.module.list_loaded())
    await ctx.push("/greet")
    ctx.check("回滚后命令仍由 v1 响应", await ctx.wait_sends(2) == ["greet:v1", "greet:v1"], ctx.texts())
    await ctx.push("hello after rollback")
    ctx.check(
        "回滚后消息处理器仍由 v1 响应",
        await ctx.wait_sends(3) == ["greet:v1", "greet:v1", "v1-default"],
        ctx.texts(),
    )
