"""
入站 Bot 身份口径与出站账户口径边界单元测试

入站面（作用域绑定 / 身份准入 / 自消息忽略 / 命令治理键 / 会话检查点 /
记录归因）以 ``self.user_id``（平台 Bot 用户 ID）为 Bot 标识，``account_id``
仅在 ``user_id`` 缺失时代位；出站路由面（``Using`` / ``get_file`` /
``current_event_account``）保持 ``account_id`` 优先。

覆盖 QQBot / Telegram / Bilibili / Allons 式事件（``user_id`` + ``account_id``
并存）与单 ``user_id`` / 单 ``account_id`` / 缺失三态。
离线运行：桩适配器 + 内存作用域管理器，不发网络请求、不读凭据。
"""

import asyncio
import importlib
import logging
import time
import uuid
from unittest.mock import patch

import pytest

from ErisPulse.Core.Bases.adapter import BaseAdapter
from ErisPulse.Core.Event.conversation import Conversation
from ErisPulse.Core.Event.governance import cooldown_scope_key
from ErisPulse.Core.Event.wrapper import Event
from ErisPulse.Core.scope import ScopeManager

# importlib.import_module 返回真实子模块（Core.scope 包属性被单例遮蔽）
scope_module = importlib.import_module("ErisPulse.Core.scope")
config_module = importlib.import_module("ErisPulse.Core.config")

PLATFORM = "onebot11"
BOT_USER_ID = "10001"
ACCOUNT_NAME = "main"


async def wait_until(predicate, timeout: float = 5.0, interval: float = 0.01) -> bool:
    """有界等待异步条件成立"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return predicate()


def _self_info(user_id: str = BOT_USER_ID, account_id: str = ACCOUNT_NAME) -> dict:
    info: dict = {"platform": PLATFORM}
    if user_id:
        info["user_id"] = user_id
    if account_id:
        info["account_id"] = account_id
    return info


def _event_data(
    *,
    user_id: str = BOT_USER_ID,
    account_id: str = ACCOUNT_NAME,
    sender: str = "alice",
    group_id: str = "g1",
    text: str = "hi",
) -> dict:
    data = {
        "id": uuid.uuid4().hex,
        "time": 1712345678,
        "type": "message",
        "detail_type": "group" if group_id else "private",
        "platform": PLATFORM,
        "self": _self_info(user_id, account_id),
        "user_id": sender,
        "message": [{"type": "text", "data": {"text": text}}],
        "alt_message": text,
    }
    if group_id:
        data["group_id"] = group_id
    return data


def _event(**kwargs) -> Event:
    return Event(_event_data(**kwargs))


def _mgr(**sections) -> ScopeManager:
    mgr = ScopeManager()
    base = {
        "platforms": {},
        "bots": {},
        "sessions": {},
        "identity": {"adapters": {}, "bots": {}, "sessions": {}, "users": {}},
        "handlers": {},
        "actions": {},
    }
    base.update(sections)
    mgr._data = base
    mgr._default_allow = True
    mgr._invalidate_cache()
    return mgr


@pytest.fixture(autouse=True)
def clean_runtime_state():
    """清理处理器 / 适配器 Bot 注册 / 去重表，避免分发用例互相污染"""
    from ErisPulse.Core.adapter import adapter
    from ErisPulse.Core.Event import _clear_all_handlers

    def _reset():
        _clear_all_handlers()
        adapter._onebot_handlers.clear()
        adapter._raw_handlers.clear()
        adapter._onebot_middlewares.clear()
        adapter._bots.clear()
        adapter._seen_event_ids.clear()

    _reset()
    yield
    _reset()


class _StubAdapter(BaseAdapter):
    """离线桩适配器：CallApi 固定 10002（只用于挂载 Api 替身）"""

    _platform = PLATFORM

    async def call_api(self, endpoint: str, **params):
        return self.make_error(retcode=10002, message="unsupported")

    async def start(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass


class _RecordingApi:
    """记录 Using 账户的 Api 替身"""

    def __init__(self) -> None:
        self.using: list[str] = []

    def Using(self, account_id):
        self.using.append(str(account_id))
        return self

    async def get_file(self, file_id: str, type: str):
        return {"status": "ok", "data": {"url": "https://files.example/x.bin"}}


# ==================== 口径助手三态矩阵 ====================


class TestIdentityHelpers:
    """scope 事件提取助手与 Event 方法的口径边界"""

    def test_bot_id_from_event_prefers_user_id(self):
        """入站 Bot 口径：user_id 优先，account_id 仅缺失时代位"""
        mgr = _mgr()
        assert mgr.bot_id_from_event({"self": {"user_id": "u1", "account_id": "a1"}}) == "u1"
        assert mgr.bot_id_from_event({"self": {"user_id": "u1"}}) == "u1"
        assert mgr.bot_id_from_event({"self": {"account_id": "a1"}}) == "a1"
        assert mgr.bot_id_from_event({}) == ""
        assert mgr.bot_id_from_event({"self": {}}) == ""

    def test_account_id_from_event_prefers_account_id(self):
        """出站账户口径：account_id 优先，user_id 兜底（与入站口径镜像）"""
        mgr = _mgr()
        assert mgr.account_id_from_event({"self": {"user_id": "u1", "account_id": "a1"}}) == "a1"
        assert mgr.account_id_from_event({"self": {"account_id": "a1"}}) == "a1"
        assert mgr.account_id_from_event({"self": {"user_id": "u1"}}) == "u1"
        assert mgr.account_id_from_event({}) == ""
        assert mgr.account_id_from_event({"self": {}}) == ""

    def test_event_self_bot_id_and_account_id_matrix(self):
        """Event 双方法三态：bot_id = user_id 优先，account_id = account_id 优先"""
        both = _event()
        assert both.get_self_bot_id() == BOT_USER_ID
        assert both.get_self_account_id() == ACCOUNT_NAME

        user_only = _event(account_id="")
        assert user_only.get_self_bot_id() == BOT_USER_ID
        assert user_only.get_self_account_id() == BOT_USER_ID

        account_only = _event(user_id="")
        assert account_only.get_self_bot_id() == ACCOUNT_NAME
        assert account_only.get_self_account_id() == ACCOUNT_NAME

        missing = Event({"self": {}, "user_id": "alice"})
        assert missing.get_self_bot_id() == ""
        assert missing.get_self_account_id() == ""


# ==================== 入站授权判定 ====================


class TestIdentityGate:
    """Bot 级作用域 / 身份绑定按 user_id 命中"""

    def test_identity_bot_binding_keyed_by_user_id(self):
        """identity.bots 绑定按 self.user_id 命中，账户名不作为入站 Bot 键"""
        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {PLATFORM: {BOT_USER_ID: {"deny": True}}},
                "sessions": {},
                "users": {},
            }
        )
        data = _event_data()
        bot_id = mgr.bot_id_from_event(data)
        assert bot_id == BOT_USER_ID
        assert mgr.is_identity_allowed(PLATFORM, bot_id, "g1", "alice") is False
        assert mgr.is_identity_allowed(PLATFORM, ACCOUNT_NAME, "g1", "alice") is True

    def test_module_bot_binding_keyed_by_user_id(self):
        """scope.bots 模块绑定按 self.user_id 命中"""
        mgr = _mgr(bots={PLATFORM: {BOT_USER_ID: {"modules": ["ModuleA"], "blocked": []}}})
        bot_id = mgr.bot_id_from_event(_event_data())
        assert mgr.is_allowed(PLATFORM, bot_id, "ModuleA") is True
        assert mgr.is_allowed(PLATFORM, bot_id, "ModuleB") is False

    def test_dashboard_style_write_matches_event_bot_id(self):
        """管理面按 user_id 写绑定（set_module / set_identity）与事件提取键一致"""
        mgr = _mgr()
        mgr.set_module(PLATFORM, bot_id=BOT_USER_ID, modules=["ModuleA"], persist=False)
        mgr.set_identity(PLATFORM, bot_id=BOT_USER_ID, deny=True, persist=False)

        data = _event_data()
        bot_id = mgr.bot_id_from_event(data)
        assert mgr.is_allowed(PLATFORM, bot_id, "ModuleA") is True
        assert mgr.is_allowed(PLATFORM, bot_id, "ModuleB") is False
        assert mgr.is_identity_allowed(PLATFORM, bot_id, "g1", "alice") is False

    def test_account_only_event_falls_back_to_account_id(self):
        """仅填 account_id 的动态账户事件回退账户名（占位口径）"""
        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {PLATFORM: {ACCOUNT_NAME: {"deny": True}}},
                "sessions": {},
                "users": {},
            }
        )
        bot_id = mgr.bot_id_from_event(_event_data(user_id=""))
        assert bot_id == ACCOUNT_NAME
        assert mgr.is_identity_allowed(PLATFORM, bot_id, "g1", "alice") is False

    @pytest.mark.asyncio
    async def test_emit_drops_bot_level_deny_when_ids_differ(self):
        """分发入口：Bot 级 deny 在 user_id != account_id 时生效（此前被绕过）"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_owner

        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {PLATFORM: {BOT_USER_ID: {"deny": True}}},
                "sessions": {},
                "users": {},
            }
        )
        received: list[str] = []
        with patch.object(scope_module, "scope", mgr):
            token = current_owner.set("ModuleA")
            try:

                @message.on_message()
                async def handler(event):
                    received.append(str(event.get("self", {}).get("account_id") or ""))

            finally:
                current_owner.reset(token)

            await adapter.emit(_event_data())
            await asyncio.sleep(0.05)
            assert "main" not in received
            await adapter.emit(_event_data(user_id="20002", account_id="alt"))
            assert await wait_until(lambda: "alt" in received)

        # 被拒绝的 Bot 事件完全不入处理器；未绑定的 Bot 事件照常分发
        assert "main" not in received
        assert "alt" in received

    @pytest.mark.asyncio
    async def test_emit_bot_module_binding_uses_user_id(self):
        """分发入口：Bot 级模块绑定按 user_id 过滤处理器"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_owner

        mgr = _mgr(bots={PLATFORM: {BOT_USER_ID: {"modules": ["ModuleA"], "blocked": []}}})
        received: list[str] = []
        with patch.object(scope_module, "scope", mgr):
            for owner, tag in (("ModuleA", "A"), ("ModuleB", "B")):
                token = current_owner.set(owner)
                try:

                    @message.on_message()
                    async def handler(event, _tag=tag):
                        received.append(_tag)

                finally:
                    current_owner.reset(token)

            await adapter.emit(_event_data())
            assert await wait_until(lambda: "A" in received)
            await adapter.emit(_event_data(user_id="20002"))
            assert await wait_until(
                lambda: received.count("A") == 2 and "B" in received
            )

        # 首个事件仅 ModuleA 可见；未绑定 Bot 的第二个事件两者可见
        assert received.count("A") == 2
        assert received.count("B") == 1


# ==================== 自消息忽略 ====================


class TestIgnoreSelf:
    """ignore_self 比较基准为 self.user_id"""

    @pytest.mark.asyncio
    async def test_ignore_self_compares_user_id(self):
        """机器人自身消息（user_id == self.user_id）被忽略，account_id 不参与比较"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_owner

        mgr = _mgr()
        received: list[str] = []
        with (
            patch.object(scope_module, "scope", mgr),
            patch(
                "ErisPulse.Core.Event.base.get_event_config",
                return_value={"message": {"ignore_self": True}},
            ),
        ):
            token = current_owner.set("ModuleA")
            try:

                @message.on_message()
                async def handler(event):
                    received.append(str(event.get("user_id")))

            finally:
                current_owner.reset(token)

            await adapter.emit(_event_data(sender=BOT_USER_ID))
            await adapter.emit(_event_data(sender="alice"))
            assert await wait_until(lambda: "alice" in received)

        assert received == ["alice"]

    @pytest.mark.asyncio
    async def test_ignore_self_disabled_keeps_self_message(self):
        """ignore_self 关闭时自消息照常分发"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_owner

        mgr = _mgr()
        received: list[str] = []
        with (
            patch.object(scope_module, "scope", mgr),
            patch(
                "ErisPulse.Core.Event.base.get_event_config",
                return_value={"message": {"ignore_self": False}},
            ),
        ):
            token = current_owner.set("ModuleA")
            try:

                @message.on_message()
                async def handler(event):
                    received.append(str(event.get("user_id")))

            finally:
                current_owner.reset(token)

            await adapter.emit(_event_data(sender=BOT_USER_ID))
            assert await wait_until(lambda: BOT_USER_ID in received)

        assert received == [BOT_USER_ID]


# ==================== 命令治理 / 检查点 / 记录键 ====================


class TestGovernanceAndRecordKeys:
    """命令治理键 / 会话检查点 / 记录归因按入站 Bot 口径"""

    def test_cooldown_scope_key_uses_user_id(self):
        """冷却 / 限流 / 配额作用域键的 Bot 维度取 self.user_id"""
        event = _event()
        assert cooldown_scope_key("user", event) == f"{PLATFORM}:{BOT_USER_ID}:alice"
        assert cooldown_scope_key("session", event) == f"{PLATFORM}:{BOT_USER_ID}:g1"
        assert cooldown_scope_key("global", event) == "global"

    def test_cooldown_scope_key_user_only_matches_both(self):
        """仅 user_id 与双键事件生成同一治理键（三态一致性）"""
        both = _event()
        user_only = _event(account_id="")
        assert cooldown_scope_key("user", both) == cooldown_scope_key("user", user_only)

    def test_conversation_checkpoint_key_uses_user_id(self):
        """会话检查点键的 Bot 维度取 self.user_id"""
        assert Conversation._checkpoint_key(_event()) == (
            f"conversation:{PLATFORM}:{BOT_USER_ID}:alice:g1"
        )
        assert Conversation._checkpoint_key(_event(account_id="")) == (
            f"conversation:{PLATFORM}:{BOT_USER_ID}:alice:g1"
        )
        assert Conversation._checkpoint_key(_event(user_id="")) == (
            f"conversation:{PLATFORM}:{ACCOUNT_NAME}:alice:g1"
        )

    @pytest.mark.asyncio
    async def test_transcript_meta_self_id_uses_user_id(self):
        """收件箱入站归因 meta.self_id 取 self.user_id"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.transcript import transcript

        mgr = _mgr()
        calls: list[dict] = []

        def fake_append(session, role, text, **kwargs):
            calls.append({"role": role, "meta": kwargs.get("meta")})
            return True

        with (
            patch.object(scope_module, "scope", mgr),
            patch.object(transcript, "append", side_effect=fake_append),
        ):
            await adapter.emit(_event_data(text="hello"))
            assert await wait_until(lambda: bool(calls))

        assert calls[0]["role"] == "user"
        assert calls[0]["meta"]["self_id"] == BOT_USER_ID

    @pytest.mark.asyncio
    async def test_bot_registry_keyed_by_user_id(self):
        """Bot 注册（连接记录 bot_id 来源）按 self.user_id 建键"""
        from ErisPulse.Core.adapter import adapter

        mgr = _mgr()
        with patch.object(scope_module, "scope", mgr):
            await adapter.emit(
                {
                    "id": uuid.uuid4().hex,
                    "time": 1712345678,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": PLATFORM,
                    "self": _self_info(),
                }
            )

        assert BOT_USER_ID in adapter._bots.get(PLATFORM, {})
        assert ACCOUNT_NAME not in adapter._bots.get(PLATFORM, {})


# ==================== 出站路由面（保持 account_id 优先） ====================


class TestOutboundAccountIdentity:
    """出站账户口径锁定：账户绑定保持 account_id 优先"""

    @pytest.mark.asyncio
    @pytest.mark.skipif(
        not hasattr(Event, "_call_adapter_get_file"),
        reason="2.12 无文件路由内部面（2.13 引入）",
    )
    async def test_get_file_routes_with_account_id(self):
        """事件附件解析的 get_file 路由用 account_id（账户名）绑定"""
        from ErisPulse.Core.adapter import adapter

        stub = _StubAdapter()
        api = _RecordingApi()
        adapter._adapters[PLATFORM] = stub
        try:
            with patch.object(stub, "Api", api):
                data = await _event()._call_adapter_get_file("file-1", "url")
        finally:
            adapter._adapters.pop(PLATFORM, None)

        assert api.using == [ACCOUNT_NAME]
        assert data["url"] == "https://files.example/x.bin"

    @pytest.mark.asyncio
    async def test_current_event_account_uses_account_id(self):
        """current_event_account 兜底账户取 account_id（出站 Send/Api 绑定）"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_event_account, current_owner

        mgr = _mgr()
        seen: list[str] = []
        with patch.object(scope_module, "scope", mgr):
            token = current_owner.set("ModuleA")
            try:

                @message.on_message()
                async def handler(event):
                    seen.append(current_event_account.get())

            finally:
                current_owner.reset(token)

            await adapter.emit(_event_data())
            assert await wait_until(lambda: bool(seen))

        assert seen == [ACCOUNT_NAME]


# ==================== Bot 键别名过渡（旧账户名绑定） ====================


def _warn_hits(caplog, needle: str) -> list[str]:
    """抽取含指定子串的告警文案"""
    return [m for m in (r.getMessage() for r in caplog.records) if needle in m]


class TestBotAliasFallback:
    """旧口径账户名绑定（Bot 级键）在双口径事件上仍生效，且只告警一次"""

    def test_bot_id_alias_from_event(self):
        """别名助手：account_id 与入站 Bot 口径不同时返回账户名，其余三态为空"""
        mgr = _mgr()
        assert mgr.bot_id_alias_from_event({"self": {"user_id": "u1", "account_id": "a1"}}) == "a1"
        assert mgr.bot_id_alias_from_event({"self": {"user_id": "u1"}}) == ""
        assert mgr.bot_id_alias_from_event({"self": {"account_id": "a1"}}) == ""
        assert mgr.bot_id_alias_from_event({}) == ""

    def test_account_key_deny_effective_with_single_warning(self, caplog):
        """旧 account 键 deny 在双口径事件上生效；每 (platform, alias) 只告警一次"""
        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {PLATFORM: {ACCOUNT_NAME: {"deny": True}}},
                "sessions": {},
                "users": {},
            }
        )
        with caplog.at_level(logging.WARNING, logger="ErisPulse.Core.scope"):
            assert (
                mgr.is_identity_allowed(
                    PLATFORM, BOT_USER_ID, "g1", "alice", bot_id_alias=ACCOUNT_NAME
                )
                is False
            )
            assert (
                mgr.is_identity_allowed(
                    PLATFORM, BOT_USER_ID, "g2", "bob", bot_id_alias=ACCOUNT_NAME
                )
                is False
            )

        hits = _warn_hits(caplog, ACCOUNT_NAME)
        assert len(hits) == 1, hits
        assert BOT_USER_ID in hits[0]

    def test_user_id_key_wins_over_alias(self, caplog):
        """主键（user_id）命中时不再回退别名：allow 覆盖同批账户名的 deny"""
        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {
                    PLATFORM: {
                        BOT_USER_ID: {"allow": True},
                        ACCOUNT_NAME: {"deny": True},
                    }
                },
                "sessions": {},
                "users": {},
            }
        )
        with caplog.at_level(logging.WARNING, logger="ErisPulse.Core.scope"):
            assert (
                mgr.is_identity_allowed(
                    PLATFORM, BOT_USER_ID, "g1", "alice", bot_id_alias=ACCOUNT_NAME
                )
                is True
            )

        assert _warn_hits(caplog, ACCOUNT_NAME) == []

    def test_alias_glob_effective(self):
        """别名按 glob 键命中（旧规则常以账户名前缀批量书写）"""
        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {PLATFORM: {"mai*": {"deny": True}}},
                "sessions": {},
                "users": {},
            }
        )
        assert (
            mgr.is_identity_allowed(
                PLATFORM, BOT_USER_ID, "g1", "alice", bot_id_alias=ACCOUNT_NAME
            )
            is False
        )
        assert mgr.is_identity_allowed(PLATFORM, BOT_USER_ID, "g1", "alice") is True

    def test_module_binding_via_alias(self):
        """模块维度 Bot 级绑定经别名命中"""
        mgr = _mgr(bots={PLATFORM: {ACCOUNT_NAME: {"modules": ["ModuleA"], "blocked": []}}})
        assert mgr.is_allowed(PLATFORM, BOT_USER_ID, "ModuleA", bot_id_alias=ACCOUNT_NAME) is True
        assert mgr.is_allowed(PLATFORM, BOT_USER_ID, "ModuleB", bot_id_alias=ACCOUNT_NAME) is False

    def test_module_cache_key_includes_alias(self):
        """同一 (platform, bot, module) 带别名与不带别名不共享缓存结果"""
        mgr = _mgr(bots={PLATFORM: {ACCOUNT_NAME: {"modules": ["ModuleB"], "blocked": []}}})
        assert mgr.is_allowed(PLATFORM, BOT_USER_ID, "ModuleA") is True
        assert mgr.is_allowed(PLATFORM, BOT_USER_ID, "ModuleA", bot_id_alias=ACCOUNT_NAME) is False
        assert mgr.is_allowed(PLATFORM, BOT_USER_ID, "ModuleA") is True

    def test_identity_cache_key_includes_alias(self):
        """同一 (platform, bot, session, user) 带别名与不带别名不共享缓存结果"""
        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {PLATFORM: {ACCOUNT_NAME: {"deny": True}}},
                "sessions": {},
                "users": {},
            }
        )
        assert mgr.is_identity_allowed(PLATFORM, BOT_USER_ID, "g1", "alice") is True
        assert (
            mgr.is_identity_allowed(
                PLATFORM, BOT_USER_ID, "g1", "alice", bot_id_alias=ACCOUNT_NAME
            )
            is False
        )
        assert mgr.is_identity_allowed(PLATFORM, BOT_USER_ID, "g1", "alice") is True

    def test_alias_equal_to_primary_is_noop(self, caplog):
        """别名与主键相同时不回退也不告警（单账户事件）"""
        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {PLATFORM: {ACCOUNT_NAME: {"deny": True}}},
                "sessions": {},
                "users": {},
            }
        )
        with caplog.at_level(logging.WARNING, logger="ErisPulse.Core.scope"):
            assert (
                mgr.is_identity_allowed(
                    PLATFORM, ACCOUNT_NAME, "g1", "alice", bot_id_alias=ACCOUNT_NAME
                )
                is False
            )

        assert _warn_hits(caplog, ACCOUNT_NAME) == []

    @pytest.mark.asyncio
    async def test_emit_honors_legacy_account_deny(self):
        """分发入口：旧 account 键 Bot 级 deny 仍丢弃事件"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_owner

        mgr = _mgr(
            identity={
                "adapters": {},
                "bots": {PLATFORM: {ACCOUNT_NAME: {"deny": True}}},
                "sessions": {},
                "users": {},
            }
        )
        received: list[str] = []
        with patch.object(scope_module, "scope", mgr):
            token = current_owner.set("ModuleA")
            try:

                @message.on_message()
                async def handler(event):
                    received.append(str(event.get("user_id")))

            finally:
                current_owner.reset(token)

            await adapter.emit(_event_data())
            await asyncio.sleep(0.05)
            assert received == []
            await adapter.emit(_event_data(user_id="20002", account_id="alt"))
            assert await wait_until(lambda: "alice" in received)

    @pytest.mark.asyncio
    async def test_emit_honors_legacy_account_module_binding(self):
        """分发入口：旧 account 键 Bot 级模块绑定仍过滤处理器"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_owner

        mgr = _mgr(bots={PLATFORM: {ACCOUNT_NAME: {"modules": ["ModuleA"], "blocked": []}}})
        received: list[str] = []
        with patch.object(scope_module, "scope", mgr):
            for owner, tag in (("ModuleA", "A"), ("ModuleB", "B")):
                token = current_owner.set(owner)
                try:

                    @message.on_message()
                    async def handler(event, _tag=tag):
                        received.append(_tag)

                finally:
                    current_owner.reset(token)

            await adapter.emit(_event_data())
            assert await wait_until(lambda: "A" in received)
            await asyncio.sleep(0.05)

        assert received == ["A"]

    @pytest.mark.asyncio
    async def test_command_gate_honors_legacy_account_binding(self, _clean_event_command_state):
        """命令分发闸口：旧 account 键 Bot 级模块绑定同样阻断命令"""
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import command
        from ErisPulse.runtime.context import current_owner

        executed: list[str] = []
        token = current_owner.set("ModuleA")
        try:

            @command("gamma")
            async def gamma(event):
                executed.append(str(event.get("user_id")))

        finally:
            current_owner.reset(token)

        mgr = _mgr(bots={PLATFORM: {ACCOUNT_NAME: {"modules": ["Other"], "blocked": []}}})
        with patch.object(scope_module, "scope", mgr):
            await adapter.emit(_event_data(text="/gamma"))
            await asyncio.sleep(0.05)
            assert executed == []
            await adapter.emit(_event_data(user_id="20002", account_id="alt", text="/gamma"))
            assert await wait_until(lambda: "alice" in executed)


# ==================== 命令 ACL（按事件发送者 user_id 判定） ====================


class TestCommandAclFace:
    """命令 ACL 仍以事件发送者 user_id 为键，不受 Bot 口径切换影响"""

    @pytest.mark.asyncio
    async def test_acl_deny_keyed_by_sender_user_id(self, _clean_event_command_state):
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import command
        from ErisPulse.Core.Event import overrides as overrides_mod
        from ErisPulse.runtime.context import current_owner

        executed: list[str] = []
        token = current_owner.set("ModuleA")
        try:

            @command("beta")
            async def beta(event):
                executed.append(str(event.get("user_id")))

        finally:
            current_owner.reset(token)

        mgr = _mgr()
        with (
            patch.object(scope_module, "scope", mgr),
            patch("ErisPulse.Core.Event.overrides.set_erispulse_section"),
            patch.object(config_module.config, "getConfig", return_value="/"),
        ):
            overrides_mod.acl.set("beta", deny=[f"{PLATFORM}:alice"])
            await adapter.emit(_event_data(sender="alice", text="/beta"))
            await adapter.emit(_event_data(sender="bob", text="/beta"))
            assert await wait_until(lambda: "bob" in executed)

        assert executed == ["bob"]
