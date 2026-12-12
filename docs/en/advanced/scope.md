# Scope

> [!TIP]
> **When to read this**: When you need to control module availability, event admission, or outbound action restrictions. Skip if not needed, as it does not affect the use of other features.

> **What you will learn**: The configuration paths, determination priorities, and rejection behaviors for the three scope dimensions (module availability / event admission / outbound actions), the usage of runtime APIs, and how interception is observable (via the `scope.blocked` event).
>
> **This section does not cover**: Resource ownership and unload/reclaim (see [Ownership (owner) System](ownership.md)); command ACL and event override (see [Event Handling Introduction](../getting-started/event-handling.md)).

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Scope answers four questions: **Which modules are available, which events are admitted, what text does a module process, and what outbound actions can a module perform**. Control is entirely given to the user: at the **top level** of module / adapter / processor / outbound call registration (via configuration `ErisPulse.scope` or runtime `sdk.scope`), the scope is declared uniformly. The event pipeline automatically reads and executes the scope at the entry, processor filtering, and outbound gate.

| Dimension | Controls what | Rejection behavior | Configuration path |
|------|---------|---------|---------|
| **① Module** | Which modules are available (three levels: platform / Bot / session) | The filtered module does not trigger or reply (broadcasts the `scope.blocked` event; matched commands are still claimed and blocked) | `scope.platforms / bots / sessions` |
| **② Identity** | Whether to admit events (four levels: adapter / Bot / session / user) | The event is completely discarded at the entry (broadcasts the `scope.blocked` event) | `scope.identity.*` |
| **③ Outbound** | Which outbound calls a module can initiate (message / API / request, method-level white/black list) | Returns a failure response (retcode=34601) | `scope.actions` |

> **Related systems**: Commands are special message event processors, and their user white/black lists (ACL) and implementation parameter overrides are self-contained by the command system (`ErisPulse.event.command`). See [Event Handling Introduction](../getting-started/event-handling.md) and [Configuration Guide](../user-guide/configuration.md).

{!--< tips >!--}
1. Import the singleton via `from ErisPulse.Core import scope` (`sdk.scope` refers to the same object)
2. Determination: `scope.is_allowed(...)` / `scope.is_identity_allowed(...)` / `scope.is_action_allowed(...)` correspond to the three gates ①②③
3. Read/write: Dimensional parameter methods (IDE can auto-complete) — `scope.set_module(...)` / `scope.set_identity(...)` / `scope.set_action(...)`; there are also dictionary-style fallback methods `scope.get(path)` / `scope.set(path, v)` / `scope.delete(path)`
4. Event handler text condition override is described in [Event Handling Introduction · Event Override](../getting-started/event-handling.md#event-override-no-code-modification-overrides-behavior-of-any-event-type); command ACL / parameter override is described in [Event Handling Introduction](../getting-started/event-handling.md)
{!--< /tips >!--}

## Matching Entry Syntax (Unified Across the System)

All "name lists" in scope (module names, identity keys, outbound entries) share the same matching syntax (via `ErisPulse.Core.text_match`):

| Syntax | Example | Description |
|------|------|------|
| Exact name | `"Chat"` | Full value comparison, **case-insensitive** |
| Glob | `"Tool*"`、`"spam_*"` | `*` for any string / `?` for single character / `[seq]` for character set, case-insensitive |
| Regex | `"re:^Danger.*"` | Prefix with `re:` for regex `search` match, default case-insensitive |

- Invalid regex **silently degrades** to "no match" (no error thrown, no crash)
- Decorator parameters (`pattern=` / `regex=`) have fixed semantics: `pattern` is glob, `regex` is the raw regex source (without `re:` prefix); regex entries in scope configuration **must** have the `re:` prefix

## Global Fallback: `default_allow`

`default_allow` is the **single global fallback switch** (default `true`), affecting two determination dimensions:

- **Module dimension**: If no binding is matched → `default_allow` decides allow/deny
- **Identity dimension**: If no policy is matched → `default_allow` decides allow/deny

Setting it to `false` enables "implicit deny" strict mode: whitelist-based management, where **anything not explicitly allowed is denied**.

> **Exception**: The outbound dimension ③ is **not affected** by `default_allow` — it is an independent tightening switch, defaulting to fully allow, with restrictions only via explicit rules (framework-level owner-empty calls are always allowed). This strict global mode does not accidentally block all module message replies. Command ACL has an independent `ErisPulse.event.command.default_allow` fallback, which does not interfere.

## Configuration File

```toml
[ErisPulse.scope]
default_allow = true        # Global fallback (false = implicit deny strict mode)
cache_size = 1024           # LRU cache size

# ── ① Module dimension (priority: session > Bot > platform) ──
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]   # Whitelist: exact name / glob / re: regex
blocked = ["re:^Danger"]
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Chat"]
merge = true                  # Append on top of platform-level binding (default: overall overwrite)
[ErisPulse.scope.sessions.onebot11."789012345"]
modules = ["Chat"]

# ── ② Identity dimension (priority: user > session > Bot > adapter) ──
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                   # Discard all events from this adapter
[ErisPulse.scope.identity.bots.onebot11."123456"]
deny = true
[ErisPulse.scope.identity.sessions.onebot11."g_blocked"]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true
[ErisPulse.scope.identity.users.onebot11."u_bad"]
deny = true
[ErisPulse.scope.identity.users.onebot11."spam_*"]   # Table names support glob / re: regex
deny = true

# ── ③ Outbound dimension (default: fully allow, restrict only via explicit rules) ──
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                    # Disable all sending
api = { allow = ["get_*"] }                               # Allow only query-type standard APIs
request = { deny = true }                                 # Disable request handling
```

## ① Module Dimension

**In one sentence**: Control "which modules are available in this context" via platform / Bot / session binding at three levels. Filtered modules do not trigger or reply (matched commands are still claimed and blocked).

Answer "which modules are available in a certain context." By default, all are open; filtering starts only after configuration binding. **Modules and adapters require no changes**.

```mermaid
flowchart TD
    A["Event arrives at a module's handler/command"] --> B{"scope.is_allowed<br/>(platform, bot, module, session)"}
    B --> C{"Parse chain: session-level > Bot-level > platform-level<br/>(if sub-level merge = true, merge entries step by step)"}
    C -->|"Matched"| D["blocked matched → deny<br/>modules non-empty → only whitelist allowed<br/>both empty → default_allow"]
    C -->|"Not matched"| E["default_allow (default true = allow)"]
    D -->|"Deny"| Z["No reply<br/>(broadcasts `scope.blocked` lifecycle event; matched commands are still claimed and blocked)"]
```

- **Parse priority**: session-level > Bot-level > platform-level. Higher priority bindings **fully overwrite** lower ones; if a sub-level binding has `merge = true`, it becomes a **per-entry union** with lower-level bindings (`merge` itself is a control key, not counted as an entry)
- **Default semantics**: Filtered modules' commands and handlers do not trigger or reply, visible in TRACE-level logs (`core.scope.denied`). The interception also broadcasts the `scope.blocked` lifecycle event (subscribe to observe who is blocked and why). Matched **commands** are still claimed and blocked — command text is not passed to lower-level message handlers, eliminating the ambiguity of double responses after command rejection
- **Framework-level handlers** (`scope_exempt=True` or owner is empty) are not affected; module names that are empty (framework-level resources) are always allowed
- **Session-aware help and command query**: Command query APIs (`command.help` / `get_command` / `get_commands` / `get_group_commands` / `get_visible_commands`, and `module.get_commands_overview`) support optional `event=` or explicit `platform=` / `bot_id=` / `session_id=` keywords — commands from unavailable modules in the current session no longer appear in results (return `None` for `get_command`, and treat single-command help as "unregistered," consistent with default semantics); if no context is provided, full behavior is maintained

### Binding Inheritance (merge)

The default semantics of full overwrite are clear and predictable; if you need to **append** to the upper-level binding, write `merge = true` in the sub-level:

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool"]      # Platform-level: allow Chat, Tool

[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true                    # The actual effective modules for this Bot = ["Chat", "Tool", "Music"]
```

- **Merge rules**: `modules` and `blocked` each take the **union**; `blocked` still takes precedence over `modules` within the binding
- **Chained merging**: Platform → Bot → session merges step by step, with each level independently deciding `merge` or overwrite

## ② Identity Dimension (Event Admission)

**In one sentence**: At the distribution entry, completely discard "events that should not be received" via user / session / Bot / adapter strategies, with `deny` taking precedence over `allow`.

Answer "whose events are admitted." Events rejected at the **distribution entry are completely discarded** — they do not enter middlewares or any handler (including framework-level), and are only visible in TRACE-level logs (`core.scope.identity_denied`).

- **Parse priority**: user > session > Bot > adapter, taking the most specific configured strategy; `deny` takes precedence over `allow`
- Each identity has one binding, with the binding being a binary strategy: `allow = true` or `deny = true`; the identity ID (adapter name / Bot ID / session ID / user ID) is used as the table name
- When using the identity ID as the table name, glob / regex is supported (e.g., `"spam_*"` to block a batch of spam users)
- Typical use case — `deny` at the upper level, `allow` for individual exceptions:

```toml
[ErisPulse.scope.identity.adapters.onebot11]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true   # Even if the adapter-level is denied, events from u_admin are still allowed
```

## ③ Outbound Dimension (Limit Module Outbound Calls)

**In one sentence**: Constrain the outbound actions initiated by modules (message / API / request) with method-level white/blacklists, and return `retcode=34601` if the call is rejected.

Constrain the **outbound actions** initiated by modules: message sending / standard API actions / request operations. The three actions correspond to the underlying DSL: `Event.reply` and `Send` (send), `Api` / `call_api` (api), and `Request`'s accept/reject (request). Outbound calls initiated by modules during the event handler execution carry the module owner, which is uniformly determined by this dimension.

### Rule Form (Inline Table)

Each action's rule is an inline table: `{ allow = [...], deny = true|[...] }`. Only one rule is allowed per action (TOML keys cannot be repeated, choose between full deny and fine-grained):

```toml
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                  # Disable all sending (Event.reply / Send DSL)
# Or fine-grained method-level: send = { allow = ["Text", "Image*"], deny = ["File"] }
api = { allow = ["get_*"] }                             # Only allow query-type standard APIs
# Or action-level blacklist: api = { deny = ["set_*", "leave_*"] }
request = { deny = true }                               # Disable request handling accept/reject
```

- `send` entries match **send method names** (`Text` / `Image` / `File` ...), `api` entries match **standard action names** (`get_group_info` / `set_group_name` ...)
- Entries support exact names / glob / `re:` regex (consistent with the unified system syntax, case-insensitive)
- Writing `allow` as a single string is equivalent to a single-entry list: `send = { allow = "Text" }`

### Determination Semantics

**Default: fully allow** — if not configured, or owner is empty (internal framework calls), allow. After configuring rules, determine in the following order:

1. `deny = true` → deny
2. `deny` list matches the call name → deny
3. `allow` list is non-empty and the call name is not matched (or the call has no name) → deny
4. Otherwise, allow

Rejected calls do not initiate any network requests, directly returning the standard failure response (`retcode = 34601`, see [api-response §5.3](../standards/api-response.md#53-framework-extended-return-codes-34xxx-custom-defined-low-three-bits-in-the-platform-error-segment)).

The three actions are independent, and you can limit only one.

```python
# Runtime API
sdk.scope.set_action("MyModule", "send", deny=True)              # Disable all message sending
sdk.scope.set_action("MyModule", "send", allow=["Text"])         # Allow only text messages
sdk.scope.is_action_allowed("MyModule", "send", name="Image")    # False
sdk.scope.is_action_allowed("MyModule", "api", name="get_user_info")  # Determine by rules
sdk.scope.delete_action("MyModule", "send")                      # Restore allowing
sdk.scope.get_action("MyModule", "send")                         # Current rule for this action
```

## Runtime API

The scope runtime API is layered in three tiers: **determination** (three questions), **dimensional read/write** (per-dimension `set` / `get` / `delete` parameterized methods with full type annotations, IDE can auto-complete), and **dictionary-style fallback** (dot-separated path to any section).

```python
from ErisPulse import sdk

scope = sdk.scope
```

### Determination (Three Questions)

```python
scope.is_allowed("onebot11", "123456", "Chat")                 # ① Module dimension
scope.is_allowed("onebot11", "123456", "Chat", "789012345")    # With session level
scope.is_allowed("onebot11", "123456", None)                   # Framework-level resources -> True

scope.is_identity_allowed("onebot11", "123456", "group_9", "u1")   # ② Identity dimension

scope.is_action_allowed("MyModule", "send")                    # ④ Outbound dimension
scope.is_action_allowed("MyModule", "send", name="Image")      # Fine-grained method-level
```

### ① Module Dimension

```python
# Binding (hierarchy determined by parameters: session_id > bot_id > platform level)
scope.set_module("onebot11", bot_id="123456", modules=["Chat", "Tool*"])
scope.set_module("onebot11", blocked=["re:^Danger"])                       # Platform level
scope.set_module("onebot11", bot_id="123456", session_id="g9", modules=["Chat"])  # Session level
scope.set_module("onebot11", bot_id="123456", modules=["Music"], merge=True)      # Union with existing entries
scope.set_module("onebot11", bot_id="123456", modules=["Chat"], persist=False)    # Runtime only

# Read / Delete
scope.get_module("onebot11", bot_id="123456")   # {"modules": ["Chat"], "blocked": []}
scope.delete_module("onebot11", bot_id="123456")
```

> `merge=True` is **union at write time** (merge entries with existing bindings at this level); the `merge = true` configuration key during cross-level parsing is described in the previous section [Binding Inheritance](#binding-inheritancemerge) — these are independent mechanisms.

> **Runtime binding (persist=False) semantics**: Runtime bindings are saved in a separate overlay layer, **any subsequent configuration writes / hot reloads will not overwrite them** (the configuration tree is automatically replayed in write order after rebuild, including runtime deletions). They are not persisted to disk, and are lost after process restart; runtime bindings written by the module are cleaned up when the module is unloaded. Subsequent `persist=True` writes (user-persistent semantics) to the same path will replace runtime rules.

### ② Identity Dimension

```python
# Binding strategies (hierarchy determined by parameters: user > session > bot > adapter; allow / deny only one)
scope.set_identity("onebot11", user_id="u_bad", deny=True)
scope.set_identity("onebot11", user_id="spam_*", deny=True)    # Key supports glob / re: regex
scope.set_identity("onebot11", bot_id="123456", session_id="g9", allow=True)

# Read / Delete
scope.get_identity("onebot11", user_id="u_bad")   # {"deny": True}
scope.delete_identity("onebot11", user_id="u_bad")
```

### ③ Outbound Dimension

```python
# Set restriction rules (allow: str|list; deny: bool|str|list; whole rule replacement semantics)
scope.set_action("MyModule", "send", deny=True)                    # Disable all sending
scope.set_action("MyModule", "send", allow=["Text"])               # Allow only text messages
scope.set_action("MyModule", "api", deny=["set_*", "leave_*"])     # Disable management-type APIs

# Read / Delete
scope.get_action("MyModule", "send")       # {"allow": ["Text"]} original rule
scope.delete_action("MyModule", "send")    # Remove single action
scope.delete_action("MyModule")            # Remove all action restrictions for this module
```

### General

```python
scope.get("platforms")   # Dictionary-style fallback: dot-separated path to any section
scope.topology()         # Full configuration tree (for Dashboard)
scope.stats()
# {"module_calls": .., "module_filtered": .., "identity_checks": .., "identity_denied": ..,
#  "action_checks": .., "action_denied": .., "cache_hits": .., "cache_misses": ..}
scope.reset_stats()
scope.clear()           # Clear all configuration (only in-memory)
```

### Advanced: Dictionary-style dot-separated path fallback

Dimensional methods cover daily scenarios; when you need to directly access any node (or future dimensions), use the dictionary-style API — `get` / `set` / `delete` accepts dot-separated paths (deep dict merge, immediate read after write), and provides `scope[path]` / `scope[path] = v` / `del scope[path]` / `path in scope` protocols:

```python
scope.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []})
scope.set("identity.users.onebot11.u_bad", {"deny": True})
scope.get("actions.MyModule.send")

scope["platforms.onebot11"]        # Read (throws KeyError if not exists)
scope["platforms.onebot11"] = {...}  # Write
del scope["platforms.onebot11"]      # Delete
"actions.MyModule" in scope          # Existence check
```

## Interception Observability: `scope.blocked` Event

When scope interception (module filtering / identity rejection) occurs, the **`scope.blocked`** lifecycle event is broadcast, making "who was blocked and at which level" subscribable, statable, and presentable in the Dashboard — interception is not a black box by default.

| Field | Description |
|------|------|
| `dimension` | `"module"` (module dimension filtering) / `"identity"` (identity admission rejection) |
| `module` | The filtered module name (only for module dimension) |
| `platform` / `bot_id` / `session_id` / `user_id` | The context where the interception occurred |

```python
from ErisPulse.Core.lifecycle import lifecycle

@lifecycle.on("scope.blocked")
def on_blocked(data):
    print(f"Blocked: {data['dimension']} {data.get('module') or data.get('user_id')}")
```

- The event is broadcast via `fire` in the background (zero overhead if no listeners, does not slow hot paths)
- Repeated interception with the same cache hit **does not** broadcast again — the same combination is only broadcast once when the cache expires
- Distinct from `adapter.event.blocked` (event-level discard): this event is for module/identity filtering at the scope admission gate

## Cache and Hot Reload

- Results of `is_allowed` / `is_identity_allowed` / `is_action_allowed` are cached with **LRU cache** (`scope.cache_size` is adjustable), and invalidated automatically when `set` / `delete` / configuration hot reload (`config.updated` / `config.set`) occurs
- All dimension configurations take effect **immediately**, without requiring a restart
- Scope is "per-event" determination, with no cross-event memory: if the configuration changes, the next event follows the new rules

## Configuration Format Validation

Configuration format is validated section by section during loading / hot reload: invalid sections (e.g., `platforms` written as a string), invalid outbound rules (e.g., `allow` written as a number), unknown action names, or unknown top-level keys (e.g., `alow` with a typo) will output a **WARNING** and ignore the corresponding section/entry, while other valid configurations remain effective — mistakes no longer silently fail.

## Common Issues and Notes

### 1. Configuration Hierarchy and Overwrite

- Module dimension: session-level > Bot-level > platform-level, **full overwrite** (if sub-level has `merge = true`, per-entry union). To "allow Chat at the platform level, and add Music at the Bot level," write `merge = true` in the Bot level, or list both
- Identity dimension: user > session > Bot > adapter, taking the **most specific** configured strategy (can do exception allow)
- Command user white/blacklist: exact command names take precedence over glob keys (see `event.command.acl`)

### 2. Module/Command Not Responding

First suspect scope rather than the module itself:

```python
from ErisPulse import sdk

print(sdk.scope.is_allowed(event.get_platform(), bot_id, "MyModule", session_id))
print(sdk.scope.is_identity_allowed(event.get_platform(), bot_id, session_id, user_id))
print(sdk.scope.stats())   # If module_filtered / identity_denied > 0, there are interception records
```

Filtered modules default to no reply (module dimension and identity dimension, to avoid exposing rules), but will broadcast the `scope.blocked` lifecycle event and continuously accumulate statistics; commands denied by ACL will explicitly reply "insufficient permissions."

### 3. Outbound Action Rejected When Troubleshooting

```python
from ErisPulse import sdk

print(sdk.scope.get("actions.MyModule"))
print(sdk.scope.stats())   # If action_denied > 0, there are intercepted calls
```

The interception is **explicit**: rejected calls return the standard failure response (`retcode = 34601`, without initiating a network request).

### 4. Session Identifier Isolation Across Platforms

The `(platform, session_id)` combination is the unique identifier. `scope.sessions.onebot11."789"` only applies to onebot11, not affecting a session with the same `789` on telegram. The same applies to identity dimension user keys.

## Topology Tree API

`ModuleManager.get_topology()` and `AdapterManager.get_topology()` provide module/adapter ownership relationship data, and `sdk.get_topology()` aggregates them (including scope):

```python
from ErisPulse import sdk

topology = sdk.get_topology()
# {
#   "modules": {                                   # Module → owned resources
#     "Chat": {
#       "loaded": True, "enabled": True,
#       "commands": ["chat", "translate"],
#       "handlers": {"message": 2, "notice": 1},
#       "routes": {"http": ["/Chat/api"], "ws": [], "sse": []},
#       "lifecycle_hooks": 3,
#     }
#   },
#   "adapters": {                                  # Adapter → Bot → scope
#     "onebot11": {
#       "status": "started", "enabled": True,
#       "bots": {"123456": {"status": "online", "scope": {...}}},
#       "scope": {"modules": [...], "blocked": [...]},
#     }
#   },
#   "scope": {                                     # Scope (module / identity / outbound actions)
#     "platforms": {...}, "bots": {...}, "sessions": {...},
#     "identity": {"adapters": {...}, "bots": {...}, "sessions": {...}, "users": {...}},
#     "actions": {...},
#   },
# }
```

- Module topology aggregates commands registered by the module, event handlers, HTTP/WS/SSE routes, and lifecycle hooks, facilitating the drawing of module resource trees.
- Adapter topology aggregates status of each adapter, status of subordinate Bots, and platform-level/Bot-level scope bindings (module dimension).
- **JSON-safe output**: `get_topology(json_safe=...)` defaults to `True`, returning a structure that can be directly `json.dumps` — module `info` retains only pure data's `meta` sub-table (discarding `module_class` / `strategy` runtime objects), and other nodes (including arbitrary objects inserted by adapter authors into Bot `info`) are sanitized (class objects get `__name__`, unserializable objects fall back to `str()`). Dashboards / WebUI can directly serialize the return; for original objects, pass `json_safe=False`.

## Related Documents

Choose the next step based on intent:

- **Want to control resource ownership and unload/reclaim** → [Ownership (owner) System](ownership.md) — Scope manages "whether resources are active," ownership manages "who owns resources and who unloads them."
- **Want to audit cross-module calls** → [Module Communication](module-communication.md) — How `module.call` passes the outbound gate with the caller's identity
- **Want to gray-release a new version of a module** → [Shadow Modules and Gray Promotion](shadow.md) — Running in parallel with a separate owner
- **Check configuration section syntax and hot reload behavior** → [Configuration Guide](../user-guide/configuration.md)