"""
场景：`await sdk.init()` 手动启动路径下的归属权——后台任务的归属与卸载回收

对应文档：advanced/startup.md「SDK 启动入口」（`await sdk.init()` 手动控制生命周期）、
advanced/ownership.md「归因链」表（主循环行）。本场景区分两种任务创建方式：
- ``self.spawn()``：模块自带的归属入口（显式传 owner，不依赖任务工厂）
- 裸 ``asyncio.create_task``：归属靠任务工厂兜底
"""

import threading

from ErisPulse.Core import ownership
from ErisPulse.runtime.tasks import spawn_background

ENTRY = "init"
PLUGINS = ["OwnerProbe"]


async def scenario(ctx) -> None:
    sdk = ctx.sdk
    probe = sdk.module.get("OwnerProbe")

    ctx.check("sdk.init() 路径模块已加载", sdk.module.is_loaded("OwnerProbe"))
    await ctx.wait_for(lambda: probe.spawned_running and probe.bare_task_running)
    task_counts = ownership.counts().get("OwnerProbe", {}).get("tasks", 0)
    ctx.check("sdk.init() 路径：self.spawn() 的任务登记到模块名下", task_counts >= 1, task_counts)
    ctx.check(
        "sdk.init() 路径：裸 asyncio.create_task 的任务也登记到模块名下",
        task_counts >= 2,
        task_counts,
    )

    ctx.check("unload 返回 True", await sdk.module.unload("OwnerProbe") is True)
    ctx.check("sdk.init() 路径：卸载时 self.spawn() 的任务被取消", probe.spawned_running is False, probe.spawned_running)
    ctx.check(
        "sdk.init() 路径：卸载时裸 create_task 的任务被取消",
        probe.bare_task_running is False,
        probe.bare_task_running,
    )

    # 后台线程里调 spawn_background：任务应被调度到主循环执行
    done: list[str] = []
    started = threading.Event()

    def _worker() -> None:
        async def _job() -> None:
            done.append("ran")

        started.set()
        spawn_background(_job(), owner="e2e_thread")

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    ctx.check("后台线程已调用 spawn_background", started.wait(2.0))
    await ctx.wait_for(lambda: bool(done), timeout=2.0)
    ctx.check("sdk.init() 路径：后台线程 spawn_background 的任务在主循环执行", done == ["ran"], done)
