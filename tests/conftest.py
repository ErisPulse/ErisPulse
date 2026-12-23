"""
pytest 配置文件

提供测试夹具（fixtures）和测试钩子

{!--< tips >!--}
1. 本文件只保留全测试套件共用的设施：语言钉子、事件去重开关、i18n 隔离、
   storage 会话收尾、命令/事件系统共享清理与少量活跃 fixture
2. 命令治理类测试的状态清理统一引用 :func:`_clean_event_command_state`
   （此前 9 个测试文件各自复制约 30 行几乎相同的清理体）
{!--< /tips >!--}
"""

import os
import sys
from collections.abc import AsyncGenerator, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

# 测试隔离：默认开启的文件日志（log_dir="logs"）不在测试进程落盘——
# 必须先于 ErisPulse logger 单例构造重置默认值
from ErisPulse.runtime import frame_config as _frame_config

_frame_config.DEFAULT_ERISPULSE_CONFIG["logger"]["log_dir"] = ""
# 兜底：维护者本地 config.toml 可能显式配置了 log_dir——logger 单例在
# import 期已开启文件输出，直接清掉文件 handler（测试进程不落盘）
from ErisPulse.Core.logger import logger as _ep_logger

_ep_logger._clear_file_handlers()

import pytest

# 添加 src 目录到 Python 路径
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# 测试套件语言钉子：文案断言（错误提示 / 帮助文本等）按 zh-CN 书写，
# 与维护者本机的语言环境（ERISPULSE_LANG / cli_state / config.toml）解耦——
# i18n 对该变量的消费是动态读取且优先级高于持久化设置，import 时即可生效。
# setdefault：维护者可用环境变量显式覆盖为其他语言跑套件
os.environ.setdefault("ERISPULSE_LANG", "zh-CN")


# ==================== 测试环境设置 ====================

@pytest.fixture(scope="session", autouse=True)
def _pin_test_language() -> Generator[None, None, None]:
    """
    会话级钉死 i18n 实例语言为 zh-CN（与套件文案断言一致）

    单靠 ERISPULSE_LANG 不够——"手动设置"优先级高于它，先于钉子执行的
    语言类测试（test_unit_i18n）会经 set_language 改写实例状态；虽由
    `_isolate_i18n_state` 按用例还原，但还原基准须是被钉住的状态。

    {!--< internal-use >!--}
    """
    try:
        from ErisPulse.Core.i18n import i18n as _i18n

        _i18n.set_language("zh-CN", persist=False)
    except Exception:
        pass
    yield


@pytest.fixture(scope="function", autouse=True)
def _reset_event_dedupe() -> Generator[None, None, None]:
    """
    测试期间禁用事件幂等去重，用例后恢复

    问题背景：``AdapterManager.emit`` 按 ``event["id"]`` LRU 去重（防平台
    重连重推），而测试普遍使用固定 id 的合成事件且同一用例内连续多次
    emit——第 2 条起会被误判为重复而丢弃。

    此 fixture 在每个用例期间关闭去重（``adapter._event_dedupe_enabled = False``），
    结束后恢复惰性配置态；去重功能本身由专用用例显式开启覆盖。

    {!--< internal-use >!--}
    """
    try:
        from ErisPulse.Core.adapter import adapter as _adapter

        _adapter._event_dedupe_enabled = False
        _adapter._seen_event_ids.clear()
    except Exception:
        pass
    yield
    try:
        from ErisPulse.Core.adapter import adapter as _adapter

        _adapter._event_dedupe_enabled = None
        _adapter._seen_event_ids.clear()
    except Exception:
        pass


@contextmanager
def _slow_threshold(value: float) -> Generator[None, None, None]:
    """
    以配置写入慢日志阈值（``framework.handler_slow_threshold``），退出时恢复原值

    慢日志阈值已配置化：事件桥接层与适配器分发层都经 ``get_framework_value``
    读取，patch 模块常量不再影响判定。原先未显式配置时退出即删除该键，
    避免把测试值遗留在共享配置里影响后续用例。

    {!--< internal-use >!--}
    """
    from ErisPulse.Core.config import config as _config

    key = "ErisPulse.framework.handler_slow_threshold"
    previous = _config.getConfig(key, None)
    _config.setConfig(key, value)
    try:
        yield
    finally:
        if previous is None:
            _config.delConfig(key)
        else:
            _config.setConfig(key, previous)


@pytest.fixture
def slow_threshold():
    """慢日志阈值写入器：``with slow_threshold(0.01):`` 期间阈值生效，退出恢复"""
    return _slow_threshold


@pytest.fixture(scope="session", autouse=True)
def _close_storage_on_teardown() -> Generator[None, None, None]:
    """
    测试会话结束时关闭 storage 单例的后端资源，避免 ResourceWarning

    {!--< internal-use >!--}
    """
    yield
    try:
        from ErisPulse.Core.storage import storage as _storage

        if hasattr(_storage, "close"):
            _storage.close()
    except Exception:
        pass


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """会话收尾：确定性关停常驻线程（同步桥接循环 + 配置监视线程）

    此前仅靠 daemon 线程 + 解释器退出兜底，Windows/自由线程下收尾阶段偶发
    进程挂死与 aiosqlite "Event loop is closed" 噪音；此处显式按
    "先停桥、再停 watcher" 关停，使测试进程必然退出。
    """
    try:
        import importlib

        _storage_base = importlib.import_module("ErisPulse.Core.Bases.storage")
        _storage_base.AsyncBridge().close()
    except Exception:
        pass
    try:
        import importlib

        _config_module = importlib.import_module("ErisPulse.Core.config")
        _config_module.ConfigManager.stop_all_watchers()
    except Exception:
        pass


@pytest.fixture(scope="session", autouse=True)
def _protect_repo_config() -> Generator[None, None, None]:
    """
    会话级备份/还原仓库根 config/config.toml

    问题背景：单测的 ``persist=True`` 写入（scope / overrides ACL、模块启用态
    自动写等）落在进程 cwd 的真实用户配置上且测试结束不清理——残留的 ACL /
    覆写节 / 模块禁用标记会让后续测试运行（以及本地真实开发）被静默改变行为
    （如命令被 ACL 拒绝、模块调用报"未启用"）。

    会话开始备份后**换入空白配置**再跑测试——测试期读写全部落在临时内容上，
    与维护者真实配置彻底隔离（单纯备份还原会在还原时把历史污染原样带回，
    自我延续）。结束还原；开始时不存在的文件在结束时移除。

    {!--< internal-use >!--}
    """
    from ErisPulse.Core.constants import DEFAULT_CONFIG_FILE_PATH

    config_path = Path(DEFAULT_CONFIG_FILE_PATH)
    backup: bytes | None = None
    if config_path.exists():
        backup = config_path.read_bytes()
        # 干净隔离：换入空白配置（框架全部行为走内存默认值），
        # 使测试既读不到历史污染、也不会把污染继续写回真实文件
        config_path.write_bytes(b"")
    yield
    try:
        # 先丢弃未刷盘的脏写入（防止还原后被 atexit/延迟刷盘再次覆盖）
        try:
            import importlib

            _config_pkg = importlib.import_module("ErisPulse.Core.config")
            with _config_pkg.config._lock:
                _config_pkg.config._dirty_keys.clear()
        except Exception:
            pass
        if backup is not None:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_bytes(backup)
        elif config_path.exists():
            config_path.unlink()
    except OSError:
        pass


@pytest.fixture(scope="session", autouse=True)
def _contain_automatic_config_events():
    """
    测试会话内抑制自动来源的配置变更事件广播

    问题背景：每个 ``ConfigManager`` 实例带一条配置文件监视线程，而 ``lifecycle``
    是进程级单例。测试会创建多个实例并写同一个配置文件——任一实例的监视线程 /
    写盘线程看到「非自身写入」的 mtime 变化，就在自己的线程里向全局 lifecycle
    广播 ``config.updated`` / ``config.set``（最多 ``CONFIG_WATCH_INTERVAL_SECS``
    之后）。``config.updated`` 与 ``config.set`` 的订阅方（overrides / scope /
    命令解析参数等）会据此重建运行时状态，广播落进当时恰好在跑的无关用例
    （如刚注册、尚未落盘的 ACL 规则被冲掉），受害用例随线程时钟漂移。

    此 fixture 包裹 ``ConfigManager._emit_config_updated``（``config.updated``
    的唯一自动来源）与 ``LifecycleManager.emit_sync``：自动广播默认丢弃；主线程
    上由用例自身 ``setConfig`` 触发的 ``config.set`` 与直接调用
    ``lifecycle.emit_sync`` 的模拟不受影响。需要验证自动广播的用例请求
    :func:`automatic_config_events` 放行。

    {!--< internal-use >!--}
    """
    import importlib
    import threading

    config_module = importlib.import_module("ErisPulse.Core.config")
    lifecycle_module = importlib.import_module("ErisPulse.Core.lifecycle")
    config_manager_cls = config_module.ConfigManager
    lifecycle_cls = lifecycle_module.LifecycleManager
    original_emit_updated = config_manager_cls._emit_config_updated
    original_emit_sync = lifecycle_cls.emit_sync
    allowed = threading.Event()

    def _emit_config_updated(self, old_config):
        if not allowed.is_set():
            return None
        return original_emit_updated(self, old_config)

    def _emit_sync(self, event, data=None, *, to=None):
        offthread = threading.current_thread() is not threading.main_thread()
        if event == "config.set" and offthread and not allowed.is_set():
            return None
        return original_emit_sync(self, event, data, to=to)

    config_manager_cls._emit_config_updated = _emit_config_updated
    lifecycle_cls.emit_sync = _emit_sync
    try:
        yield allowed
    finally:
        config_manager_cls._emit_config_updated = original_emit_updated
        lifecycle_cls.emit_sync = original_emit_sync


@pytest.fixture
def automatic_config_events(_contain_automatic_config_events) -> Generator[None, None, None]:
    """用例期间放行配置管理器的自动广播（``config.updated`` 与其它线程的 ``config.set``）"""
    _contain_automatic_config_events.set()
    yield
    _contain_automatic_config_events.clear()


@pytest.fixture(scope="function", autouse=True)
def _isolate_i18n_state() -> Generator[None, None, None]:
    """
    隔离 i18n 模块的单例状态，避免测试间互相污染

    问题背景：``I18nManager.set_language`` 会同时修改实例状态 ``_current_lang``
    并写入全局持久化文件 ``~/.erispulse/cli_state.json``。
    若某个测试设置了语言（如 ``set_language("en")``）未还原，后续依赖
    i18n 默认语言的测试（如 router 报错消息的中文匹配）会间歇性失败。

    此 fixture 在每个测试前后快照/还原 i18n 实例状态与全局状态文件。

    {!--< internal-use >!--}
    """
    import json
    from pathlib import Path

    state_path = Path.home() / ".erispulse" / "cli_state.json"
    snapshot_file = state_path.read_bytes() if state_path.exists() else None

    # 快照 i18n 单例的实例状态
    instance_state: dict[str, object] = {}
    try:
        from ErisPulse.Core.i18n import i18n as _i18n

        instance_state = {
            "_current_lang": getattr(_i18n, "_current_lang", None),
            "_detected_lang": getattr(_i18n, "_detected_lang", None),
        }
    except Exception:
        pass

    yield

    # 还原 i18n 实例状态
    try:
        from ErisPulse.Core.i18n import i18n as _i18n

        for k, v in instance_state.items():
            setattr(_i18n, k, v)
    except Exception:
        pass

    # 还原全局状态文件
    try:
        if snapshot_file is not None:
            state_path.write_bytes(snapshot_file)
        elif state_path.exists():
            # 测试前不存在 → 删除测试中创建的文件
            try:
                with state_path.open(encoding="utf-8") as f:
                    data = json.load(f)
                data.pop("language", None)
                if data:
                    with state_path.open("w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                else:
                    state_path.unlink()
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                pass
    except Exception:
        pass


@pytest.fixture(scope="function", autouse=True)
def _isolate_scope_state() -> Generator[None, None, None]:
    """
    隔离 scope 单例的绑定状态，避免测试间互相污染

    问题背景：``scope`` 是进程级单例，绑定树 ``_data`` 决定事件准入（不通过的
    事件在分发入口静默丢弃）与模块过滤；``persist=False`` 的写入另记入运行时
    覆盖层，并在其后的任意配置树重建时重放。用例写入绑定而未还原时，同进程内
    后续用例的事件会被丢弃——CI 以 xdist 分发用例，同一 worker 的下一个用例
    常来自其它文件，「同文件下一个用例的 setup 会重置」不再成立。

    此 fixture 在每个用例前后快照/还原绑定树、持久化镜像、默认放行开关与运行时
    覆盖层，并失效判定缓存。

    {!--< internal-use >!--}
    """
    import copy

    try:
        from ErisPulse.Core.scope import scope as _scope

        snapshot = {
            "_data": copy.deepcopy(_scope._data),
            "_persisted_tree": copy.deepcopy(_scope._persisted_tree),
            # 删除标记按身份判定，不能深拷贝
            "_runtime_overrides": {
                path: value if value is _scope._RUNTIME_DELETED else copy.deepcopy(value)
                for path, value in _scope._runtime_overrides.items()
            },
            "_runtime_owners": dict(_scope._runtime_owners),
            "_default_allow": _scope._default_allow,
        }
    except Exception:
        yield
        return
    yield
    try:
        from ErisPulse.Core.scope import scope as _scope

        # 配置树重建会重新绑定这些容器：在当前对象上原地还原
        for name in ("_data", "_persisted_tree", "_runtime_overrides", "_runtime_owners"):
            container = getattr(_scope, name)
            container.clear()
            container.update(snapshot[name])
        _scope._default_allow = snapshot["_default_allow"]
        _scope._invalidate_cache()
    except Exception:
        pass


@pytest.fixture(scope="function", autouse=True)
def _isolate_background_tasks() -> Generator[None, None, None]:
    """
    隔离后台任务登记表，避免用例间互相污染

    同步上下文（无事件循环）触发的后台发射（如 ``lifecycle.fire``）把协程放入
    进程级待发队列；归属任务表与定时器表同样是进程级单例。用例的事件循环关闭后，
    这些条目既不会完成也不会被移除，后续用例按归属者统计 / 取消任务时会把它们
    计入（精确计数类断言随同 worker 的用例顺序漂移）。

    此 fixture 在每个用例前后快照登记表，用例结束后移除期间新增的条目（待发
    协程就地关闭），用例开始前已存在的条目保持不变。

    {!--< internal-use >!--}
    """
    from ErisPulse.runtime import tasks as _tasks

    with _tasks._PENDING_LOCK:
        pending_before = list(_tasks._PENDING_TASKS)
    with _tasks._OWNER_TABLES_LOCK:
        tasks_before = {owner: set(entries) for owner, entries in _tasks._owner_tasks.items()}
        timers_before = {owner: set(handles) for owner, handles in _tasks._owner_timers.items()}
    background_before = set(_tasks._background_tasks)

    yield

    leaked_pending: list[tuple[Any, str | None]] = []
    with _tasks._PENDING_LOCK:
        remaining = list(_tasks._PENDING_TASKS)
        leaked_pending = [entry for entry in remaining if entry not in pending_before]
        _tasks._PENDING_TASKS.clear()
        _tasks._PENDING_TASKS.extend(entry for entry in remaining if entry in pending_before)
    for awaitable, _owner in leaked_pending:
        _tasks._close_awaitable(awaitable)

    leaked_timers: list[Any] = []
    with _tasks._OWNER_TABLES_LOCK:
        for owner, entries in list(_tasks._owner_tasks.items()):
            if not entries:
                continue
            stale = [entry for entry in entries if entry not in tasks_before.get(owner, ())]
            if stale:
                entries.difference_update(stale)
        for owner, handles in list(_tasks._owner_timers.items()):
            stale_timers = [handle for handle in handles if handle not in timers_before.get(owner, ())]
            if stale_timers:
                handles.difference_update(stale_timers)
                leaked_timers.extend(stale_timers)
    for handle in leaked_timers:
        handle.cancel()
    _tasks._background_tasks.difference_update(
        entry for entry in list(_tasks._background_tasks) if entry not in background_before
    )


# ==================== 命令/事件系统共享清理 ====================


@pytest.fixture
def _clean_event_command_state() -> Generator[None, None, None]:
    """
    命令/事件系统单例状态的共享清理（setup + teardown 对称执行）

    覆盖各命令治理类测试文件 clean_state 的公共核心（命令四表 + 事件处理器
    + 适配器事件通道）；文件特有的增量清理（冷却表 / scope / interaction /
    影子账本等）在各自的 autouse fixture 中引用本 fixture 后追加。

    {!--< internal-use >!--}
    """
    from ErisPulse.Core.adapter import adapter
    from ErisPulse.Core.Event import _clear_all_handlers
    from ErisPulse.Core.Event.command import command as command_handler

    def _clean() -> None:
        _clear_all_handlers()
        command_handler.commands.clear()
        command_handler.aliases.clear()
        command_handler.groups.clear()
        command_handler.permissions.clear()
        adapter._onebot_handlers.clear()
        adapter._raw_handlers.clear()
        adapter._onebot_middlewares.clear()
        adapter._bots.clear()

    _clean()
    yield
    _clean()


# ==================== SDK / 日志 / 网络测试夹具 ====================


@pytest.fixture
async def mock_sdk(clean_environment, test_config_file: Path) -> AsyncGenerator:
    """
    创建模拟的 SDK 实例

    为测试提供一个模拟的 SDK 对象
    """
    from ErisPulse import sdk as _sdk

    # 初始化 SDK
    try:
        success = await _sdk.init()
        if success:
            yield _sdk
            # 反初始化
            await _sdk.uninit()
        else:
            pytest.skip("SDK 初始化失败")
    except Exception as e:
        pytest.skip(f"SDK 初始化异常: {e}")


@pytest.fixture(scope="session")
def test_data_dir(tmp_path_factory) -> Path:
    """
    创建测试数据目录（mock_sdk 链路的临时目录）
    """
    return tmp_path_factory.mktemp("test_data")


@pytest.fixture(scope="session")
def test_config_file(test_data_dir: Path) -> Path:
    """
    创建测试配置文件（mock_sdk 链路使用）
    """
    config_file = test_data_dir / "test_config.toml"
    config_file.write_text("""
[ErisPulse]
[ErisPulse.server]
host = "127.0.0.1"
port = 8888

[ErisPulse.logger]
level = "DEBUG"
log_files = []
memory_limit = 100

[ErisPulse.storage]
max_snapshot = 5

[ErisPulse.framework]
enable_lazy_loading = false

[ErisPulse.modules]
TestModule1 = true
TestModule2 = false

[ErisPulse.adapters]
TestAdapter1 = true
TestAdapter2 = false

[ErisPulse.event]
[ErisPulse.event.command]
prefix = "/"
case_sensitive = false
allow_space_prefix = false

[ErisPulse.event.message]
ignore_self = true
""")
    return config_file


@pytest.fixture(scope="function")
def clean_environment(test_data_dir: Path) -> Generator[None, None, None]:
    """
    清理测试环境（chdir 到临时目录并快照/还原环境变量，mock_sdk 链路使用）
    """
    original_cwd = os.getcwd()
    original_env = os.environ.copy()

    os.chdir(str(test_data_dir))

    yield

    os.chdir(original_cwd)
    os.environ.clear()
    os.environ.update(original_env)


@pytest.fixture
def mock_logger():
    """
    创建模拟日志记录器
    """
    from ErisPulse.Core.logger import Logger

    logger = Logger()
    logger._logger.handlers = []  # 移除所有处理器
    logger._logs = {}
    logger._module_levels = {}

    # 添加内存处理器
    import logging

    class TestHandler(logging.Handler):
        def __init__(self):
            super().__init__()
            self.records = []

        def emit(self, record):
            self.records.append(record)

    handler = TestHandler()
    logger._logger.addHandler(handler)
    logger._test_handler = handler

    return logger


@pytest.fixture
def free_port():
    """
    获取可用的端口号
    """
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("", 0))
        s.listen(1)
        port = s.getsockname()[1]

    return port


# ==================== pytest 配置和钩子 ====================


def pytest_collection_modifyitems(config, items):
    """
    修改测试收集结果：按文件路径 / 测试名自动补标记
    """
    for item in items:
        # 根据文件路径添加标记
        if "test_unit" in str(item.fspath):
            item.add_marker(pytest.mark.unit)
        elif "test_integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)
        elif "test_e2e" in str(item.fspath):
            item.add_marker(pytest.mark.e2e)
        elif "test_perf" in str(item.fspath):
            item.add_marker(pytest.mark.performance)
        elif "test_stress" in str(item.fspath):
            item.add_marker(pytest.mark.stress)

        # 根据测试名称添加标记
        if "adapter" in item.name.lower():
            item.add_marker(pytest.mark.adapter)
        elif "module" in item.name.lower():
            item.add_marker(pytest.mark.module)
        elif "event" in item.name.lower():
            item.add_marker(pytest.mark.event)
        elif "lifecycle" in item.name.lower():
            item.add_marker(pytest.mark.lifecycle)
