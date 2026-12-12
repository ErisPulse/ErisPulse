"""
SDK 版本解析与比较（兼容再导出）

版本号解析/比较的唯一实现位于 :mod:`ErisPulse.Core.version`（组件 min_sdk
闸门见 :mod:`ErisPulse.Core.component_gate`）；本模块保留原导入路径
``ErisPulse.runtime.version`` 的同名符号再导出。
"""

from ..Core.version import (
    check_min_sdk_version,
    compare_versions,
    parse_version,
    version_key,
)

__all__ = [
    "check_min_sdk_version",
    "compare_versions",
    "parse_version",
    "version_key",
]
