# 云湖用户平台特性文档

YunhuUserAdapter 是基于云湖用户账户协议构建的适配器，通过用户邮箱账户登录，使用 WebSocket 接收事件，提供统一的事件处理和消息操作接口。

---

## 文档信息

- 对应模块版本: 4.7.0
- 维护者: wsu2059
- 最后更新: 2026-12-13

## 基本信息

- 平台简介：云湖（Yunhu）是一个企业级即时通讯平台，本适配器通过**用户账户**（而非机器人账户）与之交互
- 适配器名称：YunhuUserAdapter
- 多账户支持：支持通过账户名识别并配置多个用户账户
- 链式修饰支持：支持 `.Reply()` 等链式修饰方法
- OneBot12兼容：支持发送 OneBot12 格式消息
- 通信方式：通过邮箱登录获取 token，使用 WebSocket 接收事件，HTTP + Protobuf 协议发送消息
- 会话类型：支持私聊（user）、群聊（group）、机器人会话（chat_type=3，4.6.1 起映射为 `private`）

## v4.7.0 协议与契约升级

- **请求体对齐 yhchatAPI 文档**：`friend/apply` → `{chatId, chatType, remark}`；`agree-apply`/`ignore-apply` → `{id, agree/ignore}`；`delete-friend` → `{chatId, chatType}`；`group/invite` 逐成员 `{chatId, chatType, groupId}`；`gag-member` → `gag`
- **好友申请 request_id**：合成事件的 `request_id` 改为平台申请 ID（兼容按申请方 user_id 解析），`Request.accept/reject` 端到端可用
- **WS 登录平台**：取值归一化（`mac`→`macos`、`web`→`Web`，新增 `fuchsia`）
- **WS 事件扩展**：`blocked_message`、`bot_board_message_dismiss`、`invite_apply`、`live_*`、`risk_warning`、`group_live_invite_add`、通用信令（new/bye/offer/answer/candidate/leave/keepalive）
- **消息字段**：入站 @（Content `at` 字段）、`post_image_url`、`video_duration`、`live_*`；发送响应补充 `sequence` / `live_join_token`
- **标准动作**：新增 `get_user_info`、`get_friend_list`、`get_group_list`、`get_group_member_info`、`set_group_name`、`upload_file`、`get_file`；`get_group_info` / `get_group_member_list` 返回归一化 data
- **端点扩展**：消息删除/转发/A2UI 提交/图片列表/下载记录、群标签全套、群消息类型限制/编辑群信息/移除机器人/同意进群/指令列表/语音房间、会话已读/排序/删除、好友免打扰/删除申请、在线设备/下线设备/退出登录/个人资料/好友备注/封禁申诉

## v5 范式更新（4.2.0）

- **BaseConverter 继承**；**spawn_background 任务归属**（WS 监听任务）
- **用户API全集**（基于 yhchatAPI full.proto / v1 端点，protobuf over HTTP）：
  - 用户：get_user / edit_nickname / edit_avatar
  - 好友：通讯录 / 申请列表 / 申请 / 同意 / 忽略 / 删除
  - 群组：群信息 / 成员列表 / 创建 / 解散 / 邀请 / 移出 / 禁言 / 机器人列表
  - 会话：会话列表；消息：列表 / 撤回 / 按钮上报
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志

## 已对接平台功能清单

### 事件接收（WebSocket，protobuf 编码）

| WS cmd | 事件 | 说明 |
|--------|------|------|
| `push_message` | `message` | 私聊/群聊/Bot 会话消息（文本/HTML/Markdown/图片/视频/语音/文件/表情/表单/文章/贴纸/按钮/A2UI） |
| `blocked_message` | `notice` (`yunhu_user_blocked_message`) | 被拦截/封禁消息推送 |
| `edit_message` | `notice` (`message_edit`) | 消息编辑通知 |
| `file_send_message` | `notice` (`yunhu_user_file_send`) | 超级文件分享（官方 FileSend 结构） |
| `bot_board_message` | `notice` (`yunhu_user_bot_board`) | 机器人公告看板（action=set） |
| `bot_board_message_dismiss` | `notice` (`yunhu_user_bot_board`) | 机器人看板撤销（action=dismiss） |
| `invite_apply` | `notice` (`yunhu_user_invite_apply`) | 有人邀请我（仅状态） |
| `live_*` | `notice` (`yunhu_user_live`) | 音视频通话事件 |
| `risk_warning` | `notice` (`yunhu_user_risk_warning`) | 风险警告 |
| `group_live_invite_add` | `notice` (`yunhu_user_live_invite`) | 群语音邀请 |
| `new`/`bye`/`offer`/`answer`/`candidate`/`leave`/`keepalive` | `notice` (`yunhu_user_signal`) | 通用信令 |

### Api DSL 方法对照（ YunhuHTTPClient → 用户API v1 端点 ）

| 分类 | Api 方法 | 端点 | 说明 |
|------|---------|------|------|
| 账户 | `get_self_info()` | `/user/info` | 登录用户信息（昵称/头像/user_id） |
| 用户 | `get_user(user_id)` | `/user/get-user` | 用户详细信息 |
| 用户 | `edit_nickname(nickname)` | `/user/edit-nickname` | 修改自己昵称 |
| 用户 | `edit_avatar(url)` | `/user/edit-avatar` | 修改自己头像 |
| 好友 | `get_friend_address_book(md5)` | `/friend/address-book-list` | 通讯录（游标翻页） |
| 好友 | `get_friend_requests()` | `/friend/request-list` | 好友/加群申请列表 |
| 好友 | `get_friend_list()` | `/friend/address-book-list` | 标准动作：好友列表（chat_type=1） |
| 好友 | `friend_apply(user_id, desc, chat_type=1)` | `/friend/apply` | 申请添加（chatId/chatType/remark） |
| 好友 | `friend_agree_apply(id)` / `friend_handle_apply(id, agree)` | `/friend/agree-apply` | 处理申请（按申请 ID；兼容 user_id 解析） |
| 好友 | `friend_ignore_apply(id)` / `friend_ignore_apply_by_id(id)` | `/friend/ignore-apply` | 忽略申请 |
| 好友 | `friend_delete(user_id, chat_type=1)` | `/friend/delete-friend` | 删除好友/群/机器人 |
| 好友 | `friend_no_notify(chat_id, no_notify)` | `/friend/no-notify` | 会话免打扰 |
| 好友 | `friend_delete_request(id)` | `/friend/delete-request` | 删除申请记录 |
| 群组 | `get_group_info(group_id)` | `/group/info` | 群组信息（归一化 data） |
| 群组 | `get_group_list()` | `/friend/address-book-list` | 标准动作：群列表（chat_type=2） |
| 群组 | `get_group_member_list(group_id, keywords)` | `/group/list-member` | 群成员列表（归一化 data） |
| 群组 | `get_group_member_info(group_id, user_id)` | `/group/list-member` | 标准动作：单个群成员 |
| 群组 | `create_group(name, ...)` | `/group/create-group` | 创建群组 |
| 群组 | `dismiss_group(group_id)` | `/group/dismiss-group` | 解散群组 |
| 群组 | `edit_group(group_id, **fields)` | `/group/edit-group` | 编辑群信息（覆盖式） |
| 群组 | `set_group_name(group_id, name)` | `/group/edit-group` | 标准动作：读资料后合并写入 |
| 群组 | `group_invite(group_id, user_ids, chat_type=1)` | `/group/invite` | 邀请进群（逐成员调用） |
| 群组 | `group_remove_member(group_id, user_id)` | `/group/remove-member` | 移出群成员 |
| 群组 | `group_gag_member(group_id, user_id, 秒)` | `/group/gag-member` | 禁言群成员（字段 `gag`） |
| 群组 | `group_remove_bot(group_id, bot_id)` | `/group/remove-bot` | 移除群内机器人 |
| 群组 | `group_agree_invite(id, agree)` | `/group/agree-invite` | 同意进群申请/机器人进群 |
| 群组 | `group_msg_type_limit(group_id, types)` | `/group/msg-type-limit` | 消息类型限制（数字 ID） |
| 群组 | `get_group_instruction_list(group_id)` | `/group/instruction-list` | 群指令列表 |
| 群组 | `get_group_live_room(group_id)` | `/group/live-room` | 群语音房间 |
| 群组 | `get_group_bot_list(group_id)` | `/group/bot-list` | 群内机器人列表 |
| 会话 | `get_conversation_list(md5)` | `/conversation/list` | 会话列表（游标翻页） |
| 会话 | `dismiss_conversation(chat_id)` / `sort_conversation(user_id)` / `remove_conversation(chat_id)` | `/conversation/*` | 已读/排序/删除 |
| 消息 | `get_message_list(chat_id, chat_type, ...)` | `/msg/list-message` | 消息列表（多种翻页变体见 HTTP 客户端） |
| 消息 | `delete_message(msg_id, chat_id, chat_type)` | `/msg/recall-msg` | 撤回消息（批量撤回见 HTTP 客户端） |
| 消息 | `msg_delete(chat_id, chat_type, msg_id)` | `/msg/delete` | 删除消息（长按删除） |
| 消息 | `msg_forward(msg_id, chat_type, targets)` | `/msg/msg-forward` | 转发消息 |
| 消息 | `a2ui_form_report(...)` | `/msg/a2ui-form-report` | A2UI 表单提交 |
| 消息 | `get_pic_list(...)` | `/msg/pic-list-message-by-mid-seq` | 消息列表内图片 |
| 消息 | `file_download_record(msg_id, path)` | `/msg/file-download-record` | 文件下载记录 |
| 消息 | `button_report(...)` | `/msg/button-report` | 按钮点击上报 |
| 群标签 | `group_tag_list/create/edit/delete/relate/relate_cancel/members` | `/group-tag/*` | 群标签全套 |
| 用户 | `get_online_devices()` / `device_offline(id)` / `logout(id)` | `/user/clients` 等 | 在线设备/下线/退出登录 |
| 用户 | `get_own_profile()` / `save_own_profile(**fields)` | `/user/get-user-data` 等 | 个人资料 |
| 用户 | `save_user_remarks(...)` / `ban_appeal(...)` | `/user/save-user-remarks` 等 | 好友备注/封禁申诉 |
| 文件 | `upload_file(*, type, name, ...)` / `get_file(file_id)` | `/misc/qiniu-*` 等 | 标准文件动作（上传到七牛；下载仅支持 URL） |
| 元动作 | `get_status` / `get_version` / `get_supported_actions` | - | 运行状态/版本/支持动作 |

### 标准动作（OneBot12）

已实现：`get_self_info` / `get_user_info` / `get_friend_list` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `set_group_name` / `delete_message`（需 chat_id + chat_type）/ `upload_file` / `get_file` / `get_status` / `get_version` / `get_supported_actions`；`send_message` 经 Send DSL。

### 尚未对接（按需扩展）

- 用户：验证码登录、勋章、金豆记录、绑定手机/邮箱、通知设置、注销账号、推荐/搜索/分享
- 群组：分类/推荐、编辑我的群昵称/群口令、入群自动审批、群文件限制、群事件 SSE（框架 HTTP 客户端为缓冲读取，暂不提供流式监听）
- 会话：置顶（sticky）接口、添加/删除群 WebDAV 挂载
- 消息：群语音/直播细节（live add/close/hang_up）、文章（community）全套
- 客户端内部：coin/vip/captcha/check/mount-setting/report 等

> 扩展方式：在 `YunhuHTTPClient` 中按既有模式追加方法（`_proto_request` / `_json_request` 通用封装），再在 `Api` 类暴露即可。端点与消息定义参考 `yhchatAPI/src/api/v1/*.md` 与 `yhchatAPI/src/full.proto`。

### 用户API示例

```python
from ErisPulse import sdk
yunhu_user = sdk.adapter.get("yunhu_user")

result = await yunhu_user.Api.get_self_info()
result = await yunhu_user.Api.get_friend_requests()          # 好友申请列表
await yunhu_user.Api.friend_agree_apply(user_id)             # 同意好友申请
result = await yunhu_user.Api.get_group_member_list(group_id)
result = await yunhu_user.Api.get_conversation_list()        # 会话列表
await yunhu_user.Api.delete_message(msg_id, chat_id, chat_type)  # 撤回
```

## 好友申请处理（4.6.0 新增）

云湖用户端 WebSocket **不推送好友申请事件**，适配器默认开启轮询拉取申请列表并合成标准请求事件（遵循 [请求操作规范](../standards/request-action-spec.md)）：

- **账户配置**：`poll_friend_requests = true`（默认开启）、`poll_interval = 60`（轮询间隔秒，最小 5 秒）；设为 `false` 可关闭轮询
- **轮询逻辑**：按间隔拉取 `/friend/request-list`，diff 出**新增申请**后合成标准 request 事件：
  - `type="request"`、`detail_type="friend"`
  - `request_id` = **平台申请 ID**（兼容按申请方 user_id 解析）
  - `user_id` = 申请方 user_id；`user_nickname` / `comment` 来自申请资料，原始条目保留在 `yunhu_user_raw`
- **事件去重**：已处理的申请不会重复产出事件

### 模块侧审批（事件方式）

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    if event.get("platform") != "yunhu_user":
        return

    applicant = event.get("user_id")
    nickname = event.get("user_nickname", "")
    comment = event.get("comment", "")
    print(f"好友申请: {nickname}({applicant}) 附言: {comment}")

    # 同意好友申请（accept = 同意好友）
    await event.approve()
    # 或忽略申请（reject = 忽略）
    # await event.reject()
```

### 直接调用适配器（Request DSL）

```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

# request_id 即申请方 user_id
await yunhu_user.Request("申请人user_id").accept()   # accept = 同意好友
await yunhu_user.Request("申请人user_id").reject()   # reject = 忽略申请

# 多账户：指定账户审批
await yunhu_user.Request("申请人user_id").Using("default").accept()
```

> `accept()` 内部调用 `/friend/agree-apply`，`reject()` 调用 `/friend/ignore-apply`；两者均返回标准响应（`status` / `retcode` / `message` / `yunhu_user_raw`）。

## 标准化对齐（4.6.1）

响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### 标准响应

Api DSL 20 个方法统一返回标准响应：`status` / `retcode` / `data` / `message_id` / `message`，平台原始数据同时位于 `data` 与顶层 `yunhu_user_raw`。`get_self_info` 的原始数据移至响应顶层 `yunhu_user_raw`。

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 网络错误 | HTTP/WS 连接类异常 |
| 34100 | 平台失败 | 云湖用户端返回失败；原始响应保留在 `yunhu_user_raw` |
| 10002 | 不支持 | 平台无对应能力的标准动作 |
| 10003 | 参数错误 | 缺少 request_id、无可用账户等 |

### 事件字段修正

- **`chat_type=3`（机器人会话）映射为 `private`**（原 `"bot"` 非标准接收类型；原始 chat_type 保留在 `yunhu_user_raw`）
- **`edit_message` 事件 id 加 `edit:` 前缀**：不再与 create 事件产生相同 id 而被下游去重吞掉
- **`message_id` 始终存在**：缺失时空串兜底
- **事件 `time` 使用消息自身时间戳**（秒级），不再统一取适配器处理时刻

### 账户与多账户

- `call_api` 支持双兼容账户字段：`account_id`（标准名）/ `_account_id`（旧名），框架 ApiDSL（`Api.Using(...)`）自动适配
- `Send` 读取 `send_context`（事件账户兜底）：从事件上下文调用 `Send` 时默认回落到来源账户
- 事件回复建议直接使用 `event.reply()`，自动路由到受理账户

---

## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

await yunhu_user.Send.To("user", user_id).Text("Hello World!")
```

支持的发送类型包括：
- `.Text(text: str, buttons: Optional[List] = None)`：发送纯文本消息。
- `.Html(html: str, buttons: Optional[List] = None)`：发送HTML格式消息。
- `.Markdown(markdown: str, buttons: Optional[List] = None)`：发送Markdown格式消息。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（渲染为 `<details>` 折叠 HTML 卡片，msg_type=8 HTML 通道发出）。
- `.Image(file: Union[str, bytes], buttons: Optional[List] = None)`：发送图片消息，支持URL、本地路径或二进制数据。
- `.Video(file: Union[str, bytes], buttons: Optional[List] = None)`：发送视频消息，支持URL、本地路径或二进制数据。
- `.Audio(file: Union[str, bytes], buttons: Optional[List] = None)`：发送语音消息，支持URL、本地路径或二进制数据，自动检测音频时长。
- `.Voice(file: Union[str, bytes], buttons: Optional[List] = None)`：`.Audio()` 的别名。
- `.File(file: Union[str, bytes], file_name: Optional[str] = None, buttons: Optional[List] = None)`：发送文件消息，支持URL、本地路径或二进制数据。
- `.Face(file: Union[str, bytes], buttons: Optional[List] = None)`：发送表情/贴纸消息，支持贴纸ID、贴纸URL或二进制图片数据。
- `.A2ui(a2ui_data: Union[str, Dict, List], buttons: Optional[List] = None)`：发送A2UI消息（消息类型14），A2UI JSON 数据会填入 text 字段发送。
- `.Edit(msg_id: str, text: str, content_type: str = "text")`：编辑已有消息。
- `.Recall(msg_id: str)`：撤回消息。
- `.Raw_ob12(message: Union[List, Dict])`：发送 OneBot12 格式消息。

### 媒体文件处理

所有媒体类型（图片、视频、音频、文件）支持以下输入方式：
- **URL**：`"https://example.com/image.jpg"` — 自动下载后上传
- **本地路径**：`"/path/to/file.jpg"` — 自动读取后上传
- **二进制数据**：`open("file.jpg", "rb").read()` — 直接上传

媒体文件会自动上传到七牛云存储，支持以下特性：
- 自动通过 `filetype` 库检测文件类型和 MIME
- 自动计算文件大小
- 音频文件自动检测时长（支持 MP3、MP4/M4A 格式）

### 按钮参数说明

`buttons` 参数是一个嵌套列表，表示按钮的布局和功能。每个按钮对象包含以下字段：

| 字段         | 类型   | 是否必填 | 说明                                                                 |
|--------------|--------|----------|----------------------------------------------------------------------|
| `text`       | string | 是       | 按钮上的文字                                                         |
| `actionType` | int    | 是       | 动作类型：<br>`1`: 跳转 URL<br>`2`: 复制<br>`3`: 点击汇报            |
| `url`        | string | 否       | 当 `actionType=1` 时使用，表示跳转的目标 URL                         |
| `value`      | string | 否       | 当 `actionType=2` 时，该值会复制到剪贴板<br>当 `actionType=3` 时，该值会发送给订阅端 |

示例：
```python
buttons = [
    [
        {"text": "复制", "actionType": 2, "value": "xxxx"},
        {"text": "点击跳转", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "汇报事件", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu_user.Send.To("user", user_id).Buttons(buttons).Text("带按钮的消息")
```

### 链式修饰方法（可组合使用）

链式修饰方法返回 `self`，支持链式调用，必须在最终发送方法前调用：

- `.Reply(message_id: str)`：回复指定消息。
- `.At(user_id: str)`：@指定用户（文本形式 @user_id）。
- `.AtAll()`：@所有人（伪@全体，发送 @all 文本）。
- `.Buttons(buttons: List)`：添加按钮。

> **注意：** 因为用户账户较为特殊，即便不是管理员也可以 @全体，但这里的 `AtAll()` 只会发送一个艾特全体的文本，是一个伪@全体。

### 链式调用示例

```python
# 基础发送
await yunhu_user.Send.To("user", user_id).Text("Hello")

# 回复消息
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Text("回复消息")

# 回复 + 按钮
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("带回复和按钮的消息")

# 指定账户 + 回复 + 按钮
await yunhu_user.Send.Using("default").To("group", group_id).Reply(msg_id).Buttons(buttons).Text("完整链式调用")
```

### OneBot12消息支持

适配器支持发送 OneBot12 格式的消息，便于跨平台消息兼容：

- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息。

```python
# 发送 OneBot12 格式消息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu_user.Send.To("user", user_id).Raw_ob12(ob12_msg)

# 配合链式修饰
ob12_msg = [{"type": "text", "data": {"text": "回复消息"}}]
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

Raw_ob12 支持自动将混合消息段分组处理：
- `text`、`mention` 类型可合并为一组发送
- `image`、`video`、`audio`、`file`、`face`、`markdown`、`html`、`a2ui` 等类型各自独立成组
- `reply` 类型可附加到任何组

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 执行状态
    "retcode": 0,             // 返回码
    "data": {...},            // 响应数据
    "message_id": "123456",   // 消息ID
    "message": "",            // 错误信息
    "yunhu_user_raw": {...}   // 原始响应数据
}
```

## 特有事件类型

需要 `platform == "yunhu_user"` 检测再使用本平台特性

### 核心差异点

1. 特有事件类型：
    - 超级文件分享：`yunhu_user_file_send`
    - 机器人公告看板：`yunhu_user_bot_board`
    - 消息编辑通知：`message_edit`
    - 消息删除通知：`message_delete`（撤回）
2. 特有消息段类型：
    - 表单消息段：`yunhu_user_form`
    - 文章消息段：`yunhu_user_post`
    - 贴纸消息段：`yunhu_user_sticker`
    - 按钮消息段：`yunhu_user_button`
    - A2UI 消息段：`a2ui`
3. 扩展字段：
    - 所有特有字段均以 `yunhu_user_` 前缀标识
    - 保留原始数据在 `yunhu_user_raw` 字段
    - 原始事件类型记录在 `yunhu_user_raw_type` 字段
    - 私聊中 `self.user_id` 表示当前登录用户ID

### 支持的原始事件类型

| 原始事件类型 | OneBot12 类型 | 说明 |
|-------------|--------------|------|
| `push_message` | `message` | 推送消息（私聊、群聊、Bot 会话） |
| `edit_message` | `notice` (`message_edit`) | 消息编辑事件 |
| `file_send_message` | `notice` (`yunhu_user_file_send`) | 超级文件分享事件 |
| `bot_board_message` | `notice` (`yunhu_user_bot_board`) | 机器人公告看板事件 |

> 其他事件类型（如 `heartbeat_ack`、`draft_input`、`stream_message` 等）会被忽略。

### OneBot12 支持的 detail_type

| OneBot12 detail_type | 云湖 chat_type | 说明 |
|---------------------|---------------|------|
| `private` | 1 | 私聊消息 |
| `group` | 2 | 群聊消息 |
| `private` | 3 | 机器人会话（4.6.1 起映射为 `private`，原 `"bot"` 非标准；原始 chat_type 保留在 `yunhu_user_raw`） |

### 消息事件示例

```python
{
    "id": "event_id",
    "time": 1234567890,
    "type": "message",
    "detail_type": "group",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "message": [
        {"type": "text", "data": {"text": "消息内容"}}
    ],
    "alt_message": "消息内容",
    "user_id": "sender_user_id",
    "user_nickname": "发送者昵称",
    "group_id": "group_id",
    "message_id": "msg_id",
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "push_message"
}
```

### 消息编辑通知示例

```python
{
    "type": "notice",
    "detail_type": "message_edit",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "message_id": "msg_id",
    "user_id": "sender_user_id",
    "user_nickname": "发送者昵称",
    "edit_time": 1234567890,
    "group_id": "group_id",
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "edit_message"
}
```

### 超级文件分享事件示例

```python
{
    "type": "notice",
    "detail_type": "yunhu_user_file_send",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "user_id": "send_user_id",
    "user_nickname": "",
    "yunhu_user_file_send": {
        "send_user_id": "发送者ID",
        "user_id": "接收用户ID",
        "send_type": "发送类型",
        "data": "文件数据"
    },
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "file_send_message"
}
```

### 机器人公告看板事件示例

```python
{
    "type": "notice",
    "detail_type": "yunhu_user_bot_board",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "bot_id": "bot_id",
    "bot_name": "机器人名称",
    "yunhu_user_bot_board": {
        "bot_id": "bot_id",
        "chat_id": "chat_id",
        "chat_type": 1,
        "content": "公告内容",
        "content_type": 1,
        "last_update_time": 1234567890
    },
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "bot_board_message"
}
```

### 事件处理示例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_yunhu_user_message(event):
    """处理云湖用户消息"""
    if event.get("platform") != "yunhu_user":
        return
    
    user_id = event.get("user_id", "")
    user_nickname = event.get("user_nickname", "")
    alt_message = event.get("alt_message", "")
    
    print(f"用户 {user_nickname}({user_id}): {alt_message}")
    
    # 检查消息段中的特有类型
    for segment in event.get("message", []):
        seg_type = segment.get("type", "")
        
        if seg_type == "yunhu_user_form":
            form_data = segment["data"]["form"]
            print(f"收到表单消息: {form_data}")
        
        elif seg_type == "yunhu_user_post":
            post_data = segment["data"]
            print(f"收到文章消息: {post_data.get('post_title', '')}")
        
        elif seg_type == "yunhu_user_sticker":
            sticker_url = segment["data"]["file_id"]
            print(f"收到贴纸消息: {sticker_url}")
        
        elif seg_type == "yunhu_user_button":
            buttons = segment["data"]["buttons"]
            print(f"消息包含按钮: {buttons}")
        
        elif seg_type == "a2ui":
            a2ui_data = segment["data"]["a2ui"]
            print(f"收到A2UI消息: {a2ui_data}")
    
    # 使用 event.reply() 自动回复
    await event.reply(f"Echo: {alt_message}")

@notice.on_notice()
async def handle_yunhu_user_notice(event):
    """处理云湖用户通知事件"""
    if event.get("platform") != "yunhu_user":
        return
    
    detail_type = event.get("detail_type", "")
    
    if detail_type == "message_edit":
        message_id = event.get("message_id", "")
        user_nickname = event.get("user_nickname", "")
        edit_time = event.get("edit_time", 0)
        print(f"用户 {user_nickname} 编辑了消息 {message_id}")
    
    elif detail_type == "yunhu_user_file_send":
        file_data = event.get("yunhu_user_file_send", {})
        print(f"收到超级文件分享: {file_data}")
    
    elif detail_type == "yunhu_user_bot_board":
        board_data = event.get("yunhu_user_bot_board", {})
        bot_name = event.get("bot_name", "")
        print(f"机器人 {bot_name} 发布了公告: {board_data.get('content', '')}")
```

## 扩展字段说明

- 所有特有字段均以 `yunhu_user_` 前缀标识，避免与标准字段冲突
- 保留原始数据在 `yunhu_user_raw` 字段，便于访问云湖平台的完整原始数据
- 原始事件类型记录在 `yunhu_user_raw_type` 字段（如 `push_message`、`edit_message` 等）
- `self.user_id` 表示当前登录用户ID（从登录响应中获取）
- 超级文件分享通过 `yunhu_user_file_send` 字段提供文件分享数据
- 机器人公告看板通过 `yunhu_user_bot_board` 字段提供公告数据

### 特有消息段类型

#### 表单消息段 (yunhu_user_form)

当 content_type 为 5 时，消息段类型为 `yunhu_user_form`：

```json
{
    "type": "yunhu_user_form",
    "data": {
        "form": "表单数据"
    }
}
```

#### 文章消息段 (yunhu_user_post)

当 content_type 为 6 时，消息段类型为 `yunhu_user_post`：

```json
{
    "type": "yunhu_user_post",
    "data": {
        "post_id": "文章ID",
        "post_title": "文章标题",
        "post_content": "文章内容"
    }
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `post_id` | string | 文章唯一标识 |
| `post_title` | string | 文章标题 |
| `post_content` | string | 文章内容 |

#### 贴纸消息段 (yunhu_user_sticker)

当 content_type 为 7 时，消息段类型为 `yunhu_user_sticker`：

```json
{
    "type": "yunhu_user_sticker",
    "data": {
        "file_id": "贴纸图片URL"
    }
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `file_id` | string | 贴纸图片URL |

#### 按钮消息段 (yunhu_user_button)

消息中包含按钮时，会附加 `yunhu_user_button` 消息段：

```json
{
    "type": "yunhu_user_button",
    "data": {
        "buttons": [[{"text": "按钮文字", "actionType": 3, "value": "值"}]]
    }
}
```

#### A2UI 消息段 (a2ui)

当 content_type 为 14 时，消息段类型为 `a2ui`：

```json
{
    "type": "a2ui",
    "data": {
        "a2ui": "A2UI JSON数据"
    }
}
```

---

## 多账户配置

### 配置说明

YunhuUserAdapter 支持同时配置和运行多个用户账户。

```toml
# config.toml
[YunhuUserAdapter]
ws_reconnect_interval = 30  # WebSocket重连间隔（秒）
ws_timeout = 70             # WebSocket超时时间（秒）

[YunhuUserAdapter.accounts.default]
email = "user1@example.com"  # 用户邮箱（必填）
password = "password1"       # 用户密码（必填）
platform = "windows"         # 登录平台（可选，默认windows）
device_id = ""               # 设备ID（可选，不填自动生成）
poll_friend_requests = true  # 轮询好友申请（可选，默认true）
poll_interval = 60           # 好友申请轮询间隔（秒，可选，默认60）
enabled = true               # 是否启用（可选，默认为true）

[YunhuUserAdapter.accounts.account2]
email = "user2@example.com"
password = "password2"
platform = "android"
device_id = "fixed_device_id_2"
enabled = true
```

**配置项说明：**
- `email`：用户邮箱（必填），用于登录云湖平台
- `password`：用户密码（必填）
- `platform`：登录平台标识（可选，默认为 `windows`），可选值：`windows`、`macos`、`linux`、`ios`、`android`
- `device_id`：设备ID（可选，不填自动生成），建议填写固定值以保持会话一致性
- `poll_friend_requests`：是否轮询好友申请（可选，默认 `true`；见「好友申请处理」）
- `poll_interval`：好友申请轮询间隔（秒，可选，默认 60，最小 5）
- `enabled`：是否启用该账户（可选，默认为 `true`）

**适配器级别配置：**
- `ws_reconnect_interval`：WebSocket 重连间隔（秒，默认 30）
- `ws_timeout`：WebSocket 超时时间（秒，默认 70）

**重要提示：**
1. 适配器使用邮箱登录方式获取 token，登录后通过 WebSocket 接收事件
2. WebSocket 连接断开后会自动重连，最多重试 3 次
3. 建议为每个账户设置固定的 `device_id`，以保持会话一致性
4. 未修改的模板账户（默认邮箱和密码）会被自动跳过

### 使用Send DSL指定账户

可以通过 `Using()` 方法指定使用哪个账户发送消息。该方法支持两种参数：
- **账户名**：配置中的账户名称（如 `default`、`account2`）
- **user_id**：登录后获取的用户 ID

```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

# 使用账户名发送消息
await yunhu_user.Send.Using("default").To("user", "user123").Text("Hello from account1!")

# 使用 user_id 发送消息（自动匹配对应账户）
await yunhu_user.Send.Using("user_id_here").To("group", "group456").Text("Hello from user!")

# 不指定时使用第一个启用的账户
await yunhu_user.Send.To("user", "user123").Text("Hello from default account!")
```

> **提示：** 使用 `user_id` 时，系统会自动查找配置中匹配的账户。这在处理事件回复时特别有用，可以直接使用 `event["self"]["user_id"]` 来回复同一账户。

### 事件中的账户标识

接收到的事件会自动包含对应的用户ID信息：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu_user":
        # 获取当前登录用户ID
        my_user_id = event["self"]["user_id"]
        print(f"消息来自账户: {my_user_id}")
        
        # 使用相同账户回复消息
        yunhu_user = adapter.get("yunhu_user")
        await yunhu_user.Send.Using(my_user_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("回复消息")
```

### 日志信息

适配器会在日志中自动包含账户信息，便于调试和追踪：

```
[INFO] 账户 default (user1@example.com) 登录成功，用户ID: 12345678
[INFO] 账户 default WebSocket 监听任务已启动
[INFO] 账户 account2 (user2@example.com) 登录成功，用户ID: 87654321
```

### 管理接口

```python
# 获取所有账户信息
accounts = yunhu_user.accounts
# 返回格式: {"default": {"name": "default", "email": "...", "token": "...", "user_id": "...", ...}, ...}

# 检查账户是否启用
for account_name, account_config in yunhu_user._account_configs.items():
    print(f"{account_name}: enabled={account_config.enabled}")

# 通过账户名获取 HTTP 客户端
http_client = yunhu_user._get_http_client("default")

# 通过 user_id 查找账户
account_name = yunhu_user._get_account_by_user_id("12345678")
```

## API 调用

适配器提供 `call_api` 方法，支持直接调用平台 API：

```python
# 发送消息
result = await yunhu_user.call_api("/send", 
    target_type="group", 
    target_id="group_id",
    account_id="default",
    message={"text": "Hello", "msg_type": 1}
)

# 编辑消息
result = await yunhu_user.call_api("/edit",
    target_type="group",
    target_id="group_id",
    msg_id="msg_id",
    text="新内容",
    content_type="text"
)

# 撤回消息
result = await yunhu_user.call_api("/recall",
    target_type="group",
    target_id="group_id",
    msg_id="msg_id"
)

# 批量撤回消息
result = await yunhu_user.call_api("/recall_batch",
    target_type="group",
    target_id="group_id",
    msg_id_list=["msg_id_1", "msg_id_2"]
)

# 获取消息列表
result = await yunhu_user.call_api("/list",
    chat_id="group_id",
    chat_type=2,
    msg_count=10,
    msg_id=""
)

# 获取消息编辑记录
result = await yunhu_user.call_api("/list_edit_record",
    msg_id="msg_id",
    size=10,
    page=1
)

# 按钮事件报告
result = await yunhu_user.call_api("/button_report",
    chat_id="group_id",
    chat_type=2,
    msg_id="msg_id",
    user_id="user_id",
    button_value="button_value"
)
```

**支持的 API 端点：**

| 端点 | 说明 |
|------|------|
| `/send` | 发送消息 |
| `/edit` | 编辑消息 |
| `/recall` | 撤回消息 |
| `/recall_batch` | 批量撤回消息 |
| `/list` | 获取消息列表 |
| `/list_by_seq` | 通过序列获取消息 |
| `/list_by_mid_seq` | 通过消息ID和序列获取消息 |
| `/list_edit_record` | 获取消息编辑记录 |
| `/button_report` | 按钮事件报告 |
