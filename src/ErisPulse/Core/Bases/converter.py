"""OneBot12 事件骨架与消息段辅助方法；具体事件字段由适配器转换器填充。"""

import time
import uuid
from copy import deepcopy
from typing import Any


class BaseConverter:
    """事件转换器基类，子类实现事件类型映射与具体字段填充。
    :param platform: [str] 适配器的平台标识。
    """

    def __init__(self, platform: str) -> None:
        """初始化转换器。
        :param platform: [str] 适配器的平台标识。
        :return: [None] 无返回值。
        """
        self.platform: str = platform

    def build_base_event(self, raw_event: dict[str, Any], raw_type: str = "") -> dict[str, Any]:
        """构建公共字段；type、detail_type 及具体事件字段由子类填充。
        :param raw_event: [dict[str, Any]] 原始事件；timestamp 为秒级时间，原始数据深拷贝保存。
        :param raw_type: [str] 平台原始事件类型，默认空字符串。
        :return: [dict[str, Any]] 保留时间精度、sub_type 默认为空字符串的事件骨架。
        """
        return {
            "id": str(raw_event.get("event_id", uuid.uuid4())),
            "time": raw_event.get("timestamp", time.time()),
            "sub_type": "",
            "platform": self.platform,
            "self": {
                "platform": self.platform,
                "user_id": str(raw_event.get("bot_id", "")),
            },
            f"{self.platform}_raw": deepcopy(raw_event),
            f"{self.platform}_raw_type": raw_type,
        }

    @staticmethod
    def text(text: str) -> dict[str, Any]:
        """构造 OneBot12 文本消息段。
        :param text: [str] 文本内容。
        :return: [dict[str, Any]] text 消息段。
        """
        return {"type": "text", "data": {"text": text}}

    @staticmethod
    def at(user_id: str) -> dict[str, Any]:
        """构造 OneBot12 mention 消息段，亦可通过 mention 调用。
        :param user_id: [str] 被提及用户的标识。
        :return: [dict[str, Any]] mention 消息段。
        """
        return {"type": "mention", "data": {"user_id": user_id}}

    mention = at

    @staticmethod
    def image(file: str) -> dict[str, Any]:
        """构造 ErisPulse 直传图片段（data.file），不是 OB12 file_id 资源段。
        :param file: [str] 图片 URL 或本地路径。
        :return: [dict[str, Any]] 含 file 扩展字段的 image 消息段。
        """
        return {"type": "image", "data": {"file": file}}

    def convert(self, raw_event: dict[str, Any]) -> dict[str, Any] | None:
        """将平台原生事件转换为 OneBot12 事件，由子类实现。
        :param raw_event: [dict[str, Any]] 平台原始事件数据。
        :return: [dict[str, Any] | None] 标准事件；无法识别时返回 None。
        :raises NotImplementedError: 子类未实现转换方法。
        """
        from ..i18n import i18n

        raise NotImplementedError(
            i18n.t("core.converter.must_implement_convert", name=self.__class__.__name__)
        )


__all__ = ["BaseConverter"]
