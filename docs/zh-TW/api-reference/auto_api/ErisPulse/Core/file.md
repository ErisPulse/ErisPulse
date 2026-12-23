# `ErisPulse.Core.file` 模块

---

## 模块概述


ErisPulse 文件资源管理模块

OneBot12 文件资源模型（upload_file / get_file）的框架默认实现：
文件动作先透传适配器，适配器返回 ``10002 Unsupported Action`` 时由本模块
FileManager 兜底，收 / 取闭环零配置可用（无需能力声明标记）。

框架签发的 file_id 形如 ``ep:<sha256>``（内容寻址，同内容同 id）；
平台原生 id 不带前缀，由产生它的适配器解析。``ep:`` 前缀的 id 无论
当前适配器是谁都由框架解析。

内置 local 后端（LocalFileBackend）：内容寻址 sha256 去重、配置目录
落盘（``ErisPulse.file.dir``）、配额上限（超限按最久未访问淘汰）、
TTL 过期惰性清理、原子写。后端注册表为框架内部接缝，不经 driver 类目、
不开公共 entry-points 组。

> **提示**
> 1. 业务代码使用 ``sdk.file`` 门面或 ``adapter.Api.upload_file / get_file``
> 2. URL 下载经框架 HTTP 客户端（``sdk.client``），不直接依赖底层 HTTP 库
> 3. ``ErisPulse.file.enabled = false`` 时文件动作回到适配器透传

---

## 函数列表


### `register_file_backend(name: str, backend_cls: 'type[BaseFileBackend]') -> None`

注册文件后端

文件模型是 OB12 标准动作，本模块提供适配器返回 10002 时的默认实现。

- **name**: 后端注册名
- **backend_cls**: 文件后端类（BaseFileBackend 子类）

**异常**: `TypeError` - 声明的 ``ConfigClass`` 不是 dataclass 时

---


### `get_registered_file_backends() -> 'list[str]'`

列出已注册的文件后端名

**返回值**: 后端名列表

---


## 类列表


### `class FileConfig(BaseConfig)`

文件资源模型配置（``ErisPulse.file`` 节）

框架默认文件后端的开关与本地存储参数；字段默认值与
``runtime/frame_config.py`` 的 ``DEFAULT_ERISPULSE_CONFIG["file"]``
同源（``Core/constants.py`` 的 ``DEFAULT_FILE_*`` 常量）。


### `class BaseFileBackend(ABC)`

文件后端基类

文件后端负责字节内容的落盘与按 file_id 解析。子类实现
``store`` / ``resolve`` / ``cleanup`` 三个异步方法，经
:func:`register_file_backend` 注册后由 FileManager 调度。


#### 方法列表


##### `async store(*, data: bytes, name: str) -> str`

存储文件内容并签发 file_id

- **data**: 文件字节内容
- **name**: 文件名

**返回值**: 框架 file_id（``ep:`` 前缀）

**异常**: `FileError` - 写入失败 / 配额超限

---


##### `async resolve(file_id: str, type: str) -> 'dict[str, Any]'`

按 file_id 解析文件

- **file_id**: 框架签发的 file_id
- **type**: 获取方式（``path`` / ``data``）

**返回值**: ``{name, sha256, path 或 data}``

**异常**: `ValueError` - 不支持的获取方式

**异常**: `FileNotFoundError` - file_id 未登记或已被清理

**异常**: `FileError` - 读取失败

---


##### `async cleanup() -> int`

清理过期与超配额文件

**返回值**: 本次清理移除的文件数

---


### `class LocalFileBackend(BaseFileBackend)`

本地文件后端（内置，注册名 ``local``）

内容寻址存储：``<dir>/<sha256>`` 为内容 blob，``<dir>/<sha256>.json``
为元数据（name / size / created / accessed）。同内容重复上传返回同一
file_id；写入经同目录临时文件 + 原子替换。配额超限按最久未访问淘汰，
TTL 按最后访问时间惰性过期（``ttl_hours = 0`` 永不过期，
``quota_mb = 0`` 不限容量）。


#### 方法列表


##### `__init__() -> None`

初始化本地后端（无 I/O；存储目录在首次操作时创建）

---


##### `async store(*, data: bytes, name: str) -> str`

存储文件内容并签发 ``ep:<sha256>`` file_id（同内容去重）

- **data**: 文件字节内容
- **name**: 文件名

**返回值**: 框架 file_id

**异常**: `FileError` - 写入失败 / 单文件超出配额上限

---


##### `async resolve(file_id: str, type: str) -> 'dict[str, Any]'`

按框架 file_id 解析本地文件

- **file_id**: ``ep:<sha256>`` 形态的 file_id
- **type**: 获取方式（``path`` / ``data``）

**返回值**: ``{name, sha256, path 或 data}``

**异常**: `ValueError` - 不支持的获取方式（含 ``url``——本地后端不产出 URL）

**异常**: `FileNotFoundError` - file_id 未登记或已被清理

**异常**: `FileError` - id 形态非法 / 读取失败

---


##### `async cleanup() -> int`

清理过期与超配额文件

**返回值**: 本次清理移除的文件数

---


##### `_settings() -> 'tuple[Path, int, float]'`

**内部方法** 读取配置：存储目录 / 配额字节数 / TTL 秒数

---


##### `_store_sync(data: bytes, name: str) -> str`

**内部方法** 同步存储：过期清理 → 去重 → 配额淘汰 → 原子写

---


##### `_resolve_sync(file_id: str, type: str) -> 'dict[str, Any]'`

**内部方法** 同步解析：校验 id → 读内容 / 路径 → 刷新访问时间

---


##### `_cleanup_sync() -> int`

**内部方法** 同步清理：TTL 过期 + 配额淘汰

---


##### `_blobs(directory: Path) -> 'list[Path]'`

**内部方法** 列出内容 blob（按 sha256 文件名识别，排除元数据与临时文件）

---


##### `_read_meta(directory: Path, digest: str) -> dict`

**内部方法** 读取元数据（缺失 / 损坏时返回空表，debug 留痕）

---


##### `_write_meta(directory: Path, digest: str, *, name: str, size: int, now: float) -> None`

**内部方法** 写入元数据（保留 created；失败 warning 留痕，不阻断内容写入）

---


##### `_touch(directory: Path, digest: str, meta: dict) -> None`

**内部方法** 刷新最后访问时间（TTL 与 LRU 淘汰的依据）

---


##### `_atomic_write(path: Path, payload: bytes) -> None`

**内部方法** 同目录临时文件 + 原子替换写入（失败清理临时文件并抛 OSError）

---


##### `_expire(directory: Path, ttl_secs: float, now: float) -> int`

**内部方法** 移除超过 TTL 未访问的文件（ttl_secs <= 0 时不清理）

---


##### `_evict(directory: Path, quota_bytes: int, incoming: int) -> int`

**内部方法** 配额淘汰：为 incoming 字节腾出空间，按最久未访问优先移除

---


##### `_remove_entry(directory: Path, digest: str) -> bool`

**内部方法** 移除内容 blob 与元数据（幂等；失败 warning 留痕）

---


### `class FileManager`

文件资源管理器（``sdk.file`` 单例）

OB12 文件模型的框架默认入口：``store`` 接收 url / path / data 三种
来源并签发 ``ep:<sha256>`` file_id，``resolve`` 按 file_id 解析回
文件内容或路径。URL 下载经框架 HTTP 客户端；本地路径读取前校验
目标为常规文件。


#### 方法列表


##### `__init__() -> None`

初始化文件管理器（无 I/O；后端在首次操作时实例化）

---


##### `enabled -> bool`（property）

框架默认文件后端是否启用（``ErisPulse.file.enabled``）

**返回值**: 启用状态

---


##### `async store(*, type: str, name: str, url: str | None = None, path: str | None = None, data: bytes | None = None, headers: dict[str, str] | None = None, sha256: str | None = None) -> str`

存储文件并签发框架 file_id（``ep:<sha256>``，同内容同 id）

- **type**: 来源方式（``url`` / ``path`` / ``data``）
- **name**: 文件名
- **url**: 文件 URL（``type="url"`` 时必须传入）
- **path**: 本地文件路径（``type="path"`` 时必须传入）
- **data**: 文件字节内容（``type="data"`` 时必须传入）
- **headers**: 下载 URL 时附加的 HTTP 请求头（可选）
- **sha256**: 期望的 SHA256 校验和（可选，不匹配时拒绝存储）

**返回值**: 框架 file_id

**异常**: `ValueError` - 来源方式未知 / 必填来源缺失 / name 为空

**异常**: `FileNotFoundError` - 本地源路径不存在

**异常**: `FileError` - 后端禁用 / 下载失败 / 校验和不匹配 / 写入失败 / 配额超限 / 单文件超出大小上限

---


##### `async resolve(file_id: str, type: str = 'data') -> 'dict[str, Any]'`

按框架 file_id 解析文件

- **file_id**: ``ep:<sha256>`` 形态的框架 file_id
- **type**: 获取方式（``path`` / ``data``，默认 ``data``）

**返回值**: ``{name, sha256, path 或 data}``

**异常**: `ValueError` - 不支持的获取方式

**异常**: `FileNotFoundError` - file_id 未登记或已被清理

**异常**: `FileError` - 后端禁用 / 非框架 id / 读取失败

---


##### `async cleanup() -> int`

清理过期与超配额文件

**返回值**: 本次清理移除的文件数

**异常**: `FileError` - 后端不可用

---


##### `start_cleanup_scheduler(interval: float | None = None) -> bool`

启动周期清理后台任务（需在运行中的事件循环内调用）

间隔取自 ``ErisPulse.file.cleanup_interval``（秒，0 禁用）或显式
``interval`` 参数；每轮重新读取配置，支持运行期调整间隔或在置 0 后
于下一轮退出。已存在运行中的清理任务时不重复创建。

- **interval**: 显式清理间隔（秒）；None 时读取配置

**返回值**: 是否成功启动新任务

---


##### `async stop_cleanup_scheduler() -> None`

停止周期清理后台任务（幂等）

---


##### `async _cleanup_loop() -> None`

**内部方法** 周期清理循环（异常留痕后继续下一轮）

---


##### `frag_prepare(name: str, total_size: int) -> str`

创建分片上传会话并返回会话 id

- **name**: 文件名
- **total_size**: 完整文件大小（字节）

**返回值**: 会话 id（``epfrag:<hex>``，仅供 transfer / finish 使用）

**异常**: `FileError` - 后端禁用

**异常**: `ValueError` - name 为空或 total_size 为负

---


##### `frag_transfer(session: str, offset: int, data: bytes) -> None`

向分片会话按偏移追加一片（偏移须与已接收字节连续）

- **session** (`prepare`): 返回的会话 id
- **offset**: 本次分片字节偏移
- **data**: 本次分片数据

**异常**: `FileError` - 会话未知/过期、偏移不连续、超出声明总大小

---


##### `async frag_finish(session: str, sha256: str) -> str`

结束分片会话：校验总大小与 SHA256 后存储并签发框架 file_id

- **session** (`prepare`): 返回的会话 id
- **sha256**: 整个文件的 SHA256（全小写十六进制）

**返回值**: 框架 file_id（``ep:<sha256>``）

**异常**: `FileError` - 会话未知/过期、总大小不符、校验和不匹配、存储失败

---


##### `async frag_get_prepare(file_id: str) -> 'dict[str, Any]'`

分片下载准备：返回框架文件的 name / total_size / sha256

- **file_id**: 框架 file_id（``ep:<sha256>``）

**返回值**: ``{name, total_size, sha256}``

**异常**: `FileError` - 后端禁用 / 非框架 id

**异常**: `FileNotFoundError` - file_id 未登记或已被清理

---


##### `async frag_get_transfer(file_id: str, offset: int, size: int) -> bytes`

分片下载传输：按偏移取一片（最后一片可小于 size）

本地路径后端按偏移 seek/read 读取所需区间；不支持 ``path`` 方式的
后端回退到全量 ``data``。

- **file_id**: 框架 file_id
- **offset**: 字节偏移
- **size**: 本次请求字节数

**返回值**: 本次分片字节

**异常**: `FileError` - 后端禁用 / 非框架 id / 偏移越界

**异常**: `FileNotFoundError` - file_id 未登记或已被清理

---


##### `_frag_session(session: str) -> 'dict[str, Any]'`

**内部方法** 取未过期分片会话（调用方持锁）

---


##### `_evict_frag_sessions() -> None`

**内部方法** 淘汰过期分片会话（调用方持锁）

---


##### `_backend() -> BaseFileBackend`

**内部方法** 取默认文件后端实例（首次调用时从注册表实例化）

---


##### `_max_file_bytes() -> int`

**内部方法** 读取单文件大小上限（字节；0 = 不限）

---


##### `_parse_content_length(headers: Any) -> int | None`（staticmethod）

**内部方法** 从响应头取 Content-Length（兼容大小写键）

---


##### `_read_path_limited(source: Path, max_bytes: int) -> bytes`（staticmethod）

**内部方法** 分块读取本地文件并在超限时提前拒绝

---


##### `async _acquire(*, type: str, url: str | None, path: str | None, data: bytes | None, headers: dict[str, str] | None, max_bytes: int = 0) -> bytes`

**内部方法** 按来源方式取得文件字节（url 下载 / path 读取 / data 直传）

---


##### `async _download(url: str, headers: dict[str, str] | None, max_bytes: int = 0) -> bytes`

**内部方法** 经框架 HTTP 客户端流式下载 URL 内容（边读边校验大小上限）

---

