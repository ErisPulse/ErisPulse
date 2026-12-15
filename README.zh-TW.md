<img src=".github/assets/mascot-hero.png" align="right" width="300" alt="ErisPulse" style="margin-left: 24px; margin-bottom: 16px; border-radius: 12px;" />

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

# ErisPulse

**一次編寫，部署到 QQ / Telegram / Kook / 雲湖 / 微信公眾號 / OneBot12 / ... 多個平台。**

基於 OneBot12 標準介面，事件驅動的模組化異步機器人框架。業務程式碼只需寫一次，適配器負責屏蔽各平台差異；插件系統、熱重載與完整的開發者工具鏈開箱即用。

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
  <a href="https://www.erisdev.com"><img src="https://img.shields.io/badge/文檔-erisdev.com-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="文檔"></a>
  <a href="https://deepwiki.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/DeepWiki-ErisPulse-8A2BE2?style=for-the-badge&logo=readthedocs&logoColor=white" alt="DeepWiki"></a>
  <a href="https://www.erisdev.com/#market"><img src="https://img.shields.io/badge/模組市場-erisdev.com-C724B1?style=for-the-badge&logo=webpack&logoColor=white" alt="模組市場"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/discussions"><img src="https://img.shields.io/badge/GitHub-Discussions-181717?style=for-the-badge&logo=github" alt="討論"></a>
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

<table align="center"><tr><td><img src=".github/assets/icon/icon_event_driven.png.png" width="50" alt="事件驅動架構" /></td><td width="12"></td><td><img src=".github/assets/eris/event.gif" width="64" alt="" /></td></tr></table>

### 事件驅動架構

基於 OneBot12 的統一事件模型，一份 handler 适配所有适配器

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_cross_platform.png.png" width="50" alt="跨平台相容" /></td><td width="12"></td><td><img src=".github/assets/eris/cross-platform.gif" width="64" alt="" /></td></tr></table>

### 跨平台相容

QQ / Telegram / Kook / 雲湖 等 15+ 平台，業務程式碼零修改

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_modular.png" width="50" alt="模組化設計" /></td><td width="12"></td><td><img src=".github/assets/eris/modular.gif" width="64" alt="" /></td></tr></table>

### 模組化設計

插件熱插拔無需重啟，作用域按平台 / Bot / 會話管控

</td>
</tr>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_hot_reload.png" width="50" alt="熱重載" /></td><td width="12"></td><td><img src=".github/assets/eris/hot-reload.gif" width="64" alt="" /></td></tr></table>

### 熱重載

儲存即生效，熱重載輕盈無感

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_ai_assist.png" width="50" alt="AI 輔助" /></td><td width="12"></td><td><img src=".github/assets/eris/ai-assist.gif" width="64" alt="" /></td></tr></table>

### AI 輔助

自然語言描述需求，直接生成可用模組

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_lightweight.png" width="50" alt="簡潔優雅" /></td><td width="12"></td><td><img src=".github/assets/eris/lightweight.gif" width="64" alt="" /></td></tr></table>

### 簡潔優雅

鏈式 API：@ 使用者、回覆、重試、批次發送一行完成

</td>
</tr>
</table>

---

## 工作原理

ErisPulse 通過適配器層屏蔽平台差異，讓業務程式碼只關心事件本身：

```mermaid
graph LR
    P["15+ 平台<br/>QQ · Telegram · Kook · 雲湖 · 微信公眾號 · 郵件 · Webhook ..."]
    A["適配器層<br/>原生協議 → OneBot12 標準事件"]
    Event["Event 事件總線<br/>中間件 → 分發 command/message/notice/request/meta"]
    M["業務模組<br/>@command / @message 處理器 · 你的模組"]
    P --> A --> Event --> M
    M -.->|"event.reply() / SendDSL"| Event
```

- **適配器層**將各平台原生協議轉換為 OneBot12 標準事件，業務模組看不到平台差異
- **Event 總線**先執行中間件鏈，再按事件類型分發到五類處理器
- **你的程式碼**通過裝飾器訂閱事件，用 `event.reply()` 或 SendDSL 回覆——回覆訊息沿同一條路徑逆流回平台

完整的模組組成、初始化流程、生命週期事件等設計細節，見[架構概覽](docs/zh-TW/architecture.md)。

---

## 快速開始

### 一鍵安裝腳本（推薦）

安裝腳本會自動偵測您的環境（Docker、Python、uv），引導選擇最適合的安裝方式，支援多語言（中文/English/日本語/Русский/繁體中文）。

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> macOS 自帶的 bash 為 3.2，需先執行 `brew install bash`。

<table>
<tr>
<td align="center" width="50%">

**Docker 安裝演示**

<a href="https://asciinema.org/a/wer52CAbD3IAnpR5"><img src=".github/assets/install/install_docker.svg" alt="ErisPulse Docker 安裝演示" width="100%"></a>

</td>
<td align="center" width="50%">

**uv tool 安裝演示**

<a href="https://asciinema.org/a/baydIQctPL4p7TX1"><img src=".github/assets/install/install_uv_tool.svg" alt="ErisPulse uv tool 安裝演示" width="100%"></a>

</td>
</tr>
</table>

### 使用 Docker (推薦)

```bash
docker pull erispulse/erispulse:latest
```

<details>
<summary>Docker Hub不可用？</summary>

如果 Docker Hub 無法存取，可以使用 GitHub Container Registry：

```bash
docker pull ghcr.io/erispulse/erispulse:latest
```

使用 ghcr.io 鏡像時，需要修改 `docker-compose.yml` 中的 image：
```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

<details>
<summary>快速啟動</summary>

```bash
# 下載 docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# 設定 Dashboard 登入令牌並啟動
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

啟動後訪問 `http://<host>:8000/Dashboard`，使用設定的令牌登入 Dashboard 管理介面。

> 鏡像內建 ErisPulse 框架和 Dashboard 管理介面，支援 `linux/amd64` 和 `linux/arm64` 架構。
>
> **持久化**：配置檔案和已安裝的模組/適配器透過 volumes 掛載持久化到主機，容器重啟後不會遺失。框架自身的更新透過 Dashboard 熱更新完成。

</details>

<details>
<summary>Docker 環境變數</summary>

| 變數 | 預設值 | 說明 |
|------|--------|------|
| `ERISPULSE_DASHBOARD_TOKEN` | 空 | Dashboard 登入令牌（設定後自動寫入配置）|
| `ERISPULSE_PORT` | `8000` | Dashboard 端口映射 |
| `ERISPULSE_TAG` | `latest` | 鏡像 tag，可設為 `dev` 使用預發布鏡像 |
| `CONTAINER_NAME` | `erispulse` | 容器名稱 |
| `TZ` | `Asia/Shanghai` | 容器時區 |
| `LANG` | `en_US.UTF-8` | 系統語言，自動偵測啟動介面語言 |
| `ERISPULSE_LANG` | 空 | 強制啟動介面語言：`zh` / `zh_TW` / `en` / `ja` / `ru`（覆蓋 `LANG`）|

</details>

### 1Panel 應用商店

透過 [1Panel](https://1panel.cn) 應用商店一鍵安裝 ErisPulse，詳見 [ErisPulse-1Panel](https://github.com/ErisPulse/ErisPulse-1Panel)。

```bash
bash <(curl -sL https://get-1panel.erisdev.com/install.sh)
```

ErisPulse 已上架 1Panel 第三方應用商店，可使用 [okxlin/appstore](https://github.com/okxlin/appstore) 第三方倉庫安裝。

### 使用 pip 安裝

```bash
pip install ErisPulse
```

想把 `epsdk` 當全域命令行工具、不進虛擬環境使用時，推薦 `uv tool install`：

```bash
uv tool install ErisPulse
```

> 也可以使用上方的一鍵安裝腳本，自動偵測環境並引導配置（腳本選單中同樣提供「全域 CLI 安裝（uv tool）」方式）。

### 初始化專案

```bash
# 互動式初始化
epsdk init

# 快速初始化（指定專案名稱）
epsdk init -q -n my_bot
```

### 創建第一個機器人

創建 `main.py` 檔案：

<table>
<tr>
<td width="50%" valign="top">

**命令處理器**

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="發送問候訊息")
async def hello_handler(event):
    user_name = event.get_user_nickname() or "朋友"
    await event.reply(f"你好，{user_name}！")

@command("ping", help="測試機器人是否在線")
async def ping_handler(event):
    await event.reply("Pong！機器人運行正常。")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

</td>
<td width="50%" valign="top">

**效果說明**

發送 `/hello`

機器人回覆：`你好，{使用者名稱}！`

---

發送 `/ping`

機器人回覆：`Pong！機器人運行正常。`

---

**運行方式**

```bash
epsdk run main.py
# 或開發模式
epsdk run main.py --reload
```

</td>
</tr>
</table>

更多詳細說明請參閱：
- [快速開始指南](docs/zh-TW/quick-start.md)
- [入門指南](docs/zh-TW/getting-started/)

---

## 同一份程式碼。多個平台。

*完全相同的命令處理器。不同的平台。無需修改任何業務邏輯。*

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

**雲湖**

<img src=".github/assets/demo-yunhu.png" alt="雲湖 演示" />

</td>
</tr>
</table>

## 生態模組

官方與社群共同維護的模組生態——[Dashboard](https://github.com/ErisPulse/ErisPulse-Dashboard) 管理介面、[MyServer](https://github.com/wsu2059q/ErisPulse-MyServer) 聊天中的 AI 原生機房、[QvQChat](https://github.com/wsu2059q/ErisPulse-QvQChat) AI 智能體模組，以及數十個社群貢獻的功能模組：

<table>
<tr>
<td align="center" width="33%">

**Dashboard** — Web 管理介面

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse-Dashboard/main/.github/assets/overview.png" alt="Dashboard" />

</td>
<td align="center" width="33%">

**MyServer** — 聊天中的 AI 原生機房

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-MyServer/main/.github/assets/console.png" alt="MyServer" />

</td>
<td align="center" width="33%">

**QvQChat** — AI 智能體模組

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-QvQChat/main/.github/assets/fleet-demo.png" alt="QvQChat" />

</td>
</tr>
</table>

模組市場：https://www.erisdev.com/#market

---

---

## 鏈式發送 DSL

@ 使用者、回覆、重試、超時、成功回調——複雜的發送邏輯，一條鏈寫完：

```python
yunhu = sdk.adapter.get("yunhu")

# 單發：@使用者 + 回覆 + 重試 + 成功回調
await (yunhu.Send.To("group", "123").At("456").Reply("msg_789")
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("發送成功！")).Text("你好"))

# 批量：一條鏈發多條訊息
results = await (yunhu.Send.To("user", "123").Build()
                 .Text("通知一").Image("pic.jpg").Retry(2).send_all())
```

> Hook / Retry / Timeout / OnProgress / Defer / Build 等全部鏈式方法，見 [SendDSL 文檔](docs/zh-TW/developer-guide/adapters/send-dsl.md)。

---

## 多輪對話範例

收集資訊、校驗輸入、確認提交，不用自己管對話狀態：

```python
from ErisPulse.Core.Event import command

@command("register")
async def register_handler(event):
    conv = event.conversation(timeout=60)
    await conv.say("歡迎註冊！")
    data = await conv.collect([
        {"key": "name", "prompt": "請輸入姓名"},
        {"key": "age", "prompt": "請輸入年齡",
         "validator": lambda e: e.get_text().strip().isdigit(),
         "retry_prompt": "年齡必須是數字，請重新輸入"},
    ])
    if data and await conv.confirm(f"確認註冊？姓名: {data['name']}, 年齡: {data['age']}"):
        await event.reply(f"註冊成功！歡迎 {data['name']}")
```

> 選項問答（choose）、分支跳轉（branch / goto）、持久化等完整能力，見 [Conversation 多輪對話](docs/zh-TW/advanced/conversation.md)。

---

## 核心模組

一個 `sdk` 入口，串起全部核心能力：

```mermaid
graph LR
    SDK["sdk 統一入口"]
    SDK --> Ext["事件與擴展<br/>Event · Adapter · Module · SendDSL"]
    SDK --> Infra["基礎設施<br/>Router · Storage · Config"]
    SDK --> Runtime["執行時<br/>Lifecycle · Logger · HttpClient"]
```

| 模組 | 說明 |
|------|------|
| **Event** | 事件系統，提供 command / message / notice / request / meta 五類事件 + Conversation 多輪對話 |
| **Adapter** | 適配器管理，BaseAdapter 基類統一事件轉換與 SendDSL 發送，支援 QQ / Telegram / Kook / 雲湖 / 微信公眾號 等 15+ 平台 |
| **Module** | 模組管理，BaseModule 基類 + 依賴聲明與拓撲排序加載 |
| **SendDSL** | 鏈式發送，@/回覆/重試/超時/批量等複雜邏輯一行完成 |
| **Router** | HTTP/WebSocket 路由系統（FastAPI + Uvicorn）|
| **Storage** | 基於 SQLite 的鍵值儲存 + 通用 SQL 鏈式查詢 |
| **Config** | TOML 配置管理 |
| **Lifecycle** | 生命週期事件鉤子（core.init / adapter.* / module.*）|
| **Logger** | 模組化日誌系統，支援子日誌器 |
| **HttpClient** | 統一 HTTP/WS 客戶端（基於 aiohttp），內建重試與 ErisPulse 異常體系 |

更多設計細節（初始化流程、生命週期事件、模組加載策略），見[架構概覽](docs/zh-TW/architecture.md)。

---

## 作用域（Scope）——三維權限控制面

不改任何模組程式碼，在配置中統一聲明「什麼範圍內生效」：

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]           # ① 模組維度：該平台只開放這些模組（glob / 正則）

[ErisPulse.scope.identity.users.onebot11]
deny = ["u_bad", "spam_*"]            # ② 身份維度：黑名單使用者的事件直接丟棄

[ErisPulse.scope.actions.MyModule]
send = { allow = ["Text"] }           # ③ 出站維度：該模組只許發文本
api = { deny = ["set_*", "leave_*"] } #    並禁止管理類 API
```

```python
# 運行時同樣可調，立即生效（支援點分路徑的字典式讀寫）
sdk.scope.set_action("MyModule", "api", deny=["set_*"])
```

> 詳見 [作用域（scope）](docs/zh-TW/advanced/scope.md)

---

## 事件覆寫——不改模組程式碼，覆寫任意事件類型的行為

換個觸發詞、給命令加管理員限制，不動模組原始碼，配置即生效：

```toml
# 覆寫訊息處理器觸發條件（與程式碼內條件 AND；meta/message/notice/request/command 全類型支援）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "閒聊*"

# 覆寫命令實現參數（master / hidden / aliases / prefix 等，使用者優先）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
```

> 詳見 [事件覆寫](docs/zh-TW/getting-started/event-handling.md)

---

## 生態

ErisPulse 不僅僅是框架。裝上就能開始，不需要從零造輪子。

<table>
<tr>
<td align="center" width="25%">

**框架**

核心執行時

統一事件 & 訊息模型

</td>
<td align="center" width="25%">

**Dashboard**

可視化管理

插件 · 日誌 · 配置

[線上示範 →](https://dashdemo.erisdev.com/)

</td>
<td align="center" width="25%">

**AI Builder**

自然語言 → 可用模組

[立即體驗 →](https://builder.erisdev.com)

</td>
<td align="center" width="25%">

**模組市場**

即裝即用的插件

[瀏覽模組 →](https://www.erisdev.com/#market)

</td>
</tr>
<tr>
<td align="center" width="25%">

**適配器**

15+ 平台接入

</td>
<td align="center" width="25%">

**ErisPulse-App**

官方多端客戶端

手機直接運行 · 桌面托盤常駐

[下載安裝 →](https://github.com/ErisPulse/ErisPulse-App/releases)

</td>
<td align="center" width="25%">

**Docker**

多架構支援

`erispulse/erispulse`

</td>
<td align="center" width="25%">

**文檔 & CLI**

[erisdev.com](https://www.erisdev.com)

`epsdk` 腳手架工具

</td>
</tr>
</table>

---

## 支援的平台

歡迎您貢獻適配器！不知道從哪入手？看 [貢獻指南](docs/zh-TW/contributing/README.md)。

| 適配器 | 說明 |
|--------|------|
| <img src=".github/assets/adapter_logo/kook.svg" height="20" alt="Kook" /> [Kook](https://github.com/shanfishapp/ErisPulse-KookAdapter) | Kook（開黑啦）即時通訊平台 |
| <img src=".github/assets/adapter_logo/matrix.svg" height="20" alt="Matrix" /> [Matrix](https://github.com/ErisPulse/ErisPulse-MatrixAdapter) | Matrix 去中心化通訊協定 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot11](https://github.com/ErisPulse/ErisPulse-OneBot11Adapter) | OneBot v11 通用機器人協定 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot12](https://github.com/ErisPulse/ErisPulse-OneBot12Adapter) | OneBot v12 標準協定 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [SnowLuma](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter) | 基於 SnowLuma 後端（NTQQ hook）的 OneBot v11 適配器 |
| <img src=".github/assets/adapter_logo/qqbot.svg" height="20" alt="QQ" /> [QQ](https://github.com/ErisPulse/ErisPulse-QQBotAdapter) | QQ 官方機器人平台 |
| <img src=".github/assets/adapter_logo/sandbox.png" height="20" alt="Sandbox" /> [沙箱](https://github.com/ErisPulse/ErisPulse-SandboxAdapter) | 網頁端調試，無需接入真實平台 |
| <img src=".github/assets/adapter_logo/terminal.svg" height="20" alt="Terminal" /> [終端](https://github.com/ErisPulse/ErisPulse-TerminalAdapter) | 命令列即對話，零配置開發調試 |
| <img src=".github/assets/adapter_logo/telegram.svg" height="20" alt="Telegram" /> [Telegram](https://github.com/ErisPulse/ErisPulse-TelegramAdapter) | 全球性即時通訊平台 |
| [Bilibili](https://github.com/ErisPulse/ErisPulse-BilibiliAdapter) | B 站私信，支援 Cookie / 掃碼雙登入 |
| <img src=".github/assets/adapter_logo/email.svg" height="20" alt="Email" /> [郵件](https://github.com/ErisPulse/ErisPulse-EmailAdapter) | 郵件協定收發適配器 |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [雲湖](https://github.com/ErisPulse/ErisPulse-YunhuAdapter) | 企業級即時通訊平台（機器人接入） |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [雲湖使用者](https://github.com/wsu2059q/ErisPulse-YunhuUserAdapter) | 基於雲湖使用者協定的接入適配器 |
| [Oopz](https://github.com/ErisPulse/ErisPulse-OopzAdapter) | Oopz 語音社群（社群協定，使用者帳號接入，建議使用小號） |
| [花楓咖啡館](https://github.com/ErisPulse/ErisPulse-Ideaura/) | Allons! \(・ω・) / |
| <img src=".github/assets/adapter_logo/discord.svg" height="20" alt="Discord" /> [Discord](https://github.com/ErisPulse/ErisPulse-DiscordAdapter) | 全球性社群通訊平台，支援伺服器、頻道、私信 |
| [Minecraft](https://github.com/ErisPulse/ErisPulse-MinecraftAdapter) | Minecraft Java 版伺服器（RCON），命令執行與日誌監聽 |
| <img src=".github/assets/adapter_logo/webhook.svg" height="20" alt="Webhook" /> [Webhook](https://github.com/ErisPulse/ErisPulse-WebhookAdapter) | 通用 HTTP 橋接適配器，對接任意系統 |
| <img src=".github/assets/adapter_logo/wechatmp.svg" height="20" alt="WechatMp" /> [微信公眾號](https://github.com/ErisPulse/ErisPulse-WechatMpAdapter) | 微信官方公眾號平台 |
| [企業微信](https://github.com/ErisPulse/ErisPulse-WeComAdapter) | 企業微信自建應用機器人，回調接收與主動訊息 |
| [微信 ClawBot](https://github.com/ErisPulse/ErisPulse-WechatClaw) | 微信官方 ClawBot 通道（iLink Bot API），掃碼綁定個人號 |

查看 [適配器詳情介紹](docs/zh-TW/platform-guide/README.md)

---

## 社群

與我們交流：

- Telegram：<https://t.me/ErisPulse>
- QQ 群：<https://qm.qq.com/q/TOwnCmypcy>
- 雲湖群：<https://yhfx.jwznb.com/share?key=VWJL4fTWXepa&ts=1781889199>

覺得專案有用？歡迎在[愛發電](https://ifdian.net/a/YingXinche)支持我們持續開發！

---

## 贊助

ErisPulse 是 MIT 協議的開源專案——所有程式碼與文件永遠免費開源，贊助絕不會改變這一點。

[![ErisPulse Sponsors](https://raw.githubusercontent.com/ErisPulse/ErisPulse/Develop/v2/.github/assets/sponsors/sponsor-card.png)](https://ifdian.net/a/YingXinche)

---

## Star History

如果 ErisPulse 幫到了你，歡迎點個 Star ⭐——這是讓更多開發者看到專案的最直接方式。

[![Star History Chart](https://api.star-history.com/svg?repos=ErisPulse/ErisPulse&type=Date)](https://star-history.com/#ErisPulse/ErisPulse&Date)

---

### 貢獻指南

ErisPulse 專案的健全性還需要您的一份力！我們歡迎各種形式的貢獻：

1. **報告問題** — 在 [GitHub Issues](https://github.com/ErisPulse/ErisPulse/issues) 提交 bug 報告
2. **功能請求** — 透過 [社群討論](https://github.com/ErisPulse/ErisPulse/discussions) 提出新想法
3. **程式碼貢獻** — 提交 PR 前請閱讀 [程式碼風格](docs/zh-TW/styleguide/) 及 [貢獻指南](CONTRIBUTING.md)
4. **文件改進** — 幫助完善文件和範例程式碼

**第一次貢獻？** 從這裡開始 👉 [首次貢獻實戰](docs/zh-TW/contributing/first-contribution.md)

[加入社群討論](https://github.com/ErisPulse/ErisPulse/discussions)

---

<div align="center">

### 致謝

<img src=".github/assets/thanks.png" width="200" alt="感謝" />

核心適配器標準化層參考並受益於 [OneBot12 規範](https://12.onebot.dev/)。

ErisPulse 的早期探索與成長離不開雲湖開發者社群的支持，許多想法、適配器和實踐經驗都誕生於此。

同時感謝所有為 ErisPulse、OneBot 生態以及開源社群做出貢獻的開發者與專案作者。

</div>