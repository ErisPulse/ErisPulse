"""
场景：作用域 scope——在 config.toml 写三个维度的规则，启动后用真实事件验证

对应文档：advanced/scope.md「配置文件」「① 模块维度」「② 身份维度」「③ 出站维度」。
两个真实模块注册**不同名**的命令与处理器，避免同名命令互相覆盖：
- ScopeEcho：模块白名单内；其 Text 发送被出站规则拒绝（只影响它自己的出站）
- ScopeOther：模块白名单外
"""

PLUGINS = ["ScopeEcho", "ScopeOther"]

CONFIG = """
[ErisPulse.scope.platforms.LoopbackAdapter]
modules = ["ScopeEcho"]

[ErisPulse.scope.identity.users.LoopbackAdapter."u_blocked"]
deny = true

[ErisPulse.scope.actions.ScopeEcho]
send = { deny = ["Text"] }
"""


def hits(sdk, name: str) -> int:
    """模块处理器被调用的累计次数"""
    return sdk.module.get(name).hits


async def settle(ctx, seconds: float = 0.4) -> None:
    """等待异步分发落定（无新出站时也等满，用于断言「不应发生」）"""
    await ctx.wait_for(lambda: False, timeout=seconds)


async def scenario(ctx) -> None:
    sdk = ctx.sdk

    # 启动态：config.toml 的规则已加载（判定 API 与配置一致）
    ctx.check("启动时模块白名单已从 config.toml 加载", sdk.scope.is_allowed("LoopbackAdapter", None, "ScopeEcho", None) is True)
    ctx.check("启动时白名单外模块被拒", sdk.scope.is_allowed("LoopbackAdapter", None, "ScopeOther", None) is False)
    ctx.check(
        "启动时身份规则已从 config.toml 加载",
        sdk.scope.is_identity_allowed("LoopbackAdapter", None, "g1", "u_blocked") is False,
    )
    ctx.check("未命中规则的用户放行", sdk.scope.is_identity_allowed("LoopbackAdapter", None, "g1", "u_ok") is True)

    # 模块维度：白名单外的模块不触发
    await ctx.push("/other hi")
    await settle(ctx)
    ctx.check("模块维度：白名单外模块的命令不触发", hits(sdk, "ScopeOther") == 0, hits(sdk, "ScopeOther"))
    ctx.check("模块维度：白名单外模块不出站", ctx.texts() == [], ctx.texts())

    # 模块维度：白名单内的模块被调用
    before = hits(sdk, "ScopeEcho")
    await ctx.push("/echo hi")
    await settle(ctx)
    ctx.check("模块维度：白名单内模块的命令被调用", hits(sdk, "ScopeEcho") == before + 1, hits(sdk, "ScopeEcho") - before)

    # 出站维度：ScopeEcho 的 Text 发送被拒（处理器已执行，发送被拦）
    ctx.check("出站维度：ScopeEcho 的 Text 发送被出站规则拒绝", ctx.texts() == [], ctx.texts())
    ctx.check("出站维度：is_action_allowed 判定与实际一致", sdk.scope.is_action_allowed("ScopeEcho", "send", name="Text") is False)

    # 身份维度：被拒绝用户的事件在分发入口整体丢弃（连白名单内模块也不触发）
    before = hits(sdk, "ScopeEcho")
    await ctx.push("/echo from-blocked", user_id="u_blocked")
    await settle(ctx)
    ctx.check("身份维度：被拒绝用户的事件不触发白名单内模块", hits(sdk, "ScopeEcho") == before, hits(sdk, "ScopeEcho") - before)
    ctx.check("身份维度：被拒绝用户的事件不出站", ctx.texts() == [], ctx.texts())

    # 运行时绑定：不写配置文件、不重启，把 ScopeOther 加入平台白名单
    sdk.scope.set_module("LoopbackAdapter", modules=["ScopeEcho", "ScopeOther"], persist=False)
    ctx.check("运行时绑定立即生效（判定 API）", sdk.scope.is_allowed("LoopbackAdapter", None, "ScopeOther", None) is True)
    before = hits(sdk, "ScopeOther")
    await ctx.push("/other runtime")
    await settle(ctx)
    ctx.check("运行时绑定立即生效（真实分发）", hits(sdk, "ScopeOther") == before + 1, hits(sdk, "ScopeOther") - before)
    ctx.check("运行时绑定后 ScopeOther 的出站放行", ctx.texts() == ["other:runtime"], ctx.texts())
    ctx.check("persist=False 不写配置文件", "ScopeOther" not in (ctx.project / "config" / "config.toml").read_text(encoding="utf-8"))

    # 运行时身份绑定：按实现契约（一个身份一条布尔绑定）
    sdk.scope.set_identity("LoopbackAdapter", user_id="u_runtime", persist=False, deny=True)
    ctx.check("运行时身份绑定立即生效（判定 API）", sdk.scope.is_identity_allowed("LoopbackAdapter", None, "g1", "u_runtime") is False)
    before = hits(sdk, "ScopeOther")
    await ctx.push("/other rt", user_id="u_runtime")
    await settle(ctx)
    ctx.check("运行时身份绑定立即生效（真实分发）", hits(sdk, "ScopeOther") == before, hits(sdk, "ScopeOther") - before)
    sdk.scope.delete_identity("LoopbackAdapter", user_id="u_runtime")
    ctx.check("删除运行时身份绑定后恢复放行", sdk.scope.is_identity_allowed("LoopbackAdapter", None, "g1", "u_runtime") is True)
