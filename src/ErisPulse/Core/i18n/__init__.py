"""
ErisPulse 国际化模块

提供多语言支持，支持自动检测用户语言环境并按就近原则映射到支持的语言。

{!--< tips >!--}
1. 框架内部和外部的模块都通过 i18n.t() 获取翻译文本
2. 支持的语言: zh-CN (简体中文), zh-TW (繁体中文), en (英文), ja (日文), ru (俄文)
3. 自动检测语言环境，也可手动设置: i18n.set_language("en")
4. 外部模块可通过 i18n.register() 注册自己的翻译
{!--< /tips >!--}
"""

import json
import locale as _locale_module
import os
import sys
import threading
from pathlib import Path
import weakref
from collections.abc import Callable
from typing import Any

from .constants import (
    DEFAULT_LANGUAGE,
    FALLBACK_LANGUAGE,
    SUPPORTED_LANGUAGES,
)
from ..constants import EVENT_I18N_LANGUAGE_CHANGED


_active_managers: "weakref.WeakSet[I18nManager]" = weakref.WeakSet()


def on_language_config_changed(data: Any) -> None:
    """
    配置写入事件的语言缓存失效广播（模块级，由 config 侧订阅转发）

    遍历全部活跃实例执行失效——覆盖非单例实例（测试/工具构造）。

    :param data: 事件数据（含 ``key`` 的 dict，或任意载荷）

    {!--< internal-use >!--}
    由 Core/__init__ 装配点订阅 config.set / config.updated 后转发。
    {!--< /internal-use >!--}
    """
    for manager in list(_active_managers):
        manager.on_language_config_changed(data)


class I18nManager:
    """
    国际化管理器

    负责语言检测、翻译查找和翻译注册。

    语言检测优先级:
    1. 手动通过 set_language() 设置的语言
    2. 环境变量 ERISPULSE_LANG（临时覆盖）
    3. 全局持久化设置（epsdk i18n 写入 ~/.erispulse/cli_state.json）
    4. 配置项 ErisPulse.i18n.language（"auto" 表示自动检测）
    5. 系统默认 locale (locale.getdefaultlocale)
    6. 默认语言 (zh-CN)

    就近映射规则:
    - zh-TW, zh-HK, zh-MO, zh-Hant -> zh-TW (繁体中文)
    - zh-CN, zh-SG, zh-MY, zh-Hans, zh 及其他 zh* -> zh-CN (简体中文)
    - en, en-US, en-GB 及其他 en* -> en
    - ja, ja-JP 及其他 ja* -> ja
    - ru, ru-RU 及其他 ru* -> ru
    - 其他未识别的语言 -> 默认语言
    """

    # 精确匹配表: 完整 locale code -> 支持的语言
    # 仅处理会被映射的，其他通过主标签推导
    _LOCALE_EXACT_MAP = {
        # 简体中文
        "zh-cn": "zh-CN",
        "zh-hans": "zh-CN",
        "zh-sg": "zh-CN",
        "zh-my": "zh-CN",
        "chs": "zh-CN",
        "zh": "zh-CN",
        # 繁体中文
        "zh-tw": "zh-TW",
        "zh-hant": "zh-TW",
        "zh-hk": "zh-TW",
        "zh-mo": "zh-TW",
        "cht": "zh-TW",
        # 英文
        "en": "en",
        "en-us": "en",
        "en-gb": "en",
        "en-au": "en",
        "en-ca": "en",
        "en-nz": "en",
        "en-ie": "en",
        "en-za": "en",
        "en-in": "en",
        # 日文
        "ja": "ja",
        "ja-jp": "ja",
        # 俄文
        "ru": "ru",
        "ru-ru": "ru",
        "ru-by": "ru",
        "ru-kz": "ru",
    }

    # 繁体中文地区/脚本标识
    _TRADITIONAL_ZH_INDICATORS = {"tw", "hk", "mo", "hant", "cht"}

    # 主标签映射
    _PRIMARY_TAG_MAP = {
        "en": "en",
        "ja": "ja",
        "ru": "ru",
    }

    def __init__(self):
        self._lock = threading.RLock()
        self._current_lang: str | None = None
        # 生效语言解析缓存：热路径上每次 t() 不再打开全局状态文件。
        # 失效信号：全局状态文件 mtime 变化（含文件删除）/ set_language /
        # ErisPulse.i18n.* 配置写入（lifecycle config.set）与外部配置重载（config.updated）。
        # ERISPULSE_LANG 环境变量不缓存，保持运行中修改即时生效。
        self._eff_lang_cache: str | None = None
        _active_managers.add(self)
        # 语言来源槽：由 config 侧注入（读取 ErisPulse.i18n.language 的回调）
        # ——i18n 不回看 config，避免顶层互引环；None = 未注入（仅自动检测）
        self._language_source: Callable[[], Any] | None = None
        self._eff_lang_state_mtime: float | None = None
        self._config_hook_registered = False
        self._translations: dict[str, dict[str, str]] = {}
        # 已加载内置翻译的语言集合（懒加载水位）：启动只装当前语言 + en 兜底，
        # 其余语言首次消费（t() 查询 / set_language 切换 / has_translation）时
        # 经 locales 包按需导入并缓存，降低常驻内存与启动开销
        self._builtin_loaded: set[str] = set()
        self._domains: dict[
            str, set[str]
        ] = {}  # domain -> set of keys (for unregister)
        # domain -> 注册时的归属 owner（模块名 / 平台名；无归属上下文为 None）。
        # 归属审计按 owner 计数，显式自定义 domain 的词条归到注册它的 owner 名下
        self._domain_owners: dict[str, str | None] = {}
        # 初始检测语言（先检测后加载：启动即装齐 检测语言 + en 兜底）
        self._detected_lang = self._detect_language()
        # 加载内置翻译
        self._load_builtin_translations()

    # ==================== 内置翻译加载 ====================

    def _load_builtin_translations(self) -> None:
        """
        加载框架内置翻译数据（懒加载模式）

        启动仅加载当前生效语言与回退语言（en）；其余支持语言首次被消费时
        由 :meth:`_ensure_builtin_loaded` 按需导入并缓存。外部注册的翻译域
        不受影响（与内置表合并在同一语言字典中）。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        for lang_code in {self._get_effective_language(), FALLBACK_LANGUAGE}:
            self._ensure_builtin_loaded(lang_code)

    def _ensure_builtin_loaded(self, lang: str) -> None:
        """
        确保指定语言的内置翻译已加载（首次用时导入并缓存）

        已加载（含已确认为空）的语言直接返回；加载与登记在锁内完成，
        并发触发时双重检查避免重复导入。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :param lang: 语言代码（未知语言按空表缓存负结果）
        """
        if lang in self._builtin_loaded:
            return
        from . import locales as _locales_pkg

        data = _locales_pkg.get_translations(lang)
        with self._lock:
            if lang in self._builtin_loaded:
                return
            if lang not in self._translations:
                self._translations[lang] = {}
            if data:
                self._translations[lang].update(data)
            self._builtin_loaded.add(lang)

    # ==================== 语言检测 ====================

    def _resolve_nearest(self, locale_str: str) -> str:
        """
        将任意 locale 字符串映射到最近的支持语言

        :param locale_str: locale 字符串，如 "zh_TW.UTF-8", "en_US", "ja"
        :return: 支持的语言代码

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if not locale_str:
            return DEFAULT_LANGUAGE

        locale_str = str(locale_str)
        # 标准化: 移除编码后缀，统一分隔符
        normalized = locale_str.strip().split(".")[0]
        normalized = normalized.replace("_", "-")
        key = normalized.lower()

        # 精确匹配
        if key in self._LOCALE_EXACT_MAP:
            return self._LOCALE_EXACT_MAP[key]

        parts = normalized.split("-")
        primary = parts[0].lower()

        # 中文特殊处理
        if primary == "zh":
            if len(parts) > 1:
                region = parts[1].lower()
                if region in self._TRADITIONAL_ZH_INDICATORS:
                    return "zh-TW"
            return "zh-CN"

        # 其他语言按主标签映射
        if primary in self._PRIMARY_TAG_MAP:
            return self._PRIMARY_TAG_MAP[primary]

        return DEFAULT_LANGUAGE

    def _detect_language(self) -> str:
        """
        自动检测用户语言环境（跨平台）

        检测顺序:
        Windows:
        1. Windows API: GetUserDefaultLocaleName
        2. 环境变量 LANGUAGE / LC_ALL / LC_MESSAGES / LANG
        3. locale.getlocale() / locale.getdefaultlocale()

        Unix/macOS:
        1. 环境变量 LANGUAGE / LC_ALL / LC_MESSAGES / LANG
        2. locale.getlocale() / locale.getdefaultlocale()

        :return: 检测到的支持语言代码

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        is_windows = sys.platform == "win32"

        # 0. 专用环境变量 ERISPULSE_LANG（最高优先级，用于测试和运维）
        erispulse_lang = os.environ.get("ERISPULSE_LANG", "")
        if erispulse_lang:
            return self._resolve_nearest(erispulse_lang)

        # Windows: 优先使用系统 API（环境变量 LANG 可能被 Git Bash 等工具覆盖）
        if is_windows:
            win_locale = self._detect_windows_locale()
            if win_locale:
                return self._resolve_nearest(win_locale)

        # 环境变量（Unix 主要方式，Windows 备选）
        for env_var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
            env_val = os.environ.get(env_var, "")
            if env_val:
                # LANGUAGE 可能是冒号分隔的列表，取第一个
                first = env_val.split(":")[0].strip()
                if first:
                    return self._resolve_nearest(first)

        # Windows: 尝试更多 locale 获取方式
        if is_windows:
            # locale.getlocale() 可能返回如 ('Chinese (Simplified)_China', '936')
            try:
                loc = _locale_module.getlocale()
                if loc and loc[0] and loc[0] != "C":
                    resolved = self._resolve_windows_locale_name(loc[0])
                    if resolved:
                        return resolved
            except Exception:
                pass

        # locale.getlocale() (当前 locale 设置)
        try:
            loc = _locale_module.getlocale()
            if loc and loc[0] and loc[0] != "C":
                return self._resolve_nearest(loc[0])
        except Exception:
            pass

        # locale.getdefaultlocale() (Python 3.11+ 废弃，但作为兼容层)
        try:
            loc = _locale_module.getdefaultlocale()
            if loc and loc[0] and loc[0] != "C":
                return self._resolve_nearest(loc[0])
        except Exception:
            pass

        return DEFAULT_LANGUAGE

    @staticmethod
    def _resolve_windows_locale_name(locale_name: str) -> str | None:
        """
        将 Windows locale 名称（如 'Chinese (Simplified)_China'）映射到支持语言

        locale.getlocale() 在 Windows 上可能返回语言全称而非代码

        :param locale_name: Windows locale 名称
        :return: 支持的语言代码或 None

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        name_lower = locale_name.lower()

        # 中文
        if "chinese" in name_lower or "中文" in locale_name:
            if "simplified" in name_lower or "简体" in locale_name:
                return "zh-CN"
            if (
                "traditional" in name_lower
                or "繁體" in locale_name
                or "繁体" in locale_name
                or "taiwan" in name_lower
                or "hong kong" in name_lower
                or "macau" in name_lower
                or "台灣" in locale_name
                or "台湾" in locale_name
            ):
                return "zh-TW"
            # 默认简体
            return "zh-CN"

        # 英文
        if "english" in name_lower:
            return "en"

        # 日文
        if "japanese" in name_lower or "日本語" in locale_name:
            return "ja"

        # 俄文
        if "russian" in name_lower or "Русский" in locale_name:
            return "ru"

        return None

    @staticmethod
    def _detect_windows_locale() -> str | None:
        """
        通过 Windows API 检测用户默认 locale

        使用 GetUserDefaultLocaleName / GetSystemDefaultLocaleName 获取
        BCP 47 格式的 locale 名称（如 "zh-CN", "en-US"）

        :return: locale 字符串或 None

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        try:
            import ctypes

            # LOCALE_NAME_USER_DEFAULT = 0x01 on older Windows
            # GetUserDefaultLocaleName 返回 BCP 47 格式
            buf = ctypes.create_unicode_buffer(85)
            # 尝试 GetUserDefaultLocaleName
            res = ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85)
            if res > 0 and buf.value:
                return buf.value
        except Exception:
            pass

        # 备选: 通过 GetLocaleInfoW 获取语言 ID 再转换
        try:
            import ctypes

            # LOCALE_USER_DEFAULT = 0x0400 (0x0000 | 0x0400)
            # LOCALE_SISO639LANGNAME = 0x0059, LOCALE_SISO3166CTRYNAME = 0x005A
            # 获取语言代码 (ISO 639)
            lang_buf = ctypes.create_unicode_buffer(9)
            ctry_buf = ctypes.create_unicode_buffer(9)

            # 0x0400 = LOCALE_USER_DEFAULT
            if ctypes.windll.kernel32.GetLocaleInfoW(
                0x0400, 0x0059, lang_buf, 9
            ) and ctypes.windll.kernel32.GetLocaleInfoW(0x0400, 0x005A, ctry_buf, 9):
                lang = lang_buf.value.strip()
                ctry = ctry_buf.value.strip()
                if lang:
                    if ctry:
                        return f"{lang}-{ctry}"
                    return lang
        except Exception:
            pass

        return None

    def _get_effective_language(self) -> str:
        """
        获取当前生效的语言

        优先级: 手动设置 > ERISPULSE_LANG 环境变量 > 全局持久化设置 > 配置项 > 检测到的语言

        配置值为 "auto" 时使用自动检测的语言。

        除手动设置与环境变量外走解析缓存：以全局状态文件的 mtime 为失效信号，
        避免每次调用都打开并解析 ``~/.erispulse/cli_state.json``（热路径成本）；
        外部修改（如另一进程执行 ``epsdk i18n``）通过 mtime 变化即时感知，
        进程内 ``ErisPulse.i18n.*`` 配置写入通过 lifecycle 事件失效缓存。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if self._current_lang is not None:
            return self._current_lang

        self._ensure_config_invalidation_hook()

        # 环境变量 ERISPULSE_LANG（临时覆盖，用于测试/运维）——不缓存，保持即时生效
        erispulse_lang = os.environ.get("ERISPULSE_LANG", "")
        if erispulse_lang:
            return self._resolve_nearest(erispulse_lang)

        # 解析缓存：mtime 未变化的直接命中（含文件不存在 → None 的稳定状态）
        state_path = self._global_state_path()
        try:
            state_mtime: float | None = state_path.stat().st_mtime
        except OSError:
            state_mtime = None
        if self._eff_lang_cache is not None and state_mtime == self._eff_lang_state_mtime:
            return self._eff_lang_cache

        # 全局持久化设置（epsdk i18n 写入，所有项目共享）
        global_lang = self._load_global_language() if state_mtime is not None else None
        if global_lang:
            lang = global_lang
        else:
            # 项目配置项
            lang = None
            # 项目配置的语言经 source 槽注入（config 侧注册）——i18n 不回看
            # config，避免 config ⇄ i18n 顶层互引环
            try:
                if self._language_source is not None:
                    cfg_lang = self._language_source()
                    if cfg_lang and isinstance(cfg_lang, str):
                        # "auto" 表示使用自动检测的语言
                        if cfg_lang.lower() == "auto":
                            lang = self._detected_lang
                        else:
                            lang = self._resolve_nearest(cfg_lang)
            except Exception:
                pass
            if lang is None:
                lang = self._detected_lang

        with self._lock:
            self._eff_lang_cache = lang
            self._eff_lang_state_mtime = state_mtime
        return lang

    def set_language_source(self, provider: Callable[[], Any] | None) -> None:
        """
        注册语言来源回调（由 config 侧反向注入）

        注册后 ``_get_effective_language`` 读取项目配置语言时经该回调获取，
        i18n 不再直接 import config（避免 config ⇄ i18n 顶层互引环）。

        :param provider: 返回 ``ErisPulse.i18n.language`` 值的回调（None 卸载）

        {!--< internal-use >!--}
        由 config 模块在初始化后调用；生态代码无需使用。
        {!--< /internal-use >!--}

        :example:
        >>> i18n.set_language_source(lambda: config.getConfig("ErisPulse.i18n.language"))
        """
        self._language_source = provider

    def set_event_emitter(self, emitter: Callable[[str, dict[str, Any]], None] | None) -> None:
        """
        注册事件发射回调（由 config 侧反向注入）

        语言切换事件（``i18n.language.changed``）经该回调转发到生命周期总线，
        i18n 不直接 import lifecycle（避免 i18n ⇄ lifecycle 互引环）。

        :param emitter: ``emitter(event, payload)`` 形式的转发回调（None 卸载）

        {!--< internal-use >!--}
        由 config 模块在初始化后调用；生态代码无需使用。
        {!--< /internal-use >!--}
        """
        self._event_emitter = emitter

    def _ensure_config_invalidation_hook(self) -> None:
        """
        注册配置写入对语言缓存的失效监听

        惰性注册一次；监听 ``config.set`` / ``config.updated`` 两类事件。
        订阅动作由 config 侧代为完成（config 订阅后转发调用本方法）——
        i18n 不直接 import lifecycle，避免 i18n ⇄ lifecycle 互引环。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        self._config_hook_registered = True

    def on_language_config_changed(self, data: Any) -> None:
        """
        配置事件回调：ErisPulse.i18n.* 写入或外部配置重载时清除语言缓存

        :param data: 事件数据（含 ``key`` 的 dict，或任意载荷）

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        try:
            key = data.get("key", "") if isinstance(data, dict) else ""
            if not key or key.startswith("ErisPulse.i18n"):
                with self._lock:
                    self._eff_lang_cache = None
        except Exception:
            pass

    @staticmethod
    def _global_state_path() -> Path:
        """
        全局状态文件路径

        :return: Path 全局状态文件路径 (~/.erispulse/cli_state.json)

        {!--< internal-use >!--}
        与 CLI 的 i18n 共享同一文件，作为跨项目的语言持久化位置
        {!--< /internal-use >!--}
        """
        return Path.home() / ".erispulse" / "cli_state.json"

    def _load_global_language(self) -> str | None:
        """
        从全局状态文件读取持久化的语言选择

        :return: 语言代码或 None

        {!--< internal-use >!--}
        读取失败或未设置时返回 None，不影响后续优先级
        {!--< /internal-use >!--}
        """
        try:
            with self._global_state_path().open(encoding="utf-8") as f:
                state = json.load(f)
            lang = state.get("language")
            if lang and isinstance(lang, str):
                return self._resolve_nearest(lang)
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            pass
        return None

    # ==================== 公开 API ====================

    def set_language(self, lang: str, *, persist: bool = True) -> None:
        """
        手动设置当前语言，可选中写入全局持久化

        :param lang: 语言代码，如 "zh-CN", "en", "ja", "ru"
        会自动按就近原则映射到支持的语言。
        :param persist: 是否写入 `~/.erispulse/cli_state.json` 全局生效
            （默认 True，等效于 `epsdk i18n`）；False 时仅当前进程
            临时生效，不改变持久化语言设置（例如 CLI 配置向导同步
            只读上下文时使用）。如需临时覆盖，也可使用环境变量
            `ERISPULSE_LANG`

        :example:
        >>> i18n.set_language("en")
        >>> i18n.set_language("zh-TW")  # 繁体中文
        >>> i18n.set_language("en", persist=False)  # 仅本次进程
        """
        resolved = self._resolve_nearest(lang)
        # 懒加载：切换到的语言若尚未加载内置翻译，立即按需导入
        # （language.changed 事件监听者随后的 t() 查询即可直接命中）
        self._ensure_builtin_loaded(resolved)
        with self._lock:
            previous = self._current_lang
            self._current_lang = resolved
            self._eff_lang_cache = None  # persist 写全局文件后使解析缓存失效
        if persist:
            self._persist_global_language(resolved)
        if resolved != previous:
            self._emit_language_changed(resolved, previous)

    def _emit_language_changed(self, language: str, previous: str | None) -> None:
        """
        发出语言切换事件（``i18n.language.changed``）

        :param language: 切换后的语言代码
        :param previous: 切换前的语言代码（进程首个语言设置时为 None）

        {!--< internal-use >!--}
        事件失败静默跳过，不影响语言切换本身。
        {!--< /internal-use >!--}
        """
        try:
            if self._event_emitter is not None:
                self._event_emitter(
                    EVENT_I18N_LANGUAGE_CHANGED,
                    {"language": language, "previous": previous},
                )
        except Exception:
            pass

    def _persist_global_language(self, lang: str) -> None:
        """
        将语言选择写入全局状态文件

        :param lang: 已解析的语言代码

        {!--< internal-use >!--}
        与 CLI i18n 的 _persist_language 写入同一文件，覆盖 language 键
        {!--< /internal-use >!--}
        """
        try:
            state_path = self._global_state_path()
            state_path.parent.mkdir(parents=True, exist_ok=True)
            # 读取现有状态，保留其它键（如 lang_hint_count）
            state = {}
            try:
                with state_path.open(encoding="utf-8") as f:
                    state = json.load(f)
            except (FileNotFoundError, json.JSONDecodeError):
                pass
            state["language"] = lang
            with state_path.open("w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def get_language(self) -> str:
        """
        获取当前生效的语言代码

        :return: str 语言代码，如 "zh-CN", "en"
        """
        return self._get_effective_language()

    def get_supported_languages(self) -> list[str]:
        """
        获取所有支持的语言列表

        :return: list[str] 支持的语言代码列表
        """
        return list(SUPPORTED_LANGUAGES)

    def reset_language(self) -> None:
        """
        重置为自动检测的语言（清除手动设置），并重新检测环境
        """
        with self._lock:
            self._current_lang = None
            self._detected_lang = self._detect_language()

    def t(self, key: str, /, default: str | None = None, **kwargs: Any) -> str:
        """
        获取翻译文本

        :param key: str 翻译键，如 "core.sdk.init.starting"
        :param default: str 默认值，当翻译不存在时返回。默认为 None（返回 key 本身）
        :param kwargs: 格式化参数，如 t("key", name="world") 会填充 {name}
        :return: str 翻译后的文本

        :example:
        >>> i18n.t("core.sdk.init.starting")
        >>> i18n.t("core.adapter.load_failed", platform="OneBot")
        >>> i18n.t("my_module.welcome", default="Welcome!")
        """
        lang = self._get_effective_language()

        text = self._lookup(key, lang)

        if text is None:
            # 回退到回退语言
            if lang != FALLBACK_LANGUAGE:
                text = self._lookup(key, FALLBACK_LANGUAGE)

        if text is None:
            # 回退到默认语言
            if lang != DEFAULT_LANGUAGE and FALLBACK_LANGUAGE != DEFAULT_LANGUAGE:
                text = self._lookup(key, DEFAULT_LANGUAGE)

        if text is None:
            return default if default is not None else key

        # 格式化
        if kwargs:
            try:
                return text.format(**kwargs)
            except (KeyError, IndexError):
                return text

        return text

    def gettext(self, key: str, /, default: str | None = None, **kwargs: Any) -> str:
        """
        t() 的别名，兼容 gettext 风格

        :param key: str 翻译键
        :param default: str 默认值
        :param kwargs: 格式化参数
        :return: str 翻译后的文本
        """
        return self.t(key, default, **kwargs)

    def _lookup(self, key: str, lang: str) -> str | None:
        """
        在指定语言中查找翻译键（未加载的内置语言按需导入）

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        self._ensure_builtin_loaded(lang)
        lang_dict = self._translations.get(lang)
        if lang_dict is None:
            return None
        return lang_dict.get(key)

    # ==================== 翻译注册 API ====================

    def register(
        self, lang: str, translations: dict[str, str], domain: "str | None" = None
    ) -> None:
        """
        注册翻译文本（供外部模块使用）

        :param lang: str 语言代码，如 "en", "zh-CN"（会按就近原则映射）
        :param translations: dict[str, str] 翻译键值对，如 {"my_module.welcome": "Welcome!"}
        :param domain: str | None 域名，用于区分不同模块的翻译并支持卸载清理；
                      缺省时自动取当前归属 owner（模块名/平台名），无归属上下文
                      才落入 "app"。模块显式传 domain 时请与模块名一致，
                      否则卸载时词条无法按 owner 清理。

        :example:
        >>> # 模块内注册：domain 自动归属本模块，卸载时自动清理
        >>> i18n.register("zh-CN", {"mybot.welcome": "欢迎使用机器人"})
        >>> i18n.register("en", {
        ...     "mybot.welcome": "Welcome to the bot",
        ...     "mybot.goodbye": "Goodbye",
        ... }, domain="mybot")
        """
        from ...runtime.context import current_owner

        owner = current_owner.get()
        if domain is None:
            domain = owner or "app"
        resolved = self._resolve_nearest(lang)
        with self._lock:
            if resolved not in self._translations:
                self._translations[resolved] = {}
            self._translations[resolved].update(translations)

            # 记录域的键，便于卸载
            if domain not in self._domains:
                self._domains[domain] = set()
            self._domains[domain].update(translations.keys())
            if self._domain_owners.get(domain) is None:
                self._domain_owners[domain] = owner

    def unregister_domain(self, domain: str) -> None:
        """
        卸载指定域的所有翻译

        :param domain: str 域名

        :example:
        >>> i18n.unregister_domain("mybot")
        """
        with self._lock:
            keys = self._domains.pop(domain, set())
            self._domain_owners.pop(domain, None)
            for key in keys:
                for lang_dict in self._translations.values():
                    lang_dict.pop(key, None)

    def has_translation(self, key: str, lang: str | None = None) -> bool:
        """
        检查翻译键是否存在

        :param key: str 翻译键
        :param lang: str 指定语言，默认为当前语言
        :return: bool 是否存在翻译
        """
        if lang is None:
            lang = self._get_effective_language()
        resolved = self._resolve_nearest(lang)
        self._ensure_builtin_loaded(resolved)
        return key in self._translations.get(resolved, {})

    def reload(self) -> None:
        """
        重新加载内置翻译并重新检测语言
        """
        with self._lock:
            self._translations.clear()
            self._domains.clear()
            self._domain_owners.clear()
            self._builtin_loaded.clear()
            self._detected_lang = self._detect_language()
            self._load_builtin_translations()


# ==================== 模块级单例 ====================

i18n: I18nManager = I18nManager()


def set_language_source(provider: Callable[[], Any] | None) -> None:
    """
    注册语言来源回调（模块级便捷入口，转发到 :class:`I18nManager`）

    由 config 模块初始化后调用，注入读取 ``ErisPulse.i18n.language`` 的回调；
    i18n 不直接 import config，断开 config ⇄ i18n 顶层互引环。

    :param provider: 返回语言配置值的回调（None 卸载）
    """
    i18n.set_language_source(provider)


def set_event_emitter(emitter: Callable[[str, dict[str, Any]], None] | None) -> None:
    """
    注册语言变更事件发射回调（模块级便捷入口，转发到 :class:`I18nManager`）

    由 Core 装配点注入（``lifecycle.emit_sync``），i18n 不直接 import
    lifecycle，断开 i18n ⇄ lifecycle 顶层互引环。

    :param emitter: ``emitter(event, payload)`` 形式的发射回调（None 卸载）
    """
    i18n.set_event_emitter(emitter)


# 活跃 I18nManager 实例表（弱引用）：配置事件失效广播覆盖所有实例
# （含测试/工具构造的非单例实例）
__all__ = ["I18nManager", "i18n", "on_language_config_changed", "set_event_emitter", "set_language_source"]
