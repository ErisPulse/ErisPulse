"""
场景：模块间通信 module.call——懒加载模块透明唤醒、services 白名单、调用归因

对应文档：advanced/module-communication.md「RPC：module.call」「服务契约：meta.services」
「出站审计」「懒加载与调用」
"""

from ErisPulse.Core import ServiceNotProvidedError
from ErisPulse.runtime.context import owner_scope

PLUGINS = ["Caller", "MathService"]


async def scenario(ctx) -> None:
    sdk = ctx.sdk

    def math_service():
        return sdk.module.get("MathService")

    # 启动态：MathService 懒加载——已注册、未加载
    ctx.check("调用方 Caller 已加载", sdk.module.is_loaded("Caller"))
    ctx.check("懒加载模块启动时未加载", not sdk.module.is_loaded("MathService"))

    # 服务目录：懒加载模块同样进入目录，带签名 / 介绍 / 参数提示
    catalog_all = sdk.module.services()
    ctx.check("服务目录只列出声明了 services 的模块", sorted(catalog_all) == ["MathService"], sorted(catalog_all))
    catalog = sdk.module.services("MathService")["MathService"]
    names = sorted(item["name"] for item in catalog)
    ctx.check("服务目录列出声明白名单的两个服务", names == ["add", "multiply"], catalog)
    by_name = {item["name"]: item for item in catalog}
    ctx.check(
        "服务目录：未显式声明介绍时取 docstring 首行",
        by_name.get("add", {}).get("description") == "两数相加",
        by_name.get("add"),
    )
    ctx.check(
        "服务目录：参数提示按 :param: 行提取",
        (by_name.get("add", {}).get("parameters") or {}).get("a") == "加数",
        by_name.get("add"),
    )
    ctx.check(
        "服务目录：显式声明的介绍与参数覆盖 docstring",
        by_name.get("multiply", {}).get("description") == "两数相乘"
        and (by_name.get("multiply", {}).get("parameters") or {}).get("a") == "被乘数",
        by_name.get("multiply"),
    )
    topology = sdk.module.get_topology()
    ctx.check(
        "拓扑条目带 services 字段",
        sorted(topology["modules"]["MathService"].get("services") or []) == ["add", "multiply"],
        topology["modules"]["MathService"].get("services"),
    )

    # RPC：懒加载模块透明唤醒
    result = await sdk.module.call("MathService", "add", 2, b=40)
    ctx.check("module.call 返回服务结果", result == 42, result)
    ctx.check("调用后懒加载模块被唤醒", sdk.module.is_loaded("MathService"))
    ctx.check("唤醒只加载一次", math_service().load_count == 1, math_service().load_count)
    ctx.check("current_owner 归因到目标模块", math_service().last_owner == "MathService", math_service().last_owner)

    # 默认参数
    result = await sdk.module.call("MathService", "multiply", 5)
    ctx.check("服务方法默认参数生效", result == 10, result)

    # 契约校验
    try:
        await sdk.module.call("MathService", "sync_greet", "bob")
        ctx.check("未声明的公开方法：按文档应拒绝", False, "调用成功")
    except ServiceNotProvidedError:
        ctx.check("未声明的公开方法：按文档应拒绝", True)
    try:
        await sdk.module.call("MathService", "_internal_helper")
        ctx.check("私有方法：拒绝", False, "调用成功")
    except ServiceNotProvidedError:
        ctx.check("私有方法：拒绝", True)

    # 命令处理器内的调用（真实的模块 → 模块路径）
    await ctx.push("/sum")
    ctx.check("命令内调用白名单服务", await ctx.wait_sends(1) == ["add=ok:42"], ctx.texts())
    await ctx.push("/whoami")
    ctx.check(
        "命令内调用：服务方观测到目标模块归属",
        await ctx.wait_sends(3) == ["add=ok:42", "add=ok:0", "owner=MathService"],
        ctx.texts(),
    )
    async def last_reply(expected_total: int) -> str:
        await ctx.wait_sends(expected_total)
        return ctx.texts()[-1]

    await ctx.push("/greet")
    ctx.check("命令内调用未声明方法", await last_reply(4) == "undeclared=ServiceNotProvidedError", ctx.texts())
    await ctx.push("/secret")
    ctx.check("命令内调用私有方法", await last_reply(5) == "private=ServiceNotProvidedError", ctx.texts())
    await ctx.push("/ghost")
    ctx.check("命令内调用不存在的方法", await last_reply(6) == "missing=ServiceNotProvidedError", ctx.texts())
    await ctx.push("/callmissing")
    ctx.check("命令内调用不存在的模块", await last_reply(7) == "nomodule=ModuleNotAvailableError", ctx.texts())

    # 定向事件：只投给目标 owner 的钩子
    # MathService 在 on_load 内注册了 e2e.targeted 钩子（真实模块钩子自动归属）；
    # 这里再以另一个 owner 注册同名钩子作对照
    seen: list[str] = []
    plain_owner = "e2e_plain_subscriber"

    def _record(data) -> None:
        seen.append(plain_owner)

    with owner_scope(plain_owner):
        sdk.lifecycle.register("e2e.targeted", _record)
    await sdk.lifecycle.emit("e2e.targeted", {"x": 1}, to="MathService")
    ctx.check("定向事件：只投给目标模块的钩子", seen == [], seen)
    ctx.check("定向事件：目标模块的钩子收到了", math_service().targeted_hits == 1, math_service().targeted_hits)
    ctx.check("定向事件：has_handlers 探测", sdk.lifecycle.has_handlers("e2e.targeted") is True)
    await sdk.lifecycle.emit("e2e.targeted", {"x": 1})
    ctx.check("广播：不带 to 时投给所有订阅方", seen == [plain_owner], seen)
    ctx.check("广播：目标模块的钩子也收到", math_service().targeted_hits == 2, math_service().targeted_hits)
