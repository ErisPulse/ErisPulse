# Event System API

> [!TIP]
> **When to read this**: Consult this document when you need to register commands, listen to message/notice/request events, or use event interaction methods such as `event.reply()` / `wait_reply()` / `confirm()`. Skip if not needed.

This document provides a detailed introduction to the ErisPulse event system API.

The event system categorizes platform events into five types, distributing them to respective processors:

```mermaid
flowchart LR
    A["Platform Event<br/>（OneBot12 Standard）"] --> B{"Event Type"}
    B --> C["command<br/>Command Processor"]
    B --> D["message<br/>Message Processor"]
    B --> E["notice<br/>Notice Processor"]
    B --> F["request<br/>Request Processor"]
    B --> G["meta<br/>Meta Event Processor"]
    C & D & E & F & G --> H["Event Wrapper Class<br/>reply / get_text / done etc."]
```

## Command Module

### Registering Commands

```python
from ErisPulse.Core.Event import command

# Basic command
@command("hello", help="Send greeting")
async def hello_handler(event):
    await event.reply("Hello!")

# Command with aliases
@command(["help", "h"], aliases=["help"], help="Show help")
async def help_handler(event):
    pass

# Command with permission
def is_admin(event):
    return event.get("user_id") in admin_ids

@command("admin", permission=is_admin, help="Admin command")
async def admin_handler(event):
    pass

# Hidden command
@command("secret", hidden=True, help="Secret command")
async def secret_handler(event):
    pass

# Command group
@command("admin.reload", group="admin", help="Reload module")
async def reload_handler(event):
    pass

# Subcommands (multi-token command names separated by spaces)
# Matching uses longest prefix: /admin add x matches admin add (args is ["x"]);
# Subcommands without explicit permission inherit the nearest ancestor command's permission
@command("admin add", help="Add admin")
async def admin_add_handler(event):
    pass
```

**Naming Conflict Rules**: Command names take precedence over aliases. When registering an alias that conflicts with an existing command, the alias does not take effect and a warning is issued; when registering a command that conflicts with an existing alias, the command name takes precedence and the dead alias is automatically removed—both types of conflicts result in WARNING logs and do not silently hijack.

### Command Information

All command query APIs support optional **session context**: pass `event=` (Event or dict) or explicitly `platform=` / `bot_id=` / `session_id=` (explicit parameters take precedence when overlapped with event), i.e., filter commands by module scope based on the current session (see advanced/scope.md); all are optional keyword arguments, and behavior remains unchanged if not provided.

```python
# Get command help
help_text = command.help()

# Session-aware help: list only commands available in the current session
help_text = command.help(event=event)

# Get specific command (returns merged effective parameters; returns None if session is unavailable)
cmd_info = command.get_command("admin")
cmd_info = command.get_command("admin", event=event)

# Get all commands (filters unavailable module commands in session-aware mode)
all_commands = command.get_commands()
all_commands = command.get_commands(event=event)

# Get all commands in a group (supports session-aware filtering)
admin_commands = command.get_group_commands("admin")
admin_commands = command.get_group_commands("admin", event=event)

# Get all visible commands
visible_commands = command.get_visible_commands()

# Session-aware visible commands (either event or explicit keywords suffice)
visible_commands = command.get_visible_commands(event=event)
visible_commands = command.get_visible_commands(
    platform=event.get("platform"),
    bot_id=event.get_self_bot_id(),
    session_id=event.get_session_id(),
)
```

### Waiting for Reply

```python
# Wait for user reply
@command("ask", help="Ask user information")
async def ask_command(event):
    reply = await command.wait_reply(
        event,
        prompt="Please enter your name:",  # Already sent above
        timeout=30.0
    )
    
    if reply:
        name = reply.get_text()
        await event.reply(f"Hello, {name}!")

# Wait for reply with validation
def validate_age(event_data):
    try:
        age = int(event_data.get_text())
        return 0 <= age <= 150
    except ValueError:
        return False

@command("age", help="Ask user age")
async def age_command(event):
    await event.reply("Please enter your age:")
    
    reply = await command.wait_reply(
        event,
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"Your age is {age} years old")

# Wait for reply with callback
async def handle_confirmation(reply_event):
    text = reply_event.get_text().lower()
    if text in ["yes", "是", "y"]:
        await event.reply("Operation confirmed!")
    else:
        await event.reply("Operation canceled.")

@command("confirm", help="Confirm operation")
async def confirm_command(event):
    await command.wait_reply(
        event,
        prompt="Please enter 'yes' or 'no':",
        callback=handle_confirmation
    )
```

## Message Module

### Message Events

```python
from ErisPulse.Core.Event import message

# Listen to all messages
@message.on_message()
async def message_handler(event):
    sdk.logger.info(f"Received message: {event.get_text()}")

# Listen to private messages
@message.on_private_message()
async def private_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"Private message from: {user_id}")

# Listen to group messages
@message.on_group_message()
async def group_handler(event):
    group_id = event.get_group_id()
    sdk.logger.info(f"Group message from: {group_id}")

# Listen to @ messages
@message.on_at_message()
async def at_handler(event):
    mentions = event.get_mentions()
    sdk.logger.info(f"Users mentioned: {mentions}")
```

### Conditional Listening

```python
# Use priority to control execution order
@message.on_message(priority=10)  # Higher value means higher priority
async def high_priority_handler(event):
    pass

# Implement conditional filtering inside the handler
@message.on_message()
async def filtered_handler(event):
    if "keyword" not in event.get_text():
        return
    # Process messages containing the keyword
    pass
```

## Notice Module

### Notice Events

```python
from ErisPulse.Core.Event import notice

# Friend added
@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    await event.reply("Welcome to add me as a friend!")

# Friend removed
@notice.on_friend_remove()
async def friend_remove_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"Friend removed: {user_id}")

# Group member increased
@notice.on_group_increase()
async def member_increase_handler(event):
    user_id = event.get_user_id()
    await event.reply(f"Welcome new member!")

# Group member decreased
@notice.on_group_decrease()
async def member_decrease_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"Group member left: {user_id}")
```

## Request Module

### Request Events

```python
from ErisPulse.Core.Event import request

# Friend request
@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    sdk.logger.info(f"Friend request: {user_id}, comment: {comment}")

# Group invite request
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"Group invite: {group_id}, from: {user_id}")
```

## Meta Module

### Meta Events

```python
from ErisPulse.Core.Event import meta

# Connection event
@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"Platform {platform} connected successfully")

# Disconnection event
@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"Platform {platform} disconnected")

# Heartbeat event
@meta.on_heartbeat()
async def heartbeat_handler(event):
    sdk.logger.debug("Received heartbeat")
```

### Bot Status Query

After the adapter sends a meta event, the framework automatically tracks the Bot status. For query APIs and lifecycle event listening, refer to [Adapter System API - Bot Status Management](adapter-system.md#bot-status-management).

## Event Wrapper Class

Event modules' event handlers receive an Event wrapper class instance, which inherits from dict and provides convenient methods. For a complete list of methods, parameter signatures, and behaviors, refer to [Event Wrapper Class Details](../developer-guide/modules/event-wrapper.md); this section provides a quick overview.

### Quick Overview

- **Event Basic Information**: `get_id()` / `get_time()` / `get_type()` / `get_detail_type()` / `get_platform()`
- **Bot Information**: `get_self_platform()` / `get_self_user_id()` / `get_self_bot_id()` / `get_self_account_id()` / `get_self_info()`
- **Session Identifiers**: `get_target_id()` (Unified target ID, prioritizing `group_id` → `channel_id` → `guild_id` → `thread_id` → `user_id` for the first non-empty value); `get_session_id()` (Format: `{platform}:{detail_type}:{target_id}`, e.g., `"telegram:private:12345"`)
- **Message Content and Sender**: `get_message()` / `get_alt_message()` / `get_text()` / `get_user_id()` / `get_sender()` / `get_group_id()` etc.
- **Message Type Detection**: `is_message()` / `is_private_message()` / `is_group_message()` / `is_at_message()` / `has_mention()` / `get_mentions()`
- **Replying**: `reply(content, method=..., at_sender=..., quote=..., at_users=..., reply_to=..., at_all=..., via=...)` / `reply_ob12()`; platform capability query `supports()` / `available_methods()`; free-form sending chain `send_chain()` see [SendDSL Details](../developer-guide/adapters/send-dsl.md#method-2-eventsend_chain)
- **Command Information**: `get_command_name()` / `get_command_args()` / `is_command()` etc.
- **Interactive Sessions**: `wait_reply()` / `confirm()` / `choose()` / `collect()` / `wait_for()` / `conversation()`
- **Utilities**: `to_dict()` (filter internal keys) / `get_raw()` / `get_raw_type()`

> Full parameter descriptions and examples for each method are available in [Event Wrapper Class Details](../developer-guide/modules/event-wrapper.md); advanced multi-turn conversation is covered in [Conversation Multi-turn Dialogue](../advanced/conversation.md).

### Flow Control

`event.done(claim=, stop=)` uniformly controls the two orthogonal semantics of "claiming" and "blocking":

- **Claiming (claim)**: Mark the event as processed (`_processed`), and the command dispatcher skips it to prevent duplication
- **Blocking (stop)**: Prevent propagation to lower-priority handlers (`_propagation_stopped`)

```python
# Claim + Block (default)
event.done()

# Only claim, do not block (lower-priority observers still see it)
event.done(stop=False)

# Only block, do not claim (e.g., firewall / rate-limiting)
event.done(claim=False)

# mark_processed is the main method, done is its alias
event.mark_processed()             # equivalent to event.done()
event.mark_processed(stop=False)   # equivalent to event.done(stop=False)

# Query status
event.is_processed()  # whether it has been claimed
event.is_stopped()    # whether propagation has been blocked
```

### Platform-Specific Extension Methods

Adapters can register platform-specific methods for Event, which are only available on instances of the corresponding platform.

#### Users: Using Platform Extension Methods

After adapters register platform-specific methods, you can directly call them within event handlers. Each platform's methods differ; please refer to the corresponding [Platform Documentation](../platform-guide/).

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # Call platform-specific methods based on platform
    if platform == "email":
        subject = event.get_subject()           # Email-specific
        attachments = event.get_attachments()   # Email-specific
```

#### Querying Registered Platform Methods

```python
from ErisPulse.Core.Event import get_platform_event_methods

# View which methods are registered for a platform
methods = get_platform_event_methods("email")
# ["get_subject", "get_from", "get_attachments", ...]

# Dynamically check and call
for method_name in get_platform_event_methods(event.get_platform()):
    method = getattr(event, method_name)
    print(f"{method_name}: {method()}")
```

#### Platform Method Isolation

Methods registered for different platforms do not interfere with each other:

```python
# Email event - only email methods
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram event - only Telegram methods
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ "private"
event.get_subject()      # ❌ AttributeError
```

#### `hasattr` / `dir` Support

```python
hasattr(event, "get_subject")   # True only when platform="email"
"get_subject" in dir(event)     # Same as above
```

#### Adapters: Registering Platform Extension Methods

Adapters can register platform-specific methods for Event via decorators; the method's first parameter is `self` (Event instance), which can freely access event data.

##### Single Method Registration

```python
from ErisPulse.Core.Event import register_event_method

@register_event_method("email")
def get_subject(self):
    """Get email subject"""
    return self.get("email_raw", {}).get("subject", "")

@register_event_method("email")
def get_from(self):
    """Get sender"""
    return self.get("email_raw", {}).get("from", {})
```

##### Batch Registration (Mixin Class)

When methods are numerous, use a Mixin class for batch registration:

```python
from ErisPulse.Core.Event import register_event_mixin

class EmailEventMixin:
    def get_subject(self):
        return self.get("email_raw", {}).get("subject", "")

    def get_from(self):
        return self.get("email_raw", {}).get("from", {})

    def get_attachments(self):
        return self.get("email_raw", {}).get("attachments", [])

# Register all methods at once
register_event_mixin("email", EmailEventMixin)
```

##### Return Value Specification

| Scenario | Return Value | User Usage |
|----------|--------------|------------|
| Return data (text, dict, etc.) | Return the value directly | `subject = event.get_subject()` |
| Execute operations (send messages, etc.) | Return `asyncio.Task` | `task = event.do_something()` (optional `await`) |

> **Suggestion**: For non-data-returning methods, return `asyncio.Task`, so users can decide whether to `await`, and the operation completes even if not awaited.

```python
@register_event_method("email")
def forward_email(self, to_address: str):
    """Forward email — return Task, user can decide whether to await"""
    import asyncio
    return asyncio.create_task(
        self._do_forward(to_address)
    )

# User can await for the result
await event.forward_email("user@example.com")

# Or not await, operation runs in the background
event.forward_email("user@example.com")
```

##### Unregistering Methods

```python
from ErisPulse.Core.Event import unregister_event_method, unregister_platform_event_methods

# Unregister a single method
unregister_event_method("email", "get_subject")

# Unregister all methods for a platform (call during adapter shutdown)
unregister_platform_event_methods("email")
```

##### Overriding Built-in Methods

`register_event_mixin` / `register_event_method` supports overriding Event built-in methods (e.g., `confirm`, `choose`, `collect`, `wait_reply`, `reply`, etc.). Registered platform methods take precedence over built-in methods via `Event.__getattribute__`, so adapters can provide platform-specific interaction implementations.

Built-in implementations are exported as `_builtin_*` functions; overridden methods can call them as fallbacks:

```python
from ErisPulse.Core.Event import register_event_mixin, _builtin_choose

class YunhuEventMixin:
    async def choose(self, prompt, options, timeout=60, method="Text"):
        # Yunhu platform uses button components
        buttons = [[{"text": opt} for opt in options]]
        await self.reply(prompt)
        # ...wait for button callback or text reply...
        # Fall back to built-in logic
        return await _builtin_choose(self, None, options, timeout, "Text")

register_event_mixin("yunhu", YunhuEventMixin)
```

## Cross-Platform Extension (Wildcard)

`register_event_method` and `register_event_mixin` support passing `"*"` as the platform name, registering methods available on **all platforms**' Event instances. Suitable for reusable features like AI chat and context management across platforms.

### Registering Cross-Platform Methods

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    """self is the Event instance, freely access event data and built-in methods"""
    await self.reply(f"AI: {prompt}")
```

After registration, all platform event handlers can call:

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handler(event):
    await event.ai_chat(event.get_text())
```

### Method Resolution Priority

When accessing Event methods via attributes, the resolution order is:

1. **Platform-specific methods** (overrides for the current platform)
2. **Wildcard methods** (registered with `"*"` for cross-platform use)
3. **Built-in methods** (`reply`, `confirm`, etc.)
4. **Dictionary key access**

> Thus, wildcard methods can override built-in methods (e.g., `reply`), but will be further overridden by same-named platform-specific methods.

## Priority System

Event handlers support priority; higher values mean higher priority:

```python
# High-priority handler executes first
@message.on_message(priority=10)
async def high_priority_handler(event):
    pass

# Low-priority handler executes later
@message.on_message(priority=0)
async def low_priority_handler(event):
    pass
```

## Related Documentation

**Continue to check APIs**:
- [Core Module API](core-modules.md) - Core module API
- [Adapter System API](adapter-system.md) - Adapter management API

**Learn event handling from examples**:
- [Module Development Guide](../developer-guide/modules/) - Develop custom modules
- [Event Handling](../getting-started/event-handling.md) - Event handling introductory tutorial