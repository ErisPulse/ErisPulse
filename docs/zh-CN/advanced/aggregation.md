# 跨事件聚合与会话串行

> [!TIP]
> **什么时候需要读这篇**：两条消息 / 跨服 RPC 的结果要等全部到齐再融合（`event.aggregate`），或同一会话的消息必须严格按到达顺序处理（`framework.serial_sessions`）时。不需要则跳过，不影响其它功能的使用。

> **读完你会知道**：`event.aggregate` / `event.contribute` 按 `correlation_id` 跨事件聚合（先到暂存、超时降级与报错、取消与归属）、`capture_context` / `restore_context` 跨服上下文透传、`framework.serial_sessions` 会话级串行队列与交互等待的让出语义，以及聚合状态的观测入口。
>
> **本篇不涉及**：单事件内的多路等待（`expect` / `select`）与会话互斥租约（见[交互会话系统](interaction.md)）；跨模块 RPC 协议（见[模块间通信](module-communication.md)）。

事件总线保证**投递与单事件调度**（同一事件内同优先级处理器并行、不同优先级按序执行），不保证**跨事件的业务时序**：两条消息分别触发 AI（慢）与跨服 RPC 时，谁先返回不确定；同一会话先后到达的两条消息，处理器默认并发。跨事件时序由两个原语补齐：

| 要解决的问题 | 原语 | 实现位置 |
|------|------|------|
| 多条消息 / 异步链路的结果全部到齐后融合一次 | `event.aggregate` + `event.contribute` | `Core/Event/aggregation.py`（`sdk.aggregation`） |
| 同一会话的消息事件按到达顺序处理 | `framework.serial_sessions` | `Core/Event/serial.py` |

## 跨事件聚合：aggregate + contribute

**一句话**：发起方 `await event.aggregate("ai", "rpc", correlation_id=cid)` 挂起等待全部期望部分到齐；响应方 `event.contribute("rpc", value, correlation_id=cid)` 只投递不等待。融合逻辑只在发起方执行一次，与各部分到达顺序无关。

```python
from ErisPulse.Core.Event import command


@command("merge")
async def merge_command(event):
    # 发起方：投递自己负责的部分，再等 ai 与 rpc 全部到齐（默认时限 60 秒）
    cid = f"merge:{event.get_user_id()}"  # 业务约定的关联 ID
    event.contribute("ai", "AI 结果", correlation_id=cid)
    result = await event.aggregate("ai", "rpc", correlation_id=cid)
    if result.complete:
        await event.reply(f"融合结果：{result['ai']} + {result['rpc']}")
    else:
        await event.reply(f"未到齐（缺少 {','.join(result.missing)}）")


@command("rpc_result")
async def rpc_result_command(event):
    # 响应方：只投递不等待
    cid = f"merge:{event.get_user_id()}"
    accepted = event.contribute("rpc", "RPC 结果", correlation_id=cid)
    await event.reply("已投递" if accepted else "未接受（重复部分或条目已结算）")
```

### 全参数一览

`event.aggregate(*parts, correlation_id=None, timeout=60, on_timeout="partial")`

| 参数 | 说明 | 默认 |
|------|------|------|
| `*parts` | 期望的部分名（至少一个，重复名去重） | 必填 |
| `correlation_id` | 聚合关联 ID；None 时依次取 `current_correlation_id` 上下文、当前事件 `id` | None |
| `timeout` | 等待超时（秒）；None 不限时 | 60 |
| `on_timeout` | 超时行为：`"partial"` 返回降级结论；`"error"` 抛 `AggregateTimeoutError` | `"partial"` |

`event.contribute(part, value=None, *, correlation_id=None) -> bool`

| 参数 | 说明 | 默认 |
|------|------|------|
| `part` | 部分名（与发起方 `aggregate()` 的期望部分名一致） | 必填 |
| `value` | 部分结果值（任意类型） | None |
| `correlation_id` | 聚合关联 ID；解析顺序与 `aggregate()` 一致 | None |

`contribute()` 返回是否被接受：`False` 表示条目已结算、该部分重复投递或参数为空。

### 关联 ID 的取值顺序

`aggregate()` 与 `contribute()` 的 `correlation_id` 按同一顺序解析：

1. 显式传入的 `correlation_id`
2. 当前上下文的 `current_correlation_id`（可经 `restore_context()` 恢复，见[跨服 RPC 上下文透传](#跨服-rpc-上下文透传capture_context--restore_context)）
3. 当前事件的 `id`（事件链路 ID）

仍为空时抛出 `ValueError`。跨事件场景（两条消息是不同的 `id`）务必显式传入或恢复上下文。

{!--< tips >!--}
- 关联 ID 是全局命名空间：不同平台 / 不同会话使用相同文本会互相以 `conflict` 取消，业务约定的 ID 应带上平台与会话维度
- 同一事件的多个并行处理器不传 `correlation_id` 时都会回退到该事件的 `id` 而互相冲突，并行场景须显式传入不同的关联 ID
- 关联 ID 每轮唯一（如附带 `message_id`）可避免上一轮的迟到投递串入下一轮
{!--< /tips >!--}

### 先到先存、重复忽略、额外部分保留

| 行为 | 说明 |
|------|------|
| 先于等待方到达 | `contribute()` 暂存该部分（保留 60 秒），等待方注册时自动合并——不依赖双方谁先返回；暂存记录归属与平台，模块卸载 / 适配器关闭时一并清理 |
| 期望部分已齐 | `aggregate()` 立即返回 `complete=True` 的结论，不进入等待 |
| 同一轮内重复投递同一部分 | 返回 `False`，首次投递生效（幂等，重试安全） |
| 条目已结算后投递 | 开启下一轮：返回 `True`、暂存为下一轮的先到部分，上一轮结论清除；上一轮的迟到重复投递因此会串入下一轮——可能迟到重试的场景请使用每轮唯一的关联 ID |
| 投递了未声明的部分 | 接受并保留在 `result.parts` 中；到齐判定只看 `aggregate()` 声明的期望部分 |
| 同一 `correlation_id` 被新等待复用 | 旧等待以 `reason="conflict"` 取消并唤醒，新等待接管并继承旧条目已收到的部分 |

### 结论对象：AggregateResult

`event.aggregate(...)` 总是返回结论对象（超时默认不抛异常；仅 `on_timeout="error"` 时抛 `AggregateTimeoutError`）：

| 字段 / 属性 | 说明 |
|------|------|
| `correlation_id` | 本次聚合的关联 ID |
| `parts` | 已到达的部分（`dict[部分名, 值]`），支持 `result["ai"]` / `result.get("ai")` / `"ai" in result` / `result.keys()` / `result.items()` / `result.as_dict()` |
| `missing` | 期望但未到达的部分名元组（超时 / 取消时非空） |
| `status` | `completed`（到齐）/ `timeout`（超时）/ `cancelled`（取消） |
| `reason` | 仅取消时有值：`owner_unload` / `platform_stop` / `conflict` / `cancelled` / `cleared` |
| `complete` / `timed_out` / `cancelled` | 三个状态布尔属性 |

### 超时：降级还是报错

```python
from ErisPulse.Core import AggregateTimeoutError


async def collect(event, cid: str):
    # 默认 on_timeout="partial"：超时返回降级结论，由业务决定融合策略
    result = await event.aggregate("ai", "rpc", correlation_id=cid, timeout=30)
    if not result.complete:
        await event.reply(f"未到齐（缺少 {','.join(result.missing)}）")

    # on_timeout="error"：超时抛 AggregateTimeoutError（挂 .correlation_id / .missing）
    try:
        result = await event.aggregate(
            "ai", "rpc", correlation_id=cid, timeout=30, on_timeout="error"
        )
    except AggregateTimeoutError as e:
        await event.reply(f"聚合超时：{e.correlation_id}，缺少 {','.join(e.missing)}")
```

`timeout=None` 表示不限时，直到部分到齐或被取消。未提供任何部分名、`on_timeout` 取值非法或关联 ID 为空时抛出 `ValueError`。

### 取消与归属

聚合条目记录发起时的归属（`owner`）与事件平台，与交互等待共用同一套清理链路：

| 触发 | 结论 |
|------|------|
| 归属模块卸载 / 禁用 | `status="cancelled"`，`reason="owner_unload"` |
| 适配器关闭 / 重启 | `status="cancelled"`，`reason="platform_stop"` |
| 同一 `correlation_id` 被新等待取代 | `status="cancelled"`，`reason="conflict"` |
| `sdk.aggregation.cancel(cid)` / 框架全量清理 | `reason="cancelled"` / `"cleared"` |
| 等待方任务被取消 | 条目按 `cancelled` 收尾，向上传播 `CancelledError` |

归属卸载与适配器关闭先结算聚合等待（等待方读到 `owner_unload` / `platform_stop` 结论），再取消归属任务；该归属名下尚未等到等待方的先到暂存同时清除。

等待时长与 `wait_reply` 同口径计入 handler 等待表——慢日志扣除等待时间，不把正常等待误报为慢处理器。

## 跨服 RPC 上下文透传：capture_context / restore_context

**一句话**：调用方 `capture_context(correlation_id=cid)` 取得纯字符串字典随请求带出；响应方 `with restore_context(bundle):` 恢复后，日志链路与 `event.contribute()` 自动关联回原聚合条目。

```python
from ErisPulse.runtime import capture_context, restore_context


async def call_remote(rpc_client, payload: dict, cid: str) -> dict:
    # 发起方：采集当前链路上下文（纯字符串字典，可直接序列化进请求体）
    bundle = capture_context(correlation_id=cid)
    # {"trace_id": "evt-abc123", "correlation_id": "merge:42",
    #  "event_account": "bot1", "origin_owner": "MyModule"}
    return await rpc_client.send({"payload": payload, "context": bundle})


def handle_remote(event, request: dict) -> None:
    # 响应方：恢复后 contribute / aggregate 无需再传 correlation_id
    with restore_context(request["context"]):
        event.contribute("rpc", "计算结果")
```

- `capture_context()` 返回纯字符串字典（缺失项为空字符串），协议字段名由业务自定；框架不做自动透传（跨服协议千差万别）
- `restore_context()` 只恢复 `trace_id` 与 `correlation_id`；`current_owner` 与触发账户保持接收方自身上下文不变，外部数据不影响资源归属与出站路由
- `bundle` 为 None / 空字典时为空操作；其中缺失或为空字符串的键保留调用方当前值（只带 `correlation_id` 的 bundle 不会清掉本地 `trace_id`）
- 恢复期间 `event.aggregate()` / `event.contribute()` 未传 `correlation_id` 时自动取恢复值

## 会话级串行队列

**一句话**：开启后，同一会话键的消息事件按到达顺序执行——前一个事件的处理器全部结束、或全部停在交互等待上，下一个事件的处理器才开始。

```toml
[ErisPulse.framework]
serial_sessions = true   # 默认 false：同会话事件并发处理
serial_scope = "user"    # user = 同用户在会话内保序；session = 同群/同频道全部用户共用一个队列
serial_max_hold = 300    # 单回合连续占用会话的上限（秒），0 = 不限
```

| 配置项 | 默认 | 说明 |
|------|------|------|
| `serial_sessions` | `false` | 关闭时零开销（不创建队列）；下一事件读取新值，热更新生效 |
| `serial_scope` | `"user"` | `user`：键为 `platform:bot:send_type:target:user`（同用户在会话内保序）；`session`：键为 `platform:bot:send_type:target`（同群 / 同频道全部用户共用一个队列）；`send_type` 为标准发送目标类型（私聊 `user`、群 `group` 等，缺失 `detail_type` 时按 ID 字段推断），非法值按 `user` 处理 |
| `serial_max_hold` | `300` | 处理器既未结束也未停在等待上、连续占用超过该时长时强制放行同会话后续事件并告警（此后该事件不再保序）；`0` 表示不限；非数值 / 非有限值回落默认值并告警 |

### 交互等待自动让出（不死锁）

串行模式下，`wait_reply` / `select` / `aggregate` / `wait_for` 在等待期间**自动让出会话执行权**——能解开等待的下一条消息才进得来；结果到达（或超时 / 取消）后重新排回会话队列继续执行：

```python
from ErisPulse.Core.Event import command


@command("verify")
async def verify_command(event):
    # 串行开启时：等待期间同会话下一条消息照常进入并命中回复，
    # 处理器被唤醒后排回队列，不会出现「占着会话等回复」的死锁
    reply = await event.wait_reply(prompt="请输入验证码：", timeout=60)
    if reply is None:
        await event.reply("超时了")
        return
    await event.reply(f"验证码已收到：{reply.get_text()}")
```

同优先级处理器组（同一事件内并行执行的多个处理器）由桥接层统一让出：组内各处理器各自持有回合成员资格，全部停在交互等待上时释放会话执行权。

「到达顺序」按事件进入分发入口（中间件处理之前）的时刻排定，异步中间件耗时不改变同会话事件的先后。回合等锁失败（事件循环关闭、内部任务被取消）时排队的处理器收到取消，不会越过前一回合并发执行。

{!--< tips >!--}
- 只作用于消息事件（同次派发的原生事件与所属消息事件同回合）；notice / request / meta 事件不受影响
- 缺少平台或会话维度的消息事件不参与串行
- 作用域为「事件」：一次事件内同优先级处理器的并发行为不变，串行发生在事件与事件之间
- 群聊要把不同用户的消息也排进同一队列时设 `serial_scope = "session"`
{!--< /tips >!--}

## 可观测性

| 观测面 | 内容 |
|------|------|
| 指标计数（`/metrics`，`ErisPulse.server.metrics_enabled = true`） | `events.aggregate.created` / `events.aggregate.completed` / `events.aggregate.timed_out` / `events.aggregate.cancelled`；`events.serial.hold_timeouts` |
| 健康检查（`/health`） | `aggregates_inflight`：当前等待中的聚合条目数 |
| 管理器查询（`sdk.aggregation`） | `counts()` → `inflight` / `buffered` / `retained` / `owners`；`get_result(cid)` 读保留期内的结算结论；`cancel(cid)` 手动取消 |
| 链路诊断（`explain_trace`） | 返回值的 `aggregates` 列出等待中条目的 `correlation_id` / `missing` / `received` / `owner` / `session_key`；`reasons` 与结论标明「正在等待聚合伙伴」 |
| 内存快照容器计数 | `aggregation.inflight` / `aggregation.buffered` / `aggregation.retained` |

```python
from ErisPulse.runtime import explain_trace, format_report

report = explain_trace("evt-abc123")
print(report["aggregates"])
print(format_report(report))
```

## 与其他系统的关系

- **归属权**：聚合条目按 `owner` / `platform` 登记，模块卸载 / 适配器关闭自动取消（[归属权（owner）系统](ownership.md)）
- **交互会话**：`select` 是单事件内「任一命中」，`aggregate` 是跨事件「全部到齐」；`wait_reply` 的取消 / 复查语义同样适用于聚合等待（[交互会话系统](interaction.md)）
- **链路追踪**：`trace_id` 随 `capture_context` 跨服透传，`explain_trace` 据此定位等待中的聚合（[链路追踪](interaction.md#链路追踪trace-id)）

## 相关文档

按下一步意图选择：

- **想等用户下一条回复 / 多路等待 / 会话互斥** → [交互会话系统](interaction.md)、[Conversation 多轮对话](conversation.md)
- **想跨模块调用或定义服务契约** → [模块间通信](module-communication.md)
- **想查完整配置项与热更新行为** → [配置指南](../user-guide/configuration.md)
- **遇到 `AggregateTimeoutError` 不知如何捕获** → [异常体系与捕获指南](errors.md)
- **想了解基准口径与吞吐数字** → [性能基准与调优](performance.md)
