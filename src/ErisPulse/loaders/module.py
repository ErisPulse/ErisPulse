"""
ErisPulse 模块加载器

专门用于从 PyPI 包加载和初始化普通模块

{!--< tips >!--}
1. 模块必须通过 entry-points 机制注册到 erispulse.module 组
2. 模块类名应与 entry-point 名称一致
3. 模块支持懒加载机制
{!--< /tips >!--}
"""

import asyncio
import inspect
import re
import sys
import threading
import time
import weakref
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from ..Core.Bases.errors import ModuleNotAvailableError
from ..Core.constants import (
    ACTIVATE_RETRY_COOLDOWN_SECS,
    ACTIVATION_STUB_PRIORITY,
    EVENT_MODULE_ROLLBACK,
    MODULE_ENTRY_POINT_GROUP,
    MODULE_SOURCE_PLUGIN_FOLDER,
    MODULE_SOURCE_RUNTIME,
)
from ..Core.di import call_with_depends
from ..Core.i18n import i18n
from ..Core.lifecycle import lifecycle
from ..Core.logger import logger
from ..finders import ModuleFinder
from ..runtime.context import owner_scope
from ..runtime.tasks import await_with_timeout
from ._reload_utils import (
    check_reload_identity,
    clear_source_caches,
    clear_source_caches_for_files,
    expand_source_files,
    module_objects_by_names,
    precheck_source_files,
    precheck_source_trees,
)
from .bases.loader import BaseLoader, resolve_min_sdk_version

if TYPE_CHECKING:
    pass

# SDK 保留属性名，禁止模块覆盖
_RESERVED_SDK_ATTRS = frozenset(
    {
        # Python 内部属性
        "__class__",
        "__dict__",
        "__init__",
        "__setattr__",
        "__getattr__",
        "__delattr__",
        "__getattribute__",
        "__repr__",
        "__str__",
        "__dir__",
        "__new__",
        "__doc__",
        "__module__",
        "__slots__",
        "__weakref__",
        # SDK 核心属性
        "Event",
        "lifecycle",
        "logger",
        "storage",
        "env",
        "config",
        "adapter",
        "module",
        "router",
        "client",
        "scope",
        "context",
        "BaseAdapter",
        "SendDSL",
        "BaseStorage",
        "BaseQueryBuilder",
        # SDK 实例内部属性
        "_initializer",
        "_initialized",
        "init",
        "init_sync",
        "init_task",
        "load_module",
        "run",
        "restart",
        "hard_restart",
        "uninit",
        "RESTART_EXIT_CODE",
        "_CORE_ATTR_NAMES",
    }
)

# 入口点名称合法模式
_SAFE_ENTRY_POINT_NAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*$")


def _validate_sdk_attr_name(name: str) -> bool:
    """
    {!--< internal-use >!--}
    验证模块名称是否可以安全地作为 SDK 属性挂载

    :param name: 模块名称（entry-point name）
    :return: True 如果名称安全，False 如果应拒绝
    """
    if not name or not _SAFE_ENTRY_POINT_NAME_RE.match(name):
        logger.error(i18n.t("loader.module.invalid_identifier", name=name))
        return False
    if name.startswith("_"):
        logger.error(i18n.t("loader.module.invalid_name", name=name))
        return False
    if name in _RESERVED_SDK_ATTRS:
        logger.error(i18n.t("loader.module.reserved_name", name=name))
        return False
    return True


@dataclass
class _ReloadSnapshot:
    """
    {!--< internal-use >!--}
    热重载回滚快照（引用级别，无深拷贝）

    记录重载开始前与目标模块相关的全部注册状态：注册表条目、实例、
    懒加载代理、sdk 属性与将被 purge 的 sys.modules 条目对象。任一重载
    步骤失败时按原序恢复，旧实例继续服务。

    尽力而为语义：``on_unload`` 已执行的副作用（断开的连接、取消的任务）
    不可撤销——恢复后旧实例处于"已收尾"状态；第三方在运行期持有的旧实例
    引用不在恢复范围。
    {!--< /internal-use >!--}
    """

    module_obj: Any = None            # _last_module_objs 旧条目（模块对象）
    module_class: Any = None          # _module_classes 条目
    module_info: Any = None           # _module_info 条目
    module_services: Any = None       # _module_services 条目
    instance: Any = None              # _modules 实例
    was_loaded: bool = False          # 快照时是否处于已加载态
    lazy_proxy: Any = None            # _lazy_modules 懒代理
    had_sdk_attr: bool = False        # 快照时 sdk 上是否挂有同名属性
    sys_modules: "dict[str, Any]" = field(default_factory=dict)  # 将被 purge 的条目对象
    # 模块命名空间下重载前已存在的 sys.modules 键（回滚时区分"既有"与
    # "失败加载新引入"，后者才需要清理）
    pre_sys_prefix_keys: "set[str]" = field(default_factory=set)


class ModuleLoader(BaseLoader):
    """
    模块加载器

    负责从 PyPI entry-points 加载模块，支持懒加载

    {!--< tips >!--}
    使用方式：
    >>> loader = ModuleLoader()
    >>> module_objs, enabled, disabled = await loader.load(module_manager)
    {!--< /tips >!--}
    """

    def __init__(self):
        """初始化模块加载器"""
        super().__init__("ErisPulse.modules")
        self._finder = ModuleFinder()
        # 本地插件文件夹加载器（复用实例便于热重载查询路径）
        from .plugin_folder import PluginFolderLoader

        self._plugin_loader = PluginFolderLoader()
        self._last_module_objs: dict[str, Any] = {}
        # 最近一次重载的明细（身份是否变化 / 版本迁移），reload 事件载荷消费
        self._last_reload_details: dict[str, Any] = {}
        # 最近一次 reload_all 是否被整体语法预检拒绝（管理器据此修正
        # module.reload 事件载荷——空结果不再被误判为成功）
        self._last_reload_all_rejected: bool = False

    def _get_entry_point_group(self) -> str:
        """
        获取 entry-point 组名

        :return: 入口点组名字符串
        """
        return MODULE_ENTRY_POINT_GROUP

    async def load(
        self, manager_instance: Any
    ) -> tuple[dict[str, Any], list[str], list[str]]:
        """
        从 entry-points 加载对象（使用 ModuleFinder）

        :param manager_instance: 管理器实例
        :return:
            dict[str, Any]: 对象字典
            list[str]: 启用列表
            list[str]: 禁用列表

        :raises ImportError: 当加载失败时抛出
        """
        objs: dict[str, Any] = {}
        enabled_list: list[str] = []
        disabled_list: list[str] = []

        group_name = self._get_entry_point_group()

        try:
            # 使用 ModuleFinder 查找 entry-points
            if entries := self._finder.find_all():
                logger.print_info(
                    i18n.t("loader.module.discovered", count=len(entries)), level=1
                )
            elif self._finder.last_error:
                logger.print_info(
                    i18n.t(
                        "loader.module.discovery_failed",
                        error=self._finder.last_error,
                    ),
                    level=1,
                )
            else:
                logger.print_info(i18n.t("loader.module.none"), level=1)

            # 处理每个 entry-point
            for entry_point in entries:
                (
                    objs,
                    enabled_list,
                    disabled_list,
                    _is_new,
                ) = await self._process_entry_point(
                    entry_point, objs, enabled_list, disabled_list, manager_instance
                )

            # 本地插件文件夹：发现后并入结果，本地优先（同名覆盖 entry-point）
            self._merge_plugin_folder(objs, enabled_list, disabled_list, manager_instance)

            logger.print_section_separator()

        except SystemExit as e:
            logger.error(
                i18n.t(
                    "loader.module.systemexit_group",
                    group=group_name,
                    code=e.code,
                )
            )
        except Exception as e:
            logger.error(i18n.t("loader.module.load_failed", group=group_name, error=e))

        # 保留最近一次加载结果快照（模块热重载 / 增量重扫需要）
        self._last_module_objs = objs

        return objs, enabled_list, disabled_list

    def _merge_plugin_folder(
        self,
        objs: dict[str, Any],
        enabled_list: list[str],
        disabled_list: list[str],
        manager_instance: Any,
    ) -> None:
        """
        {!--< internal-use >!--}
        发现本地插件文件夹并并入加载结果

        本地插件优先：与 entry-point 模块同名时，本地插件覆盖安装包条目
        （便于本地覆盖调试）。启用状态沿用 ``ErisPulse.modules.status``。

        :param objs: 模块对象字典（原地修改）
        :param enabled_list: 启用列表（原地修改）
        :param disabled_list: 禁用列表（原地修改）
        :param manager_instance: 模块管理器实例
        """
        try:
            plugin_objs = self._plugin_loader.discover()
        except Exception as e:
            logger.error(i18n.t("loader.plugin.discovery_failed", error=e))
            return

        for plugin_name, plugin_module in plugin_objs.items():
            # 与 entry-point 一致：新模块写入启用状态配置
            if not manager_instance.exists(plugin_name):
                manager_instance._config_register(plugin_name)

            if not manager_instance.is_enabled(plugin_name):
                # 被禁用的本地插件：若覆盖了 entry-point 同名模块则一并移除
                if plugin_name in objs:
                    del objs[plugin_name]
                    if plugin_name in enabled_list:
                        enabled_list.remove(plugin_name)
                if plugin_name not in disabled_list:
                    disabled_list.append(plugin_name)
                continue

            # 本地优先：同名覆盖 entry-point
            if plugin_name in objs:
                logger.warning(
                    i18n.t("loader.plugin.override", name=plugin_name)
                )

            objs[plugin_name] = plugin_module
            if plugin_name not in enabled_list:
                enabled_list.append(plugin_name)
            if plugin_name in disabled_list:
                disabled_list.remove(plugin_name)

    async def reload_module(
        self, module_name: str, manager_instance: Any, sdk_instance: Any, *, full: bool = True
    ) -> bool:
        """
        热重载单个模块（支持任意来源：本地插件 / 运行时注册 / PyPI 安装包）

        完整执行 语法预检 → 卸载旧实例 → 清理注册与模块缓存（默认全量：
        按顶层包名清理 ``sys.modules`` + ``invalidate_caches``）→
        重新发现/导入 → 重新注册并加载 流程。本地插件（moduleInfo meta 的
        source 为 ``plugin_folder``）重扫描插件目录；运行时注册（source 为
        ``runtime``）按定义模块重导并按类名重取；PyPI 安装包模块重新查询
        entry-point 并重导入（pip 升级后重载即可生效）。

        依赖该模块的模块会**级联重载**：默认（全量）模式下依赖者同样完整
        重导代码；``full=False`` 轻量模式下 PyPI 依赖者卸载后直接重新实例化。

        ``full=False`` 切换为**轻量重载**：``sys.modules`` 清理名单仅按
        元数据，仅供超大依赖树的性能敏感场景。

        :param module_name: 模块名（entry-point 名称、插件名或运行时注册名）
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :param full: 是否全量重载（默认 True；False 为轻量逃生门）
        :return: 是否重载成功
        """
        self._last_reload_details = {}
        old_obj = self._last_module_objs.get(module_name)
        if old_obj is None:
            logger.warning(
                i18n.t("loader.module.reload_unknown", name=module_name)
            )
            return False

        meta = old_obj.moduleInfo.get("meta", {})
        source = meta.get("source")
        is_plugin = source == MODULE_SOURCE_PLUGIN_FOLDER
        is_runtime = source == MODULE_SOURCE_RUNTIME
        # PyPI / runtime 来源：预取顶层模块名（重导入前清理 sys.modules 用）
        top_level = list(meta.get("top_level") or [])
        if not is_plugin and not top_level and meta.get("package"):
            try:
                top_level = self._finder.get_top_level_modules(meta["package"])
            except Exception:
                top_level = []
        if not is_plugin and not top_level:
            # top_level 元数据缺失：按「旧模块对象 __name__ 前缀 → 模块类
            # __module__ 前缀」两级兜底（对齐 reload_all 既有实现）
            prefix = getattr(old_obj, "__name__", None) or getattr(
                manager_instance._module_classes.get(module_name), "__module__", None
            )
            if prefix and prefix.split(".")[0]:
                top_level = [prefix.split(".")[0]]
                logger.debug(f"reload top_level fallback for '{module_name}': {top_level[0]}")
        if not is_plugin and not top_level:
            # 两级兜底皆失败：按模块名清理可能不彻底（C 扩展等清不掉的缓存），
            # 显式告警，交由重载后的身份核对兜底
            logger.warning(
                i18n.t("loader.module.reload_top_missing", name=module_name)
            )

        # 运行时注册来源安全守卫：定义于 __main__ / 交互命名空间（无源文件）
        # 的类无法安全重导——拒绝并告警，避免重执行入口脚本
        if is_runtime:
            defining = meta.get("defining_module") or getattr(
                manager_instance._module_classes.get(module_name), "__module__", None
            )
            if (
                not defining
                or defining == "__main__"
                or getattr(sys.modules.get(defining), "__file__", None) is None
            ):
                logger.warning(i18n.t("loader.module.reload_runtime_unsafe", name=module_name))
                return False

        # 0. 语法预检：unload 之前拦截语法错误——失败即拒绝重载，
        # 旧实例未卸载、继续服务
        if not await self._precheck_sources(module_name, old_obj, is_plugin, top_level):
            return False

        # 收集依赖者（BFS 由近及远）：级联重载顺序 = 自身 → 直接依赖者 → 间接依赖者
        dependents = manager_instance._collect_dependents(module_name)
        if dependents:
            logger.warning(
                i18n.t(
                    "loader.module.reload_cascade",
                    name=module_name,
                    deps=", ".join(dependents),
                )
            )
        # 记录依赖者来源（unload 不清除 _module_info，但提前快照更稳妥）
        dependent_sources = {
            dep: ((manager_instance._module_info.get(dep) or {}).get("meta", {}) or {}).get("source")
            for dep in dependents
        }

        # 快照：任一重载步骤失败时恢复旧注册状态，旧实例继续服务
        # （尽力而为语义：on_unload 已执行的副作用不可撤销，恢复后旧实例
        # 处于已收尾态，详见 _restore_reload_snapshot）
        if is_plugin:
            # 同目录辅助模块随插件一并清理（快照含其旧模块对象，失败可回滚）
            purge_names = [module_name, *self._plugin_helper_modules(module_name)]
        else:
            purge_names = list(top_level)
        if not is_plugin and full:
            purge_names = self._enhance_purge_names(purge_names, old_obj)
        snapshot = self._capture_reload_state(
            module_name, manager_instance, sdk_instance, purge_names
        )
        dependent_purges: dict[str, list[str]] = {}
        for dep in dependents:
            dep_purge = self._dependent_purge_names(dep, manager_instance)
            if full and dependent_sources.get(dep) != MODULE_SOURCE_PLUGIN_FOLDER:
                dep_purge = self._enhance_purge_names(
                    dep_purge, self._last_module_objs.get(dep)
                )
            dependent_purges[dep] = dep_purge
        dependent_snapshots = {
            dep: self._capture_reload_state(
                dep, manager_instance, sdk_instance, dependent_purges[dep]
            )
            for dep in dependents
        }

        # 1. 卸载旧实例（触发 on_unload；级联卸载依赖者）
        try:
            await manager_instance.unload(module_name, reason="reload")
        except Exception as e:
            logger.error(i18n.t("loader.module.reload_unload_failed", name=module_name, error=e))

        # 2. 重载自身（按来源选择发现路径）；失败恢复快照，旧实例继续服务。
        # 返回 False 与抛出意外异常（如挂载代理 / manager.load 崩溃）同样
        # 触发恢复——否则模块停留在已注销未回滚态
        reload_ok = False
        reload_error: Exception | None = None
        try:
            if is_plugin:
                reload_ok = await self._reload_single_plugin(
                    module_name, manager_instance, sdk_instance, was_loaded=snapshot.was_loaded
                )
            elif is_runtime:
                reload_ok = await self._reload_runtime_module(
                    module_name, manager_instance, sdk_instance, was_loaded=snapshot.was_loaded
                )
            else:
                reload_ok = await self._reload_single_module(
                    module_name,
                    manager_instance,
                    sdk_instance,
                    top_level if not full else purge_names,
                    was_loaded=snapshot.was_loaded,
                )
        except Exception as e:
            reload_error = e
        if not reload_ok:
            if reload_error is not None:
                logger.error(
                    i18n.t(
                        "loader.module.reload_unexpected_failed",
                        name=module_name,
                        error=reload_error,
                    )
                )
            await self._restore_reload_snapshot(snapshot, module_name, manager_instance, sdk_instance)
            await self._restore_failed_dependents(dependent_snapshots, manager_instance, sdk_instance)
            return False

        # 重载明细回填（reload 事件载荷消费）：新旧类身份是否变化 / 版本迁移 / 活性保持
        try:

            new_class = (getattr(manager_instance, "_module_classes", {}) or {}).get(module_name)
            new_meta = ((getattr(manager_instance, "_module_info", {}) or {}).get(module_name) or {}).get("meta") or {}
            self._last_reload_details = {
                "identity_changed": check_reload_identity(
                    new_class=new_class,
                    old_class=snapshot.module_class,
                    label=module_name,
                    i18n_key="loader.module.reload_identity_unchanged",
                ),
                "version_old": meta.get("version"),
                "version_new": new_meta.get("version") or meta.get("version"),
                "was_loaded": snapshot.was_loaded,
                "still_loaded": module_name
                in (getattr(manager_instance, "_loaded_modules", None) or set()),
            }
        except Exception:
            self._last_reload_details = {}

        # 3. 级联重载依赖者（近 → 远，依赖者在其依赖就绪后重载）
        for dep in dependents:
            dep_was_loaded = dependent_snapshots[dep].was_loaded
            if dependent_sources.get(dep) == MODULE_SOURCE_PLUGIN_FOLDER:
                await self._reload_single_plugin(
                    dep, manager_instance, sdk_instance, was_loaded=dep_was_loaded
                )
            elif (
                dependent_sources.get(dep) == MODULE_SOURCE_RUNTIME
                and dep in self._last_module_objs
            ):
                # 运行时注册依赖者：同样按定义模块重导
                await self._reload_runtime_module(
                    dep, manager_instance, sdk_instance, was_loaded=dep_was_loaded
                )
            elif full and dep in dependent_purges:
                # 全量模式：PyPI 依赖者同样完整重导（重新导入代码并重建注册）
                await self._reload_single_module(
                    dep,
                    manager_instance,
                    sdk_instance,
                    dependent_purges[dep],
                    was_loaded=dep_was_loaded,
                )
            elif dep in getattr(manager_instance, "_module_classes", {}):
                # PyPI 依赖者：类注册仍在，直接重新实例化加载
                try:
                    if await manager_instance.load(dep):
                        setattr(sdk_instance, dep, manager_instance.get(dep))
                except Exception as e:
                    logger.error(i18n.t("loader.module.reload_dependent_failed", name=dep, error=e))
            # 未加载且非插件来源的依赖者：跳过（懒加载会在下次访问时使用新依赖）

        # 级联失败的依赖者：快照时已加载而重载后仍未回到加载态 → 恢复旧注册
        await self._restore_failed_dependents(dependent_snapshots, manager_instance, sdk_instance)

        return True

    async def reload_all(self, manager_instance: Any, sdk_instance: Any) -> "dict[str, bool]":
        """
        全量热重载所有已注册模块（尽力而为语义）

        执行 整体语法预检（任一失败整轮拒绝、旧实例继续服务）→ 记录已加载态
        → 预清理字节码缓存 → 卸载全部模块 → 清理全部已安装包与本地插件的
        ``sys.modules`` 子树 → 重新发现/注册 → 按依赖拓扑序加载 →
        此前处于已加载态的懒加载模块重新激活 流程，一次刷新全部模块代码
        （pip 批量升级后调用即可全部生效）。

        单模块失败仅记录诊断并跳过（发现 / 注册 / 初始化阶段的逐模块容错
        由加载管线内建），不影响其余模块；预检拒绝（语法错误）时返回空
        字典且 ``_last_reload_all_rejected`` 置 True，不提供整体回滚——
        on_unload 副作用不可撤销，与单模块热重载的尽力而为语义一致。

        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :return: 模块注册名 → 是否重载成功（预检拒绝或发现阶段即失败时为空字典）
        """
        was_loaded = set(getattr(manager_instance, "_loaded_modules", None) or [])
        objs_before = dict(self._last_module_objs)
        logger.info(
            i18n.t("loader.module.reload_all_start", count=len(objs_before))
        )
        self._last_reload_all_rejected = False

        # 0. 整体语法预检（卸载任何模块之前）：任一模块源码有语法错误
        # 即拒绝整轮重载——全部旧实例继续服务，错误文件与行号一次性
        # 汇总报出（restart / --reload 路径此前完全没有预检，语法错误
        # 会让所有模块进入半死状态直到下次成功保存）
        source_trees: list[tuple[str, list[Any]]] = []
        for name, obj in objs_before.items():
            meta = (getattr(obj, "moduleInfo", {}) or {}).get("meta", {}) or {}
            tree_is_plugin = meta.get("source") == MODULE_SOURCE_PLUGIN_FOLDER
            tree_top = list(meta.get("top_level") or [])
            if not tree_is_plugin and not tree_top and meta.get("package"):
                try:
                    tree_top = self._finder.get_top_level_modules(meta["package"])
                except Exception:
                    tree_top = []
            tree_files = self._collect_precheck_files(name, obj, tree_is_plugin, tree_top)
            if tree_files:
                source_trees.append((name, tree_files))
        if precheck_source_trees(
            "reload_all",
            source_trees,
            i18n_key="loader.module.reload_all_precheck_failed",
        ):
            self._last_reload_all_rejected = True
            return {}

        # 0.5 预清理全部源文件的字节码缓存（在 purge sys.modules 之前、
        # 按路径直接清除）：同秒同字节数的改写不再命中旧 pyc 假重载
        for _tree_name, tree_files in source_trees:
            clear_source_caches_for_files(tree_files)

        # 1. 卸载全部模块（触发 on_unload 与资源回收；purge 一并清理
        # 注册存根与插件来源的 sys.modules，保证后续重新注册干净）
        try:
            await manager_instance.unload(None, purge=True, reason="reload")
        except Exception as e:
            logger.error(i18n.t("loader.module.reload_all_failed", error=e))

        # 2. 清理全部已安装包的 sys.modules 子树（含元数据缺失时的顶层段兜底）
        installed_top: set[str] = set()
        for obj in objs_before.values():
            meta = (getattr(obj, "moduleInfo", {}) or {}).get("meta", {}) or {}
            if meta.get("source") == MODULE_SOURCE_PLUGIN_FOLDER:
                continue
            installed_top.update(meta.get("top_level") or [])
            prefix = getattr(obj, "__name__", None)
            if prefix and prefix.split(".")[0]:
                installed_top.add(prefix.split(".")[0])
        if installed_top:
            self._purge_installed_modules(list(installed_top))
        import importlib

        importlib.invalidate_caches()
        self._finder.clear_cache()

        # 3. 重新发现并注册（load 内含 entry-point 与插件目录合并、
        # 逐模块失败诊断；禁用模块按配置保持禁用）
        try:
            objs, _enabled, _disabled = await self.load(manager_instance)
        except Exception as e:
            logger.error(i18n.t("loader.module.reload_all_failed", error=e))
            return {}

        modules = list(objs.keys())
        await self.register_to_manager(modules, objs, manager_instance)

        # 4. 按拓扑序初始化（懒加载策略保持懒挂载；单模块失败隔离跳过）
        await self.initialize_modules(modules, objs, manager_instance, sdk_instance)

        # 5. 此前处于已加载态的懒加载模块重新激活（保持重载前活性）
        results: dict[str, bool] = {}
        loaded_now = set(getattr(manager_instance, "_loaded_modules", None) or [])
        for name, obj in objs.items():
            meta_name = obj.moduleInfo["meta"]["name"]
            if (
                name in was_loaded
                and meta_name not in loaded_now
                and manager_instance.exists(meta_name)
            ):
                try:
                    ok = await manager_instance.load(meta_name)
                    if ok:
                        setattr(sdk_instance, meta_name, manager_instance.get(meta_name))
                        logger.info(
                            i18n.t("loader.module.reload_lazy_activated", name=meta_name)
                        )
                    results[meta_name] = bool(ok)
                except Exception as e:
                    logger.error(
                        i18n.t("loader.module.reload_load_failed", name=meta_name, error=e)
                    )
                    results[meta_name] = False
            else:
                results[meta_name] = True

        failed = sorted(n for n, ok in results.items() if not ok)
        logger.info(
            i18n.t(
                "loader.module.reload_all_done",
                total=len(results),
                success=len(results) - len(failed),
                failed=", ".join(failed) if failed else "-",
            )
        )
        return results

    @staticmethod
    def _enhance_purge_names(names: "list[str]", old_obj: Any) -> "list[str]":
        """
        {!--< internal-use >!--}
        全量重载的 ``sys.modules`` 清理名单增强：叠加旧模块对象的顶层包名

        部分打包产物缺失 ``top_level`` 元数据，仅按元数据清理会漏掉
        import 缓存（假重载）；旧模块对象 ``__name__`` 的顶层段是可推导
        的最后兜底。

        :param names: 依据元数据得出的顶层模块名列表
        :param old_obj: 重载前的模块对象（可为 None）
        :return: 增强后的顶层模块名列表
        """
        result = list(names)
        prefix = getattr(old_obj, "__name__", None)
        if prefix:
            root = prefix.split(".")[0]
            if root and root not in result:
                result.append(root)
        return result

    @staticmethod
    def _dependent_purge_names(dep: str, manager_instance: Any) -> "list[str]":
        """
        {!--< internal-use >!--}
        推断依赖者的 sys.modules 清理名单（快照采集用）

        :param dep: 依赖者模块名
        :param manager_instance: 模块管理器实例
        :return: 顶层模块名列表
        """
        info = (getattr(manager_instance, "_module_info", {}) or {}).get(dep) or {}
        meta = info.get("meta", {}) or {}
        if meta.get("source") == MODULE_SOURCE_PLUGIN_FOLDER:
            return [dep]
        return list(meta.get("top_level") or []) or [dep]

    def _capture_reload_state(
        self,
        module_name: str,
        manager_instance: Any,
        sdk_instance: Any,
        purge_names: "list[str]",
    ) -> _ReloadSnapshot:
        """
        {!--< internal-use >!--}
        采集单模块的重载回滚快照（引用级别，无深拷贝）

        :param module_name: 模块名
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :param purge_names: 重载流程将要从 sys.modules 移除的顶层模块名
        :return: 回滚快照
        """
        sys_entries: dict[str, Any] = {
            mod_name: mod
            for mod_name, mod in list(sys.modules.items())
            if any(mod_name == n or mod_name.startswith(f"{n}.") for n in purge_names)
        }
        prefix = getattr(self._last_module_objs.get(module_name), "__name__", None)
        pre_prefix_keys = {
            name
            for name in sys.modules
            if prefix and (name == prefix or name.startswith(prefix + "."))
        }

        classes = getattr(manager_instance, "_module_classes", None) or {}
        infos = getattr(manager_instance, "_module_info", None) or {}
        instances = getattr(manager_instance, "_modules", None) or {}
        loaded = getattr(manager_instance, "_loaded_modules", None)
        lazies = getattr(manager_instance, "_lazy_modules", None) or {}
        services = getattr(manager_instance, "_module_services", None) or {}
        sdk_dict = getattr(sdk_instance, "__dict__", {})

        return _ReloadSnapshot(
            module_obj=self._last_module_objs.get(module_name),
            module_class=classes.get(module_name),
            module_info=infos.get(module_name),
            module_services=services.get(module_name),
            instance=instances.get(module_name),
            was_loaded=bool(loaded is not None and module_name in loaded and module_name in instances),
            lazy_proxy=lazies.get(module_name),
            had_sdk_attr=module_name in sdk_dict,
            sys_modules=sys_entries,
            pre_sys_prefix_keys=pre_prefix_keys,
        )

    async def _restore_reload_snapshot(
        self,
        snapshot: _ReloadSnapshot,
        module_name: str,
        manager_instance: Any,
        sdk_instance: Any,
    ) -> None:
        """
        {!--< internal-use >!--}
        恢复重载快照（任一重载步骤失败时调用）

        恢复顺序：sys.modules 条目 → 注册存根 → 懒加载态 / 已加载态 →
        sdk 属性 → 重载快照对象 → 重放 ``on_load``。每步独立容错（单步失败
        仅记日志，不阻断其余恢复）。

        重放 ``on_load`` 是回滚闭环的关键：旧实例在卸载阶段已执行过
        ``on_unload``，断开的外部资源不会随注册态还原而恢复；重放让模块
        重建这些资源（失败仅告警，保持"尽力而为"回滚语义）。

        :param snapshot: 重载前采集的快照
        :param module_name: 模块名
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        """
        logger.warning(i18n.t("loader.module.reload_rolled_back", name=module_name))
        for mod_name, mod in snapshot.sys_modules.items():
            sys.modules[mod_name] = mod
        # 清理失败加载新引入的 sys.modules 子模块条目：只恢复旧条目会留下
        # 半新模块对象，下次加载经 import 机制复用时拿到半初始化状态。
        # 判定基准是快照采集的"既有键集合"（快照未含 purge 名单外的既有
        # 条目，不能拿 sys_modules 本身当基准，否则会误删既有模块）
        try:
            if snapshot.pre_sys_prefix_keys:
                stale = [
                    name
                    for name in sys.modules
                    if name not in snapshot.pre_sys_prefix_keys
                    and any(
                        name == p or name.startswith(p + ".")
                        for p in snapshot.pre_sys_prefix_keys
                    )
                ]
                for name in stale:
                    sys.modules.pop(name, None)
        except Exception as e:
            logger.warning(
                i18n.t(
                    "loader.module.reload_restore_failed",
                    name=module_name, step="sys.modules cleanup", error=e,
                )
            )
        if snapshot.module_class is not None or snapshot.module_info is not None:
            try:
                manager_instance.register(module_name, snapshot.module_class, snapshot.module_info)
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "loader.module.reload_restore_failed",
                        name=module_name, step="register", error=e,
                    )
                )
        if snapshot.lazy_proxy is not None:
            try:
                manager_instance.register_lazy(module_name, snapshot.lazy_proxy)
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "loader.module.reload_restore_failed",
                        name=module_name, step="register_lazy", error=e,
                    )
                )
        if snapshot.was_loaded and snapshot.instance is not None:
            try:
                manager_instance._modules[module_name] = snapshot.instance
                manager_instance._loaded_modules.add(module_name)
                manager_instance._module_services[module_name] = snapshot.module_services
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "loader.module.reload_restore_failed",
                        name=module_name, step="loaded state", error=e,
                    )
                )
            if snapshot.had_sdk_attr:
                try:
                    setattr(sdk_instance, module_name, snapshot.instance)
                except Exception as e:
                    logger.warning(
                        i18n.t(
                            "loader.module.reload_restore_failed",
                            name=module_name, step="sdk attr", error=e,
                        )
                    )
        self._last_module_objs[module_name] = snapshot.module_obj

        # 注册态恢复完毕后重放 on_load：旧实例的 on_unload 已执行过，
        # 外部资源（连接 / 定时器）处于已收尾态，重放使其恢复服务能力
        if snapshot.was_loaded and snapshot.instance is not None:
            await self._replay_on_load(module_name, snapshot.instance, manager_instance)

    async def _replay_on_load(
        self,
        module_name: str,
        instance: Any,
        manager_instance: Any,
    ) -> None:
        """
        {!--< internal-use >!--}
        回滚后重放 ``on_load``（恢复旧实例的服务能力）

        与首次加载同归因上下文（``owner_scope``）执行，模块借此重建
        ``on_unload`` 中释放的外部资源；失败 / 超时仅告警，保持"尽力而为"
        回滚语义（不阻断回滚完成，旧实例仍可处理无外部依赖的调用）。

        结束后发射 :data:`EVENT_MODULE_ROLLBACK` 事件（载荷含 success），
        供外部观测本次回滚的重放结果。

        :param module_name: 模块名
        :param instance: 快照中的旧实例
        :param manager_instance: 模块管理器实例
        """
        on_load = getattr(instance, "on_load", None)
        success = False
        if callable(on_load):
            try:
                timeout = manager_instance._shutdown_timeout()
            except Exception:
                timeout = None
            try:
                with owner_scope(module_name):
                    await await_with_timeout(
                        call_with_depends(
                            on_load,
                            {"module_name": module_name, "reason": "rollback"},
                        ),
                        timeout=timeout,
                    )
                success = True
            except TimeoutError:
                logger.warning(
                    i18n.t(
                        "loader.module.reload_rollback_replay_timeout",
                        name=module_name,
                    )
                )
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "loader.module.reload_rollback_replay_failed",
                        name=module_name,
                        error=e,
                    )
                )
        if success:
            logger.info(
                i18n.t("loader.module.reload_rollback_replayed", name=module_name)
            )

        try:
            await lifecycle.submit_event(
                EVENT_MODULE_ROLLBACK,
                msg=i18n.t(
                    "loader.module.reload_rollback_event",
                    name=module_name,
                ),
                data={"module_name": module_name, "success": success},
            )
        except Exception:
            pass

    async def _restore_failed_dependents(
        self,
        dependent_snapshots: "dict[str, _ReloadSnapshot]",
        manager_instance: Any,
        sdk_instance: Any,
    ) -> None:
        """
        {!--< internal-use >!--}
        恢复重载失败的依赖者：快照时已加载而重载后仍未回到加载态的依赖者，
        恢复其旧注册状态（否则级联卸载后依赖者处于裸奔态）

        :param dependent_snapshots: 依赖者快照（模块名 → 快照）
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        """
        loaded = getattr(manager_instance, "_loaded_modules", None)
        for dep, dep_snapshot in dependent_snapshots.items():
            if dep_snapshot.was_loaded and (loaded is None or dep not in loaded):
                await self._restore_reload_snapshot(dep_snapshot, dep, manager_instance, sdk_instance)

    async def _reload_single_plugin(
        self, plugin_name: str, manager_instance: Any, sdk_instance: Any, *, was_loaded: bool = False
    ) -> bool:
        """
        {!--< internal-use >!--}
        重载单个本地插件：清理注册 → 清模块缓存 → 重新发现 → 注册并挂载

        :param plugin_name: 插件名
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :param was_loaded: 重载前是否处于已加载态（保持活性语义）
        :return: 是否重载成功
        """
        # 插件源路径先行捕获：下方 _purge_plugin_modules 会从插件加载器
        # 注销该路径记录，而重发现失败时需要它区分「插件已删除」与「导入失败」
        source_path = self._plugin_loader.get_loaded_path(plugin_name)

        # 清理注册（类 / info / 懒加载代理）
        try:
            manager_instance.unregister(plugin_name)
        except Exception:
            pass

        # 移除 SDK 上挂载的属性
        if hasattr(sdk_instance, plugin_name):
            try:
                delattr(sdk_instance, plugin_name)
            except Exception:
                pass

        # 清理已导入的插件模块，强制重新导入（先清字节码缓存：同秒同
        # 字节数的改写不再命中旧 pyc 假重载，对齐 PyPI/适配器路径）
        # 同目录辅助模块随插件一并清理（路径记录注销前取）
        helper_names = self._plugin_helper_modules(plugin_name)
        purge_names = [plugin_name, *helper_names]
        plugin_mods = [
            mod
            for mod_name, mod in list(sys.modules.items())
            if any(mod_name == n or mod_name.startswith(f"{n}.") for n in purge_names)
        ]
        clear_source_caches(plugin_mods)
        self._purge_plugin_modules(plugin_name, helper_names)

        # 重新发现并加载该插件
        try:
            plugin_objs = self._plugin_loader.discover()
        except Exception as e:
            logger.error(i18n.t("loader.plugin.discovery_failed", error=e))
            return False

        new_module = plugin_objs.get(plugin_name)
        if new_module is None:
            # 区分「插件已删除」与「重发现失败」：discover() 对导入期异常
            # （依赖缺失 / ImportError 等，语法预检拦不住）同样返回 None。
            # 源文件仍在磁盘上说明不是删除——按重载失败处理，交由上层恢复
            # 快照（旧实例继续服务），不能误报「已移除 + 成功」
            if source_path is not None and source_path.exists():
                logger.error(
                    i18n.t("loader.module.reload_plugin_rediscover_failed", name=plugin_name)
                )
                return False
            # 插件被删除：确认从快照与配置中移除
            self._last_module_objs.pop(plugin_name, None)
            logger.info(i18n.t("loader.module.reload_removed", name=plugin_name))
            return True

        # 重新注册并按「保持重载前活性」语义挂载（懒加载模块重载后不再强制激活）
        new_meta_name = new_module.moduleInfo["meta"]["name"]
        try:
            manager_instance.register(new_meta_name, new_module.moduleInfo["module_class"], new_module.moduleInfo)
        except Exception as e:
            logger.error(i18n.t("loader.module.reload_register_failed", name=plugin_name, error=e))
            return False

        if not await self._reload_finalize_mount(
            plugin_name,
            new_meta_name,
            new_module,
            manager_instance,
            sdk_instance,
            was_loaded=was_loaded,
        ):
            return False

        self._last_module_objs[plugin_name] = new_module
        logger.info(i18n.t("loader.module.reload_ok", name=plugin_name))
        return True

    async def _reload_single_module(
        self,
        module_name: str,
        manager_instance: Any,
        sdk_instance: Any,
        top_level: list[str],
        *,
        was_loaded: bool = False,
    ) -> bool:
        """
        {!--< internal-use >!--}
        重载单个 PyPI 安装包模块：清理注册 → 清模块缓存 → 重新发现导入 → 注册并挂载

        :param module_name: 模块名（entry-point 名称）
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :param top_level: 顶层 Python 模块名列表（重导入前清理 sys.modules）
        :param was_loaded: 重载前是否处于已加载态（保持活性语义）
        :return: 是否重载成功
        """
        # 清理注册（类 / info / 懒加载代理）
        try:
            manager_instance.unregister(module_name)
        except Exception:
            pass

        # 移除 SDK 上挂载的属性
        if hasattr(sdk_instance, module_name):
            try:
                delattr(sdk_instance, module_name)
            except Exception:
                pass

        # 清理已导入的包模块并刷新导入系统，强制重新导入（pip 升级后取新代码）
        self._invalidate_source_caches(top_level)
        self._purge_installed_modules(top_level)
        import importlib

        importlib.invalidate_caches()
        self._finder.clear_cache()

        # 重新查询 entry-point
        entry_point = self._finder.find_by_name(module_name)
        if entry_point is None:
            # 安装包已被卸载：确认从快照中移除
            self._last_module_objs.pop(module_name, None)
            logger.info(i18n.t("loader.module.reload_removed", name=module_name))
            return True

        # 重新导入并组装 moduleInfo
        try:
            loaded_obj = entry_point.load()
            module_info = self._build_module_info(entry_point, loaded_obj, module_name)
            if module_info is None:
                return False
            module_obj = sys.modules[loaded_obj.__module__]
        except Exception as e:
            logger.error(i18n.t("loader.module.reload_load_failed", name=module_name, error=e))
            # 与首次加载失败同规格输出诊断块（用户帧提取 + 排查提示）
            from ..runtime.diagnostics import log_diagnostic

            log_diagnostic(
                e,
                hint_key="loader.module.diag_hint",
                hint_params={"name": module_name},
            )
            return False

        # 重新注册并按「保持重载前活性」语义挂载
        try:
            manager_instance.register(module_name, module_info["module_class"], module_info)
        except Exception as e:
            logger.error(i18n.t("loader.module.reload_register_failed", name=module_name, error=e))
            return False

        if not await self._reload_finalize_mount(
            module_name,
            module_name,
            module_obj,
            manager_instance,
            sdk_instance,
            was_loaded=was_loaded,
        ):
            return False

        self._last_module_objs[module_name] = module_obj
        logger.info(i18n.t("loader.module.reload_ok", name=module_name))
        return True

    @staticmethod
    def _invalidate_source_caches(top_level: "list[str]") -> None:
        """
        {!--< internal-use >!--}
        清除顶层模块源文件的字节码缓存（``__pycache__``/*.pyc）

        必须在 ``_purge_installed_modules`` **之前**调用（依赖 sys.modules
        中尚存的旧条目定位源文件）。

        :param top_level: 顶层模块名列表
        """

        clear_source_caches(module_objects_by_names(top_level))

    async def _reload_runtime_module(
        self, module_name: str, manager_instance: Any, sdk_instance: Any, *, was_loaded: bool = False
    ) -> bool:
        """
        {!--< internal-use >!--}
        重载单个运行时注册模块：按定义模块重导 → 按类名重取 → 注册并挂载

        调用前须通过 reload_module 的安全守卫（定义模块非 ``__main__``
        且源文件存在）。无 entry-point 参与：定义模块 ``import_module``
        重导后按原类名 ``getattr`` 重取类。

        :param module_name: 模块注册名
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :param was_loaded: 重载前是否处于已加载态（保持活性语义）
        :return: 是否重载成功
        """
        info = (getattr(manager_instance, "_module_info", {}) or {}).get(module_name) or {}
        meta = info.get("meta", {}) or {}
        module_class = (getattr(manager_instance, "_module_classes", {}) or {}).get(module_name)
        defining = meta.get("defining_module") or getattr(module_class, "__module__", None)
        class_name = getattr(module_class, "__name__", None)
        if not defining or defining == "__main__" or class_name is None:
            logger.warning(i18n.t("loader.module.reload_runtime_unsafe", name=module_name))
            return False

        # 清理注册与 SDK 属性
        try:
            manager_instance.unregister(module_name)
        except Exception:
            pass
        if hasattr(sdk_instance, module_name):
            try:
                delattr(sdk_instance, module_name)
            except Exception:
                pass

        # 清缓存并按定义模块重导（invalidate_caches 保证 import 系统取新代码）
        runtime_top = list(meta.get("top_level") or []) or [defining]
        self._invalidate_source_caches(runtime_top)
        self._purge_installed_modules(runtime_top)
        import importlib

        importlib.invalidate_caches()
        try:
            module = importlib.import_module(defining)
            new_class = getattr(module, class_name)
        except Exception as e:
            logger.error(i18n.t("loader.module.reload_load_failed", name=module_name, error=e))
            # 与首次加载失败同规格输出诊断块（用户帧提取 + 排查提示）
            from ..runtime.diagnostics import log_diagnostic

            log_diagnostic(e, hint_key="loader.module.diag_hint", hint_params={"name": module_name})
            return False

        # 重建 moduleInfo（沿用 meta，类引用与版本随新代码更新）
        new_meta = dict(meta)
        try:
            new_version = getattr(new_class.get_meta(), "version", None)
            if new_version:
                new_meta["version"] = new_version
        except Exception:
            pass
        new_info = {"meta": new_meta, "module_class": new_class}
        try:
            manager_instance.register(module_name, new_class, new_info)
        except Exception as e:
            logger.error(i18n.t("loader.module.reload_register_failed", name=module_name, error=e))
            return False

        # 重载快照条目与挂载载体：定义模块对象已随 purge 重导而更换，
        # moduleInfo 须在挂载收尾前就位（finalize 读取 strategy/惰性声明）
        new_defining = sys.modules.get(defining)
        if new_defining is not None and not hasattr(new_defining, "moduleInfo"):
            try:
                new_defining.moduleInfo = new_info  # type: ignore[attr-defined]
            except Exception:
                new_defining = None
        if new_defining is None:
            # 定义模块对象缺失（极端场景）：以 new_info 构造轻量载体
            mount_obj = cast("Any", type("_RuntimeReloadInfo", (), {"moduleInfo": new_info}))()
        else:
            mount_obj = new_defining
        if not await self._reload_finalize_mount(
            module_name,
            module_name,
            mount_obj,
            manager_instance,
            sdk_instance,
            was_loaded=was_loaded,
        ):
            return False
        self._last_module_objs[module_name] = mount_obj
        logger.info(i18n.t("loader.module.reload_ok", name=module_name))
        return True

    def _collect_precheck_files(
        self, module_name: str, old_obj: Any, is_plugin: bool, top_level: "list[str]"
    ) -> "list[Any]":
        """
        {!--< internal-use >!--}
        收集重载预检的源文件列表（单模块路径与整体重载共用）

        :param module_name: 模块名（日志用）
        :param old_obj: 重载前的快照条目（模块对象）
        :param is_plugin: 是否插件文件夹来源
        :param top_level: 顶层模块名列表
        :return: 源文件路径列表（无法定位时为空列表并记 debug）
        """
        try:
            candidate_files = [getattr(old_obj, "__file__", None)]
            if is_plugin:
                root_files: list[Any] = list(candidate_files)
            else:
                root_files = [
                    getattr(mod, "__file__", None)
                    for mod in (
                        sys.modules.get(name) for name in top_level
                    )
                ]
                if not any(root_files):
                    root_files.extend(candidate_files)
            return expand_source_files(root_files)
        except Exception as e:
            logger.debug(f"reload precheck unavailable for '{module_name}': {e}")
            return []

    async def _precheck_sources(
        self, module_name: str, old_obj: Any, is_plugin: bool, top_level: "list[str]"
    ) -> bool:
        """
        {!--< internal-use >!--}
        重载卸载前的语法预检：对目标源码树逐文件 ``ast.parse``

        预检失败（语法错误）即拒绝重载——旧实例未卸载、继续服务，语法
        错误永远不会把模块推进"半死状态"。源码树无法定位（C 扩展 / 内存
        模块）时跳过预检并记 debug，交由快照回滚兜底。

        :param module_name: 模块名（日志用）
        :param old_obj: 重载前的快照条目（模块对象）
        :param is_plugin: 是否插件文件夹来源
        :param top_level: 顶层模块名列表
        :return: 是否通过（True = 允许继续重载流程）
        """
        source_files = self._collect_precheck_files(module_name, old_obj, is_plugin, top_level)
        return precheck_source_files(
            module_name,
            source_files,
            i18n_key="loader.module.reload_precheck_failed",
        )

    def _purge_installed_modules(self, top_level: list[str]) -> None:
        """
        {!--< internal-use >!--}
        从 sys.modules 移除安装包模块相关子树，强制下次导入重新执行

        :param top_level: 顶层 Python 模块名列表
        """
        for name in top_level:
            sys.modules.pop(name, None)
        for mod_name in list(sys.modules):
            if any(mod_name.startswith(f"{name}.") for name in top_level):
                sys.modules.pop(mod_name, None)

    def _plugin_helper_modules(self, plugin_name: str) -> "list[str]":
        """
        {!--< internal-use >!--}
        取插件所在目录的辅助模块名（插件路径记录注销后为空）

        :param plugin_name: 插件名
        :return: sys.modules 中与插件同目录的辅助模块名列表
        """
        source_path = self._plugin_loader.get_loaded_path(plugin_name)
        list_helpers = getattr(self._plugin_loader, "helper_modules", None)
        if source_path is None or not callable(list_helpers):
            return []
        return cast("list[str]", list_helpers(source_path.parent))

    def _purge_plugin_modules(
        self, plugin_name: str, helper_names: "list[str] | None" = None
    ) -> None:
        """
        {!--< internal-use >!--}
        从 sys.modules 移除插件相关模块，强制下次导入重新执行

        :param plugin_name: 插件名
        :param helper_names: 随插件一并移除的同目录辅助模块名
        """
        names = [plugin_name, *(helper_names or ())]
        # 单文件插件：sys.modules[plugin_name]；包形式插件：子模块（如 weather.Core）
        for mod_name in list(sys.modules):
            if any(mod_name == n or mod_name.startswith(f"{n}.") for n in names):
                sys.modules.pop(mod_name, None)
        # 刷新加载器路径记录，使 discover() 重新导入
        self._plugin_loader._loaded_paths.pop(plugin_name, None)

    def _build_module_info(
        self, entry_point: Any, loaded_obj: Any, meta_name: str
    ) -> dict[str, Any] | None:
        """
        构造模块 moduleInfo（首次加载与热重载共用）

        校验模块类为 BaseModule 子类（严格模式下不合规时跳过并返回 None），
        读取加载策略并组装与 entry-point 一致的元信息，
        同时挂载到模块对象供管理器读取。

        :param entry_point: entry-point 对象
        :param loaded_obj: entry-point 加载出的模块类
        :param meta_name: 模块名
        :return: moduleInfo 字典；严格模式跳过时返回 None

        {!--< internal-use >!--}
        内部方法，供 _process_entry_point 与热重载复用
        {!--< /internal-use >!--}
        """
        module_obj = sys.modules[loaded_obj.__module__]
        import importlib.metadata

        dist = (
            importlib.metadata.distribution(entry_point.dist.name)
            if entry_point.dist
            else None
        )

        # 检查模块是否继承自 BaseModule
        from ..Core.Bases.module import BaseModule

        is_base_module = inspect.isclass(loaded_obj) and issubclass(
            loaded_obj, BaseModule
        )

        if not is_base_module:
            # 严格模式：按级别决定容忍加载或拒绝（跳过）
            if self._strict().decide(meta_name, "module", "not_base_class"):
                return None

        # 运行时最低 SDK 版本检查：不满足时明确报错并跳过（声明缺失则放行）
        if not self._check_sdk_version(meta_name, "module", loaded_obj):
            return None

        # 获取模块加载策略
        strategy = self._get_load_strategy(loaded_obj)
        lazy_load = self._extract_strategy_value(strategy, "lazy_load", True)
        priority = self._extract_strategy_value(strategy, "priority", 0)
        # depends 归一化：单个模块名字符串按单元素列表处理；
        # 其余非列表形态按未声明处理并留痕
        depends_raw = self._extract_strategy_value(strategy, "depends", None)
        if depends_raw is None:
            depends: list = []
        elif isinstance(depends_raw, str):
            depends = [depends_raw] if depends_raw else []
        elif isinstance(depends_raw, (list, tuple, set)):
            depends = [d for d in depends_raw if isinstance(d, str) and d]
        else:
            logger.warning(
                i18n.t(
                    "loader.module.depends_invalid",
                    name=meta_name,
                    kind=type(depends_raw).__name__,
                )
            )
            depends = []

        top_level = []
        if entry_point.dist:
            top_level = self._finder.get_top_level_modules(entry_point.dist.name)

        module_info = {
            "meta": {
                "name": meta_name,
                "version": getattr(
                    module_obj, "__version__", dist.version if dist else "1.0.0"
                ),
                "description": getattr(module_obj, "__description__", ""),
                "author": getattr(module_obj, "__author__", ""),
                "license": getattr(module_obj, "__license__", ""),
                "package": entry_point.dist.name if entry_point.dist else None,
                "min_sdk_version": resolve_min_sdk_version(loaded_obj, meta_name),
                "lazy_load": lazy_load,
                "priority": priority,
                "depends": list(depends),
                "is_base_module": is_base_module,
                "top_level": top_level,
            },
            "module_class": loaded_obj,
            "strategy": strategy,
        }

        cast("Any", module_obj).moduleInfo = module_info
        return module_info

    async def _process_entry_point(
        self,
        entry_point: Any,
        objs: dict[str, Any],
        enabled_list: list[str],
        disabled_list: list[str],
        manager_instance: Any,
    ) -> tuple[dict[str, Any], list[str], list[str], bool]:
        """
        处理单个模块 entry-point

        :param entry_point: entry-point 对象
        :param objs: 模块对象字典
        :param enabled_list: 启用的模块列表
        :param disabled_list: 停用的模块列表
        :param manager_instance: 模块管理器实例

        :return:
            dict[str, Any]: 更新后的模块对象字典
            list[str]: 更新后的启用模块列表
            list[str]: 更新后的禁用模块列表
            bool: 是否为新模块

        :raises ImportError: 当模块加载失败时抛出
        """
        meta_name = entry_point.name

        proceed, is_new = self._ep_gate(meta_name, manager_instance)
        if not proceed:
            disabled_list.append(meta_name)
            return objs, enabled_list, disabled_list, is_new

        def _load_and_register() -> bool:
            loaded_obj = entry_point.load()
            module_info = self._build_module_info(entry_point, loaded_obj, meta_name)
            if module_info is None:
                return False

            module_obj = sys.modules[loaded_obj.__module__]
            objs[meta_name] = module_obj
            enabled_list.append(meta_name)
            return True

        self._guarded_ep_load("module", meta_name, _load_and_register)
        return objs, enabled_list, disabled_list, is_new

    def _extract_strategy_value(self, strategy: Any, key: str, default: Any) -> Any:
        """
        从策略对象或字典中提取值

        :param strategy: 策略对象（dict 或 ModuleLoadStrategy）
        :param key: 键名
        :param default: 默认值
        :return: 提取到的值或默认值

        {!--< internal-use >!--}
        内部方法，统一处理 dict 和 ModuleLoadStrategy 两种策略类型
        {!--< /internal-use >!--}
        """
        if isinstance(strategy, dict):
            return strategy.get(key, default)
        if hasattr(strategy, "_data"):
            return strategy._data.get(key, default)
        return default

    def _get_global_lazy_loading(self) -> bool:
        """
        获取全局懒加载配置

        :return: 是否启用懒加载（默认 True）

        {!--< internal-use >!--}
        内部方法，用于获取全局懒加载配置
        {!--< /internal-use >!--}
        """
        try:
            from ..runtime import get_framework_config

            framework_config = get_framework_config()
            return framework_config.get("enable_lazy_loading", True)
        except Exception as e:
            logger.debug(i18n.t("loader.module.config_failed", error=e))
            return True

    def _resolve_strategy(self, module_class: type) -> Any:
        """
        按优先级从模块类解析加载策略

        优先级：should_eager_load()（旧版兼容） → get_load_strategy()

        :param module_class: 模块类
        :return: 策略对象或 None

        {!--< internal-use >!--}
        内部方法，用于解析模块的加载策略
        {!--< /internal-use >!--}
        """
        # 优先检查旧方法 should_eager_load()
        if hasattr(module_class, "should_eager_load"):
            try:
                eager_load = module_class.should_eager_load()
                return {"lazy_load": not eager_load, "priority": 0}
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "loader.module.strategy_failed",
                        method="should_eager_load",
                        name=module_class.__name__,
                        error=e,
                    )
                )

        # 检查新方法 get_load_strategy()
        if hasattr(module_class, "get_load_strategy"):
            try:
                return module_class.get_load_strategy()
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "loader.module.strategy_failed",
                        method="get_load_strategy",
                        name=module_class.__name__,
                        error=e,
                    )
                )

        return None

    def _apply_global_lazy_loading(self, strategy: Any, lazy_load: bool) -> Any:
        """
        应用全局懒加载配置到策略

        :param strategy: 原始策略
        :param lazy_load: 懒加载值
        :return: 修改后的策略

        {!--< internal-use >!--}
        内部方法，用于应用全局配置覆盖
        {!--< /internal-use >!--}
        """
        if isinstance(strategy, dict):
            return dict(strategy, lazy_load=lazy_load)
        if hasattr(strategy, "_data"):
            from .strategy import ModuleLoadStrategy

            data = dict(strategy._data)
            data["lazy_load"] = lazy_load
            return ModuleLoadStrategy(**data)
        return strategy

    def _get_load_strategy(self, module_class: type) -> Any:
        """
        获取模块加载策略

        优先级：
        1. 模块的 should_eager_load() 方法（旧版兼容）
        2. 模块的 get_load_strategy() 方法
        3. 全局配置
        4. 默认策略

        全局配置会覆盖模块策略中的 lazy_load 设置

        :param module_class: Type 模块类
        :return: 加载策略对象或字典

        {!--< internal-use >!--}
        内部方法，用于获取模块的加载策略
        {!--< /internal-use >!--}
        """
        global_lazy_loading = self._get_global_lazy_loading()
        strategy = self._resolve_strategy(module_class)

        # 全局配置覆盖策略中的 lazy_load 设置
        if strategy is not None and not global_lazy_loading:
            strategy = self._apply_global_lazy_loading(strategy, False)

        return (
            strategy
            if strategy is not None
            else {"lazy_load": global_lazy_loading, "priority": 0}
        )

    async def register_to_manager(
        self, modules: list[str], module_objs: dict[str, Any], manager_instance: Any
    ) -> bool:
        """
        将模块类注册到管理器

        :param modules: 模块名称列表
        :param module_objs: 模块对象字典
        :param manager_instance: 模块管理器实例
        :return: 模块注册是否成功

        {!--< tips >!--}
        此方法由初始化协调器调用，仅注册模块类，不进行实例化
        {!--< /tips >!--}
        """
        register_tasks = []

        for module_name in modules:
            module_obj = module_objs[module_name]
            meta_name = module_obj.moduleInfo["meta"]["name"]
            module_class = module_obj.moduleInfo.get("module_class")

            async def register_module(name: str, obj: Any, cls: Any) -> bool:
                """注册单个模块"""
                try:
                    if cls is not None:
                        manager_instance.register(name, cls, obj.moduleInfo)
                        return True
                    if entry_point := self._finder.find_by_name(name):
                        module_class = entry_point.load()
                        manager_instance.register(name, module_class, obj.moduleInfo)
                        return True
                    return False
                except SystemExit as e:
                    self._strict().record_failure(
                        name,
                        "module",
                        "register_systemexit",
                        detail=f"SystemExit({e.code})",
                    )
                    logger.error(
                        i18n.t(
                            "loader.module.systemexit_single",
                            name=name,
                            code=e.code,
                        )
                    )
                    return False
                except Exception as e:
                    self._strict().record_failure(
                        name, "module", "register_failed", detail=str(e)
                    )
                    logger.error(
                        i18n.t("loader.module.register_failed", name=name, error=e)
                    )
                    return False

            register_tasks.append(register_module(meta_name, module_obj, module_class))

        # 等待所有注册任务完成
        register_results = await asyncio.gather(*register_tasks, return_exceptions=True)

        # 记录失败的模块并从列表中移除
        failed_modules = []
        for i, result in enumerate(register_results):
            module_name = modules[i]
            if isinstance(result, BaseException) or result is False:
                logger.warning(
                    i18n.t("loader.module.register_skipped", name=module_name)
                )
                failed_modules.append(module_name)

        for name in failed_modules:
            if name in modules:
                modules.remove(name)

        return True

    def _validate_dependencies(self, modules: list, module_objs: dict) -> dict:
        """
        验证所有模块的依赖是否满足

        :param modules: list 模块名称列表
        :param module_objs: dict 模块对象字典
        :return: dict 缺少依赖的模块映射 {模块名: [缺少的依赖列表]}

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        registered_names = set()
        for name in modules:
            meta = module_objs[name].moduleInfo["meta"]
            registered_names.add(meta["name"])

        missing = {}
        for name in modules:
            meta = module_objs[name].moduleInfo["meta"]
            meta_name = meta["name"]
            depends = meta.get("depends", [])
            if depends:
                unsatisfied = [d for d in depends if d not in registered_names]
                if unsatisfied:
                    missing[meta_name] = unsatisfied
        return missing

    def _topological_sort(self, modules: list, module_objs: dict) -> list:
        """
        基于依赖关系和优先级的拓扑排序

        :param modules: list 模块名称列表
        :param module_objs: dict 模块对象字典
        :return: list 排序后的模块 meta_name 列表

        :raises RuntimeError: 当检测到循环依赖时

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        meta_map = {}
        for name in modules:
            meta = module_objs[name].moduleInfo["meta"]
            meta_name = meta["name"]
            meta_map[meta_name] = meta

        all_names = set(meta_map.keys())
        graph = {}
        reverse_graph: dict[str, list[str]] = {name: [] for name in all_names}
        for name, meta in meta_map.items():
            deps = meta.get("depends", [])
            graph[name] = {d for d in deps if d in all_names}
            for dep in graph[name]:
                reverse_graph[dep].append(name)

        in_degree = {name: len(deps) for name, deps in graph.items()}
        queue = [name for name, deg in in_degree.items() if deg == 0]
        sorted_list = []

        while queue:
            queue.sort(
                key=lambda n: meta_map[n].get("priority", 0),
                reverse=True,
            )
            current = queue.pop(0)
            sorted_list.append(current)

            for name in reverse_graph[current]:
                in_degree[name] -= 1
                if in_degree[name] == 0:
                    queue.append(name)

        if len(sorted_list) != len(all_names):
            remaining = all_names - set(sorted_list)
            remaining_deps = {n: graph[n] & remaining for n in remaining}
            error = RuntimeError(i18n.t("core.module.circular_dependency", deps=remaining_deps))
            # 环成员及其下游依赖者（未进入排序结果的全部节点）
            error.cycle_members = frozenset(remaining)  # type: ignore[attr-defined]
            raise error

        return sorted_list

    def _mount_lazy_proxy(
        self,
        meta_name: str,
        module_obj: Any,
        manager_instance: Any,
        sdk_instance: Any,
        *,
        arm_stubs: bool = True,
    ) -> Any:
        """
        {!--< internal-use >!--}
        为模块挂载懒加载代理（LazyModule / ModuleActivator）并注册到管理器

        initialize_modules（首次加载）与单模块热重载（重挂代理）共用。

        :param meta_name: 模块注册名
        :param module_obj: 模块对象（moduleInfo 已挂载）
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :param arm_stubs: 是否武装 activate_on 触发器（False = 已加载模块
            重挂代理——模块已激活无需触发器，归眠时会重新武装）
        :return: 挂载的代理对象
        """
        strategy = module_obj.moduleInfo.get("strategy")
        activate_on = self._extract_strategy_value(strategy, "activate_on", None)
        if activate_on:
            lazy_module: Any = ModuleActivator(
                meta_name,
                module_obj.moduleInfo["module_class"],
                sdk_instance,
                module_obj.moduleInfo,
                manager_instance,
                activate_on=activate_on,
                arm_stubs=arm_stubs,
            )
            logger.trace(
                i18n.t(
                    "loader.module.mount_activator",
                    name=meta_name,
                )
            )
        else:
            lazy_module = LazyModule(
                meta_name,
                module_obj.moduleInfo["module_class"],
                sdk_instance,
                module_obj.moduleInfo,
                manager_instance,
            )
            logger.trace(i18n.t("loader.module.mount_lazy", name=meta_name))
        setattr(sdk_instance, meta_name, lazy_module)
        # 同步注册懒加载代理到管理器，使 module.get() 对未加载模块返回代理（透明懒加载）
        manager_instance.register_lazy(meta_name, lazy_module)
        return lazy_module

    def _apply_dormant_after(self, meta_name: str, module_obj: Any, manager_instance: Any) -> None:
        """
        {!--< internal-use >!--}
        解析 dormant_after 休眠声明（时长语法与 cooldown 同口径）；未声明 = 永不休眠

        :param meta_name: 模块注册名
        :param module_obj: 模块对象
        :param manager_instance: 模块管理器实例
        """
        dormant_after_raw = self._extract_strategy_value(
            module_obj.moduleInfo.get("strategy"), "dormant_after", None
        )
        if not dormant_after_raw:
            return
        try:
            from ..Core.Event.command_args import parse_duration

            manager_instance._dormant_after[meta_name] = parse_duration(
                str(dormant_after_raw)
            )
        except Exception:
            logger.debug(
                f"invalid dormant_after for '{meta_name}': {dormant_after_raw!r}"
            )

    async def _reload_finalize_mount(
        self,
        label: str,
        meta_name: str,
        new_module: Any,
        manager_instance: Any,
        sdk_instance: Any,
        *,
        was_loaded: bool,
    ) -> bool:
        """
        {!--< internal-use >!--}
        单模块重载/热装载成功后的挂载收尾（保持重载前活性）

        - eager 模块或重载前已加载：重新 load 实例
        - 懒加载/休眠声明模块：重挂代理（was_loaded 时绑定已加载实例；
          否则保持休眠，activate_on 触发器随新代码重建）
        - 无懒加载声明的已加载模块：直接挂真实实例（旧行为）

        :param label: 日志用组件名
        :param meta_name: 模块注册名
        :param new_module: 新模块对象
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :param was_loaded: 重载前是否处于已加载态
        :return: 是否成功
        """
        meta = new_module.moduleInfo.get("meta", {}) or {}
        lazy_load = meta.get("lazy_load", True)
        dormant_declared = meta_name in getattr(manager_instance, "_dormant_after", {})
        if was_loaded or not lazy_load:
            if not await manager_instance.load(meta_name):
                logger.error(
                    i18n.t(
                        "loader.module.reload_load_failed",
                        name=label,
                        error="load returned False",
                    )
                )
                return False
            if not (lazy_load or dormant_declared):
                # 非懒模块：直接挂真实实例（旧行为）
                setattr(sdk_instance, meta_name, manager_instance.get(meta_name))
                return True
        # 懒加载/休眠声明模块：重挂代理保持「归眠 → 透明唤醒」闭环
        # （单模块重载后不再强制激活懒加载模块）
        self._apply_dormant_after(meta_name, new_module, manager_instance)
        try:
            proxy = self._mount_lazy_proxy(
                meta_name, new_module, manager_instance, sdk_instance, arm_stubs=was_loaded
            )
            if was_loaded:
                proxy.bind_loaded_instance(manager_instance.get(meta_name))
        except TypeError:
            # sdk 对象不可 weakref（测试替身等极端场景）：退化为直接挂实例
            setattr(sdk_instance, meta_name, manager_instance.get(meta_name))
        return True

    async def load_new_plugin(
        self, plugin_name: str, manager_instance: Any, sdk_instance: Any
    ) -> "bool | None":
        """
        热装载新出现的本地插件（插件目录热发现：``on_created`` 消费）

        与单模块重载的差异：无旧实例可卸载，直接走 发现 → 注册 → 按加载
        策略挂载（懒加载挂代理、eager 即时加载）。

        :param plugin_name: 插件名
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :return: True 装载成功 / False 装载失败 / None 该名字不是模块插件
        """
        try:
            plugin_objs = self._plugin_loader.discover()
        except Exception as e:
            logger.error(i18n.t("loader.plugin.discovery_failed", error=e))
            return False
        new_module = plugin_objs.get(plugin_name)
        if new_module is None:
            return None
        new_meta_name = new_module.moduleInfo["meta"]["name"]
        try:
            manager_instance.register(
                new_meta_name, new_module.moduleInfo["module_class"], new_module.moduleInfo
            )
        except Exception as e:
            logger.error(
                i18n.t("loader.module.reload_register_failed", name=plugin_name, error=e)
            )
            return False
        if not await self._reload_finalize_mount(
            plugin_name,
            new_meta_name,
            new_module,
            manager_instance,
            sdk_instance,
            was_loaded=False,
        ):
            return False
        self._last_module_objs[plugin_name] = new_module
        logger.info(i18n.t("loader.module.hot_loaded", name=plugin_name))
        return True

    async def initialize_modules(
        self,
        modules: list[str],
        module_objs: dict[str, Any],
        manager_instance: Any,
        sdk_instance: Any,
    ) -> bool:
        """
        初始化模块（创建实例并挂载到 SDK）

        :param modules: 模块名称列表
        :param module_objs: 模块对象字典
        :param manager_instance: 模块管理器实例
        :param sdk_instance: SDK 实例
        :return: 模块初始化是否成功

        {!--< tips >!--}
        此方法处理模块的实际初始化和挂载
        支持模块间依赖声明和拓扑排序加载
        {!--< /tips >!--}
        """
        missing = self._validate_dependencies(modules, module_objs)
        if missing:
            for name, deps in missing.items():
                logger.warning(
                    i18n.t("loader.module.missing_deps", name=name, deps=deps)
                )

        skip_set = set()
        for name in modules:
            meta_name = module_objs[name].moduleInfo["meta"]["name"]
            if meta_name in missing:
                skip_set.add(name)
        valid_modules = [m for m in modules if m not in skip_set]

        try:
            sorted_meta_names = self._topological_sort(valid_modules, module_objs)
        except RuntimeError as e:
            logger.error(str(e))
            # 循环依赖拒绝加载：环成员及其下游依赖者不初始化；环外模块仍按拓扑序加载
            cycle_members = set(getattr(e, "cycle_members", ()) or ())
            acyclic_modules = [
                m
                for m in valid_modules
                if module_objs[m].moduleInfo["meta"]["name"] not in cycle_members
            ]
            for name in valid_modules:
                if name not in acyclic_modules:
                    skip_set.add(name)
            try:
                sorted_meta_names = self._topological_sort(acyclic_modules, module_objs)
            except RuntimeError:
                sorted_meta_names = [
                    module_objs[m].moduleInfo["meta"]["name"] for m in acyclic_modules
                ]

        name_to_entry = {}
        for name in valid_modules:
            meta_name = module_objs[name].moduleInfo["meta"]["name"]
            name_to_entry[meta_name] = name

        for meta_name in sorted_meta_names:
            entry_name = name_to_entry[meta_name]
            if entry_name in skip_set:
                continue

            # 安全校验：防止模块名称覆盖 SDK 关键属性
            if not _validate_sdk_attr_name(meta_name):
                logger.warning(i18n.t("loader.module.skip_invalid", name=meta_name))
                continue

            try:
                module_obj = module_objs[entry_name]
                meta = module_obj.moduleInfo["meta"]
                lazy_load = meta.get("lazy_load", True)

                if lazy_load:
                    self._mount_lazy_proxy(
                        meta_name, module_obj, manager_instance, sdk_instance
                    )
                    # 休眠声明解析（时长语法与 cooldown 同口径）；未声明 = 永不休眠
                    self._apply_dormant_after(meta_name, module_obj, manager_instance)
                else:
                    result = await manager_instance.load(meta_name)
                    if result:
                        setattr(
                            sdk_instance, meta_name, manager_instance.get(meta_name)
                        )
                        logger.trace(
                            i18n.t("loader.module.mount_eager", name=meta_name)
                        )
                    else:
                        logger.warning(
                            i18n.t(
                                "loader.module.immediate_load_failed", name=meta_name
                            )
                        )
            except SystemExit as e:
                self._strict().record_failure(
                    meta_name,
                    "module",
                    "init_systemexit",
                    detail=f"SystemExit({e.code})",
                )
                logger.warning(
                    i18n.t(
                        "loader.module.systemexit_single",
                        name=meta_name,
                        code=e.code,
                    )
                )
            except Exception as e:
                self._strict().record_failure(
                    meta_name, "module", "init_failed", detail=str(e)
                )
                logger.warning(
                    i18n.t("loader.module.init_failed", name=meta_name, error=e)
                )
                from ..runtime.diagnostics import log_diagnostic

                log_diagnostic(
                    e,
                    hint_key="loader.module.diag_hint",
                    hint_params={"name": meta_name},
                )

        # 存在休眠声明的模块：确保清扫器已启动（幂等；无声明时不启动）
        if getattr(manager_instance, "_dormant_after", None):
            ensure_sweeper = getattr(manager_instance, "_ensure_dormancy_sweeper", None)
            if ensure_sweeper is not None:
                try:
                    ensure_sweeper()
                except Exception:
                    pass

        return True


class LazyModule:
    """
    懒加载模块包装器

    当模块第一次被访问时才进行实例化

    {!--< tips >!--}
    1. 模块的实际实例化会在第一次属性访问时进行
    2. 依赖模块会在被使用时自动初始化
    3. 对于继承自 BaseModule 的模块，会自动调用生命周期方法
    {!--< /tips >!--}
    """

    # 使用 __slots__ 减少每个实例的内存占用（避免 __dict__）
    # 同时配合 _sdk_ref 的 weakref 设计，避免 SDK <-> LazyModule 循环引用
    # 从而减少分代 GC 的循环检测压力
    __slots__ = (
        "__weakref__",
        "_init_failed",
        "_init_failed_at",
        "_init_needs_sdk",
        "_initialized",
        "_instance",
        "_is_base_module",
        "_manager_instance",
        "_module_class",
        "_module_info",
        "_module_name",
        "_needs_async_init",
        "_sdk_ref",
        "moduleInfo",
    )

    def __init__(
        self,
        module_name: str,
        module_class: type,
        sdk_ref: Any,
        module_info: dict[str, Any],
        manager_instance: Any,
    ) -> None:
        """
        初始化懒加载包装器

        :param module_name: str 模块名称
        :param module_class: Type 模块类
        :param sdk_ref: Any SDK 引用
        :param module_info: dict[str, Any] 模块信息字典
        :param manager_instance: 模块管理器实例
        """
        object.__setattr__(self, "_module_name", module_name)
        object.__setattr__(self, "_module_class", module_class)
        # SDK 对本包装器持有强引用（setattr 到 SDK 实例上），
        # 此处使用 weakref 反向引用 SDK，打破 SDK <-> LazyModule 的循环引用，
        # 避免触发 CPython 的循环引用检测（分代 GC 全量扫描）
        object.__setattr__(self, "_sdk_ref", weakref.ref(sdk_ref))
        object.__setattr__(self, "_module_info", module_info)
        object.__setattr__(self, "_instance", None)
        object.__setattr__(self, "_initialized", False)
        object.__setattr__(self, "_init_failed", False)
        object.__setattr__(self, "_init_failed_at", 0.0)
        object.__setattr__(self, "_manager_instance", manager_instance)
        object.__setattr__(
            self,
            "_is_base_module",
            module_info.get("meta", {}).get("is_base_module", False),
        )
        # 缓存 __init__ 签名分析结果，避免每次初始化重复调用 inspect.signature
        try:
            init_params = inspect.signature(module_class.__init__).parameters
            object.__setattr__(self, "_init_needs_sdk", "sdk" in init_params)
        except (ValueError, TypeError):
            object.__setattr__(self, "_init_needs_sdk", False)
        object.__setattr__(self, "_needs_async_init", False)

    def bind_loaded_instance(self, instance: Any) -> None:
        """
        将代理绑定到已加载的实例，直接进入「已激活」态（不触发懒初始化）

        {!--< internal-use >!--}
        单模块热重载路径使用：重载成功且实例已 load 后重挂代理并绑定，
        保持重载前活性（后续归眠 → 透明唤醒的闭环不破坏）。

        :param instance: 管理器中已加载的实例
        """
        object.__setattr__(self, "_instance", instance)
        object.__setattr__(self, "_initialized", True)
        object.__setattr__(self, "_init_failed", False)
        object.__setattr__(self, "_init_failed_at", 0.0)
        object.__setattr__(self, "_needs_async_init", False)

    async def _initialize(self) -> None:
        """
        实际初始化模块

        :raises Exception: 当模块初始化失败时抛出

        {!--< internal-use >!--}
        内部方法，执行实际的模块初始化
        {!--< /internal-use >!--}
        """
        if object.__getattribute__(self, "_initialized"):
            return
        # 失败冷却：冷却窗口内短路（避免每次属性访问都重试的开销），冷却
        # 结束自动清除失败标志允许重试（旧语义为失败后代理永久死亡）
        if object.__getattribute__(self, "_init_failed"):
            self._maybe_reset_init_failed()
            if object.__getattribute__(self, "_init_failed"):
                return

        module_name = object.__getattribute__(self, "_module_name")
        logger.debug(i18n.t("loader.module.init_lazy_start", name=module_name))

        try:
            is_base_module = object.__getattribute__(self, "_is_base_module")

            if is_base_module:
                # BaseModule: 通过 manager.load() 统一处理实例化和 on_load
                # 避免 LazyModule 自行创建实例导致双重实例化
                manager_instance = object.__getattribute__(self, "_manager_instance")
                success = await manager_instance.load(module_name)

                if not success:
                    raise RuntimeError(
                        i18n.t("core.module.manager_load_failed", name=module_name)
                    )

                # 使用 manager 中创建的实例（唯一的真实实例）
                instance = manager_instance.get(module_name)
                if instance is None:
                    raise RuntimeError(
                        i18n.t("core.module.manager_get_none", name=module_name)
                    )

                # 确保 moduleInfo 已设置
                module_info = object.__getattribute__(self, "_module_info")
                if not hasattr(instance, "moduleInfo") or instance.moduleInfo is None:
                    instance.moduleInfo = module_info

                object.__setattr__(self, "_instance", instance)
            else:
                # 非 BaseModule: 保持原有行为，LazyModule 自行实例化
                module_class = object.__getattribute__(self, "_module_class")

                if object.__getattribute__(self, "_init_needs_sdk"):
                    sdk_ref = object.__getattribute__(self, "_sdk_ref")()
                    instance = module_class(sdk_ref)
                else:
                    instance = module_class()

                instance.moduleInfo = object.__getattribute__(self, "_module_info")

                object.__setattr__(self, "_instance", instance)

            object.__setattr__(self, "_initialized", True)
            # 清除异步初始化标志：手动 await load_module 成功后恢复正常属性访问
            object.__setattr__(self, "_needs_async_init", False)

            await lifecycle.submit_event(
                "module.init",
                msg=i18n.t(
                    "loader.module.init_complete",
                    name=object.__getattribute__(self, "_module_name"),
                ),
                data={
                    "module_name": object.__getattribute__(self, "_module_name"),
                    "success": True,
                },
            )
            logger.debug(
                i18n.t(
                    "loader.module.lazy_init_done",
                    name=object.__getattribute__(self, "_module_name"),
                )
            )

        except SystemExit as e:
            module_name = object.__getattribute__(self, "_module_name")
            await lifecycle.submit_event(
                "module.init",
                msg=i18n.t("loader.module.systemexit", name=module_name),
                data={"module_name": module_name, "success": False},
            )
            logger.error(
                i18n.t(
                    "loader.module.systemexit_single",
                    name=module_name,
                    code=e.code,
                )
            )
            object.__setattr__(self, "_initialized", False)
            object.__setattr__(self, "_init_failed", True)
            object.__setattr__(self, "_init_failed_at", time.monotonic())
        except Exception as e:
            await lifecycle.submit_event(
                "module.init",
                msg=i18n.t("loader.module.init_failed_msg", error=e),
                data={
                    "module_name": object.__getattribute__(self, "_module_name"),
                    "success": False,
                },
            )
            logger.error(
                i18n.t(
                    "loader.module.lazy_init_failed",
                    name=object.__getattribute__(self, "_module_name"),
                    error=e,
                )
            )
            from ..runtime.diagnostics import log_diagnostic

            log_diagnostic(
                e,
                hint_key="loader.module.diag_hint",
                hint_params={
                    "name": object.__getattribute__(self, "_module_name")
                },
            )
            object.__setattr__(self, "_initialized", False)
            object.__setattr__(self, "_init_failed", True)
            object.__setattr__(self, "_init_failed_at", time.monotonic())

    def _maybe_reset_init_failed(self) -> None:
        """
        {!--< internal-use >!--}
        初始化失败冷却：超过 ``ACTIVATE_RETRY_COOLDOWN_SECS`` 后清除失败标志

        旧语义为失败后代理永久死亡（``_init_failed`` 永久短路）；现改为与
        ModuleActivator 对齐的冷却重试——冷却窗口内保持短路（避免每次属性
        访问都重试的开销），冷却结束自动允许重试。休眠唤醒失败因此具备
        自恢复路径。
        """
        if not object.__getattribute__(self, "_init_failed"):
            return
        failed_at = object.__getattribute__(self, "_init_failed_at")
        if failed_at and (time.monotonic() - failed_at) >= ACTIVATE_RETRY_COOLDOWN_SECS:
            object.__setattr__(self, "_init_failed", False)
            object.__setattr__(self, "_init_failed_at", 0.0)

    def reset_for_sleep(self) -> None:
        """
        {!--< internal-use >!--}
        归眠：清空实例态，使代理回到"未激活"状态

        代理对象本身保留（sdk 属性与管理器懒注册不动），下次访问照常走
        懒初始化路径透明复活。ModuleActivator 覆写本方法以同时重置激活态
        并重新武装触发器 stub。
        """
        object.__setattr__(self, "_instance", None)
        object.__setattr__(self, "_initialized", False)
        object.__setattr__(self, "_init_failed", False)
        object.__setattr__(self, "_init_failed_at", 0.0)
        object.__setattr__(self, "_needs_async_init", False)

    def _ensure_initialized(self) -> None:
        """
        确保模块已初始化

        {!--< internal-use >!--}
        内部方法，检查并确保模块已初始化
        {!--< internal-use >!--}

        设计说明：
        - 支持同步/异步透明的懒加载机制，用户无需感知差异
        - BaseModule 在异步上下文中通过辅助线程完成初始化
        - BaseModule 在同步上下文中使用 asyncio.run() 确保初始化完成
        - 非 BaseModule 保持原有逻辑，支持同步初始化
        {!--< internal-use >!--}
        """
        if object.__getattribute__(self, "_initialized"):
            return
        # 已失败则进入冷却判定：窗口内短路，冷却结束自动允许重试
        if object.__getattribute__(self, "_init_failed"):
            self._maybe_reset_init_failed()
            if object.__getattribute__(self, "_init_failed"):
                return

        try:
            loop = asyncio.get_running_loop()

            if object.__getattribute__(self, "_is_base_module"):
                if loop.is_running():
                    self._init_in_background_thread()
                else:
                    loop.run_until_complete(self._initialize())
                return

            init_method = getattr(
                object.__getattribute__(self, "_module_class"), "__init__", None
            )

            if inspect.iscoroutinefunction(init_method):
                object.__setattr__(self, "_needs_async_init", True)
                logger.warning(
                    i18n.t(
                        "loader.module.async_init_hint",
                        name=object.__getattribute__(self, "_module_name"),
                    )
                )
                return
            self._initialize_sync()
        except RuntimeError:
            asyncio.run(self._initialize())

    def _init_in_background_thread(self) -> None:
        """
        在辅助线程中运行异步初始化，当前线程同步等待完成

        {!--< internal-use >!--}
        当 _ensure_initialized 在已有事件循环中被调用时，无法使用
        run_until_complete (会死锁)。通过在新线程中创建独立的事件循环
        来运行异步初始化，同时当前线程通过 threading.Event 同步等待。
        {!--< internal-use >!--}
        """
        init_done = threading.Event()
        init_error: list[SystemExit | Exception | None] = [None]

        def _run_init():
            new_loop = asyncio.new_event_loop()
            try:
                new_loop.run_until_complete(self._initialize())
            except SystemExit as e:
                init_error[0] = e
                object.__setattr__(self, "_init_failed", True)
                object.__setattr__(self, "_init_failed_at", time.monotonic())
            except Exception as e:
                init_error[0] = e
                object.__setattr__(self, "_init_failed", True)
                object.__setattr__(self, "_init_failed_at", time.monotonic())
            finally:
                new_loop.close()
                init_done.set()

        t = threading.Thread(target=_run_init, daemon=True)
        t.start()
        from ..Core.constants import MODULE_ASYNC_INIT_WAIT_TIMEOUT_SECS

        if not init_done.wait(MODULE_ASYNC_INIT_WAIT_TIMEOUT_SECS):
            # 初始化卡死的兜底：调用方线程（可能是主事件循环线程）无界等待
            # 会死锁整个事件处理；后台线程继续运行，模块完成初始化前不可用
            logger.warning(
                i18n.t(
                    "loader.module.background_init_timeout",
                    name=object.__getattribute__(self, "_module_name"),
                    timeout=f"{MODULE_ASYNC_INIT_WAIT_TIMEOUT_SECS:g}",
                )
            )

        if init_error[0] is not None:
            logger.warning(
                i18n.t(
                    "loader.module.background_init_failed",
                    name=object.__getattribute__(self, "_module_name"),
                    error=init_error[0],
                )
            )

    def _initialize_sync(self) -> None:
        """
        同步初始化模块

        {!--< internal-use >!--}
        内部方法，在同步上下文中初始化模块
        {!--< /internal-use >!--}
        """
        if object.__getattribute__(self, "_initialized"):
            return
        if object.__getattribute__(self, "_init_failed"):
            self._maybe_reset_init_failed()
            if object.__getattribute__(self, "_init_failed"):
                return

        logger.debug(
            i18n.t(
                "loader.module.sync_init_start",
                name=object.__getattribute__(self, "_module_name"),
            )
        )

        try:
            module_class = object.__getattribute__(self, "_module_class")

            if object.__getattribute__(self, "_init_needs_sdk"):
                sdk_ref = object.__getattribute__(self, "_sdk_ref")()
                instance = module_class(sdk_ref)
            else:
                instance = module_class()

            instance.moduleInfo = object.__getattribute__(self, "_module_info")
            object.__setattr__(self, "_instance", instance)
            object.__setattr__(self, "_initialized", True)
            object.__setattr__(self, "_needs_async_init", False)

            logger.debug(
                i18n.t(
                    "loader.module.sync_init_done",
                    name=object.__getattribute__(self, "_module_name"),
                )
            )

        except SystemExit as e:
            logger.error(
                i18n.t(
                    "loader.module.systemexit_single",
                    name=object.__getattribute__(self, "_module_name"),
                    code=e.code,
                )
            )
            object.__setattr__(self, "_initialized", False)
            object.__setattr__(self, "_init_failed", True)
            object.__setattr__(self, "_init_failed_at", time.monotonic())
        except Exception as e:
            logger.error(
                i18n.t(
                    "loader.module.sync_init_failed",
                    name=object.__getattribute__(self, "_module_name"),
                    error=e,
                )
            )
            object.__setattr__(self, "_initialized", False)
            object.__setattr__(self, "_init_failed", True)
            object.__setattr__(self, "_init_failed_at", time.monotonic())

    async def _complete_async_init(self) -> None:
        """
        完成异步初始化部分

        {!--< internal-use >!--}
        内部方法，处理模块的异步初始化部分
        {!--< /internal-use >!--}
        """
        if not object.__getattribute__(self, "_initialized"):
            return

        try:
            # _initialize 已经通过 manager.load() 完成了 BaseModule 的 on_load
            # 这里只需要提交生命周期事件即可
            await lifecycle.submit_event(
                "module.init",
                msg=i18n.t(
                    "loader.module.init_complete",
                    name=object.__getattribute__(self, "_module_name"),
                ),
                data={
                    "module_name": object.__getattribute__(self, "_module_name"),
                    "success": True,
                },
            )
            logger.debug(
                i18n.t(
                    "core.loader.lazy_async_init_done",
                    name=object.__getattribute__(self, "_module_name"),
                )
            )
        except Exception as e:
            await lifecycle.submit_event(
                "module.init",
                msg=i18n.t("loader.module.init_failed_msg", error=e),
                data={
                    "module_name": object.__getattribute__(self, "_module_name"),
                    "success": False,
                },
            )
            logger.error(
                i18n.t(
                    "core.loader.lazy_async_init_failed",
                    name=object.__getattribute__(self, "_module_name"),
                    error=e,
                )
            )
            from ..runtime.diagnostics import log_diagnostic

            log_diagnostic(
                e,
                hint_key="loader.module.diag_hint",
                hint_params={
                    "name": object.__getattribute__(self, "_module_name")
                },
            )

    def __getattr__(self, name: str) -> Any:
        """
        属性访问时触发初始化（仅在 __getattribute__ 未命中时调用）

        :param name: str 属性名
        :return: Any 属性值
        """
        # 注意：不要在此处添加 logger.trace 等热路径日志。
        # __getattr__ / __getattribute__ 会在每次属性访问时触发，
        # 额外的字符串格式化与日志调用会带来明显的 CPU 与 GC 开销。
        if object.__getattribute__(self, "_needs_async_init"):
            _module_name = object.__getattribute__(self, "_module_name")
            raise RuntimeError(
                i18n.t("loader.module.needs_async_load", name=_module_name)
            )

        self._ensure_initialized()
        return getattr(object.__getattribute__(self, "_instance"), name)

    def __setattr__(self, name: str, value: Any) -> None:
        """
        属性设置

        :param name: str 属性名
        :param value: Any 属性值
        """
        if name.startswith("_") or name == "moduleInfo":
            object.__setattr__(self, name, value)
            return

        if not object.__getattribute__(self, "_initialized"):
            # 未初始化时不要在这里隐式吞掉值落到包装器上，避免产生意外状态
            if object.__getattribute__(self, "_init_failed"):
                raise RuntimeError(
                    i18n.t(
                        "loader.module.init_failed_attr_set",
                        name=object.__getattribute__(self, "_module_name"),
                        attr=name,
                    )
                )
            self._ensure_initialized()

        setattr(object.__getattribute__(self, "_instance"), name, value)

    def __delattr__(self, name: str) -> None:
        """
        属性删除

        :param name: str 属性名
        """
        if name.startswith("_") or name == "moduleInfo":
            object.__delattr__(self, name)
            return

        self._ensure_initialized()
        delattr(object.__getattribute__(self, "_instance"), name)

    def __getattribute__(self, name: str) -> Any:
        """
        属性访问，初始化后直接委托给实际实例

        :param name: str 属性名
        :return: Any 属性值

        {!--< internal-use >!--}
        这是极热路径（Python 内部、hasattr、repr 等都会走这里），
        因此必须保持轻量：不做日志、不做多余的属性查找。
        {!--< /internal-use >!--}
        """
        if name.startswith("_") or name == "moduleInfo":
            return object.__getattribute__(self, name)

        if not object.__getattribute__(self, "_initialized"):
            if object.__getattribute__(self, "_init_failed"):
                self._maybe_reset_init_failed()
                if object.__getattribute__(self, "_init_failed"):
                    raise ModuleNotAvailableError(
                        object.__getattribute__(self, "_module_name"),
                        name,
                        i18n.t(
                            "loader.module.init_failed_attr_get",
                            name=object.__getattribute__(self, "_module_name"),
                            attr=name,
                        ),
                    )
            self._ensure_initialized()
            # 初始化可能刚刚失败（同步路径会在 _initialize_sync 中标记），
            # 此时给出明确的类型化异常，避免后续回落到 AttributeError 造成困惑
            if object.__getattribute__(self, "_init_failed"):
                raise ModuleNotAvailableError(
                    object.__getattribute__(self, "_module_name"),
                    name,
                    i18n.t(
                        "loader.module.init_failed_attr_get",
                        name=object.__getattribute__(self, "_module_name"),
                        attr=name,
                    ),
                )

        instance = object.__getattribute__(self, "_instance")
        if instance is not None:
            return getattr(instance, name)
        return object.__getattribute__(self, name)

    def __dir__(self) -> list[str]:
        """
        返回模块属性列表

        :return: list[str] 属性列表
        """
        if object.__getattribute__(self, "_initialized"):
            return dir(object.__getattribute__(self, "_instance"))
        return list(object.__getattribute__(self, "_module_class").__dict__.keys())

    def __repr__(self) -> str:
        """
        返回模块表示字符串

        :return: str 表示字符串
        """
        if object.__getattribute__(self, "_initialized"):
            return repr(object.__getattribute__(self, "_instance"))
        return f"<LazyModule {object.__getattribute__(self, '_module_name')} (not initialized)>"

    def __call__(self, *args, **kwargs):
        """
        代理函数调用

        :param args: 位置参数
        :param kwargs: 关键字参数
        :return: 调用结果
        """
        self._ensure_initialized()
        instance = object.__getattribute__(self, "_instance")
        return instance(*args, **kwargs)


# ==============================================================================
# 事件驱动懒激活（activate_on）
# ==============================================================================


def parse_activate_on(activate_on: Any) -> tuple[list[tuple[str, str | None]], list[str]]:
    """
    解析 activate_on 触发器声明

    支持 str / list / dict 三种形式的自由混合：

    - ``str``：事件类型级触发，如 ``"message"``、``"notice"``
    - ``dict``：单键映射，键为事件类型或 ``command``
      - ``{"message": "private"}``：事件类型 + detail_type（消息的 detail_type 即会话类型）
      - ``{"notice": "group_member_increase"}``：事件类型 + detail_type
      - ``{"command": "roll"}``：命令名触发，值为命令名 / 命令名列表
      - ``{"command": {"name": "dice", "help": "掷一个骰子"}}``：命令名 + 元数据声明
    - ``list``：以上各项的混合列表

    :param activate_on: activate_on 声明值（str / dict / list）
    :return: ``(event_triggers, command_triggers)``
        - event_triggers: ``[(event_type, detail_type | None), ...]``
        - command_triggers: ``[命令名, ...]``（已去重，保持声明顺序）

    :example:
    >>> event_triggers, command_triggers = parse_activate_on(
    ...     ["message", {"notice": "group_member_increase"}, {"command": "roll"}]
    ... )
    >>> event_triggers
    [('message', None), ('notice', 'group_member_increase')]
    >>> command_triggers
    ['roll']
    """
    event_triggers: list[tuple[str, str | None]] = []
    command_triggers: list[str] = []
    _seen_commands: set[str] = set()

    if activate_on is None:
        return event_triggers, command_triggers

    items = activate_on if isinstance(activate_on, list) else [activate_on]
    for item in items:
        if isinstance(item, str):
            event_triggers.append((item, None))
        elif isinstance(item, dict):
            for key, value in item.items():
                if key == "command":
                    _collect_command_names(value, command_triggers, _seen_commands)
                else:
                    if isinstance(value, dict):
                        # 事件 detail_type 误写为 dict：条件永假，明确告警而非静默失效
                        logger.warning(
                            i18n.t(
                                "loader.activate.unsupported_detail_type",
                                event_type=key,
                            )
                        )
                        continue
                    details = value if isinstance(value, list) else [value]
                    event_triggers.extend((key, detail) for detail in details)
        else:
            logger.warning(
                i18n.t(
                    "loader.activate.unsupported_trigger",
                    trigger=item,
                )
            )
    return event_triggers, command_triggers


def _collect_command_names(
    value: Any,
    command_triggers: list[str],
    seen: set[str],
) -> None:
    """
    收集命令触发器名称（支持 str / list / dict 三种形式）

    - ``str``：命令名
    - ``list``：命令名列表（元素为 str 或 dict）
    - ``dict``：命令声明（含 ``name`` 字段，缺省时告警并忽略）

    :param value: ``command`` 键的值
    :param command_triggers: 命令名列表（就地追加）
    :param seen: 已收集命令名集合（去重，保持声明顺序）
    """
    if isinstance(value, str):
        if value not in seen:
            seen.add(value)
            command_triggers.append(value)
    elif isinstance(value, list):
        for item in value:
            _collect_command_names(item, command_triggers, seen)
    elif isinstance(value, dict):
        name = value.get("name")
        if not name or not isinstance(name, str):
            logger.warning(i18n.t("loader.activate.command_name_required"))
            return
        if name not in seen:
            seen.add(name)
            command_triggers.append(name)
    else:
        logger.warning(
            i18n.t("loader.activate.unsupported_trigger", trigger=value)
        )


def _extract_command_meta(activate_on: Any) -> dict[str, dict[str, Any]]:
    """
    提取命令触发器的元数据声明（dict 形式）

    仅 ``{"command": {...}}`` 的 dict 声明携带元数据（help / usage / group /
    aliases / hidden）；简写与列表形式不携带，其帮助文本由 ``_command_stub_help``
    的回退链兜底。同名命令同时以简写与 dict 声明时，dict 声明优先（此处仅收集
    dict 声明，简写不产生元数据条目，天然被 dict 覆盖）。

    :param activate_on: activate_on 声明值
    :return: ``{命令名: {"help": ..., "usage": ..., "group": ..., "aliases": [...], "hidden": ...}}``
    """
    meta: dict[str, dict[str, Any]] = {}

    if activate_on is None:
        return meta

    items = activate_on if isinstance(activate_on, list) else [activate_on]
    for item in items:
        if not isinstance(item, dict):
            continue
        for key, value in item.items():
            if key == "command":
                _extract_command_meta_value(value, meta)
    return meta


def _extract_command_meta_value(
    value: Any,
    meta: dict[str, dict[str, Any]],
) -> None:
    """
    递归收集 dict 形式的命令元数据声明

    :param value: ``command`` 键的值
    :param meta: 命令元数据字典（就地追加）
    """
    if isinstance(value, list):
        for item in value:
            _extract_command_meta_value(item, meta)
        return
    if not isinstance(value, dict):
        return

    name = value.get("name")
    if not name or not isinstance(name, str):
        return

    aliases = value.get("aliases")
    if aliases is None:
        aliases = []
    elif isinstance(aliases, str):
        aliases = [aliases]
    elif not isinstance(aliases, list):
        aliases = []

    meta[name] = {
        "help": value.get("help"),
        "usage": value.get("usage"),
        "group": value.get("group"),
        "aliases": list(aliases),
        "hidden": bool(value.get("hidden", False)),
    }


class ModuleActivator(LazyModule):
    """
    事件驱动懒激活模块包装器

    在 LazyModule 基础上，通过 ``get_load_strategy()`` 中声明的 ``activate_on``
    触发器，在首个匹配事件/命令到达时自动加载模块，而非等待属性访问。

    事件触发器 stub 以 owner 身份注册到对应事件管理器（message/notice/request/meta），
    参与模块作用域过滤；命令触发器 stub 以同名占位命令注册到命令管理器。

    {!--< tips >!--}
    1. stub 以 owner 走作用域过滤：模块未对该 Bot / 会话 / 平台启用时不触发
    2. 激活成功后自动注销所有 stub，模块按普通模块继续运行
    3. 激活失败保留 stub：冷却期（ACTIVATE_RETRY_COOLDOWN_SECS）内短路避免
       重复尝试，冷却后再次触发可自动重试
    {!--< /tips >!--}
    """

    # 使用 __slots__ 与基类保持一致，避免引入 __dict__
    __slots__ = (
        "_activated",
        "_activation_failed",
        "_activation_failed_at",
        "_activation_lock",
        "_command_meta",
        "_command_stubs",
        "_command_triggers",
        "_event_stubs",
        "_event_triggers",
    )

    def __init__(
        self,
        module_name: str,
        module_class: type,
        sdk_ref: Any,
        module_info: dict[str, Any],
        manager_instance: Any,
        *,
        activate_on: Any,
        arm_stubs: bool = True,
    ) -> None:
        """
        初始化事件驱动懒激活包装器

        :param module_name: str 模块名称
        :param module_class: Type 模块类
        :param sdk_ref: Any SDK 引用
        :param module_info: dict[str, Any] 模块信息字典
        :param manager_instance: 模块管理器实例
        :param activate_on: 触发器声明（str / dict / list）
        :param arm_stubs: 是否武装 activate_on 触发器 stub（True = 常规懒激活；
            False = 已加载模块重载后重挂代理——模块已激活无需触发器，
            归眠时 reset_for_sleep → _rearm_stubs 会重新武装）
        """
        super().__init__(module_name, module_class, sdk_ref, module_info, manager_instance)
        object.__setattr__(self, "_activation_lock", asyncio.Lock())
        object.__setattr__(self, "_activated", False)
        object.__setattr__(self, "_activation_failed", False)
        object.__setattr__(self, "_activation_failed_at", 0.0)
        object.__setattr__(self, "_event_stubs", [])
        object.__setattr__(self, "_command_stubs", [])

        event_triggers, command_triggers = parse_activate_on(activate_on)
        object.__setattr__(self, "_event_triggers", event_triggers)
        object.__setattr__(self, "_command_triggers", command_triggers)
        object.__setattr__(self, "_command_meta", _extract_command_meta(activate_on))

        if arm_stubs:
            self._register_stubs()
        else:
            object.__setattr__(self, "_activated", True)

    # ------------------------------------------------------------------
    # stub 注册
    # ------------------------------------------------------------------

    def _register_stubs(self) -> None:
        """注册事件与命令触发器 stub"""
        from ..Core.Event import message, meta, notice, request
        from ..runtime.context import owner_scope

        managers = {
            "message": message,
            "notice": notice,
            "request": request,
            "meta": meta,
        }

        module_name = object.__getattribute__(self, "_module_name")

        # 事件触发器：注册到对应事件管理器的 BaseEventHandler
        for event_type, detail_type in object.__getattribute__(self, "_event_triggers"):
            manager = managers.get(event_type)
            if manager is None:
                logger.warning(
                    i18n.t(
                        "loader.activate.unsupported_event_type",
                        event_type=event_type,
                        module=module_name,
                    )
                )
                continue

            event_handler = manager.handler
            if detail_type:
                from ..Core.text_match import compile_entry_matcher

                _detail_matcher = compile_entry_matcher(str(detail_type))
                condition = lambda e, m=_detail_matcher: m(e.get("detail_type") or "")
            else:
                condition = None

            async def _stub_event(event: Any, _handler=event_handler) -> None:
                await self._activate_and_forward(_handler, event)

            with owner_scope(module_name):
                event_handler.register(
                    _stub_event,
                    priority=ACTIVATION_STUB_PRIORITY,
                    condition=condition,
                )
            self._event_stubs.append((event_handler, _stub_event))

        # 命令触发器：注册占位命令（镜像 @command() 的用户级参数）
        # 注意：命令触发是"主动"的——用户必须先输入命令才会激活模块，
        # 因此占位命令默认对 Help / 命令总览可见，否则用户无从得知命令存在，
        # 命令触发将永远无法激活模块（与事件触发的"被动到达"不同）。
        # dict 声明可携带 help/usage/group/aliases/hidden：声明 hidden=True 的
        # 命令其占位同样隐藏（与激活后真实命令的隐藏语义对齐）。
        command_meta = object.__getattribute__(self, "_command_meta")
        for cmd_name in object.__getattribute__(self, "_command_triggers"):
            async def _stub_command(event: Any, _name=cmd_name) -> None:
                await self._activate_and_forward_command(_name, event)

            from ..Core.Event.command import command

            meta = command_meta.get(cmd_name) or {}
            with owner_scope(module_name):
                command(
                    cmd_name,
                    aliases=meta.get("aliases") or None,
                    group=meta.get("group"),
                    hidden=bool(meta.get("hidden", False)),
                    help=self._command_stub_help(cmd_name),
                    usage=meta.get("usage"),
                )(_stub_command)
            self._command_stubs.append(_stub_command)

    def _command_stub_help(self, cmd_name: str) -> str:
        """
        生成命令触发占位命令的帮助文本（模块未加载时展示）

        回退链（逐层取值，取到即止）：

        1. ``activate_on`` dict 声明的命令级 ``help``（最精确）
        2. 模块 ``get_meta()`` 的 ``description``（静态方法，无需实例化）
        3. 模块 ``__description__``（moduleInfo.meta.description）
        4. 包元数据的 ``Summary``（PyPI 包简介；本地插件无包信息时跳过）
        5. 通用提示（说明该命令首次使用会自动加载对应模块）

        :param cmd_name: 命令名
        :return: 帮助文本
        """
        # 1. activate_on dict 声明的命令级 help
        declared = (object.__getattribute__(self, "_command_meta").get(cmd_name) or {}).get("help")
        if isinstance(declared, dict):
            # 防御：误写 i18n 字典时取 default，避免展示原始字典
            declared = declared.get("default")
        if declared:
            return str(declared)

        module_info = object.__getattribute__(self, "_module_info") or {}

        # 2. 模块类 get_meta() 的 description
        try:
            module_class = object.__getattribute__(self, "_module_class")
            get_meta = getattr(module_class, "get_meta", None)
            if callable(get_meta):
                meta = get_meta()
                if isinstance(meta, dict):
                    description = meta.get("description")
                elif meta is not None and hasattr(meta, "to_dict"):
                    description = cast("Any", meta).to_dict().get("description")
                else:
                    description = None
                if isinstance(description, dict):
                    # i18n 字典格式：模块未加载，翻译键未注册，取 default 兜底
                    description = description.get("default")
                if description:
                    return str(description)
        except Exception:
            pass

        # 3. 模块 __description__（moduleInfo.meta.description）
        module_description = module_info.get("meta", {}).get("description")
        if module_description:
            return str(module_description)

        # 4. 包元数据 Summary（PyPI 包简介；本地插件无包信息时跳过）
        package = module_info.get("meta", {}).get("package")
        if package:
            try:
                import importlib.metadata

                dist = importlib.metadata.distribution(package)
                summary = cast("Any", dist.metadata).get("Summary", "")
                if summary:
                    return str(summary)
            except Exception:
                pass

        # 5. 通用提示
        module_name = object.__getattribute__(self, "_module_name")
        return i18n.t(
            "loader.activate.command_hint",
            module=module_name,
        )

    # ------------------------------------------------------------------
    # 激活流程
    # ------------------------------------------------------------------

    async def _activate(self) -> bool:
        """
        激活模块

        激活失败后保留触发器 stub：冷却期（ACTIVATE_RETRY_COOLDOWN_SECS）内
        短路返回（避免每次事件都重复尝试），冷却结束后再次触发可自动重试——
        修复此前"失败即彻底失联（stub 一并注销）无恢复路径"的问题。

        :return: bool 是否激活成功
        """
        if object.__getattribute__(self, "_activated"):
            return True
        async with object.__getattribute__(self, "_activation_lock"):
            if object.__getattribute__(self, "_activated"):
                return True
            # 失败冷却：距上次失败不足冷却期则短路（stub 仍在，事件照常触发到此）
            if object.__getattribute__(self, "_activation_failed"):
                elapsed = time.monotonic() - object.__getattribute__(self, "_activation_failed_at")
                if elapsed < ACTIVATE_RETRY_COOLDOWN_SECS:
                    return False
                # 冷却结束：清除失败标志（含初始化层），允许重试
                object.__setattr__(self, "_activation_failed", False)
                object.__setattr__(self, "_init_failed", False)
            await self._initialize()
            if object.__getattribute__(self, "_initialized"):
                object.__setattr__(self, "_activated", True)
                # 成功：注销所有 stub，避免转发时把 stub 自身当作目标递归
                self._deregister_stubs()
                return True
            # 失败：保留 stub（用户再次触发可冷却重试），记录失败时间供冷却判定
            object.__setattr__(self, "_activation_failed", True)
            object.__setattr__(self, "_activation_failed_at", time.monotonic())
            # 加载失败的半卸载（模块重载完备性）会按 owner 回收触发器 stub——
            # 此处重新武装，保证冷却结束后用户再次触发仍可自动重试
            self._rearm_stubs()
            logger.error(
                i18n.t(
                    "loader.activate.activation_failed",
                    name=object.__getattribute__(self, "_module_name"),
                )
            )
            return False

    def _deregister_stubs(self) -> None:
        """注销所有触发器 stub"""
        from ..Core.Event.command import command

        for event_handler, stub in object.__getattribute__(self, "_event_stubs"):
            try:
                event_handler.unregister(stub)
            except Exception:
                pass
        for stub in object.__getattribute__(self, "_command_stubs"):
            try:
                command.unregister(stub)
            except Exception:
                pass
        self._event_stubs.clear()
        self._command_stubs.clear()

    def _rearm_stubs(self) -> None:
        """
        重新武装触发器 stub（激活失败路径调用）

        加载失败的半卸载（模块重载完备性）会按 owner 回收事件处理器与
        占位命令——此处先清残留再重建，保证冷却结束后用户再次触发仍可
        自动重试（stub 丢失 = 模块失联无恢复路径）。
        """
        self._deregister_stubs()
        self._register_stubs()

    def reset_for_sleep(self) -> None:
        """
        {!--< internal-use >!--}
        归眠：重置激活态并重新武装触发器 stub

        归眠的注册资源清理会按 owner 回收激活 stub（与激活失败路径同一
        问题），须 ``_rearm_stubs()`` 保证事件再次触发时模块被重新唤醒。
        """
        super().reset_for_sleep()
        object.__setattr__(self, "_activated", False)
        object.__setattr__(self, "_activation_failed", False)
        object.__setattr__(self, "_activation_failed_at", 0.0)
        try:
            self._rearm_stubs()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 事件转发
    # ------------------------------------------------------------------

    async def _activate_and_forward(self, event_handler: Any, event: Any) -> None:
        """
        激活模块并把首个匹配事件转发给该模块的真实处理器

        :param event_handler: 事件管理器（BaseEventHandler）
        :param event: 触发事件
        """
        if not await self._activate():
            return
        await self._forward_event(event_handler, event)

    async def _forward_event(self, event_handler: Any, event: Any) -> None:
        """
        定向转发事件给本模块在事件管理器中注册的真实处理器

        按优先级降序逐个调用（stub 本身已注销，不会重复触发）

        :param event_handler: 事件管理器（BaseEventHandler）
        :param event: 事件数据
        """
        from ..Core.Event.base import _invoke_handler

        module_name = object.__getattribute__(self, "_module_name")
        targets = [
            h
            for h in event_handler.handlers
            if h.get("owner") == module_name
            and (not h.get("condition") or h["condition"](event))
        ]
        targets.sort(key=lambda h: h["priority"], reverse=True)

        for h in targets:
            if event.is_stopped():
                break
            await _invoke_handler(h, event)

    # ------------------------------------------------------------------
    # 命令转发
    # ------------------------------------------------------------------

    async def _activate_and_forward_command(self, cmd_name: str, event: Any) -> None:
        """
        激活模块并重跑命令匹配，使真实命令（已注册）接管本次触发

        命令 stub 已被占位匹配并认领事件，需清空认领标记后重新进入命令分发

        :param cmd_name: 命令名
        :param event: 消息事件
        """
        if not await self._activate():
            return

        # 清空 stub 匹配产生的认领标记，重新走完整命令分发
        event["_processed"] = False
        event["_propagation_stopped"] = False

        from ..Core.Event.command import command

        await command._handle_message(event)
