"""
ErisPulse 基础加载器

定义加载器的抽象基类，提供通用的加载器接口和结构

{!--< tips >!--}
1. 所有具体加载器应继承自 BaseLoader
2. 子类需实现 _process_entry_point 方法
3. 支持启用/禁用配置管理
{!--< /tips >!--}
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from ...Core.component_gate import check_component_sdk_version, resolve_min_sdk_version
from ...Core.i18n import i18n
from ...Core.logger import logger


class BaseLoader(ABC):
    """
    基础加载器抽象类

    提供通用的加载器接口和配置管理功能

    {!--< tips >!--}
    子类需要实现：
    - _get_entry_point_group: 返回 entry-point 组名
    - _process_entry_point: 处理单个 entry-point
    {!--< /tips >!--}

    {!--< internal-use >!--}
    此类仅供内部使用，不应直接实例化
    {!--< /internal-use >!--}
    """

    def __init__(self, config_prefix: str):
        """
        初始化基础加载器

        :param config_prefix: 配置前缀（如 "ErisPulse.adapters" 或 "ErisPulse.modules"）
        """
        self._config_prefix = config_prefix
        # 严格模式管理器，由初始化协调器注入；未注入时按需从配置创建
        self._strict_manager: Any = None

    def set_strict_manager(self, manager: Any) -> None:
        """
        注入严格模式管理器

        :param manager: StrictModeManager 实例

        {!--< internal-use >!--}
        由初始化协调器调用，确保多个加载器共享同一管理器实例以统一收集违规
        {!--< /internal-use >!--}
        """
        self._strict_manager = manager

    def _strict(self) -> Any:
        """
        获取严格模式管理器

        :return: StrictModeManager 实例

        {!--< internal-use >!--}
        未注入时从配置创建，仅供独立调用/测试使用；正常启动流程总会被注入
        {!--< /internal-use >!--}
        """
        if self._strict_manager is None:
            from ..strict import StrictModeManager

            self._strict_manager = StrictModeManager.from_config()
        return self._strict_manager


    def _check_sdk_version(self, name: str, component_type: str, component_obj: Any) -> bool:
        """
        运行时最低 SDK 版本检查（委托共享实现 :func:`check_component_sdk_version`）

        :param name: 组件名称
        :param component_type: 组件类型（``module`` / ``adapter``，用于日志与严格模式登记）
        :param component_obj: 组件类（经统一口径解析其 min_sdk_version 声明）
        :return: bool 是否允许继续加载

        {!--< internal-use >!--}
        供 ModuleLoader / AdapterLoader 在构建组件信息前调用
        {!--< /internal-use >!--}
        """
        return check_component_sdk_version(
            name, component_type, component_obj, strict_recorder=self._strict()
        )

    def _ep_gate(self, meta_name: str, manager_instance: Any) -> tuple[bool, bool]:
        """
        entry-point 统一前闸门：未注册则补配置注册（默认启用），已禁用则跳过

        :param meta_name: 组件名称
        :param manager_instance: 管理器实例
        :return: (是否继续加载, 是否为新注册)

        {!--< internal-use >!--}
        供 ModuleLoader / AdapterLoader 的 _process_entry_point 序言调用
        {!--< /internal-use >!--}
        """
        is_new = False
        if not manager_instance.exists(meta_name):
            manager_instance._config_register(meta_name)
            is_new = True
        return manager_instance.is_enabled(meta_name), is_new

    def _guarded_ep_load(
        self, kind: str, meta_name: str, load_fn: Callable[[], Any]
    ) -> Any | None:
        """
        entry-point 加载统一错误信封

        SystemExit 与异常在此统一转为"严格模式登记 + 错误日志 + 诊断留痕"并
        返回 None——单组件加载失败不阻断同组其余组件，也绝不静默。

        :param kind: 组件类别（``module`` / ``adapter``，用于严格模式登记与文案键）
        :param meta_name: 组件名称
        :param load_fn: 实际加载与信息构建逻辑（"跳过该组件"分支返回 False 即可）
        :return: load_fn 的返回值；加载失败时 None

        {!--< internal-use >!--}
        供 ModuleLoader / AdapterLoader 的 _process_entry_point 包裹中段逻辑
        {!--< /internal-use >!--}
        """
        try:
            return load_fn()
        except SystemExit as e:
            self._strict().record_failure(
                meta_name, kind, "systemexit", detail=f"SystemExit({e.code})"
            )
            logger.error(
                i18n.t(f"loader.{kind}.systemexit_single", name=meta_name, code=e.code)
            )
        except Exception as e:
            self._strict().record_failure(meta_name, kind, "load_failed", detail=str(e))
            logger.error(
                i18n.t(f"loader.{kind}.load_single_failed", name=meta_name, error=e)
            )
            from ...runtime.diagnostics import log_diagnostic

            log_diagnostic(
                e,
                hint_key=f"loader.{kind}.diag_hint",
                hint_params={"name": meta_name},
            )
        return None

    @abstractmethod
    def _get_entry_point_group(self) -> str:
        """
        获取 entry-point 组名

        :return: entry-point 组名

        {!--< internal-use >!--}
        子类必须实现此方法
        {!--< /internal-use >!--}
        """
        ...

    @abstractmethod
    async def _process_entry_point(
        self,
        entry_point: Any,
        objs: dict[str, Any],
        enabled_list: list[str],
        disabled_list: list[str],
        manager_instance: Any,
    ) -> tuple[dict[str, Any], list[str], list[str], bool]:
        """
        处理单个 entry-point

        :param entry_point: entry-point 对象
        :param objs: 对象字典
        :param enabled_list: 启用列表
        :param disabled_list: 禁用列表
        :param manager_instance: 管理器实例（用于调用 exists/is_enabled 等方法）
        :return: (更新后的对象字典, 更新后的启用列表, 更新后的禁用列表, 是否为新项)

        {!--< internal-use >!--}
        子类必须实现此方法
        {!--< /internal-use >!--}
        """
        ...



__all__ = ["BaseLoader", "check_component_sdk_version", "resolve_min_sdk_version"]
