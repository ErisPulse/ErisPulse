"""
组件 min_sdk 版本闸门

组件加载期最低 SDK 版本检查的唯一实现（声明读取 + 判定 + 日志 + 严格模式登记）：
entry-point 加载（BaseLoader._check_sdk_version、DriverRegistry.discover、
CLI 外部命令发现）与本地插件加载（plugin_folder 两处）共用，保证 strict_mode
错误面不因组件安装来源（PyPI / plugins 目录）而不同。

版本解析/比较见 :mod:`ErisPulse.Core.version`；
``loaders/bases/loader.py`` 保留同名符号的兼容再导出。
"""

from typing import Any

from .i18n import i18n
from .logger import logger
from .version import check_min_sdk_version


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


__all__ = ["check_component_sdk_version", "resolve_min_sdk_version"]
