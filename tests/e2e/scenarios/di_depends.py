"""
场景：依赖注入 Depends——按文档 event-handling.md「依赖注入（Depends）」的真实用法

对应文档：getting-started/event-handling.md:269-312。
观测口径：DiConsumer 插件把每条探测命令的结果写到实例属性上。
"""

PLUGINS = ["DiConsumer", "MathService"]


async def scenario(ctx) -> None:
    sdk = ctx.sdk
    consumer = None

    def mod():
        nonlocal consumer
        consumer = consumer or sdk.module.get("DiConsumer")
        return consumer

    async def reply_after_push(text: str, expected_total: int) -> str:
        await ctx.push(text)
        await ctx.wait_sends(expected_total)
        return ctx.texts()[-1] if ctx.texts() else ""

    ctx.check("模块已加载", sdk.module.is_loaded("DiConsumer"))

    # 同步依赖 / 异步依赖：以上下文对象调用并按名注入
    ctx.check("同步依赖注入", await reply_after_push("/di_sync", 1) == "sync=sync", ctx.texts())
    ctx.check("异步依赖注入", await reply_after_push("/di_async", 2) == "async=async", ctx.texts())
    ctx.check("依赖函数第一个参数是事件上下文", await reply_after_push("/di_ctx", 3) == "ctx=/di_ctx", ctx.texts())

    # 请求级缓存
    total = len(ctx.texts())
    await reply_after_push("/di_cache", total + 1)
    cache = dict(mod().results.get("cache") or {})
    ctx.check("同一依赖在一次分发内只解析一次（结果共享）", cache.get("a") == "sync" and cache.get("b") == "sync", cache)
    uncached_calls = [c for c in (cache.get("calls") or []) if c == "uncached"]
    ctx.check("use_cache=False 的依赖每次注入都重新解析", len(uncached_calls) == 2 and cache.get("n") != cache.get("m"), cache)

    # 事件处理器注入
    ctx.check("事件处理器（on_message）注入", await reply_after_push("di_msg hello", len(ctx.texts()) + 1) == "msg=async", ctx.texts())

    # Depends.module 语法糖：经 module.call 调用真实模块服务
    ctx.check("Depends.module 注入模块服务结果", await reply_after_push("/di_module", len(ctx.texts()) + 1) == "module=42", ctx.texts())

    # 依赖异常：与处理器异常同口径（命令自动回复错误，处理器体不执行）
    before = len(ctx.texts())
    hits_before = mod().hits.get("di_boom", 0)
    await ctx.push("/di_boom")
    await ctx.wait_sends(before + 1)
    reply = ctx.texts()[-1]
    # 回复文案随框架当前语言变化，只断言其中携带依赖抛出的异常文本
    ctx.check("依赖抛异常时命令回复错误", "dep exploded" in reply, ctx.texts()[before:])
    ctx.check("依赖抛异常时处理器体不执行", mod().hits.get("di_boom", 0) == hits_before, mod().hits.get("di_boom"))

    # 生命周期钩子注入
    await sdk.lifecycle.emit("e2e.di_async_hook", {"k": 1})
    ctx.check("异步生命周期分发：Depends 注入生效", mod().results.get("async_hook") == "sync", mod().results)

    await sdk.lifecycle.emit("e2e.di_sync_hook", {"k": 1})
    ctx.check("异步生命周期分发 + Depends.module：注入生效", mod().results.get("sync_hook") == 2, mod().results)

    mod().results.pop("plain_sync_hook", None)
    sdk.lifecycle.emit_sync("e2e.di_plain_sync_hook", {"k": 1})
    ctx.check("同步生命周期分发 + 同步依赖：注入生效", mod().results.get("plain_sync_hook") == "sync", mod().results)

    # 同步分发链上的 Depends.module（依赖函数为协程函数）：处理器整体调度到事件循环执行
    mod().hits.pop("sync_hook", None)
    mod().results.pop("sync_hook", None)
    sdk.lifecycle.emit_sync("e2e.di_plain_sync_hook", {"k": 1})
    sdk.lifecycle.emit_sync("e2e.di_sync_hook", {"k": 1})
    await ctx.wait_for(lambda: mod().hits.get("sync_hook", 0) >= 1, timeout=3.0)
    ctx.check(
        "同步生命周期分发 + Depends.module：钩子被调度执行",
        mod().hits.get("sync_hook") == 1,
        {"hits": mod().hits.get("sync_hook"), "results": mod().results.get("sync_hook")},
    )
    ctx.check("调度执行时依赖已解析", mod().results.get("sync_hook") == 2, mod().results.get("sync_hook"))
