# ErisPulse API Action Standards

> [!TIP]
> **When to read this**: When implementing standard API DSL actions (e.g., `get_user_info` / `delete_message`) in an adapter, or when calling these standard actions across modules and needing to confirm parameter and data fields, refer to this document. Otherwise, you can skip it.

This document defines the unified interface specification for **OneBot12 standard API actions** in ErisPulse adapters, enabling module developers to program against standard interfaces, with adapters responsible for mapping them to platform-native APIs.

> **Scope covered**: In the OneBot12 standard actions, `ApiDSL` provides strongly-typed methods for user/group/channel (Guild)/message management/meta (conventional) interfaces (`send_message` is handled by `SendDSL.Raw_ob12`). File resource actions (`upload_file` / `get_file`) are available by default in the framework, see §3.5. Platform extension actions are called via `Api.call("prefix.action", ...)`. The specification includes 31 actions: 3 for users, 6 for groups, 12 for channels, 2 for messages, 4 for files, and 4 for meta actions; two fragmented actions are split into Python methods by stage. The existence of an entry does not imply full support by a specific adapter; actual implementation must be verified using `get_supported_actions`.

## 1. Design Background

ErisPulse uses OneBot12 as the protocol baseline for messages, events, and actions, and provides convenient framework interfaces and extensions. The actual coverage of each adapter must be verified separately; the existence of an SDK method does not imply full compatibility.

`ApiDSL` addresses this by providing strongly-typed standard action methods:

```
Module Code (Cross-platform Uniform)             Adapter Implementation (Platform-specific)
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  adapter call_api / override
adapter.Api.get_group_list()      →  adapter call_api / override
adapter.Api.delete_message("id")  →  adapter call_api / override
```

## 2. Three Parallel DSL Structures

ErisPulse adapters have three parallel DSL inner classes, each with its own responsibilities:

```
BaseAdapter
├── Send(SendDSL)       ← Message sending (Text/Image/Raw_ob12)
├── Request(RequestDSL)  ← Request handling (accept/reject)
└── Api(ApiDSL)          ← Standard API actions (User/Group/Channel/Message management/File/Meta) ★
```

| DSL | Responsibility | Method Style | Return Value |
|-----|------|---------|--------|
| `Send` | Sending messages | Chainable + `asyncio.Task` | Standard response |
| `Request` | Handling request events | `asyncio.Task` | Standard response |
| `Api` | Query/management operations | `async` methods | Standard response |

## 3. Standard Action List

### 3.1 User-related

| Method | OB12 Action | Parameters | Data Return |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | None | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | None | `list[get_user_info response]` |

### 3.2 Group-related

| Method | OB12 Action | Parameters | Data Return |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | None | `list[get_group_info response]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info response]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | None |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | None |

### 3.3 Message Management

| Method | OB12 Action | Parameters | Description |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | Recall/delete message |

> **Sending messages** (`send_message`) is handled by `SendDSL`'s `Raw_ob12`, not repeated in `ApiDSL`.

### 3.4 Channel (Guild)-related

OneBot12 channel system is two-tiered: **channel (guild)** and **sub-channel (channel)**.

| Method | OB12 Action | Parameters | Data Return |
|------|----------|------|----------|
| `get_guild_info(guild_id)` | `get_guild_info` | `guild_id: str` | `guild_id`, `guild_name` |
| `get_guild_list()` | `get_guild_list` | None | `list[get_guild_info response]` |
| `set_guild_name(guild_id, guild_name)` | `set_guild_name` | `guild_id: str`, `guild_name: str` | None |
| `get_guild_member_info(guild_id, user_id)` | `get_guild_member_info` | `guild_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_guild_member_list(guild_id)` | `get_guild_member_list` | `guild_id: str` | `list[get_guild_member_info response]` |
| `leave_guild(guild_id)` | `leave_guild` | `guild_id: str` | None |
| `get_channel_info(guild_id, channel_id)` | `get_channel_info` | `guild_id: str`, `channel_id: str` | `channel_id`, `channel_name` |
| `get_channel_list(guild_id, *, joined_only)` | `get_channel_list` | `guild_id: str`, `joined_only: bool=false` | `list[get_channel_info response]` |
| `set_channel_name(guild_id, channel_id, channel_name)` | `set_channel_name` | `guild_id`, `channel_id`, `channel_name` | None |
| `get_channel_member_info(guild_id, channel_id, user_id)` | `get_channel_member_info` | `guild_id`, `channel_id`, `user_id` | `user_id`, `user_name`, `user_displayname` |
| `get_channel_member_list(guild_id, channel_id)` | `get_channel_member_list` | `guild_id`, `channel_id` | `list[get_channel_member_info response]` |
| `leave_channel(guild_id, channel_id)` | `leave_channel` | `guild_id`, `channel_id` | None |

> The channel system is independent of the group (group): platforms such as Discord / QQ channel / Kook implement channel interfaces, while traditional QQ / WeChat implement group interfaces. Both can exist simultaneously or only one.

### 3.5 File Resource Operations

> [!TIP]
> **Framework default availability**: `upload_file` / `get_file` are first passed through the adapter; when the adapter returns `10002 Unsupported Action`, the framework's default file backend (`sdk.file`, built-in local backend) takes over, providing a zero-configuration receive/send closure without capability declaration markers. When the adapter's native implementation returns success, it is passed through unchanged. The framework issues `file_id`s in the form `ep:<sha256>` (content-addressed, same content same id); `ep:`-prefixed ids are parsed by the framework regardless of the current adapter. Platform-native ids without a prefix must be parsed by the adapter that produced the reference; the mere presence of the field in a message segment does not imply the current adapter can download or reuse the resource across accounts. When the adapter does not support non-`ep:` ids, it returns `10002 Unsupported Action` (the framework does not take over platform ids); when the action is implemented but the requested retrieval method is not supported, return `10004 Unsupported Param` as per the specification, not an inaccessible URL or path (the framework local backend supports `path` / `data`, does not produce URLs). Configuration section `[ErisPulse.file]`: `enabled` (default true, false returns to adapter pass-through) / `dir` / `quota_mb` / `max_file_mb` (default 64.0, single file size limit in MB, 0 = unlimited, rejects storage if exceeded) / `ttl_hours` / `cleanup_interval` (default 3600 seconds, 0 = disable periodic cleanup) / `inbound_pin` (default false, true pre-fetches inbound media segments and stores them in the framework file backend, issuing `ep:` file_id upon event construction).
>
> `SendDSL.File(file, filename)` remains a direct convenience entry for URL / path / bytes (see [Send Method Specification](send-method-spec.md)), not equivalent to `upload_file` completing resource registration.

**Whole file transfer (small files):**

| Method | OB12 Action | Parameters | Data Return |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256` (framework default backend), `url`/`path`/`data` |

The `type` parameter in `get_file` defaults to the source alignment: framework `ep:` id defaults to `data`, platform-native id defaults to `url`; explicitly specifying `type="url"` on `ep:` still returns `10004`.

The `type` parameter in `upload_file`:
- `"url"`: Upload via URL (requires `url`)
- `"path"`: Upload via local path (requires `path`)
- `"data"`: Upload via binary data (requires `data`)

#### 3.5.1 Fragmented Transfer (Large Files)

OneBot12's `upload_file_fragmented` / `get_file_fragmented` distinguish stages by `stage`. `ApiDSL` splits the three/two stages of the same action into separate methods (`offset` is byte offset, `data` in JSON is Base64); adapters must actually implement or delegate these actions to a supporting backend; the existence of SDK stage methods does not imply support:

**Three-step fragmented upload**: `prepare` → `transfer` (loop through each fragment) → `finish`

| Method | Corresponding stage | Parameters | Data Return |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id` (used during transfer) |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | None |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str` (full file checksum) | `file_id` |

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

**Two-step fragmented download**: `prepare` → `transfer` (loop to retrieve fragments)

| Method | Corresponding stage | Parameters | Data Return |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data` (bytes of this fragment) |

#### 3.5.2 Boundary Between Platform Resource Actions and Message Attachments

The two layers are not mixed:

- **Platform resource actions** (`upload_file` / `get_file` / fragmented) only exist when the platform has a resource registration table: QQBot `file_info`, Kook resource url, WeChat official account / Enterprise WeChat `media_id`, Matrix `mxc://`, Yunhu `fileKey`. Platforms without a registration table (Discord, Email, Minecraft, Terminal, Sandbox, Webhook) returning `10002` is semantically correct, not a capability deficiency.
- **Message attachments** (media segments) exist on every platform, with varying forms: URL, multipart, `media_id`, `mxc://`, `file_path`, MIME base64, `base64://`. This layer is unified by the framework's internal file model:
  - Inbound: `event.get_files()` / `event.get_file()` parse any form into bytes and cast them into `ep:` via `sdk.file.store` (content-addressed deduplication, governed by quota / TTL / `max_file_mb`); `source_file_id` retains the platform-native value. URLs in segments are only for source metadata—URLs expire, require authentication headers or are not externally linkable, and are not the primary storage.
  - If platform id parsing fails but the segment contains an http(s) URL, fall back to downloading that URL (Discord CDN direct link scenario).
  - Outbound: Business logic provides `ep:` / url / path / bytes, and the adapter converter maps them to platform forms; platforms without a registration table directly embed bytes (e.g., Email MIME attachments).
- Attachments on platforms without a file model do not go through the upload / get-id process and are still fully received and sent; `10002` does not imply a lack of attachment capability.

### 3.6 Meta Actions

Meta actions are not specific to a particular account and do not require `Using()` to specify a Bot.

| Method | OB12 Action | Parameters | Data Return |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | Array of event objects (excluding meta events) |
| `get_supported_actions()` | `get_supported_actions` | None | `list[str]` supported action names |
| `get_status()` | `get_status` | None | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | None | `impl`, `version`, `onebot_version` |

### 3.7 General Extension Actions

| Method | Description |
|------|------|
| `call(action, **params)` | Escape hatch for platform extension actions, following OB12 extension naming rules `{prefix}.{action}` |

## 4. Usage

### 4.1 Basic Calls

```python
from ErisPulse import adapter

# Get user info (cross-platform uniform)
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"Username: {user_name}")

# Get group list
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# Recall message
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 Specify Bot Account (Multi-account Mode)

```python
# Use specified Bot account to execute operation
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 Platform Extension Actions

```python
# Call platform-specific extension action (recommended to use {prefix}.{action} naming)
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 Use in Event Handlers

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # Get sender's detailed information
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"Hello, {user_name}!")
```

## 5. Adapter Implementation

### 5.1 Default Behavior (Zero Configuration)

The default implementation of `ApiDSL` passes the standard action name as an `endpoint` directly to `adapter.call_api()`:

```python
# Default implementation of ApiDSL is equivalent to:
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **Account Field**: The framework automatically adapts account binding based on how the adapter's `call_api` consumes it (standard name `account_id`; old name `_account_id` is automatically rewritten; `params.pop` in the function body also recognizes it), removing the field if not consumed to avoid leaking into platform parameters and issuing a warning once—consumption patterns are detailed in [Adapter Development - Account Resolution](../developer-guide/adapters/core-concepts.md#账户解析).

**Applicable Scenarios**: When the adapter's underlying backend itself follows the OneBot12 standard action protocol, `call_api` naturally supports standard action names (e.g., directly connecting to a service that follows the protocol).

### 5.2 Overriding Standard Methods (Mapping to Platform Native API)

An adapter can override a single standard method, mapping it to the platform's native API:

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform standard API action implementation"""

        async def get_user_info(self, user_id: str) -> dict:
            # Map to platform-native API
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # Platform-side error: Use the 341xx～345xx range for custom low three digits (346xx is reserved by the framework, do not use)
                return self._adapter.make_error(retcode=34400, message="User does not exist")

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

### 5.3 Unsupported Actions

Uncovered standard methods in the adapter use the default implementation (delegated to `call_api`). If `call_api` does not support the action, it should return a standard error response:

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"Unsupported action: {endpoint}")
    # ... platform API call
```

Module developers can determine support by checking the `retcode` in the return value:

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("This platform does not support getting friend list")
```

## 6. Response Format

All `ApiDSL` methods return the standard API response format (see [API Response Standard](api-response.md)):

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

> **Note**: For information query actions, `message_id` is an empty string (only message sending actions have `message_id`).

## 7. Relationship with SendDSL / RequestDSL

| Scenario | Use DSL | Example |
|------|---------|------|
| Sending messages | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| Accept/Reject requests | `Request` | `adapter.Request("req_id").accept()` |
| Get user/group info | `Api` | `adapter.Api.get_user_info("123")` |
| Recall message | `Api` | `adapter.Api.delete_message("msg_id")` |
| Leave group | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. Adapter Implementation Checklist

### Standard Actions
- [ ] `call_api` can handle standard action names (or override corresponding `ApiDSL` method)
- [ ] Unsupported actions return `retcode=10002`
- [ ] Return values follow standard API response format
- [ ] `data` field contains fields defined by OB12 standard
- [ ] Channel platforms must implement `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel`
- [ ] Provide standard meta actions as required by OneBot12; `get_latest_events` must support only HTTP communication method
- [ ] `get_supported_actions`'s data is an array of action names; list all implemented actions (may exclude `get_latest_events`), not the SDK method list
- [ ] Document support for file actions, retrieval methods, and valid range of `file_id`; direct pass-through `SendDSL.File` is not evidence that file resource actions are implemented

### Extension Actions
- [ ] Platform extension actions use `{prefix}.{action}` naming
- [ ] Extension action parameters and responses still follow the OB12 action request/response structure

## 9. Related Documents

**When implementing Api DSL return values, refer to:**
- [API Response Standard](api-response.md) - Standard API response format for adapters

**Other DSLs in the same adapter:**
- [Send Method Specification](send-method-spec.md) - Method naming and parameter conventions for the Send class
- [Request Action Specification](request-action-spec.md) - Usage of Request DSL

**Event-side companion:**
- [Event Conversion Standard](event-conversion.md) - Event format and message segment standard