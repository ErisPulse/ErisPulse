"""
ErisPulse 本地插件文件夹加载器

提供本地插件目录加载：无需打包发布到 PyPI，将插件放入项目插件目录
（默认 ``plugins/``，可通过 ``ErisPulse.framework.plugins_dir`` 配置，支持多目录），
框架启动时自动发现并加载。

目录约定::

    project/
    ├── main.py
    └── plugins/                  # 默认插件目录
        ├── weather/              # 包形式模块插件（含 __init__.py）
        │   ├── __init__.py
        │   └── Core.py           # 定义 class Main(BaseModule)
        ├── my_adapter/           # 包形式适配器插件
        │   ├── __init__.py
        │   └── Core.py           # 定义 BaseAdapter 子类（推荐经 __init__ 导出）
        └── dice.py               # 单文件插件

{!--< tips >!--}
1. 单 ``.py`` 文件 → 插件名 = 文件名；子目录（含 ``__init__.py``）→ 插件名 = 目录名
2. 模块类识别：优先 ``Main``（BaseModule 子类），兼容首个 BaseModule 子类
3. 适配器类识别：优先 ``Main``（BaseAdapter 子类），兼容插件内定义/导出的
   首个 BaseAdapter 子类；由 :meth:`discover_adapters` 供适配器加载器消费
4. 与 PyPI 模块/适配器同名时**本地插件优先**（便于覆盖调试）
5. 插件与安装包模块/适配器共用同一套启用状态 / 作用域 / meta / i18n / 上下文
{!--< /tips >!--}
"""

import importlib
import importlib.util
import inspect
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..Core.constants import (
    ADAPTER_SOURCE_PLUGIN_FOLDER,
    DEFAULT_PLUGINS_DIR_NAME,
    MODULE_SOURCE_PLUGIN_FOLDER,
    SHADOW_MODULE_PREFIX,
)
from ..Core.i18n import i18n
from ..Core.logger import logger

# 默认插件目录名
DEFAULT_PLUGINS_DIR = DEFAULT_PLUGINS_DIR_NAME


class PluginFolderLoader:
    """
    本地插件文件夹加载器

    扫描插件目录、导入插件模块、识别模块类并构造与 entry-point 一致的
    ``moduleInfo`` 结构，并入 :class:`ModuleLoader` 的加载结果。
    """

    def __init__(self):
        self._loaded_paths: dict[str, Path] = {}
        self._loaded_adapter_paths: dict[str, Path] = {}
        # 单文件插件导入缓存键：插件名 → 上次成功导入时的源文件 mtime。
        # discover() 每次全量扫描（任一插件变更触发的重发现都会调用），
        # 未变更的插件经 mtime + 模块来源比对直接复用 sys.modules 中的
        # 模块对象，避免模块级代码被无关变更反复重执行
        self._import_mtimes: dict[str, float] = {}
        # 严格模式登记器（由宿主加载器注入）：本地插件的版本闸门违规同样
        # 进入 strict_mode 错误面——安装来源（PyPI / plugins 目录）不影响
        self._strict_recorder: Any = None

    def set_strict_recorder(self, recorder: Any) -> None:
        """
        注入严格模式登记器（宿主加载器在 set_strict_manager 时同步传播）

        :param recorder: StrictModeManager 实例（需提供 record_failure）
        """
        self._strict_recorder = recorder

    # ==================== 目录解析 ====================

    def get_plugins_dirs(self) -> list[Path]:
        """
        获取插件目录列表（从配置读取，相对项目根目录解析）

        :return: 插件目录 Path 列表（可能不存在）
        """
        try:
            from ..runtime import get_framework_config

            framework_config = get_framework_config()
        except Exception:
            framework_config = {}

        raw = framework_config.get("plugins_dir", DEFAULT_PLUGINS_DIR)
        if isinstance(raw, str):
            dirs = [raw]
        elif isinstance(raw, (list, tuple)):
            dirs = [str(d) for d in raw]
        else:
            dirs = [DEFAULT_PLUGINS_DIR]

        return [Path(d) for d in dirs]

    # ==================== 发现与加载 ====================

    def discover(self) -> dict[str, Any]:
        """
        扫描全部插件目录并加载插件

        :return: {插件名: 模块对象（带 moduleInfo 属性)}
        """
        results: dict[str, Any] = {}
        plugin_dirs = self.get_plugins_dirs()

        for base in plugin_dirs:
            if not base.is_dir():
                logger.trace(
                    i18n.t("loader.plugin.dir_not_found", dir=str(base))
                )
                continue

            for entry in sorted(base.iterdir()):
                name = self._plugin_name_of(entry)
                if name is None:
                    continue

                # 同名插件先到先得（跨目录重复声明时警告）
                if name in results:
                    logger.warning(
                        i18n.t("loader.plugin.duplicate", name=name)
                    )
                    continue

                module_obj = self._load_plugin(name, entry)
                if module_obj is not None:
                    results[name] = module_obj

        if results:
            logger.print_info(
                i18n.t("loader.plugin.discovered", count=len(results)), level=1
            )

        return results

    @staticmethod
    def _plugin_name_of(entry: Path) -> str | None:
        """
        {!--< internal-use >!--}
        解析插件名；不符合约定的条目返回 None

        - 单文件：必须为 .py，文件名（不含后缀）为插件名
        - 子目录：必须含 __init__.py，目录名为插件名
        - 忽略 __pycache__ 与 _ 开头的条目
        """
        if entry.name.startswith("_") or entry.name == "__pycache__":
            return None
        if entry.is_file():
            if entry.suffix != ".py":
                return None
            return entry.stem
        if entry.is_dir():
            if not (entry / "__init__.py").is_file():
                return None
            return entry.name
        return None

    def _load_plugin(self, name: str, path: Path) -> Any:
        """
        {!--< internal-use >!--}
        导入单个插件并构造 moduleInfo

        :param name: 插件名
        :param path: 插件路径（.py 文件或包目录）
        :return: 模块对象（带 moduleInfo）；加载失败返回 None
        """
        return self._guarded_load(
            name,
            lambda: self._build_plugin_info(name, path, self._import_plugin(name, path), name),
        )

    def _load_shadow_plugin(self, owner: str, path: Path) -> Any:
        """
        {!--< internal-use >!--}
        以别名键导入影子源的包目录，构造 moduleInfo

        影子源常与已安装包同名（上传同名 whl 的灰度流程）。:meth:`_import_plugin`
        的包目录分支经 ``import_module(插件名)`` 导入，同名时 ``sys.modules``
        命中已安装的旧版。本方法以 ``SHADOW_MODULE_PREFIX + owner`` 为模块键、
        按 ``__init__.py`` 的显式路径构造包规格，包内子模块经该规格的
        ``__path__`` 解析到影子目录。

        :param owner: 影子 owner 名
        :param path: 影子源的包目录（含 ``__init__.py``）
        :return: 模块对象（带 moduleInfo）；加载失败返回 None
        """
        alias = SHADOW_MODULE_PREFIX + owner

        def _import() -> Any:
            init_file = path / "__init__.py"
            if not init_file.is_file():
                raise ImportError(i18n.t("loader.plugin.shadow_not_package", path=path))
            spec = importlib.util.spec_from_file_location(
                alias, init_file, submodule_search_locations=[str(path.resolve())]
            )
            if spec is None or spec.loader is None:
                raise ImportError(i18n.t("loader.plugin.file_unloadable", path=init_file))
            module_obj = importlib.util.module_from_spec(spec)
            sys.modules[alias] = module_obj
            try:
                spec.loader.exec_module(module_obj)
            except BaseException:
                sys.modules.pop(alias, None)
                raise
            return module_obj

        return self._guarded_load(
            owner, lambda: self._build_plugin_info(owner, path, _import(), alias)
        )

    def _guarded_load(self, name: str, loader: "Callable[[], Any]") -> Any:
        """
        {!--< internal-use >!--}
        执行插件装载并统一处理装载期异常（普通插件与影子源共用）

        :param name: 插件名或影子 owner 名（用于日志）
        :param loader: 无参可调用，返回带 moduleInfo 的模块对象或 None
        :return: loader 的返回值；装载抛出 SystemExit / Exception 时返回 None
        """
        try:
            return loader()
        except SystemExit as e:
            logger.error(
                i18n.t("loader.plugin.systemexit", name=name, code=e.code)
            )
            return None
        except Exception as e:
            logger.error(
                i18n.t("loader.plugin.load_failed", name=name, error=e)
            )
            from ..runtime.diagnostics import log_diagnostic

            log_diagnostic(e, hint_key="loader.plugin.diag_hint")
            return None

    def _import_plugin(self, name: str, path: Path) -> Any:
        """
        {!--< internal-use >!--}
        导入插件模块

        - 单文件：``spec_from_file_location`` 显式路径导入；源文件 mtime
          与上次导入一致且 ``sys.modules`` 中仍是本路径导入的模块时直接
          复用（discover 全量扫描不重执行无关插件的模块级代码）
        - 包目录：将插件目录加入 sys.path 首位后 import_module
          （路径优先级保证本地包覆盖同名安装包；import 机制天然带缓存）

        :raises ImportError: 插件顶层模块名与标准库模块、或与另一来源的已导入
            模块重名（见 :meth:`_import_name_conflict`）
        """
        conflict = self._import_name_conflict(name, path)
        if conflict is not None:
            key, origin = conflict
            raise ImportError(i18n.t(key, name=name, origin=origin))

        if path.is_file():
            cached = sys.modules.get(name)
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = None
            cached_file = str(getattr(cached, "__file__", "") or "")
            if (
                cached is not None
                and cached_file
                and mtime is not None
                and self._import_mtimes.get(name) == mtime
                and Path(cached_file).resolve() == path.resolve()
            ):
                return cached
            spec = importlib.util.spec_from_file_location(name, path)
            if spec is None or spec.loader is None:
                raise ImportError(i18n.t("loader.plugin.file_unloadable", path=path))
            module_obj = importlib.util.module_from_spec(spec)
            sys.modules[name] = module_obj
            spec.loader.exec_module(module_obj)
            if mtime is not None:
                self._import_mtimes[name] = mtime
            return module_obj

        # 必须插入绝对路径：sys.path_importer_cache 以条目字面字符串为键，
        # 相对条目（如 "plugins"）的 FileFinder 在首次扫描时的 CWD 下解析后
        # 永久缓存——进程此后切换工作目录，同名条目会命中指向旧目录的陈旧
        # 查找器，插件导入静默落空（ModuleNotFoundError）。
        base_str = str(path.parent.resolve())
        if base_str not in sys.path:
            sys.path.insert(0, base_str)
        return importlib.import_module(name)

    def _import_name_conflict(self, name: str, path: Path) -> "tuple[str, str] | None":
        """
        {!--< internal-use >!--}
        判定插件顶层模块名是否与其它来源重名

        插件以目录名 / 文件名作为顶层模块名进入 ``sys.modules``：与标准库重名
        会全局遮蔽标准库；与已导入的另一来源模块重名时，包目录插件的
        ``import_module`` 取回的是那个已导入模块（插件代码不执行），单文件
        插件则直接覆盖 ``sys.modules`` 条目。本加载器此前导入过的同名插件
        （重扫 / 热重载 / 插件在目录间迁移）与任一插件目录下同名插件的残留
        （``plugins_dir`` 变更后）不算冲突，按既有导入路径重新导入。

        :param name: 插件名（即顶层模块名）
        :param path: 插件路径（.py 文件或包目录）
        :return: ``(文案键, 冲突来源)``；无冲突时为 None
        """
        if name in sys.stdlib_module_names:
            return "loader.plugin.conflicts_stdlib", name
        cached = sys.modules.get(name)
        if cached is None or name in self._loaded_paths:
            return None
        cached_file = getattr(cached, "__file__", None) or ""
        if not cached_file:
            return "loader.plugin.conflicts_imported", name
        cached_path = Path(cached_file).resolve()
        own_file = path if path.is_file() else path / "__init__.py"
        if cached_path == own_file.resolve():
            return None
        plugin_dirs = {directory.resolve() for directory in self.get_plugins_dirs()}
        if any(parent in plugin_dirs for parent in cached_path.parents):
            return None
        return "loader.plugin.conflicts_imported", cached_file

    def helper_modules(self, plugins_dir: "str | Path | None") -> "list[str]":
        """
        列出插件目录下不属于任何插件的已导入顶层模块（插件的辅助模块）

        与插件同目录的辅助模块（如 ``plugins/utils.py``）经插件 import 进入
        ``sys.modules``，不在插件 ``top_level`` 之内。purge 卸载 / 热重载时
        一并移除：辅助模块随插件回收，并重导入到磁盘上的新代码。仅匹配该
        目录直接子级的 ``.py`` 源文件；插件名（目录内可识别的插件与已登记的
        加载路径）不视为辅助模块。

        :param plugins_dir: 插件目录；None 或目录不存在时返回空列表
        :return: ``sys.modules`` 中的辅助模块名列表（按名排序）
        """
        if not plugins_dir:
            return []
        base = Path(plugins_dir)
        if not base.is_dir():
            return []
        base_resolved = base.resolve()
        plugin_names = set(self._loaded_paths)
        for entry in base.iterdir():
            plugin_name = self._plugin_name_of(entry)
            if plugin_name is not None:
                plugin_names.add(plugin_name)

        helpers: list[str] = []
        for mod_name, mod in list(sys.modules.items()):
            if "." in mod_name or mod_name in plugin_names:
                continue
            file = getattr(mod, "__file__", None)
            if not file:
                continue
            try:
                if Path(file).resolve().parent != base_resolved:
                    continue
            except OSError:
                continue
            helpers.append(mod_name)
        return sorted(helpers)

    def _build_plugin_info(
        self, name: str, path: Path, module_obj: Any, module_key: str
    ) -> Any:
        """
        {!--< internal-use >!--}
        识别模块类并构造 moduleInfo（普通插件与影子源共用）

        :param name: 注册名（插件名或影子 owner 名）
        :param path: 源路径（.py 文件或包目录）
        :param module_obj: 已导入的模块对象
        :param module_key: 模块对象在 ``sys.modules`` 中的键（写入 ``top_level``，
            purge 卸载据此清理）
        :return: 模块对象（带 moduleInfo）；无可识别的模块类时返回 None
        """
        module_class = self._find_module_class(module_obj)
        if module_class is None:
            if self._find_adapter_class(module_obj) is not None:
                # 适配器插件：由适配器加载器经 discover_adapters() 消费，
                # 模块加载侧静默跳过（误报警告会干扰用户）
                logger.trace(
                    i18n.t("loader.plugin.adapter_skip", name=name)
                )
            else:
                logger.warning(
                    i18n.t("loader.plugin.no_module_class", name=name)
                )
            return None

        from .strategy import ModuleLoadStrategy

        strategy = self._get_load_strategy(module_class)
        if isinstance(strategy, ModuleLoadStrategy) and hasattr(strategy, "_data"):
            lazy_load = strategy._data.get("lazy_load", True)
            priority = strategy._data.get("priority", 0)
            depends = strategy._data.get("depends", None) or []
        elif isinstance(strategy, dict):
            lazy_load = strategy.get("lazy_load", True)
            priority = strategy.get("priority", 0)
            depends = strategy.get("depends", None) or []
        else:
            lazy_load = True
            priority = 0
            depends = []

        from ..Core.Bases.module import BaseModule
        from .bases.loader import check_component_sdk_version, resolve_min_sdk_version

        is_base_module = inspect.isclass(module_class) and issubclass(
            module_class, BaseModule
        )

        # 运行时最低 SDK 版本检查：不满足时明确报错并跳过（声明缺失则放行）
        declared_sdk = resolve_min_sdk_version(module_class, name=name)
        if declared_sdk and not check_component_sdk_version(
            name,
            "module",
            module_class,
            strict_recorder=self._strict_recorder,
            invalid_key="loader.plugin.sdk_version_invalid",
            unsupported_key="loader.plugin.sdk_version_unsupported",
        ):
            return None

        module_info = {
            "meta": {
                "name": name,
                "version": getattr(module_obj, "__version__", "1.0.0"),
                "description": getattr(module_obj, "__description__", ""),
                "author": getattr(module_obj, "__author__", ""),
                "license": getattr(module_obj, "__license__", ""),
                "package": None,  # 本地插件非安装包
                "min_sdk_version": str(declared_sdk) if declared_sdk else None,
                "lazy_load": lazy_load,
                "priority": priority,
                "depends": list(depends),
                "is_base_module": is_base_module,
                "top_level": [module_key],
                "source": MODULE_SOURCE_PLUGIN_FOLDER,
                "plugins_dir": str(path.parent.resolve()),
            },
            "module_class": module_class,
            "strategy": strategy,
        }

        module_obj.moduleInfo = module_info
        self._loaded_paths[name] = path
        return module_obj

    @staticmethod
    def _find_module_class(module_obj: Any) -> type | None:
        """
        {!--< internal-use >!--}
        识别插件中的模块类

        优先 ``Main``（BaseModule 子类）；否则回落到本模块内定义的
        首个 BaseModule 子类。

        :param module_obj: 插件模块对象
        :return: 模块类；未找到返回 None
        """
        from ..Core.Bases.module import BaseModule

        main_class = getattr(module_obj, "Main", None)
        if (
            inspect.isclass(main_class)
            and issubclass(main_class, BaseModule)
            and main_class is not BaseModule
        ):
            return main_class

        module_name = getattr(module_obj, "__name__", "")
        for obj in vars(module_obj).values():
            if (
                inspect.isclass(obj)
                and issubclass(obj, BaseModule)
                and obj is not BaseModule
                and getattr(obj, "__module__", "") == module_name
            ):
                return obj
        return None

    @staticmethod
    def _find_adapter_class(module_obj: Any) -> type | None:
        """
        {!--< internal-use >!--}
        识别插件中的适配器类

        优先 ``Main``（BaseAdapter 子类）；否则回落到插件内定义或经包
        ``__init__`` 导出的首个 BaseAdapter 子类（``MyAdapter.Core`` 定义、
        ``MyAdapter.__init__`` 导出为模板惯例，故 ``__module__`` 匹配
        插件名自身或其子模块均有效，但不接受外部包的重导出）。

        :param module_obj: 插件模块对象
        :return: 适配器类；未找到返回 None
        """
        from ..Core.Bases.adapter import BaseAdapter

        main_class = getattr(module_obj, "Main", None)
        if (
            inspect.isclass(main_class)
            and issubclass(main_class, BaseAdapter)
            and main_class is not BaseAdapter
        ):
            return main_class

        module_name = getattr(module_obj, "__name__", "")
        for obj in vars(module_obj).values():
            if not (inspect.isclass(obj) and issubclass(obj, BaseAdapter)):
                continue
            if obj is BaseAdapter:
                continue
            obj_module = getattr(obj, "__module__", "")
            if obj_module == module_name or obj_module.startswith(
                module_name + "."
            ):
                return obj
        return None

    # ==================== 适配器插件发现 ====================

    def discover_adapters(self) -> dict[str, dict[str, Any]]:
        """
        扫描全部插件目录并识别适配器插件

        与 :meth:`discover` 共享目录解析与导入机制；模块类插件静默跳过
        （由模块加载侧消费）。发现结果同步登记到
        :attr:`_loaded_adapter_paths` 供热重载查询源路径。

        :return: ``{适配器名: {"name", "path", "adapter_class", "module_obj", "meta"}}``

        {!--< tips >!--}
        meta 结构与 entry-point 加载路径的 ``adapterInfo.meta`` 一致，
        ``source`` 为 ``ADAPTER_SOURCE_PLUGIN_FOLDER``。
        {!--< /tips >!--}
        """
        results: dict[str, dict[str, Any]] = {}
        plugin_dirs = self.get_plugins_dirs()

        for base in plugin_dirs:
            if not base.is_dir():
                continue

            for entry in sorted(base.iterdir()):
                name = self._plugin_name_of(entry)
                if name is None:
                    continue

                # 同名适配器先到先得（跨目录重复声明时警告）
                if name in results:
                    logger.warning(
                        i18n.t("loader.plugin.duplicate", name=name)
                    )
                    continue

                item = self._load_adapter_plugin(name, entry)
                if item is not None:
                    results[name] = item

        if results:
            logger.print_info(
                i18n.t("loader.adapter.plugin_discovered", count=len(results)),
                level=1,
            )

        return results

    def _load_adapter_plugin(self, name: str, path: Path) -> dict[str, Any] | None:
        """
        {!--< internal-use >!--}
        导入单个适配器插件并构造与 entry-point 加载路径一致的描述结构

        :param name: 适配器插件名
        :param path: 插件路径（.py 文件或包目录）
        :return: 适配器描述字典；非适配器插件或加载失败返回 None
        """
        try:
            module_obj = self._import_plugin(name, path)

            # 模块类插件静默跳过（由模块加载侧消费）
            if self._find_module_class(module_obj) is not None:
                return None

            adapter_class = self._find_adapter_class(module_obj)
            if adapter_class is None:
                return None

            from .bases.loader import check_component_sdk_version, resolve_min_sdk_version

            # 运行时最低 SDK 版本检查：不满足时明确报错并跳过（声明缺失则放行）
            declared_sdk = resolve_min_sdk_version(adapter_class, name=name)
            if declared_sdk and not check_component_sdk_version(
                name,
                "adapter",
                adapter_class,
                strict_recorder=self._strict_recorder,
                invalid_key="loader.plugin.sdk_version_invalid",
                unsupported_key="loader.adapter.sdk_version_unsupported",
            ):
                return None

            self._loaded_adapter_paths[name] = path
            return {
                "name": name,
                "path": path,
                "adapter_class": adapter_class,
                "module_obj": module_obj,
                "meta": {
                    "name": name,
                    "version": getattr(module_obj, "__version__", "1.0.0"),
                    "description": getattr(module_obj, "__description__", ""),
                    "author": getattr(module_obj, "__author__", ""),
                    "license": getattr(module_obj, "__license__", ""),
                    "package": None,  # 本地插件非安装包
                    "min_sdk_version": str(declared_sdk) if declared_sdk else None,
                    "depends": dict(
                        getattr(adapter_class, "depends", None) or {}
                    ),
                    "optional_modules": list(
                        getattr(adapter_class, "optional_modules", None) or []
                    ),
                    "top_level": [name],
                    "source": ADAPTER_SOURCE_PLUGIN_FOLDER,
                },
            }
        except SystemExit as e:
            logger.error(
                i18n.t("loader.plugin.systemexit", name=name, code=e.code)
            )
            return None
        except Exception as e:
            logger.error(
                i18n.t("loader.plugin.load_failed", name=name, error=e)
            )
            from ..runtime.diagnostics import log_diagnostic

            log_diagnostic(e, hint_key="loader.plugin.diag_hint")
            return None

    def get_loaded_adapter_path(self, name: str) -> Path | None:
        """
        获取已加载适配器插件的源路径（热重载用）

        :param name: 适配器插件名
        :return: 插件路径；未知适配器返回 None
        """
        return self._loaded_adapter_paths.get(name)

    @staticmethod
    def _get_load_strategy(module_class: type) -> Any:
        """{!--< internal-use >!--} 读取模块类的 get_load_strategy()"""
        method = getattr(module_class, "get_load_strategy", None)
        if callable(method):
            try:
                return method()
            except Exception:
                pass
        from .strategy import ModuleLoadStrategy

        return ModuleLoadStrategy()

    def get_loaded_path(self, name: str) -> Path | None:
        """
        获取已加载插件的源路径（热重载用）

        :param name: 插件名
        :return: 插件路径；未知插件返回 None
        """
        return self._loaded_paths.get(name)


__all__ = [
    "DEFAULT_PLUGINS_DIR",
    "PluginFolderLoader",
]
