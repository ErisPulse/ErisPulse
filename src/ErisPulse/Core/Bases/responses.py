"""
ErisPulse HTTP 响应类重导出

重导出常用 HTTP 响应类，模块与适配器无需直接导入 fastapi 即可构造响应。
首次访问具体响应类时才导入 fastapi，导入本模块不加载 web 栈。

{!--< tips >!--}
1. 推荐根导入：``from ErisPulse import JSONResponse, PlainTextResponse``
2. 元组返回约定按响应体类型自动选择响应类，无需手动构造
3. 原生 fastapi.responses 响应类可直接返回透传，保持兼容
{!--< /tips >!--}
"""

from __future__ import annotations

from typing import Any

_HTTP_RESPONSE_NAMES: tuple[str, ...] = (
    "JSONResponse",
    "HTMLResponse",
    "PlainTextResponse",
    "RedirectResponse",
    "FileResponse",
    "StreamingResponse",
)

__all__ = list(_HTTP_RESPONSE_NAMES)


def __getattr__(name: str) -> Any:
    """
    惰性解析 HTTP 响应类

    :param name: str 属性名
    :return: Any fastapi.responses 中对应响应类
    :raises AttributeError: 未知属性时抛出
    """
    if name in _HTTP_RESPONSE_NAMES:
        from fastapi import responses as _fastapi_responses

        value = getattr(_fastapi_responses, name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
