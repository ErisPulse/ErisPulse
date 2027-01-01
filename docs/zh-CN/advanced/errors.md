# 异常体系与捕获指南

> [!NOTE]
> **L1 核心必读**——首页"阅读路径"中的五篇核心文档之一，模块开发必备。


ErisPulse 所有自定义异常都继承自 `ErisPulseError`，底层库异常（aiohttp、aiomysql 等）
会在框架内部被捕获并转换为对应的 ErisPulse 异常——业务代码**无需依赖任何底层库异常类型**。

{!--< tips >!--}
1. 想宽泛兜底：捕获 `ErisPulseError`（所有框架异常的基类）
2. 想精确处理：按模块捕获（如 `ModuleCallTimeoutError`、`StorageOperationError`、`StorageUnreachableError`）
3. 存储写操作失败**默认抛出** `StorageOperationError`（2.12 起）；连接级不可达的冷却期快速失败仍返回 `False / None / default`，连接状态变化订阅 `storage.unreachable` / `storage.recovered` 事件
{!--< /tips >!--}

## 异常总览

```text
ErisPulseError                      # 所有框架异常的基类
├── ClientError                     # HTTP/WS/SSE 客户端请求异常基类（Core/client）
│   ├── ClientConnectionError       # 连接层错误：DNS 解析失败、连接被拒、网络不可达
│   ├── ClientTimeoutError          # 请求超时
│   ├── HTTPStatusError             # HTTP 状态码错误（如 4xx/5xx 且 raise_for_status）
│   └── WebSocketError              # WebSocket 异常基类（Core/client 的 WS 连接）
│       ├── WebSocketDisconnect     # WebSocket 断开连接（服务端/客户端通用）
│       └── WebSocketHandshakeError # WebSocket 握手失败（status / url）
├── ConnectionRegistryError         # 连接注册表异常基类（Core/connections，2.10+）
│   ├── ConnectionNotFoundError     # 连接不存在/已断开注销（connections.get/close）
│   └── ConnectionPermissionError   # 非 owner 关闭他人连接（关闭权归创建者）
├── StorageError                    # 存储异常基类（Core/storage）
│   ├── StorageOperationError       # 存储操作执行失败（2.12 起写路径默认抛出）
│   └── StorageUnreachableError     # 存储后端不可达（建池重试耗尽：数据库不可达/凭据错误）
├── FileError                       # 文件资源异常基类（Core/file，2.13+）
│   └── FileNotFoundError           # 文件不存在（file_id 未登记/已清理，或上传源路径不存在）
├── InteractionError                # 交互会话异常基类（Core/Event/interaction）
│   ├── InteractionCancelled        # 挂起的等待/租约被取消（wait_reply 上层转为返回 None）
│   ├── AggregateTimeoutError       # 跨事件聚合等待超时（aggregate(on_timeout="error") 抛出）
│   └── SessionOccupiedError        # 会话互斥租约被占用（hold() 获取失败）
├── ModuleError                     # 模块系统异常基类（Core/module）
│   └── ModuleCallError             # 模块间调用异常基类
│       ├── ModuleNotAvailableError # 目标模块未注册/未启用/初始化失败（含懒加载访问）
│       ├── ServiceNotProvidedError # 目标模块未声明该服务（meta.services 白名单外）
│       └── ModuleCallTimeoutError  # 被调方法执行超时（默认 30s）
├── ShadowError                     # 影子模块异常基类（Core/shadow）
│   ├── ShadowStateError            # 状态不满足：目标未加载/已有活跃影子/未绑定影子（start/dismiss）
│   ├── ShadowSourceError           # 影子源不可用：路径不存在/加载器缺失/装载失败（start）
│   └── ShadowPromoteError          # 转正失败：影子未注册/未加载/加载器无快照/重载失败（promote）
└── StrictModeError                 # 严格模式致命违规（中止启动流程，loaders/strict）
```

## 结构化属性

捕获异常后可读取结构化属性（无需解析消息文本）：

| 异常 | 属性 |
|------|------|
| `ClientError`（含子类） | `.url` 请求 URL、`.method` 请求方法、`.attempts` 已尝试次数（重试耗尽时） |
| `HTTPStatusError` | `.status` 状态码、`.message` 响应消息 |
| `WebSocketDisconnect` | `.code` 关闭码（`.close_code` 同值别名）、`.reason` 关闭原因 |
| `WebSocketHandshakeError` | `.status` 握手 HTTP 状态码、`.url` 握手 URL |
| `ConnectionNotFoundError` | `.connection_id` 查找的连接 id |
| `ConnectionPermissionError` | `.connection_id` 目标连接 id、`.owner` 连接归属 owner |
| `StorageUnreachableError` | `.backend` 后端名（sqlite/mysql/postgres）、`.cooldown` 冷却秒数 |
| `StorageOperationError` | `.operation` 操作名（set/delete/clear/set_multi/transaction_begin）、`.key` 操作键 |
| `FileNotFoundError` | `.file_id` 查找的文件 ID 或源路径 |
| `ModuleCallError`（含子类） | `.module` 目标模块名、`.method` 目标方法名 |
| `ModuleCallTimeoutError` | 继承 `.module/.method`，另有 `.timeout` 超时时限（秒） |
| `InteractionCancelled` | `.reason` 取消原因、`.wait_key` 会话键 |
| `AggregateTimeoutError` | `.correlation_id` 聚合关联 ID、`.missing` 缺失部分名元组 |
| `SessionOccupiedError` | `.wait_key` 会话键、`.owner` 占用者 |
| `StrictModeError` | `.violations` 违规记录列表 |

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await sdk.client.post(url, json=payload)
except ClientError as e:
    print(f"请求失败 {e.method} {e.url}，共尝试 {e.attempts} 次: {e}")
```

## 各异常说明与发生位置

### Client 系列 — `Core/client.py` / `Core/Bases/client.py`

`sdk.client` / HTTP 客户端、WebSocket 客户端与 SSE 客户端流发起请求时抛出：

| 异常 | 发生位置 | 典型场景 |
|------|----------|----------|
| `ClientError` | 请求/流封装层 | 其它客户端错误（底层请求库异常已转换） |
| `ClientConnectionError` | 连接建立阶段 / SSE 读取 | 目标服务不可达、DNS 失败、连接被拒、流中断 |
| `ClientTimeoutError` | 请求执行阶段 / SSE 读取 | 超过请求超时时间 |
| `HTTPStatusError` | `raise_for_status()` / SSE 建连 | 响应状态码为 4xx/5xx（SSE 非 2xx 直接抛出） |

```python
from ErisPulse.Core.Bases.errors import ClientTimeoutError

try:
    resp = await sdk.client.get("https://api.example.com", timeout=5)
except ClientTimeoutError:
    ...
```

### WebSocket 系列 — 服务端 `Core/Bases/router.py` 与客户端 `Core/client.py`（`send` / `receive`）

`WebSocketError` 属于 `ClientError` 家族，可被 `ClientError` 统一捕获：

| 异常 | 发生位置 | 典型场景 |
|------|----------|----------|
| `WebSocketError` | WS 收发方法 | 连接已关闭、收到意外消息类型、底层 WS 异常 |
| `WebSocketDisconnect` | WS 收发方法 | 对端断开或传输中断（`code` / `reason`，服务端/客户端通用） |
| `WebSocketHandshakeError` | `ws_connect` 握手阶段 | 服务端拒绝协议升级（`status` / `url`） |

### 连接注册表系列 — `Core/connections.py`（2.10+）

| 异常 | 发生位置 | 典型场景 |
|------|----------|----------|
| `ConnectionNotFoundError` | `connections.get` / `assign` / `dismiss` / `close` | 连接 id 不存在或已断开注销 |
| `ConnectionPermissionError` | 非 owner 调用 `conn.close()` | 跨模块关闭他人连接（发送与分组不受限） |

### Storage 系列 — `Core/storage` / `Core/Bases/sql_base.py`

| 异常 | 发生位置 | 典型场景 |
|------|----------|----------|
| `StorageError` | 存储层 | 存储相关异常基类 |
| `StorageOperationError` | KV 写路径 / 事务开启（2.12 起） | 写锁竞争超时 / SQL 错误 / 约束冲突 / 事务开启超时——**默认抛出** |
| `StorageUnreachableError` | 建池阶段 | 数据库不可达 / 凭据错误 / 网络隔离，重试耗尽 |

> **存储操作的失败语义（2.12 起分层）**：
> - **写路径执行失败默认抛出** `StorageOperationError`（`aset` / `adelete` / `aclear` / `set_multi`
>   及同步桥同路径）——库可达而写失败意味着数据未写入，静默返回会让调用方无感知丢数据；
>   重要写入请 try/except 并做补偿
> - **连接级不可达**（冷却期快速失败）仍返回 `False` / `None` / `default`（框架韧性语义），
>   业务代码通常不会捕获到 `StorageUnreachableError`；运行时感知连接状态请订阅生命周期事件
>   `storage.unreachable` / `storage.recovered`（详见[生命周期事件](lifecycle.md#存储连接状态)）
> - **事务开启超过 30s** 抛 `StorageOperationError`（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`）——
>   并发长事务无限死等属框架缺陷，必须可观测

连接失败行为详见[存储后端 → 连接失败行为](storage-backends.md#连接失败行为)。

### File 系列 — `Core/file.py`（2.13+）

`sdk.file`（FileManager）与 `adapter.Api.upload_file / get_file` 的框架默认实现抛出；
经 Api DSL 调用时异常已转换为标准失败响应（10001 / 10004 / 34600），业务代码直接
使用 `sdk.file` 时才需要捕获：

| 异常 | 发生位置 | 典型场景 |
|------|----------|----------|
| `FileError` | `sdk.file.store` / `resolve` / `cleanup` / `frag_*` | 后端禁用 / URL 下载失败 / SHA256 校验和不匹配 / 写入失败 / 单文件超配额或超出大小上限 / 非框架 id / 分片校验失败 |
| `FileNotFoundError` | `sdk.file.resolve` / `store(type="path")` | file_id 未登记或已被配额淘汰、TTL 过期清理；上传源路径不存在 |

```python
from ErisPulse.Core import FileError, FileNotFoundError

try:
    info = await sdk.file.resolve(file_id, "data")
except FileNotFoundError:
    ...  # 资源已过期或被淘汰
except FileError as e:
    ...  # 下载 / 校验 / 写入失败
```

### Interaction — `Core/Event/interaction.py`

`wait_reply` / 会话租约 / 提醒定时器相关：

| 异常 | 发生位置 | 典型场景 |
|------|----------|----------|
| `InteractionError` | 交互会话层 | 交互会话异常基类 |
| `InteractionCancelled` | 挂起等待被取消时 | 设置到等待 future 上（等待方可捕获获取 `.reason`） |
| `AggregateTimeoutError` | `Event.aggregate(..., on_timeout="error")` 超时 | 时限内未收齐全部期望部分（`.correlation_id` / `.missing` 可查） |
| `SessionOccupiedError` | `hold()` 租约获取失败 | 会话已被其他 owner 占用（`.owner` 可查占用者） |

等待被取消（模块卸载 / 平台关闭 / 同会话新等待取代）时，`wait_reply` **返回 `None`**
而不抛出异常（`InteractionCancelled` 在内部被转换）；需要区分取消原因时才直接捕获它。
跨事件聚合 `event.aggregate()` 默认超时返回降级结论（`status="timeout"`），
仅 `on_timeout="error"` 时抛出 `AggregateTimeoutError`。

### Module 系列 — `Core/module.py`（`sdk.module.call`）

| 异常 | 发生位置 | 典型场景 |
|------|----------|----------|
| `ModuleError` | 模块系统 | 模块系统异常基类 |
| `ModuleCallError` | `module.call()` | 模块间调用异常基类 |
| `ModuleNotAvailableError` | `module.call()` / 懒加载属性访问 | 目标未注册 / 未启用 / 初始化失败 |
| `ServiceNotProvidedError` | `module.call()` | 目标 `meta.services` 白名单未声明该方法 |
| `ModuleCallTimeoutError` | `module.call()` | 被调协程超过超时时间（默认 30s） |

"目标模块不可用"在不同访问路径下的异常类型：

| 访问路径 | 异常 |
|----------|------|
| `await sdk.module.call("X", "method")` | `ModuleNotAvailableError`（类型化） |
| `sdk.module.X.attr`（懒加载属性访问，初始化失败后） | `ModuleNotAvailableError` |
| `sdk.module.X`（模块未启用时的属性访问） | `AttributeError`（Python 属性惯例，`hasattr` 依赖此语义） |

```python
from ErisPulse.Core.Bases.errors import ModuleNotAvailableError, ServiceNotProvidedError

try:
    history = await sdk.module.call("Chat", "get_history", session_id, n=20)
except ModuleNotAvailableError:
    ...  # 目标模块不存在 / 未启用
except ServiceNotProvidedError:
    ...  # 目标模块未提供该服务
```

### Shadow 系列 — `Core/shadow.py`（影子模块）

| 异常 | 发生位置 | 典型场景 |
|------|----------|----------|
| `ShadowError` | 影子模块机制 | 影子异常基类（统一捕获所有影子错误） |
| `ShadowStateError` | `shadow_start()` / `dismiss_shadow()` | 目标未加载 / 已有活跃影子 / 未绑定影子 |
| `ShadowSourceError` | `shadow_start()` | 源路径不存在 / 插件加载器缺失 / 源无可加载类 / 装载失败 |
| `ShadowPromoteError` | `promote_shadow()` | 影子未注册 / 未加载 / 加载器不支持快照 / 转正重载失败 |

### 框架内部参数校验（ValueError）

存储查询构建器的参数校验（空列类型、`Insert` 非 dict、不安全列类型等）抛标准
`ValueError`——这类属于**开发期编码错误**，正常业务代码不应捕获，而应修正调用。

适配器标准动作失败**不抛异常**：返回带 `retcode` 的响应字典（协议语义，如
`retcode=10002` 表示动作未实现）——与 client 层"失败抛 `ClientError`"是两条并行
的错误通道，适配器开发时需同时处理。

## 捕获建议

```python
from ErisPulse.Core import ErisPulseError  # 基类已从 Core 聚合导出

try:
    ...
except ErisPulseError as e:
    ...  # 统一兜底：所有框架自定义异常
```

- 模块开发：按需精确捕获（上表），最外层可用 `ErisPulseError` 兜底
- 异常均已从 `ErisPulse.Core` 聚合导出（含 `SessionOccupiedError` / `InteractionCancelled` / `StrictModeError`），也可从 `ErisPulse.Core.Bases.errors` 导入
- 完整定义见 `src/ErisPulse/Core/Bases/errors.py`

## 关停噪音折叠

长期驻留进程在关停（或后台循环被取消）时，事件循环常会刷出一批无处置价值的
`Task was destroyed but it is pending!` 类解释器噪音。框架内置**同类噪音折叠**：
2 秒窗口内的同类消息降级为 TRACE 并合并计数，只输出一次，结尾带
「（另有 N 次同类消息被折叠）」后缀。这是刻意的降噪行为——看到折叠后缀不代表
框架吞掉了真实异常，业务异常（上表各类）照常完整输出。折叠仅针对解释器退出噪音，
业务异常不受影响。什么级别的异常值得留痕、什么可以降级/折叠，遵循
[工程健壮性规则 · 异常留痕分级](../styleguide/engineering.md#1-异常留痕分级)。

## 相关文档

按排查意图选择：

- **存储操作返回 `False` / `None`，想搞清连接状态** → [存储后端 · 连接失败行为](storage-backends.md#连接失败行为)，或订阅 [storage.unreachable / storage.recovered 事件](lifecycle.md#存储连接状态)
- **`wait_reply` 返回 `None`，想知道被什么取消** → [交互会话系统](interaction.md)（取消原因对照表）
- **`module.call` 抛模块调用异常** → [模块间通信](module-communication.md)
- **连接 / WebSocket 报错** → [网络客户端](client.md)（ClientError 体系）与[连接池与广播](connections.md)（连接注册表异常）
