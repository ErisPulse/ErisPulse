"""
场景：影子模块的路由屏蔽——影子的 HTTP 路由只登记不挂载

对应文档：advanced/shadow.md「五道隔离闸 · 路由屏蔽」
"""

PLUGINS = ["Greeter"]
SOURCES = {"shadows/GreeterV2": "shadow_sources/GreeterV2"}

V1_PING = (200, '{"ok":"v1"}')
V2_PING = (200, '{"ok":"v2"}')


async def scenario(ctx) -> None:
    sdk = ctx.sdk
    await ctx.start_server()

    status, body = await ctx.http_get("/Greeter/ping")
    ctx.check("对照：普通模块的 HTTP 路由可达", (status, body) == V1_PING, (status, body))

    await sdk.module.shadow_start("Greeter", source=str(ctx.project / "shadows" / "GreeterV2"))

    status, body = await ctx.http_get("/Greeter/ping")
    ctx.check("灰度期：v1 路由照常服务", (status, body) == V1_PING, (status, body))
    status, body = await ctx.http_get("/GreeterV2/ping")
    ctx.check("路由屏蔽：影子的 HTTP 路由对真实流量不可达", status == 404, (status, body))

    ctx.check("转正成功", await sdk.module.promote_shadow("Greeter") is True)

    status, body = await ctx.http_get("/Greeter/ping")
    ctx.check("转正后：v2 路由接管原模块命名空间", (status, body) == V2_PING, (status, body))
    status, body = await ctx.http_get("/GreeterV2/ping")
    ctx.check("转正后：影子命名空间的路由不可达", status == 404, (status, body))
