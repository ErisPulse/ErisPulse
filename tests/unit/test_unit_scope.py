"""
模块作用域系统单元测试

测试 ScopeManager 的绑定解析、is_allowed 判断、运行时增删，
以及事件处理器 / 命令分发链路上的作用域过滤。
"""

import asyncio
import importlib
import time
from unittest.mock import patch

import pytest

from ErisPulse.Core.scope import ScopeManager

# importlib.import_module 返回真实子模块（Core.scope / Core.config 包属性被单例遮蔽）
scope_module = importlib.import_module("ErisPulse.Core.scope")
config_module = importlib.import_module("ErisPulse.Core.config")


async def wait_until(predicate, timeout: float = 5.0, interval: float = 0.01) -> bool:
    """
    有界等待异步条件成立（替代固定 sleep——CI 高负载下 50ms 不足以完成
    含存储同步桥接的分发链路，会产生偶发失败）
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return predicate()


@pytest.fixture(scope="module")
def _scope_config_snapshot():
    """整个文件开始前备份一次 config.toml 原始内容（persist=True 用例会写入全局配置文件）"""
    from pathlib import Path

    path = Path("config/config.toml")
    return path, path.read_bytes() if path.exists() else None


@pytest.fixture(autouse=True)
def _isolate_scope_config(_scope_config_snapshot):
    """每个用例结束后直接还原 config.toml 并触发重读，防止 persist 写入在用例间互相污染
    （不走 set_erispulse_section 恢复——其延迟刷盘与测试写入的脏队列交叠，恢复不可靠）"""
    from ErisPulse.Core import config as _config_pkg
    from ErisPulse.Core.config import config as _config

    path, content = _scope_config_snapshot
    yield
    # 丢弃未刷盘的脏写入，避免还原后被定时刷盘再次覆盖
    try:
        with _config._lock:
            _config._dirty_keys.clear()
    except Exception:
        pass
    if content is None:
        path.unlink(missing_ok=True)
    else:
        path.write_bytes(content)
    # 触发配置管理器重读文件，内存态与磁盘同步
    try:
        _config_pkg.config.reload()
    except Exception:
        pass


class TestScopeManager:
    """ScopeManager 核心功能测试"""

    @staticmethod
    def _make_mgr(bindings: dict) -> ScopeManager:
        mgr = ScopeManager()
        mgr._data = {**mgr._data, **bindings}
        mgr._invalidate_cache()
        return mgr

    def test_default_allow_all(self):
        """无绑定（默认）时所有模块允许"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}})
        assert mgr.is_allowed("onebot11", "123", "Chat") is True
        assert mgr.is_allowed("onebot11", None, "Chat") is True

    def test_empty_module_name_allowed(self):
        """模块名为空（框架层资源）始终放行"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}})
        assert mgr.is_allowed("onebot11", "123", None) is True
        assert mgr.is_allowed("onebot11", "123", "") is True

    def test_bot_allowlist(self):
        """Bot 级白名单：仅列出的模块允许"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {"onebot11": {"123456": {"modules": ["Chat"], "blocked": []}}},
            }
        )
        assert mgr.is_allowed("onebot11", "123456", "Chat") is True
        assert mgr.is_allowed("onebot11", "123456", "Translate") is False

    def test_bot_blocklist(self):
        """Bot 级黑名单：列出的模块禁用"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {"onebot11": {"123456": {"modules": [], "blocked": ["Danger"]}}},
            }
        )
        assert mgr.is_allowed("onebot11", "123456", "Danger") is False
        assert mgr.is_allowed("onebot11", "123456", "Chat") is True

    def test_platform_fallback(self):
        """平台级绑定作用于该平台所有 Bot"""
        mgr = self._make_mgr(
            {
                "platforms": {"onebot11": {"modules": ["Chat"], "blocked": ["Danger"]}},
                "bots": {},
            }
        )
        assert mgr.is_allowed("onebot11", "100", "Chat") is True
        assert mgr.is_allowed("onebot11", "100", "Danger") is False
        assert mgr.is_allowed("onebot11", "200", "Translate") is False
        # 其它平台不受影响
        assert mgr.is_allowed("telegram", "100", "Translate") is True

    def test_bot_overrides_platform(self):
        """Bot 级绑定覆盖平台级绑定"""
        mgr = self._make_mgr(
            {
                "platforms": {"onebot11": {"modules": ["Chat"], "blocked": []}},
                "bots": {"onebot11": {"123456": {"modules": [], "blocked": ["Chat"]}}},
            }
        )
        # Bot 级黑名单 Chat → 即使平台级白名单包含 Chat 也被拒绝
        assert mgr.is_allowed("onebot11", "123456", "Chat") is False
        # 其它 Bot 仍遵循平台级绑定
        assert mgr.is_allowed("onebot11", "999", "Chat") is True

    def test_get_effective_binding(self):
        """get() 返回生效绑定（原始配置形态）"""
        mgr = self._make_mgr(
            {
                "platforms": {"onebot11": {"modules": ["Chat"], "blocked": []}},
                "bots": {"onebot11": {"123456": {"modules": ["Chat"], "blocked": []}}},
            }
        )
        assert mgr.get("bots.onebot11.123456") == {"modules": ["Chat"], "blocked": []}
        assert mgr.get("platforms.onebot11") == {"modules": ["Chat"], "blocked": []}
        assert mgr.get("platforms.telegram") is None

    def test_bind_runtime(self):
        """bind(persist=False) 仅运行时生效"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}})
        mgr.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []}, persist=False)
        assert mgr.is_allowed("onebot11", "123456", "Chat") is True
        assert mgr.is_allowed("onebot11", "123456", "Translate") is False

    def test_bind_platform_runtime(self):
        """bind 平台级（bot_id=None）运行时生效"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}})
        mgr.set("platforms.onebot11", {"blocked": ["Danger"]}, persist=False)
        assert mgr.is_allowed("onebot11", "111", "Danger") is False
        assert mgr.is_allowed("onebot11", "111", "Chat") is True

    def test_unbind_runtime(self):
        """unbind(persist=False) 移除绑定"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {"onebot11": {"123456": {"modules": ["Chat"], "blocked": []}}},
            }
        )
        assert mgr.delete("bots.onebot11.123456", persist=False) is True
        assert mgr.get("bots.onebot11.123456") is None
        assert mgr.is_allowed("onebot11", "123456", "Translate") is True
        # 再次移除返回 False
        assert mgr.delete("bots.onebot11.123456", persist=False) is False

    def test_bind_persist_writes_config(self):
        """bind(persist=True) 写入配置并同步内存态（不依赖配置回读）"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}})
        written = {}

        def fake_update(new_config):
            written.update(new_config)

        with patch.object(scope_module, "update_erispulse_config", side_effect=fake_update):
            mgr.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": ["Danger"]})
        assert written["scope"]["bots"]["onebot11"]["123456"] == {
            "modules": ["Chat"],
            "blocked": ["Danger"],
        }
        # 写入触发的 config.set 重载可能回读旧缓存，内存态必须已直接应用（快照重放）
        assert mgr.get("bots.onebot11.123456") == {
            "modules": ["Chat"],
            "blocked": ["Danger"],
        }

    def test_unbind_persist_writes_config(self):
        """unbind(persist=True) 整节替换写入以支持删除绑定"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {"onebot11": {"123456": {"modules": ["Chat"], "blocked": []}}},
            }
        )
        written = {}

        def fake_set(path, value):
            written[path] = value

        with patch.object(scope_module, "set_erispulse_section", side_effect=fake_set):
            assert mgr.delete("bots.onebot11.123456") is True
        assert written["scope.bots.onebot11"] == {}
        assert mgr.get("bots.onebot11.123456") is None

    def test_topology_and_clear(self):
        """list_bindings() 与 clear()"""
        mgr = self._make_mgr(
            {
                "platforms": {"onebot11": {"modules": ["Chat"], "blocked": []}},
                "bots": {"onebot11": {"123456": {"modules": [], "blocked": ["X"]}}},
            }
        )
        bindings = mgr.topology()
        assert bindings["platforms"]["onebot11"]["modules"] == ["Chat"]
        mgr.clear()
        assert mgr.topology() == {
            "platforms": {},
            "bots": {},
            "sessions": {},
            "identity": {"adapters": {}, "bots": {}, "sessions": {}, "users": {}},
            "actions": {},
        }

    def test_bot_id_from_event(self):
        """从事件提取入站 Bot 标识（user_id 优先，回退 account_id）"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}})
        assert mgr.bot_id_from_event({"self": {"account_id": "a1", "user_id": "u1"}}) == "u1"
        assert mgr.bot_id_from_event({"self": {"user_id": "u1"}}) == "u1"
        assert mgr.bot_id_from_event({"self": {"account_id": "a1"}}) == "a1"
        assert mgr.bot_id_from_event({}) == ""
        assert mgr.bot_id_from_event({"self": {}}) == ""

    def test_account_id_from_event(self):
        """从事件提取出站账户标识（account_id 优先，回退 user_id）"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}})
        assert mgr.account_id_from_event({"self": {"account_id": "a1", "user_id": "u1"}}) == "a1"
        assert mgr.account_id_from_event({"self": {"account_id": "a1"}}) == "a1"
        assert mgr.account_id_from_event({"self": {"user_id": "u1"}}) == "u1"
        assert mgr.account_id_from_event({}) == ""
        assert mgr.account_id_from_event({"self": {}}) == ""

    def test_config_hot_reload(self):
        """配置变更后绑定缓存重建"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}})
        with patch("ErisPulse.runtime.get_config", return_value={"platforms": {"x": {"modules": ["A"]}}, "bots": {}}):
            mgr._on_config_updated({})
        assert mgr.is_allowed("x", "any", "A") is True
        assert mgr.is_allowed("x", "any", "B") is False


def _make_msg(text, platform="onebot11", bot_id="bot_x", user_id="u1", group_id=None):
    data = {
        "id": f"id_{abs(hash(text))}",
        "time": 1712345678,
        "type": "message",
        "detail_type": "group" if group_id else "private",
        "platform": platform,
        "self": {"platform": platform, "user_id": bot_id},
        "user_id": user_id,
        "user_nickname": "User1",
        "message": [{"type": "text", "data": {"text": text}}],
        "alt_message": text,
    }
    if group_id:
        data["group_id"] = group_id
    return data


class TestScopeDispatch:
    """作用域在事件分发 / 命令分发链路中的过滤测试"""

    @pytest.fixture(autouse=True)
    def clean_handlers(self):
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import _clear_all_handlers

        _clear_all_handlers()
        adapter._onebot_handlers.clear()
        adapter._raw_handlers.clear()
        adapter._onebot_middlewares.clear()
        adapter._bots.clear()
        yield
        _clear_all_handlers()
        adapter._onebot_handlers.clear()
        adapter._raw_handlers.clear()
        adapter._onebot_middlewares.clear()
        adapter._bots.clear()

    @staticmethod
    def _scoped_mgr():
        mgr = ScopeManager()
        mgr._data = {
            "platforms": {},
            "bots": {"onebot11": {"bot_x": {"modules": ["ModuleB"], "blocked": []}}},
        }
        return mgr

    @pytest.mark.asyncio
    async def test_message_handler_filtered_by_scope(self):
        """被作用域禁用的模块，其消息处理器不触发"""
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_owner

        mgr = self._scoped_mgr()
        received = []

        with patch.object(scope_module, "scope", mgr):
            token = current_owner.set("ModuleA")
            try:

                @message.on_message()
                async def handler_a(event):
                    received.append("A")

            finally:
                current_owner.reset(token)

            token = current_owner.set("ModuleB")
            try:

                @message.on_message()
                async def handler_b(event):
                    received.append("B")

            finally:
                current_owner.reset(token)

            from ErisPulse.Core.adapter import adapter

            await adapter.emit(_make_msg("hi"))
            await asyncio.sleep(0.05)

        assert received == ["B"]

    @pytest.mark.asyncio
    async def test_command_filtered_by_scope(self):
        """被作用域禁用的模块，其命令静默忽略（不回复、不执行）"""
        from ErisPulse.Core.Event import command
        from ErisPulse.runtime.context import current_owner

        mgr = self._scoped_mgr()
        received = []

        with patch.object(scope_module, "scope", mgr):
            token = current_owner.set("ModuleA")
            try:

                @command("alpha")
                async def alpha(event):
                    received.append("A")

            finally:
                current_owner.reset(token)

            token = current_owner.set("ModuleB")
            try:

                @command("beta")
                async def beta(event):
                    received.append("B")

            finally:
                current_owner.reset(token)

            from ErisPulse.Core.adapter import adapter

            with patch.object(config_module.config, "getConfig", return_value="/"):
                await adapter.emit(_make_msg("/alpha"))
                await asyncio.sleep(0.05)
                await adapter.emit(_make_msg("/beta"))
                await asyncio.sleep(0.05)

        assert received == ["B"]

    @pytest.mark.asyncio
    async def test_allowed_bot_still_gets_handlers(self):
        """未绑定的 Bot 收到所有模块的处理器与命令"""
        from ErisPulse.Core.Event import command, message
        from ErisPulse.runtime.context import current_owner

        mgr = self._scoped_mgr()  # 仅 bot_x 有绑定
        received = []

        with patch.object(scope_module, "scope", mgr):
            token = current_owner.set("ModuleA")
            try:

                @message.on_message()
                async def handler_a(event):
                    received.append("A")

                @command("alpha")
                async def alpha(event):
                    received.append("cmdA")

            finally:
                current_owner.reset(token)

            from ErisPulse.Core.adapter import adapter

            await adapter.emit(_make_msg("hi", bot_id="bot_y"))  # 未绑定的 Bot
            assert await wait_until(lambda: "A" in received)
            with patch.object(config_module.config, "getConfig", return_value="/"):
                await adapter.emit(_make_msg("/alpha", bot_id="bot_y"))
                assert await wait_until(lambda: "cmdA" in received)

        assert "A" in received
        assert "cmdA" in received


class TestScopeSessionLevel:
    """会话级作用域：三级解析 会话 > Bot > 平台"""

    @staticmethod
    def _make_mgr(bindings: dict) -> ScopeManager:
        mgr = ScopeManager()
        mgr._data = {**mgr._data, **bindings}
        mgr._invalidate_cache()
        return mgr

    def test_session_allowlist(self):
        """会话级白名单：仅列出的模块允许"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {},
                "sessions": {"onebot11": {"group_9": {"modules": ["Chat"], "blocked": []}}},
            }
        )
        assert mgr.is_allowed("onebot11", "123", "Chat", "group_9") is True
        assert mgr.is_allowed("onebot11", "123", "Translate", "group_9") is False

    def test_session_blocklist(self):
        """会话级黑名单"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {},
                "sessions": {"onebot11": {"group_9": {"modules": [], "blocked": ["Danger"]}}},
            }
        )
        assert mgr.is_allowed("onebot11", "123", "Danger", "group_9") is False
        assert mgr.is_allowed("onebot11", "123", "Chat", "group_9") is True

    def test_session_overrides_bot(self):
        """会话级覆盖 Bot 级"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {"onebot11": {"b1": {"modules": ["B"], "blocked": []}}},
                "sessions": {"onebot11": {"group_9": {"modules": ["C"], "blocked": []}}},
            }
        )
        # 会话级 allow=['C'] 覆盖 Bot 级 allow=['B']
        assert mgr.is_allowed("onebot11", "b1", "C", "group_9") is True
        assert mgr.is_allowed("onebot11", "b1", "B", "group_9") is False
        # 无会话时回退 Bot 级
        assert mgr.is_allowed("onebot11", "b1", "B") is True
        assert mgr.is_allowed("onebot11", "b1", "C") is False

    def test_bot_overrides_platform(self):
        """Bot 级覆盖平台级"""
        mgr = self._make_mgr(
            {
                "platforms": {"onebot11": {"modules": ["A"], "blocked": []}},
                "bots": {"onebot11": {"b1": {"modules": ["B"], "blocked": []}}},
                "sessions": {},
            }
        )
        assert mgr.is_allowed("onebot11", "b1", "B") is True
        assert mgr.is_allowed("onebot11", "b1", "A") is False
        assert mgr.is_allowed("onebot11", "b2", "A") is True

    def test_session_bind_runtime(self):
        """bind 会话级（persist=False）运行时生效"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}})
        mgr.set("sessions.onebot11.group_9", {"modules": ["Chat"], "blocked": []}, persist=False)
        assert mgr.is_allowed("onebot11", "b1", "Chat", "group_9") is True
        assert mgr.is_allowed("onebot11", "b1", "X", "group_9") is False

    def test_session_unbind_runtime(self):
        """unbind 会话级绑定"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {},
                "sessions": {"onebot11": {"group_9": {"modules": ["Chat"], "blocked": []}}},
            }
        )
        assert mgr.delete("sessions.onebot11.group_9", persist=False) is True
        assert mgr.get("sessions.onebot11.group_9") is None
        assert mgr.delete("sessions.onebot11.group_9", persist=False) is False

    def test_session_persist_writes_config(self):
        """bind 会话级（persist=True）写入配置"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}})
        written = {}

        def fake_update(new_config):
            written.update(new_config)

        with patch.object(scope_module, "update_erispulse_config", side_effect=fake_update):
            mgr.set("sessions.onebot11.group_9", {"modules": ["Chat"], "blocked": []})
        assert written["scope"]["sessions"]["onebot11"]["group_9"] == {
            "modules": ["Chat"],
            "blocked": [],
        }

    def test_session_id_from_event(self):
        """从事件提取会话标识（group / private / channel）"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}})
        assert mgr.session_id_from_event({"detail_type": "group", "group_id": "g9"}) == "g9"
        assert mgr.session_id_from_event({"detail_type": "private", "user_id": "u1"}) == "u1"
        assert mgr.session_id_from_event({"detail_type": "channel", "channel_id": "c1"}) == "c1"
        assert mgr.session_id_from_event({}) == ""

    def test_session_id_from_event_meta_no_inference(self):
        """meta 等无会话上下文事件：直接返回空，不触发会话类型推断

        回归：connect / disconnect / heartbeat 等事件天然不含 group_id /
        channel_id / user_id 等会话字段，旧实现会经 infer_receive_type
        兜底推断并输出 WARNING 噪音（每次分发 3 次）。
        """
        import ErisPulse.Core.Event.session_type as _st

        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}})
        meta_events = [
            {"type": "meta", "detail_type": "connect", "self": {"user_id": "b1"}},
            {"type": "meta", "detail_type": "disconnect", "self": {"user_id": "b1"}},
            {"type": "meta", "detail_type": "heartbeat", "self": {"user_id": "b1"}},
            {"type": "meta", "detail_type": "connect"},
        ]

        # 打桩推断函数：若被调用则抛错，确保无会话字段事件不触发推断
        original = _st.infer_receive_type

        def _raise_if_called(*_a, **_k):
            raise AssertionError("infer_receive_type 不应被调用")

        _st.infer_receive_type = _raise_if_called
        try:
            for event in meta_events:
                assert mgr.session_id_from_event(event) == ""
        finally:
            _st.infer_receive_type = original

    def test_session_id_from_event_priority(self):
        """提取优先级 group > channel > guild > thread > user"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}})
        assert (
            mgr.session_id_from_event(
                {"group_id": "g1", "channel_id": "c1", "user_id": "u1"}
            )
            == "g1"
        )
        assert mgr.session_id_from_event({"user_id": "u1"}) == "u1"

    def test_session_topology(self):
        """get_topology() 包含 sessions 桶"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {},
                "sessions": {"onebot11": {"group_9": {"modules": ["Chat"], "blocked": []}}},
            }
        )
        topo = mgr.topology()
        assert topo["sessions"]["onebot11"]["group_9"]["modules"] == ["Chat"]


class TestScopeSessionDispatch:
    """会话级作用域在事件 / 命令分发中的过滤"""

    @pytest.fixture(autouse=True)
    def clean_handlers(self):
        from ErisPulse.Core.adapter import adapter
        from ErisPulse.Core.Event import _clear_all_handlers

        _clear_all_handlers()
        adapter._onebot_handlers.clear()
        adapter._raw_handlers.clear()
        adapter._onebot_middlewares.clear()
        adapter._bots.clear()
        yield
        _clear_all_handlers()
        adapter._onebot_handlers.clear()
        adapter._raw_handlers.clear()
        adapter._onebot_middlewares.clear()
        adapter._bots.clear()

    @staticmethod
    def _scoped_mgr():
        mgr = ScopeManager()
        mgr._data = {
            "platforms": {},
            "bots": {},
            # 仅在群 g1 允许 ModuleB
            "sessions": {"onebot11": {"g1": {"modules": ["ModuleB"], "blocked": []}}},
        }
        return mgr

    @pytest.mark.asyncio
    async def test_message_handler_filtered_by_session(self):
        """同 Bot 不同群：被会话禁用的模块不触发"""
        from ErisPulse.Core.Event import message
        from ErisPulse.runtime.context import current_owner

        mgr = self._scoped_mgr()
        received = []

        with patch.object(scope_module, "scope", mgr):
            token = current_owner.set("ModuleA")
            try:

                @message.on_message()
                async def handler_a(event):
                    received.append("A")

            finally:
                current_owner.reset(token)

            from ErisPulse.Core.adapter import adapter

            # 群 g1：ModuleA 被会话级白名单排除 → 不触发
            await adapter.emit(_make_msg("hi", group_id="g1"))
            # 群 g2：无会话绑定 → 回退允许全部 → 触发
            await adapter.emit(_make_msg("hi", group_id="g2"))
            assert await wait_until(lambda: len(received) >= 1)

        assert received == ["A"]  # 仅 g2 触发

    @pytest.mark.asyncio
    async def test_command_filtered_by_session(self):
        """同 Bot 不同群：被会话禁用的命令静默忽略"""
        from ErisPulse.Core.Event import command
        from ErisPulse.runtime.context import current_owner

        mgr = self._scoped_mgr()
        received = []

        with patch.object(scope_module, "scope", mgr):
            token = current_owner.set("ModuleA")
            try:

                @command("alpha")
                async def alpha(event):
                    received.append("A")

            finally:
                current_owner.reset(token)

            from ErisPulse.Core.adapter import adapter

            with patch.object(config_module.config, "getConfig", return_value="/"):
                await adapter.emit(_make_msg("/alpha", group_id="g1"))
                await adapter.emit(_make_msg("/alpha", group_id="g2"))
                assert await wait_until(lambda: len(received) >= 1)

        assert received == ["A"]  # 仅 g2 触发

class TestScopeEnhancements:
    """scope 增强：大小写不敏感 / default_allow / merge / 统计"""

    @staticmethod
    def _make_mgr(bindings: dict, default_allow: bool = True) -> ScopeManager:
        mgr = ScopeManager()
        mgr._data = {**mgr._data, **bindings}
        mgr._default_allow = default_allow
        mgr._invalidate_cache()
        return mgr

    def test_case_insensitive_module_match(self):
        """模块名大小写不敏感"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {},
                "sessions": {"p": {"g1": {"modules": ["Chat"], "blocked": []}}},
            }
        )
        assert mgr.is_allowed("p", "b1", "chat", "g1") is True
        assert mgr.is_allowed("p", "b1", "CHAT", "g1") is True
        assert mgr.is_allowed("p", "b1", "Translate", "g1") is False

    def test_default_allow_false_implicit_deny(self):
        """default_allow=false 时无绑定即拒绝"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}}, default_allow=False)
        assert mgr.is_allowed("p", "b1", "Chat") is False
        assert mgr.is_allowed("p", "b1", "Anything") is False
        # 有白名单则白名单内放行
        mgr._data["platforms"]["p"] = {"modules": ["Chat"], "blocked": []}
        mgr._invalidate_cache()
        assert mgr.is_allowed("p", "b1", "Chat") is True
        assert mgr.is_allowed("p", "b1", "Music") is False

    def test_set_deep_merge(self):
        """set() 对 dict 深合并（dict 递归合并、list 覆盖）；整体替换先 delete 再 set"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}})
        mgr.set("bots.p.b1", {"modules": ["Chat"], "blocked": []}, persist=False)
        # dict 递归合并：modules 覆盖、blocked 保留
        mgr.set("bots.p.b1", {"modules": ["Music"]}, persist=False)
        assert mgr.get("bots.p.b1") == {"modules": ["Music"], "blocked": []}
        # 整体替换：先 delete 再 set
        mgr.delete("bots.p.b1", persist=False)
        mgr.set("bots.p.b1", {"modules": ["Only"], "blocked": []}, persist=False)
        assert mgr.get("bots.p.b1") == {"modules": ["Only"], "blocked": []}

    def test_config_merge_chain_bot_level(self):
        """配置级 merge = true：Bot 级在平台级绑定基础上追加"""
        mgr = self._make_mgr(
            {
                "platforms": {"p": {"modules": ["Chat", "Tool"], "blocked": []}},
                "bots": {"p": {"b1": {"modules": ["Music"], "blocked": [], "merge": True}}},
                "sessions": {},
            }
        )
        # b1：平台级 ∪ Bot 级
        assert mgr.is_allowed("p", "b1", "Chat") is True
        assert mgr.is_allowed("p", "b1", "Tool") is True
        assert mgr.is_allowed("p", "b1", "Music") is True
        assert mgr.is_allowed("p", "b1", "Other") is False
        # 其它 Bot：仍整体覆盖（仅平台级）
        assert mgr.is_allowed("p", "b2", "Chat") is True
        assert mgr.is_allowed("p", "b2", "Music") is False

    def test_config_merge_chain_session_level(self):
        """配置级 merge = true：会话级在 Bot 级基础上追加（链式逐级合并）"""
        mgr = self._make_mgr(
            {
                "platforms": {"p": {"modules": ["A"], "blocked": []}},
                "bots": {"p": {"b1": {"modules": ["B"], "blocked": [], "merge": True}}},
                "sessions": {"p": {"g1": {"modules": ["C"], "blocked": [], "merge": True}}},
            }
        )
        # 链式：平台 ∪ Bot ∪ 会话
        assert mgr.is_allowed("p", "b1", "A", "g1") is True
        assert mgr.is_allowed("p", "b1", "B", "g1") is True
        assert mgr.is_allowed("p", "b1", "C", "g1") is True
        assert mgr.is_allowed("p", "b1", "D", "g1") is False

    def test_config_merge_blocked_union(self):
        """配置级 merge = true：blocked 取并集"""
        mgr = self._make_mgr(
            {
                "platforms": {"p": {"modules": [], "blocked": ["Bad*"]}},
                "bots": {"p": {"b1": {"modules": [], "blocked": ["re:^danger"], "merge": True}}},
                "sessions": {},
            }
        )
        assert mgr.is_allowed("p", "b1", "BadBot") is False
        assert mgr.is_allowed("p", "b1", "DangerBot") is False
        assert mgr.is_allowed("p", "b1", "Chat") is True

    def test_config_merge_child_override_without_merge(self):
        """子级未设 merge 时保持整体覆盖语义（默认不变）"""
        mgr = self._make_mgr(
            {
                "platforms": {"p": {"modules": ["Chat", "Tool"], "blocked": []}},
                "bots": {"p": {"b1": {"modules": ["Music"], "blocked": []}}},
                "sessions": {},
            }
        )
        assert mgr.is_allowed("p", "b1", "Music") is True
        assert mgr.is_allowed("p", "b1", "Chat") is False

    def test_config_merge_blocked_priority_within_entry(self):
        """merge 并集后 blocked 仍优先于 modules（单绑定内语义不变）"""
        mgr = self._make_mgr(
            {
                "platforms": {"p": {"modules": ["Chat"], "blocked": ["Spam*"]}},
                "bots": {"p": {"b1": {"modules": ["SpamBot"], "blocked": [], "merge": True}}},
                "sessions": {},
            }
        )
        # 并集：modules=[Chat, SpamBot]，blocked=[Spam*] → SpamBot 被 blocked 拒绝
        assert mgr.is_allowed("p", "b1", "SpamBot") is False
        assert mgr.is_allowed("p", "b1", "Chat") is True

    def test_stats_filtered_count(self):
        """get_stats 统计过滤次数"""
        mgr = self._make_mgr(
            {
                "platforms": {},
                "bots": {"p": {"b1": {"modules": ["Chat"], "blocked": []}}},
                "sessions": {},
            }
        )
        mgr.reset_stats()
        assert mgr.is_allowed("p", "b1", "Chat") is True
        assert mgr.is_allowed("p", "b1", "Music") is False
        assert mgr.is_allowed("p", "b1", "Music") is False  # 缓存命中
        stats = mgr.stats()
        assert stats["module_filtered"] == 1
        assert stats["module_calls"] == 3
        assert stats["cache_hits"] == 1

    def test_cache_invalidated_on_bind(self):
        """bind 后缓存失效，立即生效"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}})
        assert mgr.is_allowed("p", "b1", "Chat") is True  # 缓存 True
        mgr.set("bots.p.b1", {"modules": ["Music"], "blocked": []}, persist=False)
        assert mgr.is_allowed("p", "b1", "Chat") is False  # 缓存已失效


class TestScopePatternEntries:
    """模块维度条目统一语法（精确 / glob / re: 正则）"""

    @staticmethod
    def _make_mgr(bindings: dict) -> ScopeManager:
        mgr = ScopeManager()
        mgr._data = {**mgr._data, **bindings}
        mgr._invalidate_cache()
        return mgr

    def test_glob_whitelist(self):
        """白名单条目支持 glob"""
        mgr = self._make_mgr(
            {"platforms": {"p": {"modules": ["Tool*", "Chat"], "blocked": []}}, "bots": {}, "sessions": {}}
        )
        assert mgr.is_allowed("p", "b1", "ToolBox") is True
        assert mgr.is_allowed("p", "b1", "toolbox") is True
        assert mgr.is_allowed("p", "b1", "Music") is False

    def test_glob_blocklist(self):
        """黑名单条目支持 glob"""
        mgr = self._make_mgr(
            {"platforms": {"p": {"modules": [], "blocked": ["spam*"]}}, "bots": {}, "sessions": {}}
        )
        assert mgr.is_allowed("p", "b1", "SpamBot") is False
        assert mgr.is_allowed("p", "b1", "Chat") is True

    def test_regex_entries(self):
        """条目支持 re: 正则（黑名单 + 白名单组合）"""
        mgr = self._make_mgr(
            {"platforms": {"p": {"modules": [], "blocked": ["re:^danger.*bot$"]}}, "bots": {}, "sessions": {}}
        )
        assert mgr.is_allowed("p", "b1", "DangerBot") is False
        assert mgr.is_allowed("p", "b1", "danger_robot") is False
        assert mgr.is_allowed("p", "b1", "SafeChat") is True
        # 白名单正则：未命中即拒绝
        mgr2 = self._make_mgr(
            {"platforms": {"p": {"modules": ["re:^tool"], "blocked": []}}, "bots": {}, "sessions": {}}
        )
        assert mgr2.is_allowed("p", "b1", "ToolBox") is True
        assert mgr2.is_allowed("p", "b1", "Chat") is False

    def test_bind_with_pattern_entries(self):
        """bind_module 运行时写入模式条目"""
        mgr = self._make_mgr({"platforms": {}, "bots": {}, "sessions": {}})
        mgr.set("bots.p.b1", {"modules": ["re:^chat"], "blocked": ["Danger*"]}, persist=False)
        assert mgr.is_allowed("p", "b1", "ChatPro") is True
        assert mgr.is_allowed("p", "b1", "DangerZone") is False

    def test_invalid_regex_entry_never_matches(self):
        """非法正则条目恒不匹配（静默降级）"""
        mgr = self._make_mgr(
            {"platforms": {"p": {"modules": ["re:[bad"], "blocked": []}}, "bots": {}, "sessions": {}}
        )
        assert mgr.is_allowed("p", "b1", "anything") is False


class TestRuntimeOverrideSurvival:
    """Issue #432 回归：persist=False 运行时绑定不被任意后续配置写入冲掉"""

    @staticmethod
    def _make_mgr() -> ScopeManager:
        return ScopeManager()

    def test_runtime_binding_survives_unrelated_set(self):
        """无关配置节写入（config.set）后运行时绑定仍有效"""
        from unittest.mock import patch

        mgr = self._make_mgr()
        mgr.set("bots.p.b1", {"blocked": ["TestB"]}, persist=False)
        assert mgr.is_allowed("p", "b1", "TestB") is False

        # 模拟任意模块写自己的配置（非 scope 子树）触发的 config.set
        with patch.object(mgr, "_load_config") as mock_load:
            mgr._on_config_updated({"key": "HelpModule", "old_value": None, "new_value": {}})
        mock_load.assert_not_called()
        assert mgr.is_allowed("p", "b1", "TestB") is False

    def test_runtime_binding_survives_tree_reload(self):
        """配置树整体重建后运行时绑定被重放"""
        mgr = self._make_mgr()
        mgr.set("bots.p.b1", {"blocked": ["TestB"]}, persist=False)

        # 模拟持久层变更触发的整体重建（scope 节不含该运行时绑定）
        mgr._apply_tree({"platforms": {}, "bots": {}, "sessions": {}, "identity": {}, "actions": {}})
        assert mgr.is_allowed("p", "b1", "TestB") is False

        # 重放不破坏配置树中已有的持久规则
        mgr._apply_tree(
            {"platforms": {"p": {"modules": ["Chat"]}}, "bots": {}, "sessions": {}, "identity": {}, "actions": {}}
        )
        assert mgr.is_allowed("p", "b1", "Chat") is True
        assert mgr.is_allowed("p", "b1", "TestB") is False

    def test_runtime_delete_survives_reload(self):
        """persist=False 删除在重建后保持"已删除"语义"""
        mgr = self._make_mgr()
        persisted = {
            "platforms": {"p": {"blocked": ["Chat"]}},
            "bots": {},
            "sessions": {},
            "identity": {},
            "actions": {},
        }
        mgr._apply_tree(persisted)
        # 持久层：Chat 被平台级拉黑
        assert mgr.is_allowed("p", "b1", "Chat") is False

        # 运行时删除该绑定（不落盘）→ 恢复默认放行
        assert mgr.delete("platforms.p", persist=False) is True
        assert mgr.is_allowed("p", "b1", "Chat") is True

        # 重建后运行时删除仍生效（持久层的 blocked 不会"复活"）
        mgr._apply_tree(persisted)
        assert mgr.is_allowed("p", "b1", "Chat") is True

    def test_persist_write_clears_runtime_override(self):
        """persist=True 写入后该路径的运行时覆盖记录被清除（用户持久化语义优先）"""
        mgr = self._make_mgr()
        mgr.set("bots.p.b1", {"blocked": ["A"]}, persist=False)
        assert "bots.p.b1" in mgr._runtime_overrides

        mgr.set("bots.p.b1", {"blocked": ["B"]}, persist=True)
        assert "bots.p.b1" not in mgr._runtime_overrides

    def test_persist_write_clears_child_overrides(self):
        """persist=True 写入父路径时清除其下全部子路径覆盖记录"""
        mgr = self._make_mgr()
        mgr.set("actions.My.send", {"deny": True}, persist=False)
        mgr.set("actions.My.api", {"deny": True}, persist=False)
        assert len(mgr._runtime_overrides) == 2

        mgr.set("actions.My", {"request": {"deny": True}}, persist=True)
        assert not [p for p in mgr._runtime_overrides if p.startswith("actions.My")]

    def test_scope_set_event_triggers_reload(self):
        """scope 子树内的 config.set 仍触发重建"""
        from unittest.mock import patch

        mgr = self._make_mgr()
        with patch.object(mgr, "_load_config") as mock_load:
            mgr._on_config_updated({"key": "ErisPulse.scope.platforms.p", "old_value": None, "new_value": {}})
        mock_load.assert_called_once()

    def test_updated_event_same_scope_skips_reload(self):
        """config.updated 新旧 scope 节相同时跳过重建（避免冲刷判定缓存）"""
        from unittest.mock import patch

        mgr = self._make_mgr()
        tree = {"ErisPulse": {"scope": {"default_allow": True}}}
        with patch.object(mgr, "_load_config") as mock_load:
            mgr._on_config_updated({"old_config": tree, "new_config": tree, "config_file": "x"})
        mock_load.assert_not_called()

    def test_unregister_by_owner_removes_runtime_bindings(self):
        """unregister_by_owner 清理调用方的运行时绑定"""
        from unittest.mock import patch

        mgr = self._make_mgr()
        with patch("ErisPulse.runtime.context.current_owner") as mock_ctx:
            mock_ctx.get.return_value = "MyModule"
            mgr.set("bots.p.b1", {"blocked": ["X"]}, persist=False)
            mgr.set("actions.My.send", {"deny": True}, persist=False)
        assert len(mgr._runtime_owners) == 2

        removed = mgr.unregister_by_owner("MyModule")
        assert removed == 2
        assert mgr._runtime_overrides == {}
        assert mgr._runtime_owners == {}
        # 内存中的绑定同步移除
        assert mgr.is_allowed("p", "b1", "X") is True


class TestPersistBaseline:
    """持久化基线：persist=False 的运行时绑定不得被持久化写入顺带落盘"""

    @staticmethod
    def _mgr_from_disk(bindings: dict) -> ScopeManager:
        """以模拟磁盘内容走真实加载路径（同时建立 _data 与持久化基线）"""
        mgr = ScopeManager()
        with patch("ErisPulse.runtime.get_config", return_value=bindings):
            mgr._load_config()
        return mgr

    def test_runtime_override_not_leaked_by_persist_write(self):
        """无关 persist=True 写入的持久化内容不含 persist=False 的运行时值"""
        mgr = self._mgr_from_disk({"platforms": {}, "bots": {}, "sessions": {}, "identity": {}, "actions": {}})
        mgr.set("bots.p.shadow_mod", {"modules": ["Chat"], "blocked": []}, persist=False)
        written = {}
        with patch.object(scope_module, "update_erispulse_config", side_effect=lambda c: written.update(c)):
            mgr.set("identity.users.u1", {"deny": True})
        assert "shadow_mod" not in written["scope"].get("bots", {}).get("p", {})
        assert written["scope"]["identity"]["users"]["u1"] == {"deny": True}
        # 内存态运行时绑定不受影响
        assert mgr.get("bots.p.shadow_mod") == {"modules": ["Chat"], "blocked": []}

    def test_unloaded_runtime_binding_not_resurrected_from_disk(self):
        """运行时绑定被卸载注销后，配置重载不得从磁盘"复活"（persist 写入曾把它带上盘）"""
        from unittest.mock import patch as _patch

        mgr = self._mgr_from_disk({"platforms": {}, "bots": {}, "sessions": {}, "identity": {}, "actions": {}})
        with _patch("ErisPulse.runtime.context.current_owner") as mock_ctx:
            mock_ctx.get.return_value = "ShadowMod"
            mgr.set("bots.p.shadow_mod", {"modules": ["Chat"], "blocked": []}, persist=False)
        with patch.object(scope_module, "update_erispulse_config", side_effect=lambda c: None):
            mgr.set("identity.users.u1", {"deny": True})
        # 模块卸载：注销运行时绑定
        assert mgr.unregister_by_owner("ShadowMod") >= 1
        # 配置重载（读磁盘真相）
        with patch("ErisPulse.runtime.get_config", return_value={"platforms": {}, "bots": {}}):
            mgr._on_config_updated({})
        assert mgr.get("bots.p.shadow_mod") is None

    def test_delete_persist_submits_persisted_subtree(self):
        """delete(persist=True) 提交持久化基线子树：运行时兄弟键不落盘"""
        mgr = self._mgr_from_disk(
            {"platforms": {}, "bots": {"p": {"b1": {"modules": ["A"], "blocked": []}}}, "sessions": {}, "identity": {}, "actions": {}}
        )
        mgr.set("bots.p.b1.runtime_extra", {"deny": True}, persist=False)
        written = {}
        with patch.object(scope_module, "set_erispulse_section", side_effect=lambda path, value: written.update({path: value})):
            assert mgr.delete("bots.p.b1.modules") is True
        submitted = written["scope.bots.p.b1"]
        assert "modules" not in submitted
        assert "runtime_extra" not in submitted  # 活引用会把运行时兄弟键带落盘
        assert submitted == {"blocked": []}

    def test_set_action_replace_keeps_disk_clean(self):
        """set_action 整体替换语义：旧规则键不残留在持久化基线"""
        mgr = self._mgr_from_disk(
            {"platforms": {}, "bots": {}, "sessions": {}, "identity": {}, "actions": {"m1": {"send": {"deny": ["x"]}}}}
        )
        written = {}
        with patch.object(scope_module, "update_erispulse_config", side_effect=lambda c: written.update(c)):
            mgr.set_action("m1", "send", allow=["y"], deny=None)
        disk_send = written["scope"]["actions"]["m1"]["send"]
        assert disk_send == {"allow": ["y"]}

    def test_cache_size_config_applies(self):
        """scope.cache_size 配置项生效（此前为接受但不生效的死配置）"""
        mgr = self._mgr_from_disk({"cache_size": 3, "platforms": {}, "bots": {}, "sessions": {}, "identity": {}, "actions": {}})
        assert mgr._cache_size == 3
        for i in range(6):
            mgr.is_allowed(f"p{i}", "b", "Chat")
        assert len(mgr._cache) <= 3


class TestMatcherPrecompile:
    """匹配器预编译缓存：随 _invalidate_cache 失效（热路径性能）"""

    def test_compiled_matchers_cached_and_cleared(self):
        mgr = ScopeManager()
        with patch("ErisPulse.runtime.get_config", return_value={"platforms": {}, "bots": {}}):
            mgr._load_config()
        assert mgr._compiled_lists == {} and mgr._entry_matchers == {}

        mgr.set("platforms.p", {"modules": ["re:^chat"], "blocked": ["Spam*"]}, persist=False)
        mgr.is_allowed("p", "b", "ChatAI")  # 触发一次判定（缓存未命中路径）
        assert mgr._compiled_lists  # 编译结果已缓存

        with patch("ErisPulse.runtime.get_config", return_value={"identity": {"users": {"p": {"re:^u_": {"deny": True}}}}, "platforms": {}, "bots": {}}):
            mgr._on_config_updated({})
        assert mgr._compiled_lists == {} and mgr._entry_matchers == {}  # 配置树重建即失效

    def test_identity_entry_matcher_cached(self):
        mgr = ScopeManager()
        with patch("ErisPulse.runtime.get_config", return_value={"platforms": {}, "bots": {}}):
            mgr._load_config()
        with patch("ErisPulse.runtime.get_config", return_value={"platforms": {}, "bots": {}, "identity": {"users": {"p": {r"re:^u_\d+$": {"deny": True}}}}}):
            mgr._on_config_updated({})
        assert mgr.is_identity_allowed("p", "b", "s", "u_123") is False
        assert len(mgr._entry_matchers) == 1
        assert mgr.is_identity_allowed("p", "b", "s", "alice") is True


# ==================== 身份绑定层级校验 ====================


class TestIdentityBindingLayoutWarning:
    """身份维度平台节之下直接出现 allow / deny 键时告警并指明正确层级"""

    @pytest.fixture
    def manager(self):
        manager = ScopeManager()
        manager._data = {}
        manager._warned.clear()
        return manager

    def test_misplaced_allow_deny_warns(self, manager, caplog):
        """平台节之下直接写 allow / deny 列表：告警且路径精确到平台"""
        import logging

        tree = {
            "identity": {
                "users": {
                    "onebot11": {"allow": ["u_admin"], "deny": ["u_bad", "spam_*"]}
                }
            }
        }
        with caplog.at_level(logging.WARNING, logger="ErisPulse.Core.scope"):
            manager._apply_tree(tree)

        messages = [r.getMessage() for r in caplog.records]
        assert any(
            "scope.identity.users.onebot11" in m and "allow / deny" in m for m in messages
        ), messages
        assert any("[ErisPulse.scope.identity.users." in m for m in messages), messages

    def test_correct_layout_does_not_warn(self, manager, caplog):
        """身份 ID 作表名 + 布尔值：不告警"""
        import logging

        tree = {
            "identity": {
                "users": {
                    "onebot11": {"u_admin": {"allow": True}, "spam_*": {"deny": True}}
                }
            }
        }
        with caplog.at_level(logging.WARNING, logger="ErisPulse.Core.scope"):
            manager._apply_tree(tree)

        assert not [m for m in (r.getMessage() for r in caplog.records) if "identity" in m]

    def test_misplaced_key_does_not_break_valid_bindings(self, manager):
        """同节内混有错位键时，正确写法的绑定仍然生效"""
        tree = {
            "identity": {
                "sessions": {
                    "onebot11": {"g_blocked": {"deny": True}, "deny": ["g_other"]}
                }
            }
        }
        manager._apply_tree(tree)

        assert manager.is_identity_allowed("onebot11", None, "g_blocked", "u1") is False
        assert manager.is_identity_allowed("onebot11", None, "g_other", "u1") is True
        assert manager.is_identity_allowed("onebot11", None, "g_ok", "u1") is True

    def test_warning_deduplicated_per_path(self, manager, caplog):
        """同一路径的告警只输出一次（配置树多次重建不重复刷屏）"""
        import logging

        tree = {"identity": {"users": {"onebot11": {"deny": ["u_bad"]}}}}
        with caplog.at_level(logging.WARNING, logger="ErisPulse.Core.scope"):
            manager._apply_tree(tree)
            manager._apply_tree(tree)

        hits = [m for m in (r.getMessage() for r in caplog.records) if "scope.identity.users" in m]
        assert len(hits) == 1, hits
