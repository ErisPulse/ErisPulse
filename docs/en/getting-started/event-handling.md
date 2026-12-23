# Getting Started with Event Handling

> [!TIP]
> **When to read this**: When you want your bot to respond to messages, commands, notifications, requests, or to implement waiting replies/multi-turn conversations, or to troubleshoot "why a command didn't trigger." If you only want to understand the framework design, see [Basic Concepts](basic-concepts.md); if not needed, skip.

Event handlers are where the bot "understands" users and responds—this guide provides directly copyable code for five event types, covering scenarios like parameter parsing, permissions, throttling, and multi-turn interactions.

## Event Type Overview

ErisPulse supports the following event types:

| Event Type | Description | Use Case |
|---------|------|---------|
| Message Event | Any message sent by a user | Chatbot, content filtering |
| Command Event | Messages starting with a command prefix | Command processing, feature entry point |
| Notice Event | System notifications (friend addition, group member changes, etc.) | Welcome messages, status notifications |
| Request Event | User requests (friend requests, group invitations) | Automatic request handling |
| Meta Event | System-level events (connection, heartbeat) | Connection monitoring, status checks |

> Each type has a generic register: `notice.on_notice()` / `request.on_request()` / `meta.on_meta()`
> (receives all events of that type); specific decorators (e.g., `on_group_increase`) only subscribe to corresponding subtypes, prefer using specific decorators.

## Message Event Handling

> **Strongly recommended**: Add `Event` type annotation to the `event` parameter of event handlers—running without annotation is fine (the framework passes an `Event` instance), but annotation serves IDE completion and static checking; to get **module/adapter custom method** completion, run `epsdk types` once in the project root to generate type stubs (see [IDE Completion](../getting-started/ide-completion.md)).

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
    # Get the list of mentioned users
    mentions = event.get_mentions()
    await event.reply(f"You mentioned these users: {mentions}")
```

### Wildcard and Regex Listening

The four message decorators (`on_message` / `on_private_message` / `on_group_message` /
`on_at_message`) support `pattern` (glob wildcard) and `regex` (regular expression); messages that don't match will **not trigger** the handler:

```python
from ErisPulse.Core.Event import Event
# Glob wildcards: * for any string, ? for single character, [seq] for character set
@message.on_message(pattern="sign up*")
async def signup_handler(event: Event):
    await event.reply("Sign up successful")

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

### Basic Command

```python
from ErisPulse.Core.Event import command

@command("help", help="Show help information")
async def help_handler(event):
    help_text = """
Available commands:
/help - Show help
/ping - Test connection
/info - View information
    """
    await event.reply(help_text)
```

### Command Aliases

```python
@command(["help", "h"], aliases=["help"], help="Show help information")
async def help_handler(event):
    await event.reply("Help information...")
```

Users can call it using any of the following:
- `/help`
- `/h`
- `/help`

### Command Arguments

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

Arguments preserve the original case of user input (even if configured to be case-insensitive, case normalization of command name matching does not affect argument content).

### Declarative Arguments and Options (`args=` / `options=`)

Manually parsing arguments requires handling type conversion and error messages yourself. After declaring `args=` / `options=`, the framework automatically parses command arguments and **injects them by name** after passing permission checks; when users input incorrectly, it automatically replies with localized error messages and usage (without throwing an exception crash), and `/help <command>` will automatically show usage:

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="Roll dice",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"Rolled {count} times {sides}-sided dice, total points: {total}")
```

`args=` positional parameter syntax: `<count:int>` is required, `[sides:int=6]` is optional (with default value). Supported types:

| Type | Example Input | Description |
|------|---------|------|
| `str` | `hello` | Text (default type) |
| `int` / `float` | `3` / `0.5` | Numeric |
| `bool` | `yes` / `是` / `yes` / `はい` / `да` / `true` / `no` / `取消` | Boolean, reuses interactive confirmation (Event.confirm()) confirmation word list |
| `literal` | `<mode:literal=fast|slow>` | Enum, only accepts listed values; optional form defaults to first |
| `duration` | `90s`、`1h30m`、`1d` | Duration, converted to float by seconds |
| `rest` | `<text:rest>` | Remaining full text (must be at the end) |

`options=` is declared as a dictionary: key is the handler parameter name, value is the flag form (multiple aliases separated by `/`). Parameters annotated as `bool` are boolean flags (appear as `True`); others (default as `str`) are value options, supporting `--label hello` and `--label=hello` for value retrieval, with type following the handler annotation. Options are recognized and removed first, then the remaining tokens are parsed according to `args=` (the `rest` overrides the remaining text after removing options).

**Behavior Points**:

- Permission check is before argument parsing—users without permission will not trigger parsing
- Parsing failure (type mismatch / missing parameter / too many parameters / unknown option) automatically replies with localized error + usage, the command is still claimed
- The declared parameter names must exist in the handler signature, otherwise a `ValueError` is thrown during registration
- Commands without `args=` / `options=` declaration behave exactly the same (backward compatibility)

### Command Governance (`cooldown=` / `rate_limit=` / `usage_limit=` / `deprecated=`)

Manual cooldown timing, rate limiting window, usage quota, and deprecation prompts can be replaced by declarations, all four can be combined arbitrarily.

**Cooldown**—duration syntax is the same as `args=`'s `duration` type (e.g., `"30s"`, `"1h30m"`, `"1d"`):

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="Already signed in today")
async def daily_handler(event):
    await event.reply("Sign in successful!")
```

**Rate Limit**—sliding window declaration `"count/window"` (e.g., `"5/minute"`, `"10/s"`, `"3/2m"`):

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("Search results")
```

**Usage Limit**—total count limit within a period (e.g., `"100/day"`, `"10/hour"`, `"500/30d"`), exceeding the limit rejects execution:

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="Daily translation limit exceeded")
async def translate_handler(event):
    ...
```

Unlike cooldown/limit, usage limit counts are **persisted in storage** (KV key `erispulse.usage.<key>`, not lost on restart): when storage is unreachable, it automatically reverts to pure in-memory counting and warns (in this case, the quota resets on restart). Counts automatically clear with the quota period switch, and modules are cleaned up when unloaded.

**Deprecated**—automatically replies with deprecation text when called; `deprecated_reject=True` rejects execution:

```python
@command("oldcmd", deprecated="Please use /newcmd", deprecated_reject=True)
async def old_handler(event): ...
```

Key granularity (`cooldown_key=` / `rate_limit_key=`): `"user"` (default, shared among same users), `"session"` (shared among same sessions, like the same group), `"global"` (shared among all users and sessions).

**Behavior Points**:

- Cooldown / rate limit / quota hits default to **silent discard** (symmetrical to silent scope); declare `cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` to reply with the text when hit
- Commands hit are claimed—commands hit by governance will not leak to lower priority message handlers
- Governance judgment occurs after all permission checks and parameter parsing pass, before actual execution: users without permission do not trigger, parameter errors do not consume
- When cooldown and rate limit are declared simultaneously, cooldown is judged first (cooldown hit does not occupy rate limit window); quota is judged after cooldown/limit
- `deprecated=` defaults to replying with the text and **continues execution**; `deprecated_reject=True` rejects execution (`command.executed` hook records `success=False, error="deprecated"`)
- `/help` list and single command help automatically display deprecation markers and text
- Cooldown and rate limit status are in-process memory, cleared automatically when modules are unloaded; cross-process sharing / persistence on restart is not within scope (except for **usage quota counting**—persisted via storage, see above)
- Declaration is checked at registration (fail-fast): illegal syntax, key granularity not in whitelist value, reply not paired with main declaration all throw `ValueError`

### Handler Throttling (`throttle=`) and Debouncing (`debounce=`)

Message handler anti-spam declaration—events with the same key are processed at most once within the interval, others are silently discarded:

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

Debounce and throttle are complementary: **only the last one is executed within the window**, previous pending tasks are automatically canceled (suitable for "stop typing before processing" search suggestion scenarios):

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
all support; `throttle_key=` / `debounce_key=` share the same key granularity as command governance
(user / session / global), duration syntax is the same as `duration`. Throttle and `pattern=` /
`regex=` and other existing conditions are superimposed and effective (all conditions must be met to trigger); discarded within the interval only logs TRACE; declaration is checked at registration; `throttle=` and `debounce=` semantics are mutually exclusive (throw `ValueError` if declared simultaneously).

> **Debounce does not interrupt midway**: Only tasks that have not yet crossed the waiting window are canceled; tasks that have already crossed the window and are currently executing will not be canceled by new events (to avoid partial side effects at any await point).

### Dependency Injection (`Depends`)

Common dependencies (database sessions, configuration reading, etc.) can be extracted into dependency functions. Handlers declare dependencies as default values using `Depends(dependency function)`, and the framework automatically calls the dependency function with the context object before calling and injects it by name:

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

Default enables **request-level caching**: within the same event dispatch, the same dependency function is parsed only once, and all injection points share the result (e.g., `get_db` creates only one database session in the same event); cross-request is automatically not reused. Use `Depends(get_db, use_cache=False)` to disable caching for a single dependency.

Covers all framework injection points—command handlers, event handlers (`message.on_message()` etc.), lifecycle hooks (`sdk.lifecycle.on`), SSE route handlers. The first parameter of the dependency function is the injection point context object (event scenario is `Event`, lifecycle is event `data`, route is `HttpRequest` / `SseEmitter`); both synchronous and asynchronous dependency functions can be declared.

**Declare other module services** (syntactic sugar):

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(module_name, method_name, *fixed_args)` is equivalent to calling `sdk.module.call(...)` inside the dependency function. Module instantiation (`__init__`) is not covered—no context object during instantiation; for FastAPI-powered HTTP routes, use FastAPI's native `fastapi.Depends`.

**Behavior Points**:

- Declaration is checked at registration (fail-fast): dependency is not callable, or conflicts with `args=` / `options=` parameters, throws `ValueError`
- Exceptions thrown by dependency functions are handled in the same way as exceptions from the handler itself (command automatically replies with error)
- Handlers without `Depends` declaration have zero overhead (no reflection during dispatch)
- Lifecycle hooks triggered by `lifecycle.emit_sync` and declared asynchronous dependencies (including `Depends.module`) are scheduled to run on the event loop; `emit_sync` returns without guaranteeing completion; synchronous entry `sdk.module.disable()` calls `on_unload` must use synchronous dependencies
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

The `group` parameter is only for help list categorization; the above `admin.reload` is an **entire command name** (the dot is just naming style, users need to input `/admin.reload`).

### Subcommands

Command names support **multi-token** forms separated by spaces, enabling subcommands like `/admin add` and `/admin user ban`:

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

- `/admin add x` prioritizes matching `admin add`, `event.get_command_args()` returns `["x"]` (parameters after subcommand name)
- Only `admin` registered, `/admin add x` matches `admin`, `get_command_args()` returns `["add", "x"]` (legacy behavior unchanged)
- Alias supports multi-token form (e.g., `a remove`), single-token alias (e.g., `a`) can also point to subcommand
- When parent and child commands are both registered, unregistered subcommand input (e.g., `/admin list x`) falls back to parent command

**Permission Inheritance**: If a subcommand does not declare `permission`, it automatically inherits the nearest ancestor command with declared permission on the parent chain—protecting `/admin` automatically protects all its subcommands; the subcommand's own permission declaration takes precedence:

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

Note: `master=True` and `hidden` **will not** inherit, please declare them separately on the subcommand; user ACL (whitelist/blacklist) matches command full name, glob rules like `"admin*"` can cover entire subcommand groups.

In the `/help` command overview, subcommands will automatically be displayed indented under visible parent commands (e.g., `admin` → `admin add` indented one level, `admin user` → `admin user ban` indented two levels).

### Command Permissions and Access Control

Command permissions are divided into three layers, checked from top to bottom (if the upper layer rejects, the lower layer is not checked):

```python
# ① Command Permission ACL (user-side configuration): User whitelist/blacklist for any command, replies "permission denied" on rejection
# ② master=True — Only the framework owner can execute (framework automatically checks, replies "permission denied")
@command("restart", master=True, help="Restart module")
async def restart_handler(event):
    await event.reply("Module restarted")

# ③ permission=call function — Command-specific control logic (returns True to execute)
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="Admin panel")
async def panel_handler(event):
    await event.reply("Welcome to the admin panel")
```

**Command User ACL** (`ErisPulse.event.overrides.acl`): Users can configure user whitelist/blacklist for any command, command names and user identifiers support exact / glob / `re:` regular expressions (e.g., command name `"roll*"` and user identifier `"onebot11:u_vip*"`), replies "permission denied" on rejection:

```toml
# config.toml — Only allow 123456 to execute restart; 666 is always rejected
[ErisPulse.event.overrides.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

Writing in `event.command.acl` / `event.command.default_allow` has no effect: commands will warn and prompt migration when loading if these keys are detected.

Check order: `deny` hit → reject; `allow` non-empty and not hit → reject; if no ACL is configured, follow `event.overrides.acl_default_allow` (false = strict mode, no ACL means reject; true means hand over to developer default `master=True` / `permission`). Runtime API (command name supports glob):

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # Allow list
command.deny_user("restart", "onebot11", "666")       # Deny list
command.remove_acl("restart")                          # Clear whitelist/blacklist
command.get_acl("restart")                             # Query current list
```

> Command handlers are imported from event package: `from ErisPulse.Core.Event import command`;
> can also be accessed via SDK event package: `sdk.Event.command` (both are the same singleton).
> In modules, they are usually already imported with the command decorator (from `ErisPulse.Core.Event import command`).

Cross-command / cross-user **event-level** access control (whether a person / group / bot's message is received or not)
goes through **identity dimension** of scope (scope.identity); **module-level** availability (which modules can be used)
goes through **module dimension** of scope (scope.platforms / bots / sessions).
See [Scope](../advanced/scope.md).

> Recommendation: Use `master=True` / `permission` for command internal logic that needs to be linked with business logic; use scope identity dimension for access control based on user / group; use scope module dimension for controlling module availability.

### Command Priority

```python
# Higher priority value means earlier execution
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("High priority handler")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("Low priority handler")
```

### Parallel Event Handling

ErisPulse's event system uses a **parallel within same priority, serial across different priorities** scheduling model:

```
Event arrives
    ↓
priority=10 group: [Handler C || Handler D] parallel → merge results
    ↓ (if not interrupted)
priority=0 group: [Handler A || Handler B] parallel → merge results
    ↓
...
```

- **Parallel within same priority**: Handlers with the same priority are executed simultaneously, improving throughput
- **Serial across different priorities**: Groups with different priorities are executed in order (higher values execute first), ensuring high-priority handlers run first
- **Copy-On-Write**: No copy is created if handlers do not modify, ensuring zero overhead
- **Conflict handling**: When multiple handlers at the same priority modify the same field, the last modification is used and a warning log is recorded
- **Interruption mechanism**: After any handler calls `event.done()` (default) or `event.done(claim=False)`, lower priority groups are skipped. The difference between claim and block is explained in the following section [Link Control: Claim and Block](#link-control-claim-and-block)

```python
# Example: Parallel execution of handlers with the same priority
@message.on_message(priority=0)
async def handler_a(event):
    # Process task A
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # Executed in parallel with handler_a
    event['result_b'] = process_b()

# Sequential execution of handlers with different priorities
@message.on_message(priority=10)
async def handler_c(event):
    # Highest priority, executed first
    pass
```

> **Concurrency limit**: All matching handlers' tasks are **immediately created**, but a semaphore limits the **maximum number of concurrent executions**, defaulting to **64** (`ErisPulse.framework.handler_max_concurrency`, supports hot update). Tasks exceeding the limit wait in the semaphore queue until previous tasks complete. This is your "pressure relief valve" during event surges.
>
> **Slow logs**: If a single handler takes more than **1 second**, the framework logs a WARNING (`handler_slow`). The waiting time of `wait_reply` is excluded from the duration, so it won't falsely report slow due to "waiting for a reply."

## Middleware: Rewrite or Reject Before Dispatch

Middleware executes in order before event dispatch, serving as the correct implementation point for scenarios like firewalls, rate limiting, and event desensitization:

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # Reject: event is discarded, not entering any handler, no outbound side effects
    data["checked"] = True    # Return dict: rewrite event payload (consistent with historical behavior)
    # Return None: allow, payload unchanged (historical behavior)
    return data
```

| Return value | Behavior |
|--------|------|
| `False` | **Reject**: event is immediately discarded, not entering any handler |
| `dict` | Rewrite event payload and continue dispatch |
| `None` | Allow, payload unchanged |

When rejected, the framework outputs a TRACE log and triggers the `adapter.event.blocked` lifecycle hook (carrying the middleware name and complete event), providing audit for "why the event didn't respond."

## Command Dispatch Decision Chain: Why Commands Didn't Trigger

A command message sequentially goes through: **command text determination (prefix matching, followed by mention attribution: `must_at_bot` requires mentioning the bot account, `ignore_other_mentions` defaults to enabled—messages starting with @ other accounts are not matched, command arguments like `/ban @someone` are unaffected) → command name/alias match (suggests spelling if not matched) → match claims → scope → user ACL → owner → permission → cooldown/limit → quota (usage) → deprecated (notice/rejected) → parameter parsing → execution** (middleware can reject at the event level, see previous section). If any step is not met, the process stops; governance hits (cooldown/limit/quota) default to silent discard, permission rejections reply to the user, deprecated actions reply or reject as declared.

In testing, `ErisPulse-Testing`'s `dispatch()` directly returns this decision chain (`DispatchTrace`, `trace.explain()` outputs step-by-step cause-and-effect), and in production, `ErisPulse.Core.Event.start_dispatch_trace()` collects the same records. The trace shows `must_at_bot` / mention attribution rejection first, confirming whether the adapter conversion layer produced mention segments (with `user_id`) and the event `self` field—missing behavior for both is detailed in [Event Converter - Mention Attribution Event Contract](../developer-guide/adapters/converter.md#mention-attribution-event-contract).

Additionally, `ErisPulse.runtime` provides three sets of diagnostic APIs: `explain_module(module_name)` answers "why the module didn't load" (not registered / lazy-loaded / disabled by configuration / missing dependencies / SDK version mismatch, each item gives a reason), `explain_event(event)` answers "why the event didn't respond" (adapter not registered / identity blacklisted / module session blocked / command not matched), `explain_trace(trace_id)` answers "why this message didn't reply" after receiving it—aggregating the complete inbound/outbound timeline from the session transcript and giving conclusions (unreplied / replied / transcript not enabled); with `format_report()` renders human-readable conclusions. `explain_trace` depends on [Session Transcript](../advanced/transcript.md), and explicitly returns this conclusion if not enabled rather than an empty result.

## Scope Filtering: Why My Module Didn't Receive Messages

After an event arrives, there are two **silent** filters (neither replies nor reports errors):

1. **Identity Dimension** (`ErisPulse.scope.identity`): When an event enters the dispatch entry point, it is judged whether to receive it based on user > group > bot > adapter.
   Events rejected by this filter are **completely discarded**, and no handler (including the command dispatcher) is triggered.
2. **Module Dimension** (`ErisPulse.scope`): When an event reaches a module's handler/command, it is judged based on session > bot > platform whether the module is available, and **skipped silently** if it does not pass.

```toml
# Example 1: No message propagation in a specific group
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# Example 2: Blocking MyModule in a specific bot
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

At this point, the `MyModule` command and event handlers **will not be scheduled** when messages arrive in this group. This is not a bug, but a filtering mechanism—when troubleshooting "module not responding," check the scope identity and module binding first.

- Filter logs are only visible at **TRACE** level (`core.scope.identity_denied` / `core.scope.denied`), default INFO does not show any traces
- Framework-level handlers (such as the command dispatcher with `scope_exempt=True`) are not affected by the **module dimension**, but are affected by the **identity dimension** (the entire event has been discarded)
- Command execution has a third filter: command user ACL (rejects with a "permission denied" reply, see above)
- The fourth filter is **event override** (see next section)

> [!NOTE]
> **The relationship between scope filtering and event claim (claim)**: Both silent filters occur **before handler scheduling**—handlers skipped by filtering do not have a chance to execute, and naturally do not participate in `event.done()` / `mark_processed()` claim status. Whether an event has been claimed is determined only by **executed** handlers (command match claims, reply match claims, explicit calls); event rejection itself neither claims nor blocks (silently skips, the message continues to complete the remaining dispatch chain).

> Scope configuration, matching syntax, runtime API see [Scope](../advanced/scope.md).

## Event Override: Override Any Event Type Behavior Without Modifying Module Code

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Event handlers declare parameters at registration (e.g., `pattern`, `regex`, `master`, `hidden`, etc.) as **developer defaults**.
A unified override system allows users to override any module's behavior by **event type**—OneBot12 standard types (meta / message / notice / request) and ErisPulse extended types (command) each have their own set of overridable parameters:

| Event Type | Overridable Parameters | Purpose |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | Text trigger conditions + message subtype whitelist |
| `notice` | `detail_types` / `pattern` / `regex` | Notification subtype whitelist + text conditions |
| `request` | `detail_types` / `pattern` / `regex` | Request subtype whitelist + text conditions |
| `meta` | `detail_types` | Meta-event subtype whitelist (connect / heartbeat, etc.) |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | Command implementation parameters (user priority) |
| `acl` (command-specific) | `allow` / `deny` | Command user whitelist/blacklist (command names and user identifiers support unified matching syntax) |

```toml
# message: Override text trigger conditions (AND with code-side conditions)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice: Only respond to specific notification subtypes
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command: Override implementation parameters (user priority—can tighten or loosen developer defaults)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl: Command user whitelist/blacklist (command names and user identifiers support exact / glob / re: regex)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]

# ACL fallback (false = strict mode: no ACL means reject)
acl_default_allow = true
```

Runtime API (`from ErisPulse.Core.Event import overrides` or `sdk.Event.overrides`,
**type sub-namespace**—symmetrical `set` / `get` / `delete` three-piece set for each type):

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # message text condition
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # command parameter
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # command user blacklist

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # Restore developer defaults
```

- Override conditions and handler code-side conditions **both take effect** (AND semantics); `command` parameter overrides and developer declarations **deep merge** (overrides take precedence)
- `detail_types`: Events without `detail_type` are allowed (no false rejection of unknown events)
- `pattern` / `regex`: Events without text (connect / heartbeat, etc.) are not constrained, directly allowed
- `command` override key `master` synchronously maps to storage key `must_master`; disabling commands uniformly goes through `acl` deny
- **Key name mapping explanation**: `overrides.command.set("My", "restart", master=True)`'s parameter name
  `master` is just a configuration alias, the actual storage key and the key name returned by `get()` are unified as **`must_master`**
  (the `get()` returns `{"must_master": true}`)—the runtime judgment reads the storage key, so do not read by
  `master` key name
- Configuration changes take effect immediately (hot update), format validation warns (unknown parameters / bad entries are ignored)

## Link Control: Claim and Block

> [!NOTE]
> `event.done()` / `event.mark_processed()`'s `claim=` / `stop=` parameters this feature requires ErisPulse **2.7.1+**.

ErisPulse decouples the two orthogonal semantics of "claim" and "block" and unifies control through `event.done`, making it convenient to overlay logging, auditing, permission, and other observation layers around command processing.

**Accurate definitions of the two concepts**:

- **Claim (claim)**: Mark the event as processed by this handler (write to `_processed`). The command dispatcher, upon seeing a claimed event, will **skip it**—preventing the same message from being processed by multiple command handlers. Typical scenario: After a command matches, claim it to prevent the command dispatcher from intervening again.
- **Block (stop)**: Prevent the event from propagating to **lower-priority** handlers (write to `_propagation_stopped`). Lower-priority handlers will no longer see the event. Typical scenario: The high-priority handler has fully processed the event, and there is no need for lower-priority handlers to execute.

| `event.done(...)` | Claim | Block | Scenario |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | Standard practice after command / handler processing |
| `event.done(stop=False)` | ✔ | ✘ | Only claim, allowing lower-priority observers (logging / statistics) to continue seeing |
| `event.done(claim=False)` | ✘ | ✔ | Only block (e.g., firewall / rate limit), but do not do command deduplication |

`event.done(claim=, stop=)` is an alias for `event.mark_processed(claim=, stop=)`, with identical parameters and behavior.

```python
@command("help")
async def help_cmd(event):
    event.done()            # Claim + Block (standard practice after command processing)

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # Only claim: lower priority still executes (logging / statistics)

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # Only block: lower priority does not execute, but no deduplication
```

### Command and Reply's block Configuration

**Commands claim immediately upon match**: Once a message matches a registered command name (including subcommands/aliases), regardless of subsequent scope or permission checks, it will be claimed and default to blocking propagation—commands rejected by permission will not leak to lower-priority message handlers (eliminating "double response" where the message is processed again by `on_message` after the command is rejected).

Blocking can be configured to allow lower-priority observers (logging / audit / permission) to still see these messages:

```toml
[ErisPulse.event.command]
block = false   # Command messages continue to flow to lower-priority handlers (claim is unaffected, no repeated consumption)

[ErisPulse.event.wait_reply]
block = false   # Replies consumed by wait_reply continue to flow to lower-priority handlers
```

> Note: `block` only controls **blocking** (stop), not **claiming** (claim)—matched commands will never be re-consumed by message handlers; messages that do not match any command flow as usual to message handlers.

## Notification Event Handling

### Friend Addition

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "New Friend"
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
    
    # You can handle the request through the adapter API
    # Specific implementation please refer to each adapter documentation
```

### Group Invitation Request

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"Received invitation to group {group_id} from {user_id}")
```

## Meta Event Handling

### Connection Events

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

### Heartbeat Events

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

## Interactive Handling

### Using reply method to send replies

The `event.reply()` method supports various modifier parameters, making it convenient to send messages with @, reply, etc.:

```python
# Simple reply
await event.reply("Hello")

# Send different types of messages
await event.reply("http://example.com/image.jpg", method="Image")  # Image
await event.reply("http://example.com/voice.mp3", method="Voice")  # Voice

# @ single user
await event.reply("Hello", at_users=["user123"])

# @ multiple users
await event.reply("Hello everyone", at_users=["user1", "user2", "user3"])

# Reply to message
await event.reply("Reply content", reply_to="msg_id")

# @ all users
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
> **Commands remain available during waiting** (2.8.3+): Messages starting with a command prefix and matching a registered command (e.g., `/cancel`) will **execute the command** rather than serve as reply content, and waiting continues suspended—users can cancel/switch at any time, and commands execute and continue to reply. For the old behavior of "waiting swallowing all text": configure `ErisPulse.event.wait_reply.cmdpass = true`, or use `wait_reply(cmdpass=True)` once.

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
        
        if text in ["yes", "y", "是"]:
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

Wait for user confirmation or negation, automatically recognize built-in Chinese and English confirmation words:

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

Users can reply with option numbers or option text:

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
        await event.reply("Timeout, no selection made")
```

**Merge Mode**: `merge_prompt=True` combines options into the prompt message, sending them in a single message using the specified `method`:

```python
# Send merged prompt + options as Markdown
choice = await event.choose(
    "## Please select a color\n{options}\nPlease reply with the number",
    ["red", "green", "blue"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` placeholder controls where options are inserted; if not written, they are appended to the end of the prompt.
> You can customize the placeholder using the `placeholder` parameter (e.g., `placeholder="[choices]"`).
> `options_format="auto"` (default) automatically chooses the style based on method: unordered list for Markdown, ordered list for Html, plain text list for others.
> For text-based methods (Text/Markdown/Html, etc.), options are merged by default to the end; for non-text methods (Image, etc.), they are split by default into two messages.

### Form Collection (collect)

Collect user input in multiple steps:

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

Wait for an event satisfying conditions, not limited to the same user:

```python
@command("wait_member", help="Wait for new member")
async def wait_member_handler(event):
    await event.reply("Waiting for new member to join...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"Welcome new member: {evt.get_user_id()}")
    else:
        await event.reply("Timeout waiting")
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

ErisPulse includes built-in confirmation word sets:

- **Confirmation words** (`CONFIRM_YES_WORDS`): yes, yes, y, confirm, sure, ok, true, right, hmm, okay, agree, no problem...
- **Negation words** (`CONFIRM_NO_WORDS`): no, no, n, cancel, don't, not, no, cancel, false, wrong, reject,不可以...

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
    
    # Message type determination
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    
    # Command information
    if event.is_command():
        cmd_name = event.get_command_name()
        cmd_args = event.get_command_args()
        cmd_raw = event.get_command_raw()
```

### Platform Extension Methods

In addition to built-in methods, each platform adapter also registers platform-specific methods, making it convenient to access platform-specific data.

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # Call platform-specific methods based on platform
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram-specific method
    elif platform == "email":
        subject = event.get_subject()           # Email-specific method
```

If you are unsure whether a platform has registered a particular method, you can query which methods a platform has registered:

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> For platform-specific methods registered by each platform, please refer to the corresponding [Platform Documentation](../platform-guide/).

## Direct Access to Event Attachments

Users sending images / voice / video / files do not need to manually traverse message segments, distinguish file_id and URL, or bridge downloads. The event object provides three methods:

| Interface | Returns | Parsing and I/O |
|------|------|------------|
| `event.files` | List of raw media segment references | Zero parsing, zero I/O |
| `await event.get_files(type="data")` | List of all attachments | First parse and store as `ep:` resource, subsequent reuse event instance cache |
| `await event.get_file(type="data")` | First attachment item; returns `None` if no media segment | Shares cache with `get_files` |

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def handle_file(event: Event):
    for seg in event.files:              # Raw media segment reference, zero parsing zero I/O
        sdk.logger.debug(seg["type"])

    files = await event.get_files()      # All attachments (byte content)
    for f in files:
        if "error" in f:                 # Single segment parsing failure does not affect other attachments
            sdk.logger.warning(f"Attachment parsing failed: {f['error']}")
            continue
        sdk.logger.info(f"{f['segment_type']} {f['name']}: {f['size']} bytes")

    first = await event.get_file()               # First attachment (returns None if no attachment)
    paths = await event.get_files(type="path")   # All attachments stored as local paths
    urls = await event.get_files(type="url")     # All attachments' platform source URLs
```

The framework collects media segments `image` / `audio` / `video` / `file` at the top level of the message, parses each segment according to the source and stores it in the framework file backend (`sdk.file`):

| Segment source | Parsing method |
|--------|---------|
| `data.file_id` with `ep:` prefix | Framework file backend (`sdk.file`) parsing, cross-adapter usable |
| `data.file_id` as platform id | This event adapter's `adapter.Api.get_file`; if failed, fallback to the http(s) source URL in the segment (`data.url` / `data.file`), still failed (if no segment URL) this item is marked with `error` |
| `data.file` as bytes | Directly stored |
| `data.file` as local path | Read and store |
| `data.file` as URL | Downloaded via framework HTTP client and stored |

Each attachment item always contains `segment_type` / `name` / `file_id` (always `ep:` standard id) / `source_file_id` (platform original id, empty if none) / `sha256` / `size`, and attaches payload based on `type`:

| type | Attached payload | Description |
|------|---------|------|
| `data` (default) | `data` (bytes) | Attachment byte content |
| `path` | `path` | Local path in the framework file backend |
| `url` | `url` | Platform source URL; if the segment has no platform source URL, mark with `error` |
| `ref` | None | Only id / metadata / `size` / `sha256`, without payload |

Failed parsing items are marked with `error` (str), **will not crash the entire batch**; if the event has no media segments, `get_files()` returns an empty list, `get_file()` returns `None`. The parsing results of the same event instance are cached and reused, repeated calls do not repeat downloads.

`inbound_pin = true` means "pre-fetch on arrival": if there is a running event loop when the event is constructed, the media segments are parsed and stored in the framework file backend in the background; `get_files` / `get_file` first wait for this pre-fetch task (sharing the result, no repeated download), and pre-fetch failed segments retry once on first consumption. Default is off, off means parse on-demand when consuming.

```toml
[ErisPulse.file]
inbound_pin = true   # Inbound media arrival pre-fetch: event construction time background parse and store, issue ep: file_id
```

> File backend quota / TTL / directory configuration see [Configuration Guide](../user-guide/configuration.md).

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
    """Conditional handling - within the handler"""
    # Only process messages from specific users
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # Only process messages containing specific keywords
    if "keyword" not in event.get_text():
        return
    
    await event.reply("Condition met, processing message")
```

## Next Steps

- **Want to manipulate the event object itself**: See [Event Wrapper Class Detailed Guide](../developer-guide/modules/event-wrapper.md), the authoritative reference for all Event methods
- **Want to send more complex messages**: [Platform Features Guide](../platform-guide/README.md) explains SendDSL chain sending, sending rules, and batch building; [Common Tasks Examples](common-tasks.md) has ready-made code for retry / timeout / batch
- **After writing features, need configuration and deployment**: Go to [User Guide](../user-guide/), configuration files and CLI management are there