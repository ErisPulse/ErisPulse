# Advanced Topics

This directory contains advanced topics of the ErisPulse framework — deep capabilities such as permission control, gray release, multi-turn interaction, storage backends, and more. Each article addresses a specific problem.

> [!NOTE]
> All topics in this directory are **on-demand reference materials** — please first read the five core Level-1 articles in the home page, and then refer to this directory when you encounter corresponding requirements. Each article starts with a note indicating "when you need to read this article."

> [!TIP]
> This directory explains **how to use framework capabilities and how they work internally**. To **develop extensions** (modules / adapters / storage drivers / CLI commands), please refer to the [Developer Guide](../developer-guide/README.md).

## L2 Core Four Articles

These four articles are essential for writing production-grade modules. It is recommended to read them thoroughly before working on complex modules (consistent with the home page documentation):

- [Scopes](scope.md) - Three-dimensional scope control: module availability / event entry / outbound action restriction (including method-level fine-grained rules and binding inheritance merge)
- [Ownership (owner) System](ownership.md) - Resource ownership and automatic cleanup: owner context mechanism, full view of owned resources, unload cleanup sequence, hot reload boundaries, and design boundaries
- [Lifecycle Management](lifecycle.md) - Lifecycle event system: what to do when modules/adapters are loaded, unloaded, reloaded, or disabled
- [Interaction Session System](interaction.md) - wait_reply / session timers / multi-path waiting / session mutual exclusion leases / inbox / message transactions / link tracing

## By Scenario Grouping

Grouped consistently with the "Deep Understanding of Principles" section in the home page, the first article in each group is marked with "what pitfalls you'll encounter if you don't understand this."

**Runtime Startup** — Without understanding the startup chain (Finder / Loader / Manager / Router), you'll be left staring helplessly at logs when module loading fails.

- [Startup Process and Manual Control](startup.md) - Breakdown of the startup chain (Finder/Loader/Manager/Router) and manual full startup
- [Lazy Loading System](lazy-loading.md) - Working principles, configuration, and event-driven lazy activation (activate_on) of the lazy loading module system

**Communication Connection** — Without understanding the service contract (`meta.services`) whitelist, cross-module `module.call` will be rejected by `ServiceNotProvidedError` and you won't know why.

- [Inter-Module Communication](module-communication.md) - RPC protocolization (`module.call`), service contracts and directories, directed events, cold-start replay, event idempotency deduplication
- [Connection Pool and Broadcast](connections.md) - Connection registry: broadcast, grouped subscription, cross-module passing and reuse, connection pool inspection
- [Router Manager](router.md) - HTTP and WebSocket routing management (including single-argument registration, tuple response conventions)

**Data Storage** — Without understanding the semantics of the connection failure cooldown period, you might mistakenly conclude that the framework is broken during database instability (it's actually fast failure followed by automatic reconnection after cooldown).

- [Storage Backends](storage-backends.md) - Selecting, configuring, and switching asynchronous native storage backends: sqlite / mysql / postgres
- [SQL Query Builder](sql-builder.md) - General SQL chainable query builder and storage backend abstraction
- [Network Client](client.md) - Unified HTTP request client
- Write your own storage backend → [Getting Started with Storage Driver Development](../developer-guide/drivers/getting-started.md)

**Message Conversation** — Without understanding session mutual exclusion leases, two modules waiting for the same user's reply will kick each other out.

- [Conversation Multi-Turn Dialogue](conversation.md) - Interaction methods for multi-turn dialogue context
- [Session Inbox](transcript.md) - Automatic message logging: retention policy knobs, runtime override APIs, and risk/audit
- [MessageBuilder Deep Dive](message-builder.md) - Dual-mode usage of OneBot12 message segment builder
- [Internationalization (i18n)](i18n.md) - Multi-language support, translation registration, and language detection

**Gray Shadow** — Without understanding the five isolation gates, prematurely promoting a shadow module may leak its outbound messages to real users.

- [Shadow Modules and Gray Promotion](shadow.md) - Parallel trial run of new module versions under an independent owner: outbound interception and accounting, behavior diff comparison, promote promotion and rollback on failure

**Performance and Observability** — If you only restart when problems arise and don't check metrics, it's like flying blind.

- [Performance Benchmarking and Tuning](performance.md) - Measured benchmark numbers (including NoneBot2 comparison), self-running benchmarks and regression comparison methods, tuning tips, memory diagnostics
- [Runtime Toolbelt](runtime.md) - `ErisPulse.runtime` aggregated export layer quick reference: ownership, background tasks, event context, memory snapshots, dict parsing, troubleshooting diagnostics

**Exception and Specification Reference**

- [Exception System and Handling Guide](errors.md) - Framework exception types, occurrence locations, and handling suggestions
- [Session Type System](../standards/session-types.md) - Session type definitions, mappings, and custom type registration

> [!NOTE]
> Documentation for **third-party ecosystem modules** such as Dashboard view registration and Takumi image rendering has been moved to the [Ecosystem Modules](../ecosystem/README.md) directory.

## Target Audience

These documents are suitable for the following developers:

- Developers who are already familiar with the basic features of ErisPulse
- Developers who need to deeply understand the internal mechanisms of the framework
- Developers who need to optimize performance or implement complex features

## Prerequisites

Before reading the documents in this directory, it is recommended to first understand:

- [Basic Concepts](../getting-started/basic-concepts.md)
- [Event Handling Introduction](../getting-started/event-handling.md)
- [Module Development Guide](../developer-guide/modules/)