"""
后台任务归属与取消单元测试

验证 runtime/tasks 的 owner 感知调度、按归属取消与全局兜底清理。
"""

import asyncio
import sys
import time

import pytest

from ErisPulse.runtime.context import owner_scope
from ErisPulse.runtime.tasks import (
    await_with_timeout,
    cancel_all_background_tasks,
    cancel_owner_tasks,
    get_owner_tasks,
    spawn_background,
)


async def _forever():
    await asyncio.sleep(100)


class TestOwnerTracking:
    """任务归属追踪测试"""

    async def test_spawn_inside_owner_scope_tracked(self):
        """owner_scope 上下文内调度的任务自动归属"""
        with owner_scope("ModA"):
            task = spawn_background(_forever())
        try:
            assert any(not t.done() for t in get_owner_tasks("ModA"))
        finally:
            await cancel_owner_tasks("ModA")

    async def test_explicit_owner_param(self):
        """显式 owner 参数覆盖上下文归属"""
        with owner_scope("CtxOwner"):
            task = spawn_background(_forever(), owner="ExplicitOwner")
        try:
            assert get_owner_tasks("ExplicitOwner")
            assert not any(not t.done() for t in get_owner_tasks("CtxOwner"))
        finally:
            await cancel_owner_tasks("ExplicitOwner")

    async def test_no_owner_tracked_under_none(self):
        """无归属上下文的任务登记在 None 键下"""
        task = spawn_background(_forever())
        try:
            assert get_owner_tasks(None)
        finally:
            await cancel_owner_tasks(None)

    async def test_task_removed_from_index_after_done(self):
        """任务完成后自动从归属索引移除"""
        with owner_scope("ModDone"):
            task = spawn_background(asyncio.sleep(0.01))
        await asyncio.sleep(0.05)
        assert task.done()
        assert not get_owner_tasks("ModDone")


class TestCancelOwnerTasks:
    """按归属取消测试"""

    async def test_cancel_returns_count_and_cancels(self):
        """取消返回任务数且任务进入 cancelled 状态"""
        with owner_scope("ModCancel"):
            tasks = [spawn_background(_forever()) for _ in range(3)]
        cancelled = await cancel_owner_tasks("ModCancel")
        assert cancelled == 3
        await asyncio.sleep(0.05)
        assert all(t.cancelled() for t in tasks)
        assert not get_owner_tasks("ModCancel")

    async def test_cancel_unknown_owner_returns_zero(self):
        """取消不存在的归属者返回 0"""
        assert await cancel_owner_tasks("NoSuchOwner") == 0

    async def test_cancel_isolated_between_owners(self):
        """取消一个归属者不影响其它归属者的任务"""
        with owner_scope("Owner1"):
            t1 = spawn_background(_forever())
        with owner_scope("Owner2"):
            t2 = spawn_background(_forever())
        try:
            await cancel_owner_tasks("Owner1")
            await asyncio.sleep(0.05)
            assert t1.cancelled()
            assert not t2.done()
        finally:
            await cancel_owner_tasks("Owner2")

    async def test_completed_task_not_counted(self):
        """已完成的任务不计入取消数"""
        with owner_scope("ModFinished"):
            spawn_background(asyncio.sleep(0.01))
        await asyncio.sleep(0.05)
        assert await cancel_owner_tasks("ModFinished") == 0

    async def test_cancel_wait_is_bounded_for_cancel_swallowing_task(self):
        """吞掉取消的任务不拖住回收：等待到超时即返回，任务计数仍含它"""
        release = asyncio.Event()

        async def stubborn():
            while not release.is_set():
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    continue
            return "survived"

        with owner_scope("ModStubborn"):
            task = spawn_background(stubborn())
        await asyncio.sleep(0)  # 让任务先进入等待点
        started = time.monotonic()
        try:
            cancelled = await cancel_owner_tasks("ModStubborn", timeout=0.2)
            elapsed = time.monotonic() - started

            assert cancelled == 1
            assert 0.1 <= elapsed < 3
            assert not task.done()
        finally:
            release.set()
            assert await asyncio.wait_for(task, timeout=3) == "survived"


class TestCancelAllBackgroundTasks:
    """全局兜底取消测试"""

    async def test_cancel_all_covers_none_owner(self):
        """全局取消覆盖无归属任务"""
        t = spawn_background(_forever())
        with owner_scope("ModAll"):
            t2 = spawn_background(_forever())
        cancelled = await cancel_all_background_tasks()
        try:
            assert cancelled >= 2
            await asyncio.sleep(0.05)
            assert t.cancelled()
            assert t2.cancelled()
        finally:
            # 幂等：再次调用返回 0
            assert await cancel_all_background_tasks() == 0


class TestGcWithWeakref:
    """取消后实例可回收（热重载泄漏场景）"""

    async def test_module_instance_released_after_cancel(self):
        """任务持有实例引用：取消后实例可被 GC"""
        import gc
        import weakref

        class Holder:
            async def run(self):
                await asyncio.sleep(100)

        def make_worker(h):
            # 工厂闭包：h 为参数绑定，外层重绑定不影响协程持有的引用
            async def worker():
                await h.run()

            return worker

        holder = Holder()
        ref = weakref.ref(holder)

        with owner_scope("LeakyModule"):
            spawn_background(make_worker(holder)())
        holder = None
        gc.collect()
        # 任务仍存活时实例被协程帧保活
        assert ref() is not None

        await cancel_owner_tasks("LeakyModule")
        await asyncio.sleep(0.05)
        gc.collect()
        assert ref() is None, "实例应在任务取消后被回收"


# ==================== 取消自保护测试（RecursionError 回归） ====================


class TestCancelSelfProtection:
    """取消逻辑不得取消正在执行取消的任务自身（Python 3.13 取消传播递归环）"""

    async def test_current_task_not_cancelled_by_cancel_owner(self):
        """当前任务在 owner 集合内时不被取消（计数不含自身，任务存活）"""
        from ErisPulse.runtime.tasks import spawn_background

        survivor_flag = {"done": False}

        async def canceller():
            # canceller 自身经 spawn_background 注册（owner=None，同当前任务）
            spawn_background(asyncio.sleep(100))  # 伴生任务，应被取消
            cancelled = await cancel_owner_tasks(None)
            survivor_flag["done"] = True
            return cancelled

        task = asyncio.get_running_loop().create_task(canceller())
        await asyncio.sleep(0.2)

        assert survivor_flag["done"] is True, "取消逻辑不应中断当前任务"
        assert not task.cancelled(), "当前任务不应被取消"
        # 伴生任务被取消
        assert await task == 1

    @pytest.mark.skipif(
        sys.version_info < (3, 12),
        reason="wait_for 取消语义自 Python 3.12 重构（3.11 及更早无嵌套取消递归环问题，且必然假失败）",
    )
    async def test_hard_restart_scenario_no_recursion(self):
        """端到端回归：hard_restart 式任务内调用全局取消，自身存活到收尾"""
        from ErisPulse.runtime.tasks import cancel_all_background_tasks, spawn_background

        progress = {"uninit_done": False, "exit_code": None}

        async def _do_hard_restart_like():
            # 模拟 _do_hard_restart：spawn_background 驱动，内部做全局兜底取消
            await asyncio.sleep(0.05)
            spawn_background(asyncio.sleep(100))  # 悬挂任务
            try:
                await asyncio.wait_for(
                    cancel_all_background_tasks(), timeout=5.0
                )
            except Exception as e:
                progress["exit_code"] = f"exception: {e!r}"
                return
            progress["uninit_done"] = True
            progress["exit_code"] = 42  # 模拟 os._exit(42) 前的最后一步

        driver = spawn_background(_do_hard_restart_like())
        await asyncio.sleep(0.3)

        assert progress["uninit_done"] is True, "uninit 阶段不应被自身取消中断"
        assert progress["exit_code"] == 42, "应存活到 os._exit 前一步"
        assert driver.done() and not driver.cancelled()

    async def test_nested_gather_no_recursion_loop(self):
        """当前任务 await gather（含其他被取消任务）时不形成取消传播环"""
        from ErisPulse.runtime.tasks import spawn_background

        async def child():
            await asyncio.sleep(100)

        async def parent():
            c = spawn_background(child())
            try:
                # parent 取消 owner 名下任务（含 c），gather 等待 c 回收
                await asyncio.gather(
                    cancel_owner_tasks(None),
                    asyncio.sleep(0.05),
                )
            except asyncio.CancelledError:
                return "cancelled"
            return "ok"

        t = asyncio.get_running_loop().create_task(parent())
        result = await asyncio.wait_for(t, timeout=3)
        assert result == "ok", "不应被取消或递归卡死"


# ==================== Owner 感知 Task Factory（隐式归属全覆盖）====================


class TestOwnerTaskFactory:
    """事件循环级任务工厂：owner 上下文内任何 asyncio 注册自动归属、卸载兜底取消"""

    @pytest.fixture(autouse=True)
    async def _factory_installed(self):
        from ErisPulse.runtime.tasks import install_owner_task_factory

        install_owner_task_factory(asyncio.get_running_loop())
        yield
        for owner in ("Demo", "HandlerMod"):
            for t in get_owner_tasks(owner):
                t.cancel()
            await cancel_owner_tasks(owner)

    async def test_bare_create_task_inside_owner_scope(self):
        """owner_scope 内裸 asyncio.create_task（模拟第三方库）→ 自动归属、可被取消"""
        cancelled = []

        async def sleeper():
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled.append(1)

        with owner_scope("Demo"):
            t1 = asyncio.create_task(sleeper())
            t2 = asyncio.get_running_loop().create_task(sleeper())

        await asyncio.sleep(0)
        tracked = get_owner_tasks("Demo")
        assert t1 in tracked and t2 in tracked

        assert await cancel_owner_tasks("Demo") >= 2
        await asyncio.sleep(0.05)
        assert len(cancelled) >= 2

    async def test_implicit_owner_during_handler_execution(self):
        """隐式归属：框架注入 owner 上下文（模拟事件处理器执行期间）的裸注册自动归属"""
        from ErisPulse.runtime.context import current_owner

        captured = {}

        # 模拟框架：处理器执行前注入 owner（与 _invoke_handler 行为一致），
        # 处理器内部（第三方库）创建任务——不经 spawn_background
        async def fake_handler_task():
            captured["task"] = asyncio.create_task(_forever())

        token = current_owner.set("HandlerMod")
        try:
            await fake_handler_task()
        finally:
            current_owner.reset(token)

        assert captured["task"] in get_owner_tasks("HandlerMod")
        captured["task"].cancel()

    async def test_unowned_tasks_untouched(self):
        """无归属上下文（框架自身）的任务不登记、行为不变"""
        t = asyncio.create_task(_forever())
        await asyncio.sleep(0)
        assert t not in get_owner_tasks("Demo")
        t.cancel()
        assert await cancel_owner_tasks("Demo") == 0


class TestPendingQueueIsolation:
    """同步上下文的待发任务不跨用例残留（conftest 的后台任务登记表隔离）"""

    def test_sync_spawn_without_loop_enters_pending_queue(self, monkeypatch):
        """无事件循环且无主循环：协程进入待发队列，返回 None"""
        from ErisPulse.runtime import tasks

        with tasks._PENDING_LOCK:
            before = len(tasks._PENDING_TASKS)
        monkeypatch.setattr(tasks, "_MAIN_LOOP", None)
        result = spawn_background(_forever(), owner=None)

        assert result is None
        with tasks._PENDING_LOCK:
            assert len(tasks._PENDING_TASKS) == before + 1

    async def test_pending_queue_clean_in_next_test(self):
        """上一个用例留在待发队列的无主协程不得残留到本用例"""
        from ErisPulse.runtime import tasks

        await asyncio.sleep(0)
        with tasks._PENDING_LOCK:
            assert [entry for entry in tasks._PENDING_TASKS if entry[1] is None] == []


class TestAwaitWithTimeout:
    """await_with_timeout：到点即返回，不随吞取消的内部协程阻塞"""

    async def test_returns_result_before_timeout(self):
        """限时内完成：原样返回结果"""

        async def quick():
            return 42

        assert await await_with_timeout(quick(), timeout=1.0) == 42

    async def test_propagates_inner_exception(self):
        """内部异常原样传播"""

        async def boom():
            raise ValueError("inner")

        with pytest.raises(ValueError, match="inner"):
            await await_with_timeout(boom(), timeout=1.0)

    async def test_timeout_none_waits_for_completion(self):
        """timeout=None 等价不限时"""

        async def quick():
            await asyncio.sleep(0)
            return "ok"

        assert await await_with_timeout(quick(), timeout=None) == "ok"

    async def test_swallowed_cancellation_raises_timeout_immediately(self):
        """吞掉取消的内部协程不得阻塞超时返回（asyncio.wait_for 会无限等）"""
        release = asyncio.Event()

        async def stubborn():
            try:
                await asyncio.sleep(100)
            except asyncio.CancelledError:
                await release.wait()
                return "late"

        started = time.monotonic()
        with pytest.raises(TimeoutError):
            await await_with_timeout(stubborn(), timeout=0.05)
        assert time.monotonic() - started < 0.5
        release.set()
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    async def test_outer_cancel_propagates_and_cancels_inner(self):
        """调用方被取消：内部任务同步取消，CancelledError 原样传播"""
        cancelled = asyncio.Event()

        async def slow():
            try:
                await asyncio.sleep(100)
            finally:
                cancelled.set()

        async def caller():
            await await_with_timeout(slow(), timeout=10.0)

        task = asyncio.create_task(caller())
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0)
        assert cancelled.is_set()
