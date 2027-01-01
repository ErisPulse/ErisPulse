"""
ApiDSL 批量扇出（ToMany）单元测试

覆盖 ApiManyBuilder 的账号 × 列表值参数展开、动作调用顺序、literal 按字面传递、
标准 _api_call 链路（作用域拒绝）、Retry / FailFast / OnProgress 与 BatchContext.plan。
"""


import pytest

from ErisPulse.Core.Bases import ApiDSL, BaseAdapter, literal


def make_adapter(*, fail_first: int = 0):
    """
    构建记录调用的测试适配器

    get_user_info 直接记录 (user_id, 账号)，其余动作经 call_api 记录；前 fail_first 次
    call_api 抛异常。
    """
    state = {"calls": [], "accounts": []}

    class _Adapter(BaseAdapter):
        _platform = "apitest"

        async def start(self):
            pass

        async def shutdown(self):
            pass

        async def call_api(self, endpoint: str, **params):
            state["calls"].append((endpoint, params))
            if len(state["calls"]) <= fail_first:
                raise RuntimeError(f"{endpoint} 失败")
            return {"status": "ok", "retcode": 0, "data": {}, "message_id": "", "message": ""}

    class _Api(ApiDSL):
        def __init__(self, adapter, account_id=None):
            super().__init__(adapter, account_id)
            state["accounts"].append(account_id)

        async def get_user_info(self, user_id: str):
            state["calls"].append(("get_user_info", {"user_id": user_id, "account_id": self._account_id}))
            return {"status": "ok", "retcode": 0, "data": {"user_id": user_id}, "message_id": "", "message": ""}

    adapter = _Adapter()
    adapter.Api = _Api(adapter)
    state["accounts"].clear()
    state["calls"].clear()
    return adapter, state


class TestApiMany:
    @pytest.mark.asyncio
    async def test_accounts_multiply_list_params_in_order(self):
        adapter, state = make_adapter()
        results = await (
            adapter.Api.ToMany()
            .Using("b1")
            .Using("b2")
            .Sequential()
            .get_user_info(user_id=["1", "2"])
            .run()
        )
        assert [r["status"] for r in results] == ["ok"] * 4
        # 参数组合在外、账号在最内层
        assert [c[1] for c in state["calls"]] == [
            {"user_id": "1", "account_id": "b1"}, {"user_id": "1", "account_id": "b2"},
            {"user_id": "2", "account_id": "b1"}, {"user_id": "2", "account_id": "b2"},
        ]

    @pytest.mark.asyncio
    async def test_actions_run_in_call_order_with_shared_accounts(self):
        adapter, state = make_adapter()
        results = await (
            adapter.Api.ToMany().Using("b1").Using("b2").Sequential()
            .get_user_info(user_id=["1", "2"])   # 4 次
            .get_group_list()                    # 2 次
            .call("x.y", ids=literal([1, 2]))    # 2 次，列表按字面传递
            .run()
        )
        assert len(results) == 8
        assert [c[0] for c in state["calls"]][4:] == ["get_group_list", "get_group_list", "x.y", "x.y"]
        assert state["calls"][-1][1] == {"ids": [1, 2]}

    @pytest.mark.asyncio
    async def test_multiple_list_kwargs_multiply(self):
        adapter, state = make_adapter()
        await adapter.Api.ToMany().call("act", user_id=["1", "2"], times=[1, 2]).run()
        combos = [(c[1]["user_id"], c[1]["times"]) for c in state["calls"]]
        assert combos == [("1", 1), ("1", 2), ("2", 1), ("2", 2)]

    @pytest.mark.asyncio
    async def test_base_using_used_when_no_using_chain(self):
        adapter, state = make_adapter()
        await adapter.Api.Using("base").ToMany().get_user_info(user_id="9").run()
        assert state["calls"] == [("get_user_info", {"user_id": "9", "account_id": "base"})]

    @pytest.mark.asyncio
    async def test_using_each_and_dedupe(self):
        adapter, state = make_adapter()
        await adapter.Api.ToMany().Using("b1").UsingEach(["b1", "b2"]).get_group_list().run()
        assert len(state["calls"]) == 2

    @pytest.mark.asyncio
    async def test_not_callable_action_records_error(self):
        adapter, state = make_adapter()
        results = await adapter.Api.ToMany().api_context().run()
        assert results == [None]
        assert state["calls"] == []

    @pytest.mark.asyncio
    async def test_scope_deny_blocks_every_call(self):
        from ErisPulse.Core.scope import scope
        from ErisPulse.runtime.context import owner_scope

        adapter, state = make_adapter()
        owner = "ApiManyDenyMod"
        scope.set(f"actions.{owner}.api", False, persist=False)
        try:
            with owner_scope(owner):
                results = await adapter.Api.ToMany().Using("b1").Using("b2").get_group_list().run()
        finally:
            scope.delete(f"actions.{owner}.api", persist=False)
        assert state["calls"] == []
        assert [r["status"] for r in results] == ["failed", "failed"]

    @pytest.mark.asyncio
    async def test_retry_applies_per_call(self):
        adapter, state = make_adapter(fail_first=1)
        results = await adapter.Api.ToMany().Using("b1").Retry(1).get_group_list().run()
        assert results[0]["status"] == "ok"
        assert len(state["calls"]) == 2

    @pytest.mark.asyncio
    async def test_fail_fast_and_ctx_plan(self):
        adapter, state = make_adapter(fail_first=10)
        seen = []
        results = await (
            adapter.Api.ToMany()
            .Using("b1")
            .Sequential()
            .FailFast()
            .OnProgress(lambda ctx: seen.append((ctx.total, ctx.completed, dict(ctx.extra))))
            .get_group_list()
            .get_group_list()
            .run()
        )
        assert len(results) == 2
        assert len(state["calls"]) == 1
        total, completed, extra = seen[-1]
        assert (total, completed, extra["skipped"]) == (2, 1, 1)

    @pytest.mark.asyncio
    async def test_plan_lists_action_and_account(self):
        adapter, state = make_adapter()
        holder = []
        await (
            adapter.Api.ToMany()
            .Using("b1")
            .OnProgress(lambda ctx: holder.append([dict(job) for job in ctx.plan]))
            .get_user_info(user_id=["1"])
            .run()
        )
        assert holder[0] == [{"get_user_info": ((), {"user_id": "1"}), "Using": (("b1",), {})}]
