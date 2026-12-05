"""
场景：影子源装载失败——启动即失败时原模块不受影响、不留半成品状态

对应文档：advanced/shadow.md「三条硬边界」（缺依赖时影子装载失败，错误原样抛出）
"""

from ErisPulse import ShadowSourceError

PLUGINS = ["Greeter"]
SOURCES = {"shadows/GreeterV2Broken": "shadow_sources/GreeterV2Broken"}


async def scenario(ctx) -> None:
    sdk = ctx.sdk

    raised = None
    try:
        await sdk.module.shadow_start("Greeter", source=str(ctx.project / "shadows" / "GreeterV2Broken"))
    except ShadowSourceError as error:
        raised = error
    ctx.check("影子装载失败抛出 ShadowSourceError", raised is not None, repr(raised))

    ctx.check("失败后不留影子绑定", sdk.module.list_shadows() == {}, sdk.module.list_shadows())
    ctx.check("失败后影子实例未处于加载状态", not sdk.module.is_loaded("GreeterV2Broken"))
    ctx.check("失败后原模块仍处于加载状态", sdk.module.is_loaded("Greeter"))

    missing = None
    try:
        await sdk.module.shadow_start("Greeter", source=str(ctx.project / "shadows" / "NoSuchSource"))
    except ShadowSourceError as error:
        missing = error
    ctx.check("源路径不存在同样抛出 ShadowSourceError", missing is not None, repr(missing))

    await ctx.push("/greet")
    ctx.check("原模块命令照常响应", await ctx.wait_sends(1) == ["greet:v1"], ctx.texts())
