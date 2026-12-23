# Adapter Standardization Guide (Overview)

> [!TIP]
> **When to read this**: When developing a new adapter or adding new capabilities to a platform, and you need to decide whether to enter the standard or use a `{platform}_` extension, how to name things, and how to handle platform differences. If you're just looking up a specific domain's specification, you can directly jump to §2 corresponding to the standard map.

This document is the **overview** of ErisPulse adapter standardization: it establishes cross-platform standardization principles, standard maps, difference handling patterns, the process for new capabilities to enter the standard, and provides the complete definition of **standard interaction components** (buttons/keyboard, dropdown selection, etc.) and **interaction callback events**. Any adapter developer should **prioritize using the standard definitions** when implementing new features, so that module developers can use the same code to achieve consistent experiences across any platform—consistent naming, consistent parameters, and consistent returns.

---

## 1. Standardization Principles

1. **Consistent Naming**: The same concept uses the same name across all platforms (e.g., delete_message for message deletion, keyboard for button segments), not varying by platform.
2. **Consistent Parameters**: The parameter structure of standard actions/segments/methods remains consistent across all platforms; platform-specific parameters are provided as **optional extended parameters** or **extended fields**, without polluting the standard signature.
3. **Consistent Returns**: All API/send calls return a standard response structure (`status/retcode/data/message_id/message`), with standard fields in `data` (e.g., `user_id/user_name`) having consistent semantics; platform raw data is placed in `{platform}_raw`.
4. **Reasonable Extension**: Distinguish between the OB12 baseline, framework shared extensions, and platform extensions; published names remain stable, and new extensions are recommended to use a dot prefix, with field definitions and capability boundaries released with versions.
5. **Differences Absorbed at Adapter Layer**: Module code is programmed against the standard, and platform differences are handled by adapters (parameter mapping, field standardization, capability degradation), without requiring modules to write platform-specific branches.
6. **Clear Failure Semantics**: OB12 actions do not support returning `10002`, parameters do not support returning `10004`, message segments do not support returning `10005`, and segment parameters do not support returning `10007`. Inbound `alt_message` can provide reading alternatives but does not indicate successful outbound sending.

### 1.1 Contract Layering

| Layer | Defined By | Example |
|------|--------|------|
| OneBot12 Baseline | OneBot12 Original Specification | `message.private`, `message.channel`, `image.data.file_id`, `get_file` |
| ErisPulse Shared Extension | Framework and Ecosystem Commonly Maintained | `keyboard`, `face`, `self.account_id`, Request DSL |
| Platform Extension | Corresponding Adapter | Platform stickers, forms, interaction callback specific fields |
| SDK Convenience Interface | ErisPulse Python Interface | `Send.To("user", ...)`; direct upload `File(file)`, not directly equivalent to OB12 line protocol |

This document's "shared standard" refers to the ErisPulse extension contract, not changing the OneBot12 baseline. Extensions must not overwrite the meaning of standard fields; the private chat type in the line protocol remains `private`, and media resources still use `file_id`.

## 2. Standard Map

| Domain | Standard Document | Covered Content |
|------|---------|---------|
| Event Conversion | [Event Conversion Standard](event-conversion.md) | Event structure, standard message segments (text/image/mention/reply/keyboard, etc.), platform extension segment specifications |
| Interaction Components | **This Document §5** | Button/keyboard, dropdown selection, cards, standard fields for interaction callback events, modifier conventions, mapping to each platform |
| API Actions | [API Action Standard](api-action-spec.md) | Unified interface and `ApiDSL` for OneBot12 standard actions (user/group/channel/message management/meta actions) |
| Request Actions | [Request Action Specification](request-action-spec.md) | Request event fields (`request_id`), Request DSL (`approve/reject`), and request type context retention |
| Send Methods | [Send Method Specification](send-method-spec.md) | Send class method naming, parameters, modifiers, reverse conversion (OB12→platform) |
| Session Types | [Session Type Standard](session-types.md) | Definition and mapping of session types (user/group/channel/guild/dms, etc.) |
| API Response | [API Response Standard](api-response.md) | Standard response structure and retcode conventions |

## 3. Standardization Workflow (How New Capabilities Enter the Standard)

```
Search for OneBot12 Baseline and Existing Extensions
        ↓
Define Extension Name, Fields, Applicable Conditions, and Version
        ↓
Publish Declaration with Adapter Release, Conversion Testing, and Usage Instructions
        ↓
When Multiple Platforms Have Semantically Consistent Capabilities, Review Shared Contract
        ↓
Release ErisPulse Shared Extension, Preserve Platform Differences and Migration Instructions
```

Platform-specific extensions are maintained by adapters and do not require central approval for each item; shared extensions require review of semantics, failure behavior, and platform mappings. The presence of a feature in multiple platforms does not mean it has become an official OneBot12 standard.

**Example**: `keyboard` is an existing shared extension of ErisPulse, reusing the established name; its generic structure and platform mapping are defined by this guide, but it is not included in the OB12 baseline.

### 3.1 Naming Rules

| Object | Rule | Example |
|------|------|------|
| OB12 Standard Message Segment | Name Defined by Original Specification | `text`, `image`, `mention` |
| ErisPulse Shared Extension Segment | Published Names Remain Stable; New Recommendations Use Framework Namespace | `keyboard`, `select`, `face` |
| Platform Extension Segment | Existing Names Remain; New Recommendations Use `<prefix>.` Prefix | Existing `telegram_sticker`, `yunhu_form` |
| Standard API Action | OB12 Standard Name (snake_case) | `get_group_info`, `delete_message` |
| Platform Extension Action | `{platform}.` Prefix or Protocol-Common Name | `yunhu.board`, `send_poke` (OB11 Extension) |
| Modifier | PascalCase, General Capabilities Enter Framework Base Class | `.Keyboard(rows)`, `.At(uid)` |
| ErisPulse Event Extension Field | Existing Names Follow Published Contract | `interaction_id`, `button_data`, `request_id` |
| Event Platform Field | Existing Names Remain; New Recommendations Use `<prefix>.` Prefix | Existing `qqbot_event_id`, `telegram_chat_id` |

### 3.2 Parameter and Return Rules

- Standard parameters are **name and meaning consistent** across all platforms; units/format are explicitly stated in the standard document (e.g., second-level timestamps, string IDs)
- Required parameters are taken from the **common subset** of platform capabilities; platform-enhanced capabilities are optional parameters
- Platform strong constraints (e.g., QQBot rich media cannot be mixed with event_id) are handled/ degraded automatically by the adapter, not exposed to the module
- The standard fields in the returned `data` are consistent across all platforms; platform-specific additional information is placed in platform-named fields within `data` or in `{platform}_raw`

### 3.3 Extension Declaration and Evolution

The values of extensions are filled by the adapter at runtime, and the field contract should be released with the adapter version, not inferred by consumers reading the source code.

| Declaration Item | Must Specify Content |
|--------|----------------|
| Identity | Full Name, Namespace, Maintainer, Extension Version |
| Location | Event Field, Event detail_type, Message Segment, Action Parameter or Response Field |
| Data | Type, Unit, Enum, Required Conditions, Null Value Semantics and Direction of Transmission |
| Capability | Conditions for Availability, Account or Platform Restrictions, Behavior When Unknown or Unsupported |
| Data Protection | Sensitive Fields, Whether Recording Is Allowed, Retention Boundary Between Raw Data and Summary |
| Evolution | Introduction Version, Deprecation Notice, Replacement Fields and Compatibility Scope |
| Validation | Sample and Test Cases for Normal, Missing, Unknown Extension, and Unsupported Scenarios |

- Declaration and implementation, adapter documentation are released synchronously; the meaning of the same-named field cannot silently change in version upgrades.
- New extensions are recommended to use OneBot12's dot prefix, with the prefix conforming to `[_a-z]+`; the official specification does not force all extensions to use a prefix.
- Unknown inbound extensions can be retained and diagnosed, not deleted just because consumers don't recognize them; outbound unsupported actions or message segments should report corresponding OB12 return codes and cannot pretend to be successfully sent.
- `get_supported_actions` only discovers action names, does not describe field structures, and does not equal the current account's permission to execute.
- This section is an extension release requirement, not implying that the framework already provides a unified extension schema registration, automatic validation, or discovery API.

## 4. Difference Handling Patterns (Adapter Layer)

| Pattern | Description | Example |
|------|------|------|
| **Parameter Mapping** | Standard Parameter → Platform Native Parameter | `delete_message(message_id)` → TG `deleteMessage(chat_id, message_id)` (chat_id filled from registry) |
| **Structure Conversion** | Standard Segment → Platform Native Structure | `keyboard` segment → `inline_keyboard` / buttons / QQBot keyboard |
| **Action Mapping** | Standard Action Name → Platform Action Name | `get_self_info` → `get_login_info` (OB11) |
| **Field Standardization** | Platform Response → Standard Field | `getMe()` → `{user_id, user_name, user_displayname}` |
| **Synthetic Identifier** | Generate Deterministic ID When Platform Has No Native Identifier | TG join request has no ID → `tjr_{chat}_{user}_{date}` |
| **Capability Degradation** | Textualize/Return 10002 When Not Supported | Kook has no keyboard → alt_message textualization; `get_friend_list` → 10002 |
| **Normalization** | Platform Dirty Data → Standard Format | QQBot @ tag openid → bot_id (name normalization) |
| **Dual Compatibility** | Accept Both Standard Structure and Platform Native Structure | `.Keyboard()` accepts generic rows or native structure |

---

## 5. Interaction Component Standard

### 5.1 Component List and Status

| Component | Standard Segment type | Status | Supported Platforms |
|------|------------|------|-----------|
| Button/Keyboard (keyboard) | `keyboard` | ✅ Standardized | Telegram / Yunhu / QQBot |
| Dropdown Selection (select) | `select` | 📋 Reserved (structure in §5.4) | Discord / Telegram(bot) |
| Card (card) | `card` | 📋 Reserved (see §5.5) | Kook / Yunhu(html) |
| Modal (modal) | `modal` | 📋 Reserved | Discord |

> Modifier Hierarchy Convention: The Send modifiers for general interaction components are implemented by the **adapter's Send class** (the framework base class does not include them by default), with naming following the conventions in §5.2, and parameters following the standard structure in this document.

### 5.2 keyboard Buttons/Inline Keyboard

#### Message Segment Structure (Sending Direction)

The standard `keyboard` segment = `rows` 2D array, each button is
`{"label": "display text", "type": "callback" | "link", "data": "callback data or redirect address"}`,
with additional platform-specific optional fields (adapter maps or ignores as capabilities allow).

> **Authoritative Structure Definition**: The complete message segment JSON, field table, and field semantics are available in
> [Event Conversion Standard §4.1.1 keyboard Buttons/Inline Keyboard Segment](event-conversion.md#411-keyboard-按钮内联键盘段跨平台通用),
> this section does not repeat.

#### Platform Mapping Comparison

| Platform | Standard Segment → Native Structure | Native Structure Reference |
|------|------------------|-------------|
| Telegram | `reply_markup.inline_keyboard`: `[{text, callback_data \| url}]` | callback→`callback_data` (≤64 bytes), link→`url` |
| Yunhu | `content.buttons`: `[{label, action_type}]` | callback→`action_type:2` + `action` + `value`, link→`action_type:1` + `url` |
| QQBot | `keyboard.content.rows`: `[{label, type, data}]` | callback→`type:2` + `data`, link→`type:0` + `data` (message must be markdown type) |
| Kook | `action-group` module of card: `[{type, text, value, click}]` | callback→`click:return` + `value`, link→`click:link` + `url` |
| Discord | `components[].components`: `[{label, style, custom_id \| url}]` | callback→`style:1` + `custom_id`, link→`style:5` + `url` |

#### Send Modifiers (Implemented in Each Adapter's Send Class)

General modifiers are implemented by **each adapter in their own Send class** (without modifying the framework base class):

- `.Keyboard(rows)`: Standard naming, accepts the generic rows structure in §5.2, internally generates the standard `keyboard`
  message segment (or directly converts to platform-native structure), handled uniformly by `Raw_ob12`
- `.Buttons(rows)`: Optional semantic alias, behavior is consistent
- **Backward Compatibility**: Directly pass through when platform-native structure is detected (no error, no conversion)
- Platform-native extension segments (e.g., `telegram_inline_keyboard`) continue to pass through, unaffected

```python
# Same code, any platform (each adapter provides modifier and conversion)
rows = [[{"label": "Like", "type": "callback", "data": "like:1"},
         {"label": "Homepage", "type": "link", "data": "https://example.com"}]]
await adapter.Send.To("group", gid).Keyboard(rows).Text("Please select")
```

> Adapter Compatibility List: QQBot / Telegram / Yunhu have implemented (modifier + standard segment conversion);
> New adapters can implement according to this document (see §7 Checklist).

### 5.3 Interaction Callback Events (After Button Click)

The events pushed by the platform after the user clicks a button **must** provide the following standard fields (detail_type can retain platform naming):

| Standard Field | Type | Required | Description |
|---------|------|------|------|
| `interaction_id` | str | Yes | ID of this interaction (can be used for response, such as spinning/loading) |
| `button_data` | str | Yes | Button return data (i.e., `data` in §5.2) |
| `button_label` | str | No | Button display text |
| `user_id` | str | Yes | Clicker |
| `message_id` | str | No | Message where the button is located |
| `group_id` / `channel_id` | str | No | Source session |

**detail_type Convention**: Retain existing platform naming (`qqbot_interaction` / `telegram_callback_query` /
`yunhu_a2ui_button`, etc.), but **standard fields must be complete**—modules can use `event.get("button_data")` to retrieve values across platforms.

**Recommended Event Extension Methods** (provided by adapter EventMixin):

```python
def get_button_data(self) -> str: ...     # button_data
def get_interaction_id(self) -> str: ...  # interaction_id
```

**Respond to Interaction** (according to platform capability): `adapter.reply_interaction(interaction_id, code=0)` (QQBot) /
`answerCallbackQuery` (Telegram), etc., with naming following the platform method family, not forcibly unified.

#### Platform Callback Event Mapping

| Platform | Native Event | detail_type | interaction_id Source | button_data Source |
|------|---------|-------------|--------------------|-----------------|
| Telegram | `callback_query` | `telegram_callback_query` (notice) | `callback_query.id` | `callback_query.data` |
| Yunhu | Button Click Event | `yunhu_button_click` / `yunhu_a2ui_button` | `buttonId` / `sourceComponentId` | `value` / `actionName` |
| QQBot | `INTERACTION_CREATE` | `qqbot_interaction` | `interaction.id` | `data.resolved.button_data` |
| Kook | Button Click Event | `kook_button_click` | `msg_id`+`value` | `value` |
| Discord | `INTERACTION_CREATE` | `discord_interaction` | `interaction.id` | `data.custom_id` |

### 5.4 select Dropdown Selection (Reserved)

```json
{
  "type": "select",
  "data": {
    "placeholder": "Please select",
    "options": [
      {"label": "Option A", "data": "opt:A"},
      {"label": "Option B", "data": "opt:B"}
    ],
    "min_values": 1,
    "max_values": 1
  }
}
```

Callback events reuse the fields from §5.3 (`button_data` = selected `data`, as a JSON array for multi-selection). The first platforms to implement: Discord (select menu), Telegram (keyboard switching). Platforms that do not implement this segment should degrade it to a text list in `alt_message`.

### 5.5 card Cards (Reserved, Postponed Standardization)

The card structure varies greatly (Kook full-function card module vs Yunhu html vs QQ markdown+keyboard),
not strongly standardized for now. It is recommended:

- Use `text` + `keyboard` combination to express rich text cards (sufficient for most scenarios)
- Continue using `{platform}_card` extension segments for full-function platform cards (e.g., `kook_card`)
- Wait for at least two platforms to have isomorphic card capabilities before reviewing and upgrading

---

## 6. Future Candidates (Roadmap)

The following capabilities have appeared or are expected to appear on ≥2 platforms and are being standardized in order of priority:

| Candidate | Platforms Involved | Priority | Notes |
|-----------|--------------------|----------|-------|
| select dropdown selection | Discord / Telegram | High | See the structural draft in §5.4 |
| Reactions (expressions/reactions) | QQBot / Telegram / Discord / Kook | High | Standardize actions and events on both sides |
| Group management actions (mute/kick/approve) | QQBot / Yunhu / OB11 | High | Most are already implemented as platform actions, awaiting extraction of standard signatures |
| Announcements/Boards | Yunhu / Telegram / Discord | Medium | `set_announcement`-like actions |
| File resource model (two-stage file_id) | All platforms | High (OB12 baseline) | `upload_file` / `get_file` and chunked action framework are available by default (`sdk.file` for local backend, `ep:`-prefixed id, quota / TTL / periodic cleanup already integrated); adapters declaring native file capabilities will be transparent; full lifecycle of resources (multi-backend / leasing / reference counting) will evolve later; direct file transmission cannot replace resource registration, see [API Action Standard §3.5](api-action-spec.md) |
| Cards | Kook / Yunhu | Low | Significant structural differences, see §5.5 |
| Forms | Yunhu | Low | Platform-specific, keep `{platform}_` prefix |
| Media transcoding/size detection | All platforms | Low | Implemented internally by adapters, not standardized externally |

## 7. Standard Checklist for New Adapter Developers

When developing a new adapter, follow this checklist for implementation (★ for must, others recommended):

- [ ] ★ Event conversion to OneBot12 standard structure, inherit `BaseConverter`
- [ ] ★ Support for standard message segment sending and receiving (text/image/mention/reply/keyboard...; media segments handled according to the grading and degradation ladder in [Send Method Specification §2.1](send-method-spec.md))
- [ ] ★ Implement `Raw_ob12` (including standard segment → platform structure conversion; standard `keyboard` segment must be done)
- [ ] ★ Return standard response structure (`make_response`/`make_error`)
- [ ] ★ Multi-account: `AccountConfigClass(BotAccountConfig)` + account parsing (account name / `bot_id` matching)
- [ ] ★ Send class inherits `BaseAdapter.Send`, uses `_apply_modifiers`/`send_context`
- [ ] ☆ Api DSL: Standard action mapping to platform API (see API Action Standard)
- [ ] ☆ Request DSL: Request event contains `request_id` + `accept/reject` (heterogeneous endpoint platforms retain request type context)
- [ ] ☆ Interaction Components: `keyboard` segment conversion + standard interaction callback fields + `.Keyboard()`/.Buttons() modifiers (implemented in adapter's Send class)
- [ ] ☆ EventMixin: `get_raw_event()` / `get_button_data()` and other platform extension methods
- [ ] ☆ Lifecycle tasks use `runtime.spawn_background`
- [ ] ☆ Configuration reading uses `self.cfg`
- [ ] ☆ Framework soft dependency: Do not declare hard dependency on ErisPulse + runtime version detection
- [ ] ☆ i18n: Multilingual configuration fields and logs
- [ ] ☆ platform-guide platform documentation + adapter repository platform-features.md

## 8. Related Documents

- See §2 Standard Map for standard documents for each domain.
- Framework built-in adapters can serve as reference implementations: QQBot (v5范式全量), OneBot11 (Api DSL mapping), Yunhu (BaseConverter + Web API extension).