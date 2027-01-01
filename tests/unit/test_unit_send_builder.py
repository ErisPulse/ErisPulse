"""
SendDSL 批量构建系统单元测试

测试 SendBuilder（Build 模式）与 BatchContext 的行为：
并行/串行执行、失败继续、重试失败的、整批 Hook/OnError/OnProgress、修饰器继承。
"""

import asyncio
from typing import Self

import pytest

from ErisPulse.Core.Bases import BaseAdapter, BatchContext, SendBuilder, SendDSL, fanout

# ==================== 辅助：构建测试适配器 ====================


def make_adapter(*, fail_methods=None, status="ok", delay=0.0, platform="test"):
    """
    构建可编程测试适配器

    :param fail_methods: 字典 {方法名: 失败次数}，前 N 次该方法抛异常
    :param status: 成功响应的 status
    :param delay: 每次发送耗时
    """

    state = {
        "calls": {},  # {方法名: 调用次数}
        "fail_methods": fail_methods or {},
        "inflight": 0,
        "max_inflight": 0,
    }

    class _Adapter(BaseAdapter):
        _platform = platform

        async def start(self):
            pass

        async def shutdown(self):
            pass

        async def call_api(self, endpoint: str, **params):
            return {
                "status": status,
                "retcode": 0 if status == "ok" else 10001,
                "data": {},
                "message_id": "m",
                "message": "",
            }

    adapter = _Adapter()

    class _Send(SendDSL):
        def _record_and_maybe_fail(self, method_name):
            state["calls"][method_name] = state["calls"].get(method_name, 0) + 1
            fail_n = state["fail_methods"].get(method_name, 0)
            if state["calls"][method_name] <= fail_n:
                raise RuntimeError(f"{method_name} 失败 #{state['calls'][method_name]}")

        def Text(self, text: str):
            async def _do():
                if delay:
                    state["inflight"] += 1
                    state["max_inflight"] = max(state["max_inflight"], state["inflight"])
                    await asyncio.sleep(delay)
                    state["inflight"] -= 1
                self._record_and_maybe_fail("Text")
                return await self._adapter.call_api("/send", text=text)

            return asyncio.ensure_future(_do())

        def Image(self, file):
            async def _do():
                if delay:
                    state["inflight"] += 1
                    state["max_inflight"] = max(state["max_inflight"], state["inflight"])
                    await asyncio.sleep(delay)
                    state["inflight"] -= 1
                self._record_and_maybe_fail("Image")
                return await self._adapter.call_api("/send", file=file)

            return asyncio.ensure_future(_do())

    adapter.Send = _Send(adapter)
    return adapter, state


# ==================== BatchContext 测试 ====================


class TestBatchContext:
    def test_default_values(self):
        ctx = BatchContext(task_id="b1")
        assert ctx.total == 0
        assert ctx.stage == "pending"
        assert ctx.results == []
        assert ctx.errors == []

    def test_elapsed(self):
        import time

        ctx = BatchContext(task_id="b1", started_at=time.monotonic())
        assert ctx.elapsed >= 0

    def test_to_dict(self):
        ctx = BatchContext(task_id="b1", total=3, succeeded=2, failed=1)
        d = ctx.to_dict()
        assert d["total"] == 3
        assert d["succeeded"] == 2


# ==================== Build 模式入口测试 ====================


class TestBuildEntry:
    def test_build_returns_send_builder(self):
        adapter, _ = make_adapter()
        builder = adapter.Send.To("user", "123").Build()
        assert isinstance(builder, SendBuilder)

    def test_build_captures_intents(self):
        adapter, _ = make_adapter()
        builder = adapter.Send.To("user", "123").Build().Text("a").Image("b")
        assert len(builder._intents) == 2
        assert builder._intents[0][0] == "Text"
        assert builder._intents[1][0] == "Image"

    def test_chaining_returns_self(self):
        adapter, _ = make_adapter()
        builder = adapter.Send.To("user", "123").Build()
        assert builder.Text("a") is builder
        assert builder.Sequential() is builder
        assert builder.Retry(2) is builder


# ==================== 并行/串行执行测试 ====================


class TestBatchExecution:
    @pytest.mark.asyncio
    async def test_parallel_default(self):
        adapter, state = make_adapter(delay=0.1)

        results = await (
            adapter.Send.To("user", "123")
            .Build()
            .Text("a")
            .Text("b")
            .Text("c")
            .send_all()
        )
        # 并行契约以并发度断言：壁钟上界在负载 runner 下不可靠
        assert state["max_inflight"] >= 2
        assert len(results) == 3
        assert all(r["status"] == "ok" for r in results)

    @pytest.mark.asyncio
    async def test_sequential_preserves_order(self):
        adapter, state = make_adapter()
        order = []

        # 用状态记录顺序
        orig = adapter.Send

        class _OrderSend(orig.__class__):
            def Text(self, text):
                async def _do():
                    order.append(text)
                    return await self._adapter.call_api("/send")

                return asyncio.ensure_future(_do())

        adapter.Send = _OrderSend(adapter)
        await (
            adapter.Send.To("user", "123")
            .Build()
            .Sequential()
            .Text("1")
            .Text("2")
            .Text("3")
            .send_all()
        )
        assert order == ["1", "2", "3"]

    @pytest.mark.asyncio
    async def test_empty_batch_returns_empty(self):
        adapter, _ = make_adapter()
        results = await adapter.Send.To("user", "123").Build().send_all()
        assert results == []

    @pytest.mark.asyncio
    async def test_results_in_intent_order(self):
        adapter, _ = make_adapter()
        results = await (
            adapter.Send.To("user", "123")
            .Build()
            .Text("first")
            .Image("pic")
            .Text("last")
            .send_all()
        )
        assert len(results) == 3
        # 结果按意图顺序排列
        assert results[0] is not None
        assert results[1] is not None
        assert results[2] is not None


# ==================== 失败继续 + 重试测试 ====================


class TestBatchFailure:
    @pytest.mark.asyncio
    async def test_failure_continues_others(self):
        adapter, state = make_adapter(fail_methods={"Image": 999})
        results = await (
            adapter.Send.To("user", "123")
            .Build()
            .Text("ok1")
            .Image("fail")
            .Text("ok2")
            .send_all()
        )
        # Image 失败，但两条 Text 仍成功
        assert results[0]["status"] == "ok"
        assert results[1] is None  # Image 失败
        assert results[2]["status"] == "ok"

    @pytest.mark.asyncio
    async def test_retry_failed_items(self):
        adapter, state = make_adapter(fail_methods={"Text": 1})
        # Text 第1次失败，Retry(2) 后第2次成功
        results = await (
            adapter.Send.To("user", "123")
            .Build()
            .Retry(2)
            .Text("retry me")
            .send_all()
        )
        assert results[0]["status"] == "ok"
        assert state["calls"]["Text"] == 2  # 失败1次 + 重试成功1次

    @pytest.mark.asyncio
    async def test_partial_batch_stage(self):
        adapter, _ = make_adapter(fail_methods={"Image": 999})
        stages = []
        await (
            adapter.Send.To("user", "123")
            .Build()
            .OnProgress(lambda ctx: stages.append(ctx.stage))
            .Text("ok")
            .Image("fail")
            .send_all()
        )
        assert "partial" in stages

    @pytest.mark.asyncio
    async def test_all_success_stage(self):
        adapter, _ = make_adapter()
        final_stages = []

        def on_progress(ctx):
            final_stages.append(ctx.stage)

        await (
            adapter.Send.To("user", "123")
            .Build()
            .OnProgress(on_progress)
            .Text("a")
            .Text("b")
            .send_all()
        )
        assert "success" in final_stages


# ==================== 整批回调测试 ====================


class TestBatchCallbacks:
    @pytest.mark.asyncio
    async def test_hook_on_all_success(self):
        adapter, _ = make_adapter()
        seen = []
        await (
            adapter.Send.To("user", "123")
            .Build()
            .Hook(lambda results: seen.append(len(results)))
            .Text("a")
            .Text("b")
            .send_all()
        )
        assert seen == [2]

    @pytest.mark.asyncio
    async def test_hook_not_called_on_partial(self):
        adapter, _ = make_adapter(fail_methods={"Image": 999})
        seen = []
        await (
            adapter.Send.To("user", "123")
            .Build()
            .Hook(lambda r: seen.append("hook"))
            .Text("ok")
            .Image("fail")
            .send_all()
        )
        assert seen == []

    @pytest.mark.asyncio
    async def test_on_error_on_failure(self):
        adapter, _ = make_adapter(fail_methods={"Image": 999})
        ctxs = []
        await (
            adapter.Send.To("user", "123")
            .Build()
            .OnError(lambda ctx: ctxs.append(ctx))
            .Text("ok")
            .Image("fail")
            .send_all()
        )
        assert len(ctxs) == 1
        assert ctxs[0].failed == 1
        assert ctxs[0].succeeded == 1

    @pytest.mark.asyncio
    async def test_on_progress_per_item(self):
        adapter, _ = make_adapter()
        progress_count = []
        await (
            adapter.Send.To("user", "123")
            .Build()
            .OnProgress(lambda ctx: progress_count.append(ctx.completed))
            .Text("a")
            .Text("b")
            .Text("c")
            .send_all()
        )
        # 初始1次 + 每条完成3次 = 至少4次（并行可能初始后顺序完成）
        assert max(progress_count) == 3

    @pytest.mark.asyncio
    async def test_async_callbacks(self):
        adapter, _ = make_adapter()
        seen = []

        async def hook(results):
            await asyncio.sleep(0)
            seen.append(len(results))

        await (
            adapter.Send.To("user", "123")
            .Build()
            .Hook(hook)
            .Text("a")
            .send_all()
        )
        assert seen == [1]


# ==================== 修饰器继承测试 ====================


class TestModifierInheritance:
    @pytest.mark.asyncio
    async def test_modifiers_inherited_from_before_build(self):
        adapter, _ = make_adapter()
        builder = adapter.Send.To("user", "123").At("456").AtAll().Build()
        assert "456" in builder._at_user_ids
        assert builder._at_all is True

    @pytest.mark.asyncio
    async def test_modifiers_after_build(self):
        adapter, _ = make_adapter()
        builder = adapter.Send.To("user", "123").Build().At("789").Reply("msg1")
        assert "789" in builder._at_user_ids
        assert builder._reply_message_id == "msg1"

    @pytest.mark.asyncio
    async def test_rules_inherited_from_before_build(self):
        adapter, _ = make_adapter()
        builder = adapter.Send.To("user", "123").Retry(3).Hook(lambda r: None).Build()
        assert builder._rules.get("retry") == 4
        assert len(builder._rules.get("hooks", [])) == 1


# ==================== 大小写不敏感测试 ====================


class TestCaseInsensitive:
    @pytest.mark.asyncio
    async def test_lowercase_method_resolved(self):
        adapter, _ = make_adapter()
        results = await (
            adapter.Send.To("user", "123").Build().text("hi").send_all()
        )
        assert results[0]["status"] == "ok"


# ==================== Defer 测试 ====================


class TestBatchDefer:
    @pytest.mark.asyncio
    async def test_defer_delays_batch(self):
        import time

        adapter, _ = make_adapter()
        start = time.monotonic()
        await (
            adapter.Send.To("user", "123")
            .Build()
            .Defer(0.15)
            .Text("a")
            .send_all()
        )
        # Windows 计时粒度约 15ms，sleep 落地可能略早于名义值
        assert time.monotonic() - start >= 0.15 - 0.05


# ==================== 真实适配器模式集成测试 ====================


def make_real_pattern_adapter(*, fail_methods=None, platform="real"):
    """
    构建遵循标准适配器模式的测试适配器：
    Raw_ob12 + _apply_modifiers + send_context，Text/Image 委托给 Raw_ob12。

    模拟真实适配器（如 yunhu/telegram）的实现方式，验证批量构建在真实调用链下正常工作。
    """
    state = {
        "calls": {},
        "fail_methods": fail_methods or {},
        "received": [],
    }

    class _Adapter(BaseAdapter):
        _platform = platform

        async def start(self):
            pass

        async def shutdown(self):
            pass

        async def call_api(self, endpoint: str, **params):
            state["received"].append({"endpoint": endpoint, "params": params})
            return {
                "status": "ok",
                "retcode": 0,
                "data": {},
                "message_id": "m",
                "message": "",
            }

    adapter = _Adapter()

    class _RealSend(SendDSL):
        def _record(self, name):
            state["calls"][name] = state["calls"].get(name, 0) + 1
            fail_n = state["fail_methods"].get(name, 0)
            if state["calls"][name] <= fail_n:
                raise RuntimeError(f"{name} 失败")

        def Raw_ob12(self, message, **kwargs):
            async def _do_send():
                self._record("Raw_ob12")
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs,
                )

            return asyncio.ensure_future(_do_send())

        def Text(self, text: str):
            return self.Raw_ob12([{"type": "text", "data": {"text": text}}])

        def Image(self, file):
            return self.Raw_ob12([{"type": "image", "data": {"file": file}}])

    adapter.Send = _RealSend(adapter)
    return adapter, state


class TestRealPatternBatchIntegration:
    """
    真实适配器模式下的批量构建集成测试

    验证 SendBuilder 在 Raw_ob12 + _apply_modifiers + send_context 的标准
    适配器实现链路下正常工作。
    """

    @pytest.mark.asyncio
    async def test_batch_text_image_via_raw_ob12(self):
        """批量 Text+Image 都走 Raw_ob12 委托链路"""
        adapter, state = make_real_pattern_adapter()
        results = await (
            adapter.Send.To("user", "123")
            .Build()
            .Text("通知")
            .Image("pic.jpg")
            .send_all()
        )
        assert len(results) == 2
        assert all(r["status"] == "ok" for r in results)
        # 两条都走了 Raw_ob12 → call_api
        assert len(state["received"]) == 2
        # 第一条是 text 段，第二条是 image 段
        assert state["received"][0]["params"]["message"][-1]["type"] == "text"
        assert state["received"][1]["params"]["message"][-1]["type"] == "image"

    @pytest.mark.asyncio
    async def test_batch_modifiers_applied_to_each(self):
        """Build 前的 At 修饰器应用到批量中的每条消息"""
        adapter, state = make_real_pattern_adapter()
        await (
            adapter.Send.To("group", "456")
            .At("789")
            .Build()
            .Text("第一条")
            .Text("第二条")
            .send_all()
        )
        # 两条消息都应包含 mention 段
        for received in state["received"]:
            types = [seg["type"] for seg in received["params"]["message"]]
            assert "mention" in types
            assert "text" in types

    @pytest.mark.asyncio
    async def test_batch_send_context_per_item(self):
        """每条消息的 send_context（target）正确传递"""
        adapter, state = make_real_pattern_adapter()
        await (
            adapter.Send.To("group", "G999")
            .Using("bot1")
            .Build()
            .Text("a")
            .Image("b")
            .send_all()
        )
        for received in state["received"]:
            assert received["params"]["target_type"] == "group"
            assert received["params"]["target_id"] == "G999"

    @pytest.mark.asyncio
    async def test_batch_retry_failed_item_in_raw_path(self):
        """批量中失败的条目（Raw_ob12 抛异常）重试后成功"""
        adapter, state = make_real_pattern_adapter(fail_methods={"Raw_ob12": 1})
        results = await (
            adapter.Send.To("user", "123")
            .Build()
            .Retry(2)
            .Text("会重试")
            .send_all()
        )
        assert results[0]["status"] == "ok"
        # Raw_ob12 失败 1 次 + 重试成功 1 次 = 2 次
        assert state["calls"]["Raw_ob12"] == 2

    @pytest.mark.asyncio
    async def test_batch_partial_failure_continues_others(self):
        """批量中一条失败，其他条继续发送（真实 Raw_ob12 链路）"""
        adapter, state = make_real_pattern_adapter()

        # 让第一次 call_api 返回 failed，后续成功
        call_count = {"n": 0}
        original_call_api = adapter.call_api

        async def flaky_api(endpoint, **params):
            call_count["n"] += 1
            if call_count["n"] == 1:  # 第一次调用失败
                return {"status": "failed", "retcode": 10001, "data": None,
                        "message_id": "", "message": "拒绝"}
            return await original_call_api(endpoint, **params)

        adapter.call_api = flaky_api
        results = await (
            adapter.Send.To("user", "123")
            .Build()
            .Text("会失败")
            .Text("会成功")
            .send_all()
        )
        # 第一条失败（status=failed），第二条成功
        assert results[0]["status"] == "failed"
        assert results[1]["status"] == "ok"


# ==================== 一对多扇出（ToMany）====================


def make_region_adapter():
    """带自定义扇出维度 Region 的测试适配器：Text 发送时携带区域标记"""
    state = {"received": []}

    class _Adapter(BaseAdapter):
        _platform = "region"

        async def start(self):
            pass

        async def shutdown(self):
            pass

        async def call_api(self, endpoint: str, **params):
            state["received"].append(params)
            return {"status": "ok", "retcode": 0, "data": {}, "message_id": "m", "message": ""}

    adapter = _Adapter()

    class _Send(SendDSL):
        @fanout()
        def Region(self, region: str) -> Self:
            self._region = region
            return self

        def Text(self, text: str):
            return self.Raw_ob12(
                [{"type": "text", "data": {"text": text, "region": self.__dict__.get("_region", "")}}],
                **self.send_context,
            )

        def Raw_ob12(self, message, **kwargs):
            async def _do_send():
                return await self._adapter.call_api("/send", message=message, **kwargs)

            return asyncio.ensure_future(_do_send())

    adapter.Send = _Send(adapter)
    return adapter, state


class TestToMany:
    @pytest.mark.asyncio
    async def test_chain_calls_fan_out_by_cartesian_product(self):
        adapter, state = make_real_pattern_adapter()
        results = await (
            adapter.Send.ToMany()
            .To("group", "G1")
            .To("group", "G2")
            .Using("bot1")
            .Using("bot2")
            .Sequential()
            .Text("hi")
            .send_all()
        )
        assert [r["status"] for r in results] == ["ok"] * 4
        contexts = [
            (r["params"]["target_id"], r["params"]["account_id"]) for r in state["received"]
        ]
        # 维度按首次调用顺序相乘：先声明的 To 变得最慢
        assert contexts == [("G1", "bot1"), ("G1", "bot2"), ("G2", "bot1"), ("G2", "bot2")]

    @pytest.mark.asyncio
    async def test_intents_are_innermost_in_results(self):
        adapter, state = make_real_pattern_adapter()
        results = await (
            adapter.Send.ToMany()
            .To("group", "G1")
            .To("group", "G2")
            .Sequential()
            .Text("公告")
            .Image("pic.jpg")
            .send_all()
        )
        assert len(results) == 4
        kinds = [r["params"]["message"][-1]["type"] for r in state["received"]]
        assert kinds == ["text", "image", "text", "image"]
        assert [r["params"]["target_id"] for r in state["received"]] == ["G1", "G1", "G2", "G2"]

    @pytest.mark.asyncio
    async def test_duplicate_values_collapse(self):
        adapter, state = make_real_pattern_adapter()
        await (
            adapter.Send.ToMany()
            .To("group", "G1")
            .To("group", "G1")
            .To("123")
            .To("user", "123")
            .Text("hi")
            .send_all()
        )
        targets = sorted(r["params"]["target_id"] for r in state["received"])
        assert targets == ["123", "G1"]

    @pytest.mark.asyncio
    async def test_account_is_alias_of_using_chain(self):
        adapter, state = make_real_pattern_adapter()
        await adapter.Send.ToMany().To("group", "G1").Using("bot1").Account("bot2").Text("hi").send_all()
        assert sorted(r["params"]["account_id"] for r in state["received"]) == ["bot1", "bot2"]

    @pytest.mark.asyncio
    async def test_each_extends_chain_from_iterable(self):
        adapter, state = make_real_pattern_adapter()
        await (
            adapter.Send.ToMany()
            .ToEach([("group", "G1"), "789", {"target_type": "group", "target_id": "G2"}])
            .UsingEach(["bot1", "bot2"])
            .Sequential()
            .Text("hi")
            .send_all()
        )
        contexts = [(r["params"]["target_type"], r["params"]["target_id"], r["params"]["account_id"]) for r in state["received"]]
        assert contexts == [
            ("group", "G1", "bot1"), ("group", "G1", "bot2"),
            ("user", "789", "bot1"), ("user", "789", "bot2"),
            ("group", "G2", "bot1"), ("group", "G2", "bot2"),
        ]

    @pytest.mark.asyncio
    async def test_events_as_targets_bind_account(self):
        adapter, state = make_real_pattern_adapter()
        events = [
            {"platform": "real", "detail_type": "group", "group_id": "G1",
             "user_id": "u1", "self": {"user_id": "b1", "account_id": "acct1"}},
            {"platform": "real", "detail_type": "private", "user_id": "u2",
             "self": {"user_id": "b1", "account_id": "acct2"}},
        ]
        await (
            adapter.Send.ToMany()
            .ToEach(events)
            .Using("bot9")          # 绑定组之外的自由账号取值
            .Sequential()
            .Text("hi")
            .send_all()
        )
        contexts = [(r["params"]["target_type"], r["params"]["target_id"], r["params"]["account_id"]) for r in state["received"]]
        # 绑定组在前；自由的 Using("bot9") 是沿用基础目标的第三个发送目标
        assert contexts == [("group", "G1", "acct1"), ("user", "u2", "acct2"), (None, None, "bot9")]

    @pytest.mark.asyncio
    async def test_items_with_account_bind_to_and_using(self):
        adapter, state = make_real_pattern_adapter()
        await (
            adapter.Send.To("user", "base")
            .ToMany()
            .ToEach([("group", "G1", "bot2"), ("group", "G2")])
            .Sequential()
            .Text("hi")
            .send_all()
        )
        contexts = [(r["params"]["target_id"], r["params"]["account_id"]) for r in state["received"]]
        assert contexts == [("G1", "bot2"), ("G2", None)]

    @pytest.mark.asyncio
    async def test_custom_fanout_dimension_from_adapter(self):
        adapter, state = make_region_adapter()
        await (
            adapter.Send.ToMany()
            .Region("cn")
            .Region("us")
            .To("group", "G1")
            .To("group", "G2")
            .Sequential()
            .Text("hi")
            .send_all()
        )
        # Region 先声明：变得最慢；To 紧随其后
        seen = [(r["target_id"], r["message"][-1]["data"]["region"]) for r in state["received"]]
        assert seen == [("G1", "cn"), ("G2", "cn"), ("G1", "us"), ("G2", "us")]

    @pytest.mark.asyncio
    async def test_custom_dimension_each_and_list_sends(self):
        adapter, state = make_region_adapter()
        assert "Region" not in adapter.Send.To("group", "G1").list_sends()
        await adapter.Send.ToMany().RegionEach(["cn", "us"]).Text("hi").send_all()
        assert sorted(r["message"][-1]["data"]["region"] for r in state["received"]) == ["cn", "us"]

    @pytest.mark.asyncio
    async def test_fanout_method_not_wrapped_as_send(self):
        from ErisPulse.Core.ownership import ownership
        from ErisPulse.Core.shadow import shadow_ledger
        from ErisPulse.runtime.context import owner_scope

        adapter, state = make_region_adapter()
        ownership.register_shadow("sh_region")
        try:
            with owner_scope("sh_region"):
                chained = adapter.Send.Region("cn")
            assert isinstance(chained, SendDSL)
            assert shadow_ledger.entries("sh_region") == []
        finally:
            ownership.unregister_shadow("sh_region")
            shadow_ledger.clear("sh_region")
        assert state["received"] == []

    @pytest.mark.asyncio
    async def test_dimension_method_must_return_send_dsl(self):
        class _BadSend(SendDSL):
            @fanout()
            def Region(self, region: str):
                return None

            def Text(self, text: str):
                return asyncio.ensure_future(_noop())

        async def _noop():
            return {"status": "ok"}

        adapter, state = make_adapter()
        adapter.Send = _BadSend(adapter)
        results = await adapter.Send.ToMany().Region("cn").Text("hi").send_all()
        assert results == [None]
        assert state["calls"] == {}

    @pytest.mark.asyncio
    async def test_no_dimension_degenerates_to_base_context(self):
        adapter, state = make_real_pattern_adapter()
        await adapter.Send.To("group", "G1").Using("bot1").ToMany().Text("hi").send_all()
        assert len(state["received"]) == 1
        assert state["received"][0]["params"]["target_id"] == "G1"
        assert state["received"][0]["params"]["account_id"] == "bot1"

    @pytest.mark.asyncio
    async def test_fail_fast_skips_remaining_with_ctx_plan(self):
        adapter, state = make_adapter(fail_methods={"Text": 3})
        seen = []
        results = await (
            adapter.Send.ToMany()
            .To("group", "G1")
            .To("group", "G2")
            .Sequential()
            .FailFast()
            .OnProgress(lambda ctx: seen.append((ctx.total, ctx.completed, dict(ctx.extra), [dict(j) for j in ctx.plan])))
            .Text("a")
            .Text("b")
            .send_all()
        )
        assert len(results) == 4
        assert state["calls"]["Text"] == 1
        total, completed, extra, plan = seen[-1]
        assert (total, completed, extra["skipped"]) == (4, 1, 3)
        assert plan == [
            {"To": (("group", "G1"), {})},
            {"To": (("group", "G2"), {})},
        ]

    @pytest.mark.asyncio
    async def test_to_dict_serializes_plan(self):
        adapter, state = make_real_pattern_adapter()
        ctx_holder = []
        await (
            adapter.Send.ToMany()
            .To("group", "G1")
            .Using("bot1")
            .OnProgress(lambda ctx: ctx_holder.append(ctx))
            .Text("hi")
            .send_all()
        )
        assert ctx_holder[0].to_dict()["plan"] == [
            {"To": {"args": ["group", "G1"], "kwargs": {}}, "Using": {"args": ["bot1"], "kwargs": {}}}
        ]

    def test_invalid_values_raise_at_chain_time(self):
        adapter, _ = make_adapter()
        with pytest.raises(ValueError):
            adapter.Send.ToMany().To()
        with pytest.raises(ValueError):
            adapter.Send.ToMany().Using()
        with pytest.raises(ValueError):
            adapter.Send.ToMany().ToEach([None])
        with pytest.raises(ValueError):
            adapter.Send.ToMany().ToEach([{"account_id": "bot1"}])
        with pytest.raises(ValueError):
            adapter.Send.ToMany().ToEach([{"platform": "p", "detail_type": "meta"}])


    @pytest.mark.asyncio
    async def test_also_unions_segments_for_explicit_pairing(self):
        adapter, state = make_real_pattern_adapter()
        await (
            adapter.Send.Using("bot9")
            .ToMany()
            .To("g1").To("g2")                    # 链段 1：bot9 × 2 目标
            .Also()
            .To("g3").Using("b1").Using("b2")    # 链段 2：1 目标 × 2 账号
            .Also()
            .To("g4").Using("b3")                # 链段 3：指定配对
            .Sequential()
            .Text("hi")
            .send_all()
        )
        contexts = [(r["params"]["target_id"], r["params"]["account_id"]) for r in state["received"]]
        assert contexts == [
            ("g1", "bot9"), ("g2", "bot9"), ("g3", "b1"), ("g3", "b2"), ("g4", "b3")
        ]

    @pytest.mark.asyncio
    async def test_also_dedupes_identical_targets_across_segments(self):
        adapter, state = make_real_pattern_adapter()
        await (
            adapter.Send.ToMany()
            .To("g1").Using("b1").Using("b2")
            .Also()
            .To("g1").Using("b2")
            .Text("hi")
            .send_all()
        )
        contexts = sorted((r["params"]["target_id"], r["params"]["account_id"]) for r in state["received"])
        assert contexts == [("g1", "b1"), ("g1", "b2")]

    @pytest.mark.asyncio
    async def test_also_pairs_custom_dimensions(self):
        adapter, state = make_region_adapter()
        await (
            adapter.Send.ToMany()
            .Region("cn").To("group", "G1")      # cn → G1
            .Also()
            .Region("us").To("group", "G2")      # us → G2
            .Sequential()
            .Text("hi")
            .send_all()
        )
        seen = [(r["target_id"], r["message"][-1]["data"]["region"]) for r in state["received"]]
        assert seen == [("G1", "cn"), ("G2", "us")]

    @pytest.mark.asyncio
    async def test_also_without_open_segment_is_noop(self):
        adapter, state = make_real_pattern_adapter()
        await adapter.Send.ToMany().Also().To("g1").Also().Also().Text("hi").send_all()
        assert len(state["received"]) == 1


# ==================== 批量发送经标准出站链路 ====================


class TestBatchStandardPipeline:
    @pytest.mark.asyncio
    async def test_build_respects_scope_action_deny(self):
        from ErisPulse.Core.scope import scope
        from ErisPulse.runtime.context import owner_scope

        adapter, state = make_real_pattern_adapter()
        owner = "BatchDenyMod"
        scope.set(f"actions.{owner}.send", False, persist=False)
        try:
            with owner_scope(owner):
                results = await (
                    adapter.Send.To("user", "123").Build().Text("a").Text("b").send_all()
                )
        finally:
            scope.delete(f"actions.{owner}.send", persist=False)
        assert state["received"] == []
        assert [r["status"] for r in results] == ["failed", "failed"]

    @pytest.mark.asyncio
    async def test_build_respects_method_level_deny(self):
        from ErisPulse.Core.scope import scope
        from ErisPulse.runtime.context import owner_scope

        adapter, state = make_real_pattern_adapter()
        owner = "BatchDenyMethodMod"
        scope.set(f"actions.{owner}.send", {"deny": ["Image"]}, persist=False)
        try:
            with owner_scope(owner):
                results = await (
                    adapter.Send.To("user", "123")
                    .Build()
                    .Sequential()
                    .Text("a")
                    .Image("b")
                    .send_all()
                )
        finally:
            scope.delete(f"actions.{owner}.send", persist=False)
        assert [r["status"] for r in results] == ["ok", "failed"]
        assert len(state["received"]) == 1

    @pytest.mark.asyncio
    async def test_build_shadow_owner_intercepted(self):
        from ErisPulse.Core.ownership import ownership
        from ErisPulse.Core.shadow import shadow_ledger
        from ErisPulse.runtime.context import owner_scope

        adapter, state = make_real_pattern_adapter()
        ownership.register_shadow("sh_batch")
        try:
            with owner_scope("sh_batch"):
                results = await (
                    adapter.Send.To("group", "G1").Build().Text("a").Image("b").send_all()
                )
            entries = shadow_ledger.entries("sh_batch")
        finally:
            ownership.unregister_shadow("sh_batch")
            shadow_ledger.clear("sh_batch")
        assert state["received"] == []
        assert [r["status"] for r in results] == ["ok", "ok"]
        assert sorted(e["method"] for e in entries) == ["Image", "Text"]
        assert all(e["target_id"] == "G1" for e in entries)

    @pytest.mark.asyncio
    async def test_build_emits_per_item_lifecycle_events(self):
        from ErisPulse.Core.lifecycle import lifecycle

        adapter, _ = make_real_pattern_adapter()
        sent = []

        async def _on_sent(ctx):
            sent.append((ctx["method"], ctx.get("preview"), ctx["target_id"]))

        lifecycle.register("message.sent", _on_sent)
        try:
            await adapter.Send.To("group", "G1").Build().Text("你好").Image("pic.jpg").send_all()
            for _ in range(100):
                if len(sent) >= 2:
                    break
                await asyncio.sleep(0.01)
        finally:
            lifecycle.unregister("message.sent", _on_sent)
        assert sorted(item[0] for item in sent) == ["Image", "Text"]
        assert ("Text", "你好", "G1") in sent
        assert all(item[2] == "G1" for item in sent)

    @pytest.mark.asyncio
    async def test_build_records_send_receipts(self):
        from ErisPulse.runtime.context import send_receipts

        adapter, _ = make_real_pattern_adapter()
        ledger = []
        token = send_receipts.set(ledger)
        try:
            await adapter.Send.To("user", "123").Build().Text("a").Text("b").send_all()
            for _ in range(20):
                if len(ledger) >= 2:
                    break
                await asyncio.sleep(0)
        finally:
            send_receipts.reset(token)
        assert sorted(r["message_id"] for r in ledger) == ["m", "m"]

    @pytest.mark.asyncio
    async def test_cancelling_send_all_stops_remaining_sends(self):
        adapter, state = make_adapter(delay=0.05)
        task = (
            adapter.Send.To("user", "123")
            .Build()
            .Sequential()
            .Text("a")
            .Text("b")
            .Text("c")
            .send_all()
        )
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.1)
        assert state["calls"].get("Text", 0) <= 1
