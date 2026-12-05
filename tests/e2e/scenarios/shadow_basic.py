"""
场景：影子模块灰度期——五道隔离闸逐项验证

对应文档：advanced/shadow.md「五道隔离闸」「快速上手」。HTTP 路由的可达性验证见
shadow_routes；转正 / 回滚 / 放弃见 shadow_promote / shadow_promote_rollback /
shadow_dismiss。
"""

import json

from ErisPulse import get_platform_event_methods

PLUGINS = ["Greeter"]
SOURCES = {"shadows/GreeterV2": "shadow_sources/GreeterV2"}
CONFIG = """
[Greeter]
greeting = "v1-configured"
"""

# 模块管理器发射的全部 module.* 生命周期事件
MODULE_EVENTS = ("module.register", "module.load", "module.init", "module.before_unload", "module.unload")


async def scenario(ctx) -> None:
    sdk = ctx.sdk

    def previews(trace_id: str) -> list[str]:
        """影子账本中指定事件的意向出站摘要（时间序）"""
        diff = sdk.module.shadow_diff("Greeter")
        return [
            row["shadow"]["preview"]
            for row in diff["aligned"]
            if row["shadow"]["trace_id"] == trace_id
        ]

    # 订阅方视角：记录全部模块生命周期广播
    broadcast: list[tuple[str, object]] = []

    def _recorder(name: str):
        def _record(data) -> None:
            broadcast.append((name, data))

        return _record

    for name in MODULE_EVENTS:
        sdk.lifecycle.register(name, _recorder(name))

    # 基线：v1 正常服务
    ctx.check("v1 已随项目启动加载", sdk.module.is_loaded("Greeter"))
    await ctx.push("hello baseline")
    ctx.check("基线：消息处理器回复（读取模块配置）", await ctx.wait_sends(1) == ["v1-configured"])
    await ctx.push("/greet")
    ctx.check("基线：命令由 v1 响应", await ctx.wait_sends(2) == ["v1-configured", "greet:v1"])

    # 启动影子
    owner = await sdk.module.shadow_start(
        "Greeter", source=str(ctx.project / "shadows" / "GreeterV2")
    )
    ctx.check("影子 owner 取路径名", owner == "GreeterV2", owner)
    ctx.check("影子绑定可见", sdk.module.list_shadows() == {"Greeter": "GreeterV2"}, sdk.module.list_shadows())
    ctx.check("影子实例已加载", sdk.module.is_loaded("GreeterV2"))

    leaked = [
        (name, data)
        for name, data in broadcast
        if "GreeterV2" in json.dumps(data, default=str)
    ]
    ctx.check("生命周期静默：影子自身的模块事件未被广播", not leaked, leaked)
    methods = get_platform_event_methods("LoopbackAdapter")
    ctx.check("平台事件方法注入禁止：影子的注入未进入平台", "v2_injected" not in methods, methods)

    # 灰度期第一条消息：影子读真库 / 写标记 / 删命中数，随后认领并阻断
    trace_a = await ctx.push("hello shadow A")
    await ctx.wait_for(lambda: len(ctx.outbound) >= 3 and len(previews(trace_a)) >= 2)
    ctx.check("出站闸门：真实出站只有 v1 的回复", ctx.texts()[2:] == ["v1-configured"], ctx.texts()[2:])

    diff = sdk.module.shadow_diff("Greeter")
    ctx.check(
        "对比报告：影子 owner 与条数",
        (diff["shadow_owner"], diff["count"]) == ("GreeterV2", 2),
        (diff["shadow_owner"], diff["count"]),
    )
    intents_a = previews(trace_a)
    ctx.check("影子账本：本次事件记下两条意向出站", len(intents_a) == 2, intents_a)
    ctx.check("配置继承：影子文案取原模块配置节", "v1-configured" in intents_a, intents_a)
    read_through = "v2-extra:hits=1" in intents_a or "v2-extra:hits=2" in intents_a
    ctx.check("存储覆盖层：未命中透传真库（读到 v1 写入的命中数）", read_through, intents_a)
    ctx.check(
        "事件副本：影子先执行并认领阻断，v1 仍正常回复",
        "v2-extra:hits=1" in intents_a and ctx.texts()[2:] == ["v1-configured"],
        intents_a,
    )
    rows_a = [row for row in diff["aligned"] if row["shadow"]["trace_id"] == trace_a]
    actual_texts = sorted(
        {str(item.get("text")) for row in rows_a for item in row["actual"] if item.get("role") == "bot"}
    )
    ctx.check("对比报告：同 trace_id 对齐到 v1 的实际发送", actual_texts == ["v1-configured"], actual_texts)

    marker = await sdk.storage.aget("greeter:shadow_marker")
    ctx.check("存储覆盖层：影子的写不落真库", marker is None, marker)
    hits = await sdk.storage.aget("greeter:hits")
    ctx.check("存储覆盖层：影子的删不落真库", hits == 2, hits)

    # 灰度期第二条消息：影子读到的是自己上一条留下的墓碑
    trace_b = await ctx.push("hello shadow B")
    await ctx.wait_for(lambda: len(ctx.outbound) >= 4 and len(previews(trace_b)) >= 2)
    intents_b = previews(trace_b)
    ctx.check("存储覆盖层：影子读到自己的墓碑", "v2-extra:hits=None" in intents_b, intents_b)
    ctx.check("灰度期第二条消息仍由 v1 回复", ctx.texts()[3:] == ["v1-configured"], ctx.texts()[3:])

    # 灰度期同名命令
    await ctx.push("/greet")
    await ctx.wait_for(lambda: len(ctx.outbound) >= 5, timeout=2.0)
    ctx.check("路由屏蔽：灰度期同名命令仍由 v1 响应", ctx.texts()[4:] == ["greet:v1"], ctx.texts()[4:])

    # 转正
    ctx.check("转正成功", await sdk.module.promote_shadow("Greeter") is True)
    ctx.check("转正后影子绑定解除", sdk.module.list_shadows() == {}, sdk.module.list_shadows())
    ctx.check(
        "转正后影子实例不再处于加载状态",
        not sdk.module.is_loaded("GreeterV2"),
        sdk.module.list_loaded(),
    )
    await ctx.push("/greet")
    ctx.check("转正后命令由 v2 响应", await ctx.wait_sends(6) == [
        "v1-configured", "greet:v1", "v1-configured", "v1-configured", "greet:v1", "greet:v2"
    ], ctx.texts())
