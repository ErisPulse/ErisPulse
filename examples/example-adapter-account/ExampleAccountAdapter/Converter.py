import uuid

from ErisPulse import BaseConverter


class ExampleAccountConverter(BaseConverter):
    """
    平台原生事件 → OneBot12

    只负责事件内容。``self``（本条事件属于哪个账户）由 AccountAdapter 按账户
    句柄补全，转换器不需要填写。
    """

    def convert(self, raw_event):
        """
        转换一条平台原生事件

        :param raw_event: 平台原生事件
        :return: OneBot12 事件字典；无法识别的事件返回 None
        """
        if not isinstance(raw_event, dict):
            return None
        kind = raw_event.get("type")

        base = self.build_base_event(raw_event, raw_type=kind or "")
        base.pop("self", None)  # 由 AccountAdapter 按账户补全

        if kind == "message":
            text = str(raw_event.get("text", ""))
            base.update(
                {
                    "type": "message",
                    "detail_type": "private" if raw_event.get("chat_type") == "private" else "group",
                    "user_id": str(raw_event.get("from_id", "")),
                    "user_name": str(raw_event.get("from_name", "")),
                    "message": [{"type": "text", "data": {"text": text}}],
                    "alt_message": text,
                }
            )
            if raw_event.get("chat_id"):
                base["group_id"] = str(raw_event["chat_id"])
            return base

        if kind == "friend_request":
            base.update(
                {
                    "type": "request",
                    "detail_type": "friend_add",
                    "user_id": str(raw_event.get("from_id", "")),
                    "comment": str(raw_event.get("comment", "")),
                    "request_id": f"req_{uuid.uuid4().hex[:12]}",
                }
            )
            return base

        return None
