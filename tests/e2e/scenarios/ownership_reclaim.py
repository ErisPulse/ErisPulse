"""
场景：归属权——真实模块在 on_load 里注册全景表的各类资源，卸载后逐类核对回收

对应文档：advanced/ownership.md「归属资源全景」「卸载/禁用清理序列」
「注册时机 → 归属结果对照表」。本场景经 ``sdk.run()`` 启动；``sdk.init()``
启动路径见 ownership_init_entry。
"""

from ErisPulse.Core import ownership

PLUGINS = ["OwnerProbe"]

# 全景表中可在本场景自检的资源类别
EXPECTED_RECLAIMED = [
    "command",
    "message_handler",
    "adapter_handler",
    "lifecycle_hook",
    "route",
    "event_method",
    "custom_type",
    "override",
    "master_provider",
    "spawned_task",
]


async def scenario(ctx) -> None:
    sdk = ctx.sdk
    probe = sdk.module.get("OwnerProbe")

    # 加载期：每类资源都登记到模块名下
    ctx.check("模块已加载", sdk.module.is_loaded("OwnerProbe"))
    ctx.check("on_load 执行期 owner 是模块名", probe.owner_seen_in_load == "OwnerProbe", probe.owner_seen_in_load)
    before = probe.alive()
    ctx.check(
        "加载后各类资源均在册",
        all(before[key] for key in EXPECTED_RECLAIMED),
        before,
    )
    await ctx.push("/probe")
    await ctx.wait_sends(1)
    ctx.check("命令处理器执行期 owner 是模块名", probe.owner_seen_in_handler == "OwnerProbe", probe.owner_seen_in_handler)
    ctx.check("资源计数把每类资源记到模块名下", ownership.counts().get("OwnerProbe", {}).get("commands", 0) >= 1)
    ctx.check("已加载模块不报孤儿", "OwnerProbe" not in [o["owner"] for o in ownership.orphans()])

    # 卸载：逐类核对
    ctx.check("unload 返回 True", await sdk.module.unload("OwnerProbe") is True)
    after = probe.alive()
    leaked = [key for key in EXPECTED_RECLAIMED if after[key]]
    ctx.check("卸载后全景表各类资源全部回收", not leaked, {"leaked": leaked, "after": after})
    ctx.check("归属清理钩子被回调（携带 owner 名）", probe.cleanup_called_with == ["OwnerProbe"], probe.cleanup_called_with)
    ctx.check("卸载后不报孤儿（本模块资源已清空）", "OwnerProbe" not in [o["owner"] for o in ownership.orphans()],
              [o["owner"] for o in ownership.orphans()])

    # 命令 / 处理器确实不再响应
    sent = len(ctx.texts())
    await ctx.push("/probe")
    await ctx.wait_for(lambda: False, timeout=0.5)
    ctx.check("卸载后命令不再响应", len(ctx.texts()) == sent, ctx.texts()[sent:])
    await ctx.push("probe hello")
    await ctx.wait_for(lambda: False, timeout=0.5)
    ctx.check("卸载后消息处理器不再响应", len(ctx.texts()) == sent, ctx.texts()[sent:])

    # 再次加载：非 purge 卸载保留注册存根，load() 直接重新实例化
    ctx.check("非 purge 卸载返回 True", await sdk.module.unload("OwnerProbe") is True)
    reloaded = sdk.module.get("OwnerProbe")
    reloaded_after_unload = reloaded.alive() if reloaded is not None else {}
    ctx.check("卸载后资源已回收", not any(reloaded_after_unload.get(k) for k in EXPECTED_RECLAIMED), reloaded_after_unload)
    await sdk.module.load("OwnerProbe")
    reloaded = sdk.module.get("OwnerProbe")
    ctx.check("重新加载后资源重新登记", all(reloaded.alive()[k] for k in EXPECTED_RECLAIMED), reloaded.alive())
    await ctx.push("/probe")
    ctx.check("重新加载后命令恢复响应", (await ctx.wait_sends(sent + 1))[-1] == "probe", ctx.texts())

    # 彻底卸载：purge=True 删除注册存根并清理 sys.modules
    ctx.check("purge 卸载返回 True", await sdk.module.unload("OwnerProbe", purge=True) is True)
    ctx.check("purge 后注册存根已删除", "OwnerProbe" not in sdk.module.list_registered(), sdk.module.list_registered())
    ctx.check("purge 后本模块不报孤儿", "OwnerProbe" not in [o["owner"] for o in ownership.orphans()],
              [o["owner"] for o in ownership.orphans()])
