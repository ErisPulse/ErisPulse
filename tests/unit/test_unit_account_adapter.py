"""
AccountAdapter 基类单元测试

覆盖：每账户一个任务、self 字段补全、事件自带 self 时只补缺失键、断线后的重连、
建连失败不上报下线、关闭时上报下线（含取消落在退避等待阶段）、不具备启动条件的
账户被跳过、账户状态流转。
"""

import asyncio

import pytest

from ErisPulse.Core.Bases import adapter_patterns
from ErisPulse.Core.Bases.adapter_patterns import (
    ACCOUNT_CONNECTING,
    ACCOUNT_FAILED,
    ACCOUNT_OFFLINE,
    ACCOUNT_ONLINE,
    ACCOUNT_RECONNECTING,
    AccountAdapter,
)


class _Account:
    def __init__(self, enabled=True):
        self.enabled = enabled


class _FakeAdapter(AccountAdapter):
    """记录钩子调用；run_account 阻塞在账户各自的 Event 上，直到被 drop 或取消"""

    def __init__(self, sdk=None, *, open_fails=0, ready=None):
        super().__init__(sdk)
        self._platform = "fakeacct"
        self.opens: list[str] = []
        self.closes: list[str] = []
        self.events: list[dict] = []
        self.meta: list[tuple[str, str]] = []
        self._open_fails = open_fails
        self._ready = ready
        self._links: dict[str, asyncio.Event] = {}
        self._accounts = {"bot1": _Account(), "bot2": _Account(), "off": _Account(enabled=False)}

    @property
    def enabled_accounts(self):
        return {k: v for k, v in self._accounts.items() if v.enabled}

    def account_ready(self, account):
        return self._ready(account) if self._ready else True

    async def call_api(self, endpoint, **params):
        return {"status": "ok"}

    async def open_account(self, account):
        self.opens.append(account.name)
        if self.opens.count(account.name) <= self._open_fails:
            raise RuntimeError("platform down")
        # 不经 update_bot_id：避免测试写入真实的配置存储
        account.bot_id = f"uid-{account.name}"
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        link = asyncio.Event()
        self._links[account.name] = link
        await link.wait()  # 连接保持中；drop() 置位即断线

    async def close_account(self, account):
        self.closes.append(account.name)

    async def emit_meta(self, detail_type, bot_id, **extra):
        self.meta.append((detail_type, bot_id))

    async def _emit_account_event(self, account, event):
        # 走基类的字段补全，只把最终提交拦在框架分发之前
        await super()._emit_account_event(account, event)
        self.events.append(event)

    def drop(self, name: str) -> None:
        """让指定账户的连接断开"""
        self._links[name].set()


@pytest.fixture
def fast_backoff(monkeypatch):
    """缩小重连参数，使重连在毫秒级完成"""
    monkeypatch.setattr(adapter_patterns, "ACCOUNT_ADAPTER_RECONNECT_BASE_SECS", 0.01)
    monkeypatch.setattr(adapter_patterns, "ACCOUNT_ADAPTER_RECONNECT_MAX_SECS", 0.05)
    monkeypatch.setattr(adapter_patterns, "ACCOUNT_ADAPTER_STABLE_SECS", 0.2)


async def _until(predicate, timeout=3.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        assert asyncio.get_running_loop().time() < deadline, "条件在超时内未成立"
        await asyncio.sleep(0.01)


class TestAccountAdapterBase:
    async def test_one_task_per_enabled_account_and_self_filled(self, fast_backoff):
        """每个启用账户各建连一次并保持在线；事件缺失的 self 由基类按账户补全"""
        adapter = _FakeAdapter()
        await adapter.start()
        await _until(lambda: len(adapter._links) == 2)
        try:
            await adapter._account_tasks["bot1"]["handle"].emit(
                {"type": "message", "detail_type": "group", "user_id": "u1"}
            )
        finally:
            await adapter.shutdown()
        assert sorted(adapter.opens) == ["bot1", "bot2"]
        assert adapter.events[0]["self"] == {
            "platform": "fakeacct",
            "user_id": "uid-bot1",
            "account_id": "bot1",
        }
        assert adapter.events[0]["platform"] == "fakeacct"

    async def test_existing_self_keys_are_kept(self, fast_backoff):
        """事件自带的 self 内容不被覆盖，只补缺失的键"""
        adapter = _FakeAdapter()
        await adapter.start()
        await _until(lambda: len(adapter._links) == 2)
        try:
            await adapter._account_tasks["bot1"]["handle"].emit(
                {"type": "message", "self": {"user_id": "explicit"}}
            )
        finally:
            await adapter.shutdown()
        assert adapter.events[0]["self"] == {
            "platform": "fakeacct",
            "user_id": "explicit",
            "account_id": "bot1",
        }

    async def test_platform_is_authoritative(self, fast_backoff):
        """事件的 platform 与 self.platform 取适配器注册的平台名，覆盖转换器填写的值"""
        adapter = _FakeAdapter()
        await adapter.start()
        await _until(lambda: len(adapter._links) == 2)
        try:
            await adapter._account_tasks["bot1"]["handle"].emit(
                {"type": "message", "platform": "wrong_name", "self": {"platform": "wrong_name"}}
            )
        finally:
            await adapter.shutdown()
        assert adapter.events[0]["platform"] == "fakeacct"
        assert adapter.events[0]["self"]["platform"] == "fakeacct"

    async def test_reconnects_after_drop(self, fast_backoff):
        """连接断开后基类重新建连，账户回到在线"""
        adapter = _FakeAdapter()
        await adapter.start()
        await _until(lambda: len(adapter._links) == 2)
        try:
            adapter.drop("bot1")
            await _until(lambda: adapter.opens.count("bot1") == 2)
            await _until(lambda: adapter.account_states()["bot1"] == ACCOUNT_ONLINE)
        finally:
            await adapter.shutdown()
        assert "bot1" in adapter.closes
        kinds = [kind for kind, bot in adapter.meta if bot == "uid-bot1"]
        assert kinds[:3] == ["connect", "disconnect", "connect"]

    async def test_open_failure_does_not_report_disconnect(self, fast_backoff):
        """open_account 失败不上报下线；成功后断开才上报"""
        adapter = _FakeAdapter(open_fails=1)
        await adapter.start()
        try:
            await _until(lambda: "bot1" in adapter._links)
            await _until(lambda: adapter.account_states()["bot1"] == ACCOUNT_ONLINE)
            assert [kind for kind, bot in adapter.meta if bot == "uid-bot1"] == ["connect"]
            adapter.drop("bot1")
            await _until(lambda: any(kind == "disconnect" for kind, _ in adapter.meta))
        finally:
            await adapter.shutdown()
        assert ("disconnect", "uid-bot1") in adapter.meta

    async def test_not_ready_account_skipped(self, fast_backoff):
        """account_ready 返回 False 的账户不建连，状态为 failed"""
        adapter = _FakeAdapter(ready=lambda acc: acc.name != "bot2")
        await adapter.start()
        await _until(lambda: len(adapter._links) == 1)
        await adapter.shutdown()
        assert "bot2" not in adapter.opens
        assert adapter.account_states()["bot2"] == ACCOUNT_FAILED

    async def test_shutdown_reports_offline_once_per_account(self, fast_backoff):
        """在线账户关闭时各上报一次下线，状态为 offline，任务全部结束"""
        adapter = _FakeAdapter()
        await adapter.start()
        await _until(lambda: len(adapter._links) == 2)
        await adapter.shutdown()
        offline = sorted(bot for kind, bot in adapter.meta if kind == "disconnect")
        assert offline == ["uid-bot1", "uid-bot2"]
        states = adapter.account_states()
        assert states["bot1"] == ACCOUNT_OFFLINE and states["bot2"] == ACCOUNT_OFFLINE
        assert all(entry["task"].done() for entry in adapter._account_tasks.values())

    async def test_shutdown_during_reconnect_wait_still_reports_offline(self, fast_backoff):
        """取消落在退避等待期间时，账户同样上报下线并置为 offline"""
        adapter = _FakeAdapter()
        await adapter.start()
        await _until(lambda: len(adapter._links) == 2)
        adapter.drop("bot1")
        await _until(lambda: adapter.account_states()["bot1"] == ACCOUNT_RECONNECTING)
        await adapter.shutdown()
        assert adapter.account_states()["bot1"] == ACCOUNT_OFFLINE
        kinds = [kind for kind, bot in adapter.meta if bot == "uid-bot1"]
        assert kinds[-1] == "disconnect"

    async def test_state_transitions(self, fast_backoff):
        """状态流转：connecting → online → reconnecting → online → offline"""
        adapter = _FakeAdapter()
        seen: list[str] = []
        original = adapter._set_account_state

        def spy(name, state):
            if name == "bot1":
                seen.append(state)
            original(name, state)

        adapter._set_account_state = spy
        await adapter.start()
        try:
            await _until(lambda: "bot1" in adapter._links)
            adapter.drop("bot1")
            await _until(lambda: seen.count(ACCOUNT_ONLINE) >= 2)
            await _until(lambda: "bot1" in adapter._links)
        finally:
            await adapter.shutdown()
        assert seen[0] == ACCOUNT_CONNECTING
        assert seen[1] == ACCOUNT_ONLINE
        assert ACCOUNT_RECONNECTING in seen
        assert seen[-1] == ACCOUNT_OFFLINE
