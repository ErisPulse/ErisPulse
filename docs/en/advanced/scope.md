# Scope

> [!TIP]
> **When to read this**: When you need to control module availability, event admission, or outbound action restrictions. Skip if not needed, as it does not affect other features.

> **After reading you will know**: The configuration paths, priority levels, and rejection behaviors for the three scope dimensions (module availability / event admission / outbound actions), how to use the runtime API, and how to observe blocking (via the `scope.blocked` event).
>
> **This section does not cover**: Resource ownership and unloading (see [Ownership (owner) System](ownership.md)); command ACL and event overrides (see [Event Handling Introduction](../getting-started/event-handling.md)).

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Scope answers four questions: **Which modules are available, who's events are accepted, what text a module processes, and what outbound actions a module can perform**. Control is fully user-driven: at the top level during module / adapter / processor / outbound call registration (via configuration `ErisPulse.scope` or runtime `sdk.scope`), the event pipeline automatically reads and executes the rules at entry, processor filtering, and outbound gate.

| Dimension | Controls what | Rejection behavior | Configuration path |
|-----------|---------------|--------------------|--------------------|
| **① Module** | Which modules are available (platform / Bot / session three levels) | Filtered modules do not trigger or respond (broadcast `scope.blocked` event on block; matched commands are still claimed and blocked) | `scope.platforms / bots / sessions` |
| **② Identity** | Whether to accept events (adapter / Bot / session / user four levels) | Completely discard at entry (broadcast `scope.blocked` event on block) | `scope.identity.*` |
| **③ Outbound** | Which outbound calls a module can initiate (message / API / request, method-level white/blacklists) | Fail response (`retcode=34601`) | `scope.actions` |

> **Related systems**: Commands are special message event handlers, their user whitelists and blacklists (ACL) and implementation parameter overrides are self-managed by the command system (`ErisPulse.event.command`), see [Event Handling Introduction](../getting-started/event-handling.md) and [Configuration Guide](../user-guide/configuration.md).

> **Bot-level key syntax**: The keys for `scope.bots` / `scope.identity.bots` are platform Bot user IDs (event `self.user_id`, fallback to `self.account_id` if missing). The `self.account_id` in events (account name) is for outbound account routing context (`Using` / `Api` / `get_file`), not used for inbound Bot-level binding; runtime can get the bound key via `event.get_self_bot_id()` / `scope.bot_id_from_event(event)`, and outbound account identifiers via `event.get_self_account_id()` / `scope.account_id_from_event(event)`. Historically written Bot-level bindings based on account name fall back to matching when the main key is not matched (warning once per platform per account name to prompt migration); after migration to user ID, warnings disappear.

{!--< tips >!--}
1. Import the singleton via `from ErisPulse.Core import scope` (`sdk.scope` is the same object)
2. Decision: `scope.is_allowed(...)` / `scope.is_identity_allowed(...)` /
   `scope.is_action_allowed(...)` correspond to the three gates ①②③
3. Read/write: dimension-specific parameter methods (IDE can auto-complete) —
   `scope.set_module(...)` / `scope.set_identity(...)` / `scope.set_action(...)`;
   There are also dictionary-style fallback methods `scope.get(path)` / `scope.set(path, v)` / `scope.delete(path)`
4. Event handler text condition overrides are found in
   [Event Handling Introduction · Event Overriding](../getting-started/event-handling.md#event-overriding-does-not-change-module-code-to-override-behavior-of-any-event-type)
   ; command ACL / parameter overrides are found in [Event Handling Introduction](../getting-started/event-handling.md)
{!--< /tips >!--}

## Matching Entry Syntax (Unified across the system)

All "name lists" in scope (module names, identity keys, outbound entries) share the same matching syntax
(`ErisPulse.Core.text_match`):

| Syntax | Example | Description |
|--------|---------|-------------|
| Exact name | `"Chat"` | Full value comparison, **case-insensitive** |
| Glob | `"Tool*"`、`"spam_*"` | `*` matches any string / `?` matches a single character / `[seq]` matches a character set, case-insensitive |
| Regex | `"re:^Danger.*"` | Prefix with `re:` to declare a regex, `search` matches, default case-insensitive |

- Invalid regexes **silently degrade** to "no match" (no error thrown, no crash)
- Decorator parameters (`pattern=` / `regex=`) have fixed semantics: `pattern` is a glob, `regex` is the raw regex source
  (without `re:` prefix); regex entries in scope configuration **must** have the `re:` prefix

## Global Fallback: `default_allow`

`default_allow` is the **single global fallback switch** (default `true`),
affecting two decision dimensions uniformly:

- **Module dimension**: If no binding is matched → `default_allow` decides allow / deny
- **Identity dimension**: If no policy is matched → `default_allow` decides allow / deny

Setting it to `false` enables "implicit deny" strict mode: whitelist management,
**everything not explicitly allowed is denied**.

> **Exception**: The outbound dimension **is not affected** by `default_allow`—it is an independent tightening switch,
> defaulting to full allow, only explicit rules restrict (framework-level owner-empty calls always allow).
> This strict global mode won't accidentally cut off all module message replies.
> Command ACL has its own `ErisPulse.event.overrides.acl_default_allow` fallback, independent of this.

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
merge = true                  # Append on top of platform-level binding (default is overall override)
[ErisPulse.scope.sessions.onebot11."789012345"]
modules = ["Chat"]

# ── ② Identity dimension (priority: user > session > Bot > adapter) ──
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                   # Drop all events from this adapter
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

# ── ③ Outbound dimension (default full allow, only explicit rules restrict) ──
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                    # Disable all sending
api = { allow = ["get_*"] }                               # Only allow standard query APIs
request = { deny = true }                                 # Disable request handling
```

## ① Module Dimension

**In a sentence**: Control "which modules are available in this context" by platform / Bot / session bindings, filtered modules do not trigger or respond (matched commands are still claimed and blocked).

Answer "which modules are available in a given context." By default, all are open; filtering starts only after configuration bindings are set,
**modules and adapters require no changes**.

```mermaid
flowchart TD
    A["Event arrives at a module's handler/command"] --> B{"scope.is_allowed<br/>(platform, bot, module, session)"}
    B --> C{"Parse chain: session-level > Bot-level > platform-level<br/>(if sub-level merge = true, merge entries step-by-step)"}
    C -->|"Matched"| D["Blocked matched → Deny<br/>modules non-empty → Only whitelist allowed<br/>Both empty → default_allow"]
    C -->|"Not matched"| E["default_allow (default true = allow)"]
    D -->|"Deny"| Z["No reply<br/> (broadcast `scope.blocked` lifecycle event; matched commands still blocked)"]
```

- **Parse priority**: session-level > Bot-level > platform-level, higher priority bindings **fully override** lower ones;
  if a sub-level binding sets `merge = true`, it becomes a **per-entry union** with lower levels (each of `modules` / `blocked` is merged,
  `merge` itself is a control key, not counted as an entry)
- **Default semantics**: Filtered module commands and handlers do not trigger or reply, visible in TRACE-level logs
  (`core.scope.denied`); blocking also broadcasts the `scope.blocked` lifecycle event (subscribe
  to observe who is blocked and why); matched **commands** are still claimed and blocked—the command text is no longer passed to
  lower-level message handlers, eliminating the ambiguity of "command denied then message handler responds again" double response
- **Framework-level handlers** (`scope_exempt=True` or owner is empty) are unaffected; module names that are empty (framework-level resources) are always allowed
- **Session-aware help and command queries**: Command query APIs (`command.help` /
  `get_command` / `get_commands` / `get_group_commands` / `get_visible_commands`,
  and `module.get_commands_overview`) all support optional `event=` or explicit
  `platform=` / `bot_id=` / `session_id=` keywords—commands from modules unavailable in the current session
  no longer appear in the results (`get_command` returns None, single command help is treated as "unregistered",
  consistent with default semantics); if no context is provided, full behavior is maintained

### Binding Inheritance (merge)

The default full override semantics are clear and predictable; when you need to **append** on top of an upper-level binding, set `merge = true` in the sub-level:

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool"]      # Platform-level: allow Chat, Tool

[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true                    # The effective modules for this Bot = ["Chat", "Tool", "Music"]
```

- **Merge rules**: `modules` and `blocked` are merged **entry by entry**; `blocked` still takes precedence over `modules` within a binding
- **Chained merging**: Platform → Bot → Session, each level independently decides whether to `merge` or override

## ② Identity Dimension (Event Admission)

**In a sentence**: Control event admission by user / session / Bot / adapter strategies at the distribution entry, completely discarding events that shouldn't be received, with `deny` taking precedence over `allow`.

Answer "whose events are received." Events denied at the **distribution entry** are completely discarded—
they don't enter middleware or any handler (including framework-level handlers), visible only in TRACE-level logs (`core.scope.identity_denied`).

- **Parse priority**: user > session > Bot > adapter, take the most specific configured strategy; `deny` takes precedence over `allow`
- Each identity has one binding, with a binary strategy: `allow = true` or `deny = true`; identity ID (adapter name / Bot ID / session ID / user ID) serves as the table name
- Identity ID as table name supports glob / regex (e.g., `"spam_*"` to block a batch of spam users)
- Typical use case—上级 deny, individual allow for "exceptional allowance":

```toml
[ErisPulse.scope.identity.adapters.onebot11]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true   # Even if adapter-level denied, u_admin's events are still allowed
```

## ③ Outbound Dimension (Restricting Module Outbound Calls)

**In a sentence**: Restrict module-initiated outbound calls (messages / API / requests) with method-level white/blacklists, rejected calls do not initiate any network request and directly return `retcode=34601`.

Constrain **outbound actions** initiated by modules: message sending / standard API actions / request operations.
Three action types correspond to underlying DSLs: `Event.reply` and `Send` (send), `Api` / `call_api` (api), and `Request`'s accept/reject (request). Outbound calls initiated by modules during event handler execution carry the module owner, and are uniformly judged by this dimension.

### Rule Forms (Inline Table)

Each action's rule is an inline table: `{ allow = [...], deny = true|[...] }`.
Only one rule per action is allowed (TOML keys are not repeatable, choose either full deny or fine-grained):

```toml
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                  # Disable all sending (Event.reply / Send DSL)
# Or fine-grained method-level: send = { allow = ["Text", "Image*"], deny = ["File"] }
api = { allow = ["get_*"] }                             # Only allow query-type standard APIs
# Or action-level blacklist: api = { deny = ["set_*", "leave_*"] }
request = { deny = true }                               # Disable request handling accept/reject
```

- `send` entries match **send method names** (`Text` / `Image` / `File` ...),
  `api` entries match **standard action names** (`get_group_info` / `set_group_name` ...)
- Entries support exact names / glob / `re:` regex (consistent with system-wide matching syntax, case-insensitive)
- Writing `allow` as a single string is equivalent to a single-entry list: `send = { allow = "Text" }`

### Decision Semantics

**Default is full allow**—unconfigured or owner-empty (internal framework calls) are allowed.
After configuration, rules are judged in the following order:

1. `deny = true` → Deny
2. `deny` list matches the call name → Deny
3. `allow` list is non-empty and the call name is not matched (or the call has no name) → Deny
4. Otherwise, allow

Rejected calls do not initiate any network request, directly returning the standard failure response
(`retcode = 34601`, see [api-response §5.3](../standards/api-response.md#53-framework-extended-return-code-34xxx-customized-low-three-digits-of-platform-error-segment)).

```python
# Runtime API
sdk.scope.set_action("MyModule", "send", deny=True)              # Disable all message sending
sdk.scope.set_action("MyModule", "send", allow=["Text"])         # Allow only text messages
sdk.scope.is_action_allowed("MyModule", "send", name="Image")    # False
sdk.scope.is_action_allowed("MyModule", "api", name="get_user_info")  # Judged by rules
sdk.scope.delete_action("MyModule", "send")                      # Restore allow
sdk.scope.get_action("MyModule", "send")                         # Current rule for this action
```

## Runtime API

The scope runtime API is layered into three parts: **decision** (three questions), **dimension-specific read/write** (each dimension has `set` / `get` / `delete` parameterized methods, fully type-annotated, IDE can auto-complete), and **dictionary-style fallback** (dot-paths to access any section directly).

```python
from ErisPulse import sdk

scope = sdk.scope
```

### Decision (Three Questions)

```python
scope.is_allowed("onebot11", "123456", "Chat")                 # ① Module dimension
scope.is_allowed("onebot11", "123456", "Chat", "789012345")    # With session-level
scope.is_allowed("onebot11", "123456", None)                   # Framework-level resource -> True

scope.is_identity_allowed("onebot11", "123456", "group_9", "u1")   # ② Identity dimension

scope.is_action_allowed("MyModule", "send")                    # ④ Outbound dimension
scope.is_action_allowed("MyModule", "send", name="Image")      # Fine-grained method-level
```

### ① Module Dimension

```python
# Binding (hierarchy determined by parameters: session_id > bot_id > platform-level)
scope.set_module("onebot11", bot_id="123456", modules=["Chat", "Tool*"])
scope.set_module("onebot11", blocked=["re:^Danger"])                       # Platform-level
scope.set_module("onebot11", bot_id="123456", session_id="g9", modules=["Chat"])  # Session-level
scope.set_module("onebot11", bot_id="123456", modules=["Music"], merge=True)      # Union with existing entries
scope.set_module("onebot11", bot_id="123456", modules=["Chat"], persist=False)    # Runtime only

# Read / Delete
scope.get_module("onebot11", bot_id="123456")   # {"modules": ["Chat"], "blocked": []}
scope.delete_module("onebot11", bot_id="123456")
```

> `merge=True` is **write-time union** (merges entries with existing bindings at this level); the `merge = true` configuration key during cross-level parsing is described in the earlier section on [Binding Inheritance](#binding-inheritance-merge)—these are independent mechanisms.

> **Runtime binding (persist=False) semantics**: Runtime bindings are stored in a separate overlay layer,
> **any subsequent configuration write / hot reload will not overwrite them** (the configuration tree is rebuilt and automatically reapplied in write order, including runtime deletions). They are not persisted to disk, and are lost after process restart; runtime bindings written by a module are cleaned up when the module is unloaded. Subsequent `persist=True` writes (user-persistent semantics) to the same path will replace runtime rules.

### ② Identity Dimension

```python
# Binding strategies (hierarchy determined by parameters: user > session > bot > adapter; allow / deny selected)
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
scope.set_action("MyModule", "api", deny=["set_*", "leave_*"])     # Disable management APIs

# Read / Delete
scope.get_action("MyModule", "send")       # {"allow": ["Text"]} original rule
scope.delete_action("MyModule", "send")    # Remove single action
scope.delete_action("MyModule")            # Remove all action restrictions for this module
```

### General

```python
scope.get("platforms")   # Dictionary-style fallback: dot-path read any section
scope.topology()         # Full configuration tree (for Dashboard)
scope.stats()
# {"module_calls": .., "module_filtered": .., "identity_checks": .., "identity_denied": ..,
#  "action_checks": .., "action_denied": .., "cache_hits": .., "cache_misses": ..}
scope.reset_stats()
scope.clear()           # Clear all configurations (in-memory only)
```

### Advanced: Dictionary-style Dot-Path Fallback

Dimension-specific methods cover daily scenarios; when you need to directly access any node (or future added dimensions), use the dictionary-style API—`get` / `set` / `delete` accept dot-paths (deep dict merge, immediate read after write), and provide `scope[path]` / `scope[path] = v` / `del scope[path]` / `path in scope` protocols:

```python
scope.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []})
scope.set("identity.users.onebot11.u_bad", {"deny": True})
scope.get("actions.MyModule.send")

scope["platforms.onebot11"]        # Read (throws KeyError if not exists)
scope["platforms.onebot11"] = {...}  # Write
del scope["platforms.onebot11"]      # Delete
"actions.MyModule" in scope          # Existence check
```

## Observable Blocking: `scope.blocked` Event

When scope blocking (module filtering / identity rejection) occurs, a lifecycle event **`scope.blocked`** is broadcast,
making "who was blocked, at which level" subscribable, statable, and presentable in the Dashboard—blocking defaults
to no reply, but is no longer an opaque black box.

| Field | Description |
|-------|-------------|
| `dimension` | `"module"` (module dimension filtering) / `"identity"` (identity admission rejection) |
| `module` | The blocked module name (only module dimension) |
| `platform` / `bot_id` / `session_id` / `user_id` | The context where the block occurred |

```python
from ErisPulse.Core.lifecycle import lifecycle

@lifecycle.on("scope.blocked")
def on_blocked(data):
    print(f"Blocked: {data['dimension']} {data.get('module') or data.get('user_id')}")
```

- The event is broadcast via `fire` background (zero overhead if no listeners, does not slow hot paths)
- Repeated blocking within the same cache hit **does not** broadcast again—each unique combination broadcasts only once when the cache expires
- Distinct from `adapter.event.blocked` (middleware rejection): the latter is event-level discard, this
  event is scope admission gate module / identity filtering

## Cache and Hot Reload

- `is_allowed` / `is_identity_allowed` / `is_action_allowed` results are cached with **LRU cache**
  (`scope.cache_size` is adjustable), `set` / `delete` /
  configuration hot reload (`config.updated` / `config.set`) automatically invalidate
- All dimension configurations take effect immediately, no restart required
- Scope is "per-event" decision, not cross-event memory: configuration changes, next event follows new rules

## Configuration Format Validation

Configuration format is validated per section during load / hot reload: invalid sections (e.g., `platforms` written as a string), invalid outbound rules (e.g., `allow` written as a number), unknown action names, unknown top-level keys (e.g., `alow` with a typo) will output a **WARNING** and ignore the corresponding section / entry, while other valid configurations remain effective—incorrect writing no longer silently fails.

## Common Issues and Notes

### 1. Configuration Hierarchy and Overriding

- Module dimension: session-level > Bot-level > platform-level, **full override** (if sub-level `merge = true`, per-entry union).
  To "platform allows Chat, Bot adds Music", set `merge = true` in the Bot-level, or list both
- Identity dimension: user > session > Bot > adapter, take the **most specific** configured strategy (can do exception allowance)
- Command user whitelists and blacklists: exact command names take precedence over glob keys (see `event.overrides.acl`)

### 2. Module/Command Not Responding

First suspect scope rather than the module itself:

```python
from ErisPulse import sdk

print(sdk.scope.is_allowed(event.get_platform(), bot_id, "MyModule", session_id))
print(sdk.scope.is_identity_allowed(event.get_platform(), bot_id, session_id, user_id))
print(sdk.scope.stats())   # module_filtered / identity_denied > 0 indicates blocking records
```

Filtered by default does not reply (module dimension and identity dimension, to avoid exposing rules), but broadcasts the `scope.blocked` lifecycle event, and statistics continue to accumulate;
commands rejected by ACL reply explicitly with "insufficient permissions".

### 3. Outbound Action Rejected When Troubleshooting

```python
from ErisPulse import sdk

print(sdk.scope.get("actions.MyModule"))
print(sdk.scope.stats())   # action_denied > 0 indicates blocked calls
```

Blocking is **explicit**: rejected calls return the standard failure response (`retcode = 34601`) without initiating a network request.

### 4. Session Identifier Isolation Across Platforms

The `(platform, session_id)` combination is the unique identifier. `scope.sessions.onebot11."789"`
only affects onebot11, not telegram with the same `789` session. The same applies to identity dimension user keys.

## Topology Tree API

`ModuleManager.get_topology()` and `AdapterManager.get_topology()` provide module/adapter ownership relationship data,
`sdk.get_topology()` aggregates them (including scope):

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

- Module topology aggregates commands registered by the module, event handlers, HTTP/WS/SSE routes, and lifecycle hooks, facilitating module resource tree visualization.
- Adapter topology aggregates status of each adapter, status of subordinate Bots, and platform-level/Bot-level scope bindings (module dimension).
- **JSON-safe output**: `get_topology(json_safe=...)` defaults to `True`, returning a structure directly serializable with `json.dumps`—module `info` retains only pure data in the `meta` sub-table (discarding `module_class` / `strategy` runtime objects), and other nodes (including arbitrary objects adapter authors embed in Bot `info`) are sanitized (class objects get `__name__`, unserializable objects fall back to `str()`). Dashboards / WebUI can directly serialize the return; for raw objects, pass `json_safe=False`.

## Related Documents

Choose based on your next intent:

- **To control resource ownership and unloading** → [Ownership (owner) System](ownership.md) — Scope controls "whether resources are active," ownership controls "which resources belong to whom, and who unloads them"
- **To audit cross-module calls** → [Module Communication](module-communication.md) — How `module.call` passes through the outbound gate with the caller's identity
- **To gray-scale release a new module version** → [Shadow Modules and Gray-Scale Promotion](shadow.md) — Run in parallel with a separate owner
- **To check configuration section syntax and hot reload behavior** → [Configuration Guide](../user-guide/configuration.md)