# Event Records (records)

> [!TIP]  
> **When to read this**: When you need to query the complete timeline of API calls, connection status, and inbound non-message events (panel timeline / troubleshooting audit). If not needed, you can skip it without affecting message sending and receiving.

The event records consolidate three types of runtime events into a dedicated table `records`, complementing the conversation inbox ([transcript](transcript.md)): **the inbox manages message content, while the records track "what happened."**

| Category (kind) | Direction | Data Source (lifecycle event) | Content |
|------|------|------|------|
| `api` | out | `api.call` | Adapter API calls: action name / status (ok / failed / denied) / duration / masked parameter summary |
| `event` | in | `adapter.event.receive` | Inbound non-message events (notice / request, etc.): detail_type / target ID / alt text summary / field sampling |
| `connection` | — | `adapter.status.change` / `adapter.bot.online` / `adapter.bot.offline` / `server.websocket.connect` / `server.websocket.disconnect` | Connection status: adapter online/offline / Bot online/offline / WS connection disconnect reason |

{!--< tips >!--}
1. Message events are not archived in the records — all message content is stored in the conversation inbox (transcript), with only event summaries kept in the records.
2. Meta heartbeat events are not archived by default (due to high volume and limited troubleshooting value); enable explicitly via `records.meta_events = true`.
3. The records do not affect any business paths: writes are buffered in memory and asynchronously batched to disk; if disabled, callbacks are skipped directly.
{!--< /tips >!--}

## Configuration (`[ErisPulse.records]`)

| Configuration Item | Default Value | Description |
|--------------------|---------------|-------------|
| `enabled` | `true` | Main switch; if disabled, no records of the three types will be written to the database. |
| `api` | `true` | API call records. |
| `connection` | `true` | Connection status records. |
| `events` | `true` | Inbound non-message event records. |
| `meta_events` | `false` | Archive meta heartbeat events (large volume, disabled by default). |
| `max_rows` | `5000` | Maximum number of rows to retain in the entire table (keeps the latest; 0 = no truncation by row count). |
| `ttl_hours` | `72` | Global expiration time (in hours; 0 = never expires), expired records are lazily cleaned up. |

## Data Masking Contract

The ledger is designed for troubleshooting and auditing purposes. **Parameters and details are bounded summaries and do not store the original full text**:

- **API Parameters** (masked during `api.call` payload construction): Key names are preserved, values are converted to strings and truncated to 120 characters, with a maximum of 8 parameters. If the key name matches a sensitive pattern (`token` / `password` / `secret` / `authorization` / `credential` / `api_key` / `access_key`, case-insensitive), the value is replaced with `***`.
- **Event Details**: Includes location fields (`detail_type` / `sub_type` / target ID) + truncated alt text (500 characters) + sampled masked fields (up to 8, with the same sensitive key masking applied); the full message body is stored in the inbox, while the ledger retains only a summary.
- **Single Detail Limit**: If serialized content exceeds 2000 characters, it is downgraded to a `_truncated` single-key structure (retaining the initial content, while the JSON remains parseable).

## Query (Module API)

```python
records = sdk.records

# API calls in the last hour
rows = records.query(kind="api", seconds=3600)
for r in rows:
    print(r["ts"], r["platform"], r["name"], r["status"], r["duration_ms"], r["detail"])

# Timeline by trace ID (same source as inbox's trace_id, cross-table alignment possible)
timeline = records.query(trace_id="abc123", limit=50)

# All connection events
conn = records.query(kind="connection")
```

Row structure: `{kind, direction, platform, name, status, duration_ms, detail, trace_id, ts}`. Queries include buffered rows not yet persisted (reads your writes within the same process); manually flush with `records.flush()` / `await records.aflush()`.

Writing is pure in-memory buffering and returns immediately (microsecond level), with background tasks submitting batch transactions per second; when storage is unreachable, the buffer evicts the oldest rows when full, without blocking or slowing down other features (failure semantics are consistent with the [storage backend](storage-backends.md)).

## Panel Integration

It is recommended that the panel timeline merge data from two sources: the inbox (message body, `sdk.transcript`) and the ledger (event stream, `sdk.records.query()`), aligning them by `trace_id` and `ts`. The relevant API endpoints are provided by the Dashboard (`/api/records/*`, read `sdk.records`).

## Related Documentation

- [Transcript Inbox](transcript.md) - Record and query of message body (complementary to ledger)
- [Configuration](../user-guide/configuration.md) - `ErisPulse.records` configuration section
- [Storage Backends](storage-backends.md) - Semantics of storage failure and backend switching