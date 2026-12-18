# Advanced Topics

This directory contains advanced topics of the ErisPulse framework—such as permission control, grey release, multi-turn interaction, storage backends, and other deep capabilities—each addressing a specific problem.

> [!NOTE]  
> All entries in this directory are **optional reference topics**—please first read the five core L1 articles in the home page, and then refer to these only when encountering corresponding needs. Each article begins with a note indicating "When should you read this article?"

> [!TIP]  
> This directory explains **how to use framework capabilities and how they work internally**. If you want to **develop extensions** (modules / adapters / storage drivers / CLI commands), please refer to the [Developer Guide](../developer-guide/README.md).

## L2 Must-Read Four Articles

Four essential articles that you cannot avoid when writing production-grade modules. It is recommended to read them thoroughly before working on complex modules (consistent with the home page documentation):

- [Scopes](scope.md) - Three-dimensional scope control: module availability / event admission / outbound action restrictions (including method-level fine-grained rules and binding inheritance merge)
- [Ownership System](ownership.md) - Resource ownership and automatic cleanup: owner context mechanism, resource ownership overview, unload cleanup sequence, hot reload boundaries, and design boundaries
- [Lifecycle Management](lifecycle.md) - Lifecycle event system: what to do when modules/adapters are loaded, unloaded, reloaded, or disabled
- [Interaction Session System](interaction.md) - wait_reply / session timer / multi-path waiting / session mutual exclusion lease / inbox / message transaction / trace link

## Grouped by Scenario

Consistent with the "Deep Understanding of Principles" grouping in the home page documentation, the first article in each group is marked with "What pitfalls you might encounter if you don't understand this."

**Runtime Startup** — Without understanding the startup chain (Finder / Loader / Manager / Router), you can only stare helplessly at the logs when module loading fails.

- [Startup Process and Manual Control](startup.md) - Startup chain breakdown (Finder/Loader/Manager/Router) and manual full startup
- [Lazy Loading System](lazy-loading.md) - Working principle, configuration, and event-driven lazy activation (activate_on) of the lazy-loaded module system

**Communication Connection** — Without understanding the service contract (`meta.services`) whitelist, cross-module `module.call` will be rejected by `ServiceNotProvidedError` without knowing the reason.

- [Module-to-Module Communication](module-communication.md) - RPC protocol (module.call), service contracts and directories, directed events, cold-start replay, event idempotency deduplication
- [Connection Pool and Broadcasting](connections.md) - Connection registry: broadcast, group subscription, cross-module transfer and reuse, connection pool inspection
- [Router Manager](router.md) - HTTP and WebSocket routing management (including single-argument registration, own response model, and tuple response conventions)

**Data Storage** — Without understanding the semantics of the connection failure cooldown period, database fluctuations may cause you to mistakenly conclude that "the framework is broken" (actually it is a quick failure, followed by automatic reconnection after the cooldown).

- [Storage Backends](storage-backends.md) - Selection, configuration, and switching of asynchronous native storage backends: sqlite / mysql / postgres
- [SQL Query Builder](sql-builder.md) - General SQL chainable query builder and storage backend abstraction
- [Network Client](client.md) - Unified HTTP request client
- Write your own storage backend → [Getting Started with Storage Driver Development](../developer-guide/drivers/getting-started.md)

**Message Conversation** — Without understanding session mutual exclusion lease, two modules simultaneously waiting for the same user's reply will kick each other out.

- [Conversation Multi-turn Dialogue](conversation.md) - Interaction methods for multi-turn dialogue context
- [Session Inbox](transcript.md) - Automatic message logging: retention policy controls, runtime override APIs, risk/audit
- [MessageBuilder Detailed Explanation](message-builder.md) - Dual-mode usage of OneBot12 message segment builder
- [Internationalization (i18n)](i18n.md) - Multi-language support, translation registration, and language detection

**Grey Shadow** — Without understanding the five isolation gates before promoting to production, shadow outbound messages will leak to real users.

- [Shadow Modules and Grey Promotion](shadow.md) - Parallel trial run of new module versions under independent owner: outbound interception and accounting, behavior diff comparison, promote to production and rollback on failure

**Performance and Observability** — If you only restart when problems occur and do not check metrics, you are flying blind.

- [Performance Benchmarking and Tuning](performance.md) - Measured benchmark numbers (including comparison with NoneBot2), benchmark self-testing and regression comparison methods, tuning points, memory diagnostics
- [Runtime Toolbelt](runtime.md) - `ErisPulse.runtime` aggregated export layer quick reference: ownership, background tasks, event context, memory snapshot, dict parsing, troubleshooting diagnostics

**Exception and Specification Reference**

- [Exception System and Capture Guide](errors.md) - All framework exception types, occurrence locations, and capture suggestions
- [Session Type System](../standards/session-types.md) - Session type definition, mapping, and custom type registration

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