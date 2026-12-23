# Developer Guide

> [!TIP]
> **When to read this**: When you're preparing to develop an extension for ErisPulse—adding features (modules) to the bot, integrating with new platforms (adapters), connecting to new storage backends (drivers), or adding subcommands to `epsdk` (CLI extensions). If you only want to use the bot, skip this and go directly to [Quick Start](../quick-start.md).

Find your development path here: **Module Development** lets you extend the bot's functionality with commands and message handlers; **Adapter Development** allows the bot to connect to new messaging platforms; **Driver Development** enables `sdk.storage` to interface with your database; **CLI Extension Development** lets you add subcommands to `epsdk`. All four paths cover the full workflow from project creation to testing and publishing.

## Table of Contents

### Module Development

1. [Getting Started with Module Development](modules/getting-started.md) - Create your first module
2. [Core Concepts of Modules](modules/core-concepts.md) - Core concepts and architecture of modules
3. [Event Wrapper Class Explained](modules/event-wrapper.md) - Complete description of the Event object
4. [Best Practices for Modules](modules/best-practices.md) - Suggestions for developing high-quality modules
5. [Data Model Layer (ORM)](orm.md) - Advanced module development: declarative models, automatic table creation, and CRUD operations

### Adapter Development

1. [Getting Started with Adapter Development](adapters/getting-started.md) - Create your first adapter
2. [Core Concepts of Adapters](adapters/core-concepts.md) - Core concepts of adapters (including two writing styles for start(), and base classes for connection modes PollingAdapter / WebhookAdapter)
3. [SendDSL Explained](adapters/send-dsl.md) - Complete description of the Send message sending DSL
4. [Event Converters](adapters/converter.md) - Implementing event converters
5. [Best Practices for Adapters](adapters/best-practices.md) - Suggestions for developing high-quality adapters

### Storage Driver Development

1. [Getting Started with Storage Driver Development](drivers/getting-started.md) - From template to packaging and registration, and configuration-based activation
2. [Core Concepts of Drivers](drivers/core-concepts.md) - Registration and discovery, four-component declaration contracts, dialects, and execution funnel
3. [Best Practices for Drivers](drivers/best-practices.md) - Offline testing, real device verification, dependency intervals, and publishing

### CLI Extension Development

1. [Getting Started with CLI Extension Development](cli/getting-started.md) - From template to `epsdk <your command>`
2. [Core Concepts of CLI Extensions](cli/core-concepts.md) - Command contracts, category grouping, entry point discovery, soft dependencies, and i18n
3. [Best Practices for CLI Extensions](cli/best-practices.md) - Command compatibility, offline testing, and publishing

### Testing and Debugging

1. [Module Testing (ErisPulse-Testing)](testing.md) - TestBot, event factories, and assertion layers

### General Specifications

1. [Configuration and UI Metadata](configuration.md) - Declarative configuration: widget / conditional visibility / value format / compatibility contracts (applicable to both adapters and modules)

### Publishing Guide

- [Publishing and Module Store Guide](publishing.md) - Publishing your work to PyPI and the ErisPulse Module Store

## Development Preparation

Before starting development, please ensure that you:

1. Read the [Basic Concepts](../getting-started/basic-concepts.md)
2. Are familiar with [Event Handling](../getting-started/event-handling.md)
3. Have installed the development environment (Python >= 3.11)
4. Have installed the ErisPulse SDK

## Development Type Selection

Choose the appropriate development type based on your needs:

| Development Type | Use Case | Getting Started Guide |
|------------------|----------|-----------------------|
| **Module Development** | Extend bot functionality, implement business logic, provide commands and message handling | [Getting Started with Module Development](modules/getting-started.md) |
| **Adapter Development** | Connect to new messaging platforms, implement cross-platform communication, provide platform-specific features | [Getting Started with Adapter Development](adapters/getting-started.md) |
| **Storage Driver Development** | Connect new storage backends, let `sdk.storage` talk to your database, without changing business code | [Getting Started with Storage Driver Development](drivers/getting-started.md) |
| **CLI Extension Development** | Add subcommands to `epsdk`: project operations, scaffolding, diagnostics, publishing tools | [Getting Started with CLI Extension Development](cli/getting-started.md) |

> To extend bot functionality (commands, message handling), choose **Module Development**; to connect new messaging platforms, choose **Adapter Development**; to change where data is stored, choose **Storage Driver Development**; to add capabilities to the command line, choose **CLI Extension Development**. Drivers are I/O implementation backends, while business capabilities are modules; they are not mutually exclusive.

## Development Tools

### Project Templates

ErisPulse provides scaffolding template repositories (with skeleton, offline testing, and CI gate, can be directly used as GitHub template):

- [ErisPulse-ModuleTemplate](https://github.com/ErisPulse/ErisPulse-ModuleTemplate) - Module scaffold
- [ErisPulse-AdapterTemplate](https://github.com/ErisPulse/ErisPulse-AdapterTemplate) - Adapter scaffold
- [ErisPulse-StorageDriverTemplate](https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate) - Storage driver scaffold
- [ErisPulse-CliTemplate](https://github.com/ErisPulse/ErisPulse-CliTemplate) - CLI extension scaffold

There are also example projects for reference:

- [Module Example](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module) - Complete project structure of module (commands / configuration / ORM / dependency injection)
- [Web Capability Example](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-web) - Route decorators / middleware / WebSocket hooks / router.app escape hatch
- [Advanced Interaction Example](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-interactive) - Message transaction and receipt / ORM joint unique and transaction / request approval / send chain
- [Operations Governance Example](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-ops) - Thread task ownership / delayed tasks / memory inspection / privacy switch
- [Adapter Example](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter) - Complete project structure of adapter (also includes variants for [polling](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-polling) / [webhook](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-webhook) / [per account connection](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-account))

### Development Mode

Use hot-reload mode for development, where code changes automatically reload the application:

```bash
epsdk run main.py --reload
```

### Debugging Tips

Enable DEBUG or TRACE level logging in `config/config.toml`:

```toml
[ErisPulse.logger]
# DEBUG: Outputs development and debugging information such as module loading and route registration
# TRACE: Lowest level, outputs detailed internal framework processes such as event distribution, storage writes, and lazy loading
level = "DEBUG"
```

## Publish Your Module

For the complete publishing process, please refer to the [Publishing and Module Store Guide](publishing.md), which includes PyPI publishing steps and the ErisPulse module store submission process.

## Related Documentation

- [Standards](../standards/) - Technical standards to ensure compatibility
- [Platform Features Guide](../platform-guide/) - Learn about the features of each platform adapter