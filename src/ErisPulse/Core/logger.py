"""
ErisPulse 日志系统

提供模块化日志记录功能，支持多级日志、模块过滤和内存存储。

{!--< tips >!--}
1. 支持按模块设置不同日志级别
2. 日志可存储在内存中供后续分析
3. 自动识别调用模块名称
{!--< /tips >!--}
"""

import datetime
import inspect
import json as _json
import logging
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.highlighter import NullHighlighter
from rich.logging import RichHandler
from rich.text import Text
from rich.theme import Theme

from .constants import (
    DEFAULT_LOG_BACKUP_COUNT,
    DEFAULT_LOG_MAX_SIZE_MB,
    DEFAULT_LOG_MEMORY_LIMIT,
    DEFAULT_LOG_ROTATION,
    DEFAULT_LOG_ROTATION_WHEN,
    DEFAULT_LOG_TOTAL_MEMORY_LIMIT,
    LOG_FILE_DATEFMT,
    LOG_FILE_FORMAT,
    LOG_RICH_THEME,
    LOG_TIME_FORMAT,
    LOGGER_NAME,
)
from .i18n import i18n

TRACE = 5
EVENT = 21  # 等同 INFO 级别，用于事件收发日志

logging.addLevelName(TRACE, "TRACE")
logging.addLevelName(EVENT, "EVENT")

_CUSTOM_LEVELS: dict[str, int] = {"TRACE": TRACE, "EVENT": EVENT}

_LOG_THEME = Theme(LOG_RICH_THEME)

class _SingleLineFormatter(logging.Formatter):
    """
    单行化文件格式化器

    在标准格式化结果上把真实换行转义为字面 ``\\n``，保证日志文件
    一行一记录。控制台（Rich/Stream）不受影响——多行消息在终端中
    保持原始布局（如路由服务器的地址树）。

    {!--< internal-use >!--}
    """

    def format(self, record: logging.LogRecord) -> str:
        return _to_single_line(super().format(record))


def _make_file_formatter() -> logging.Formatter:
    """
    构建非 JSON 模式下的日志文件格式化器

    {!--< internal-use >!--}
    {!--< /internal-use >!--}

    :return: 带日期时间、级别且单行化的 Formatter
    """
    return _SingleLineFormatter(fmt=LOG_FILE_FORMAT, datefmt=LOG_FILE_DATEFMT)


def _format_message(msg: object, args: tuple[Any, ...]) -> str:
    """
    将日志消息与位置参数按 ``%`` 风格格式化

    有 args 时应用 ``str(msg) % args``，无 args 时保持原文不变（``%s`` 字面量保留），
    格式化失败时回退到原始字符串。控制台路径仍由 Python logging 自行格式化，
    此处仅为内存副本 / 订阅器提供与之一致的文本。

    {!--< internal-use >!--}
    {!--< /internal-use >!--}

    :param msg: 原始日志消息
    :param args: 位置参数元组
    :return: 格式化后的日志文本
    """
    if not args:
        return str(msg)
    try:
        # 与 logging.makeRecord 一致：单个 Mapping 参数先扁平化再格式化
        fmt_args: Any = args[0] if len(args) == 1 and isinstance(args[0], dict) else args
        return str(msg) % fmt_args
    except Exception:
        return str(msg)


def _to_single_line(msg: str) -> str:
    """
    将日志消息规范化为单行

    统一 CRLF / CR 为 LF 后，把真实换行转义为字面 ``\\n``。
    内存副本 / 订阅器 / plain 日志文件按"一行一记录"消费该文本。

    {!--< internal-use >!--}
    {!--< /internal-use >!--}

    :param msg: 原始日志文本
    :return: 不含真实换行符的单行文本
    """
    if not msg:
        return msg
    return msg.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")


class _MemoryLogRecord:
    """
    内存日志记录（``__slots__`` 紧凑存储）

    字段为 timestamp / level / level_num / module / message。
    对外消费点（``get_logs`` / ``iter_logs`` / 订阅器补发）经 :meth:`as_dict`
    转为 dict 形态；``__getitem__`` 提供 dict 风格下标读取。

    {!--< internal-use >!--}
    {!--< /internal-use >!--}
    """

    __slots__ = ("level", "level_num", "message", "module", "timestamp")

    def __init__(
        self,
        timestamp: str,
        level: str,
        level_num: int,
        module: str,
        message: str,
    ) -> None:
        """
        :param timestamp: ISO 格式时间戳
        :param level: 日志级别名称（如 "INFO"）
        :param level_num: 日志级别数值
        :param module: 归属模块名
        :param message: 单行化后的日志文本
        """
        self.timestamp = timestamp
        self.level = level
        self.level_num = level_num
        self.module = module
        self.message = message

    def as_dict(self) -> dict[str, Any]:
        """
        转为 dict 形态（供订阅器 / 保存路径消费）

        :return: 含 timestamp / level / level_num / module / message 五键的字典
        """
        return {
            "timestamp": self.timestamp,
            "level": self.level,
            "level_num": self.level_num,
            "module": self.module,
            "message": self.message,
        }

    def __getitem__(self, key: str) -> Any:
        """
        dict 风格下标读取

        :param key: 字段名
        :return: 字段值
        :raises KeyError: 字段不存在时
        """
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key) from None

    def __repr__(self) -> str:
        return (
            f"_MemoryLogRecord({self.level}, {self.module}, {self.message!r})"
        )


class _JsonFormatter(logging.Formatter):
    """
    JSON 日志格式化器

    文件用途时 message 字段单行化（保持 JSONL 一行一记录）。

    {!--< internal-use >!--}
    """

    def __init__(self, *, single_line: bool = False) -> None:
        """
        :param single_line: 文件模式为 True（转义换行），控制台保持 False
        """
        super().__init__()
        self._single_line = single_line

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if self._single_line:
            message = _to_single_line(message)
        log_entry = {
            "timestamp": datetime.datetime.now().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        # 链路追踪字段：从 runtime.context 惰性导入并读取当前 trace_id
        try:
            from ..runtime.context import current_trace_id

            _trace_id = current_trace_id.get()
            if _trace_id:
                log_entry["trace_id"] = str(_trace_id)
        except Exception:
            # 此处不可调用 logger（递归）
            pass
        if record.exc_info and record.exc_info[0] is not None:
            log_entry["exception"] = self.formatException(record.exc_info)
        return _json.dumps(log_entry, ensure_ascii=False)


class Logger:
    """
    日志管理器

    提供模块化日志记录和存储功能

    {!--< tips >!--}
    1. 使用set_module_level设置模块日志级别
    2. 使用get_logs获取历史日志
    3. 支持标准日志级别(DEBUG, INFO等)
    {!--< /tips >!--}
    """

    def __init__(self) -> None:
        """
        初始化日志管理器：建立控制台处理器、应用运行时 logger 配置并订阅配置热更新

        :return: None 无返回值
        """
        self._max_logs = DEFAULT_LOG_MEMORY_LIMIT
        self._total_max_logs = DEFAULT_LOG_TOTAL_MEMORY_LIMIT
        self._total_log_count = 0
        self._logs: dict[str, deque[_MemoryLogRecord]] = {}
        self._module_levels: dict[str, int] = {}
        self._excluded_levels: set[int] = set()
        self._json_mode = False
        self._logger = logging.getLogger(LOGGER_NAME)
        self._logger.setLevel(logging.DEBUG)
        self._file_handlers: list[logging.FileHandler] = []
        self._console = Console(theme=_LOG_THEME)
        # 外部日志订阅者：{handler_id: (callback, min_level_num, owner)}
        # owner 为注册时的归属（模块名/平台名），卸载链按其统一注销
        self._log_handlers: dict[str, tuple[Callable[[dict[str, Any]], None], int, str | None]] = {}
        if not self._logger.handlers:
            console_handler = RichHandler(
                console=self._console,
                show_time=True,
                show_level=True,
                show_path=False,
                markup=False,
                highlighter=NullHighlighter(),
                log_time_format=LOG_TIME_FORMAT,
            )
            self._logger.addHandler(console_handler)
        self._setup_config()
        # 订阅配置热更新：logger 配置变更时自动重新应用
        try:
            from .lifecycle import lifecycle

            lifecycle.register("config.updated", self._on_config_updated)
            lifecycle.register("config.set", self._on_config_updated)
        except Exception:
            pass

    # ==================== 日志订阅 ====================

    def handler(
        self,
        handler_id: str = "",
        *,
        min_level: str = "TRACE",
        owner: str | None = None,
    ) -> Callable[[Callable[[dict[str, Any]], None]], Callable[[dict[str, Any]], None]]:
        """
        日志订阅装饰器

        订阅器的 ``min_level`` 可低于全局日志级别，从而显式订阅 DEBUG / TRACE
        等低级别日志。此时低级别日志仅推送给匹配的订阅器，不会输出到控制台，
        也不会写入内存（历史补发仍受全局 ``memory_limit`` 限制）。

        订阅在注册时归属到当前 owner（模块名/平台名），模块卸载时由框架
        统一注销；也可用 ``owner`` 参数显式指定。

        >>> @sdk.logger.handler("dashboard", min_level="INFO")
        ... def on_log(log_data: dict): ...

        >>> # 显式订阅低于全局级别的日志（如全局为 INFO，仍可收到 DEBUG）
        >>> @sdk.logger.handler("debug-tracer", min_level="DEBUG")
        ... def on_debug(log_data: dict): ...

        >>> sdk.logger.handler("dashboard", min_level="INFO")(on_log)

        :param handler_id: 订阅器唯一标识，为空时使用函数名
        :param min_level: 最低日志级别
        :param owner: 显式指定归属者；缺省时从当前 owner 上下文捕获
        :return: 装饰器：接收 ``(log_data: dict) -> None`` 回调，注册后原样返回该回调
        """

        def decorate(f: Callable[[dict[str, Any]], None]) -> Callable[[dict[str, Any]], None]:
            hid = handler_id or f.__name__
            self._register_handler(hid, f, min_level, owner=owner)
            return f

        return decorate

    def _register_handler(
        self,
        handler_id: str,
        callback: Callable[[dict[str, Any]], None],
        min_level: str,
        *,
        owner: str | None = None,
    ) -> None:
        """
        {!--< internal-use >!--}
        注册订阅器并补发内存中符合级别的历史日志

        :param handler_id: 订阅器唯一标识
        :param callback: 接收日志 dict 的回调
        :param min_level: 最低日志级别名称；无效时不注册
        :param owner: 归属者；None 时从当前 owner 上下文捕获
        :return: None 无返回值
        """
        level_value = self._resolve_level(min_level)
        if level_value is None:
            return
        if owner is None:
            from ..runtime.context import registration_owner

            owner = registration_owner(via_framework=1)
        self._log_handlers[handler_id] = (callback, level_value, owner)
        # 补发内存中已有的历史日志（按 level 筛选；记录类在此处转 dict 形态）
        for logs in self._logs.values():
            for record in logs:
                if record.level_num >= level_value:
                    try:
                        callback(record.as_dict())
                    except Exception:
                        pass

    def remove_handler(self, handler_id: str) -> bool:
        """
        移除日志订阅器

        :param handler_id: 注册时使用的标识
        :return: bool 是否成功移除
        """
        return self._log_handlers.pop(handler_id, None) is not None

    def unregister_by_owner(self, owner: str) -> int:
        """
        注销指定归属者的全部日志订阅器，并回收其内存日志与模块级别

        模块卸载 / 适配器关闭链经归属权门面（``ownership.reclaim_sync``）
        自动调用。同时清理该归属者的内存日志队列（``_logs[模块名]`` 及
        ``模块名.*`` 子级）与模块级别覆盖（``_module_levels``）。

        :param owner: 归属者（模块名 / 平台名）
        :return: int 注销的订阅器数量
        """
        stale = [hid for hid, (_, _, h_owner) in self._log_handlers.items() if h_owner == owner]
        for hid in stale:
            del self._log_handlers[hid]
        # 回收归属者的内存日志队列与模块级别覆盖（模块名自身 + 点分子级）
        prefix = owner + "."
        stale_modules = [
            name
            for name in self._logs
            if name == owner or name.startswith(prefix)
        ]
        for name in stale_modules:
            self._total_log_count -= len(self._logs.pop(name))
        for name in [
            name
            for name in self._module_levels
            if name == owner or name.startswith(prefix)
        ]:
            del self._module_levels[name]
        self._total_log_count = max(self._total_log_count, 0)
        return len(stale)

    def _notify_handlers(
        self, level_name: str, level_const: int, module: str, msg: str
    ) -> None:
        """
        {!--< internal-use >!--}
        向所有符合条件的订阅器推送结构化日志

        :param level_name: 日志级别名称
        :param level_const: 日志级别数值
        :param module: 归属模块名
        :param msg: 单行化后的日志文本
        :return: None 无返回值
        """
        if not self._log_handlers:
            return
        log_data = {
            "timestamp": datetime.datetime.now().isoformat(),
            "level": level_name,
            "level_num": level_const,
            "module": module,
            "message": str(msg),
        }
        for callback, min_level, _owner in self._log_handlers.values():
            if level_const >= min_level:
                try:
                    callback(log_data)
                except Exception:
                    pass  # 订阅器异常不应影响日志流程

    def _has_handler_for(self, level_const: int) -> bool:
        """
        判断是否存在订阅器愿意接收给定级别的日志

        订阅器的 ``min_level`` 可低于全局日志级别，从而显式订阅 DEBUG / TRACE
        等低级别日志。命中时仅推送给订阅器，不输出控制台、不写入内存。

        {!--< internal-use >!--}

        :param level_const: 日志级别数值
        :return: 存在 ``min_level <= level_const`` 的订阅器时返回 True
        """
        return any(
            min_level <= level_const
            for _, min_level, _owner in self._log_handlers.values()
        )

    def set_memory_limit(self, limit: int) -> bool:
        """
        设置单模块日志内存存储上限

        :param limit: 单模块日志存储上限；``0`` 表示关闭内存日志副本
            （不再写入任何内存日志，已有记录保留但不再增长），负数无效
        :return: bool 设置是否成功
        """
        if limit >= 0:
            self._max_logs = limit
            if limit == 0:
                # 关闭内存副本：不再重建队列，既有记录保留（恢复上限后继续复用）
                return True
            # 用新上限重建各模块的 deque，超出部分自动丢弃
            for module_name in self._logs:
                self._logs[module_name] = deque(
                    self._logs[module_name], maxlen=self._max_logs
                )
            self._recount_total_logs()
            return True
        self._logger.warning(i18n.t("core.logger.memory_limit_invalid"))
        return False

    def set_total_memory_limit(self, limit: int) -> bool:
        """
        设置全部模块内存日志的总条数上限

        超限时按轮转策略淘汰最旧记录：从当前条数最多的模块队列头部
        ``popleft``。与单模块 :meth:`set_memory_limit` 独立生效——两者
        任一触发都会淘汰记录。

        :param limit: 全局总条数上限；``0`` 表示不限，负数无效
        :return: bool 设置是否成功

        :example:
        >>> logger.set_total_memory_limit(5000)  # 全局最多保留 5000 条
        >>> logger.set_total_memory_limit(0)     # 不限制总数
        """
        if limit >= 0:
            self._total_max_logs = limit
            self._evict_over_total()
            return True
        self._logger.warning(i18n.t("core.logger.memory_limit_invalid"))
        return False

    def _recount_total_logs(self) -> None:
        """
        重新统计全局内存日志总条数

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        self._total_log_count = sum(len(q) for q in self._logs.values())

    def _evict_over_total(self) -> None:
        """
        全局总条数超限时轮转淘汰最旧记录

        从当前条数最多的模块队列头部淘汰，直至总数回到上限内。
        上限为 0（不限）时直接返回。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if self._total_max_logs <= 0:
            return
        while self._total_log_count > self._total_max_logs and self._logs:
            busiest = max(self._logs.values(), key=len)
            if not busiest:
                # 全部队列已空但仍计数超标：重算修正后退出
                self._recount_total_logs()
                return
            busiest.popleft()
            self._total_log_count -= 1

    def _resolve_level(self, level: str) -> int | None:
        """
        将字符串级别名解析为对应的数值常量

        :param level: 日志级别名称
        :return: 对应的 logging 级别数值，无效时返回 None

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        level = level.upper()
        if hasattr(logging, level):
            return getattr(logging, level)
        return _CUSTOM_LEVELS.get(level)

    def set_level(self, level: str) -> bool:
        """
        设置全局日志级别

        支持标准级别 (DEBUG/INFO/WARNING/ERROR/CRITICAL)
        及自定义级别 (TRACE/EVENT)

        :param level: 日志级别名称
        :return: bool 设置是否成功
        """
        try:
            level_value = self._resolve_level(level)
            if level_value is not None:
                self._logger.setLevel(level_value)
                return True
            return False
        except Exception:
            self._logger.error(i18n.t("core.logger.invalid_level", level=level))
            return False

    def set_module_level(self, module_name: str, level: str) -> bool:
        """
        设置指定模块日志级别

        支持标准级别 (DEBUG/INFO/WARNING/ERROR/CRITICAL)
        及自定义级别 (TRACE/EVENT)

        :param module_name: 模块名称
        :param level: 日志级别名称
        :return: bool 设置是否成功
        """
        level_value = self._resolve_level(level)
        if level_value is not None:
            self._module_levels[module_name] = level_value
            self._logger.info(
                i18n.t(
                    "core.logger.module_level_set",
                    module=module_name,
                    level=level.upper(),
                )
            )
            return True
        self._logger.error(i18n.t("core.logger.invalid_level", level=level))
        return False

    def set_excluded_levels(self, levels: list[str]) -> bool:
        """
        设置被屏蔽的日志等级列表

        被屏蔽等级的日志将被完全丢弃：不写入内存、不推送给订阅器、
        不输出控制台、不写入日志文件。常用于隐私保护场景，
        例如 ``exclude_levels = ["EVENT"]`` 可隐藏消息收发内容
        （消息收发日志使用 EVENT 等级记录）。

        :param levels: 日志等级名称列表（如 ["EVENT", "DEBUG"]），空列表表示不屏蔽
        :return: bool 设置是否成功（含非法等级时返回 False 且不生效）

        :example:
        >>> # 屏蔽 EVENT 等级（隐藏消息收发内容）
        >>> logger.set_excluded_levels(["EVENT"])
        >>> # 恢复所有等级
        >>> logger.set_excluded_levels([])
        """
        resolved: set[int] = set()
        for level in levels:
            level_value = self._resolve_level(level)
            if level_value is None:
                self._logger.error(i18n.t("core.logger.invalid_level", level=level))
                return False
            resolved.add(level_value)
        changed = resolved != self._excluded_levels
        self._excluded_levels = resolved
        if changed and resolved:
            # 仅在存在实际屏蔽项时记录
            self._logger.info(
                i18n.t(
                    "core.logger.excluded_levels_set",
                    levels=", ".join(self.list_excluded_levels()) or "-",
                )
            )
        return True

    def exclude_level(self, level: str) -> bool:
        """
        屏蔽单个日志等级

        被屏蔽等级的日志将被完全丢弃（内存 / 订阅器 / 控制台 / 文件）。

        :param level: 日志等级名称（如 "EVENT"）
        :return: bool 是否设置成功
        """
        level_value = self._resolve_level(level)
        if level_value is None:
            self._logger.error(i18n.t("core.logger.invalid_level", level=level))
            return False
        self._excluded_levels.add(level_value)
        return True

    def allow_level(self, level: str) -> bool:
        """
        取消屏蔽单个日志等级

        :param level: 日志等级名称（如 "EVENT"）
        :return: bool 是否成功（等级原本未被屏蔽时返回 False）
        """
        level_value = self._resolve_level(level)
        if level_value is None:
            self._logger.error(i18n.t("core.logger.invalid_level", level=level))
            return False
        if level_value in self._excluded_levels:
            self._excluded_levels.remove(level_value)
            return True
        return False

    def list_excluded_levels(self) -> list[str]:
        """
        列出当前被屏蔽的日志等级名称

        :return: list[str] 被屏蔽的等级名称列表
        """
        names: list[str] = []
        for level_value in sorted(self._excluded_levels):
            name = logging.getLevelName(level_value)
            if not name.startswith("Level "):
                names.append(name)
        return names

    def _clear_file_handlers(self) -> None:
        """
        移除并关闭所有已存在的文件日志处理器

        {!--< internal-use >!--}
        {!--< /internal-use >!--}
        """
        if self._file_handlers:
            for handler in self._file_handlers:
                self._logger.removeHandler(handler)
                handler.close()
            self._file_handlers.clear()

    def set_output_file(self, path: str | Path | list[str]) -> bool:
        """
        设置日志输出

        :param path: 日志文件路径 Str/List
        :return: bool 设置是否成功
        """
        self._clear_file_handlers()

        paths = path if isinstance(path, list) else [path]

        success = False
        for p in paths:
            try:
                handler = logging.FileHandler(p, encoding="utf-8")
                if self._json_mode:
                    handler.setFormatter(_JsonFormatter(single_line=True))
                else:
                    handler.setFormatter(_make_file_formatter())
                self._logger.addHandler(handler)
                self._file_handlers.append(handler)
                success = True
            except Exception as e:
                self._logger.error(
                    i18n.t("core.logger.set_output_failed", path=p, error=e)
                )

        if not success:
            self._logger.warning(i18n.t("core.logger.no_output_set"))

        return success

    def set_output_dir(
        self,
        directory: str,
        *,
        filename: str = "erispulse.log",
        rotation: str = DEFAULT_LOG_ROTATION,
        max_size_mb: float = DEFAULT_LOG_MAX_SIZE_MB,
        backup_count: int = DEFAULT_LOG_BACKUP_COUNT,
        when: str = DEFAULT_LOG_ROTATION_WHEN,
    ) -> bool:
        """
        设置日志输出目录（支持自动分段/轮转）

        目录不存在时自动创建。与 ``set_output_file`` 互斥，调用后
        会替换已有的文件日志输出。

        :param directory: 日志目录路径（自动创建）
        :param filename: 目录内的日志文件名（默认 "erispulse.log"）
        :param rotation: 分段方式：``"size"``（按大小，默认）/ ``"date"``（按时间）/ ``"none"``（不分段）
        :param max_size_mb: size 模式下单文件大小上限（MB，默认 10）
        :param backup_count: 保留的历史日志文件数（默认 5，超出的最旧备份自动删除）
        :param when: date 模式轮转周期（``"S"``/``"M"``/``"H"``/``"D"``/``"midnight"``，默认每天零点）
        :return: bool 设置是否成功

        :example:
        >>> # 在 config.toml 中配置（推荐）
        >>> [ErisPulse.logger]
        >>> log_dir = "logs"
        >>> log_rotation = "size"        # 按大小分段
        >>> log_max_size_mb = 10
        >>> log_backup_count = 5
        >>>
        >>> # 或代码中动态设置：每天零点轮转，保留 7 份
        >>> logger.set_output_dir("logs", rotation="date", backup_count=7)
        """
        rotation = (rotation or DEFAULT_LOG_ROTATION).lower()
        if rotation not in ("size", "date", "none"):
            self._logger.error(
                i18n.t("core.logger.rotation_invalid", rotation=rotation)
            )
            return False

        self._clear_file_handlers()

        try:
            dir_path = Path(directory)
            dir_path.mkdir(parents=True, exist_ok=True)
            log_path = dir_path / (filename or "erispulse.log")
        except Exception as e:
            self._logger.error(
                i18n.t("core.logger.log_dir_failed", path=directory, error=e)
            )
            return False

        try:
            if rotation == "date":
                handler: logging.FileHandler = TimedRotatingFileHandler(
                    log_path,
                    when=when or DEFAULT_LOG_ROTATION_WHEN,
                    backupCount=backup_count,
                    encoding="utf-8",
                )
            elif rotation == "size":
                handler = RotatingFileHandler(
                    log_path,
                    maxBytes=max(1, int(max_size_mb * 1024 * 1024)),
                    backupCount=backup_count,
                    encoding="utf-8",
                )
            else:
                handler = logging.FileHandler(log_path, encoding="utf-8")

            handler.setFormatter(
                _JsonFormatter(single_line=True)
                if self._json_mode
                else _make_file_formatter()
            )
            self._logger.addHandler(handler)
            self._file_handlers.append(handler)
            return True
        except Exception as e:
            self._logger.error(
                i18n.t("core.logger.set_output_failed", path=str(log_path), error=e)
            )
            self._logger.warning(i18n.t("core.logger.no_output_set"))
            return False

    def set_format(self, fmt: str = "rich") -> bool:
        """
        设置日志输出格式

        支持三种格式：
        - ``rich``（默认）：彩色带时间的 Rich 输出
        - ``plain``：纯文本无颜色（适合日志采集 / 管道重定向）
        - ``json``：JSON 结构化输出（适合 ELK / Grafana Loki / Datadog 等）

        :param fmt: 日志格式名称：``rich`` / ``plain`` / ``json`` (默认: "rich")
        :return: bool 设置是否成功

        :example:
        >>> # 在 config.toml 中配置
        >>> [ErisPulse.logger]
        >>> format = "plain"
        >>>
        >>> # 或代码中动态切换
        >>> logger.set_format("plain")
        """
        fmt = (fmt or "rich").lower()
        if fmt not in ("rich", "plain", "json"):
            self._logger.error(i18n.t("core.logger.invalid_format", fmt=fmt))
            return False
        self._json_mode = fmt == "json"

        # 移除现有控制台处理器（避免重复添加）
        for handler in list(self._logger.handlers):
            if isinstance(handler, RichHandler) or handler.get_name() in (
                "json_console",
                "plain_console",
            ):
                self._logger.removeHandler(handler)

        if fmt == "json":
            # JSON 控制台处理器
            stream_handler = logging.StreamHandler()
            stream_handler.setFormatter(_JsonFormatter())
            stream_handler.set_name("json_console")
            self._logger.addHandler(stream_handler)
        elif fmt == "plain":
            # 纯文本控制台处理器（无颜色）
            plain_handler = logging.StreamHandler()
            plain_handler.setFormatter(
                logging.Formatter(
                    fmt="%(asctime)s [%(levelname)s] %(message)s",
                    datefmt=LOG_TIME_FORMAT,
                )
            )
            plain_handler.set_name("plain_console")
            self._logger.addHandler(plain_handler)
        else:
            # Rich 彩色控制台处理器
            console_handler = RichHandler(
                console=self._console,
                show_time=True,
                show_level=True,
                show_path=False,
                markup=False,
                highlighter=NullHighlighter(),
                log_time_format=LOG_TIME_FORMAT,
            )
            self._logger.addHandler(console_handler)

        # 更新文件处理器格式（与 set_output_file 保持一致：非 JSON 模式带时间戳与级别）
        for handler in self._file_handlers:
            if self._json_mode:
                handler.setFormatter(_JsonFormatter(single_line=True))
            else:
                handler.setFormatter(_make_file_formatter())

        return True

    def set_json_format(self, enabled: bool = True) -> bool:
        """
        启用或禁用 JSON 结构化日志输出

        启用后，所有日志（控制台和文件）将以 JSON 格式输出，
        适合 ELK / Grafana Loki / Datadog 等日志聚合系统。

        :param enabled: 是否启用 JSON 格式（默认 True）
        :return: bool 设置是否成功

        :example:
        >>> # 在 config.toml 中配置
        >>> [ErisPulse.logger]
        >>> format = "json"
        >>>
        >>> # 或代码中动态切换
        >>> logger.set_json_format(True)
        """
        return self.set_format("json" if enabled else "rich")

    def save_logs(self, path: str | Path | list[str | Path]) -> bool:
        """
        保存所有在内存中记录的日志

        :param path: [str | Path | list[str | Path]] 日志文件路径，list 时逐个写入
        :return: bool 保存是否成功（任一路径写入成功即为 True）
        """
        if not self._logs or all(len(logs) == 0 for logs in self._logs.values()):
            self._logger.warning(i18n.t("core.logger.no_logs_to_save"))
            return False

        paths = path if isinstance(path, list) else [path]

        success = False
        for p in paths:
            try:
                with Path(p).open("w", encoding="utf-8") as file:
                    for module, logs in self._logs.items():
                        if self._json_mode:
                            file.writelines(
                                _json.dumps(record.as_dict(), ensure_ascii=False) + "\n"
                                for record in logs
                            )
                        else:
                            file.write(f"Module: {module}\n")
                            file.writelines(
                                f"  {record.timestamp[:19]} [{record.level}] {record.message}\n"
                                for record in logs
                            )
                self._logger.info(i18n.t("core.logger.saved", path=p))
                success = True
            except Exception as e:
                self._logger.error(i18n.t("core.logger.save_failed", path=p, error=e))

        return success

    def get_logs(self, module_name: str | None = None) -> dict[str, Any]:
        """
        获取日志内容

        JSON 模式下返回结构化 dict 列表，Rich 模式下返回字符串列表。

        :param module_name: 模块名称（可选），None 表示获取所有日志
        :return: dict 日志内容
        """
        if module_name is None:
            return {k: self._format_for_output(v) for k, v in self._logs.items()}
        return {module_name: self._format_for_output(self._logs.get(module_name, []))}

    def iter_logs(self, module_name: str | None = None) -> "Iterator[dict[str, Any] | str]":
        """
        流式迭代日志（生成器）

        适合处理大量日志或推送到 SSE / WebSocket。

        :param module_name: [str] 模块名称，None 表示所有模块
        :return: [Iterator[dict | str]] JSON 模式下为 dict，Rich 模式下为 str

        :example:
        >>> for log in logger.iter_logs():
        ...     print(log)
        """
        if module_name:
            yield from self._format_for_output(self._logs.get(module_name, []))
        else:
            for logs in self._logs.values():
                yield from self._format_for_output(logs)

    def _format_for_output(self, entries: Iterable[_MemoryLogRecord]) -> list[Any]:
        """
        将内部记录转换为对外输出格式

        JSON 模式返回结构化 dict（timestamp / module / message 三键），
        Rich 模式返回 ``时间 - 消息`` 单行文本。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :param entries: 内存日志记录序列
        :return: JSON 模式为 dict 列表，Rich 模式为字符串列表
        """
        if self._json_mode:
            return [
                {
                    "timestamp": e.timestamp,
                    "module": e.module,
                    "message": e.message,
                }
                for e in entries
            ]
        return [f"{e.timestamp[:19]} - {e.message}" for e in entries]

    def _save_in_memory(
        self, module_name: str, level_name: str, level_const: int, msg: str
    ) -> None:
        """
        将日志保存到内存

        单模块上限（``_max_logs``）为 0 时跳过（关闭内存日志副本）；
        全局总条数（``_total_max_logs``）超限时按轮转策略淘汰最旧记录。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :param module_name: 归属模块名
        :param level_name: 日志级别名称
        :param level_const: 日志级别数值
        :param msg: 单行化后的日志文本
        :return: None 无返回值
        """
        if self._max_logs <= 0:
            return
        if module_name not in self._logs:
            self._logs[module_name] = deque(maxlen=self._max_logs)

        queue = self._logs[module_name]
        before = len(queue)
        queue.append(
            _MemoryLogRecord(
                datetime.datetime.now().isoformat(),
                level_name,
                level_const,
                module_name,
                str(msg),
            )
        )
        # 队列达 maxlen 时 append 会静默丢弃队首旧记录，按前后长度差精确计数
        self._total_log_count += len(queue) - before
        self._evict_over_total()

    def _setup_config(self) -> None:
        """
        读取运行时 logger 配置并应用（级别 / 屏蔽等级 / 输出 / 内存上限 / 格式）

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :return: None 无返回值
        """
        from ..runtime import get_logger_config

        logger_config = get_logger_config()
        if "level" in logger_config:
            self.set_level(logger_config["level"])
        if "exclude_levels" in logger_config:
            self.set_excluded_levels(list(logger_config["exclude_levels"] or []))
        if logger_config.get("log_files"):
            self.set_output_file(logger_config["log_files"])
        elif logger_config.get("log_dir"):
            # 目录日志模式（支持自动分段）；log_files 显式路径优先
            self.set_output_dir(
                logger_config["log_dir"],
                rotation=logger_config.get("log_rotation", DEFAULT_LOG_ROTATION),
                max_size_mb=logger_config.get(
                    "log_max_size_mb", DEFAULT_LOG_MAX_SIZE_MB
                ),
                backup_count=logger_config.get(
                    "log_backup_count", DEFAULT_LOG_BACKUP_COUNT
                ),
                when=logger_config.get("log_rotation_when", DEFAULT_LOG_ROTATION_WHEN),
            )
        else:
            # log_files / log_dir 均为空：移除已有文件处理器
            self._clear_file_handlers()
        if "memory_limit" in logger_config:
            self.set_memory_limit(logger_config["memory_limit"])
        if "total_memory_limit" in logger_config:
            self.set_total_memory_limit(logger_config["total_memory_limit"])
        # 应用输出格式（rich / plain / json），未配置时保持默认 rich
        fmt = logger_config.get("format")
        if fmt:
            self.set_format(fmt)
        # 记录本次应用的配置快照，供热更新时做变更检测
        self._last_logger_config = logger_config

    def _on_config_updated(self, _data: dict[str, Any]) -> None:
        """
        配置变更回调：仅在 logger 段实际变化时重新应用配置

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :param _data: 配置事件载荷（不消费；以最新配置快照做变更检测）
        :return: None 无返回值
        """
        from ..runtime import get_logger_config

        new_cfg = get_logger_config()
        if new_cfg != self._last_logger_config:
            self._setup_config()

    def _get_effective_level(self, module_name: str) -> int:
        """
        取模块有效级别：模块覆盖优先，否则为全局级别

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :param module_name: 模块名称
        :return: 生效的 logging 级别数值
        """
        return self._module_levels.get(module_name, self._logger.level)

    def should_log(self, level_const: int) -> bool:
        """
        快速判断指定级别当前是否会产生任何输出

        与 :meth:`_log` 的判定保持同一语义（屏蔽集合 / 全局级别 / 模块覆盖 /
        订阅器）。供热路径在构造日志文本前作守卫：返回 False 时调用方应跳过
        字符串格式化与 i18n 翻译等昂贵前置工作，直接不记录。

        :param level_const: 日志级别常量（如 ``TRACE`` / ``EVENT``）
        :return: True 表示可能输出（调用方正常记录）；False 表示必然静默

        :example:
        >>> if logger.should_log(EVENT):
        ...     logger.event(f"recv {event}")  # 仅在会输出时才格式化
        """
        if level_const in self._excluded_levels:
            return False
        if level_const >= self._logger.level:
            return True
        if any(v <= level_const for v in self._module_levels.values()):
            return True
        return self._has_handler_for(level_const)

    def _log(self, level_name: str, level_const: int, msg: object, *args: Any, **kwargs: Any) -> None:
        """
        内部日志方法，统一处理日志记录流程

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :param level_name: 日志级别名称
        :param level_const: 日志级别常量
        :param msg: 日志消息，经 ``str()`` 后按 ``%`` 风格与 args 格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        # 屏蔽等级：直接丢弃（不写内存、不推订阅器、不打印、不写文件）
        if level_const in self._excluded_levels:
            return
        # 是否存在订阅器愿意接收该级别（订阅器 min_level 可低于全局级别）
        has_subscriber = self._has_handler_for(level_const)
        # 快速路径：消息低于全局阈值，且没有任何模块覆盖到该级别，
        # 且没有订阅器需要该级别时，直接跳过 _get_caller 帧遍历
        if (
            level_const < self._logger.level
            and not any(v <= level_const for v in self._module_levels.values())
            and not has_subscriber
        ):
            return
        caller_module = self._get_caller()
        if self._get_effective_level(caller_module) <= level_const:
            # 达到模块有效级别：完整走 内存 / 订阅器 / 控制台
            # 内存/订阅器使用单行文本；控制台传入已展开的多行文本，
            # 文件由 _SingleLineFormatter 在格式化层统一单行化
            expanded = _format_message(msg, args)
            single = _to_single_line(expanded)
            self._save_in_memory(caller_module, level_name, level_const, single)
            self._notify_handlers(level_name, level_const, caller_module, single)
            self._logger.log(
                level_const, f"[{caller_module}] {expanded}", **kwargs
            )
        elif has_subscriber:
            # 低于全局/模块级别，但有订阅器显式订阅：仅推送订阅器，
            # 不写内存、不输出控制台，避免污染主日志流
            formatted = _to_single_line(_format_message(msg, args))
            self._notify_handlers(level_name, level_const, caller_module, formatted)

    def _get_caller(self) -> str:
        """
        归因调用者模块名（日志热路径）

        经 ``frame.f_globals["__name__"]`` 取模块名（O(1) 字典访问），
        跳过 logger 模块自身的栈帧后，取第一个外部帧的模块名并做归一化
        （``__main__`` → ``Main``、``*.Core`` 后缀剥离）。

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :return: 调用者模块名；无法归因时返回 "Unknown"
        """
        try:
            frame = inspect.currentframe()
            if frame is None:
                return "Unknown"

            logger_module_name = frame.f_globals.get("__name__")

            while frame is not None:
                frame = frame.f_back
                if frame is None:
                    return "Unknown"
                module_name = frame.f_globals.get("__name__")
                if module_name is not None and module_name != logger_module_name:
                    break

            if frame is None:
                return "Unknown"

            module_name = frame.f_globals.get("__name__")
            if module_name is None:
                return "Unknown"

            if module_name == "__main__":
                module_name = "Main"
            elif module_name.endswith(".Core"):
                module_name = module_name[:-5]

            return module_name
        except Exception:
            return "Unknown"

    def get_child(self, child_name: str = "UnknownChild", *, relative: bool = True) -> "LoggerChild":
        """
        获取子日志记录器

        :param child_name: 子模块名称(可选)
        :param relative: 是否相对于调用者模块（默认True）
            - True: 使用"调用模块.子模块"作为完整名称
            - False: 直接使用child_name作为完整名称
        :return: LoggerChild 子日志记录器实例

        :example:
        >>> # 相对模式（默认）：自动添加调用模块前缀
        >>> child_logger = logger.get_child("database")
        >>> # 假设调用者是"mymodule"，完整名称将是"mymodule.database"
        >>>
        >>> # 绝对模式：直接使用指定名称
        >>> child_logger = logger.get_child("custom.module.name", relative=False)
        >>> # 完整名称将是"custom.module.name"
        >>>
        >>> # 获取当前模块的日志记录器
        >>> my_logger = logger.get_child()
        """
        if child_name and not relative:
            # 使用完整的指定名称，不添加前缀
            return LoggerChild(self, child_name)

        caller_module = self._get_caller()
        if child_name:
            full_module_name = f"{caller_module}.{child_name}"
        else:
            full_module_name = caller_module
        return LoggerChild(self, full_module_name)

    def trace(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 TRACE 级别日志（比 DEBUG 更细粒度）

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("trace", TRACE, msg, *args, **kwargs)

    def event(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 EVENT 级别日志（事件收发专用，级别等同 INFO）

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("event", EVENT, msg, *args, **kwargs)

    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 DEBUG 级别日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("debug", logging.DEBUG, msg, *args, **kwargs)

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 INFO 级别日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("info", logging.INFO, msg, *args, **kwargs)

    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 WARNING 级别日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("warning", logging.WARNING, msg, *args, **kwargs)

    def error(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 ERROR 级别日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("error", logging.ERROR, msg, *args, **kwargs)

    def critical(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 CRITICAL 级别日志
        这是最高级别的日志，表示严重的系统错误
        注意：此方法不会触发程序崩溃，仅记录日志

        {!--< tips >!--}
        1. 不会触发程序崩溃，如需终止程序请显式调用 sys.exit()
        2. 会在日志文件中添加 CRITICAL 标记便于后续分析
        {!--< /tips >!--}

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("critical", logging.CRITICAL, msg, *args, **kwargs)

    # ==================== 视觉输出方法 ====================

    def _store_ui_line(self, text: str) -> None:
        """
        将 UI 输出行写入内存、订阅器与日志文件

        文本按 INFO 级别写入内存（``_save_in_memory``）、推送给订阅器
        （``_notify_handlers``）并写入日志文件；不输出控制台。
        INFO 在屏蔽集合中时直接跳过。

        {!--< internal-use >!--}
        仅由 ``print_section_header`` / ``print_info`` / ``print_tree_item`` 调用。
        {!--< /internal-use >!--}

        :param text: str 需要写入日志管道的 UI 文本
        :return: None 无返回值
        """
        if logging.INFO in self._excluded_levels:
            return
        caller = self._get_caller()
        text = _to_single_line(text)
        self._save_in_memory(caller, "info", logging.INFO, text)
        self._notify_handlers("info", logging.INFO, caller, text)
        if self._file_handlers:
            record = logging.LogRecord(
                LOGGER_NAME,
                logging.INFO,
                "",
                0,
                f"[{caller}] {text}",
                None,
                None,
                "print",
            )
            for handler in self._file_handlers:
                try:
                    handler.emit(record)
                except Exception:
                    pass

    def print_section_header(self, title: str) -> None:
        """
        打印日志分组标题

        :param title: 分组标题
        :return: None 无返回值
        """
        self._console.print()
        line = Text()
        line.append("  ── ", style="dim")
        line.append(title, style="bold")
        self._console.print(line)
        self._store_ui_line(f"── {title}")

    def print_section_footer(self) -> None:
        """
        打印分组结束标记

        :return: None 无返回值
        """
        self._console.print(Text("  " + "─" * 48, style="dim"))

    def print_tree_item(
        self,
        text: str,
        level: int = 0,
        is_last: bool = False,
        tag: str = "",
        tag_style: str = "dim",
    ) -> None:
        """
        打印树状结构项目

        :param text: 文本内容
        :param level: 缩进层级
        :param is_last: 是否是最后一项
        :param tag: 可选的样式化后缀标签（如 "[懒加载]"）
        :param tag_style: 标签的 rich 样式（默认 dim）
        :return: None 无返回值
        """
        indent = "    " * (level + 1)
        connector = "╰─ " if is_last else "├─ "
        line = Text()
        line.append(indent)
        line.append(connector, style="dim")
        line.append(text)
        if tag:
            line.append(f"  {tag}", style=tag_style)
        self._console.print(line)
        self._store_ui_line(f"{indent}{connector}{text}" + (f"  {tag}" if tag else ""))

    def print_info(self, text: str, level: int = 1) -> None:
        """
        打印信息

        :param text: 文本内容
        :param level: 缩进层级
        :return: None 无返回值
        """
        indent = "    " * level
        line = Text()
        line.append(indent)
        line.append("· ", style="dim")
        line.append(text)
        self._console.print(line)
        self._store_ui_line(f"{indent}· {text}")

    def print_section_separator(self) -> None:
        """
        打印简单的分隔线

        :return: None 无返回值
        """
        self._console.print()

    def __getattr__(self, name: str) -> "LoggerChild":
        """
        通过属性访问自动创建子logger

        :param name: 子logger名称
        :return: LoggerChild 子logger实例
        :raises AttributeError: 当访问无效属性时抛出

        :example:
        >>> # 自动创建子logger并记录日志
        >>> logger.mymodule.info("message")
        >>>
        >>> # 支持嵌套访问
        >>> logger.mymodule.database.info("db message")
        >>>
        >>> # 相当于 logger.get_child("mymodule").info("message")
        """

        # 自动创建子logger，使用绝对模式（不添加调用者前缀）
        return self.get_child(name, relative=False)


class LoggerChild:
    """
    子日志记录器

    用于创建具有特定名称的子日志记录器，仅改变模块名称，其他功能全部委托给父日志记录器
    """

    def __init__(self, parent_logger: Logger, name: str) -> None:
        """
        初始化子日志记录器

        :param parent_logger: 父日志记录器实例
        :param name: 子日志记录器名称
        :return: None 无返回值
        """
        self._parent = parent_logger
        self._name = name

    def should_log(self, level_const: int) -> bool:
        """
        快速判断该子记录器指定级别当前是否会产生任何输出

        语义与 :meth:`Logger.should_log` 一致（屏蔽集合 / 订阅器 / 模块有效级别），
        供热路径在构造日志文本前作守卫。

        :param level_const: 日志级别常量（如 ``TRACE`` / ``EVENT``）
        :return: True 表示可能输出（调用方正常记录）；False 表示必然静默
        """
        parent = self._parent
        if level_const in parent._excluded_levels:
            return False
        if parent._has_handler_for(level_const):
            return True
        return parent._get_effective_level(self._name.split(".")[0]) <= level_const

    def _log(self, level_name: str, level_const: int, msg: object, *args: Any, **kwargs: Any) -> None:
        """
        内部日志方法：按子记录器名称归因，其余流程委托父 Logger 的内部设施

        {!--< internal-use >!--}
        {!--< /internal-use >!--}

        :param level_name: 日志级别名称
        :param level_const: 日志级别常量
        :param msg: 日志消息，经 ``str()`` 后按 ``%`` 风格与 args 格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        # 屏蔽等级：直接丢弃（与父 Logger 保持一致，见 Logger._log）
        if level_const in self._parent._excluded_levels:
            return
        parts = self._name.split(".")
        deduped = [parts[0]]
        for p in parts[1:]:
            if p != deduped[-1]:
                deduped.append(p)
        display_name = ".".join(deduped)
        parent = self._parent

        has_subscriber = parent._has_handler_for(level_const)
        if parent._get_effective_level(display_name.split(".")[0]) <= level_const:
            # 达到模块有效级别：完整走 内存 / 订阅器 / 控制台
            # 内存/订阅器单行；控制台保留多行布局（文件由 Formatter 单行化）
            expanded = _format_message(msg, args)
            single = _to_single_line(expanded)
            parent._save_in_memory(display_name, level_name, level_const, single)
            parent._notify_handlers(level_name, level_const, display_name, single)
            parent._logger.log(
                level_const, f"[{display_name}] {expanded}", **kwargs
            )
        elif has_subscriber:
            # 低于全局/模块级别，但有订阅器显式订阅：仅推送订阅器，
            # 不写内存、不输出控制台
            formatted = _to_single_line(_format_message(msg, args))
            parent._notify_handlers(level_name, level_const, display_name, formatted)

    def trace(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 TRACE 级别日志（比 DEBUG 更细粒度）

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("trace", TRACE, msg, *args, **kwargs)

    def event(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 EVENT 级别日志（事件收发专用，级别等同 INFO）

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("event", EVENT, msg, *args, **kwargs)

    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 DEBUG 级别日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("debug", logging.DEBUG, msg, *args, **kwargs)

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 INFO 级别日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("info", logging.INFO, msg, *args, **kwargs)

    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 WARNING 级别日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("warning", logging.WARNING, msg, *args, **kwargs)

    def error(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 ERROR 级别日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("error", logging.ERROR, msg, *args, **kwargs)

    def critical(self, msg: str, *args: Any, **kwargs: Any) -> None:
        """
        记录 CRITICAL 级别日志
        这是最高级别的日志，表示严重的系统错误
        注意：此方法不会触发程序崩溃，仅记录日志

        :param msg: 日志消息，支持 ``%`` 风格格式化
        :param args: ``%`` 风格格式化位置参数（单个 dict 参数按映射展开）
        :param kwargs: 透传给 ``logging.Logger.log`` 的关键字参数（exc_info / stack_info / stacklevel / extra）
        :return: None 无返回值
        """
        self._log("critical", logging.CRITICAL, msg, *args, **kwargs)

    def get_child(self, child_name: str) -> "LoggerChild":
        """
        获取子日志记录器的子记录器

        :param child_name: 子模块名称
        :return: LoggerChild 子日志记录器实例
        """
        full_child_name = f"{self._name}.{child_name}"
        return LoggerChild(self._parent, full_child_name)

    def __getattr__(self, name: str) -> "LoggerChild":
        """
        通过属性访问自动创建子logger

        :param name: 子logger名称
        :return: LoggerChild 子logger实例
        :raises AttributeError: 当访问无效属性时抛出

        :example:
        >>> # 嵌套创建子logger
        >>> child = logger.mymodule
        >>> nested_child = child.database  # 相当于 logger.mymodule.database
        >>> nested_child.info("db message")
        """

        # 返回嵌套的子logger
        return self.get_child(name)


logger: Logger = Logger()

__all__ = ["logger"]
