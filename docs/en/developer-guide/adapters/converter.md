# Event Converter Implementation Guide

> [!TIP]
> **When to read this**: Required reading for adapter development path (Event Converter). Skip if not needed; it does not affect the use of other features.

After the adapter receives a native event from the platform, the event converter (Converter) transforms it into the unified OneBot12 standard format of ErisPulse — the way platform events enter the framework is determined by this single class.

## Converter Responsibilities

```
Platform Native Event ──→ Converter.convert() ──→ OneBot12 Standard Event
```

The Converter is only responsible for **forward conversion** (receiving direction), converting the platform's native event data into the OneBot12 standard format. Reverse conversion (sending direction) is handled by the `Send.Raw_ob12()` method.

### Core Principles

1. **Lossless Conversion**: The original data must be fully preserved in the `{platform}_raw` field
2. **Standard Compatibility**: The converted event must conform to the OneBot12 standard format
3. **Platform Extension**: Platform-specific data is stored in fields with the `{platform}_` prefix

## BaseConverter Base Class (Recommended)

Starting from version 2.7.0, the framework provides the `BaseConverter` base class (`ErisPulse.Core.Bases`), which encapsulates the **common field construction** and **common message segment helpers** for OneBot12 events, allowing the converter to focus solely on type mapping:

```python
from ErisPulse.Core.Bases import BaseConverter


class MyConverter(BaseConverter):
    def __init__(self):
        super().__init__(platform="myplatform")

    def convert(self, raw_event: dict) -> dict | None:
        if not isinstance(raw_event, dict):
            return None
        event_type = raw_event.get("type", "")
        base = self.build_base_event(raw_event, event_type)  # id/time/platform/self/raw
        if event_type == "message":
            base["type"] = "message"
            base["detail_type"] = "group" if raw_event.get("group_id") else "private"
            base["user_id"] = str(raw_event.get("sender_id", ""))
            base["message"] = [self.text(raw_event.get("content", ""))]
            base["alt_message"] = raw_event.get("content", "")
            return base
        return None
```

`build_base_event()` already fills in the common fields:

| Field | Source |
|------|------|
| `id` | `raw_event["event_id"]`, UUID generated if missing |
| `time` | `raw_event["timestamp"]`, current time if missing |
| `platform` | `platform` passed during construction |
| `self` | `{"platform": ..., "user_id": raw_event["bot_id"]}` |
| `{platform}_raw` | Original event (satisfies the "lossless conversion" principle) |
| `{platform}_raw_type` | Original event type |

Common message segment helper methods (all static methods, directly reusable):

```python
converter.text("hi")          # {"type": "text", "data": {"text": "hi"}}
converter.at("123456")        # {"type": "mention", "data": {"user_id": "123456"}}
converter.image("file.png")   # {"type": "image", "data": {"file": "file.png"}}
```

> When manually implementing, the construction of common fields in `build_base_event` is boilerplate code that must be repeatedly written. Using `BaseConverter` eliminates this part and naturally satisfies "lossless conversion" (the original event always goes into `{platform}_raw`).

## convert() Method

### Method Signature

```python
def convert(self, raw_event: dict) -> dict:
    """
    Convert platform native event to OneBot12 standard format

    :param raw_event: Platform native event data
    :return: OneBot12 standard format event dictionary
    """
    pass
```

### Return Value Structure

The converted event dictionary should include the following standard fields:

```python
{
    "id": "Unique event ID",
    "time": 1234567890,           # Unix timestamp (seconds)
    "type": "message",             # Event type
    "detail_type": "private",      # Detailed type
    "platform": "myplatform",      # Platform name
    "self": {
        "platform": "myplatform",
        "user_id": "bot_user_id"
    },

    # Message event fields
    "user_id": "sender_id",
    "message": [...],              # List of OneBot12 message segments
    "alt_message": "Plain text content",

    # Must preserve original data
    "myplatform_raw": { ... },     # Full native event data
    "myplatform_raw_type": "Original event type name",
}
```

## Required Field Mapping

### Common Fields (All Event Types)

| OB12 Field | Type | Description |
|-----------|------|------|
| `id` | str | Unique event identifier |
| `time` | int | Unix timestamp (seconds) |
| `type` | str | Event type: `message` / `notice` / `request` / `meta` |
| `detail_type` | str | Detailed type: `private` / `group` / `friend` etc. |
| `platform` | str | Platform name, consistent with adapter registration name |
| `self` | dict | Bot information: `{"platform": "...", "user_id": "..."}` |

### Message Event Additional Fields

| OB12 Field | Type | Description |
|-----------|------|------|
| `user_id` | str | Sender ID |
| `message` | list[dict] | List of OneBot12 message segments |
| `alt_message` | str | Plain text fallback content |

### Notice Event Additional Fields

| OB12 Field | Type | Description |
|-----------|------|------|
| `user_id` | str | Related user ID |
| `operator_id` | str | Operator ID (e.g., group member changes) |

## Event Contract for Mentioning Identity

The framework's command mentioning identity (`must_at_bot` / `ignore_other_mentions`), @ mention preference (exemption from cross-account deduplication for mentioned accounts), and echo filtering all depend on two conversion products:

1. **mention segment**: Platform @ event is converted to `{"type": "mention", "data": {"user_id": "..."}}`, if `user_id` is missing, the framework cannot see this mention (`@all` broadcast forms do not produce `user_id`, and are not counted as mentions)
2. **`self` field**: `{"platform": ..., "user_id": "bot ID"}`, multi-account adapters should also include `account_id` (account name) — the framework uses this to determine if the mentioned account is its own account

The framework's behavior when conversion products are missing (also the troubleshooting direction for issues like "command not triggered / mention interception not effective"):

| Missing Product | Behavior |
|---|---|
| No mention segment produced | The framework cannot see any mentions: `must_at_bot` is never satisfied (all group commands are rejected); `ignore_other_mentions` does not block any messages (commands mentioning other accounts are triggered as usual) |
| No `self` field produced | The bot's identity is unknown: `must_at_bot` is always considered not mentioned (group commands are rejected); `ignore_other_mentions` does not take effect (remains permissive, does not reject mentions of others); echo filtering degrades to `user_id` comparison |

When inheriting the `AccountAdapter` base class, the `self` field is automatically completed by the base class (see [Adapter Core Concepts](core-concepts.md)), and the converter only needs to produce mention segments.

## Message Segment Conversion

OneBot12 standard defines the following message segment types:

```python
# Text
{"type": "text", "data": {"text": "Hello"}}

# Image
{"type": "image", "data": {"file": "https://example.com/img.jpg"}}

# Audio
{"type": "audio", "data": {"file": "https://example.com/audio.mp3"}}

# Video
{"type": "video", "data": {"file": "https://example.com/video.mp4"}}

# File
{"type": "file", "data": {"file": "https://example.com/doc.pdf"}}

# @ Mention
{"type": "mention", "data": {"user_id": "123"}}

# @ All
{"type": "mention_all", "data": {}}

# Reply
{"type": "reply", "data": {"message_id": "msg_123"}}
```

If the platform does not support certain message segment types, you can omit those segments or convert them to the closest standard type.

## alt_message Rendering Convention

`alt_message` is the plain text fallback content for message events, used for log archiving, `extract_text` text matching, and command distribution fallback. When each adapter generates `alt_message`, it should follow the following conventions (especially note the mention segment):

- **mention segment** is prioritized to render as `@nickname`; if the platform does not provide a nickname, it falls back to `@{user_id}`; if `user_id` is `all` (for `@all` mentions), it renders as `@全体成员`
- If both nickname and `user_id` are missing, omit this segment; do not output an empty `"@"` — such as `"@ 帮助"` would pollute text matching and command parsing
- Be careful with the `data.get("user_name", fallback)` trap: if constructing a message segment, `user_name` is set to an empty string by default, the key exists and the fallback never takes effect; use the `data.get("user_name") or data.get("user_id")` format
- The rendering style of other message segments (e.g., `[图片]`, `[语音]`) and the concatenation method between segments (`""` or `" "`) should maintain the adapter's existing conventions, without enforcing uniformity

```python
# Example of rendering mention segment
data = seg.get("data") or {}
user_id = str(data.get("user_id") or "").strip()
user_name = str(data.get("user_name") or "").strip()
if user_id == "all":
    parts.append("@全体成员")
elif user_name:
    parts.append(f"@{user_name}")
elif user_id:
    parts.append(f"@{user_id}")
```

## Platform Extension Fields

Platform-specific data should be stored with the `{platform}_` prefix to avoid conflicts with standard fields:

```python
{
    # Standard fields
    "type": "message",
    "detail_type": "group",
    # ...

    # Platform extension fields
    "myplatform_raw": { ... },          # Original event data (required)
    "myplatform_raw_type": "chat",      # Original event type (required)

    # Other platform-specific fields
    "myplatform_group_name": "Group Name",
    "myplatform_sender_role": "admin",
}
```

> **Important**: The `{platform}_raw` field is required; ErisPulse's event system and modules may depend on it to access platform-specific raw data.

## Complete Example

Here is a complete implementation of a Converter:

```python
class MyConverter:
    def __init__(self, platform: str):
        self.platform = platform

    def convert(self, raw_event: dict) -> dict:
        event_type = raw_event.get("type", "")

        base_event = {
            "id": raw_event.get("id", ""),
            "time": raw_event.get("timestamp", 0),
            "platform": self.platform,
            "self": {
                "platform": self.platform,
                "user_id": raw_event.get("self_id", ""),
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": event_type,
        }

        if event_type == "chat":
            return self._convert_message(raw_event, base_event)
        elif event_type == "notification":
            return self._convert_notice(raw_event, base_event)
        elif event_type == "request":
            return self._convert_request(raw_event, base_event)

        return base_event

    def _convert_message(self, raw: dict, base: dict) -> dict:
        base["type"] = "message"
        base["detail_type"] = "group" if raw.get("group_id") else "private"
        base["user_id"] = raw.get("sender_id", "")
        base["message"] = self._convert_message_segments(raw.get("content", ""))
        base["alt_message"] = raw.get("content", "")

        if raw.get("group_id"):
            base["group_id"] = raw["group_id"]

        return base

    def _convert_message_segments(self, content: str) -> list:
        segments = []
        if content:
            segments.append({"type": "text", "data": {"text": content}})
        return segments

    def _convert_notice(self, raw: dict, base: dict) -> dict:
        base["type"] = "notice"
        notification_type = raw.get("notification_type", "")

        if notification_type == "member_join":
            base["detail_type"] = "group_member_increase"
            base["user_id"] = raw.get("user_id", "")
            base["group_id"] = raw.get("group_id", "")
            base["operator_id"] = raw.get("operator_id", "")
        elif notification_type == "friend_add":
            base["detail_type"] = "friend_increase"
            base["user_id"] = raw.get("user_id", "")

        return base

    def _convert_request(self, raw: dict, base: dict) -> dict:
        base["type"] = "request"
        request_type = raw.get("request_type", "")

        if request_type == "friend":
            base["detail_type"] = "friend"
            base["user_id"] = raw.get("user_id", "")
            base["comment"] = raw.get("message", "")
        elif request_type == "group_invite":
            base["detail_type"] = "group"
            base["group_id"] = raw.get("group_id", "")
            base["user_id"] = raw.get("inviter_id", "")

        return base
```

## Rich Media Message Conversion Example

Platform messages typically include rich media content such as images, @mentions, and replies. Here is an example of `_convert_message_segments` handling multiple message types:

```python
def _convert_message_segments(self, raw_content: list) -> list:
    """Convert platform native message segment list to OneBot12 standard message segments"""
    segments = []

    for item in raw_content:
        item_type = item.get("type", "")

        if item_type == "text":
            segments.append({
                "type": "text",
                "data": {"text": item.get("content", "")}
            })

        elif item_type == "image":
            file_url = item.get("url") or item.get("file_id", "")
            segments.append({
                "type": "image",
                "data": {"file": file_url}
            })

        elif item_type == "at":
            segments.append({
                "type": "mention",
                "data": {"user_id": item.get("target_id", "")}
            })

        elif item_type == "reply":
            segments.append({
                "type": "reply",
                "data": {"message_id": item.get("reply_to_id", "")}
            })

        elif item_type == "at_all":
            segments.append({"type": "mention_all", "data": {}})

        else:
            segments.append({
                "type": "text",
                "data": {"text": f"[Unsupported message type: {item_type}]"}
            })

    return segments
```

## Common Pitfalls

### 1. Missing `{platform}_raw` Field

This is the most common mistake. Missing the raw data field will cause modules to be unable to access platform-specific information.

```python
base_event["myplatform_raw"] = raw_event        # Required!
base_event["myplatform_raw_type"] = event_type   # Required!
```

### 2. Incorrect Timestamp Format

OneBot12 standard requires the `time` field to be a Unix second-level timestamp (integer). If your platform returns a millisecond timestamp or an ISO-formatted string, you need to convert it:

```python
import time

# Milliseconds → Seconds
"time": raw_event.get("timestamp", 0) // 1000

# ISO String → Seconds
"time": int(time.mktime(time.strptime(raw_event["created_at"], "%Y-%m-%dT%H:%M:%S")))
```

### 3. Missing `self` Field

The `self` field contains bot's own information, with `user_id` being the bot's account ID. This field is crucial in multi-bot scenarios:

```python
"self": {
    "platform": self.platform,
    "user_id": raw_event.get("bot_id", ""),   # Bot's own ID
}
```

### 4. Using Non-standard `detail_type` Values

`detail_type` must use the values defined by OneBot12 standard, such as `private`, `group`, `friend_increase`, `group_member_increase`, etc. Do not use platform-specific naming.

### 5. Bidirectional Consistency

Ensure that the message segment types generated by the Converter correspond to the methods supported by the Send side. For example, if the Converter converts the platform's image message to `{"type": "image", ...}`, then the Send side's `Image()` method must be able to handle image sending.

## Best Practices

1. **Always Preserve Original Data**: The `{platform}_raw` field must not be omitted
2. **Use Standard Message Segments**: Try to convert platform messages into OneBot12 standard message segments
3. **Set `detail_type` Reasonably**: Use standard types (`private`/`group`/`channel` etc.), do not customize
4. **Handle Edge Cases**: Original events may lack certain fields; use `.get()` and provide reasonable default values
5. **Performance Consideration**: `convert()` is called on every event; avoid performing time-consuming operations within it

## Related Documentation

### Continue Adapter Development Path

- [Adapter Core Concepts](core-concepts.md) - Adapter overall architecture
- [SendDSL Detailed Explanation](send-dsl.md) - Reverse conversion (sending direction)

### Follow Official Specifications

- [Event Conversion Standard](../../standards/event-conversion.md) - Official event conversion specification
- [Session Type System](../../standards/session-types.md) - Session type mapping rules