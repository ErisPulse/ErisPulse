# Yunhu Platform Feature Documentation

YunhuAdapter is an adapter built on the Yunhu protocol, integrating all Yunhu functional modules and providing a unified interface for event handling and message operations.

---

## Document Information

- Corresponding Module Version: 4.7.0
- Maintainer: ErisPulse
- Last Updated: 2026-12-13

## Basic Information

- Platform Overview: Yunhu is an enterprise-level instant messaging platform
- Adapter Name: YunhuAdapter
- Multi-Account Support: Supports identifying and configuring multiple Yunhu bot accounts via bot_id
- Chainable Modifier Support: Supports chainable modifier methods such as `.Reply()`
- OneBot12 Compatibility: Supports sending OneBot12 formatted messages

## v5 Paradigm Update (4.4.0)

This adapter has completed alignment with the v5 paradigm (incremental upgrade, API compatible):

- **Official Service API Suite** (Api DSL extension methods): Edit message, batch send, message list, user/global dashboard, group member mute, remove group member, group message type control, group tag CRUD, user tagging
- **Standard keyboard segment** (cross-platform interaction component standard): {"type": "keyboard", "data": {"rows": [[{"label", "type": "callback|link", "data"}]]}} segment automatically converts to Yunhu buttons; .Buttons(rows) / .Keyboard(rows) modifiers accept generic structure (native structure is backward compatible)
- **Interaction Callback Standard Fields**: Button click/A2UI event includes standard fields interaction_id / button_data
- **spawn_background Task Assignment**: WS connection tasks use `runtime.spawn_background`
- **Framework Soft Dependency**: Runtime detects ErisPulse>=2.7.1 and prompts; version log output on startup

### Platform Extension Actions (call / Api Methods)

```python
from ErisPulse import sdk
yunhu = sdk.adapter.get("yunhu")

# Api methods (official server API)
await yunhu.Api.edit_message(msg_id, recv_id, "group", "text", {"text": "new content"})
await yunhu.Api.batch_send(["userId1", "userId2"], "text", {"text": "announcement"})
await yunhu.Api.get_message_list(group_id, "group", before=10)
await yunhu.Api.set_user_board(chat_id, "group", "dashboard content", expire_time=3600)
await yunhu.Api.dismiss_global_board()
await yunhu.Api.gag_group_member(group_id, user_id, 600)      # mute for 600 seconds, 0=unmute
await yunhu.Api.remove_group_member(group_id, user_id)
await yunhu.Api.set_group_msg_type_limit(group_id, "text,image")
await yunhu.Api.create_group_tag(group_id, "VIP", color="#FF5733")
await yunhu.Api.add_user_tag(group_id, user_id, "VIP")

# Button click callback (standard fields)
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_button(event):
    if event.get("platform") == "yunhu" and event.get("button_data"):
        data = event["button_data"]     # cross-platform unified value retrieval
        interaction_id = event["interaction_id"]
```

> Complete standard documentation is available at [Cross-Platform Interaction Component Standard](../standards/standardization-guide.md).

## v4.7.0 Official Open API Upgrade

This version aligns with the Yunhu official documentation v2's server API and event fields:

- **Official Group Query**: `get_group_list` (GET /bot/groups), `get_group_member_list` / `get_group_member_info` (GET /group/members, requires group owner/admin to enable member list authorization)
- **Official Robot Information**: `get_self_info` uses GET /bot/info (includes deactivated/banned status); obtaining bot_id on startup uses the official interface, empty group detection is only used as a fallback
- **Official Group Information**: `get_group_info` uses GET /group/info, returning permissions (allowEditGroupInfo, etc.), message type restrictions, and banned status
- **@ Notification**: Group message sending writes to `content.at` user ID list (users who are @ed receive notification)
- **Button Standardization**: Standardized button row output `text` / `actionType` (1 redirect, 2 copy, 3 click report); native `{text, actionType}` structure is passed through as-is
- **Content Types**: New article `yunhu_post`, audio/video call `yunhu_live`, and unknown type downgrade segment `yunhu_content`
- **Error Codes**: Platform 1002 → 10003; 1003/1004/1005/1007 → 34100 (message pass-through)
- **Media Limits**: Upload image limit 10MB, video/file limit 20MB; mute duration only accepts 0/600/3600/21600/43200/-1
- **Unrecognized Events**: Changed to `notice` + `detail_type="yunhu.unrecognized_event"` (no longer produces `type="unknown"`)

## Standardization Alignment (4.6.2)

This version completes adapter standardization alignment, response structure and error codes follow [API Response Specification](../standards/api-response.md).

### Account and Multi-Account Loop

- **Event Injection `self.account_id`** (internal account name): Events received carry the account name that generated the event, `event.reply()` will automatically route to the **account that received the event**, multi-account scenarios no longer require manual `Using(bot_id)`
- **`call_api` Dual Compatible Fields**: `account_id` (standard name) / `_account_id` (old name) can both specify the account, framework ApiDSL (`Api.Using(...)`) automatically adapts
- **`Send` Reads `send_context`** (event account fallback): When calling `Send` in the event handling context, it defaults to the originating account

### Error Code Specification

| retcode | Meaning | Description |
|---------|---------|-------------|
| 0 | Success | — |
| 33001 | Network Error | Network-related exceptions such as failed connection to Yunhu server |
| 34100 | Platform Failure | Yunhu returned failure; original response preserved in `yunhu_raw` |
| 10002 | Not Supported | Resource does not exist (robot/user/group does not exist) or standard action without corresponding platform capability |
| 10003 | Parameter Error | Missing or invalid parameters |

> **4.6.2 Changes**: After adapter completes `_platform`, `make_response` is automatically carried by framework `yunhu_raw`, platform failures uniformly return `34100`; "robot/user/group does not exist" is adjusted from `34001` to `10002` (resource does not exist).

### Response Structure Adjustment

Non-standard `self` fields at the top level of the original response are moved into `data.self_info` (including bot_id), with only standard fields and `yunhu_raw` at the top level:

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "self_info": {"user_id": "bot_id"},
    "messageInfo": {"msgId": "..."}
  },
  "message_id": "123456",
  "message": "",
  "yunhu_raw": {}
}
```

### Unknown Events No Longer Silently Discarded

Events from Yunhu that cannot be identified now produce `type="unknown"` events (with `detail_type` as the original event type, original data preserved in `yunhu_raw`) and output warning logs, allowing modules to investigate unhandled event types.

### Platform Extension Method Convention

Historical platform extension methods (`edit_message` / `batch_send` / `set_user_board` / `gag_group_member` / `create_group_tag`, etc.) remain available; **new platform extensions uniformly use `Api.call("yunhu.xxx", **params)`** (see "Platform Extension Actions" below).

---

## Supported Message Sending Types

All sending methods are implemented through chainable syntax, for example:
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("user", user_id).Text("Hello World!")
```

The supported sending types include:
- `.Text(text: str)`: Sends plain text messages.
- `.Html(html: str)`: Sends HTML formatted messages. `.HTML(html)` is an alias (consistent with standard Send method naming).
- `.Markdown(markdown: str)`: Sends Markdown formatted messages.
- `.MergeForward(nodes, title="Merged Chat Record")`: Sends merged forward messages (rendered as `<details>` collapsed HTML cards, sent via html channel).
- `.A2UI(text: str)`: Sends A2UI formatted messages.
- `.Image(file: bytes, stream: bool = False, filename: str = None)`: Sends image messages, supports streaming upload and custom filename.
- `.Video(file: bytes, stream: bool = False, filename: str = None)`: Sends video messages, supports streaming upload and custom filename.
- `.File(file: bytes, stream: bool = False, filename: str = None)`: Sends file messages, supports streaming upload and custom filename.
- `.Batch(target_ids: List[str], message: str, content_type: str = "text", **kwargs)`: Batch sends messages.
- `.Edit(msg_id: str, text: str, content_type: str = "text", buttons: List = None)`: Edits existing messages.
- `.Recall(msg_id: str)`: Recalls messages.
- `.Board(content: str, content_type: str = "text")`: Sends announcement dashboard. Scope inferred by `To()` (explicit target=local dashboard, no target=global dashboard). Chainable modifiers: `.Expire(duration)` relative expiration (seconds), `.ExpireAt(timestamp)` absolute expiration (second-level timestamp), `.ForMember(member_id)` group member dashboard; **automatically converts to cancel dashboard when content is empty**. Still compatible with old-style `Board("local", "announcement")` explicit scope syntax.
- `.DismissBoard()`: Cancels announcement dashboard. Scope similarly inferred by `To()`, supports `.ForMember(member_id)`; still compatible with old-style `DismissBoard("local")` syntax.
- `.Stream(content_type: str, content_generator: AsyncGenerator, **kwargs)`: Sends stream messages.

### Group Management Methods

All group management methods need to specify the group through chainable syntax, for example:
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("group", group_id).Kick(user_id)
```

- `.Kick(user_id: str)`: Removes group members. The bot needs `Allow to remove group members` permission.
- `.Ban(user_id: str, duration: int = 600)`: Mutes users. `duration` is the mute duration (seconds), 0 is unmute, -1 is permanent mute. The bot needs `Allow to mute users` permission.
- `.CreateTag(tag: str, color: str = None, desc: str = None, sort: int = None)`: Creates group tags. `color` format is #RRGGBB, `sort` smaller values are more prominent. The bot needs `Allow to control tag group` permission.
- `.EditTag(tag: str, new_tag: str = None, color: str = None, desc: str = None, sort: int = None)`: Edits group tags. Each parameter is optional, if not provided, it is not modified. The bot needs `Allow to control tag group` permission.
- `.DeleteTag(tag: str)`: Deletes group tags. The bot needs `Allow to control tag group` permission.
- `.GetTagList()`: Gets group tag list. Returns response data containing `list` array.
- `.AddUserTag(user_id: str, tag: str)`: Adds tags to users. The bot needs `Allow to control tag group` permission.
- `.RemoveUserTag(user_id: str, tag: str)`: Removes tags from users. The bot needs `Allow to control tag group` permission.
- `.SetMsgTypeLimit(types: str)`: Controls group message types. `types` is a comma-separated list of message type names (e.g., `"text,image,video"`), empty string means no restriction. The bot needs `Allow to modify group info` permission.

### Message Query Methods

To get the history message list of a specified session (user/group), you need to specify the target through chainable syntax, for example:
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

result = await yunhu.Send.To("group", group_id).GetMessages(before=10)
```

- `.GetMessages(message_id: str = None, before: int = None, after: int = None)`: Gets session history messages. Returns response data containing `list` array and `total` count.
  - `message_id`: Message ID (optional). If not filled, combined with `before` returns the most recent N messages.
  - `before`: Returns N messages before the specified message ID.
  - `after`: Returns N messages after the specified message ID.
  - > **Note:** At least one of `before` and `after` must be specified and greater than 0, otherwise the server will not return any messages.

Board scope is automatically inferred by `To()`:
- Specify `To(target_type, target_id)` → local dashboard (specified user/group)
- No `To()` specified → global dashboard

```python
# Local dashboard (expires relative after 60 seconds)
await yunhu.Send.To("group", group_id).Expire(60).Board("announcement", content_type="markdown")

# Group member dashboard (visible only to specified member)
await yunhu.Send.To("group", group_id).ForMember(user_id).Board("visible to you only")

# Absolute timestamp expiration
await yunhu.Send.To("group", group_id).ExpireAt(1785208268).Board("expires at specified time")

# Global dashboard
await yunhu.Send.Board("global announcement")

# Clear local dashboard (content empty → automatically cancels)
await yunhu.Send.To("group", group_id).Board("")
```

### Button Parameter Description

The `buttons` parameter is a nested list representing the layout and functionality of the buttons. Each button object contains the following fields:

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `text` | string | Yes | The text on the button |
| `actionType` | int | Yes | Action type: <br>`1`: Redirect URL<br>`2`: Copy<br>`3`: Click report |
| `url` | string | No | Used when `actionType=1`, indicating the target URL to redirect to |
| `value` | string | No | When `actionType=2`, this value is copied to the clipboard<br>When `actionType=3`, this value is sent to the subscriber |

Example:
```python
buttons = [
    [
        {"text": "Copy", "actionType": 2, "value": "xxxx"},
        {"text": "Click to redirect", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "Report event", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu.Send.To("user", user_id).Buttons(buttons).Text("Message with buttons")
```
> **Note:**
> - Only clicking the **report event** button will receive a push notification; neither **copy** nor **redirect URL** will receive a push notification.

### Chainable Modifier Methods (Can be Combined)

Chainable modifier methods return `self` and support chained calls, must be called before the final sending method:

- `.Reply(message_id: str)`: Replies to a specified message.
- `.At(user_id: str)`: @ mentions a specified user.
- `.AtAll()`: @ mentions all users.
- `.Buttons(buttons: List)`: Adds buttons.

### Chained Call Examples

```python
# Basic sending
await yunhu.Send.To("user", user_id).Text("Hello")

# Reply to a message
await yunhu.Send.To("group", group_id).Reply(msg_id).Text("Reply message")

# Reply + buttons
await yunhu.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("Message with reply and buttons")
```

### Group Management Examples

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# Remove group member
await yunhu.Send.To("group", group_id).Kick(user_id)

# Mute user for 10 minutes
await yunhu.Send.To("group", group_id).Ban(user_id, duration=600)

# Unmute
await yunhu.Send.To("group", group_id).Ban(user_id, duration=0)

# Permanent mute
await yunhu.Send.To("group", group_id).Ban(user_id, duration=-1)

# Create group tag
await yunhu.Send.To("group", group_id).CreateTag("VIP User", color="#FF5733", desc="VIP Member")

# Edit group tag
await yunhu.Send.To("group", group_id).EditTag("VIP User", new_tag="SVIP User", color="#33C4FF")

# Delete group tag
await yunhu.Send.To("group", group_id).DeleteTag("VIP User")

# Get group tag list
result = await yunhu.Send.To("group", group_id).GetTagList()

# Add tag to user
await yunhu.Send.To("group", group_id).AddUserTag(user_id, "VIP User")

# Remove tag from user
await yunhu.Send.To("group", group_id).RemoveUserTag(user_id, "VIP User")

# Set message type limit
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("text,image,video")

# Cancel message type limit
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("")
```

### Message Query Examples

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# Get the last 10 messages in the group (returns 10 messages)
result = await yunhu.Send.To("group", group_id).GetMessages(before=10)

# Get 10 messages before the specified message ID in the group (returns 11 messages)
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10)

# Get 10 messages before and after the specified message ID in the group (returns 21 messages)
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10, after=10)

# Get history messages in user session
result = await yunhu.Send.To("user", user_id).GetMessages(message_id="msg_xxx", before=10)
```

### OneBot12 Message Support

The adapter supports sending OneBot12 formatted messages, facilitating cross-platform message compatibility:

- `.Raw_ob12(message: List[Dict], **kwargs)`: Sends OneBot12 formatted messages.

```python
# Send OneBot12 formatted message
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu.Send.To("user", user_id).Raw_ob12(ob12_msg)

# Combined with chainable modifiers
ob12_msg = [{"type": "text", "data": {"text": "Reply message"}}]
await yunhu.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

## Standard API Actions (ApiDSL)

> [!NOTE]
> This feature requires ErisPulse **2.7.0+** and YunhuAdapter **4.3.0+**.

In addition to `Send` chainable sending, the adapter also provides an `Api` internal class, exposing OneBot12 standard API actions and Yunhu platform extension actions. All methods return standard response format.

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# Information query (get_self_info/get_group_info/get_group_list use official open API; get_user_info uses public web API)
result = await yunhu.Api.get_self_info()              # Robot's own information (including banned status)
result = await yunhu.Api.get_user_info("7058262")     # Any user's information (public web API)
result = await yunhu.Api.get_group_info("635409929")  # Group information (including robot permissions)
result = await yunhu.Api.get_group_list()             # List of groups the robot is in
result = await yunhu.Api.get_group_member_list("635409929")  # Group members (requires authorization)
result = await yunhu.Api.get_status()                 # Running status
result = await yunhu.Api.get_version()                # Version information

# File operations
result = await yunhu.Api.upload_file(type="path", name="a.png", path="./a.png")
result = await yunhu.Api.get_file("https://chat-file.jwznb.com/xxx")

# Recall message (requires additional chat_id + chat_type)
await yunhu.Api.delete_message("msg_id", chat_id="123", chat_type="group")

# Multi-account: Specify Bot account
info = await yunhu.Api.Using("bot1").get_self_info()
```

### Supported Standard Actions

| Method | Description | Data Source |
|--------|-------------|-------------|
| `get_self_info()` | Robot's own information | Official open API (GET /bot/info; fails back to public web API) |
| `get_user_info(user_id)` | User information (any user can be queried) | Public web API (user/homepage) |
| `get_group_info(group_id)` | Group information (data/permissions/banned/status/message type restrictions) | Official open API (GET /group/info) |
| `get_group_list(page=1, size=20)` | List of groups the robot is in | Official open API (GET /bot/groups) |
| `get_group_member_list(group_id, page=1, size=100)` | List of group members (requires member list authorization) | Official open API (GET /group/members) |
| `get_group_member_info(group_id, user_id)` | Single group member information (scanned and matched by pagination) | Official open API (GET /group/members) |
| `upload_file(*, type, name, ...)` | Upload file (image/video/file, image 10MB, video/file 20MB limit); `call_api("upload_file", ...)` same routing | Bot open API |
| `get_file(file_id)` | Get file (file_id is URL, automatically carries Referer for download and returns base64); `call_api("get_file", ...)` same routing | Proxy download |
| `delete_message(message_id, *, chat_id, chat_type)` | Recall message | Bot open API (/bot/recall) |
| `get_status()` | Running status (local response) | Adapter local |
| `get_version()` | Version information (local response) | Adapter local |
| `get_supported_actions()` | List of supported action names (local response, not dependent on account and network); `call_api("get_supported_actions")` same | Adapter local |

#### Action Declaration (`get_supported_actions`)

data is a sorted list of action names, only listing standard actions implemented on the adapter side:

`delete_message` / `get_file` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `get_self_info` / `get_status` / `get_supported_actions` / `get_user_info` / `get_version` / `upload_file`

- `delete_message` requires additional `chat_id` + `chat_type` (missing returns 10003); `upload_file` automatically determines image/video/file category
- Unimplemented standard actions (see next section) return 10002 locally before account parsing and network, not included in declaration
- Platform endpoints (such as `/bot/send`) and `yunhu.*` extension actions pass through open API, not included in declaration
- `send_message` is sent via Send DSL, not included in `call_api` action declaration; `call_api("send_message")` direct call returns 10002

#### Media Messages and Anti-Stealing (4.6.3)

Yunhu media CDN (`chat-img.jwznb.com` etc.) enables **Referer anti-stealing**: direct `GET` always returns `403`, must carry `Referer: https://im.jwzhd.com/`.

- When receiving media messages (image/video/file), the event's media segment's `data.headers.Referer` already includes this value; modules downloading manually should carry this header
- Or directly use `call_api("get_file", file_id=<url>)`, the adapter proxies the download and returns base64 (automatically handles anti-stealing)

```python
seg = event["message"][0]          # {"type": "image", "data": {...}}
img = await bot.call_api("get_file", file_id=seg["data"]["url"])
raw_bytes = base64.b64decode(img["data"]["base64"])
```

> **Note**: `get_user_info` is implemented through **non-official public web API** (chat-web-go.jwzhd.com); `get_self_info` / `get_group_info` have switched to official open API; `get_self_info` fails back to public web API. Failures uniformly return standard error responses.

### Unsupported Standard Actions

The following standard actions do not have corresponding API in Yunhu, returning `retcode=10002` (unsupported operation) when called:
- `get_friend_list` (Bot open API's "robot user list" is still pending launch)
- `set_group_name` / `leave_group`
- Guild system actions: `get_guild_info` / `get_guild_list` / `set_guild_name` / `get_guild_member_info` / `get_guild_member_list` / `leave_guild` / `get_channel_info` / `get_channel_list` / `set_channel_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel`
- Meta-action `get_latest_events`
- `send_message` (only `call_api` direct call; send via Send DSL)
- `upload_file_fragmented` / `get_file_fragmented` (including prepare/transfer/finish phase methods; Yunhu has no fragmented transmission interface)

### Platform Extension Actions

Call Yunhu-specific actions via `Api.call("yunhu.xxx", **params)` (parameters use OB12-style naming, adapter automatically translates to Yunhu fields):

| Extension Action | Description | Equivalent Send Method |
|------------------|-------------|------------------------|
| `yunhu.recall` | Recall message (msg_id, chat_id, chat_type) | `Send.To(...).Recall(msg_id)` |
| `yunhu.kick` | Remove group member (group_id, user_id) | `Send.To("group", g).Kick(uid)` |
| `yunhu.ban` | Mute (group_id, user_id, duration) | `Send.To("group", g).Ban(uid, duration)` |
| `yunhu.unban` | Unmute (group_id, user_id) | `Send.To("group", g).Ban(uid, duration=0)` |
| `yunhu.tag.create/edit/delete/list` | Group tag CRUD (group_id, ...) | `Send.To("group", g).CreateTag(...)` etc. |
| `yunhu.tag.relate` / `yunhu.tag.relate_cancel` | Add/remove user tag | `Send.To("group", g).AddUserTag(...)` etc. |
| `yunhu.set_member_title` / `yunhu.unset_member_title` | **Member title semantic alias** (tag ≈ title, internally mapped to tag.relate) | — |
| `yunhu.msg_type_limit` | Group message type limit (group_id, type) | `Send.To("group", g).SetMsgTypeLimit(...)` |
| `yunhu.get_messages` | Get history messages (chat_id, chat_type, message_id?, before?, after?) | `Send.To(...).GetMessages(...)` |
| `yunhu.bot_info` | Public bot-info query (bot_id) | — |
| `yunhu.user_homepage` | Public user homepage query (user_id) | — |

```python
# Platform extension example
await yunhu.Api.call("yunhu.kick", group_id="123", user_id="456")
await yunhu.Api.call("yunhu.set_member_title", group_id="123", user_id="456", title="VIP")
result = await yunhu.Api.call("yunhu.get_messages", chat_id="123", chat_type="group", before=10)
```

> **Tags and Titles**: Yunhu's "tag" semantics are equivalent to OneBot12 group member `title`. `yunhu.set_member_title` is a native semantic alias of `yunhu.tag.relate`, both internally mapped to the same endpoint. In group message events, the sender's role is mapped from `senderUserLevel` to the standard `role` field (owner/admin/member).

## Send Method Return Values

All send methods return a Task object, which can be awaited to get the send result. The return result follows the ErisPulse adapter standard return specification:

```python
{
    "status": "ok",           // Execution status
    "retcode": 0,             // Return code
    "data": {...},            // Response data (self_info contains bot_id, see "Response Structure Adjustment")
    "message_id": "123456",   // Message ID
    "message": "",            // Error message
    "yunhu_raw": {...}        // Original response data
}
```

> **4.6.2 Change**: The non-standard `self` field at the top level of the original response has been moved into `data.self_info`. To get bot_id, use `result["data"]["self_info"]["user_id"]` instead.

## Unique Event Types

Platform-specific features should be used only after checking `platform=="yunhu"`.

### Core Differences

1. Unique event types:
    - Forms (such as form commands): `yunhu_form`
    - Emoji/pack message segments: `yunhu_expression`
    - Article message segment: `yunhu_post` (`post_id/post_title/post_content/post_content_type`)
    - Audio/video call message segment: `yunhu_live` (`live_video/live_audio`)
    - Button click: `yunhu_button_click`
    - A2UI button click: `yunhu_a2ui_button`
    - Robot settings: `yunhu_bot_setting`
    - Quick menu: `yunhu_shortcut_menu`
    - Unrecognized events: `notice` + `detail_type="yunhu.unrecognized_event"` (original type in `yunhu_raw_type`)
    - Unrecognized message types: `yunhu_content` message segment (original content preserved)
2. Standard field extension (4.3.0+):
    - Message events add standard `role` field (mapped from Yunhu `senderUserLevel` to `owner`/`admin`/`member`)
    - Add `user_avatar` field (sender's avatar URL)
3. Extension fields:
    - All unique fields are prefixed with `yunhu_`
    - Original data is preserved in `yunhu_raw` field
    - In private chat, `self.user_id` represents the bot ID

### Special Field Examples

```python
# Form command
{
  "type": "message",
  "detail_type": "private",
  "yunhu_command": {
    "name": "Form command name",
    "id": "Command ID",
    "form": {
      "Field ID1": {
        "id": "Field ID1",
        "type": "input/textarea/select/radio/checkbox/switch",
        "label": "Field label",
        "value": "Field value"
      }
    }
  }
}

# Button event
{
  "type": "notice",
  "detail_type": "yunhu_button_click",
  "user_id": "User ID who clicked the button",
  "user_nickname": "User nickname",
  "message_id": "Message ID",
  "yunhu_button": {
    "id": "Button ID (empty if platform does not provide)",  // Platform does not provide ID
    "value": "Button value",
    "msg_id": "Message ID",
    "recv_id": "Recipient ID",
    "recv_type": "Recipient type"
  }
}

# A2UI button event
{
  "type": "notice",
  "detail_type": "yunhu_a2ui_button",
  "user_id": "User ID who operated",
  "user_nickname": "User nickname",
  "message_id": "Message ID",
  "yunhu_a2ui": {
    "recv_id": "Recipient ID",
    "recv_type": "Recipient type",
    "action_name": "Action name",
    "source_component_id": "Source component ID",
    "form_context": {},
    "interaction_json": "Interaction data JSON string"
  }
}

### Button Click Event Handling Example

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    """Handle Yunhu notice events

    Use the generic on_notice() decorator to handle all notice events,
    then distinguish different types of notices by detail_type
    event.reply() will automatically reply through the Yunhu platform
    """

# Check if it is a button click event
    if event.get("detail_type") == "yunhu_button_click":
        user_id = event.get_user_id()
        user_nickname = event.get_user_nickname()
        button_value = event.get("yunhu_button", {}).get("value", "")

        print(f"User {user_nickname}({user_id}) clicked the button: {button_value}")

# Use event.reply() to automatically reply (will automatically choose the correct sending method based on the platform)
        if button_value == "confirm":
            await event.reply("You clicked the confirm button!")
        elif button_value == "cancel":
            await event.reply("Operation canceled")
        else:
            await event.reply(f"Received your selection: {button_value}")

# Handle quick menu event
    elif event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get("yunhu_menu", {}).get("id", "")
        await event.reply(f"Triggered quick menu: {menu_id}")

# Handle robot setting change
    elif event.get("detail_type") == "yunhu_bot_setting":
        settings = event.get("yunhu_setting", {})
        await event.reply(f"Settings updated: {settings}")

# Handle A2UI button event
    elif event.get("detail_type") == "yunhu_a2ui_button":
        a2ui = event.get("yunhu_a2ui", {})
        action_name = a2ui.get("action_name", "")
        form_context = a2ui.get("form_context", {})
        await event.reply(f"A2UI operation: {action_name}, form data: {form_context}")
```

### Sending Message with Buttons Using Chain Calls

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

buttons = [
    [
        {"text": "Confirm", "actionType": 3, "value": "confirm"},
        {"text": "Cancel", "actionType": 3, "value": "cancel"},
        {"text": "View Details", "actionType": 1, "url": "http://example.com/detail"}
    ]
]

# Send message with buttons to group
await yunhu.Send.To("group", "123456").Buttons(buttons).Text("Please confirm the following operation")

# Send message with buttons to private chat with user
await yunhu.Send.To("user", "789").Buttons(buttons).Text("Please select your preference settings")
```

### Sending A2UI Message

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

# Send A2UI message
await yunhu.Send.To("user", user_id).A2UI("A2UI interactive card content")
```

# Robot Settings
{
  "type": "notice",
  "detail_type": "yunhu_bot_setting",
  "group_id": "Group ID (may be empty)",
  "user_nickname": "User nickname",
  "yunhu_setting": {
    "Setting Item ID": {
      "id": "Setting Item ID",
      "type": "input/radio/checkbox/select/switch",
      "value": "Setting value"
    }
  }
}

# Quick Menu
{
  "type": "notice",
  "detail_type": "yunhu_shortcut_menu",
  "user_id": "User ID who triggered the menu",
  "user_nickname": "User nickname",
  "group_id": "Group ID (if group chat)",
  "yunhu_menu": {
    "id": "Menu ID",
    "type": "Menu type (integer)",
    "action": "Menu action (integer)"
  }
}
```

## Event Mixin Extension Methods

The adapter registers the following platform-specific methods, available only when `platform == "yunhu"`:

| Method | Return Type | Description |
|--------|-------------|-------------|
| `get_raw_event()` | `dict` | Get raw Yunhu event data (`yunhu_raw`) |
| `get_sender_level()` | `str` | Sender's original Yunhu level (owner/administrator/member/unknown) |
| `get_sender_role()` | `str` | Sender's OneBot12 standard role (owner/admin/member) |
| `get_sender_title()` | `str` | Sender's title (standard `title` field accessor, reserved) |
| `get_sender_avatar()` | `str` | Sender's avatar URL |
| `get_command()` | `dict` | Command data (only for command message events, `yunhu_command`) |
| `get_button_value()` | `str` | Button click event's value (`yunhu_button.value`) |
| `get_a2ui_action()` | `str` | A2UI button event's actionName |
| `get_a2ui_form_context()` | `dict` | A2UI button event's form context |
| `get_menu_id()` | `str` | Quick menu event ID (`yunhu_menu.id`) |
| `get_setting()` | `dict` | Robot setting event's setting data (`yunhu_setting`) |
| `is_command_message()` | `bool` | Whether it is a command message |
| `is_button_click()` | `bool` | Whether it is a button click event |
| `is_a2ui_button()` | `bool` | Whether it is an A2UI button event |

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    if event.get("platform") != "yunhu":
        return

    if event.is_button_click():
        value = event.get_button_value()
        await event.reply(f"You clicked the button: {value}")

    if event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get_menu_id()
```

## Extension Field Explanation

- All unique fields are prefixed with `yunhu_` to avoid conflicts with standard fields
- Original data is preserved in the `yunhu_raw` field for access to complete raw data from the Yunhu platform
- `self.user_id` represents the bot ID (obtained from the bot_id in the configuration)
- Form commands provide structured data through the `yunhu_command` field
- Button click events provide button-related information through the `yunhu_button` field
- A2UI button events provide A2UI interaction-related information through the `yunhu_a2ui` field
- Robot setting changes provide setting item data through the `yunhu_setting` field
- Quick menu operations provide menu-related information through the `yunhu_menu` field
- Emoji/pack message segments provide sticker data through the `yunhu_expression` message segment (sticker_id, sticker pack ID, image size, etc.)

### Emoji/Pack Message Segment (yunhu_expression)

When users send emojis or stickers, the message segment type is `yunhu_expression`:

```json
{
  "type": "yunhu_expression",
  "data": {
    "sticker_id": "35154",
    "sticker_pack_id": "1670",
    "expression_id": "0",
    "image_name": "sticker/fabb9077f2ba302402ea871cab3686ad7a3fc52c.gif",
    "width": 500,
    "height": 500
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `sticker_id` | string | Unique sticker identifier |
| `sticker_pack_id` | string | Sticker pack ID |
| `expression_id` | string | Expression ID |
| `image_name` | string | Path to the expression image file |
| `width` | int | Image width (optional) |
| `height` | int | Image height (optional) |

Example usage:
```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event.get_platform() == "yunhu":
        for segment in event.get("message", []):
            if segment.get("type") == "yunhu_expression":
                data = segment["data"]
                print(f"Received emoji: sticker_id={data['sticker_id']}, pack ID={data['sticker_pack_id']}")
```

---

## Multi-Bot Configuration

### Configuration Explanation

The Yunhu adapter supports configuring and running multiple Yunhu robot accounts simultaneously.

```toml
# config.toml
[Yunhu_Adapter.accounts.bot1]
token = "your_bot1_token"  # Robot token (required)
mode = "ws"  # Reception mode (optional, default "ws", options: "ws", "webhook")
webhook_path = "/webhook/bot1"  # Webhook path (optional, default "/webhook", used in webhook mode)
enabled = true  # Whether to enable (optional, default true)

[Yunhu_Adapter.accounts.bot2]
token = "your_bot2_token"  # Second robot's token
webhook_path = "/webhook/bot2"  # Independent webhook path
enabled = true
```

**Configuration Item Explanation:**
- `token`: Yunhu platform-provided API token (required)
- `mode`: Reception mode (optional, default `"ws"`, options `"ws"`, `"webhook"`)
- `webhook_path`: HTTP path for receiving Yunhu events (optional, default `"/webhook"`, used only in webhook mode)
- `enabled`: Whether to enable the account (optional, default `true`)

**Important Notes:**
1. The robot ID in the Yunhu platform is automatically detected at runtime, no need to specify it in the configuration
2. In webhook mode, each bot should have an independent `webhook_path` to receive its own webhook events
3. When configuring webhooks on the Yunhu platform, please configure corresponding URLs for each bot, for example:
   - Bot1: `https://your-domain.com/webhook/bot1`
   - Bot2: `https://your-domain.com/webhook/bot2`

### Using Send DSL to Specify Bot

You can use the `Using()` method to specify which bot to use for sending messages. This method supports two types of parameters:
- **Account Name**: The name of the bot in the configuration (e.g., `bot1`, `bot2`)
- **bot_id**: The `bot_id` value in the configuration

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# Send messages using account name
await yunhu.Send.Using("bot1").To("user", "user123").Text("Hello from bot1!")

# Send messages using bot_id (automatically matches the corresponding account)
await yunhu.Send.Using("30535459").To("group", "group456").Text("Hello from bot!")

# Send messages without specifying, using the first enabled bot
await yunhu.Send.To("user", "user123").Text("Hello from default bot!")
```

> **Tip:** When using `bot_id`, the system will automatically find the matching account in the configuration. This is especially useful when handling event replies, where you can directly use `event["self"]["user_id"]` to reply to the same account.

### Bot Identifier in Events

Events received will automatically include the `bot_id` information (4.6.2 onwards, also injects the internal account name `self.account_id`):

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu":
        # Get the robot ID that triggered the event
        bot_id = event["self"]["user_id"]
        account_id = event["self"].get("account_id", "")  # Internal account name (e.g., bot1)
        print(f"Message from Bot: {bot_id} (Account: {account_id})")

        # 4.6.2 onwards, event.reply() automatically routes to the receiving account, direct reply is possible
        await event.reply("Reply message")

        # Still can explicitly specify the account to send
        yunhu = adapter.get("yunhu")
        await yunhu.Send.Using(bot_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("Reply message")
```

> **Tip:** `call_api` supports dual-compatible account fields: `account_id` (standard name) and `_account_id` (old name), framework ApiDSL's `Using()` and event account fallback (`send_context`) automatically adapt.

### Log Information

The adapter automatically includes `bot_id` information in logs, facilitating debugging and tracking:

```
[INFO] [yunhu] [bot:30535459] Received private message from user user123
[INFO] [yunhu] [bot:12345678] Message sent successfully, message_id: abc123
```

### Management Interface

```python
# Get all account information
bots = yunhu.bots

# Check if account is enabled
bot_status = {
    bot_name: bot_config.enabled
    for bot_name, bot_config in yunhu.bots.items()
}

# Dynamically enable/disable account (requires adapter restart)
yunhu.bots["bot1"].enabled = False
```

### Old Configuration Compatibility

Old `[Yunhu_Adapter.bots.*]` configuration (including `bot_id` field) will be automatically migrated to `accounts` format (`bot_id` has been changed to runtime auto-detection, the value in the configuration will be ignored); it is recommended to migrate to the new format as soon as possible.