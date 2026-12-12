# ErisPulse Documentation

ErisPulse is an event-driven, modular, asynchronous robot framework—write your business logic once and deploy it across platforms like QQ, Telegram, Kook, Yunhu, and more using adapters. The plugin system, hot-reloading, and a complete developer toolchain come out of the box.

> **First time using?** Start with the [5-minute quick start](quick-start.md) — a step-by-step guide from installation to running your first bot.

---

## Choose Your Path

Based on your goals, select the corresponding learning path. Each path is arranged from basic to advanced.

> [!IMPORTANT]
> **You don’t need to read all the documentation.** Most developers only need to read the **L1 Core Five** (about 1–2 hours) to independently develop 90% of features; the rest are reference materials for specific scenarios—read them when you encounter the corresponding needs. Each document starts with a note on "when you need to read this."
>
> **L1 Core Five**: [Module Development Introduction](developer-guide/modules/getting-started.md) → [Basic Concepts](getting-started/basic-concepts.md) → [Event Wrapper](developer-guide/modules/event-wrapper.md) → [Configuration File Explanation](user-guide/configuration.md) → [Exception Handling](advanced/errors.md)
>
> Adapter authors also need: [Adapter Development Introduction](developer-guide/adapters/getting-started.md) → [Event Converter](developer-guide/adapters/converter.md) → [SendDSL Detailed Explanation](developer-guide/adapters/send-dsl.md)

### I. I Want to Use a Bot

Get the bot running, install modules, and configure.

| Progress | Document | Description |
|----------|----------|-------------|
| **① Get Started** | [5-Minute Quick Start](quick-start.md) | Installation, initialization, and running — the only starting point |
| App Direct Install | [ErisPulse-App Client](ecosystem/app.md) | Official cross-platform client: run and manage directly on mobile / desktop with a graphical interface, no terminal required |
| ② In-depth | [Create Your First Bot](getting-started/first-bot.md) | Write your first command handler |
| ③ Concepts | [Basic Concepts](getting-started/basic-concepts.md) | Understand the design of adapters/modules/events |
| ④ Practical | [Common Task Examples](getting-started/common-tasks.md) | Storage, scheduled tasks, permission control |
| Reference | [Configuration File Explanation](user-guide/configuration.md) · [CLI Commands](user-guide/cli-reference.md) · [Deployment Guide](user-guide/deployment.md) · [Upgrade Migration Guide](user-guide/migration.md) · [FAQ](user-guide/faq.md) | Check migration actions before upgrading; check FAQ for troubleshooting |
| Reference | [Platform Features Guide](platform-guide/README.md) | Differences between platforms (Yunhu/QQ/Telegram…) |

### II. I Want to Develop Modules / Adapters

Write distributable extensions for ErisPulse.

| Type | Introduction | Advanced |
|------|--------------|----------|
| **Module Development** (Recommended) | [Module Development Introduction](developer-guide/modules/getting-started.md) | [Core Concepts](developer-guide/modules/core-concepts.md) · [Event Wrapper](developer-guide/modules/event-wrapper.md) · [Best Practices](developer-guide/modules/best-practices.md) |
| **Adapter Development** | [Adapter Development Introduction](developer-guide/adapters/getting-started.md) | [Core Concepts](developer-guide/adapters/core-concepts.md) · [SendDSL Detailed Explanation](developer-guide/adapters/send-dsl.md) · [Event Converter](developer-guide/adapters/converter.md) · [Best Practices](developer-guide/adapters/best-practices.md) |
| **Storage Driver Development** | [Storage Driver Development Introduction](developer-guide/drivers/getting-started.md) | [Core Concepts](developer-guide/drivers/core-concepts.md) · [Best Practices](developer-guide/drivers/best-practices.md) |
| **CLI Extension Development** | [CLI Extension Development Introduction](developer-guide/cli/getting-started.md) | [Core Concepts](developer-guide/cli/core-concepts.md) · [Best Practices](developer-guide/cli/best-practices.md) |
| **Technical Standards** | [Standards Overview](standards/README.md) | [OB12 Baseline and Extension Publishing Process](standards/standardization-guide.md) · [Session Types](standards/session-types.md) · [Event Conversion](standards/event-conversion.md) · [API Actions](standards/api-action-spec.md) · [Action Coverage Matrix](standards/action-coverage.md) · [Send Methods](standards/send-method-spec.md) · [API Response](standards/api-response.md) · [Request Actions](standards/request-action-spec.md) |
| **Testing and Debugging** | [Module Testing (ErisPulse-Testing)](developer-guide/testing.md) | Debugging the decision chain for "why a command wasn’t triggered" |
| **Publishing** | [Publishing and Module Store](developer-guide/publishing.md) | Publish your work to PyPI and the module store |

### III. I Want to Deeply Understand the Principles

Understand how the framework works internally. First, read the architecture and API reference, then use the table below to enter specific topics.

**Architecture and API Reference**

| Document | Description |
|----------|-------------|
| [Architecture Overview](architecture.md) | Visual chart: core architecture, initialization flow, event handling, lifecycle, module loading strategy (including `activate_on` event-driven lazy activation), local plugin folder and hot-reload architecture (supports all module sources) |
| [Event System](api-reference/event-system.md) | Complete API for five major event types |
| [Adapter System](api-reference/adapter-system.md) | Adapter registration, startup/stop, API calls |
| [Core Modules](api-reference/core-modules.md) | Basic capabilities such as Storage / Config / Logger / Router |

**L2 Must-Read (Essential for Production-Level Modules)**

| Document | Description |
|----------|-------------|
| [Scope](advanced/scope.md) | Three-dimensional scope control: module availability / event entry / outbound action restrictions (including method-level granular rules, binding inheritance merge) |
| [Ownership System](advanced/ownership.md) | Resource ownership and automatic recycling: owner context, full view of owned resources, unload cleanup sequence, design boundaries and module author guide |
| [Lifecycle Management](advanced/lifecycle.md) | Lifecycle event system: what to do when modules/adapters are loaded, unloaded, reloaded, or disabled |
| [Interaction Session System](advanced/interaction.md) | Full explanation of wait_reply, session timers (remind/escalate), multi-path waiting (select), session mutual exclusion leases, inbox, message transactions, and trace linkage |

**Grouped by Scenario (Read as Needed)**

| Group | Document | Pitfalls if the first document is not understood |
|-------|----------|-----------------------------------------------|
| Running and Startup | [Startup Process and Manual Control](advanced/startup.md) · [Lazy Loading](advanced/lazy-loading.md) | Not understanding the startup chain (Finder / Loader / Manager / Router), module loading failures result in staring at logs |
| Communication and Connection | [Inter-Module Communication](advanced/module-communication.md) · [Connection Pool and Broadcast](advanced/connections.md) · [Routing System](advanced/router.md) | Not understanding service contracts (`meta.services` whitelist), cross-module `module.call` will be rejected by `ServiceNotProvidedError` without knowing the reason |
| Data Storage | [Storage Backends](advanced/storage-backends.md) · [SQL Builder](advanced/sql-builder.md) · [Network Client](advanced/client.md) | Not understanding the semantics of connection failure cooling period, database jitter may be mistaken for "framework failure" (actual is storage operation failure, automatic reconnection after cooling) |
| Message and Conversation | [Conversation Multi-turn Dialogue](advanced/conversation.md) · [Session Inbox](advanced/transcript.md) · [Event Records](advanced/records.md) · [MessageBuilder](advanced/message-builder.md) · [Internationalization](advanced/i18n.md) | Not understanding session mutual exclusion leases, two modules waiting for the same user reply will kick each other out |
| Performance Monitoring | [Performance Benchmarking and Tuning](advanced/performance.md) | Not checking baseline numbers before deployment, capacity planning relies on guesswork; not doing regression comparisons after upgrade, performance degradation goes unnoticed |
| Shadow and Gray Release | [Shadow Modules and Gray Promotion](advanced/shadow.md) | Not understanding five isolation gates before early promotion, shadow's outbound messages will leak to real users |

**Concept Relationship Summary Table**

When unclear which subsystem manages what, refer to this table:

| Subsystem | Answers What Question | One-Sentence Mnemonic |
|-----------|------------------------|-----------------------|
| [Communication](advanced/module-communication.md) (module-communication) | How do modules call each other, and how to send events to specific modules? | Use `module.call` for cross-module calls; only whitelisted methods can be called if the other party declares `meta.services` |
| [Permissions](advanced/scope.md) (scope) | Who can use this module, who can trigger events, and what actions can be performed? | Three gates—module binding, identity entry, and outbound restrictions—all determined by user configuration |
| [Ownership](advanced/ownership.md) (ownership) | After module unloading, where do its connections, timers, and subscriptions go? | Whoever registers is the owner; unloading means recycling, leaving no dangling resources |
| [Lazy Loading and Dormancy](advanced/lazy-loading.md) (lazy-loading) | When does a module actually load, and where does it go when idle? | `activate_on` wakes up only when used; `dormant_after` puts it to sleep when idle |
| [Interaction](advanced/interaction.md) (interaction) | How to wait for the user’s next reply, and how to write multi-turn collection? | `wait_reply` waits for one reply; `.got()` chains collect multiple replies, leases ensure no conflicts |
| [Shadow and Gray Release](advanced/shadow.md) (shadow) | How can a new module run in a trial without affecting production? | Shadow receives copies, outbound messages are only logged; `promote` is confirmed by humans before promotion |
| [Storage](advanced/storage-backends.md) (storage-backends) | Where is data stored, and how to switch backends? | Same storage API, switch between sqlite / mysql / postgres via configuration |

### IV. Ecosystem and Official Clients

Official clients + on-demand installed, plug-and-play ecosystem modules (none are built-in features of the framework).

| Document | Description |
|----------|-------------|
| [Ecosystem Overview](ecosystem/README.md) | How to install ecosystem modules, and why these are not built-in features |
| [ErisPulse-QvQChat](ecosystem/qvqchat.md) | General-purpose intelligent agent module: tool loops / MCP / long-term memory / knowledge base; modules declaring services automatically become AI tools |
| [ErisPulse-ApiMCP](ecosystem/apimcp.md) | Expose the robot as an MCP tool, allowing AI clients like Claude to directly control it |
| [ErisPulse-App](ecosystem/app.md) | Official cross-platform client (Android / Windows / Linux / macOS): native interface to manage multiple instances; **run directly on mobile**, desktop tray icon always present |
| [ErisPulse Workbench](ecosystem/workbench.md) | Unified account center: module indexing and authentication, `plugin-xxx.erisdev.com` hosting domain, access tokens and OAuth login integration (online service, no installation required) |
| [ErisPulse-Dashboard](ecosystem/dashboard.md) | Web management panel + window registration API (modules can register custom pages to the sidebar) |
| [ErisPulse-Cron](ecosystem/cron.md) | Scheduled task module: one-time / interval / Cron expressions, callback parameters, SQLite persistence, other modules can host scheduled callbacks |
| [ErisPulse-Takumi](ecosystem/takumi.md) | Image rendering (HTML / node tree / SVG / animation, built-in Chinese and English fonts) |

### V. I Want to Contribute to ErisPulse

Make the framework better

| Document | Description |
|----------|-------------|
| [Contribute to ErisPulse](contributing/README.md) | Overview of contribution methods: documentation / i18n / Bug / module / adapter |
| [First Contribution](contributing/first-contribution.md) | From fork to submitting a PR |

---

## Advanced Feature Version Quick Reference

When making version compatibility judgments or taking over an old project and wanting to know "which version introduced this capability," refer to this table (based on the [CHANGELOG.md](https://github.com/ErisPulse/ErisPulse/blob/main/CHANGELOG.md) entries in the repository root).

| Version | Introduced Capabilities |
|---------|-------------------------|
| **2.7** | Production-ready base: OneBot12 standardized base class (`ApiDSL` / `BaseConverter`), systematic configuration hot-update, graceful shutdown and SIGTERM/SIGHUP signal handling, environment variable configuration override, lifecycle callback hooks, web stack lazy loading; 2.7.1 fixes configuration write reliability and GC generational governance |
| **2.8** | Permission and communication backbone: three-dimensional scope system (scope), interaction session infrastructure (leases/checkpoints/message transactions/session inbox transcript), inter-module RPC protocol (`module.call` / `meta.services` service contract / directed event emit(to=)), asynchronous storage with multiple backends (sqlite / mysql / postgres, connection failure does not block the framework), ownership cleanup, configuration comment preservation; subsequent 2.8.x versions refine CLI scaffolding, subcommands, etc. |
| **2.9** | "Module Development Experience" mainline (EPRFC-2026-001): declarative command parameters (`args=` / `options=`) and command governance (`cooldown=` / `rate_limit=`), unified dependency injection (`Depends`), middleware event veto power, built-in ORM (automatic migration + relationship mapping), shadow module gray promotion, distribution decision chain tracking and diagnostic troubleshooting, official support for Python 3.14 |
| **2.10** | "Connections as first-class resources" (`connections` registry: broadcast / business groups / cross-module transfer reuse / automatic cleanup on unload), root import contract (common APIs fully accessible via `from ErisPulse import`), complete ownership system, runtime override of inbox retention policies; 2.10.2 adapter local plugin directory (`plugins/`) + `epsdk create pack` + tomlclass lossless configuration write |
| **2.11** (dev) | "Edit code → see effect" development loop: default full hot-reload semantics (syntax pre-check + code identity verification + cascading re-import of dependents), lazy loading and dormancy (`dormant_after`), adapter code-level hot-reload (`sdk.adapter.reload`), `.got()` command flow syntax sugar, `epsdk stop` / `restart` runtime control |
| **2.12** (dev) | Lifecycle governance and operability: nested lifecycle (`ownership.nest()`), fine-grained hot-reload (single module/single adapter determination, framework source changes trigger process restart), background task pending queue, event distribution chain account auto-binding (`send_context` / `api_context` / `request_context` unified口径, multi-account modules require zero changes), cross-account duplicate handling (`framework.cross_account_policy`), shadow module whl ingestion and persistent promotion loop, containerized `epsdk restart` soft restart within process, `SendDSL.Location()` |

## Development Methods

ErisPulse supports two development methods:

- **Module Development (Recommended)**: Create a separate module package, install it via package manager, suitable for distribution and management.
- **Embedded Development**: Write handlers directly in the project, suitable for rapid prototyping. See [Quick Start](quick-start.md).

## Other

- [Documentation Style Guide](styleguide/docstring.md) — Writing guidelines when contributing documentation
- [Contribute to ErisPulse](contributing/README.md) — Entry point for project collaboration
- [AI-Assisted Development](ai-support/README.md) — Project prompts for AI programming assistants

## Get Help

- GitHub Repository: [https://github.com/ErisPulse/ErisPulse](https://github.com/ErisPulse/ErisPulse)
- Issue Reporting: Submit an Issue
- Technical Discussion: View Discussions

## Related Links

- [OneBot12 Standard](https://12.onebot.dev/)
- [Yunhu Official Documentation](https://www.yhchat.com/document/)
- [Telegram Bot API](https://core.telegram.org/bots/api)