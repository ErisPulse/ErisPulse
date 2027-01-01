"""
ErisPulse 适配器系统

提供平台适配器管理功能。支持多平台消息处理、事件驱动和生命周期管理。
"""

import asyncio
import functools
import hashlib
import inspect
import time
import uuid
import warnings
from collections import OrderedDict, defaultdict
from collections.abc import Callable
from typing import Any, TypeVar, cast

from ..runtime.context import (
    current_event_account,
    current_owner,
    current_serial_turn,
    current_trace_id,
    handler_waits,
    owner_scope,
    registration_owner,
)
from ..runtime.frame_config import get_event_config_value, get_framework_value
from ..runtime.metrics import metrics
from ..runtime.resource_track import release_owner_tracked
from ..runtime.tasks import await_with_timeout, spawn_background
from .Bases.adapter import BaseAdapter
from .Bases.manager import ManagerBase
from .config import config, quote_config_path
from .constants import (
    ADAPTER_RETRY_BACKOFF_INTERVALS,
    ADAPTER_RETRY_FIXED_DELAY_SECS,
    ADAPTER_START_TASK_JOIN_TIMEOUT_SECS,
    ADAPTER_STATUS_DISABLED,
    ADAPTER_STATUS_SKIPPED_DEPENDENCY,
    ADAPTER_STATUS_START_FAILED,
    ADAPTER_STATUS_STARTED,
    ADAPTER_STATUS_STARTING,
    ADAPTER_STATUS_STOP_FAILED,
    ADAPTER_STATUS_STOPPED,
    ADAPTER_STATUS_STOPPING,
    BOT_STATUS_OFFLINE,
    BOT_STATUS_ONLINE,
    CONFIG_KEY_ADAPTER_STATUS,
    DEFAULT_ADAPTER_ENABLED,
    DEFAULT_CROSS_RECEIPT_CAPACITY,
    DEFAULT_CROSS_RECEIPT_POLICY,
    DEFAULT_CROSS_RECEIPT_WINDOW_SECS,
    DEFAULT_EVENT_DEDUPE_CAPACITY,
    DEFAULT_EVENT_DEDUPE_ENABLED,
    DEFAULT_EVENT_DEDUPE_TTL_SECS,
    DEFAULT_HANDLER_DRAIN_TIMEOUT_SECS,
    DEFAULT_HANDLER_MAX_CONCURRENCY,
    DEFAULT_OFFLINE_BOT_EXPIRY_SECS,
    DEFAULT_SERIAL_SESSIONS,
    EVENT_ADAPTER_EVENT_BLOCKED,
    EVENT_TYPE_MESSAGE,
    HANDLER_QUEUE_MAX_PENDING,
    HANDLER_QUEUE_OVERFLOW_WARN_INTERVAL_SECS,
    HANDLER_SLOW_THRESHOLD_SECS,
    LOG_MESSAGE_TRUNCATE_CHARS,
    UNLOAD_LOCK_WAIT_TIMEOUT_SECS,
)
from .di import _di_cache
from .i18n import i18n
from .lifecycle import lifecycle
from .logger import EVENT, logger
from .text_match import compile_entry_matcher, compile_text_matcher

# 适配器类型 TypeVar，用于 get() 的泛型返回，让用户可通过类型注解获得 IDE 补全
# 用法： adapter: MyAdapter = sdk.adapter.get("MyPlatform")
_TAdapter = TypeVar("_TAdapter", bound=BaseAdapter)

# 按事件类型分类的日志器（被 Core/Bases/adapter.py 跨模块引用，保留模块级）
_msg_logger = logger.get_child("Message", relative=False)
_notice_logger = logger.get_child("Notice", relative=False)
_request_logger = logger.get_child("Request", relative=False)
_meta_logger = logger.get_child("Meta", relative=False)


def _receive_payload(
    *,
    platform: str,
    event_type: str,
    raw_event_type: str,
    trace_id: str,
    raw_event: dict,
) -> dict:
    """{!--< internal-use >!--} ``adapter.event.receive`` 生命周期载荷

    信封契约：``event`` / ``timestamp`` / ``source`` / ``msg`` 为生命周期消费者保留键，
    ``event`` 必须为字符串事件名或不出现；原始事件体挂 ``data`` 键（引用传递）。

    :param platform: 适配器平台名
    :param event_type: 归一事件类型
    :param raw_event_type: 平台原始事件类型
    :param trace_id: 链路追踪 ID
    :param raw_event: 平台原始事件体（引用传到消费者）
    :return: 生命周期载荷字典
    """
    return {
        "platform": platform,
        "event_type": event_type,
        "raw_event_type": raw_event_type,
        "_trace_id": trace_id,
        "data": raw_event,
    }


class AdapterManager(ManagerBase):
    """
    适配器管理器

    管理多个平台适配器的注册、启动和关闭，提供与模块管理器一致的接口

    {!--< tips >!--}
    1. 通过register方法注册适配器
    2. 通过startup方法启动适配器
    3. 通过shutdown方法关闭所有适配器
    4. 通过on装饰器注册OneBot12协议事件处理器
    {!--< /tips >!--}
    """

    # 事件类型 -> 日志器 映射
    _event_loggers = {
        "message": _msg_logger,
        "notice": _notice_logger,
        "request": _request_logger,
        "meta": _meta_logger,
    }

    @staticmethod
    def _extract_message_text(data: Any) -> str:
        """
        {!--< internal-use >!--}
        从事件 message 段提取纯文本（仅 text 段拼接），无文本时返回空串

        :param data: 事件数据
        :return: 纯文本内容
        """
        segments = data.get("message")
        if not isinstance(segments, list):
            return ""
        parts = []
        for seg in segments:
            if isinstance(seg, dict) and seg.get("type") == "text":
                txt = (seg.get("data") or {}).get("text", "")
                if txt:
                    parts.append(txt)
        return " ".join(parts)

    def __init__(self):
        # 适配器存储
        self._adapters: dict[str, BaseAdapter] = {}  # 平台名到实例的映射
        self._started_instances: set[BaseAdapter] = set()  # 已启动的实例
        self._adapter_info: dict[str, dict] = {}  # 适配器信息

        # OneBot12事件处理器
        self._onebot_handlers = defaultdict(list)
        self._onebot_middlewares = []
        # 中间件归属记录：id(func) → owner（注册期间 current_owner），供按 owner 兜底清理
        self._onebot_middleware_owners: dict[int, str] = {}
        # 原生事件处理器
        self._raw_handlers = defaultdict(list)

        # 后台任务追踪 - {platform: asyncio.Task}
        self._adapter_tasks: dict[str, asyncio.Task] = {}

        # 在途事件处理器 Task 集合（用于 shutdown 时等待/取消）
        self._pending_handler_tasks: set[asyncio.Task] = set()

        # 事件处理器并发控制信号量（运行时从配置加载，默认值由常量提供）
        self._handler_semaphore: asyncio.Semaphore | None = None
        self._handler_max_concurrency: int = 0  # 0 = 尚未初始化

        # 事件洪峰入队背压：待处理 handler Task 数上限（None = 尚未从配置读取；
        # 0 = 不限）与溢出丢弃计数（排障观测，经 troubleshoot / 日志定位）；
        # 告警按 HANDLER_QUEUE_OVERFLOW_WARN_INTERVAL_SECS 窗口折叠——洪峰
        # 饱和期每秒可丢弃成百上千次，逐次告警恰在过载时加重日志 I/O
        self._handler_queue_max_pending: int | None = None
        self._handler_queue_overflow_count: int = 0
        self._handler_queue_overflow_warn_at: float = 0.0
        self._handler_queue_overflow_suppressed: int = 0

        # Bot状态存储 - {platform: {bot_id: {"status": str, "last_active": float, "info": dict}}}
        self._bots: dict[str, dict[str, dict]] = {}

        # 事件幂等去重：已分发 (platform, event_id) 的 LRU 记录（平台重连重推
        # 同 id 事件只分发一次；键带平台维度——不同平台的原生数值 id 可能碰撞）
        self._seen_event_ids: OrderedDict[tuple, float] = OrderedDict()
        self._event_dedupe_enabled: bool | None = None  # None = 惰性读配置

        # 跨账户重复受理关联：内容键 → (首个受理 self_id, 事件 id, 单调时间戳) 的
        # LRU 记录；策略 mark / drop 时同一物理消息经其他账户（或同账户其他连接）
        # 再次到达即被标记 / 丢弃。策略惰性读配置（None = 未读取）
        self._cross_receipts: OrderedDict[tuple, tuple[str, str, float]] = OrderedDict()
        self._cross_receipt_policy: str | None = None

        # 标记是否正在关闭，避免重复提交离线事件
        self._is_being_shutdown = False

        # 注册配置变更路由：将 config.set / config.updated 事件转发到各适配器的 on_config_update
        self._register_config_change_routing()
        # 注册模块依赖通知路由：将 module.load / module.unload 事件转发到
        # 声明了 optional_modules / depends.modules 的适配器钩子
        self._register_dependency_routing()
        # framework 配置（如 handler_max_concurrency）不在任何适配器配置键下，
        # 需 manager 级别单独订阅以支持热更新
        try:
            self._last_handler_max_concurrency = None
            from .lifecycle import lifecycle

            lifecycle.register("config.updated", self._on_framework_config_changed)
            lifecycle.register("config.set", self._on_framework_config_changed)
        except Exception as e:
            logger.trace(i18n.t("core.adapter.config_hook_register_failed", error=e))

    # ==================== 配置变更路由 ====================

    def _register_config_change_routing(self) -> None:
        """
        {!--< internal-use >!--}
        注册 config.set / config.updated 事件订阅，将配置变更路由到各适配器的 on_config_update
        """
        lifecycle.register("config.set", self._on_config_set)
        lifecycle.register("config.updated", self._on_config_updated)

    # ==================== 依赖声明路由（2.8.0+） ====================

    def _register_dependency_routing(self) -> None:
        """
        {!--< internal-use >!--}
        注册 module.load / module.unload 事件订阅，将模块就绪/丢失路由到
        声明了依赖的适配器的 on_dependency_ready / on_dependency_lost 钩子
        """
        try:
            lifecycle.register("module.load", self._on_module_load_notify)
            lifecycle.register("module.unload", self._on_module_unload_notify)
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.dependency_hook_register_failed", error=e)
            )

    def _dependency_watchers(self, module_name: str) -> list[tuple[str, "BaseAdapter"]]:
        """
        {!--< internal-use >!--}
        找出关注指定模块的已注册适配器（软依赖或硬依赖均可收到通知）

        :param module_name: 模块名
        :return: [(platform, adapter_instance), ...]
        """
        watchers = []
        for platform, adapter in self._adapters.items():
            optional = getattr(adapter, "optional_modules", None) or []
            depends = getattr(adapter, "depends", None) or {}
            dep_modules = depends.get("modules", []) if isinstance(depends, dict) else []
            if module_name in optional or module_name in dep_modules:
                watchers.append((platform, adapter))
        return watchers

    async def _dispatch_dependency_event(
        self, module_name: str, hook_name: str
    ) -> None:
        """
        {!--< internal-use >!--}
        向关注指定模块的适配器分发依赖事件钩子

        :param module_name: 模块名
        :param hook_name: 钩子方法名（on_dependency_ready / on_dependency_lost）
        """
        for platform, adapter in self._dependency_watchers(module_name):
            hook = getattr(adapter, hook_name, None)
            if hook is None:
                continue
            try:
                import inspect as _inspect

                if _inspect.iscoroutinefunction(hook):
                    await hook(module_name)
                else:
                    hook(module_name)
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "core.adapter.dependency_hook_failed",
                        platform=platform,
                        hook=hook_name,
                        error=e,
                    )
                )

    async def _on_module_load_notify(self, data: dict) -> None:
        """
        {!--< internal-use >!--}
        处理 module.load 事件：通知依赖该模块的适配器（on_dependency_ready）
        """
        module_name = self._extract_module_name(data)
        if not module_name or module_name == "All":
            return
        await self._dispatch_dependency_event(module_name, "on_dependency_ready")

    async def _on_module_unload_notify(self, data: dict) -> None:
        """
        {!--< internal-use >!--}
        处理 module.unload 事件：通知依赖该模块的适配器（on_dependency_lost）
        """
        module_name = self._extract_module_name(data)
        if not module_name or module_name == "All":
            return
        await self._dispatch_dependency_event(module_name, "on_dependency_lost")

    @staticmethod
    def _extract_module_name(data: dict) -> "str | None":
        """
        {!--< internal-use >!--}
        从生命周期事件数据中提取模块名

        兼容两种事件形状：直接 emit 的扁平 dict（``{"module_name": ...}``）
        与 submit_event 包装的标准事件（``{"data": {"module_name": ...}}``）。

        :param data: 生命周期事件数据
        :return: 模块名，无法提取时返回 None
        """
        if not isinstance(data, dict):
            return None
        name = data.get("module_name")
        if not name and isinstance(data.get("data"), dict):
            name = data["data"].get("module_name")
        return name

    def _check_missing_dependencies(
        self, adapter: "BaseAdapter", platform: str
    ) -> list[str]:
        """
        {!--< internal-use >!--}
        检查适配器硬依赖是否就绪（适配器 + 模块均已注册）

        :param adapter: 适配器实例
        :param platform: 平台名称（用于日志）
        :return: 缺失的依赖描述列表（空列表表示全部就绪）
        """
        depends = getattr(adapter, "depends", None) or {}
        if not isinstance(depends, dict):
            return []
        missing: list[str] = []

        missing.extend(
            f"adapter:{dep}"
            for dep in depends.get("adapters", []) or []
            if dep not in self._adapters
        )

        module_manager = getattr(self.sdk_ref(), "module", None) if self.sdk_ref() else None
        module_classes = getattr(module_manager, "_module_classes", {}) or {}
        missing.extend(
            f"module:{dep}"
            for dep in depends.get("modules", []) or []
            if dep not in module_classes
        )

        return missing

    def _on_config_set(self, data: dict) -> None:
        """
        {!--< internal-use >!--}
        处理 config.set 事件：找出受影响的适配器并触发 on_config_update
        """
        key = data.get("key", "")
        if not key:
            return
        for instance in list(self._started_instances):
            if not hasattr(instance, "on_config_update"):
                continue
            config_key = self._resolve_config_key(instance)
            if key == config_key or key.startswith(config_key + "."):
                new_dict = config.getConfig(config_key) or {}
                self._notify_config_update(instance, None, None, new_dict)

    def _on_config_updated(self, data: dict) -> None:
        """
        {!--< internal-use >!--}
        处理 config.updated 事件：对比新旧配置树，找出配置变化的适配器并触发 on_config_update
        """
        old_config = data.get("old_config", {}) or {}
        new_config = data.get("new_config", {}) or {}
        for instance in list(self._started_instances):
            if not hasattr(instance, "on_config_update"):
                continue
            config_key = self._resolve_config_key(instance)
            old_dict = old_config.get(config_key)
            new_dict = new_config.get(config_key)
            if old_dict != new_dict:
                self._notify_config_update(instance, None, old_dict, new_dict)

    @staticmethod
    def _resolve_config_key(instance: Any) -> str:
        """
        {!--< internal-use >!--}
        解析适配器的配置键名（优先用 _get_config_key，回退类名）
        """
        get_key = getattr(instance, "_get_config_key", None)
        if callable(get_key):
            try:
                result = get_key()
                if isinstance(result, str):
                    return result
            except Exception:
                pass
        return instance.__class__.__name__

    def _notify_config_update(
        self,
        instance: Any,
        platform: str | None,
        old_dict: dict | None,
        new_dict: dict | None,
    ) -> None:
        """
        {!--< internal-use >!--}
        调用适配器的 on_config_update 回调，传入类型安全的配置对象
        """
        from ..Core.Bases.config_schema import _notify_instance_config_update

        _notify_instance_config_update(
            instance,
            old_dict,
            new_dict,
            i18n_key="core.adapter.config_update_failed",
            log_params={"platform": platform or instance.__class__.__name__},
            owner=platform,
        )

    # ==================== 适配器注册与管理 ====================

    def register(
        self,
        name: str | None = None,
        class_type: type[BaseAdapter] | None = None,
        info: dict | None = None,
        *,
        platform: str | None = None,
        adapter_class: type[BaseAdapter] | None = None,
        adapter_info: dict | None = None,
    ) -> bool:
        """
        注册新的适配器类（标准化注册方法）

        :param name: 平台名称
        :param class_type: 适配器类
        :param info: 适配器信息
        :param platform: [已弃用] 兼容旧关键字参数，等同 name
        :param adapter_class: [已弃用] 兼容旧关键字参数，等同 class_type
        :param adapter_info: [已弃用] 兼容旧关键字参数，等同 info
        :return: 注册是否成功

        :raises TypeError: 当适配器类无效时抛出

        :example:
        >>> adapter.register("MyPlatform", MyPlatformAdapter)
        """
        # 兼容旧关键字参数（已弃用，建议改用位置参数或新参数名）
        if platform is not None:
            self._warn_deprecated_kwarg("AdapterManager.register", "platform", "name")
            name = platform
        if adapter_class is not None:
            self._warn_deprecated_kwarg(
                "AdapterManager.register", "adapter_class", "class_type"
            )
            class_type = adapter_class
        if adapter_info is not None:
            self._warn_deprecated_kwarg("AdapterManager.register", "adapter_info", "info")
            info = adapter_info
        # 缺少必要参数时按原契约报错
        if not isinstance(name, str) or not name:
            raise TypeError(i18n.t("core.adapter.name_required"))
        # 方法体沿用语义化变量名
        platform = name
        adapter_class = class_type
        adapter_info = info
        # None / 非类 / 非 BaseAdapter 子类统一在此显式报错：
        # None 直接给出契约 TypeError（若漏到 _is_subclass 会以 AttributeError
        # 形式炸出，违背契约）；非 None 时校验并收窄类型供后续实例化调用
        if adapter_class is None:
            raise TypeError(i18n.t("core.adapter.must_inherit_base"))
        if not self._is_subclass(adapter_class, BaseAdapter):
            raise TypeError(i18n.t("core.adapter.must_inherit_base"))

        # 检查是否已存在该平台的适配器
        if platform in self._adapters:
            logger.warning(i18n.t("core.adapter.platform_exists", platform=platform))

        if adapter_info:
            self._adapter_info[platform] = adapter_info

        # 检查是否已存在相同类的适配器实例
        existing_instance = None
        for existing_adapter in self._adapters.values():
            if existing_adapter.__class__ == adapter_class:
                existing_instance = existing_adapter
                break

        # 如果存在相同类的适配器实例，直接绑定到已注册的实例
        if existing_instance is not None:
            self._adapters[platform] = existing_instance
        else:
            try:
                # 创建适配器实例
                # 检查适配器类 __init__ 方法的参数
                init_signature = inspect.signature(adapter_class.__init__)
                params = [
                    p for p in init_signature.parameters.values() if p.name != "self"
                ]

                sdk_to_use = self.sdk_ref()
                if sdk_to_use is None:
                    from .. import sdk

                    sdk_to_use = sdk

                # 实例化与 EventMixin 注册在平台名的归属上下文内进行
                with owner_scope(platform):
                    if params:
                        instance = adapter_class(sdk_to_use)
                    else:
                        instance = adapter_class()

                    instance._platform = platform

                    # 注册适配器声明的 EventMixin（需先注入 _platform）
                    if hasattr(instance, "_ensure_event_mixin_registered"):
                        try:
                            instance._ensure_event_mixin_registered()
                        except Exception:
                            logger.debug(
                                i18n.t("core.adapter.event_mixin_register_exception", platform=platform),
                                exc_info=True,
                            )

                self._adapters[platform] = instance
            except SystemExit as e:
                logger.error(
                    i18n.t(
                        "core.adapter.systemexit_skipped",
                        platform=platform,
                        code=e.code,
                    )
                )
                return False
            except Exception as e:
                logger.error(
                    i18n.t("core.adapter.create_failed", platform=platform, error=e)
                )
                return False

        # 适配器注册视为新的连接生命周期起点：
        # 重置事件幂等去重缓存（重连重推只存在于单次连接会话内，
        # 新注册 / 重启的适配器不应被上一代连接的去重记忆拦截）
        self._seen_event_ids.clear()
        self._cross_receipts.clear()

        return True

    async def startup(self, platforms: str | list[str] | None = None) -> None:
        """
        启动指定的适配器

        :param platforms: 要启动的平台，可以是单个平台名、平台名列表或None（表示所有平台）
        :raises ValueError: 当平台未注册时抛出

        :example:
        >>> # 启动所有适配器
        >>> await adapter.startup()
        >>> # 启动单个适配器
        >>> await adapter.startup("Platform1")
        >>> # 启动多个适配器
        >>> await adapter.startup(["Platform1", "Platform2"])
        """
        if platforms is None:
            platforms = list(self._adapters.keys())
        if not isinstance(platforms, list):
            platforms = [platforms]
        skipped_platforms = []
        for platform in list(platforms):
            if platform not in self._adapters:
                logger.warning(i18n.t("core.adapter.not_registered", platform=platform))
                platforms.remove(platform)
                skipped_platforms.append(platform)

        logger.info(i18n.t("core.adapter.starting_platforms", platforms=platforms))

        await lifecycle.submit_event(
            "adapter.start",
            msg=i18n.t("core.adapter.start_msg"),
            data={"platforms": platforms},
        )

        scheduled_adapters = set()

        for platform in platforms:
            adapter = self._adapters[platform]

            # 如果该实例已经被启动或已调度，跳过
            if adapter in self._started_instances or adapter in scheduled_adapters:
                continue

            # 加入调度队列
            scheduled_adapters.add(adapter)
            task = asyncio.create_task(self._run_adapter(adapter, platform))
            self._adapter_tasks[platform] = task

    def _refresh_accounts_cache(
        self, adapter: BaseAdapter, platform: str | None = None
    ) -> None:
        """
        {!--< internal-use >!--}
        刷新适配器账户缓存，确保配置变更后 _accounts_data 不过期

        :param adapter: 适配器实例
        :param platform: 平台名称（用于日志上下文）
        """
        if not (
            hasattr(adapter, "AccountConfigClass")
            and adapter.AccountConfigClass is not None
        ):
            return
        try:
            # 向后兼容：先尝试子类覆写的 _load_accounts()
            custom = adapter._load_accounts()
            if custom is not None:
                adapter._accounts_data = custom
            else:
                adapter._accounts_data = adapter.accounts
        except Exception as e:
            logger.trace(
                i18n.t(
                    "core.adapter.account_refresh_failed",
                    platform=platform,
                    error=e,
                )
            )

    async def _run_adapter(self, adapter: BaseAdapter, platform: str) -> None:
        """
        {!--< internal-use >!--}
        运行适配器实例

        :param adapter: 适配器实例
        :param platform: 平台名称
        """

        if not getattr(adapter, "_starting_lock", None):
            cast("Any", adapter)._starting_lock = asyncio.Lock()

        async with cast("Any", adapter)._starting_lock:
            # 再次确认是否已经被启动
            if adapter in self._started_instances:
                logger.info(
                    i18n.t(
                        "core.adapter.already_started",
                        platform=platform,
                        id=id(adapter),
                    )
                )
                return

            # 硬依赖检查：缺失则跳过启动（警告 + skipped-dependency 状态事件）
            missing_deps = self._check_missing_dependencies(adapter, platform)
            if missing_deps:
                logger.warning(
                    i18n.t(
                        "core.adapter.dependencies_missing",
                        platform=platform,
                        deps=", ".join(missing_deps),
                    )
                )
                await lifecycle.submit_event(
                    "adapter.status.change",
                    msg=i18n.t(
                        "core.adapter.state_skipped_dependency",
                        platform=platform,
                        deps=", ".join(missing_deps),
                    ),
                    data={
                        "platform": platform,
                        "status": ADAPTER_STATUS_SKIPPED_DEPENDENCY,
                        "missing": missing_deps,
                    },
                )
                return

            retry_count = 0
            fixed_delay = ADAPTER_RETRY_FIXED_DELAY_SECS
            backoff_intervals = ADAPTER_RETRY_BACKOFF_INTERVALS

            # 提交适配器状态变化事件（starting）
            await lifecycle.submit_event(
                "adapter.status.change",
                msg=i18n.t("core.adapter.state_starting", platform=platform),
                data={
                    "platform": platform,
                    "status": ADAPTER_STATUS_STARTING,
                    "retry_count": retry_count,
                },
            )

            while True:
                try:
                    # 刷新账户缓存，确保 Dashboard 配置变更后 _accounts_data 不过期
                    self._refresh_accounts_cache(adapter, platform)
                    # 注入 owner，使适配器 start() 期间注册的资源（路由/事件处理器/命令）
                    # 自动归属到该平台，从而支持后续按 owner 兜底清理（与模块卸载对齐颗粒度）
                    token = current_owner.set(platform)
                    try:
                        await adapter.start()
                    finally:
                        current_owner.reset(token)
                    self._started_instances.add(adapter)

                    # 自检自愈：start/shutdown 循环可能清空事件总线而
                    # Event 层的 _linked_to_adapter_bus 仍是 True（残留），
                    # 适配器重启后通知类事件将永久失聪。此处主动触发
                    # Event 层自检（内部有幂等保护），不依赖下一条事件才暴露
                    try:
                        from .Event import message as _ev_message
                        from .Event import meta as _ev_meta
                        from .Event import notice as _ev_notice
                        from .Event import request as _ev_request

                        for _handler in (_ev_message.handler, _ev_notice.handler, _ev_request.handler, _ev_meta.handler):
                            _handler.ensure_bus_link()
                    except Exception:
                        pass

                    # 提交适配器状态变化事件（started）
                    await lifecycle.submit_event(
                        "adapter.status.change",
                        msg=i18n.t("core.adapter.state_started", platform=platform),
                        data={"platform": platform, "status": ADAPTER_STATUS_STARTED},
                    )

                    return
                except asyncio.CancelledError:
                    logger.info(
                        i18n.t("core.adapter.task_cancelled", platform=platform)
                    )
                    raise  # 保持取消传播：等待方（shutdown 等）须能区分"已取消"与"自然结束"
                except Exception as e:
                    retry_count += 1
                    logger.error(
                        i18n.t(
                            "core.adapter.start_retry_failed",
                            platform=platform,
                            count=retry_count,
                            error=e,
                        )
                    )

                    # 提交适配器状态变化事件（start_failed）
                    await lifecycle.submit_event(
                        "adapter.status.change",
                        msg=i18n.t(
                            "core.adapter.state_start_failed", platform=platform
                        ),
                        data={
                            "platform": platform,
                            "status": ADAPTER_STATUS_START_FAILED,
                            "retry_count": retry_count,
                            "error": str(e),
                        },
                    )

                    # 停止 + 清理（shutdown 即清理），避免重试时路由冲突
                    await self._stop_adapter(platform)

                    # 计算等待时间
                    if retry_count <= len(backoff_intervals):
                        wait_time = backoff_intervals[retry_count - 1]
                    else:
                        wait_time = fixed_delay

                    logger.info(
                        i18n.t(
                            "core.adapter.retry_wait",
                            minutes=wait_time // 60,
                            platform=platform,
                        )
                    )
                    await asyncio.sleep(wait_time)

    async def shutdown(self, platforms: str | list[str] | None = None) -> None:
        """
        关闭指定的适配器

        :param platforms: 要关闭的平台，可以是单个平台名、平台名列表或None（表示所有平台）
        :raises ValueError: 当平台未注册时抛出

        :example:
        >>> # 关闭所有适配器
        >>> await adapter.shutdown()
        >>> # 关闭单个适配器
        >>> await adapter.shutdown("Platform1")
        >>> # 关闭多个适配器
        >>> await adapter.shutdown(["Platform1", "Platform2"])
        """
        # 设置关闭标志，避免重复提交离线事件
        self._is_being_shutdown = True

        try:
            if platforms is None:
                platforms = list(self._adapters.keys())
            if not isinstance(platforms, list):
                platforms = [platforms]
            for platform in list(platforms):
                if platform not in self._adapters:
                    logger.warning(
                        i18n.t("core.adapter.not_registered", platform=platform)
                    )
                    platforms.remove(platform)

            logger.info(i18n.t("core.adapter.closing_platforms", platforms=platforms))

            # 提交适配器关闭开始事件
            await lifecycle.submit_event(
                "adapter.stop",
                msg=i18n.t("core.adapter.stop_msg"),
                data={"platforms": platforms},
            )


            # 需要收集受影响的 adapter 实例（因为多个平台可能共享同一个实例）
            affected_adapters = set()
            bots_to_offline = []  # [(platform, bot_id), ...]

            # 取消目标平台的后台启动任务
            cancelled_tasks: list[asyncio.Task] = []
            for platform in platforms:
                task = self._adapter_tasks.pop(platform, None)
                if task and not task.done():
                    task.cancel()
                    cancelled_tasks.append(task)
                    logger.trace(
                        i18n.t("core.adapter.task_cancelled_debug", platform=platform)
                    )
            # 等待被取消的启动任务真正退出再继续关闭：_run_adapter 持有
            # _starting_lock 且可能仍在写状态，与 shutdown 并发会交错
            if cancelled_tasks:
                await asyncio.wait(
                    cancelled_tasks, timeout=ADAPTER_START_TASK_JOIN_TIMEOUT_SECS
                )

            for platform in platforms:
                adapter_instance = self._adapters[platform]
                affected_adapters.add(adapter_instance)

                # 收集该平台下需要标记为离线的 Bot
                if platform in self._bots:
                    for bot_id, bot_info in self._bots[platform].items():
                        if bot_info.get("status") != BOT_STATUS_OFFLINE:
                            bots_to_offline.append((platform, bot_id))

            # 对每个受影响的 adapter 实例执行 shutdown（如果尚未关闭）
            for adapter_instance in affected_adapters:
                if adapter_instance in self._started_instances:
                    # 找到该实例对应的平台名（用于事件提交）
                    instance_platforms = [
                        p for p, a in self._adapters.items() if a is adapter_instance
                    ]

                    # 提交适配器状态变化事件（stopping）
                    for p in instance_platforms:
                        if p in platforms:
                            await lifecycle.submit_event(
                                "adapter.status.change",
                                msg=i18n.t("core.adapter.state_stopping", platform=p),
                                data={"platform": p, "status": ADAPTER_STATUS_STOPPING},
                            )

                    try:
                        await await_with_timeout(
                            adapter_instance.shutdown(),
                            timeout=self._shutdown_timeout(),
                        )
                        self._started_instances.remove(adapter_instance)

                        # 提交适配器状态变化事件（stopped）
                        for p in instance_platforms:
                            if p in platforms:
                                await lifecycle.submit_event(
                                    "adapter.status.change",
                                    msg=i18n.t(
                                        "core.adapter.state_stopped", platform=p
                                    ),
                                    data={"platform": p, "status": ADAPTER_STATUS_STOPPED},
                                )
                    except TimeoutError:
                        # shutdown 超时：强杀语义——不再视为已启动，进入停止失败路径
                        self._started_instances.discard(adapter_instance)
                        logger.warning(
                            i18n.t(
                                "core.adapter.shutdown_timeout",
                                platform=", ".join(instance_platforms),
                                timeout=self._shutdown_timeout(),
                            )
                        )
                        for p in instance_platforms:
                            if p in platforms:
                                await lifecycle.submit_event(
                                    "adapter.status.change",
                                    msg=i18n.t(
                                        "core.adapter.state_stop_failed", platform=p
                                    ),
                                    data={
                                        "platform": p,
                                        "status": ADAPTER_STATUS_STOP_FAILED,
                                        "error": "shutdown timeout",
                                    },
                                )
                    except Exception as e:
                        self._started_instances.discard(adapter_instance)
                        logger.error(
                            i18n.t(
                                "core.adapter.stop_failed",
                                id=id(adapter_instance),
                                error=e,
                            )
                        )

                        # 提交适配器状态变化事件（stop_failed）
                        for p in instance_platforms:
                            if p in platforms:
                                await lifecycle.submit_event(
                                    "adapter.status.change",
                                    msg=i18n.t(
                                        "core.adapter.state_stop_failed", platform=p
                                    ),
                                    data={
                                        "platform": p,
                                        "status": ADAPTER_STATUS_STOP_FAILED,
                                        "error": str(e),
                                    },
                                )

            # 清理被关闭平台注册的资源（路由 + 命令 + 事件处理器 + 后台任务），与模块卸载对齐颗粒度。
            # 同时覆盖"以平台名为 owner、用细颗粒度命名空间（如 onebot11_default）注册"的资源。
            for platform in platforms:
                await self._cleanup_adapter_resources(platform)

            # 将相关 Bot 标记为离线
            for platform, bot_id in bots_to_offline:
                if platform in self._bots and bot_id in self._bots[platform]:
                    self._bots[platform][bot_id]["status"] = BOT_STATUS_OFFLINE
                    await lifecycle.submit_event(
                        "adapter.bot.offline",
                        msg=i18n.t(
                            "core.adapter.bot_offline", platform=platform, bot_id=bot_id
                        ),
                        data={
                            "platform": platform,
                            "bot_id": bot_id,
                            "status": BOT_STATUS_OFFLINE,
                        },
                    )

            # 仅在关闭全部适配器时清理事件处理器，避免部分关闭影响其他适配器
            all_platforms = set(self._adapters.keys())
            if set(platforms) >= all_platforms:
                # 等待或取消所有在途的事件处理器 Task
                await self._drain_pending_handler_tasks()
                self._onebot_handlers.clear()
                self._raw_handlers.clear()
                self._onebot_middlewares.clear()
                self._onebot_middleware_owners.clear()

            # 提交适配器关闭完成事件
            await lifecycle.submit_event(
                "adapter.stopped",
                msg=i18n.t("core.adapter.shutdown_complete"),
                data={"platforms": platforms},
            )
        finally:
            # 清除关闭标志
            self._is_being_shutdown = False

    async def _stop_adapter(self, platform: str) -> None:
        """
        {!--< internal-use >!--}
        停止单个平台适配器——shutdown 即清理。

        将"停止适配器"与"回收其注册的资源"绑定在一次调用里：调用适配器自身的
        ``shutdown()`` 后立即清理该平台的路由/事件/命令。restart、启动失败重试等
        场景均经此入口，保证适配器一旦停止、归属资源必被回收，无需调用方再补清理。

        对未注册的平台直接返回；``shutdown()`` 与清理均幂等，半途失败的重试场景
        也能正确回收 start() 期间已注册的资源。``shutdown()`` 带优雅收尾超时
        （``unload_timeout``），卡死时强制进入清理，避免阻塞重启/关闭链路。

        :param platform: 平台名称
        {!--< /internal-use >!--}
        """
        adapter_instance = self._adapters.get(platform)
        if adapter_instance is None:
            return

        # 调用适配器自身 shutdown（未启动/半途失败的重试场景也需清理部分状态）
        try:
            await await_with_timeout(
                adapter_instance.shutdown(),
                timeout=self._shutdown_timeout(),
            )
        except TimeoutError:
            logger.warning(
                i18n.t(
                    "core.adapter.shutdown_timeout",
                    platform=platform,
                    timeout=self._shutdown_timeout(),
                )
            )
        except Exception as e:
            logger.error(
                i18n.t("core.adapter.stop_adapter_failed", platform=platform, error=e)
            )
        self._started_instances.discard(adapter_instance)

        # 回收该平台运行期间注册的路由/事件/命令与后台任务（幂等）
        await self._cleanup_adapter_resources(platform)

    async def _drain_pending_handler_tasks(
        self, timeout: float = DEFAULT_HANDLER_DRAIN_TIMEOUT_SECS
    ) -> None:
        """
        {!--< internal-use >!--}
        等待或取消所有在途的事件处理器 Task

        :param timeout: 等待 Task 退出的最长时间（秒）
        """
        pending = list(self._pending_handler_tasks)
        if not pending:
            return
        # 取消所有未完成的 Task
        for task in pending:
            if not task.done():
                task.cancel()
        # 等待它们退出（带超时）：到点即返回，不随吞掉取消的 Task 一直阻塞
        done, still_running = await asyncio.wait(pending, timeout=timeout)
        for task in done:
            if not task.cancelled():
                task.exception()
        if still_running:
            logger.trace(
                i18n.t(
                    "core.adapter.handler_drain_timeout",
                    count=len(still_running),
                    timeout=timeout,
                )
            )
        self._pending_handler_tasks.clear()

    async def _cleanup_adapter_resources(self, platform: str) -> None:
        """
        {!--< internal-use >!--}
        适配器资源兜底清理（与模块卸载对齐颗粒度，复用 ownership 统一回收门面）。

        两段式：
        1) 运行时资源——取消该平台名下后台任务、关闭该平台全部连接、触发外部
           归属清理钩子（on_cleanup）；任务/连接类运行时资源不属于注册表回收
           范畴，须先行处理。
        2) 注册类资源统一交 ownership 门面回收（路由/命令/四类事件处理器/
           自有事件处理器与中间件/自定义会话类型/事件覆写/作用域覆写/主人
           身份源/生命周期钩子/日志订阅/对话恢复工厂/owner 同名 i18n 域，
           单步失败不阻断）——与模块卸载路径同一条管线。

        平台特有补清：平台维度交互会话取消、平台事件方法注入（以平台名为键）、
        i18n 翻译域（domain 为适配器配置键，可能与平台名不同）。

        同时覆盖两种路由注册方式：
        - 直接以平台名为命名空间注册的路由（unregister_all_by_namespace）
        - 适配器以平台名为 owner、用细颗粒度命名空间（如 onebot11_default）注册的路由
          （unregister_all_by_owner，依赖 start() 期间注入的 current_owner）

        :param platform: 平台名称
        {!--< /internal-use >!--}
        """
        # ---- 1) 运行时资源（任务 → 连接 → 外部清理钩子）----
        # 平台关闭时先结算该平台的聚合并唤醒等待方，再取消归属任务
        try:
            from .Event.aggregation import aggregation

            aggregation.cancel_by_platform(platform)
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.aggregation_clean_failed", platform=platform, error=e)
            )

        # 兜底取消该平台名下的后台任务（任务可能持有适配器实例引用）
        try:
            from ..runtime.tasks import cancel_owner_tasks

            cancelled = await cancel_owner_tasks(platform)
            if cancelled > 0:
                logger.warning(
                    i18n.t(
                        "core.adapter.tasks_cancelled",
                        platform=platform,
                        count=cancelled,
                    )
                )
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.tasks_cancel_failed", platform=platform, error=e)
            )

        # 兜底关闭该平台名下的全部连接（出站 WS 与以平台名为命名空间的
        # 服务端 WS/SSE）：连接是框架登记的一等资源，适配器停止后不得残留
        try:
            from .connections import connections

            closed_conns = await connections.close_owner(platform)
            if closed_conns > 0:
                logger.debug(
                    i18n.t(
                        "core.adapter.connections_closed",
                        platform=platform,
                        count=closed_conns,
                    )
                )
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.connections_close_failed", platform=platform, error=e)
            )

        # 触发以平台名为 owner 登记的外部归属清理钩子（on_cleanup）
        try:
            from ..runtime.owner_cleanup import run_owner_cleanups

            cleaned_hooks = await run_owner_cleanups(platform)
            if cleaned_hooks > 0:
                logger.trace(
                    i18n.t(
                        "core.cleanup.executed",
                        owner=platform,
                        count=cleaned_hooks,
                    )
                )
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.cleanup_hooks_failed", platform=platform, error=e)
            )

        # 释放以平台名为 owner 经 track() 登记的外部资源
        try:
            released_tracked = await release_owner_tracked(platform)
            if released_tracked > 0:
                logger.debug(
                    i18n.t(
                        "core.adapter.tracked_released",
                        platform=platform,
                        count=released_tracked,
                    )
                )
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.tracked_release_failed", platform=platform, error=e)
            )

        # ---- 2) 注册类资源：统一交 ownership 门面回收（与模块卸载同一条管线）----
        try:
            from .ownership import ownership

            try:
                await ownership.reclaim_nested(platform)
            except Exception as e:
                logger.warning(
                    i18n.t(
                        "core.ownership.reclaim_step_failed",
                        step="nested",
                        error=e,
                    )
                )
            reclaimed = ownership.reclaim_sync(platform)
            if reclaimed:
                logger.trace(
                    i18n.t(
                        "core.adapter.ownership_reclaimed",
                        platform=platform,
                        detail=reclaimed,
                    )
                )
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.ownership_reclaim_failed", platform=platform, error=e)
            )

        # 自有事件处理器与中间件是管理器实例状态，必须自清——门面内部经单例
        # 回引（from .adapter import adapter），覆盖不了独立实例（如测试/多实例）
        try:
            handler_removed = self.unregister_handlers_by_owner(platform)
            if handler_removed > 0:
                logger.trace(
                    i18n.t(
                        "core.adapter.own_handlers_cleaned",
                        platform=platform,
                        count=handler_removed,
                    )
                )
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.handlers_clean_failed", platform=platform, error=e)
            )

        # ---- 3) 平台特有补清 ----
        # 平台维度的交互会话（等待方立即收到取消而非干等超时；owner 维度已由门面回收）
        try:
            from .Event.interaction import interaction

            interaction.cancel_by_platform(platform)
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.interaction_clean_failed", platform=platform, error=e)
            )
        # 平台事件方法注入以平台名为键（与门面的 owner 维度回收互补）
        try:
            from .Event.wrapper import unregister_platform_event_methods

            methods_removed = unregister_platform_event_methods(platform)
            if methods_removed > 0:
                logger.trace(
                    i18n.t(
                        "core.adapter.session_ext_cleaned",
                        platform=platform,
                        types=0,
                        methods=methods_removed,
                    )
                )
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.session_ext_clean_failed", platform=platform, error=e)
            )

        # i18n 翻译域（domain 为适配器配置键，可能与平台名不同；owner 同名域已由门面回收）
        try:
            adapter_instance = self._adapters.get(platform)
            if adapter_instance is not None and hasattr(adapter_instance, "_get_config_key"):
                i18n.unregister_domain(adapter_instance._get_config_key())
                logger.trace(
                    i18n.t("core.adapter.i18n_domain_cleaned", platform=platform)
                )
        except Exception as e:
            logger.trace(
                i18n.t("core.adapter.session_ext_clean_failed", platform=platform, error=e)
            )

    async def restart(self, platform: str) -> bool:
        """
        重启指定平台适配器（shutdown + 资源兜底清理 + start）

        框架自动处理该平台在运行期间注册的路由/事件/命令清理（与模块卸载对齐颗粒度），
        并在重启时注入 owner，使新注册的资源可被后续按 owner 清理。
        第三方模块（如 Dashboard）的热重载应调用本方法，而非直接操作适配器实例。

        :param platform: 平台名称
        :return: 是否实际执行了重启（平台存在且原本在运行时为 True）

        :example:
        >>> await sdk.adapter.restart("OneBot11")
        """
        adapter_instance = self._adapters.get(platform)
        if adapter_instance is None:
            logger.warning(i18n.t("core.adapter.cannot_restart", platform=platform))
            return False
        if adapter_instance not in self._started_instances:
            logger.info(i18n.t("core.adapter.not_running_skip", platform=platform))
            return False

        # 1) 停止适配器（shutdown 即清理：路由/事件/命令随之回收）
        await lifecycle.submit_event(
            "adapter.status.change",
            msg=i18n.t("core.adapter.state_stopping", platform=platform),
            data={"platform": platform, "status": ADAPTER_STATUS_STOPPING},
        )
        await self._stop_adapter(platform)

        # 2) 重新启动，注入 owner 使 start() 期间注册的资源归属该平台
        return await self._start_platform(platform)

    async def _start_platform(self, platform: str) -> bool:
        """
        {!--< internal-use >!--}
        启动单个已注册平台（restart / enable 共用）

        以平台名为 owner 上下文调用 ``start()``，刷新账户缓存使 Dashboard 的
        配置变更即时生效；启动失败回滚为停止态（清理本次注册的资源）。
        桥接处理器随启动自检重挂（总线被清空后的自愈）。

        :param platform: 平台名称
        :return: 是否启动成功
        """
        adapter_instance = self._adapters.get(platform)
        if adapter_instance is None:
            return False
        if adapter_instance in self._started_instances:
            return True

        await lifecycle.submit_event(
            "adapter.status.change",
            msg=i18n.t("core.adapter.state_starting", platform=platform),
            data={"platform": platform, "status": ADAPTER_STATUS_STARTING},
        )
        token = current_owner.set(platform)
        try:
            # 刷新账户缓存，确保 Dashboard 配置变更后 _accounts_data 不过期
            self._refresh_accounts_cache(adapter_instance, platform)
            await adapter_instance.start()
        except Exception as e:
            logger.error(
                i18n.t("core.adapter.restart_start_failed", platform=platform, error=e))
            # 启动失败：回滚（停止 + 清理本次注册的资源），避免下次冲突
            await self._stop_adapter(platform)
            return False
        finally:
            current_owner.reset(token)
        self._started_instances.add(adapter_instance)

        # 自检自愈（restart / enable 路径）：沿主启动路径重挂事件总线
        try:
            from .Event import message as _ev_message
            from .Event import meta as _ev_meta
            from .Event import notice as _ev_notice
            from .Event import request as _ev_request

            for _handler in (_ev_message.handler, _ev_notice.handler, _ev_request.handler, _ev_meta.handler):
                _handler.ensure_bus_link()
        except Exception:
            pass

        await lifecycle.submit_event(
            "adapter.status.change",
            msg=i18n.t("core.adapter.state_started", platform=platform),
            data={"platform": platform, "status": ADAPTER_STATUS_STARTED},
        )
        return True

    def _schedule_runtime_change(self, coro: Any, *, platform: str, action: str) -> None:
        """
        {!--< internal-use >!--}
        把 enable / disable 的运行时启停调度到事件循环（同步入口内联调用）

        同步的 ``enable()`` / ``disable()`` 写入配置后，运行态变更（启动 /
        停止实例）经 ``spawn_background`` 异步执行；无事件循环时跳过（配置
        已写入，下次启动按配置生效）。

        :param coro: 运行时变更协程
        :param platform: 平台名称
        :param action: 动作名（start / stop，日志用）
        """
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            # 无运行中的事件循环时关闭未执行的协程对象
            coro.close()
            return
        try:
            with owner_scope(platform):
                spawn_background(coro)
        except Exception as e:
            coro.close()
            logger.warning(
                i18n.t("core.adapter.runtime_change_failed", platform=platform, action=action, error=e)
            )

    async def reload(self, name: str, *, full: bool = True) -> bool:
        """
        热重载指定平台适配器（代码级：卸载 → 清缓存重导 → 重新注册并拉起）

        经适配器加载器完整执行 语法预检 → 卸载（shutdown 即清理 + 注销）→
        清理 ``sys.modules`` 子树与 ``__pycache__`` 字节码 → 重新发现/导入 →
        重新注册 → 原运行态则重新拉起 流程；任一步失败自动回滚旧注册状态
        （尽力而为语义：断连 / bot offline 等 unload 副作用不可撤销，日志会
        明确提示旧实例处于已收尾状态）。依赖本适配器的其它适配器不会被
        级联重载（仅告警）。代码已换新而启动暂时失败时不算重载失败——
        异步重试链接管（状态经 ``adapter.status.change`` 播报）。

        :param name: 平台名称
        :param full: 保留参数位（当前两种来源均执行全量清理，与模块语义对齐）
        :return: 是否重载成功（适配器被移除视为成功）

        :example:
        >>> await sdk.adapter.reload("aiocqhttp")
        """
        from .constants import EVENT_ADAPTER_RELOAD
        from .lifecycle import lifecycle

        loader = getattr(self.sdk_ref(), "_adapter_loader", None) if self.sdk_ref() else None
        if loader is None:
            logger.warning(i18n.t("core.sdk.hot_reload.no_loader"))
            return False
        from ..runtime.reload_ops import run_reload_exclusive

        started = time.monotonic()
        success = await run_reload_exclusive(
            lambda: loader.reload_adapter(name, self, self.sdk_ref(), full=full)
        )
        payload: dict[str, Any] = {
            "adapter_name": name,
            "success": success,
            "full": full,
            "duration_ms": int((time.monotonic() - started) * 1000),
        }
        # 加载器回填的重载明细（身份是否变化 / 版本迁移 / 原运行态），透传给事件载荷
        details = getattr(loader, "_last_adapter_reload_details", None)
        if isinstance(details, dict):
            for key in (
                "identity_changed",
                "version_old",
                "version_new",
                "was_started",
                "source",
            ):
                if key in details:
                    payload[key] = details[key]
        await lifecycle.emit(EVENT_ADAPTER_RELOAD, payload)
        return success

    async def unload(self, platform: str) -> bool:
        """
        卸载并注销单个平台适配器

        与 ``shutdown()``（仅停止）不同，``unload()`` 在停止并清理资源后，
        额外从管理器注销该平台（释放适配器实例与类引用），用于动态移除适配器
        并回收其内存占用。若同一实例还注册了其它平台，实例会保留（仅注销该平台）。

        卸载与热重载共用全局互斥：与进行中的 ``reload_adapter`` / restart
        串行（消除外部卸载与适配器重载交叉导致的双重 shutdown）；等待上限
        ``UNLOAD_LOCK_WAIT_TIMEOUT_SECS`` 秒，超时降级直接执行并留痕。

        :param platform: 平台名称
        :return: 是否卸载成功

        :example:
        >>> await adapter.unload("MyPlatform")
        """
        # 纳入热重载互斥（重载管线内部同任务调用经重入直通零开销）；
        # 不可跳过的入口——限时等待，超时降级直接执行
        from ..runtime.reload_ops import run_reload_exclusive_bounded

        return await run_reload_exclusive_bounded(
            lambda: self._unload_locked(platform),
            timeout=UNLOAD_LOCK_WAIT_TIMEOUT_SECS,
            warn_log_key="core.adapter.unload_lock_timeout",
            log_params={"name": platform, "timeout": UNLOAD_LOCK_WAIT_TIMEOUT_SECS},
        )

    async def _unload_locked(self, platform: str) -> bool:
        """
        {!--< internal-use >!--}
        unload 的实现体（调用方已持有热重载互斥锁，或已限时降级）

        :param platform: 平台名称
        :return: 是否卸载成功
        """
        if platform not in self._adapters:
            logger.warning(i18n.t("core.adapter.not_registered", platform=platform))
            return False

        # 停止 + 资源清理（路由/事件/任务/bot offline），复用 shutdown 语义
        await self.shutdown(platform)

        # 注销：释放实例与类引用（_adapter_info 持有 adapter_class）
        self._adapters.pop(platform, None)
        self._adapter_info.pop(platform, None)
        self._bots.pop(platform, None)
        self._adapter_tasks.pop(platform, None)

        logger.info(i18n.t("core.adapter.unloaded", platform=platform))
        return True

    def clear(self) -> None:
        """
        清除所有适配器实例和信息

        {!--< internal-use >!--}
        此方法用于反初始化时完全重置适配器管理器状态
        {!--< /internal-use >!--}
        """
        from .router import router

        # 清理所有适配器的路由
        for platform in list(self._adapters.keys()):
            result = router.unregister_all_by_namespace(platform)
            if result["http_count"] > 0 or result["websocket_count"] > 0:
                logger.trace(
                    i18n.t(
                        "core.adapter.clear_routes_result",
                        platform=platform,
                        http=result["http_count"],
                        ws=result["websocket_count"],
                    )
                )

        # 清除所有适配器实例
        self._adapters.clear()

        # 清除适配器信息
        self._adapter_info.clear()

        # 清除所有处理器
        self._onebot_handlers.clear()
        self._raw_handlers.clear()
        self._onebot_middlewares.clear()
        self._onebot_middleware_owners.clear()

        # 清除已启动实例追踪
        self._started_instances.clear()

        # 取消并清除所有后台任务
        for task in self._adapter_tasks.values():
            if not task.done():
                task.cancel()
        self._adapter_tasks.clear()

        # 清除在途事件处理器 Task 引用（不等待，在 shutdown 中已处理）
        self._pending_handler_tasks.clear()

        # 重置并发信号量
        self._handler_semaphore = None
        self._handler_max_concurrency = 0

        # 清除Bot状态
        self._bots.clear()

        logger.trace(i18n.t("core.adapter.cleared"))

    # ==================== 适配器配置管理 ====================

    def _config_register(self, platform: str, enabled: bool = DEFAULT_ADAPTER_ENABLED) -> bool:
        """
        注册新平台适配器（仅当平台不存在时注册）

        :param platform: 平台名称
        :param enabled: [bool] 是否启用适配器 (默认: DEFAULT_ADAPTER_ENABLED)
        :return: [bool] 操作是否成功
        """
        existing = config.getConfig(quote_config_path(CONFIG_KEY_ADAPTER_STATUS, platform))
        if existing is not None:
            return True

        config.setConfig(quote_config_path(CONFIG_KEY_ADAPTER_STATUS, platform), enabled)
        status = (
            i18n.t("core.adapter.status_enabled")
            if enabled
            else i18n.t("core.adapter.status_disabled")
        )
        logger.trace(
            i18n.t("core.adapter.registered_status", platform=platform, status=status)
        )
        return True

    def exists(self, name: str | None = None, *, platform: str | None = None) -> bool:
        """
        检查平台是否已注册

        :param name: 平台名称
        :param platform: [已弃用] 兼容旧关键字参数，等同 name
        :return: 平台是否已注册（即 adapter.register() 已被调用）
        """
        if platform is not None:
            self._warn_deprecated_kwarg("AdapterManager.exists", "platform", "name")
            name = platform
        if name is None:
            return False
        platform = name
        return platform in self._adapters

    def is_enabled(
        self, name: str | None = None, *, platform: str | None = None
    ) -> bool:
        """
        检查平台适配器是否启用

        :param name: 平台名称
        :param platform: [已弃用] 兼容旧关键字参数，等同 name
        :return: 平台适配器是否启用

        {!--< tips >!--}
        适配器启用条件：
        1. 适配器在配置文件中（ErisPulse.adapters.status.{platform} 存在）
        2. 配置值为启用状态

        如果适配器未在配置中，默认启用并自动写入配置
        {!--< /tips >!--}
        """
        if platform is not None:
            self._warn_deprecated_kwarg("AdapterManager.is_enabled", "platform", "name")
            name = platform
        if name is None:
            return False
        platform = name
        from .config import parse_bool_config

        status = config.getConfig(quote_config_path(CONFIG_KEY_ADAPTER_STATUS, platform))

        # 适配器未在配置中，默认启用并写入配置
        if status is None:
            config.setConfig(quote_config_path(CONFIG_KEY_ADAPTER_STATUS, platform), True)
            return True

        return parse_bool_config(status)

    def enable(self, name: str | None = None, *, platform: str | None = None) -> bool:
        """
        启用平台适配器

        写入启用状态并立即启动已注册的运行实例（异步执行；无事件循环时仅写
        配置，下次启动按配置生效）。

        :param name: 平台名称
        :param platform: [已弃用] 兼容旧关键字参数，等同 name
        :return: [bool] 操作是否成功
        """
        if platform is not None:
            self._warn_deprecated_kwarg("AdapterManager.enable", "platform", "name")
            name = platform
        if name is None:
            return False
        platform = name
        # 启用平台时自动在配置中注册
        if platform not in self._adapters:
            logger.error(i18n.t("core.adapter.platform_not_exist", platform=platform))
            return False

        config.setConfig(
            quote_config_path(CONFIG_KEY_ADAPTER_STATUS, platform), True, immediate=True
        )
        # 运行态同步：已注册且未运行的平台立即启动；无事件循环时仅写配置
        self._schedule_runtime_change(
            self._start_platform(platform), platform=platform, action="start"
        )
        logger.info(i18n.t("core.adapter.platform_enabled", platform=platform))
        return True

    def disable(
        self, name: str | None = None, *, platform: str | None = None
    ) -> bool:
        """
        禁用平台适配器

        写入启用状态并停止运行中的实例（停止 = shutdown 即清理：路由 / 事件 /
        命令 / 任务随之回收）。停止为异步执行，无事件循环时仅写配置。

        :param name: 平台名称
        :param platform: [已弃用] 兼容旧关键字参数，等同 name
        :return: [bool] 操作是否成功
        """
        if platform is not None:
            self._warn_deprecated_kwarg("AdapterManager.disable", "platform", "name")
            name = platform
        if name is None:
            return False
        platform = name
        # 禁用平台时自动在配置中注册
        if platform not in self._adapters:
            logger.error(i18n.t("core.adapter.platform_not_exist", platform=platform))
            return False

        config.setConfig(
            quote_config_path(CONFIG_KEY_ADAPTER_STATUS, platform), False, immediate=True
        )
        # 运行态同步：运行中的实例随禁用停止
        if self._adapters[platform] in self._started_instances:
            self._schedule_runtime_change(
                self.shutdown(platform), platform=platform, action="stop"
            )
        logger.info(i18n.t("core.adapter.platform_disabled", platform=platform))
        return True

    def unregister(
        self, name: str | None = None, *, platform: str | None = None
    ) -> bool:
        """
        取消注册适配器

        :param name: 平台名称
        :param platform: [已弃用] 兼容旧关键字参数，等同 name
        :return: 是否取消成功

        {!--< internal-use >!--}
        注意: 此方法仅取消注册, 不关闭已启动的适配器
        {!--< /internal-use >!--}
        """
        if platform is not None:
            self._warn_deprecated_kwarg("AdapterManager.unregister", "platform", "name")
            name = platform
        if name is None:
            return False
        platform = name
        if platform not in self._adapters:
            logger.warning(
                i18n.t("core.adapter.platform_unregistered_short", platform=platform)
            )
            return False

        # 移除适配器实例
        self._adapters.pop(platform)

        logger.info(i18n.t("core.adapter.platform_unregistered", platform=platform))
        return True

    def list_registered(self) -> list[str]:
        """
        列出所有已注册的平台

        :return: 平台名称列表
        """
        return list(self._adapters.keys())

    def list_items(self) -> dict[str, bool]:
        """
        列出所有平台适配器状态

        合并配置项与已注册适配器，确保禁用适配器也可见。

        :return: {平台名: 是否启用} 字典
        """
        items = dict(config.getConfig(CONFIG_KEY_ADAPTER_STATUS, {}))
        # 补充已在管理器中注册但配置中不存在的适配器
        for platform in self._adapters:
            if platform not in items:
                items[platform] = self.is_enabled(platform)
        return items

    # 兼容性方法 - 保持向后兼容
    def list_adapters(self) -> dict[str, bool]:
        """
        兼容性方法 - 保持向后兼容

        :return: {平台名: 是否启用} 字典

        {!--< deprecated >!--} 此方法已弃用，请使用 list_items() 代替
        """
        warnings.warn(
            i18n.t("core.adapter.list_adapters_deprecated"),
            DeprecationWarning,
            stacklevel=2,
        )
        return self.list_items()

    # ==================== 事件处理与消息发送 ====================

    def on(
        self,
        event_type: str = "*",
        *,
        raw: bool = False,
        platform: str | None = None,
        scope_exempt: bool = False,
        detail_type: str | None = None,
        pattern: str | None = None,
        regex: str | None = None,
    ) -> Callable[[Callable], Callable]:
        """
        OneBot12协议事件监听装饰器

        :param event_type: OneBot12事件类型
        :param raw: 是否监听原生事件
        :param platform: 指定平台，None表示监听所有平台
        :param scope_exempt: 是否豁免模块作用域过滤（框架级总线处理器专用）。
                             为 True 时不参与作用域判断，始终分发。
        :param detail_type: 指定事件细分类型（如 ``"group"`` / ``"private"``），
                            None 表示不限制；支持 glob / ``re:`` 模式
        :param pattern: 消息文本 glob 通配符（仅对消息类事件生效），
                        不匹配的消息不触发；None 表示不限制
        :param regex: 消息文本正则源码（仅对消息类事件生效，与 pattern 同时给定时
                      须都命中）；None 表示不限制
        :return: 装饰器函数

        :example:
        >>> # 监听OneBot12标准事件（所有平台）
        >>> @sdk.adapter.on("message")
        >>> async def handle_message(data):
        >>>     print(f"收到OneBot12消息: {data}")
        >>>
        >>> # 监听特定平台的OneBot12标准事件
        >>> @sdk.adapter.on("message", platform="onebot11")
        >>> async def handle_onebot11_message(data):
        >>>     print(f"收到OneBot11标准消息: {data}")
        >>>
        >>> # 监听平台原生事件
        >>> @sdk.adapter.on("message", raw=True, platform="onebot11")
        >>> async def handle_raw_message(data):
        >>>     print(f"收到OneBot11原生事件: {data}")
        >>>
        >>> # 只监听群消息
        >>> @sdk.adapter.on("message", detail_type="group")
        >>> async def handle_group_message(data):
        >>>     print(f"收到群消息: {data}")
        >>>
        >>> # 只监听以 "签到" 开头的消息（文本匹配）
        >>> @sdk.adapter.on("message", pattern="签到*")
        >>> async def handle_signin(data):
        >>>     print(f"收到签到消息: {data}")
        """

        def decorator(func: Callable) -> Callable:
            @functools.wraps(func)
            async def wrapper(*args, **kwargs):
                return await func(*args, **kwargs)

            # 创建带元信息的处理器包装器（记录 owner 供模块作用域过滤）；
            # 匹配闭包在注册时一次性预编译，分发热路径直接复用（见 _is_handler_match）
            handler_wrapper = {
                "func": wrapper,
                "platform": platform,
                "owner": registration_owner(),
                "scope_exempt": scope_exempt,
                "detail_type": detail_type,
                "pattern": pattern,
                "regex": regex,
                "_detail_matcher": compile_entry_matcher(str(detail_type)) if detail_type else None,
                "_text_cond": compile_text_matcher(pattern, regex) if (pattern or regex) else None,
            }

            if raw:
                self._raw_handlers[event_type].append(handler_wrapper)
            else:
                self._onebot_handlers[event_type].append(handler_wrapper)
            return wrapper

        return decorator

    def middleware(self, func: Callable) -> Callable:
        """
        添加OneBot12中间件处理器

        注册期间若处于模块加载上下文（current_owner 已设置），自动记录归属，
        模块卸载时随处理器一并移除。

        中间件在事件分发前顺序执行，返回契约：

        - 返回 ``dict``：改写事件载荷（后续处理器收到改写后的事件）
        - 返回 ``None``：放行，载荷不变（输出 WARNING 提示——建议显式 ``return data``）
        - 返回 ``False``：**显式否决**——事件被丢弃，不进入任何处理器、
          无任何出站副作用；否决时输出 TRACE 日志并触发
          ``adapter.event.blocked`` 生命周期钩子（携带中间件名与完整事件）

        :param func: 中间件函数
        :return: 中间件函数

        :example:
        >>> @sdk.adapter.middleware
        >>> async def onebot_middleware(data):
        >>>     if _is_banned(data):
        >>>         return False  # 否决：事件被丢弃（防火墙 / 限流场景）
        >>>     data["rate_marked"] = True
        >>>     return data
        """
        self._onebot_middlewares.append(func)
        owner = registration_owner()
        if owner is not None:
            self._onebot_middleware_owners[id(func)] = owner
        return func

    def unregister_handlers_by_owner(self, owner: str) -> int:
        """
        移除指定归属者注册的全部事件处理器与中间件

        覆盖三类资源（均在注册期间记录了 owner）：
        - ``adapter.on()`` 注册的 OneBot12 / 原生事件处理器
        - ``adapter.middleware`` 注册的中间件
        - 适配器在 start() 期间以平台名为 owner 注册的处理器

        供模块卸载时移除该模块的处理器（避免卸载后仍被分发触发），
        以及适配器关闭 / 重启时清理旧实例自有的处理器。

        :param owner: 归属者（模块名或适配器平台名）
        :return: int 移除的处理器与中间件总数
        """
        removed = 0

        for event_type in list(self._onebot_handlers.keys()):
            handlers = self._onebot_handlers[event_type]
            kept = [h for h in handlers if h.get("owner") != owner]
            removed += len(handlers) - len(kept)
            if kept:
                self._onebot_handlers[event_type] = kept
            else:
                self._onebot_handlers.pop(event_type, None)

        for event_type in list(self._raw_handlers.keys()):
            handlers = self._raw_handlers[event_type]
            kept = [h for h in handlers if h.get("owner") != owner]
            removed += len(handlers) - len(kept)
            if kept:
                self._raw_handlers[event_type] = kept
            else:
                self._raw_handlers.pop(event_type, None)

        kept_middlewares = [
            f
            for f in self._onebot_middlewares
            if self._onebot_middleware_owners.get(id(f)) != owner
        ]
        removed += len(self._onebot_middlewares) - len(kept_middlewares)
        self._onebot_middlewares = kept_middlewares
        for func_id, func_owner in list(self._onebot_middleware_owners.items()):
            if func_owner == owner:
                self._onebot_middleware_owners.pop(func_id, None)

        return removed

    async def emit(self, data: Any) -> None:
        """
        提交OneBot12协议事件到指定平台

        每个事件处理器（handler）都在独立的 asyncio.Task 中执行，
        单个处理器阻塞不会影响框架的事件分发和其他处理器运行。

        :param data: 符合OneBot12标准的事件数据

        :example:
        >>> await sdk.adapter.emit({
        >>>     "id": "123",
        >>>     "time": 1620000000,
        >>>     "type": "message",
        >>>     "detail_type": "private",
        >>>     "message": [{"type": "text", "data": {"text": "Hello"}}],
        >>>     "platform": "myplatform",
        >>>     "myplatform_raw": {...平台原生事件数据...},
        >>>     "myplatform_raw_type": "text_message"
        >>> })
        """
        platform = data.get("platform", "unknown")
        event_type = data.get("type", "unknown")
        detail_type = data.get("detail_type", "")

        # 运行指标（/health 与 /metrics 数据源）：接收总量与按类型计数
        metrics.inc("events.received_total")
        metrics.inc(f"events.type.{event_type}")
        platform_raw = data.get(f"{platform}_raw", {})
        raw_event_type = data.get(f"{platform}_raw_type")

        # 链路追踪（trace-id）：复用事件自带的 id（converter 已生成），缺失则补生成；
        # 写入 ContextVar 后随事件分发复制到各 handler Task 的上下文，
        # 出站发送与 lifecycle 钩子数据据此串联同一条消息的全链路
        trace_id = str(data.get("id") or uuid.uuid4())
        data.setdefault("id", trace_id)

        # 事件幂等去重：平台 websocket 重连重推（同 event id）只分发一次
        if self._is_duplicate_event(trace_id, platform, data):
            logger.trace(
                i18n.t("core.adapter.event_duplicated", event_id=trace_id, platform=platform)
            )
            return

        # 跨账户重复受理关联（策略 mark/drop 时生效；drop 在分发入口丢弃）
        if self._cross_receipt_check(data, platform, trace_id):
            return

        # 触发账户注入调用上下文：处理链内的 Send / Api 链路未显式指定
        # 账户时据此兜底绑定（出站账户口径 self.account_id or self.user_id，
        # 动态账户的代位账户名同样命中；入站判定口径见 scope.bot_id_from_event）
        from .scope import scope as _scope

        _account_token = current_event_account.set(_scope.account_id_from_event(data))
        _trace_token = current_trace_id.set(trace_id)
        try:
            await self._emit_dispatch(
                data,
                platform,
                event_type,
                detail_type,
                platform_raw,
                raw_event_type,
                trace_id,
            )
        finally:
            current_trace_id.reset(_trace_token)
            current_event_account.reset(_account_token)

    def _dedupe_enabled(self) -> bool:
        """
        {!--< internal-use >!--}
        读取事件去重开关（``ErisPulse.framework.event_dedupe``，默认开启）

        测试环境普遍使用固定 id 的合成事件且同一用例内连续多次 emit，
        可通过配置或直接置 ``adapter._event_dedupe_enabled = False`` 关闭。

        :return: 是否启用幂等去重
        """
        if self._event_dedupe_enabled is None:
            try:
                from .config import parse_bool_config

                self._event_dedupe_enabled = parse_bool_config(
                    config.getConfig(
                        "ErisPulse.framework.event_dedupe", DEFAULT_EVENT_DEDUPE_ENABLED
                    )
                )
            except Exception:
                self._event_dedupe_enabled = True
        return self._event_dedupe_enabled

    def _is_duplicate_event(self, event_id: str, platform: str, event: Any = None) -> bool:
        """
        {!--< internal-use >!--}
        事件幂等去重判定（LRU 记录已分发的 (platform, self_id, event_id) 及其登记时间）

        平台 websocket 重连后重推同一事件（相同 ``event["id"]``）时只分发一次；
        键带平台与 Bot 维度——适配器可透传平台原生数值 id，不同平台 / 同平台
        多账户间 id 碰撞时不互吞。容量上限 ``DEFAULT_EVENT_DEDUPE_CAPACITY``，
        超出后淘汰最早记录；记录自登记起超过 ``DEFAULT_EVENT_DEDUPE_TTL_SECS``
        视为过期，同 id 事件重新分发。

        :param event_id: 事件 id
        :param platform: 平台名
        :param event: 事件数据（取 ``self.user_id`` / ``self.account_id`` 作 Bot 维度）
        :return: 是否为重复事件（True 时调用方应丢弃）
        """
        if not self._dedupe_enabled():
            return False
        seen = self._seen_event_ids
        self_id = ""
        if isinstance(event, dict):
            self_info = event.get("self")
            if isinstance(self_info, dict):
                self_id = str(self_info.get("user_id") or self_info.get("account_id") or "")
        key = (platform, self_id, event_id)
        now = time.monotonic()
        if key in seen:
            if now - seen[key] <= DEFAULT_EVENT_DEDUPE_TTL_SECS:
                seen.move_to_end(key)
                return True
            # 记录已过期：同 id 事件重新分发（刷新登记时间）
            seen.move_to_end(key)
            seen[key] = now
            return False
        seen[key] = now
        if len(seen) > DEFAULT_EVENT_DEDUPE_CAPACITY:
            seen.popitem(last=False)
        return False

    def _cross_receipt_active_policy(self) -> str:
        """
        {!--< internal-use >!--}
        读取跨账户重复受理策略（``ErisPulse.framework.cross_account_policy``）

        :return: "off" / "mark" / "drop"（非法值按 "off" 处理）
        """
        if self._cross_receipt_policy is None:
            try:
                policy = str(
                    config.getConfig(
                        "ErisPulse.framework.cross_account_policy",
                        DEFAULT_CROSS_RECEIPT_POLICY,
                    )
                ).strip().lower()
                self._cross_receipt_policy = (
                    policy if policy in ("off", "mark", "drop") else "off"
                )
            except Exception:
                self._cross_receipt_policy = "off"
        return self._cross_receipt_policy

    @staticmethod
    def _mention_exempt(data: dict[str, Any]) -> bool:
        """
        {!--< internal-use >!--}
        at 点名优待判定：mention 目标命中本账户身份（user_id / account_id 双口径）

        被 @ 的账户不参与跨账户去重（内容级关联与会话绑定均豁免）——
        点名驱动的模块必须收到自己被 @ 的事件。

        :param data: 事件数据
        :return: 是否命中本账户的 at 点名（True 时调用方应放行）
        """
        from .scope import scope as _scope

        self_info = data.get("self")
        if not isinstance(self_info, dict):
            return False
        self_id = str(self_info.get("user_id") or "")
        account_id = str(self_info.get("account_id") or "")
        self_identifiers = {self_id, account_id} - {""}
        if not self_identifiers:
            return False
        mention_ids = _scope.mention_ids_from_event(data)
        return any(str(target) in self_identifiers for target in mention_ids)

    def _session_bound_account(self, platform: str, data: dict[str, Any]) -> str:
        """
        {!--< internal-use >!--}
        读取会话账户绑定（``ErisPulse.framework.session_accounts``）

        绑定结构 ``{"平台名": {"会话ID": "账户标识"}}``，账户标识为 Bot 用户 ID
        或账户名（归属判定按 ``self.user_id`` / ``self.account_id`` 双口径
        任一命中，见 :meth:`_cross_receipt_check`）。实时读配置（热更新生效）；
        未配置或会话未绑定返回空串。

        :param platform: 平台名
        :param data: 事件数据
        :return: 绑定的账户标识（无绑定为空串）
        """
        try:
            bindings = config.getConfig("ErisPulse.framework.session_accounts", None)
        except Exception:
            return ""
        if not isinstance(bindings, dict) or not bindings:
            return ""
        platform_bindings = bindings.get(platform)
        if not isinstance(platform_bindings, dict):
            return ""
        from .scope import scope as _scope

        session_id = _scope.session_id_from_event(data)
        if not session_id:
            return ""
        # 精确键优先（"group:123"）：并入 detail_type 防同数值异类型会话碰撞
        # （如 user 123 与 group 123）；裸键（"123"）回退兼容既有配置，
        # 语义为匹配该会话 ID 的全部会话类型
        detail_type = str(data.get("detail_type") or "")
        typed = platform_bindings.get(f"{detail_type}:{session_id}")
        if typed is None:
            typed = platform_bindings.get(session_id)
        return str(typed or "")

    def _cross_receipt_check(self, data: dict, platform: str, trace_id: str) -> bool:
        """
        {!--< internal-use >!--}
        跨账户去重判定（会话绑定优先，其次内容级关联）

        ① 会话账户绑定（``ErisPulse.framework.session_accounts``）：命中绑定
        的会话仅归属账户照常分发，其他账户副本直接丢弃（独立于
        ``cross_account_policy`` 生效，配置绑定即视为该会话开启去重）；
        ② 内容级关联（需策略 mark / drop，默认 off 不关联）：同平台 +
        同会话 + 同发送者 + 同 alt_message 在 ``DEFAULT_CROSS_RECEIPT_WINDOW_SECS``
        窗口内再次到达（无论经哪个 self_id）视为同一物理消息的重复受理：
        mark 注入 ``multi_receipt`` 字段后放行，drop 直接丢弃。

        两条路径共同豁免：alt_message 为空（无法安全比对内容）的事件、
        mention 目标命中本账户身份（user_id / account_id）的副本
        （at 点名优待，避免误伤 @ 驱动的多账户模块）。

        :param data: 事件数据
        :param platform: 平台名
        :param trace_id: 事件 id
        :return: 是否应丢弃（True 时调用方应丢弃）
        """
        if data.get("type") != "message":
            return False

        from .scope import scope as _scope

        # ① 会话账户绑定：精确声明会话归属，无内容启发式。
        # 归属判定与 _mention_exempt 同款双口径（user_id / account_id 任一
        # 命中即归属）——动态账户适配器同时填两者，绑定值写哪个口径都命中
        bound_account = self._session_bound_account(platform, data)
        if bound_account:
            self_info = data.get("self")
            current_identifiers = (
                {
                    str(self_info.get("user_id") or ""),
                    str(self_info.get("account_id") or ""),
                }
                - {""}
                if isinstance(self_info, dict)
                else set()
            )
            if bound_account in current_identifiers:
                return False
            current_account = "/".join(sorted(current_identifiers))
            if self._mention_exempt(data):
                logger.trace(
                    i18n.t(
                        "core.adapter.cross_receipt_mention_exempt",
                        platform=platform,
                        event_id=trace_id,
                        self_id=current_account,
                    )
                )
                return False
            logger.trace(
                i18n.t(
                    "core.adapter.session_bound_dropped",
                    platform=platform,
                    event_id=trace_id,
                    self_id=current_account,
                    bound_account=bound_account,
                )
            )
            return True

        # ② 内容级关联（需策略 mark / drop；默认 off 不关联）
        policy = self._cross_receipt_active_policy()
        if policy == "off":
            return False

        self_info = data.get("self")
        self_id = str(self_info.get("user_id") or "") if isinstance(self_info, dict) else ""
        alt_message = str(data.get("alt_message") or "").strip()
        if not self_id or not alt_message:
            return False

        # at 点名优待：被点名的账户不参与"谁先到谁赢"，
        # 避免 drop 策略误伤 @ 驱动的多账户模块
        if self._mention_exempt(data):
            logger.trace(
                i18n.t(
                    "core.adapter.cross_receipt_mention_exempt",
                    platform=platform,
                    event_id=trace_id,
                    self_id=self_id,
                )
            )
            return False

        session_id = _scope.session_id_from_event(data)
        sender_id = str(data.get("user_id") or "")
        content_key = hashlib.md5(alt_message.encode("utf-8")).hexdigest()
        key = (platform, session_id, sender_id, content_key)

        from ..runtime.frame_config import get_framework_value  # 惰性：Core 装配窗口内快照读取回环
        receipt_window = get_framework_value(
            "cross_receipt_window", DEFAULT_CROSS_RECEIPT_WINDOW_SECS
        )
        now = time.monotonic()
        receipts = self._cross_receipts
        entry = receipts.get(key)
        if entry is not None:
            stored_self_id, stored_event_id, stored_ts = entry
            if now - stored_ts > receipt_window:
                receipts.pop(key, None)
                entry = None

        if entry is not None:
            stored_self_id, stored_event_id, _ = entry
            receipts.move_to_end(key)
            if policy == "drop":
                logger.trace(
                    i18n.t(
                        "core.adapter.cross_receipt_dropped",
                        platform=platform,
                        event_id=trace_id,
                        self_id=stored_self_id,
                    )
                )
                return True
            data["multi_receipt"] = {
                "event_id": stored_event_id,
                "self_id": stored_self_id,
            }
            logger.trace(
                i18n.t(
                    "core.adapter.cross_receipt_marked",
                    platform=platform,
                    event_id=trace_id,
                    self_id=stored_self_id,
                )
            )
            return False

        receipts[key] = (self_id, trace_id, now)
        if len(receipts) > DEFAULT_CROSS_RECEIPT_CAPACITY:
            receipts.popitem(last=False)
        return False

    async def _emit_dispatch(
        self,
        data: Any,
        platform: str,
        event_type: str,
        detail_type: str,
        platform_raw: Any,
        raw_event_type: Any,
        trace_id: str,
    ) -> None:
        """{!--< internal-use >!--} emit 的分发入口：消息事件按到达顺序预先排入会话串行队列"""
        serial_turn: Any = None
        if event_type == EVENT_TYPE_MESSAGE and isinstance(data, dict):
            try:
                if bool(
                    get_framework_value("serial_sessions", DEFAULT_SERIAL_SESSIONS)
                ):
                    from .Event.serial import serial_queue, session_key_for

                    serial_key = session_key_for(data)
                    if serial_key:
                        serial_turn = serial_queue.begin(serial_key, pending=True)
            except Exception as e:
                logger.warning(
                    i18n.t("core.adapter.serial_enqueue_failed", error=e)
                )
        try:
            await self._emit_dispatch_inner(
                data,
                platform,
                event_type,
                detail_type,
                platform_raw,
                raw_event_type,
                trace_id,
                serial_turn=serial_turn,
            )
        finally:
            if serial_turn is not None:
                serial_turn.dispatch()

    async def _emit_dispatch_inner(
        self,
        data: Any,
        platform: str,
        event_type: str,
        detail_type: str,
        platform_raw: Any,
        raw_event_type: Any,
        trace_id: str,
        *,
        serial_turn: Any = None,
    ) -> None:
        """{!--< internal-use >!--} emit 的事件分发主体（trace-id 上下文内执行）"""
        if event_type == "message":
            if _msg_logger.should_log(EVENT):
                user_id = data.get("user_id", "")
                alt_msg = data.get("alt_message", "")
                if len(alt_msg) > LOG_MESSAGE_TRUNCATE_CHARS:
                    alt_msg = alt_msg[:LOG_MESSAGE_TRUNCATE_CHARS] + "..."
                _msg_logger.event(f"[Recv] {platform}/{detail_type}({user_id}): {alt_msg}")
        else:
            _logger = self._event_loggers.get(event_type, _meta_logger)
            if _logger.should_log(EVENT):
                _logger.event(f"[Recv] {platform}/{detail_type}")

        # 事件准入（scope 身份维度）：被拒绝的事件在分发入口完全丢弃——
        # 不进入中间件与任何处理器（含框架级），仅 TRACE 级日志可见
        from .scope import scope as _scope

        _access_uid = data.get("user_id")
        if not _scope.is_identity_allowed(
            platform,
            _scope.bot_id_from_event(data) or None,
            _scope.session_id_from_event(data) or None,
            str(_access_uid) if _access_uid else None,
            bot_id_alias=_scope.bot_id_alias_from_event(data) or None,
        ):
            logger.trace(
                i18n.t(
                    "core.scope.identity_denied",
                    platform=platform,
                    user_id=_access_uid or "",
                )
            )
            return

        # 钩子: 事件接收（最早期，所有事件都经过此处；后台发射不阻塞分发）。
        # data 传引用（非拷贝）：事件台账等消费者按类型归档原始事件体
        lifecycle.fire(
            "adapter.event.receive",
            _receive_payload(
                platform=platform,
                event_type=event_type,
                raw_event_type=raw_event_type,
                trace_id=trace_id,
                raw_event=data,
            ),
        )

        # 会话收件箱：入站消息自动记录（role="user"；未启用时内部直接跳过）。
        # 归档白名单元数据（记录时刻的昵称 / bot self / 子类型 / 平台消息 id）：
        # 回放时无需事后反查（反查拿到的是"现在的昵称"而非"当时的昵称"）
        if event_type == "message":
            try:
                from .transcript import transcript as _transcript

                _alt = data.get("alt_message", "") or self._extract_message_text(data)
                if _alt:
                    _self_info = data.get("self")
                    _self_id = (
                        str(_self_info.get("user_id") or "")
                        if isinstance(_self_info, dict)
                        else ""
                    )
                    _user_id = str(data.get("user_id") or "")
                    _meta: dict[str, Any] = {
                        "nickname": str(data.get("user_name") or data.get("user_nickname") or ""),
                        "self_id": _self_id,
                        "sub_type": str(data.get("sub_type") or ""),
                        "message_id": str(data.get("message_id") or ""),
                    }
                    # 原生消息段（meta.message）：事件的 message 数组以 OneBot12
                    # 原生形态入库（媒体段含 file_id，解析走标准 get_file），
                    # 仅做体量约束，二进制载荷不入库
                    _segments = _transcript._bound_segments(data.get("message"))
                    if _segments:
                        _meta["message"] = _segments
                    # bot 回声识别（如 OneBot report-self-message / Telegram outgoing）：
                    # self.user_id == user_id 说明是 bot 自己发出的消息被平台回显，
                    # 按 transcript.self_echo 配置处理（bot / skip / user，默认 bot）
                    if _self_id and _self_id == _user_id:
                        _mode = _transcript.self_echo
                        if _mode == "skip":
                            pass
                        elif _mode == "user":
                            _transcript.append(
                                data, "user", _alt, event_id=trace_id,
                                sender=_user_id, meta=_meta,
                            )
                        else:
                            _meta["self_echo"] = True
                            _transcript.append(
                                data, "bot", _alt, event_id=trace_id,
                                sender=_self_id, meta=_meta,
                            )
                    else:
                        _transcript.append(
                            data, "user", _alt, event_id=trace_id,
                            sender=_user_id, meta=_meta,
                        )
            except Exception as e:
                # 数据写入失败按 warning 起步：级别过低会让 shadow_diff /
                # get_by_trace 排查时静默缺数据
                logger.warning(i18n.t("core.transcript.append_failed", error=e))

        # 处理 meta 事件：适配器通过 meta 事件提交 Bot 上下线信息
        # 同时也处理普通事件中的 self 字段（自动发现Bot）
        if (
            (self_info := data.get("self"))
            and isinstance(self_info, dict)
            and "user_id" in self_info
        ):
            if event_type == "meta":
                detail_type = data.get("detail_type", "")
                match detail_type:
                    case "connect":
                        # Bot 连接上线
                        self._auto_register_bot(platform, self_info)
                        bot_id = str(self_info["user_id"])
                        await lifecycle.submit_event(
                            "adapter.bot.online",
                            msg=i18n.t(
                                "core.adapter.bot_online",
                                platform=platform,
                                bot_id=bot_id,
                            ),
                            data={
                                "platform": platform,
                                "bot_id": bot_id,
                                "info": self._bots.get(platform, {})
                                .get(bot_id, {})
                                .get("info", {}),
                                "status": BOT_STATUS_ONLINE,
                            },
                        )
                    case "disconnect":
                        # Bot 断开连接
                        self._update_bot_status(
                            platform, str(self_info["user_id"]), BOT_STATUS_OFFLINE
                        )
                    case "heartbeat":
                        # 心跳，更新活跃时间
                        self._update_bot_heartbeat(platform, self_info)
                    case _:
                        # 其他 detail_type 不做特殊处理
                        pass
            else:
                # 普通事件：自动发现Bot并更新活跃时间
                is_new = self._auto_register_bot(platform, self_info)
                if is_new:
                    bot_id = str(self_info["user_id"])
                    await lifecycle.submit_event(
                        "adapter.bot.online",
                        msg=i18n.t(
                            "core.adapter.bot_online", platform=platform, bot_id=bot_id
                        ),
                        data={
                            "platform": platform,
                            "bot_id": bot_id,
                            "info": self._bots.get(platform, {})
                            .get(bot_id, {})
                            .get("info", {}),
                            "status": BOT_STATUS_ONLINE,
                        },
                    )

        # 先执行OneBot12中间件（中间件可以修改数据，必须顺序执行）
        # 中间件返回契约：dict 改写事件载荷；None 放行；False 否决。
        # 中间件异常留痕并按放行处理，不中断后续中间件与分发
        processed_data = data
        for middleware in self._onebot_middlewares:
            mw_name = getattr(middleware, "__qualname__", repr(middleware))
            try:
                result = await middleware(processed_data)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(
                    i18n.t(
                        "core.adapter.middleware_error",
                        name=mw_name,
                        event_type=event_type,
                        platform=platform,
                        error=e,
                    )
                )
                continue
            if result is False:
                # 显式否决：事件被丢弃——不进入任何处理器，无任何出站副作用。
                # 仅显式返回 False 才否决（返回 None / dict 行为不变，现有中间件零影响）；
                # TRACE 日志 + adapter.event.blocked 钩子（携带中间件名）供排查"事件没响应"
                logger.trace(
                    i18n.t(
                        "core.adapter.middleware_veto",
                        name=mw_name,
                        event_type=event_type,
                        platform=platform,
                        user_id=data.get("user_id", "") if isinstance(data, dict) else "",
                    )
                )
                from .Event.trace import trace_step

                trace_step(
                    "middleware",
                    "dropped",
                    "core.trace.middleware_veto",
                    middleware=mw_name,
                )
                lifecycle.fire(
                    EVENT_ADAPTER_EVENT_BLOCKED,
                    {
                        "middleware": mw_name,
                        "platform": platform,
                        "event_type": event_type,
                        "detail_type": detail_type,
                        "event": processed_data,
                        "_trace_id": trace_id,
                    },
                )
                return
            if result is not None:
                processed_data = result
            else:
                logger.warning(
                    i18n.t(
                        "core.adapter.middleware_returned_none",
                        name=mw_name,
                    )
                )

        # 自消息忽略对直连处理器同样生效；框架级桥接处理器 scope_exempt 保留内部判定
        skip_direct_self_message = event_type == EVENT_TYPE_MESSAGE and self._is_ignored_self_message(
            processed_data
        )

        # 分发到OneBot12事件处理器（每个 handler 在独立 Task 中执行，不阻塞框架）
        handlers_to_call = []

        # 处理特定事件类型的处理器
        if event_type in self._onebot_handlers:
            handlers_to_call.extend(self._onebot_handlers[event_type])

        # 处理通配符处理器
        handlers_to_call.extend(self._onebot_handlers.get("*", []))

        logger.trace(
            i18n.t(
                "core.adapter.dispatch_event",
                type=event_type,
                platform=platform,
                detail=detail_type,
                count=len(handlers_to_call),
            )
        )

        # 将符合条件的处理器分发到独立 Task
        for handler_wrapper in handlers_to_call:
            handler_platform = handler_wrapper.get("platform")
            if handler_platform is None or handler_platform == platform:
                if skip_direct_self_message and not handler_wrapper.get("scope_exempt"):
                    continue
                if not self._is_handler_scope_allowed(handler_wrapper, data):
                    continue
                if not self._is_handler_match(handler_wrapper, data, detail_type):
                    continue
                # 直连处理器各持一份顶层副本
                payload = (
                    processed_data
                    if handler_wrapper.get("scope_exempt") or not isinstance(processed_data, dict)
                    else dict(processed_data)
                )
                _task = self._dispatch_handler_task(
                    handler_wrapper["func"],
                    payload,
                    event_type=event_type,
                    platform=platform,
                    owner=handler_wrapper.get("owner"),
                    serial_turn=serial_turn,
                )
                if isinstance(_task, asyncio.Task) and serial_turn is not None:
                    serial_turn.expect(_task)

        # 只有当存在原生事件数据时才分发原生事件
        if raw_event_type and (platform_raw := data.get(f"{platform}_raw")) is not None:
            raw_handlers_to_call = []

            # 处理特定原生事件类型的处理器
            if raw_event_type in self._raw_handlers:
                raw_handlers_to_call.extend(self._raw_handlers[raw_event_type])

            # 处理原生事件的通配符处理器
            raw_handlers_to_call.extend(self._raw_handlers.get("*", []))

            # 将符合条件的原生事件处理器分发到独立 Task
            for handler_wrapper in raw_handlers_to_call:
                handler_platform = handler_wrapper.get("platform")
                if handler_platform is None or handler_platform == platform:
                    if not self._is_handler_scope_allowed(handler_wrapper, data):
                        continue
                    if not self._is_handler_match(
                        handler_wrapper, data, detail_type, raw=True
                    ):
                        continue
                    _task = self._dispatch_handler_task(
                        handler_wrapper["func"],
                        platform_raw,
                        event_type=raw_event_type,
                        platform=platform,
                        owner=handler_wrapper.get("owner"),
                        serial_turn=serial_turn,
                    )
                    if isinstance(_task, asyncio.Task) and serial_turn is not None:
                        serial_turn.expect(_task)

        # 钩子: 事件分发完成（后台发射，不阻塞分发）
        lifecycle.fire(
            "adapter.event.dispatched",
            {
                "platform": platform,
                "event_type": event_type,
                "raw_event_type": raw_event_type,
                "onebot_handlers_count": len(handlers_to_call),
            },
        )

    def _is_ignored_self_message(self, data: Any) -> bool:
        """
        {!--< internal-use >!--}
        判断消息事件是否为需忽略的机器人自身消息

        入站 Bot 口径与模块级处理器一致：``self.user_id`` 优先、``account_id``
        仅在 ``user_id`` 缺失时代位；开关取 ``ErisPulse.event.message.ignore_self``。

        :param data: 事件数据
        :return: 是否为自身消息且开关开启
        """
        if not isinstance(data, dict):
            return False
        self_info = data.get("self")
        if not isinstance(self_info, dict):
            return False
        self_id = self_info.get("user_id") or self_info.get("account_id")
        user_id = data.get("user_id")
        if not self_id or not user_id or str(self_id) != str(user_id):
            return False
        return bool(get_event_config_value("message", "ignore_self", True))

    def _is_handler_scope_allowed(self, handler_wrapper: dict, data: dict) -> bool:
        """
        {!--< internal-use >!--}
        判断 OneBot12 / 原生事件处理器是否通过模块作用域检查

        框架级总线处理器（``scope_exempt`` 或 owner 为空）始终放行；
        模块级处理器按 owner 与当前事件所属平台/Bot 判定。

        :param handler_wrapper: 处理器包装器（含 func/platform/owner/scope_exempt）
        :param data: 原始事件数据
        :return: 是否允许分发
        """
        if handler_wrapper.get("scope_exempt"):
            return True
        owner = handler_wrapper.get("owner")
        if not owner:
            return True
        from .scope import scope

        return scope.is_allowed(
            data.get("platform", ""),
            scope.bot_id_from_event(data) or None,
            owner,
            scope.session_id_from_event(data) or None,
            bot_id_alias=scope.bot_id_alias_from_event(data) or None,
        )

    @staticmethod
    def _is_handler_match(
        handler_wrapper: dict, data: dict, detail_type: str, raw: bool = False
    ) -> bool:
        """
        {!--< internal-use >!--}
        判断处理器是否匹配事件的 detail_type / 文本条件

        未设置条件（None）即视为命中；``pattern`` 与 ``regex`` 只对消息类事件
        生效（原生事件无 ``message`` 段，文本条件自动跳过）。

        优先消费 ``on()`` 注册时预编译的 ``_detail_matcher`` / ``_text_cond``
        （热路径上避免每事件每处理器重复编译闭包）；缺失时回退现场编译，
        兼容非 ``on()`` 路径构造的最小包装器。

        :param handler_wrapper: 处理器包装器（含 detail_type/pattern/regex）
        :param data: 原始事件数据
        :param detail_type: 事件细分类型
        :param raw: 是否原生事件
        :return: 是否命中
        """
        wanted_type = handler_wrapper.get("detail_type")
        if wanted_type:
            if not detail_type:
                # fail-closed：声明了 detail_type 条件的处理器，事件侧缺失该
                # 维度时按不匹配处理（畸形事件不再穿透全部条件过滤）；
                # 原生事件不保证标准 detail_type 段，维持放行
                if not raw:
                    return False
            else:
                detail_matcher = handler_wrapper.get("_detail_matcher")
                if detail_matcher is None:
                    detail_matcher = compile_entry_matcher(str(wanted_type))
                if not detail_matcher(str(detail_type)):
                    return False

        pattern = handler_wrapper.get("pattern")
        regex = handler_wrapper.get("regex")
        if pattern or regex:
            if raw:
                # 原生事件不保证有标准 message 段，跳过文本条件
                return True
            text_cond = handler_wrapper.get("_text_cond")
            if text_cond is None:
                text_cond = compile_text_matcher(pattern, regex)
            if text_cond is not None and not text_cond(data):
                return False
        return True

    def _get_handler_semaphore(self) -> asyncio.Semaphore:
        """
        {!--< internal-use >!--}
        获取事件处理器并发控制信号量

        懒初始化，首次调用时从框架配置读取 handler_max_concurrency。
        配置变更后可通过设置 _handler_max_concurrency = 0 来强制重建。

        :return: asyncio.Semaphore 并发控制信号量
        """
        if self._handler_semaphore is None or self._handler_max_concurrency == 0:
            max_concurrency = DEFAULT_HANDLER_MAX_CONCURRENCY
            try:
                from ..runtime import get_framework_config

                framework_config = get_framework_config()
                max_concurrency = framework_config.get(
                    "handler_max_concurrency", max_concurrency
                )
            except Exception:
                pass
            if max_concurrency <= 0:
                max_concurrency = DEFAULT_HANDLER_MAX_CONCURRENCY
            self._handler_max_concurrency = max_concurrency
            self._handler_semaphore = asyncio.Semaphore(max_concurrency)
        return self._handler_semaphore

    def _get_handler_queue_limit(self) -> int:
        """
        {!--< internal-use >!--}
        获取待处理 handler Task 数上限（入队背压）

        懒初始化，首次调用时从框架配置读取 ``handler_queue_max_pending``
        （默认 ``HANDLER_QUEUE_MAX_PENDING``）；``<= 0`` 视为不限。
        配置变更经 ``_on_framework_config_changed`` 置 None 强制重读。

        :return: 上限值（0 = 不限）
        """
        if self._handler_queue_max_pending is None:
            limit = HANDLER_QUEUE_MAX_PENDING
            try:
                from ..runtime import get_framework_config

                raw = get_framework_config().get(
                    "handler_queue_max_pending", HANDLER_QUEUE_MAX_PENDING
                )
                if isinstance(raw, int):
                    limit = raw
            except Exception:
                pass
            self._handler_queue_max_pending = max(0, limit)
        return self._handler_queue_max_pending

    def _record_handler_queue_drop(
        self, handler: str, event_type: str, platform: str, size: int
    ) -> None:
        """
        {!--< internal-use >!--}
        背压丢弃留痕（窗口折叠）：窗口内仅首条丢弃记 WARNING，后续折叠
        只累计计数；下个窗口的首条丢弃附带上一窗口折叠条数。丢弃总数
        始终累计到 ``_handler_queue_overflow_count``（troubleshoot 可见）。

        :param handler: 被丢弃的处理器名（日志定位用）
        :param event_type: 事件类型
        :param platform: 平台名
        :param size: 触发丢弃时的待处理集合大小
        """
        self._handler_queue_overflow_count += 1
        now = time.monotonic()
        if now - self._handler_queue_overflow_warn_at >= HANDLER_QUEUE_OVERFLOW_WARN_INTERVAL_SECS:
            logger.warning(
                i18n.t(
                    "core.adapter.handler_queue_overflow",
                    handler=handler,
                    type=event_type,
                    platform=platform,
                    size=size,
                    suppressed=self._handler_queue_overflow_suppressed,
                )
            )
            self._handler_queue_overflow_warn_at = now
            self._handler_queue_overflow_suppressed = 0
        else:
            self._handler_queue_overflow_suppressed += 1

    def _on_framework_config_changed(self, _data: dict) -> None:
        """
        {!--< internal-use >!--}
        framework 配置变更回调：``handler_max_concurrency`` 变化时失效缓存的信号量，
        下次 ``_get_handler_semaphore`` 将按新值重建；``handler_queue_max_pending``
        变化时同样失效缓存待重读。
        """
        self._handler_queue_max_pending = None
        # cross_account_policy 惰性缓存随配置变更失效，下一次事件按新值重读（热生效）
        self._cross_receipt_policy = None
        # event_dedupe 惰性缓存同样随配置变更失效（热更新开关去重）
        self._event_dedupe_enabled = None
        try:
            from ..runtime import get_framework_config

            new_max = get_framework_config().get(
                "handler_max_concurrency", DEFAULT_HANDLER_MAX_CONCURRENCY
            )
        except Exception:
            return
        if not isinstance(new_max, int) or new_max <= 0:
            new_max = DEFAULT_HANDLER_MAX_CONCURRENCY
        if new_max != self._handler_max_concurrency:
            self._handler_max_concurrency = 0
            self._handler_semaphore = None

    def _dispatch_handler_task(
        self,
        func: Callable,
        data: Any,
        *,
        event_type: str = "unknown",
        platform: str = "unknown",
        owner: str | None = None,
        serial_turn: Any = None,
    ) -> asyncio.Task | None:
        """
        {!--< internal-use >!--}
        将事件处理器包装为独立 asyncio.Task 并调度执行

        处理器在独立 Task 中运行，不会阻塞 adapter.emit() 的后续流程。
        自动捕获处理器异常并记录日志，同时监控处理器执行耗时。

        :param func: 事件处理器函数
        :param data: 事件数据
        :param event_type: 事件类型（用于日志）
        :param platform: 平台名称（用于日志）
        :param owner: 注册期归属（模块名 / 适配器平台名）；非空时在处理器
                      执行期间注入 current_owner（出站发送 / 日志归因到
                      注册该处理器的模块），None 保持外层上下文
        :param serial_turn: 所属会话串行回合（开启 ``framework.serial_sessions``
                      时的消息事件）；执行前进入回合等待会话执行权，结束后退出回合
        :return: asyncio.Task
        """
        _func_name = getattr(func, "__qualname__", getattr(func, "__name__", str(func)))
        # 慢日志归因补定义位置标注（模块:行号），模块作者自定的方法名不再与框架函数混淆
        from ..runtime.diagnostics import handler_source_loc

        _func_name = _func_name + handler_source_loc(func)
        # 框架桥接处理器（BaseEventHandler._process_event 挂载到适配器总线）：
        # 其 Task 耗时 ≈ 内部串行执行的各业务处理器耗时之和，慢的根因已由
        # EventHandler._invoke_handler 按单个处理器精确告警（含 owner 与定义位置）；
        # 此层再以框架函数名发 WARNING 只会指向错误位置，故降级为 TRACE 供深度排查。
        # adapter.on() 会以 functools.wraps 包装处理器（丢失 __self__），须经 __wrapped__ 回溯
        _origin_func = getattr(func, "__wrapped__", func)
        _is_bridge = type(getattr(_origin_func, "__self__", None)).__name__ == "BaseEventHandler"

        # 在 Task 顶层准备 wait_reply 累加器（list 对象，可跨 ContextVar 共享）。
        # 注意：ContextVar 的 set()/reset() 必须在同一个 Task Context 内完成，
        # 所以下面把 .set() 移入 _safe_run，避免跨 Task token 错误。
        _task_waits: list[dict] = []
        _sem = self._get_handler_semaphore()

        async def _safe_run():
            _wait_token = handler_waits.set(_task_waits)
            # 请求级依赖缓存作用域（Depends use_cache）：一次事件分发内
            # 所有处理器共享同一缓存 dict——如数据库会话在一次事件内只解析一次
            _di_token = _di_cache.set({})
            # 分发期 owner 注入：处理器执行期间 current_owner = 注册期归属，
            # 使处理器内发起的出站发送（send_ctx.module / 收件箱 meta.module）
            # 与日志归因到注册该处理器的模块；ContextVar 随 Task 隔离，
            # set/reset 在同一 Task 内完成（与 handler_waits 同理）
            _owner_token = current_owner.set(owner) if owner else None
            _serial_token = None
            t0 = time.monotonic()
            try:
                if serial_turn is not None:
                    await serial_turn.enter()
                    _serial_token = current_serial_turn.set(serial_turn)
                # 并发背压控制：限制同时在途的 handler Task 数量
                async with _sem:
                    await func(data)
            except asyncio.CancelledError:
                # 保持取消传播：清理与耗时统计在 finally 完成，异常本身向上
                # 抛出，使取消方（shutdown / cancel_owner_tasks）能正确感知
                raise
            except Exception as e:
                logger.error(
                    i18n.t(
                        "core.adapter.handler_error",
                        handler=_func_name,
                        type=event_type,
                        platform=platform,
                        error=e,
                    )
                )
            finally:
                # 同步移除本任务：不依赖 done-callback 在下一轮事件循环的调度时序
                _cur_task = asyncio.current_task()
                if _cur_task is not None:
                    self._pending_handler_tasks.discard(_cur_task)
                elapsed = time.monotonic() - t0
                handler_waits.reset(_wait_token)
                _di_cache.reset(_di_token)
                if _owner_token is not None:
                    current_owner.reset(_owner_token)
                if _serial_token is not None:
                    current_serial_turn.reset(_serial_token)
                if serial_turn is not None:
                    serial_turn.leave()

                _wait_total = sum(w.get("duration", 0.0) for w in _task_waits)
                from ..runtime.frame_config import get_framework_value  # 惰性：Core 装配窗口内快照读取回环
                _slow_threshold = get_framework_value(
                    "handler_slow_threshold", HANDLER_SLOW_THRESHOLD_SECS
                )
                _pure = max(0.0, elapsed - _wait_total)
                # 收集所有者（去重），归因到具体业务模块
                _owners = sorted(
                    str(w["owner"])
                    for w in _task_waits
                    if w.get("owner") is not None
                )
                _owner_tag = f" owners=[{','.join(_owners)}]" if _owners else ""

                if _task_waits:
                    # 调用过 wait_reply：纯等待属于交互白名单
                    if _pure > _slow_threshold:
                        if _is_bridge:
                            # 桥接层总分慢：单个处理器的慢已由内层精确告警，此处仅 TRACE
                            logger.trace(
                                i18n.t(
                                    "core.adapter.handler_slow_bridge",
                                    elapsed=f"{elapsed:.2f}",
                                    threshold=_slow_threshold,
                                    type=event_type,
                                    platform=platform,
                                    tag=_owner_tag,
                                )
                            )
                        else:
                            logger.warning(
                                i18n.t(
                                    "core.adapter.handler_slow",
                                    handler=_func_name,
                                    elapsed=f"{elapsed:.2f}",
                                    threshold=_slow_threshold,
                                    type=event_type,
                                    platform=platform,
                                    tag=_owner_tag,
                                )
                            )
                    else:
                        logger.trace(
                            i18n.t(
                                "core.adapter.handler_slow_trace",
                                handler=_func_name,
                                elapsed=f"{elapsed:.2f}",
                                wait=f"{_wait_total:.2f}",
                                pure=f"{_pure:.2f}",
                                type=event_type,
                                platform=platform,
                                tag=_owner_tag,
                            )
                        )
                elif elapsed > _slow_threshold:
                    if _is_bridge:
                        # 桥接层总分慢：单个处理器的慢已由内层精确告警，此处仅 TRACE
                        logger.trace(
                            i18n.t(
                                "core.adapter.handler_slow_bridge",
                                elapsed=f"{elapsed:.2f}",
                                threshold=_slow_threshold,
                                type=event_type,
                                platform=platform,
                                tag=_owner_tag,
                            )
                        )
                    else:
                        logger.warning(
                            i18n.t(
                                "core.adapter.handler_slow",
                                handler=_func_name,
                                elapsed=f"{elapsed:.2f}",
                                threshold=_slow_threshold,
                                type=event_type,
                                platform=platform,
                                tag=_owner_tag,
                            )
                        )

        # 入队背压：执行段并发由信号量限制，但 Task 创建此前无上限——
        # 事件洪峰 + 慢消费者会把待处理集合推成无界增长。超过上限时丢弃
        # 本次调度并留痕（常驻进程的内存兜底，正常负载永远不会触达）
        queue_limit = self._get_handler_queue_limit()
        if queue_limit > 0 and len(self._pending_handler_tasks) >= queue_limit:
            self._record_handler_queue_drop(_func_name, event_type, platform, len(self._pending_handler_tasks))
            return None

        try:
            # Task 创建瞬间注入处理器归属；owner 感知任务工厂按 current_owner 登记
            _task_owner_token = current_owner.set(owner) if owner else None
            try:
                task = asyncio.create_task(_safe_run())
            finally:
                if _task_owner_token is not None:
                    current_owner.reset(_task_owner_token)
            # 追踪 Task 以便 shutdown 时取消/等待
            self._pending_handler_tasks.add(task)
            task.add_done_callback(self._pending_handler_tasks.discard)
            return task
        except RuntimeError:
            # 无运行中的事件循环（跨线程调用等）：ensure_future 兜底同样会抛
            # RuntimeError，且线程上若存在"已设但未运行"的循环，任务会落到
            # 死循环上静默不执行。改走 spawn_background（优先调度回已注册
            # 主循环并留痕），仍失败则记错误放弃（返回 None 由调用方兜底）
            try:
                future = spawn_background(_safe_run())
            except RuntimeError as e:
                logger.error(
                    i18n.t("core.adapter.handler_schedule_failed", handler=_func_name, error=e)
                )
                return None
            return future if isinstance(future, asyncio.Task) else None

    # ==================== Bot状态管理 ====================

    def _auto_register_bot(self, platform: str, self_info: dict) -> bool:
        """
        {!--< internal-use >!--}
        自动注册Bot（从OB12事件self字段提取），提取所有扩展字段作为Bot元信息

        self字段标准扩展：
        - self.user_id (必须) - Bot用户ID
        - self.user_name (可选) - Bot昵称
        - self.avatar (可选) - Bot头像URL
        - self.account_id (可选) - 动态账户代位标识：机器人 user_id 尚未获取时填充账户名/账户标识，user_id 可用后优先填 self.user_id

        :param platform: 平台名称
        :param self_info: 事件中的self字段内容
        :return: 是否为新注册的Bot
        """
        bot_id = str(self_info.get("user_id", ""))
        if not bot_id:
            return False

        if platform not in self._bots:
            self._bots[platform] = {}

        is_new = bot_id not in self._bots[platform]

        # 从self字段提取元信息（ErisPulse扩展的标准字段）
        bot_meta = {}
        if "user_name" in self_info:
            bot_meta["user_name"] = self_info["user_name"]
        if "nickname" in self_info:
            bot_meta["nickname"] = self_info["nickname"]
        if "avatar" in self_info:
            bot_meta["avatar"] = self_info["avatar"]
        if "account_id" in self_info:
            bot_meta["account_id"] = self_info["account_id"]

        existing = self._bots[platform].get(bot_id, {})

        # 合并已有元信息（新事件可更新元信息）
        existing_meta = existing.get("info", {})
        existing_meta.update(bot_meta)

        self._bots[platform][bot_id] = {
            "status": BOT_STATUS_ONLINE,
            "last_active": time.time(),
            "info": existing_meta,
        }

        if is_new:
            logger.trace(
                i18n.t(
                    "core.adapter.auto_discover_bot", platform=platform, bot_id=bot_id
                )
            )

        return is_new

    def _update_bot_status(self, platform: str, bot_id: str, status: str) -> None:
        """
        {!--< internal-use >!--}
        更新Bot状态

        :param platform: 平台名称
        :param bot_id: Bot用户ID
        :param status: 状态值（online/offline）
        """
        if platform not in self._bots:
            self._bots[platform] = {}

        if bot_id not in self._bots[platform]:
            self._bots[platform][bot_id] = {
                "status": status,
                "last_active": time.time(),
                "info": {},
            }
        else:
            old_status = self._bots[platform][bot_id].get("status")
            self._bots[platform][bot_id]["status"] = status
            if old_status != status:
                logger.debug(
                    i18n.t(
                        "core.adapter.bot_status_change",
                        platform=platform,
                        bot_id=bot_id,
                        old=old_status,
                        new=status,
                    )
                )

        if status == BOT_STATUS_OFFLINE:
            if not self._is_being_shutdown:
                try:
                    loop = asyncio.get_running_loop()
                    task_key = f"_bot_offline_{platform}_{bot_id}"

                    async def _offline_event():
                        try:
                            await lifecycle.submit_event(
                                "adapter.bot.offline",
                                msg=i18n.t(
                                    "core.adapter.bot_offline",
                                    platform=platform,
                                    bot_id=bot_id,
                                ),
                                data={
                                    "platform": platform,
                                    "bot_id": bot_id,
                                    "status": BOT_STATUS_OFFLINE,
                                },
                            )
                        finally:
                            self._adapter_tasks.pop(task_key, None)

                    task = loop.create_task(_offline_event())
                    self._adapter_tasks[task_key] = task
                except RuntimeError:
                    pass

    def _update_bot_heartbeat(self, platform: str, self_info: dict) -> None:
        """
        {!--< internal-use >!--}
        更新Bot心跳（更新活跃时间和元信息）

        :param platform: 平台名称
        :param self_info: 事件中的self字段内容
        """
        bot_id = str(self_info.get("user_id", ""))
        if not bot_id:
            return

        if platform not in self._bots:
            self._bots[platform] = {}

        if bot_id in self._bots[platform]:
            self._bots[platform][bot_id]["last_active"] = time.time()
            # 心跳也可更新元信息
            bot_meta = {}
            for key in ("user_name", "nickname", "avatar", "account_id"):
                if key in self_info:
                    bot_meta[key] = self_info[key]
            if bot_meta:
                self._bots[platform][bot_id].setdefault("info", {}).update(bot_meta)

    def _evict_offline_bots(self, expiry_secs: int | None = None) -> int:
        """
        {!--< internal-use >!--}
        清除过期的离线 Bot 记录

        遍历 _bots，将 last_active 距今超过 expiry_secs 的条目移除（offline
        状态或连接异常中断未发 offline meta 的消失 Bot 一并按活跃时间兜底
        淘汰——在线 Bot 的心跳/消息会持续刷新 last_active，不受影响）。

        :param expiry_secs: 过期时间（秒），None 时从框架配置读取
        :return: int 被清除的 Bot 记录数
        """
        if expiry_secs is None:
            expiry_secs = DEFAULT_OFFLINE_BOT_EXPIRY_SECS
            try:
                from ..runtime import get_framework_config

                framework_config = get_framework_config()
                expiry_secs = framework_config.get("offline_bot_expiry", expiry_secs)
            except Exception:
                pass
        assert expiry_secs is not None
        if expiry_secs <= 0:
            return 0

        now = time.time()
        evicted = 0
        for platform in list(self._bots.keys()):
            for bot_id in list(self._bots[platform].keys()):
                bot_info = self._bots[platform][bot_id]
                if (now - bot_info.get("last_active", 0)) > expiry_secs:
                    del self._bots[platform][bot_id]
                    evicted += 1
            if not self._bots[platform]:
                del self._bots[platform]
        return evicted

    def get_bot_info(self, platform: str, bot_id: str) -> dict | None:
        """
        获取Bot详细信息

        :param platform: 平台名称
        :param bot_id: Bot用户ID
        :return: Bot信息字典，包含status/last_active/info，不存在则返回None

        :example:
        >>> info = adapter.get_bot_info("telegram", "123456")
        >>> # {"status": "online", "last_active": 1712345678.0, "info": {"nickname": "MyBot"}}
        """
        return self._bots.get(platform, {}).get(bot_id)

    def list_bots(self, platform: str | None = None) -> dict[str, dict[str, dict]]:
        """
        列出Bot信息

        :param platform: 平台名称，None表示列出所有平台的Bot
        :return: Bot信息字典 {platform: {bot_id: {status, last_active, info}}}

        :example:
        >>> # 列出所有Bot
        >>> all_bots = adapter.list_bots()
        >>> # 列出指定平台的Bot
        >>> tg_bots = adapter.list_bots("telegram")
        """
        if platform is not None:
            return {platform: dict(self._bots.get(platform, {}))}
        return {p: dict(bots) for p, bots in self._bots.items()}

    def is_bot_online(self, platform: str, bot_id: str) -> bool:
        """
        检查Bot是否在线

        :param platform: 平台名称
        :param bot_id: Bot用户ID
        :return: Bot是否在线

        :example:
        >>> if adapter.is_bot_online("telegram", "123456"):
        ...     print("Bot在线")
        """
        if (bot_info := self._bots.get(platform, {}).get(bot_id)) is None:
            return False
        return bot_info.get("status") == BOT_STATUS_ONLINE

    def get_status_summary(self) -> dict[str, Any]:
        """
        获取适配器与Bot的完整状态摘要

        返回所有适配器的运行状态及各适配器下的Bot状态，便于WebUI展示。
        包含已禁用适配器以便于管理。

        :return: 状态摘要字典

        :example:
        >>> summary = adapter.get_status_summary()
        >>> # {
        >>> #     "adapters": {
        >>> #         "telegram": {
        >>> #             "status": "started",
        >>> #             "bots": {
        >>> #                 "123456": {
        >>> #                     "status": "online",
        >>> #                     "last_active": 1712345678.0,
        >>> #                     "info": {"nickname": "MyBot"}
        >>> #                 }
        >>> #             }
        >>> #         },
        >>> #         "disabled_platform": {
        >>> #             "status": "disabled",
        >>> #             "enabled": False,
        >>> #             "bots": {}
        >>> #         }
        >>> #     }
        >>> # }
        """
        from .config import parse_bool_config

        adapters_summary = {}
        for platform_name in self._adapters:
            adapter_instance = self._adapters[platform_name]
            if adapter_instance in self._started_instances:
                adapter_status = ADAPTER_STATUS_STARTED
            else:
                adapter_status = ADAPTER_STATUS_STOPPED

            adapters_summary[platform_name] = {
                "status": adapter_status,
                "enabled": self.is_enabled(platform_name),
                "bots": dict(self._bots.get(platform_name, {})),
            }

        # 补充配置中存在但未注册的适配器（被禁用的适配器），方便管理界面显示并开启
        config_status = config.getConfig(CONFIG_KEY_ADAPTER_STATUS, {})
        for platform_name in config_status:
            if platform_name not in adapters_summary:
                adapters_summary[platform_name] = {
                    "status": ADAPTER_STATUS_DISABLED,
                    "enabled": parse_bool_config(config_status[platform_name]),
                    "bots": {},
                }

        return {"adapters": adapters_summary}

    def get_topology(self, *, json_safe: bool = True) -> dict[str, Any]:
        """
        获取适配器与 Bot 的拓扑树数据（便于 WebUI 展示）

        聚合每个适配器的运行状态、下属 Bot 状态，以及平台级 / Bot 级
        模块作用域绑定，展示"适配器 → Bot → 作用域"的归属关系。

        :param json_safe: 是否输出可直接 JSON 序列化的安全结构（默认 True），
                          对适配器作者可能塞入 Bot ``info`` 的任意对象做净化。

        :return: 拓扑树字典
            {"adapters": {platform: {
                "status": str, "enabled": bool,
                "bots": {bot_id: {"status", "last_active", "info", "scope"}},
                "scope": {"modules": [...], "blocked": [...]},
            }}}

        :example:
        >>> topology = adapter.get_topology()
        >>> print(topology["adapters"]["onebot11"]["bots"])
        {"123456": {...}}
        """
        from .config import json_safe as _json_safe
        from .config import parse_bool_config
        from .scope import scope

        adapters_summary = {}
        for platform_name in self._adapters:
            adapter_instance = self._adapters[platform_name]
            if adapter_instance in self._started_instances:
                adapter_status = ADAPTER_STATUS_STARTED
            else:
                adapter_status = ADAPTER_STATUS_STOPPED

            bots_summary = {}
            for bot_id, bot_info in self._bots.get(platform_name, {}).items():
                bot_scope = scope.get(platform_name, bot_id)
                bots_summary[str(bot_id)] = {
                    "status": bot_info.get("status", "unknown"),
                    "last_active": bot_info.get("last_active"),
                    "info": dict(bot_info.get("info", {})),
                    "scope": bot_scope,
                }

            adapters_summary[platform_name] = {
                "status": adapter_status,
                "enabled": self.is_enabled(platform_name),
                "bots": bots_summary,
                "scope": scope.get(platform_name),
            }

        # 补充配置中存在但未注册的适配器（被禁用的适配器），方便管理界面显示并开启
        config_status = config.getConfig(CONFIG_KEY_ADAPTER_STATUS, {})
        for platform_name in config_status:
            if platform_name not in adapters_summary:
                adapters_summary[platform_name] = {
                    "status": ADAPTER_STATUS_DISABLED,
                    "enabled": parse_bool_config(config_status[platform_name]),
                    "bots": {},
                    "scope": scope.get(platform_name),
                }

        result = {"adapters": adapters_summary}
        return _json_safe(result) if json_safe else result

    def get_info(self, platform: str) -> dict[str, Any] | None:
        """
        获取适配器的注册信息（json-safe）

        与 :meth:`get_meta` 的区别：本方法返回注册时的完整信息字典
        （``meta`` + 来源描述），供 Dashboard 适配器详情、依赖诊断等
        消费；meta 结构与 loader 注册时收集的一致（name / version /
        description / author / license / package / min_sdk_version /
        depends / optional_modules / top_level）。

        **json-safe**：``adapter_class`` 以类名字符串返回（不暴露类对象），
        其余值经 ``json_safe`` 净化，可直接 JSON 序列化。

        :param platform: 平台名
        :return: 注册信息字典；适配器未注册时返回 None

        :example:
        >>> info = adapter.get_info("onebot11")
        >>> info["meta"]["version"]
        """
        info = self._adapter_info.get(platform)
        if not isinstance(info, dict):
            return None

        from .config import json_safe as _json_safe

        adapter_class = info.get("adapter_class")
        result = {k: v for k, v in info.items() if k != "adapter_class"}
        result["adapter_class"] = (
            getattr(adapter_class, "__name__", None) if adapter_class is not None else None
        )
        return _json_safe(result)

    def get_meta(self, platform: str, *, resolve_i18n: bool = True) -> dict[str, Any] | None:
        """
        获取适配器的介绍元信息（对齐 :meth:`ModuleManager.get_meta` 语义）

        元信息是适配器的**通用介绍数据**，供 help、Dashboard 适配器列表、
        适配器商店等各类界面 / 生态模块消费。来源为注册时传入的
        ``info["meta"]``，缺失字段自动补全 ``name``。

        **i18n 支持**：字段值可为纯字符串，或 i18n 字典
        ``{"i18n": "key.path", "default": "兜底文本"}``（与配置 description
        约定一致）。``resolve_i18n=True``（默认）时解析为当前语言文本；
        ``False`` 时透传原始字典。

        :param platform: 平台名
        :param resolve_i18n: 是否解析 i18n 字典为当前语言文本（默认 True）
        :return: 元信息字典；适配器未注册时返回 None

        :example:
        >>> meta = adapter.get_meta("onebot11")
        >>> meta["description"]  # 当前语言下的适配器简介
        """
        info = self._adapter_info.get(platform)
        if not isinstance(info, dict):
            return None

        meta: dict[str, Any] = dict(info.get("meta") or {})
        meta.setdefault("name", platform)

        if resolve_i18n:
            from .module import ModuleManager

            meta = {k: ModuleManager._resolve_meta_value(v) for k, v in meta.items()}
        return meta

    # ==================== 工具方法 ====================

    def get(
        self, name: str | None = None, *, platform: str | None = None
    ) -> BaseAdapter | None:
        """
        获取指定平台的适配器实例

        :param name: 平台名称
        :param platform: [已弃用] 兼容旧关键字参数，等同 name
        :return: 适配器实例或None

        {!--< tips >!--}
        返回类型为泛型 ``_TAdapter``（默认为 BaseAdapter）。
        由于框架通过 entry_points 动态发现适配器，入口点无法静态获知
        具体平台类型；但返回的实例始终是具体适配器子类的实例，
        其 ``Send`` 属性提供标准发送方法（Text/Image/Voice/Video/File/Location）的补全。

        若调用方与适配器同项目且能导入适配器类，可添加类型注解获得更精确补全：

        >>> adapter: MyAdapter = sdk.adapter.get("MyPlatform")

        跨项目调用时，直接使用返回值的基类接口即可获得标准方法补全：

        >>> adapter = sdk.adapter.get("MyPlatform")
        >>> await adapter.Send.To("user", "123").Text("Hello")  # 基类已声明 Text
        {!--< /tips >!--}

        :example:
        >>> adapter = adapter.get("MyPlatform")
        """
        if platform is not None:
            self._warn_deprecated_kwarg("AdapterManager.get", "platform", "name")
            name = platform
        if name is None:
            return None
        platform = name
        platform_lower = platform.lower()
        for registered, instance in self._adapters.items():
            if registered.lower() == platform_lower:
                return instance
        return None

    def is_running(
        self, name: str | None = None, *, platform: str | None = None
    ) -> bool:
        """
        检查适配器是否正在运行（已启动）

        :param name: 平台名称
        :param platform: [已弃用] 兼容旧关键字参数，等同 name
        :return: 适配器是否正在运行

        :example:
        >>> if adapter.is_running("onebot11"):
        >>>     print("onebot11 适配器正在运行")
        """
        if platform is not None:
            self._warn_deprecated_kwarg("AdapterManager.is_running", "platform", "name")
            name = platform
        if name is None:
            return False
        platform = name
        if (adapter_instance := self.get(platform)) is None:
            return False
        return adapter_instance in self._started_instances

    def list_running(self) -> list[str]:
        """
        列出所有正在运行的适配器（已启动）

        :return: 平台名称列表

        :example:
        >>> running = adapter.list_running()
        >>> print("正在运行的适配器:", running)
        """
        running_platforms = []
        for platform, instance in self._adapters.items():
            if instance in self._started_instances:
                running_platforms.append(platform)
        return running_platforms

    def get_connection_info(self, platform: str) -> dict[str, Any] | None:
        """
        获取适配器的连接信息（路由URL、状态等）

        结合路由管理器的路由数据，返回指定平台适配器的完整连接信息，
        包括 base_url、HTTP 路由、WebSocket 路由和 SSE 路由的完整 URL。

        路由注册时的 ``module_name`` 必须与适配器的 ``platform`` 名称完全一致，
        否则路由信息将无法被正确关联。

        :param platform: 平台名称
        :return: 连接信息字典，平台不存在时返回 None

        :example:
        >>> info = sdk.adapter.get_connection_info("onebot11")
        >>> # {
        >>> #     "platform": "onebot11",
        >>> #     "status": "started",
        >>> #     "connection": {
        >>> #         "base_url": "http://localhost:8080",
        >>> #         "http_routes": [
        >>> #             {"path": "/onebot11/webhook", "method": "POST",
        >>> #              "url": "http://localhost:8080/onebot11/webhook"}
        >>> #         ],
        >>> #         "websocket_routes": [
        >>> #             {"path": "/onebot11/ws",
        >>> #              "url": "ws://localhost:8080/onebot11/ws"}
        >>> #         ],
        >>> #         "sse_routes": [
        >>> #             {"path": "/onebot11/events",
        >>> #              "url": "http://localhost:8080/onebot11/events"}
        >>> #         ]
        >>> #     }
        >>> # }
        """
        if not self.exists(platform):
            return None

        from .router import router

        urls = router.get_module_urls(platform)
        has_routes = urls.get("http") or urls.get("websocket") or urls.get("sse")

        if not has_routes:
            urls = router.get_module_urls_matching(platform)
            has_routes = urls.get("http") or urls.get("websocket") or urls.get("sse")

        base_url = urls.get("base_url", "")

        status = (
            ADAPTER_STATUS_STARTED
            if self.is_running(platform)
            else ADAPTER_STATUS_STOPPED
        )

        return {
            "platform": platform,
            "status": status,
            "connection": {
                "base_url": base_url,
                "http_routes": urls.get("http", []),
                "websocket_routes": urls.get("websocket", []),
                "sse_routes": urls.get("sse", []),
            },
        }

    def list_sends(self, platform: str) -> list[str]:
        """
        列出指定平台支持的发送方法

        包含标准发送方法（Text/Image/Voice/Video/File/Location/Raw_ob12）和平台特有方法，
        排除链式修饰方法（At/To/Hook/Retry 等）和属性。

        :param platform: 平台名称
        :return: 发送方法名列表
        :raises ValueError: 当平台不存在时抛出

        :example:
        >>> methods = adapter.list_sends("onebot11")
        >>> print(methods)  # ["File", "Image", "Raw_ob12", "Text", "Video", "Voice", ...]
        """
        if (adapter_instance := self.get(platform)) is None:
            raise ValueError(
                i18n.t("core.adapter.platform_not_exist", platform=platform)
            )

        # 获取Send类
        send_class = adapter_instance.Send.__class__

        # 链式修饰方法和非发送方法需要排除
        from .Bases.adapter import _CHAIN_MODIFIER_NAMES

        # 排除集合：链式修饰方法 + 非发送的公共属性/方法
        excluded = _CHAIN_MODIFIER_NAMES | {
            "send_context",  # 属性
        }

        # 获取Send类中定义的发送方法
        send_methods = []
        for name in dir(send_class):
            # 跳过私有方法和魔法方法
            if name.startswith("_"):
                continue
            # 跳过链式修饰方法和非发送方法
            if name in excluded:
                continue
            # 获取属性，确保是可调用对象（方法）
            attr = getattr(send_class, name, None)
            if callable(attr):
                send_methods.append(name)

        return sorted(send_methods)

    def send_info(self, platform: str, method_name: str) -> dict[str, Any]:
        """
        获取指定发送方法的详细信息

        :param platform: 平台名称
        :param method_name: 发送方法名
        :return: 方法信息字典，包含name, parameters, return_type, docstring
        :raises ValueError: 当平台或方法不存在时抛出

        :example:
        >>> info = adapter.send_info("onebot11", "Text")
        >>> print(info)
        # {
        #     "name": "Text",
        #     "parameters": [
        #         {"name": "text", "type": "str", "default": null, "annotation": "str"}
        #     ],
        #     "return_type": "Awaitable[Any]",
        #     "docstring": "发送文本消息..."
        # }
        """
        if (adapter_instance := self.get(platform)) is None:
            raise ValueError(
                i18n.t("core.adapter.platform_not_exist", platform=platform)
            )

        # 获取Send类
        send_class = adapter_instance.Send.__class__

        # 检查方法是否存在
        if not hasattr(send_class, method_name):
            raise ValueError(
                i18n.t("core.adapter.method_not_exist", method=method_name)
            )

        method = getattr(send_class, method_name)

        # 提取参数信息
        parameters = []
        if inspect.ismethod(method) or inspect.isfunction(method):
            sig = inspect.signature(method)
            for param_name, param in sig.parameters.items():
                # 跳过self参数
                if param_name == "self":
                    continue

                param_info = {
                    "name": param_name,
                    "type": None,
                    "default": None,
                    "annotation": None,
                }

                # 获取类型注解
                if param.annotation != inspect.Parameter.empty:
                    param_info["annotation"] = str(param.annotation)
                    param_info["type"] = str(param.annotation)

                # 获取默认值
                if param.default != inspect.Parameter.empty:
                    param_info["default"] = str(param.default)

                parameters.append(param_info)

        # 提取返回类型
        return_type = None
        if inspect.ismethod(method) or inspect.isfunction(method):
            sig = inspect.signature(method)
            if sig.return_annotation != inspect.Signature.empty:
                return_type = str(sig.return_annotation)

        # 提取文档字符串
        docstring = inspect.getdoc(method) or ""

        return {
            "name": method_name,
            "parameters": parameters,
            "return_type": return_type,
            "docstring": docstring,
        }

    @property
    def platforms(self) -> list[str]:
        """
        获取所有已注册的平台列表

        :return: 平台名称列表

        :example:
        >>> print("已注册平台:", adapter.platforms)
        """
        return list(self._adapters.keys())

    def __getattr__(self, platform: str) -> BaseAdapter:
        """
        通过属性访问获取适配器实例

        :param platform: 平台名称
        :return: 适配器实例
        :raises AttributeError: 当平台不存在或未启用时
        """
        if (adapter_instance := self.get(platform)) is None:
            raise AttributeError(
                i18n.t("core.adapter.platform_not_enabled", platform=platform)
            )
        return adapter_instance

    def __contains__(self, platform: str) -> bool:
        """
        检查平台是否存在且处于启用状态

        :param platform: 平台名称
        :return: [bool] 平台是否存在且启用
        """
        return self.exists(platform) and self.is_enabled(platform)

    def __repr__(self) -> str:
        registered = list(self._adapters.keys())
        running = [p for p, a in self._adapters.items() if a in self._started_instances]
        return f"<AdapterManager registered={registered} running={running}>"


adapter: AdapterManager = AdapterManager()

__all__ = ["adapter"]
