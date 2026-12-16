"""
ErisPulse HTTP 响应模型

后端无关的 HTTP 响应语义对象。路由处理器返回本模块的响应类，
由路由边界层统一翻译为当前 web 栈响应；客户端响应头映射与
响应模型共用本模块的自有类型。

{!--< tips >!--}
1. 基类 ``HttpResponse`` 表示原始字节响应，子类约束各自的语义载荷
2. ``JsonResponse`` / ``TextResponse`` / ``HtmlResponse`` / ``RedirectResponse`` /
   ``FileResponse`` / ``StreamResponse`` 覆盖常见响应类型
3. 本模块只依赖标准库，不导入具体 web 框架
{!--< /tips >!--}
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterable, Iterable, Iterator, Mapping
from os import PathLike
from typing import Any, ClassVar

__all__ = [
    "FileResponse",
    "HtmlResponse",
    "HttpHeaders",
    "HttpResponse",
    "JsonResponse",
    "RedirectResponse",
    "StreamResponse",
    "TextResponse",
]


class HttpHeaders(Mapping[str, str]):
    """
    只读、大小写不敏感的 HTTP 头映射

    保留构造时的原始键名用于迭代，查询时按 ASCII 小写匹配；
    不提供任何写入接口。

    :example:
    >>> headers = HttpHeaders({"Content-Type": "application/json"})
    >>> headers["content-type"]
    'application/json'
    """

    __slots__ = ("_items", "_lookup")

    def __init__(
        self,
        headers: Mapping[str, str] | Iterable[tuple[str, str]] | None = None,
    ) -> None:
        """
        :param headers: Mapping[str, str] | Iterable[tuple[str, str]] | None
            原始头映射或键值对序列
        """
        if headers is None:
            items: list[tuple[str, str]] = []
        elif isinstance(headers, Mapping):
            items = [(str(key), str(value)) for key, value in headers.items()]
        else:
            items = [(str(key), str(value)) for key, value in headers]
        self._items: tuple[tuple[str, str], ...] = tuple(items)
        lookup: dict[str, str] = {}
        for key, value in items:
            lookup[key.lower()] = value
        self._lookup: dict[str, str] = lookup

    def __getitem__(self, key: str) -> str:
        """
        按大小写不敏感的键读取响应头

        :param key: str 头名称
        :return: str 头值
        :raises KeyError: 头不存在时
        """
        try:
            return self._lookup[key.lower()]
        except KeyError:
            raise KeyError(key) from None

    def __iter__(self) -> Iterator[str]:
        """
        迭代响应头名称（保留原始大小写，按首次出现顺序去重）

        :return: Iterator[str] 头名称迭代器
        """
        seen: set[str] = set()
        for key, _ in self._items:
            lowered = key.lower()
            if lowered not in seen:
                seen.add(lowered)
                yield key

    def __len__(self) -> int:
        """
        响应头数量

        :return: int 去重后的头数量
        """
        return len(self._lookup)

    def __eq__(self, other: object) -> bool:
        """
        与其它头映射按大小写不敏感语义比较

        :param other: object 对比对象
        :return: bool 是否相等；不可比较时返回 False
        """
        if isinstance(other, HttpHeaders):
            return self._lookup == other._lookup
        if isinstance(other, Mapping):
            other_lookup = {
                str(key).lower(): str(value) for key, value in other.items()
            }
            return self._lookup == other_lookup
        return NotImplemented

    def __hash__(self) -> int:
        """
        基于大小写不敏感键值的哈希

        :return: int 哈希值
        """
        return hash(frozenset(self._lookup.items()))

    def __repr__(self) -> str:
        """
        调试表示

        :return: str 表示字符串
        """
        return f"HttpHeaders({dict(self._items)!r})"


class HttpResponse:
    """
    HTTP 响应语义模型基类（后端无关）

    ``content`` 为原始字节载荷；子类以各自语义载荷约束响应体。
    ``status_code`` / ``headers`` / ``media_type`` 为所有响应共有的字段。

    :example:
    >>> HttpResponse(b"raw-bytes", status_code=200,
    ...              headers={"X-Custom": "1"},
    ...              media_type="application/octet-stream")
    """

    default_media_type: ClassVar[str | None] = None

    def __init__(
        self,
        content: bytes | bytearray | None = None,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
        *,
        body: bytes | bytearray | None = None,
    ) -> None:
        """
        :param content: bytes | bytearray | None 原始字节响应体（默认空字节串）
        :param status_code: int HTTP 状态码（默认 200）
        :param headers: Mapping[str, str] | None 响应头
        :param media_type: str | None 媒体类型；缺省使用子类默认值
        :param body: bytes | bytearray | None ``content`` 的关键字别名
        :return: None 无返回值
        :raises TypeError: 响应体不是 bytes / bytearray 时
        """
        if content is None:
            content = body if body is not None else b""
        if not isinstance(content, (bytes, bytearray)):
            raise TypeError("HttpResponse content must be bytes or bytearray")
        self.content: Any = bytes(content)
        self.status_code: int = int(status_code)
        self.headers: dict[str, str] = dict(headers or {})
        self.media_type: str | None = (
            self.default_media_type if media_type is None else media_type
        )

    def to_bytes(self) -> bytes:
        """
        响应体的字节表示

        基类返回原始字节载荷；子类按语义覆盖实现。

        :return: bytes 响应体字节
        """
        content = self.content
        if isinstance(content, (bytes, bytearray)):
            return bytes(content)
        return json.dumps(content, ensure_ascii=False).encode("utf-8")

    @property
    def body(self) -> bytes:
        """
        响应体字节的语义读取（委托 :meth:`to_bytes`）

        :return: bytes 响应体字节
        """
        return self.to_bytes()

    def __repr__(self) -> str:
        """
        调试表示

        :return: str 表示字符串
        """
        return (
            f"{type(self).__name__}(status_code={self.status_code!r}, "
            f"media_type={self.media_type!r})"
        )


class JsonResponse(HttpResponse):
    """
    JSON 响应语义模型

    ``content`` 为待 JSON 序列化的数据对象。

    :example:
    >>> JsonResponse({"ok": True}, status_code=200,
    ...              headers={"X-Custom": "1"})
    """

    default_media_type: ClassVar[str | None] = "application/json"

    def __init__(
        self,
        content: Any,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
    ) -> None:
        """
        :param content: Any JSON 可序列化数据
        :param status_code: int HTTP 状态码（默认 200）
        :param headers: Mapping[str, str] | None 响应头
        :param media_type: str | None 媒体类型（默认 ``application/json``）
        :return: None 无返回值
        """
        super().__init__(
            b"",
            status_code=status_code,
            headers=headers,
            media_type=media_type,
        )
        self.content: Any = content

    def to_bytes(self) -> bytes:
        """
        JSON 序列化后的 UTF-8 字节

        :return: bytes JSON 字节
        """
        return json.dumps(
            self.content,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


class TextResponse(HttpResponse):
    """
    纯文本响应语义模型

    ``text`` 为文本内容，默认媒体类型 ``text/plain``。

    :example:
    >>> TextResponse("hello", status_code=200)
    """

    default_media_type: ClassVar[str | None] = "text/plain"

    def __init__(
        self,
        text: str,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
    ) -> None:
        """
        :param text: str 文本内容
        :param status_code: int HTTP 状态码（默认 200）
        :param headers: Mapping[str, str] | None 响应头
        :param media_type: str | None 媒体类型（默认 ``text/plain``）
        :return: None 无返回值
        """
        super().__init__(
            b"",
            status_code=status_code,
            headers=headers,
            media_type=media_type,
        )
        self.text: str = text

    def to_bytes(self) -> bytes:
        """
        文本内容的 UTF-8 字节

        :return: bytes 文本字节
        """
        return self.text.encode("utf-8")


class HtmlResponse(HttpResponse):
    """
    HTML 响应语义模型

    ``html`` 为 HTML 文本，默认媒体类型 ``text/html``。

    :example:
    >>> HtmlResponse("<h1>Hello</h1>")
    """

    default_media_type: ClassVar[str | None] = "text/html"

    def __init__(
        self,
        html: str,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
    ) -> None:
        """
        :param html: str HTML 文本
        :param status_code: int HTTP 状态码（默认 200）
        :param headers: Mapping[str, str] | None 响应头
        :param media_type: str | None 媒体类型（默认 ``text/html``）
        :return: None 无返回值
        """
        super().__init__(
            b"",
            status_code=status_code,
            headers=headers,
            media_type=media_type,
        )
        self.html: str = html

    def to_bytes(self) -> bytes:
        """
        HTML 文本的 UTF-8 字节

        :return: bytes HTML 字节
        """
        return self.html.encode("utf-8")


class RedirectResponse(HttpResponse):
    """
    重定向响应语义模型

    ``url`` 为目标地址，默认状态码 307。

    :example:
    >>> RedirectResponse("/login", status_code=307)
    """

    def __init__(
        self,
        url: str,
        status_code: int = 307,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
    ) -> None:
        """
        :param url: str 重定向目标地址
        :param status_code: int HTTP 状态码（默认 307）
        :param headers: Mapping[str, str] | None 响应头
        :param media_type: str | None 媒体类型
        :return: None 无返回值
        """
        super().__init__(
            b"",
            status_code=status_code,
            headers=headers,
            media_type=media_type,
        )
        self.url: str = str(url)

    def to_bytes(self) -> bytes:
        """
        重定向响应无响应体

        :return: bytes 空字节串
        """
        return b""


class FileResponse(HttpResponse):
    """
    文件响应语义模型

    ``path`` 为文件路径；可选 ``filename`` 作为下载文件名，
    ``media_type`` 缺省由边界层按文件类型推断。

    :example:
    >>> FileResponse("/srv/files/report.pdf", filename="report.pdf")
    """

    def __init__(
        self,
        path: str | PathLike[str],
        media_type: str | None = None,
        filename: str | None = None,
        headers: Mapping[str, str] | None = None,
        status_code: int = 200,
    ) -> None:
        """
        :param path: str | PathLike[str] 文件路径
        :param media_type: str | None 媒体类型
        :param filename: str | None 下载文件名
        :param headers: Mapping[str, str] | None 响应头
        :param status_code: int HTTP 状态码（默认 200）
        :return: None 无返回值
        """
        super().__init__(
            b"",
            status_code=status_code,
            headers=headers,
            media_type=media_type,
        )
        self.path: str | PathLike[str] = path
        self.filename: str | None = filename

    def to_bytes(self) -> bytes:
        """
        文件响应体由传输层按路径读取，不在此物化

        :return: bytes 不返回值
        :raises NotImplementedError: 始终抛出
        """
        raise NotImplementedError("FileResponse body is read from path by transport")


class StreamResponse(HttpResponse):
    """
    流式响应语义模型

    ``stream`` 为同步或异步字节迭代器，由边界层交给流式传输实现。

    :example:
    >>> StreamResponse(iter([b"chunk1", b"chunk2"]), media_type="text/plain")
    """

    def __init__(
        self,
        stream: Iterable[bytes] | AsyncIterable[bytes],
        media_type: str | None = None,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        """
        :param stream: Iterable[bytes] | AsyncIterable[bytes] 流式字节迭代器
        :param media_type: str | None 媒体类型
        :param status_code: int HTTP 状态码（默认 200）
        :param headers: Mapping[str, str] | None 响应头
        :return: None 无返回值
        """
        super().__init__(
            b"",
            status_code=status_code,
            headers=headers,
            media_type=media_type,
        )
        self.stream: Iterable[bytes] | AsyncIterable[bytes] = stream

    def to_bytes(self) -> bytes:
        """
        流式响应无固定字节表示

        :return: bytes 不返回值
        :raises NotImplementedError: 始终抛出
        """
        raise NotImplementedError("StreamResponse has no fixed byte representation")
