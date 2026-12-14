"""
作用域点分 ID 路径单元测试

覆盖含 "." 的 Bot / 会话 / 用户 ID 的路径构造、判定、删除、持久化，
以及旧版点分路径按 "." 拆层写入的嵌套配置迁移
（点分键拆层会使完整 ID 查不到绑定而回落 default_allow，形成 fail-open）。
"""

import importlib
import logging
from unittest.mock import patch

import pytest

from ErisPulse.Core.scope import ScopeManager

scope_module = importlib.import_module("ErisPulse.Core.scope")

DOTTED_BOT = "@united_bot:millions.bridge18.qzz.io"
DOTTED_USER = "alice@example.com"
DOTTED_SESSION = "room.42.alpha"


def _nest(parts: list[str], leaf: dict) -> dict:
    """把叶子绑定按 parts 逐层包裹为嵌套 dict（模拟旧版点分路径建树结果）"""
    node = leaf
    for part in reversed(parts):
        node = {part: node}
    return node


@pytest.fixture
def manager():
    """独立 ScopeManager 实例（构造期不读真实配置）"""
    with patch("ErisPulse.runtime.get_config", return_value={}):
        mgr = ScopeManager()
    mgr._warned.clear()
    return mgr


class TestQuotedPathGrammar:
    """引号分段路径：引号内的 "." 不作为分隔符，引号与反斜杠可转义"""

    def test_split_path_quoted_segment(self, manager):
        assert manager._split_path('bots.matrix."a.b"') == ["bots", "matrix", "a.b"]
        assert manager._split_path('"a.b".c') == ["a.b", "c"]

    def test_quote_segment_only_when_needed(self, manager):
        assert manager._quote_segment("plain_key") == "plain_key"
        assert manager._quote_segment("a.b") == '"a.b"'
        assert manager._quote_segment('a"b') == '"a\\"b"'
        assert manager._quote_segment("a\\b") == '"a\\\\b"'

    def test_quoted_segment_escape_round_trip(self, manager):
        weird = 'x"y\\z.w'
        path = "bots.matrix." + manager._quote_segment(weird)
        assert manager._split_path(path) == ["bots", "matrix", weird]

    def test_module_path_quotes_dotted_bot(self, manager):
        path = manager._module_path("matrix", DOTTED_BOT, None)
        assert manager._split_path(path) == ["bots", "matrix", DOTTED_BOT]


class TestDottedModuleIds:
    """含 "." 的 Bot / 会话 ID 在模块维度的读写与判定"""

    def test_set_module_keeps_single_key(self, manager):
        manager.set_module("matrix", bot_id=DOTTED_BOT, modules=["Chat"], persist=False)
        plat = manager._data["bots"]["matrix"]
        assert list(plat) == [DOTTED_BOT]
        assert plat[DOTTED_BOT] == {"modules": ["Chat"], "blocked": []}
        assert manager.get_module("matrix", bot_id=DOTTED_BOT)["modules"] == ["Chat"]

    def test_is_allowed_fail_closed_for_dotted_bot(self, manager):
        manager.set_module("matrix", bot_id=DOTTED_BOT, modules=["Chat"], persist=False)
        assert manager.is_allowed("matrix", DOTTED_BOT, "Chat") is True
        assert manager.is_allowed("matrix", DOTTED_BOT, "Other") is False
        # 其他未绑定 Bot 仍按 default_allow 放行
        assert manager.is_allowed("matrix", "plain_bot", "Other") is True

    def test_dotted_session_scope(self, manager):
        manager.set_module(
            "matrix",
            bot_id=DOTTED_BOT,
            session_id=DOTTED_SESSION,
            modules=["Chat"],
            persist=False,
        )
        assert list(manager._data["sessions"]["matrix"]) == [DOTTED_SESSION]
        assert manager.is_allowed("matrix", DOTTED_BOT, "Chat", DOTTED_SESSION) is True
        assert manager.is_allowed("matrix", DOTTED_BOT, "Other", DOTTED_SESSION) is False

    def test_delete_module_dotted_bot(self, manager):
        manager.set_module("matrix", bot_id=DOTTED_BOT, modules=["Chat"], persist=False)
        with patch.object(scope_module, "set_erispulse_section"):
            assert manager.delete_module("matrix", bot_id=DOTTED_BOT) is True
        assert manager.get_module("matrix", bot_id=DOTTED_BOT) is None
        assert manager.is_allowed("matrix", DOTTED_BOT, "Other") is True

    def test_persist_writes_single_key_tree(self, manager):
        written = {}
        with patch.object(
            scope_module, "update_erispulse_config", side_effect=lambda c: written.update(c)
        ):
            manager.set_module("matrix", bot_id=DOTTED_BOT, modules=["Chat"])
        plat = written["scope"]["bots"]["matrix"]
        assert list(plat) == [DOTTED_BOT]
        # 持久化树重新加载后规则仍生效（未绑定模块保持拒绝）
        manager._apply_tree(written["scope"])
        assert manager.is_allowed("matrix", DOTTED_BOT, "Chat") is True
        assert manager.is_allowed("matrix", DOTTED_BOT, "Other") is False


class TestDottedIdentityIds:
    """含 "." 的用户 / 会话 / Bot ID 在身份维度的读写与判定"""

    def test_dotted_user_deny_keeps_single_key(self, manager):
        manager.set_identity("matrix", user_id=DOTTED_USER, deny=True, persist=False)
        users = manager._data["identity"]["users"]["matrix"]
        assert list(users) == [DOTTED_USER]
        assert users[DOTTED_USER] == {"deny": True}
        assert manager.is_identity_allowed("matrix", user_id=DOTTED_USER) is False
        # 其他未绑定用户仍按 default_allow 放行
        assert manager.is_identity_allowed("matrix", user_id="other.user@example.org") is True

    def test_dotted_bot_identity(self, manager):
        manager.set_identity("matrix", bot_id=DOTTED_BOT, deny=True, persist=False)
        assert list(manager._data["identity"]["bots"]["matrix"]) == [DOTTED_BOT]
        assert manager.is_identity_allowed("matrix", bot_id=DOTTED_BOT) is False

    def test_dotted_session_identity(self, manager):
        manager.set_identity("matrix", session_id=DOTTED_SESSION, deny=True, persist=False)
        assert list(manager._data["identity"]["sessions"]["matrix"]) == [DOTTED_SESSION]
        assert (
            manager.is_identity_allowed("matrix", session_id=DOTTED_SESSION) is False
        )

    def test_delete_identity_dotted_user(self, manager):
        manager.set_identity("matrix", user_id=DOTTED_USER, deny=True, persist=False)
        with patch.object(scope_module, "set_erispulse_section"):
            assert manager.delete_identity("matrix", user_id=DOTTED_USER) is True
        assert manager.get_identity("matrix", user_id=DOTTED_USER) is None
        assert manager.is_identity_allowed("matrix", user_id=DOTTED_USER) is True

    def test_persist_identity_single_key_tree(self, manager):
        written = {}
        with patch.object(
            scope_module, "update_erispulse_config", side_effect=lambda c: written.update(c)
        ):
            manager.set_identity("matrix", user_id=DOTTED_USER, deny=True)
        users = written["scope"]["identity"]["users"]["matrix"]
        assert list(users) == [DOTTED_USER]
        manager._apply_tree(written["scope"])
        assert manager.is_identity_allowed("matrix", user_id=DOTTED_USER) is False


class TestLegacyNestedMigration:
    """旧版点分路径建树的嵌套配置在加载时拍平并回写"""

    @staticmethod
    def _legacy_module_tree() -> dict:
        return {
            "platforms": {},
            "bots": {
                "matrix": _nest(
                    DOTTED_BOT.split("."), {"modules": ["Chat"], "blocked": []}
                )
            },
            "sessions": {},
            "identity": {},
            "actions": {},
        }

    @staticmethod
    def _legacy_identity_tree() -> dict:
        return {
            "platforms": {},
            "bots": {},
            "sessions": {},
            "identity": {
                "users": {"matrix": _nest(DOTTED_USER.split("."), {"deny": True})},
                "bots": {
                    "matrix": _nest(DOTTED_BOT.split("."), {"allow": True})
                },
            },
            "actions": {},
        }

    def test_module_tree_flattened_and_rewritten(self, manager, caplog):
        written = {}
        with patch.object(
            scope_module,
            "set_erispulse_section",
            side_effect=lambda path, value: written.update({path: value}),
        ):
            with caplog.at_level(logging.WARNING, logger="ErisPulse.Core.scope"):
                manager._apply_tree(self._legacy_module_tree())

        # 内存树拍平为含点单键，判定不再 fail-open
        assert list(manager._data["bots"]["matrix"]) == [DOTTED_BOT]
        assert manager.topology()["bots"]["matrix"][DOTTED_BOT]["modules"] == ["Chat"]
        assert manager.is_allowed("matrix", DOTTED_BOT, "Chat") is True
        assert manager.is_allowed("matrix", DOTTED_BOT, "Other") is False
        # 迁移一次回写完整 scope 节，写入内容为单键树
        assert list(written) == ["scope"]
        assert list(written["scope"]["bots"]["matrix"]) == [DOTTED_BOT]
        # 迁移告警命中
        messages = [r.getMessage() for r in caplog.records]
        assert any("已拍平为含点单键" in m for m in messages), messages

    def test_identity_tree_flattened(self, manager):
        written = {}
        with patch.object(
            scope_module,
            "set_erispulse_section",
            side_effect=lambda path, value: written.update({path: value}),
        ):
            manager._apply_tree(self._legacy_identity_tree())

        users = manager._data["identity"]["users"]["matrix"]
        bots = manager._data["identity"]["bots"]["matrix"]
        assert list(users) == [DOTTED_USER]
        assert list(bots) == [DOTTED_BOT]
        assert manager.is_identity_allowed("matrix", user_id=DOTTED_USER) is False
        assert manager.is_identity_allowed("matrix", bot_id=DOTTED_BOT) is True
        assert list(written["scope"]["identity"]["users"]["matrix"]) == [DOTTED_USER]

    def test_migration_idempotent_and_warns_once(self, manager, caplog):
        written = {}
        with patch.object(
            scope_module,
            "set_erispulse_section",
            side_effect=lambda path, value: written.update({path: value}),
        ):
            with caplog.at_level(logging.WARNING, logger="ErisPulse.Core.scope"):
                manager._apply_tree(self._legacy_module_tree())
                manager._apply_tree(self._legacy_module_tree())
                # 已拍平的树再次加载不触发迁移
                manager._apply_tree({"bots": {"matrix": {DOTTED_BOT: {"modules": ["X"]}}}})

        assert list(written) == ["scope"]
        hits = [m for m in (r.getMessage() for r in caplog.records) if "已拍平为含点单键" in m]
        assert len(hits) == 1, hits
        assert list(manager._data["bots"]["matrix"]) == [DOTTED_BOT]

    def test_flat_tree_does_not_migrate(self, manager):
        with patch.object(scope_module, "set_erispulse_section") as fake_set:
            manager._apply_tree(
                {"bots": {"matrix": {DOTTED_BOT: {"modules": ["Chat"], "blocked": []}}}}
            )
        fake_set.assert_not_called()
        assert manager.is_allowed("matrix", DOTTED_BOT, "Other") is False

    def test_migration_preserves_runtime_override(self, manager):
        manager.set_module("matrix", bot_id=DOTTED_BOT, modules=["Chat"], persist=False)
        with patch.object(scope_module, "set_erispulse_section"):
            manager._apply_tree(self._legacy_identity_tree())
        # 迁移后运行时覆盖层（persist=False）仍生效
        assert manager.is_allowed("matrix", DOTTED_BOT, "Chat") is True
        assert manager.is_allowed("matrix", DOTTED_BOT, "Other") is False

    def test_migration_preserves_unknown_top_level_keys(self, manager):
        written = {}
        with patch.object(
            scope_module,
            "set_erispulse_section",
            side_effect=lambda path, value: written.update({path: value}),
        ):
            manager._apply_tree(
                {
                    "default_allow": False,
                    "bots": {"matrix": _nest(DOTTED_BOT.split("."), {"modules": ["Chat"]})},
                }
            )
        # 回写保留 default_allow（整节替换不得丢非迁移键）
        assert written["scope"]["default_allow"] is False
