# `ErisPulse.Core.Bases.http` 模块

---

## 模块概述


ErisPulse HTTP 响应模型

后端无关的 HTTP 响应语义对象。路由处理器返回本模块的响应类，
由路由边界层统一翻译为当前 web 栈响应；客户端响应头映射与
响应模型共用本模块的自有类型。

> **提示**
> 1. 基类 ``HttpResponse`` 表示原始字节响应，子类约束各自的语义载荷
> 2. ``JsonResponse`` / ``TextResponse`` / ``HtmlResponse`` / ``RedirectResponse`` /
> ``FileResponse`` / ``StreamResponse`` 覆盖常见响应类型
> 3. 本模块只依赖标准库，不导入具体 web 框架

---

## 类列表


### `class HttpHeaders(Mapping[str, str])`

只读、大小写不敏感的 HTTP 头映射

保留构造时的原始键名用于迭代，查询时按 ASCII 小写匹配；
不提供任何写入接口。

**示例**:

```python
headers = HttpHeaders({"Content-Type": "application/json"})
headers["content-type"]
'application/json'
```


#### 方法列表


##### `__init__(headers: Mapping[str, str] | Iterable[tuple[str, str]] | None = None) -> None`

- **headers**: Mapping[str, str] | Iterable[tuple[str, str]] | None

    原始头映射或键值对序列

---


##### `__getitem__(key: str) -> str`

按大小写不敏感的键读取响应头

- **key** (`str`): 头名称

**返回值** (`str`): 头值

**异常**: `KeyError` - 头不存在时

---


##### `__iter__() -> Iterator[str]`

迭代响应头名称（保留原始大小写，按首次出现顺序去重）

**返回值** (`Iterator[str]`): 头名称迭代器

---


##### `__len__() -> int`

响应头数量

**返回值** (`int`): 去重后的头数量

---


##### `__eq__(other: object) -> bool`

与其它头映射按大小写不敏感语义比较

- **other** (`object`): 对比对象

**返回值** (`bool`): 是否相等；不可比较时返回 False

---


##### `__hash__() -> int`

基于大小写不敏感键值的哈希

**返回值** (`int`): 哈希值

---


##### `__repr__() -> str`

调试表示

**返回值** (`str`): 表示字符串

---


### `class HttpResponse`

HTTP 响应语义模型基类（后端无关）

``content`` 为原始字节载荷；子类以各自语义载荷约束响应体。
``status_code`` / ``headers`` / ``media_type`` 为所有响应共有的字段。

**示例**:

```python
HttpResponse(b"raw-bytes", status_code=200,
             headers={"X-Custom": "1"},
             media_type="application/octet-stream")
```


#### 方法列表


##### `__init__(content: bytes | bytearray | None = None, status_code: int = 200, headers: Mapping[str, str] | None = None, media_type: str | None = None, *, body: bytes | bytearray | None = None) -> None`

- **content** (`bytes | bytearray | None`): 原始字节响应体（默认空字节串）
- **status_code**: int HTTP 状态码（默认 200）
- **headers** (`Mapping[str, str] | None`): 响应头
- **media_type** (`str | None`): 媒体类型；缺省使用子类默认值
- **body**: bytes | bytearray | None ``content`` 的关键字别名

**返回值**: None 无返回值

**异常**: `TypeError` - 响应体不是 bytes / bytearray 时

---


##### `to_bytes() -> bytes`

响应体的字节表示

基类返回原始字节载荷；子类按语义覆盖实现。

**返回值** (`bytes`): 响应体字节

---


##### `body -> bytes`（property）

响应体字节的语义读取（委托 :meth:`to_bytes`）

**返回值** (`bytes`): 响应体字节

---


##### `__repr__() -> str`

调试表示

**返回值** (`str`): 表示字符串

---


### `class JsonResponse(HttpResponse)`

JSON 响应语义模型

``content`` 为待 JSON 序列化的数据对象。

**示例**:

```python
JsonResponse({"ok": True}, status_code=200,
             headers={"X-Custom": "1"})
```


#### 方法列表


##### `__init__(content: Any, status_code: int = 200, headers: Mapping[str, str] | None = None, media_type: str | None = None) -> None`

- **content**: Any JSON 可序列化数据
- **status_code**: int HTTP 状态码（默认 200）
- **headers** (`Mapping[str, str] | None`): 响应头
- **media_type** (`str | None`): 媒体类型（默认 ``application/json``）

**返回值**: None 无返回值

---


##### `to_bytes() -> bytes`

JSON 序列化后的 UTF-8 字节

**返回值**: bytes JSON 字节

---


### `class TextResponse(HttpResponse)`

纯文本响应语义模型

``text`` 为文本内容，默认媒体类型 ``text/plain``。

**示例**:

```python
TextResponse("hello", status_code=200)
```


#### 方法列表


##### `__init__(text: str, status_code: int = 200, headers: Mapping[str, str] | None = None, media_type: str | None = None) -> None`

- **text** (`str`): 文本内容
- **status_code**: int HTTP 状态码（默认 200）
- **headers** (`Mapping[str, str] | None`): 响应头
- **media_type** (`str | None`): 媒体类型（默认 ``text/plain``）

**返回值**: None 无返回值

---


##### `to_bytes() -> bytes`

文本内容的 UTF-8 字节

**返回值** (`bytes`): 文本字节

---


### `class HtmlResponse(HttpResponse)`

HTML 响应语义模型

``html`` 为 HTML 文本，默认媒体类型 ``text/html``。

**示例**:

```python
HtmlResponse("<h1>Hello</h1>")
```


#### 方法列表


##### `__init__(html: str, status_code: int = 200, headers: Mapping[str, str] | None = None, media_type: str | None = None) -> None`

- **html**: str HTML 文本
- **status_code**: int HTTP 状态码（默认 200）
- **headers** (`Mapping[str, str] | None`): 响应头
- **media_type** (`str | None`): 媒体类型（默认 ``text/html``）

**返回值**: None 无返回值

---


##### `to_bytes() -> bytes`

HTML 文本的 UTF-8 字节

**返回值**: bytes HTML 字节

---


### `class RedirectResponse(HttpResponse)`

重定向响应语义模型

``url`` 为目标地址，默认状态码 307。

**示例**:

```python
RedirectResponse("/login", status_code=307)
```


#### 方法列表


##### `__init__(url: str, status_code: int = 307, headers: Mapping[str, str] | None = None, media_type: str | None = None) -> None`

- **url** (`str`): 重定向目标地址
- **status_code**: int HTTP 状态码（默认 307）
- **headers** (`Mapping[str, str] | None`): 响应头
- **media_type** (`str | None`): 媒体类型

**返回值**: None 无返回值

---


##### `to_bytes() -> bytes`

重定向响应无响应体

**返回值** (`bytes`): 空字节串

---


### `class FileResponse(HttpResponse)`

文件响应语义模型

``path`` 为文件路径；可选 ``filename`` 作为下载文件名，
``media_type`` 缺省由边界层按文件类型推断。

**示例**:

```python
FileResponse("/srv/files/report.pdf", filename="report.pdf")
```


#### 方法列表


##### `__init__(path: str | PathLike[str], media_type: str | None = None, filename: str | None = None, headers: Mapping[str, str] | None = None, status_code: int = 200) -> None`

- **path** (`str | PathLike[str]`): 文件路径
- **media_type** (`str | None`): 媒体类型
- **filename** (`str | None`): 下载文件名
- **headers** (`Mapping[str, str] | None`): 响应头
- **status_code**: int HTTP 状态码（默认 200）

**返回值**: None 无返回值

---


##### `to_bytes() -> bytes`

文件响应体由传输层按路径读取，不在此物化

**返回值** (`bytes`): 不返回值

**异常**: `NotImplementedError` - 始终抛出

---


### `class StreamResponse(HttpResponse)`

流式响应语义模型

``stream`` 为同步或异步字节迭代器，由边界层交给流式传输实现。

**示例**:

```python
StreamResponse(iter([b"chunk1", b"chunk2"]), media_type="text/plain")
```


#### 方法列表


##### `__init__(stream: Iterable[bytes] | AsyncIterable[bytes], media_type: str | None = None, status_code: int = 200, headers: Mapping[str, str] | None = None) -> None`

- **stream** (`Iterable[bytes] | AsyncIterable[bytes]`): 流式字节迭代器
- **media_type** (`str | None`): 媒体类型
- **status_code**: int HTTP 状态码（默认 200）
- **headers** (`Mapping[str, str] | None`): 响应头

**返回值**: None 无返回值

---


##### `to_bytes() -> bytes`

流式响应无固定字节表示

**返回值** (`bytes`): 不返回值

**异常**: `NotImplementedError` - 始终抛出

---

