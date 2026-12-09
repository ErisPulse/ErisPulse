# Core Concepts of Adapters

> [!TIP]
> **When to read this**: This is essential reading for adapter development paths (complete explanations of core mechanisms such as BaseAdapter, SendDSL, and lifecycle). If you only want to get started, you can first read [Getting Started with Adapter Development](getting-started.md), and return to this article to look up any "why" questions that arise.

This document explains the adapter's operational mechanism: how the `AdapterManager` registers and distributes events, what `BaseAdapter` does for you during initialization, how to declare configurations and multiple accounts—any time you have a question about "why you write code this way" when developing adapters, look here.

## Adapter Architecture

### Component Relationships

```
Forward Conversion (Receiving Direction)                           Reverse Conversion (Sending Direction)
─────────────────                           ─────────────────
                                             
┌──────────────────┐                        ┌──────────────────┐
│ Platform Native Events     │                        │ Module-Built Message     │
└────────┬─────────┘                        └────────┬─────────┘
         │                                           │
         ↓                                           ↓
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│                  │   │  Adapter (MyAdapter) │   │                  │
│  Converter       │   │ ┌──────────────┐ │   │ Send.Raw_ob12()  │
│  (Event Converter)    │──→│ │              │ │   │ (Reverse Conversion Entry)   │
│                  │   │ │              │ │   │                  │
└──────────────────┘   │ └──────────────┘ │   └────────┬─────────┘
                       └──────────────────┘            │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ Platform API Call    │
                       │ OneBot12 Standard Event │    └────────┬─────────┘
                       └────────┬─────────┘             │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ Standard Response Format     │
                       │ Event System         │    └──────────────────┘
                       └────────┬─────────┘
                                │
                                ↓
                       ┌──────────────────┐
                       │ Module (Event Handler)  │
                       └──────────────────┘
```

**Core Symmetry**:
- **Forward Conversion** (Converter): Platform native events → OneBot12 standard events, with original data preserved in `{platform}_raw`
- **Reverse Conversion** (Raw_ob12): OneBot12 message segments → Platform API calls, returning standard response format

## AdapterManager Adapter Manager

`AdapterManager` is the core component of the ErisPulse adapter system, responsible for managing all platform adapters' registration, startup, shutdown, and event distribution.

### Core Functions

- **Adapter Registration**: Register and manage multiple platform adapters
- **Lifecycle Management**: Control the startup and shutdown of adapters
- **Event Distribution**: Distribute OneBot12 standard events and platform native events
- **Configuration Management**: Manage the enable/disable status of adapters
- **Middleware Support**: Support OneBot12 event middleware

### Basic Usage

```python
from ErisPulse import sdk

# Register adapter (usually done automatically by Loader)
sdk.adapter.register("myplatform", MyPlatformAdapter)

# Start all adapters
await sdk.adapter.startup()

# Start specified adapter
await sdk.adapter.startup(["myplatform"])
# Start all adapters
await sdk.adapter.startup()

# Get adapter instance
my_adapter = sdk.adapter.get("myplatform")
# Or access via attribute
my_adapter = sdk.adapter.myplatform

# Shutdown all adapters
await sdk.adapter.shutdown()
```

### Startup and Shutdown

#### Start Adapter

```python
# Start all registered adapters
await sdk.adapter.startup()

# Start specific platform
await sdk.adapter.startup(["platform1", "platform2"])
```

**Startup Process**:

1. Submit `adapter.start` lifecycle event
2. Submit `adapter.status.change` event (starting)
3. Parallel startup of each adapter
4. If startup fails, automatically retry (exponential backoff strategy)
5. After successful startup, submit `adapter.status.change` event (started)

**Retry Mechanism**:

- First 4 retries: 60 seconds, 10 minutes, 30 minutes, 60 minutes
- 5th and subsequent: Fixed interval of 3 hours

#### Shutdown Adapter

```python
# Shutdown all adapters
await sdk.adapter.shutdown()
```

**Shutdown Process**:

1. Submit `adapter.stop` lifecycle event
2. Call all adapters' `shutdown()` method
3. Shutdown router server
4. Clear event handlers
5. Submit `adapter.stopped` lifecycle event

### Configuration Management

#### Check Platform Status

```python
# Check if platform is registered
exists = sdk.adapter.exists("myplatform")

# Check if platform is enabled
enabled = sdk.adapter.is_enabled("myplatform")

# Use in operator
if "myplatform" in sdk.adapter:
    print("Platform exists and is enabled")
```

#### List Platforms

```python
# List all registered platforms
platforms = sdk.adapter.list_registered()

# List all platforms and their status
status_dict = sdk.adapter.list_items()
# Returns: {"platform1": true, "platform2": false, ...}

# Get list of enabled platforms
enabled_platforms = [p for p, enabled in status_dict.items() if enabled]
```

### Event Listening

#### OneBot12 Standard Events

```python
from ErisPulse import sdk

# Listen to standard message events from all platforms
@sdk.adapter.on("message")
async def handle_message(data):
    print(f"Received OneBot12 message: {data}")

# Listen to standard message events from a specific platform
@sdk.adapter.on("message", platform="myplatform")
async def handle_platform_message(data):
    print(f"Received myplatform message: {data}")

# Listen to all events
@sdk.adapter.on("*")
async def handle_any_event(data):
    print(f"Received event: {data.get('type')}")
```

#### Platform Native Events

```python
# Listen to native events from a specific platform
@sdk.adapter.on("raw_event_type", raw=True, platform="myplatform")
async def handle_raw_event(data):
    print(f"Received native event: {data}")

# Listen to native events from all platforms (wildcard)
@sdk.adapter.on("*", raw=True)
async def handle_all_raw_events(data):
    print(f"Received native event: {data}")
```

#### Event Distribution Mechanism

When calling `adapter.emit(event_data)`:

1. **Middleware Processing**: Execute all OneBot12 middlewares first
2. **Standard Event Distribution**: Distribute to matching OneBot12 event handlers
3. **Native Event Distribution**: If raw data exists, distribute to native event handlers

**Matching Rules**:

- Exact match: `@sdk.adapter.on("message")` only matches `message` events
- Wildcard: `@sdk.adapter.on("*")` matches all events
- Platform filtering: `platform="myplatform"` only distributes events from the specified platform

### Middleware

#### Add Middleware

```python
@sdk.adapter.middleware
async def logging_middleware(data):
    """Logging middleware"""
    print(f"Processing event: {data.get('type')}")
    return data  # Must return data

@sdk.adapter.middleware
async def filter_middleware(data):
    """Event filtering middleware"""
    # Filter out unwanted events
    if data.get("type") == "notice":
        return None  # Returning None means the middleware chain will ignore this return value, retaining the original data for further propagation
    return data  # Must return data to continue propagation
```

#### Middleware Return Contract

| Return Value | Behavior |
|--------|------|
| `dict` | Rewrite event payload (subsequent handlers receive the rewritten event) |
| `None` | Allow passage, payload unchanged (outputs WARNING prompt—explicit `return data` is recommended) |
| `False` | **Reject**: Event is discarded, not entering any handler, no outbound side effects |

Rejection is suitable for scenarios like firewalls, rate limiting, blacklists, etc., where events are discarded at the event level (previously only achievable via high-priority event handlers). When rejection occurs, the framework outputs a TRACE log and triggers the `adapter.event.blocked` lifecycle hook (carrying `middleware` middleware name, complete `event`, `platform` / `event_type` / `detail_type`), facilitating troubleshooting for "why events are not responded to":

```python
@sdk.adapter.middleware
async def rate_limit_middleware(data):
    """Rate limiting middleware"""
    if _is_rate_limited(data):
        return False  # Reject: Event is discarded
    data["rate_marked"] = True
    return data

@sdk.lifecycle.on("adapter.event.blocked")
async def on_event_blocked(data):
    print(f"Event blocked by {data['middleware']}: {data['event_type']}")
```

#### Middleware Execution Order

Middlewares are executed in the order they are registered, with later-registered middlewares executed first.

> **Note**: If a middleware returns `None` (e.g., forgetting to `return data`), the framework will ignore the return value and retain the original data for further propagation, while outputting a warning-level log. This ensures that a single middleware's mistake does not interrupt the entire event chain.

```python
# Registration order
sdk.adapter.middleware(middleware1)  # Last to execute
sdk.adapter.middleware(middleware2)  # Middle execution
sdk.adapter.middleware(middleware3)  # First to execute

# Execution order: middleware3 -> middleware2 -> middleware1
```

### Get Adapter Instance

#### get() Method

```python
adapter = sdk.adapter.get("myplatform")
if adapter:
    await adapter.Send.To("user", "123").Text("Hello")
```

#### Attribute Access

```python
# Access via attribute name (case-insensitive)
adapter = sdk.adapter.myplatform
await adapter.Send.To("user", "123").Text("Hello")
```

## BaseAdapter Base Class

### Basic Structure

```python
from dataclasses import dataclass, field
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BotAccountConfig

@dataclass
class MyConfig(BaseConfig):
    """Adapter Configuration (automatically managed by framework after declaration)"""
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 1},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig  # Declare configuration class
    
    # No need to override __init__, framework handles automatically:
    # - self.sdk, self.logger
    # - self.cfg (type-safe configuration instance, real-time reading)
    # - self.Send, self.Request
    
    async def start(self):
        """Start adapter (must implement)"""
        cfg = self.cfg  # Automatically loaded type-safe configuration
        pass
    
    async def shutdown(self):
        """Shutdown adapter (must implement)"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """Call platform API (must implement)"""
        pass
```

### Configuration Management

The framework provides declarative configuration management, allowing configuration structures to be defined using dataclasses, with the framework automatically handling loading, validation, and template generation.

#### Single Account Configuration

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class TelegramConfig(BaseConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "telegram.token", "default": "Bot Token"},
        "required": True,
        "secret": True,
        "ui": {"widget": "password", "group": "basic", "order": 1},
    })
    proxy: str = field(default="", metadata={
        "description": {"i18n": "telegram.proxy", "default": "Proxy address"},
        "ui": {"widget": "text", "group": "advanced", "order": 10},
    })

class TelegramAdapter(BaseAdapter):
    ConfigClass = TelegramConfig
    
    async def start(self):
        cfg = self.cfg  # Type-safe, real-time reading
        if not cfg.token:
            raise ValueError("Token not configured")
        await self._connect(cfg.token, proxy=cfg.proxy)
```

#### Multi-Account Configuration

The `BotAccountConfig` base class provides `enabled` and `name` fields. Most adapters can automatically obtain `bot_id` from the platform protocol or login response, injecting it into the account configuration during event conversion.:

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

# Most adapters: bot_id is obtained at runtime, no need to configure
@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Token"},
        "required": True,
    })

# If bot_id cannot be obtained during login, allow users to fill it in the configuration
@dataclass
class YunhuBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={
        "description": {"i18n": "yunhu.bot_id", "default": "Bot ID"},
        "required": True,
    })
    token: str = field(default="", metadata={
        "description": {"i18n": "yunhu.token", "default": "Token"},
        "required": True,
    })

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            user_id = await self._login(name, account)
            await self.emit_meta("connect", user_id)
```

#### metadata Convention

Field metadata serves both TOML comment generation and WebUI form rendering:

```python
metadata = {
    "description": str | dict,  # Field description (supports i18n)
    "required": bool,         # Whether it is required (validation + WebUI required marker)
    "secret": bool,           # Whether it is sensitive (WebUI displays as ***, masked in logs)
    "example": bool,          # Not persisted flag: not written to config.toml (default value/template excluded),
                              # only rendered into config.full.example; schema with "example": true marked,
                              # CLI configuration wizard defaults to skip; after user manually sets, normal persistence
    "min": number, "max": number,  # Numerical range validation
    "ui": {                   # WebUI control configuration (old name "webui" is still compatible)
        "widget": str,        # Control type: "text" | "switch" | "select" | "number" | "password"
        "group": str,         # Group: "basic" | "advanced" | "connection" etc.
        "order": int,         # Sorting weight (smaller values come first)
        "options": list,      # Options for select control [{label, value}], label supports i18n
        "placeholder": str | dict,  # Input box placeholder (supports i18n)
    },
    "extra": dict,            # Extra extended fields (passed through to schema)
}
```

All user-visible text fields support i18n, uniformly using the `{"i18n": "key", "default": "text"}` format,
pure strings are passed through as-is (backward compatibility). Supported i18n fields:

| Field | Location | Description |
|------|------|------|
| `description` | field metadata | Field description |
| `options[].label` | `ui.options` | Select control option label |
| `placeholder` | `ui.placeholder` | Input box placeholder |
| `group_labels` | `_schema_meta` | Group display name (Dashboard partition title) |

When using i18n, you need to register the translation keys in the i18n system in advance (see [i18n documentation](../../advanced/i18n.md#configuration-field-multilingual)).

**description / placeholder / options label** example:

```python
token: str = field(
    default="",
    metadata={
        "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
        "ui": {
            "widget": "text",
            "placeholder": {"i18n": "my_adapter.token.ph", "default": "Enter Token"},
        },
    },
)
mode: str = field(
    default="a",
    metadata={
        "description": {"i18n": "my_adapter.mode", "default": "Mode"},
        "ui": {
            "widget": "select",
            "options": [
                {"label": {"i18n": "my_adapter.mode.a", "default": "Option A"}, "value": "a"},
                {"label": "Plain string label", "value": "b"},  # Pure string passed through as-is
            ],
        },
    },
)
```

**group_labels** example (declared after configuration class definition):

```python
MyConfig._schema_meta = {
    "group_labels": {
        "basic": {"i18n": "my_adapter.group.basic", "default": "Basic Settings"},
        "advanced": {"i18n": "my_adapter.group.advanced", "default": "Advanced Settings"},
    }
}
```

The framework's `resolve_config_schema()` automatically resolves the above fields' i18n keys based on the current language;
`get_config_schema()` passes through the i18n dictionary as-is, to be resolved by the frontend.

#### docstring automatically generates field descriptions (v2.8.0+)

Fields without a `description` declared in metadata, the framework will automatically extract field descriptions from the configuration class docstring as a fallback, supporting two common styles (can be mixed):

```python
@dataclass
class MyConfig(BaseConfig):
    """
    MyAdapter Configuration

    :ivar endpoint: Platform API address        # reST style
    :ivar timeout: Request timeout in seconds
    """

    endpoint: str = "https://api.example.com"   # No metadata description → comment/description from docstring
    timeout: int = 30

    # Google style is also supported (Attributes: section):
    # Attributes:
    #     endpoint: Platform API address
```

Priority: **metadata description > docstring field description > empty**.
i18n dictionary form of description is unaffected (always prioritized).

#### Nested configuration (v2.8.0+)

When a field type is a nested dataclass, the framework recursively processes it: the schema uses `"type": "table"` +
`"fields"` subtree (WebUI renders as collapsible nested groups), TOML template renders as `[sub-table]` section,
default values / filling / validation / i18n resolution all recursively take effect.

```python
@dataclass
class RetryConfig(BaseConfig):
    """Retry Strategy

    :ivar max_retries: Maximum number of retries
    """
    max_retries: int = 3
    backoff: float = 0.5

@dataclass
class MyConfig(BaseConfig):
    """MyAdapter Configuration"""
    endpoint: str = "https://api.example.com"
    retry: RetryConfig = field(default_factory=RetryConfig)   # Nested configuration section
```

Generated TOML template:

```toml
endpoint = "https://api.example.com"

[retry]
# Maximum number of retries
max_retries = 3
backoff = 0.5
```

> For nested types, it is recommended to use direct type annotations; string annotations (e.g., for delayed evaluation scenarios) must ensure
> the type is globally resolvable from the configuration class's module, `__qualname__` outer class namespace, or class attribute.

#### Non-persistent example fields (v2.8.0+)

```python
gc_interval: int = field(default=300, metadata={"example": True})
```

Fields with `example: True`:

- Not written to config.toml (adapter/module configuration template and default values are excluded, runtime uses code default values)
- Only rendered into project内的 config.full.example (for user reference, copy to config.toml as needed manually)
- Schema with `"example": true` marked (panel can decide display strategy), CLI configuration wizard defaults to skip
- After user manually sets this key, it persists normally, normal hot update (user's explicit intent takes precedence)

Suitable for "complex but rarely touched" advanced configuration items, keeping the user's config.toml minimal.

> ⚠️ `_schema_meta` is class-level metadata (not a configuration field). If declared inside the dataclass class body,
> it must be annotated with `ClassVar` (`_schema_meta: ClassVar[dict] = {...}`), otherwise it will be
> treated as a regular field by dataclass. The framework defensively excludes fields with leading underscores from any
> schema / template / default value / validation output, but it is still recommended to declare it properly.

### Declarative Translation Keys (v2.7.0+)

Adapters can declare translation keys in the same way as `ConfigClass` by embedding them in the `I18nClass` nested class. The framework automatically registers all declared translation keys during the `__init__` phase (before configuration template generation), ensuring that i18n keys referenced in configuration descriptions are available when generating the template.

```python
from ErisPulse.Core.Bases import BaseAdapter, BaseI18n, I18nKey

class MyAdapter(BaseAdapter):
    class I18nClass(BaseI18n):
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
        token: I18nKey = I18nKey(
            default="Platform Token",
            zh_CN="平台 Token",
            zh_TW="平台權杖",
            en="Platform Token",
            ja="プラットフォームトークン",
            ru="Токен платформы",
        )
```

> ``I18nKey.default`` is a language-agnostic fallback text and is not registered for any language.
> To make the translation effective, at least one language parameter must be explicitly provided.

For detailed usage (key path rules, explicit key parameters, etc.), see [i18n documentation](../../advanced/i18n.md#recommended-usage-declaring-translation-keys-via-i18nclass).

### Declarative Event Extension Methods (v2.7.0+)

Adapters can declare platform-specific event extension methods in `EventMixin` to centrally declare them, and the framework automatically registers them to the current platform.

```python
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    class EventMixin:
        def get_chat_name(self):
            """Get chat name"""
            return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

        def is_official_message(self):
            """Check if it is an official message"""
            raw = self.get("myplatform_raw", {})
            return raw.get("sender", {}).get("is_official", False)
```

After registration, event objects can directly call these methods:

```python
@message.on_group_message()
async def handler(event):
    if event.is_official_message():
        chat_name = event.get_chat_name()
        await event.reply(f"[{chat_name}] Official message received")
```

> Event extension methods of adapters are registered to their own platform (`self._platform`).
> If modules need cross-platform event extensions, please use the original `register_event_mixin()` API.

#### Account Resolution

When adapters implement `call_api`, they need to resolve the account identifier into a specific account configuration. The framework passes the account binding (`Using()` or the result of automatic binding in the event chain) as the standard field `account_id` to `call_api`, and adapts it to the adapter's actual consumption method—three consumption forms can be chosen, and the framework detects them via signature parameter names and function body constants, independent of parameter position:

```python
# Form 1 (Recommended): Signature declares standard name
async def call_api(self, endpoint: str, account_id: str | None = None, **params):
    name, account = self._resolve_account(account_id)
    # name: account name, account: configuration instance

# Form 2 (Legacy compatibility): Old name _account_id, framework automatically rewrites account_id to old name for dispatch
async def call_api(self, endpoint: str, _account_id: str | None = None, **params):
    name, account = self._resolve_account(_account_id)

# Form 3: Function body retrieves from params (detected by constant recognition)
async def call_api(self, endpoint: str, **params):
    account_id = params.pop("account_id", None)
    name, account = self._resolve_account(account_id)
```

> When adapters do not consume the account field, the framework removes this field (to avoid leaking into platform parameters) and issues a WARNING prompt once; single-account adapters can ignore it (resolution falls back to the first enabled account).

Resolution strategy: account name match → `bot_id` field match → other str field match → first enabled account.

**Runtime Recognition and Persistence** (2.12+): Adapters call `self.update_bot_id(account_name, bot_id)` when establishing a connection / receiving an event—the framework maintains a bot_id → account registration table (first priority for resolution), and writes `accounts.<account name>.bot_id` to the configuration storage when the value changes: after restart, the account instance is rebuilt with its own bot_id, eliminating the need for account activity backfill in second account scenarios (removing the restart window).

#### Configuration Hot Update

Subclasses can override `on_config_update()` to respond to configuration changes:

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def on_config_update(self, old_config, new_config):
        if old_config.token != new_config.token:
            self.logger.info("Token updated, reconnecting")
```

### Initialization Process

The framework automatically performs the following tasks in `BaseAdapter.__init__(self, sdk=None)`:

1. **SDK Reference**: Set `self.sdk`, `self.logger`
2. **Send/Request Factory**: Create `self.Send` and `self.Request`
3. **Configuration Template**: If `ConfigClass` is declared, automatically generate the default configuration template (first time)
4. **Account Template**: If `AccountConfigClass` is declared, automatically generate the default account template (first time)
5. **EventMixin Registration**: If `EventMixin` is declared, automatically register it in `AdapterManager` after injecting the platform name

Configuration is read in real-time via `self.cfg` / `self.accounts` (each access reads the latest value from the configuration storage). `self.config` as a compatibility alias for `self.cfg` is still available.

Most adapters do not need to override `__init__`. If custom initialization is required:

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # Pass sdk
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

## Send Message Sending DSL

### Inheritance Relationship

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        """Send nested class, inherits from BaseAdapter.Send"""
        pass
```

### Available Properties

`Send` class automatically sets the following properties when called:

| Property | Description | Setting Method |
|-----|------|---------|
| `_target_id` | Target ID | `To(id)` or `To(type, id)` |
| `_target_type` | Target Type | `To(type, id)` |
| `_target_to` | Simplified Target ID | `To(id)` |
| `_account_id` | Sending Account ID | `Using(account_id)` |
| `_adapter` | Adapter Instance | Automatically set |
| `_at_user_ids` | @ User List | `At(user_id)` |
| `_reply_message_id` | Reply Message ID | `Reply(message_id)` |
| `_at_all` | Whether to @ All | `AtAll()` |

> **Recommended**: Use `self.send_context` property to get `target_type`, `target_id`, `account_id` in one go, which is clearer than directly accessing instance variables.

### Framework Helper Methods

| Method/Property | Description |
|-----------|------|
| `self._apply_modifiers(message)` | Merge At/AtAll/Reply modifier states into message segment list |
| `self.send_context` | Return `{target_type, target_id, account_id}` dictionary; `account_id` defaults to the triggering account in the event dispatch chain if not explicitly specified |

### Basic Methods

Adapters only need to implement `Raw_ob12`, standard methods (Text/Image/Voice/Video/File) are inherited from the `SendDSL` base class and default to delegating to it:

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """Must implement: OneBot12 message segments → Platform API"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    # Text/Image/Voice/Video/File are inherited from the base class and automatically delegate to Raw_ob12, no need to implement repeatedly
    # If platform-specific logic is needed, override individual methods:
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### Chained Modifier Methods

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self
```

## Event Converter

### Conversion Process

```
Platform Native Event
    ↓
Converter.convert()
    ↓
OneBot12 Standard Event
```

### Required Fields

All converted events must include:

```python
{
    "id": "Unique Event Identifier",          # Same event re-sent from the same account must have the same id (framework deduplicates based on this)
    "time": 1234567890,           # 10-digit Unix timestamp
    "type": "message/notice/request/meta",
    "detail_type": "Detailed Event Type",
    "platform": "Platform Name",
    "message_id": "Message ID",        # Must for message-type events
    "self": {
        "platform": "Platform Name",
        "user_id": "Bot ID"     # Must match bot_id
    },
    "{platform}_raw": {...},       # Raw data (must)
    "{platform}_raw_type": "..."    # Raw type (must)
}
```

> Event `id` must include account dimension: Same event re-sent from the same account must have the same `id`, different accounts receiving the same group/message must have different `id` (e.g., `f"{self.user_id}:{post_type}:{message_id}"`).

### Cross-Account Duplicate Handling (Framework Injected Fields)

For multi-account adapters, the same physical message arrives at multiple accounts in the same group/session. The framework automatically performs content-level association (same platform + same session + same sender + same `alt_message` within a short window) when `ErisPulse.framework.cross_account_policy != "off"`, and adapters do not need to participate:

- `mark`: Subsequent duplicates inject the top-level field `"multi_receipt": {"event_id": first-handled event id, "self_id": first-handled account}` before normal distribution; modules read this field to make their own decisions
- `drop`: Subsequent duplicates are discarded directly at the distribution entry
- **Mentioning Privilege**: If the `message` segment's mention target matches the receiving account's own identity (`self.user_id` / `self.account_id`), the duplicate is exempt from association (`mark` / `drop` both exempt) — the mentioned account will definitely receive its own event, `drop` will not mistakenly drop the @-driven multi-account module; @ messages may be distributed once per account, and @-driven modules naturally only respond once using the `on_at_message` condition

#### Session-Account Binding (Precise Assignment Declaration)

Content-level association relies on heuristic judgment ("who arrives first wins"); when **precise assignment of session ownership** is needed, use `ErisPulse.framework.session_accounts` configuration to bind the session to a single account:

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"   # Recommended prefix key: session type: session ID → assigned account
"643319481" = "1325859446"         # Bare key compatible writing: matches all session types with this session ID
```

> Prefix keys isolate sessions of the same numerical value but different types (group `group:123` and private chat `user:123` do not interfere with each other); bare keys are compatible writing, binding means the session ID's group chat and private chat are both assigned.

- Binding **independent of `cross_account_policy`** (configuration binding equals enabling deduplication for this session): The assigned account's event is distributed normally, other account duplicates are discarded at the distribution entry
- **Mentioning privilege still applies**: Duplicates from non-assigned accounts that mention the account are still allowed
- Binding is read in real-time from the configuration, hot updates take effect; sessions without binding configuration are completely unaffected
- Suitable for "single session, multiple accounts, only one account responds" deployment: more precise than content-level association, no 3-second window and content comparison heuristic errors

`multi_receipt` is an optional field injected by the framework, the adapter Converter does not produce or consume it; the strategy is `off` by default, the event structure is consistent with the existing contract.

#### Three-Tier Deduplication Mechanism Division

| Mechanism | Configuration | What is Intercepted | Judgment Basis |
|------|------|----------|----------|
| Event Idempotency Deduplication | `ErisPulse.framework.event_dedupe` (default on) | Same event id from the same connection | Event `id` |
| Self Message Echo Filtering | `ErisPulse.event.message.ignore_self` (default on) | Messages from the receiving account itself (sender == receiving account) | `self.user_id` vs `user_id` |
| Cross-Account Duplicate Handling | `ErisPulse.framework.cross_account_policy` (default `off`, `drop` enabled) | **Duplicates from other accounts for the same physical message**—when bot A posts in a group, other accounts (bot B) also receive a copy (duplicates from accounts that mention the account are exempt) | Content-level association (same platform + same session + same sender + same content, short window), key does not contain self_id |

**Typical Scenario - Multi-Account Group Repetition**: Bot A posts, other accounts (bot B) in the same group also receive a copy, the repetition module sees the same content twice. After enabling `cross_account_policy = "drop"`, duplicates from subsequent accounts are discarded at the distribution entry, any module sees it at most once. **Exception: Mentioned Messages** — Duplicates from accounts that mention the account are always allowed (modules driven by @ rely on it to respond), other account duplicates are deduplicated as usual.

The semantics of `ignore_self` are orthogonal to this, and their combination determines the number of visible times:

| Combination | Repetition Module Sees Bot A's Message |
|------|--------------------------|
| `drop` + `ignore_self = true` (default) | 0 or 1 time (the first duplicate, if from A's own connection, is intercepted by `ignore_self`) — **Never 2 times** |
| `drop` + `ignore_self = false` | Exactly 1 time |

> It is not recommended to extend the semantics of `ignore_self` to "exclude all local accounts": This judgment depends on the `self.user_id` of the event being received (the window of unestablished binding will fail, see the above "Runtime Recognition and Persistence"), while cross-account association is content-level judgment, not dependent on self information; and "receiving per account" is an existing dependency of cross-account logging / synchronization modules, narrowing the semantics is an implicit destruction. Cross-account deduplication is left to `cross_account_policy`.

### Converter Example

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """Convert platform native event to OneBot12 standard format"""
        if not isinstance(raw_event, dict):
            return None
        
        # Generate event ID
        event_id = raw_event.get("event_id") or str(uuid.uuid4())
        
        # Convert timestamp
        timestamp = raw_event.get("timestamp")
        if timestamp and timestamp > 10**12:
            timestamp = int(timestamp / 1000)
        else:
            timestamp = int(timestamp) if timestamp else int(time.time())
        
        # Convert event type
        event_type = self._convert_type(raw_event.get("type"))
        detail_type = self._convert_detail_type(raw_event)
        
        # Build standard event
        onebot_event = {
            "id": str(event_id),
            "time": timestamp,
            "type": event_type,
            "detail_type": detail_type,
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
```

## Connection Management

### Two Correct Ways to Write start()

Client-mode adapters (WebSocket client, HTTP polling, etc.) need to initiate a
persistent connection loop in `start()`. The framework supports two ways, **both are correct, but only one can be chosen**:

**Way 1: spawn-return style (Recommended)**—The loop is scheduled as a background task belonging to the platform via `spawn_client_loop()`, and `start()` returns immediately:

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # The loop task belongs to self._platform: the framework automatically cancels it during shutdown
        self.spawn_client_loop(self._connect_loop())
        # start ends here — "start is successful", connection failure is handled within the loop

    async def _connect_loop(self):
        while True:
            try:
                await self._connect_and_receive()   # Disconnect throws an exception → below backoff
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)              # Loop handles backoff and reconnects internally
```

**Way 2: Persistent style**—`start()` directly `await` the connection loop, never returning:

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        await self._connect_loop()   # Persistent and never returns; loop throws an exception = start failure
```

Differences and common points between the two ways:

| | spawn-return style | Persistent style |
|---|---|---|
| `start()` return timing | Immediately returns after launching the loop | Returns when the connection loop exits/fails (the framework retries according to the backoff strategy) |
| Connection failure handling | The loop internally catches and handles backoff | Exception thrown, handed over to the framework's retry chain |
| Applicable scenarios | Need to return startup confirmation quickly (multiple connections, registering routes, then launching other tasks) | "Connection is startup" semantics for simple implementation |

`spawn_client_loop(coro, *, name="client_loop")` is the scheduling entry for way one: the task is registered according to
`self._platform` ownership, and the framework automatically cancels it during adapter `shutdown()` without needing to manage task handles yourself; exceptions not caught in the loop are automatically logged (expected disconnection and reconnection should be caught within the loop).

> **The only incorrect way is to mix them**: Spawning and then `await`ing the same loop—this makes `start()`
> lose its immediate return semantics, and the task cancellation path becomes unpredictable.

### Semi-finished Base Classes for Connection Patterns

In addition to the two ways mentioned in the previous section, the most common three connection patterns are directly provided by the framework as "semi-finished" base classes (`ErisPulse.Core.Bases.adapter_patterns`, the root package can be directly imported): `start` / `shutdown` lifecycle orchestration is fully completed by the base class, and subclasses only implement business hooks.

#### PollingAdapter (HTTP Polling Type)

Applicable to platforms that "periodically pull events from the client" (Telegram getUpdates type). The base class uses a spawn-return style to launch a constant polling loop, and automatically logs failures and exponentially backs off (base 1 second, maximum 60 seconds, reset to zero on success; constants `POLLING_ADAPTER_BACKOFF_BASE_SECS` /
`POLLING_ADAPTER_BACKOFF_MAX_SECS` can be adjusted in `Core/constants.py`):

```python
from ErisPulse import PollingAdapter

class MyAdapter(PollingAdapter):
    # Polling interval defaults to 5 seconds; if ConfigClass declares poll_interval field, use the configuration value (hot update takes effect)
    poll_interval = 5.0

    async def fetch_events(self):
        """Pull a batch of platform native events (failure handled by base class, no need for try/except)"""
        resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
        data = await resp.json()
        return data.get("result", [])

    def convert_one(self, raw):
        """Convert a single native event to OneBot12; return None to skip"""
        return self.converter.convert(raw)

    async def call_api(self, endpoint: str, **params):
        ...  # Same as ordinary adapter
```

Minimum implementation surface: `fetch_events` / `convert_one` / `call_api`. `start()` launches the loop and returns immediately; `shutdown()` does not need subclass handling (the polling loop is automatically canceled according to owner ownership).

#### WebhookAdapter (HTTP Callback Type)

Applicable to platforms that "push callbacks from the platform." The base class's `start()` registers the receiving route in the framework router (final path `/{platform}/webhook`, POST method), registered in `owner_scope`—the adapter
unloads automatically clean up by owner without manual unregistration:

```python
from ErisPulse import WebhookAdapter

class MyAdapter(WebhookAdapter):
    def verify_request(self, request) -> bool:
        """Optional hook: callback verification (default allows; return False to reject by base class)"""
        cfg = self.cfg
        if not cfg.token:
            return True
        auth = request.headers.get("authorization", "")
        return auth == f"Bearer {cfg.token}"

    def convert(self, payload):
        """Convert callback payload to OneBot12; return None to skip"""
        return self.converter.convert(payload)

    async def call_api(self, endpoint: str, **params):
        ...  # Same as ordinary adapter
```

Minimum implementation surface: `convert` / `call_api` (`verify_request` is optional). The callback address is queried via `sdk.adapter.get_connection_info(platform)` and filled into the platform backend; requests with failed verification return 403, payload parsing failures return 400, normal returns `{"status": "ok"}`.

#### AccountAdapter (Connection Type Organized by Account)

Applicable to platforms that "establish connections individually for each robot account" (Telegram / Discord / Kook type, regardless of whether the underlying is long connection or long polling). Each enabled account corresponds to one connection and one receiving task:

```python
from ErisPulse import AccountAdapter

class MyAdapter(AccountAdapter):
    def account_ready(self, account) -> bool:
        """Optional hook: whether the account meets startup conditions; return False to log and skip"""
        return bool(account.config.token)

    async def open_account(self, account):
        """Establish a connection for the account: login, detect bot_id, report online. Throws an exception if this connection attempt fails"""
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me["id"]))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        """Receive events on the connection; returns or throws an exception when disconnected, no retry needed"""
        while True:
            for raw in await self.call_api("/events", _account=account):
                event = self.converter.convert(raw)
                if event is not None:
                    await account.emit(event)

    async def close_account(self, account):
        """Optional hook: account cleanup (close account-level connection)"""
        ...

    async def call_api(self, endpoint: str, **params):
        ...  # Same as ordinary adapter; _account_id takes the account from the sending side DSL
```

Minimum implementation surface: `open_account` / `run_account` / `call_api` (`account_ready` /
`close_account` are optional). `start()` / `shutdown()` do not need subclass implementation.

The base class is responsible for:

- **Reconnection**: After `run_account` returns or throws an exception, it is re-called with exponential backoff (base 1 second, maximum 60 seconds; if the connection stays connected for more than 30 seconds, disconnection is considered normal, and backoff resets to zero; constants `ACCOUNT_ADAPTER_RECONNECT_*` / `ACCOUNT_ADAPTER_STABLE_SECS`)
- **Online/Offline Reporting**: When the account task ends, it reports `disconnect`; failed `open_account` retries do not report
- **Event Account Assignment**: `account.emit(event)` completes the event's `platform` (taking the platform name registered by the adapter, overriding the value filled in by the converter) and `self` (`self.user_id` takes the bot_id registered by `account.set_bot_id()`, `self.account_id` takes the account name; the event's own `self` value is retained). The converter does not need to fill in `self`
- **Account Status**: `adapter.account_states()` returns `{account name: status}`, status is `connecting` / `online` / `reconnecting` / `offline` / `failed` (corresponding to constants exported by the root package `ACCOUNT_CONNECTING` etc.)

Platform-native events (including messages sent by the bot itself) are converted as-is by the converter and submitted; whether to respond is determined uniformly by the framework entrance based on `ErisPulse.event.message.ignore_self`; adapters do not filter. If the platform does not push messages sent by the bot itself, modules will not receive such events — modules that need to listen to messages sent by the bot itself must confirm whether the platform they use supports it.

#### How to Choose the Four Patterns

| Platform Protocol | Inherit | Scaffold |
|---|---|---|
| Platform connects (WebSocket server) | `BaseAdapter` | `epsdk create adapter` (default ws-server) |
| We pull (HTTP polling) | `PollingAdapter` | `epsdk create adapter --template polling` |
| Platform pushes (HTTP callback) | `WebhookAdapter` | `epsdk create adapter --template webhook` |
| Each account connects individually (long connection / long polling) | `AccountAdapter` | `epsdk create adapter --template account` |

Complete runnable examples are available in the repository `examples/example-adapter/` (ws-server), 
`examples/example-adapter-polling/`, `examples/example-adapter-webhook/`, 
`examples/example-adapter-account/`.

### WebSocket Connection

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """Register WebSocket route"""
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler,
            auth_handler=self._auth_handler
        )
    
    async def _ws_handler(self, websocket):
        """WebSocket connection handler"""
        self.connection = websocket
        
        try:
            while True:
                data = await websocket.receive_text()
                onebot_event = self.convert(data)
                if onebot_event:
                    await self.adapter.emit(onebot_event)
        except WebSocketDisconnect:
            self.logger.info("Connection disconnected")
        finally:
            self.connection = None
    
    async def _auth_handler(self, websocket) -> bool:
        """WebSocket authentication"""
        token = websocket.query_params.get("token")
        return token == "valid_token"
```

### WebHook Connection

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """Register WebHook route"""
        router.register_http_route(
            module_name="myplatform",
            path="/webhook",
            handler=self._webhook_handler,
            methods=["POST"]
        )
    
    async def _webhook_handler(self, request):
        """WebHook request handler"""
        data = await request.json()
        onebot_event = self.convert(data)
        if onebot_event:
            await self.adapter.emit(onebot_event)
        return {"status": "ok"}
```

> Pure callback-type platforms do not need to write the above registration/verification/cleanup orchestration manually—simply inherit from the
> [`WebhookAdapter` semi-finished base class](#connection-pattern-semi-finished-base-class), and implement `convert`
> (optionally override `verify_request`).

> **Route information query**: The routes registered by the adapter (HTTP, WebSocket, SSE) can be queried with `sdk.adapter.get_connection_info(platform)` and `sdk.router.get_module_urls(module_name)` to get the complete connection address (including `base_url` + path). See [Adapter Development Guide - Connection Information and Route Discovery](getting-started.md#9-connection-information-and-route-discovery) and [SSE Support](getting-started.md#10-sse-server-sent-events-support).

## API Response Standard

The framework provides `make_response()` and `make_error()` methods to construct standardized responses, eliminating the need to manually build response dictionaries.

### Success Response

```python
async def call_api(self, endpoint: str, **params):
    try:
        raw_response = await self._platform_api_call(endpoint, **params)
        
        return self.make_response(
            data=raw_response.get("data"),
            message_id=raw_response.get("data", {}).get("message_id", ""),
            raw=raw_response,
        )
    except Exception as e:
        return self.make_error(message=str(e), raw=None)
```

### Manually Construct Response (Old Method Still Compatible)

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok",
        "retcode": 0,
        "data": {...},
        "message_id": "msg_id",
        "message": "",
        "myplatform_raw": raw_response
    }
```

## Multi-Account Support

### Declarative Configuration (Recommended)

After declaring `AccountConfigClass`, the framework automatically manages multi-account loading, validation, and template generation:

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

@dataclass
class MyBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={"description": "Bot ID", "required": True})
    token: str = field(default="", metadata={"description": "Token", "required": True, "secret": True})

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            self.logger.info(f"Starting account {name}: {account.bot_id}")
            await self._connect(name, account)
    
    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        name, account = self._resolve_account(account_id)
        # Use account.token, account.bot_id, etc.
```

### Account Configuration File

```toml
[MyAdapter.accounts.account1]
bot_id = "bot_001"
token = "token1"
enabled = true

[MyAdapter.accounts.account2]
bot_id = "bot_002"
token = "token2"
enabled = true
```

### Specify Account for Sending

```python
# Use Using method to specify account
my_adapter = adapter.get("myplatform")

# Through event's self.user_id (recommended, most universal)
await my_adapter.Send.Using(event["self"]["user_id"]).To("user", "123").Text("Hello")

# Through account name
await my_adapter.Send.Using("account1").To("user", "123").Text("Hello")
```

### Relationship between Event Account Identifier and Using

The framework's event reply mechanism automatically extracts the account identifier (account_id as a substitute, otherwise user_id) from the event's `self` field and injects it into `Using`. Adapter developers need to ensure that the account identifier produced by the Converter matches the account configuration (account name or bot_id, etc.).

**Framework Injection Behavior**:

```python
# Framework extracts account identifier logic (account_id as a substitute has priority, user_id as a fallback)
account = self.get("self", {}).get("account_id", "") or self.get("self", {}).get("user_id", "")

# Only inject Using if identifier is not empty
if account:
    send_chain = send_chain.Using(account)
```

> **Key Point**: Even if the adapter only uses a single Bot configuration, as long as the Converter correctly sets the account identifier, the framework will inject it into `Using`. The adapter needs to ensure that this identifier matches the account name or `bot_id` fields in `AccountConfigClass`, thus resolving to the correct account. If the identifier is empty, the framework does not inject `Using`, and the sending is handled without specifying an account—falling back to the first enabled account.

If the explicitly passed `account_id` cannot be resolved, the framework logs a WARNING and falls back to the first enabled account; the WARNING includes `platform` / `account_id` / `account` to locate the source of events not assigned to an account.

**Automatic Binding in Event Dispatch Chain**: When calling the send method within the event dispatch chain, there is **no need to explicitly `Using()`**—the framework injects the account identifier from the triggering event into the context, and `Send` / `Api` / `Request` chains automatically bind to it by default if no account is explicitly specified (explicit `Using()` always takes precedence; scenarios like timers / startup tasks without event context maintain the default account semantics). Automatic binding in the event chain requires ErisPulse **2.12+**.

> The output contract of event `self.user_id` / `self.account_id` substitution is detailed in [Event Conversion Standard](../../standards/event-conversion.md); the constant presence of this field is a prerequisite for the fallback semantics of account resolution—when missing, it falls back to the first enabled account, and in multi-account scenarios, it means "sent from the default account."

## Error Handling

### Connection Retry

```python
import asyncio

class MyAdapter(BaseAdapter):
    async def start(self):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                await self._connect_to_platform()
                break
            except Exception as e:
                retry_count += 1
                if retry_count < max_retries:
                    wait_time = min(60 * (2 ** retry_count), 600)
                    self.logger.warning(f"Connection failed, retrying in {wait_time} seconds")
                    await asyncio.sleep(wait_time)
                else:
                    raise
```

### API Error Handling

```python
async def call_api(self, endpoint: str, **params):
    try:
        # Recommended to use SDK's built-in client
        from ErisPulse.Core import client
        from ErisPulse.Core.Bases.errors import ClientError, ClientTimeoutError
        resp = await client.post(
            f"https://api.platform.com/{endpoint}",
            json=params,
            max_retries=2,
        )
        response = await resp.json()
        return self._standardize_response(response)
    except ClientTimeoutError:
        self.logger.error(f"Request timeout: {endpoint}")
        return self._error_response("Request timeout", 32000)
    except ClientError as e:
        self.logger.error(f"Network error: {e}")
        return self._error_response("Network request failed", 33000)
    except Exception as e:
        self.logger.error(f"Unknown error: {e}")
        return self._error_response(str(e), 34000)
```

> **Backward Compatibility**: Code using `aiohttp.ClientSession` from old adapters is unaffected and can still catch `aiohttp.ClientError`. Both methods can coexist. New code is recommended to use `sdk.client` + ErisPulse exception system.

## Bot Status Management

The `AdapterManager` built-in Bot status tracking system automatically maintains the online status, active time, and metadata of all registered Bots.

### Automatic Discovery Mechanism

When the adapter emits an event via `adapter.emit()`, the framework automatically checks the event's `self` field:

- **Meta Events**: Perform corresponding operations based on `detail_type` (register on connect, mark offline on disconnect, update active time on heartbeat)
- **Regular Events** (message/notice/request): Automatically discover Bots and update active time

```python
# All events containing self field trigger automatic discovery
await self.adapter.emit({
    "type": "message",
    "platform": "myplatform",
    "self": {"platform": "myplatform", "user_id": "bot123"},
    # ...
})
# Bot "bot123" is automatically registered (if first appearance) and active time is updated
```

### Meta Event Types

| `detail_type` | Description | Framework Behavior |
|---|---|---|
| `connect` | Bot connects | Register Bot and trigger `adapter.bot.online` lifecycle event |
| `disconnect` | Bot disconnects | Mark Bot as offline and trigger `adapter.bot.offline` lifecycle event |
| `heartbeat` | Bot heartbeat | Update Bot active time and metadata |

### Adapter Sending Meta Events

Sending methods (`emit_meta()` for single-line sending, heartbeat events and manually constructed formats) are detailed in [Adapter Best Practices - Bot Status Management and Meta Events](best-practices.md#bot-status-management-and-meta-events).

### `self` Field Extended Information

The `self` field, besides the required `platform` and `user_id`, supports the following optional fields:

| Field | Description |
|---|---|
| `user_name` | Bot username |
| `nickname` | Bot nickname |
| `avatar` | Bot avatar URL |
| `account_id` | Multi-account identifier |

### Bot Status Query

Query APIs (`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`) are detailed in [Adapter System API - Bot Status Management](../../api-reference/adapter-system.md#bot-status-management).

### Listening to Bot Lifecycle

Event tables and listening examples for `adapter.bot.online` / `adapter.bot.offline` lifecycle events are detailed in [Adapter System API - Bot Status Management](../../api-reference/adapter-system.md#bot-status-management).

## Related Documentation

### Implementation-Level Deep Dive

- [SendDSL Detailed Explanation](send-dsl.md) - Learn about message sending
- [Adapter Best Practices](best-practices.md) - Develop high-quality adapters

### Reviewing the Starting Steps

- [Getting Started with Adapter Development](getting-started.md) - Create your first adapter