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

from ...Core.i18n import i18n
from ...Core.logger import logger
from ...runtime.version import check_min_sdk_version


def resolve_min_sdk_version(component_obj: Any, name: str = "") -> str | None:
    """
    解析组件声明的运行时最低 SDK 版本（统一读取口径）

    解析优先级：``get_meta()`` 声明（:class:`~ErisPulse.Core.Bases.ModuleMeta`
    实例或 dict，模块体系的规范声明位置）> 类属性 ``min_sdk_version``
    （适配器等无 meta 声明类组件的声明位置）> ``None``（未声明）。

    :param component_obj: 组件类
    :param name: 组件名称（仅用于 get_meta 异常时的诊断日志）
    :return: str 声明的最低版本；未声明或声明为空返回 None
    """
    get_meta = getattr(component_obj, "get_meta", None)
    if callable(get_meta):
        try:
            declared = get_meta()
        except Exception as e:
            # get_meta 崩溃不应阻断加载流程，版本检查按未声明处理
            logger.warning(
                i18n.t(
                    "loader.base.sdk_version_meta_failed", name=name, error=e
                )
            )
        else:
            if isinstance(declared, dict):
                value = declared.get("min_sdk_version")
                if value:
                    return str(value)
            else:
                value = getattr(declared, "min_sdk_version", None)
                if value:
                    return str(value)
    value = getattr(component_obj, "min_sdk_version", None)
    return str(value) if value else None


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



def check_component_sdk_version(
    name: str,
    component_type: str,
    component_obj: Any,
    *,
    strict_recorder: Any = None,
    invalid_key: "str | None" = None,
    unsupported_key: "str | None" = None,
) -> bool:
    """
    运行时最低 SDK 版本检查（声明读取见 :func:`resolve_min_sdk_version`）

    组件未声明或声明无法解析时放行（后者输出警告）；
    版本不满足时输出明确错误、经 ``strict_recorder``（可选）按严格模式
    登记拒绝并返回 False，由调用方跳过该组件——SDK 过低的组件加载后
    几乎必然运行异常，提前拦截可给出可操作的诊断（升级 SDK 或换用
    兼容版本组件）。

    版本闸门的唯一实现：entry-point 加载（BaseLoader._check_sdk_version、
    DriverLoader、CLI 外部命令发现）与本地插件加载（plugin_folder 两处）
    共用，保证 strict_mode 错误面不因组件安装来源（PyPI / plugins 目录）
    而不同。

    :param name: 组件名称
    :param component_type: 组件类型（``module`` / ``adapter`` / ``driver`` / ``cli``，用于日志与严格模式登记）
    :param component_obj: 组件类（经统一口径解析其 min_sdk_version 声明）
    :param strict_recorder: 严格模式登记器（需提供 record_failure；None = 不登记）
    :param invalid_key: 声明不可解析的告警文案键（默认 ``loader.{component_type}.sdk_version_invalid``）
    :param unsupported_key: 版本不满足的错误文案键（默认 ``loader.{component_type}.sdk_version_unsupported``）
    :return: bool 是否允许继续加载
    """
    declared = resolve_min_sdk_version(component_obj, name=name)
    if not declared:
        return True

    satisfied, current, required, parseable = check_min_sdk_version(str(declared))
    if not parseable:
        logger.warning(
            i18n.t(
                invalid_key or f"loader.{component_type}.sdk_version_invalid",
                name=name,
                value=declared,
            )
        )
        return True
    if satisfied:
        return True

    logger.error(
        i18n.t(
            unsupported_key or f"loader.{component_type}.sdk_version_unsupported",
            name=name,
            required=required,
            current=current,
        )
    )
    if strict_recorder is not None:
        strict_recorder.record_failure(
            name,
            component_type,
            "sdk_version_mismatch",
            detail=f"min_sdk_version={declared}, current={current}",
        )
    return False


__all__ = ["BaseLoader", "check_component_sdk_version", "resolve_min_sdk_version"]
