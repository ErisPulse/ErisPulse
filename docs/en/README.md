# ErisPulse Documentation

ErisPulse is an event-driven, modular, asynchronous robot framework—write your business logic once and deploy it across platforms like QQ, Telegram, Kook, Yunhu, and more via adapters. The plugin system, hot reload, and a full developer toolchain are ready to use out of the box.

> **First time using?** Go straight to the [5-minute quick start](quick-start.md) — from installation to running your first robot, all in one go.

---

## Choose Your Path

Based on your goals, choose the corresponding learning path. Each path is arranged from basic to advanced.

> [!IMPORTANT]
> **You don't need to read all the documentation.** Most developers only need to read the **L1 Core Five** (about 1–2 hours) to independently develop 90% of the features; the rest are optional reference materials for specific scenarios—just refer to them when you encounter the corresponding needs. Each document starts with a note indicating "When to read this."
>
> **L1 Core Five:** [Module Development Introduction](developer-guide/modules/getting-started.md) → [Basic Concepts](getting-started/basic-concepts.md) → [Event Wrapper](developer-guide/modules/event-wrapper.md) → [Configuration File Guide](user-guide/configuration.md) → [Exception Handling](advanced/errors.md)
>
> Adapter authors also need: [Adapter Development Introduction](developer-guide/adapters/getting-started.md) → [Event Converter](developer-guide/adapters/converter.md) → [SendDSL Detailed Guide](developer-guide/adapters/send-dsl.md)

### I. I Want to Use a Robot

Get the robot running, install modules, and configure settings.

| Progress | Document | Description |
|----------|----------|-------------|
| **① Get Started** | [5-Minute Quick Start](quick-start.md) | Install, initialize, and run — the only entry point |
| Direct Install | [ErisPulse-App Client](ecosystem/app.md) | Official cross-platform client: run and manage directly via mobile / computer GUI, no terminal required |
| ② Go Deeper | [Create Your First Robot](getting-started/first-bot.md) | Write your first command handler |
| ③ Concepts | [Basic Concepts](getting-started/basic-concepts.md) | Understand the design of adapters/modules/events |
| ④ Practical | [Common Task Examples](getting-started/common-tasks.md) | Storage, scheduled tasks, permission control |
| References | [Configuration File Guide](user-guide/configuration.md) · [CLI Commands](user-guide/cli-reference.md) · [Deployment Guide](user-guide/deployment.md) · [Upgrade Migration Guide](user-guide/migration.md) · [FAQ](user-guide/faq.md) | Check migration actions before upgrading; check FAQ for troubleshooting |
| References | [Platform Features Guide](platform-guide/README.md) | Differences among platforms (Yunhu/QQ/Telegram…) |
| Selection | [Selection Guide](showcase/README.md) | Comparison and migration with NoneBot2 / AstrBot / LangBot |

### II. I Want to Develop Modules / Adapters

Write distributable extensions for ErisPulse.

| Type | Introduction | Advanced |
|------|--------------|----------|
| **Module Development** (Recommended) | [Module Development Introduction](developer-guide/modules/getting-started.md) | [Core Concepts](developer-guide/modules/core-concepts.md) · [Event Wrapper](developer-guide/modules/event-wrapper.md) · [Best Practices](developer-guide/modules/best-practices.md) |
| **Adapter Development** | [Adapter Development Introduction](developer-guide/adapters/getting-started.md) | [Core Concepts](developer-guide/adapters/core-concepts.md) · [SendDSL Detailed Guide](developer-guide/adapters/send-dsl.md) · [Event Converter](developer-guide/adapters/converter.md) · [Best Practices](developer-guide/adapters/best-practices.md) |
| **Storage Driver Development** | [Storage Driver Development Introduction](developer-guide/drivers/getting-started.md) | [Core Concepts](developer-guide/drivers/core-concepts.md) · [Best Practices](developer-guide/drivers/best-practices.md) |
| **CLI Extension Development** | [CLI Extension Development Introduction](developer-guide/cli/getting-started.md) | [Core Concepts](developer-guide/cli/core-concepts.md) · [Best Practices](developer-guide/cli/best-practices.md) |
| **Technical Standards** | [Standards Overview](standards/README.md) | [OB12 Baseline and Extension Release Process](standards/standardization-guide.md) · [Session Types](standards/session-types.md) · [Event Conversion](standards/event-conversion.md) · [API Actions](standards/api-action-spec.md) · [Action Coverage Comparison](standards/action-coverage.md) · [Send Methods](standards/send-method-spec.md) · [API Responses](standards/api-response.md) · [Request Actions](standards/request-action-spec.md) |
| **Testing & Debugging** | [Module Testing (ErisPulse-Testing)](developer-guide/testing.md) | Debugging decision chains for "why didn't the command trigger" |
| **Publishing** | [Publishing & Module Store](developer-guide/publishing.md) | Publish your work to PyPI and the module store |

### III. I Want to Deeply Understand the Principles

Understand how the framework works internally. First read the architecture and API reference, then use the table below to enter specialized topics.

**Architecture and API Reference**

| Document | Description |
|----------|-------------|
| [Architecture Overview](architecture.md) | Visual chart: core architecture, initialization process, event handling, lifecycle, module loading strategies (including `activate_on` event-driven lazy activation), local plugin folder and hot reload architecture (supports all module sources) |
| [Event System](api-reference/event-system.md) | Complete API for five major event types |
| [Adapter System](api-reference/adapter-system.md) | Adapter registration, startup/stop, API calls |
| [Core Modules](api-reference/core-modules.md) | Basic capabilities such as Storage / Config / Logger / Router |

**L2 Must-Read (Essential for Production-Level Modules)**

| Document | Description |
|----------|-------------|
| [Scope](advanced/scope.md) | Three-dimensional scope control: module availability / event access / outbound action restrictions (including method-level fine-grained rules, binding inheritance merge) |
| [Ownership System](advanced/ownership.md) | Resource ownership and automatic recycling: owner context, full view of owned resources, unload cleanup sequence, design boundaries, and module author guide |
| [Lifecycle Management](advanced/lifecycle.md) | Lifecycle event system: what to do when modules/adapters are loaded, unloaded, reloaded, or disabled |
| [Interaction Session System](advanced/interaction.md) | Full explanation of wait_reply, session timers (remind/escalate), multi-path waiting (select), session mutual exclusion leases, inbox, message transactions, and trace links |

**Grouped by Scenario (Read as Needed)**

| Group | Document | Pitfalls if you don't understand the first document |
|-------|--------|-------------------------|
| Startup & Operation | [Startup Process and Manual Control](advanced/startup.md) · [Lazy Loading](advanced/lazy-loading.md) | Not understanding the startup chain (Finder / Loader / Manager / Router) leaves you staring at logs when module loading fails |
| Communication | [Inter-Module Communication](advanced/module-communication.md) · [Connection Pool & Broadcasting](advanced/connections.md) · [Routing System](advanced/router.md) | Not understanding service contracts (`meta.services`) white list causes `ServiceNotProvidedError` when calling `module.call` across modules without knowing why |
| Data Storage | [Storage Backends](advanced/storage-backends.md) · [SQL Builder](advanced/sql-builder.md) · [Network Client](advanced/client.md) | Not understanding the semantics of connection failure cooling periods leads to mistakenly thinking the framework crashed when the database is unstable (actually storage operations fail quickly, then automatically reconnect after cooling) |
| Message Conversation | [Conversation Multi-turn Dialogue](advanced/conversation.md) · [Session Inbox](advanced/transcript.md) · [Event Ledger](advanced/records.md) · [MessageBuilder](advanced/message-builder.md) · [Internationalization](advanced/i18n.md) | Not understanding session mutual exclusion leases causes two modules waiting for the same user's reply to kick each other off |
| Performance Monitoring | [Performance Benchmarking and Tuning](advanced/performance.md) | Not looking at benchmark numbers before deployment leads to capacity planning by guesswork; not doing regression comparisons after upgrades leads to undetected performance degradation |
| Shadow Gray Release | [Shadow Modules and Gray Promotion](advanced/shadow.md) | Not understanding five isolation gates before early promotion causes shadow module outbound messages to leak into real users |

**Concept Relationship Table**

When confused about which subsystem manages what, use this table to match:

| Subsystem | Answers What Questions | One-Sentence Mnemonic |
|-----------|------------------------|-----------------------|
| [Communication](advanced/module-communication.md) (module-communication) | How do modules call each other and send events? | Cross-module use `module.call`; if the other side declares `meta.services`, only methods on the whitelist can be called |
| [Scope](advanced/scope.md) (scope) | Who can use this module, trigger events, and execute actions? | Three gates—module binding, identity access, outbound restrictions—all determined by user configuration |
| [Ownership](advanced/ownership.md) (ownership) | After module unloading, where do its connections, timers, and subscriptions go? | Whoever registers owns, unloading recycles, no dangling resources remain |
| [Lazy Loading and Dormancy](advanced/lazy-loading.md) (lazy-loading) | When does a module load and where does it go when idle? | Wakes up when `activate_on` is used; goes dormant when `dormant_after` is idle |
| [Interaction](advanced/interaction.md) (interaction) | How to wait for the user's next reply and write multi-turn collection? | `wait_reply` waits for one message; `.got()` chains collect multiple turns; leases ensure no conflicts |
| [Shadow Gray Release](advanced/shadow.md) (shadow) | How can a new module run in parallel without affecting production? | Shadow receives copies, outbound only logs; `promote` is confirmed by humans before promotion |
| [Storage](advanced/storage-backends.md) (storage-backends) | Where is data stored and how to switch backends? | Same storage API, switch sqlite / mysql / postgres via configuration |

### IV. Ecosystem & Official Clients

Official clients + ecosystem modules that can be installed as needed (not built-in features of the framework).

| Document | Description |
|----------|-------------|
| [Ecosystem Overview](ecosystem/README.md) | How to install ecosystem modules and why these are not built-in features |
| [ErisPulse-QvQChat](ecosystem/qvqchat.md) | General-purpose intelligent agent module: tool loops / MCP / long-term memory / knowledge base; modules declaring services automatically become AI tools |
| [ErisPulse-ApiMCP](ecosystem/apimcp.md) | Expose the robot as an MCP tool in reverse, allowing AI clients like Claude to directly control it |
| [ErisPulse-App](ecosystem/app.md) | Official cross-platform client (Android / Windows / Linux / macOS): native interface to manage multiple instances, **run directly on mobile**, desktop tray icon |
| [ErisPulse Workbench](ecosystem/workbench.md) | Unified account center: module collection and authentication, `plugin-xxx.erisdev.com` hosting domain, access tokens and OAuth login integration (online service, no installation required) |
| [ErisPulse-Dashboard](ecosystem/dashboard.md) | Web management panel + window registration API (modules can register custom pages in the sidebar) |
| [ErisPulse-Cron](ecosystem/cron.md) | Scheduled task module: one-time / interval / Cron expressions, callback parameters, SQLite persistence, other modules can host scheduled callbacks |
| [ErisPulse-Takumi](ecosystem/takumi.md) | Image rendering (HTML / node tree / SVG / animation, built-in Chinese and English fonts) |

### V. I Want to Contribute to ErisPulse

Make the framework better

| Document | Description |
|----------|-------------|
| [Contribute to ErisPulse](contributing/README.md) | Overview of contribution methods: documentation / i18n / bugs / modules / adapters |
| [First Contribution](contributing/first-contribution.md) | From fork to submitting a PR |

---

## Advanced Features Version Quick Reference

For version compatibility checks or when taking over an old project to find out "which version introduced this capability," use this table (based on the [CHANGELOG.md](https://github.com/ErisPulse/ErisPulse/blob/main/CHANGELOG.md) entries in the repository root).

| Version | Introduced Capabilities |
|---------|-------------------------|
| **2.7** | Production-ready foundation: OneBot12 standardized base class (`ApiDSL` / `BaseConverter`), systematic configuration hot update, graceful shutdown and SIGTERM/SIGHUP signal handling, environment variable configuration override, lifecycle callback hooks, Web stack lazy loading; 2.7.1 fixes configuration write reliability and GC generation governance |
| **2.8** | Permission and communication framework: Three-dimensional scope system (`scope`), interaction session infrastructure (leases / checkpoints / message transactions / session inbox transcript), inter-module RPC protocol (`module.call` / `meta.services` service contract / directed event emit(to=)), multi-backend asynchronous storage (sqlite / mysql / postgres, connection failures don't block the framework), ownership cleanup, configuration comment retention; subsequent 2.8.x versions refine CLI scaffolding, subcommands, etc. |
| **2.9** | "Module Development Experience" mainline (EPRFC-2026-001): Declarative command parameters (`args=` / `options=`) and command governance (`cooldown=` / `rate_limit=`), unified dependency injection (`Depends`), middleware event veto, built-in ORM (automatic migration + relationship mapping), shadow module gray promotion, distribution decision chain tracing and diagnostic troubleshooting, official support for Python 3.14 |
| **2.10** | "Connections as First-Class Resources" (`connections` registry: broadcast / business groups / cross-module transfer reuse / automatic cleanup on unload), root import contract (all common APIs fully importable via `from ErisPulse import`), completion of ownership system, runtime override of inbox retention policies; 2.10.2 adapter local plugin directory (`plugins/`) + `epsdk create pack` + tomlclass lossless configuration write |
| **2.11** (dev) | "Edit code → See effects" development loop: hot reload with default full semantics (syntax pre-check + code identity verification + cascading re-import of dependents), lazy loading and dormancy (`dormant_after`), adapter code-level hot reload (`sdk.adapter.reload`), `.got()` command flow syntax sugar, `epsdk stop` / `restart` runtime control |
| **2.12** (dev) | Lifecycle governance and operational capability: nested lifecycle (`ownership.nest()`), fine-grained hot reload (single module/single adapter decision, framework source code changes use process restart), background task pending queue, event distribution chain account auto-binding (`send_context` / `api_context` / `request_context` same口径, multi-account modules zero changes), cross-account duplicate acceptance linkage (`framework.cross_account_policy`), shadow module whl ingestion and persistent promotion loop, container `epsdk restart` soft restart within process, `SendDSL.Location()` |

## Development Methods

ErisPulse supports two development methods:

- **Module Development (Recommended):** Create a separate module package, install it via package manager, suitable for distribution and management.
- **Embedded Development:** Write handlers directly within the project, suitable for rapid prototyping. See [Quick Start](quick-start.md).

## Other

- [Documentation Style Guide](styleguide/docstring.md) — Writing guidelines when contributing documentation
- [Contribute to ErisPulse](contributing/README.md) — Entry point for participating in project collaboration
- [AI-Assisted Development](ai-support/README.md) — Project prompts for AI programming assistants

## Get Help

- GitHub Repository: [https://github.com/ErisPulse/ErisPulse](https://github.com/ErisPulse/ErisPulse)
- Issue Reporting: Submit an Issue
- Technical Discussion: View Discussions

## Related Links

- [OneBot12 Standard](https://12.onebot.dev/)
- [Yunhu Official Documentation](https://www.yhchat.com/document/)
- [Telegram Bot API](https://core.telegram.org/bots/api)