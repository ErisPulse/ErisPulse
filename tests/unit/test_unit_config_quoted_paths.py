"""
配置点分路径引号键段测试

账户名 / 平台名 / 模块名等键段含 ``.`` 时，引号路径段按单键解析，
set / get / delete / 枚举 / 落盘往返口径一致；常规裸键路径行为不变。
"""

from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import pytest

try:
    import tomllib as _toml
except ModuleNotFoundError:  # Python 3.10：tomllib 是 3.11+ 标准库
    import tomli as _toml

from ErisPulse.Core.Bases.adapter import BaseAdapter
from ErisPulse.Core.config import ConfigManager, quote_config_path
from ErisPulse.Core.constants import (
    CONFIG_KEY_ADAPTER_STATUS,
    CONFIG_KEY_MODULES_STATUS,
)
from ErisPulse.runtime.frame_config import update_erispulse_config


def _toml_loads(manager: ConfigManager) -> dict:
    """独立参照解析器（tomllib/tomli）加载落盘文本"""
    return _toml.loads(Path(manager.CONFIG_FILE).read_text(encoding="utf-8"))


@pytest.fixture
def manager(tmp_path):
    """临时配置文件上的 ConfigManager 实例"""
    path = tmp_path / "config.toml"
    path.write_text("[ErisPulse]\nvalue = 1\n", encoding="utf-8")
    mgr = ConfigManager(config_file=str(path))
    yield mgr
    if mgr._write_timer:
        mgr._write_timer.cancel()
    mgr._watcher_stop.set()


class TestQuotedPathConstruction:
    """公共路径构造 helper"""

    def test_plain_segment_unchanged(self):
        assert quote_config_path("MyAdapter.accounts", "default") == "MyAdapter.accounts.default"

    def test_dot_segment_quoted(self):
        assert quote_config_path("MyAdapter.accounts", "a.b") == 'MyAdapter.accounts."a.b"'

    def test_quote_and_backslash_escaped(self):
        assert quote_config_path("", 'a"b\\c') == '"a\\"b\\\\c"'

    def test_quoted_base_preserved(self):
        assert quote_config_path('X."a.b"', "c.d") == 'X."a.b"."c.d"'


class TestQuotedPathReadWrite:
    """引号段读写：单键往返 / 枚举 / 删除 / 转义 / 延迟队列"""

    def test_set_get_single_key_roundtrip(self, manager):
        """账户名含点：set 后 get 命中同一单键（不拆嵌套）"""
        key = quote_config_path("MyAdapter.accounts", "a.b")
        assert manager.setConfig(key, {"bot_id": "1"}, immediate=True)

        assert manager.getConfig(key) == {"bot_id": "1"}
        assert manager.getConfig("MyAdapter.accounts") == {"a.b": {"bot_id": "1"}}
        data = _toml_loads(manager)
        assert data["MyAdapter"]["accounts"]["a.b"]["bot_id"] == "1"

    def test_delete_removes_single_key(self, manager):
        """删可删：引号段删除后键消失，落盘文本不残留"""
        key = quote_config_path("MyAdapter.accounts", "a.b")
        manager.setConfig(key, {"bot_id": "1"}, immediate=True)
        manager.setConfig("MyAdapter.accounts.plain", {"bot_id": "2"}, immediate=True)

        assert set(manager.getConfig("MyAdapter.accounts")) == {"a.b", "plain"}
        assert manager.delConfig(key, immediate=True) is True
        assert manager.getConfig(key) is None
        assert set(manager.getConfig("MyAdapter.accounts")) == {"plain"}
        assert '"a.b"' not in Path(manager.CONFIG_FILE).read_text(encoding="utf-8")
        assert manager.delConfig(key, immediate=True) is False

    def test_escape_roundtrip(self, manager):
        """键段含引号与反斜杠：落盘转义后可无损读回"""
        name = 'a"b\\c.d'
        key = quote_config_path("MyAdapter.accounts", name)
        manager.setConfig(key, {"bot_id": "9"}, immediate=True)

        assert manager.getConfig(key) == {"bot_id": "9"}
        data = _toml_loads(manager)
        assert data["MyAdapter"]["accounts"][name]["bot_id"] == "9"

    def test_delayed_queue_view_and_flush(self, manager):
        """延迟写入队列：get 叠加视图、全量快照键为单键、刷盘后仍可读"""
        key = quote_config_path("MyAdapter.accounts", "a.b")
        manager.setConfig(key, {"bot_id": "7"})

        assert manager.getConfig(key) == {"bot_id": "7"}
        assert manager.getAllConfig()["MyAdapter"]["accounts"]["a.b"] == {"bot_id": "7"}
        manager.force_save()
        assert manager.getConfig(key) == {"bot_id": "7"}

    def test_plain_path_still_nested(self, manager):
        """常规裸键路径语义不变：点分仍按层级拆分"""
        manager.setConfig("Plain.a.b", 1, immediate=True)
        assert manager.getConfig("Plain.a.b") == 1
        assert manager.getConfig("Plain") == {"a": {"b": 1}}
        assert manager.delConfig("Plain.a.b", immediate=True) is True
        assert manager.getConfig("Plain.a.b") is None


class TestQuotedStatusKeys:
    """platform / module 状态键含点"""

    def test_module_status_key_with_dot(self, manager):
        key = quote_config_path(CONFIG_KEY_MODULES_STATUS, "my.module")
        manager.setConfig(key, False, immediate=True)

        assert manager.getConfig(key) is False
        assert manager.getConfig(CONFIG_KEY_MODULES_STATUS) == {"my.module": False}

    def test_adapter_status_key_with_dot(self, manager):
        key = quote_config_path(CONFIG_KEY_ADAPTER_STATUS, "my.platform")
        manager.setConfig(key, True, immediate=True)

        assert manager.getConfig(key) is True
        assert manager.getConfig(CONFIG_KEY_ADAPTER_STATUS) == {"my.platform": True}


class TestMasterPlatformKey:
    """master 平台键（``master.users.<platform>``）落盘往返"""

    def test_update_erispulse_config_roundtrip(self, manager):
        with patch(
            "ErisPulse.runtime.frame_config._get_config_service", return_value=manager
        ):
            assert update_erispulse_config(
                {"master": {"users": {"my.platform": ["123"]}}}
            )
        manager.force_save()

        assert manager.getConfig("ErisPulse.master.users") == {"my.platform": ["123"]}
        data = _toml_loads(manager)
        assert data["ErisPulse"]["master"]["users"]["my.platform"] == ["123"]


class TestAdapterAccountsWithDot:
    """适配器账户管理：账户名含点可建 / 读 / 列 / 删"""

    def _make_adapter(self):
        @dataclass
        class BotConfig:
            bot_id: str = ""
            enabled: bool = True
            token: str = ""

        class DottedAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint, **params):
                return {"status": "ok"}

        return DottedAdapter()

    def test_account_crud(self, manager, monkeypatch):
        from ErisPulse.Core.Bases import adapter as adapter_module

        monkeypatch.setattr(adapter_module, "config_mgr", manager)
        adapter = self._make_adapter()
        adapter.accounts = {"a.b": adapter.AccountConfigClass(bot_id="")}
        manager.force_save()

        # 列：账户名整体作为键
        assert list(adapter.accounts) == ["a.b"]

        # 写：运行期识别 bot_id 落到引号段
        adapter.update_bot_id("a.b", "42")
        manager.force_save()
        stored = manager.getConfig(
            quote_config_path(adapter._get_config_key(), "accounts")
        )
        assert stored["a.b"]["bot_id"] == "42"
        text = Path(manager.CONFIG_FILE).read_text(encoding="utf-8")
        assert "[DottedAdapter.accounts.a.b]" not in text

        # 删：单键删除后账户消失
        assert manager.delConfig(
            quote_config_path(adapter._get_config_key(), "accounts", "a.b"),
            immediate=True,
        )
        assert adapter.accounts == {}
