<img src=".github/assets/mascot-hero.png" align="right" width="300" alt="ErisPulse" style="margin-left: 24px; margin-bottom: 16px; border-radius: 12px;" />

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

# ErisPulse

**Write once, deploy to QQ / Telegram / Kook / Yunhu / WeChat Official Account / OneBot12 / ... multiple platforms.**

An event-driven, modular, asynchronous robot framework based on the OneBot12 standard interface. Business code is written only once, and adapters handle the differences between platforms; the plugin system, hot reload, and complete developer toolchain are ready to use out of the box.

<p>
  <a href="https://pypi.org/project/ErisPulse/"><img src="https://img.shields.io/pypi/v/ErisPulse?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse/"><img src="https://img.shields.io/badge/Python-3.11+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="https://github.com/botuniverse/onebot-11"><img src="https://img.shields.io/badge/OneBot-11-black?style=for-the-badge" alt="OneBot 11"></a>
  <a href="https://12.onebot.dev/"><img src="https://img.shields.io/badge/OneBot-12-black?style=for-the-badge" alt="OneBot 12"></a>
  <a href="https://hub.docker.com/r/erispulse/erispulse"><img src="https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://pepy.tech/project/ErisPulse"><img src="https://img.shields.io/pepy/dt/ErisPulse?style=for-the-badge&color=blue" alt="Downloads"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/stargazers"><img src="https://img.shields.io/github/stars/ErisPulse/ErisPulse?style=for-the-badge&logo=github&color=yellow" alt="Stars"></a>
  <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json&style=for-the-badge" alt="Ruff"></a>
  <a href="https://socket.dev/pypi/package/erispulse"><img src="https://img.shields.io/badge/Socket-Secure-2ea043?style=for-the-badge&logo=socket&logoColor=white" alt="Socket"></a>
  <a href="https://www.erisdev.com"><img src="https://img.shields.io/badge/Documentation-erisdev.com-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="Documentation"></a>
  <a href="https://deepwiki.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/DeepWiki-ErisPulse-8A2BE2?style=for-the-badge&logo=readthedocs&logoColor=white" alt="DeepWiki"></a>
  <a href="https://www.erisdev.com/#market"><img src="https://img.shields.io/badge/Module%20Market-erisdev.com-C724B1?style=for-the-badge&logo=webpack&logoColor=white" alt="Module%20Market"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/discussions"><img src="https://img.shields.io/badge/GitHub-Discussions-181717?style=for-the-badge&logo=github" alt="Discussions"></a>
</p>

<br clear="both">

---

<div align="center">

### Core Features

</div>

<table>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_event_driven.png.png" width="50" alt="Event-driven Architecture" /></td><td width="12"></td><td><img src=".github/assets/eris/event.gif" width="64" alt="" /></td></tr></table>

### Event-driven Architecture

Based on the unified event model of OneBot12, a single handler adapts to all adapters

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_cross_platform.png.png" width="50" alt="Cross-platform Compatibility" /></td><td width="12"></td><td><img src=".github/assets/eris/cross-platform.gif" width="64" alt="" /></td></tr></table>

### Cross-platform Compatibility

Support for 15+ platforms including QQ / Telegram / Kook / Yunhu, with zero changes to business code

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_modular.png" width="50" alt="Modular Design" /></td><td width="12"></td><td><img src=".github/assets/eris/modular.gif" width="64" alt="" /></td></tr></table>

### Modular Design

Plugins can be hot-plugged without restarting, with scope controlled by platform / Bot / session

</td>
</tr>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_hot_reload.png" width="50" alt="Hot Reload" /></td><td width="12"></td><td><img src=".github/assets/eris/hot-reload.gif" width="64" alt="" /></td></tr></table>

### Hot Reload

Changes take effect immediately, hot reload is lightweight and seamless

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_ai_assist.png" width="50" alt="AI Assistance" /></td><td width="12"></td><td><img src=".github/assets/eris/ai-assist.gif" width="64" alt="" /></td></tr></table>

### AI Assistance

Describe requirements in natural language, directly generate usable modules

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_lightweight.png" width="50" alt="Lightweight" /></td><td width="12"></td><td><img src=".github/assets/eris/lightweight.gif" width="64" alt="" /></td></tr></table>

### Lightweight

Chained API: @ user, reply, retry, batch send in one line

</td>
</tr>
</table>

---


## How It Works

ErisPulse shields platform differences through an adapter layer, allowing business code to focus solely on events themselves:

```mermaid
graph LR
    P["15+ Platforms<br/>QQ · Telegram · Kook · Yunhu · WeChat Official Account · Email · Webhook ..."]
    A["Adapter Layer<br/>Native Protocol → OneBot12 Standard Event"]
    Event["Event Bus<br/>Middleware → Distribute command/message/notice/request/meta"]
    M["Business Module<br/>@command / @message Handlers · Your Module"]
    P --> A --> Event --> M
    M -.->|"event.reply() / SendDSL"| Event
```

- The **Adapter Layer** converts native protocols from each platform into OneBot12 standard events, so business modules are unaware of platform differences.
- The **Event Bus** executes middleware chains first, then distributes events to five types of handlers based on event types.
- Your code subscribes to events via decorators and replies using `event.reply()` or SendDSL — replies flow back along the same path to the platform.

For detailed information about the complete module composition, initialization process, and lifecycle events, see [Architecture Overview](docs/en/architecture.md).

---


## Quick Start

### One-Click Installation Script (Recommended)

The installation script automatically detects your environment (Docker, Python, uv), guides you to choose the most suitable installation method, and supports multiple languages (Chinese/English/日本語/Русский/繁體中文).

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> The bash version included with macOS is 3.2; you need to execute `brew install bash` first.

<table>
<tr>
<td align="center" width="50%">

**Docker Installation Demo**

<a href="https://asciinema.org/a/wer52CAbD3IAnpR5"><img src=".github/assets/install/install_docker.svg" alt="ErisPulse Docker Installation Demo" width="100%"></a>

</td>
<td align="center" width="50%">

**uv tool Installation Demo**

<a href="https://asciinema.org/a/baydIQctPL4p7TX1"><img src=".github/assets/install/install_uv_tool.svg" alt="ErisPulse uv tool Installation Demo" width="100%"></a>

</td>
</tr>
</table>

### Using Docker (Recommended)

```bash
docker pull erispulse/erispulse:latest
```

<details>
<summary>Can't access Docker Hub?</summary>

If Docker Hub is inaccessible, you can use GitHub Container Registry:

```bash
docker pull ghcr.io/erispulse/erispulse:latest
```

When using the ghcr.io image, modify the `docker-compose.yml` file's image:
```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

<details>
<summary>Quick Start</summary>

```bash
# Download docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# Set Dashboard login token and start
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

After starting, access `http://<host>:8000/Dashboard` and log in to the Dashboard management panel using the set token.

> The image includes the ErisPulse framework and Dashboard management panel, supporting `linux/amd64` and `linux/arm64` architectures.
>
> **Persistence**: Configuration files and installed modules/adapters are persisted to the host via volume mounting, so they won't be lost after container restarts. Framework updates are completed through hot updates in the Dashboard.

</details>

<details>
<summary>Docker Environment Variables</summary>

| Variable | Default Value | Description |
|----------|---------------|-------------|
| `ERISPULSE_DASHBOARD_TOKEN` | Empty | Dashboard login token (automatically written to configuration after setting) |
| `ERISPULSE_PORT` | `8000` | Dashboard port mapping |
| `ERISPULSE_TAG` | `latest` | Image tag; can be set to `dev` to use pre-release images |
| `CONTAINER_NAME` | `erispulse` | Container name |
| `TZ` | `Asia/Shanghai` | Container timezone |
| `LANG` | `en_US.UTF-8` | System language; automatically detects startup interface language |
| `ERISPULSE_LANG` | Empty | Force startup interface language: `zh` / `zh_TW` / `en` / `ja` / `ru` (overrides `LANG`) |

</details>

### 1Panel App Store

Install ErisPulse with one click through the [1Panel](https://1panel.cn) app store. See [ErisPulse-1Panel](https://github.com/ErisPulse/ErisPulse-1Panel).

```bash
bash <(curl -sL https://get-1panel.erisdev.com/install.sh)
```

ErisPulse has been listed in the 1Panel third-party app store and can be installed using the [okxlin/appstore](https://github.com/okxlin/appstore) third-party repository.

### Using pip to Install

```bash
pip install ErisPulse
```

If you want to use `epsdk` as a global command-line tool without entering a virtual environment, it is recommended to use `uv tool install`:

```bash
uv tool install ErisPulse
```

> You can also use the one-click installation script above, which automatically detects the environment and guides configuration (the script menu also provides a "Global CLI Installation (uv tool)" option).

### Initialize Project

```bash
# Interactive initialization
epsdk init

# Quick initialization (specify project name)
epsdk init -q -n my_bot
```

### Create Your First Bot

Create a `main.py` file:

<table>
<tr>
<td width="50%" valign="top">

**Command Handler**

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="Send a greeting message")
async def hello_handler(event):
    user_name = event.get_user_nickname() or "friend"
    await event.reply(f"Hello, {user_name}!")

@command("ping", help="Test if the bot is online")
async def ping_handler(event):
    await event.reply("Pong! The bot is running normally.")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

</td>
<td width="50%" valign="top">

**Effect Description**

Send `/hello`

Bot replies: `Hello, {username}!`

---

Send `/ping`

Bot replies: `Pong! The bot is running normally.`

---

**Running Method**

```bash
epsdk run main.py
# Or in development mode
epsdk run main.py --reload
```

</td>
</tr>
</table>

For more detailed instructions, please refer to:
- [Quick Start Guide](docs/en/quick-start.md)
- [Getting Started Guide](docs/en/getting-started/)

---

## The Same Code. Multiple Platforms.

*Identical command handlers. Different platforms. No business logic modification required.*

<table>
<tr>
<td align="center" width="33%">

**Kook**

<img src=".github/assets/demo-kook.png" alt="Kook demo" />

</td>
<td align="center" width="33%">

**QQ**

<img src=".github/assets/demo-qq.png" alt="QQ demo" />

</td>
<td align="center" width="33%">

**Yunhu**

<img src=".github/assets/demo-yunhu.png" alt="Yunhu demo" />

</td>
</tr>
</table>

## Ecosystem Modules

The official and community-maintained module ecosystem includes the [Dashboard](https://github.com/ErisPulse/ErisPulse-Dashboard) management panel, [MyServer](https://github.com/wsu2059q/ErisPulse-MyServer) AI-native server room in chat, [QvQChat](https://github.com/wsu2059q/ErisPulse-QvQChat) AI agent module, and dozens of feature modules contributed by the community:

<table>
<tr>
<td align="center" width="33%">

**Dashboard** — Web management panel

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse-Dashboard/main/.github/assets/overview.png" alt="Dashboard" />

</td>
<td align="center" width="33%">

**MyServer** — AI-native server room in chat

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-MyServer/main/.github/assets/console.png" alt="MyServer" />

</td>
<td align="center" width="33%">

**QvQChat** — AI agent module

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-QvQChat/main/.github/assets/fleet-demo.png" alt="QvQChat" />

</td>
</tr>
</table>

Module marketplace: https://www.erisdev.com/#market

---

## Chained Send DSL

Mention users, reply, retry, timeout, success callback — complex sending logic, all written in one chain:

```python
yunhu = sdk.adapter.get("yunhu")

# Single send: mention user + reply + retry + success callback
await (yunhu.Send.To("group", "123").At("456").Reply("msg_789")
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("Send successful!")).Text("Hello"))

# Batch send: send multiple messages in one chain
results = await (yunhu.Send.To("user", "123").Build()
                 .Text("Notification 1").Image("pic.jpg").Retry(2).send_all())
```

> All chained methods such as Hook / Retry / Timeout / OnProgress / Defer / Build, see [SendDSL documentation](docs/en/developer-guide/adapters/send-dsl.md).

---

## Multi-turn Conversation Examples

Collect information, validate input, and confirm submission without managing conversation state yourself:

```python
from ErisPulse.Core.Event import command

@command("register")
async def register_handler(event):
    conv = event.conversation(timeout=60)
    await conv.say("Welcome to register!")
    data = await conv.collect([
        {"key": "name", "prompt": "Please enter your name"},
        {"key": "age", "prompt": "Please enter your age",
         "validator": lambda e: e.get_text().strip().isdigit(),
         "retry_prompt": "Age must be a number, please re-enter"},
    ])
    if data and await conv.confirm(f"Confirm registration? Name: {data['name']}, Age: {data['age']}"):
        await event.reply(f"Registration successful! Welcome {data['name']}")
```

> For complete capabilities such as option-based questions (choose), branching jumps (branch / goto), and persistence, see [Conversation Multi-turn Dialogue](docs/en/advanced/conversation.md).

---


## Core Modules

A unified `sdk` entry point that connects all core capabilities:

```mermaid
graph LR
    SDK["sdk Unified Entry"]
    SDK --> Ext["Events & Extensions<br/>Event · Adapter · Module · SendDSL"]
    SDK --> Infra["Infrastructure<br/>Router · Storage · Config"]
    SDK --> Runtime["Runtime<br/>Lifecycle · Logger · HttpClient"]
```

| Module | Description |
|--------|-------------|
| **Event** | Event system providing five types of events: command / message / notice / request / meta, plus Conversation for multi-turn dialogue |
| **Adapter** | Adapter management; BaseAdapter base class for unified event conversion and SendDSL sending, supporting over 15 platforms including QQ / Telegram / Kook / Yunhu / WeChat Official Account |
| **Module** | Module management; BaseModule base class with dependency declaration and topological sorting for loading |
| **SendDSL** | Chainable sending; complex logic such as @/reply/retry/timeout/batch can be completed in one line |
| **Router** | HTTP/WebSocket routing system (FastAPI + Uvicorn) |
| **Storage** | Key-value storage based on SQLite + generic SQL chain query |
| **Config** | TOML configuration management |
| **Lifecycle** | Lifecycle event hooks (core.init / adapter.* / module.*) |
| **Logger** | Modular logging system supporting sub-loggers |
| **HttpClient** | Unified HTTP/WS client (based on aiohttp), built-in retry and ErisPulse exception system |

For more design details (initialization flow, lifecycle events, module loading strategy), see [Architecture Overview](docs/en/architecture.md).

## Scope —— Three-Dimensional Permission Control

Without modifying any module code, declare "what scope it applies to" in the configuration:

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]           # ① Module level: Only these modules are enabled on this platform (glob / regex)

[ErisPulse.scope.identity.users.onebot11]
deny = ["u_bad", "spam_*"]            # ② Identity level: Events from blacklisted users are discarded

[ErisPulse.scope.actions.MyModule]
send = { allow = ["Text"] }           # ③ Outbound level: This module is only allowed to send text
api = { deny = ["set_*", "leave_*"] } #    and management APIs are prohibited
```

```python
# Runtime access is also supported, changes take effect immediately (supports dot-separated path dictionary-style read/write)
sdk.scope.set_action("MyModule", "api", deny=["set_*"])
```

> See [Scope](docs/en/advanced/scope.md)

---


## Event Override – Overwrite Behavior of Any Event Type Without Modifying Module Code

Change trigger words, add administrator restrictions to commands, and apply configurations without modifying module source code:

```toml
# Override message handler trigger conditions (AND with conditions in code; supports all types: meta/message/notice/request/command)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# Override command implementation parameters (master / hidden / aliases / prefix, etc., user priority)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
```

> See [Event Override](docs/en/getting-started/event-handling.md)

---

## Ecosystem

ErisPulse is more than just a framework. Start building right away without having to reinvent the wheel.

<table>
<tr>
<td align="center" width="25%">

**Framework**

Core Runtime

Unified Event & Message Model

</td>
<td align="center" width="25%">

**Dashboard**

Visual Management

Plugins · Logs · Configuration

[Live Demo →](https://dashdemo.erisdev.com/)

</td>
<td align="center" width="25%">

**AI Builder**

Natural Language → Ready-to-Use Modules

[Experience Now →](https://builder.erisdev.com)

</td>
<td align="center" width="25%">

**Module Marketplace**

Plug-and-Play Plugins

[Explore Modules →](https://www.erisdev.com/#market)

</td>
</tr>
<tr>
<td align="center" width="25%">

**Adapters**

Integration with 15+ Platforms

</td>
<td align="center" width="25%">

**ErisPulse-App**

Official Multi-Platform Client

Run Directly on Mobile · Desktop Tray Icon

[Download & Install →](https://github.com/ErisPulse/ErisPulse-App/releases)

</td>
<td align="center" width="25%">

**Docker**

Multi-Architecture Support

`erispulse/erispulse`

</td>
<td align="center" width="25%">

**Documentation & CLI**

[erisdev.com](https://www.erisdev.com)

`epsdk` Scaffolding Tool

</td>
</tr>
</table>

---

## Supported Platforms

Welcome to contribute adapters! Not sure where to start? Check out the [Contribution Guide](docs/en/contributing/README.md).

| Adapter | Description |
|---------|-------------|
| <img src=".github/assets/adapter_logo/kook.svg" height="20" alt="Kook" /> [Kook](https://github.com/shanfishapp/ErisPulse-KookAdapter) | Instant messaging platform Kook (KaiHeLa) |
| <img src=".github/assets/adapter_logo/matrix.svg" height="20" alt="Matrix" /> [Matrix](https://github.com/ErisPulse/ErisPulse-MatrixAdapter) | Decentralized communication protocol Matrix |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot11](https://github.com/ErisPulse/ErisPulse-OneBot11Adapter) | General robot protocol OneBot v11 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot12](https://github.com/ErisPulse/ErisPulse-OneBot12Adapter) | OneBot v12 standard protocol |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [SnowLuma](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter) | OneBot v11 adapter based on SnowLuma backend (NTQQ hook) |
| <img src=".github/assets/adapter_logo/qqbot.svg" height="20" alt="QQ" /> [QQ](https://github.com/ErisPulse/ErisPulse-QQBotAdapter) | Official QQ robot platform |
| <img src=".github/assets/adapter_logo/sandbox.png" height="20" alt="Sandbox" /> [Sandbox](https://github.com/ErisPulse/ErisPulse-SandboxAdapter) | Web-based debugging, no real platform integration required |
| <img src=".github/assets/adapter_logo/terminal.svg" height="20" alt="Terminal" /> [Terminal](https://github.com/ErisPulse/ErisPulse-TerminalAdapter) | Command-line chat, zero-configuration development and debugging |
| <img src=".github/assets/adapter_logo/telegram.svg" height="20" alt="Telegram" /> [Telegram](https://github.com/ErisPulse/ErisPulse-TelegramAdapter) | Global instant messaging platform Telegram |
| [Bilibili](https://github.com/ErisPulse/ErisPulse-BilibiliAdapter) | Bilibili private messages, supports Cookie / QR code dual login |
| <img src=".github/assets/adapter_logo/email.svg" height="20" alt="Email" /> [Email](https://github.com/ErisPulse/ErisPulse-EmailAdapter) | Email protocol adapter for receiving and sending messages |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [Yunhu](https://github.com/ErisPulse/ErisPulse-YunhuAdapter) | Enterprise-level instant messaging platform (robot integration) |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [Yunhu User](https://github.com/wsu2059q/ErisPulse-YunhuUserAdapter) | Adapter based on Yunhu user protocol |
| [Oopz](https://github.com/ErisPulse/ErisPulse-OopzAdapter) | Oopz voice community (community protocol, user account access, small account recommended) |
| [Flower Maple Café](https://github.com/ErisPulse/ErisPulse-Ideaura/) | Allons! \(・ω・) / |
| <img src=".github/assets/adapter_logo/discord.svg" height="20" alt="Discord" /> [Discord](https://github.com/ErisPulse/ErisPulse-DiscordAdapter) | Global community communication platform, supports servers, channels, and private messages |
| [Minecraft](https://github.com/ErisPulse/ErisPulse-MinecraftAdapter) | Minecraft Java Edition server (RCON), command execution and log monitoring |
| <img src=".github/assets/adapter_logo/webhook.svg" height="20" alt="Webhook" /> [Webhook](https://github.com/ErisPulse/ErisPulse-WebhookAdapter) | Universal HTTP bridge adapter, connects to any system |
| <img src=".github/assets/adapter_logo/wechatmp.svg" height="20" alt="WechatMp" /> [WeChat Official Account](https://github.com/ErisPulse/ErisPulse-WechatMpAdapter) | Official WeChat Official Account platform |
| [WeCom](https://github.com/ErisPulse/ErisPulse-WeComAdapter) | WeCom self-built application robot, callback reception and active messages |
| [WeChat ClawBot](https://github.com/ErisPulse/ErisPulse-WechatClaw) | Official WeChat ClawBot channel (iLink Bot API), binds personal account via QR code |

View [Adapter Details](docs/en/platform-guide/README.md)

---

## Community

Connect with us:

- Telegram: <https://t.me/ErisPulse>
- QQ Group: <https://qm.qq.com/q/TOwnCmypcy>
- Yunhu Group: <https://yhfx.jwznb.com/share?key=VWJL4fTWXepa&ts=1781889199>

Found the project useful? Consider supporting us on [Ifdian](https://ifdian.net/a/YingXinche) to help us continue development!

---

## Sponsorship

ErisPulse is an open-source project under the MIT license— all code and documentation will always be free and open source, and sponsorship will never change this.

[![ErisPulse Sponsors](https://raw.githubusercontent.com/ErisPulse/ErisPulse/Develop/v2/.github/assets/sponsors/sponsor-card.png)](https://ifdian.net/a/YingXinche)

---

## Star History

If ErisPulse has helped you, please give it a Star ⭐—it's the most direct way to help more developers discover the project.

[![Star History Chart](https://api.star-history.com/svg?repos=ErisPulse/ErisPulse&type=Date)](https://star-history.com/#ErisPulse/ErisPulse&Date)

---

### Contribution Guide

The health of the ErisPulse project still needs your help! We welcome contributions in various forms:

1. **Report Issues** — Submit bug reports via [GitHub Issues](https://github.com/ErisPulse/ErisPulse/issues)
2. **Feature Requests** — Suggest new ideas through [Community Discussions](https://github.com/ErisPulse/ErisPulse/discussions)
3. **Code Contributions** — Before submitting a PR, please read the [Code Style Guide](docs/en/styleguide/) and [Contribution Guidelines](CONTRIBUTING.md)
4. **Documentation Improvements** — Help improve documentation and example code

**First-time contributor?** Start here 👉 [First Contribution Guide](docs/en/contributing/first-contribution.md)

[Join the community discussion](https://github.com/ErisPulse/ErisPulse/discussions)

---

<div align="center">

### Acknowledgements

<img src=".github/assets/thanks.png" width="200" alt="Thanks" />

The core adapter standardization layer draws inspiration and benefits from the [OneBot12 specification](https://12.onebot.dev/).

The early exploration and growth of ErisPulse would not have been possible without the support of the Yunhu developer community. Many ideas, adapters, and practical experiences originated here.

We also thank all developers and project authors who have contributed to ErisPulse, the OneBot ecosystem, and the open-source community.

</div>