"""
场景：同名 whl 灰度——已安装的模块包上传同名的 whl 作为新版源

这是 Dashboard「影子测试 → 上传 whl 并启动影子」的真实用法：被灰度的模块本身
是经 entry-points 发现的已安装包，上传的 whl 与它同名。对应文档：
advanced/shadow.md「三条硬边界 · pip 排他」与「诚实边界」。

观测口径：包内 ``helper.TAG`` 标明代码来自哪一份源（``v1`` = 已安装版，
``v2`` = whl 内的新版）。
"""

from pathlib import Path

INSTALLED = True
MODULE = "ErisPulse_Greeter"
UPLOADS = ["ErisPulse_Greeter-2.0.0-py3-none-any.whl"]
WHL = "ErisPulse_Greeter-2.0.0-py3-none-any.whl"


async def scenario(ctx) -> None:
    sdk = ctx.sdk
    import sys

    # 基线：已安装的 v1 随项目启动加载
    ctx.check("已安装包 v1 随项目启动加载", sdk.module.is_loaded(MODULE))
    await ctx.push("hello installed")
    ctx.check("基线：消息由已安装的 v1 响应", await ctx.wait_sends(1) == ["v1-default|v1|1"], ctx.texts())
    v1_class = type(sdk.module.get(MODULE))
    v1_file = sys.modules[v1_class.__module__].__file__
    ctx.check("基线：模块代码来自 site-packages", "site-packages" in str(v1_file), v1_file)

    # Dashboard 的上传链路：摄取 whl → 取得源目录 → 启动影子
    data = Path(ctx.project / "uploads" / WHL).read_bytes()
    ingested = sdk.module.shadow_ingest_whl(MODULE, data=data, filename=WHL)
    ctx.check("whl 摄取成功并推导出源目录", Path(ingested["source"]).is_dir(), ingested)
    try:
        owner = await sdk.module.shadow_start(MODULE, source=ingested["source"])
    except Exception as error:
        ctx.check("影子启动成功", False, repr(error))
        return
    ctx.check("影子启动成功", True, owner)
    ctx.check("影子 owner 名（源目录与模块同名时回退 <模块名>_shadow）", owner == f"{MODULE}_shadow", owner)

    # 影子实例的代码来自哪里？
    shadow = sdk.module.get(owner)
    shadow_helper = sys.modules.get(f"{type(shadow).__module__}.helper")
    shadow_tag = getattr(shadow_helper, "TAG", None) if shadow_helper is not None else None
    ctx.check("影子装载的是 whl 内的新版代码（helper.TAG == v2）", shadow_tag == "v2", shadow_tag)
    # 影子包内以绝对导入引用自身包名时，解析到的是已安装的旧版子模块
    ctx.check(
        "影子包内绝对自导入解析到已安装的旧版",
        getattr(shadow, "abs_tag", None) == "v1",
        getattr(shadow, "abs_tag", None),
    )
    ctx.check(
        "影子实例与线上实例是两个不同的类",
        type(shadow) is not v1_class,
        (type(shadow).__module__, type(shadow).__qualname__, v1_class.__module__, v1_class.__qualname__),
    )
    live_tag = getattr(sys.modules.get(f"{v1_class.__module__}.helper"), "TAG", None)
    ctx.check("线上实例的代码未被影子覆盖（仍为 v1）", live_tag == "v1", live_tag)

    # 行为：灰度期发一条消息，看真实出站与影子意向
    await ctx.push("hello shadow")
    await ctx.wait_for(lambda: len(ctx.outbound) >= 2, timeout=3.0)
    ctx.check("灰度期真实出站只有一条", ctx.texts()[1:] == ["v1-default|v1|2"], ctx.texts())
    diff = sdk.module.shadow_diff(MODULE)
    previews = [row["shadow"]["preview"] for row in diff["aligned"]]
    ctx.check("影子账本记下新版的行为（两条，带 v2 标记）", previews == ["v1-default|v2|1", "v2-extra"], previews)

    ctx.check("转正成功", await sdk.module.promote_shadow(MODULE) is True)
    sent_before = len(ctx.texts())
    await ctx.push("hello promoted")
    await ctx.wait_for(lambda: len(ctx.outbound) >= sent_before + 2, timeout=3.0)
    ctx.check(
        "转正后真实出站是新版的行为",
        ctx.texts()[sent_before:] == ["v1-default|v2|1", "v2-extra"],
        ctx.texts(),
    )
