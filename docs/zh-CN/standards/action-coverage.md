# OneBot12 标准动作适配器覆盖对照

> [!TIP]
> **什么时候需要读这篇**：当你的模块跨平台调用标准动作（`get_group_member_list` / `upload_file` 等），需要确认目标适配器是否支持该动作、不支持时返回什么；或评审适配器标准动作覆盖、核对某家 unsupported 清单时对照本文。不需要则跳过。

本文是 [API 动作标准](api-action-spec.md) 31 个标准动作对各官方适配器的静态审计：逐家读取 `Core.py` 的 `call_api` 路由、`Api` 内嵌类覆盖与 10002 集合后判定。**审计时点：2026-12-11**，基于各适配器仓库当时源码（版本见[缩写对照](#适配器缩写对照)）。适配器持续迭代，运行时支持性以 `get_supported_actions` 与实际返回的 `retcode` 为准。

## 图例

| 标记 | 含义 |
|------|------|
| **N** | 原生实现：`Api` 覆盖或 `call_api` 路由映射到平台 API（`send_message` 经 `Send.Raw_ob12`），平台能力有公开文档可依据，或为适配器本地行为 |
| **P** | 透传：动作名原样转发给协议服务端，按协议可期望支持（OB12 服务端可期望全部 31 动作；OB11 服务端仅同名动作） |
| **U** | 不支持：适配器显式返回 `10002`，或无实现且无协议期望（部分家的未实现动作落入原始端点透传，实际表现为平台错误码，见[通用注记](#通用注记)） |
| **?** | 无法核验：适配器有实现代码或透传路径，但平台 / 服务端无公开文档，实际可用性无法核验（见[无公开文档平台](#无公开文档平台)） |

`†` 表示签名偏离标准（需额外上下文参数），见[签名偏离注记](#签名偏离注记)。

## 覆盖矩阵

行 = 31 标准动作（按类别分组），列 = 适配器缩写。`send_message` 行按标准入口 `Send.Raw_ob12` 判定。

| 动作 | OB11 | OB12 | SL | DC | Kook | QQ | Oopz | TG | MX | YH | YHU | BILI | Allons | WeCom | MP | Email | MC | Term | SB | WH |
|------|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
| **用户（3）** | | | | | | | | | | | | | | | | | | | | |
| `get_self_info` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | U | N | N | N | N | N | N | N |
| `get_user_info` | N | P | ? | N | N | U | ? | N | N | N | U | ? | U | N | U | U | U | N | U | U |
| `get_friend_list` | P | P | ? | U | U | U | ? | U | U | U | U | U | U | U | U | U | U | N | U | U |
| **群组（6）** | | | | | | | | | | | | | | | | | | | | |
| `get_group_info` | P | P | ? | U | U | N | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U |
| `get_group_list` | P | P | ? | U | U | U | ? | U | N | U | U | U | U | U | U | U | U | N | U | U |
| `get_group_member_info` | P | P | ? | U | U | N | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| `get_group_member_list` | P | P | ? | U | U | N | U | U | N | U | ? | U | U | U | U | U | U | U | U | U |
| `set_group_name` | P | P | ? | U | U | U | U | U | N | U | U | U | U | U | U | U | U | U | U | U |
| `leave_group` | N | P | ? | U | U | U | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| **消息（2）** | | | | | | | | | | | | | | | | | | | | |
| `send_message` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | ? | N | N | N | N | N | N | N |
| `delete_message` | N | P | ? | N | N | N | ? | N | N | N† | ?† | U | ? | U | U | U | U | U | U | U |
| **频道（12）** | | | | | | | | | | | | | | | | | | | | |
| `get_guild_info` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_guild_name` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_info` | U | P | ? | N | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_list` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_guild` | U | P | ? | N | U | U | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_info` | U | P | ? | N | N | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_channel_name` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_info` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_list` | U | P | ? | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_channel` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **文件（4）** | | | | | | | | | | | | | | | | | | | | |
| `upload_file` | N† | P | ?† | U | N | N† | U | U | N | N | U | U | U | N | N | U | U | U | U | U |
| `get_file` | U | P | ? | U | N | U | ? | N | N | N | U | U | U | N | N | U | U | U | U | U |
| `upload_file_fragmented` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_file_fragmented` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **元（4）** | | | | | | | | | | | | | | | | | | | | |
| `get_latest_events` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_supported_actions` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_status` | P | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_version` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |

## 适配器缩写对照

| 缩写 | 适配器仓库 | 审计版本 |
|------|-----------|---------|
| OB11 | ErisPulse-OneBotAdapter | 4.6.6 |
| OB12 | ErisPulse-OneBot12Adapter | 4.6.4 |
| SL | ErisPulse-SnowLumaAdapter | 0.3.7 |
| DC | ErisPulse-DiscordAdapter | 4.4.7 |
| Kook | ErisPulse-KookAdapter | 4.3.11 |
| QQ | ErisPulse-QQBotAdapter | 5.3.8 |
| Oopz | ErisPulse-OopzAdapter | 0.1.4 |
| TG | ErisPulse-TelegramAdapter | 4.3.7 |
| MX | ErisPulse-MatrixAdapter | 4.6.6 |
| YH | ErisPulse-YunhuAdapter | 4.6.7 |
| YHU | ErisPulse-YunhuUserAdapter | 4.6.3 |
| BILI | ErisPulse-BilibiliAdapter | 0.3.4 |
| Allons | ErisPulse-AllonsAdapter | 4.3.6 |
| WeCom | ErisPulse-WeComAdapter | 0.1.5 |
| MP | ErisPulse-WechatMpAdapter | 4.3.5 |
| Email | ErisPulse-EmailAdapter | 4.3.5 |
| MC | ErisPulse-MinecraftAdapter | 0.1.4 |
| Term | ErisPulse-TerminalAdapter | 1.2.3 |
| SB | ErisPulse-SandboxAdapter | 4.2.6 |
| WH | ErisPulse-WebhookAdapter | 4.3.3 |

## 通用注记

- **文件动作的 U 不等于调用必失败**：`upload_file` / `get_file` / 两个分片动作返回 `10002` 时，框架默认文件后端（`sdk.file`）兜底，签发 `ep:` 前缀 file_id；矩阵记录的是适配器层行为。平台原生 id 不带 `ep:` 前缀，框架不兜底。详见 [API 动作标准 §3.5](api-action-spec.md#35-文件资源操作)。
- **U 的两种表现**：Kook / QQ / Oopz / Allons / BILI / YHU / Email / MC / Term / SB / WH 对未实现动作显式返回 `10002`；DC / TG / MX / WeCom / MP / YH 的部分未实现动作（下表逐家列出）落入原始端点透传，实际返回平台错误码（如 `34100`）而非 `10002`。模块判断支持性以 `retcode == 10002` 为准，透传失败同样不可用。
- **分片动作按基础动作名路由**：`ApiDSL` 的阶段方法（prepare / transfer / finish）以 `upload_file_fragmented` / `get_file_fragmented` 动作名加 `stage` 参数调用 `call_api`，矩阵按基础动作名判定。
- **OB11 的 P 仅限 OB11 同名动作**（`get_friend_list` / 群组 5 个 / `get_status`）：data 为 OB11 协议字段，未归一为 OB12 标准字段；OB12 特有动作名（频道 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`）在 OB11 协议无对应，标准 OB11 服务端返回不支持错误，记 U。

## 各家 unsupported 摘要与注记

### OB11（OneBot11）

- N 映射：`get_self_info`→`get_login_info`、`get_user_info`→`get_stranger_info`、`delete_message`→`delete_msg`、`leave_group`→`set_group_leave`、`send_message`→`send_msg`；`upload_file` 需 `group_id` / `user_id`（†）。
- U（18）：频道 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`——动作名透传 OB11 服务端，协议无对应。

### OB12（OneBot12）

- 31 动作全 P：动作名原样转发 OB12 服务端，实际覆盖取决于所连接服务端的实现。

### SL（SnowLuma）

- 31 动作全 ?：机制为 OB11 协议透传 + 5 个标准映射（同 OB11）+ `upload_file` 需 `group_id` / `user_id`（†）；SnowLuma 服务端实现无公开文档，可用性无法核验。

### DC（Discord）

- 显式 10002：`set_guild_name`、`get_guild_member_list`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、文件 4。
- 透传失败（34100）：`get_friend_list`、群组 6、`set_channel_name`、`get_latest_events`。
- `get_guild_info` / `get_guild_list` 的 data 同时保留旧 `group_*` 字段；`get_channel_info` 兼容旧单参签名。

### Kook

- U（17，均显式 10002）：`get_friend_list`、群组 6、`get_guild_member_info`、`get_guild_member_list`、`set_guild_name`、`leave_guild`、`get_channel_member_info`、`set_channel_name`、`leave_channel`、分片 2、`get_latest_events`。
- `upload_file` 经 `asset/create`，file_id 为资源 URL；`get_file` 仅解析 http(s) file_id（返回 URL 或下载字节），其余 id 返回 10002。
- `get_channel_list` 的 `joined_only=True` 返回 10004。

### QQ（QQBot）

- U（12）：`get_user_info`、`get_friend_list`、`get_group_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_channel_member_info`、`get_channel_member_list`、`get_file`、`get_file_fragmented`、`get_latest_events`（不缓存事件历史）。
- `upload_file` / 分片上传需 `target_type` + `target_id`（†，兼容 `group_id` / `user_id`）；file_id 为平台 `file_info`（带 TTL），仅用于同一目标的富媒体发送；QQ 开放平台无文件下载接口，`get_file` 显式 10002。
- `leave_channel` 映射为 `DELETE /channels/{channel_id}`。

### Oopz

- ?（12）：原生路由 `get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`、`get_group_list`、`get_guild_info`、`get_guild_list`、`get_channel_list`、`delete_message`、`get_file`、`leave_guild`，及 `send_message`（Send DSL）。
- U（16）：`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_guild_member_info`、`get_guild_member_list`、`get_channel_info`、`set_channel_name`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、`upload_file`、分片 2、`get_latest_events`。
- `call_api("send_message")` 显式 10002，发送经 Send DSL；元动作 3 为本地状态（N）。

### TG（Telegram）

- 显式 10002：`get_friend_list`、`get_group_list`、`upload_file`、分片 2。
- 透传失败（34100）：`get_group_member_list`、`set_group_name`、频道 12、`get_latest_events`。
- `get_file` 经 `getFile` + 文件下载；`get_user_info` / `get_group_info` 经 `getChat`。

### MX（Matrix）

- 显式 10002：`get_friend_list`（协议无好友概念）、分片 2。
- 透传失败（34100）：频道 12、`get_latest_events`。
- `upload_file` 上传内容仓库返回 `mxc://` file_id；`get_file` 下载字节，`type=url` 返回 10004。

### YH（云湖 Bot）

- 显式 10002：`get_friend_list`、`get_group_list`、`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、分片 2。
- 透传失败（34100）：频道 12、元动作 4（`get_latest_events` / `get_supported_actions` / `get_status` / `get_version` 均未实现）。
- 信息查询（`get_self_info` / `get_user_info` / `get_group_info`）走非官方公开 Web API；`delete_message` 需 `chat_id` / `chat_type`（†）；`get_file` 经 CDN 下载（Referer 防盗链），`call_api` 路径返回 base64。

### YHU（云湖用户端）

- ?（5）：`get_self_info`、`get_group_info`、`get_group_member_list`、`delete_message`（†）、`send_message`（Send DSL）。
- U（23）：`call_api` 仅路由 `/send`、`/edit`、`/recall` 等平台端点，其余标准动作名显式 10002；`get_user_info` 未实现（平台扩展为 `get_user`）。
- 元动作 3 为本地状态（N）；`get_group_member_list` 带可选扩展参数 `keywords`。

### BILI（Bilibili）

- ?（3）：`get_self_info`、`get_user_info`、`send_message`。
- U（25）：其余动作 `call_api` 兜底 10002。
- 元动作 3 本地实现（N）；`get_status` 的 data 为 `{"status": "ok"}`，不含 `good` / `bots`。

### Allons

- ?（2）：`send_message`（Send DSL）、`delete_message`。
- U（29）：其余标准动作名（含元动作 3）显式 10002，不作为 HTTP 路径透传。

### WeCom（企业微信）

- U（23）：`get_friend_list`、群组 6、`delete_message`、频道 12、`get_latest_events` 落入端点透传（34100）；分片 2 显式 10002。
- `upload_file` / `get_file` 经 `media/upload` / `media/get`（临时素材 `media_id`）。

### MP（微信公众号）

- U（24）：`get_user_info`、`get_friend_list`、群组 6、`delete_message`、频道 12、`get_latest_events` 落入端点透传（34100）；分片 2 显式 10002。
- `upload_file` / `get_file` 经临时素材 `media_id`；未认证号主动推送受限（被动回复上下文外返回 10003）。

### Email / MC（Minecraft）/ SB（Sandbox）/ WH（Webhook）

- 四家同构：N = `get_self_info`、`send_message`、元动作 3；其余 26 动作 U（`call_api` 兜底 10002）。
- MC 的 `send_message` 经 RCON，仅 text 段（空消息 / 非法 target_id 返回 10002）；平台扩展 `get_player_list` / `exec`。
- WH 的 `send_message` 需配置 `outgoing_url`，未配置返回 10002。

### Term（Terminal）

- N（8）：`get_self_info`、`get_user_info`、`get_friend_list`、`get_group_list`（恒空列表）、`send_message`、元动作 3。
- U（23）：`get_group_info`、`get_group_member_info`、`get_group_member_list`、`delete_message` 显式 10002；`set_group_name`、`leave_group`、频道 12、文件 4、`get_latest_events` 兜底 10002。

## 无公开文档平台

以下平台 / 服务端无公开 API 文档，矩阵中依赖其平台行为的单元格记 ?（适配器侧实现代码可在对应 `Core.py` 审计，但能力可用性无法据公开文档核验）：

| 平台 | ? 范围 | 说明 |
|------|--------|------|
| SnowLuma | 全部 31 | OB11 协议透传 + 标准映射，服务端实现无公开文档 |
| Oopz | 12 个原生路由动作 + send_message | 私有 Web API |
| Allons | send_message、delete_message | 私有 HTTP API |
| Bilibili IM | get_self_info、get_user_info、send_message | IM 收发无公开文档 |
| YunhuUser | get_self_info、get_group_info、get_group_member_list、delete_message、send_message | 用户端协议无公开文档 |

这些家的 U 单元格是适配器显式行为（10002），不受文档缺失影响；本地元动作（N）同样不依赖平台能力。

## 签名偏离注记

| 适配器 | 动作 | 偏离 |
|--------|------|------|
| YH | `delete_message` | 需关键字参数 `chat_id`、`chat_type`（`group` / `user`），缺失返回 10003 |
| YHU | `delete_message` | 需位置参数 `chat_id`、`chat_type`（int），标准单参调用不成立 |
| OB11 / SL | `upload_file` | 需 `group_id` 或 `user_id`（映射 `upload_group_file` / `upload_private_file`），缺失返回 10003 |
| QQ | `upload_file` | 需 `target_type`（user / group）+ `target_id`（兼容 `group_id` / `user_id`），缺失返回 10003 |
| YHU | `get_group_member_list` | 额外可选参数 `keywords`（搜索过滤） |

## 相关文档

**想确认动作的参数与返回字段**：
- [API 动作标准](api-action-spec.md) - 31 动作的统一接口规范与文件动作框架兜底
- [API 响应标准](api-response.md) - retcode 分段与标准响应结构

**想实现 / 补齐适配器的标准动作**：
- [适配器标准化指南（总纲）](standardization-guide.md) - OB12 基线与扩展发布流程
- [发送方法规范](send-method-spec.md) - Send DSL 与 Raw_ob12 反向转换

**想看某平台的完整特性与扩展动作**：
- [平台特性指南](../platform-guide/README.md) - 逐平台能力与扩展声明