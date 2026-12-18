# Event Wrapper Class in Detail

> [!NOTE]
> **L1 Core Must-Read** — one of the five core documents in the "Reading Path" on the homepage, essential for module development.

The `event` parameter in handlers can directly call `.get_text()` / `.reply()` / `.wait_reply()` thanks to the Event wrapper class. This document is its complete method reference — consult it as needed when writing event handlers; method signatures and behaviors here are authoritative.

## Adding Type Annotations for the event Parameter

The `event` parameter of an event handler is an **Event wrapper class** (a dict subclass). It is **strongly recommended** to annotate it with the `Event` type (it still runs without the annotation at runtime; the annotation serves IDE autocompletion and static checks):

```python
from ErisPulse.Core.Event import Event

@message.on_private_message()
async def handler(event: Event):
    text = event.get_text()   # IDE autocompletes all convenience methods
    await event.reply(text)   # typos can be caught by static checks
```

Without the annotation, the IDE cannot recognize the methods on Event (`get_text()` / `reply()` / `wait_reply()` / platform extension methods are all not suggested), and you have to spell them from memory.

> **Note the distinction**: the `event` in event handler callbacks is an **Event wrapper class** (annotated as `Event`); the `event` in module lifecycle methods `on_load` / `on_unload` is a plain **dict** (annotated as `dict`). Do not confuse the two.

## Core Features

- **Fully dict-compatible**: Event inherits from dict
- **Convenience methods**: provides a large number of convenience methods
- **Dot access**: supports accessing event fields with dot notation
- **Backward compatible**: all methods are optional

## Core Field Methods

```python
from ErisPulse.Core.Event import command, Event

@command("info")
async def info_command(event: Event):
    event_id = event.get_id()
    platform = event.get_platform()
    time = event.get_time()
    print(f"ID: {event_id}, Platform: {platform}, Time: {time}")
```

## Message Event Methods

```python
from ErisPulse.Core.Event import message, Event

@message.on_private_message()
async def private_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"Hello, {nickname}!")
```

## Message Type Checks

```python
from ErisPulse.Core.Event import message, Event

@message.on_group_message()
async def group_handler(event: Event):
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    await event.reply(f"Type: {'Private chat' if is_private else 'Group chat'}")
```

## Reply Features

```python
from ErisPulse.Core.Event import command, Event

@command("ask")
async def ask_command(event: Event):
    await event.reply("Please enter your name:")
    reply = await event.wait_reply(timeout=30)
    if reply:
        name = reply.get_text()
        await event.reply(f"Hello, {name}!")

@command("price")
async def price_command(event: Event):
    await event.reply("Please enter an amount (e.g., 5 yuan):")
    # The reply must match the regex, otherwise keep waiting until timeout
    reply = await event.wait_reply(timeout=30, regex=r"\d+\s*yuan")
    if reply:
        await event.reply(f"Amount received: {reply.get_text()}")
```

#### Beyond reply: send_chain

For scenarios `reply()` cannot cover — platform-specific modifier methods (such as Expire/Board types), multiple consecutive modifiers,
or action-type sends without a content parameter — use `event.send_chain` to obtain a send chain with the target and sending account already set,
then freely append modifiers and send:

```python
await event.send_chain.At(event.user_id).Text("content")     # chained modifiers + send
```

For the list of modifier methods, see [Send Method Specification](../../standards/send-method-spec.md).

## Advanced Interactive Sessions

> [!NOTE]
> Features in this section require ErisPulse **2.8.0+**.

```python
# Session timed reminder: remind after 5 minutes without a reply; auto-cancels once the user replies
reminder = event.remind(300, "Still there? Reply 'quit' if you don't want to chat")
reminder.cancel()  # can also be cancelled manually

# Timeout escalation: guaranteed delivery when time is up (not cancelled by replies), e.g. notify the master when a ticket stays unhandled for too long
event.escalate(1800, lambda e: notify_master("Ticket timed out"))

# Multi-path waiting: wait for "agree" and "decline" simultaneously; first come, first served
which, reply = await event.select(
    event.expect(pattern="agree*", user="10001"),
    event.expect(pattern="decline*", user="10002"),
    timeout=60,
)
if which is None:
    await event.reply("Approval not received before timeout")

# Session-level waiting: replies from anyone in the same group can match (group collaboration)
reply = await event.wait_reply(session=True, prompt="Could any expert here help answer?")

# Session inbox: the most recent 20 messages of the current session (including the bot; foundation for AI context / repeat prevention)
messages = await event.history(20)

# Message transaction: automatically recalls messages already sent within the transaction when an exception occurs
async with event.message_tx():
    await event.reply("Processing, please wait...")
    result = await do_something()
    await event.reply(f"Done: {result}")
```

## Command Information Retrieval

```python
from ErisPulse.Core.Event import command, Event

@command("cmdinfo")
async def cmdinfo_command(event: Event):
    cmd_name = event.get_command_name()
    cmd_args = event.get_command_args()
    await event.reply(f"Command: {cmd_name}, Args: {cmd_args}")
```

## Notice Event Methods

```python
from ErisPulse.Core.Event import notice, Event

@notice.on_friend_add()
async def friend_add_handler(event: Event):
    await event.reply("Thanks for adding me as a friend!")
```

## Method Quick Reference

### Core Methods

#### Event Basic Information
- `get_id()` - Get event ID
- `get_time()` - Get event timestamp (Unix seconds)
- `get_type()` - Get event type (message/notice/request/meta)
- `get_detail_type()` - Get event detail type (private/group/friend etc.)
- `get_platform()` - Get platform name

#### Bot Information
- `get_self_platform()` - Get bot platform name
- `get_self_user_id()` - Get bot user ID
- `get_self_bot_id()` - Get inbound Bot identifier (scope / identity / record perspective: `self.user_id` preferred, fallback to `self.account_id` if missing)
- `get_self_account_id()` - Get bot account ID (outbound routing perspective: `self.account_id` preferred, `get_file` / `Using` etc. outbound calls bind account based on this)
- `get_self_info()` - Get complete bot information dictionary

#### Session Identifiers
- `get_target_id()` - Get unified target ID (returns `group_id` for group chats, `channel_id` for channels, `user_id` for private chats, in order group → channel → guild → thread → user)
- `get_session_id()` - Get unique session identifier, format: `{platform}:{detail_type}:{target_id}`

### Message Event Methods

#### Message Content
- `get_message()` - Get message segment array (OneBot12 format)
- `get_alt_message()` - Get alternative message text
- `get_text()` - Get plain text content (`get_alt_message()` alias)
- `get_message_text()` - Get plain text content (`get_alt_message()` alias)

#### Sender Information
- `get_user_id()` - Get sender user ID
- `get_user_nickname()` - Get sender nickname
- `get_sender()` - Get sender complete information dictionary

#### Group/Channel Information
- `get_group_id()` - Get group ID (group chat messages)
- `get_channel_id()` - Get channel ID (channel messages)
- `get_guild_id()` - Get server ID (server messages)
- `get_thread_id()` - Get topic/subchannel ID (topic messages)

#### @Message Related
- `has_mention()` - Whether message contains @bot
- `get_mentions()` - Get list of all mentioned user IDs

### Message Type Detection

#### Basic Detection
- `is_message()` - Whether event is a message event
- `is_private_message()` - Whether event is a private message
- `is_group_message()` - Whether event is a group message
- `is_at_message()` - Whether event is an @message (`has_mention()` alias)

### Notice Event Methods

#### Notice Operator
- `get_operator_id()` - Get operator ID
- `get_operator_nickname()` - Get operator nickname

#### Notice Type Detection
- `is_notice()` - Whether event is a notice event
- `is_group_member_increase()` - Group member increase event
- `is_group_member_decrease()` - Group member decrease event
- `is_friend_add()` - Friend add event (matches `detail_type == "friend_increase"`)
- `is_friend_delete()` - Friend delete event (matches `detail_type == "friend_decrease"`)

### Request Event Methods

#### Request Information
- `get_comment()` - Get request comment

#### Request Type Detection
- `is_request()` - Whether event is a request event
- `is_friend_request()` - Whether event is a friend request
- `is_group_request()` - Whether event is a group request

#### Request Approval (approve / reject)

Register request handlers and make decisions on requests:

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend(event):
    request_id = event.get_request_id()   # Request identifier (throws ValueError if missing in approve/reject)
    if event.get_comment() == "secret":
        result = await event.approve()    # Approve (can include comment: approve(comment="welcome"))
    else:
        result = await event.reject()     # Reject
    if result.get("status") != "ok":
        # Standard response format, failure message explains reason (e.g. 34001 request expired)
        pass

@request.on_group_request()               # Group application / invitation
async def handle_group(event):
    await event.approve()
```

> Approval actions are executed via adapter `Request` DSL; return values, error codes and adapter implementation requirements are described in
> [Request Operation Specification](../../standards/request-action-spec.md). The generic registerer
> `request.on_request()` (not type-specific) is also available.

#### Chain Control (done / is_processed / is_stopped)

- `done(claim=True)` - Claim (default) or just block subsequent lower-priority handlers
- `is_processed()` - Whether current event has been claimed
- `is_stopped()` - Whether current event processing chain has been blocked

The full semantics of claiming and blocking (priority interaction, command claiming) are described in
[Event Handling Introduction · Chain Control: Claiming and Blocking](../../getting-started/event-handling.md#链路控制认领与阻断).

### Reply Functionality

#### Basic Reply
- `reply(content, method="Text", at_sender=False, quote=False, at_users=None, reply_to=None, at_all=False, via=None, **kwargs)` - General reply method
  - `content`: Content to send (text, URL, etc.)
  - `method`: Sending method, default "Text", can be "Image"/"Voice"/"Video"/"File", etc.
  - `at_sender`: Whether to @ sender (automatically extract user_id)
  - `quote`: Whether to quote reply to current message (automatically extract message_id)
  - `at_users`: List of users to @, e.g. `["user1", "user2"]`
  - `reply_to`: Manually specify the message ID to reply to
  - `at_all`: Whether to @ all members
  - `**kwargs`: Additional parameters (e.g. user_id for Mention method)

- `reply_ob12(message)` - Reply using OneBot12 message segments
  - `message`: OneBot12 message segment list or dictionary, can be built with MessageBuilder

#### Platform Capability Query
- `supports(method)` - Check if current platform supports a sending method (e.g. `"Image"`, `"Voice"`), returns `bool`
- `available_methods()` - List all available sending methods on current platform, returns list of method names

#### Forward Functionality

> **Note**: Forwarding functionality requires implementation through the adapter's Send DSL; the Event wrapper class itself does not provide direct forwarding methods.

```python
# Forward message to group
adapter = sdk.adapter.get(event.get_platform())
target_id = event.get_group_id()  # Or specify other group ID
await adapter.Send.To("group", target_id).Text(event.get_text())
```

> **Multi-account deployment**: Event processing chains do **not** require explicit account specification for sending — the framework injects the account identifier that triggered the event into the call context at the event dispatch entry point. `Send` / `Api` / `Request` chains automatically bind to the account that triggered the event if no explicit `Using()` is specified (explicit `Using()` always takes precedence; default account is used in scenarios like timers without event context). Thus, the above forwarding will be sent from the account that received the event, without additional code.

#### Cross-account Duplicate Handling

When multiple accounts are in the same group, the same physical message may be received by each account. The framework handles this via `ErisPulse.framework.cross_account_policy` (default `off` no association):

- `mark`: Subsequent copies are distributed normally, but the event top level injects a `multi_receipt` field (`{"event_id": first claimed event id, "self_id": first claimed account}`) — modules read this field to decide whether to skip responses
- `drop`: Copies are discarded directly at the distribution entry point, modules are unaware
- **@mention privilege**: Copies where the mention target matches the account identity (`self.user_id` / `self.account_id`) are not subject to association (no `multi_receipt` injection, not `drop`) — modules of the account being mentioned (`on_at_message` driven) always receive their own event
- **Session account binding**: `ErisPulse.framework.session_accounts` can precisely bind a session to a single owning account (bound sessions only distribute to the owning account, other account copies are discarded; independent of policy, @mention privilege is preserved)

> Configuration format, prefix key notation, and three-tier deduplication division are detailed in [Adapter Core Concepts](../adapters/core-concepts.md) and [Configuration File Guide](../../user-guide/configuration.md).

### Wait Reply Functionality

- `wait_reply(prompt=None, timeout=60.0, callback=None, validator=None, method="Text", pattern=None, regex=None)` - Wait for user reply
  - `prompt`: Prompt message, if provided will be sent to the user
  - `timeout`: Timeout period (seconds), default 60 seconds
  - `callback`: Callback function, executed when reply is received
  - `validator`: Validation function, used to validate if reply is valid
  - `method`: Sending method for prompt, default "Text"
  - `pattern`: Glob wildcard (`*` / `?` / `[seq]`), reply text must match, otherwise continue waiting
  - `regex`: Regular expression, reply text must match (choose one of `pattern` or `regex`), otherwise continue waiting
  - Returns the Event object of the user reply, returns `None` if timeout

#### Interaction Methods

- `confirm(prompt=None, timeout=60.0, yes_words=None, no_words=None, method="Text", hint=False)` - Confirmation dialog
  - Returns `True` (confirm) / `False` (deny) / `None` (timeout)
  - Built-in Chinese and English confirmation words are automatically recognized, custom word sets can be provided
  - `method`: Sending method, default "Text"; supports "Image"/"Markdown" and other non-text methods for sending prompts
  - `hint`: Whether to automatically append confirmation word prompts at the end of the prompt (e.g. "（是/否）"), default False

- `choose(prompt, options, timeout=60.0, method="Text", options_format="auto", merge_prompt=False, placeholder="{options}")` - Selection menu
  - `options`: List of option texts
  - Returns option index (0-based), returns `None` if timeout
  - `method`: Sending method, default "Text"; text-based methods (Text/Markdown/md/Html/h5) automatically merge options to the end
  - `options_format`: Option format (default: "auto", automatically select built-in style based on method)
    - `"auto"`: Markdown→unordered list (`- 1.option`), Html→ordered list (`<ol>`), others→plain text list
    - `"list"`: One per line, e.g. ``1. Option A\n2. Option B``
    - `"inline"`: Display in a single line, e.g. ``1.A | 2.B``
    - `"md"`: Markdown unordered list
    - `"html"`: Html ordered list
    - `callable`: Custom function, receives ``list[str]`` and returns ``str``
  - `merge_prompt`: Whether to forcibly merge into a single message, default False
    - `False` (default): Text-based methods automatically merge; non-text methods first send prompt then send Text options
    - `True`: Regardless of method, always merge into a single message, sent using the specified method
  - `placeholder`: Option insertion placeholder, default `{options}`; the position of this marker in the prompt is replaced with the option text, set to empty string to always append to the end

- `collect(fields, timeout_per_field=60.0)` - Form collection
  - `fields`: Field list, each item contains `key`, `prompt`, optional `validator`, optional `method`
  - Returns `{key: value}` dictionary, returns `None` if any field times out
  - Each field supports `method` key to specify sending method, e.g. collecting images with `{"key": "avatar", "prompt": "Please send avatar", "method": "Image"}`
  - Each field can have an optional `options` key (list), when provided, this field becomes a multiple choice (automatically uses choose logic)
  - Each field can have optional `options_format`, `merge_prompt`, `placeholder` keys to control option format, message merging behavior, and placeholder

- `wait_for(event_type="message", condition=None, timeout=60.0)` - Wait for any event
  - `condition`: Filtering function, returns `True` when matched
  - Returns matching Event object, returns `None` if timeout

- `conversation(timeout=60.0)` - Create multi-turn conversation context
  - Returns `Conversation` object, supports `say()`/`wait()`/`confirm()`/`choose()`/`collect()`/`stop()`
  - `is_active` property indicates whether conversation is active

#### Interaction Method Examples

**confirm() - Confirmation dialog:**

```python
from ErisPulse.Core.Event import Event
@command("delete", help="Delete data")
async def delete_handler(event: Event):
    if await event.confirm("Are you sure to delete all data?"):
        sdk.storage.delete("all_data")
        await event.reply("Data has been deleted")
    else:
        await event.reply("Cancelled")
```

**confirm() - With prompt words:**

```python
# hint=True appends "（是/否）" at the end of the prompt
if await event.confirm("Continue?", hint=True):
    await event.reply("Continued")
# User sees: Continue?（是/否）
```

**choose() - Selection menu:**

```python
from ErisPulse.Core.Event import Event
@command("color", help="Choose color")
async def color_handler(event: Event):
    choice = await event.choose("Please choose color:", ["Red", "Green", "Blue"])
    if choice is not None:
        colors = ["Red", "Green", "Blue"]
        await event.reply(f"You chose: {colors[choice]}")
```

**choose() - Option formatting and message merging:**

```python
# inline format: options displayed in a single line
choice = await event.choose("Please choose:", ["A", "B", "C"], options_format="inline")
# Output: 1.A | 2.B | 3.C

# Custom format
choice = await event.choose("Please choose:", ["Cat", "Dog"],
    options_format=lambda opts: " / ".join(opts))
# Output: Cat / Dog

# options_format="auto" (default): automatically select built-in style based on method
# Markdown → unordered list
choice = await event.choose(
    "## Please choose", ["Cat", "Dog"],
    method="Markdown",  # auto recognizes as md list
)
# Output:
# ## Please choose
# - 1. Cat
# - 2. Dog

# Html → ordered list
choice = await event.choose(
    "<h2>Please choose</h2>", ["Cat", "Dog"],
    method="Html", merge_prompt=True,  # auto recognizes as html list
)
# Output:
# <h2>Please choose</h2>
# <ol><li>1. Cat</li><li>2. Dog</li></ol>

# Merge mode + placeholder
choice = await event.choose(
    "## Please choose\n{options}\nPlease reply with number",
    ["Cat", "Dog"],
    method="Markdown", merge_prompt=True,
)

# Custom placeholder
choice = await event.choose(
    "Choose: [choices]",
    ["Cat", "Dog"],
    placeholder="[choices]",
)
```

**collect() - Form collection:**

```python
from ErisPulse.Core.Event import Event
@command("register", help="Register")
async def register_handler(event: Event):
    data = await event.collect([
        {"key": "name", "prompt": "Please enter name:"},
        {"key": "age", "prompt": "Please enter age:",
         "validator": lambda e: e.get_text().isdigit()},
    ])
    if data:
        await event.reply(f"Registration successful! {data['name']}, {data['age']} years old")
```

**Non-Text method reply:**

```python
await event.reply("http://example.com/img.jpg", method="Image")
await event.reply("http://example.com/audio.mp3", method="Voice")

from ErisPulse.Core.Event import MessageBuilder
segments = MessageBuilder.text("Look at this image:").image("http://example.com/img.jpg").build()
await event.reply_ob12(segments)
```

> Full Conversation multi-turn dialog usage is detailed in [Conversation Multi-turn Dialog](../../advanced/conversation.md).

### Command Information

#### Command Basics
- `get_command_name()` - Get command name
- `get_command_args()` - Get command argument list
- `get_command_raw()` - Get raw command text
- `get_command_info()` - Get complete command information dictionary
- `is_command()` - Whether event is a command

### Raw Data

- `get_raw()` - Get raw platform event data
- `get_raw_type()` - Get raw platform event type

### Platform Extension Methods

Adapters can register platform-specific methods for Event wrapper classes. Methods are only available on Event instances of the corresponding platform, and raise `AttributeError` if accessed on other platforms.

Platform methods take precedence over built-in methods via `Event.__getattribute__`, so they can override built-in interaction methods like `confirm`, `choose`, `collect`, `wait_reply`, providing platform-specific implementations (e.g., buttons, cards). Built-in implementations are exported as `_builtin_*` functions for overriding.

```python
# Email event - only email methods
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ Returns "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram event - only Telegram methods
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ Returns "private"
event.get_subject()      # ❌ AttributeError

# Built-in methods always available
event.get_text()         # ✅ Any platform
event.reply("hi")        # ✅ Any platform
```

### Query Registered Methods

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("email")
# ["get_subject", "get_from", ...]
```

### `hasattr` and `dir` Support

```python
hasattr(event, "get_subject")   # Returns True only if platform="email"
"get_subject" in dir(event)     # Same as above
```

### Cross-platform Extension (Wildcard)

`register_event_method` and `register_event_mixin` support passing `"*"` as platform name, registering methods available on **all** platform Event instances. Suitable for cross-platform reusable features like AI chat, context management.

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    # self is Event instance, can access event data and built-in methods
    await self.reply(f"AI: {prompt}")
```

After registration, any platform event handler can call `event.ai_chat(...)`.

Method resolution priority (from high to low): platform-specific methods → wildcard methods → built-in methods → dict key access.

> Adapter developers register extension methods as described in [Event System API - Cross-platform Extension (Wildcard)](../../api-reference/event-system.md#跨平台扩展通配符).

## Related Documents

### Continue the Module Development Path

- [Module Development Basics](getting-started.md) - Create your first module
- [Module Best Practices](best-practices.md) - Develop high-quality modules

### Dive Deeper into Interaction Capabilities

- [Conversation Multi-Turn Dialogs](../../advanced/conversation.md) - A complete session engine built on top of `wait_reply` (collection, validation, branching)