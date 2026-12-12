"""ErisPulse 驱动加载器（类目参数化）。

加载 ``erispulse.driver.<category>`` 入口点（及兼容旧组）：导入驱动模块触发其自注册，
注册落入统一驱动注册表对应类目。加载期经 ``check_component_sdk_version`` 校验
驱动声明的 ``min_sdk_version``（模块级属性或 ``get_meta()``）：不满足时明确报错、
恢复导入前的注册快照并跳过；未声明放行。返回该类目已注册驱动名。
"""

from __future__ import annotations

import importlib.metadata as _metadata

from ..Core.drivers import drivers
from ..Core.i18n import i18n
from ..Core.logger import logger
from ..finders.driver import DriverFinder
from .bases.loader import check_component_sdk_version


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
        """加载单个入口点（导入模块触发自注册），失败留痕不阻断。

        加载期校验驱动声明的 min_sdk_version：不满足时明确报错并恢复
        导入前的注册快照（驱动自注册发生在导入期，拒绝即撤销）。
        """
        name = getattr(ep, "name", "?")
        registry = drivers.category(self._category)
        before = dict(registry)
        try:
            loaded = ep.load()  # type: ignore[attr-defined]
        except Exception as e:
            logger.warning(
                i18n.t(
                    "core.driver.load_failed",
                    name=name,
                    error=e,
                )
            )
            return
        if not check_component_sdk_version(name, "driver", loaded):
            registry.clear()
            registry.update(before)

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
