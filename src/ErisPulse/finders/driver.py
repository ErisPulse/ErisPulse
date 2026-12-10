"""ErisPulse 驱动发现器（类目参数化）。

发现 ``erispulse.driver.<category>`` 入口点：storage / file / 未来其它驱动模型。
发现时必须声明类目，明确"查找什么驱动"。
"""

from __future__ import annotations

from ..Core.constants import DRIVER_ENTRY_POINT_PREFIX
from .bases.finder import BaseFinder


class DriverFinder(BaseFinder):
    """按类目发现驱动入口点。

    :param category: [str] 驱动类目（storage / file / ...）。
    :param python_executable: [str | None] 目标解释器（跨环境发现），默认当前。
    """

    def __init__(self, category: str, python_executable: str | None = None) -> None:
        super().__init__(python_executable=python_executable)
        self._category = category.lower()

    @property
    def category(self) -> str:
        """驱动类目。

        :return: [str] 类目名。
        """
        return self._category

    def _get_entry_point_group(self) -> str:
        """入口点组名 = 前缀 + 类目。

        :return: [str] 组名。
        """
        return f"{DRIVER_ENTRY_POINT_PREFIX}.{self._category}"

    def get_all_names(self) -> list[str]:
        """已发现驱动注册名列表。

        :return: [list[str]] 注册名。
        """
        return sorted(self.get_entry_point_map())


__all__ = ["DriverFinder"]
