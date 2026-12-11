# OneBot12 Standard Action Adapter Coverage Comparison

> [!TIP]
> **When to read this**: When your module calls standard actions (`get_group_member_list` / `upload_file` etc.) across platforms, you need to confirm whether the target adapter supports the action, what is returned when it is not supported; or when reviewing adapter standard action coverage and checking a list of unsupported actions. If not needed, skip.

This document is a static audit of the 31 standard actions from the [API Action Standard](api-action-spec.md) against each official adapter: reading `Core.py`'s `call_api` routes, `Api` inner class coverage, and the 10002 collection to determine. **Audit date: 2026-12-11**, based on each adapter's repository source code at that time (version details in [Abbreviation Reference](#adapter-abbreviation-reference)). Adapters are continuously iterated, and runtime support is based on `get_supported_actions` and the actual returned `retcode`.

## Legend

| Symbol | Meaning |
|--------|---------|
| **N** | Native implementation: `Api` coverage or `call_api` route mapped to platform API (`send_message` via `Send.Raw_ob12`), platform capability has public documentation to reference, or is a local adapter behavior |
| **P** | Pass-through: action name is forwarded as-is to the protocol server, expected to be supported by the protocol (OB12 server is expected to support all 31 actions; OB11 server only supports same-named actions) |
| **U** | Not supported: adapter explicitly returns `10002`, or no implementation and no protocol expectation (some adapters' unimplemented actions fall into the original endpoint pass-through, actually manifesting as platform error codes, see [General Notes](#general-notes)) |
| **?** | Uncertain verification: adapter has implementation code or pass-through path, but platform/server has no public documentation, actual usability cannot be verified (see [Platforms with No Public Documentation](#platforms-with-no-public-documentation)) |

`†` indicates signature deviation from standard (requires additional context parameters), see [Signature Deviation Notes](#signature-deviation-notes).

## Coverage Matrix

Rows = 31 standard actions (grouped by category), columns = adapter abbreviations. `send_message` row is determined by the standard entry `Send.Raw_ob12`.

| Action | OB11 | OB12 | SL | DC | Kook | QQ | Oopz | TG | MX | YH | YHU | BILI | Allons | WeCom | MP | Email | MC | Term | SB | WH |
|--------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|
| **Users (3)** | | | | | | | | | | | | | | | | | | | | |
| `get_self_info` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | U | N | N | N | N | N | N | N |
| `get_user_info` | N | P | ? | N | N | U | ? | N | N | N | U | ? | U | N | U | U | U | N | U | U |
| `get_friend_list` | P | P | ? | U | U | U | ? | U | U | U | U | U | U | U | U | U | U | N | U | U |
| **Groups (6)** | | | | | | | | | | | | | | | | | | | | |
| `get_group_info` | P | P | ? | U | U | N | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U |
| `get_group_list` | P | P | ? | U | U | U | ? | U | N | U | U | U | U | U | U | U | U | N | U | U |
| `get_group_member_info` | P | P | ? | U | U | N | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| `get_group_member_list` | P | P | ? | U | U | N | U | U | N | U | ? | U | U | U | U | U | U | U | U | U |
| `set_group_name` | P | P | ? | U | U | U | U | U | N | U | U | U | U | U | U | U | U | U | U | U |
| `leave_group` | N | P | ? | U | U | U | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| **Messages (2)** | | | | | | | | | | | | | | | | | | | | |
| `send_message` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | ? | N | N | N | N | N | N | N |
| `delete_message` | N | P | ? | N | N | N | ? | N | N | N† | ?† | U | ? | U | U | U | U | U | U | U |
| **Guilds (12)** | | | | | | | | | | | | | | | | | | | | |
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
| **Files (4)** | | | | | | | | | | | | | | | | | | | | |
| `upload_file` | N† | P | ?† | U | N | N† | U | U | N | N | U | U | U | N | N | U | U | U | U | U |
| `get_file` | U | P | ? | U | N | U | ? | N | N | N | U | U | U | N | N | U | U | U | U | U |
| `upload_file_fragmented` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_file_fragmented` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **Meta (4)** | | | | | | | | | | | | | | | | | | | | |
| `get_latest_events` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_supported_actions` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_status` | P | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_version` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |

## Adapter Abbreviation Reference

| Abbreviation | Adapter Repository | Audit Version |
|--------------|------------------|---------------|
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

## General Notes

- **U for file actions does not mean call failure**: When `upload_file` / `get_file` / two fragmented actions return `10002`, the framework's default file backend (`sdk.file`) takes over and issues `ep:` prefixed file_id; the matrix records adapter-level behavior. Platform-native IDs without `ep:` prefix are not taken over by the framework. See [API Action Standard §3.5](api-action-spec.md#35-file-resource-operations).
- **Two manifestations of U**: Kook / QQ / Oopz / Allons / BILI / YHU / Email / MC / Term / SB / WH explicitly return `10002` for unimplemented actions; DC / TG / MX / WeCom / MP / YH's some unimplemented actions (listed per adapter below) fall into original endpoint pass-through, actually returning platform error codes (e.g. `34100`) instead of `10002`. Module support checking is based on `retcode == 10002`; pass-through failures are also unusable.
- **Fragmented actions route by base action name**: `ApiDSL` stage methods (`prepare` / `transfer` / `finish`) call `call_api` with `upload_file_fragmented` / `get_file_fragmented` action names and `stage` parameters; the matrix judges by base action name.
- **OB11's P is limited to OB11 same-named actions** (`get_friend_list` / 5 group actions / `get_status`): data is OB11 protocol fields, not unified to OB12 standard fields; OB12-specific action names (12 guild, `get_file`, 2 fragmented, `get_latest_events`, `get_supported_actions`, `get_version`) have no corresponding in OB11 protocol, standard OB11 server returns unsupported error, marked as U.

## Summary and Notes on Each Adapter's Unsupported Actions

### OB11 (OneBot11)

- N mapping: `get_self_info`→`get_login_info`, `get_user_info`→`get_stranger_info`, `delete_message`→`delete_msg`, `leave_group`→`set_group_leave`, `send_message`→`send_msg`; `upload_file` requires `group_id` / `user_id` (†).
- U (18): guild 12, `get_file`, 2 fragmented, `get_latest_events`, `get_supported_actions`, `get_version`—action names are forwarded to OB11 server, no corresponding in protocol.

### OB12 (OneBot12)

- All 31 actions are P: action names are forwarded as-is to the OB12 server, actual coverage depends on the implementation of the connected server.

### SL (SnowLuma)

- All 31 actions are ?: mechanism is OB11 protocol pass-through + 5 standard mappings (same as OB11) + `upload_file` requires `group_id` / `user_id` (†); SnowLuma server implementation has no public documentation, usability cannot be verified.

### DC (Discord)

- Explicit 10002: `set_guild_name`, `get_guild_member_list`, `get_channel_member_info`, `get_channel_member_list`, `leave_channel`, 4 file actions.
- Pass-through failure (34100): `get_friend_list`, group 6, `set_channel_name`, `get_latest_events`.
- `get_guild_info` / `get_guild_list` data retains old `group_*` fields simultaneously; `get_channel_info` is compatible with old single-parameter signature.

### Kook

- U (17, all explicit 10002): `get_friend_list`, group 6, `get_guild_member_info`, `get_guild_member_list`, `set_guild_name`, `leave_guild`, `get_channel_member_info`, `set_channel_name`, `leave_channel`, 2 fragmented, `get_latest_events`.
- `upload_file` via `asset/create`, file_id is resource URL; `get_file` only parses http(s) file_id (returns URL or downloaded bytes), other IDs return 10002.
- `get_channel_list` with `joined_only=True` returns 10004.

### QQ (QQBot)

- U (12): `get_user_info`, `get_friend_list`, `get_group_list`, `set_group_name`, `leave_group`, `set_guild_name`, `get_channel_member_info`, `get_channel_member_list`, `get_file`, `get_file_fragmented`, `get_latest_events` (does not cache event history).
- `upload_file` / fragmented upload requires `target_type` + `target_id` (†, compatible with `group_id` / `user_id`); file_id is platform `file_info` (with TTL), only for rich media sending to the same target; QQ Open Platform has no file download interface, `get_file` explicitly returns 10002.
- `leave_channel` maps to `DELETE /channels/{channel_id}`.

### Oopz

- ? (12): native routes `get_self_info`, `get_user_info`, `get_friend_list`, `get_group_info`, `get_group_list`, `get_guild_info`, `get_guild_list`, `get_channel_list`, `delete_message`, `get_file`, `leave_guild`, and `send_message` (Send DSL).
- U (16): `get_group_member_info`, `get_group_member_list`, `set_group_name`, `leave_group`, `set_guild_name`, `get_guild_member_info`, `get_guild_member_list`, `get_channel_info`, `set_channel_name`, `get_channel_member_info`, `get_channel_member_list`, `leave_channel`, `upload_file`, 2 fragmented, `get_latest_events`.
- `call_api("send_message")` explicitly returns 10002, sending via Send DSL; meta actions 3 are local status (N).

### TG (Telegram)

- Explicit 10002: `get_friend_list`, `get_group_list`, `upload_file`, 2 fragmented.
- Pass-through failure (34100): `get_group_member_list`, `set_group_name`, guild 12, `get_latest_events`.
- `get_file` via `getFile` + file download; `get_user_info` / `get_group_info` via `getChat`.

### MX (Matrix)

- Explicit 10002: `get_friend_list` (protocol has no friend concept), 2 fragmented.
- Pass-through failure (34100): guild 12, `get_latest_events`.
- `upload_file` uploads content repository returning `mxc://` file_id; `get_file` downloads bytes, `type=url` returns 10004.

### YH (Yunhu Bot)

- Explicit 10002: `get_friend_list`, `get_group_list`, `get_group_member_info`, `get_group_member_list`, `set_group_name`, `leave_group`, 2 fragmented.
- Pass-through failure (34100): guild 12, meta actions 4 (`get_latest_events` / `get_supported_actions` / `get_status` / `get_version` all unimplemented).
- Information queries (`get_self_info` / `get_user_info` / `get_group_info`) use non-official public Web API; `delete_message` requires `chat_id` / `chat_type` (†); `get_file` via CDN download (Referer anti-leech), `call_api` path returns base64.

### YHU (Yunhu User Client)

- ? (5): `get_self_info`, `get_group_info`, `get_group_member_list`, `delete_message` (†), `send_message` (Send DSL).
- U (23): `call_api` only routes `/send`, `/edit`, `/recall` etc. platform endpoints, other standard action names explicitly return 10002; `get_user_info` unimplemented (platform extension as `get_user`).
- Meta actions 3 are local status (N); `get_group_member_list` has optional extended parameter `keywords`.

### BILI (Bilibili)

- ? (3): `get_self_info`, `get_user_info`, `send_message`.
- U (25): other actions `call_api` default to 10002.
- Meta actions 3 local implementation (N); `get_status` data is `{"status": "ok"}`, without `good` / `bots`.

### Allons

- ? (2): `send_message` (Send DSL), `delete_message`.
- U (29): other standard action names (including meta actions 3) explicitly return 10002, not as HTTP path pass-through.

### WeCom (WeCom)

- U (23): `get_friend_list`, group 6, `delete_message`, guild 12, `get_latest_events` fall into endpoint pass-through (34100); 2 fragmented explicitly return 10002.
- `upload_file` / `get_file` via `media/upload` / `media/get` (temporary material `media_id`).

### MP (WeChat Official Account)

- U (24): `get_user_info`, `get_friend_list`, group 6, `delete_message`, guild 12, `get_latest_events` fall into endpoint pass-through (34100); 2 fragmented explicitly return 10002.
- `upload_file` / `get_file` via temporary material `media_id`; unverified accounts have restricted active push (returns 10003 outside passive reply context).

### Email / MC (Minecraft) / SB (Sandbox) / WH (Webhook)

- Four adapters are structurally identical: N = `get_self_info`, `send_message`, meta actions 3; other 26 actions U (`call_api` defaults to 10002).
- MC's `send_message` via RCON, only text segment (empty message / invalid target_id returns 10002); platform extension `get_player_list` / `exec`.
- WH's `send_message` requires configured `outgoing_url`, returns 10002 if not configured.

### Term (Terminal)

- N (8): `get_self_info`, `get_user_info`, `get_friend_list`, `get_group_list` (always empty list), `send_message`, meta actions 3.
- U (23): `get_group_info`, `get_group_member_info`, `get_group_member_list`, `delete_message` explicitly return 10002; `set_group_name`, `leave_group`, guild 12, file 4, `get_latest_events` default to 10002.

## Platforms with No Public Documentation

The following platforms/services have no public API documentation, cells depending on their platform behavior in the matrix are marked as ? (adapter-side implementation code can be audited in the corresponding `Core.py`, but capability usability cannot be verified based on public documentation):

| Platform | ? Range | Notes |
|----------|---------|-------|
| SnowLuma | All 31 | OB11 protocol pass-through + standard mapping, service implementation has no public documentation |
| Oopz | 12 native route actions + send_message | Private Web API |
| Allons | send_message, delete_message | Private HTTP API |
| Bilibili IM | get_self_info, get_user_info, send_message | IM sending/receiving has no public documentation |
| YunhuUser | get_self_info, get_group_info, get_group_member_list, delete_message, send_message | User client protocol has no public documentation |

For these adapters, the U cells are adapter's explicit behavior (10002), unaffected by documentation absence; local meta actions (N) also do not depend on platform capability.

## Signature Deviation Notes

| Adapter | Action | Deviation |
|---------|--------|-----------|
| YH | `delete_message` | Requires keyword parameters `chat_id`, `chat_type` (`group` / `user`), missing returns 10003 |
| YHU | `delete_message` | Requires positional parameters `chat_id`, `chat_type` (int), standard single-parameter call is invalid |
| OB11 / SL | `upload_file` | Requires `group_id` or `user_id` (mapped to `upload_group_file` / `upload_private_file`), missing returns 10003 |
| QQ | `upload_file` | Requires `target_type` (user / group) + `target_id` (compatible with `group_id` / `user_id`), missing returns 10003 |
| YHU | `get_group_member_list` | Additional optional parameter `keywords` (search filter) |

## Related Documents

**To confirm the parameters and return fields of actions**:
- [API Action Standard](api-action-spec.md) - Unified interface specification and file action framework fallback for 31 actions
- [API Response Standard](api-response.md) - retcode segmentation and standard response structure

**To implement / complete standard actions for adapters**:
- [Adapter Standardization Guide (General)](standardization-guide.md) - OB12 baseline and extension release process
- [Send Method Specification](send-method-spec.md) - Send DSL and reverse conversion of Raw_ob12

**To see the complete features and extended actions of a platform**:
- [Platform Features Guide](../platform-guide/README.md) - Platform capability and extension declaration