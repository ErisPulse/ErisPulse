"""
AccountAdapter 与归属权系统的联动

适配器经 AccountAdapter 起的资源须以平台名为 owner 进入归属表，关闭后由框架回收：
运行中计入 counts(platform)、不在 orphans() 之列；关闭后归属表中不再残留。
"""

import asyncio

import pytest

from ErisPulse.Core import ownership
from ErisPulse.Core.Bases import adapter_patterns
from ErisPulse.Core.Bases.adapter_patterns import AccountAdapter


class _Account:
    enabled = True


class _OwnedAdapter(AccountAdapter):
    """每个账户起一个常驻任务，并登记一个账户级资源（连接）与一个清理钩子"""

    def __init__(self, sdk=None):
        super().__init__(sdk)
        self.closed: list[str] = []
        self.released: list[str] = []

    @property
    def enabled_accounts(self):
        return {"bot1": _Account(), "bot2": _Account()}

    async def call_api(self, endpoint, **params):
        return {"status": "ok"}

    async def open_account(self, account):
        account.bot_id = f"uid-{account.name}"  # 不经 update_bot_id：避免写入真实配置存储
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        from ErisPulse.runtime.resource_track import track

        # 账户级连接：合作式登记资源，owner 取当前 owner 上下文；
        # track() 返回登记到的 owner 名，应为平台名
        owner = track(_Connection(account.name))
        self.released.append(owner)
        await asyncio.Event().wait()  # 连接保持中，直到任务被取消

    async def close_account(self, account):
        self.closed.append(account.name)

    async def emit_meta(self, detail_type, bot_id, **extra):
        return None


class _Connection:
    def __init__(self, name):
        self.name = name

    def release(self):
        return None


@pytest.fixture
def fast_backoff(monkeypatch):
    monkeypatch.setattr(adapter_patterns, "ACCOUNT_ADAPTER_RECONNECT_BASE_SECS", 0.01)


async def _until(predicate, timeout=3.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        assert asyncio.get_running_loop().time() < deadline, "条件在超时内未成立"
        await asyncio.sleep(0.01)


class TestAccountAdapterOwnership:
    async def test_tasks_are_owned_by_platform(self, fast_backoff, monkeypatch):
        """账户任务以平台名为 owner：运行中计入归属表，不是孤儿"""
        from ErisPulse.Core.adapter import adapter as adapter_service

        # 孤儿扫描以管理器注册表为准：平台名先进注册表，模拟真实注册流程
        monkeypatch.setattr(
            adapter_service, "_adapters", {"owned_acct": object}, raising=False
        )
        adapter = _OwnedAdapter()
        adapter._platform = "owned_acct"
        await adapter.start()
        try:
            await _until(lambda: len(adapter.released) == 2)
            assert adapter.released == ["owned_acct", "owned_acct"], adapter.released
            counts = ownership.counts("owned_acct")
            assert counts.get("tasks", 0) >= 2, counts
            assert "owned_acct" not in [o["owner"] for o in ownership.orphans()]
        finally:
            await adapter.shutdown()
        # 关闭后：平台名下的任务全部回收
        await _until(lambda: ownership.counts("owned_acct").get("tasks", 0) == 0)

    async def test_framework_reclaim_cleans_account_resources(self, fast_backoff):
        """模拟框架关闭适配器：以平台名为 owner 走归属回收，账户任务被取消"""
        adapter = _OwnedAdapter()
        adapter._platform = "owned_acct2"
        await adapter.start()
        await _until(lambda: len(adapter.released) == 2)
        before = ownership.counts("owned_acct2")
        assert before.get("tasks", 0) >= 2, before

        result = await ownership.reclaim("owned_acct2")

        assert result.get("tasks_cancelled", 0) >= 2, result
        await _until(lambda: ownership.counts("owned_acct2").get("tasks", 0) == 0)

    async def test_start_without_platform_has_no_orphan_owner(self, fast_backoff):
        """未经管理器注册（无平台名）时起账户任务，不产生无人回收的空 owner"""
        adapter = _OwnedAdapter()
        adapter._platform = ""
        await adapter.start()
        await asyncio.sleep(0.05)
        try:
            assert adapter.account_states() == {}, adapter.account_states()
        finally:
            await adapter.shutdown()
        assert all(o["owner"] != "" for o in ownership.orphans())
