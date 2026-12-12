"""ErisPulse 驱动加载器（类目参数化，兼容门面）。

加载 ``erispulse.driver.<category>`` 入口点（及兼容旧组）：导入驱动模块触发其自注册，
注册落入统一驱动注册表对应类目。加载编排与加载期 ``min_sdk_version`` 校验
（不满足时明确报错、恢复导入前的注册快照并跳过；未声明放行）位于
:meth:`ErisPulse.Core.drivers.DriverRegistry.discover`；本类委托该实现并返回
该类目已注册驱动名。
"""

from __future__ import annotations

from ..Core.drivers import drivers


class DriverLoader:
    """按类目加载驱动入口点并触发自注册（委托 DriverRegistry.discover）。

    :param category: [str] 驱动类目（storage / file / ...）。
    :param legacy_groups: [tuple[str, ...]] 兼容扫描的旧入口点组。
    :param python_executable: [str | None] 目标解释器（跨环境），默认当前。
    """

    def __init__(
        self,
        category: str,
        legacy_groups: tuple[str, ...] = (),
        python_executable: str | None = None,
    ) -> None:
        self._category = category.lower()
        self._legacy_groups = legacy_groups
        self._python_executable = python_executable

    def load(self) -> list[str]:
        """加载主组与兼容旧组入口点，返回该类目已注册驱动名。

        :return: [list[str]] 已注册驱动名（排序）。
        """
        drivers.discover(
            self._category,
            self._legacy_groups,
            python_executable=self._python_executable,
        )
        return drivers.list(self._category)


__all__ = ["DriverLoader"]
