# Getting Started with Event Handling

> [!TIP]
> **When to read this**: When you want your bot to respond to messages, commands, notifications, or requests, or to implement waiting for replies / multi-turn conversations, or to troubleshoot "why a command didn't trigger." If you just want to understand the framework design, read [Basic Concepts](basic-concepts.md). If you don't need it, skip it.

Event handlers are where your bot "understands" users and responds—this guide provides directly copyable code snippets for five types of events, covering practical scenarios such as parameter parsing, permissions, throttling, and multi-turn interactions.

## Event Type Overview

ErisPulse supports the following event types:

| Event Type | Description | Applicable Scenarios |
|---------|------|---------|
| Message Event | Any message sent by a user | Chatbot, content filtering |
| Command Event | Messages starting with a command prefix | Command processing, feature entry points |
| Notice Event | System notifications (friend addition, group member changes, etc.) | Welcome messages, status notifications |
| Request Event | User requests (friend requests, group invitations) | Automatic handling of requests |
| Meta Event | System-level events (connection, heartbeat) | Connection monitoring, status checks |

> Each type has a generic register: `notice.on_notice()` / `request.on_request()` / `meta.on_meta()`
> (receives all events of this type); specific decorators (e.g., `on_group_increase`) only subscribe to corresponding subtypes, prefer using specific decorators.

## Message Event Handling

> **Strongly recommended**: Add `Event` type annotation to the `event` parameter of event handlers—running without it is fine (the framework passes an Event instance), but annotations serve IDE completion and static checking; to get **module/adapter custom method** completion, run `epsdk types` once in the project root to generate type stubs (see [IDE Completion](../getting-started/ide-completion.md)).

### Listening to All Messages

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"Received message from {user_id}: {text}")
```

### Listening to Private Messages

```python
from ErisPulse.Core.Event import Event
@message.on_private_message()
async def private_handler(event: Event):
    user_id = event.get_user_id()
    await event.reply(f"Hello, {user_id}! This is a private message.")
```

### Listening to Group Messages

```python
from ErisPulse.Core.Event import Event
@message.on_group_message()
async def group_handler(event: Event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"Message sent in group {group_id} by {user_id}")
```

### Listening to @ Messages

```python
from ErisPulse.Core.Event import Event
@message.on_at_message()
async def at_handler(event: Event):
    # Get the list of mentioned users
    mentions = event.get_mentions()
    await event.reply(f"You mentioned these users: {mentions}")
```

### Wildcard and Regular Expression Listening

The four message decorators (`on_message` / `on_private_message` / `on_group_message` /
`on_at_message`) support `pattern` (glob wildcard) and `regex` (regular expression); messages that don't match **will not trigger** the handler:

```python
from ErisPulse.Core.Event import Event
# glob wildcard: * for any string, ? for single character, [seq] for character set
@message.on_message(pattern="sign up*")
async def signin_handler(event: Event):
    await event.reply("Sign up successful")

# Regular expression: match amount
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

Parameters retain the original case input by the user (even if configured to be case-insensitive, case normalization of command name matching does not affect parameter content).

### Declarative Parameters and Options (args= / options=)

Manual parameter parsing requires handling type conversion and error messages yourself. After declaring `args=` / `options=`, the framework automatically parses command parameters and **injects them by name** into the handler after permission checks pass; when the user inputs incorrectly, it automatically replies with localized prompts and usage (without throwing an exception crash), and `/help <command>` will automatically show usage:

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
| `bool` | `yes` / `no` / `是` / `否` / `да` / `нет` / `true` / `false` / `on` / `off` | Boolean, reuses interactive confirmation (Event.confirm()) confirmation word list |
| `literal` | `<mode:literal=fast|slow>` | Enum, accepts only listed values; optional form defaults to first |
| `duration` | `90s`, `1h30m`, `1d` | Duration, converted to float in seconds |
| `rest` | `<text:rest>` | Remaining full text (must be at the end) |

`options=` is declared in dictionary form: key is the handler parameter name, value is the flag form (multiple aliases separated by `/`). Parameters annotated as `bool` are boolean flags (appear as `True`); others (default as `str`) are options with values, supporting `--label hello` and `--label=hello` value formats, type follows the handler annotation. Options are first recognized and removed, remaining tokens are parsed according to `args=` (rest covers the remaining text after removing options).

**Behavior points**:

- Permission checks precede parameter parsing—unauthorized users will not trigger parsing
- Parsing failure (type mismatch / missing parameter / too many parameters / unknown option) automatically replies with localized error + usage, command is still claimed
- The declared parameter names must exist in the handler signature, otherwise a `ValueError` is thrown during registration
- Commands without declaring `args=` / `options=` behave exactly the same (backward compatibility)

### Command Governance (cooldown= / rate_limit= / usage_limit= / deprecated=)

Handwritten cooldown timing, throttling window, usage quota, deprecation messages can be replaced with declarations, all four can be combined arbitrarily.

**Cooldown**—duration syntax is consistent with the `duration` type in `args=` (e.g., `"30s"`, `"1h30m"`, `"1d"`):

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="Already signed in today")
async def daily_handler(event):
    await event.reply("Sign in successful!")
```

**Throttling**—sliding window declaration `"count/window"` (e.g., `"5/minute"`, `"10/s"`, `"3/2m"`):

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("Search results")
```

**Quota**—total usage count within a period (e.g., `"100/day"`, `"10/hour"`, `"500/30d"`), execution is rejected when exceeded:

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="Daily translation count exceeded")
async def translate_handler(event):
    ...
```

Unlike cooldown/throttling, quota counting is **persisted in storage** (KV key `erispulse.usage.<key>`, not lost on restart):
If storage is unreachable, it automatically degrades to pure in-memory counting and issues a warning (in this case, quota resets on restart). Counting automatically resets at the quota cycle switch, and is cleared when the module is unloaded.

**Deprecated**—automatically replies with deprecation text when called; `deprecated_reject=True` rejects execution:

```python
@command("oldcmd", deprecated="Please use /newcmd", deprecated_reject=True)
async def old_handler(event): ...
```

Key granularity (`cooldown_key=` / `rate_limit_key=`): `"user"` (default, shared by the same user),
`"session"` (shared by the same session, like the same group), `"global"` (shared by all users and sessions).

**Behavior points**:

- Cooldown / throttling / quota hits default to **silent discard** (symmetrical to silent scope); declare `cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` and reply with this text when hit
- Commands hit are claimed—governed commands will not leak to lower-priority message handlers
- Governance judgment occurs after all permission checks and parameter parsing pass, before actual execution: unauthorized users do not trigger, parameter errors do not consume
- When both cooldown and throttling are declared, cooldown is judged first (cooldown hit does not occupy throttling window); quota is judged after cooldown/throttling
- `deprecated=` defaults to replying with text and **continuing execution**; `deprecated_reject=True` rejects execution (`command.executed` hook records `success=False, error="deprecated"`)
- `/help` list and single-command help automatically display deprecation markers and text
- Cooldown and throttling status are in-process memory, automatically cleaned up when the module is unloaded; cross-process sharing / persistence on restart is not included (except for **usage quota counting**—persisted in storage, see above)
- Declaration is validated at registration time (fail-fast): illegal syntax, key granularity not in whitelist value, reply not paired with main declaration all throw `ValueError`

### Handler Throttling (throttle=) and Debounce (debounce=)

Message handler anti-spam declaration—events with the same key are processed at most once within the interval, others are silently discarded:

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

Debounce and throttling are complementary: **only the last one is executed within the window**, previous pending tasks are automatically canceled (suitable for scenarios like "stop input before processing" search suggestion):

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
all support; `throttle_key=` / `debounce_key=` use the same key granularity as command governance
(user / session / global), duration syntax is consistent with `duration`. Throttling and `pattern=` /
`regex=` and other existing conditions are overlapped and effective (all conditions must be met to trigger); discarded within the interval only logs TRACE; declaration is validated at registration time; `throttle=` and `debounce=` are mutually exclusive in semantics (throw `ValueError` if both are declared).

> **Debounce does not abruptly interrupt business**: Only pending tasks that have not crossed the waiting window are canceled; tasks that have already crossed the window and are currently executing are not canceled by new events (avoid partial side effects at any await point).

### Dependency Injection (Depends)

Common dependencies (database sessions, configuration reading, etc.) can be extracted into dependency functions, and handlers can declare them as default values with `Depends(dependency function)`, and the framework automatically calls the dependency function with the context object before calling and injects by name:

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

Default enables **request-level caching**: within the same event distribution, the same dependency function is parsed only once, and all injection points share the result (such as `get_db` only builds a database session once in the same event); across requests, automatic non-reuse. You can disable caching for a single dependency with `Depends(get_db, use_cache=False)`.

Covers all framework injection points—command handlers, event handlers (`message.on_message()` etc.), lifecycle hooks (`sdk.lifecycle.on`), SSE route handlers. The first parameter of the dependency function is the injection point context object (event scenario is `Event`, lifecycle is event `data`, route is `HttpRequest` / `SseEmitter`); both synchronous and asynchronous dependency functions can be declared.

**Declare other module services** (syntactic sugar):

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(module_name, method_name, *fixed_args)` is equivalent to calling `sdk.module.call(...)` inside the dependency function. Module instantiation (`__init__`) is not covered—the context object is not available during instantiation; for FastAPI hosted HTTP routes, use FastAPI's native `fastapi.Depends`.

**Behavior points**:

- Declaration is validated at registration time (fail-fast): dependency is not callable, or conflicts with `args=` / `options=` parameters throw `ValueError`
- Exceptions thrown by the dependency function and exceptions thrown by the handler itself are processed in the same way (command automatically replies with errors)
- Handlers without declaring `Depends` have zero overhead (no reflection during distribution)
- When lifecycle hooks are triggered by `lifecycle.emit_sync` and asynchronous dependencies (including `Depends.module`) are declared, the hook is scheduled to run in the event loop, and `emit_sync` returns without guaranteeing completion; synchronous entry `sdk.module.disable()` calls `on_unload` must use synchronous dependencies
- For FastAPI hosted HTTP routes, use FastAPI's native `fastapi.Depends`

### Command Group

```python
@command("admin.reload", group="admin", help="Reload module")
async def reload_handler(event):
    await event.reply("Module reloaded")

@command("admin.stop", group="admin", help="Stop bot")
async def stop_handler(event):
    await event.reply("Bot stopped")
```

`group` parameter is only for help list categorization; the above example's `admin.reload` is an **entire command name** (the dot is just a naming style, users need to input `/admin.reload`).

### Subcommands

Command names support **multi-token** forms separated by spaces, implementing subcommands like `/admin add`, `/admin user ban`:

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
- Only `admin` is registered, `/admin add x` matches `admin`, `get_command_args()` returns `["add", "x"]` (legacy behavior unchanged)
- Alias supports multi-token forms (e.g., `a remove`), single-token aliases (e.g., `a`) can also point to subcommands
- When parent and child commands are both registered, unregistered subcommand input (e.g., `/admin list x`) falls back to the parent command

**Permission inheritance**: When subcommands do not declare `permission`, they automatically inherit the nearest ancestor command with declared permissions on the parent chain—protecting `/admin` automatically protects all its subcommands; subcommands' own declared permissions take precedence:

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

Note: `master=True` and `hidden` **do not** inherit, they need to be declared separately on subcommands; user ACL (whitelist/blacklist) matches command full name, glob rules like `"admin*"` can cover entire subcommand groups.

In the `/help` command overview, subcommands are automatically displayed indented under visible parent commands (e.g., `admin` → `admin add` indented one level, `admin user` → `admin user ban` indented two levels).

### Command Permissions and Access Control

Command permissions are divided into three layers, checked from top to bottom (if the upper layer rejects, the lower layer is not checked):

```python
# ① Command permission ACL (user-side configuration): user whitelist/blacklist for any command, replies "insufficient permission" on rejection
# ② master=True — only the framework owner can execute (framework automatically checks, replies "insufficient permission" on rejection)
@command("restart", master=True, help="Restart module")
async def restart_handler(event):
    await event.reply("Module restarted")

# ③ permission=call function — command's own control logic (returns True to execute)
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="Management panel")
async def panel_handler(event):
    await event.reply("Welcome to the management panel")
```

**Command user ACL** (`ErisPulse.event.command.acl`): Users can configure user whitelist/blacklist for any command, command names support exact and glob patterns (e.g., `"roll*"`), replies "insufficient permission" on rejection:

```toml
# config.toml — allow only 123456 to execute restart; 666 is always rejected
[ErisPulse.event.command.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

Check order: `deny` hit → reject; `allow` non-empty and not hit → reject; if ACL is not configured, follow `event.command.default_allow` (false = strict mode, no ACL means reject; true means give developers default `master=True` / `permission`). Runtime API (command name supports glob):

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # allow list
command.deny_user("restart", "onebot11", "666")       # deny list
command.remove_acl("restart")                          # clear whitelist/blacklist
command.get_acl("restart")                             # query current list
```

> Command handlers are imported from event package: `from ErisPulse.Core.Event import command`;
> can also be accessed via SDK event package: `sdk.Event.command` (both are the same singleton).
> In modules, they are usually imported along with the command decorator (`from ErisPulse.Core.Event import command`).

Cross-command / cross-user **event-level** access control (whether a person / group / bot's message is received)
goes through **identity dimension** of scope ( `scope.identity` ); **module-level** availability (which modules can be used)
goes through **module dimension** of scope ( `scope.platforms / bots / sessions` ).
See [Scope](../advanced/scope.md).

> Recommendation: Use `master=True` / `permission` for command internal logic that needs to be linked to business logic; for access control based purely on user / group, use identity dimension of scope; for controlling module availability, use module dimension of scope.

### Command Priority

```python
# Higher numerical value, earlier execution
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("High priority handler")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("Low priority handler")
```

### Parallel Event Handling

ErisPulse's event system uses a **parallel within the same priority, serial across different priorities** scheduling model:

```
Event arrives
    ↓
priority=10 group: [handler C || handler D] parallel → merge results
    ↓ (if not interrupted)
priority=0 group: [handler A || handler B] parallel → merge results
    ↓
...
```

- **Parallel within the same priority**: Handlers with the same priority execute simultaneously, improving throughput
- **Serial across different priorities**: Groups with different priorities execute in order (higher numerical value executes first), ensuring high-priority handlers run first
- **Copy-On-Write**: Handlers do not create copies unless they modify, ensuring zero overhead
- **Conflict handling**: When multiple handlers at the same priority modify the same field, the last modification is used and a warning log is recorded
- **Interruption mechanism**: Any handler calling `event.done()` (default) or `event.done(claim=False)` skips subsequent lower-priority groups. The difference between claiming and blocking is detailed in the following section [Link Control: Claiming and Blocking](#link-control-claiming-and-blocking)

```python
# Example: Parallel execution of handlers with the same priority
@message.on_message(priority=0)
async def handler_a(event):
    # Process task A
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # Executes in parallel with handler_a
    event['result_b'] = process_b()

# Sequential execution with different priorities
@message.on_message(priority=10)
async def handler_c(event):
    # Highest priority, executes first
    pass
```

> **Concurrency limit**: All matching handlers' Tasks are **immediately created**, but a semaphore limits the **maximum number of concurrent executions**, defaulting to **64** (`ErisPulse.framework.handler_max_concurrency`, supports hot updates). Tasks exceeding the limit wait in the semaphore queue until previous ones complete. This is your "pressure relief valve" during event surges.
>
> **Slow logs**: If a single handler takes more than **1 second** to execute, the framework logs a WARNING (`handler_slow`). The waiting time in `wait_reply` is excluded from the execution time, so "waiting for a reply" does not cause a slow log warning.

## Middleware: Rewrite or Reject Before Distribution

Middleware executes in sequence before event distribution, serving as the proper implementation point for scenarios like firewalls, throttling, and event desensitization:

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
| `dict` | Rewrite event payload and continue distribution |
| `None` | Allow, payload unchanged |

When rejected, the framework outputs a TRACE log and triggers the `adapter.event.blocked` lifecycle hook (carrying the middleware name and full event), providing audit for "why the event didn't respond."

## Command Dispatch Decision Chain: Why a Command Didn't Trigger

A command message sequentially passes through: **command text determination (prefix matching, followed by mention attribution: `must_at_bot` requires mentioning the bot account, `ignore_other_mentions` defaults to enabled—messages starting with @ other accounts do not match, command parameters' @ like `/ban @someone` are unaffected) → command name/alias match (unmatched with spelling suggestions) → match claims immediately → scope → user ACL → master → permission → cooldown/throttle → quota (usage) → deprecated (notice/rejected) → parameter parsing → execution** (middleware can reject at the event level, see previous section). If any step is not met, it terminates; governance hits default to silent discard, permission rejections reply to the user, deprecated according to declaration replies or rejects.

In testing, `ErisPulse-Testing`'s `dispatch()` directly returns this decision chain (`DispatchTrace`, `trace.explain()` outputs step-by-step causality), and in production, `ErisPulse.Core.Event.start_dispatch_trace()` can collect the same record. The trace shows `must_at_bot` / mention attribution rejection first confirms whether the adapter conversion layer produced the mention segment (with `user_id`) and the event's `self` field—the absence of these behaviors is detailed in [Event Converter - Mention Attribution Event Contract](../developer-guide/adapters/converter.md#mention-attribution-event-contract).

Additionally, `ErisPulse.runtime` provides three sets of diagnostic APIs: `explain_module(module_name)` answers "why the module didn't load" (not registered / lazy-loaded / disabled by configuration / missing dependencies / SDK version mismatch, each item gives a reason), `explain_event(event)` answers "why the event didn't respond" (adapter not registered / identity blacklisted / module session blocked / command not matched), `explain_trace(trace_id)` answers "why this message didn't respond after being received"—by aggregating the complete inbound-outbound timeline from session transcript by trace-id and giving a conclusion (received but no reply / replied / transcript not enabled); with `format_report()` renders a human-readable conclusion. `explain_trace` depends on [session transcript](../advanced/transcript.md), and explicitly returns this conclusion when not enabled rather than an empty result.

## Scope Filtering: Why My Module Didn't Receive the Message

After an event arrives, there are two **silent** filters (neither reply nor error):

1. **Identity dimension** (`ErisPulse.scope.identity`): When an event enters the distribution entry point, it is judged whether to receive based on user > group > bot > adapter.
   Events rejected by **the entire event** are directly discarded, and no handler (including the command dispatcher) is triggered.
2. **Module dimension** (`ErisPulse.scope`): When an event reaches a module's handler/command, it is judged based on session > bot > platform whether the module is available, and **skips silently** if it does not pass.

```toml
# Example 1: No message propagation in a specific group
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# Example 2: Blocking MyModule in a specific bot
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

At this point, the `MyModule` command and event handler **will not be scheduled** when a message arrives in this group. This is not a bug, but a filtering mechanism—when troubleshooting "module not responding," prioritize checking scope identity and module binding.

- Filter logs are only visible at **TRACE** level ( `core.scope.identity_denied` / `core.scope.denied` ), default INFO does not show any traces
- Framework-level handlers (such as the command dispatcher `scope_exempt=True`) are not affected by the **module dimension**, but are affected by the **identity dimension** (the entire event has been discarded)
- There is a third layer before command execution: command user ACL (replies "insufficient permission" on rejection, see previous section)
- The fourth layer is **event overwriting** (see next section)

> [!NOTE]
> **Relationship between scope filtering and event claiming (claim)**: Both silent filters occur **before handler scheduling**—handlers filtered out have no chance to execute, and naturally do not participate in `event.done()` / `mark_processed()` claiming status. Whether an event has been claimed,
> is only determined by **actual execution** handlers (command match claiming, reply match claiming, explicit call); scope rejection itself neither claims nor blocks (silently skips, message continues through the rest of the distribution chain).

> Scope configuration, matching syntax, runtime API see [Scope](../advanced/scope.md).

## Event Overwriting: Overwrite Any Event Type Behavior Without Modifying Module Code

> [!NOTE]
> This feature requires ErisPulse **2.8.0+**.

Event handlers register parameters ( `pattern` / `regex` / `master` / `hidden` etc.) are only **developer defaults**.
The unified overwriting system allows users to overwrite any module's behavior by **event type**—OneBot12 standard types
(meta / message / notice / request) and ErisPulse extension types (command) each have their own dedicated overwritable parameters:

| Event Type | Overwritable Parameters | Function |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | Text trigger conditions + message subtype whitelist |
| `notice` | `detail_types` / `pattern` / `regex` | Notification subtype whitelist + text conditions |
| `request` | `detail_types` / `pattern` / `regex` | Request subtype whitelist + text conditions |
| `meta` | `detail_types` | Meta-event subtype whitelist (connect / heartbeat etc.) |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | Command implementation parameters (user priority) |
| `acl` (command exclusive) | `allow` / `deny` | Command user whitelist/blacklist (by command name glob) |

```toml
# message: Overwrite text trigger conditions (AND with code-level conditions)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice: Only respond to specific notification subtypes
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command: Overwrite implementation parameters (user priority—can tighten or loosen developer defaults)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl: Command user whitelist/blacklist (across commands glob)
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]

# ACL fallback (false = strict mode: no ACL means reject)
acl_default_allow = true
```

Runtime API ( `from ErisPulse.Core.Event import overrides` or `sdk.Event.overrides` ,
**type sub-namespace**—each type has a symmetric `set` / `get` / `delete` trio):

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # message text condition
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # command parameter
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # command user blacklist

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # Restore developer defaults
```

- Overwrite conditions and handler code-level conditions **both take effect** (AND semantics); `command` parameters and developer declarations **deep merge** (overwrite takes precedence)
- `detail_types`: Events without `detail_type` are allowed (no accidental killing of unknown events)
- `pattern` / `regex`: Events without text (connect / heartbeat, etc.) are not constrained, directly allowed
- `command` overwrite key `master` synchronously maps to storage key `must_master`; disabling commands uniformly goes through `acl` deny
- **Key name mapping explanation**: `overrides.command.set("My", "restart", master=True)`'s parameter name
  `master` is only a configuration alias, the actual storage key and `get()` returned key name are unified as **`must_master`**
  (`get()` returns `{"must_master": true}`) — runtime judgment reads the storage key, do not read by
  `master` key name
- Configuration changes take effect immediately (hot update), format validation warnings (unknown parameters / bad entries are ignored)

## Link Control: Claiming and Blocking

> [!NOTE]
> `event.done()` / `event.mark_processed()`'s `claim=` / `stop=` parameters this feature requires ErisPulse **2.7.1+**.

ErisPulse decouples the two orthogonal semantics of "claiming" and "blocking," unifying control through `event.done()`, facilitating the addition of logging, auditing, and permission observation layers around command processing.

**Precise definitions of the two concepts:**

- **Claiming (claim)**: Mark the event as processed by this handler (write to `_processed`). The command dispatcher, upon seeing a claimed event, will **skip it**—preventing the same message from being processed multiple times by multiple command handlers. Typical scenario: after a command matches, claim it, preventing the command dispatcher from intervening again.
- **Blocking (stop)**: Prevent the event from propagating to **lower-priority** handlers (write to `_propagation_stopped`). Lower-priority handlers will no longer see the event. Typical scenario: a high-priority handler has fully processed the event and does not want lower-priority handlers to execute.

| `event.done(...)` | Claim | Block | Scenario |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | Standard practice for command / handler completion |
| `event.done(stop=False)` | ✔ | ✘ | Only claim: lower-priority observers (logging / statistics) still see |
| `event.done(claim=False)` | ✘ | ✔ | Only block (e.g., firewall / throttling), but do not do command deduplication |

`event.done(claim=, stop=)` is an alias for `event.mark_processed(claim=, stop=)`; the parameters and behavior are completely equivalent.

```python
@command("help")
async def help_cmd(event):
    event.done()            # Claim + block (standard practice for command completion)

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # Only claim: low-priority still executes (logging / statistics)

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # Only block: low-priority does not execute, but no deduplication
```

### Command and Reply's block Configuration

**Command matches claim immediately**: Once a message matches a registered command name (including subcommands/aliases), regardless of subsequent scope or permission checks, it will be claimed and default to blocking propagation—commands denied by permission will not leak to lower-priority message handlers (eliminating "double response" where the command is denied and then `on_message` responds again).

You can configure to allow blocking, so that low-priority observers (logging / audit / permission) can still see these messages:

```toml
[ErisPulse.event.command]
block = false   # Command messages continue to flow to lower-priority handlers (claim is unaffected, no repeated consumption)

[ErisPulse.event.wait_reply]
block = false   # Messages consumed by wait_reply continue to flow to lower-priority handlers
```

> Note: `block` only controls **blocking** (stop), not **claiming** (claim)—matched commands will never be consumed by message handlers again; unmatched messages flow to message handlers as usual.

## Notice Event Handling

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
    
    await event.reply(f"Received invitation from {user_id} to group {group_id}")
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
    sdk.logger.debug(f"{platform} heartbeat check")
```

### Bot Status Query

After the adapter sends a meta event, the framework automatically tracks the Bot status, and you can query at any time:

```python
from ErisPulse import sdk

# Check if a Bot is online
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

# @ a single user
await event.reply("Hello", at_users=["user123"])

# @ multiple users
await event.reply("Hello", at_users=["user1", "user2", "user3"])

# Reply to a message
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
> **Commands remain available during waiting** (2.8.3+): Messages starting with a command prefix and matching a registered command (e.g., `/cancel`) will **execute the command** rather than serve as reply content, and the waiting continues suspended—users can cancel/switch at any time, and after command execution, they can continue replying. For the old behavior of "waiting swallowing all text": configure `ErisPulse.event.wait_reply.cmdpass = true`, or use `wait_reply(cmdpass=True)` once.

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
        
        if text in ["yes", "y"]:
            await event.reply("Operation confirmed!")
        else:
            await event.reply("Operation canceled.")
    
    await event.reply("Confirm executing this operation? (yes/no)")
    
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

### Choice Menu (choose)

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
        await event.reply("Timed out, no selection.")
```

**Merge mode**: `merge_prompt=True` combines options into the prompt message, sending them in a single message using the specified `method`:

```python
# Send merged prompt + options using Markdown
choice = await event.choose(
    "## Please select a color\n{options}\nPlease reply with the number",
    ["red", "green", "blue"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` placeholder controls the insertion position of options; if not written, it appends to the end of the prompt.
> You can customize the placeholder with the `placeholder` parameter (e.g., `placeholder="[choices]"`).
> `options_format="auto"` (default) automatically chooses the style based on method: unordered list for Markdown, ordered list for Html, plain text list for others.
> Text-based methods (Text/Markdown/Html, etc.) default to merging options to the end; non-text methods (Image, etc.) default to splitting into two messages.

### Form Collection (collect)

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
        await event.reply("Registration timed out or invalid input")
```

### Waiting for Any Event (wait_for)

Wait for an event that meets certain conditions, not limited to the same user:

```python
@command("wait_member", help="Wait for new member")
async def wait_member_handler(event):
    await event.reply("Waiting for new group member...")
    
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
@command("survey", help="Questionnaire survey")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("Welcome to the questionnaire survey!")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("Conversation timeout, goodbye!")
            break
        
        text = reply.get_text()
        
        if text == "exit":
            await conv.say("Goodbye!")
            break
        
        await conv.say(f"You said: {text}, continue typing or reply 'exit' to end")
```

### Built-in Confirmation Words

ErisPulse has built-in confirmation word sets:

- **Confirmation words** (`CONFIRM_YES_WORDS`): yes, y, confirm, okay, ok, true, right, mhm, alright, agree, no problem, ...
- **Negation words** (`CONFIRM_NO_WORDS`): no, n, cancel, not, don't, no way, cancel, false, wrong, refuse, cannot, ...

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

### Platform Extension Methods

In addition to built-in methods, each platform adapter also registers platform-specific methods, making it easy for you to access platform-specific data.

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

> Platform-specific methods for each platform can be found in the corresponding [Platform Documentation](../platform-guide/).

## Direct Access to Event Attachments

You don't need to manually traverse message segments, distinguish file_id and URL, or bridge downloads for images, voice, video, or files sent by users. The event object provides three methods:

| Interface | Returns | Parsing and I/O |
|------|------|------------|
| `event.files` | List of raw media segment references | Zero parsing, zero I/O |
| `await event.get_files(type="data")` | List of all attachment items | First parse and store as `ep:` resource, then reuse event instance cache |
| `await event.get_file(type="data")` | First attachment item; returns `None` if no media segments | Shares cache with `get_files` |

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

    first = await event.get_file()               # First attachment (returns None if no attachments)
    paths = await event.get_files(type="path")   # All attachments stored as local paths
    urls = await event.get_files(type="url")     # All attachments' platform source URLs
```

The framework collects media segments `image` / `audio` / `video` / `file` at the message level, parses and stores each segment in the framework file backend (content-addressed, `sdk.file`):

| Segment source | Parsing method |
|--------|---------|
| `data.file_id` is `ep:` prefix | Parse through framework file backend (`sdk.file`), cross-adapter usable |
| `data.file_id` is platform id | This event adapter's `adapter.Api.get_file`; if failed, fall back to the http(s) source URL in the segment (`data.url` / `data.file`), still failed (if no segment URL) this item marks `error` |
| `data.file` is bytes | Directly store |
| `data.file` is local path | Read and store |
| `data.file` is URL | Download and store through framework HTTP client |

Each attachment item always contains `segment_type` / `name` / `file_id` (always `ep:` standard id) / `source_file_id` (original platform id, empty if none) / `sha256` / `size`, and attaches payload according to `type`:

| type | Attached payload | Description |
|------|---------|------|
| `data` (default) | `data` (bytes) | Attachment byte content |
| `path` | `path` | Local path in framework file backend |
| `url` | `url` | Platform source URL; if the segment has no platform source URL, mark with `error` |
| `ref` | None | Only id / metadata / `size` / `sha256`, no payload |

Failed parsing items are marked with `error` (str), **do not crash the entire batch**; if the event has no media segments, `get_files()` returns an empty list, `get_file()` returns `None`. The parsing results of the same event instance are cached and reused, repeated calls do not repeat downloads.

`inbound_pin = true` means "pre-fetch on arrival": if there is a running event loop at the time of event construction, parse all media segments in the background and store them in the framework file backend; `get_files` / `get_file` prioritize waiting for this pre-fetch task (share results, no repeated downloads), pre-fetch failed segments retry once on first consumption. Default is off, off means parse on demand when consuming.

```toml
[ErisPulse.file]
inbound_pin = true   # Inbound media arrival pre-fetch: parse and store in framework file backend during event construction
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
    """Conditional handling - judged within the handler"""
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
- **To send more complex messages**: [Platform Features Guide](../platform-guide/README.md) thoroughly explains SendDSL chain sending, sending rules, and batch building; [Common Task Examples](common-tasks.md) has ready-made code for retry / timeout / batch
- **After writing features, to configure and deploy**: Go to [User Guide](../user-guide/), configuration files and CLI management are there