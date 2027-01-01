# `ErisPulse.Core.Bases.send_builder` 模块

---

## 模块概述


SendDSL 批量构建系统

提供 :class:`SendBuilder`（``Build()``，多对一：多条消息发往一个目标）与
:class:`ManyBuilder`（``ToMany()``，一对多：同一组消息发往多个发送目标）；
:class:`~ErisPulse.Core.Bases.api_dsl.ApiManyBuilder`（``Api.ToMany()``，多账号 × 多参数批量调用）
复用本模块的执行选项与执行引擎。
每条发送各自应用 Timeout/Retry（失败继续、重试失败的），整批层面统一
Hook/OnError/OnProgress；每条发送都经 SendDSL 的标准出站链路发出（作用域出站判定、
影子拦截、message.sending / message.sent、消息事务回执、收件箱记录）。

一对多模式下，带 :func:`fanout` 标记的链式方法每调用一次就是该维度的一个取值
（相同取值去重），最后按所有维度的笛卡尔积逐条发送。

多对一：``adapter.Send.To("user", "123").Build().Text("...").Image("...")``
一对多：``adapter.Send.ToMany().To("group", "1").To("group", "2").Using("bot1").Using("bot2").Text("公告")``
执行：``await builder.send_all()``（默认并行，``.Sequential()`` 切换串行）

> **提示**
> 1. Build() / ToMany() 之前的 At/AtAll/Reply/规则会继承到整批
> 2. 默认并行执行，需要保证消息顺序时调用 .Sequential()；.Concurrency(n) 限制并发数，.Interval(秒) 限制发送间隔
> 3. 失败的条目会自动重试（沿用 Retry 规则），其他条目继续发送；.FailFast() 在出现失败后不再发送剩余条目
> 4. 一对多的结果按发送目标分组：第 t 个发送目标的第 i 条意图位于 results[t * 意图数 + i]
> 5. 每个扇出维度 X 都自动有 XEach(iterable) 按序列延长该维度；ToEach 接受事件（取其发送目标与出站账户）

---

## 函数列表


### `fanout(name: str | None = None) -> Callable`

将 SendDSL 链式方法标记为一对多扇出维度

被标记的方法在 :meth:`SendDSL.ToMany` 模式下每调用一次就是该维度的一个取值，
按所有维度的笛卡尔积逐条发送；方法须返回 ``Self``。``To`` / ``Using`` /
``Account`` 已内置标记，适配器自定义的链式方法加上本装饰器即成为新维度。

- **name**: 所属维度名；None 时取方法名。别名方法传入同一维度名即归入同一条链

    （``Account`` 与 ``Using`` 同链）
**返回值**: 原方法（附加标记）

**示例**:

```python
class MySend(SendDSL):
    @fanout()
    def Region(self, region: str) -> Self:
        self._region = region
        return self
await adapter.Send.ToMany().Region("cn").Region("us").Text("公告").send_all()
```

---


### `_fanout_dimension_of(method: Any) -> str | None`

**内部方法** 返回链式方法所属的扇出维度名；未标记时为 None

---


## 类列表


### `class BatchContext`

批量发送的实时执行上下文

在批量执行过程中持续更新，并传递给 OnProgress / OnError 回调。

:ivar task_id: 批次唯一标识
:ivar total: 批次总条数
:ivar completed: 已完成条数（成功 + 失败，不含 FailFast 跳过的）
:ivar succeeded: 成功条数
:ivar failed: 失败条数
:ivar stage: 批次阶段：
    ``"pending"``（待执行）、``"sending"``（执行中）、
    ``"success"``（全部成功）、``"partial"``（部分成功）、
    ``"failed"``（全部失败）
:ivar results: 每条结果（按发送目标分组、组内按意图顺序），失败的为 None
:ivar errors: 每条错误（顺序与 results 一致），成功的为 None
:ivar started_at: 开始时间戳
:ivar finished_at: 结束时间戳，未结束时为 None
:ivar extra: 预留扩展字段（FailFast 跳过条目数记于 ``skipped``）
:ivar plan: 每个发送目标对应的链式调用组合（``{维度名: (位置参数, 关键字参数)}``），
    第 t 个发送目标的第 i 条意图对应 ``results[t * 意图数 + i]``；
    多对一模式下为进入 Build 前的目标与账号


#### 方法列表


##### `elapsed -> float`（property）

已耗时（秒）

---


##### `to_dict() -> dict[str, Any]`

转为可序列化字典（用于日志/上报）

---


### `class _Segment`

**内部方法** 一段链：各维度的取值（段内相乘）


#### 方法列表


##### `add(dimension: str, call: _Call) -> None`

**内部方法** 取值去重后追加到维度链（保留首次出现顺序）

---


##### `active -> bool`（property）

**内部方法** 是否记录了任一取值

---


##### `combos() -> list[dict[str, _Call]]`

**内部方法** 段内各维度取值的笛卡尔积（维度按首次出现顺序）；无取值时为单个空组合

---


### `class _BatchOptions`

**内部方法** 批量执行选项与整批回调（SendBuilder / ManyBuilder / ApiManyBuilder 共用）


#### 方法列表


##### `Sequential() -> Self`

切换为串行执行（按发送目标、意图顺序依次执行）

保证到达顺序，但总耗时为各条耗时之和。

**返回值**: 构建器实例自身

---


##### `Parallel() -> Self`

切换为并行执行（默认）

并发执行所有条目，总耗时约等于最慢的一条。不保证到达顺序。

**返回值**: 构建器实例自身

---


##### `Concurrency(limit: int) -> Self`

限制并行执行时的并发数

仅对并行模式生效；串行模式恒为 1。

- **limit**: 同时在途的调用上限（<= 0 表示不限）

---


##### `Interval(seconds: float) -> Self`

设置相邻两次调用的启动间隔

任意两次调用的启动时间相差不少于该间隔（并行模式下同样生效）。

- **seconds**: 间隔秒数（<= 0 表示不限）

---


##### `FailFast() -> Self`

出现失败后不再执行剩余条目

在途的调用等待完成，未执行条目的结果为 None，跳过条数记于
``BatchContext.extra["skipped"]``。

---


##### `Retry(times: int = 1) -> Self`

设置每条调用的失败重试次数（作用于每条，非整批重试）

- **times**: 重试次数（不含首次），默认 1

---


##### `Timeout(seconds: float) -> Self`

设置每条调用的单次超时时间

- **seconds**: 超时秒数

---


##### `Defer(seconds: float = 1.0) -> Self`

延迟执行整批

- **seconds**: 延迟秒数

---


##### `Hook(callback: Callable) -> Self`

附加整批成功后的回调

仅当批次全部成功时触发一次，回调签名为 ``callback(results: list)``。

- **callback**: 回调函数（同步或协程），接收结果列表

---


##### `OnError(callback: Callable) -> Self`

设置批次失败回调

批次存在任意失败条目时触发一次，回调签名为 ``callback(ctx: BatchContext)``。

- **callback**: 回调函数（同步或协程）

---


##### `OnProgress(callback: Callable) -> Self`

设置批次进度回调

每条完成时触发，回调签名为 ``callback(ctx: BatchContext)``。

- **callback**: 回调函数（同步或协程）

---


##### `start() -> asyncio.Task`

执行整批

**返回值**: ``asyncio.Task``，await 后返回每条结果的列表

---


##### `_item_rules() -> dict[str, Any]`

**内部方法** 每条调用的规则：只带重试 / 超时；整批回调不随单条触发

---


### `class _BatchDriver`

**内部方法** 批量执行引擎：按选项调度各条执行并维护 BatchContext


### `class _BatchBase(_BatchOptions)`

**内部方法** 批量构建器公共部分：修饰器、执行引擎对接


#### 方法列表


##### `__init__(send_dsl: 'SendDSL')`

从 SendDSL 实例构建批量发送器

- **send_dsl**: 进入 Build / ToMany 前的 SendDSL 实例（继承其修饰器与规则）

---


##### `At(user_id: str) -> Self`

@指定用户（作用于整批所有消息）

- **user_id**: 要@的用户ID

**返回值**: 构建器实例自身

---


##### `AtAll() -> Self`

@全体成员（作用于整批所有消息）

---


##### `Reply(message_id: str) -> Self`

回复指定消息（作用于整批所有消息）

- **message_id**: 要回复的消息ID

---


##### `send_all() -> asyncio.Task`

执行整批发送

根据执行模式（默认并行 / .Sequential() 串行）发送所有意图，
失败的条目自动重试（沿用 Retry 规则），其他条目继续发送。

**返回值**: ``asyncio.Task``，await 后返回每条结果的列表（第 t 个发送目标的

    第 i 条意图位于 ``t * 意图数 + i``）

---


##### `_build_plan() -> list`

**内部方法** 本批的发送目标列表，每项为 ``{维度名: (位置参数, 关键字参数)}``

---


##### `_make_send_instance(job: dict) -> 'SendDSL'`

**内部方法** 创建某个发送目标对应的 SendDSL 实例（每条发送独立实例）

---


##### `_send_cls() -> type`

**内部方法**
适配器的 Send 类

优先使用适配器实例上的 Send（支持实例级覆盖），回退到类属性。

---


##### `_apply_shared(inst: 'SendDSL') -> 'SendDSL'`

**内部方法** 应用作用于整批的修饰器

---


##### `_resolve_method(send_inst: 'SendDSL', method_name: str) -> Callable | None`（staticmethod）

**内部方法**
在 SendDSL 实例上解析发送方法（大小写不敏感）

解析结果为经标准出站链路包装的方法。

**返回值**: 可调用的发送方法；下划线开头或未实现时为 None

---


##### `async _await_send(result: Any) -> Any`（staticmethod）

**内部方法** 等待调用方法的返回值（Task / 协程 / 同步值）

---


### `class SendBuilder(_BatchBase)`

批量发送构建器（多对一）

通过 :meth:`SendDSL.Build` 进入。在此模式下，发送方法（Text/Image 等）不再立即
执行，而是累积为发送意图，最后通过 :meth:`send_all` 统一执行：多条消息发往
进入前的同一个目标。

规则统一作用于整批：
- ``Timeout`` / ``Retry``：应用到每条发送（失败继续，重试失败的）
- ``Hook``：整批全部成功后触发一次，接收 ``results`` 列表
- ``OnError``：批次存在失败时触发一次，接收 :class:`BatchContext`
- ``OnProgress``：每条完成时触发，接收 :class:`BatchContext`

**示例**:

```python
results = await (adapter.Send.To("user", "123")
                 .Build()
                 .Text("第一句")
                 .Image("pic.jpg")
                 .Retry(2)
                 .send_all())
# results = [Text结果, Image结果]
```


#### 方法列表


##### `__getattr__(name: str)`

捕获发送方法为意图

任何非下划线、非已定义方法的属性访问，都会被视为发送方法，
返回一个函数；调用后把 (方法名, 参数) 存入意图队列，返回 self 以继续链式。

---


### `class ManyBuilder(_BatchBase)`

一对多扇出构建器

通过 :meth:`SendDSL.ToMany` 进入。带 :func:`fanout` 标记的链式方法（``To`` /
``Using`` / ``Account`` 与适配器自定义维度）每调用一次就是该维度的一个取值，
相同取值去重；``send_all`` 按所有维度的笛卡尔积逐条发送，每个发送目标各发送
全部意图。``Also()`` 分隔链段：段内相乘、段间取并集，用于表达指定配对而非全部
组合。``At`` / ``AtAll`` / ``Reply`` 与规则作用于全部发送目标。

每个维度 ``X`` 自动有 ``XEach(iterable)``：按序列顺序延长该维度。

**示例**:

```python
await (adapter.Send.ToMany()
        .To("group", "1").To("group", "2")     # To 链：2 个目标
        .Using("bot1").Using("bot2")           # Using 链：2 个账号
        .AtAll()
        .Text("公告").Image("pic.jpg")         # 2 消息
        .send_all())
# 2 目标 × 2 账号 × 2 消息 = 8 条
# 指定配对：g1 走 bot1、g2 走 bot2
await (adapter.Send.ToMany()
        .To("g1").Using("bot1").Also().To("g2").Using("bot2")
        .Text("公告").send_all())
```


#### 方法列表


##### `Also() -> Self`

结束当前链段、开始新链段

段内各维度取值相乘；段与段之间取并集（相同发送目标去重）。用于表达指定
配对（目标 ↔ 账号、自定义维度间的组合）而非全部组合。

**示例**:

```python
await (adapter.Send.ToMany()
        .To("g1").Using("bot1")     # 链段 1
        .Also()
        .To("g2").Using("bot2")     # 链段 2
        .Text("公告").send_all())
```

---


##### `__getattr__(name: str)`

按定义分类捕获链式调用

- ``XEach``（X 为已标记的扇出维度）：按序列延长维度 X，返回 self
- 带 :func:`fanout` 标记的方法：记为该维度的一个取值，返回 self
- 其它：视为发送意图（与 :class:`SendBuilder` 一致）

---


##### `_dimension_of(send_cls: type, name: str) -> str | None`（staticmethod）

**内部方法** Send 类上该方法所属的扇出维度名；未标记时为 None

---


##### `_append_value(dimension: str, args: tuple, kwargs: dict) -> None`

**内部方法** 记录当前链段的一个维度取值；``To`` / ``Using`` 按其调用规则归一后去重

---


##### `_register_dim(dimension: str) -> None`

**内部方法** 登记维度的全局首次出现顺序

---


##### `_add_group(group: dict[str, _Call]) -> None`

**内部方法** 记录一个已闭合的链段（事件 / 带账号条目：若干维度取值成对绑定）

---


##### `_append_item(dimension: str, item: Any) -> None`

**内部方法** ``XEach`` 的单个条目

``ToEach`` 接受 ``(类型, ID)`` / ``(类型, ID, 账号)`` 元组、含 target_type /
target_id / account_id 键的字典、单个 ID、事件（取其发送目标与出站账户）；
带账号的条目与事件绑定 ``To`` 与 ``Using`` 两个维度。其它维度的条目为
位置参数元组或单个值。

---


##### `_is_event(item: Any) -> bool`（staticmethod）

**内部方法** 条目是否为事件（含 ``get`` 且未直接给出目标字段）

---


##### `_normalize_to(args: tuple, kwargs: dict) -> _Call`（staticmethod）

**内部方法** ``To`` 取值归一：类型推断与转换规则同 ``SendDSL.To``，ID 转字符串

---


##### `_normalize_using(args: tuple, kwargs: dict) -> _Call`（staticmethod）

**内部方法** ``Using`` 取值归一：账号转字符串

---


##### `_build_plan() -> list`

**内部方法**
本批的发送目标列表

每个链段内各维度取值做笛卡尔积（维度按段内首次调用顺序，先声明的变得最慢）；
链段按闭合顺序排列，当前链段在最后；段与段之间取并集，相同发送目标去重。

---


##### `_make_send_instance(job: dict) -> 'SendDSL'`

**内部方法**
创建某个发送目标对应的 SendDSL 实例

``To`` / ``Using`` 取值直接落为实例的目标与账号；其余维度按全局首次调用顺序
在该实例上依次回放对应的链式方法（须返回 SendDSL 实例）；最后应用整批修饰器。

---

