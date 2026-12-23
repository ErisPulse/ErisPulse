"""
国际化模块单元测试

测试I18nManager的语言检测、就近映射、翻译查找和注册功能
"""

import os
from unittest.mock import patch

import pytest

from ErisPulse.Core.i18n import I18nManager
from ErisPulse.runtime.context import owner_scope

# ==================== I18nManager 基础测试 ====================


class TestI18nManager:
    """国际化管理器测试类"""

    @pytest.fixture
    def i18n_manager(self):
        """创建国际化管理器实例"""
        manager = I18nManager()
        yield manager

    # ==================== 语言检测测试 ====================

    def test_supported_languages(self, i18n_manager):
        """测试支持的语言列表"""
        langs = i18n_manager.get_supported_languages()
        assert "zh-CN" in langs
        assert "zh-TW" in langs
        assert "en" in langs
        assert "ja" in langs
        assert "ru" in langs
        assert len(langs) == 5

    def test_set_and_get_language(self, i18n_manager):
        """测试手动设置语言"""
        i18n_manager.set_language("en")
        assert i18n_manager.get_language() == "en"

        i18n_manager.set_language("zh-TW")
        assert i18n_manager.get_language() == "zh-TW"

    def test_reset_language(self, i18n_manager):
        """测试重置语言"""
        i18n_manager.set_language("en")
        assert i18n_manager.get_language() == "en"

        i18n_manager.reset_language()
        # 重置后应该是检测到的语言
        assert i18n_manager._current_lang is None

    def test_builtin_translations_lazy_loading(self, i18n_manager):
        """内置翻译懒加载：启动仅装当前语言 + en 兜底，切换语言时按需加载"""
        current = i18n_manager.get_language()

        # 启动即装：当前语言 + en 兜底（current 为 en 时仅 en 一项）
        assert current in i18n_manager._builtin_loaded
        assert "en" in i18n_manager._builtin_loaded
        # 未用到的语言未加载
        unloaded = [lang for lang in i18n_manager.get_supported_languages() if lang not in (current, "en")]
        for lang in unloaded:
            assert lang not in i18n_manager._builtin_loaded

        # 切换语言 → 立即按需加载，翻译可查
        i18n_manager.set_language("ja", persist=False)
        assert "ja" in i18n_manager._builtin_loaded
        assert "ja" in i18n_manager._translations
        assert any(k.startswith("core.") for k in i18n_manager._translations["ja"])

        # 未加载语言的查询（has_translation）也会触发按需加载
        i18n_manager.has_translation("core.sdk.init.starting", lang="ru")
        assert "ru" in i18n_manager._builtin_loaded


    # ==================== 就近映射测试 ====================

    @pytest.mark.parametrize(
        "locale,expected",
        [
            # 简体中文
            ("zh-CN", "zh-CN"),
            ("zh-Hans", "zh-CN"),
            ("zh-SG", "zh-CN"),
            ("zh-MY", "zh-CN"),
            ("zh", "zh-CN"),
            ("chs", "zh-CN"),
            # 繁体中文
            ("zh-TW", "zh-TW"),
            ("zh-Hant", "zh-TW"),
            ("zh-HK", "zh-TW"),
            ("zh-MO", "zh-TW"),
            ("cht", "zh-TW"),
            # 英文
            ("en", "en"),
            ("en-US", "en"),
            ("en-GB", "en"),
            ("en-AU", "en"),
            # 日文
            ("ja", "ja"),
            ("ja-JP", "ja"),
            # 俄文
            ("ru", "ru"),
            ("ru-RU", "ru"),
        ],
    )
    def test_resolve_nearest(self, i18n_manager, locale, expected):
        """测试就近语言映射"""
        assert i18n_manager._resolve_nearest(locale) == expected

    def test_resolve_nearest_with_encoding(self, i18n_manager):
        """测试带编码后缀的locale映射"""
        assert i18n_manager._resolve_nearest("zh_TW.UTF-8") == "zh-TW"
        assert i18n_manager._resolve_nearest("en_US.UTF-8") == "en"
        assert i18n_manager._resolve_nearest("ja_JP.UTF-8") == "ja"

    def test_resolve_nearest_unknown(self, i18n_manager):
        """测试未知语言的映射（回退到默认语言）"""
        assert i18n_manager._resolve_nearest("fr-FR") == "zh-CN"
        assert i18n_manager._resolve_nearest("de-DE") == "zh-CN"
        assert i18n_manager._resolve_nearest("ko-KR") == "zh-CN"

    def test_resolve_nearest_empty(self, i18n_manager):
        """测试空字符串的映射"""
        assert i18n_manager._resolve_nearest("") == "zh-CN"
        assert i18n_manager._resolve_nearest(None) == "zh-CN"

    # ==================== 翻译查找测试 ====================

    def test_translation_exists(self, i18n_manager):
        """测试翻译键存在"""
        i18n_manager.set_language("zh-CN")
        text = i18n_manager.t("core.sdk.init.starting")
        assert text == "SDK 正在初始化..."

    def test_translation_english(self, i18n_manager):
        """测试英文翻译"""
        i18n_manager.set_language("en")
        text = i18n_manager.t("core.sdk.init.starting")
        assert "initializing" in text.lower()

    def test_translation_format_args(self, i18n_manager):
        """测试格式化参数"""
        i18n_manager.set_language("zh-CN")
        text = i18n_manager.t(
            "core.adapter.create_failed", platform="OneBot", error="timeout"
        )
        assert "OneBot" in text
        assert "timeout" in text

    def test_translation_missing_key(self, i18n_manager):
        """测试缺失的翻译键"""
        i18n_manager.set_language("en")
        # 不存在的键应返回键本身
        assert i18n_manager.t("nonexistent.key") == "nonexistent.key"

    def test_translation_default_value(self, i18n_manager):
        """测试默认值"""
        i18n_manager.set_language("en")
        assert i18n_manager.t("nonexistent.key", default="Default") == "Default"

    def test_translation_fallback(self, i18n_manager):
        """测试翻译回退"""
        i18n_manager.set_language("ru")
        # 俄文有翻译
        text = i18n_manager.t("core.sdk.init.starting")
        assert text is not None
        assert text != "core.sdk.init.starting"

    def test_gettext_alias(self, i18n_manager):
        """测试gettext别名"""
        i18n_manager.set_language("zh-CN")
        assert i18n_manager.gettext("core.sdk.init.starting") == i18n_manager.t(
            "core.sdk.init.starting"
        )

    def test_has_translation(self, i18n_manager):
        """测试检查翻译是否存在"""
        i18n_manager.set_language("zh-CN")
        assert i18n_manager.has_translation("core.sdk.init.starting") is True
        assert i18n_manager.has_translation("nonexistent.key") is False

    def test_key_kwarg_not_conflict(self, i18n_manager):
        """测试key=作为格式化参数不与方法参数冲突"""
        i18n_manager.set_language("zh-CN")
        # core.config.set_failed 使用 {key} 占位符
        text = i18n_manager.t("core.config.set_failed", key="mykey", error="err")
        assert "mykey" in text
        assert "err" in text

    # ==================== 注册功能测试 ====================

    def test_register_translations(self, i18n_manager):
        """测试注册自定义翻译"""
        i18n_manager.register(
            "en", {"mybot.welcome": "Welcome to my bot!"}, domain="mybot"
        )
        i18n_manager.set_language("en")
        assert i18n_manager.t("mybot.welcome") == "Welcome to my bot!"

    def test_register_multiple_languages(self, i18n_manager):
        """测试注册多语言翻译"""
        i18n_manager.register("zh-CN", {"test.hello": "你好"}, domain="test")
        i18n_manager.register("en", {"test.hello": "Hello"}, domain="test")
        i18n_manager.register("ja", {"test.hello": "こんにちは"}, domain="test")

        i18n_manager.set_language("zh-CN")
        assert i18n_manager.t("test.hello") == "你好"

        i18n_manager.set_language("en")
        assert i18n_manager.t("test.hello") == "Hello"

        i18n_manager.set_language("ja")
        assert i18n_manager.t("test.hello") == "こんにちは"

    def test_unregister_domain(self, i18n_manager):
        """测试卸载翻译域"""
        i18n_manager.register("en", {"test.key": "Test"}, domain="testdomain")
        i18n_manager.set_language("en")
        assert i18n_manager.t("test.key") == "Test"

        i18n_manager.unregister_domain("testdomain")
        assert i18n_manager.t("test.key") == "test.key"

    def test_register_nearest_mapping(self, i18n_manager):
        """测试注册时使用就近映射"""
        i18n_manager.register("en-US", {"test.nearest": "US English"}, domain="test")
        i18n_manager.set_language("en")
        assert i18n_manager.t("test.nearest") == "US English"

    def test_register_without_domain_inherits_owner(self, i18n_manager):
        """未显式传 domain：在 owner 归属上下文内注册时自动归属本模块"""
        with owner_scope("OwnerMod"):
            i18n_manager.register("en", {"ownermod.key": "from owner"})
        i18n_manager.set_language("en")

        assert i18n_manager.t("ownermod.key") == "from owner"
        assert i18n_manager._domain_owners == {"OwnerMod": "OwnerMod"}

        i18n_manager.unregister_domain("OwnerMod")
        assert i18n_manager.t("ownermod.key") == "ownermod.key"

    def test_register_without_owner_falls_to_app_domain(self, i18n_manager):
        """既无 domain 也无 owner：词条落入 app 域"""
        i18n_manager.register("en", {"appkey.key": "app text"})

        assert i18n_manager._domains["app"] == {"appkey.key"}
        assert i18n_manager._domain_owners == {"app": None}

    def test_reload_clears_custom_domains(self, i18n_manager):
        """reload 重新加载内置翻译：自定义域及其归属记录一并清空"""
        with owner_scope("ReloadMod"):
            i18n_manager.register("en", {"test.reload": "x"}, domain="ReloadMod")
        assert "ReloadMod" in i18n_manager._domains

        i18n_manager.reload()

        assert "ReloadMod" not in i18n_manager._domains
        assert i18n_manager._domain_owners == {}

    # ==================== 环境检测测试 ====================

    def test_detect_from_env_lang(self):
        """测试从环境变量检测语言"""
        with (
            # ERISPULSE_LANG 置空：套件钉子会让探测短路，须在场景内显式解除
            patch.dict(
                os.environ,
                {
                    "ERISPULSE_LANG": "",
                    "LANGUAGE": "",
                    "LC_ALL": "",
                    "LC_MESSAGES": "",
                    "LANG": "ja_JP.UTF-8",
                },
            ),
            patch.object(I18nManager, "_detect_windows_locale", return_value=None),
        ):
            manager = I18nManager()
            manager.reset_language()
            # 检测到的语言应该基于环境变量
            detected = manager._detect_language()
            assert detected == "ja"

    def test_detect_from_env_lc_all(self):
        """测试从LC_ALL检测语言"""
        with (
            patch.dict(os.environ, {"ERISPULSE_LANG": "", "LC_ALL": "ru_RU.UTF-8", "LANG": ""}),
            patch.object(I18nManager, "_detect_windows_locale", return_value=None),
        ):
            manager = I18nManager()
            detected = manager._detect_language()
            assert detected == "ru"

    def test_detect_env_priority(self):
        """测试环境变量优先级"""
        # LANGUAGE > LC_ALL > LC_MESSAGES > LANG
        with (
            patch.dict(
                os.environ,
                {
                    "ERISPULSE_LANG": "",
                    "LANGUAGE": "ja_JP.UTF-8",
                    "LC_ALL": "ru_RU.UTF-8",
                    "LANG": "en_US.UTF-8",
                },
            ),
            patch.object(I18nManager, "_detect_windows_locale", return_value=None),
        ):
            manager = I18nManager()
            detected = manager._detect_language()
            assert detected == "ja"

    def test_detect_language_list(self):
        """测试LANGUAGE变量中的语言列表"""
        with (
            patch.dict(
                os.environ,
                {
                    "LANGUAGE": "fr_FR:en_US:de_DE",
                    "LANG": "",
                    "LC_ALL": "",
                    "LC_MESSAGES": "",
                },
            ),
            patch.object(I18nManager, "_detect_windows_locale", return_value=None),
        ):
            manager = I18nManager()
            detected = manager._detect_language()
            # fr_FR 不支持，应该回退
            # 但 LANGUAGE 第一个不是 fr -> 应该继续检测
            # 实际上 fr_FR 会回退到 zh-CN (默认)
            assert detected in ["zh-CN", "en"]

    def test_windows_api_priority_over_env(self):
        """测试 Windows API 优先级高于环境变量"""
        # Windows 上 LANG=en_US 但系统语言是中文
        with (
            patch.dict(
                os.environ, {"LANG": "en_US.UTF-8", "LANGUAGE": "", "LC_ALL": ""}
            ),
            patch.object(I18nManager, "_detect_windows_locale", return_value="zh-CN"),
            patch("sys.platform", "win32"),
        ):
            manager = I18nManager()
            detected = manager._detect_language()
            assert detected == "zh-CN"

    def test_windows_locale_name_resolution(self):
        """测试 Windows locale 全称映射"""
        assert (
            I18nManager._resolve_windows_locale_name("Chinese (Simplified)_China")
            == "zh-CN"
        )
        assert I18nManager._resolve_windows_locale_name("Chinese (Taiwan)") == "zh-TW"
        assert (
            I18nManager._resolve_windows_locale_name("English (United States)") == "en"
        )
        assert I18nManager._resolve_windows_locale_name("Japanese (Japan)") == "ja"
        assert I18nManager._resolve_windows_locale_name("Russian (Russia)") == "ru"
        assert I18nManager._resolve_windows_locale_name("Unknown") is None


# ==================== 全局实例测试 ====================


class TestGlobalI18n:
    """全局i18n实例测试"""

    def test_global_instance_exists(self):
        """测试全局实例存在"""
        from ErisPulse.Core.i18n import i18n

        assert i18n is not None
        assert isinstance(i18n, I18nManager)

    def test_global_translation(self):
        """测试全局实例翻译"""
        from ErisPulse.Core.i18n import i18n

        i18n.set_language("zh-CN")
        text = i18n.t("core.sdk.init.starting")
        assert text == "SDK 正在初始化..."

    def test_sdk_i18n_attribute(self):
        """测试sdk.i18n属性"""
        from ErisPulse import sdk
        from ErisPulse.Core.i18n import i18n as global_i18n

        assert sdk.i18n is global_i18n

    def test_all_languages_have_same_keys(self):
        """测试所有语言拥有相同的键集合"""
        from ErisPulse.Core.i18n.locales import get_translations

        langs = ["zh-CN", "zh-TW", "en", "ja", "ru"]
        all_keys = {}
        for lang in langs:
            data = get_translations(lang)
            all_keys[lang] = set(data.keys())

        ref = all_keys["zh-CN"]
        for lang in langs[1:]:
            assert all_keys[lang] == ref, f"{lang} has different keys than zh-CN"


# ==================== 语言优先级测试 ====================


class TestLanguagePriority:
    """测试 _get_effective_language 的优先级链"""

    @pytest.fixture
    def manager(self):
        """创建干净的 I18nManager，无手动覆盖"""
        manager = I18nManager()
        manager._current_lang = None
        return manager

    def test_env_var_highest_after_programmatic(self, manager, tmp_path):
        """ERISPULSE_LANG 环境变量 > 全局持久化 > 项目 config > 自动检测"""
        # 写入全局状态 en
        state_path = tmp_path / "cli_state.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text('{"language": "en"}', encoding="utf-8")
        I18nManager._global_state_path = staticmethod(lambda: state_path)

        with patch.dict(os.environ, {"ERISPULSE_LANG": "ja"}):
            # env=ja 应覆盖 global=en
            assert manager._get_effective_language() == "ja"

    def test_global_over_config(self, manager, tmp_path):
        """全局持久化 > 项目 config"""
        os.environ.pop("ERISPULSE_LANG", None)
        state_path = tmp_path / "cli_state.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text('{"language": "en"}', encoding="utf-8")
        I18nManager._global_state_path = staticmethod(lambda: state_path)

        lang = manager._get_effective_language()
        # 全局 en 应生效（忽略 config 中的 auto/其他值）
        assert lang == "en"

    def test_no_global_falls_to_detected(self, manager, tmp_path):
        """无全局持久化时回退到自动检测"""
        os.environ.pop("ERISPULSE_LANG", None)
        state_path = tmp_path / "nonexistent" / "cli_state.json"
        I18nManager._global_state_path = staticmethod(lambda: state_path)

        # _load_global_language 应返回 None
        assert manager._load_global_language() is None
        # _get_effective_language 应回退（检测值可能是任意支持的语种）
        result = manager._get_effective_language()
        assert result in ("zh-CN", "zh-TW", "en", "ja", "ru")

    def test_missing_global_file_returns_none(self, manager):
        """全局状态文件不存在时 _load_global_language 应返回 None"""
        import tempfile
        from pathlib import Path

        fake_path = (
            Path(tempfile.mkdtemp()) / "definitely_nonexistent" / "cli_state.json"
        )
        I18nManager._global_state_path = staticmethod(lambda: fake_path)
        assert manager._load_global_language() is None



class TestLanguageChangedEvent:
    """语言切换事件（i18n.language.changed）回归测试"""

    def test_set_language_emits_event(self):
        """set_language 发出 i18n.language.changed 事件且载荷含前后语言"""
        from ErisPulse.Core.constants import EVENT_I18N_LANGUAGE_CHANGED
        from ErisPulse.Core.i18n import i18n
        from ErisPulse.Core.lifecycle import lifecycle

        seen = []
        lifecycle.register(EVENT_I18N_LANGUAGE_CHANGED, lambda data: seen.append(data))
        try:
            i18n.set_language("zh-CN", persist=False)
            i18n.set_language("en", persist=False)
            assert seen and seen[-1]["language"] == "en"
            assert seen[-1]["previous"] == "zh-CN"
        finally:
            lifecycle.unregister(EVENT_I18N_LANGUAGE_CHANGED)
            i18n.set_language("zh-CN", persist=False)


class TestEffectiveLanguageCache:
    """生效语言解析缓存：mtime 失效 / set_language 失效 / config.set 事件失效"""

    @pytest.fixture
    def manager(self, tmp_path, monkeypatch):
        """隔离环境：全局状态文件指向临时目录，环境变量清空"""
        m = I18nManager()
        monkeypatch.setattr(m, "_global_state_path", lambda: tmp_path / "cli_state.json")
        monkeypatch.delenv("ERISPULSE_LANG", raising=False)
        m._current_lang = None
        m._eff_lang_cache = None
        m._eff_lang_state_mtime = None
        return m

    def _write_state(self, path, lang):
        import json

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"language": lang}), encoding="utf-8")

    def test_cache_hits_without_rereading_file(self, manager):
        """mtime 未变时不重新打开全局状态文件"""
        state = manager._global_state_path()
        self._write_state(state, "en")
        first = manager._get_effective_language()
        assert first == "en"

        calls = []
        original = manager._load_global_language
        monkey_count = lambda: calls.append(1) or original()
        manager._load_global_language = monkey_count
        assert manager._get_effective_language() == "en"
        assert manager._get_effective_language() == "en"
        assert len(calls) == 0  # 缓存命中，未触发文件读取

    def test_mtime_change_invalidates(self, manager):
        """全局状态文件变化（含 mtime）后重新解析"""
        state = manager._global_state_path()
        self._write_state(state, "en")
        assert manager._get_effective_language() == "en"

        import os

        self._write_state(state, "ja")
        st = state.stat()
        os.utime(state, ns=(st.st_atime_ns + 1_000_000, st.st_mtime_ns + 1_000_000))
        assert manager._get_effective_language() == "ja"

    def test_file_removal_invalidates(self, manager, monkeypatch):
        """全局状态文件被删除后回落配置/检测语言"""
        state = manager._global_state_path()
        self._write_state(state, "en")
        assert manager._get_effective_language() == "en"

        state.unlink()
        monkeypatch.setattr(
            type(manager), "_detect_language", lambda self: "ru", raising=False
        )
        manager._detected_lang = "ru"
        assert manager._get_effective_language() == "ru"

    def test_set_language_invalidates_and_takes_priority(self, manager):
        """set_language 走 _current_lang 快路径并清除解析缓存"""
        state = manager._global_state_path()
        self._write_state(state, "en")
        assert manager._get_effective_language() == "en"

        manager.set_language("ja", persist=False)
        assert manager._get_effective_language() == "ja"
        assert manager._eff_lang_cache is None

    def test_config_set_event_invalidates(self, manager):
        """ErisPulse.i18n.* 配置写入事件清除缓存；无关 key 不清除"""
        from ErisPulse.Core.lifecycle import lifecycle

        state = manager._global_state_path()
        self._write_state(state, "en")
        assert manager._get_effective_language() == "en"
        assert manager._eff_lang_cache == "en"

        lifecycle.emit_sync("config.set", {"key": "bench.other", "old_value": 1, "new_value": 2})
        assert manager._eff_lang_cache == "en"  # 无关 key 不失效

        lifecycle.emit_sync("config.set", {"key": "ErisPulse.i18n.language", "old_value": None, "new_value": "ja"})
        assert manager._eff_lang_cache is None

    def test_env_change_takes_effect_immediately(self, manager, monkeypatch):
        """环境变量不缓存：运行中修改即时生效"""
        state = manager._global_state_path()
        self._write_state(state, "en")
        assert manager._get_effective_language() == "en"

        monkeypatch.setenv("ERISPULSE_LANG", "ru")
        assert manager._get_effective_language() == "ru"
