"""ErisPulse 驱动加载器（类目参数化）。

加载 ``erispulse.driver.<category>`` 入口点（及兼容旧组）：导入驱动模块触发其自注册，
注册落入统一驱动注册表对应类目。返回该类目已注册驱动名。
"""

from __future__ import annotations

import importlib.metadata as _metadata

from ..Core.drivers import drivers
from ..Core.i18n import i18n
from ..Core.logger import logger
from ..finders.driver import DriverFinder


class DriverLoader:
    """按类目加载驱动入口点并触发自注册。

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
        self._finder = DriverFinder(self._category, python_executable=python_executable)

    def _load_entry(self, ep: object) -> None:
        """加载单个入口点（导入模块触发自注册），失败留痕不阻断。"""
        try:
            ep.load()  # type: ignore[attr-defined]
        except Exception as e:
            logger.warning(
                i18n.t(
                    "core.driver.load_failed",
                    name=getattr(ep, "name", "?"),
                    error=e,
                )
            )

    def load(self) -> list[str]:
        """加载主组与兼容旧组入口点，返回该类目已注册驱动名。

        :return: [list[str]] 已注册驱动名（排序）。
        """
        for ep in self._finder.find_all():
            self._load_entry(ep)
        for group in self._legacy_groups:
            try:
                legacy = _metadata.entry_points(group=group)
            except Exception:
                continue
            for ep in legacy:
                self._load_entry(ep)
        return drivers.list(self._category)


__all__ = ["DriverLoader"]
