# `ErisPulse.Core.Event.aggregation` 模块

---

## 模块概述


ErisPulse 跨事件聚合原语

把分散在多个事件 / 异步链路中的结果按 ``correlation_id`` 汇聚到同一聚合条目：
发起方挂起等待全部部分到齐后自行执行融合（只执行一次，与各部分到达顺序无关），
响应方只投递不等待。

> **提示**
> 1. ``await event.aggregate("ai", "rpc", correlation_id=cid, timeout=DEFAULT_AGGREGATE_TIMEOUT_SECS)``：挂起等待
> 全部部分到齐；超时返回降级结果（``result.complete`` 为 False，``result.missing``
> 列出缺失部分），``on_timeout="error"`` 时抛出 :class:`AggregateTimeoutError`
> 2. ``event.contribute("rpc", value, correlation_id=cid)``：只投递不等待；先于等待
> 注册的投递会暂存，等待方注册时自动合并
> 3. 聚合条目按归属（owner）与平台（platform）登记，模块卸载 / 适配器关闭 / 框架
> 关闭时自动取消并唤醒等待方（``result.cancelled`` 为 True，``result.reason``
> 给出取消原因）
> 4. 跨服调用用 :func:`ErisPulse.runtime.context.capture_context` /
> :func:`~ErisPulse.runtime.context.restore_context` 携带 ``correlation_id``

---

## 函数列表


### `_clone_result(result: AggregateResult) -> AggregateResult`

**内部方法** 复制结论对象与 parts 字典，避免调用方修改污染保留结论

---


## 类列表


### `class AggregateResult`

跨事件聚合结论

:attribute correlation_id: 聚合关联 ID
:attribute parts: 已到达的部分（部分名 → 值）
:attribute missing: 期望但未到达的部分名（超时 / 取消时非空）
:attribute status: ``completed``（到齐）/ ``timeout``（超时）/ ``cancelled``（取消）
:attribute reason: 取消原因（仅 ``status == "cancelled"`` 时有值）


#### 方法列表


##### `complete -> bool`（property）

期望部分是否全部到齐

---


##### `timed_out -> bool`（property）

是否因等待超时结束

---


##### `cancelled -> bool`（property）

是否因取消结束（归属卸载 / 平台关闭 / 冲突 / 全量清理 / 调用方取消）

---


##### `get(part: str, default: Any = None) -> Any`

读取某部分的值

- **part**: 部分名
- **default**: 部分缺失时的返回值

**返回值**: 部分值；缺失时返回 default

---


##### `keys() -> KeysView[str]`

已到达的部分名视图

**返回值**: 部分名视图

---


##### `items() -> ItemsView[str, Any]`

已到达的（部分名, 值）视图

**返回值**: （部分名, 值）视图

---


##### `as_dict() -> dict[str, Any]`

转换为纯字典（parts / missing 为副本，可直接序列化或记日志）

**返回值**: 含 correlation_id / parts / missing / status / reason 的字典

---


### `class _Entry`

**内部方法** 聚合等待条目（等待全部期望部分到齐）


### `class _Incoming`

**内部方法** 先于等待方注册到达的部分暂存（带归属与平台，卸载 / 停平台时清理）


### `class AggregationManager`

跨事件聚合管理器（模块级单例 ``aggregation``）

维护三类索引：当前等待中的聚合条目（按 correlation_id 唯一）、尚未等到
等待方的先到部分暂存、结算后的结论保留（供迟到的参与者读取）。
活跃条目同时维护 owner / platform 反向索引，支持按维度精确取消；先到暂存
同样记录归属与平台，随卸载 / 停平台清理。先到暂存与结算结论各设容量上限，
超出时淘汰最早的条目。


#### 方法列表


##### `inflight -> int`（property）

当前等待中的聚合条目数（O(1)，不触发过期清理）

---


##### `_index_add(entry: _Entry) -> None`

**内部方法** 将条目加入反向索引

---


##### `_index_remove(entry: _Entry) -> None`

**内部方法** 将条目从反向索引移除

---


##### `_evict_oldest(table: dict[str, Any], limit: int) -> None`（staticmethod）

**内部方法** 淘汰超出容量上限的最早条目（dict 插入序即时间序）

---


##### `sweep_expired(now: float | None = None) -> int`

清理超过保留时长的先到暂存与结算结论

两张表均按时间序存入，从表头弹出过期条目遇到未过期即停（O(过期数)）。

- **now**: 参考时刻（monotonic 秒）；None 时取当前时刻

**返回值**: 移除的条目数

---


##### `open(event: Any, correlation_id: str, expected: Sequence[str], owner: str | None = None) -> _Entry`

开启聚合条目并登记等待方

同一 ``correlation_id`` 已有活跃条目时，旧条目按 ``conflict`` 取消并唤醒
其等待方，旧条目已收到的部分由新条目继承；已结算的旧结论被清除。
先到的部分暂存在注册时自动合并。全部期望部分已就绪时立即结算。

- **event**: 发起等待的事件（取 trace_id / 会话键，用于诊断）
- **correlation_id**: 聚合关联 ID
- **expected**: 期望的部分名序列（不可为空，部分名不可为空串）
- **owner**: 归属者（模块名）；None 时取 current_owner 上下文

**返回值**: 新建的聚合条目

**异常**: `ValueError` - 未提供任何期望部分或含空部分名时

---


##### `_settle(entry: _Entry, status: str, reason: str = '') -> AggregateResult`

**内部方法** 结算条目：生成结论、投递等待方并记账

---


##### `async wait(entry: _Entry, timeout: float | None) -> AggregateResult`

等待聚合条目结算

到齐 / 超时 / 被取消均以结论对象返回；调用方任务被取消时条目按
``cancelled`` 收尾并向上传播 ``CancelledError``（条目已因归属卸载 /
平台关闭 / 冲突等先行结算时保留对应结论，可用 :meth:`get_result` 读取）。

- **entry**: :meth:`open` 返回的条目
- **timeout**: 超时秒数；None 表示不限时

**返回值**: 聚合结论

---


##### `abandon(entry: _Entry) -> None`

**内部方法** 等待方退出兜底：条目仍未结算时按 cancelled 收尾

---


##### `contribute(correlation_id: str, part: str, value: Any = None, *, owner: str | None = None, platform: str | None = None) -> bool`

投递聚合的一部分结果（只投递不等待）

等待方尚未注册时暂存该部分（保留时长见 ``AGGREGATE_RESULT_RETENTION_SECS``，
同时记录归属与平台，卸载 / 停平台时一并清理），等待方注册时自动合并；
同一轮内重复投递同一部分返回 False；条目已结算后再次投递开启下一轮
聚合（旧结论清除）。

- **correlation_id**: 聚合关联 ID
- **part**: 部分名
- **value**: 部分结果值
- **owner**: 归属者；None 时取 current_owner 上下文
- **platform**: 平台名称（事件投递时由 Event.contribute 带入）

**返回值**: 是否被接受（False = 同一轮重复部分 / 参数为空）

---


##### `cancel(correlation_id: str, reason: str = REASON_CANCELLED) -> bool`

取消指定聚合条目的等待

- **correlation_id**: 聚合关联 ID
- **reason**: 取消原因

**返回值**: 是否存在并取消了条目

---


##### `cancel_by_owner(owner: str) -> int`

按归属者取消所有挂起的聚合等待并清理归属该者的先到暂存（模块卸载链路调用）

- **owner**: 归属者（模块名）

**返回值**: 清除的条目数量（等待条目 + 先到暂存条目）

---


##### `cancel_by_platform(platform: str) -> int`

按平台取消所有挂起的聚合等待并清理归属该平台的先到暂存（适配器关闭链路调用）

- **platform**: 平台名称

**返回值**: 清除的条目数量（等待条目 + 先到暂存条目）

---


##### `clear() -> int`

清除全部聚合状态（框架关闭 / 全量清理链路调用）

**返回值**: 被取消的活跃条目数量

---


##### `get_result(correlation_id: str) -> AggregateResult | None`

读取最近一次结算的聚合结论（保留期内有效）

迟到的参与者 / 排查侧据此查看聚合是到齐、超时还是被取消；返回结论对象
的 ``parts`` 为副本，修改不影响保留结论。

- **correlation_id**: 聚合关联 ID

**返回值**: 聚合结论；不存在或已过保留期时返回 None

---


##### `counts() -> dict[str, Any]`

获取聚合状态统计（诊断用）

**返回值**: 含 inflight / buffered / retained / owners 计数的字典

**示例**:

```python
sdk.aggregation.counts()
{'inflight': 1, 'buffered': 0, 'retained': 3, 'owners': {'Chat': 1}}
```

---


##### `pending_for_trace(trace_id: str) -> list[dict[str, Any]]`

查询某条事件链路正在等待的聚合条目（explain_trace 诊断用）

- **trace_id**: 事件链路 ID

**返回值**: 条目摘要列表（correlation_id / missing / received / owner / session_key）

---

