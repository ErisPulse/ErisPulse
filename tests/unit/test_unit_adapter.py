"""
适配器系统单元测试

测试适配器管理器和基础适配器类的功能
"""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from ErisPulse.Core import router
from ErisPulse.Core.adapter import AdapterManager
from ErisPulse.Core.Bases import BaseAdapter, SendDSL
from ErisPulse.Core.Bases.adapter import RequestDSL
from ErisPulse.Core.config import config
from ErisPulse.Core.i18n import i18n
from ErisPulse.Core.lifecycle import lifecycle

# ==================== 适配器管理器测试 ====================


class TestAdapterManager:
    """适配器管理器测试类"""

    @pytest.fixture
    def manager(self):
        """创建适配器管理器实例"""
        manager = AdapterManager()
        # 清理初始状态
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        manager._onebot_handlers.clear()
        manager._raw_handlers.clear()
        manager._onebot_middlewares.clear()
        return manager

    @pytest.fixture
    def test_adapter_class(self):
        """创建测试适配器类"""

        class TestAdapter(BaseAdapter):
            def __init__(self, sdk=None):
                super().__init__()
                self.sdk = sdk
                self.started = False
                self.shutdown_called = False

            async def start(self):
                self.started = True

            async def shutdown(self):
                self.shutdown_called = True

            async def call_api(self, endpoint: str, **params):
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {"test": True},
                    "message_id": "test_id",
                    "message": "",
                    "test_raw": params,
                }

        return TestAdapter

    # ==================== 注册测试 ====================

    def test_register_adapter_success(self, manager, test_adapter_class):
        """测试成功注册适配器"""
        # 执行
        result = manager.register("test_platform", test_adapter_class, {"version": "1.0.0"})

        # 验证
        assert result is True
        assert "test_platform" in manager._adapters
        assert isinstance(manager._adapters["test_platform"], test_adapter_class)
        assert "test_platform" in manager._adapter_info
        assert manager._adapter_info["test_platform"]["version"] == "1.0.0"

    def test_register_adapter_invalid_class(self, manager):
        """测试注册无效的适配器类"""

        class InvalidAdapter:
            pass

        # 执行和验证
        with pytest.raises(TypeError, match=i18n.t("core.adapter.must_inherit_base")):
            manager.register("invalid", InvalidAdapter)

    def test_register_adapter_duplicate(self, manager, test_adapter_class):
        """测试注册重复的适配器"""
        # 第一次注册
        manager.register("test_platform", test_adapter_class)

        # 第二次注册（覆盖，会记录 warning 日志）
        manager.register("test_platform", test_adapter_class)

        # 验证仍然只有一个实例（因为同一类会复用实例）
        assert len([a for a in manager._adapters.values() if isinstance(a, test_adapter_class)]) == 1

    def test_register_adapter_multiple_platforms_same_class(self, manager, test_adapter_class):
        """测试同一适配器类注册到多个平台"""
        # 注册到多个平台
        manager.register("platform1", test_adapter_class)
        manager.register("platform2", test_adapter_class)

        # 验证
        assert "platform1" in manager._adapters
        assert "platform2" in manager._adapters
        # 验证是同一个实例
        assert manager._adapters["platform1"] is manager._adapters["platform2"]

    def test_register_platform_attributes(self, manager, test_adapter_class):
        """测试平台属性注册"""
        manager.register("Test", test_adapter_class)

        # 验证属性可以通过不同大小写访问
        assert hasattr(manager, "test")
        assert hasattr(manager, "Test")
        assert hasattr(manager, "TEST")
        assert manager.test is manager._adapters["Test"]

    # ==================== 启动和关闭测试 ====================

    @pytest.mark.asyncio
    async def test_startup_all_adapters(self, manager, test_adapter_class):
        """测试启动所有适配器"""
        manager.register("platform1", test_adapter_class)
        manager.register("platform2", test_adapter_class)

        await manager.startup()

        assert len(manager._started_instances) == 0  # 异步，还未完成

    @pytest.mark.asyncio
    async def test_startup_specific_adapters(self, manager, test_adapter_class):
        """测试启动指定的适配器"""
        manager.register("platform1", test_adapter_class)
        manager.register("platform2", test_adapter_class)

        await manager.startup(["platform1"])

    @pytest.mark.asyncio
    async def test_startup_nonexistent_platform(self, manager):
        """测试启动不存在的平台"""
        await manager.startup(["nonexistent"])
        assert "nonexistent" not in manager._adapters

    @pytest.mark.asyncio
    async def test_shutdown_all_adapters(self, manager, test_adapter_class):
        """测试关闭所有适配器"""
        # 注册并启动适配器
        manager.register("platform1", test_adapter_class)
        adapter1 = manager._adapters["platform1"]
        adapter1.started = True

        manager.register("platform2", test_adapter_class)
        adapter2 = manager._adapters["platform2"]
        adapter2.started = True

        manager._started_instances.add(adapter1)

        # Mock router
        with patch.object(router, "stop"):
            # 执行
            await manager.shutdown()

            # 验证所有适配器已关闭（adapter1 和 adapter2 是同一个实例）
            assert adapter1.shutdown_called
            # 注意：由于同一类会复用实例，started_instances 只有一个实例
            assert len(manager._started_instances) == 0

    # ==================== 配置管理测试 ====================

    def test_adapter_exists(self, manager, test_adapter_class):
        """测试检查适配器是否存在"""
        # Mock config
        with patch.object(config, "getConfig", return_value={}):
            # 注册并检查
            manager.register("test_platform", test_adapter_class)

            # 验证
            assert manager.exists("test_platform") is True
            assert manager.exists("nonexistent") is False

    def test_adapter_is_enabled(self, manager):
        """测试检查适配器是否启用"""
        with patch.object(config, "getConfig") as mock_get, patch.object(config, "setConfig") as mock_set:
            # 启用状态
            mock_get.return_value = True
            assert manager.is_enabled("test_platform") is True

            # 禁用状态
            mock_get.return_value = False
            assert manager.is_enabled("test_platform") is False

            # 未配置状态 - 默认启用并自动写入配置
            mock_get.return_value = None
            assert manager.is_enabled("test_platform") is True
            mock_set.assert_called_once()

    def test_adapter_enable(self, manager, test_adapter_class):
        """测试启用适配器"""
        # 先注册适配器
        manager.register("test_platform", test_adapter_class)

        with patch.object(config, "setConfig") as mock_set:
            # 执行
            result = manager.enable("test_platform")

            # 验证
            assert result is True
            mock_set.assert_called_once_with("ErisPulse.adapters.status.test_platform", True, immediate=True)

    def test_adapter_disable(self, manager, test_adapter_class):
        """测试禁用适配器"""
        # 先注册适配器
        manager.register("test_platform", test_adapter_class)

        with patch.object(config, "setConfig") as mock_set:
            # 执行
            result = manager.disable("test_platform")

            # 验证
            assert result is True
            mock_set.assert_called_once_with("ErisPulse.adapters.status.test_platform", False, immediate=True)

    def test_unregister_adapter(self, manager, test_adapter_class):
        """测试取消注册适配器"""
        # 注册适配器
        manager.register("Test", test_adapter_class)
        assert "Test" in manager._adapters

        # 执行取消注册
        result = manager.unregister("Test")

        # 验证
        assert result is True
        assert "Test" not in manager._adapters
        assert not hasattr(manager, "test")
        assert not hasattr(manager, "Test")

    # ==================== 工具方法测试 ====================

    def test_get_adapter(self, manager, test_adapter_class):
        """测试获取适配器实例"""
        manager.register("test_platform", test_adapter_class)

        # 执行
        adapter = manager.get("test_platform")

        # 验证
        assert adapter is not None
        assert isinstance(adapter, test_adapter_class)

    def test_get_adapter_case_insensitive(self, manager, test_adapter_class):
        """测试获取适配器（大小写不敏感）"""
        manager.register("TestPlatform", test_adapter_class)

        # 验证不同大小写都能获取
        assert manager.get("testplatform") is not None
        assert manager.get("TESTPLATFORM") is not None
        assert manager.get("TestPlatform") is not None

    def test_get_adapter_nonexistent(self, manager):
        """测试获取不存在的适配器"""
        adapter = manager.get("nonexistent")
        assert adapter is None

    def test_platforms_property(self, manager, test_adapter_class):
        """测试获取所有平台列表"""
        manager.register("platform1", test_adapter_class)
        manager.register("platform2", test_adapter_class)

        # 执行
        platforms = manager.platforms

        # 验证
        assert "platform1" in platforms
        assert "platform2" in platforms
        assert len(platforms) == 2

    def test_list_sends(self, manager, test_adapter_class):
        """测试列出支持的发送方法"""
        # 注册适配器
        manager.register("test_platform", test_adapter_class)

        # 执行
        methods = manager.list_sends("test_platform")

        # 验证 - 应该包含Example方法（从BaseAdapter.Send继承），但不包含基类方法
        assert "Example" in methods
        # 验证不包含基类方法
        assert "To" not in methods
        assert "Using" not in methods
        assert "Account" not in methods
        assert "At" not in methods
        assert "Reply" not in methods
        assert "AtAll" not in methods

    def test_list_sends_nonexistent_platform(self, manager):
        """测试列出不存在平台的方法"""
        # 执行和验证
        with pytest.raises(
            ValueError,
            match=i18n.t("core.adapter.platform_not_exist", platform="nonexistent"),
        ):
            manager.list_sends("nonexistent")

    def test_send_info(self, manager, test_adapter_class):
        """测试获取发送方法详情"""
        # 注册适配器
        manager.register("test_platform", test_adapter_class)

        # 执行
        info = manager.send_info("test_platform", "Example")

        # 验证基本信息
        assert info["name"] == "Example"
        assert "Awaitable" in info["return_type"]
        assert "Any" in info["return_type"]
        assert "示例消息发送方法" in info["docstring"]

        # 验证参数信息
        parameters = info["parameters"]
        assert len(parameters) == 1
        assert parameters[0]["name"] == "text"
        assert "str" in parameters[0]["type"]
        assert "str" in parameters[0]["annotation"]
        assert parameters[0]["default"] is None

    def test_send_info_nonexistent_platform(self, manager):
        """测试获取不存在平台的方法详情"""
        # 执行和验证
        with pytest.raises(
            ValueError,
            match=i18n.t("core.adapter.platform_not_exist", platform="nonexistent"),
        ):
            manager.send_info("nonexistent", "Example")

    def test_send_info_nonexistent_method(self, manager, test_adapter_class):
        """测试获取不存在方法的详情"""
        # 注册适配器
        manager.register("test_platform", test_adapter_class)

        # 执行和验证
        with pytest.raises(
            ValueError,
            match=i18n.t("core.adapter.method_not_exist", method="NonexistentMethod"),
        ):
            manager.send_info("test_platform", "NonexistentMethod")

    def test_contains_operator(self, manager, test_adapter_class):
        """测试包含操作符"""
        with patch.object(config, "getConfig", return_value=True):
            # 启用的适配器（先注册）
            with patch.object(config, "setConfig"):
                manager.register("enabled", test_adapter_class)
                assert "enabled" in manager

            # 禁用的适配器
            with patch.object(config, "getConfig", return_value=False):
                assert "disabled" not in manager

            # 不存在的适配器
            assert "nonexistent" not in manager

    # ==================== 事件处理测试 ====================

    def test_register_onebot_handler(self, manager):
        """测试注册OneBot12事件处理器"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        # 验证处理器已注册
        assert "message" in manager._onebot_handlers
        assert len(manager._onebot_handlers["message"]) == 1

    def test_register_raw_handler(self, manager):
        """测试注册原生事件处理器"""
        handler_called = []

        @manager.on("test_event", raw=True, platform="test_platform")
        async def handler(data):
            handler_called.append(data)

        # 验证处理器已注册
        assert "test_event" in manager._raw_handlers
        assert len(manager._raw_handlers["test_event"]) == 1

    def test_register_middleware(self, manager):
        """测试注册中间件"""
        middleware_called = []

        @manager.middleware
        async def middleware(data):
            middleware_called.append(data)
            return data

        # 验证中间件已注册
        assert len(manager._onebot_middlewares) == 1
        assert middleware_called == []

    @pytest.mark.asyncio
    async def test_emit_onebot_event(self, manager):
        """测试提交OneBot12标准事件"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        # 提交事件
        event_data = {
            "id": "test_123",
            "time": 1234567890,
            "type": "message",
            "detail_type": "private",
            "platform": "test",
            "self": {"platform": "test", "user_id": "bot_123"},
            "message": [{"type": "text", "data": {"text": "test"}}],
        }

        await manager.emit(event_data)
        await asyncio.sleep(0)

        # 验证处理器被调用
        assert len(handler_called) == 1
        assert handler_called[0] == event_data

    @pytest.mark.asyncio
    async def test_emit_raw_event(self, manager):
        """测试提交原生事件"""
        handler_called = []

        @manager.on("test_raw_event", raw=True, platform="test")
        async def handler(data):
            handler_called.append(data)

        # 提交事件
        event_data = {
            "id": "test_123",
            "time": 1234567890,
            "type": "message",
            "platform": "test",
            "self": {"platform": "test", "user_id": "bot_123"},
            "test_raw": {"raw_data": "test"},
            "test_raw_type": "test_raw_event",
        }

        await manager.emit(event_data)
        await asyncio.sleep(0)

        # 验证原生处理器被调用
        assert len(handler_called) == 1
        assert handler_called[0] == event_data["test_raw"]

    @pytest.mark.asyncio
    async def test_emit_with_middleware(self, manager):
        """测试事件经过中间件处理"""
        middleware_data = []
        handler_data = []

        @manager.middleware
        async def middleware(data):
            middleware_data.append(data)
            data["middleware_added"] = True
            return data

        @manager.on("message")
        async def handler(data):
            handler_data.append(data)

        # 提交事件
        event_data = {
            "id": "test_123",
            "type": "message",
            "platform": "test",
            "self": {"platform": "test", "user_id": "bot_123"},
            "message": [],
        }

        await manager.emit(event_data)
        await asyncio.sleep(0)

        # 验证中间件和处理器都被调用
        assert len(middleware_data) == 1
        assert len(handler_data) == 1
        assert handler_data[0]["middleware_added"] is True


class TestMiddlewareVeto:
    """中间件事件否决权（显式返回 False 丢弃事件；None / dict 语义不变）"""

    @pytest.fixture
    def manager(self):
        """创建适配器管理器实例"""
        manager = AdapterManager()
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        manager._onebot_handlers.clear()
        manager._raw_handlers.clear()
        manager._onebot_middlewares.clear()
        return manager

    @staticmethod
    def _event():
        return {
            "id": "veto_1",
            "type": "message",
            "platform": "test",
            "self": {"platform": "test", "user_id": "bot_123"},
            "message": [],
        }

    @pytest.mark.asyncio
    async def test_false_drops_event(self, manager):
        """返回 False → 事件被丢弃，不进入任何处理器（含通配符）"""
        middleware_seen, handler_seen = [], []

        @manager.middleware
        async def firewall(data):
            middleware_seen.append(data)
            return False

        @manager.on("message")
        async def handler(data):
            handler_seen.append(data)

        @manager.on("*")
        async def wildcard(data):
            handler_seen.append(("wildcard", data))

        await manager.emit(self._event())
        await asyncio.sleep(0.05)

        assert len(middleware_seen) == 1
        assert handler_seen == []

    @pytest.mark.asyncio
    async def test_veto_fires_blocked_hook(self, manager):
        """否决触发 adapter.event.blocked 钩子（携带中间件名与完整事件）"""
        blocked, handler_seen = [], []

        async def on_blocked(data):
            blocked.append(data)

        lifecycle.register("adapter.event.blocked", on_blocked)
        try:

            @manager.middleware
            async def firewall(data):
                return False

            @manager.on("message")
            async def handler(data):
                handler_seen.append(data)

            await manager.emit(self._event())
            await asyncio.sleep(0.05)
        finally:
            lifecycle.unregister("adapter.event.blocked", on_blocked)

        assert handler_seen == []
        assert len(blocked) == 1
        assert blocked[0]["middleware"] == firewall.__qualname__
        assert blocked[0]["event_type"] == "message"
        assert blocked[0]["platform"] == "test"
        assert blocked[0]["event"]["id"] == "veto_1"

    @pytest.mark.asyncio
    async def test_veto_stops_middleware_chain(self, manager):
        """否决后链上后续中间件不再执行"""
        later_seen, handler_seen = [], []

        @manager.middleware
        async def first(data):
            return False

        @manager.middleware
        async def second(data):
            later_seen.append(data)
            return data

        @manager.on("message")
        async def handler(data):
            handler_seen.append(data)

        await manager.emit(self._event())
        await asyncio.sleep(0.05)

        assert later_seen == []
        assert handler_seen == []

    @pytest.mark.asyncio
    async def test_none_keeps_payload_unchanged(self, manager):
        """返回 None → 放行且载荷不变（现有语义）"""
        handler_seen = []

        @manager.middleware
        async def passthrough(data):
            return None

        @manager.on("message")
        async def handler(data):
            handler_seen.append(data)

        event = self._event()
        event["marker"] = "keep"
        await manager.emit(event)
        await asyncio.sleep(0.05)

        assert len(handler_seen) == 1
        assert handler_seen[0]["marker"] == "keep"

    @pytest.mark.asyncio
    async def test_false_value_not_triggered_by_falsy_data(self, manager):
        """只有显式 False 才否决：空 dict / 0 / "" 等 falsy 返回值不否决"""
        handler_seen = []

        @manager.middleware
        async def returns_empty_dict(data):
            return {}  # falsy 但不是 False → 按改写处理（替换为空 dict）

        @manager.on("message")
        async def handler(data):
            handler_seen.append(data)

        await manager.emit(self._event())
        await asyncio.sleep(0.05)

        assert len(handler_seen) == 1
        assert handler_seen[0] == {}  # 空 dict 作为新载荷进入处理器（历史行为）


class TestEventDedupe:
    """事件幂等去重（ErisPulse.framework.event_dedupe）"""

    @pytest.fixture
    def dedupe_on(self):
        from ErisPulse.Core.adapter import adapter

        saved = adapter._event_dedupe_enabled
        adapter._event_dedupe_enabled = True
        adapter._seen_event_ids.clear()
        yield adapter
        adapter._event_dedupe_enabled = saved
        adapter._seen_event_ids.clear()

    @pytest.mark.asyncio
    async def test_duplicate_event_dropped(self, dedupe_on):
        import asyncio

        received = []

        @dedupe_on.on("message")
        async def h(e):
            received.append(e.get("id"))

        evt = {"id": "dup-x", "platform": "onebot11", "type": "message",
               "detail_type": "private", "user_id": "u1",
               "self": {"user_id": "b1"}, "message": [], "alt_message": "m"}
        await dedupe_on.emit(dict(evt))
        await asyncio.sleep(0.05)
        await dedupe_on.emit(dict(evt))  # 同 id 重推
        await asyncio.sleep(0.05)
        assert received == ["dup-x"]

    def test_lru_capacity_eviction(self, dedupe_on):
        from ErisPulse.Core.constants import DEFAULT_EVENT_DEDUPE_CAPACITY

        # 填满容量后最早的记录被淘汰（不再判重）
        for i in range(DEFAULT_EVENT_DEDUPE_CAPACITY + 10):
            dedupe_on._is_duplicate_event(f"evt-{i}", "test")
        assert dedupe_on._is_duplicate_event("evt-0", "test") is False  # 已淘汰
        assert dedupe_on._is_duplicate_event(f"evt-{DEFAULT_EVENT_DEDUPE_CAPACITY + 9}", "test") is True

    @pytest.mark.asyncio
    async def test_cross_platform_same_id_not_deduped(self, dedupe_on):
        """键带平台维度：不同平台的原生数值 id 碰撞时不互吞"""
        import asyncio

        received = []

        @dedupe_on.on("message")
        async def h(e):
            received.append((e.get("platform"), e.get("id")))

        base = {"id": "9001", "type": "message", "detail_type": "private",
                "user_id": "u1", "self": {"user_id": "b1"}, "message": [],
                "alt_message": "m"}
        await dedupe_on.emit({**base, "platform": "onebot11"})
        await dedupe_on.emit({**base, "platform": "yunhu"})
        await asyncio.sleep(0.05)
        assert sorted(received) == [("onebot11", "9001"), ("yunhu", "9001")]

    @pytest.mark.asyncio
    async def test_disabled_allows_duplicates(self):
        import asyncio

        from ErisPulse.Core.adapter import adapter

        received = []

        @adapter.on("message")
        async def h2(e):
            received.append(e.get("id"))

        evt = {"id": "dup-y", "platform": "onebot11", "type": "message",
               "detail_type": "private", "user_id": "u1",
               "self": {"user_id": "b1"}, "message": [], "alt_message": "m"}
        # conftest fixture 已禁用：同 id 两次都分发
        await adapter.emit(dict(evt))
        await asyncio.sleep(0.05)
        await adapter.emit(dict(evt))
        await asyncio.sleep(0.05)
        assert received == ["dup-y", "dup-y"]


# ==================== SendDSL 测试 ====================


class TestSendDSL:
    """消息发送DSL测试类"""

    @pytest.fixture
    def base_adapter(self):
        """创建基础适配器"""

        class TestAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {},
                    "message_id": "test_id",
                }

        return TestAdapter()

    def test_send_dsl_initialization(self, base_adapter):
        """测试SendDSL初始化"""
        send_dsl = SendDSL(base_adapter, "user", "123", None)

        assert send_dsl._adapter is base_adapter
        assert send_dsl._target_type == "user"
        assert send_dsl._target_id == "123"
        assert send_dsl._account_id is None

    def test_send_dsl_to_method(self, base_adapter):
        """测试To方法"""
        send_dsl = SendDSL(base_adapter)

        # 设置目标
        result = send_dsl.To("group", "456")

        assert result._target_type == "group"
        assert result._target_id == "456"
        assert result._target_to == "456"

    def test_send_dsl_to_single_arg(self, base_adapter):
        """测试To方法单参数"""
        send_dsl = SendDSL(base_adapter)

        # 只传ID
        result = send_dsl.To("789")

        assert result._target_to == "789"

    def test_send_dsl_using_method(self, base_adapter):
        """测试Using方法"""
        send_dsl = SendDSL(base_adapter)

        # 设置账号
        result = send_dsl.Using("account_123")

        assert result._account_id == "account_123"

    def test_send_dsl_chaining(self, base_adapter):
        """测试链式调用"""
        send_dsl = SendDSL(base_adapter)

        # 链式调用
        result = send_dsl.Using("account_1").To("user", "123")

        assert result._account_id == "account_1"
        assert result._target_type == "user"
        assert result._target_id == "123"


# ==================== BaseAdapter 测试 ====================


class TestBaseAdapter:
    """基础适配器测试类"""

    @pytest.fixture
    def concrete_adapter(self):
        """创建具体适配器"""

        class ConcreteAdapter(BaseAdapter):
            def __init__(self):
                super().__init__()
                self.initialized = False
                self.started = False
                self.shutdown_called = False

            async def start(self):
                self.started = True

            async def shutdown(self):
                self.shutdown_called = True

            async def call_api(self, endpoint: str, **params):
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {"endpoint": endpoint},
                    "message_id": "test_id",
                }

        return ConcreteAdapter()

    def test_adapter_has_send_dsl(self, concrete_adapter):
        """测试适配器有Send DSL"""
        assert hasattr(concrete_adapter, "Send")
        assert isinstance(concrete_adapter.Send, SendDSL)

    def test_send_dsl_adapter_reference(self, concrete_adapter):
        """测试Send DSL引用适配器"""
        assert concrete_adapter.Send._adapter is concrete_adapter

    @pytest.mark.asyncio
    async def test_adapter_send_method(self, concrete_adapter):
        """测试send便捷方法"""
        task = concrete_adapter.send("user", "123", "test message", method="Example")

        # 验证返回的是Task
        import asyncio

        assert isinstance(task, asyncio.Task)

    def test_abstract_methods_not_implemented(self):
        """测试抽象方法未实现会抛出异常"""

        class IncompleteAdapter(BaseAdapter):
            pass

        # 使用 ABC，无法实例化未实现抽象方法的类
        with pytest.raises(TypeError, match="Can't instantiate abstract class"):
            IncompleteAdapter()

    # ==================== _resolve_account 测试 ====================

    def test_resolve_account_single_adapter_no_config_class(self):
        """未声明 AccountConfigClass 的单账户适配器返回 (None, None)"""

        class SingleAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = None

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        adapter = SingleAdapter()
        name, cfg = adapter._resolve_account()
        assert name is None
        assert cfg is None

    def test_resolve_account_multi_adapter_returns_first_enabled(self):
        """多账户适配器返回第一个启用的账户"""
        from dataclasses import dataclass

        @dataclass
        class BotConfig:
            bot_id: str = ""
            enabled: bool = True
            token: str = ""

        class MultiAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        adapter = MultiAdapter()
        # 模拟适配器加载后的账户数据
        adapter._accounts_data = {
            "default": BotConfig(bot_id="123", enabled=True, token="abc"),
            "disabled": BotConfig(bot_id="456", enabled=False, token="def"),
        }

        name, cfg = adapter._resolve_account()
        assert name == "default"
        assert cfg.bot_id == "123"

    def test_resolve_account_by_name(self):
        """按账户名解析账户"""
        from dataclasses import dataclass

        @dataclass
        class BotConfig:
            bot_id: str = ""
            enabled: bool = True
            token: str = ""

        class MultiAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        adapter = MultiAdapter()
        adapter._accounts_data = {
            "default": BotConfig(bot_id="123", enabled=True, token="abc"),
            "second": BotConfig(bot_id="456", enabled=True, token="def"),
        }

        name, cfg = adapter._resolve_account("second")
        assert name == "second"
        assert cfg.bot_id == "456"

    def test_resolve_account_by_bot_id(self):
        """按 bot_id 字段解析账户"""
        from dataclasses import dataclass

        @dataclass
        class BotConfig:
            bot_id: str = ""
            enabled: bool = True
            token: str = ""

        class MultiAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        adapter = MultiAdapter()
        adapter._accounts_data = {
            "default": BotConfig(bot_id="123", enabled=True, token="abc"),
            "second": BotConfig(bot_id="456", enabled=True, token="def"),
        }

        name, cfg = adapter._resolve_account("456")
        assert name == "second"
        assert cfg.token == "def"

    def test_resolve_account_not_found_raises(self):
        """未找到账户时抛出 ValueError"""
        from dataclasses import dataclass

        @dataclass
        class BotConfig:
            bot_id: str = ""
            enabled: bool = True
            token: str = ""

        class MultiAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        adapter = MultiAdapter()
        adapter._accounts_data = {
            "default": BotConfig(bot_id="123", enabled=False, token="abc"),
        }

        # 断言稳定参数（account_id），不依赖运行语言的本地化文案
        with pytest.raises(ValueError, match="account_id"):
            adapter._resolve_account()

    def test_resolve_account_no_enabled_raises(self):
        """所有账户都禁用时抛出 ValueError"""
        from dataclasses import dataclass

        @dataclass
        class BotConfig:
            bot_id: str = ""
            enabled: bool = True
            token: str = ""

        class MultiAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        adapter = MultiAdapter()
        adapter._accounts_data = {
            "default": BotConfig(bot_id="123", enabled=False, token="abc"),
            "second": BotConfig(bot_id="456", enabled=False, token="def"),
        }

        # 断言稳定参数（account_id），不依赖运行语言的本地化文案
        with pytest.raises(ValueError, match="account_id"):
            adapter._resolve_account()

    def test_resolve_account_adapter_override_accounts_data(self):
        """适配器覆写后直接设置 _accounts_data 的场景（向后兼容）"""
        from dataclasses import dataclass

        @dataclass
        class BotConfig:
            bot_id: str = ""
            enabled: bool = True
            token: str = ""

        class CustomAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            def __init__(self):
                super().__init__()
                # 模拟适配器覆写 _load_accounts 后填充自定义数据
                self._accounts_data = {
                    "custom": BotConfig(bot_id="custom_999", enabled=True, token="xyz"),
                }

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        adapter = CustomAdapter()
        name, cfg = adapter._resolve_account()
        assert name == "custom"
        assert cfg.bot_id == "custom_999"

    def test_resolve_account_unresolved_falls_back_with_warning(self):
        """显式 account_id 无法解析时回退首个启用账户，并记录 WARNING"""
        from dataclasses import dataclass

        @dataclass
        class BotConfig:
            enabled: bool = True
            token: str = ""

        class NoAliasAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        adapter = NoAliasAdapter()
        adapter._accounts_data = {
            "first": BotConfig(enabled=True, token="t1"),
            "second": BotConfig(enabled=True, token="t2"),
        }
        warnings: list[str] = []
        adapter._get_logger = lambda: Mock(
            warning=lambda message, *args, **kwargs: warnings.append(message)
        )

        name, _ = adapter._resolve_account("999")
        assert name == "first"
        assert len(warnings) == 1
        assert "account_id=999" in warnings[0]


# ==================== SendDSL Raw_ob12 测试 ====================


class TestSendDSLRawMethods:
    """SendDSL Raw_ob12 方法测试类"""

    @pytest.fixture
    def base_adapter(self):
        """创建基础适配器（未重写 Raw_ob12）"""

        class TestAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {},
                    "message_id": "test_id",
                }

        return TestAdapter()

    @pytest.mark.asyncio
    async def test_raw_ob12_default_returns_error_response(self, base_adapter):
        """测试未重写 Raw_ob12 时返回标准错误响应"""
        send = SendDSL(base_adapter, "user", "123", None)
        result = await send.Raw_ob12([{"type": "text", "data": {"text": "hi"}}])
        assert result is not None
        assert result["status"] == "failed"
        assert result["retcode"] == 10002
        assert "Raw_ob12" in result["message"]
        assert result["data"] is None
        assert result["message_id"] == ""

    @pytest.mark.asyncio
    async def test_raw_ob12_default_logs_error(self, base_adapter):
        """测试未重写 Raw_ob12 时记录错误日志"""
        # hoist 后 logger 在 Bases.adapter 命名空间顶层查找；patch 其查找点
        with patch("ErisPulse.Core.Bases.adapter.logger") as mock_logger:
            send = SendDSL(base_adapter, "user", "123", None)
            await send.Raw_ob12([{"type": "text", "data": {"text": "hi"}}])
            mock_logger.error.assert_called_once()

    @pytest.mark.asyncio
    async def test_location_builds_baseline_segment(self, base_adapter):
        """Location 构造 OneBot12 基线 location 段（经 Raw_ob12 发送）"""
        captured: list = []

        class CapturingAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "m1"}

            class Send(BaseAdapter.Send):
                async def Raw_ob12(self, message, **kwargs):
                    captured.append(message)
                    return await self._adapter.call_api("send_message")

        adapter = CapturingAdapter()
        send = adapter.Send.To("group", "123")
        await send.Location(39.9, 116.4, title="北京", content="东城区")
        assert captured[0] == [
            {
                "type": "location",
                "data": {
                    "latitude": 39.9,
                    "longitude": 116.4,
                    "title": "北京",
                    "content": "东城区",
                },
            }
        ]

    @pytest.mark.asyncio
    async def test_location_omits_empty_title_and_content(self, base_adapter):
        """Location 的 title/content 缺省时不进 data"""
        captured: list = []

        class CapturingAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "m1"}

            class Send(BaseAdapter.Send):
                async def Raw_ob12(self, message, **kwargs):
                    captured.append(message)
                    return await self._adapter.call_api("send_message")

        adapter = CapturingAdapter()
        send = adapter.Send.To("group", "123")
        await send.Location(39.9, 116.4)
        assert captured[0][0]["data"] == {"latitude": 39.9, "longitude": 116.4}

    @pytest.mark.asyncio
    async def test_raw_ob12_with_overridden(self):
        """测试重写 Raw_ob12 后正常返回 Task 并可 await"""
        import asyncio

        class CustomAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "id"}

            class Send(BaseAdapter.Send):
                def Raw_ob12(self, message, **kwargs):
                    async def _do():
                        return await self._adapter.call_api("/send", message=message)

                    return asyncio.create_task(_do())

        adapter = CustomAdapter()
        send = adapter.Send.To("user", "123")
        result = await send.Raw_ob12([{"type": "text", "data": {"text": "hi"}}])
        assert result["status"] == "ok"

    @pytest.mark.asyncio
    async def test_raw_ob12_overridden_awaitable(self):
        """测试重写的 Raw_ob12 可以 await 并返回结果"""

        class CustomAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "id"}

            class Send(BaseAdapter.Send):
                def Raw_ob12(self, message, **kwargs):
                    import asyncio

                    async def _do():
                        return await self._adapter.call_api("/send", message=message)

                    return asyncio.create_task(_do())

        adapter = CustomAdapter()
        result = await adapter.Send.To("user", "123").Raw_ob12([{"type": "text", "data": {"text": "hi"}}])
        assert result["status"] == "ok"
        assert result["message_id"] == "id"

    @pytest.mark.asyncio
    async def test_raw_ob12_accepts_dict_input(self):
        """测试 Raw_ob12 接受单个 dict 输入"""

        class CustomAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "id"}

            class Send(BaseAdapter.Send):
                def Raw_ob12(self, message, **kwargs):
                    import asyncio

                    # 记录收到的 message 类型
                    self._received_type = type(message).__name__

                    async def _do():
                        return {}

                    return asyncio.create_task(_do())

        adapter = CustomAdapter()
        send = adapter.Send.To("user", "123")
        await send.Raw_ob12({"type": "text", "data": {"text": "hi"}})
        # 基类会将 dict 包装为 list
        assert hasattr(send, "_received_type")

    @pytest.mark.asyncio
    async def test_raw_ob12_with_message_builder(self):
        """测试 Raw_ob12 配合 MessageBuilder 使用"""
        import asyncio

        from ErisPulse.Core.Event.message_builder import MessageBuilder

        captured_segments = []

        class CustomAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "id"}

            class Send(BaseAdapter.Send):
                def Raw_ob12(self, message, **kwargs):
                    captured_segments.append(message)

                    async def _do():
                        return {}

                    return asyncio.create_task(_do())

        adapter = CustomAdapter()
        segments = MessageBuilder().text("Hi").mention("123").image("url").build()
        await adapter.Send.To("group", "456").Raw_ob12(segments)

        assert len(captured_segments) == 1
        assert len(captured_segments[0]) == 3
        assert captured_segments[0][0]["type"] == "text"
        assert captured_segments[0][1]["type"] == "mention"
        assert captured_segments[0][2]["type"] == "image"

    @pytest.mark.asyncio
    async def test_standard_methods_delegate_to_raw_ob12(self):
        """测试标准方法（Text/Image）委托给 Raw_ob12 时行为一致"""
        import asyncio

        calls = []

        class CustomAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "id"}

            class Send(BaseAdapter.Send):
                def Raw_ob12(self, message, **kwargs):
                    calls.append(message)

                    async def _do():
                        return {}

                    return asyncio.create_task(_do())

                def Text(self, text: str):
                    return self.Raw_ob12([{"type": "text", "data": {"text": text}}])

        adapter = CustomAdapter()
        # 通过 Text 方法发送
        await adapter.Send.To("user", "123").Text("Hello")
        # 直接调用 Raw_ob12
        await adapter.Send.To("user", "123").Raw_ob12([{"type": "text", "data": {"text": "Hello"}}])

        assert len(calls) == 2
        assert calls[0] == calls[1]


# ==================== Bot 状态追踪测试 ====================


class TestBotStatusTracking:
    """Bot 状态追踪测试类"""

    @pytest.fixture
    def manager(self):
        """创建适配器管理器实例"""
        manager = AdapterManager()
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        manager._onebot_handlers.clear()
        manager._raw_handlers.clear()
        manager._onebot_middlewares.clear()
        manager._bots.clear()
        return manager

    @pytest.fixture
    def test_adapter_class(self):
        """创建测试适配器类"""

        class TestAdapter(BaseAdapter):
            def __init__(self, sdk=None):
                super().__init__()
                self.sdk = sdk

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {},
                    "message_id": "test_id",
                }

        return TestAdapter

    # ==================== meta connect 事件测试 ====================

    @pytest.mark.asyncio
    async def test_meta_connect_registers_bot(self, manager):
        """测试 meta connect 事件注册 Bot"""
        event = {
            "id": "1",
            "time": 1712345678,
            "type": "meta",
            "detail_type": "connect",
            "platform": "telegram",
            "self": {
                "platform": "telegram",
                "user_id": "123456",
                "user_name": "TestBot",
                "avatar": "https://example.com/avatar.jpg",
            },
        }

        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            await manager.emit(event)
            await asyncio.sleep(0)

        # 验证 Bot 已注册
        bot_info = manager.get_bot_info("telegram", "123456")
        assert bot_info is not None
        assert bot_info["status"] == "online"
        assert bot_info["info"]["user_name"] == "TestBot"
        assert bot_info["info"]["avatar"] == "https://example.com/avatar.jpg"

    @pytest.mark.asyncio
    async def test_meta_connect_triggers_lifecycle_event(self, manager):
        """测试 meta connect 触发 adapter.bot.online 生命周期事件"""
        event = {
            "id": "1",
            "time": 1712345678,
            "type": "meta",
            "detail_type": "connect",
            "platform": "telegram",
            "self": {"platform": "telegram", "user_id": "123456"},
        }

        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock) as mock_submit:
            await manager.emit(event)
            await asyncio.sleep(0)
            # 验证 adapter.bot.online 事件被提交
            mock_submit.assert_called_once()
            call_args = mock_submit.call_args
            assert call_args[0][0] == "adapter.bot.online"
            assert call_args[1]["data"]["bot_id"] == "123456"
            assert call_args[1]["data"]["platform"] == "telegram"
            assert call_args[1]["data"]["status"] == "online"

    @pytest.mark.asyncio
    async def test_meta_connect_first_time_vs_repeat(self, manager):
        """测试首次和重复 meta connect"""
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            # 第一次 connect
            await manager.emit(
                {
                    "id": "1",
                    "time": 1,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "tg",
                    "self": {"platform": "tg", "user_id": "bot1", "user_name": "Bot1"},
                }
            )
            await asyncio.sleep(0)
            # 第二次 connect（应该更新元信息而不是报错）
            await manager.emit(
                {
                    "id": "2",
                    "time": 2,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "tg",
                    "self": {
                        "platform": "tg",
                        "user_id": "bot1",
                        "user_name": "Bot1Updated",
                    },
                }
            )
            await asyncio.sleep(0)

        bot_info = manager.get_bot_info("tg", "bot1")
        assert bot_info["status"] == "online"
        assert bot_info["info"]["user_name"] == "Bot1Updated"

    # ==================== meta heartbeat 事件测试 ====================

    @pytest.mark.asyncio
    async def test_meta_heartbeat_updates_active_time(self, manager):
        """测试 meta heartbeat 更新活跃时间"""
        import time

        # 先注册 Bot
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            await manager.emit(
                {
                    "id": "1",
                    "time": 1,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "tg",
                    "self": {"platform": "tg", "user_id": "bot1"},
                }
            )
            await asyncio.sleep(0)

        old_active = manager.get_bot_info("tg", "bot1")["last_active"]
        time.sleep(0.05)

        # 发送心跳
        await manager.emit(
            {
                "id": "2",
                "time": 2,
                "type": "meta",
                "detail_type": "heartbeat",
                "platform": "tg",
                "self": {"platform": "tg", "user_id": "bot1"},
            }
        )
        await asyncio.sleep(0)

        new_active = manager.get_bot_info("tg", "bot1")["last_active"]
        assert new_active > old_active

    @pytest.mark.asyncio
    async def test_meta_heartbeat_updates_metadata(self, manager):
        """测试 meta heartbeat 更新元信息"""
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            await manager.emit(
                {
                    "id": "1",
                    "time": 1,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "tg",
                    "self": {"platform": "tg", "user_id": "bot1", "user_name": "Bot1"},
                }
            )
            await asyncio.sleep(0)

        # 心跳中更新头像
        await manager.emit(
            {
                "id": "2",
                "time": 2,
                "type": "meta",
                "detail_type": "heartbeat",
                "platform": "tg",
                "self": {
                    "platform": "tg",
                    "user_id": "bot1",
                    "avatar": "https://new.avatar.jpg",
                },
            }
        )
        await asyncio.sleep(0)

        bot_info = manager.get_bot_info("tg", "bot1")
        assert bot_info["info"]["user_name"] == "Bot1"
        assert bot_info["info"]["avatar"] == "https://new.avatar.jpg"

    @pytest.mark.asyncio
    async def test_meta_heartbeat_unknown_bot_no_crash(self, manager):
        """测试 meta heartbeat 对未知 Bot 不崩溃"""
        await manager.emit(
            {
                "id": "1",
                "time": 1,
                "type": "meta",
                "detail_type": "heartbeat",
                "platform": "tg",
                "self": {"platform": "tg", "user_id": "unknown_bot"},
            }
        )
        await asyncio.sleep(0)
        # 不崩溃即可
        assert manager.get_bot_info("tg", "unknown_bot") is None

    # ==================== meta disconnect 事件测试 ====================

    @pytest.mark.asyncio
    async def test_meta_disconnect_marks_offline(self, manager):
        """测试 meta disconnect 标记 Bot 离线"""
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            # 先上线
            await manager.emit(
                {
                    "id": "1",
                    "time": 1,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "tg",
                    "self": {"platform": "tg", "user_id": "bot1"},
                }
            )
            await asyncio.sleep(0)

        assert manager.is_bot_online("tg", "bot1") is True

        # 断开连接
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            await manager.emit(
                {
                    "id": "2",
                    "time": 2,
                    "type": "meta",
                    "detail_type": "disconnect",
                    "platform": "tg",
                    "self": {"platform": "tg", "user_id": "bot1"},
                }
            )
            await asyncio.sleep(0)

        assert manager.is_bot_online("tg", "bot1") is False
        bot_info = manager.get_bot_info("tg", "bot1")
        assert bot_info["status"] == "offline"

    @pytest.mark.asyncio
    async def test_meta_disconnect_unknown_bot(self, manager):
        """测试 meta disconnect 对未知 Bot 不崩溃"""
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            await manager.emit(
                {
                    "id": "1",
                    "time": 1,
                    "type": "meta",
                    "detail_type": "disconnect",
                    "platform": "tg",
                    "self": {"platform": "tg", "user_id": "unknown_bot"},
                }
            )
            await asyncio.sleep(0)
        # 应该被注册但状态为 offline
        bot_info = manager.get_bot_info("tg", "unknown_bot")
        assert bot_info is not None
        assert bot_info["status"] == "offline"

    # ==================== 普通事件自动发现测试 ====================

    @pytest.mark.asyncio
    async def test_message_event_auto_discovers_bot(self, manager):
        """测试普通消息事件自动发现 Bot"""
        await manager.emit(
            {
                "id": "1",
                "time": 1,
                "type": "message",
                "detail_type": "group",
                "platform": "tg",
                "self": {"platform": "tg", "user_id": "bot1", "user_name": "AutoBot"},
                "message": [{"type": "text", "data": {"text": "hi"}}],
            }
        )
        await asyncio.sleep(0)

        bot_info = manager.get_bot_info("tg", "bot1")
        assert bot_info is not None
        assert bot_info["status"] == "online"
        assert bot_info["info"]["user_name"] == "AutoBot"

    @pytest.mark.asyncio
    async def test_notice_event_auto_discovers_bot(self, manager):
        """测试通知事件自动发现 Bot"""
        await manager.emit(
            {
                "id": "1",
                "time": 1,
                "type": "notice",
                "detail_type": "friend_add",
                "platform": "tg",
                "self": {"platform": "tg", "user_id": "bot1"},
                "user_id": "user1",
            }
        )
        await asyncio.sleep(0)

        assert manager.is_bot_online("tg", "bot1") is True

    @pytest.mark.asyncio
    async def test_event_without_self_no_crash(self, manager):
        """测试无 self 字段的事件不崩溃"""
        await manager.emit({"id": "1", "time": 1, "type": "message", "platform": "tg", "message": []})
        await asyncio.sleep(0)
        # 不崩溃即可
        assert len(manager._bots) == 0

    @pytest.mark.asyncio
    async def test_event_with_self_no_userid_no_crash(self, manager):
        """测试 self 字段无 user_id 的事件不崩溃"""
        await manager.emit(
            {
                "id": "1",
                "time": 1,
                "type": "message",
                "platform": "tg",
                "self": {"platform": "tg"},
            }
        )
        await asyncio.sleep(0)
        # 不崩溃即可
        assert len(manager._bots) == 0

    # ==================== self 字段元信息提取测试 ====================

    @pytest.mark.asyncio
    async def test_self_field_metadata_extraction(self, manager):
        """测试 self 字段扩展元信息提取"""
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            await manager.emit(
                {
                    "id": "1",
                    "time": 1,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "tg",
                    "self": {
                        "platform": "tg",
                        "user_id": "bot1",
                        "user_name": "MyBot",
                        "avatar": "https://avatar.jpg",
                        "account_id": "acc_001",
                    },
                }
            )
            await asyncio.sleep(0)

        bot_info = manager.get_bot_info("tg", "bot1")
        assert bot_info["info"]["user_name"] == "MyBot"
        assert bot_info["info"]["avatar"] == "https://avatar.jpg"
        assert bot_info["info"]["account_id"] == "acc_001"

    @pytest.mark.asyncio
    async def test_metadata_merge_on_repeated_events(self, manager):
        """测试重复事件时元信息合并"""
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            # 第一次：只有 user_name
            await manager.emit(
                {
                    "id": "1",
                    "time": 1,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "tg",
                    "self": {"platform": "tg", "user_id": "bot1", "user_name": "Bot1"},
                }
            )
            await asyncio.sleep(0)

            # 第二次：添加 avatar
            await manager.emit(
                {
                    "id": "2",
                    "time": 2,
                    "type": "message",
                    "platform": "tg",
                    "self": {
                        "platform": "tg",
                        "user_id": "bot1",
                        "avatar": "https://new.jpg",
                    },
                    "message": [],
                }
            )
            await asyncio.sleep(0)

        bot_info = manager.get_bot_info("tg", "bot1")
        assert bot_info["info"]["user_name"] == "Bot1"
        assert bot_info["info"]["avatar"] == "https://new.jpg"

    # ==================== 查询方法测试 ====================

    def test_get_bot_info_nonexistent(self, manager):
        """测试获取不存在的 Bot 信息"""
        assert manager.get_bot_info("tg", "bot1") is None

    def test_list_bots_all(self, manager):
        """测试列出所有 Bot"""
        manager._bots = {
            "tg": {"bot1": {"status": "online", "last_active": 1.0, "info": {}}},
            "dc": {"bot2": {"status": "offline", "last_active": 2.0, "info": {}}},
        }
        result = manager.list_bots()
        assert "tg" in result
        assert "dc" in result
        assert "bot1" in result["tg"]
        assert "bot2" in result["dc"]

    def test_list_bots_by_platform(self, manager):
        """测试列出指定平台的 Bot"""
        manager._bots = {
            "tg": {"bot1": {"status": "online", "last_active": 1.0, "info": {}}},
            "dc": {"bot2": {"status": "offline", "last_active": 2.0, "info": {}}},
        }
        result = manager.list_bots("tg")
        assert "tg" in result
        assert "dc" not in result

    def test_list_bots_empty_platform(self, manager):
        """测试列出不存在的平台"""
        result = manager.list_bots("nonexistent")
        assert result == {"nonexistent": {}}

    def test_is_bot_online(self, manager):
        """测试检查 Bot 是否在线"""
        manager._bots = {
            "tg": {
                "bot1": {"status": "online", "last_active": 1.0, "info": {}},
                "bot2": {"status": "offline", "last_active": 2.0, "info": {}},
            }
        }
        assert manager.is_bot_online("tg", "bot1") is True
        assert manager.is_bot_online("tg", "bot2") is False
        assert manager.is_bot_online("tg", "bot3") is False
        assert manager.is_bot_online("dc", "bot1") is False

    def test_get_status_summary(self, manager, test_adapter_class):
        """测试获取状态摘要"""
        manager.register("tg", test_adapter_class)
        manager._bots = {
            "tg": {
                "bot1": {
                    "status": "online",
                    "last_active": 1.0,
                    "info": {"user_name": "Bot1"},
                }
            }
        }
        summary = manager.get_status_summary()
        assert "adapters" in summary
        assert "tg" in summary["adapters"]
        assert summary["adapters"]["tg"]["status"] == "stopped"
        assert "bot1" in summary["adapters"]["tg"]["bots"]
        assert summary["adapters"]["tg"]["bots"]["bot1"]["status"] == "online"

    # ==================== shutdown 标记离线测试 ====================

    @pytest.mark.asyncio
    async def test_shutdown_marks_all_bots_offline(self, manager, test_adapter_class):
        """测试 shutdown 将所有 Bot 标记为离线"""
        manager.register("tg", test_adapter_class)

        # 模拟 Bot 上线
        manager._bots = {
            "tg": {
                "bot1": {"status": "online", "last_active": 1.0, "info": {}},
                "bot2": {"status": "online", "last_active": 2.0, "info": {}},
            }
        }

        with patch.object(router, "stop"):
            await manager.shutdown()

        # 验证所有 Bot 都离线
        assert manager.is_bot_online("tg", "bot1") is False
        assert manager.is_bot_online("tg", "bot2") is False

    # ==================== clear 清理测试 ====================

    def test_clear_clears_bot_state(self, manager):
        """测试 clear 清理 Bot 状态"""
        manager._bots = {"tg": {"bot1": {"status": "online", "last_active": 1.0, "info": {}}}}
        manager.clear()
        assert len(manager._bots) == 0

    # ==================== 多平台多 Bot 测试 ====================

    @pytest.mark.asyncio
    async def test_multiple_platforms_multiple_bots(self, manager):
        """测试多平台多 Bot 场景"""
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            # Telegram Bot 上线
            await manager.emit(
                {
                    "id": "1",
                    "time": 1,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "telegram",
                    "self": {
                        "platform": "telegram",
                        "user_id": "tg_bot1",
                        "user_name": "TGBot",
                    },
                }
            )
            await asyncio.sleep(0)
            # Discord Bot 上线
            await manager.emit(
                {
                    "id": "2",
                    "time": 2,
                    "type": "meta",
                    "detail_type": "connect",
                    "platform": "discord",
                    "self": {
                        "platform": "discord",
                        "user_id": "dc_bot1",
                        "user_name": "DCBot",
                    },
                }
            )
            await asyncio.sleep(0)

        # 验证两个平台的 Bot 都已注册
        assert manager.is_bot_online("telegram", "tg_bot1") is True
        assert manager.is_bot_online("discord", "dc_bot1") is True

        all_bots = manager.list_bots()
        assert "telegram" in all_bots
        assert "discord" in all_bots

        # Telegram Bot 离线
        with patch.object(lifecycle, "submit_event", new_callable=AsyncMock):
            await manager.emit(
                {
                    "id": "3",
                    "time": 3,
                    "type": "meta",
                    "detail_type": "disconnect",
                    "platform": "telegram",
                    "self": {"platform": "telegram", "user_id": "tg_bot1"},
                }
            )
            await asyncio.sleep(0)

        assert manager.is_bot_online("telegram", "tg_bot1") is False
        assert manager.is_bot_online("discord", "dc_bot1") is True


# ==================== 事件处理器 Task 追踪与并发控制测试 ====================


class TestHandlerTaskTracking:
    """事件处理器 Task 追踪、并发背压和清理功能测试"""

    @pytest.fixture
    def manager(self):
        """创建适配器管理器实例"""
        manager = AdapterManager()
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        manager._onebot_handlers.clear()
        manager._raw_handlers.clear()
        manager._onebot_middlewares.clear()
        manager._pending_handler_tasks.clear()
        manager._bots.clear()
        manager._adapter_tasks.clear()
        manager._handler_semaphore = None
        manager._handler_max_concurrency = 0
        return manager

    @pytest.mark.asyncio
    async def test_dispatch_creates_tracked_task(self, manager):
        """测试分发处理器时 Task 被追踪到 _pending_handler_tasks"""

        async def handler(data):
            await asyncio.sleep(0.01)

        manager._dispatch_handler_task(handler, {"test": True})

        # Task 应被追踪
        assert len(manager._pending_handler_tasks) == 1

        # 等待 Task 完成
        await asyncio.sleep(0.1)

        # Task 完成后应自动从集合中移除
        assert len(manager._pending_handler_tasks) == 0

    @pytest.mark.asyncio
    async def test_handler_semaphore_limits_concurrency(self, manager):
        """测试信号量限制处理器并发数"""

        # 手动设置较小的并发限制
        manager._handler_max_concurrency = 2
        manager._handler_semaphore = asyncio.Semaphore(2)

        executing = []
        max_concurrent = [0]

        async def slow_handler(data):
            executing.append(1)
            max_concurrent[0] = max(max_concurrent[0], len(executing))
            await asyncio.sleep(0.05)
            executing.pop()

        # 启动 5 个处理器
        for i in range(5):
            manager._dispatch_handler_task(slow_handler, {"index": i})

        await asyncio.sleep(0.3)

        # 最大并发数不超过 2
        assert max_concurrent[0] <= 2

    @pytest.mark.asyncio
    async def test_drain_pending_handler_tasks(self, manager):
        """测试 drain 方法取消所有在途 Task"""

        async def long_handler(data):
            await asyncio.sleep(100)

        # 启动 3 个长时间运行的处理器
        for i in range(3):
            manager._dispatch_handler_task(long_handler, {"index": i})

        assert len(manager._pending_handler_tasks) == 3

        # 执行 drain
        await manager._drain_pending_handler_tasks(timeout=1.0)

        # 所有 Task 应被取消并清除
        assert len(manager._pending_handler_tasks) == 0

    def test_evict_offline_bots(self, manager):
        """测试清除过期的离线 Bot 记录"""
        import time

        # 添加在线和离线 Bot
        manager._bots = {
            "platform1": {
                "bot1": {
                    "status": "online",
                    "last_active": time.time(),
                    "info": {},
                },
                "bot2": {
                    "status": "offline",
                    "last_active": time.time() - 7200,  # 2小时前
                    "info": {},
                },
            }
        }

        # 清除 1 小时前的离线 Bot
        evicted = manager._evict_offline_bots(expiry_secs=3600)

        assert evicted == 1
        assert "bot2" not in manager._bots["platform1"]
        assert "bot1" in manager._bots["platform1"]

    def test_evict_offline_bots_disabled(self, manager):
        """测试 expiry_secs=0 时禁用清除"""
        import time

        manager._bots = {
            "p1": {
                "b1": {
                    "status": "offline",
                    "last_active": time.time() - 999999,
                    "info": {},
                }
            }
        }

        evicted = manager._evict_offline_bots(expiry_secs=0)
        assert evicted == 0
        assert "b1" in manager._bots["p1"]

    def test_evict_offline_bots_cleans_empty_platforms(self, manager):
        """测试清除后空的平台也会被移除"""
        import time

        manager._bots = {
            "p1": {
                "b1": {
                    "status": "offline",
                    "last_active": time.time() - 999999,
                    "info": {},
                }
            },
            "p2": {
                "b2": {
                    "status": "online",
                    "last_active": time.time(),
                    "info": {},
                }
            },
        }

        manager._evict_offline_bots(expiry_secs=1)

        # p1 的唯一 bot 被清除，p1 应被移除
        assert "p1" not in manager._bots
        assert "p2" in manager._bots


# ==================== SendDSL 标准发送方法测试 ====================


class TestSendDSLStandardMethods:
    """SendDSL 基类内置标准发送方法（Text/Image/Voice/Video/File）测试"""

    @pytest.fixture
    def adapter_with_raw_ob12(self):
        """创建一个只实现 Raw_ob12 的适配器，验证标准方法是否自动委托"""

        class _Send(BaseAdapter.Send):
            def Raw_ob12(self, message, **kwargs):
                async def _do():
                    segments = self._apply_modifiers(message)
                    return await self._adapter.call_api(
                        endpoint="/send_message",
                        message=segments,
                        **self.send_context,
                        **kwargs,
                    )

                return asyncio.ensure_future(_do())

        class _Adapter(BaseAdapter):
            Send = _Send

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {"endpoint": endpoint, "params": params},
                    "message_id": "mid_test",
                    "message": "",
                }

        return _Adapter()

    @pytest.mark.asyncio
    async def test_text_delegates_to_raw_ob12(self, adapter_with_raw_ob12):
        """Text 应自动委托给 Raw_ob12，无需子类实现"""
        result = await adapter_with_raw_ob12.Send.To("user", "123").Text("hello")
        assert result["status"] == "ok"
        # 验证消息段是 text 类型
        params = result["data"]["params"]
        message = params["message"]
        assert any(seg["type"] == "text" and seg["data"]["text"] == "hello" for seg in message)

    @pytest.mark.asyncio
    async def test_image_delegates_to_raw_ob12(self, adapter_with_raw_ob12):
        """Image 应自动委托给 Raw_ob12"""
        result = await adapter_with_raw_ob12.Send.To("user", "123").Image("http://example.com/img.png")
        assert result["status"] == "ok"
        message = result["data"]["params"]["message"]
        assert any(seg["type"] == "image" for seg in message)

    @pytest.mark.asyncio
    async def test_voice_delegates_to_raw_ob12(self, adapter_with_raw_ob12):
        """Voice 应自动委托给 Raw_ob12（OneBot12 audio 段）"""
        result = await adapter_with_raw_ob12.Send.To("user", "123").Voice("http://example.com/voice.mp3")
        assert result["status"] == "ok"
        message = result["data"]["params"]["message"]
        # OneBot12 标准中语音为 audio 类型
        assert any(seg["type"] == "audio" for seg in message)

    @pytest.mark.asyncio
    async def test_video_delegates_to_raw_ob12(self, adapter_with_raw_ob12):
        """Video 应自动委托给 Raw_ob12"""
        result = await adapter_with_raw_ob12.Send.To("user", "123").Video("http://example.com/video.mp4")
        assert result["status"] == "ok"
        message = result["data"]["params"]["message"]
        assert any(seg["type"] == "video" for seg in message)

    @pytest.mark.asyncio
    async def test_file_delegates_to_raw_ob12(self, adapter_with_raw_ob12):
        """File 应自动委托给 Raw_ob12"""
        result = await adapter_with_raw_ob12.Send.To("user", "123").File("http://example.com/doc.pdf")
        assert result["status"] == "ok"
        message = result["data"]["params"]["message"]
        assert any(seg["type"] == "file" for seg in message)

    @pytest.mark.asyncio
    async def test_file_with_filename(self, adapter_with_raw_ob12):
        """File 支持可选 filename 参数"""
        result = await adapter_with_raw_ob12.Send.To("user", "123").File(
            "http://example.com/doc.pdf", filename="doc.pdf"
        )
        assert result["status"] == "ok"
        message = result["data"]["params"]["message"]
        file_seg = next(seg for seg in message if seg["type"] == "file")
        assert file_seg["data"]["filename"] == "doc.pdf"

    @pytest.mark.asyncio
    async def test_text_with_modifiers(self, adapter_with_raw_ob12):
        """Text + At/Reply 修饰器应正确合并到消息段"""
        result = await adapter_with_raw_ob12.Send.To("group", "456").At("789").Reply("msg_123").Text("带修饰器的文本")
        assert result["status"] == "ok"
        message = result["data"]["params"]["message"]
        types = [seg["type"] for seg in message]
        assert "mention" in types
        assert "reply" in types
        assert "text" in types

    def test_standard_methods_exist_on_base(self):
        """标准发送方法应存在于 SendDSL 基类上（供 IDE 补全）"""
        for method in ("Text", "Image", "Voice", "Video", "File", "Raw_ob12"):
            assert hasattr(SendDSL, method), f"SendDSL 应定义 {method} 方法"
            assert callable(getattr(SendDSL, method))


class TestListSends:
    """list_sends 方法测试（验证标准方法与平台特有方法都能被列出）"""

    @pytest.fixture
    def manager(self):
        """创建适配器管理器实例"""
        manager = AdapterManager()
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        return manager

    def test_list_sends_includes_standard_methods(self, manager):
        """list_sends 应包含标准发送方法（Text/Image 等）"""

        class _Adapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}}

        manager.register("testplat", _Adapter)
        methods = manager.list_sends("testplat")
        # 标准方法应被列出
        assert "Text" in methods
        assert "Image" in methods
        assert "Voice" in methods
        assert "Video" in methods
        assert "File" in methods
        assert "Raw_ob12" in methods

    def test_list_sends_includes_platform_methods(self, manager):
        """list_sends 应包含平台特有的发送方法"""

        class _Send(BaseAdapter.Send):
            def Sticker(self, sticker_id: str):
                return self.Raw_ob12([{"type": "sticker", "data": {"id": sticker_id}}])

        class _Adapter(BaseAdapter):
            Send = _Send

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}}

        manager.register("testplat", _Adapter)
        methods = manager.list_sends("testplat")
        # 平台特有方法应被列出
        assert "Sticker" in methods
        # 标准方法也应被列出
        assert "Text" in methods

    def test_list_sends_excludes_chain_modifiers(self, manager):
        """list_sends 应排除链式修饰方法（At/To/Hook 等）"""

        class _Adapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}}

        manager.register("testplat", _Adapter)
        methods = manager.list_sends("testplat")
        # 链式修饰方法不应被列出
        for chain_method in (
            "At",
            "AtAll",
            "Reply",
            "To",
            "Using",
            "Account",
            "Hook",
            "Retry",
            "Timeout",
            "Defer",
            "Build",
        ):
            assert chain_method not in methods, f"链式方法 {chain_method} 不应被列为发送方法"


# ==================== 返回 self 的平台修饰方法测试 ====================
# 平台无需任何装饰器：只要方法返回 self（SendDSL 实例），
# _wrap_send_method 会自动识别并不对其触发发送包装/生命周期事件。


class TestSendDSLReturnSelfModifier:
    """返回 self 的平台修饰方法（无需装饰器）链式调用测试"""

    @pytest.fixture
    def adapter_with_self_modifier(self):
        """创建带返回-self 修饰方法与依赖修饰的发送方法的适配器"""

        class _Send(BaseAdapter.Send):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._expire = None
                self._member = None

            def Raw_ob12(self, message, **kwargs):
                async def _do():
                    segments = self._apply_modifiers(message)
                    return await self._adapter.call_api(
                        endpoint="/send_message",
                        message=segments,
                        expire=self._expire,
                        member=self._member,
                        **self.send_context,
                        **kwargs,
                    )

                return asyncio.ensure_future(_do())

            # 平台修饰方法：仅返回 self，无需任何装饰器
            def Expire(self, seconds: int):
                self._expire = seconds
                return self

            def ForMember(self, user_id: str):
                self._member = user_id
                return self

            def Board(self, content: str, **kwargs):
                return self.Raw_ob12([{"type": "board", "data": {"text": content}}])

        class _Adapter(BaseAdapter):
            Send = _Send

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {"endpoint": endpoint, "params": params},
                    "message_id": "mid_test",
                    "message": "",
                }

        return _Adapter()

    @pytest.mark.asyncio
    async def test_return_self_modifier_preserves_chain(self, adapter_with_self_modifier):
        """返回 self 的方法应保持链式（同一实例），不触发发送副作用"""
        chain = adapter_with_self_modifier.Send.To("group", "g1")
        result = chain.Expire(3600)
        assert result is chain
        assert chain._expire == 3600

        result2 = chain.ForMember("u123")
        assert result2 is chain
        assert chain._member == "u123"

    @pytest.mark.asyncio
    async def test_send_method_reads_modifier_state(self, adapter_with_self_modifier):
        """发送方法（Board）应能读取返回-self 修饰方法设置的状态"""
        result = await adapter_with_self_modifier.Send.To("group", "g1").Expire(3600).ForMember("u9").Board("看板内容")
        assert result["status"] == "ok"
        params = result["data"]["params"]
        assert params["expire"] == 3600
        assert params["member"] == "u9"
        assert any(seg["type"] == "board" for seg in params["message"])

    @pytest.mark.asyncio
    async def test_multiple_return_self_modifiers_chain(self, adapter_with_self_modifier):
        """多个返回-self 的修饰方法应可连续链式调用"""
        chain = adapter_with_self_modifier.Send.To("group", "g1").Expire(100).ForMember("abc")
        result = await chain.Board("hi")
        assert result["status"] == "ok"
        params = result["data"]["params"]
        assert params["expire"] == 100
        assert params["member"] == "abc"


# ==================== ApiDSL 测试 ====================


class TestApiDSL:
    """ApiDSL 标准 API 动作测试"""

    @pytest.fixture
    def api_adapter(self):
        """创建带 call_api 记录的测试适配器（签名声明标准账户字段）"""
        call_log = []

        class _ApiAdapter(BaseAdapter):
            # 全部动作经 call_api 透传（含文件动作），声明原生文件能力
            _SUPPORTS_NATIVE_FILE = True

            def __init__(self):
                super().__init__()

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, account_id: str | None = None, **params):
                params["account_id"] = account_id
                call_log.append((endpoint, params))
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {"endpoint": endpoint, "params": params},
                    "message_id": "",
                    "message": "",
                }

        adapter = _ApiAdapter()
        return adapter, call_log

    @pytest.mark.asyncio
    async def test_get_self_info(self, api_adapter):
        """get_self_info 委托给 call_api('get_self_info')"""
        adapter, call_log = api_adapter
        result = await adapter.Api.get_self_info()
        assert result["status"] == "ok"
        assert call_log[0][0] == "get_self_info"

    @pytest.mark.asyncio
    async def test_get_user_info(self, api_adapter):
        """get_user_info 传递 user_id"""
        adapter, call_log = api_adapter
        await adapter.Api.get_user_info("123")
        assert call_log[0][0] == "get_user_info"
        assert call_log[0][1]["user_id"] == "123"

    @pytest.mark.asyncio
    async def test_get_friend_list(self, api_adapter):
        """get_friend_list 无额外参数"""
        adapter, call_log = api_adapter
        await adapter.Api.get_friend_list()
        assert call_log[0][0] == "get_friend_list"

    @pytest.mark.asyncio
    async def test_get_group_info(self, api_adapter):
        """get_group_info 传递 group_id"""
        adapter, call_log = api_adapter
        await adapter.Api.get_group_info("g1")
        assert call_log[0][1]["group_id"] == "g1"

    @pytest.mark.asyncio
    async def test_get_group_list(self, api_adapter):
        """get_group_list 无额外参数"""
        adapter, call_log = api_adapter
        await adapter.Api.get_group_list()
        assert call_log[0][0] == "get_group_list"

    @pytest.mark.asyncio
    async def test_get_group_member_info(self, api_adapter):
        """get_group_member_info 传递 group_id + user_id"""
        adapter, call_log = api_adapter
        await adapter.Api.get_group_member_info("g1", "u1")
        assert call_log[0][1]["group_id"] == "g1"
        assert call_log[0][1]["user_id"] == "u1"

    @pytest.mark.asyncio
    async def test_get_group_member_list(self, api_adapter):
        """get_group_member_list 传递 group_id"""
        adapter, call_log = api_adapter
        await adapter.Api.get_group_member_list("g1")
        assert call_log[0][1]["group_id"] == "g1"

    @pytest.mark.asyncio
    async def test_set_group_name(self, api_adapter):
        """set_group_name 传递 group_id + group_name"""
        adapter, call_log = api_adapter
        await adapter.Api.set_group_name("g1", "新群名")
        assert call_log[0][1]["group_name"] == "新群名"

    @pytest.mark.asyncio
    async def test_leave_group(self, api_adapter):
        """leave_group 传递 group_id"""
        adapter, call_log = api_adapter
        await adapter.Api.leave_group("g1")
        assert call_log[0][1]["group_id"] == "g1"

    @pytest.mark.asyncio
    async def test_delete_message(self, api_adapter):
        """delete_message 传递 message_id"""
        adapter, call_log = api_adapter
        await adapter.Api.delete_message("msg_123")
        assert call_log[0][1]["message_id"] == "msg_123"

    @pytest.mark.asyncio
    async def test_upload_file_by_url(self, api_adapter):
        """upload_file 通过 URL 上传"""
        adapter, call_log = api_adapter
        await adapter.Api.upload_file(type="url", name="logo.jpg", url="https://example.com/logo.jpg")
        params = call_log[0][1]
        assert params["type"] == "url"
        assert params["name"] == "logo.jpg"
        assert params["url"] == "https://example.com/logo.jpg"

    @pytest.mark.asyncio
    async def test_get_file(self, api_adapter):
        """get_file 传递 file_id + type"""
        adapter, call_log = api_adapter
        await adapter.Api.get_file("file_abc", "url")
        assert call_log[0][1]["file_id"] == "file_abc"
        assert call_log[0][1]["type"] == "url"

    @pytest.mark.asyncio
    async def test_call_extension_action(self, api_adapter):
        """call() 调用平台扩展动作"""
        adapter, call_log = api_adapter
        await adapter.Api.call("telegram.send_sticker", sticker_id="CAACAgIA")
        assert call_log[0][0] == "telegram.send_sticker"
        assert call_log[0][1]["sticker_id"] == "CAACAgIA"

    def test_using_creates_new_instance(self, api_adapter):
        """Using() 返回新实例，不修改原实例"""
        adapter, _ = api_adapter
        original = adapter.Api
        new = original.Using("bot1")
        assert new is not original
        assert new._account_id == "bot1"
        assert original._account_id is None

    @pytest.mark.asyncio
    async def test_using_passes_account_id(self, api_adapter):
        """Using() 设置的 account_id 传递给 call_api"""
        adapter, call_log = api_adapter
        await adapter.Api.Using("bot1").get_user_info("123")
        assert call_log[0][1]["account_id"] == "bot1"

    @pytest.mark.asyncio
    async def test_legacy_account_param_rewritten(self):
        """旧名 _account_id 适配器：框架将 account_id 改写为旧名下发"""
        call_log = []

        class _LegacyAdapter(BaseAdapter):
            def __init__(self):
                super().__init__()

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, _account_id: str | None = None, **params):
                call_log.append((endpoint, _account_id, params))
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "", "message": ""}

        adapter = _LegacyAdapter()
        await adapter.Api.Using("bot1").get_user_info("123")
        endpoint, account_id, params = call_log[0]
        assert endpoint == "get_user_info"
        assert account_id == "bot1"
        assert "account_id" not in params and "_account_id" not in params

    @pytest.mark.asyncio
    async def test_unconsumed_account_param_dropped(self):
        """不消费账户字段的适配器：account_id 被剔除，不泄漏进平台参数"""
        call_log = []

        class _PlainAdapter(BaseAdapter):
            def __init__(self):
                super().__init__()

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                call_log.append((endpoint, params))
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "", "message": ""}

        adapter = _PlainAdapter()
        await adapter.Api.Using("bot1").get_user_info("123")
        assert call_log[0][0] == "get_user_info"
        assert "account_id" not in call_log[0][1]

    # ---- 频道（Guild）相关动作 ----

    @pytest.mark.asyncio
    async def test_get_guild_info(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_guild_info("gid1")
        assert call_log[0][0] == "get_guild_info"
        assert call_log[0][1]["guild_id"] == "gid1"

    @pytest.mark.asyncio
    async def test_get_guild_list(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_guild_list()
        assert call_log[0][0] == "get_guild_list"

    @pytest.mark.asyncio
    async def test_set_guild_name(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.set_guild_name("gid1", "新频道")
        assert call_log[0][1]["guild_name"] == "新频道"

    @pytest.mark.asyncio
    async def test_get_guild_member_info(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_guild_member_info("gid1", "u1")
        assert call_log[0][1]["guild_id"] == "gid1"
        assert call_log[0][1]["user_id"] == "u1"

    @pytest.mark.asyncio
    async def test_get_guild_member_list(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_guild_member_list("gid1")
        assert call_log[0][1]["guild_id"] == "gid1"

    @pytest.mark.asyncio
    async def test_leave_guild(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.leave_guild("gid1")
        assert call_log[0][0] == "leave_guild"
        assert call_log[0][1]["guild_id"] == "gid1"

    @pytest.mark.asyncio
    async def test_get_channel_info(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_channel_info("gid1", "cid1")
        assert call_log[0][0] == "get_channel_info"
        assert call_log[0][1]["channel_id"] == "cid1"

    @pytest.mark.asyncio
    async def test_get_channel_list_joined_only(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_channel_list("gid1", joined_only=True)
        assert call_log[0][1]["joined_only"] is True
        await adapter.Api.get_channel_list("gid1")
        assert call_log[1][1]["joined_only"] is False

    @pytest.mark.asyncio
    async def test_set_channel_name(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.set_channel_name("gid1", "cid1", "新名")
        assert call_log[0][1]["channel_name"] == "新名"

    @pytest.mark.asyncio
    async def test_get_channel_member_info(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_channel_member_info("gid1", "cid1", "u1")
        assert call_log[0][1]["user_id"] == "u1"

    @pytest.mark.asyncio
    async def test_get_channel_member_list(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_channel_member_list("gid1", "cid1")
        assert call_log[0][0] == "get_channel_member_list"

    @pytest.mark.asyncio
    async def test_leave_channel(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.leave_channel("gid1", "cid1")
        assert call_log[0][0] == "leave_channel"

    # ---- 元（Meta）动作 ----

    @pytest.mark.asyncio
    async def test_get_latest_events(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_latest_events(limit=10, timeout=5)
        assert call_log[0][0] == "get_latest_events"
        assert call_log[0][1]["limit"] == 10
        assert call_log[0][1]["timeout"] == 5

    @pytest.mark.asyncio
    async def test_get_supported_actions(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_supported_actions()
        assert call_log[0][0] == "get_supported_actions"

    @pytest.mark.asyncio
    async def test_get_status(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_status()
        assert call_log[0][0] == "get_status"

    @pytest.mark.asyncio
    async def test_get_version(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_version()
        assert call_log[0][0] == "get_version"

    # ---- 文件分片动作 ----

    @pytest.mark.asyncio
    async def test_upload_file_fragmented_prepare(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.upload_file_fragmented_prepare("foo.jpg", 1024)
        assert call_log[0][0] == "upload_file_fragmented"
        assert call_log[0][1]["stage"] == "prepare"
        assert call_log[0][1]["total_size"] == 1024

    @pytest.mark.asyncio
    async def test_upload_file_fragmented_transfer(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.upload_file_fragmented_transfer("fid", 512, b"\x00\x01")
        assert call_log[0][1]["stage"] == "transfer"
        assert call_log[0][1]["offset"] == 512
        assert call_log[0][1]["data"] == b"\x00\x01"

    @pytest.mark.asyncio
    async def test_upload_file_fragmented_finish(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.upload_file_fragmented_finish("fid", "abc123")
        assert call_log[0][1]["stage"] == "finish"
        assert call_log[0][1]["sha256"] == "abc123"

    @pytest.mark.asyncio
    async def test_get_file_fragmented_prepare(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_file_fragmented_prepare("fid")
        assert call_log[0][0] == "get_file_fragmented"
        assert call_log[0][1]["stage"] == "prepare"

    @pytest.mark.asyncio
    async def test_get_file_fragmented_transfer(self, api_adapter):
        adapter, call_log = api_adapter
        await adapter.Api.get_file_fragmented_transfer("fid", 0, 65536)
        assert call_log[0][1]["stage"] == "transfer"
        assert call_log[0][1]["size"] == 65536

    @pytest.mark.asyncio
    async def test_override_method(self):
        """适配器覆盖标准方法"""

        class _OverrideAdapter(BaseAdapter):
            def __init__(self):
                super().__init__()

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok", "retcode": 0, "data": {}, "message_id": "", "message": ""}

            class Api(BaseAdapter.Api):
                async def get_user_info(self, user_id: str) -> dict:
                    return {
                        "status": "ok",
                        "retcode": 0,
                        "data": {"user_id": user_id, "user_name": "override"},
                        "message_id": "",
                        "message": "",
                    }

        adapter = _OverrideAdapter()
        result = await adapter.Api.get_user_info("999")
        assert result["data"]["user_name"] == "override"

    def test_api_instantiated_in_init(self):
        """BaseAdapter.__init__ 应实例化 Api"""

        class _TestAdapter(BaseAdapter):
            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {}

        adapter = _TestAdapter()
        assert hasattr(adapter, "Api")
        assert adapter.Api._adapter is adapter


class TestBaseConverter:
    """BaseConverter 事件转换器基类测试"""

    def test_build_base_event_common_fields(self):
        from ErisPulse.Core.Bases import BaseConverter

        c = BaseConverter("testplatform")
        e = c.build_base_event({"event_id": "e1", "timestamp": 100, "bot_id": "bot1"}, "raw_msg")
        assert e["id"] == "e1"
        assert e["time"] == 100
        assert e["platform"] == "testplatform"
        assert e["self"] == {"platform": "testplatform", "user_id": "bot1"}
        assert e["testplatform_raw"] == {"event_id": "e1", "timestamp": 100, "bot_id": "bot1"}
        assert e["testplatform_raw_type"] == "raw_msg"

    def test_build_base_event_defaults_sub_type(self):
        from ErisPulse.Core.Bases import BaseConverter

        event = BaseConverter("testplatform").build_base_event({})
        assert event["sub_type"] == ""
        assert isinstance(event["id"], str) and event["id"]
        assert event["self"]["user_id"] == ""

    def test_build_base_event_keeps_clock_precision(self):
        from ErisPulse.Core.Bases import BaseConverter

        with patch("ErisPulse.Core.Bases.converter.time.time", return_value=1730000000.125):
            event = BaseConverter("testplatform").build_base_event({})

        assert event["time"] == 1730000000.125

    def test_build_base_event_preserves_platform_timestamp(self):
        from ErisPulse.Core.Bases import BaseConverter

        event = BaseConverter("testplatform").build_base_event({"timestamp": 1730000000.875})
        assert event["time"] == 1730000000.875

    def test_build_base_event_isolates_raw_payload(self):
        from ErisPulse.Core.Bases import BaseConverter

        raw = {"payload": {"items": [{"value": "original"}]}}
        event = BaseConverter("testplatform").build_base_event(raw)
        snapshot = event["testplatform_raw"]
        assert snapshot == raw
        assert snapshot is not raw
        snapshot["payload"]["items"][0]["value"] = "converted"
        assert raw["payload"]["items"][0]["value"] == "original"
        raw["payload"]["items"].append({"value": "new"})
        assert len(snapshot["payload"]["items"]) == 1

    def test_message_segment_helpers(self):
        from ErisPulse.Core.Bases import BaseConverter

        c = BaseConverter("t")
        assert c.text("hi") == {"type": "text", "data": {"text": "hi"}}
        assert c.at("123") == {"type": "mention", "data": {"user_id": "123"}}
        assert c.image("file.png") == {"type": "image", "data": {"file": "file.png"}}

    @pytest.mark.parametrize("name", ["__init__", "build_base_event", "text", "at", "mention", "image", "convert"])
    def test_public_helpers_declare_types_and_docstring_contracts(self, name):
        import inspect

        from ErisPulse.Core.Bases import BaseConverter

        method = getattr(BaseConverter, name)
        signature = inspect.signature(method)
        doc = inspect.getdoc(method)
        assert doc and ":return:" in doc
        assert signature.return_annotation is not inspect.Signature.empty
        for parameter in signature.parameters.values():
            if parameter.name == "self":
                continue
            assert parameter.annotation is not inspect.Parameter.empty
            assert f":param {parameter.name}:" in doc

    def test_convert_not_implemented(self):
        from ErisPulse.Core.Bases import BaseConverter

        c = BaseConverter("t")
        with pytest.raises(NotImplementedError):
            c.convert({})


# ==================== 适配器依赖声明测试（2.8.0+） ====================


class TestAdapterDependencies:
    """适配器硬依赖检查与软依赖通知"""

    @pytest.fixture
    def manager(self):
        manager = AdapterManager()
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        manager._onebot_handlers.clear()
        manager._raw_handlers.clear()
        manager._onebot_middlewares.clear()
        return manager

    def _make_adapter_class(self, depends=None, optional_modules=None):
        class _DepAdapter(BaseAdapter):
            def __init__(self, sdk=None):
                super().__init__()
                self.sdk = sdk
                self.ready_modules = []
                self.lost_modules = []

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {}

            async def on_dependency_ready(self, module_name):
                self.ready_modules.append(module_name)

            async def on_dependency_lost(self, module_name):
                self.lost_modules.append(module_name)

        if depends is not None:
            _DepAdapter.depends = depends
        if optional_modules is not None:
            _DepAdapter.optional_modules = optional_modules
        return _DepAdapter

    def test_default_declaration_attributes(self):
        """BaseAdapter 默认依赖声明为空"""
        assert BaseAdapter.depends == {}
        assert BaseAdapter.optional_modules == []
        assert callable(BaseAdapter.on_dependency_ready)
        assert callable(BaseAdapter.on_dependency_lost)

    def test_check_missing_dependencies_all_present(self, manager):
        """硬依赖全部就绪时返回空列表"""
        cls = self._make_adapter_class(depends={"adapters": ["onebot11"]})
        manager._adapters["onebot11"] = Mock()
        adapter = cls()

        missing = manager._check_missing_dependencies(adapter, "myplatform")
        assert missing == []

    def test_check_missing_dependencies_adapter_missing(self, manager):
        """适配器硬依赖缺失被检出"""
        cls = self._make_adapter_class(depends={"adapters": ["onebot11"]})
        adapter = cls()

        missing = manager._check_missing_dependencies(adapter, "myplatform")
        assert missing == ["adapter:onebot11"]

    def test_check_missing_dependencies_module_missing(self, manager):
        """模块硬依赖缺失被检出（模块未注册）"""
        cls = self._make_adapter_class(depends={"modules": ["TranslateEngine"]})
        adapter = cls()
        manager._sdk = Mock()
        manager._sdk.module = Mock()
        manager._sdk.module._module_classes = {}

        missing = manager._check_missing_dependencies(adapter, "myplatform")
        assert missing == ["module:TranslateEngine"]

    def test_check_missing_dependencies_module_registered(self, manager):
        """模块已注册即视为就绪（懒加载也算）"""
        cls = self._make_adapter_class(depends={"modules": ["TranslateEngine"]})
        adapter = cls()
        manager._sdk = Mock()
        manager._sdk.module = Mock()
        manager._sdk.module._module_classes = {"TranslateEngine": object}

        missing = manager._check_missing_dependencies(adapter, "myplatform")
        assert missing == []

    def test_check_ignores_invalid_depends_decl(self, manager):
        """非法 depends 声明（非 dict）安全忽略"""
        cls = self._make_adapter_class()
        cls.depends = ["onebot11"]  # 错误类型
        adapter = cls()
        assert manager._check_missing_dependencies(adapter, "p") == []

    async def test_run_adapter_skips_when_hard_deps_missing(self, manager):
        """硬依赖缺失时跳过启动并提交 skipped-dependency 事件"""
        cls = self._make_adapter_class(depends={"adapters": ["onebot11"]})
        adapter = cls()
        manager._adapters["myplatform"] = adapter

        events = []

        def _capture(data):
            events.append(data)

        lifecycle.register("adapter.status.change", _capture)
        try:
            await manager._run_adapter(adapter, "myplatform")
        finally:
            lifecycle.unregister("adapter.status.change", _capture)

        assert adapter not in manager._started_instances
        statuses = [(e.get("data") or {}).get("status") or e.get("status") for e in events]
        assert "skipped-dependency" in statuses

    async def test_run_adapter_starts_when_deps_ready(self, manager):
        """硬依赖就绪时正常启动"""
        cls = self._make_adapter_class(depends={"adapters": ["onebot11"]})
        adapter = cls()
        manager._adapters["onebot11"] = Mock()
        manager._adapters["myplatform"] = adapter

        await manager._run_adapter(adapter, "myplatform")
        assert adapter in manager._started_instances

    async def test_module_load_notifies_optional_dependent(self, manager):
        """module.load 事件触发软依赖适配器的 on_dependency_ready"""
        cls = self._make_adapter_class(optional_modules=["TranslateEngine"])
        adapter = cls()
        manager._adapters["myplatform"] = adapter

        await manager._on_module_load_notify({"module_name": "TranslateEngine"})
        assert adapter.ready_modules == ["TranslateEngine"]

    async def test_module_unload_notifies_optional_dependent(self, manager):
        """module.unload 事件触发软依赖适配器的 on_dependency_lost"""
        cls = self._make_adapter_class(optional_modules=["TranslateEngine"])
        adapter = cls()
        manager._adapters["myplatform"] = adapter

        await manager._on_module_unload_notify({"module_name": "TranslateEngine"})
        assert adapter.lost_modules == ["TranslateEngine"]

    async def test_hard_module_dep_also_notified(self, manager):
        """模块硬依赖同样收到 ready 通知"""
        cls = self._make_adapter_class(depends={"modules": ["Engine"]})
        adapter = cls()
        manager._adapters["myplatform"] = adapter

        await manager._on_module_load_notify({"module_name": "Engine"})
        assert adapter.ready_modules == ["Engine"]

    async def test_unrelated_module_not_notified(self, manager):
        """无关模块事件不通知"""
        cls = self._make_adapter_class(optional_modules=["Engine"])
        adapter = cls()
        manager._adapters["myplatform"] = adapter

        await manager._on_module_load_notify({"module_name": "OtherModule"})
        assert adapter.ready_modules == []

    async def test_dependency_hook_exception_isolated(self, manager):
        """依赖回调异常不影响其它适配器"""
        cls_bad = self._make_adapter_class(optional_modules=["Engine"])
        bad_adapter = cls_bad()

        async def _boom(module_name):
            raise RuntimeError("hook boom")

        bad_adapter.on_dependency_ready = _boom

        cls_good = self._make_adapter_class(optional_modules=["Engine"])
        good_adapter = cls_good()

        manager._adapters["bad"] = bad_adapter
        manager._adapters["good"] = good_adapter

        await manager._on_module_load_notify({"module_name": "Engine"})
        assert good_adapter.ready_modules == ["Engine"]

    def test_watcher_detection_via_class_declaration(self, manager):
        """_dependency_watchers 同时识别软依赖与硬依赖声明"""
        cls = self._make_adapter_class(depends={"modules": ["Hard"]}, optional_modules=["Soft"])
        adapter = cls()
        manager._adapters["p"] = adapter

        watchers_hard = manager._dependency_watchers("Hard")
        watchers_soft = manager._dependency_watchers("Soft")
        watchers_none = manager._dependency_watchers("Unknown")
        assert [p for p, _ in watchers_hard] == ["p"]
        assert [p for p, _ in watchers_soft] == ["p"]
        assert watchers_none == []


# ==================== 适配器卸载（unload）测试（2.8.0+） ====================


class TestAdapterUnload:
    """AdapterManager.unload 停止并注销单个平台（释放实例/类引用）"""

    @pytest.fixture
    def manager(self):
        manager = AdapterManager()
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        manager._onebot_handlers.clear()
        manager._raw_handlers.clear()
        manager._onebot_middlewares.clear()
        return manager

    def _make_adapter(self):
        class _A(BaseAdapter):
            def __init__(self, sdk=None):
                super().__init__()
                self.sdk = sdk
                self.shutdown_called = False

            async def start(self):
                pass

            async def shutdown(self):
                self.shutdown_called = True

            async def call_api(self, endpoint: str, **params):
                return {}

        return _A

    async def test_unload_registered_platform(self, manager):
        """已注册平台：shutdown 后注销并释放实例/类引用"""
        cls = self._make_adapter()
        adapter = cls()
        manager._adapters["p1"] = adapter
        manager._adapter_info["p1"] = {"adapter_class": cls}
        manager._started_instances.add(adapter)

        assert await manager.unload("p1") is True
        assert adapter.shutdown_called is True
        assert "p1" not in manager._adapters
        assert "p1" not in manager._adapter_info
        assert adapter not in manager._started_instances

    async def test_unload_unregistered_returns_false(self, manager):
        """未注册平台返回 False"""
        assert await manager.unload("nonexistent") is False

    async def test_unload_not_started_still_unregisters(self, manager):
        """未启动的适配器也能被注销（shutdown 幂等）"""
        cls = self._make_adapter()
        adapter = cls()
        manager._adapters["p2"] = adapter
        manager._adapter_info["p2"] = {"adapter_class": cls}

        assert await manager.unload("p2") is True
        assert "p2" not in manager._adapters

    async def test_shutdown_stuck_forced_after_timeout(self, manager):
        """适配器 shutdown 卡死：超时后强制清理，仍被注销"""
        from ErisPulse.Core.config import config

        class _StuckAdapter(BaseAdapter):
            def __init__(self, sdk=None):
                super().__init__()
                self.sdk = sdk

            async def start(self):
                pass

            async def shutdown(self):
                import asyncio

                await asyncio.Event().wait()  # 永不返回

            async def call_api(self, endpoint: str, **params):
                return {}

        adapter = _StuckAdapter()
        manager._adapters["stuck"] = adapter
        manager._adapter_info["stuck"] = {"adapter_class": _StuckAdapter}
        manager._started_instances.add(adapter)

        old = config.getConfig("ErisPulse.framework", {}).get("uninit_timeout", 30)
        config.setConfig("ErisPulse.framework", {"uninit_timeout": 0.2}, immediate=True)
        try:
            start = asyncio.get_event_loop().time()
            assert await manager.unload("stuck") is True
            elapsed = asyncio.get_event_loop().time() - start
        finally:
            config.setConfig("ErisPulse.framework", {"uninit_timeout": old}, immediate=True)

        assert elapsed < 3, f"unload blocked too long: {elapsed:.1f}s"
        assert "stuck" not in manager._adapters
        assert adapter not in manager._started_instances

    def test_shutdown_timeout_reads_config(self, manager):
        """_shutdown_timeout 读取 uninit_timeout 配置"""
        from ErisPulse.Core.config import config

        config.setConfig("ErisPulse.framework", {"uninit_timeout": 8.5}, immediate=True)
        try:
            assert manager._shutdown_timeout() == 8.5
        finally:
            config.setConfig("ErisPulse.framework", {"uninit_timeout": 30}, immediate=True)


# ==================== adapter.on 条件分发测试（detail_type / pattern / regex） ====================


class TestAdapterOnConditions:
    """adapter.on 的 detail_type / pattern / regex 条件过滤"""

    @pytest.fixture(autouse=True)
    def clean_handlers(self):
        from ErisPulse.Core.adapter import adapter

        adapter._onebot_handlers.clear()
        adapter._raw_handlers.clear()
        adapter._onebot_middlewares.clear()
        adapter._bots.clear()
        yield
        adapter._onebot_handlers.clear()
        adapter._raw_handlers.clear()
        adapter._onebot_middlewares.clear()
        adapter._bots.clear()

    @staticmethod
    def _make_msg(text, detail_type="group", user_id="u1", group_id="g1"):
        return {
            "id": f"id_{abs(hash(text))}",
            "time": 1712345678,
            "type": "message",
            "detail_type": detail_type,
            "platform": "onebot11",
            "self": {"platform": "onebot11", "user_id": "bot_x"},
            "user_id": user_id,
            "message": [{"type": "text", "data": {"text": text}}],
            "alt_message": text,
            "group_id": group_id,
        }

    @pytest.mark.asyncio
    async def test_detail_type_filter(self):
        """detail_type 不匹配的处理器不触发"""
        from ErisPulse.Core.adapter import adapter

        received = []

        @adapter.on("message", detail_type="private")
        async def priv_handler(data):
            received.append("priv")

        @adapter.on("message", detail_type="group")
        async def group_handler(data):
            received.append("group")

        await adapter.emit(self._make_msg("hi", detail_type="group"))
        await asyncio.sleep(0.05)

        assert received == ["group"]

    @pytest.mark.asyncio
    async def test_detail_type_glob(self):
        """detail_type 支持 glob 模式"""
        from ErisPulse.Core.adapter import adapter

        received = []

        @adapter.on("notice", detail_type="group_*")
        async def handler(data):
            received.append(data.get("detail_type"))

        await adapter.emit(
            {
                "id": "n1",
                "time": 1712345678,
                "type": "notice",
                "detail_type": "group_increase",
                "platform": "onebot11",
                "self": {"platform": "onebot11", "user_id": "bot_x"},
                "user_id": "u1",
            }
        )
        await asyncio.sleep(0.05)

        assert received == ["group_increase"]

    @pytest.mark.asyncio
    async def test_pattern_filter(self):
        """pattern 不匹配的消息不触发"""
        from ErisPulse.Core.adapter import adapter

        received = []

        @adapter.on("message", pattern="签到*")
        async def handler(data):
            received.append(data.get("alt_message"))

        await adapter.emit(self._make_msg("签到成功"))
        await asyncio.sleep(0.05)
        await adapter.emit(self._make_msg("打卡失败"))
        await asyncio.sleep(0.05)

        assert received == ["签到成功"]

    @pytest.mark.asyncio
    async def test_pattern_and_regex_both(self):
        """pattern 与 regex 同时给定时须都命中"""
        from ErisPulse.Core.adapter import adapter

        received = []

        @adapter.on("message", pattern="*号", regex=r"^\d+号$")
        async def handler(data):
            received.append(data.get("alt_message"))

        await adapter.emit(self._make_msg("123号"))
        await asyncio.sleep(0.05)
        await adapter.emit(self._make_msg("abc号"))
        await asyncio.sleep(0.05)

        assert received == ["123号"]

    @pytest.mark.asyncio
    async def test_no_conditions_always_match(self):
        """未设置条件时始终命中（行为不变）"""
        from ErisPulse.Core.adapter import adapter

        received = []

        @adapter.on("message")
        async def handler(data):
            received.append("x")

        await adapter.emit(self._make_msg("anything"))
        await asyncio.sleep(0.05)

        assert received == ["x"]


class TestAdapterMetaAPI:
    """适配器元信息公开读取 API（get_info / get_meta，对齐 module 侧语义）"""

    META = {
        "name": "onebot11",
        "version": "1.2.0",
        "description": {"i18n": "adapter.onebot11.description", "default": "OneBot11 适配器"},
        "author": "ErisPulse",
        "depends": [],
    }

    @pytest.fixture
    def manager(self):
        """创建带注册信息的适配器管理器实例"""
        manager = AdapterManager()
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        manager._onebot_handlers.clear()
        manager._raw_handlers.clear()
        manager._onebot_middlewares.clear()

        class FakeAdapter:
            __name__ = "OneBot11Adapter"

        manager._adapter_info["onebot11"] = {
            "meta": dict(self.META),
            "adapter_class": FakeAdapter,
        }
        return manager

    def test_get_info_returns_json_safe_dict(self, manager):
        """get_info 返回 json-safe 结构：adapter_class 以类名字符串返回"""

        class Weird:
            pass

        manager._adapter_info["weird"] = {"meta": {"name": "weird"}, "adapter_class": Weird()}

        info = manager.get_info("onebot11")
        assert info["meta"]["version"] == "1.2.0"
        assert info["adapter_class"] == "FakeAdapter"
        # 任意对象经 json_safe 净化后可 JSON 序列化
        import json

        assert isinstance(json.dumps(manager.get_info("weird")), str)

    def test_get_info_missing_platform_returns_none(self, manager):
        """未注册平台返回 None"""
        assert manager.get_info("nope") is None

    def test_get_meta_resolves_i18n_by_default(self, manager):
        """get_meta 默认解析 i18n 字典为兜底/当前语言文本"""
        meta = manager.get_meta("onebot11")
        assert meta["description"] == "OneBot11 适配器"
        assert meta["name"] == "onebot11"

    def test_get_meta_resolve_i18n_false_passthrough(self, manager):
        """resolve_i18n=False 时透传原始 i18n 字典"""
        meta = manager.get_meta("onebot11", resolve_i18n=False)
        assert meta["description"] == {
            "i18n": "adapter.onebot11.description",
            "default": "OneBot11 适配器",
        }

    def test_get_meta_missing_platform_returns_none(self, manager):
        """未注册平台返回 None"""
        assert manager.get_meta("nope") is None

    def test_get_meta_fills_name_default(self, manager):
        """meta 缺 name 时以平台名补全"""
        manager._adapter_info["bare"] = {"meta": {}}
        assert manager.get_meta("bare")["name"] == "bare"


class TestHandlerMatchPrecompile:
    """_is_handler_match 的预编译消费与最小 dict 回退"""

    def test_precompiled_detail_matcher_consumed(self):
        from ErisPulse.Core.adapter import AdapterManager
        from ErisPulse.Core.text_match import compile_entry_matcher

        h = {"detail_type": "private", "_detail_matcher": compile_entry_matcher("private")}
        assert AdapterManager._is_handler_match(h, {}, "private") is True
        assert AdapterManager._is_handler_match(h, {}, "group") is False

    def test_precompiled_text_cond_consumed(self):
        from ErisPulse.Core.adapter import AdapterManager
        from ErisPulse.Core.text_match import compile_text_matcher

        h = {"pattern": "hi*", "_text_cond": compile_text_matcher("hi*", None)}
        msg = {"message": [{"type": "text", "data": {"text": "hi there"}}], "alt_message": "hi there"}
        assert AdapterManager._is_handler_match(h, msg, "private") is True
        msg_miss = {"message": [{"type": "text", "data": {"text": "bye"}}], "alt_message": "bye"}
        assert AdapterManager._is_handler_match(h, msg_miss, "private") is False

    def test_minimal_wrapper_falls_back(self):
        """非 on() 路径构造的最小包装器（如 Event.wait_for）回退现场编译"""
        from ErisPulse.Core.adapter import AdapterManager

        h = {"func": lambda: None, "platform": None}
        assert AdapterManager._is_handler_match(h, {}, "anything") is True


@pytest.mark.unit
class TestHandlerQueueBackpressure:
    """事件洪峰入队背压（_dispatch_handler_task 的待处理 Task 上限）"""

    @pytest.mark.asyncio
    async def test_overflow_drops_and_counts(self):
        """待处理数达到上限时丢弃调度、计数递增、返回 None"""
        mgr = AdapterManager()
        mgr._handler_queue_max_pending = 2  # 直接钉小上限（懒读缓存）

        async def slow(data):
            await asyncio.sleep(10)

        mgr._pending_handler_tasks = set()
        # 预填两个"在途"任务占满队列
        t1 = asyncio.ensure_future(slow({}))
        t2 = asyncio.ensure_future(slow({}))
        mgr._pending_handler_tasks.update({t1, t2})
        try:
            data = {"type": "message", "detail_type": "private", "platform": "p1"}
            result = mgr._dispatch_handler_task(slow, data, event_type="message", platform="p1")
            assert result is None
            assert mgr._handler_queue_overflow_count == 1
            # 队列腾空后恢复调度
            mgr._pending_handler_tasks.clear()
            result2 = mgr._dispatch_handler_task(slow, data, event_type="message", platform="p1")
            assert isinstance(result2, asyncio.Task)
            result2.cancel()
        finally:
            t1.cancel()
            t2.cancel()

    def test_record_drop_window_folding(self):
        """窗口折叠：窗口内首条记 WARNING，后续只累计折叠计数"""
        mgr = AdapterManager()
        mgr._handler_queue_overflow_warn_at = 0.0  # 窗口起点（单调钟零点）
        mgr._record_handler_queue_drop("h", "message", "p1", 10)
        assert mgr._handler_queue_overflow_count == 1
        assert mgr._handler_queue_overflow_suppressed == 0
        # 同一窗口内的后续丢弃：只累计，不再告警
        mgr._record_handler_queue_drop("h", "message", "p1", 10)
        mgr._record_handler_queue_drop("h", "message", "p1", 10)
        assert mgr._handler_queue_overflow_count == 3
        assert mgr._handler_queue_overflow_suppressed == 2

    @pytest.mark.asyncio
    async def test_overflow_emits_single_warning_per_window(self, caplog):
        """洪峰连续丢弃：一个窗口只产生一条 WARNING 记录"""
        mgr = AdapterManager()
        mgr._handler_queue_max_pending = 1

        async def slow(data):
            await asyncio.sleep(10)

        mgr._pending_handler_tasks = set()
        t1 = asyncio.ensure_future(slow({}))
        mgr._pending_handler_tasks.add(t1)
        try:
            data = {"type": "message", "detail_type": "private", "platform": "p1"}
            with caplog.at_level("WARNING"):
                for _ in range(5):
                    assert mgr._dispatch_handler_task(
                        slow, data, event_type="message", platform="p1"
                    ) is None
            assert mgr._handler_queue_overflow_count == 5
            assert mgr._handler_queue_overflow_suppressed == 4
            # 5 次丢弃仅 1 条告警（窗口首条；丢弃路径无其他 WARNING 来源）
            assert len([r for r in caplog.records if r.levelname == "WARNING"]) == 1
        finally:
            t1.cancel()

    def test_queue_limit_zero_means_unlimited(self):
        """上限 0 = 不限（懒读返回钳制后的非负值）"""
        mgr = AdapterManager()
        mgr._handler_queue_max_pending = 0
        assert mgr._get_handler_queue_limit() == 0


@pytest.mark.unit
class TestSendWrapCache:
    """SendDSL 发送方法包装缓存（分配热点优化，行为不变）"""

    def test_same_name_returns_cached_callable(self):
        """同一实例重复访问同名 send 方法返回同一 wrapped callable"""
        from ErisPulse.Core.Bases.adapter import _wrap_send_method  # noqa: F401

        dsl = SendDSL(Mock())
        first = dsl.Text
        second = dsl.Text
        assert first is second

    def test_cache_cleared_on_rule_change(self):
        """规则变更（Hook 注册）后缓存失效重建"""
        calls: list = []

        def hook(*args, **kwargs):
            calls.append(1)

        dsl = SendDSL(Mock())
        first = dsl.Text
        dsl.Hook(hook)
        second = dsl.Text
        assert first is not second


# ==================== 事件账户上下文兜底绑定测试 ====================


class TestEventAccountContext:
    """分发入口注入触发账户，Send / Api 链路未显式指定时兜底绑定"""

    @pytest.fixture
    def manager(self):
        return AdapterManager()

    def _message_event(self, event_id, self_id="bot_a"):
        return {
            "id": event_id,
            "time": 1234567890,
            "type": "message",
            "detail_type": "group",
            "platform": "test",
            "self": {"platform": "test", "user_id": self_id},
            "user_id": "u1",
            "group_id": "group_1",
            "message": [{"type": "text", "data": {"text": "hello"}}],
            "alt_message": "hello",
        }

    @pytest.mark.asyncio
    async def test_emit_injects_event_account(self, manager):
        from ErisPulse.runtime.context import get_current_event_account

        seen: list[str] = []

        @manager.on("message")
        async def handler(data):
            seen.append(get_current_event_account())

        await manager.emit(self._message_event("ev_ctx_1"))
        await asyncio.sleep(0)

        assert seen == ["bot_a"]

    def test_send_context_falls_back_to_event_account(self):
        from ErisPulse.runtime.context import current_event_account

        token = current_event_account.set("bot_a")
        try:
            send = SendDSL(base_adapter_stub(), "group", "123", None)
            assert send.send_context["account_id"] == "bot_a"
        finally:
            current_event_account.reset(token)

    def test_explicit_using_wins_over_context(self):
        from ErisPulse.runtime.context import current_event_account

        token = current_event_account.set("bot_a")
        try:
            send = SendDSL(base_adapter_stub(), "group", "123", "explicit")
            assert send.send_context["account_id"] == "explicit"
        finally:
            current_event_account.reset(token)

    def test_no_event_context_keeps_none(self):
        send = SendDSL(base_adapter_stub(), "group", "123", None)
        assert send.send_context["account_id"] is None

    def test_api_merge_falls_back_and_params_win(self):
        from ErisPulse.Core.Bases.api_dsl import ApiDSL
        from ErisPulse.runtime.context import current_event_account

        adapter = base_adapter_stub()
        token = current_event_account.set("bot_a")
        try:
            merged = ApiDSL(adapter)._merge_context({"x": 1})
            assert merged["account_id"] == "bot_a"
            # params 内显式携带 account_id 时不被上下文覆盖
            merged = ApiDSL(adapter)._merge_context({"account_id": "param"})
            assert merged["account_id"] == "param"
            # 显式 Using 永远优先
            merged = ApiDSL(adapter).Using("explicit")._merge_context({})
            assert merged["account_id"] == "explicit"
        finally:
            current_event_account.reset(token)

    def test_api_context_property_falls_back_to_event_account(self):
        from ErisPulse.Core.Bases.api_dsl import ApiDSL
        from ErisPulse.runtime.context import current_event_account

        token = current_event_account.set("bot_a")
        try:
            assert ApiDSL(base_adapter_stub()).api_context["account_id"] == "bot_a"
            assert ApiDSL(base_adapter_stub()).Using("explicit").api_context["account_id"] == "explicit"
        finally:
            current_event_account.reset(token)

    def test_request_context_falls_back_to_event_account(self):
        from ErisPulse.runtime.context import current_event_account

        token = current_event_account.set("bot_a")
        try:
            request = RequestDSL(base_adapter_stub(), "req_1", None)
            assert request.request_context["account_id"] == "bot_a"
            assert request.request_context["request_id"] == "req_1"
            explicit = request.Using("explicit")
            assert explicit.request_context["account_id"] == "explicit"
        finally:
            current_event_account.reset(token)


def base_adapter_stub():
    class StubAdapter(BaseAdapter):
        async def start(self):
            pass

        async def shutdown(self):
            pass

        async def call_api(self, endpoint: str, **params):
            return {"status": "ok", "retcode": 0, "data": {}, "message_id": "m1"}

    return StubAdapter()


# ==================== 跨账户重复受理关联测试 ====================


class TestCrossAccountReceipt:
    """跨账户重复受理关联（ErisPulse.framework.cross_account_policy）测试"""

    @pytest.fixture
    def manager(self):
        """创建适配器管理器实例"""
        manager = AdapterManager()
        manager._adapters.clear()
        manager._started_instances.clear()
        manager._adapter_info.clear()
        manager._onebot_handlers.clear()
        manager._raw_handlers.clear()
        manager._onebot_middlewares.clear()
        return manager

    @pytest.fixture
    def test_adapter_class(self):
        """创建测试适配器类"""
        class TestAdapter(BaseAdapter):
            ConfigClass = None

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint, **params):
                return {"status": "ok"}

        return TestAdapter

    @staticmethod
    def _message_event(
        event_id: str, self_id: str, sender_id: str = "user_1", group_id: str = "group_1"
    ) -> dict:
        return {
            "id": event_id,
            "time": 1234567890,
            "type": "message",
            "detail_type": "group",
            "platform": "test",
            "self": {"platform": "test", "user_id": self_id},
            "user_id": sender_id,
            "group_id": group_id,
            "message": [{"type": "text", "data": {"text": "hello"}}],
            "alt_message": "hello",
        }

    @pytest.mark.asyncio
    async def test_off_by_default_both_dispatched_without_field(self, manager):
        """默认 off：两个账户的同内容事件照常分发，不注入 multi_receipt"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        await manager.emit(self._message_event("ev_1", "bot_a"))
        await manager.emit(self._message_event("ev_2", "bot_b"))
        await asyncio.sleep(0)

        assert len(handler_called) == 2
        assert "multi_receipt" not in handler_called[0]
        assert "multi_receipt" not in handler_called[1]

    @pytest.mark.asyncio
    async def test_mark_injects_field_on_later_copy(self, manager):
        """mark：后续副本注入 multi_receipt 并照常分发，指向首个受理事件"""
        manager._cross_receipt_policy = "mark"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        await manager.emit(self._message_event("ev_1", "bot_a"))
        await manager.emit(self._message_event("ev_2", "bot_b"))
        await asyncio.sleep(0)

        assert len(handler_called) == 2
        assert "multi_receipt" not in handler_called[0]
        receipt = handler_called[1]["multi_receipt"]
        assert receipt == {"event_id": "ev_1", "self_id": "bot_a"}

    @pytest.mark.asyncio
    async def test_drop_discards_later_copy(self, manager):
        """drop：后续副本在分发入口丢弃，处理器只收到首个"""
        manager._cross_receipt_policy = "drop"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        await manager.emit(self._message_event("ev_1", "bot_a"))
        await manager.emit(self._message_event("ev_2", "bot_b"))
        await manager.emit(self._message_event("ev_3", "bot_c"))
        await asyncio.sleep(0)

        assert len(handler_called) == 1
        assert handler_called[0]["id"] == "ev_1"

    @pytest.mark.asyncio
    async def test_different_sender_not_correlated(self, manager):
        """不同发送者的同内容消息不判重"""
        manager._cross_receipt_policy = "drop"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        await manager.emit(self._message_event("ev_1", "bot_a", sender_id="user_1"))
        await manager.emit(self._message_event("ev_2", "bot_b", sender_id="user_2"))
        await asyncio.sleep(0)

        assert len(handler_called) == 2

    @pytest.mark.asyncio
    async def test_empty_alt_message_skipped(self, manager):
        """无 alt_message（无法安全比对内容）的事件不参与关联"""
        manager._cross_receipt_policy = "drop"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        event = self._message_event("ev_1", "bot_a")
        event["alt_message"] = ""
        await manager.emit(event)
        await manager.emit(self._message_event("ev_2", "bot_b"))
        await asyncio.sleep(0)

        assert len(handler_called) == 2

    @pytest.mark.asyncio
    async def test_non_message_events_skipped(self, manager):
        """非 message 事件不参与关联"""
        manager._cross_receipt_policy = "drop"
        handler_called = []

        @manager.on("notice")
        async def handler(data):
            handler_called.append(data)

        for event_id, self_id in (("ev_1", "bot_a"), ("ev_2", "bot_b")):
            await manager.emit(
                {
                    "id": event_id,
                    "type": "notice",
                    "detail_type": "group_member_increase",
                    "platform": "test",
                    "self": {"platform": "test", "user_id": self_id},
                    "group_id": "group_1",
                    "user_id": "user_1",
                    "alt_message": "hello",
                }
            )
        await asyncio.sleep(0)

        assert len(handler_called) == 2

    def test_adapter_registration_clears_receipts(self, manager, test_adapter_class):
        """适配器注册重置关联缓存（与事件去重缓存同口径）"""
        manager._cross_receipts[("test", "group_1", "user_1", "hash")] = (
            "bot_a",
            "ev_1",
            0.0,
        )
        manager.register("test_platform", test_adapter_class, {"version": "1.0.0"})
        assert len(manager._cross_receipts) == 0

    @staticmethod
    def _mention_message_event(
        event_id: str,
        self_id: str,
        mentioned_ids: list[str],
        sender_id: str = "user_1",
        account_id: str | None = None,
    ) -> dict:
        self_info: dict = {"platform": "test", "user_id": self_id}
        if account_id:
            self_info["account_id"] = account_id
        return {
            "id": event_id,
            "time": 1234567890,
            "type": "message",
            "detail_type": "group",
            "platform": "test",
            "self": self_info,
            "user_id": sender_id,
            "group_id": "group_1",
            "message": [
                *(
                    {"type": "mention", "data": {"user_id": target}}
                    for target in mentioned_ids
                ),
                {"type": "text", "data": {"text": "hello"}},
            ],
            "alt_message": "hello",
        }

    @pytest.mark.asyncio
    async def test_drop_preserves_mentioned_account_copy(self, manager):
        """drop：被 @ 的账户副本不参与关联——先到者占位也不丢被点名账户（误伤回归）"""
        manager._cross_receipt_policy = "drop"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        # 用户 @ bot_b：bot_a 副本先到、bot_b 副本后到——两者都应分发
        await manager.emit(
            self._mention_message_event("ev_1", "bot_a", mentioned_ids=["bot_b"])
        )
        await manager.emit(
            self._mention_message_event("ev_2", "bot_b", mentioned_ids=["bot_b"])
        )
        await asyncio.sleep(0)

        assert len(handler_called) == 2
        assert {event["id"] for event in handler_called} == {"ev_1", "ev_2"}

    @pytest.mark.asyncio
    async def test_mention_exempt_regardless_of_arrival_order(self, manager):
        """drop：@ 点名优待与到达顺序无关（后到的非点名副本仍被关联丢弃）"""
        manager._cross_receipt_policy = "drop"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        # 被 @ 的 bot_b 先到（豁免，不占关联位），bot_a 副本后到（首个受理，照常分发）
        await manager.emit(
            self._mention_message_event("ev_1", "bot_b", mentioned_ids=["bot_b"])
        )
        await manager.emit(
            self._mention_message_event("ev_2", "bot_a", mentioned_ids=["bot_b"])
        )
        await asyncio.sleep(0)

        assert len(handler_called) == 2

    @pytest.mark.asyncio
    async def test_mention_of_other_user_still_correlated(self, manager):
        """drop：mention 目标非任何本账户身份时不豁免（精确豁免，不放开泛 @）"""
        manager._cross_receipt_policy = "drop"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        await manager.emit(
            self._mention_message_event("ev_1", "bot_a", mentioned_ids=["user_9"])
        )
        await manager.emit(
            self._mention_message_event("ev_2", "bot_b", mentioned_ids=["user_9"])
        )
        await asyncio.sleep(0)

        assert len(handler_called) == 1
        assert handler_called[0]["id"] == "ev_1"

    @pytest.mark.asyncio
    async def test_mention_matches_account_id_alias(self, manager):
        """drop：mention 目标命中 account_id（动态账户别名）同样豁免"""
        manager._cross_receipt_policy = "drop"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        await manager.emit(
            self._mention_message_event(
                "ev_1", "bot_a", mentioned_ids=["acct_b"], account_id="acct_a"
            )
        )
        await manager.emit(
            self._mention_message_event(
                "ev_2", "bot_b", mentioned_ids=["acct_b"], account_id="acct_b"
            )
        )
        await asyncio.sleep(0)

        assert len(handler_called) == 2

    @pytest.mark.asyncio
    async def test_mark_does_not_mark_mentioned_copy(self, manager):
        """mark：被 @ 的账户副本不注入 multi_receipt；非点名副本仍照常标记"""
        manager._cross_receipt_policy = "mark"
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        # bot_a 先到（首个受理），bot_b 副本被 @ bot_b（豁免不标记），bot_c 非点名（标记）
        await manager.emit(
            self._mention_message_event("ev_1", "bot_a", mentioned_ids=["bot_b"])
        )
        await manager.emit(
            self._mention_message_event("ev_2", "bot_b", mentioned_ids=["bot_b"])
        )
        await manager.emit(
            self._mention_message_event("ev_3", "bot_c", mentioned_ids=["bot_b"])
        )
        await asyncio.sleep(0)

        assert len(handler_called) == 3
        assert "multi_receipt" not in handler_called[0]
        assert "multi_receipt" not in handler_called[1]
        assert handler_called[2]["multi_receipt"] == {"event_id": "ev_1", "self_id": "bot_a"}

    async def test_policy_hot_reload_on_config_change(self, manager):
        """策略配置变更热生效：惰性缓存随 config.set 事件失效并按新值重读"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        config.setConfig("ErisPulse.framework.cross_account_policy", "drop", immediate=True)
        assert manager._cross_receipt_active_policy() == "drop"

        await manager.emit(self._message_event("ev_1", "bot_a"))
        await manager.emit(self._message_event("ev_2", "bot_b"))
        await asyncio.sleep(0)
        assert len(handler_called) == 1

        config.setConfig("ErisPulse.framework.cross_account_policy", "off", immediate=True)
        assert manager._cross_receipt_policy is None

        await manager.emit(self._message_event("ev_3", "bot_a"))
        await manager.emit(self._message_event("ev_4", "bot_b"))
        await asyncio.sleep(0)
        assert len(handler_called) == 3

    @pytest.mark.asyncio
    async def test_session_binding_drops_non_bound_copy(self, manager):
        """会话绑定（独立于 cross_account_policy）：非归属账户副本丢弃，归属账户照常分发"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        config.setConfig(
            "ErisPulse.framework.session_accounts",
            {"test": {"group_1": "bot_a"}},
            immediate=True,
        )
        try:
            await manager.emit(self._message_event("ev_1", "bot_a"))
            await manager.emit(self._message_event("ev_2", "bot_b"))
            await asyncio.sleep(0)
        finally:
            config.setConfig("ErisPulse.framework.session_accounts", {}, immediate=True)

        assert len(handler_called) == 1
        assert handler_called[0]["id"] == "ev_1"

    @pytest.mark.asyncio
    async def test_session_binding_mention_exempts_non_bound(self, manager):
        """会话绑定下 at 点名优待：被点名的非归属账户副本仍放行"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        config.setConfig(
            "ErisPulse.framework.session_accounts",
            {"test": {"group_1": "bot_a"}},
            immediate=True,
        )
        try:
            # 归属账户普通消息分发
            await manager.emit(self._message_event("ev_1", "bot_a"))
            # 非归属账户的普通副本丢弃
            await manager.emit(self._message_event("ev_2", "bot_b"))
            # 非归属账户被 @ 的副本放行
            await manager.emit(
                self._mention_message_event("ev_3", "bot_b", mentioned_ids=["bot_b"])
            )
            await asyncio.sleep(0)
        finally:
            config.setConfig("ErisPulse.framework.session_accounts", {}, immediate=True)

        assert {event["id"] for event in handler_called} == {"ev_1", "ev_3"}

    @pytest.mark.asyncio
    async def test_session_binding_other_session_unaffected(self, manager):
        """绑定仅作用于声明的会话：未绑定会话（策略默认 off）多账户副本照常逐一分发"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        config.setConfig(
            "ErisPulse.framework.session_accounts",
            {"test": {"group_1": "bot_a"}},
            immediate=True,
        )
        try:
            await manager.emit(self._message_event("ev_1", "bot_a", group_id="group_2"))
            await manager.emit(self._message_event("ev_2", "bot_b", group_id="group_2"))
            await asyncio.sleep(0)
        finally:
            config.setConfig("ErisPulse.framework.session_accounts", {}, immediate=True)

        assert len(handler_called) == 2

    @pytest.mark.asyncio
    async def test_session_binding_typed_key_isolates_detail_type(self, manager):
        """前缀键（group:123）与私聊会话（user:123）数值碰撞时互不命中"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        config.setConfig(
            "ErisPulse.framework.session_accounts",
            {"test": {"group:12345": "bot_a"}},
            immediate=True,
        )
        try:
            # 群 12345：绑定命中，非归属账户副本丢弃
            await manager.emit(self._message_event("ev_1", "bot_a", group_id="12345"))
            await manager.emit(self._message_event("ev_2", "bot_b", group_id="12345"))
            # 私聊 user 12345：detail_type 不同，绑定不命中，副本照常分发
            private_a = self._message_event("ev_3", "bot_a", group_id="12345")
            private_a.update({"detail_type": "private", "group_id": None})
            private_b = self._message_event("ev_4", "bot_b", group_id="12345")
            private_b.update({"detail_type": "private", "group_id": None})
            await manager.emit(private_a)
            await manager.emit(private_b)
            await asyncio.sleep(0)
        finally:
            config.setConfig("ErisPulse.framework.session_accounts", {}, immediate=True)

        assert {event["id"] for event in handler_called} == {"ev_1", "ev_3", "ev_4"}

    @pytest.mark.asyncio
    async def test_session_binding_account_id_alias_matches_owner(self, manager):
        """归属判定双口径：绑定值写 user_id 而事件侧为 account_id 时仍命中归属"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        config.setConfig(
            "ErisPulse.framework.session_accounts",
            {"test": {"group_1": "acct_a"}},
            immediate=True,
        )
        try:
            # 归属账户事件以 account_id 口径（user_id 为数字 id）
            event = self._message_event("ev_1", "9999")
            event["self"]["account_id"] = "acct_a"
            await manager.emit(event)
            # 非归属账户副本丢弃
            await manager.emit(self._message_event("ev_2", "bot_b"))
            await asyncio.sleep(0)
        finally:
            config.setConfig("ErisPulse.framework.session_accounts", {}, immediate=True)

        assert {event["id"] for event in handler_called} == {"ev_1"}

    @pytest.mark.asyncio
    async def test_session_binding_hot_reconfig(self, manager):
        """绑定实时读配置：运行中添加绑定立即生效"""
        handler_called = []

        @manager.on("message")
        async def handler(data):
            handler_called.append(data)

        await manager.emit(self._message_event("ev_1", "bot_a"))
        await manager.emit(self._message_event("ev_2", "bot_b"))
        await asyncio.sleep(0)
        assert len(handler_called) == 2

        config.setConfig(
            "ErisPulse.framework.session_accounts",
            {"test": {"group_1": "bot_a"}},
            immediate=True,
        )
        try:
            await manager.emit(self._message_event("ev_3", "bot_a"))
            await manager.emit(self._message_event("ev_4", "bot_b"))
            await asyncio.sleep(0)
        finally:
            config.setConfig("ErisPulse.framework.session_accounts", {}, immediate=True)

        assert {event["id"] for event in handler_called} == {"ev_1", "ev_2", "ev_3"}


class TestUpdateBotId:
    """运行期 bot_id 注册表与持久化"""

    def _make_multi(self):
        from dataclasses import dataclass

        @dataclass
        class BotConfig:
            bot_id: str = ""
            enabled: bool = True
            token: str = ""

        class MultiAdapter(BaseAdapter):
            ConfigClass = None
            AccountConfigClass = BotConfig

            async def start(self):
                pass

            async def shutdown(self):
                pass

            async def call_api(self, endpoint: str, **params):
                return {"status": "ok"}

        return MultiAdapter()

    def test_registry_lookup_resolves_before_property_scan(self):
        """注册表反查优先：bot_id 首次识别后立即可解析（不等快照刷新）"""
        adapter = self._make_multi()
        adapter._accounts_data = {
            "a": adapter.AccountConfigClass(bot_id="", enabled=True),
            "b": adapter.AccountConfigClass(bot_id="", enabled=True),
        }
        adapter.update_bot_id("b", "90001")
        name, cfg = adapter._resolve_account("90001")
        assert name == "b"
        assert cfg.bot_id == "90001"

    def test_persist_writes_config_only_on_change(self, monkeypatch):
        """配置持久化：值变化时写一次，重复识别不重复写"""
        adapter = self._make_multi()
        writes = []
        monkeypatch.setattr(
            "ErisPulse.Core.config.getConfig",
            lambda key, default=None: {},
        )
        monkeypatch.setattr(
            "ErisPulse.Core.config.setConfig",
            lambda key, value: writes.append((key, value)),
        )
        adapter.update_bot_id("default", "90001")
        adapter.update_bot_id("default", "90001")   # 重复识别（注册表已一致）
        assert len(writes) == 1
        assert writes[0][0].endswith("accounts.default.bot_id")
        assert writes[0][1] == "90001"

    def test_reassign_warns_on_owner_change(self, monkeypatch):
        """bot_id 归属变更（同 id 换账户）→ 告警且写新账户配置"""
        adapter = self._make_multi()
        writes = []
        monkeypatch.setattr(
            "ErisPulse.Core.config.getConfig", lambda key, default=None: {}
        )
        monkeypatch.setattr(
            "ErisPulse.Core.config.setConfig",
            lambda key, value: writes.append((key, value)),
        )
        adapter.update_bot_id("a", "90001")
        adapter.update_bot_id("b", "90001")   # 归属变更
        assert adapter._bot_id_registry["90001"] == "b"
        assert any("accounts.b.bot_id" in k for k, _ in writes)

    def test_empty_inputs_are_noop(self):
        adapter = self._make_multi()
        adapter.update_bot_id("", "90001")
        adapter.update_bot_id("a", "")
        assert adapter._bot_id_registry == {}
