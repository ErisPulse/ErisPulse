"""
模块间通信（module.call）单元测试

覆盖协议化 RPC 的核心语义：目标解析与懒唤醒、services 契约白名单、
scope 出站审计（actions.<caller>.call）、owner 归因、超时、服务目录。
"""

import asyncio
import importlib

import pytest

from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Bases.errors import (
    ModuleCallError,
    ModuleCallTimeoutError,
    ModuleError,
    ModuleNotAvailableError,
    ServiceNotProvidedError,
)
from ErisPulse.Core.module import ModuleManager

scope_module = importlib.import_module("ErisPulse.Core.scope")


class _SvcModule(BaseModule):
    """契约模块：get_meta().services 白名单收紧"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        from ErisPulse.Core.Bases import ModuleMeta

        return ModuleMeta(services=["get_value", "echo", "slow", "who_am_i", "standard_doc"])

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    async def standard_doc(self):
        """
        规范多行 docstring 的摘要行

        空行开头 + 参数区……
        """
        return "ok"

    async def get_value(self, n: int = 1):
        """翻倍数值

        更长的 docstring 细节……（只取首行）
        """
        return n * 2

    async def echo(self, x):
        """原样返回输入"""
        return x

    async def slow(self):
        await asyncio.sleep(5)
        return "done"

    async def who_am_i(self):
        from ErisPulse.runtime.context import get_current_owner

        return get_current_owner()

    async def _private(self):
        return "secret"

    def sync_off_contract(self):
        return "hi"


class _DescribedModule(BaseModule):
    """契约含显式 description 的模块"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        from ErisPulse.Core.Bases import ModuleMeta

        return ModuleMeta(
            services=[
                {"name": "translate", "description": "把文本翻译成指定语言"},
                {"name": "no_docstring_method"},
            ]
        )

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    async def translate(self, text, target_lang):
        """docstring 版翻译说明（应被显式 description 覆盖）"""
        return text

    async def no_docstring_method(self):
        """无显式声明时取 docstring 首行"""
        return "x"


class _OpenModule(BaseModule):
    """未声明契约的模块：公开方法可调"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    def sync_hello(self):
        return "hi"


class _ParamModule(BaseModule):
    """服务参数提示：显式 parameters 声明 + docstring :param: 自动推导"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        from ErisPulse.Core.Bases import ModuleMeta

        return ModuleMeta(
            services=[
                {
                    "name": "render",
                    "description": "渲染 HTML",
                    "parameters": {
                        "html": "HTML 文本",
                        "ghost": "签名中不存在的参数（应被过滤）",
                    },
                },
                "doc_only",
            ]
        )

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    async def render(self, html, width=800):
        """渲染 HTML

        :param html: docstring 版 HTML 说明（应被显式声明覆盖）
        :param width: 画布宽度，0 为按内容自适应
        """
        return html

    async def doc_only(self, session_id, n=20):
        """仅靠 docstring 提供参数说明

        :param session_id: 会话 ID
        :param n: 返回条数
        """
        return session_id


class _SyncSvcModule(BaseModule):
    """契约含同步方法的模块"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        from ErisPulse.Core.Bases import ModuleMeta

        return ModuleMeta(services=["sync_ok"])

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True

    def sync_ok(self):
        return "ok"


class _MissingSvcModule(BaseModule):
    """契约声明了不存在方法的模块"""

    def __init__(self, sdk=None):
        self.sdk = sdk

    @staticmethod
    def get_meta():
        from ErisPulse.Core.Bases import ModuleMeta

        return ModuleMeta(services=["nope"])

    async def on_load(self, event):
        return True

    async def on_unload(self, event):
        return True


@pytest.fixture
def manager(tmp_path, monkeypatch):
    """独立 ModuleManager + 每用例独立 cwd

    disable()/enable() 会持久化模块状态到 config/config.toml；
    xdist 多 worker 共享 cwd 时并发写入/还原会互相覆盖启用状态，
    故每用例 chdir 到独立 tmp_path 隔离配置文件。
    """
    from ErisPulse.Core.config import config as _config

    monkeypatch.chdir(tmp_path)
    # config 单例创建时已把 CONFIG_FILE 解析为绝对路径，chdir 不能隔离写入面：
    # 重定向到用例私有文件，避免 disable()/enable() 的持久化状态跨用例/跨 worker 残留
    monkeypatch.setattr(_config, "CONFIG_FILE", str(tmp_path / "config.toml"))
    # 单例内存缓存同样跨用例残留（会把禁用状态带给后续用例）
    with _config._lock:
        _config._cache.clear()
        _config._dirty_keys.clear()
        _config._flush_deadline = None
        _config._last_self_write_mtime = 0.0

    manager = ModuleManager()
    manager._modules.clear()
    manager._module_classes.clear()
    manager._loaded_modules.clear()
    manager._module_info.clear()
    manager._lazy_modules.clear()
    scope_module.scope._data["actions"] = {}
    scope_module.scope._invalidate_cache()
    yield manager
    manager._modules.clear()
    manager._module_classes.clear()
    manager._loaded_modules.clear()
    manager._module_info.clear()
    manager._lazy_modules.clear()
    scope_module.scope._data["actions"] = {}
    scope_module.scope._invalidate_cache()
    try:
        with _config._lock:
            _config._dirty_keys.clear()
            _config._cache.clear()
            _config._flush_deadline = None
    except Exception:
        pass


async def _load(manager, name, cls):
    manager.register(name, cls)
    assert await manager.load(name) is True


# ==================== 异常体系 ====================


class TestExceptionHierarchy:
    def test_hierarchy(self):
        assert issubclass(ModuleCallError, ModuleError)
        assert issubclass(ModuleNotAvailableError, ModuleCallError)
        assert issubclass(ServiceNotProvidedError, ModuleCallError)
        assert issubclass(ModuleCallTimeoutError, ModuleCallError)

    def test_context_attributes(self):
        err = ModuleCallTimeoutError("Svc", "slow", "timeout")
        assert err.module == "Svc"
        assert err.method == "slow"


# ==================== 基础调用 ====================


class TestBasicCall:
    @pytest.mark.asyncio
    async def test_async_method_with_args(self, manager):
        await _load(manager, "Svc", _SvcModule)
        assert await manager.call("Svc", "get_value", 21) == 42
        assert await manager.call("Svc", "echo", "x") == "x"
        assert await manager.call("Svc", "echo", x={"k": 1}) == {"k": 1}

    @pytest.mark.asyncio
    async def test_sync_method_in_contract(self, manager):
        # services 白名单内的同步方法可调
        await _load(manager, "SyncSvc", _SyncSvcModule)
        assert await manager.call("SyncSvc", "sync_ok") == "ok"

    @pytest.mark.asyncio
    async def test_owner_attributed_to_target(self, manager):
        await _load(manager, "Svc", _SvcModule)
        from ErisPulse.runtime.context import current_owner

        token = current_owner.set("Caller")
        try:
            assert await manager.call("Svc", "who_am_i") == "Svc"
        finally:
            current_owner.reset(token)

    @pytest.mark.asyncio
    async def test_timeout(self, manager):
        await _load(manager, "Svc", _SvcModule)
        with pytest.raises(ModuleCallTimeoutError):
            await manager.call("Svc", "slow", timeout=0.05)


# ==================== 目标解析 ====================


class TestTargetResolution:
    @pytest.mark.asyncio
    async def test_not_registered(self, manager):
        with pytest.raises(ModuleNotAvailableError):
            await manager.call("Ghost", "anything")

    @pytest.mark.asyncio
    async def test_disabled(self, manager):
        await _load(manager, "Svc", _SvcModule)
        manager.disable("Svc")
        try:
            with pytest.raises(ModuleNotAvailableError):
                await manager.call("Svc", "get_value")
        finally:
            # 恢复启用态：disable 的落盘写入若残留（配置 watcher 与夹具还原
            # 存在竞态窗口），会让后续 Svc 用例不定时读到「未启用」
            manager.enable("Svc")

    @pytest.mark.asyncio
    async def test_lazy_wakeup(self, manager):
        """注册懒加载代理的模块可被 RPC 唤醒后调用"""
        from ErisPulse import sdk
        from ErisPulse.loaders.module import LazyModule

        manager.register("Svc", _SvcModule)
        proxy = LazyModule("Svc", _SvcModule, sdk, {"meta": {"is_base_module": True}}, manager)
        manager.register_lazy("Svc", proxy)

        # 未加载：通过 RPC 唤醒并调用
        assert await manager.call("Svc", "get_value", 5) == 10
        assert "Svc" in manager._loaded_modules


# ==================== 契约白名单 ====================


class TestProvidesContract:
    @pytest.mark.asyncio
    async def test_outside_whitelist_rejected(self, manager):
        await _load(manager, "Svc", _SvcModule)
        with pytest.raises(ServiceNotProvidedError):
            await manager.call("Svc", "sync_off_contract")

    @pytest.mark.asyncio
    async def test_private_always_rejected(self, manager):
        await _load(manager, "Svc", _SvcModule)
        with pytest.raises(ServiceNotProvidedError):
            await manager.call("Svc", "_private")

    @pytest.mark.asyncio
    async def test_missing_method(self, manager):
        await _load(manager, "Missing", _MissingSvcModule)
        with pytest.raises(ServiceNotProvidedError):
            await manager.call("Missing", "nope")

    @pytest.mark.asyncio
    async def test_open_module_allows_public(self, manager):
        """未声明 provides 的模块：公开方法可调（向后兼容裸属性访问语义）"""
        await _load(manager, "Open", _OpenModule)
        assert await manager.call("Open", "sync_hello") == "hi"

    @pytest.mark.asyncio
    async def test_open_module_still_blocks_private(self, manager):
        await _load(manager, "Open", _OpenModule)
        with pytest.raises(ServiceNotProvidedError):
            await manager.call("Open", "_secret")


# ==================== scope 出站审计 ====================


class TestScopeAudit:
    @pytest.mark.asyncio
    async def test_denied_by_actions(self, manager):
        await _load(manager, "Svc", _SvcModule)
        from ErisPulse.runtime.context import current_owner

        scope_module.scope.set_action("Caller", "call", deny="Svc.get_value")
        token = current_owner.set("Caller")
        try:
            with pytest.raises(ModuleCallError):
                await manager.call("Svc", "get_value")
        finally:
            current_owner.reset(token)

    @pytest.mark.asyncio
    async def test_allowed_within_actions(self, manager):
        await _load(manager, "Svc", _SvcModule)
        from ErisPulse.runtime.context import current_owner

        scope_module.scope.set_action("Caller", "call", allow=["Svc.*"])
        token = current_owner.set("Caller")
        try:
            assert await manager.call("Svc", "get_value", 3) == 6
        finally:
            current_owner.reset(token)

    @pytest.mark.asyncio
    async def test_no_caller_bypasses_audit(self, manager):
        """框架层调用（无 owner）不受出站审计约束"""
        await _load(manager, "Svc", _SvcModule)
        scope_module.scope.set_action("Someone", "call", deny="Svc.get_value")
        assert await manager.call("Svc", "get_value") == 2



# ==================== 服务目录 ====================


class TestServicesDirectory:
    @pytest.mark.asyncio
    async def test_lists_declared_with_signature(self, manager):
        await _load(manager, "Svc", _SvcModule)
        catalog = manager.services()
        assert "Svc" in catalog
        names = [e["name"] for e in catalog["Svc"]]
        assert "get_value" in names
        entry = next(e for e in catalog["Svc"] if e["name"] == "get_value")
        assert "n" in entry["signature"]  # 签名包含参数名

    @pytest.mark.asyncio
    async def test_undeclared_modules_excluded(self, manager):
        """未声明 services 的模块不出现在全量目录中"""
        await _load(manager, "Svc", _SvcModule)
        await _load(manager, "Open", _OpenModule)
        catalog = manager.services()
        assert "Svc" in catalog
        assert "Open" not in catalog

    @pytest.mark.asyncio
    async def test_single_module_query(self, manager):
        await _load(manager, "Svc", _SvcModule)
        await _load(manager, "Open", _OpenModule)
        catalog = manager.services("Svc")
        assert list(catalog.keys()) == ["Svc"]
        # 未声明模块的单查：空结果
        assert manager.services("Open") == {}

    def test_unknown_module(self, manager):
        assert manager.services("Ghost") == {}

    @pytest.mark.asyncio
    async def test_services_in_topology(self, manager):
        await _load(manager, "Svc", _SvcModule)
        await _load(manager, "Open", _OpenModule)
        topology = manager.get_topology()
        assert topology["modules"]["Svc"]["services"] == [
            "echo", "get_value", "slow", "standard_doc", "who_am_i"
        ]
        # 未声明模块 services 为空列表
        assert topology["modules"]["Open"]["services"] == []

    @pytest.mark.asyncio
    async def test_services_description_from_docstring(self, manager):
        """纯名字声明：介绍自动取 docstring 首行"""
        await _load(manager, "Svc", _SvcModule)
        catalog = manager.services("Svc")
        by_name = {e["name"]: e for e in catalog["Svc"]}
        assert by_name["get_value"]["description"] == "翻倍数值"
        assert by_name["echo"]["description"] == "原样返回输入"
        # 空行开头的规范多行 docstring：取第一个非空行
        assert by_name["standard_doc"]["description"] == "规范多行 docstring 的摘要行"

    @pytest.mark.asyncio
    async def test_services_description_explicit_overrides_docstring(self, manager):
        """dict 形态显式声明：description 覆盖 docstring"""
        await _load(manager, "Desc", _DescribedModule)
        catalog = manager.services("Desc")
        by_name = {e["name"]: e for e in catalog["Desc"]}
        assert by_name["translate"]["description"] == "把文本翻译成指定语言"
        # dict 形态但未声明 description → 回退 docstring 首行
        assert by_name["no_docstring_method"]["description"] == "无显式声明时取 docstring 首行"

    @pytest.mark.asyncio
    async def test_services_description_missing_docstring_empty(self, manager):
        """无 docstring 的方法：description 为空串"""
        await _load(manager, "Svc", _SvcModule)
        catalog = manager.services("Svc")
        by_name = {e["name"]: e for e in catalog["Svc"]}
        assert by_name["slow"]["description"] == ""  # slow 无 docstring

    @pytest.mark.asyncio
    async def test_services_description_i18n_resolved(self, manager):
        """description 支持 i18n 字典，目录输出为当前语言文本"""
        await _load(manager, "Svc", _SvcModule)

        # 直接测解析：模拟带 i18n 字典的条目
        desc = manager._service_description(
            "Svc", {"name": "echo", "description": {"i18n": "core.module.call_not_registered", "default": "兜底"}}
        )
        assert desc  # 解析为实际文本而非空
        assert desc != "兜底"  # locale 有该键，用的是翻译而非 default

    @pytest.mark.asyncio
    async def test_contract_uses_declared_names(self, manager):
        """dict 形态声明同样收紧白名单"""
        await _load(manager, "Desc", _DescribedModule)
        assert await manager.call("Desc", "translate", "hi", "zh") == "hi"
        # 白名单外的公开方法被拒（no_docstring_method 不在声明内……在 services 里）
        assert await manager.call("Desc", "no_docstring_method") == "x"

    @pytest.mark.asyncio
    async def test_lazy_declared_module_in_full_directory(self, manager):
        """懒加载（注册未加载）模块声明了服务同样进入全量目录"""
        manager.register("Param", _ParamModule)  # 不 load：无 _module_services 缓存
        catalog = manager.services()
        assert "Param" in catalog
        names = [e["name"] for e in catalog["Param"]]
        assert names == ["render", "doc_only"]
        # 未加载时签名从模块类提取
        entry = next(e for e in catalog["Param"] if e["name"] == "render")
        assert "width" in entry["signature"]

    @pytest.mark.asyncio
    async def test_lazy_undeclared_module_still_excluded(self, manager):
        """懒加载模块未声明 services 时仍不进入全量目录"""
        manager.register("Open", _OpenModule)
        assert manager.services() == {}

    @pytest.mark.asyncio
    async def test_service_parameters_declared_and_docstring(self, manager):
        """参数提示：显式 parameters > docstring :param: 行（按参数合并）"""
        await _load(manager, "Param", _ParamModule)
        by_name = {e["name"]: e for e in manager.services("Param")["Param"]}
        # 显式声明的参数提示
        assert by_name["render"]["parameters"]["html"] == "HTML 文本"
        # 未显式声明的参数自动取 docstring :param: 行
        assert by_name["render"]["parameters"]["width"] == "画布宽度，0 为按内容自适应"
        # 声明了但签名中不存在的参数被过滤
        assert "ghost" not in by_name["render"]["parameters"]
        # 纯名字声明：全部参数来自 docstring
        assert by_name["doc_only"]["parameters"] == {"session_id": "会话 ID", "n": "返回条数"}

    @pytest.mark.asyncio
    async def test_service_parameters_i18n_resolved(self, manager):
        """参数提示支持 i18n 字典，目录输出为当前语言文本"""
        await _load(manager, "Svc", _SvcModule)
        params = manager._service_parameters(
            "Svc",
            {
                "name": "get_value",
                "parameters": {"n": {"i18n": "core.module.call_not_registered", "default": "兜底"}},
            },
        )
        assert params["n"]
        assert params["n"] != "兜底"  # locale 有该键，用的是翻译而非 default

    def test_docstring_params_sphinx_typed_form(self):
        """:param int n: 带类型形态取末位词为参数名"""
        def fn(self, n, verbose=False):
            """
            摘要

            :param int n: 数量
            :param verbose: 是否详细输出
            """
        hints = ModuleManager._docstring_params(fn)
        assert hints == {"n": "数量", "verbose": "是否详细输出"}


# ==================== 冷启动回放 ====================


class _ReplayModule(BaseModule):
    """声明 replay 的模块：加载后回放收件箱最近消息"""

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.received = []

    @staticmethod
    def get_meta():
        from ErisPulse.Core.Bases import ModuleMeta

        return ModuleMeta(services=[])

    @staticmethod
    def get_load_strategy():
        from ErisPulse.loaders import ModuleLoadStrategy

        return ModuleLoadStrategy(lazy_load=False, priority=100, replay="1h")

    async def on_load(self, event):
        from ErisPulse.Core.Event import message

        mod = self

        @message.on_message()
        async def replay_handler(e):
            mod.received.append(e)

        return True

    async def on_unload(self, event):
        return True


class TestColdStartReplay:
    @pytest.fixture(autouse=True)
    def _isolated_transcript(self, monkeypatch, tmp_path):
        """回放数据源（transcript）指向临时数据库，避免全局 DB 脏数据干扰"""
        import importlib as _importlib

        from ErisPulse.Core.storage import StorageManager

        StorageManager._instance = None
        db_path = tmp_path / "replay.db"
        storage_module = _importlib.import_module("ErisPulse.Core.storage")
        transcript_module = _importlib.import_module("ErisPulse.Core.transcript")
        sm = StorageManager.__new__(StorageManager)
        sm.db_path = str(db_path)
        sm._init_db()
        sm._initialized = True
        monkeypatch.setattr(storage_module, "storage", sm)
        monkeypatch.setattr(transcript_module, "storage", sm)
        transcript_module.transcript._table_ready = False
        transcript_module.transcript._buffer.clear()
        transcript_module.transcript._flusher_started = False
        self.transcript = transcript_module.transcript
        yield
        StorageManager._instance = None

    @pytest.mark.asyncio
    async def test_replay_delivers_recent_messages(self, manager):
        from ErisPulse.runtime.context import current_owner

        # 收件箱准备最近消息（隔离的临时库）
        evt = {
            "id": "r1", "time": 1712345678, "type": "message", "detail_type": "group",
            "platform": "onebot11", "self": {"platform": "onebot11", "user_id": "bot_x"},
            "user_id": "u1", "message": [{"type": "text", "data": {"text": "历史消息"}}],
            "alt_message": "历史消息", "group_id": "g1",
        }
        self.transcript.append(evt, "user", "历史消息", event_id="r1", sender="u1")

        # 加载声明 replay 的模块（handler 在 on_load 内注册）
        manager.register("Replayer", _ReplayModule)
        token = current_owner.set("Replayer")
        try:
            assert await manager.load("Replayer") is True
        finally:
            current_owner.reset(token)

        # 回放为后台任务：等待其完成
        import time as _t

        deadline = _t.time() + 5
        inst = manager.get("Replayer")
        while _t.time() < deadline and not inst.received:
            await asyncio.sleep(0.05)

        assert inst.received, "回放事件未送达模块处理器"
        synth = inst.received[0]
        assert synth.get("replayed") is True
        assert synth.get("alt_message") == "历史消息"
        assert synth.get("group_id") == "g1"
        assert synth.get("user_id") == "u1"

    def test_parse_replay_duration(self, manager):
        assert manager._parse_replay_duration("5m") == 300.0
        assert manager._parse_replay_duration("1h") == 3600.0
        assert manager._parse_replay_duration("300") == 300.0

    @pytest.mark.asyncio
    async def test_invalid_replay_skipped(self, manager, caplog):
        manager.register("Svc", _SvcModule)
        # 非法时长不抛异常（模块正常加载）
        await manager._replay_events("Svc", "bogus")
