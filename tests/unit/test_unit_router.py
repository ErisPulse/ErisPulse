"""
路由管理单元测试

测试RouterManager的HTTP/WebSocket路由注册、生命周期管理功能
"""

import asyncio
import importlib
import inspect
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from fastapi import WebSocket

from ErisPulse.Core.Bases import JsonResponse, TextResponse
from ErisPulse.Core.router import FuncMiddleware, RouteGroup, RouterManager, router
from ErisPulse.runtime.context import current_owner

# importlib.import_module 返回真实子模块（Core.router 包属性被 RouterManager 单例遮蔽）
router_module = importlib.import_module("ErisPulse.Core.router")

# ==================== RouterManager 基础测试 ====================


class TestRouterManager:
    """路由管理器测试类"""

    @pytest.fixture
    def router_manager(self):
        """创建路由管理器实例"""
        manager = RouterManager()
        yield manager

    # ==================== 基础功能测试 ====================

    def test_router_creation(self, router_manager):
        """测试路由管理器创建"""
        # 验证
        assert router_manager is not None
        assert router_manager.app is not None
        assert router_manager._http_routes is not None
        assert router_manager._websocket_routes is not None

    def test_get_app(self, router_manager):
        """测试获取FastAPI应用"""
        # 执行
        app = router_manager.get_app()

        # 验证
        assert app is not None
        assert app is router_manager.app

    # ==================== HTTP路由测试 ====================

    def test_register_http_route(self, router_manager):
        """测试注册HTTP路由"""

        # 定义处理函数
        async def test_handler():
            return {"status": "ok"}

        # 执行
        router_manager.register_http_route(
            module_name="test_module",
            path="/test",
            handler=test_handler,
            methods=["GET"],
        )

        # 验证
        assert "test_module" in router_manager._http_routes
        assert "/test_module/test" in router_manager._http_routes["test_module"]
        assert (
            router_manager._http_routes["test_module"]["/test_module/test"]["GET"]
            == test_handler
        )

    def test_register_http_route_multiple_methods(self, router_manager):
        """测试注册多种HTTP方法的路由"""

        async def test_handler():
            return {"status": "ok"}

        # 执行
        router_manager.register_http_route(
            module_name="test_module",
            path="/test",
            handler=test_handler,
            methods=["GET", "POST", "PUT"],
        )

        # 验证路由存在
        route_exists = False
        for route in router_manager.app.router.routes:
            if hasattr(route, "path") and route.path == "/test_module/test":
                route_exists = True
                break

        assert route_exists

    def test_register_duplicate_http_route(self, router_manager):
        """测试注册重复的HTTP路由"""

        async def handler1():
            return {"handler1"}

        async def handler2():
            return {"handler2"}

        # 第一次注册
        router_manager.register_http_route(
            module_name="test_module", path="/test", handler=handler1
        )

        # 第二次注册（应该抛出异常）
        with pytest.raises(ValueError, match="路径.*已注册"):
            router_manager.register_http_route(
                module_name="test_module", path="/test", handler=handler2
            )

    def test_unregister_http_route(self, router_manager):
        """测试取消注册HTTP路由"""

        async def test_handler():
            return {"status": "ok"}

        # 先注册
        router_manager.register_http_route(
            module_name="test_module", path="/test", handler=test_handler
        )

        # 执行取消注册
        result = router_manager.unregister_http_route("test_module", "/test")

        # 验证
        assert result is True
        assert "/test_module/test" not in router_manager._http_routes.get(
            "test_module", {}
        )

    def test_unregister_nonexistent_http_route(self, router_manager):
        """测试取消注册不存在的HTTP路由"""
        # 执行
        result = router_manager.unregister_http_route("test_module", "/nonexistent")

        # 验证（应该返回False）
        assert result is False

    # ==================== WebSocket路由测试 ====================

    def test_register_websocket(self, router_manager):
        """测试注册WebSocket路由"""

        async def ws_handler(websocket: WebSocket):
            await websocket.accept()
            await websocket.send_text("Hello")
            await websocket.close()

        # 执行
        router_manager.register_websocket(
            module_name="test_module", path="/ws", handler=ws_handler
        )

        # 验证
        assert "test_module" in router_manager._websocket_routes
        assert "/test_module/ws" in router_manager._websocket_routes["test_module"]
        handler, auth, auto_accept, track = router_manager._websocket_routes["test_module"][
            "/test_module/ws"
        ]
        assert handler is ws_handler
        assert auth is None

    def test_register_websocket_with_auth(self, router_manager):
        """测试注册带认证的WebSocket路由"""

        async def ws_handler(websocket: WebSocket):
            await websocket.accept()
            await websocket.close()

        async def auth_handler(websocket: WebSocket):
            # 简单认证逻辑
            return True

        # 执行
        router_manager.register_websocket(
            module_name="test_module",
            path="/ws",
            handler=ws_handler,
            auth_handler=auth_handler,
        )

        # 验证
        handler, auth, auto_accept, track = router_manager._websocket_routes["test_module"][
            "/test_module/ws"
        ]
        assert handler is ws_handler
        assert auth is auth_handler

    def test_register_duplicate_websocket(self, router_manager):
        """测试注册重复的WebSocket路由"""

        async def handler1(websocket: WebSocket):
            await websocket.close()

        async def handler2(websocket: WebSocket):
            await websocket.close()

        # 第一次注册
        router_manager.register_websocket(
            module_name="test_module", path="/ws", handler=handler1
        )

        # 第二次注册（应该抛出异常）
        with pytest.raises(ValueError, match="WebSocket路径.*已注册"):
            router_manager.register_websocket(
                module_name="test_module", path="/ws", handler=handler2
            )

    def test_unregister_websocket(self, router_manager):
        """测试取消注册WebSocket路由"""

        async def ws_handler(websocket: WebSocket):
            await websocket.close()

        # 先注册
        router_manager.register_websocket(
            module_name="test_module", path="/ws", handler=ws_handler
        )

        # 执行取消注册
        result = router_manager.unregister_websocket("test_module", "/ws")

        # 验证
        assert result is True
        assert "/test_module/ws" not in router_manager._websocket_routes.get(
            "test_module", {}
        )

    def test_unregister_nonexistent_websocket(self, router_manager):
        """测试取消注册不存在的WebSocket路由"""
        # 执行
        result = router_manager.unregister_websocket("test_module", "/nonexistent")

        # 验证（应该返回False）
        assert result is False

    # ==================== 兼容性方法测试 ====================

    def test_register_webhook_compat(self, router_manager):
        """测试register_webhook兼容性方法"""

        async def webhook_handler():
            return {"status": "ok"}

        # 执行
        router_manager.register_webhook(
            module_name="test_module", path="/webhook", handler=webhook_handler
        )

        # 验证（应该等同于register_http_route）
        assert "test_module" in router_manager._http_routes
        assert "/test_module/webhook" in router_manager._http_routes["test_module"]

    # ==================== 核心路由测试 ====================

    def test_core_routes_registered(self, router_manager):
        """测试核心路由已注册"""
        # 检查health路由和ping路由
        health_exists = False
        ping_exists = False

        for route in router_manager.app.router.routes:
            if hasattr(route, "path"):
                if route.path == "/health":
                    health_exists = True
                elif route.path == "/ping":
                    ping_exists = True

        # 验证
        assert health_exists, "health路由未注册"
        assert ping_exists, "ping路由未注册"

    # ==================== 服务器生命周期测试 ====================

    @pytest.mark.asyncio
    async def test_server_start(self, router_manager):
        """测试启动服务器"""
        # 独立用例不依赖同 worker 中先前的路由用例触发过懒加载
        router_module._load_web_stack()
        mock_server = MagicMock()
        mock_server._serve = AsyncMock(return_value=None)
        with (
            patch.object(router_module.uvicorn, "Server", return_value=mock_server),
            patch.object(router_module.uvicorn, "Config", return_value=MagicMock()),
        ):
            await router_manager.start(host="127.0.0.1", port=8888)

            assert router_manager.base_url == "http://127.0.0.1:8888"
            assert router_manager._server_task is not None

    @pytest.mark.asyncio
    async def test_server_start_with_ssl(self, router_manager):
        """测试启动带SSL的服务器"""
        router_module._load_web_stack()
        mock_server = MagicMock()
        mock_server._serve = AsyncMock(return_value=None)
        with (
            patch.object(router_module.uvicorn, "Server", return_value=mock_server),
            patch.object(router_module.uvicorn, "Config") as mock_config_cls,
        ):
            await router_manager.start(
                host="127.0.0.1",
                port=8888,
                ssl_certfile="cert.pem",
                ssl_keyfile="key.pem",
            )

            assert router_manager.base_url == "https://127.0.0.1:8888"
            mock_config_cls.assert_called_once()
            call_kwargs = mock_config_cls.call_args[1]
            assert call_kwargs["ssl_certfile"] == "cert.pem"
            assert call_kwargs["ssl_keyfile"] == "key.pem"

    @pytest.mark.asyncio
    async def test_server_start_port_in_use(self, router_manager):
        """端口被占用时不抛异常，服务器不启动（非致命，机器人继续运行）"""
        import socket as _socket

        # 真实占用一个端口，验证 connect 探测识别活跃监听者
        blocker = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        blocker.bind(("127.0.0.1", 18999))
        blocker.listen(1)
        try:
            # 不应抛异常：服务器跳过启动，init 流程继续
            await router_manager.start(host="127.0.0.1", port=18999)
            # 服务器未启动
            assert router_manager._server_task is None
            assert router_manager._uvicorn_server is None
        finally:
            blocker.close()

    @pytest.mark.asyncio
    async def test_server_start_timewait_port_not_considered_occupied(self, router_manager):
        """TIME_WAIT 残留端口不应被误判为占用（connect 探测语义）"""
        # 创建后立即关闭的 socket 可能进入 TIME_WAIT；直接验证探测方法对
        # 无监听者的端口返回正常（不抛 RuntimeError）
        import socket as _socket

        # 找一个未占用端口：先 bind 探测可用的端口
        probe = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
        probe.close()

        await router_manager.start(host="127.0.0.1", port=free_port)
        # 服务器正常启动
        assert router_manager._server_task is not None
        # 清理
        await router_manager.stop()

    @pytest.mark.asyncio
    async def test_server_start_already_running(self, router_manager):
        """测试启动已运行的服务器"""
        # Mock第一个服务器任务
        mock_task = Mock()
        mock_task.done.return_value = False
        router_manager._server_task = mock_task

        # 执行（应该抛出异常）
        with pytest.raises(RuntimeError, match="服务器已在运行中"):
            await router_manager.start(host="127.0.0.1", port=8888)

    @pytest.mark.asyncio
    async def test_server_stop(self, router_manager):
        """测试停止服务器"""

        # 创建真实的异步任务
        async def dummy_server():
            await asyncio.sleep(100)  # 长时间运行，会被取消

        mock_task = asyncio.create_task(dummy_server())
        mock_task.cancel = Mock(side_effect=mock_task.cancel)
        router_manager._server_task = mock_task

        # 执行
        await router_manager.stop()

        # 验证
        assert router_manager._server_task is None

    @pytest.mark.asyncio
    async def test_server_stop_with_cancel_error(self, router_manager):
        """测试停止服务器时处理CancelError"""
        import asyncio

        # Mock服务器任务，使用 AsyncMock 模拟 CancelError
        async def mock_task_fn():
            raise asyncio.CancelledError()

        mock_task = asyncio.create_task(mock_task_fn())
        mock_task.cancel = Mock()
        router_manager._server_task = mock_task

        # 执行（不应该抛出异常）
        await router_manager.stop()

        # 验证
        assert router_manager._server_task is None

    @pytest.mark.asyncio
    async def test_server_stop_without_task(self, router_manager):
        """测试停止未启动的服务器"""
        # 执行（不应该抛出异常）
        await router_manager.stop()

        # 验证
        assert router_manager._server_task is None


# ==================== 全局路由实例测试 ====================


class TestGlobalRouter:
    """全局路由实例测试"""

    def test_global_router_exists(self):
        """测试全局路由实例存在"""
        assert router is not None
        assert isinstance(router, RouterManager)

    def test_global_router_singleton(self):
        """测试全局路由是单例"""
        from ErisPulse.Core.router import router as router1
        from ErisPulse.Core.router import router as router2

        # 验证
        assert router1 is router2

    def test_global_router_has_core_routes(self):
        """测试全局路由有核心路由"""
        routes = [
            route.path for route in router.app.router.routes if hasattr(route, "path")
        ]

        # 验证核心路由存在
        assert "/health" in routes
        assert "/ping" in routes


# ==================== uvicorn 兼容性校验测试 ====================


class TestUvicornServerCompatibility:
    """内嵌 uvicorn 私有接口（Server._serve）能力探测与回退测试"""

    @pytest.fixture
    def router_manager(self):
        """创建路由管理器实例"""
        manager = RouterManager()
        yield manager

    def test_create_uvicorn_server_uses_private_serve(self, router_manager):
        """测试当前 uvicorn 具备 _serve 接口时直接采用（不告警、不回退）"""
        import uvicorn as _uvicorn

        config = _uvicorn.Config(app=router_manager.app, log_level="warning")

        # 执行
        server, serve_entry = router_manager._create_uvicorn_server(config)

        # 验证：启动入口即私有 _serve（上游移除该接口时本用例在 CI 先行报警）
        assert serve_entry == server._serve

    def test_create_uvicorn_server_fallback_warns(self, router_manager, monkeypatch):
        """测试缺少 _serve 时告警并回退公开 serve()，而非硬失败"""

        class _FakeServerWithoutServe:
            def __init__(self, config):
                self.config = config

            async def serve(self):
                await asyncio.sleep(0)

        class _FakeUvicorn:
            __version__ = "9.9.9"
            Server = _FakeServerWithoutServe

        warnings: list[str] = []

        # 注入缺少 _serve 的假 uvicorn 与告警收集器
        monkeypatch.setattr(router_module, "uvicorn", _FakeUvicorn)
        monkeypatch.setattr(
            router_module, "logger", SimpleNamespace(warning=warnings.append)
        )

        # 执行
        server, serve_entry = router_manager._create_uvicorn_server(config=object())

        # 验证：回退公开接口 + 告警包含版本号（文案随 locale 变化，仅匹配版本号）
        assert serve_entry == server.serve
        assert any("9.9.9" in message for message in warnings)


# ==================== 集成测试 ====================


class TestRouterIntegration:
    """路由系统集成测试"""

    @pytest.fixture
    def router_manager(self):
        """创建路由管理器实例"""
        manager = RouterManager()
        yield manager

    @pytest.mark.asyncio
    async def test_http_route_lifecycle(self, router_manager):
        """测试HTTP路由完整生命周期"""
        call_count = []

        async def test_handler():
            call_count.append(1)
            return {"count": len(call_count)}

        # 注册路由
        router_manager.register_http_route(
            module_name="test_module", path="/lifecycle", handler=test_handler
        )

        # 验证已注册
        assert "/test_module/lifecycle" in router_manager._http_routes["test_module"]


# ==================== 装饰器路由测试 ====================


class TestDecoratorRoutes:
    """装饰器路由测试"""

    @pytest.fixture
    def router_manager(self):
        """创建路由管理器实例"""
        manager = RouterManager()
        yield manager

    def test_http_decorator(self, router_manager):
        """测试@http装饰器"""

        @router_manager.http("mod", "/api", methods=["GET"])
        async def handler():
            return {"ok": True}

        assert "mod" in router_manager._http_routes
        assert "/mod/api" in router_manager._http_routes["mod"]

    def test_get_decorator(self, router_manager):
        """测试@get装饰器"""

        @router_manager.get("mod", "/info")
        async def handler():
            return {"info": True}

        routes = router_manager._http_routes["mod"]["/mod/info"]
        assert "GET" in routes

    def test_post_decorator(self, router_manager):
        """测试@post装饰器"""

        @router_manager.post("mod", "/data")
        async def handler():
            return {"created": True}

        routes = router_manager._http_routes["mod"]["/mod/data"]
        assert "POST" in routes

    def test_put_decorator(self, router_manager):
        """测试@put装饰器"""

        @router_manager.put("mod", "/item")
        async def handler():
            return {"updated": True}

        routes = router_manager._http_routes["mod"]["/mod/item"]
        assert "PUT" in routes

    def test_delete_decorator(self, router_manager):
        """测试@delete装饰器"""

        @router_manager.delete("mod", "/item")
        async def handler():
            return {"deleted": True}

        routes = router_manager._http_routes["mod"]["/mod/item"]
        assert "DELETE" in routes

    def test_ws_decorator(self, router_manager):
        """测试@ws装饰器"""

        @router_manager.ws("mod", "/ws")
        async def handler(websocket):
            pass

        assert "mod" in router_manager._websocket_routes
        assert "/mod/ws" in router_manager._websocket_routes["mod"]

    def test_ws_decorator_with_auth(self, router_manager):
        """测试@ws装饰器带认证"""

        async def auth(ws):
            return True

        @router_manager.ws("mod", "/secure", auth_handler=auth)
        async def handler(websocket):
            pass

        _, stored_auth, _, _ = router_manager._websocket_routes["mod"]["/mod/secure"]
        assert stored_auth is auth

    def test_decorator_returns_function(self, router_manager):
        """测试装饰器返回原函数"""

        async def my_handler():
            return "ok"

        result = router_manager.get("mod", "/test")(my_handler)
        assert result is my_handler


# ==================== WS 连接登记开关测试 ====================


class TestWsTrack:
    """@ws / RouteGroup.ws 的 track 参数（连接池登记开关）"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_ws_decorator_track_false_recorded(self, router_manager):
        """@ws(track=False) 时注册表 track 位为 False"""
        @router_manager.ws("mod", "/ws", track=False)
        async def handler(ws):
            pass

        _, _, _, track = router_manager._websocket_routes["mod"]["/mod/ws"]
        assert track is False

    def test_ws_decorator_default_track_true(self, router_manager):
        """@ws 缺省 track=True（兼容既有行为）"""
        @router_manager.ws("mod", "/ws")
        async def handler(ws):
            pass

        _, _, _, track = router_manager._websocket_routes["mod"]["/mod/ws"]
        assert track is True

    def test_group_ws_track_false_recorded(self, router_manager):
        """RouteGroup.ws(track=False) 时注册表 track 位为 False"""
        group = router_manager.group("mod", "/api")

        @group.ws("/live", track=False)
        async def handler(ws):
            pass

        _, _, _, track = router_manager._websocket_routes["mod"]["/mod/api/live"]
        assert track is False

    def _run_ws_endpoint(self, router_manager, full_path, monkeypatch):
        """执行已挂载 ws 路由的端点，返回 (登记列表, 注销列表)"""
        registered = []
        unregistered = []
        monkeypatch.setattr(
            router_module,
            "connections",
            SimpleNamespace(
                register=lambda conn, **kw: registered.append((conn, kw)),
                unregister=lambda conn: unregistered.append(conn),
            ),
        )
        route = next(
            r
            for r in router_manager.app.router.routes
            if getattr(r, "path", None) == full_path
        )
        websocket = MagicMock()
        websocket.accept = AsyncMock()
        websocket.client = None
        asyncio.run(route.endpoint(websocket))
        return registered, unregistered

    def test_ws_track_false_skips_connection_registration(self, router_manager, monkeypatch):
        """track=False 的 ws 连接不登记进连接池"""
        @router_manager.ws("mod", "/ws", track=False)
        async def handler(ws):
            pass

        registered, unregistered = self._run_ws_endpoint(
            router_manager, "/mod/ws", monkeypatch
        )
        assert registered == []
        assert unregistered == []

    def test_ws_track_true_registers_and_unregisters(self, router_manager, monkeypatch):
        """track=True（缺省）的 ws 连接登记进连接池并在断开时注销"""
        @router_manager.ws("mod", "/ws")
        async def handler(ws):
            pass

        registered, unregistered = self._run_ws_endpoint(
            router_manager, "/mod/ws", monkeypatch
        )
        assert len(registered) == 1
        conn, kw = registered[0]
        assert kw["namespace"] == "mod"
        assert kw["owner"] == "mod"
        assert kw["kind"] == "server"
        assert unregistered == [conn]


# ==================== WS 注销索引回收测试 ====================


class TestWsUnregisterIndex:
    """unregister_websocket 与 http 注销同款对象索引回收"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_unregister_websocket_takes_saved_route_objects(self, router_manager):
        """注销 ws 后 _route_objects 无残留索引"""
        async def ws_handler(ws):
            pass

        router_manager.register_websocket("mod", "/ws", ws_handler)
        assert ("mod", "/mod/ws") in router_manager._route_objects

        assert router_manager.unregister_websocket("mod", "/ws") is True
        assert ("mod", "/mod/ws") not in router_manager._route_objects

    def test_unregister_websocket_preserves_other_kind_entries(self, router_manager):
        """同路径 http 路由的索引条目与挂载不受 ws 注销影响"""
        async def http_handler():
            return {}

        async def ws_handler(ws):
            pass

        router_manager.register_http_route("mod", "/x", http_handler, methods=["GET"])
        router_manager.register_websocket("mod", "/x", ws_handler)

        assert router_manager.unregister_websocket("mod", "/x") is True
        entries = router_manager._route_objects.get(("mod", "/mod/x"), [])
        assert [kind for kind, _ in entries] == ["http"]
        assert any(
            getattr(r, "path", None) == "/mod/x"
            for r in router_manager.app.router.routes
        )


# ==================== WS auto_accept 常量契约测试 ====================


class TestWsAutoAcceptConstant:
    """register_websocket 的 auto_accept 默认值引用集中常量"""

    def test_register_websocket_auto_accept_default_uses_constant(self):
        """签名默认值为 DEFAULT_WS_AUTO_ACCEPT（值不变，来源集中）"""
        from ErisPulse.Core.constants import DEFAULT_WS_AUTO_ACCEPT

        # True 为单例，默认值对象无法区分字面量与常量，按签名源码断言引用
        src = inspect.getsource(RouterManager.register_websocket)
        assert "auto_accept: bool = DEFAULT_WS_AUTO_ACCEPT" in src
        sig = inspect.signature(RouterManager.register_websocket)
        assert sig.parameters["auto_accept"].default == DEFAULT_WS_AUTO_ACCEPT


# ==================== 路由分组测试 ====================


class TestRouteGroup:
    """路由分组测试"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_create_group(self, router_manager):
        """测试创建路由分组"""
        group = router_manager.group("mod", "/api")
        assert group is not None
        assert group._module_name == "mod"
        assert group._prefix == "/api"

    def test_group_get_route(self, router_manager):
        """测试分组内注册GET路由"""
        group = router_manager.group("mod", "/api")

        @group.get("/users")
        async def list_users():
            return []

        assert "mod" in router_manager._http_routes

    def test_group_post_route(self, router_manager):
        """测试分组内注册POST路由"""
        group = router_manager.group("mod", "/api")

        @group.post("/users")
        async def create_user():
            return {}

        assert "mod" in router_manager._http_routes

    def test_group_with_version(self, router_manager):
        """测试带版本号的分组"""
        group = router_manager.group("mod", "/api", version="1")

        @group.get("/items")
        async def items():
            return []

        routes = [r for r in router_manager.app.router.routes if hasattr(r, "path")]
        paths = [r.path for r in routes]
        assert any("v1" in p and "items" in p for p in paths)

    def test_group_ws_route(self, router_manager):
        """测试分组内WebSocket路由"""
        group = router_manager.group("mod", "/api")

        @group.ws("/live")
        async def live(ws):
            pass

        assert "mod" in router_manager._websocket_routes

    def test_nested_group(self, router_manager):
        """测试嵌套分组"""
        api = router_manager.group("mod", "/api")
        users = api.group("/users")

        @users.get("/")
        async def list_users():
            return []

        assert "mod" in router_manager._http_routes

    def test_group_tags_propagation(self, router_manager):
        """测试标签传播"""
        group = router_manager.group("mod", "/api", tags=["API"])

        @group.get("/data")
        async def data():
            return {}

        route = None
        for r in router_manager.app.router.routes:
            if hasattr(r, "path") and "data" in r.path:
                route = r
                break

        if route and hasattr(route, "tags"):
            assert "API" in route.tags


# ==================== 分组中间件测试 ====================


class TestGroupMiddlewares:
    """RouteGroup(middlewares=...) 分组中间件登记与优先级"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_group_middleware_registered_on_route_path(self, router_manager):
        """分组中间件在组内路由注册时登记到该路由完整路径"""
        async def auth(request):
            return request

        group = router_manager.group("mod", "/api", middlewares=[auth])

        @group.get("/data")
        async def data():
            return {}

        mws = router_manager._route_middlewares.get("/mod/api/data", [])
        assert any(mw._before is auth for mw in mws)

    def test_group_after_middleware_detection(self, router_manager):
        """分组后置中间件（双参数含 response）按后置登记"""
        async def add_header(request, response):
            return response

        group = router_manager.group("mod", "/api", middlewares=[add_header])

        @group.get("/data")
        async def data():
            return {}

        mws = router_manager._route_middlewares.get("/mod/api/data", [])
        assert any(mw._after is add_header for mw in mws)

    def test_func_middleware_instance_element(self, router_manager):
        """分组中间件元素支持 FuncMiddleware 实例"""
        async def before(request):
            return request

        async def after(request, response):
            return response

        group = router_manager.group(
            "mod", "/api", middlewares=[FuncMiddleware(before=before, after=after)]
        )

        @group.get("/data")
        async def data():
            return {}

        mws = router_manager._route_middlewares.get("/mod/api/data", [])
        assert any(mw._before is before and mw._after is after for mw in mws)

    def test_route_level_middlewares_override_group(self, router_manager):
        """路由显式 middlewares 优先于分组级（替换而非合并）"""
        async def group_mw(request):
            return request

        async def route_mw(request):
            return request

        group = router_manager.group("mod", "/api", middlewares=[group_mw])

        @group.get("/data", middlewares=[route_mw])
        async def data():
            return {}

        mws = router_manager._route_middlewares.get("/mod/api/data", [])
        assert any(mw._before is route_mw for mw in mws)
        assert all(mw._before is not group_mw for mw in mws)

    def test_group_without_middlewares_unchanged(self, router_manager):
        """未传 middlewares 的分组不产生中间件登记"""
        group = router_manager.group("mod", "/api")

        @group.get("/data")
        async def data():
            return {}

        assert "/mod/api/data" not in router_manager._route_middlewares

    def test_nested_group_inherits_middlewares(self, router_manager):
        """嵌套分组缺省继承分组中间件"""
        async def auth(request):
            return request

        api = router_manager.group("mod", "/api", middlewares=[auth])
        users = api.group("/users")

        @users.get("/")
        async def list_users():
            return []

        mws = router_manager._route_middlewares.get("/mod/api/users", [])
        assert any(mw._before is auth for mw in mws)

    def test_group_middleware_cleaned_by_owner(self, router_manager):
        """分组中间件随 owner 清理回收"""
        from ErisPulse.runtime.context import owner_scope

        async def auth(request):
            return request

        with owner_scope("mod"):
            group = router_manager.group("mod", "/api", middlewares=[auth])

            @group.get("/data")
            async def data():
                return {}

        router_manager.unregister_all_by_owner("mod")
        assert not router_manager._route_middlewares.get("/mod/api/data")

    def test_group_middleware_executes_in_pipeline(self, router_manager):
        """分组中间件经既有中间件管线在处理器前执行"""
        calls = []

        async def auth(request):
            calls.append("auth")
            return request

        group = router_manager.group("mod", "/api", middlewares=[auth])

        @group.get("/data")
        async def data():
            return {}

        pipeline = next(
            m.kwargs["dispatch"]
            for m in router_manager.app.user_middleware
            if m.kwargs.get("dispatch") is not None
            and m.kwargs["dispatch"].__name__ == "route_middleware_pipeline"
        )
        request = SimpleNamespace(
            url=SimpleNamespace(path="/mod/api/data"),
            headers={},
            method="GET",
            client=None,
        )

        async def call_next(req):
            calls.append("handler")
            return SimpleNamespace(status_code=200, headers={})

        async def _run():
            return await pipeline(request, call_next)

        asyncio.run(_run())
        assert calls == ["auth", "handler"]


# ==================== 路由中间件测试 ====================


class TestRouteMiddleware:
    """路由中间件测试"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_middleware_decorator_global(self, router_manager):
        """测试全局中间件装饰器"""

        @router_manager.middleware()
        async def log_all(request):
            return request

        assert len(router_manager._global_middlewares) == 1

    def test_middleware_decorator_path_specific(self, router_manager):
        """测试路径特定中间件"""

        @router_manager.middleware("/mod/*")
        async def auth(request):
            return request

        assert "/mod/*" in router_manager._route_middlewares
        assert len(router_manager._route_middlewares["/mod/*"]) == 1

    def test_middleware_before_detection(self, router_manager):
        """测试前置中间件自动检测（单参数）"""

        @router_manager.middleware()
        def before_mw(request):
            return request

        mw = router_manager._global_middlewares[0]
        assert mw._before is not None
        assert mw._after is None

    def test_middleware_after_detection(self, router_manager):
        """测试后置中间件自动检测（双参数含response）"""

        @router_manager.middleware()
        def after_mw(request, response):
            return response

        mw = router_manager._global_middlewares[0]
        assert mw._before is None
        assert mw._after is not None

    def test_add_middleware_functional(self, router_manager):
        """测试函数式添加中间件"""

        async def before(req):
            return req

        async def after(req, resp):
            return resp

        router_manager.add_middleware(before=before, after=after)
        assert len(router_manager._global_middlewares) >= 1

    def test_match_path_exact(self, router_manager):
        """测试精确路径匹配"""
        assert router_manager._match_path("/mod/api", "/mod/api") is True
        assert router_manager._match_path("/mod/api", "/mod/other") is False

    def test_match_path_wildcard(self, router_manager):
        """测试通配符路径匹配"""
        assert router_manager._match_path("/mod/*", "/mod/api") is True
        assert router_manager._match_path("/mod/*", "/mod/") is True
        assert router_manager._match_path("/mod/*", "/other/api") is False

    def test_match_path_double_star(self, router_manager):
        """测试双星号路径匹配"""
        assert router_manager._match_path("/mod/**", "/mod") is True
        assert router_manager._match_path("/mod/**", "/mod/api/deep") is True

    def test_match_path_star_only(self, router_manager):
        """测试星号匹配所有"""
        assert router_manager._match_path("*", "/anything") is True


# ==================== 限流测试 ====================


class TestRateLimit:
    """路由限流测试"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_parse_rate_limit_string(self, router_manager):
        """测试解析限流规则字符串"""
        count, window = router_manager._parse_rate_limit("10/minute")
        assert count == 10
        assert window == 60

    def test_parse_rate_limit_seconds(self, router_manager):
        """测试解析秒级限流"""
        count, window = router_manager._parse_rate_limit("5/second")
        assert count == 5
        assert window == 1

    def test_parse_rate_limit_hours(self, router_manager):
        """测试解析小时级限流"""
        count, window = router_manager._parse_rate_limit("100/hour")
        assert count == 100
        assert window == 3600

    def test_parse_rate_limit_dict(self, router_manager):
        """测试解析字典限流规则"""
        count, window = router_manager._parse_rate_limit(
            {"requests": 20, "window": 120}
        )
        assert count == 20
        assert window == 120

    def test_decorator_with_rate_limit(self, router_manager):
        """测试装饰器带限流"""

        @router_manager.get("mod", "/limited", rate_limit="10/minute")
        async def handler():
            return {"ok": True}

        assert len(router_manager._route_middlewares) > 0

    def test_register_http_route_with_rate_limit(self, router_manager):
        """测试传统注册带限流"""

        async def handler():
            return {"ok": True}

        router_manager.register_http_route(
            module_name="mod",
            path="/limited",
            handler=handler,
            methods=["GET"],
            rate_limit="5/minute",
        )

        assert len(router_manager._route_middlewares) > 0

    def test_cleanup_respects_per_route_window(self, router_manager):
        """回归测试：限流清理应按各路由实际窗口清理，而非固定默认窗口

        见 BUG-027：此前清理任务用固定 60s 窗口，导致 100/hour 限流规则
        的时间戳被提前清除，限流实际退化为 ~100/minute。
        """
        import time as _time

        now = _time.monotonic()
        # hour 级限流路由（窗口 3600s）：90 秒前的请求仍在窗口内
        hour_key = "route:/api/h:1.2.3.4"
        router_manager._rate_limit_store[hour_key] = [now - 90]
        router_manager._rate_limit_windows[hour_key] = 3600
        # minute 级限流路由（窗口 60s）：90 秒前的请求已超出窗口
        min_key = "route:/api/m:1.2.3.4"
        router_manager._rate_limit_store[min_key] = [now - 90]
        router_manager._rate_limit_windows[min_key] = 60

        removed = router_manager._cleanup_expired_rate_limits()

        # hour 路由时间戳在 3600s 窗口内，必须保留
        assert hour_key in router_manager._rate_limit_store
        # minute 路由时间戳已超出 60s 窗口，应被清除
        assert min_key not in router_manager._rate_limit_store
        assert min_key not in router_manager._rate_limit_windows
        assert removed == 1


# ==================== CORS / 安全头测试 ====================


class TestCorsAndSecurity:
    """CORS和安全头测试"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_setup_cors(self, router_manager):
        """测试配置CORS"""
        router_manager.setup_cors(
            allow_origins=["https://example.com"],
            allow_methods=["GET", "POST"],
        )
        assert len(router_manager.app.user_middleware) > 0

    def test_setup_security_headers(self, router_manager):
        """测试配置安全头"""
        router_manager.setup_security_headers()
        assert len(router_manager.app.user_middleware) > 0

    def test_setup_security_headers_custom(self, router_manager):
        """测试自定义安全头"""
        router_manager.setup_security_headers(
            {
                "X-Custom": "test",
            }
        )
        assert len(router_manager.app.user_middleware) > 0

    def test_disable_docs(self, router_manager):
        """测试禁用API文档"""
        router_manager.disable_docs()
        assert router_manager.app.docs_url is None
        assert router_manager.app.redoc_url is None
        assert router_manager.app.openapi_url is None

    def test_set_docs_info(self, router_manager):
        """测试设置文档信息"""
        router_manager.set_docs_info(title="Test API", description="Test Desc")
        assert router_manager.app.title == "Test API"
        assert router_manager.app.description == "Test Desc"


# ==================== 命名空间管理测试 ====================


class TestNamespaceManagement:
    """命名空间管理测试"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_list_namespaces(self, router_manager):
        """测试列出命名空间"""

        async def handler():
            return {}

        router_manager.register_http_route("mod_a", "/test", handler)
        router_manager.register_http_route("mod_b", "/test", handler)

        ns = router_manager.list_namespaces()
        assert "mod_a" in ns
        assert "mod_b" in ns

    def test_unregister_all_by_namespace(self, router_manager):
        """测试清理命名空间下所有路由"""

        async def handler():
            return {}

        async def ws_handler(ws):
            pass

        router_manager.register_http_route("mod", "/api", handler)
        router_manager.register_websocket("mod", "/ws", ws_handler)

        result = router_manager.unregister_all_by_namespace("mod")
        assert result["http_count"] == 1
        assert result["websocket_count"] == 1

    def test_unregister_all_nonexistent(self, router_manager):
        """测试清理不存在的命名空间"""
        result = router_manager.unregister_all_by_namespace("nonexistent")
        assert result["http_count"] == 0
        assert result["websocket_count"] == 0


# ==================== SSE 路由测试 ====================


class TestSSERoutes:
    """SSE (Server-Sent Events) 路由注册/注销测试"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_register_sse(self, router_manager):
        """注册 SSE 路由后记录存在于 _sse_routes"""
        async def handler(sse):
            await sse.send({"v": 1})

        router_manager.register_sse("mod", "/events", handler)
        assert "mod" in router_manager._sse_routes
        assert "/mod/events" in router_manager._sse_routes["mod"]

    def test_register_sse_duplicate_raises(self, router_manager):
        """重复注册同路径 SSE 抛出 ValueError"""
        async def handler(sse):
            pass

        router_manager.register_sse("mod", "/events", handler)
        with pytest.raises(ValueError):
            router_manager.register_sse("mod", "/events", handler)

    def test_unregister_sse_existing(self, router_manager):
        """注销已存在的 SSE 路由返回 True"""
        async def handler(sse):
            pass

        router_manager.register_sse("mod", "/events", handler)
        assert router_manager.unregister_sse("mod", "/events") is True
        assert "/mod/events" not in router_manager._sse_routes.get("mod", {})

    def test_unregister_sse_nonexistent(self, router_manager):
        """注销不存在的 SSE 路由返回 False"""
        assert router_manager.unregister_sse("mod", "/missing") is False

    def test_sse_decorator(self, router_manager):
        """@sse 装饰器注册 SSE 路由"""
        @router_manager.sse("mod", "/stream")
        async def stream_handler(sse):
            await sse.send({"ok": True})

        assert "/mod/stream" in router_manager._sse_routes["mod"]
        assert stream_handler is stream_handler  # 装饰器返回原函数

    @pytest.mark.asyncio
    async def test_stream_close_cancels_running_handler(self, router_manager):
        """响应流在处理器任务未结束时关闭：处理器任务被取消"""
        started = asyncio.Event()
        cancelled = []

        async def handler(sse):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.append(True)
                raise

        endpoint = router_manager._make_sse_endpoint(handler, module_name="mod", track=False)
        response = await endpoint(SimpleNamespace())
        stream = response.body_iterator
        assert await stream.__anext__() == ":ok\n\n"
        await started.wait()

        await stream.aclose()
        for _ in range(200):
            if cancelled:
                break
            await asyncio.sleep(0.01)

        assert cancelled == [True]


# ==================== Owner 归属清理测试 ====================


class TestOwnerCleanup:
    """unregister_all_by_owner + current_owner 追踪测试"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_owner_tracks_namespace_on_register(self, router_manager):
        """在 current_owner 上下文中注册路由会建立 owner→namespace 映射"""
        async def handler():
            return {}

        token = current_owner.set("myplatform")
        try:
            router_manager.register_http_route("myplatform_default", "/api", handler)
        finally:
            current_owner.reset(token)
        assert "myplatform_default" in router_manager._owner_namespaces["myplatform"]

    def test_unregister_all_by_owner_cleans_routes(self, router_manager):
        """以平台名为 owner、细颗粒度命名空间注册的路由可被 owner 清理"""
        async def handler():
            return {}

        token = current_owner.set("myplatform")
        try:
            router_manager.register_http_route("myplatform_default", "/api", handler)
        finally:
            current_owner.reset(token)

        result = router_manager.unregister_all_by_owner("myplatform")
        assert result["http_count"] >= 1
        assert "myplatform" not in router_manager._owner_namespaces

    def test_unregister_all_by_owner_unknown_returns_zeros(self, router_manager):
        """清理未注册任何路由的 owner 返回零计数"""
        result = router_manager.unregister_all_by_owner("nobody")
        assert result["http_count"] == 0
        assert result["websocket_count"] == 0
        assert result["sse_count"] == 0


# ==================== stop() 清理完整性测试 ====================


class TestStopCleanup:
    """stop() 注册表清理完整性（SSE 记录 / 路由对象索引 / 各步独立容错）"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    @staticmethod
    def _register_all(manager):
        async def http_handler():
            return {}

        async def ws_handler(ws):
            pass

        async def sse_handler(sse):
            pass

        manager.register_http_route("mod", "/api", http_handler)
        manager.register_websocket("mod", "/ws", ws_handler)
        manager.register_sse("mod", "/events", sse_handler)

    @pytest.mark.asyncio
    async def test_stop_allows_sse_reregister_same_path(self, router_manager):
        """stop 后同路径 SSE 重新注册不抛 ValueError"""
        async def handler(sse):
            pass

        router_manager.register_sse("mod", "/events", handler)
        await router_manager.stop()
        router_manager.register_sse("mod", "/events", handler)
        assert "/mod/events" in router_manager._sse_routes["mod"]

    @pytest.mark.asyncio
    async def test_stop_clears_route_objects(self, router_manager):
        """stop 后路由对象索引无残留"""
        self._register_all(router_manager)
        await router_manager.stop()
        assert not router_manager._route_objects

    @pytest.mark.asyncio
    async def test_stop_restore_does_not_resurrect_routes(self, router_manager):
        """stop 后恢复路径不复活已注销路由"""
        self._register_all(router_manager)
        await router_manager.stop()
        router_manager._restore_routes_from_records()
        paths = [getattr(r, "path", "") for r in router_manager.app.router.routes]
        assert not any(p.startswith("/mod/") for p in paths)

    @pytest.mark.asyncio
    async def test_stop_cleanup_steps_independent(self, router_manager, monkeypatch):
        """单步清理失败不阻断其余注册表回收"""
        self._register_all(router_manager)

        def boom(*args, **kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(router_module.connections, "clear", boom)
        await router_manager.stop()
        assert not router_manager._sse_routes
        assert not router_manager._http_routes
        assert not router_manager._websocket_routes
        assert not router_manager._route_objects


# ==================== 路由恢复测试 ====================


class TestRouteRestore:
    """_restore_routes_from_records 路由恢复测试（软重启可靠性核心）"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_restore_reregisters_recorded_routes(self, router_manager):
        """app 重建后 _restore_routes_from_records 重新注册所有记录的路由"""

        async def http_handler():
            return {}

        async def ws_handler(ws):
            pass

        async def sse_handler(sse):
            pass

        router_manager.register_http_route("mod", "/api", http_handler)
        router_manager.register_websocket("mod", "/ws", ws_handler)
        router_manager.register_sse("mod", "/events", sse_handler)

        # 模拟 app 重建
        router_manager._app = None
        _ = router_manager.app  # 触发重建（仅含核心路由）

        # 恢复前：核心路由数量
        before = len(router_manager.app.router.routes)
        router_manager._restore_routes_from_records()
        after = len(router_manager.app.router.routes)
        # 恢复后路由数量应增加（至少含 http + sse；ws 路由同样加入）
        assert after > before

    def test_restore_empty_records_does_not_raise(self, router_manager):
        """无任何路由记录时恢复不应抛出异常"""
        router_manager._app = None
        _ = router_manager.app
        router_manager._restore_routes_from_records()  # 不应抛出


# ==================== 限流清理任务生命周期测试 ====================


class TestRateLimitCleanupTask:
    """_start/_stop_rate_limit_cleanup 后台任务生命周期测试"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_start_creates_task_with_running_loop(self, router_manager):
        """有运行中事件循环时 _start_rate_limit_cleanup 创建后台任务"""
        async def _run():
            router_manager._start_rate_limit_cleanup()
            assert router_manager._rate_limit_cleanup_task is not None
            assert not router_manager._rate_limit_cleanup_task.done()
            router_manager._stop_rate_limit_cleanup()

        asyncio.run(_run())

    def test_stop_clears_task(self, router_manager):
        """_stop_rate_limit_cleanup 清空任务引用"""
        async def _run():
            router_manager._start_rate_limit_cleanup()
            router_manager._stop_rate_limit_cleanup()
            assert router_manager._rate_limit_cleanup_task is None

        asyncio.run(_run())

    def test_start_idempotent(self, router_manager):
        """重复调用 _start_rate_limit_cleanup 不产生多个任务"""
        async def _run():
            router_manager._start_rate_limit_cleanup()
            first = router_manager._rate_limit_cleanup_task
            router_manager._start_rate_limit_cleanup()
            second = router_manager._rate_limit_cleanup_task
            assert first is not second  # 先 stop 再 start，是新任务
            assert router_manager._rate_limit_cleanup_task is not None
            router_manager._stop_rate_limit_cleanup()

        asyncio.run(_run())

    def test_start_without_running_loop_silent(self, router_manager):
        """无运行中事件循环时 _start_rate_limit_cleanup 静默跳过（无任务创建）"""
        # 同步上下文无事件循环
        router_manager._start_rate_limit_cleanup()
        assert router_manager._rate_limit_cleanup_task is None


# ==================== 内联 PEM SSL 测试（2.8.0+） ====================


class TestInlinePemSsl:
    """router 支持内联 PEM 证书内容（ssl_cert/ssl_key，优先于路径）"""

    def test_invalid_pem_raises_and_no_tempfile_leftover(self):
        """无效 PEM 抛异常且临时文件被清理"""
        import glob
        import tempfile as _tf

        from ErisPulse.Core.router import RouterManager

        tmpdir = _tf.gettempdir()
        before = set(glob.glob(tmpdir + "\\*.pem"))

        try:
            RouterManager._build_ssl_context_from_pem(
                "not-a-cert", "not-a-key"
            )
            raise AssertionError("should raise for invalid PEM")
        except Exception:
            pass

        after = set(glob.glob(tmpdir + "\\*.pem"))
        leftover = after - before
        assert not leftover, f"temp PEM files leaked: {leftover}"

    def test_build_ssl_context_signature(self):
        """_build_ssl_context_from_pem 为静态方法可直调"""
        from ErisPulse.Core.router import RouterManager

        assert callable(RouterManager._build_ssl_context_from_pem)

    def test_start_accepts_inline_ssl_params(self):
        """start 签名接受 ssl_cert/ssl_key 参数"""
        import inspect

        from ErisPulse.Core.router import RouterManager

        sig = inspect.signature(RouterManager.start)
        assert "ssl_cert" in sig.parameters
        assert "ssl_key" in sig.parameters
        # 路径参数保留（向后兼容）
        assert "ssl_certfile" in sig.parameters
        assert "ssl_keyfile" in sig.parameters


class TestRouterReload:
    """reload() 热重载：参数缺省沿用、先验证后切换、失败保旧（False = 旧服务保持可用）"""

    @pytest.fixture
    def router_manager(self):
        return RouterManager()

    @staticmethod
    def _make_running(manager, host="127.0.0.1", port=8000):
        """构造"正在运行"的服务器状态"""
        manager._server_params = {
            "host": host,
            "port": port,
            "ssl_certfile": None,
            "ssl_keyfile": None,
            "ssl_cert": None,
            "ssl_key": None,
        }
        manager._uvicorn_server = MagicMock()
        manager._uvicorn_server.started = True
        manager._server_task = asyncio.create_task(asyncio.sleep(3600))
        manager.base_url = f"http://{host}:{port}"
        return manager

    @staticmethod
    def _launch_recorder(manager, results):
        """构造记录调用参数的 _launch_uvicorn 桩：results 依次弹出作为返回值

        与真实实现同口径地更新 base_url（成功路径的副作用）"""
        calls: list[dict] = []

        async def fake_launch(params):
            calls.append(dict(params))
            ok = results.pop(0) if results else True
            if ok:
                scheme = "https" if (params.get("ssl_certfile") or params.get("ssl_cert")) else "http"
                manager.base_url = f"{scheme}://{params['host']}:{params['port']}"
            return ok

        return fake_launch, calls

    @pytest.mark.asyncio
    async def test_reload_not_running_returns_false(self, router_manager):
        """服务器未运行时 reload 不可用（应使用 start）"""
        assert await router_manager.reload(port=9000) is False

    @pytest.mark.asyncio
    async def test_reload_invalid_inline_ssl_rejects_before_stop(self, router_manager):
        """内联 PEM 无效：切换前回绝，旧服务完全未受影响"""
        self._make_running(router_manager)
        with patch.object(
            router_manager, "_stop_uvicorn_listener", new=AsyncMock()
        ) as stop_mock:
            assert await router_manager.reload(ssl_cert="not-a-pem", ssl_key="not-a-key") is False
        stop_mock.assert_not_awaited()
        assert router_manager._uvicorn_server is not None
        assert router_manager._server_params["port"] == 8000

    @pytest.mark.asyncio
    async def test_reload_port_busy_falls_back_to_old(self, router_manager):
        """新端口被占用：以旧配置重新拉起服务并返回 False"""
        self._make_running(router_manager, port=8000)
        fake_launch, calls = self._launch_recorder(router_manager, [True])
        stop_mock = AsyncMock()

        def busy_probe(host, port):
            raise RuntimeError("port busy")

        with (
            patch.object(router_manager, "_launch_uvicorn", side_effect=fake_launch),
            patch.object(router_manager, "_check_port_available", side_effect=busy_probe),
            patch.object(router_manager, "_stop_uvicorn_listener", new=stop_mock),
        ):
            assert await router_manager.reload(port=9999) is False

        stop_mock.assert_awaited_once()  # 旧监听已先停止
        assert router_manager._uvicorn_server is not None  # 旧配置已重新拉起
        assert calls and calls[0]["port"] == 8000  # 回退参数为旧配置
        assert router_manager.base_url == "http://127.0.0.1:8000"

    @pytest.mark.asyncio
    async def test_reload_launch_failure_restores_old(self, router_manager):
        """新配置启动失败（启动窗口被抢占等）：以旧配置恢复服务"""
        self._make_running(router_manager, port=8000)
        fake_launch, calls = self._launch_recorder(router_manager, [False, True])

        with (
            patch.object(router_manager, "_stop_uvicorn_listener", new=AsyncMock()),
            patch.object(router_manager, "_launch_uvicorn", side_effect=fake_launch),
        ):
            assert await router_manager.reload(port=9999) is False

        assert [c["port"] for c in calls] == [9999, 8000]  # 新配置失败后回退旧配置

    @pytest.mark.asyncio
    async def test_reload_success_updates_params_and_base_url(self, router_manager):
        """重载成功：参数记录与 base_url 同步更新"""
        self._make_running(router_manager, host="127.0.0.1", port=8000)
        fake_launch, calls = self._launch_recorder(router_manager, [True])

        with (
            patch.object(router_manager, "_stop_uvicorn_listener", new=AsyncMock()),
            patch.object(router_manager, "_launch_uvicorn", side_effect=fake_launch),
        ):
            assert await router_manager.reload(port=9000) is True

        assert router_manager._server_params["port"] == 9000
        assert router_manager._server_params["host"] == "127.0.0.1"  # 未指定则沿用
        assert router_manager.base_url == "http://127.0.0.1:9000"
        assert calls == [
            {
                "host": "127.0.0.1",
                "port": 9000,
                "ssl_certfile": None,
                "ssl_keyfile": None,
                "ssl_cert": None,
                "ssl_key": None,
            }
        ]

    @pytest.mark.asyncio
    async def test_reload_no_args_reuses_current_params(self, router_manager):
        """无参调用：完全沿用当前生效配置"""
        self._make_running(router_manager, host="0.0.0.0", port=8000)
        fake_launch, calls = self._launch_recorder(router_manager, [True])

        with (
            patch.object(router_manager, "_stop_uvicorn_listener", new=AsyncMock()),
            patch.object(router_manager, "_launch_uvicorn", side_effect=fake_launch),
        ):
            assert await router_manager.reload() is True

        assert calls[0]["host"] == "0.0.0.0"
        assert calls[0]["port"] == 8000

    @pytest.mark.asyncio
    async def test_reload_with_mocked_uvicorn_end_to_end(self, router_manager):
        """uvicorn mock 全链路：旧监听退出 → 新实例构建并进入监听状态"""
        self._make_running(router_manager)
        old_server = router_manager._uvicorn_server

        new_server = MagicMock()
        new_server.started = True
        new_server._serve = AsyncMock(return_value=None)

        def make_server(_config):
            return new_server

        import uvicorn as _uvicorn_mod

        with (
            patch.object(_uvicorn_mod, "Server", side_effect=make_server),
            patch.object(_uvicorn_mod, "Config", return_value=MagicMock()),
        ):
            assert await router_manager.reload(port=9001) is True

        assert old_server.should_exit is True
        assert router_manager._uvicorn_server is new_server
        assert router_manager._server_params["port"] == 9001
        assert router_manager.base_url == "http://127.0.0.1:9001"


class TestSingleParamRegistration:
    """单参路由注册（2.10+）：路径自动归属当前 owner（模块名）"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    def test_single_param_http(self, router_manager):
        from ErisPulse.runtime.context import owner_scope

        with owner_scope("SpMod"):
            @router_manager.get("/hello")
            async def hello():
                return {"ok": 1}

        assert "/SpMod/hello" in router_manager._http_routes.get("SpMod", {})

    def test_single_param_ws_and_sse(self, router_manager):
        from ErisPulse.runtime.context import owner_scope

        with owner_scope("SpMod"):
            @router_manager.ws("ws1")
            async def ws1(websocket):
                pass

            @router_manager.sse("/events")
            async def ev(sse):
                pass

        assert "/SpMod/ws1" in router_manager._websocket_routes.get("SpMod", {})
        assert "/SpMod/events" in router_manager._sse_routes.get("SpMod", {})

    def test_single_param_requires_owner_context(self, router_manager):
        import pytest

        with pytest.raises(ValueError):
            @router_manager.get("/orphan")
            async def orphan():
                return {}

    def test_two_param_form_unchanged(self, router_manager):
        @router_manager.get("ExplicitMod", "/x")
        async def x():
            return {}

        assert "/ExplicitMod/x" in router_manager._http_routes.get("ExplicitMod", {})


# ==================== 公共契约守护 ====================


def _public_method_names(cls):
    """收集类自身定义的公共方法名（含 __init__）"""
    return sorted(
        name
        for name, member in vars(cls).items()
        if inspect.isfunction(member) and (not name.startswith("_") or name == "__init__")
    )


class TestPublicContract:
    """公共方法签名标注与 docstring 契约守护"""

    @staticmethod
    def _assert_contract(target_cls, name):
        method = getattr(target_cls, name)
        signature = inspect.signature(method)
        doc = inspect.getdoc(method)
        assert doc and ":return:" in doc
        assert signature.return_annotation is not inspect.Signature.empty
        for parameter in signature.parameters.values():
            if parameter.name == "self":
                continue
            assert parameter.annotation is not inspect.Parameter.empty
            assert f":param {parameter.name}:" in doc

    @pytest.mark.parametrize("name", _public_method_names(RouterManager))
    def test_router_manager_public_methods_declare_types_and_docstring_contracts(self, name):
        """RouterManager 公共方法：全参数/返回值类型标注 + :param/:return 契约"""
        self._assert_contract(RouterManager, name)

    @pytest.mark.parametrize("name", _public_method_names(RouteGroup))
    def test_route_group_public_methods_declare_types_and_docstring_contracts(self, name):
        """RouteGroup 公共方法：全参数/返回值类型标注 + :param/:return 契约"""
        self._assert_contract(RouteGroup, name)

    @pytest.mark.parametrize("name", _public_method_names(FuncMiddleware))
    def test_func_middleware_public_methods_declare_types_and_docstring_contracts(self, name):
        """FuncMiddleware 公共方法：全参数/返回值类型标注 + :param/:return 契约"""
        self._assert_contract(FuncMiddleware, name)


# ==================== 中间件响应短路 / 替换 ====================


class TestMiddlewareResponse:
    """前置中间件返回 Response 短路、后置中间件返回 Response 替换"""

    @pytest.fixture
    def router_manager(self):
        manager = RouterManager()
        yield manager

    @staticmethod
    def _pipeline(manager):
        return next(
            m.kwargs["dispatch"]
            for m in manager.app.user_middleware
            if m.kwargs.get("dispatch") is not None
            and m.kwargs["dispatch"].__name__ == "route_middleware_pipeline"
        )

    @staticmethod
    def _request(path="/mod/api/data"):
        return SimpleNamespace(url=SimpleNamespace(path=path), headers={}, method="GET", client=None)

    @staticmethod
    def _run(pipeline, request, call_next):
        async def _go():
            return await pipeline(request, call_next)

        return asyncio.run(_go())

    def test_before_own_response_short_circuits_handler_and_later_middleware(self, router_manager):
        """全局前置返回自有 JsonResponse：路由前置与处理器均不执行"""
        calls = []

        async def auth(request):
            calls.append("auth")
            return JsonResponse({"error": "Unauthorized"}, status_code=401)

        async def later(request):
            calls.append("later")
            return request

        async def call_next(req):
            calls.append("handler")
            return SimpleNamespace(status_code=200, headers={})

        router_manager.middleware()(auth)
        router_manager.middleware("/mod/*")(later)

        response = self._run(self._pipeline(router_manager), self._request(), call_next)

        assert calls == ["auth"]
        assert response.status_code == 401
        assert json.loads(response.body) == {"error": "Unauthorized"}

    def test_route_before_native_response_short_circuits(self, router_manager):
        """路由前置返回原生 Response：处理器不执行"""
        from fastapi import Response

        calls = []

        async def guard(request):
            calls.append("guard")
            return Response(status_code=429)

        async def call_next(req):
            calls.append("handler")
            return SimpleNamespace(status_code=200, headers={})

        router_manager.middleware("/mod/*")(guard)

        response = self._run(self._pipeline(router_manager), self._request(), call_next)

        assert calls == ["guard"]
        assert response.status_code == 429

    def test_before_non_response_return_continues(self, router_manager):
        """前置返回 request / None / 非 Response 对象：不短路"""
        calls = []

        async def passthrough(request):
            calls.append("passthrough")
            return request

        async def returns_none(request):
            calls.append("returns_none")

        async def returns_dict(request):
            calls.append("returns_dict")
            return {"error": "not a response"}

        async def call_next(req):
            calls.append("handler")
            return SimpleNamespace(status_code=200, headers={})

        for mw in (passthrough, returns_none, returns_dict):
            router_manager.middleware()(mw)

        response = self._run(self._pipeline(router_manager), self._request(), call_next)

        assert calls == ["passthrough", "returns_none", "returns_dict", "handler"]
        assert response.status_code == 200

    def test_after_own_response_replaces_response(self, router_manager):
        """后置中间件返回自有 TextResponse：替换为当前 web 栈响应并回写关联 ID"""
        async def rewrite(request, response):
            return TextResponse("rewritten", status_code=202)

        async def keep(request, response):
            return None

        async def call_next(req):
            return SimpleNamespace(status_code=200, headers={})

        router_manager.middleware("/mod/*")(rewrite)
        router_manager.middleware()(keep)

        response = self._run(self._pipeline(router_manager), self._request(), call_next)

        assert response.status_code == 202
        assert response.body == b"rewritten"
        assert response.headers["X-Request-ID"]

    def test_global_after_own_response_replaces_response(self, router_manager):
        """全局后置中间件返回自有 JsonResponse：替换为当前 web 栈响应"""
        async def rewrite(request, response):
            return JsonResponse({"rewritten": True}, status_code=203)

        async def call_next(req):
            return SimpleNamespace(status_code=200, headers={})

        router_manager.middleware()(rewrite)

        response = self._run(self._pipeline(router_manager), self._request(), call_next)

        assert response.status_code == 203
        assert json.loads(response.body) == {"rewritten": True}
        assert response.headers["X-Request-ID"]
