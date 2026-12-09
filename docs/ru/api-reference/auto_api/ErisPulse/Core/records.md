# `ErisPulse.Core.records` 模块

---

## 模块概述


ErisPulse 事件台账模块

API 调用 / 入站非消息事件 / 连接状态的统一落库与查询，存储于独立表
``records``，供面板时间线与审计类消费方一次查询出完整时间线。

三类记录来源（经 lifecycle 订阅，装配见 :meth:`RecordsManager.attach`）：

1. ``api.call``——适配器 API 调用的统一出口（动作 / 状态 / 耗时 / 脱敏参数摘要）
2. ``adapter.event.receive``——入站非消息事件（notice / request 等；消息类
   事件在会话收件箱，此处不重复归档；meta 心跳类默认不归档）
3. ``adapter.status.change`` / ``adapter.bot.online`` / ``adapter.bot.offline`` /
   ``server.websocket.connect`` / ``server.websocket.disconnect``——连接状态

写入路径为"内存缓冲 + 后台批量落盘"（与会话收件箱同构）：``record`` 仅入队
（微秒级，不阻塞调用热路径），后台任务按时间阈值批量事务提交；查询接口自动
合并未落盘的缓冲行（同进程读你的写）。

配置节 ``ErisPulse.records``：enabled / api / connection / events / meta_events /
max_rows / ttl_hours。参数摘要与 detail 均为有界脱敏形态（键名保留、值截断、
敏感键掩码），不落原始参数全文。

> **提示**
> 1. API 参数只留脱敏摘要，不落原始值——排障需要全文时在适配器侧日志查
> 2. 消息正文全文在会话收件箱（transcript），台账只留事件的有界摘要
> 3. 心跳类 meta 事件默认不归档（量大且无排障价值），按配置开启

---

## 类列表


### `class RecordsManager`

事件台账管理器

以 ``kind + name + ts`` 为骨架记录框架运行事件（API 调用 / 入站事件 /
连接状态），支持全表行数上限与 TTL 双重保留策略。查询接口自动合并
未落盘的缓冲行。


#### 方法列表


##### `_config() -> dict[str, Any]`

**内部方法** 读取 records 配置节（轻量缓存，配置事件失效）

---


##### `_invalidate_config_cache(data: Any = None) -> None`

**内部方法** records 相关配置写入 / 配置重载时失效缓存

---


##### `_ensure_hooks() -> None`

**内部方法** 惰性注册配置失效监听与退出刷盘（各一次）

---


##### `_flush_on_exit() -> None`

**内部方法**
进程退出兜底：同步刷掉未落盘缓冲

以看门狗线程限时执行——解释器收尾阶段存储同步桥的后台线程可能已
无法调度，超时即放弃（至多丢一批缓冲），保证退出必然完成。

---


##### `enabled -> bool`（property）

是否启用事件台账（ErisPulse.records.enabled）

---


##### `attach() -> None`

订阅台账数据源事件（Core 装配点调用；幂等）

覆盖三类数据源：``api.call``（API 调用统一出口）、
``adapter.event.receive``（入站事件）、连接状态事件族。未启用时
同样注册——enabled 判定在回调内，配置热开启即时生效。

**示例**:

```python
records.attach()
```

---


##### `_on_api_call(data: Any) -> None`

**内部方法** api.call 钩子：归档 API 调用（ErisPulse.records.api）

---


##### `_on_event_receive(data: Any) -> None`

**内部方法** adapter.event.receive 钩子：归档入站非消息事件

---


##### `_event_detail(body: dict[str, Any]) -> dict[str, Any]`

**内部方法**
入站事件的有界摘要（detail 用）

保留定位字段（detail_type / sub_type / 目标 ID）与 alt 文本截断；
其余字段做脱敏采样（键名保留、值截断、敏感键掩码、数量封顶）。

---


##### `_on_connection(data: Any) -> None`

**内部方法** 适配器状态 / Bot 上下线钩子：归档连接记录

---


##### `_on_websocket(data: Any) -> None`

**内部方法** WebSocket 连接 / 断开钩子：归档连接记录

---


##### `_ensure_table() -> bool`

**内部方法** 惰性建表

---


##### `async _aensure_table() -> bool`

**内部方法** 惰性建表（异步路径，flusher 使用）

---


##### `async _retention(max_rows: int, ttl_hours: float) -> None`

**内部方法** 保留策略：全表行数上限（保留最新）+ 全局 TTL

---


##### `_effective_retention() -> tuple[int, float]`

**内部方法** 生效保留策略（配置读取）

---


##### `_ensure_flusher() -> None`

**内部方法** 首次在事件循环内追加时启动后台刷盘任务

---


##### `async _flush_loop() -> None`

**内部方法** 周期刷盘循环：按时间阈值批量提交，积压时连续排空

---


##### `_take_batch() -> list[dict[str, Any]]`

**内部方法** 从缓冲头部取一批待落盘行

---


##### `async _flush_async() -> bool`

**内部方法** 异步批量落盘一批缓冲行（单事务原子提交）

**返回值**: 是否成功（失败时批次已回插缓冲头部，等待下轮重试）

---


##### `_requeue(rows: list[dict[str, Any]]) -> None`

**内部方法** 落盘失败 / 被取消时把批次回插缓冲头部（保证不丢）

---


##### `async aflush() -> int`

异步刷掉当前全部未落盘缓冲

**返回值**: 实际落盘的记录数

**示例**:

```python
await records.aflush()
```

---


##### `flush() -> int`

同步刷掉当前全部未落盘缓冲（进程退出兜底 / 手动调用）

**返回值**: 实际落盘的记录数

**示例**:

```python
records.flush()
```

---


##### `record(kind: str, name: str, *, direction: str = '', platform: str = '', status: str = '', duration_ms: Any = None, detail: dict[str, Any] | None = None, trace_id: str = '') -> bool`

记录一条台账（仅入内存缓冲即返回，由后台任务批量落盘）

- **kind**: 记录类别（"api" / "event" / "connection"）
- **name**: 动作名或事件类型
- **direction**: 方向（"in" / "out"；连接类为空）
- **platform**: 平台名
- **status**: 结果状态（ok / failed / denied 等）
- **duration_ms**: 耗时（毫秒；不适用时 None）
- **detail**: 有界摘要（自动序列化、脱敏键已在来源侧处理）
- **trace_id**: 链路 ID

**返回值**: 是否接受（未启用时返回 False；缓冲超限时淘汰最旧行）

**示例**:

```python
records.record("api", "get_user_info", direction="out", status="ok")
```

---


##### `_merged(rows: list[dict[str, Any]], *, kind: str | None = None, platform: str | None = None, trace_id: str | None = None, since_ts: float | None = None, limit: int) -> list[dict[str, Any]]`

**内部方法** 合并数据库行与未落盘缓冲行（read-your-writes）

---


##### `_parse_detail(raw: Any) -> dict[str, Any]`（staticmethod）

**内部方法** detail JSON 文本 → 字典（损坏回退空表）

---


##### `query(*, kind: str | None = None, platform: str | None = None, trace_id: str | None = None, seconds: float | None = None, limit: int = 200) -> list[dict[str, Any]]`

查询台账（按时间升序，含未落盘的缓冲行）

- **kind**: 类别过滤（"api" / "event" / "connection"；None 不过滤）
- **platform**: 平台名过滤（None 不过滤）
- **trace_id**: 链路 ID 过滤（None 不过滤）
- **seconds**: 回溯时长（秒；None 全表）
- **limit**: 最大返回条数（返回最新的 limit 条）

**返回值**: 记录列表（kind / direction / platform / name / status /

         duration_ms / detail / trace_id / ts）

**示例**:

```python
records.query(kind="api", seconds=3600)
records.query(trace_id="abc123", limit=50)
```

---

