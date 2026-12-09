# ErisPulse Documentation

ErisPulse is an event-driven, modular, asynchronous robot framework—write your business logic once, deploy to multiple platforms like QQ, Telegram, Kook, Yunhu, etc. via adapters, with a plugin system, hot reload, and a complete developer toolchain included out of the box.

> **First time using?** Go straight to [5-minute Quick Start](quick-start.md) — from installation to running your first robot, one-stop guide.

---

## Choose Your Path

Based on your goals, select the corresponding learning path. Each path is arranged from basic to advanced.

> [!IMPORTANT]
> **You don't need to read all the documentation.** Most developers can independently develop 90% of features just by reading the **L1 Core Five** (about 1–2 hours). The rest are optional reference materials for specific scenarios—refer to them when needed, with each document's beginning indicating "when to read this."
>
> **L1 Core Five:** [Module Development Getting Started](developer-guide/modules/getting-started.md) → [Basic Concepts](getting-started/basic-concepts.md) → [Event Wrapper](developer-guide/modules/event-wrapper.md) → [Configuration File Guide](user-guide/configuration.md) → [Exception Handling](advanced/errors.md)
>
> Adapter authors also need: [Adapter Development Getting Started](developer-guide/adapters/getting-started.md) → [Event Converter](developer-guide/adapters/converter.md) → [SendDSL Guide](developer-guide/adapters/send-dsl.md)

### I. I Want to Use a Robot

Get the robot up and running, install modules, and configure.

| Progress | Document | Description |
|----------|----------|-------------|
| **① Getting Started** | [5-minute Quick Start](quick-start.md) | Install, initialize, run — the only starting point |
| App Direct Install | [ErisPulse-App Client](ecosystem/app.md) | Official cross-platform client: run and manage directly via mobile/PC GUI, no terminal needed |
| ② Deep Dive | [Create Your First Robot](getting-started/first-bot.md) | Write your first command handler |
| ③ Concepts | [Basic Concepts](getting-started/basic-concepts.md) | Understand adapter/module/event design |
| ④ Practical | [Common Tasks Examples](getting-started/common-tasks.md) | Storage, scheduled tasks, permission control |
| Reference | [Configuration File Guide](user-guide/configuration.md) · [CLI Commands](user-guide/cli-reference.md) · [Deployment Guide](user-guide/deployment.md) · [Upgrade Migration Guide](user-guide/migration.md) · [FAQ](user-guide/faq.md) | Check migration steps before upgrading; check FAQ for troubleshooting |
| Reference | [Platform Features Guide](platform-guide/README.md) | Differences between platforms (Yunhu/QQ/Telegram…) |
| Selection | [Selection Guide](showcase/README.md) | Comparison and migration with NoneBot2 / AstrBot / LangBot |

### II. I Want to Develop Modules / Adapters

Write distributable extensions for ErisPulse.

| Type | Getting Started | Advanced |
|------|-----------------|----------|
| **Module Development** (Recommended) | [Module Development Getting Started](developer-guide/modules/getting-started.md) | [Core Concepts](developer-guide/modules/core-concepts.md) · [Event Wrapper](developer-guide/modules/event-wrapper.md) · [Best Practices](developer-guide/modules/best-practices.md) |
| **Adapter Development** | [Adapter Development Getting Started](developer-guide/adapters/getting-started.md) | [Core Concepts](developer-guide/adapters/core-concepts.md) · [SendDSL Guide](developer-guide/adapters/send-dsl.md) · [Event Converter](developer-guide/adapters/converter.md) · [Best Practices](developer-guide/adapters/best-practices.md) |
| **Technical Standards** | [Standards Overview](standards/README.md) | [OB12 Baseline and Extension Release Process](standards/standardization-guide.md) · [Session Types](standards/session-types.md) · [Event Conversion](standards/event-conversion.md) · [API Actions](standards/api-action-spec.md) · [Send Methods](standards/send-method-spec.md) · [API Responses](standards/api-response.md) · [Request Actions](standards/request-action-spec.md) |
| **Testing and Debugging** | [Module Testing (ErisPulse-Testing)](developer-guide/testing.md) | Debugging the decision chain for "why a command didn't trigger" |
| **Publishing** | [Publishing and Module Store](developer-guide/publishing.md) | Publish your work to PyPI and the module store |

### III. I Want to Deeply Understand the Principles

Understand how the framework works internally. Start with the architecture and API reference, then follow the table below to enter specific topics.

**Architecture and API Reference**

| Document | Description |
|----------|-------------|
| [Architecture Overview](architecture.md) | Visual chart: core architecture, initialization flow, event handling, lifecycle, module loading strategy (including `activate_on` event-driven lazy activation), local plugin folder and hot reload architecture (supports all module sources) |
| [Event System](api-reference/event-system.md) | Complete API for five major event types |
| [Adapter System](api-reference/adapter-system.md) | Adapter registration, startup/shutdown, API calls |
| [Core Modules](api-reference/core-modules.md) | Basic capabilities such as Storage / Config / Logger / Router |

**L2 Must-read (Essential for production-grade modules)**

| Document | Description |
|----------|-------------|
| [Scope](advanced/scope.md) | Three-dimensional scope control: module availability / event access / outbound action restrictions (including method-level fine-grained rules, binding inheritance merge) |
| [Ownership System](advanced/ownership.md) | Resource ownership and automatic cleanup: owner context, full view of owned resources, unload cleanup sequence, design boundaries, and module author guide |
| [Lifecycle Management](advanced/lifecycle.md) | Lifecycle event system: what to do when modules/adapters are loaded, unloaded, reloaded, or disabled |
| [Interaction Session System](advanced/interaction.md) | Full explanation of wait_reply, session timers (remind/escalate), multi-path waiting (select), session mutual exclusive leases, inbox, message transactions, and trace links |

**Grouped by Scenario (Read as Needed)**

| Group | Document | Pitfalls if you don't understand the first document |
|-------|----------|-----------------------------------------------------|
| Running and Startup | [Startup Process and Manual Control](advanced/startup.md) · [Lazy Loading](advanced/lazy-loading.md) | Without understanding the startup chain (Finder / Loader / Manager / Router), you can only stare at the logs when module loading fails |
| Communication and Connection | [Inter-Module Communication](advanced/module-communication.md) · [Connection Pools and Broadcasting](advanced/connections.md) · [Routing System](advanced/router.md) | Without understanding service contracts (`meta.services` whitelist), cross-module `module.call` will be rejected by `ServiceNotProvidedError` without knowing the reason |
| Data Storage | [Storage Backends](advanced/storage-backends.md) · [SQL Builder](advanced/sql-builder.md) · [Network Clients](advanced/client.md) | Without understanding the semantics of connection failure cooling periods, you may mistakenly believe the framework has crashed during database jitter (actually storage operations fail quickly, then automatically reconnect after cooling) |
| Message and Conversation | [Conversation Multi-turn Dialogue](advanced/conversation.md) · [Session Inbox](advanced/transcript.md) · [Event Records](advanced/records.md) · [MessageBuilder](advanced/message-builder.md) · [Internationalization](advanced/i18n.md) | Without understanding session mutual exclusive leases, two modules waiting for the same user reply will kick each other out |
| Performance Monitoring | [Performance Benchmarks and Tuning](advanced/performance.md) | Without checking baseline numbers before deployment, capacity planning is all guesswork; without doing regression comparisons after upgrades, performance degradation won't be noticed |
| Shadow and Gray Release | [Shadow Modules and Gray Promotion](advanced/shadow.md) | Without understanding the five isolation gates before promotion, shadow module outbound messages will leak to real users |

**Concept Relationship Table**

When you can't distinguish which subsystem manages what, refer to this table:

| Subsystem | Answers What Question | One-Sentence Mnemonic |
|-----------|------------------------|-----------------------|
| [Communication](advanced/module-communication.md) (module-communication) | How do modules call each other, and how to send events to specific modules? | Cross-module calls use `module.call`; if the other party declares `meta.services`, only methods on the whitelist can be called |
| [Scope](advanced/scope.md) (scope) | Who can use this module, who can trigger events, and what actions can be executed? | Three gates—module binding, identity access, and outbound restrictions—all determined by user configuration |
| [Ownership](advanced/ownership.md) (ownership) | Where do connections, timers, and subscriptions go after a module is unloaded? | Whoever registers is the owner; unloading means automatic cleanup, leaving no dangling resources |
| [Lazy Loading and Dormancy](advanced/lazy-loading.md) (lazy-loading) | When does a module actually load, and where does it go when idle? | `activate_on` wakes up only when used; `dormant_after` puts it to sleep when idle |
| [Interaction](advanced/interaction.md) (interaction) | How to wait for the user's next reply, and how to write multi-turn collection? | `wait_reply` waits for one reply; `.got()` chains collect multiple, leases ensure no conflicts |
| [Shadow and Gray Release](advanced/shadow.md) (shadow) | How can a new module run in a trial mode without affecting production? | Shadows receive copies, outbound messages are recorded only; `promote` is confirmed by humans before promotion |
| [Storage](advanced/storage-backends.md) (storage-backends) | Where is data stored, and how to switch backends? | Same storage API, sqlite / mysql / postgres can be switched via configuration |

### IV. Ecosystem and Official Clients

Official clients + ecosystem modules installed as needed (not built-in features).

| Document | Description |
|----------|-------------|
| [Ecosystem Overview](ecosystem/README.md) | How to install ecosystem modules, and why these are not built-in features |
| [ErisPulse-QvQChat](ecosystem/qvqchat.md) | General-purpose intelligent agent module: tool loops / MCP / long-term memory / knowledge base; modules declaring services automatically become AI tools |
| [ErisPulse-ApiMCP](ecosystem/apimcp.md) | Expose the robot as an MCP tool in reverse, allowing AI clients like Claude to directly control it |
| [ErisPulse-App](ecosystem/app.md) | Official cross-platform client (Android / Windows / Linux / macOS): native interface to manage multiple instances, **run directly on mobile**, desktop tray icon |
| [ErisPulse Workbench](ecosystem/workbench.md) | Unified account center: module listing and authentication, `plugin-xxx.erisdev.com` hosting domain, access tokens and OAuth login integration (online service, no installation required) |
| [ErisPulse Dashboard](ecosystem/dashboard.md) | Web management panel + view registration API (modules can register custom pages to the sidebar) |
| [ErisPulse-Cron](ecosystem/cron.md) | Scheduled task module: one-time / interval / Cron expression, callback parameters, SQLite persistence, other modules can host scheduled callbacks |
| [ErisPulse-Takumi](ecosystem/takumi.md) | Image rendering (HTML / node tree / SVG / animation, built-in Chinese and English fonts) |

### V. I Want to Contribute to ErisPulse

Make the framework better

| Document | Description |
|----------|-------------|
| [Contributing to ErisPulse](contributing/README.md) | Overview of contribution methods: documentation / i18n / Bug / module / adapter |
| [First Contribution](contributing/first-contribution.md) | From fork to submitting a PR |

---

## Advanced Features Version Quick Reference

When doing version compatibility checks or taking over an old project to determine "which version introduced this capability," refer to this table (based on the [CHANGELOG.md](https://github.com/ErisPulse/ErisPulse/blob/main/CHANGELOG.md) entries in the repository root).

| Version | Introduced Capabilities |
|---------|-------------------------|
| **2.7** | Production-ready base: OneBot12 standardized base class (`ApiDSL` / `BaseConverter`), systematic configuration hot update, graceful shutdown with SIGTERM/SIGHUP signal handling, environment variable configuration override, lifecycle callback hooks, Web stack lazy loading; 2.7.1 adds configuration write reliability and GC generation governance |
| **2.8** | Permission and communication framework: three-dimensional scope system (`scope`), interaction session infrastructure (leases/checkpoints/message transactions/session inbox transcript), inter-module RPC protocol (`module.call` / `meta.services` service contract / directed event emit(to=)), multi-backend asynchronous storage (sqlite / mysql / postgres, connection failures don't block the framework), ownership cleanup, configuration comment retention; 2.8.x subsequent versions refine CLI scaffolding, subcommands, etc. |
| **2.9** | "Module Development Experience" mainline (EPRFC-2026-001): declarative command parameters (`args=` / `options=`) and command governance (`cooldown=` / `rate_limit=`), unified dependency injection (`Depends`), middleware event veto power, built-in ORM (automatic migration + relationship mapping), shadow module gray promotion, distribution decision chain tracing and troubleshooting diagnosis, official support for Python 3.14 |
| **2.10** | Connection as a first-class resource (`connections` registry: broadcast / business groups / cross-module transfer reuse / automatic cleanup on unload), root import contract (common APIs all available via `from ErisPulse import`), ownership system completion, inbox retention policy runtime override; 2.10.2 adapter local plugin directory (`plugins/`) + `epsdk create pack` + tomlclass lossless configuration write |
| **2.11** (dev) | "Code change → see effect" development loop: default full hot reload semantics (syntax pre-check + code identity verification + cascading re-import of dependents), lazy loading and dormancy (`dormant_after`), adapter code-level hot reload (`sdk.adapter.reload`), `.got()` command flow syntax sugar, `epsdk stop` / `restart` runtime control |
| **2.12** (dev) | Lifecycle governance and operability: nested lifecycle (`ownership.nest()`), fine-grained hot reload (single module/single adapter determination, framework source changes trigger process restart), background task pending queue, event dispatch chain account auto-binding (`send_context` / `api_context` / `request_context` same口径, multi-account modules zero changes), cross-account duplicate processing association (`framework.cross_account_policy`), shadow module whl ingestion and persistent promotion loop, container `epsdk restart` soft restart in-process, `SendDSL.Location()` |

## Development Methods

ErisPulse supports two development methods:

- **Module Development (Recommended):** Create a separate module package, install via package manager, convenient for distribution and management.
- **Embedded Development:** Write handlers directly in the project, suitable for rapid prototyping. See [Quick Start](quick-start.md).

## Other

- [Documentation Style Guide](styleguide/docstring.md) — Writing guidelines when contributing documentation
- [Contributing to ErisPulse](contributing/README.md) — Entry point for project collaboration
- [AI-Assisted Development](ai-support/README.md) — Project prompts for AI programming assistants

## Get Help

- GitHub Repository: [https://github.com/ErisPulse/ErisPulse](https://github.com/ErisPulse/ErisPulse)
- Issue Reporting: Submit an Issue
- Technical Discussion: View Discussions

## Related Links

- [OneBot12 Standard](https://12.onebot.dev/)
- [Yunhu Official Documentation](https://www.yhchat.com/document/)
- [Telegram Bot API](https://core.telegram.org/bots/api)