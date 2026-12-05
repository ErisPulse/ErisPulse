"""
OwnerProbe：归属权场景用的真实模块——在 on_load 里注册「归属资源全景」表的每一类资源

对应文档：advanced/ownership.md「归属资源全景」「卸载/禁用清理序列」。
资源全部按文档写法在 on_load 内注册；``alive()`` 返回卸载后仍残留的资源类别。
"""

import asyncio

from ErisPulse import BaseModule, Event, command, message, register_event_method
from ErisPulse.Core.Event import get_platform_event_methods, overrides, register_custom_type, session_type
from ErisPulse.runtime import get_current_owner, on_cleanup

OWNER = "OwnerProbe"


class Main(BaseModule):
    """OwnerProbe：注册全景表里的各类资源，供场景在卸载后逐类核对回收"""

    def __init__(self, sdk=None):
        self.sdk = sdk
        self.spawned_running = False
        self.bare_task_running = False
        self.cleanup_called_with: list[str] = []
        self.owner_seen_in_load: str | None = None
        self.owner_seen_in_handler: str | None = None

    @staticmethod
    def get_load_strategy():
        """随项目启动加载（不懒加载）"""
        from ErisPulse.loaders import ModuleLoadStrategy

        return ModuleLoadStrategy(lazy_load=False)

    async def _forever(self) -> None:
        """常驻后台任务：用于验证卸载时被取消"""
        self.spawned_running = True
        try:
            await asyncio.sleep(3600)
        finally:
            self.spawned_running = False

    async def _bare_forever(self) -> None:
        """经裸 asyncio.create_task 起的常驻任务（不经 self.spawn）"""
        self.bare_task_running = True
        try:
            await asyncio.sleep(3600)
        finally:
            self.bare_task_running = False

    async def on_load(self, event: dict) -> bool:
        """模块加载：注册全景表中的每一类资源"""
        module = self
        self.owner_seen_in_load = get_current_owner()

        @command("probe", help="归属探针命令")
        async def probe_command(event: Event):
            module.owner_seen_in_handler = get_current_owner()
            await event.reply("probe")

        @message.on_message(pattern="probe*")
        async def probe_handler(event: Event):
            await event.reply("probe-msg")

        @module.sdk.adapter.on("probe_event")
        async def on_adapter_event(event):
            """适配器事件探针"""

        @module.sdk.lifecycle.on("e2e.owner.hook")
        async def on_hook(data):
            """生命周期钩子探针"""

        @module.sdk.router.get("/probe")
        async def probe_route(request):
            """归属探针路由"""
            return {"ok": True}

        @register_event_method("LoopbackAdapter")
        def probe_ext(self) -> str:
            """平台事件方法探针"""
            return "probe"

        register_custom_type("probe_type", "probe_type", "probe_id", platform="LoopbackAdapter")

        overrides.command.set(OWNER, "probe", persist=False, hidden=True)

        on_cleanup(lambda owner: module.cleanup_called_with.append(owner))

        @module.sdk.master.provider
        def probe_master(platform: str, user_id: str) -> bool:
            """主人身份源探针"""
            return user_id == "probe-master"

        self.spawn(self._forever())
        self._bare_task = asyncio.create_task(self._bare_forever())
        return True

    async def on_unload(self, event: dict) -> bool:
        """模块卸载"""
        return True

    def alive(self) -> dict[str, object]:
        """自检：各类资源当前是否仍然登记在册"""
        from ErisPulse.Core import master
        from ErisPulse.Core.Event import command as command_service
        from ErisPulse.Core.Event import message as message_service

        adapter_handlers = (
            getattr(self.sdk.adapter, "_onebot_handlers", None) or {},
            getattr(self.sdk.adapter, "_raw_handlers", None) or {},
        )
        adapter_alive = any(
            h.get("owner") == OWNER for bucket in adapter_handlers for handlers in bucket.values() for h in handlers
        )
        return {
            "command": "probe" in command_service.commands,
            "message_handler": any(h.get("owner") == OWNER for h in message_service.handler.handlers),
            "adapter_handler": adapter_alive,
            "lifecycle_hook": self.sdk.lifecycle.get_owner_counts().get(OWNER, 0) > 0,
            "route": bool(self.sdk.router._route_objects.get((OWNER, "/OwnerProbe/probe"))),
            "event_method": "probe_ext" in get_platform_event_methods("LoopbackAdapter"),
            "custom_type": session_type.get_id_field("probe_type", "LoopbackAdapter") == "probe_id",
            "override": overrides.command.get(OWNER, "probe").get("hidden") is True,
            "master_provider": master.is_master("LoopbackAdapter", "probe-master"),
            "spawned_task": self.spawned_running,
        }
