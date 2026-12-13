# Adapter Standardization Conversion Specification

> [!TIP]
> **When to read this**: When you are converting native platform events into OneBot12 standard events in your adapter — confirm required fields, message segment structure, extension field naming (`{platform}_` prefix), and session type inference. Skip if not needed.

## 1. Core Principles

1. **Standard and Extension Separation**: OneBot12 base fields follow the original specification; ErisPulse shared extensions and platform extensions must not be marked as OneBot12 standards.
2. **Explicit Extensions**: Existing platform extensions retain published names; new extensions are recommended to use OneBot12's `<prefix>.` naming, with declaration requirements detailed in [Standardization Guide](standardization-guide.md#3-standardization-workflow-how-new-capabilities-enter-the-standard).
3. **Data Integrity**: Original event data is saved via deep copy in `{platform}_raw`, and original event type is saved in `{platform}_raw_type`. These two fields are part of ErisPulse conventions.
4. **Time Uniformity**: Event time is a Unix timestamp in seconds, preserving decimal precision; platform millisecond times are converted by the converter, without fixed truncation to integer.
5. **Platform Uniformity**: ErisPulse's top-level `platform` matches the platform identifier registered by the adapter; OB12's robot platform identifier is located in `self.platform`.

## 2. Standard Field Requirements

### 2.1 Basic Fields
| Field | Type | Description |
|------|------|------|
| id | string | Unique identifier for all events, not equivalent to message ID |
| time | float64 | Unix timestamp for all events, in seconds, allowing decimal precision |
| type | string | Must be one of `meta`, `message`, `notice`, or `request` |
| detail_type | string | Must be the detailed type for all events; only message events are interpreted by session type |
| sub_type | string | Must be the sub-type for all events; empty string if no细分 |
| self | object | Robot self-identification for OB12 non-meta events; provided according to specific definitions for meta events |
| self.platform | string | Robot platform name in self object |
| self.user_id | string | Robot user ID in self object |
| platform | string | Top-level extension field used by ErisPulse routing, not an OB12 base field |

`BaseConverter.build_base_event()` generates the common skeleton and empty `sub_type`; subclasses must still fill in `type`, `detail_type`, and specific event fields. It is not a validator for complete events. Since 2.13, default time retains decimal precision, and original events are saved via deep copy.

> **Account Extension Boundary**: `self.account_id` is an ErisPulse account routing extension, not a replacement for OB12 non-meta event's `self.user_id` field; if the platform has not provided a user identifier, keep it as an empty string, and provide account routing information as per §6.6.

**detail_type Specification**:
- OB12 standard message types are `private`, `group`, `channel`.
- `user`, `guild`, `thread` are ErisPulse accepted extension types, not OB12 standard message types.
- `notice` / `request` use their respective event semantic types, not always fill session types; refer to §9 and [Session Type Standard](session-types.md).

### 2.2 Message Event Fields
| Field | Type | Description |
|------|------|------|
| message_id | string | Message ID (OneBot12 base standard required field, adapter must produce event top-level) |
| message | array | Array of message segments |
| alt_message | string | Alternative text for message segments |
| user_id | string | User ID |
| user_nickname | string | User nickname (optional) |

### 2.3 Notice Event Fields
| Field | Type | Description |
|------|------|------|
| user_id | string | User ID |
| user_nickname | string | User nickname (optional) |
| operator_id | string | Operator ID (optional) |

### 2.4 Request Event Fields

The following are extension contracts used by ErisPulse Request DSL; OB12 defines the `request` basic type, not the generic friend/group request actions.

| Field | Type | Description |
|------|------|------|
| user_id | string | User ID |
| user_nickname | string | User nickname (optional) |
| comment | string | Request comment (optional) |
| request_id | string | Request identifier (strongly recommended, used for approve/reject request operations) |

**`request_id` Field Explanation**:
- `request_id` is the unique operation identifier for request events, used to execute approve/reject operations via `Request` DSL
- When converting request events, adapters should map the platform-native request identifier to this field
- If the platform itself does not have a request ID, adapters should generate a unique identifier (such as a hash based on timestamp + user ID)
- When `request_id` is missing, `event.approve()` / `event.reject()` will throw `ValueError`

## 3. Event Format Examples

### 3.1 Message Event (message)
```json
{
  "id": "1234567890",
  "time": 1752241223,
  "type": "message",
  "detail_type": "group",
  "sub_type": "",
  "message_id": "message_123",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "message": [
    {
      "type": "text",
      "data": {
        "text": "抽奖 超级大奖"
      }
    }
  ],
  "alt_message": "抽奖 超级大奖",
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "yunhu_raw": {},
  "yunhu_raw_type": "message.receive.normal",
  "yunhu_command": {
    "name": "抽奖",
    "args": "超级大奖"
  }
}
```

### 3.2 Notice Event (notice)
```json
{
  "id": "1234567891",
  "time": 1752241224,
  "type": "notice",
  "detail_type": "group_member_increase",
  "sub_type": "",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "operator_id": "",
  "yunhu_raw": {},
  "yunhu_raw_type": "bot.followed"
}
```

### 3.3 Request Event (request)
```json
{
  "id": "1234567892",
  "time": 1752241225,
  "type": "request",
  "detail_type": "friend",
  "sub_type": "",
  "platform": "onebot11",
  "self": {
    "platform": "onebot11",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "comment": "请加好友",
  "request_id": "req_abc123",
  "onebot11_raw": {},
  "onebot11_raw_type": "request"
}
```

## 4. Message Segment Standard

### 4.1 Standard Message Segments

Standard message segments **do not require** platform prefixes.

| Type | Description | data Field |
|------|------|----------|
| `text` | Plain text | `text: str` |
| `image` | Image | `file_id: str` |
| `voice` | Voice (sound recorded on the spot, different from `audio`) | `file_id: str` |
| `audio` | Audio (music file that can be played directly, different from `voice`) | `file_id: str` |
| `video` | Video | `file_id: str` |
| `file` | File | `file_id: str` |
| `mention` | @User | `user_id: str` |
| `mention_all` | @All Members | `data: {}`, do not omit the data object |
| `reply` | Reply | `message_id: str`, `user_id: str` (the original sender of the reply, user_id can be omitted when sending) |
| `location` | Location | `latitude: float`, `longitude: float`, `title: str`, `content: str` |

`face` (`id: str`) and `keyboard` (`rows: list[list[button]]`, see §4.1.1) are ErisPulse shared extension segments, not OneBot12 base message segments; existing segment names remain unchanged.

> **Convenience interface ≠ protocol field**: `file` (URL / local path / bytes), `url`, `filename`, `mention.data.user_name` belong to ErisPulse or platform extensions. `BaseConverter.image(file)` currently generates `data.file` direct transmission form, does not automatically register OB12 file resources; when outputting OB12 media segments, use `file_id`, whose parseability is guaranteed by the adapter's file action implementation. The framework has no unified default file resource backend yet, see [API Action Standard §3.5](api-action-spec.md#35-file-resource-operations).

**Media segment `file` field format** (sending direction, `image` / `audio` / `video` / `file` generic):

| Form | Example | Adapter Requirement |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/a.png` | **Must** accept |
| Local file path | `/tmp/a.png`, `C:\tmp\a.png` | **Must** accept |
| Binary data | `bytes` | **Must** accept |
| `file://` URI / Base64 / Data URI | `file:///tmp/a.png`, `data:image/png;base64,...` | **Should** accept |

> Complete media sending protocol (form determination order, filename derivation, capability degradation ladder) is detailed in [Sending Method Specification §2.1](send-method-spec.md#21-media-message-sending-protocolimage--voice--video--file).

**Field Direction Semantics**:

- `file`: **Sending direction** content source (the above forms); **Receiving direction** filled by adapter with platform retrievable forms (usually a downloadable URL, or a resource identifier available for `get_file`-like actions)
- `url`: Receiving direction platform backlink (adapter should fill as much as possible when converting platform events, for module direct use); sending direction can be omitted
- `filename`: `file` segment filename (sending direction optional, default adapter derives according to [Sending Method Specification §2.1.3](send-method-spec.md); receiving direction **should** fill platform original filename)

```json
{
  "type": "text",
  "data": {
    "text": "Hello World"
  }
}
```

### 4.1.1 Keyboard/Inline Keyboard Segment (Cross-platform Universal)

Buttons/inline keyboards have corresponding capabilities on multiple platforms (Telegram / Yunhu / QQBot / Kook / Discord, etc.), belonging to **ErisPulse cross-platform shared extension**, retaining the existing `keyboard` segment name, not included in OB12 base. Adapters should convert this segment into platform-native structures; platform-native extension segments (such as `telegram_inline_keyboard`) continue to be transparently passed.

```json
{
  "type": "keyboard",
  "data": {
    "rows": [
      [
        {"label": "Option A", "type": "callback", "data": "vote:A"},
        {"label": "Official Site", "type": "link", "data": "https://example.com"}
      ]
    ]
  }
}
```

**Field Description**:

| Field | Type | Required | Description |
|------|------|------|------|
| `rows` | 2D array | Yes | Each sub-array is a row of buttons |
| `rows[][].label` | str | Yes | Button display text |
| `rows[][].type` | str | Yes | `callback` (click back data) / `link` (jump to URL) |
| `rows[][].data` | str | Yes | Callback data (type=callback) or jump address (type=link) |
| `rows[][].*` | Any | No | Platform-specific optional fields (e.g., `web_app`, `menus`), adapter maps or ignores according to capability |

**Adapter Conversion Reference** (full mapping and interaction callback event standards are detailed in [Cross-platform Interaction Component Standard](standardization-guide.md)):

| Platform | Standard Segment → Platform Native |
|------|------------------|
| Telegram | `inline_keyboard`: `[{text, callback_data \| url}]` |
| Yunhu | `buttons`: `[{label, action_type: 2=callback \| 1=jump, ...}]` |
| QQBot | `keyboard.content.rows`: `[{label, type: 2=callback \| 0=jump, data}]` (requires markdown type message) |
| Kook | Card action-group module |
| Discord | Components: `action_row` + `buttons` (custom_id/url) |

### 4.2 Platform Extension Message Segments

Platform-specific message segments require adding platform prefixes:

```json
// Yunhu - Form
{"type": "yunhu_form", "data": {"form_id": "123456", "form_name": "Registration Form"}}

// Telegram - Sticker
{"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA...", "emoji": "😂"}}
```

**Extension Message Segment Requirements**:
1. **Fields inside data do not have prefixes**: `{"type": "yunhu_form", "data": {"form_id": "..."}}` instead of `{"type": "yunhu_form", "data": {"yunhu_form_id": "..."}}`
2. **Provide fallback solutions**: Modules may not recognize extension message segments; adapters should provide text alternatives in `alt_message`
3. **Complete documentation**: Each extension message segment must be documented in the adapter, explaining `type`, `data` structure, and usage scenarios

## 5. Handling Unknown Events

For unrecognized and unmapable original events, you can record diagnostics and return `None`; do not add `type="unknown"`. If you need to report extension notifications, use `type="notice"`, declare extension semantics in `detail_type`, and retain necessary fields:

```json
{
  "id": "1234567893",
  "time": 1752241223.125,
  "type": "notice",
  "detail_type": "yunhu.unrecognized_event",
  "sub_type": "",
  "platform": "yunhu",
  "self": {"platform": "yunhu", "user_id": "bot_123"},
  "yunhu_raw": {"type": "special_event"},
  "yunhu_raw_type": "special_event"
}
```

The extension notification name here is only an example; it needs to be declared and implemented by the adapter, and the framework will not generate it automatically.

---

## 6. Extension Naming Convention

OneBot12 recommends extension names with `<prefix>.` prefix, where the prefix format is `[_a-z]+`, but not all extensions are required to have a prefix. ErisPulse's published `{platform}_` fields and message segments continue to consume existing names without mechanical renaming; new extensions are recommended to use dot notation, and names, versions, and compatibility ranges should be published with the adapter.

The dot in naming is part of the complete key name, for example, `event.get("telegram.topic_id")`, not indicating nested property access. Adding extra parameters to standard segments and defining new extension segments are different cases: the former recommends parameters with prefixes, and the latter's `data` field can be named independently, but must not use top-level parameter names `type`.

### 6.1 Field Naming

**Existing Field Convention**: `{platform}_{field_name}`

```
Platform Prefix    Field Name            Full Field Name
────────    ───────          ──────────
yunhu       command           yunhu_command
telegram    sticker_file_id   telegram_sticker_file_id
onebot11    anonymous         onebot11_anonymous
email       subject           email_subject
```

**Requirements**:
- `platform` must exactly match the platform name registered by the adapter (case-sensitive)
- `field_name` uses `snake_case` naming
- Double underscores `__` are prohibited (reserved by Python)
- Prohibited from using the same name as standard fields (such as `type`, `time`, `message`, etc.)

### 6.2 Message Segment Type Naming

**Existing Message Segment Convention**: `{platform}_{segment_type}`; new extension segments are recommended to use `<prefix>.<segment_type>`.

Standard message segment types (`text`, `image`, `audio`, `video`, `mention`, `reply`, etc.) **must not** add platform prefixes. Only platform-specific message segment types need to add prefixes.

### 6.3 Raw Data Field Naming

The following field names are **reserved fields**, all adapters must follow:

| Reserved Field | Type | Description |
|---------|------|------|
| `{platform}_raw` | `any` | Deep copy of original platform event data |
| `{platform}_raw_type` | `string` | Platform original event type identifier |

**Requirements**:
- `{platform}_raw` must be a deep copy of the original data, not a reference
- `{platform}_raw_type` must be a string, even if the platform uses a numeric type, it must be converted to a string
- These two fields must exist in all events (if not available, use `null` and empty string `""`)

### 6.4 Platform-Specific Field Examples

```json
{
  "yunhu_command": {
    "name": "抽奖",
    "args": "超级大奖"
  },
  "yunhu_form": {
    "form_id": "123456"
  },
  "telegram_sticker": {
    "file_id": "CAACAgIAAxkBAA..."
  }
}
```

### 6.5 Nested Extension Fields

Extension fields can be simple values or nested objects:

```json
{
  "telegram_chat": {
    "id": 123456,
    "type": "supergroup",
    "title": "My Group"
  },
  "telegram_forward_from": {
    "user_id": "789",
    "user_name": "ForwardUser"
  }
}
```

**Nested Field Requirements**:
- Top-level keys must have platform prefixes
- Nested internal fields **do not add** platform prefixes
- Nested depth is recommended not to exceed 3 layers

### 6.6 `self` Field Extension

The standard required fields in the `self` object (`platform`, `user_id`) are detailed in §2.1. The following are ErisPulse extension optional fields:

| Field | Type | Description |
|------|------|------|
| `self.user_name` | `string` | Robot nickname |
| `self.avatar` | `string` | Robot avatar URL |
| `self.account_id` | `string` | **Limited Extension Key (Account Name Substitution)**: Dynamically injected accounts fill in the account name/account identifier as a substitute when the robot `user_id` is not yet obtained, ensuring event attribution; `self.user_id` must be prioritized when available. The framework uses the `account_id or user_id`口径 to accommodate both — when using account name substitution, `reply()` binds to the correct account via account name matching; for inbound scope/identity Bot-level determination, use `self.user_id` as the key (fallback to `self.account_id` if missing), `account_id` is not used for inbound Bot-level binding |

> **Runtime Boundary: Events must always carry `self.user_id` (including window where binding is not established)**. Connection layer injects known identifiers into events received before binding table is filled and connect meta arrives: when the robot `user_id` is not yet obtained, fill `self.account_id` as a substitute (framework resolves via `account_id or user_id`口径, account name can route back to correct account via account name matching), and prioritize filling `self.user_id` when obtained — the framework needs to determine "which account this event comes from" at any stage of the event. The consequence of missing is certain: `event.reply()` does not inject account, sending without specified account falls back to the first enabled account, and multi-account adapter manifests as "sent from default account".

> **Bot Status Tracking**: Adapters inform the framework of Bot's connection status by sending `type: "meta"` events. Supported `detail_type`: `connect` (online), `heartbeat` (heartbeat), `disconnect` (offline). The system automatically extracts Bot metadata from `self` fields for status tracking. Additionally, `self` fields in regular events are automatically discovered for Bot. See [Adapter System API - Bot Status Management](../api-reference/adapter-system.md).

---

## 7. Session Type Extension

OneBot12 standard message types and ErisPulse extension types should be distinguished:

| Type | Ownership | Description |
|------|------|------|
| `private` | OneBot12 | One-to-one private chat, includes `user_id` |
| `group` | OneBot12 | Group chat, includes `group_id`, `user_id` |
| `channel` | OneBot12 | Channel message, includes `guild_id`, `channel_id`, `user_id` |
| `user` | ErisPulse Extension | SDK private chat target name, also accepts as extension receive type |
| `guild` | ErisPulse Extension | Server/community session; different from `guild_id` in OB12 channel messages |
| `thread` | ErisPulse Extension | Thread/subchannel session |

**Adapter Custom Type Extension**:

```python
from ErisPulse.Core.Event.session_type import register_custom_type

# Register in adapter startup
register_custom_type(
    receive_type="email",      # detail_type in receive events
    send_type="email",         # target type for sending
    id_field="email_id",       # corresponding ID field name
    platform="email"           # platform identifier
)
```

**Custom Type Requirements**:
- Must be registered during adapter `start()` and unregistered during `shutdown()`
- `receive_type` should not overlap with standard types
- `id_field` should follow the `{target}_id` naming pattern

> Complete session type definition and mapping relationship refer to [Session Type Standard](session-types.md).

---

## 8. Module Developer Guide

### 8.1 Accessing Extension Fields

```python
from ErisPulse.Core.Event import message

@message()
async def handle_message(event):
    # Access standard fields
    text = event.get_text()
    user_id = event.get_user_id()

    # Access platform extension fields - Method 1: Direct get
    yunhu_command = event.get("yunhu_command")

    # Access platform extension fields - Method 2: Dot access (Event wrapper class)
    # event.yunhu_command

    # Access raw data
    raw_data = event.get("yunhu_raw")
    raw_type = event.get_raw_type()

    # Platform judgment
    platform = event.get_platform()
    if platform == "yunhu":
        pass
    elif platform == "telegram":
        pass
```

### 8.2 Handling Extension Message Segments

```python
@message()
async def handle_message(event):
    message_segments = event.get("message", [])

    for segment in message_segments:
        seg_type = segment.get("type")
        seg_data = segment.get("data", {})

        if seg_type == "text":
            text = seg_data["text"]
        elif seg_type.startswith("yunhu_"):
            if seg_type == "yunhu_form":
                form_id = seg_data["form_id"]
        elif seg_type.startswith("telegram_"):
            if seg_type == "telegram_sticker":
                file_id = seg_data["file_id"]
```

### 8.3 Best Practices

1. **Prefer standard fields**: Do not assume extension fields always exist
2. **Platform judgment**: Use `event.get_platform()` to determine platform, not by checking the existence of extension fields
3. **Graceful degradation**: Use `alt_message` as a fallback when unable to handle extension message segments
4. **Do not hardcode prefixes**: Use `platform` variable to dynamically concatenate

```python
# ✅ Recommended
platform = event.get_platform()
raw_data = event.get(f"{platform}_raw")

# ❌ Not recommended
raw_data = event.get("yunhu_raw")
```

### 8.4 Handling Request Events

Module developers can operate on request events using `event.approve()` and `event.reject()`:

```python
from ErisPulse.Core.Event import request

# Friend request: Auto-approve
@request.on_friend_request()
async def handle_friend_request(event):
    user_name = event.get_user_nickname() or event.get_user_id()
    comment = event.get_comment()
    
    # Approve request
    result = await event.approve()
    if result.get("status") == "ok":
        print(f"Approved friend request from {user_name}")
    else:
        print(f"Failed to approve friend request: {result.get('message')}")

# Group invitation: Decide based on conditions
@request.on_group_request()
async def handle_group_request(event):
    comment = event.get_comment()
    
    # Reject request
    result = await event.reject(comment="Not joining new group")
```

**Direct operation via adapter** (for non-event handler scenarios):

```python
from ErisPulse import adapter

# Directly operate via request_id
await adapter.myplatform.Request("req_abc123").accept()
await adapter.myplatform.Request("req_abc123").reject()

# Specify Bot account for operation
await adapter.myplatform.Request("req_abc123").Using("bot1").accept()

# With comment
await adapter.myplatform.Request("req_abc123").accept(comment="Welcome")
```

---

## 9. Session Type Inference for notice / request Events

### 9.1 Problem Background

The `detail_type` of `notice` events and `request` events are **semantic sub-types** (e.g., `group_member_increase`, `friend_increase`), not session types (e.g., `group`, `private`).

```
type        detail_type                  Meaning            Session Type
────        ───────────                  ────            ────────
message     group                        Group message         group (detail_type is session type)
message     private                      Private message       private (detail_type is session type)
notice      group_member_increase        Group member increase group (inferred from group_id)
notice      friend_increase              Friend increase       private (inferred from user_id)
request     friend                       Friend request        private (inferred from user_id)
request     group                        Group request         group (detail_type is session type)
```

### 9.2 Inference Rules

The inference order of `infer_receive_type()`:

1. If `detail_type` is a known session type (`private`/`group`/`channel`/`guild`/`thread`/`user`), use it directly
2. If `detail_type` is a custom session type, use it directly
3. Otherwise (semantic sub-types of notice/request), infer from ID fields:
   - If `group_id` is present → `"group"`
   - If `channel_id` is present → `"channel"`
   - If `guild_id` is present → `"guild"`
   - If `thread_id` is present → `"thread"`
   - If `user_id` is present → `"private"`

### 9.3 `event.reply()` Target Inference

The sending target of `event.reply()` in notice/request events is determined by session type inference:

- Group notification events (with `group_id`) → Reply to **group**
- Friend notification events (with only `user_id`) → Reply to **private chat**

```python
from ErisPulse.Core.Event import notice

@notice.on_group_increase()
async def handle_welcome(event):
    group_id = event.get("group_id")    # "group_789"
    user_id = event.get("user_id")      # "user_456"

    # event.reply() sends to group (group/group_789)
    await event.reply("Welcome to the group!")

    # If you need to notify the admin (private chat), specify the target explicitly:
    await adapter.Send.To("user", "admin_id").Text(f"New member {user_id} joined {group_id}")
```

### 9.4 Adapter Development Recommendations

Ensure that notice/request events contain the correct ID fields:

| detail_type | Required ID Fields | Inferred Session Type |
|-------------|-------------------|-----------------------|
| `group_member_increase` | `group_id` + `user_id` | `group` |
| `group_member_decrease` | `group_id` + `user_id` | `group` |
| `friend_increase` | `user_id` | `private` |
| `friend_decrease` | `user_id` | `private` |
| `friend` (request) | `user_id` | `private` |
| `group` (request) | `group_id` | `group` |

---

## 10. Related Documents

**For implementing converters in conjunction**:
- [Session Type Standard](session-types.md) - Definition and mapping relationship of session types
- [API Response Standard](api-response.md) - Standard format for adapter API responses

**For the sending side of the same adapter**:
- [Sending Method Specification](send-method-spec.md) - Naming, parameter specifications, and reverse conversion requirements for Send class methods
- [API Action Standard](api-action-spec.md) - Unified interface for OneBot12 standard API actions

**For checking known extension events and message segments of each platform**:
- [Platform Features Documentation](../platform-guide/README.md) - You can access this document to understand platform features and known extension events and message segments.