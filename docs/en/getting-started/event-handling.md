# Event Handling Introduction

> [!TIP]
> **When to read this**: When you want to make your bot respond to messages, commands, notifications, requests, or implement waiting for replies/multi-turn conversations, or troubleshoot why a command didn't trigger. If you just want to understand the framework design, see [Basic Concepts](basic-concepts.md); if not needed, skip.

Event handlers are where the bot "understands" users and responds—this guide provides directly copyable code for five event types, covering practical scenarios like parameter parsing, permissions, throttling, and multi-turn interactions.

## Event Type Overview

ErisPulse supports the following event types:

| Event Type | Description | Applicable Scenarios |
|---------|------|---------|
| Message Event | Any message sent by the user | Chatbot, content filtering |
| Command Event | Messages starting with a command prefix | Command processing, function entry points |
| Notification Event | System notifications (friend additions, group member changes, etc.) | Welcome messages, status notifications |
| Request Event | User requests (friend requests, group invitations) | Automatic handling of requests |
| Meta Event | System-level events (connection, heartbeat) | Connection monitoring, status checks |

> Each type has a generic register: `notice.on_notice()` / `request.on_request()` / `meta.on_meta()`
> (receives all events of that type); specific decorators (e.g. `on_group_increase`) only subscribe to corresponding subtypes, and it's recommended to use specific decorators.

## Message Event Handling

> **Strongly recommended**: Add `Event` type annotation to the `event` parameter of event handlers—although it's not required at runtime (the framework passes an Event instance), the annotation serves IDE completion and static checking; to get completion for **module/adapter custom methods**, run `epsdk types` in the project root to generate type stubs (see [IDE Completion](../getting-started/ide-completion.md)).

### Listen to All Messages

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"Received message from {user_id}: {text}")
```

### Listen to Private Messages

```python
from ErisPulse.Core.Event import Event
@message.on_private_message()
async def private_handler(event: Event):
    user_id = event.get_user_id()
    await event.reply(f"Hello, {user_id}! This is a private message.")
```

### Listen to Group Messages

```python
from ErisPulse.Core.Event import Event
@message.on_group_message()
async def group_handler(event: Event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"Message sent in group {group_id} by {user_id}")
```

### Listen to @ Messages

```python
from ErisPulse.Core.Event import Event
@message.on_at_message()
async def at_handler(event: Event):
    # Get the list of users mentioned
    mentions = event.get_mentions()
    await event.reply(f"You mentioned these users: {mentions}")
```

### Wildcard and Regex Listening

The four message decorators (`on_message` / `on_private_message` / `on_group_message` /
`on_at_message`) support `pattern` (glob wildcard) and `regex` (regular expression); messages that don't match will **not trigger** the handler:

```python
from ErisPulse.Core.Event import Event
# Glob wildcard: * for any string, ? for single character, [seq] for character set
@message.on_message(pattern="sign-in*")
async def signin_handler(event: Event):
    await event.reply("Sign-in successful")

# Regex: match amount
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"Received amount: {event.get_text()}")

# Both pattern and regex given → both must match
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` also supports these two parameters (see [Wait Reply Functionality](../developer-guide/modules/event-wrapper.md#wait-reply-functionality)).

## Command Event Handling

### Basic Commands

```python
from ErisPulse.Core.Event import command

@command("help", help="Display help information")
async def help_handler(event):
    help_text = """
Available commands:
/help - Display help
/ping - Test connection
/info - View information
    """
    await event.reply(help_text)
```

### Command Aliases

```python
@command(["help", "h"], aliases=["help"], help="Display help information")
async def help_handler(event):
    await event.reply("Help information...")
```

Users can call it using any of the following:
- `/help`
- `/h`
- `/help`

### Command Parameters

```python
@command("echo", help="Echo message")
async def echo_handler(event):
    # Get command arguments
    args = event.get_command_args()
    
    if not args:
        await event.reply("Please enter a message to echo")
    else:
        await event.reply(f"You said: {' '.join(args)}")
```

Parameters retain the original case of the user's input (even if case-insensitive is configured, case normalization of command name matching does not affect parameter content).

### Declarative Parameters and Options (`args=` / `options=`)

Manually parsing parameters requires handling type conversion and error messages yourself. After declaring `args=` / `options=`, the framework automatically parses command parameters and **injects them by name** after permission checks pass; when users input incorrectly, it automatically replies with localized error messages and usage (without throwing an exception crash), and `/help <command>` will automatically show usage:

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="Roll dice",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"Rolled {count} dice with {sides} sides, total points: {total}")
```

`args=` positional parameter syntax: `<count:int>` is required, `[sides:int=6]` is optional (with default value). Supported types:

| Type | Example Input | Description |
|------|---------|------|
| `str` | `hello` | Text (default type) |
| `int` / `float` | `3` / `0.5` | Numeric |
| `bool` | `yes` / `是` / `はい` / `да` / `true` / `no` / `取消` | Boolean, reuses confirmation words from `Event.confirm()` |
| `literal` | `<mode:literal=fast|slow>` | Enum, accepts only listed values; optional form defaults to the first |
| `duration` | `90s`、`1h30m`、`1d` | Duration, converted to float in seconds |
| `rest` | `<text:rest>` | Remaining full text (must be at the end) |

`options=` is declared as a dictionary: key is the handler parameter name, value is the flag form (multiple aliases separated by `/`). Parameters annotated as `bool` are boolean flags (present means `True`); others (default as `str`) are value options, supporting `--label hello` and `--label=hello` for value retrieval, with type following the handler annotation. Options are first identified and removed, remaining tokens are parsed according to `args=` (the `rest` covers the remaining text after options are removed).

**Behavior Points**:

- Permission checks precede parameter parsing—unauthorized users won't trigger parsing
- Parsing failures (type mismatch / missing parameters / too many parameters / unknown options) automatically reply with localized errors + usage, the command is still recognized
- Declared parameter names must exist in the handler signature, otherwise a `ValueError` is thrown during registration
- Commands without `args=` / `options=` have unchanged behavior (backward compatibility)

### Command Governance (`cooldown=` / `rate_limit=` / `usage_limit=` / `deprecated=`)

Cooling timing, throttling window, usage quota, and deprecation prompts can be replaced with declarations, all four can be combined.

**Cooling**—duration syntax is the same as the `duration` type in `args=` (e.g. `"30s"`, `"1h30m"`, `"1d"`):

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="Already signed in today")
async def daily_handler(event):
    await event.reply("Sign-in successful!")
```

**Throttling**—sliding window declaration `"count/window"` (e.g. `"5/minute"`, `"10/s"`, `"3/2m"`):

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("Search results")
```

**Quota**—total usage limit within a period (e.g. `"100/day"`, `"10/hour"`, `"500/30d"`), execution is refused if exceeded:

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="Daily translation limit exceeded")
async def translate_handler(event):
    ...
```

Unlike cooling/throttling, quota counts are **persisted in storage** (KV key `erispulse.usage.<key>`, not lost on restart): if storage is unreachable, it automatically degrades to pure in-memory counting and logs a warning (in this case, quota resets on restart). Counts automatically reset at the start of the quota period, and are cleared when the module is unloaded.

**Deprecated**—automatically replies with deprecation text when called; `deprecated_reject=True` refuses execution:

```python
@command("oldcmd", deprecated="Please use /newcmd", deprecated_reject=True)
async def old_handler(event): ...
```

Key granularity (`cooldown_key=` / `rate_limit_key=`): `"user"` (default, shared among the same user), `"session"` (shared among the same session, like the same group), `"global"` (shared among all users and sessions).

**Behavior Points**:

- Cooling / throttling / quota hits default to **silent discard** (symmetrical to scope silence); declare `cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` to reply with the text when hit
- Commands hit are claimed—governed commands are not missed by lower-priority message handlers
- Governance checks occur after all permission checks and parameter parsing, before actual execution: unauthorized users don't trigger, parameter errors don't consume
- When both cooling and throttling are declared, cooling is checked first (cooling hits don't occupy throttling window); quota is checked after cooling/throttling
- `deprecated=` defaults to replying with the text and **continues execution**; `deprecated_reject=True` rejects execution (the `command.executed` hook records `success=False, error="deprecated"`)
- `/help` lists and single command help automatically display deprecation markers and text
- Cooling and throttling status are in-process memory, automatically cleared when the module is unloaded; cross-process sharing / persistence on restart is not included (except **usage quota counting**—which is persisted in storage, see above)
- Declarations are validated at registration time (fail-fast): illegal syntax, key granularity not in whitelist, reply not paired with main declaration all throw `ValueError`

### Handler Throttling (`throttle=`) and Debouncing (`debounce=`)

Message handler anti-spam declaration—same-key events are processed at most once within the interval, others are silently discarded:

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

Debounce and throttling are complementary: **only the last one within the window is executed**, previous pending tasks are automatically cancelled (suitable for scenarios like "stop input and then process" search suggestions):

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
all support; `throttle_key=` / `debounce_key=` use the same key granularity as command governance
(`user` / `session` / `global`), duration syntax is the same as `duration`. Throttling and `pattern=` /
`regex=` conditions are combined and take effect (all must match to trigger); discarded within the interval only logs a TRACE; declarations are validated at registration time; `throttle=` and `debounce=` are semantically exclusive (declaring both throws a `ValueError`).

> **Debounce does not interrupt halfway**: Only pending tasks that have not yet crossed the waiting window are cancelled; tasks already past the window and currently executing are not cancelled by new events (to avoid partial side effects if stopped at any await point).

### Dependency Injection (`Depends`)

Common dependencies (database sessions, configuration reading, etc.) can be extracted into dependency functions, and handlers declare them as default values with `Depends(dependency function)`, and the framework automatically calls the dependency function with the context object before calling and injects by name:

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

Default **request-level caching** is enabled: within the same event dispatch, the same dependency function is parsed only once, and all injection points share the result (such as `get_db` only creates one database session per event); cross-request automatic reuse is not enabled. Use `Depends(get_db, use_cache=False)` to disable caching for a single dependency.

Covers all framework injection points—command handlers, event handlers (`message.on_message()` etc.), lifecycle hooks (`sdk.lifecycle.on`), SSE route handlers. The first parameter of the dependency function is the context object of the injection point (event scenario is `Event`, lifecycle is event `data`, route is `HttpRequest` / `SseEmitter`); both synchronous and asynchronous dependency functions can be declared.

**Declare other module services** (syntactic sugar):

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(module_name, method_name, *fixed_args)` is equivalent to calling `sdk.module.call(...)` within the dependency function. Module instantiation (`__init__`) is not covered—the context object is not available during instantiation; for FastAPI-powered HTTP routes, use FastAPI's native `fastapi.Depends`.

**Behavior Points**:

- Validation occurs at registration time (fail-fast): throws `ValueError` if the dependency is not callable, or if it conflicts with `args=` / `options=` parameters
- Exceptions thrown by the dependency function are handled in the same way as exceptions from the handler itself (command automatically replies with errors)
- Handlers without `Depends` have zero overhead (no reflection during dispatch)
- When lifecycle hooks are triggered via `lifecycle.emit_sync` and declare asynchronous dependencies (including `Depends.module`), the hook is scheduled to run on the event loop, and `emit_sync` does not guarantee completion before returning; synchronous entry `sdk.module.disable()` calls `on_unload` must use synchronous dependencies
- For FastAPI-powered HTTP routes, use FastAPI's native `fastapi.Depends`

### Command Groups

```python
@command("admin.reload", group="admin", help="Reload module")
async def reload_handler(event):
    await event.reply("Module reloaded")

@command("admin.stop", group="admin", help="Stop bot")
async def stop_handler(event):
    await event.reply("Bot stopped")
```

The `group` parameter is only used for grouping in help lists; the example above shows `admin.reload` as a **single command name** (the dot is just a naming style, users need to input `/admin.reload`).

### Subcommands

Command names support **multi-token** forms separated by spaces, enabling subcommands like `/admin add` or `/admin user ban`:

```python
@command("admin", help="Admin commands")
async def admin_handler(event):
    await event.reply("Usage: /admin add | /admin remove")

@command("admin add", help="Add admin")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"Added {target}")

@command("admin remove", aliases=["a remove"], help="Remove admin")
async def admin_remove_handler(event):
    await event.reply("Removed")
```

Matching rules (**longest prefix match**):

- `/admin add x` prioritizes matching `admin add`, `event.get_command_args()` returns `["x"]` (parameters after the subcommand name)
- Only `admin` is registered, `/admin add x` matches `admin`, `get_command_args()` returns `["add", "x"]` (legacy behavior unchanged)
- Alias supports multi-token form (e.g. `a remove`), single-token alias (e.g. `a`) can also point to subcommands
- When parent and child commands are both registered, unregistered subcommands (e.g. `/admin list x`) fall back to the parent command

**Permission Inheritance**: If a subcommand does not declare `permission`, it automatically inherits the permission from the nearest ancestor command that declared permission—protecting `/admin` automatically protects all its subcommands; the subcommand's own permission takes precedence:

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="Admin commands")
async def admin_handler(event):
    ...

# No need to repeat permission declaration, automatically inherits is_admin
@command("admin add", help="Add admin")
async def admin_add_handler(event):
    ...
```

Note: `master=True` and `hidden` **do not** inherit, they need to be declared separately on the subcommand; user ACL (whitelist/blacklist) matches the full command name, glob rules like `"admin*"` can cover entire subcommand groups.

In `/help` command overview, subcommands are automatically indented under visible parent commands (e.g. `admin` → `admin add` indented one level, `admin user` → `admin user ban` indented two levels).

### Command Permissions and Access Control

Command permissions are divided into three layers, checked from top to bottom (if the upper layer rejects, the lower layer is not checked):

```python
# ① Command Permission ACL (user-side configuration): By user whitelist/blacklist of commands, replies "permission denied" on rejection
# ② master=True — Only the framework owner can execute (framework automatically checks, replies "permission denied" on rejection)
@command("restart", master=True, help="Restart module")
async def restart_handler(event):
    await event.reply("Module restarted")

# ③ permission=call function — The command's own control logic (returns True to execute)
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="Admin panel")
async def panel_handler(event):
    await event.reply("Welcome to the admin panel")
```

**Command User ACL** (`ErisPulse.event.command.acl`): Users can configure user whitelist/blacklist for any command, command names support exact and glob patterns (e.g. `"roll*"`), replies "permission denied" on rejection:

```toml
# config.toml — Only allow 123456 to execute restart; 666 is always rejected
[ErisPulse.event.command.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

Order of judgment: `deny` hits → reject; `allow` is non-empty and not hit → reject; if ACL is not configured, it follows `event.command.default_allow` (`false` = strict mode, no ACL means reject; `true` means give developers default `master=True` / `permission`). Runtime API (command name supports glob):

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # Allow list
command.deny_user("restart", "onebot11", "666")       # Deny list
command.remove_acl("restart")                          # Clear whitelist/blacklist
command.get_acl("restart")                             # Query current list
```

> Command handlers are imported from event package: `from ErisPulse.Core.Event import command`;
> They can also be accessed via SDK event package: `sdk.Event.command` (both are the same singleton).
> In modules, they are usually already imported with the command decorator (`from ErisPulse.Core.Event import command`).

Cross-command / cross-user **event-level** access control (whether a person / group / bot's message is received or not)
is handled by **identity dimension** of scope (`scope.identity`); **module-level** availability (which modules can be used)
is handled by **module dimension** of scope (`scope.platforms / bots / sessions`).
See [Scope (scope)](../advanced/scope.md).

> Suggestion: Use `master=True` / `permission` for command internal logic; use scope identity dimension for access control based on user / group; use scope module dimension for controlling module availability.

### Command Priority

```python
# Higher priority number means earlier execution
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("High priority handler")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("Low priority handler")
```

### Parallel Event Processing

ErisPulse's event system uses a **parallel within same priority, serial across different priorities** scheduling model:

```
Event arrives
    ↓
priority=10 group: [handler C || handler D] parallel → merge results
    ↓ (if not interrupted)
priority=0 group: [handler A || handler B] parallel → merge results
    ↓
...
```

- **Parallel within same priority**: Multiple handlers with the same priority execute simultaneously, increasing throughput
- **Serial across different priorities**: Groups with different priorities execute in order (higher number executes first), ensuring high priority handlers run first
- **Copy-On-Write**: Handlers do not create copies unless they modify, ensuring zero overhead
- **Conflict handling**: When multiple handlers at the same priority modify the same field, the last modification is used and a warning log is recorded
- **Interruption mechanism**: Any handler calling `event.done()` (default) or `event.done(claim=False)` skips subsequent lower priority groups. The difference between claim and block is explained in the following section [Link Control: Claim and Block](#link-control-claim-and-block)

```python
# Example: Multiple handlers at the same priority execute in parallel
@message.on_message(priority=0)
async def handler_a(event):
    # Process task A
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # Executes in parallel with handler_a
    event['result_b'] = process_b()

# Different priorities execute serially
@message.on_message(priority=10)
async def handler_c(event):
    # Highest priority, executes first
    pass
```

> **Concurrency limit**: All matching handlers' Tasks are created immediately, but limited by a semaphore that restricts the number of concurrent executions, default limit **64** (`ErisPulse.framework.handler_max_concurrency`, supports hot updates). Tasks exceeding the limit queue up on the semaphore, waiting for previous completions. This is your "pressure relief valve" during event surges.
>
> **Slow logs**: If a single handler takes more than **1 second**, the framework logs a WARNING (`handler_slow`). The waiting time in `wait_reply` is subtracted from the duration, so waiting for a reply does not cause a slow log.

## Middleware: Rewrite or Reject Before Dispatch

Middleware executes in order before event dispatch, serving as the proper implementation point for scenarios like firewalls, rate limiting, and event desensitization:

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # Reject: Event discarded, no handlers triggered, no outbound side effects
    data["checked"] = True    # Return dict: Rewrite event payload (consistent with historical behavior)
    # Return None: Allow, payload unchanged (historical behavior)
    return data
```

| Return value | Behavior |
|--------|------|
| `False` | **Reject**: Event is immediately discarded, no handlers triggered |
| `dict` | Rewrite event payload and continue dispatch |
| `None` | Allow, payload unchanged |

When rejected, the framework logs a TRACE and triggers the `adapter.event.blocked` lifecycle hook (carrying the middleware name and full event), providing audit trail for "why the event didn't respond."

## Command Dispatch Decision Chain: Why a Command Didn't Trigger

A command message sequentially passes through: **command text determination (prefix matching, followed by mention attribution: `must_at_bot` requires mentioning the bot account, `ignore_other_mentions` is enabled by default—messages starting with @ another account do not match, mentions within command arguments such as `/ban @someone` are unaffected) → command name/alias match (no match with spelling suggestions) → match is claimed → scope → user ACL → owner → permission → cooldown/limiting → quota (usage) → deprecation (notice/rejected) → argument parsing → execution** (middleware can veto at the event level, see the previous section). If any step is not satisfied, execution is terminated; governance hits (cooldown/limiting/quota) are silently discarded by default, permission rejections reply to the user, and deprecation follows the declared reply or rejection.

In testing, `ErisPulse-Testing`'s `dispatch()` directly returns this decision chain (a `DispatchTrace`, with `trace.explain()` outputting a line-by-line causal explanation). In production, use `ErisPulse.Core.Event.start_dispatch_trace()` to collect the same trace records. The trace shows that when `must_at_bot` / mention attribution is rejected, first confirm whether the adapter's transformation layer produced a mention segment (with `user_id`) and the event's `self` field—missing behaviors of both are described in [Event Converter - Event Contract for Mention Attribution](../developer-guide/adapters/converter.md#mention-attribution-event-contract).

Additionally, `ErisPulse.runtime` provides three sets of diagnostic API for troubleshooting: `explain_module(module_name)` answers "why a module wasn't loaded" (unregistered / lazy-loaded / disabled by configuration / missing dependencies / SDK version not met, each item provides a reason), `explain_event(event)` answers "why an event wasn't responded to" (adapter not registered / identity blacklisted / module session shielded / command not matched), `explain_trace(trace_id)` answers "why this message received no reply after being received"—aggregating the complete inbound/outbound timeline from the session transcript by trace-id and providing a conclusion (received but no reply / already replied / transcript not enabled); combined with `format_report()` to render a human-readable conclusion. `explain_trace` depends on [session transcript](../advanced/transcript.md); if not enabled, it explicitly returns this conclusion instead of an empty result.

## Scope Filtering: Why My Module Didn't Receive the Message

After an event arrives, there are two **silent** filters (neither reply nor error):

1. **Identity dimension** (`ErisPulse.scope.identity`): When an event enters the dispatch entry, it is judged by user > group > bot > adapter whether to receive it.
   Events rejected by **the entire event** are directly discarded, and no handler (including command dispatcher) is triggered.
2. **Module dimension** (`ErisPulse.scope`): When an event reaches a module's handler/command, it is judged by session > bot > platform whether the module is available, and **skips silently** if it does not pass.

```toml
# Example 1: All messages in a group are not propagated
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# Example 2: Block MyModule in a specific bot
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

At this point, the commands and event handlers of `MyModule` **will not be scheduled** when messages arrive in this group. This is not a bug, but a filtering mechanism—when troubleshooting "module not responding," prioritize checking scope identity and module binding.

- Filter logs are only visible at **TRACE** level (e.g. `core.scope.identity_denied` / `core.scope.denied`), and default INFO level does not show any traces
- Framework-level handlers (e.g., command dispatcher `scope_exempt=True`) are not affected by **module dimension** but are affected by **identity dimension** (the entire event has been discarded)
- There is a third filter before command execution: command user ACL (replies "permission denied" on rejection, see previous section)
- The fourth filter is **event override** (see next section)

> [!NOTE]
> **Relationship between scope filtering and event claim (claim)**: Both silent filters occur before handler **scheduling**—handlers skipped by filtering have no chance to execute, and naturally do not participate in `event.done()` / `mark_processed()` claim status. Whether an event has been claimed is only decided by **actual execution** handlers (command match claims, reply match claims, explicit calls); event rejection itself neither claims nor blocks (silently skips, the message continues to complete the remaining dispatch chain).

> Scope configuration, matching syntax, and runtime API are described in [Scope (scope)](../advanced/scope.md).

## Event Override: Override Any Event Type Behavior Without Modifying Module Code

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Event handlers declare parameters at registration time (e.g., `pattern` / `regex` / `master` / `hidden`) as **developer defaults**.
A unified override system allows users to override any module's behavior by **event type**—OneBot12 standard types (meta / message / notice / request) and ErisPulse extended types (command) each have their own set of overridable parameters:

| Event Type | Overridable Parameters | Purpose |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | Text trigger conditions + message sub-type whitelist |
| `notice` | `detail_types` / `pattern` / `regex` | Notification sub-type whitelist + text condition |
| `request` | `detail_types` / `pattern` / `regex` | Request sub-type whitelist + text condition |
| `meta` | `detail_types` | Meta-event sub-type whitelist (connect / heartbeat etc.) |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | Command implementation parameters (user priority) |
| `acl` (command-specific) | `allow` / `deny` | Command user whitelist/blacklist (by command name glob) |

```toml
# message: Override text trigger condition (AND with code-side condition)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice: Only respond to specific notification sub-types
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command: Override implementation parameters (user priority—can tighten or loosen developer default)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl: Command user whitelist/blacklist (cross-command glob)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]

# ACL fallback (false = strict mode: no ACL means reject)
acl_default_allow = true
```

Runtime API (via `from ErisPulse.Core.Event import overrides` or `sdk.Event.overrides`, **type sub-namespace**—symmetrical `set` / `get` / `delete` trio for each type):

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # message text condition
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # command parameter
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # command user blacklist

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # Restore developer default
```

- Override conditions and handler code-side conditions **both take effect** (AND semantics); `command` parameters and developer declarations are **deeply merged** (overrides take precedence)
- `detail_types`: Events without `detail_type` are allowed (not mistakenly killed)
- `pattern` / `regex`: Events without text (connect / heartbeat etc.) are not constrained and are directly allowed
- `command` override key `master` synchronizes to storage key `must_master`; disabling commands is uniformly handled via `acl` deny
- **Key name mapping explanation**: The parameter name `master` in `overrides.command.set("My", "restart", master=True)` is just a configuration alias; the actual storage key and the key name in `get()` are unified as **`must_master`** (e.g., `get()` returns `{"must_master": true}`) — runtime judgment reads the storage key, so do not read by the `master` key name
- Configuration changes take effect immediately (hot update), format validation warnings (unknown parameters / bad entries are ignored)

## Link Control: Claim and Block

> [!NOTE]
> The `event.done()` / `event.mark_processed()` `claim=` / `stop=` parameters of this feature require ErisPulse **2.7.1+**.

ErisPulse decouples the two orthogonal semantics of "claim" and "block," unifying control through `event.done`, making it convenient to overlay logging, auditing, and permission observation layers around command processing.

**The precise definitions of the two concepts:**

- **Claim (claim)**: Mark the event as processed by this handler (write to `_processed`). The command dispatcher sees claimed events and **skips duplicates**—preventing the same message from being processed multiple times by commands. Typical scenario: After a command matches, claim it to prevent the command dispatcher from intervening again.
- **Block (block)**: Prevent the event from propagating to **lower priority** handlers (write to `_propagation_stopped`). Lower priority handlers will no longer see the event. Typical scenario: A high priority handler has fully processed the event and does not want lower priority handlers to execute.

| `event.done(...)` | Claim | Block | Scenario |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | Standard practice for command / handler completion |
| `event.done(stop=False)` | ✔ | ✘ | Only claim, allowing lower priority observers (logs / statistics) to continue seeing |
| `event.done(claim=False)` | ✘ | ✔ | Only block (e.g., firewall / throttling), but do not perform command deduplication |

`event.done(claim=, stop=)` is an alias for `event.mark_processed(claim=, stop=)`, with identical parameters and behavior.

```python
@command("help")
async def help_cmd(event):
    event.done()            # Claim + block (standard practice for command completion)

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # Only claim: low priority still executes (logs / statistics)

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # Only block: low priority does not execute, but no deduplication
```

### Command and Reply Block Configuration

**Commands are claimed upon match**: As soon as a message matches a registered command name (including subcommands/aliases), regardless of subsequent scope or permission checks, it is claimed and defaults to blocking propagation—commands rejected by permission will not leak to lower priority message handlers (eliminating the double response of "command rejected then on_message responds again").

You can configure to allow blocking to be bypassed, allowing lower priority observers (logs / audit / permission) to still see these messages:

```toml
[ErisPulse.event.command]
block = false   # Command messages continue to flow to lower priority handlers (claim is unaffected, no repeated consumption)

[ErisPulse.event.wait_reply]
block = false   # Replies consumed by wait_reply continue to flow to lower priority handlers
```

> Note: `block` only controls **blocking** (stop), not **claiming** (claim)—matched commands will never be consumed by message handlers again; messages that do not match any command flow as usual to message handlers.

## Notification Event Handling

### Friend Addition

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "new friend"
    await event.reply(f"Welcome to add me as a friend, {nickname}!")
```

### Group Member Increase

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"Welcome new member {user_id} to group {group_id}")
```

### Group Member Decrease

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"Member {user_id} left group {group_id}")
```

## Request Event Handling

### Friend Request

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"Received friend request: {user_id}, comment: {comment}")
    
    # You can handle the request via adapter API
    # Refer to each adapter's documentation for specific implementation
```

### Group Invitation Request

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"Received invitation to group {group_id}, from {user_id}")
```

## Meta Event Handling

### Connection Event

```python
from ErisPulse.Core.Event import meta

@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"{platform} platform connected")

@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.warning(f"{platform} platform disconnected")
```

### Heartbeat Event

```python
@meta.on_heartbeat()
async def heartbeat_handler(event):
    platform = event.get_platform()
    sdk.logger.debug(f"{platform} heartbeat detected")
```

### Bot Status Query

After the adapter sends a meta event, the framework automatically tracks the Bot status, and you can query it at any time:

```python
from ErisPulse import sdk

# Check if a specific Bot is online
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Bot is online")

# List all currently online Bots
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# Get complete status summary
summary = sdk.adapter.get_status_summary()
```

## Interactive Processing

### Using the reply method to send replies

The `event.reply()` method supports various modifier parameters, making it convenient to send messages with @, reply, and more:

```python
# Simple reply
await event.reply("Hello")

# Send different types of messages
await event.reply("http://example.com/image.jpg", method="Image")  # Image
await event.reply("http://example.com/voice.mp3", method="Voice")  # Voice

# @ a single user
await event.reply("Hello", at_users=["user123"])

# @ multiple users
await event.reply("Hello", at_users=["user1", "user2", "user3"])

# Reply to a message
await event.reply("Reply content", reply_to="msg_id")

# @ all members
await event.reply("Announcement", at_all=True)

# Combine: @ user + reply to message
await event.reply("Content", at_users=["user1"], reply_to="msg_id")
```

### Waiting for User Reply

```python
@command("ask", help="Ask user")
async def ask_handler(event):
    await event.reply("Please enter your name:")
    
    # Wait for user reply, timeout 30 seconds
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"Hello, {name}!")
    else:
        await event.reply("Timeout, please re-enter.")
```

> [!TIP]
> **Commands remain available during waiting** (2.8.3+): Messages starting with a command prefix and matching a registered command (e.g., `/cancel`) will **execute the command** rather than become reply content, and waiting continues suspended—users can cancel/switch at any time, and after command execution, they can continue replying. For the old behavior of "waiting consumes all text," configure `ErisPulse.event.wait_reply.cmdpass = true`, or use `wait_reply(cmdpass=True)` once.

### Waiting Reply with Validation

```python
@command("age", help="Ask age")
async def age_handler(event):
    def validate_age(event_data):
        """Validate age is valid"""
        try:
            age = int(event_data.get_text())
            return 0 <= age <= 150
        except ValueError:
            return False
    
    await event.reply("Please enter your age (0-150):")
    
    reply = await event.wait_reply(
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"Your age is {age} years old")
    else:
        await event.reply("Invalid input or timeout")
```

### Waiting Reply with Callback

```python
@command("confirm", help="Confirm operation")
async def confirm_handler(event):
    async def handle_confirmation(reply_event):
        text = reply_event.get_text().lower()
        
        if text in ["yes", "是", "y", "yes"]:
            await event.reply("Operation confirmed!")
        else:
            await event.reply("Operation canceled.")
    
    await event.reply("Confirm to execute this operation? (yes/no)")
    
    await event.wait_reply(
        timeout=30,
        callback=handle_confirmation
    )
```

### Confirmation Dialogue (confirm)

Wait for user confirmation or negation, automatically recognizing built-in Chinese and English confirmation words:

```python
@command("confirm", help="Confirm operation")
async def confirm_handler(event):
    if await event.confirm("Are you sure to execute this operation?"):
        await event.reply("Confirmed, executing...")
    else:
        await event.reply("Cancelled")

# Custom confirmation words
if await event.confirm("Continue?", yes_words={"go", "continue"}, no_words={"stop", "stop"}):
    pass
```

### Selection Menu (choose)

User can reply with option number or option text:

```python
@command("choose", help="Choose")
async def choose_handler(event):
    choice = await event.choose(
        "Please select a color:",
        ["red", "green", "blue"]
    )
    
    if choice is not None:
        colors = ["red", "green", "blue"]
        await event.reply(f"You selected: {colors[choice]}")
    else:
        await event.reply("Timeout, no selection")
```

**Merge mode**: `merge_prompt=True` combines options into the prompt message and sends as a single message using the specified `method`:

```python
# Send merged prompt + options as Markdown
choice = await event.choose(
    "## Please select a color\n{options}\nPlease reply with the number",
    ["red", "green", "blue"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` placeholder controls the option insertion position; if not written, it appends to the end of the prompt.
> You can customize the placeholder via the `placeholder` parameter (e.g., `placeholder="[choices]"`).
> `options_format="auto"` (default) automatically selects the style based on method: unordered list for Markdown, ordered list for Html, plain text list for others.
> Text-based methods (Text/Markdown/Html, etc.) default to merging options to the end; non-text methods (Image, etc.) default to sending as two separate messages.

### Collect Form (collect)

Multi-step collection of user input:

```python
@command("register", help="Register")
async def register_handler(event):
    data = await event.collect([
        {"key": "name", "prompt": "Please enter your name:"},
        {"key": "age", "prompt": "Please enter your age:", 
         "validator": lambda e: e.get_text().isdigit()},
        {"key": "email", "prompt": "Please enter your email:"}
    ])
    
    if data:
        await event.reply(f"Registration successful!\nName: {data['name']}\nAge: {data['age']}\nEmail: {data['email']}")
    else:
        await event.reply("Registration timeout or invalid input")
```

### Wait for Any Event (wait_for)

Wait for an event that meets certain conditions, not limited to the same user:

```python
@command("wait_member", help="Wait for new member")
async def wait_member_handler(event):
    await event.reply("Waiting for new member joining...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"Welcome new member: {evt.get_user_id()}")
    else:
        await event.reply("Timeout")
```

### Multi-turn Dialogue (conversation)

Create an interactive multi-turn dialogue context:

```python
@command("survey", help="Survey")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("Welcome to the survey!")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("Conversation timed out, goodbye!")
            break
        
        text = reply.get_text()
        
        if text == "exit":
            await conv.say("Goodbye!")
            break
        
        await conv.say(f"You said: {text}, continue typing or reply 'exit' to end")
```

### Built-in Confirmation Words

ErisPulse includes built-in sets of Chinese and English confirmation words:

- **Confirmation words** (`CONFIRM_YES_WORDS`): 是、yes、y、confirm、ok、true、对、嗯、行、同意、没问题...
- **Negation words** (`CONFIRM_NO_WORDS`): 否、no、n、cancel、false、错、拒绝、不可以...

## Event Data Access

### Common Event Object Methods

```python
@command("info")
async def info_handler(event):
    # Basic information
    event_id = event.get_id()
    event_time = event.get_time()
    event_type = event.get_type()
    detail_type = event.get_detail_type()
    
    # Sender information
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    
    # Message content
    message_segments = event.get_message()
    alt_message = event.get_alt_message()
    text = event.get_text()
    
    # Group information
    group_id = event.get_group_id()
    
    # Bot information
    self_id = event.get_self_user_id()
    self_platform = event.get_self_platform()
    
    # Raw data
    raw_data = event.get_raw()
    raw_type = event.get_raw_type()
    
    # Platform information
    platform = event.get_platform()
    
    # Message type check
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    
    # Command information
    if event.is_command():
        cmd_name = event.get_command_name()
        cmd_args = event.get_command_args()
        cmd_raw = event.get_command_raw()
```

### Platform-Specific Methods

In addition to built-in methods, each platform adapter registers platform-specific methods, making it convenient to access platform-specific data.

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # Call platform-specific methods based on the platform
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram-specific method
    elif platform == "email":
        subject = event.get_subject()           # Email-specific method
```

If unsure whether a platform has registered a certain method, you can query which methods a platform has registered:

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> For platform-specific methods registered by each platform, please refer to the corresponding [Platform Documentation](../platform-guide/).

## Event Handling Best Practices

### 1. Exception Handling

```python
@command("process")
async def process_handler(event):
    try:
        # Business logic
        result = await do_some_work()
        await event.reply(f"Result: {result}")
    except ValueError as e:
        # Expected business error
        await event.reply(f"Parameter error: {e}")
    except Exception as e:
        # Unexpected error
        sdk.logger.error(f"Processing failed: {e}")
        await event.reply("Processing failed, please try again later")
```

### 2. Logging

```python
@message.on_message()
async def message_handler(event):
    user_id = event.get_user_id()
    text = event.get_text()
    
    sdk.logger.info(f"Processing message: {user_id} - {text}")
    
    # Use module-specific logging
    from ErisPulse import sdk
    logger = sdk.logger.get_child("MyHandler")
    logger.debug(f"Detailed debug information")
```

### 3. Conditional Handling

```python
@message.on_message(priority=0)
async def conditional_handler(event):
    """Conditional handling - judge within the handler"""
    # Only process messages from specific users
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # Only process messages containing specific keywords
    if "keyword" not in event.get_text():
        return
    
    await event.reply("Condition met, processing message")
```

## Next Steps

- **To manipulate the event object itself**: See [Event Wrapper Class Detailed Explanation](../developer-guide/modules/event-wrapper.md), the authoritative reference for all Event methods
- **To send more complex messages**: [Platform Features Guide](../platform-guide/README.md) thoroughly explains SendDSL chained sending, sending rules, and batch building; [Common Task Examples](common-tasks.md) contains ready-made code for retry / timeout / batch operations
- **After completing the feature, to configure and deploy**: Enter [User Guide](../user-guide/), configuration files and CLI management are all there