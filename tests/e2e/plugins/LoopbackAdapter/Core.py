"""
回环适配器：端到端场景用的不出网适配器

按示例适配器（examples/example-adapter）的结构编写：声明 ConfigClass、
实现 Send.Raw_ob12 / call_api / start / shutdown。平台侧被回环替代——
出站调用全部记录在实例的 ``sent`` / ``api_calls`` 上，入站事件经 ``push``
注入框架的真实分发入口。
"""

import asyncio
import time
import uuid
from dataclasses import dataclass, field

from ErisPulse import BaseAdapter, BaseConfig, SendDSL

PLATFORM = "LoopbackAdapter"
BOT_ID = "loopback_bot"


@dataclass
class SentMessage:
    """一次出站调用的记录"""

    message: object
    context: dict
    at: float = field(default_factory=time.monotonic)


class Main(BaseAdapter):
    """回环适配器：收发两端都不出网"""

    # 全局配置类以嵌套类形式声明（需 @dataclass 装饰），框架自动识别 ConfigClass
    @dataclass
    class ConfigClass(BaseConfig):
        """LoopbackAdapter 全局配置"""

        nickname: str = field(default="LoopbackBot", metadata={"description": "机器人昵称"})

    class Send(SendDSL):
        """发送消息 DSL：标准发送方法委托给 Raw_ob12"""

        def Raw_ob12(self, message, **kwargs):
            """发送 OneBot12 格式消息：记录出站并返回成功形状的响应"""
            adapter = self._adapter

            async def _do_send():
                return await adapter.call_api(
                    endpoint="/send_message",
                    message=self._apply_modifiers(message),
                    **self.send_context,
                    **kwargs,
                )

            return asyncio.create_task(_do_send())

    def __init__(self, sdk=None):
        super().__init__(sdk)
        self.sent: list[SentMessage] = []
        self.api_calls: list[dict] = []
        self.started = False
        self.shutdown_called = False

    async def call_api(self, endpoint: str, **params):
        """调用平台 API：/send_message 记为出站消息，其余接口原样回显"""
        if endpoint == "/send_message":
            self.sent.append(SentMessage(message=params.pop("message"), context=params))
            message_id = f"mid_{len(self.sent)}"
            return self.make_response(data={"message_id": message_id}, message_id=message_id)
        self.api_calls.append({"endpoint": endpoint, "params": params})
        return self.make_response(data={"endpoint": endpoint, "echo": params})

    async def start(self):
        """启动适配器：上报 Bot 上线"""
        self.started = True
        await self.emit_meta("connect", BOT_ID, user_name=self.cfg.nickname)

    async def shutdown(self):
        """关闭适配器：上报 Bot 下线"""
        self.shutdown_called = True
        await self.emit_meta("disconnect", BOT_ID)

    async def push(
        self,
        text: str,
        *,
        user_id: str = "u1",
        user_name: str = "Tester",
        group_id: str | None = "g1",
        segments: list | None = None,
        extra: dict | None = None,
    ) -> str:
        """
        注入一条入站消息事件（走框架的真实分发入口）

        :param text: 纯文本内容（同时作为 alt_message）
        :param user_id: 发送者 ID
        :param user_name: 发送者昵称
        :param group_id: 群 ID；None 表示私聊
        :param segments: 自定义消息段；缺省为单 text 段
        :param extra: 追加到事件上的其它字段
        :return: 事件 ID（trace_id）
        """
        from ErisPulse.Core.adapter import adapter as adapter_manager

        platform = self._platform or PLATFORM
        event_id = f"evt_{uuid.uuid4().hex[:12]}"
        event = {
            "id": event_id,
            "time": int(time.time()),
            "type": "message",
            "detail_type": "group" if group_id else "private",
            "platform": platform,
            "self": {"platform": platform, "user_id": BOT_ID, "user_name": self.cfg.nickname},
            "user_id": user_id,
            "user_name": user_name,
            "message": segments if segments is not None else [{"type": "text", "data": {"text": text}}],
            "alt_message": text,
        }
        if group_id:
            event["group_id"] = group_id
        if extra:
            event.update(extra)
        await adapter_manager.emit(event)
        return event_id
