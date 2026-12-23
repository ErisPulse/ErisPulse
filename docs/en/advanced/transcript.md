# Transcript Inbox

> [!TIP]
> **When to read this**: When you need message history, conversation recovery, or want to adjust the retention policy of the inbox. Skip this if you don't need these features; it won't affect the use of other functions.

The transcript inbox automatically records messages sent and received by the bot (organized by session key `platform:detail_type:target_id`), providing historical data for conversation recovery (`event.history`), shadow module diff, and cold start replay. This document explains its **storage model, what each retention policy knob protects**, and the real cost of runtime overrides and relaxed limits.

> Please read the "Risks and Audits" section before changing limits—each knob exists for a reason.

## How It Works

```
Message ──append()──▶ Write Buffer (in-memory deque, hard limit 4096 rows)
                        │  Batched to disk every 1 second (≤64 rows per batch, per transaction)
                        ▼
              Storage Backend's transcript table (default sqlite)
                        │  Lazy-triggered retention cleanup after ~32 appends
                        ▼
              ┌─ FIFO trimming per session (max_per_session, default 50 rows)
              └─ Global TTL deletion (ttl_hours, default 168 = 7 days)
```

Three layers of protection guard against different risks:

| Knob | Default | Protects | Consequence of disabling (set to 0) |
|------|---------|----------|-------------------------------------|
| Write buffer limit | 4096 rows (constant, not configurable) | **Memory**: Prevents RAM explosion during storage unavailability | Cannot be disabled—this is the memory defense |
| Single message truncation | 2000 characters (constant, not configurable) | Memory/disk usage per single message | Cannot be disabled |
| `max_per_session` | 50 rows per session | **Disk growth**: Prevents infinite accumulation of session history | Session history grows infinitely |
| `ttl_hours` | 168 (7 days) | **Disk growth**: Prevents infinite accumulation of global session history | `transcript` table grows infinitely |

Key insight: **The write buffer has a hard limit, so relaxing retention policies won't directly explode memory**; the real risk lies in the storage layer and downstream consumers (see next section).

> [!TIP]
> **Applications that don't need session memory can disable it entirely**: `ErisPulse.transcript.enabled = false`
> This stops automatic recording of inbound/outbound messages—neither memory buffers nor storage are written, saving constant memory usage and ongoing storage layer I/O. The transcript inbox mainly serves AI context injection and anti-repetition needs. For deployments (like purely command-based bots) that don't use either, it's recommended to disable it.

## Configuration

```toml
[ErisPulse.transcript]
enabled = true          # Whether to automatically record
max_per_session = 50    # Number of rows to retain per session (0 = disable session trimming)
ttl_hours = 168.0       # Global retention duration (hours, 0 = never clean up)
self_echo = "bot"       # Inbound bot echo handling: bot / skip / user
```

Environment variables also override these settings: `ERISPULSE_TRANSCRIPT_MAX_PER_SESSION`, `ERISPULSE_TRANSCRIPT_TTL_HOURS`, `ERISPULSE_TRANSCRIPT_SELF_ECHO`.
Configuration changes take effect hot (within the write buffer flushing rhythm, with a maximum delay of ~1 second).

> [!TIP]
> **Disable it if you don't need session memory**: The only consumers of the inbox are conversation recovery, shadow diff, and cold start replay. If your bot (or deployed module) doesn't use these capabilities at all, setting `enabled = false` saves the inbox's memory buffer and background batch flushing I/O—message handling and command processing are completely unaffected.

## Message Attribution (sender and meta)

Each record returned by all query interfaces (`get` / `recent` / `get_by_trace` / `event.history`) is unified with attribution fields to distinguish "who said it / which module sent it":

| Field | Meaning |
|-------|---------|
| `sender` | Sender identifier: `user_id` for inbound, bot account / `self.user_id` for outbound (echo) |
| `meta` | Metadata at the time of recording (whitelist contract, not complete raw event) |

`meta` whitelist:

- **Inbound**: `nickname` (nickname at the time of event, later reverse lookup gets "current nickname"), `self_id` (bot account), `sub_type`, `message_id`; Echo messages additionally include `self_echo: true`; When `message` array is present, original native message segments `message` (see below) are additionally saved;
- **Outbound**: Context of sending (`platform` / `method` / `detail_type` / `target_id` / `bot_id` / `trace_id` / `preview`) and `module` (module of origin, see below).

For older records (before `meta` column era), `meta` is `{}`; calling `meta.get("nickname", "")` naturally degrades; if the storage backend does not support `ALTER`, it silently reverts to `{}`.

### Outbound Attribution (meta.module)

Multiple modules on the same instance can send messages (chat, management, scheduled reminders). The `meta.module` field of outbound records identifies the sending origin, with priority order `current_owner > current_caller > ""`:

| Sending Scenario | module value |
|------------------|--------------|
| When module code is called via `module.call` | Target module name |
| When sending within a module's event handler | Module name that registered the handler (automatically injected during dispatch) |
| Framework itself / no module context | `""` |

The `message.sent` / `message.sending` hook payload (send_ctx) also carries the `module` field.

### Inbound Bot Echo (self_echo)

Some platforms/protocol ends echo back messages sent by the bot itself as message events (e.g., OneBot v11's `report-self-message`, Telegram outgoing message). The framework identifies echoes before recording inbound messages by checking `self.user_id == user_id` and processes them according to the `self_echo` configuration:

| Value | Behavior |
|-------|----------|
| `"bot"` (default) | Still recorded, but `role="bot"`, `sender=self_id`, `meta.self_echo=true` |
| `"skip"` | Not recorded (adapter also triggers `message.sent` at the same time, naturally resulting in outbound records) |
| `"user"` | Record as `role="user"` (old behavior, compatibility escape hatch) |

For platforms that do not echo back (`self.user_id != user_id` always holds), behavior is identical to when this feature is disabled.

### Native Message Segments (meta.message)

When inbound messages contain media, the inbox saves the event's `message` array in `meta.message`—**native OneBot12 message segments, with structure and key names preserved as-is**, without introducing a separate media vocabulary:

```python
{
    "message": [
        {"type": "text", "data": {"text": "Look at this "}},
        {"type": "image", "data": {"file_id": "AgACAgUAAxk...", "url": "https://..."}},
        {"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA...", "emoji": "😂"}},
    ]
}
```

Media segments reference resources via `file_id` (OneBot12 baseline form), and parsing back content follows the standard action `adapter.Api.get_file(file_id)`; when adapters provide `url` (receive backlink, superset extension), it is retained, and the panel can directly render it. Platform extension segments (such as `telegram_sticker`) are also saved as-is.

Only size constraints are applied during storage, without altering segment structure:

| Rule | Behavior |
|------|----------|
| Binary not stored | Only the `base64://` scheme is kept (payload discarded); bytes values discarded |
| Invalid segment | Segments that are not dict or lack `type` are discarded |
| Volume limit | If serialization exceeds 4000 characters, text segments are removed first (full text in `text`), and if still exceeds, segments are removed from the tail |
| Exception isolation | If input shape is abnormal, `meta.message` is omitted, but the message text is still recorded |

Message text remains in `text` (i.e., `alt_message`, such as `[Image]`), while `meta.message` is its native segment form. When modules manually archive messages with media, they place the event's own `message` array into `meta` (size constraints are the responsibility of the caller—do not put inline binary into `meta`):

```python
from ErisPulse.Core.transcript import transcript

transcript.append(
    event, "user", event.get("alt_message", ""),
    meta={"message": event.get("message")},
)
```

> Outbound messages currently only archive text previews, not message segments; file resource backend (`file_id` upload and parsing) is ready, and outbound message segment archiving is reserved for future integration.

### Filtering recent by session

```python
from ErisPulse import transcript

# Global time window across sessions (cold start replay semantics, default)
transcript.recent(3600)

# Limit to single session: server-side filtering, avoiding global pull and client-side session_key comparison
transcript.recent(3600, session_key="onebot11:group:123")
```

`session_key=None` maintains cross-session semantics; empty string `""` is equivalent to no filtering (tolerance).

## Runtime Override API

When dynamic adjustment is needed at runtime (e.g., temporarily extending retention for a specific scenario):

```python
from ErisPulse import transcript

# Override (overrides configuration; only in-memory, restored to config values after restart)
transcript.set_retention(max_per_session=500, ttl_hours=24 * 30)

# Query effective values and their sources
transcript.get_retention()
# {'max_per_session': 500, 'ttl_hours': 720.0, 'overridden': ['max_per_session', 'ttl_hours']}

# Restore to configuration values
transcript.reset_retention()
```

- Passing `0` disables the corresponding policy (logs a warning); negative values raise `ValueError`;
- The override takes effect at the next retention cleanup (lazy, with a maximum delay of ~32 appends);
- The `transcript` singleton can be imported from the root package or `sdk.transcript`.

### Manual Archiving and Flushing (append / flush)

Message recording is handled automatically by the framework pipeline; non-message interactions (button clicks, payment callbacks, external webhook) can also be archived into the same session timeline, paired with `get_by_trace` to make custom events diagnosable by `explain_trace`:

```python
from ErisPulse import transcript

transcript.append(
    "onebot11:12345",                 # Event object / dict / session key string all work
    role="bot",
    text="User clicked button: pay_ok",
    event_id="evt_click_1024",
    meta={"order_id": "A-1024"},      # Attribution metadata (whitelist contract)
)

await transcript.aflush()             # Asynchronous forced flush (call before assertions in scripts/tests)
```

- `append` returns immediately after entering the memory buffer (microsecond level), and is cleaned up according to the retention policy; `flush` / `aflush` writes immediately to storage, and query interfaces automatically merge unflushed buffer rows
- `session` must match the target session (reuse the session key from the message event), otherwise the archive falls into a separate session timeline

## Risks and Audits: Read Before Relaxing Limits

Disabling `max_per_session` / `ttl_hours` (or significantly increasing them) causes the `transcript` table to grow **indefinitely** with message volume. The consequences chain:

1. **Disk full**—sqlite single file grows continuously, exhausting disk space, making the framework's storage layer unavailable;
2. **Query degradation**—the scan cost of `get()` / `recent()` / `get_by_trace()` increases with table growth;
3. **Downstream memory pressure (real source of OOM)**—consumers that load entire history into memory (conversation recovery with history, panel full fetch, your business code `get(session, n)` with large n) will consume memory as the table grows, potentially triggering OOM kill in extreme cases.

**Before relaxing limits, ask yourself three things**: How long of history do you need? How large? Who will clean it up? If the answer depends on "never deleting," the correct approach is usually external archiving (regularly moving old data to a dedicated database), rather than letting the inbox retain indefinitely.

Audit methods (regularly check table size):

```python
# Query row count and volume via ORM/SQL builder (example for sqlite)
from ErisPulse import storage

row = storage.Table("transcript").raw_sql("SELECT COUNT(*) AS n FROM transcript")
```

```sql
-- Direct query on sqlite file (table volume)
SELECT COUNT(*) FROM transcript;
```

A "retention policy has been disabled" warning log indicates someone set the policy to 0—please confirm it was your operation.

## Boundaries with Other Mechanisms

- **Interactive session timers / wait_reply**: See [Interactive Session System](docs/en/quick-start.md), unrelated to the inbox;
- **Conversation recovery with history**: `resume(with_history=N)` retrieves the most recent N rows from the inbox—after the inbox is trimmed, the recoverable history shortens (increasing `max_per_session` extends the recoverable window);
- **Shadow module diff**: Relies on `get_by_trace` trace queries; a short TTL inbox shortens the diff window.

## Related Documentation

- **Places that consume inbox history**: Conversation recovery [Conversation](docs/en/quick-start.md), event-level reading [event.history](docs/en/quick-start.md#transcript-inbox-eventhistory), shadow diff [Shadow Modules and Gradual Promotion](docs/en/quick-start.md#shadow-modules-and-gradual-promotion)
- **Events other than messages (API calls / connection status / inbound non-message events)** → [Event Ledger](docs/en/quick-start.md#event-ledger)
- **Storage interfaces used for auditing table size** → [Storage Backend](docs/en/quick-start.md#storage-backend) and [SQL Query Builder](docs/en/quick-start.md#sql-query-builder)