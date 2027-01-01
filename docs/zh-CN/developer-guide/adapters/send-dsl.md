# SendDSL 详解

> [!TIP]
> **什么时候需要读这篇**：适配器开发路径内必读（发送 DSL）。不需要则跳过，不影响其它功能的使用。


SendDSL 让消息发送串成一条链完成：指定目标、@ / 回复、重试 / 超时 / 延迟、批量发送，一行链式调用搞定。本篇覆盖发送方法、修饰方法、发送规则与发送链路的内部机制。

## 基本调用方式

### 1. 指定类型和ID

```python
await adapter.Send.To("group", "123").Text("Hello")
```

### 2. 仅指定ID

```python
await adapter.Send.To("123").Text("Hello")
```

### 3. 指定发送账号

```python
await adapter.Send.Using("bot1").Text("Hello")
```

### 4. 组合使用

```python
await adapter.Send.Using("bot1").To("group", "123").Text("Hello")
```

## 方法链

```mermaid
flowchart LR
    A["Using / Account<br/>（选发送账号，可选）"] --> B["To<br/>（选目标类型与 ID）"]
    B --> C["修饰方法<br/>At / Reply / Expire / ForMember 等"]
    C --> D["发送方法<br/>Text / Image / Voice / Video / File / Location / Raw_ob12"]
    D --> E["返回 asyncio.Task"]
```

## 发送方法

所有发送方法返回 `asyncio.Task` 对象。

### 基本方法（基类内置）

以下标准方法已由 `SendDSL` 基类内置实现，适配器子类无需重复实现即可直接使用，且 IDE 能补全。文本 / 位置直接委托 `Raw_ob12`；媒体四方法经媒体中间层（见下节）。

| 方法名 | 说明 | 返回值 |
|--------|------|---------|
| `Text(text: str)` | 发送文本消息 | `asyncio.Task` |
| `Image(file: bytes \| str)` | 发送图片 | `asyncio.Task` |
| `Voice(file: bytes \| str)` | 发送语音（OneBot12 `audio` 段） | `asyncio.Task` |
| `Video(file: bytes \| str)` | 发送视频 | `asyncio.Task` |
| `File(file: bytes \| str, filename: str = None)` | 发送文件 | `asyncio.Task` |
| `Location(latitude: float, longitude: float, title: str = "", content: str = "")` | 发送位置消息（OneBot12 `location` 段） | `asyncio.Task` |

### 媒体源与文件映射边界

`Image` / `Voice` / `Video` / `File` 的 `file` 接受四种源：URL、本地路径、二进制、`ep:` 框架 file_id（`sdk.file` 或 `upload_file` 兜底签发）。

文件子系统只持有 **id 到具体资源的映射**（store / resolve），不参与发送编排：

1. 基类默认发 `data.file` 直传扩展段；`ep:` 源经 `sdk.file.resolve` 归一为本地资源后入段
2. `ep:` 解析失败返回 `10001` 失败响应、不发起发送；URL / 路径 / 二进制原样透传
3. 上传与平台媒体语义归适配器：要发 OB12 基线 `file_id` 资源段的适配器自行实现 `upload_file` 与转换器消费，或覆盖标准发送方法

业务代码不接触平台 file_id：平台 id 只在签发它的适配器域内有效，`ep:` id 只在框架域内有效。

适配器可覆盖单个标准方法以提供平台特定逻辑：

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs):
        # 必须实现
        ...

    # 可选：覆盖 Text 以提供平台特定逻辑
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 协议方法

| 方法名 | 说明 | 返回值 | 是否必须 |
|--------|------|---------|---------|
| `Raw_ob12(message)` | 发送 OneBot12 格式消息 | `asyncio.Task` | **必须实现** |

> **重要**：`Raw_ob12` 是适配器的核心方法，**必须实现**。它是反向转换（OneBot12 → 平台）的统一入口。未实现时基类会记录 error 日志并返回标准错误响应（`status: "failed"`, `retcode: 10002`）。标准方法（`Text`、`Image` 等）默认委托给 `Raw_ob12`。

### 平台特有方法

适配器可在 `Send` 子类中添加平台特有的发送方法（会被 `event.supports()` / `event.available_methods()` 识别）：

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs): ...

    # 平台特有方法
    def Sticker(self, sticker_id: str):
        return self.Raw_ob12([{"type": "sticker", "data": {"id": sticker_id}}])
```

## 修饰方法

修饰方法返回 `self` 以支持链式调用。

### At 方法

```python
# @单个用户
await adapter.Send.To("group", "123").At("456").Text("你好")

# @多个用户
await adapter.Send.To("group", "123").At("456").At("789").Text("你们好")
```

### AtAll 方法

```python
# @全体成员
await adapter.Send.To("group", "123").AtAll().Text("大家好")
```

### Reply 方法

```python
# 回复消息
await adapter.Send.To("group", "123").Reply("msg_id").Text("回复内容")
```

### 组合修饰

```python
await adapter.Send.To("group", "123").At("456").Reply("msg_id").Text("回复@的消息")
```

### 平台专有修饰方法

除了内置的 `At`/`AtAll`/`Reply`，适配器可以定义**平台专有的修饰方法**。这类方法**只需返回 `self`**，无需任何装饰器——框架会自动识别：

- 返回 `self`（SendDSL 实例）→ 修饰方法，不触发发送包装/生命周期事件，链式继续
- 返回 `Task`/`Awaitable` → 发送方法

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs): ...

    # 修饰方法：返回 self，不发送
    def Expire(self, seconds: int):
        self._expire = seconds
        return self

    def ForMember(self, user_id: str):
        self._member = user_id
        return self

    # 发送方法：返回 Task，依赖修饰方法设置的状态
    def Board(self, content: str, **kwargs):
        return self.Raw_ob12([{"type": "board", "data": {"text": content}}])
```

使用：

```python
# 修饰方法可连续链式叠加
await adapter.Send.To("group", "big").Expire(3600).ForMember("114").Board("看板内容")
```

## 在 Event 包装类中使用修饰方法

> [!NOTE]
> `reply(via=)` 与 `event.send_chain()` 本特性需要 ErisPulse **2.7.0+**。

`event.reply()` 默认只暴露 `at_sender`/`at_users`/`at_all`/`quote` 等内置修饰参数。要使用平台专有修饰方法，有两种方式：

### 方式一：reply() 的 via 参数

适合少量、已知的修饰方法：

```python
await event.reply("看板内容", method="Board",
                  via=[("Expire", 3600), ("ForMember", "114514")])
```

`via` 是一个列表，每个元素可为：

| 形式 | 等价链式调用 |
|------|-------------|
| `"Name"` | `.Name()` |
| `("Name", arg1, arg2)` | `.Name(arg1, arg2)` |
| `("Name", (arg1,), {kw: val})` | `.Name(arg1, kw=val)` |

### 方式二：event.send_chain()

适合**连续多个修饰方法**或**无内容参数的动作型方法**（如撤回、删除）。`send_chain()` 返回已配置好 `To`/`Using` 的发送链，可自由追加任意修饰方法和发送方法：

```python
# 平台专有修饰方法 + 看板发送
await event.send_chain().Expire(3600).Board("一小时后过期")

# 连续多个修饰方法
await (event.send_chain()
       .Expire(3600)
       .ForMember("114514")
       .Board("看板内容", content_type="markdown"))

# 内置修饰方法同样可用
await event.send_chain().At("123").Reply("msg_id").Text("hi")

# 无内容参数的动作型方法
await event.send_chain().DismissBoard()
```

> `send_chain()` 返回的是完整的 SendDSL 实例，因此**所有链式特性都可用**——不仅是修饰方法，还包括发送规则和批量构建：

```python
# 发送规则：重试 + 超时 + 成功回调
await (event.send_chain()
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("发送成功"))
       .Text("可靠发送"))

# 延迟发送 + 平台修饰 + 看板
await event.send_chain().Defer(5).Expire(3600).Board("延迟看板")

# 批量构建模式
results = await (event.send_chain()
                 .Build()
                 .Text("第一句").Image("pic.jpg").Text("第二句")
                 .send_all())
```

## 账户管理

### Using 方法

`Using()` 用于指定发送消息的账户。传入的标识符按以下优先级匹配到具体账户（解析由框架自动完成）：

1. **账户名** — 配置中的键名（如 `"default"`、`"bot1"`）
2. **`bot_id` 字段** — 账户配置中的 `bot_id` 字段（运行期由适配器回填，通常即机器人的 `self.user_id`）
3. **任意 str 字段** — 配置中其他字符串字段
4. **兜底** — 第一个启用的账户

```python
# 使用账户名
await adapter.Send.Using("account1").To("user", "123").Text("Hello")

# 使用 bot_id（通常即事件中的 self.user_id）
await adapter.Send.Using("bot_123").To("user", "123").Text("Hello")
```

> 处理事件的链路内未显式 `Using()` 时，框架自动绑定触发事件的账户（见[无感语法糖](#无感语法糖)）；定时器 / 启动任务等无事件上下文场景走默认账户。

### Account 方法

`Account` 方法与 `Using` 等价：

```python
await adapter.Send.Account("account1").To("user", "123").Text("Hello")
```

## 异步处理

### 不等待结果

```python
# 消息在后台发送
task = adapter.Send.To("user", "123").Text("Hello")

# 继续执行其他操作
# ...
```

### 等待结果

```python
# 直接 await 获取结果
result = await adapter.Send.To("user", "123").Text("Hello")
print(f"发送结果: {result}")

# 先保存 Task，稍后等待
task = adapter.Send.To("user", "123").Text("Hello")
# ... 其他操作 ...
result = await task
```

## 发送规则系统

SendDSL 内置了一套发送规则装饰器，通过链式方法附加规则，在最终发送时统一应用。规则覆盖常见的生产场景：超时控制、失败重试、成功回调、延迟发送、优先级丢弃、进度监控。

规则方法**返回 self**（与 At/AtAll/Reply 一样），必须放在发送方法（Text/Image 等）之前调用。规则会随 `To`/`Using`/`Account` 创建的新实例传播。

### 规则方法一览

| 方法 | 说明 |
|--------|------|
| `.Hook(callback)` | 发送成功后执行的回调（可多次调用，按顺序执行） |
| `.Retry(times=1)` | 失败自动重试 N 次（含首次共 N+1 次） |
| `.Timeout(seconds)` | 单次发送超时，超时取消当前尝试（可与 Retry 叠加） |
| `.Defer(seconds=1.0)` | 延迟发送（进程内定时，不持久化） |
| `.Priority(level, drop_if_busy=False)` | 设置优先级；积压时可丢弃 |
| `.OnProgress(callback)` | 各阶段进度回调（传入 `SendContext`） |
| `.OnError(callback)` | 最终失败时的错误回调（仅触发一次） |

### 发送成功后执行逻辑（Hook）

```python
# 同步回调
await (adapter.Send.To("user", "123")
       .Hook(lambda r: print(f"发送成功，消息ID: {r['message_id']}"))
       .Text("你好"))

# 异步回调
async def deduct_points(result):
    await db.update(user_id="123", points=-1)

await adapter.Send.To("user", "123").Hook(deduct_points).Text("扣积分")
```

Hook 仅在发送最终成功（含重试成功）时执行；失败、超时、取消不触发。

### 失败自动重试（Retry）

```python
# 首次失败后重试 2 次，共 3 次尝试
result = await adapter.Send.To("user", "123").Retry(2).Text("带重试")
```

重试触发条件：发送抛出异常、发送超时、发送返回 `status == "failed"` 的响应。

### 超时自动取消（Timeout）

```python
# 单次发送超过 10 秒则取消
await adapter.Send.To("user", "123").Timeout(10).Text("带超时")

# 超时 + 重试：每次尝试 10 秒，最多 3 次
await adapter.Send.To("user", "123").Timeout(10).Retry(2).Text("超时重试")
```

### 进度监控（OnProgress / OnError）

```python
def on_progress(ctx):
    print(f"阶段: {ctx.stage}, 尝试: {ctx.attempt + 1}/{ctx.max_attempts}, 耗时: {ctx.elapsed:.2f}s")
    if ctx.stage == "failed":
        print(f"  错误: {ctx.error!r}")

async def on_error(ctx):
    await notify_admin(f"发送给 {ctx.target_id} 失败: {ctx.error!r}")

await (adapter.Send.To("user", "123")
       .Retry(3).Timeout(10)
       .OnProgress(on_progress)
       .OnError(on_error)
       .Text("监控"))
```

`SendContext` 包含的字段：`task_id`、`platform`、`method`、`target_type`、`target_id`、`bot_id`、`stage`、`attempt`、`max_attempts`、`started_at`、`finished_at`、`elapsed`、`error`、`result`、`extra`。

`stage` 可能的值：`pending`、`sending`、`retrying`、`success`、`failed`、`timeout`、`cancelled`、`dropped`。

### 延迟发送（Defer）

```python
# 5 秒后发送
await adapter.Send.To("user", "123").Defer(5).Text("迟到消息")
```

> 注意：延迟为进程内定时，进程重启会丢失，不提供持久化。

### 优先级与积压丢弃（Priority）

```python
# 低优先级消息，队列积压时自动丢弃
result = await (adapter.Send.To("user", "123")
               .Priority(-1, drop_if_busy=True)
               .Text("可放弃的通知"))
# 若被丢弃，result["status"] == "failed"
```

`drop_if_busy` 启用后，当在途发送任务数超过阈值（默认 64）时直接放弃本次发送。可通过 `.PriorityThreshold(n)` 调整全局阈值。

### 规则组合与后台执行

```python
# 不阻塞主流程，规则照样生效
task = (adapter.Send.To("user", "123")
        .Hook(lambda r: print("发送成功！"))
        .Retry(3)
        .Timeout(10)
        .OnProgress(on_progress)
        .Text("你好"))

# 继续执行其他操作
await handle_next_action()
```

### 规则传播

规则随 `To`/`Using`/`Account` 创建的新实例传播，避免链式调用中规则丢失：

```python
# 规则在 To 之前设置，也会传播到 To 创建的实例
builder = adapter.Send.Retry(3).Timeout(10)
send = builder.To("user", "123")  # send 仍携带 Retry(3) 和 Timeout(10)
await send.Text("hi")
```

多个实例的规则相互独立（hooks 列表深拷贝）。

## 批量构建模式（Build）

除单发模式外，SendDSL 还支持批量构建模式：一条链路中写多个发送方法，最后统一执行。适用于“一口气发多条消息”的场景。批量中的每条消息都经与单发相同的标准出站链路（作用域出站判定、影子拦截、`message.sending` / `message.sent`、消息事务回执）。

### 进入构建模式

在发送方法之前调用 `.Build()`，返回 `SendBuilder`。此后发送方法（Text/Image 等）不再立即执行，而是累积为发送意图：

```python
results = await (adapter.Send.To("user", "123")
                 .Build()                    # 进入构建模式
                 .Text("第一句")
                 .Image("pic.jpg")
                 .Text("第二句")
                 .send_all())                 # 统一执行
# results = [Text结果, Image结果, Text结果]
```

`.send_all()` 返回 `asyncio.Task`，await 后得到结果列表（按意图顺序）。

### 并行与串行

默认**并行**执行（并发发送，总耗时约等于最慢的一条）。需要保证消息到达顺序时调用 `.Sequential()`：

```python
# 串行：按顺序依次发送
await (adapter.Send.To("group", "456")
       .Build()
       .Sequential()
       .Text("先发这个").Text("再发这个")
       .send_all())

# 并行（默认，可显式调用）
await (adapter.Send.To("group", "456")
       .Build()
       .Parallel()
       .Text("并发1").Text("并发2")
       .send_all())
```

`.Concurrency(n)` 限制并行时的在途条数（`<= 0` 不限），`.Interval(seconds)` 让任意两次发送的启动时间相差不少于该间隔——群发时按平台限流控制节奏：

```python
await (adapter.Send.ToMany()
       .To("group", "1").To("group", "2").To("group", "3")
       .Concurrency(2)             # 最多 2 条在途
       .Interval(0.5)              # 相邻两次发送至少间隔 0.5 秒
       .Text("公告")
       .send_all())
```

### 失败继续与重试

批量执行采用**失败继续**策略：某条失败不会中断其他条的发送。配合 `.Retry()` 时，失败的条目会自动重试（重试作用于单条，不是重试整批）：

```python
await (adapter.Send.To("user", "123")
       .Build()
       .Retry(2)                       # 每条各自重试 2 次
       .Text("可能失败的").Image("也可能失败的")
       .send_all())
```

`.FailFast()` 切换为**失败即停**：出现失败后不再发送剩余条目（在途的发送等待完成），跳过条数记于 `BatchContext.extra["skipped"]`。

### 整批规则与回调

规则统一作用于整批：

| 方法 | 说明 |
|--------|------|
| `.Timeout(seconds)` | 每条发送的单次超时 |
| `.Retry(times)` | 每条发送各自重试（失败继续） |
| `.Defer(seconds)` | 延迟整批发送 |
| `.Concurrency(n)` | 并行时同时在途的发送上限（`<= 0` 不限，仅并行模式生效） |
| `.Interval(seconds)` | 相邻两次发送的启动间隔（`<= 0` 不限，并行模式同样生效） |
| `.FailFast()` | 出现失败后不再发送剩余条目 |
| `.Hook(callback)` | 整批全部成功后触发，接收 `results` 列表 |
| `.OnError(callback)` | 批次存在失败时触发，接收 `BatchContext` |
| `.OnProgress(callback)` | 每条完成时触发，接收 `BatchContext` |

```python
def on_progress(ctx):
    print(f"进度: {ctx.completed}/{ctx.total}, 成功 {ctx.succeeded}, 失败 {ctx.failed}")

async def on_error(ctx):
    print(f"批次有 {ctx.failed} 条失败")

results = await (adapter.Send.To("user", "123")
               .Build()
               .Retry(2).Timeout(10)
               .OnProgress(on_progress)
               .OnError(on_error)
               .Hook(lambda rs: print("整批完成"))
               .Text("a").Text("b").Text("c")
               .send_all())
```

`BatchContext` 包含：`task_id`、`total`、`completed`、`succeeded`、`failed`、`stage`、`results`、`errors`、`elapsed`、`extra`、`plan`（每个发送目标的链式调用组合，见[一对多扇出](#一对多扇出tomany)）。

`stage` 可能的值：`pending`、`sending`、`success`（全部成功）、`partial`（部分成功）、`failed`（全部失败）。

### 修饰器与规则的继承

`.Build()` 之前的 At/AtAll/Reply 修饰器和规则会继承到整批，作用于每条消息：

```python
await (adapter.Send.To("group", "456")
       .At("789")                        # 继承：每条消息都 @789
       .Build()
       .Retry(2)                         # 继承 + 追加：每条各自重试
       .Text("@你的通知")
       .Image("公告图")
       .send_all())
```

进入 Build 后仍可追加修饰器（作用于整批）：

```python
await (adapter.Send.To("group", "456")
       .Build()
       .At("111").At("222")             # 追加 @，作用于整批
       .Text("@多人")
       .send_all())
```

### 一对多扇出（ToMany）

`Build` 是多条消息发往一个目标（多对一）；`ToMany` 是同一组消息发往多个发送目标（一对多）。`To` / `Using` 在 `ToMany()` 之外始终是单目标语义，一对多只经 `ToMany()` 表达，适配器接口不变。

进入 `ToMany()` 后，链式方法的含义变为**按维度收集取值**：带 `@fanout` 标记的链式方法（内置 `To` / `Using` / `Account`，以及适配器自定义维度）每调用一次就是该维度的一个取值，相同取值去重；`send_all()` 按所有维度的笛卡尔积逐条发送。

```python
await (adapter.Send.ToMany()
       .To("group", "123").To("group", "456")     # To 链：2 个目标
       .Using("bot1").Using("bot2")               # Using 链：2 个账号
       .AtAll()                                    # 共享修饰：作用于每一条
       .Concurrency(2).Interval(0.5)               # 节奏控制
       .Text("服务器将于 02:00 维护")
       .send_all())
# 2 目标 × 2 账号 × 1 消息 = 4 条
# results 按发送目标分组：第 t 个发送目标的第 i 条意图位于 results[t * 意图数 + i]
```

| 项 | 说明 |
|------|------|
| 维度 | 带 `@fanout` 标记的 SendDSL 链式方法；`Account` 与 `Using` 同链。其它链式方法（`At` / `AtAll` / `Reply` / 规则）不扇出，作用于每一条 |
| 链条规则 | 同方法 = 同一条链；按首次调用顺序存值，相同取值去重（`To("123")` 与 `To("user", "123")` 视为同一目标） |
| 计划顺序 | 维度按首次调用顺序相乘，先声明的变得最慢；消息意图在最内层 |
| 账号 | `Using` 链的取值 > 进入 `ToMany()` 前的 `Using` > 当前事件账户 |
| 分段 | `.Also()` 结束当前链段、开始新链段：段内相乘、段间取并集（相同发送目标去重），用于指定配对（见下） |
| 列表来源 | 每个维度 `X` 自动有 `XEach(iterable)` 按序列延长该维度（见下） |
| 未调用的维度 | 沿用进入 `ToMany()` 前的链上下文；一个维度都不调用时退化为单目标发送 |
| 结果与上下文 | `BatchContext.plan` 列出每个发送目标的组合（`{维度名: (位置参数, 关键字参数)}`） |
| 失败 | 默认失败继续；`.FailFast()` 出现失败后不再发送剩余目标 |
| 范围 | 一次构建只属于当前适配器；跨平台发送分别在各适配器上构建 |

**指定配对**：相乘表达的是「全部组合」；「g1 走 bot1、g2 走 bot2」这种指定配对用 `Also()` 分段——每一段内相乘，段与段之间取并集：

```python
await (adapter.Send.Using("bot9")                 # 共用链：进入 ToMany 前的部分对每个发送目标生效
       .ToMany()
       .To("g1").To("g2")                         # 链段 1：bot9 × 2 目标 = 2 条
       .Also()
       .To("g3").Using("b1").Using("b2")          # 链段 2：1 目标 × 2 账号 = 2 条
       .Also()
       .To("g4").Using("b3")                      # 链段 3：指定配对 = 1 条
       .Text("公告").send_all())                  # 共 5 条
```

**列表来源**（配置里读出的群号、待通知的事件等）用 `XEach`，不用循环拼链：

```python
await (adapter.Send.ToMany()
       .ToEach([("group", "123"), "456", {"target_type": "group", "target_id": "789"}])
       .UsingEach(cfg.broadcast_accounts)
       .Text("公告").send_all())

# 事件直接作目标：取各自的发送目标与出站账户（事件 / 带账号的条目作为整体，
# 不再与 To / Using 链的普通取值相乘）
await (event.send_chain().ToMany().ToEach(pending_events).Text("轮到你了").send_all())
```

`ToEach` 接受 `(类型, ID)` / `(类型, ID, 账号)` 元组、含 `target_type` / `target_id` / `account_id` 键的字典、单个 ID、事件；其它维度的 `XEach` 接受位置参数元组或单个值。目标或账号取值非法时在链式调用处抛出 `ValueError`。

**自定义维度**：适配器在自己的 Send 类上给链式方法加 `@fanout()` 即成为新维度，框架不理解其含义，只在每个发送目标上回放这次调用：

```python
from typing import Self
from ErisPulse.Core.Bases import SendDSL, fanout

class MySend(SendDSL):
    @fanout()                        # 适配器自定义维度：Region
    def Region(self, region: str) -> Self:
        self._region = region        # 状态挂在实例上，Raw_ob12 照常读取
        return self

    def Raw_ob12(self, message, **kwargs):
        ...                          # 按 self._region 选择区域端点

# 群发到 2 个目标 × 2 个区域
await adapter.Send.ToMany().ToEach([("group", "1"), ("group", "2")]).Region("cn").Region("us").Text("公告").send_all()
```

维度方法须返回 SendDSL 实例（`Self`）；带 `@fanout` 标记的方法不会被当作发送方法包装，也不出现在 `list_sends()` 中。别名方法传入同一维度名即归入同一条链（`@fanout("Using")`）。

### 后台执行

与单发一样，`.send_all()` 返回 Task，可不 await 让其在后台执行：

```python
task = (adapter.Send.To("user", "123")
        .Build()
        .Hook(lambda rs: print("批量发送完成"))
        .Text("a").Text("b")
        .send_all())

# 不阻塞主流程
await do_something_else()
```

## 命名规范

### PascalCase 命名

所有发送方法使用大驼峰命名法：

```python
# ✅ 正确
def Text(self, text: str):
    pass

def Image(self, file: bytes):
    pass

# ❌ 错误
def text(self, text: str):
    pass

def send_image(self, file: bytes):
    pass
```

### 平台特有方法

不推荐添加平台前缀方法：

```python
# ✅ 推荐
def Sticker(self, sticker_id: str):
    pass

# ❌ 不推荐
def TelegramSticker(self, sticker_id: str):
    pass
```

使用 `Raw` 方法替代：

```python
# ✅ 推荐
await adapter.Send.Raw_ob12([{"type": "sticker", ...}])

# ❌ 不推荐
def TelegramSticker(self, ...):
    pass
```

## 发送链路内部拆解

一次 `await adapter.Send.To("group", "123").Text("x")` 的背后，框架帮你完成了下面这一串事：

```mermaid
flowchart TD
    A["adapter.Send.To(...).Text(...)"] --> B["To/Using 链式方法<br/>每次返回不可变新实例（顺序无关）"]
    B --> C["__getattribute__ 拦截发送方法<br/>包一层规则包装器"]
    C --> D["调用原始方法（如 Text）<br/>内部委托 Raw_ob12"]
    D --> E["Raw_ob12 返回 asyncio.create_task(...)"]
    E --> F["写 [Send] 日志"]
    F --> G["emit message.sending（fire-and-forget）"]
    G --> H{"声明了发送规则？"}
    H -->|"否"| I["Task done_callback → emit message.sent"]
    H -->|"是"| J["apply_send_rules 包成外层 Task<br/>重试/超时/延迟/优先级"]
    J --> I
    I --> K["await 得到标准响应 dict"]
```

**每一步框架做了什么：**

| 阶段 | 框架做了什么 |
|------|-------------|
| 链式合并 | `To`/`Using`/`Account` 每次调用都**新建不可变实例**并继承已设字段，因此 `To(...).Using(...)` 与 `Using(...).To(...)` **等价**、顺序无关 |
| 方法包装 | 发送方法（`Text` 等）被 `__getattribute__` 拦截包一层；修饰方法（`To`/`Using`/`At`/`Retry` 等）**不包装**。嵌套的 `Raw_ob12` 调用靠 `_in_rule_wrap` 标记防重复包装 |
| Task 创建 | `Raw_ob12` 内部 `asyncio.create_task()` 才是 Task 真正的创建点；`Text()` 只是同步返回这个 Task，**不阻塞** |
| 发送日志 | 写 `[Send] platform/method -> target` 事件日志（`exclude_levels=["EVENT"]` 可屏蔽） |
| `message.sending` | 发送方法被调用时**立即**以 fire-and-forget 触发（仅当存在监听者，先 `has_handlers` 短路） |
| `message.sent` | 绑定在 Task 的 `done_callback` 上——**有规则时覆盖整个重试流程的最终结果**，无规则时即原始 Task 完成 |

### 账户解析回退链

`Using()` 显式指定（含 `reply()` 自动注入）或事件链自动绑定的账户标识，按以下顺序解析到具体账户：

1. 单账户适配器（无 `AccountConfigClass`）→ 直接返回
2. 账户名精确匹配 `account_id`
3. 各账户 `bot_id` 字段匹配
4. 各账户任意 `str` 字段值匹配（排除 `enabled`/`name`）
5. 兜底第一个启用的账户：未传 `account_id` 时直接采用（默认账户语义）；显式传入的 `account_id` 无法解析时记录 WARNING 后采用（WARNING 中的 `platform` / `account_id` / `account` 用于定位未归属到账户的事件来源）
6. 没有任何启用账户（含全部账户已禁用）→ 抛 `ValueError`：无账户可发送

> 你传的 `account_id` 来自：`Using()` 显式指定（含 `event.reply()` 自动注入的 `self.user_id` / `self.account_id` 代位）> **事件分发链兜底**（处理事件时未显式指定的发送，自动绑定触发事件的账户）> 不指定（默认账户语义，定时器 / 启动任务等无事件上下文场景）。

### 无感语法糖

> 「事件链内免 `Using()`」「代位账户名路由」需要 ErisPulse **2.12+**。

| 语法糖 | 触发条件 | 效果 |
|--------|----------|------|
| 事件链内免 `Using()` | 处理事件的链路内调用 `Send` / `Api` / `Request` | 自动绑定触发事件的账户（分发入口注入调用上下文；`send_context` / `api_context` / `request_context` 同口径） |
| `reply()` 自动引用 | `quote=True` | 自动取事件 `message_id` 构造 `Reply` 段 |
| `reply()` 自动账户绑定 | reply 链路 | 自动 `Using(self.account_id or self.user_id)`——代位账户名直接可路由 |
| 代位账户名路由 | 动态账户未获取 user_id | 事件 `self.account_id` = 账户名 → 账户名匹配解析回正确账户 |
| 默认账户兜底 | 无事件上下文（定时器 / 启动任务） | 第一个启用账户（既有语义不变） |

### 发送规则引擎（重试/超时/延迟）

规则在 `Raw_ob12` 返回 Task **之后**包装成新的外层 Task，不影响主流程。关键事实：

| 规则 | 说明 |
|------|------|
| `Retry(n)` | 总尝试 `n+1` 次；**失败后立即重发，无指数退避** |
| `Timeout(s)` | 单次发送超时取消（`asyncio.wait_for`），未耗尽则重试 |
| `Defer(s)` | 发送前延迟 sleep |
| `Priority(level, drop_if_busy)` | 积压超阈值时直接返回 `{status:"failed", retcode:10002, message:"dropped_low_priority"}` |
| `Hook(fn)` | 仅最终成功时按序执行 |
| `on_progress` / `on_error` | 各阶段 / 最终失败回调 |

> **注意**：重试是「立即重发」，没有退避间隔；若平台限流需要退避，请在 `on_error` 回调里自行 sleep 后再手动重发。规则的成功判定以返回 dict 的 `status == "ok"` 为准（`retcode == 0`）。

> 标准响应格式与 `retcode` 完整语义见 [API 响应规范](../../standards/api-response.md)。

## 返回值

### Task 对象

所有发送方法返回 `asyncio.Task`。适配器只需实现 `Raw_ob12`，标准方法（Text/Image 等）默认委托给它：

```python
import asyncio

def Raw_ob12(self, message, **kwargs):
    async def _do_send():
        segments = self._apply_modifiers(message)
        return await self._adapter.call_api(
            endpoint="/send_message",
            message=segments,
            **self.send_context,
            **kwargs,
        )
    return asyncio.create_task(_do_send())

# Text/Image/Voice/Video/File/Location 已从基类继承，自动委托给 Raw_ob12
# 如需覆盖标准方法，返回 asyncio.Task 即可：
# def Text(self, text: str):
#     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 标准化响应

`call_api` 应返回标准化响应。推荐使用 `make_response()` / `make_error()` 方法：

```python
async def call_api(self, endpoint: str, **params):
    try:
        # _do_api_call 为适配器自行实现的平台请求（示例占位）
        result = await self._do_api_call(endpoint, **params)
        return self.make_response(
            data=result.get("data"),
            message_id=result.get("message_id", ""),
            raw=result,
        )
    except Exception as e:
        return self.make_error(message=str(e))
```

也支持手动构造（旧版方式仍然兼容）：

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok" or "failed",
        "retcode": 0 or error_code,
        "data": {...},
        "message_id": "msg_id" or "",
        "message": "",
        "{platform}_raw": raw_response
    }
```

## 完整示例

### 基本使用

```python
from ErisPulse.Core import adapter

my_adapter = adapter.get("myplatform")

# 发送文本
await my_adapter.Send.To("user", "123").Text("Hello World!")

# 发送图片
await my_adapter.Send.To("group", "456").Image("https://example.com/image.jpg")

# 发送文件
with open("document.pdf", "rb") as f:
    await my_adapter.Send.To("user", "123").File(f.read())
```

### 链式调用

```python
# @用户 + 回复
await my_adapter.Send.To("group", "456").At("789").Reply("msg123").Text("回复@的消息")

# @全体 + 多个修饰
await my_adapter.Send.Using("bot1").To("group", "456").AtAll().Text("公告消息")
```

### 原始消息与消息构建

`Raw_ob12` 是反向转换的核心入口（接收 OB12 消息段 → 平台 API 调用），`MessageBuilder` 是配合其使用的链式消息段构建工具。

> 完整的 `Raw_ob12` 实现规范、`MessageBuilder` 用法及代码示例请参阅：
> - [发送方法规范 §6 反向转换规范](../../standards/send-method-spec.md#6-反向转换规范onebot12--平台)
> - [发送方法规范 §11 消息构建器](../../standards/send-method-spec.md#11-消息构建器-messagebuilder)

## 相关文档

### 继续适配器开发路径

- [适配器开发入门](getting-started.md) - 创建适配器
- [适配器核心概念](core-concepts.md) - 了解适配器架构
- [适配器最佳实践](best-practices.md) - 开发高质量适配器

### 遵循正式规范

- [发送方法规范](../../standards/send-method-spec.md) - 发送方法完整规范（`Raw_ob12` 实现与 `MessageBuilder`）