# ErisPulse API Action Standards

> [!TIP]
> **When to read this**: When implementing standard API DSL actions (such as `get_user_info` / `delete_message`) in an adapter, or when calling these standard actions across platforms in a module and need to verify parameters and the `data` field against this document. Skip if not needed.

This document defines the unified interface specification for **OneBot12 standard API actions** in ErisPulse adapters, enabling module developers to program against standard interfaces, with adapters responsible for mapping to native platform APIs.

> **Coverage**: In the OneBot12 standard actions, `ApiDSL` provides strongly-typed methods for user/group/guild/message management and meta (Meta) regular interfaces (`send_message` is handled by `SendDSL.Raw_ob12`). File resource actions (`upload_file` / `get_file`) are available by default in the framework; see §3.5. Platform extension actions are called via `Api.call("prefix.action", ...)`. The specification includes 31 actions with SDK entry points: 3 user actions, 6 group actions, 12 guild actions, 2 message actions, 4 file actions, and 4 meta actions; two sharded actions are split into Python methods by stage. The existence of an entry point does not imply support by a specific adapter, and actual implementation must be verified against `get_supported_actions`.

> [!NOTE]
> **术语解释**：
> - **标准动作**：指 OneBot12 规范中定义的通用 API 行为，如 `get_user_info`、`delete_message` 等。
> - **适配器**：用于将标准动作映射到特定平台原生 API 的中间层。
> - **SDK 调用入口**：开发者可通过 SDK 直接调用标准动作的接口。
> - **平台扩展动作**：特定平台独有的 API 行为，通过 `Api.call("prefix.action", ...)` 调用。
> - **分片动作**：某些动作在不同阶段拆分为多个 Python 方法，便于适配器实现。

## 1. Design Background

ErisPulse uses OneBot12 as the protocol baseline for messages, events, and actions, and provides framework convenience interfaces and extensions. The actual coverage of each adapter must be verified separately, and the existence of SDK methods cannot be used to infer full compatibility.

The `ApiDSL` addresses this issue by providing strongly-typed standard action methods:

```
Module code (cross-platform uniform)     Adapter implementation (platform-specific)
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  Adapter call_api / override
adapter.Api.get_group_list()      →  Adapter call_api / override
adapter.Api.delete_message("id")  →  Adapter call_api / override
```

## 2. Three Parallel DSL Layers

ErisPulse adapters have three parallel DSL inner classes, each with its own responsibility:

```
BaseAdapter
├── Send(SendDSL)       ← Message sending (Text/Image/Raw_ob12)
├── Request(RequestDSL)  ← Request handling (accept/reject)
└── Api(ApiDSL)          ← Standard API actions (user/group/guild/message management/file/meta) ★
```

| DSL | Responsibility | Method Style | Return Value |
|-----|------|---------|--------|
| `Send` | Sending messages | Chained + `asyncio.Task` | Standard response |
| `Request` | Handling request events | `asyncio.Task` | Standard response |
| `Api` | Query/management operations | `async` methods | Standard response |

## 3. Standard Action List

### 3.1 User-related

| Method | OB12 Action | Parameters | data Return |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | None | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | None | `list[get_user_info response]` |

### 3.2 Group-related

| Method | OB12 Action | Parameters | data Return |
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
| `delete_message(message_id)` | `delete_message` | `message_id: str` | Recall/Delete message |

> **Sending Messages** (`send_message`) is handled by `SendDSL`'s `Raw_ob12`, not repeated in `ApiDSL`.

### 3.4 Guild-related

OneBot12 guild system is hierarchical: **Guild (guild)** and **Sub-channel (channel)**.

| Method | OB12 Action | Parameters | data Return |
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

> The guild system is independent of the group system: platforms like Discord / QQ channels / Kook implement the guild interface, while traditional QQ / WeChat implement the group interface; both can exist simultaneously or only one.

### 3.5 File Resource Operations

> **[!TIP]**
> **Framework Default Availability**: `upload_file` / `get_file` first pass through the adapter; if the adapter returns `10002 Unsupported Action`, the framework's default file backend (`sdk.file`, built-in local backend) will handle it, providing a zero-configuration upload/download loop without requiring capability declaration. When the adapter's native implementation returns success, it still passes through unchanged. The `file_id` issued by the framework is in the form `ep:<sha256>` (content-addressed, same content yields same id); `ep:`-prefixed ids are always parsed by the framework regardless of the adapter. Platform-native ids without a prefix must be parsed by the adapter that produced the reference; the presence of this field in a message segment does not imply that the current adapter can download or reuse the resource across accounts. When the adapter does not support non-`ep:` ids, it returns `10002 Unsupported Action` (the framework does not handle platform ids); if the action is implemented but the requested retrieval method is not supported, it returns `10004 Unsupported Param` as per spec, not an inaccessible URL or path (the framework local backend supports `path` / `data`, not URLs). The configuration section `[ErisPulse.file]`: `enabled` (default true, false reverts to adapter pass-through) / `dir` / `quota_mb` / `max_file_mb` (default 64.0, single file size limit in MB, 0 = unlimited, files exceeding limit are rejected) / `ttl_hours` / `inbound_pin` (default false, true pre-fetches incoming media segments into the framework file backend and issues `ep:` file_id during event construction).
>
> `SendDSL.File(file, filename)` remains a convenient direct entry point for URLs / paths / bytes (see [Send Method Specification](send-method-spec.md)), which is not equivalent to `upload_file` completing resource registration.

Bulk transfer (small files):

| Method | OB12 Action | Parameters | data Return |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256` (framework default backend), `url`/`path`/`data` |

The `type` parameter for `upload_file`:
- `"url"`: Upload via URL (requires `url`)
- `"path"`: Upload via local path (requires `path`)
- `"data"`: Upload via binary data (requires `data`)

#### 3.5.1 Fragmented Transfer (Large Files)

OneBot12's `upload_file_fragmented` / `get_file_fragmented` distinguishes stages by `stage`. `ApiDSL` splits these stages into separate methods (`offset` is byte offset, `data` is Base64 in JSON); adapters must actually implement or delegate these actions to a supported backend; just because the SDK has stage methods does not mean support is declared.

**Three-step fragmented upload**: `prepare` → `transfer` (loop through each fragment) → `finish`

| Method | Corresponding stage | Parameters | data Return |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id` (used during transfer) |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | None |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str` (entire file checksum) | `file_id` |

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

| Method | Corresponding stage | Parameters | data Return |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data` (current fragment bytes) |

#### 3.5.2 Platform Resource Actions and Message Attachments Boundary

These two layers are not mixed:

- **Platform resource actions** (`upload_file` / `get_file` / fragmented) only apply when there is a resource registration table on the platform: QQBot `file_info`, Kook resource url, WeChat official account / Enterprise WeChat `media_id`, Matrix `mxc://`, Yunhu `fileKey`. Platforms without a registration table (Discord, Email, Minecraft, Terminal, Sandbox, Webhook) returning `10002` is semantically correct, not a lack of capability.
- **Message attachments** (media segments) exist on every platform, with varying forms: URL, multipart, `media_id`, `mxc://`, `file_path`, MIME base64, `base64://`. This layer is unified by the framework's internal file model:
  - Incoming: `event.get_files()` / `event.get_file()` parse any form into bytes and store them via `sdk.file.store`, yielding `ep:` (content-addressed deduplication, governed by quota / TTL / `max_file_mb`); `source_file_id` retains the platform-native value. Segment URLs are only used as source metadata—URLs may expire, require authentication headers, or be unshareable, and are not used as primary storage.
  - If platform id parsing fails but the segment contains an http(s) URL, fallback to downloading that URL (for CDN direct links like Discord).
  - Outgoing: business provides `ep:` / url / path / bytes, and the adapter converter maps them to platform forms; platforms without registration tables directly embed bytes (e.g., Email MIME attachments).
- Attachments on platforms without a file model do not go through the upload / get-id process and are still fully received and sent; `10002` does not indicate a lack of attachment capability.

### 3.6 Meta Actions

Meta actions are not specific to any account and do not require `Using()` to specify a Bot.

| Method | OB12 Action | Parameters | data Return |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | Array of event objects (excluding meta events) |
| `get_supported_actions()` | `get_supported_actions` | None | `list[str]` supported action names |
| `get_status()` | `get_status` | None | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | None | `impl`, `version`, `onebot_version` |

### 3.7 General Extension Actions

| Method | Description |
|------|------|
| `call(action, **params)` | Escape hatch for platform extension actions, following OB12 extension naming convention `{prefix}.{action}` |

## 4. Usage

### 4.1 Basic Calls

```python
from ErisPulse import adapter

# Get user info (cross-platform unified)
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"Username: {user_name}")

# Get the group list
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# Recall a message
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 Specifying a Bot Account (Multi-Account Mode)

```python
# Perform operations with a specified Bot account
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 Platform Extension Actions

```python
# Call platform-specific extension actions ({prefix}.{action} naming recommended)
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 Using in Event Handlers

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # Get sender details
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"Hello, {user_name}!")
```

## 5. Adapter Implementation

### 5.1 Default Behavior (Zero Configuration)

The default implementation of `ApiDSL` passes the standard action name directly to `adapter.call_api()` as the `endpoint`:

```python
# Equivalent to the ApiDSL default implementation:
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **Account field**: The framework automatically adapts account binding based on how the adapter's `call_api` actually consumes it (standard name `account_id`; legacy name `_account_id` automatically rewritten; `params.pop` in the function body is also recognized). When the field is not consumed, it is stripped to avoid leaking into platform parameters, with a one-time prompt—see [Adapter Development - Account Resolution](../developer-guide/adapters/core-concepts.md#account-resolution) for details on consumption forms.

**Applicable scenarios**: When the adapter's underlying backend itself follows the OneBot12 standard action protocol,
`call_api` naturally supports standard action names (e.g., directly connecting to a server that follows this protocol).

### 5.2 Overriding Standard Methods (Mapping to Platform-Native APIs)

Adapters can override individual standard methods, mapping them to platform-native APIs:

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform standard API action implementation"""

        async def get_user_info(self, user_id: str) -> dict:
            # Map to the platform-native API
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # Platform-side error: use the low three digits from the 341xx–345xx range (346xx is reserved by the framework, do not occupy it)
                return self._adapter.make_error(retcode=34400, message="User not found")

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

Standard methods not overridden by the adapter fall back to the default implementation (delegated to `call_api`). If `call_api` does not support the action either, it should return a standard error response:

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"Unsupported action: {endpoint}")
    # ... platform API call
```

Module developers can determine whether an action is supported via the `retcode` of the return value:

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("This platform does not support getting the friend list")
```

## 6. Response Format

All `ApiDSL` methods return the standard API response format (see the [API Response Standard](api-response.md) for details):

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

> **Note**: For information query actions, `message_id` is an empty string (only message sending actions have a `message_id`).

## 7. Relationship with SendDSL / RequestDSL

| Scenario | DSL to Use | Example |
|------|---------|------|
| Sending messages | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| Accepting/rejecting requests | `Request` | `adapter.Request("req_id").accept()` |
| Getting user/group info | `Api` | `adapter.Api.get_user_info("123")` |
| Recalling messages | `Api` | `adapter.Api.delete_message("msg_id")` |
| Leaving a group | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. Adapter Implementation Checklist

### Standard Actions
- [ ] `call_api` can handle standard action names (or override the corresponding `ApiDSL` methods)
- [ ] Unsupported actions return `retcode=10002`
- [ ] Return values follow the standard API response format
- [ ] The `data` field contains fields defined by the OB12 standard
- [ ] Channel platforms must implement `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel`
- [ ] Standard meta-actions are provided as required by OneBot12 implementation; `get_latest_events` must be supported only for HTTP communication methods
- [ ] `get_supported_actions`'s `data` is an array of action names; list all implemented actions (may not include `get_latest_events`), not a list of SDK methods
- [ ] The support status, retrieval method, and valid scope of `file_id` for file actions are explained; direct upload `SendDSL.File` is not considered evidence that file resource actions are implemented

### Extended Actions
- [ ] Platform extension actions use the `{prefix}.{action}` naming convention
- [ ] Parameters and responses for extended actions still follow the OB12 action request/response structure

## 9. Related Documents

**Companion reference when implementing Api DSL return values**:
- [API Response Standard](api-response.md) - Adapter API response format standard

**Other DSLs of the same adapter**:
- [Send Method Specification](send-method-spec.md) - Method naming and parameter specification for the Send class
- [Request Action Specification](request-action-spec.md) - Usage of the Request DSL

**Event-side companion**:
- [Event Conversion Standard](event-conversion.md) - Event format and message segment standard