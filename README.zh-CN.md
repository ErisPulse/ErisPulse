<img src=".github/assets/mascot-hero.png" align="right" width="300" alt="ErisPulse" style="margin-left: 24px; margin-bottom: 16px; border-radius: 12px;" />

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)


# ErisPulse

**一次编写，部署到 QQ / Telegram / Kook / 云湖 / 微信公众号 / OneBot12 / ... 多个平台。**

基于 OneBot12 标准接口，事件驱动的模块化异步机器人框架。业务代码只写一遍，适配器负责屏蔽各平台差异；插件系统、热重载与完整开发者工具链开箱即用。

<p>
  <a href="https://pypi.org/project/ErisPulse/"><img src="https://img.shields.io/pypi/v/ErisPulse?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse/"><img src="https://img.shields.io/badge/Python-3.10+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="https://github.com/botuniverse/onebot-11"><img src="https://img.shields.io/badge/OneBot-11-black?style=for-the-badge" alt="OneBot 11"></a>
  <a href="https://12.onebot.dev/"><img src="https://img.shields.io/badge/OneBot-12-black?style=for-the-badge" alt="OneBot 12"></a>
  <a href="https://hub.docker.com/r/erispulse/erispulse"><img src="https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://pepy.tech/project/ErisPulse"><img src="https://img.shields.io/pepy/dt/ErisPulse?style=for-the-badge&color=blue" alt="Downloads"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/stargazers"><img src="https://img.shields.io/github/stars/ErisPulse/ErisPulse?style=for-the-badge&logo=github&color=yellow" alt="Stars"></a>
  <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json&style=for-the-badge" alt="Ruff"></a>
  <a href="https://socket.dev/pypi/package/erispulse"><img src="https://img.shields.io/badge/Socket-Secure-2ea043?style=for-the-badge&logo=socket&logoColor=white" alt="Socket"></a>
  <a href="https://www.erisdev.com"><img src="https://img.shields.io/badge/文档-erisdev.com-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="文档"></a>
  <a href="https://deepwiki.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/DeepWiki-ErisPulse-8A2BE2?style=for-the-badge&logo=readthedocs&logoColor=white" alt="DeepWiki"></a>
  <a href="https://www.erisdev.com/#market"><img src="https://img.shields.io/badge/模块市场-erisdev.com-C724B1?style=for-the-badge&logo=webpack&logoColor=white" alt="模块市场"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/discussions"><img src="https://img.shields.io/badge/GitHub-Discussions-181717?style=for-the-badge&logo=github" alt="讨论"></a>
</p>

<br clear="both">

---

<div align="center">

### 核心特性

</div>

<table>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_event_driven.png.png" width="50" alt="事件驱动架构" /></td><td width="12"></td><td><img src=".github/assets/eris/event.gif" width="64" alt="" /></td></tr></table>

### 事件驱动架构

基于 OneBot12 的统一事件模型，一份 handler 适配所有适配器

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_cross_platform.png.png" width="50" alt="跨平台兼容" /></td><td width="12"></td><td><img src=".github/assets/eris/cross-platform.gif" width="64" alt="" /></td></tr></table>

### 跨平台兼容

QQ / Telegram / Kook / 云湖 等 15+ 平台，业务代码零改动

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_modular.png" width="50" alt="模块化设计" /></td><td width="12"></td><td><img src=".github/assets/eris/modular.gif" width="64" alt="" /></td></tr></table>

### 模块化设计

插件热插拔无需重启，作用域按平台 / Bot / 会话管控

</td>
</tr>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_hot_reload.png" width="50" alt="热重载" /></td><td width="12"></td><td><img src=".github/assets/eris/hot-reload.gif" width="64" alt="" /></td></tr></table>

### 热重载

保存即生效，热重载轻盈无感

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_ai_assist.png" width="50" alt="AI 辅助" /></td><td width="12"></td><td><img src=".github/assets/eris/ai-assist.gif" width="64" alt="" /></td></tr></table>

### AI 辅助

自然语言描述需求，直接生成可用模块

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_lightweight.png" width="50" alt="简洁优雅" /></td><td width="12"></td><td><img src=".github/assets/eris/lightweight.gif" width="64" alt="" /></td></tr></table>

### 简洁优雅

链式 API：@ 用户、回复、重试、批量发送一行完成

</td>
</tr>
</table>

---

## 工作原理

ErisPulse 通过适配器层屏蔽平台差异，让业务代码只关心事件本身：

```mermaid
graph LR
    P["15+ 平台<br/>QQ · Telegram · Kook · 云湖 · 微信公众号 · 邮件 · Webhook ..."]
    A["适配器层<br/>原生协议 → OneBot12 标准事件"]
    Event["Event 事件总线<br/>中间件 → 分发 command/message/notice/request/meta"]
    M["业务模块<br/>@command / @message 处理器 · 你的模块"]
    P --> A --> Event --> M
    M -.->|"event.reply() / SendDSL"| Event
```

- **适配器层**将各平台原生协议转换为 OneBot12 标准事件，业务模块看不到平台差异
- **Event 总线**先执行中间件链，再按事件类型分发到五类处理器
- **你的代码**通过装饰器订阅事件，用 `event.reply()` 或 SendDSL 回复——回复消息沿同一条路径逆流回平台

完整的模块组成、初始化流程、生命周期事件等设计详情，见[架构概览](docs/zh-CN/architecture.md)。

---

## 快速开始

### 一键安装脚本（推荐）

安装脚本会自动检测您的环境（Docker、Python、uv），引导选择最适合的安装方式，支持多语言（中文/English/日本語/Русский/繁體中文）。

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> macOS 自带的 bash 为 3.2，需先执行 `brew install bash`。

<table>
<tr>
<td align="center" width="50%">

**Docker 安装演示**

<a href="https://asciinema.org/a/wer52CAbD3IAnpR5"><img src=".github/assets/install/install_docker.svg" alt="ErisPulse Docker 安装演示" width="100%"></a>

</td>
<td align="center" width="50%">

**uv tool 安装演示**

<a href="https://asciinema.org/a/baydIQctPL4p7TX1"><img src=".github/assets/install/install_uv_tool.svg" alt="ErisPulse uv tool 安装演示" width="100%"></a>

</td>
</tr>
</table>

### 使用 Docker (推荐)

```bash
docker pull erispulse/erispulse:latest
```

<details>
<summary>Docker Hub不可用？</summary>

如果 Docker Hub 无法访问，可以使用 GitHub Container Registry：

```bash
docker pull ghcr.io/erispulse/erispulse:latest
```

使用 ghcr.io 镜像时，需要修改 `docker-compose.yml` 中的 image：
```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

<details>
<summary>快速启动</summary>

```bash
# 下载 docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# 设置 Dashboard 登录令牌并启动
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

启动后访问 `http://<host>:8000/Dashboard`，使用设置的令牌登录 Dashboard 管理面板。

> 镜像内置 ErisPulse 框架和 Dashboard 管理面板，支持 `linux/amd64` 和 `linux/arm64` 架构。
>
> **持久化**：配置文件和已安装的模块/适配器通过卷挂载持久化到宿主机，容器重启后不会丢失。框架自身的更新通过 Dashboard 热更新完成。

</details>

<details>
<summary>Docker 环境变量</summary>

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `ERISPULSE_DASHBOARD_TOKEN` | 空 | Dashboard 登录令牌（设置后自动写入配置）|
| `ERISPULSE_PORT` | `8000` | Dashboard 端口映射 |
| `ERISPULSE_TAG` | `latest` | 镜像 tag，可设为 `dev` 使用预发布镜像 |
| `CONTAINER_NAME` | `erispulse` | 容器名称 |
| `TZ` | `Asia/Shanghai` | 容器时区 |
| `LANG` | `en_US.UTF-8` | 系统语言，自动检测启动界面语言 |
| `ERISPULSE_LANG` | 空 | 强制启动界面语言：`zh` / `zh_TW` / `en` / `ja` / `ru`（覆盖 `LANG`）|

</details>

### 1Panel 应用商店

通过 [1Panel](https://1panel.cn) 应用商店一键安装 ErisPulse，详见 [ErisPulse-1Panel](https://github.com/ErisPulse/ErisPulse-1Panel)。

```bash
bash <(curl -sL https://get-1panel.erisdev.com/install.sh)
```

ErisPulse 已上架 1Panel 第三方应用商店，可使用 [okxlin/appstore](https://github.com/okxlin/appstore) 第三方仓库安装。

### 使用 pip 安装

```bash
pip install ErisPulse
```

想把 `epsdk` 当全局命令行工具、不进虚拟环境使用时，推荐 `uv tool install`：

```bash
uv tool install ErisPulse
```

> 也可以使用上方的一键安装脚本，自动检测环境并引导配置（脚本菜单中同样提供「全局 CLI 安装（uv tool）」方式）。

### 初始化项目

```bash
# 交互式初始化
epsdk init

# 快速初始化（指定项目名称）
epsdk init -q -n my_bot
```

### 创建第一个机器人

创建 `main.py` 文件：

<table>
<tr>
<td width="50%" valign="top">

**命令处理器**

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="发送问候消息")
async def hello_handler(event):
    user_name = event.get_user_nickname() or "朋友"
    await event.reply(f"你好，{user_name}！")

@command("ping", help="测试机器人是否在线")
async def ping_handler(event):
    await event.reply("Pong！机器人运行正常。")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

</td>
<td width="50%" valign="top">

**效果说明**

发送 `/hello`

机器人回复：`你好，{用户名}！`

---

发送 `/ping`

机器人回复：`Pong！机器人运行正常。`

---

**运行方式**

```bash
epsdk run main.py
# 或开发模式
epsdk run main.py --reload
```

</td>
</tr>
</table>

更多详细说明请参阅：
- [快速开始指南](docs/zh-CN/quick-start.md)
- [入门指南](docs/zh-CN/getting-started/)

---

## 同一份代码。多个平台。

*完全相同的命令处理器。不同的平台。无需修改任何业务逻辑。*

<table>
<tr>
<td align="center" width="33%">

**Kook**

<img src=".github/assets/demo-kook.png" alt="Kook 演示" />

</td>
<td align="center" width="33%">

**QQ**

<img src=".github/assets/demo-qq.png" alt="QQ 演示" />

</td>
<td align="center" width="33%">

**云湖**

<img src=".github/assets/demo-yunhu.png" alt="云湖 演示" />

</td>
</tr>
</table>

## 生态模块

官方与社区共同维护的模块生态——[Dashboard](https://github.com/ErisPulse/ErisPulse-Dashboard) 管理面板、[MyServer](https://github.com/wsu2059q/ErisPulse-MyServer) 聊天里的 AI 原生机房、[QvQChat](https://github.com/wsu2059q/ErisPulse-QvQChat) AI 智能体模块，以及几十个社区贡献的功能模块：

<table>
<tr>
<td align="center" width="33%">

**Dashboard** — Web 管理面板

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse-Dashboard/main/.github/assets/overview.png" alt="Dashboard" />

</td>
<td align="center" width="33%">

**MyServer** — 聊天里的 AI 原生机房

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-MyServer/main/.github/assets/console.png" alt="MyServer" />

</td>
<td align="center" width="33%">

**QvQChat** — AI 智能体模块

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-QvQChat/main/.github/assets/fleet-demo.png" alt="QvQChat" />

</td>
</tr>
</table>

模块市场：https://www.erisdev.com/#market

---


---

## 链式发送 DSL

@ 用户、回复、重试、超时、成功回调——复杂的发送逻辑，一条链写完：

```python
yunhu = sdk.adapter.get("yunhu")

# 单发：@用户 + 回复 + 重试 + 成功回调
await (yunhu.Send.To("group", "123").At("456").Reply("msg_789")
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("发送成功！")).Text("你好"))

# 批量：一条链发多条消息
results = await (yunhu.Send.To("user", "123").Build()
                 .Text("通知一").Image("pic.jpg").Retry(2).send_all())
```

> Hook / Retry / Timeout / OnProgress / Defer / Build 等全部链式方法，见 [SendDSL 文档](docs/zh-CN/developer-guide/adapters/send-dsl.md)。

---

## 多轮对话示例

收集信息、校验输入、确认提交，不用自己管对话状态：

```python
from ErisPulse.Core.Event import command

@command("register")
async def register_handler(event):
    conv = event.conversation(timeout=60)
    await conv.say("欢迎注册！")
    data = await conv.collect([
        {"key": "name", "prompt": "请输入姓名"},
        {"key": "age", "prompt": "请输入年龄",
         "validator": lambda e: e.get_text().strip().isdigit(),
         "retry_prompt": "年龄必须是数字，请重新输入"},
    ])
    if data and await conv.confirm(f"确认注册？姓名: {data['name']}, 年龄: {data['age']}"):
        await event.reply(f"注册成功！欢迎 {data['name']}")
```

> 选项问答（choose）、分支跳转（branch / goto）、持久化等完整能力，见 [Conversation 多轮对话](docs/zh-CN/advanced/conversation.md)。

---

## 核心模块

一个 `sdk` 入口，串起全部核心能力：

```mermaid
graph LR
    SDK["sdk 统一入口"]
    SDK --> Ext["事件与扩展<br/>Event · Adapter · Module · SendDSL"]
    SDK --> Infra["基础设施<br/>Router · Storage · Config"]
    SDK --> Runtime["运行时<br/>Lifecycle · Logger · HttpClient"]
```

| 模块 | 说明 |
|------|------|
| **Event** | 事件系统，提供 command / message / notice / request / meta 五类事件 + Conversation 多轮对话 |
| **Adapter** | 适配器管理，BaseAdapter 基类统一事件转换与 SendDSL 发送，支持 QQ / Telegram / Kook / 云湖 / 微信公众号 等 15+ 平台 |
| **Module** | 模块管理，BaseModule 基类 + 依赖声明与拓扑排序加载 |
| **SendDSL** | 链式发送，@/回复/重试/超时/批量等复杂逻辑一行完成 |
| **Router** | HTTP/WebSocket 路由系统（FastAPI + Uvicorn）|
| **Storage** | 基于 SQLite 的键值存储 + 通用 SQL 链式查询 |
| **Config** | TOML 配置管理 |
| **Lifecycle** | 生命周期事件钩子（core.init / adapter.* / module.*）|
| **Logger** | 模块化日志系统，支持子日志器 |
| **HttpClient** | 统一 HTTP/WS 客户端（基于 aiohttp），内置重试与 ErisPulse 异常体系 |

更多设计详情（初始化流程、生命周期事件、模块加载策略），见[架构概览](docs/zh-CN/architecture.md)。

---

## 作用域（Scope）——三维权限控制面

不改任何模块代码，在配置中统一声明"什么范围内生效"：

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]           # ① 模块维度：该平台只开放这些模块（glob / 正则）

[ErisPulse.scope.identity.users.onebot11]
deny = ["u_bad", "spam_*"]            # ② 身份维度：黑名单用户的事件直接丢弃

[ErisPulse.scope.actions.MyModule]
send = { allow = ["Text"] }           # ③ 出站维度：该模块只许发文本
api = { deny = ["set_*", "leave_*"] } #    并禁止管理类 API
```

```python
# 运行时同样可调，立即生效（支持点分路径的字典式读写）
sdk.scope.set_action("MyModule", "api", deny=["set_*"])
```

> 详见 [作用域（scope）](docs/zh-CN/advanced/scope.md)

---

## 事件覆写——不改模块代码，覆写任意事件类型的行为

换个触发词、给命令加管理员限制，不动模块源码，配置即生效：

```toml
# 覆写消息处理器触发条件（与代码内条件 AND；meta/message/notice/request/command 全类型支持）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# 覆写命令实现参数（master / hidden / aliases / prefix 等，用户优先）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
```

> 详见 [事件覆写](docs/zh-CN/getting-started/event-handling.md)

---

## 生态

ErisPulse 不仅仅是框架。装上就能开始，不需要从零造轮子。

<table>
<tr>
<td align="center" width="25%">

**框架**

核心运行时

统一事件 & 消息模型

</td>
<td align="center" width="25%">

**Dashboard**

可视化管理

插件 · 日志 · 配置

[在线演示 →](https://dashdemo.erisdev.com/)

</td>
<td align="center" width="25%">

**AI Builder**

自然语言 → 可用模块

[立即体验 →](https://builder.erisdev.com)

</td>
<td align="center" width="25%">

**模块市场**

即装即用的插件

[浏览模块 →](https://www.erisdev.com/#market)

</td>
</tr>
<tr>
<td align="center" width="25%">

**适配器**

15+ 平台接入

</td>
<td align="center" width="25%">

**ErisPulse-App**

官方多端客户端

手机直接运行 · 桌面托盘常驻

[下载安装 →](https://github.com/ErisPulse/ErisPulse-App/releases)

</td>
<td align="center" width="25%">

**Docker**

多架构支持

`erispulse/erispulse`

</td>
<td align="center" width="25%">

**文档 & CLI**

[erisdev.com](https://www.erisdev.com)

`epsdk` 脚手架工具

</td>
</tr>
</table>

---

## 支持的平台

欢迎您贡献适配器！不知道从哪入手？看 [贡献指南](docs/zh-CN/contributing/README.md)。

| 适配器 | 说明 |
|--------|------|
| <img src=".github/assets/adapter_logo/kook.svg" height="20" alt="Kook" /> [Kook](https://github.com/shanfishapp/ErisPulse-KookAdapter) | Kook（开黑啦）即时通讯平台 |
| <img src=".github/assets/adapter_logo/matrix.svg" height="20" alt="Matrix" /> [Matrix](https://github.com/ErisPulse/ErisPulse-MatrixAdapter) | Matrix 去中心化通讯协议 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot11](https://github.com/ErisPulse/ErisPulse-OneBot11Adapter) | OneBot v11 通用机器人协议 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot12](https://github.com/ErisPulse/ErisPulse-OneBot12Adapter) | OneBot v12 标准协议 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [SnowLuma](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter) | 基于 SnowLuma 后端（NTQQ hook）的 OneBot v11 适配器 |
| <img src=".github/assets/adapter_logo/qqbot.svg" height="20" alt="QQ" /> [QQ](https://github.com/ErisPulse/ErisPulse-QQBotAdapter) | QQ 官方机器人平台 |
| <img src=".github/assets/adapter_logo/sandbox.png" height="20" alt="Sandbox" /> [沙箱](https://github.com/ErisPulse/ErisPulse-SandboxAdapter) | 网页端调试，无需接入真实平台 |
| <img src=".github/assets/adapter_logo/terminal.svg" height="20" alt="Terminal" /> [终端](https://github.com/ErisPulse/ErisPulse-TerminalAdapter) | 命令行即聊天，零配置开发调试 |
| <img src=".github/assets/adapter_logo/telegram.svg" height="20" alt="Telegram" /> [Telegram](https://github.com/ErisPulse/ErisPulse-TelegramAdapter) | 全球性即时通讯平台 |
| [Bilibili](https://github.com/ErisPulse/ErisPulse-BilibiliAdapter) | B 站私信，支持 Cookie / 扫码双登录 |
| <img src=".github/assets/adapter_logo/email.svg" height="20" alt="Email" /> [邮件](https://github.com/ErisPulse/ErisPulse-EmailAdapter) | 邮件协议收发适配器 |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [云湖](https://github.com/ErisPulse/ErisPulse-YunhuAdapter) | 企业级即时通讯平台（机器人接入） |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [云湖用户](https://github.com/wsu2059q/ErisPulse-YunhuUserAdapter) | 基于云湖用户协议的接入适配器 |
| [Oopz](https://github.com/ErisPulse/ErisPulse-OopzAdapter) | Oopz 语音社区（社区协议，用户账号接入，建议使用小号） |
| [花枫咖啡馆](https://github.com/ErisPulse/ErisPulse-Ideaura/) | Allons! \(・ω・) / |
| <img src=".github/assets/adapter_logo/discord.svg" height="20" alt="Discord" /> [Discord](https://github.com/ErisPulse/ErisPulse-DiscordAdapter) | 全球性社区通讯平台，支持服务器、频道、私信 |
| [Minecraft](https://github.com/ErisPulse/ErisPulse-MinecraftAdapter) | Minecraft Java 版服务器（RCON），命令执行与日志监听 |
| <img src=".github/assets/adapter_logo/webhook.svg" height="20" alt="Webhook" /> [Webhook](https://github.com/ErisPulse/ErisPulse-WebhookAdapter) | 通用 HTTP 桥接适配器，对接任意系统 |
| <img src=".github/assets/adapter_logo/wechatmp.svg" height="20" alt="WechatMp" /> [微信公众号](https://github.com/ErisPulse/ErisPulse-WechatMpAdapter) | 微信官方公众号平台 |
| [企业微信](https://github.com/ErisPulse/ErisPulse-WeComAdapter) | 企业微信自建应用机器人，回调接收与主动消息 |
| [微信 ClawBot](https://github.com/ErisPulse/ErisPulse-WechatClaw) | 微信官方 ClawBot 通道（iLink Bot API），扫码绑定个人号 |

查看 [适配器详情介绍](docs/zh-CN/platform-guide/README.md)

---

## 社区

与我们交流：

- Telegram：<https://t.me/ErisPulse>
- QQ 群：<https://qm.qq.com/q/TOwnCmypcy>
- 云湖群：<https://yhfx.jwznb.com/share?key=VWJL4fTWXepa&ts=1781889199>

觉得项目有用？欢迎在[爱发电](https://ifdian.net/a/YingXinche)支持我们持续开发！

---

## 赞助

ErisPulse 是 MIT 协议的开源项目——所有代码与文档永远免费开源，赞助绝对不会改变这一点。

[![ErisPulse Sponsors](https://raw.githubusercontent.com/ErisPulse/ErisPulse/Develop/v2/.github/assets/sponsors/sponsor-card.png)](https://ifdian.net/a/YingXinche)

---

## Star History

如果 ErisPulse 帮到了你，欢迎点个 Star ⭐——这是让更多开发者看到项目的最直接方式。

[![Star History Chart](https://api.star-history.com/svg?repos=ErisPulse/ErisPulse&type=Date)](https://star-history.com/#ErisPulse/ErisPulse&Date)

---

### 贡献指南

ErisPulse 项目的健全性还需要您的一份力！我们欢迎各种形式的贡献：

1. **报告问题** — 在 [GitHub Issues](https://github.com/ErisPulse/ErisPulse/issues) 提交 bug 报告
2. **功能请求** — 通过 [社区讨论](https://github.com/ErisPulse/ErisPulse/discussions) 提出新想法
3. **代码贡献** — 提交 PR 前请阅读 [代码风格](docs/zh-CN/styleguide/) 及 [贡献指南](CONTRIBUTING.md)
4. **文档改进** — 帮助完善文档和示例代码

**第一次贡献？** 从这里开始 👉 [首次贡献实战](docs/zh-CN/contributing/first-contribution.md)

[加入社区讨论](https://github.com/ErisPulse/ErisPulse/discussions)

---

<div align="center">

### 致谢

<img src=".github/assets/thanks.png" width="200" alt="感谢" />

核心适配器标准化层参考并受益于 [OneBot12 规范](https://12.onebot.dev/)。

ErisPulse 的早期探索与成长离不开云湖开发者社区的支持，许多想法、适配器和实践经验都诞生于此。

同时感谢所有为 ErisPulse、OneBot 生态以及开源社区做出贡献的开发者与项目作者。

</div>
