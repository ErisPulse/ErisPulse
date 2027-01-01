# ErisPulse API 动作标准

> [!TIP]
> **什么时候需要读这篇**：当你在适配器中实现 Api DSL 标准动作（get_user_info / delete_message 等），或在模块中跨平台调用这些标准动作、需要确认参数与 data 字段时对照本文。不需要则跳过。

本文档定义 ErisPulse 适配器中 **OneBot12 标准 API 动作**的统一接口规范，使模块开发者可以面向标准接口编程，由适配器负责映射到平台原生 API。

> **覆盖范围**：OneBot12 标准动作中，`ApiDSL` 提供用户 / 群组 / 频道（Guild）/
> 消息管理 / 元（Meta）常规接口的强类型方法（`send_message` 由
> `SendDSL.Raw_ob12` 承担）。文件资源动作（upload_file / get_file）框架默认可用，见 §3.5。
> 平台扩展动作经 `Api.call("prefix.action", ...)` 调用。
> 规范中的 31 个动作均有 SDK 调用入口：用户 3、群组 6、频道 12、消息 2、文件 4、元动作 4；
> 两个分片动作按阶段拆成 Python 方法。入口存在不代表具体适配器支持，必须核对实际实现与 `get_supported_actions`。

## 1. 设计背景

ErisPulse 以 OneBot12 为消息、事件和动作的协议基线，并提供框架便利接口与扩展；各适配器的实际覆盖需要分别验证，不能由 SDK 存在方法推断为全面兼容。

`ApiDSL` 通过提供强类型的标准动作方法，解决这一问题：

```
模块代码（跨平台统一）             适配器实现（平台特定）
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  适配器 call_api / 覆盖
adapter.Api.get_group_list()      →  适配器 call_api / 覆盖
adapter.Api.delete_message("id")  →  适配器 call_api / 覆盖
```

## 2. 三层 DSL 并行结构

ErisPulse 适配器有三个并行的 DSL 内部类，各司其职：

```
BaseAdapter
├── Send(SendDSL)       ← 消息发送（Text/Image/Raw_ob12）
├── Request(RequestDSL)  ← 请求操作（accept/reject）
└── Api(ApiDSL)          ← 标准 API 动作（用户/群组/频道/消息管理/文件/元）★
```

| DSL | 职责 | 方法风格 | 返回值 |
|-----|------|---------|--------|
| `Send` | 发送消息 | 链式 + `asyncio.Task` | 标准响应 |
| `Request` | 处理请求事件 | `asyncio.Task` | 标准响应 |
| `Api` | 查询/管理操作 | `async` 方法 | 标准响应 |

## 3. 标准动作列表

### 3.1 用户相关

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | 无 | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | 无 | `list[get_user_info 响应]` |

### 3.2 群组相关

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | 无 | `list[get_group_info 响应]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info 响应]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | 无 |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | 无 |

### 3.3 消息管理

| 方法 | OB12 动作 | 参数 | 说明 |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | 撤回/删除消息 |

> **发送消息**（`send_message`）由 `SendDSL` 的 `Raw_ob12` 处理，不在 `ApiDSL` 中重复。

### 3.4 频道（Guild）相关

OneBot12 频道体系分两级：**频道（guild）** 与 **子频道（channel）**。

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `get_guild_info(guild_id)` | `get_guild_info` | `guild_id: str` | `guild_id`, `guild_name` |
| `get_guild_list()` | `get_guild_list` | 无 | `list[get_guild_info 响应]` |
| `set_guild_name(guild_id, guild_name)` | `set_guild_name` | `guild_id: str`, `guild_name: str` | 无 |
| `get_guild_member_info(guild_id, user_id)` | `get_guild_member_info` | `guild_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_guild_member_list(guild_id)` | `get_guild_member_list` | `guild_id: str` | `list[get_guild_member_info 响应]` |
| `leave_guild(guild_id)` | `leave_guild` | `guild_id: str` | 无 |
| `get_channel_info(guild_id, channel_id)` | `get_channel_info` | `guild_id: str`, `channel_id: str` | `channel_id`, `channel_name` |
| `get_channel_list(guild_id, *, joined_only)` | `get_channel_list` | `guild_id: str`, `joined_only: bool=false` | `list[get_channel_info 响应]` |
| `set_channel_name(guild_id, channel_id, channel_name)` | `set_channel_name` | `guild_id`, `channel_id`, `channel_name` | 无 |
| `get_channel_member_info(guild_id, channel_id, user_id)` | `get_channel_member_info` | `guild_id`, `channel_id`, `user_id` | `user_id`, `user_name`, `user_displayname` |
| `get_channel_member_list(guild_id, channel_id)` | `get_channel_member_list` | `guild_id`, `channel_id` | `list[get_channel_member_info 响应]` |
| `leave_channel(guild_id, channel_id)` | `leave_channel` | `guild_id`, `channel_id` | 无 |

> 频道体系与群组（group）彼此独立：Discord / QQ 频道 / Kook 等平台实现频道接口，
> 传统 QQ / 微信实现群组接口，两者可同时存在或仅其一。

### 3.5 文件资源操作

> [!TIP]
> **框架默认可用**：`upload_file` / `get_file` 先透传适配器；适配器返回 `10002 Unsupported Action` 时由框架默认文件后端（`sdk.file`，内置 local 后端）兜底，零配置收 / 取闭环，无需能力声明标记。
> 适配器原生实现返回成功时照旧透传，行为不变。
> 框架签发的 `file_id` 形如 `ep:<sha256>`（内容寻址，同内容同 id）；`ep:` 前缀的 id 无论当前适配器是谁都由框架解析。平台原生 id 不带前缀，必须交给产生该引用的适配器解析，不能仅凭消息段里存在这个字段，就认定当前适配器可以下载或跨账户复用该资源。
> 适配器对非 `ep:` id 不支持时返回 `10002 Unsupported Action`（框架不兜底平台 id）；动作已实现但不支持所请求的获取方式时，按规范返回 `10004 Unsupported Param`，不要返回不可访问的 URL 或路径（框架 local 后端支持 `path` / `data`，不产出 URL）。
> 配置节 `[ErisPulse.file]`：`enabled`（默认 true，false 时回到适配器透传）/ `dir` / `quota_mb` / `max_file_mb`（默认 64.0，单文件大小上限 MB，0 = 不限，超限拒绝存储）/ `ttl_hours` / `cleanup_interval`（默认 3600 秒，0 = 关闭周期清理）/ `inbound_pin`（默认 false，true 时事件构造即后台预取入站媒体段并存入框架文件后端、签发 `ep:` file_id）。
>
> `SendDSL.File(file, filename)` 仍是 URL / 路径 / 字节的直传便利入口（见[发送方法规范](send-method-spec.md)），不等同于 `upload_file` 已完成资源登记。

整包传输（小文件）：

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256`（框架默认后端）, `url`/`path`/`data` |

`get_file` 的 `type` 缺省时按来源对齐：框架 `ep:` id 默认 `data`，平台原生 id 默认 `url`；显式 `type="url"` 解析 `ep:` 仍返回 `10004`。

`upload_file` 的 `type` 参数：
- `"url"`：通过 URL 上传（需提供 `url`）
- `"path"`：通过本地路径上传（需提供 `path`）
- `"data"`：通过二进制数据上传（需提供 `data`）

#### 3.5.1 分片传输（大文件）

OneBot12 的 `upload_file_fragmented` / `get_file_fragmented` 按 `stage` 区分阶段。
`ApiDSL` 将同一动作的三/两阶段拆分为独立方法（`offset` 为字节偏移，`data` 在 JSON 中为 Base64）；
适配器需要实际实现或委托支持这些动作的后端，不能因 SDK 有阶段方法就声明已经支持：

**分片上传三步**：`prepare` → `transfer`（循环逐片）→ `finish`

| 方法 | 对应 stage | 参数 | data 返回 |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id`（传输期用） |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | 无 |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str`（整文件校验） | `file_id` |

```python
total = os.path.getsize(path)
r = await adapter.Api.upload_file_fragmented_prepare(os.path.basename(path), total)
fid = r["data"]["file_id"]
offset = 0
with open(path, "rb") as f:
    while chunk := f.read(65536):
        await adapter.Api.upload_file_fragmented_transfer(fid, offset, chunk)
        offset += len(chunk)
sha256 = hashlib.sha256(open(path, "rb").read()).hexdigest()
await adapter.Api.upload_file_fragmented_finish(fid, sha256)
```

**分片下载两步**：`prepare` → `transfer`（循环取片）

| 方法 | 对应 stage | 参数 | data 返回 |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data`（本次分片字节） |

#### 3.5.2 平台资源动作与消息附件的边界

两个层不混用：

- **平台资源动作**（`upload_file` / `get_file` / 分片）只在平台有资源登记表时成立：QQBot `file_info`、Kook 资源 url、微信公众号 / 企业微信 `media_id`、Matrix `mxc://`、Yunhu `fileKey`。无登记表平台（Discord、Email、Minecraft、Terminal、Sandbox、Webhook）返回 `10002` 属语义正确，不是能力缺失。
- **消息附件**（媒体段）每个平台都有，形态各异：URL、multipart、`media_id`、`mxc://`、`file_path`、MIME base64、`base64://`。这一层由框架内部 file 模型统一：
  - 入站：`event.get_files()` / `event.get_file()` 把任一形态解析为 bytes 并经 `sdk.file.store` 铸 `ep:`（内容寻址去重，配额 / TTL / `max_file_mb` 治理）；`source_file_id` 保留平台原值。段内 URL 仅作 source 元数据——URL 会过期、需鉴权头或不可外链，不作主存储。
  - 平台 id 解析失败但段内带 http(s) URL 时，回退下载该 URL（Discord 等 CDN 直链场景）。
  - 出站：业务给 `ep:` / url / path / bytes，适配器转换器映射平台形态；无登记表平台直接内嵌 bytes（如 Email MIME 附件）。
- 无文件模型平台的附件不经过 upload / get-id 流程，仍完整收发；`10002` 不代表附件能力缺失。

### 3.6 元（Meta）动作

元动作不针对具体账号，无需 `Using()` 指定 Bot。

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | 事件对象数组（不含元事件） |
| `get_supported_actions()` | `get_supported_actions` | 无 | `list[str]` 支持的动作名 |
| `get_status()` | `get_status` | 无 | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | 无 | `impl`, `version`, `onebot_version` |

### 3.7 通用扩展动作

| 方法 | 说明 |
|------|------|
| `call(action, **params)` | 平台扩展动作的逃生舱，遵循 OB12 扩展命名规则 `{prefix}.{action}` |

## 4. 使用方式

### 4.1 基本调用

```python
from ErisPulse import adapter

# 获取用户信息（跨平台统一）
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"用户名: {user_name}")

# 获取群列表
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# 撤回消息
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 指定 Bot 账号（多账户模式）

```python
# 使用指定 Bot 账号执行操作
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 平台扩展动作

```python
# 调用平台特有的扩展动作（建议使用 {prefix}.{action} 命名）
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 在事件处理器中使用

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # 获取发送者详细信息
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"你好，{user_name}！")
```

### 4.5 批量扇出（ToMany）

多账号 / 多参数批量调用用 `ToMany()`：`Using` 每调用一次是一个执行账号；动作调用中**取值为列表 / 元组的关键字参数**展开为多个取值，与账号维度做笛卡尔积逐条调用（参数组合在外、账号在最内层）。每次调用都经标准 `_api_call` 链路（作用域判定、影子拦截、指标、`api.call`）。

```python
results = await (adapter.myplatform.Api.ToMany()
                 .Using("bot1").Using("bot2")                  # 账号维度
                 .Concurrency(4)                               # 并发上限（Interval / FailFast / Sequential 同 SendDSL 构建器）
                 .get_user_info(user_id=["1", "2", "3"])      # 2 账号 × 3 用户 = 6 次
                 .get_group_list())                            # 2 账号 = 2 次
# results：按动作调用顺序排列的标准响应列表，异常的调用为 None
```

| 项 | 说明 |
|------|------|
| 列表值参数 | 关键字参数取值为 `list` / `tuple` 时展开；位置参数与字符串不展开 |
| 按字面传递 | 列表值本身是参数时用 `literal([...])` 标记：`.call("set_names", names=literal(["a", "b"]))` |
| 扩展动作 | `.call("prefix.action", **params)` 同样被捕获，列表值参数同样展开 |
| 账号缺省 | 未调用 `Using` 时沿用进入 `ToMany()` 前的 `Using`，再缺省为当前事件账户 |
| 规则 | `Retry` / `Timeout` 作用于每次调用；`Hook` / `OnError` / `OnProgress` 按整批触发一次 |
| 上下文 | `BatchContext.plan` 列出每次调用的动作参数与账号：`{动作名: (args, kwargs), "Using": ((账号,), {})}` |

`ToMany()` 返回 `ApiManyBuilder`，用 `.run()` 执行（返回 `asyncio.Task`）。`RequestDSL` 不提供扇出：请求 ID 与账号绑定，批量审批按普通循环调用即可。

## 5. 适配器实现

### 5.1 默认行为（零配置）

`ApiDSL` 的默认实现将标准动作名作为 `endpoint` 直接传递给 `adapter.call_api()`：

```python
# ApiDSL 默认实现等价于：
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **账户字段**：框架按适配器 `call_api` 的实际消费方式自动适配账户绑定（标准名 `account_id`；旧名 `_account_id` 自动改写；函数体 `params.pop` 同样识别），未消费时剔除该字段避免泄漏进平台参数并提示一次——消费形态详见 [适配器开发 - 账户解析](../developer-guide/adapters/core-concepts.md#账户解析)。

**适用场景**：当适配器的底层后端自身即遵循 OneBot12 标准动作协议时，
`call_api` 天然支持标准动作名（如直接对接遵循该协议的服务端）。

### 5.2 覆盖标准方法（映射到平台原生 API）

适配器可覆盖单个标准方法，将其映射到平台原生 API：

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform 标准 API 动作实现"""

        async def get_user_info(self, user_id: str) -> dict:
            # 映射到平台原生 API
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # 平台侧错误：用 341xx～345xx 段自定义低三位（346xx 为框架保留，勿占用）
                return self._adapter.make_error(retcode=34400, message="用户不存在")

            user = raw["data"]
            return self._adapter.make_response(
                data={
                    "user_id": str(user["id"]),
                    "user_name": user.get("nick", ""),
                    "user_displayname": user.get("display_name", ""),
                    "user_remark": user.get("remark", ""),
                },
                raw=raw,
            )

        async def get_friend_list(self) -> dict:
            raw = await self._adapter._request("GET", "/friends")
            friends = [
                {
                    "user_id": str(u["id"]),
                    "user_name": u.get("nick", ""),
                    "user_displayname": u.get("display_name", ""),
                    "user_remark": u.get("remark", ""),
                }
                for u in raw.get("data", [])
            ]
            return self._adapter.make_response(data=friends, raw=raw)
```

### 5.3 未支持的动作

适配器未覆盖的标准方法走默认实现（委托给 `call_api`）。如果 `call_api` 也不支持该动作，应返回标准错误响应：

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"不支持的动作: {endpoint}")
    # ... 平台 API 调用
```

模块开发者可通过返回值的 `retcode` 判断是否支持：

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("该平台不支持获取好友列表")
```

## 6. 响应格式

所有 `ApiDSL` 方法返回标准 API 响应格式（详见 [API 响应标准](api-response.md)）：

```json
{
    "status": "ok",
    "retcode": 0,
    "data": { ... },
    "message_id": "",
    "message": "",
    "myplatform_raw": { ... }
}
```

> **注意**：信息查询类动作的 `message_id` 为空字符串（仅消息发送类动作才有 `message_id`）。

## 7. 与 SendDSL / RequestDSL 的关系

| 场景 | 使用 DSL | 示例 |
|------|---------|------|
| 发送消息 | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| 同意/拒绝请求 | `Request` | `adapter.Request("req_id").accept()` |
| 获取用户/群信息 | `Api` | `adapter.Api.get_user_info("123")` |
| 撤回消息 | `Api` | `adapter.Api.delete_message("msg_id")` |
| 退出群 | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. 适配器实现检查清单

### 标准动作
- [ ] `call_api` 能处理标准动作名（或覆盖对应 `ApiDSL` 方法）
- [ ] 不支持的动作返回 `retcode=10002`
- [ ] 返回值遵循标准 API 响应格式
- [ ] `data` 字段包含 OB12 标准定义的字段
- [ ] 频道平台需实现 `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel`
- [ ] 按 OneBot12 实现要求提供标准元动作；`get_latest_events` 仅 HTTP 通信方式必须支持
- [ ] `get_supported_actions` 的 data 是动作名数组；列出所有已实现动作（可不包含 `get_latest_events`），不是 SDK 方法列表
- [ ] 文件动作的支持情况、获取方式和 file_id 有效范围已说明；直传 `SendDSL.File` 不作为文件资源动作已实现的证据

### 扩展动作
- [ ] 平台扩展动作使用 `{prefix}.{action}` 命名
- [ ] 扩展动作的参数和响应仍遵循 OB12 动作请求/响应结构

## 9. 相关文档

**实现 Api DSL 返回值时配套对照**：
- [API 响应标准](api-response.md) - 适配器 API 响应格式标准

**同一适配器的其它 DSL**：
- [发送方法规范](send-method-spec.md) - Send 类的方法命名和参数规范
- [请求操作规范](request-action-spec.md) - Request DSL 的使用方式

**事件侧配套**：
- [事件转换标准](event-conversion.md) - 事件格式和消息段标准
