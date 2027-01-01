以下是 ErisPulse SDK 开发文档（模块与适配器开发全量知识库）。请基于文档内容回答；
文档未覆盖的 API 以 SDK 源码 docstring 为准，不要编造不存在的接口或行为。


---


# ErisPulse 完整开发物料
> **注意**：本文档内容较多，建议仅用于具有强大上下文能力的 AI 模型


---



====
框架理解
====


### 架构概览

# 架構概覽

> [!TIP]
> **何時需要閱讀這篇**：想搞懂框架在背後做了什麼——一條訊息如何流轉、模組按什麼順序初始化、熱重載時發生了什麼，或排查「框架為什麼這樣表現」時閱讀。只想寫處理器的話，看 [事件處理入門](getting-started/event-handling.md) 就夠；不需要則跳過。

一條訊息從使用者發出到機器人回應，要經過適配器轉換、中間件、作用域過濾、優先級調度好幾道環節；模組也不是啟動時就全部加載。這篇用圖表把這條鏈路畫清楚，並說明每個環節你能干預什麼。

## SDK 核心架構

下圖展示了 SDK 的核心模組組成及其關係：

```mermaid
graph TB
    SDK["sdk<br/>統一入口"]

    SDK --> Event["Event<br/>事件系統"]
    SDK --> Lifecycle["Lifecycle<br/>生命週期管理"]
    SDK --> Logger["Logger<br/>日誌管理"]
    SDK --> Storage["Storage / env<br/>儲存管理"]
    SDK --> Config["Config<br/>配置管理"]
    SDK --> AdapterMgr["Adapter<br/>適配器管理"]
    SDK --> ModuleMgr["Module<br/>模組管理"]
    SDK --> Router["Router<br/>路由管理"]
    SDK --> Client["Client<br/>HTTP 客戶端"]
    Event --> Command["command"]
    Event --> Message["message"]
    Event --> Notice["notice"]
    Event --> Request["request"]
    Event --> Meta["meta"]
    Event --> Conversation["Conversation<br/>分支 + 持久化"]

    AdapterMgr --> BaseAdapter["BaseAdapter"]
    BaseAdapter --> P1["雲湖"]
    BaseAdapter --> P2["Telegram"]
    BaseAdapter --> P3["OneBot11/12"]
    BaseAdapter --> PN["..."]

    ModuleMgr --> BaseModule["BaseModule"]
    BaseModule --> CM["自定義模組"]

    BaseAdapter -.-> SendDSL["SendDSL<br/>訊息發送"]
```

### 核心模組說明

| 模組 | 說明 |
|------|------|
| **Event** | 事件系統，提供 command / message / notice / request / meta 五類事件處理，以及 Conversation 多輪對話 |
| **Adapter** | 適配器管理器，管理多平台適配器的註冊、啟動和關閉 |
| **Module** | 模組管理器，管理插件的註冊、加載和卸載，支援依賴聲明和拓撲排序 |
| **Lifecycle** | 生命週期管理器，提供事件驅動的生命週期鉤子 |
| **Storage** | 基於 SQLite 的鍵值儲存系統，支援通用 SQL 連式查詢 |
| **Config** | TOML 格式的配置檔案管理 |
| **Logger** | 模組化日誌系統，支援子日誌器 |
| **Router** | HTTP/WebSocket 路由管理，透過抽象層封裝底層後端（目前為 FastAPI + Uvicorn），支援裝飾器路由、中間件、分組、限流、CORS |
| **Client** | 統一 HTTP/WS 客戶端（2.8.0 前為 `HttpClient`，保留相容別名），透過抽象層封裝底層請求庫（目前為 aiohttp），提供請求統計、重試、日誌、WebSocket 客戶端、ErisPulse 異常體系等功能。客戶端和服務端 WebSocket 共享 `WebSocketConnectionBase` 基類 |

## 初始化流程

下圖展示了 `sdk.init()` 的完整初始化過程：

```mermaid
flowchart TD
    A["sdk.init()"] --> B["準備執行環境"]
    B --> B1["加載配置檔案"]
    B1 --> B2["設定全域異常處理"]
    B2 --> C["適配器 & 模組發現"]
    C --> D{"平行加載"}
    D --> D1["從 PyPI 加載適配器"]
    D --> D2["從 PyPI 加載模組"]
    D1 & D2 --> E["註冊適配器"]
    E --> E1["啟動適配器"]
    E1 --> F["註冊模組"]
    F --> F1{"依賴驗證"}
    F1 -->|"缺失依賴"| F2["跳過該模組並記錄警告"]
    F1 -->|"依賴滿足"| F3["拓撲排序<br/>（Kahn 算法 + 優先級）"]
    F3 --> G["按序初始化模組<br/>（實例化 + on_load）"]
    F2 --> G
    G --> H["啟動路由伺服器"]
    H --> K["運行就緒"]
```

### 初始化階段詳解

> 完整的初始化鏈路拆解（Finder / Loader / Manager / Router）、底層入口（`init()` / `init_task()` / `init_sync()`）與手動完整啟動見 [啟動流程與手動控制](advanced/startup.md)。

## 事件處理流程

下圖展示了訊息從平台到處理器的完整流轉路徑：

```mermaid
flowchart LR
    A["平台原始訊息"] --> B["適配器接收"]
    B --> C["轉換為 OneBot12 標準"]
    C --> D["adapter.emit()"]
    D --> E["執行中間件鏈"]
    E --> F{"事件分發"}
    F --> G1["command<br/>命令處理器"]
    F --> G2["message<br/>訊息處理器"]
    F --> G3["notice<br/>通知處理器"]
    F --> G4["request<br/>請求處理器"]
    F --> G5["meta<br/>元事件處理器"]
    G1 & G2 & G3 & G4 & G5 --> H["處理器回調執行"]
    H --> I["event.reply()<br/>透過 SendDSL 回覆"]
    I --> J["適配器發送至平台"]
```

### 事件處理鏈路詳解

上面這張圖是「結果」；下面拆開 `adapter.emit()` 之後框架**在背後做了什麼**——這是一條三層分發的鏈路：

```mermaid
sequenceDiagram
    participant P as 平台
    participant A as 適配器總線層<br/>AdapterManager.emit
    participant T as 處理器 Task 層<br/>_dispatch_handler_task
    participant E as Event 模組層<br/>_process_event

    P->>A: 原生事件
    A->>A: 提取 platform/type/detail_type + 原始字段
    A->>A: [Recv] 接收日誌
    A->>A: lifecycle.adapter.event.receive（最早期鉤子）
    A->>A: 處理 self 字段（meta 分支 / Bot 自動註冊）
    A->>A: 中間件鏈（串行，可改寫事件資料）
    A->>A: 收集 handler（具體類型 + 通配符 *）
    A->>A: 身份准入 + 作用域過濾（建立 Task 前，靜默丟棄/跳過）
    A->>T: asyncio.create_task（fire-and-forget）
    A->>A: lifecycle.adapter.event.dispatched（最末鉤子）
    T->>T: 取得併發信號量（預設上限 64）
    T->>E: 調用 Event 模組掛載的處理器
    E->>E: lifecycle.event.pre_process
    E->>E: ignore_self（訊息事件預設忽略自身）
    E->>E: 按優先級分組：高→低、組間串行、組內併發
    E->>E: 組內副本執行 + 字段合併（衝突告警）
    E->>E: 組後檢查 stop() 阻斷更低優先級
    T->>T: 慢日誌（超過 framework.handler_slow_threshold 告警，預設 10s；wait_reply 時間白名單）
```

**每一步框架做了什麼、你能干預什麼：**

| 階段 | 框架做了什麼 | 你能干預的 |
|------|-------------|-----------|
| 接收 | 提取標準字段，保留 `{platform}_raw` 原始資料；寫 `[Recv]` 日誌 | 監聽 `adapter.event.receive` 拿到最早期事件 |
| self 字段 | meta 事件走 connect/disconnect/heartbeat 分支；普通事件自動註冊 Bot 並觸發 `adapter.bot.online` | 監聽 `adapter.bot.online` / `bot.offline` |
| 中間件 | **串行**執行，返回值非 None 則替換事件資料 | 註冊中間件改寫/攔截事件 |
| 分發收集 | 先取具體類型 handler，再取 `*` 通配符 handler | — |
| 身份維度 | 分發入口按 用戶>會話>Bot>適配器 判定事件收不收（`scope.is_identity_allowed`），**拒絕則整個事件丟棄** | `ErisPulse.scope.identity` 綁定 |
| 作用域過濾 | 按模組 owner 判定 `scope.is_allowed`（會話級>Bot級>平台級），**不通過則靜默跳過** | 配置作用域白名單/黑名單 |
| 調度 | 每個匹配 handler 獨立 `asyncio.Task`，`emit()` **不等待** handler 完成即返回 | — |
| 優先級 | 高優先級組先執行；**組間串行、組內併發**（組內各自持有事件副本，改字段合併回原事件，衝突打 WARNING） | `@command(..., priority=N)` / 註冊時指定 priority |
| 阻斷 | 每處理完一組檢查 `event.is_stopped()`，命中則**不再執行更低優先級** | `event.mark_processed(stop=True)` / `event.done()` |

> **常見誤區**：
> 1. **作用域過濾是靜默的**——被屏蔽的 handler 不報錯不回應，只在 TRACE 級日誌可見（`core.scope.denied`）。「我的模組沒收到訊息」優先排查作用域綁定。
> 2. **handler 天然併發**——框架已為每個 handler 建獨立 Task，你**不需要**再自己 `asyncio.create_task` 包一層。
> 3. **同優先級組內不阻斷**——`mark_processed(stop=True)` 只阻止更低優先級組，同組內已併發的 handler 不會中途被打斷。
> 4. **慢日誌閾值可配置**——處理器耗時超過 `ErisPulse.framework.handler_slow_threshold`（預設 10 秒，熱更新生效）會在日誌打 WARNING（`wait_reply` 等待時間已從耗時中剔除），但不中斷執行；事件處理器、生命週期鉤子共用該閾值。

> 作用域（scope）的模組維度三級綁定、身份維度准入與出站動作限制細節見 [作用域（scope）](advanced/scope.md)；事件作用域文字過濾與命令使用者 ACL 見 [事件處理入門](getting-started/event-handling.md)；併發上限配置見 [配置指南](user-guide/configuration.md#框架配置)。

## 生命週期事件

下圖展示了框架各元件的生命週期事件觸發順序：

```mermaid
flowchart LR
    subgraph Core["核心"]
        direction LR
        C1["core.init.start"] --> C2["core.init.complete"]
    end

    subgraph AdapterLife["適配器"]
        direction LR
        A1["adapter.start"] --> A2["adapter.status.change"] --> A3["adapter.stop"] --> A4["adapter.stopped"]
    end

    subgraph ModuleLife["模組"]
        direction LR
        M1["module.load"] --> M2["module.init"] --> M3["module.unload"]
    end

    subgraph BotLife["Bot"]
        direction LR
        B1["adapter.bot.online"] --> B2["adapter.bot.offline"]
    end

    Core --> AdapterLife
    AdapterLife --> ModuleLife
    AdapterLife -.-> BotLife
```

### 監聽生命週期事件

> 完整的事件監聽方法（`lifecycle.on()` / `once()` / `has_handlers()`）、全部生命週期事件列表與資料格式見 [生命週期管理](advanced/lifecycle.md)。

## 模組加載策略

ErisPulse 支援三種模組加載策略，由 `get_load_strategy()` 回傳的 `ModuleLoadStrategy` 聲明：

```mermaid
flowchart TD
    A["模組註冊到 ModuleManager"] --> B{"加載策略"}
    B -->|"lazy_load = true<br/>+ activate_on 聲明"| C["建立 ModuleActivator 代理"]
    B -->|"lazy_load = true<br/>無 activate_on"| D["建立 LazyModule 代理"]
    B -->|"lazy_load = false"| E["立即建立實例"]
    C --> F["註冊事件/命令 stub 到分發器"]
    F --> G["掛載到 sdk 屬性"]
    G --> H["事件到達觸發激活"]
    H --> I["實例化 + on_load() + 注銷 stub"]
    D --> J["掛載到 sdk 屬性"]
    J --> K["首次屬性存取時初始化"]
    E --> L["呼叫 on_load()"]
    L --> M["掛載到 sdk 屬性"]
```

> 更多詳情請參考 [懶加載系統](advanced/lazy-loading.md)、[生命週期管理](advanced/lifecycle.md) 與模組文件。

### 事件驅動懶激活（`activate_on`）觸發架構

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

`activate_on` 允許模組在**首個匹配事件/命令到達時**才加載，避免常駐記憶體，同時保證事件不丟失：

```mermaid
flowchart LR
    subgraph Declare["模組聲請"]
        S1["get_load_strategy() 回傳<br/>ModuleLoadStrategy(activate_on=...)"] --> S2["activate_on 語法：<br/>str / dict / list 自由混合"]
        S2 --> S2a["'message' → 事件類型級"]
        S2 --> S2b["{'notice': 'group_member_increase'}<br/>→ 類型 + detail_type"]
        S2 --> S2c["{'command': 'roll'}<br/>→ 命令觸發（簡寫/列表）"]
        S2 --> S2d["{'command': {'name': 'dice', 'help': ...,<br/>'aliases': [...], 'hidden': ...}}<br/>→ 命令觸發（dict 聲明）"]
    end

    subgraph Runtime["執行期"]
        R1["ModuleActivator 註冊 stub"] --> R1a["事件 stub → message/notice/request/meta 管理器<br/>優先級 ACTIVATION_STUB_PRIORITY（極低）"]
        R1 --> R1b["命令 stub → 命令管理器<br/>佔位命令（鏡像 dict 聲明的 help/usage/group/aliases/hidden）"]
        R1a --> R2{"觸發事件到達"}
        R1b --> R2
        R2 --> R3["按 owner 過作用域過濾"]
        R3 --> R4["asyncio.Lock 防止重複激活"]
        R4 --> R5["實例化模組 + 呼叫 on_load()"]
        R5 --> R6["註銷全部 stub"]
        R6 --> R7["事件轉發到真實處理器"]
    end

    Declare --> Runtime
```

**觸發語意要點：**

> 完整的 `activate_on` 語法（str / dict / list）、命令 dict 聲明、佔位命令 help 回退鏈、作用域過濾與失敗語意見 [懶加載系統](advanced/lazy-loading.md#事件驅動懶激活activate_on)。

## 本地插件資料夾架構

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

本地插件（`plugins/` 目錄）無需打包發布，框架啟動時自動發現並加載：

```mermaid
flowchart TD
    A["專案 plugins/ 目錄<br/>（ErisPulse.framework.plugins_dir，支援多目錄）"] --> B{"PluginFolderLoader.discover()"}
    B --> C["單檔案：dice.py → 插件名 = 檔案名"]
    B --> D["包形式：weather/（含 __init__.py）→ 插件名 = 目錄名"]
    B --> E["忽略：__pycache__ / _ 開頭 / 非 .py / 無 __init__.py 目錄"]
    C --> F["導入模組（spec_from_file_location）"]
    D --> G["導入模組（sys.path + import_module）"]
    F --> H["識別模組類：Main（BaseModule 子類）優先，回落首個子類"]
    G --> H
    H --> I["構造與 entry-point 一致的 moduleInfo"]
    I --> J["ModuleLoader.load() 合併<br/>本地優先覆蓋 PyPI 同名安裝包"]
    J --> K["與安裝包模組共用：<br/>啟用狀態 / 作用域 / meta / i18n / 上下文"]
```

**約定與特性：**

- 插件名來源：單檔案取檔案名，包形式取目錄名
- 本地插件 `moduleInfo.meta.source == "plugin_folder"`，與 PyPI 安裝包模組無縫共存
- 同名時本地優先（便於本地覆蓋調試），被禁用時同時移除同名 entry-point 條目
- 插件名即頂層模組名：與標準庫模組、或與另一來源的已導入模組重名時拒絕加載並告警（前者會全域遮蔽標準庫，後者取回的是別的模組）
- 與插件同目錄的輔助模組（`_` 前綴的 `.py`，被插件 import）隨插件的 purge 卸載 / 熱重載一併從 `sys.modules` 移除，重載時重導入磁碟上的新程式碼

## 模組熱重載架構

熱重載對**全部模組來源**一致：本地插件（`plugins/` 目錄）、執行時註冊（`sdk.module.register()`）、PyPI 安裝包模組均可透過 `sdk.reload_module()` / `sdk.module.reload()` 熱重載——**預設即全量重載**（按頂層包名清理 import 緩存並重導依賴者程式碼，`full=False` 為輕量逃生門）；`sdk.reload_all_modules()` / `sdk.module.reload_all()` 可一次全量重載所有已註冊模組（pip 批量升級後呼叫即可全部生效）：

```mermaid
flowchart TD
    A["sdk.enable_plugin_hot_reload()<br/>（自動監控，僅本地插件目錄）"] --> B["PluginReloadWatcher 啟動"]
    B --> C["PollingObserver（背景守護執行緒）<br/>定期比較 .py 檔案 mtime"]
    C --> D{"插件檔案變更"}
    D --> E["變更去抖（預設 1 秒）"]
    E --> F["_handle_change 解析插件名<br/>（單檔案 / 包形式）"]
    F --> G["asyncio.run_coroutine_threadsafe<br/>調度回主事件迴圈"]
    G --> H["sdk.reload_module(name, full=True 預設)<br/>（也可對任意模組手動呼叫）"]
    H --> I["語法預檢（逐檔案解析）<br/>失敗即拒絕重載，舊實例繼續服務"]
    I --> J["卸載舊實例（on_before_unload → on_unload）<br/>收集依賴者準備級聯重載"]
    J --> K{"模組來源？"}
    K -->|"plugin_folder"| L["清理註冊與插件 sys.modules<br/>重掃描 plugins/ 目錄"]
    K -->|"runtime 執行時註冊"| M["按定義模組清緩存重導<br/>按類名重取（__main__ 守衛）"]
    K -->|"PyPI 安裝包"| N["清理註冊 + 按 top_level 清理包<br/>sys.modules 子樹 + __pycache__ 字節碼<br/>（元資料缺失時按舊模組物件頂層段兜底）<br/>刷新導入緩存後重查 entry-point"]
    L --> O["重新 register + load"]
    M --> O
    N --> O
    O --> P["掛載新實例到 sdk 屬性<br/>核對新舊類身份（假重載告警）"]
    P --> Q["級聯重載依賴者<br/>（插件/執行時完整重載；<br/>PyPI 依賴者預設同樣重導程式碼）"]
    L -.->|"檔案已刪除"| R["從加載結果移除"]
    M -.->|"定義不可安全重導"| R
    N -.->|"entry-point 已消失（已卸載）"| R
```

**三種來源的差異僅在發現階段**，預檢、卸載、級聯重載完全一致：

- **本地插件**（`moduleInfo.meta.source == "plugin_folder"`）：清理插件名對應 `sys.modules`（連同同目錄的輔助模組）後重掃描 `plugins/` 目錄；檔案已刪除則從加載結果移除
- **執行時註冊**（`source == "runtime"`）：按定義模組重導、按類名重取並重建註冊；定義於 `__main__` / 無源檔案的類拒絕重導（守衛告警，避免重執行入口腳本）
- **PyPI 安裝包**：按 `meta.top_level` 清理包的 `sys.modules` 子樹，刷新導入緩存（突破 entry-point 60 秒緩存）後重查並重新導入；entry-point 已消失（pip 卸載）則從加載結果移除

**預設語意與可靠性保障（2.11）：**

- **reload 即全量重載**：預設按頂層包名清理 `sys.modules` 並重導依賴者程式碼；`full=False` 僅按元資料清理、PyPI 依賴者直接重新實例化（超大依賴樹的性能逃生門）
- **語法預檢閘門**：進入卸載流程之前逐檔案語法解析，失敗即拒絕重載——舊實例未卸載、繼續服務，語法錯誤永遠不會把模組推進「半死狀態」（超大包超過檔案數上限時跳過預檢）
- **緩存兜底**：`top_level` 元資料缺失時按「舊模組物件 `__name__` 前綴 → 模組類 `__module__` 前綴」兩級推導清理範圍；重載同時清除源檔案字節碼緩存（`__pycache__`），同秒同長度的小改寫也能生效
- **身份核對**：重載成功後斷言新舊類身份變化，未變化（C 扩展等清不掉的緩存）顯式告警並隨 `module.reload` 事件攜帶 `identity_changed: false`；`module.get_info()` 以 `running_identity` / `stale` 字段暴露「註冊版本 ≠ 運行版本」
- **失敗可查**：load 失敗現場（例外 + traceback）可經 `module.last_error(名字)` / `get_info()["last_error"]` 直接查詢，失敗路徑同時清洗該模組 import 緩存——「改完程式碼再 reload 一次」必定讀到新程式碼
- 重載會把原本懶加載的模組強制激活（顯式日誌）；`reload_all_modules()` 則保持懶加載策略、僅將重載前處於已加載態的模組重新激活，歸眠（休眠）中的模組保持歸眠
- `reload_all_modules()` 按依賴拓撲序重新加載，單模組失敗僅記錄診斷並跳過（無整體回滾——on_unload 副作用不可撤銷，與單模組熱重載的盡力而為語意一致）；重載失敗已回滾的場景同樣如此，日誌會明確提示舊實例處於已收尾狀態

## 適配器熱重載架構

適配器程式級熱重載（2.11）與模組管線同構：`sdk.adapter.reload(平台名)` / `sdk.reload_adapter(平台名)` 對**本地插件**與 **PyPI 安裝包**兩種來源執行——

```mermaid
flowchart TD
    A["sdk.adapter.reload(平台名)"] --> B["語法預檢（逐檔案解析）<br/>失敗即拒絕重載，舊適配器繼續服務"]
    B --> C["快照：adapterInfo / 實例 / 啟動態 /<br/>啟動任務 / bots / sys.modules 條目"]
    C --> D["unload（shutdown 即清理：<br/>路由/事件/命令/任務/連線/bot offline + 註銷）"]
    D --> E["清緩存：__pycache__ 字節碼 →<br/>sys.modules 子樹 → invalidate_caches<br/>→ finder 緩存 → 插件路徑記錄"]
    E --> F{"來源？"}
    F -->|"插件目錄"| G["重掃描 plugins/（discover_adapters）"]
    F -->|"PyPI 安裝包"| H["重查 entry-point 並重導入<br/>（top_level 清理 + 類 __module__ 兜底）"]
    G --> I["重新 register + startup（原運行態）<br/>核對類身份（假重載告警）"]
    H --> I
    I --> J["adapter.reload 事件<br/>identity_changed / version_old→new / was_started"]
    G -.->|"插件已刪除"| K["從加載結果移除"]
    H -.->|"entry-point 已消失"| K
    I -.->|"失敗"| L["回滾：恢復 sys.modules /<br/>註冊存根 / 實例 / 啟動態"]
```

**與模組管線的差異：**

- 適配器無懶加載與依賴級聯：重載**不級聯**依賴它的其它適配器（僅告警——依賴方經註冊表間接消費，無實例級聯語意）
- 啟動是異步鏈（`startup` 經 `_run_adapter` 派發，含依賴跳過與指數退避重試）：啟動暫時失敗**不判重載失敗**（程式碼已換新），結果經 `adapter.status.change` 播報
- `register()` 的實例重用陷阱（類同物件則舊實例被復用）由「pyc 清理 + sys.modules 清除 + 身份核對」三件套兜底
- 生命週期事件：`adapter.reload`（payload 携带 `adapter_name` / `success` / `full` / `duration_ms` / `identity_changed` / `version_old→new` / `was_started` / `source`）



====
快速开始
====

# 快速入門

> **這是你的第一步。** 在 5 分鐘內從零開始運行一個 ErisPulse 机器人——先看效果，再逐步深入每一步。

## 60 秒效果：先讓機器人回你一句話

**1. 安裝**（Python >= 3.11）：

```bash
pip install ErisPulse
```

**2. 初始化項目**。向導會讓你設定項目名、選擇要接入的平台適配器並完成設定，然後產生 `main.py` 和 `config/config.toml`：

```bash
epsdk init
```

**3. 打開 `main.py`，替換為這 9 行程式碼**：

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("ping", help="測試機器人是否在線")
async def ping_handler(event):
    await event.reply("Pong！機器人運行正常。")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

**4. 運行**：

```bash
epsdk run main.py
```

終端會輸出框架啟動日誌和適配器的連線資訊。這時在你接入的平台裡給機器人發 `/ping`，它會回覆：

> Pong！機器人運行正常。

看到這條回覆，說明框架、適配器、事件處理這條鏈路已經打通。沒跑通？直接翻到文末[遇到問題](#遇到問題)；跑通了，往下看每一步還有哪些選擇。

## 安裝 ErisPulse：三種方式

上面使用的是最直接的 pip。根據你的環境選擇：

### 使用 pip 安裝

確保你的 Python 版本 >= 3.11，然後使用 pip 安裝：

```bash
pip install ErisPulse
```

如果你已經安裝 [uv](https://github.com/astral-sh/uv)，也可以使用 `uv pip install ErisPulse`，安裝速度更快。

只想把 `epsdk` 命令列工具裝到全域、不污染專案環境時，推薦 `uv tool install`：

```bash
uv tool install ErisPulse
```

安裝後 `epsdk` 全域可用：在專案目錄內執行時會自動感知專案 `.venv`（`epsdk install` 裝進專案環境、`epsdk run` 用專案環境執行），框架本體由工具環境提供。詳見[安裝參考](user-guide/installation.md)。

### 一鍵安裝腳本（新環境推薦）

安裝腳本會自動偵測您的環境（Docker、Python、uv），並引導您選擇最適合的安裝方式，支援多語言（中文/English/日本語/Русский/繁體中文）。

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> [!NOTE]
> macOS 自帶的 bash 為 3.2，需先執行 `brew install bash`。

腳本會引導您完成：

- **Docker 安裝**（偵測到 Docker 時推薦）：選擇鏡像來源（Docker Hub / GHCR）、版本通道（穩定版 / 預發布版）、Dashboard 管理介面配置、連接埠設定
- **全域 CLI 安裝（uv tool，推薦）**：將 `epsdk` 安裝為全域命令，無需虛擬環境，uv 自動管理 Python（系統版本過低亦可）；專案目錄內執行時自動感知專案 `.venv`
- **傳統安裝**：自動建立虛擬環境、選擇 ErisPulse 版本、可選安裝 Dashboard 管理介面模組

### 使用 Docker

Docker 鏡像已內建 ErisPulse 框架和 Dashboard 管理介面，支援 `linux/amd64` 和 `linux/arm64` 架構。

```bash
# 下載 docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# 設定 Dashboard 令牌並啟動
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

<details>
<summary>Docker Hub 不可用？</summary>

使用 GitHub Container Registry 鏡像，修改 `docker-compose.yml` 中的 image：

```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

啟動後訪問 `http://<host>:8000/Dashboard`，使用設定的令牌登入。

## 初始化項目

### 交互式初始化（推薦）

```bash
epsdk init
```

這將啟動一個交互式向導，引導您完成：
- 項目名稱設置
- 日誌級別配置
- 伺服器配置（主機和端口）
- 適配器選擇和配置
- 項目結構創建

### 快速初始化

```bash
# 指定項目名稱的快速模式
epsdk init -q -n my_bot

# 或者只指定項目名稱
epsdk init -n my_bot
```

### 手動創建項目

如果更喜歡手動創建項目：

```bash
mkdir my_bot && cd my_bot
epsdk init
```

## 安裝模塊

### 通過 CLI 安裝

```bash
epsdk install Yunhu AIChat
```

### 查看可用模塊

```bash
epsdk list-remote
```

### 交互式安裝

不指定包名時進入交互式安裝界面：

```bash
epsdk install
```

## 運行項目

```bash
# 普通運行
epsdk run main.py

# 熱重載模式（開發時推薦）
epsdk run main.py --reload
```

## 啟用 IDE 補全（可選）

ErisPulse 動態發現模塊/適配器，IDE 默认無法補全平台特有方法。  
運行以下命令生成類型存根：

```bash
epsdk types
```

生成後用導入的類型作為變量標註即可獲得精確補全（詳見 [IDE 補全指南](./getting-started/ide-completion.md)）：

```python
from _ep_types import Yunhu
from ErisPulse import sdk

adapter: Yunhu = sdk.adapter.get("yunhu")
await adapter.Send.To("group", "123").Board(...)  # 補全平台特有方法
```

## 項目結構

初始化後的項目結構：

```
my_bot/
├── config/
│   └── config.toml          # 配置文件
└── main.py                  # 入口文件

```

## 配置文件

基本的 `config.toml` 配置：

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000

[ErisPulse.logger]
level = "INFO"

[Yunhu_Adapter]
# 適配器配置
```



====
入门指南
====


### 入门指南总览

# 入門指南

> [!TIP]
> **什麼時候需要讀這篇**：機器人已經用 [5 分鐘快速開始](../quick-start.md) 跑起來了，想系統理解框架的核心概念、把常用能力學全。還沒跑起來先去完成快速開始；只想按需查某個問題則直接跳到對應單篇。

機器人跑起來之後，這裡帶你系統理解框架的核心概念和常用能力。

## 學習路徑

以下即文件首頁定義的 **L1 核心五篇**——按順序讀完（約 1–2 小時）即可獨立開發 90% 的功能：

| 步驟 | 主題 | 說明 |
|------|------|------|
| 1 | [模組開發入門](../developer-guide/modules/getting-started.md) | 建立獨立模組套件，理解模組結構與註冊機制 |
| 2 | [基礎概念](basic-concepts.md) | 理解 ErisPulse 的核心架構和模組設計 |
| 3 | [Event 包裝類別](../developer-guide/modules/event-wrapper.md) | 掌握事件物件的回覆、請求與欄位存取 |
| 4 | [設定檔說明](../user-guide/configuration.md) | 會填設定、懂熱更新與環境變數覆寫 |
| 5 | [例外捕捉](../advanced/errors.md) | 認識框架例外層級，寫出不會崩潰的處理鏈 |

本目錄內還有幾篇**依需求查閱**的配套文件：

| 文件 | 什麼時候讀 |
|------|-----------|
| [建立第一個機器人](first-bot.md) | 想先動手寫一個嵌入式處理器，再學模組化開發 |
| [事件處理入門](event-handling.md) | 需要按事件類型（訊息 / 命令 / 通知 / 請求）速查處理方式 |
| [常見任務範例](common-tasks.md) | 要複製儲存、定時任務、權限控制的現成完整程式碼 |
| [IDE 補全指南](ide-completion.md) | 想要平台專有方法的 IDE 自動補全 |

## 開發方式選擇

ErisPulse 支援兩種開發方式：

| 方式 | 適用場景 | 說明 |
|------|---------|------|
| **嵌入式開發** | 快速原型、專案內部功能 | 直接在 `main.py` 中編寫處理器，無需建立獨立模組 |
| **模組開發**（推薦） | 生產環境、功能分發 | 建立獨立的 Python 套件，透過 `epsdk install` 安裝使用 |

> 兩種方式的詳細對比和範例請參考 [建立第一個機器人](first-bot.md) 和 [模組開發入門](../developer-guide/modules/getting-started.md)。

## 架構概覽

ErisPulse 採用事件驅動架構，核心由以下系統組成：

- **適配器系統** — 與各平台通信，將平台事件轉換為統一的 OneBot12 標準格式
- **事件系統** — 處理訊息、命令、通知、請求、元事件五大類事件
- **模組系統** — 透過獨立模組擴展功能，支援依賴管理和懶加載
- **核心模組** — 提供 Storage（儲存）、Config（設定）、Logger（日誌）、Router（路由）等基礎能力

> 詳細的架構圖和初始化流程請參考 [架構概覽](../architecture.md)。



### 创建第一个机器人

# 建立第一個機器人

> [!TIP]
> **什麼時候需要讀這篇**：機器人已經能跑，想寫出第一個 `/hello` 命令處理器、搞懂 `sdk.run` 與命令裝飾器各自在做什麼。如果還沒裝好 ErisPulse、初始化專案，先完成 [5 分鐘快速開始](../quick-start.md) 的「安裝」「初始化專案」「執行專案」三步；不需要則跳過。

跑通快速開始只是第一步——這篇帶你寫出第一個命令處理器，並解釋每一行程式碼在框架裡發生了什麼。

## 第一步：撰寫第一個命令

開啟 `main.py`，撰寫一個簡單的命令處理器：

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="發送問候訊息")
async def hello_handler(event):
    """處理 hello 命令"""
    user_name = event.get_user_nickname() or "朋友"
    await event.reply(f"你好，{user_name}！我是 ErisPulse 機器人。")

@command("ping", help="測試機器人是否在線")
async def ping_handler(event):
    """處理 ping 命令"""
    await event.reply("Pong！機器人運行正常。")

async def main():
    """主入口函數"""
    print("正在啟動 ErisPulse...")
    
    # keep_running=True（預設）：框架阻塞維持運行，直到收到關閉訊號（如 Ctrl+C）
    await sdk.run(keep_running=True)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
```

### `keep_running` 參數

`sdk.run(keep_running)` 控制框架是否阻塞維持運行：

- **`keep_running=True`（預設）**：`run()` 會一直阻塞，直到收到關閉訊號（如 Ctrl+C），適合純 bot 應用。
- **`keep_running=False`**：`run()` 初始化完成後立即返回，**框架並不會卸載**——已啟動的適配器/模組仍作為背景任務繼續處理訊息事件，你可以接著執行自己的邏輯，直到事件迴圈結束框架才隨之關閉。例如：

```python
async def main():
    await sdk.run(keep_running=False)   # 初始化後立即返回
    # 框架已在背景運行，這裡可以繼續做別的事
    while True:
        await asyncio.sleep(3600)
        print("每小時檢查一次")
```

> 除了 `run()` 的兩種模式，還有 `init()`/`uninit()` 手動控制生命週期、單獨啟停適配器/路由等更精細的方式，請參閱 [啟動流程與手動控制](../advanced/startup.md)。

## 第二步：執行機器人

```bash
# 普通執行
epsdk run main.py

# 開發模式（支援熱重載）
epsdk run main.py --reload
```

## 第三步：測試機器人

在你的聊天平台中發送命令：

```
/hello
```

你應該會收到機器人的回覆。

## 代碼說明

### 命令裝飾器

```python
@command("hello", help="發送問候訊息")
```

- `hello`：命令名稱，使用者透過 `/hello` 呼叫
- `help`：命令幫助說明，在 `/help` 命令中顯示

### 事件參數

```python
async def hello_handler(event):
```

`event` 參數是一個 Event 物件，包含：
- 消息內容：`event.get_text()`
- 發送者資訊：`event.get_user_id()`、`event.get_user_nickname()`
- 平台資訊：`event.get_platform()`
- 群組資訊：`event.get_group_id()`
- 原始資料：`event.get_raw()`

> 完整的 Event 物件方法請參考 [Event 包裝類詳解](../developer-guide/modules/event-wrapper.md)。

### 發送回覆

```python
await event.reply("回覆內容")
```

`event.reply()` 是一個便捷方法，用於向發送者發送訊息。

## 擴展：添加更多功能

ErisPulse 提供了豐富的事件處理和數據處理能力：

- **消息監聽**：使用 `@message.on_message()` 監聽各類消息 → [事件處理入門](event-handling.md)
- **通知監聽**：使用 `@notice.on_friend_add()` 等監聽系統通知 → [事件處理入門](event-handling.md)
- **數據存儲**：使用 `sdk.storage.get/set` 持久化數據 → [常見任務示例](common-tasks.md)

## 常見問題

### 命令沒有響應？

1. 檢查適配器是否正確配置，確認 `config/config.toml` 中適配器的 `status` 為 `true`
2. 查看終端日誌輸出，確認是否有錯誤資訊（特別是 `ERROR` 級別日誌）
3. 確認命令前綴是否正確（預設是 `/`），可在設定檔中查看 `[ErisPulse.event.command]` 部分
4. 確認命令名稱拼寫正確，注意大小寫敏感性設定

### 如何修改命令前綴？

在 `config.toml` 中添加：

```toml
[ErisPulse.event.command]
prefix = "!"
case_sensitive = false
```

### 如何支援多平台？

ErisPulse 使用 OneBot12 標準統一了不同平台的事件格式，`@command` 和 `@message` 註冊的處理器會自動接收所有平台的事件。透過 `event.get_platform()` 可以區分來源平台：

```python
@command("hello")
async def hello_handler(event):
    platform = event.get_platform()
    
    if platform == "yunhu":
        await event.reply("你好！來自雲湖")
    elif platform == "telegram":
        await event.reply("Hello! From Telegram")
    else:
        await event.reply("你好！")
```

> 更多多平台適配技巧請參考 [常見任務範例](common-tasks.md#多平台適配)。



### 基础概念

# 基礎概念

> [!NOTE]
> **L1 核心必讀**——文件首頁「L1 核心五篇」中的第 2 篇（模組開發入門 → **基礎概念** → Event 包裝類別 → 設定檔說明 → 例外捕捉）。

一條訊息從使用者發出到機器人回覆，中間經過了哪些元件？配接器和模組各自負責什麼？讀完這篇，撰寫處理器時遇到的設計問題你都能自己回答，而不是只能照抄範例。

## 事件驅動架構

ErisPulse 採用事件驅動架構，所有的互動都透過事件來傳遞和處理。

### 事件流程

```
使用者傳送訊息
      │
      ▼
平台接收
      │
      ▼
配接器接收平台原生事件
      │
      ▼
轉換為 OneBot12 標準事件
      │
      ▼
提交到事件系統
      │
      ▼
分發給已註冊的處理器
      │
      ▼
模組處理事件
      │
      ▼
透過配接器傳送回應
      │
      ▼
平台顯示給使用者
```

### OneBot12 標準

ErisPulse 使用 OneBot12 作為核心事件標準。OneBot12 是一個通用的聊天機器人應用程式介面標準，定義了統一的事件格式。

所有配接器都會將平台特定的事件轉換為 OneBot12 格式，確保程式碼的一致性。

## 核心元件

### 1. SDK 物件

SDK 是所有功能的統一進入點，提供對核心元件的存取。

```python
from ErisPulse import sdk

# 存取核心模組
sdk.storage    # 儲存系統
sdk.config     # 設定系統
sdk.logger     # 日誌系統
sdk.adapter    # 配接器系統
sdk.module     # 模組系統
sdk.router     # 路由系統
sdk.client     # HTTP 用戶端
sdk.lifecycle  # 生命週期系統
```

> [!WARNING]
> **統一從根匯入**：`from ErisPulse.Core import adapter` / `import ErisPulse.Core.adapter`
> 這類寫法綁定到的是**管理器實例**（`AdapterManager` 單例）而非子模組——`ErisPulse.Core`
> 套件的 re-export 會遮蔽同名子模組。撰寫測試、patch 或需要模組物件本身時，請一律使用
> `from ErisPulse import sdk` 根匯入（`sdk.adapter` 即管理器實例）。

### 2. Event 物件

Event 物件封裝了事件資料，提供了便捷的存取方法。

```python
@command("info")
async def info_handler(event):
    # 取得事件資訊
    event_id = event.get_id()
    user_id = event.get_user_id()
    platform = event.get_platform()
    text = event.get_text()
    
    # 傳送回覆
    await event.reply(f"使用者: {user_id}, 平台: {platform}")
```

### 3. 配接器

配接器是 ErisPulse 與外部平台之間的橋樑。

**職責：**
- 接收平台原生事件
- 轉換為 OneBot12 標準格式
- 將標準格式事件傳送到平台

**範例配接器：**
- Yunhu 配接器：與雲湖平台通訊
- Telegram 配接器：與 Telegram Bot API 通訊
- OneBot11 配接器：與 OneBot11 相容的應用程式通訊
- Email 配接器：處理郵件收發

### 4. 模組

模組是功能擴充的基本單位，可以：

- 註冊事件處理器
- 實作業務邏輯
- 呼叫配接器傳送訊息
- 使用核心模組提供的服務

#### 模組發現機制

ErisPulse 透過 Python 的 `importlib.metadata.entry_points` 發現已安裝的模組。模組在 `pyproject.toml` 中宣告進入點：

```toml
[project.entry-points."erispulse.module"]
MyModule = "my_package:Main"
```

SDK 初始化時會掃描所有 `erispulse.module` 群組的進入點，將模組類別註冊到 `ModuleManager`，然後按依賴關係進行拓撲排序後依序初始化。

#### 最小可用模組

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse import sdk

class Main(BaseModule):
    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")

    async def on_load(self, event):
        self.logger.info("模組已載入")

    async def on_unload(self, event):
        self.logger.info("模組已卸載")
```

#### 模組生命週期

- **註冊**：SDK 發現模組類別並註冊到管理器
- **載入**：建立模組實例，呼叫 `on_load(event)`（`event = {"module_name": "MyModule"}`）
- **卸載**：呼叫 `on_unload(event)`，清理資源

#### 載入策略

透過 `get_load_strategy()` 宣告模組的載入行為：

```python
from ErisPulse.loaders import ModuleLoadStrategy

class Main(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,   # 是否懶載入（預設 True）
            priority=0        # 載入優先級，數值越大越先初始化
        )
```

- **`lazy_load=True`（預設）**：模組在首次被 `sdk.MyModule` 存取時才初始化，減少啟動時間
- **`lazy_load=False`**：SDK 啟動時立即初始化，適合需要監聽生命週期事件或執行定時任務的模組
- **`priority`**：同優先級的模組按註冊順序載入；數值越大越先初始化

> 詳細的懶載入機制說明請參考 [懶載入系統](../advanced/lazy-loading.md)。

## 事件類型

ErisPulse 支援 5 類事件：

| 事件類型 | 裝飾器 | 說明 |
|---------|--------|------|
| 訊息事件 | `@message.on_message()` | 使用者傳送的任何訊息（私聊、群聊） |
| 命令事件 | `@command("name")` | 以命令前綴開頭的訊息（如 `/hello`） |
| 通知事件 | `@notice.on_friend_add()` 等 | 系統通知（好友新增、群成員變化等） |
| 請求事件 | `@request.on_friend_request()` 等 | 使用者請求（好友請求、群邀請） |
| 元事件 | `@meta.on_connect()` 等 | 系統級事件（連線、斷線、心跳） |

> 各事件類型的詳細用法和程式碼範例請參考 [事件處理入門](event-handling.md)。

## 核心模組說明

### Storage（儲存）

基於 SQLite 的鍵值儲存系統，用於持久化資料。

```python
# 設定值
await sdk.storage.aset("key", "value")

# 獲取值
value = await sdk.storage.aget("key", "預設值")

# 批量操作
await sdk.storage.aset_multi({
    "key1": "value1",
    "key2": "value2"
})

# 事務
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
```

### Config（配置）

TOML 格式的設定檔管理。

```python
# 獲取設定
config = sdk.config.getConfig("MyModule", {})

# 設定設定
sdk.config.setConfig("MyModule", {"key": "value"})

# 讀取嵌套設定
value = sdk.config.getConfig("MyModule.subkey", "預設值")
```

### Logger（日誌）

模組化的日誌系統。

```python
# 記錄日誌
sdk.logger.info("這是一條資訊")
sdk.logger.warning("這是一條警告")
sdk.logger.error("這是一條錯誤")

# 獲取子日誌記錄器
child_logger = sdk.logger.get_child("submodule")
child_logger.info("子模組日誌")
```

**屬性存取語法糖**

除了使用 `get_child()` 方法外，你也可以透過**屬性存取**的方式建立子 logger，這是一種更簡潔的**語法糖**寫法：

```python
# 透過屬性存取建立子 logger
sdk.logger.mymodule.info("模組訊息")

# 支援嵌套存取
sdk.logger.mymodule.database.info("資料庫訊息")
```

### Router（路由）

HTTP 和 WebSocket 路由管理，基於 FastAPI + Uvicorn。支援裝飾器路由、中間件、分組、限流、CORS。

```python
from ErisPulse.Core import HttpRequest

@sdk.router.get("MyModule", "/api")
async def handler(request: HttpRequest):
    data = await request.json()
    return {"status": "ok"}
```

> 完整的路由 API（WebSocket、中間件、速率限制、CORS 等）請參考 [路由管理器](../advanced/router.md)。

### Client（網路用戶端）

統一的網路用戶端，聚合了 HTTP 請求、WebSocket 連線、連線池管理、自動重試、超時控制、請求統計和生命週期事件整合。

```python
from ErisPulse.Core import client

# HTTP 請求
resp = await client.get("https://api.example.com/users")
data = await resp.json()

# 帶重試和超時
resp = await client.get(url, timeout=30, max_retries=3)

# WebSocket 連線
ws = await client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

> 完整的網路用戶端 API 請參考 [網路用戶端](../advanced/client.md)。

## SendDSL 訊息傳送

配接器提供鏈式呼叫的訊息傳送介面。

### 基礎傳送

```python
# 取得配接器實例
yunhu = sdk.adapter.get("yunhu")

# 傳送訊息
await yunhu.Send.To("user", "U1001").Text("Hello")

# 指定傳送帳號
await yunhu.Send.Using("bot1").To("group", "G1001").Text("群訊息")
```

### 鏈式修飾

```python
# @使用者
await yunhu.Send.To("group", "G1001").At("U2001").Text("@訊息")

# 回覆訊息
await yunhu.Send.To("group", "G1001").Reply("msg123").Text("回覆")

# @全體
await yunhu.Send.To("group", "G1001").AtAll().Text("公告")
```

### Event 回覆方法

Event 物件提供了便捷的回覆方法：

```python
@command("test")
async def test_handler(event):
    # 簡單文字回覆
    await event.reply("回覆內容")
    
    # 傳送圖片
    await event.reply("http://example.com/image.jpg", method="Image")
    
    # 傳送語音
    await event.reply("http://example.com/voice.mp3", method="Voice")
```

## 懶載入系統

ErisPulse 預設啟用模組懶載入，模組只在首次被存取（如 `sdk.MyModule`）時才初始化，顯著提高啟動速度。

```python
from ErisPulse.loaders import ModuleLoadStrategy

class Main(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,   # 啟用懶載入（預設）
            priority=0        # 載入優先級，數值越大越先初始化
        )
```

**需要停用懶載入的場景（`lazy_load=False`）：**
- 監聽生命週期事件的模組（如 `core.init.complete`）
- 啟動定時任務或背景服務的模組
- 需要在其他模組載入前完成初始化的模組

> 詳細的懶載入機制和注意事項請參考 [懶載入系統](../advanced/lazy-loading.md)。



### 事件处理入门

# 事件處理入門

> [!TIP]
> **何時需要閱讀這篇**：想讓機器人響應訊息、命令、通知、請求，或要實現等待回覆 / 多輪對話、排查「命令為什麼沒觸發」時閱讀。只想了解框架設計，看 [基礎概念](basic-concepts.md) 即可；不需要則跳過。

事件處理器就是機器人「聽懂」使用者並作出反應的地方——這篇按五類事件給出可直接複製的寫法，並覆蓋參數解析、權限、節流、多輪互動這些實戰場景。

## 事件類型概覽

ErisPulse 支援以下事件類型：

| 事件類型 | 說明 | 適用場景 |
|---------|------|---------|
| 消息事件 | 使用者發送的任何訊息 | 聊天機器人、內容過濾 |
| 命令事件 | 以命令前綴開頭的訊息 | 命令處理、功能入口 |
| 通知事件 | 系統通知（好友添加、群成員變化等） | 歡迎訊息、狀態通知 |
| 請求事件 | 使用者請求（好友請求、群邀請） | 自動處理請求 |
| 元事件 | 系統級事件（連接、心跳） | 連接監控、狀態檢查 |

> 各類型均有泛型註冊器：`notice.on_notice()` / `request.on_request()` / `meta.on_meta()`
> （接收該類型全部事件）；細分裝飾器（如 `on_group_increase`）只訂閱對應子類型，優先使用細分裝飾器。

## 消息事件處理

> **強烈建議**：為事件處理器的 `event` 參數添加 `Event` 類型註解——運行時不寫也能跑（框架分發時傳入的就是 Event 實例），註解服務於 IDE 補全與靜態檢查；為獲得**模組/適配器自定義方法**的補全，在專案根目錄跑一次 `epsdk types` 生成類型存根（見 [IDE 補全](../getting-started/ide-completion.md)）。

### 監聽所有訊息

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"收到 {user_id} 的訊息: {text}")
```

### 監聽私聊訊息

```python
from ErisPulse.Core.Event import Event
@message.on_private_message()
async def private_handler(event: Event):
    user_id = event.get_user_id()
    await event.reply(f"你好，{user_id}！這是私聊訊息。")
```

### 監聽群聊訊息

```python
from ErisPulse.Core.Event import Event
@message.on_group_message()
async def group_handler(event: Event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"群 {group_id} 中 {user_id} 發送了訊息")
```

### 監聽@訊息

```python
from ErisPulse.Core.Event import Event
@message.on_at_message()
async def at_handler(event: Event):
    # 獲取被@的使用者列表
    mentions = event.get_mentions()
    await event.reply(f"你@了這些使用者: {mentions}")
```

### 通配符與正則監聽

四個訊息裝飾器（`on_message` / `on_private_message` / `on_group_message` /
`on_at_message`）均支援 `pattern`（glob 通配符）與 `regex`（正則），不匹配的訊息
**不會觸發**處理器：

```python
from ErisPulse.Core.Event import Event
# glob 通配符：* 任意串、? 單字元、[seq] 字元集
@message.on_message(pattern="簽到*")
async def signin_handler(event: Event):
    await event.reply("簽到成功")

# 正則：匹配金額
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"收到金額：{event.get_text()}")

# pattern 與 regex 同時給出 → 兩者都須匹配
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` 同樣支援這兩個參數（見[等待回覆](../developer-guide/modules/event-wrapper.md#等待回覆功能)）。

## 命令事件處理

### 基本命令

```python
from ErisPulse.Core.Event import command

@command("help", help="顯示幫助資訊")
async def help_handler(event):
    help_text = """
可用命令：
/help - 显示帮助
/ping - 測試連接
/info - 查看資訊
    """
    await event.reply(help_text)
```

### 命令別名

```python
@command(["help", "h"], aliases=["幫助"], help="顯示幫助資訊")
async def help_handler(event):
    await event.reply("幫助資訊...")
```

使用者可以使用以下任何方式呼叫：
- `/help`
- `/h`
- `/幫助`

### 命令參數

```python
@command("echo", help="回顯訊息")
async def echo_handler(event):
    # 獲取命令參數
    args = event.get_command_args()
    
    if not args:
        await event.reply("請輸入要回顯的訊息")
    else:
        await event.reply(f"你說了: {' '.join(args)}")
```

參數保留使用者輸入的原始大小寫（即使配置為大小寫不敏感，命令名匹配歸一也不會影響參數內容）。

### 聲明式參數與選項（args= / options=）

手動解析參數需要自己處理類型轉換與錯誤提示。聲明 `args=` / `options=` 後，
框架在權限檢查通過後自動解析命令參數並**按名注入處理器**；使用者輸入錯誤時
自動回覆本地化提示與用法（不會拋異常崩潰），`/help <命令>` 也會自動展示用法：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="擲骰子",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"擲了 {count} 次 {sides} 面骰，總點數：{total}")
```

`args=` 位置參數語法：`<count:int>` 必填、`[sides:int=6]` 可選（含預設值）。支援類型：

| 類型 | 範例輸入 | 說明 |
|------|---------|------|
| `str` | `hello` | 文本（缺省類型） |
| `int` / `float` | `3` / `0.5` | 數值 |
| `bool` | `是` / `yes` / `はい` / `да` / `true` / `no` / `取消` | 布林值，複用互動確認（`Event.confirm()`）的確認詞表 |
| `literal` | `<mode:literal=fast|slow>` | 陣列，僅接受列出的值；可選形式預設取首個 |
| `duration` | `90s`、`1h30m`、`1d` | 時長，按秒折算為 float |
| `rest` | `<text:rest>` | 剩餘全部文本（必須位於最後） |

`options=` 選項為字典式聲明：鍵為處理器參數名，值為旗標形式（多個別名以 `/` 分隔）。
註解為 `bool` 的參數是布林旗標（出現即 `True`）；其餘（缺省按 `str`）是帶值選項，
支援 `--label hello` 與 `--label=hello` 兩種取值，類型跟隨處理器註解。
選項先被識別剔除，剩餘 token 再按 `args=` 解析（`rest` 覆蓋剔除選項後的剩餘文本）。

**行為要點**：

- 權限檢查先於參數解析——無權限使用者不會觸發解析
- 解析失敗（類型不符 / 缺少參數 / 參數過多 / 未知選項）自動回覆本地化錯誤 + 用法，命令仍被認領
- 聲明的參數名必須存在於處理器簽名中，否則註冊期拋 `ValueError`
- 不聲明 `args=` / `options=` 的命令行為完全不變（向後相容）

### 命令治理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手寫冷卻計時、限流窗口、使用配額、廢棄提示可用聲明替代，四者可任意組合。

**冷卻**——時長語法與 `args=` 的 `duration` 類型一致（如 `"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今天已簽到")
async def daily_handler(event):
    await event.reply("簽到成功！")
```

**限流**——滑動窗口聲明 `"次數/窗口"`（如 `"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("搜尋結果")
```

**配額**——周期內總次數上限（如 `"100/day"`、`"10/hour"`、`"500/30d"`），超限拒絕執行：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日翻譯次數已用完")
async def translate_handler(event):
    ...
```

與冷卻/限流不同，配額計數**經儲存持久化**（KV 鍵 `erispulse.usage.<key>`，重啟不丟）：
儲存不可達時自動退化為純記憶體計數並告警（此時配額重啟清零）。計數隨配額周期
切換自動清零，模組卸載時清理。

**廢棄**——呼叫時自動回覆廢棄文案，`deprecated_reject=True` 拒絕執行：

```python
@command("oldcmd", deprecated="請用 /newcmd", deprecated_reject=True)
async def old_handler(event): ...
```

鍵粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（預設，同一使用者共享）、
`"session"`（同一會話共享，如同一群）、`"global"`（所有使用者所有會話共享）。

**行為要點**：

- 冷卻 / 限流 / 配額命中預設**靜默丟棄**（對稱於作用域靜默）；聲明 `cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` 後命中即回覆該文案
- 命令命中即認領——治理命中的命令不會漏給低優先級訊息處理器
- 治理判定位於全部權限檢查與參數解析通過、實際執行前：無權限使用者不觸發，參數錯誤不消耗
- 同時聲明冷卻與限流時冷卻先判（冷卻命中不佔限流窗口）；配額在冷卻/限流判定之後
- `deprecated=` 預設回覆文案後**繼續執行**；`deprecated_reject=True` 拒絕執行（`command.executed` 鉤子記 `success=False, error="deprecated"`）
- `/help` 列表與單命令幫助自動顯示廢棄標記與文案
- 冷卻與限流狀態為進程內記憶體，模組卸載時自動清理；跨進程共享 / 重啟持久化不在範圍內（**usage 配額計數除外**——經儲存持久化，見上節）
- 聲明在註冊期校驗（fail-fast）：語法非法、鍵粒度非白名單值、reply 未搭配主聲明均拋 `ValueError`

### 處理器節流（throttle=）與防抖（debounce=）

訊息處理器防刷屏聲明——同鍵事件在間隔內至多處理一條，其餘靜默丟棄：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

防抖與節流互補：**窗口內只執行最後一條**，前序待執行任務自動取消（適合
"停止輸入後再處理"的搜尋聯想類場景）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
均支援；`throttle_key=` / `debounce_key=` 與命令治理同一套鍵粒度
（user / session / global），時長語法與 `duration` 一致。節流與 `pattern=` /
`regex=` 等既有條件疊加生效（全部滿足才觸發）；間隔內丟棄僅記 TRACE 日誌；
聲明在註冊期校驗；`throttle=` 與 `debounce=` 語義互斥（同時聲明拋 `ValueError`）。

> **防抖不半途掐斷業務**：只有尚未越過等待窗口的待執行任務會被取消；已經
> 越窗、正在執行中的處理器不會被新事件取消（避免停在任意 await 點產生
> 部分副作用）。

### 依賴注入（Depends）

公共依賴（資料庫會話、配置讀取等）可抽為依賴函數，處理器以
`Depends(依賴函數)` 作為參數預設值聲明，框架在呼叫前自動以上下文物件
呼叫依賴函數並按名注入：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

預設開啟**請求級快取**：同一次事件分發內，相同依賴函數只解析一次、所有
注入點共享結果（如 `get_db` 在一次事件中只建一次資料庫會話）；跨請求自動
不復用。可用 `Depends(get_db, use_cache=False)` 關閉單條依賴的快取。

覆蓋全部框架注入點——命令處理器、事件處理器（`message.on_message()` 等）、
生命週期鉤子（`sdk.lifecycle.on`）、SSE 路由處理器。依賴函數的第一個參數
是注入點上下文物件（事件場景為 `Event`，生命週期為事件 `data`，
路由為 `HttpRequest` / `SseEmitter`）；同步與異步依賴函數均可聲明。

**聲明其它模組的服務**（語法糖）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(模組名, 方法名, *固定參數)` 等價於在依賴函數內呼叫
`sdk.module.call(...)`。模組實例化（`__init__`）不在覆蓋範圍——實例化時無
上下文物件；FastAPI 承載的 HTTP 路由請用 FastAPI 原生 `fastapi.Depends`。

**行為要點**：

- 聲明在註冊期校驗（fail-fast）：依賴不可呼叫、或與 `args=` / `options=` 參數重名時拋 `ValueError`
- 依賴函數拋出的異常與處理器自身異常同口徑處理（命令自動回覆錯誤）
- 不聲明 `Depends` 的處理器零開銷（分發期無任何反射）
- 生命週期鉤子經 `lifecycle.emit_sync` 觸發且聲明了異步依賴（含 `Depends.module`）時，鉤子整體調度到事件迴圈執行，`emit_sync` 返回時不保證已執行完；同步入口 `sdk.module.disable()` 調用的 `on_unload` 須使用同步依賴
- FastAPI 承載的 HTTP 路由請使用 FastAPI 原生 `fastapi.Depends`

### 命令組

```python
@command("admin.reload", group="admin", help="重新載入模組")
async def reload_handler(event):
    await event.reply("模組已重新載入")

@command("admin.stop", group="admin", help="停止機器人")
async def stop_handler(event):
    await event.reply("機器人已停止")
```

`group` 參數僅用於幫助列表歸類；上面示例中的 `admin.reload` 是一個**整體命令名**
（點號只是命名風格，使用者需輸入 `/admin.reload`）。

### 子命令

命令名支援**空白分隔**的多 token 形式，實現 `/admin add`、`/admin user ban` 這樣的子命令：

```python
@command("admin", help="管理命令")
async def admin_handler(event):
    await event.reply("用法：/admin add | /admin remove")

@command("admin add", help="新增管理員")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"已新增 {target}")

@command("admin remove", aliases=["a remove"], help="移除管理員")
async def admin_remove_handler(event):
    await event.reply("已移除")
```

匹配規則（**最長前綴匹配**）：

- `/admin add x` 优先命中 `admin add`，`event.get_command_args()` 返回 `["x"]`（子命令名之後的參數）
- 仅註冊了 `admin` 時，`/admin add x` 命中 `admin`，`get_command_args()` 返回 `["add", "x"]`（歷史行為不變）
- 別名支援多 token 形式（如 `a remove`），也可用單 token 別名（如 `a`）指向子命令
- 父子命令同時註冊時，未註冊的子命令輸入（如 `/admin list x`）回落到父命令

**權限繼承**：子命令未聲明 `permission` 時，自動繼承父鏈上最近聲明了權限的祖先命令——
保護 `/admin` 即自動保護其下全部子命令；子命令自身聲明的權限優先：

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="管理命令")
async def admin_handler(event):
    ...

# 無需重複聲明 permission，自動繼承 is_admin
@command("admin add", help="新增管理員")
async def admin_add_handler(event):
    ...
```

注意：`master=True` 與 `hidden` **不會**繼承，需要時請在子命令上單獨聲明；
使用者 ACL（黑白名單）按命令全名匹配，glob 規則如 `"admin*"` 可覆蓋整組子命令。

`/help` 的命令總覽中，子命令會自動掛到可見的父命令下縮進展示
（`admin` → `admin add` 縮進一級，`admin user` → `admin user ban` 縮進兩級）。

### 命令權限與存取控制

命令權限分三層，從上到下逐層判定（**上層拒絕則不再看下層**）：

```python
# ① 命令權限 ACL（使用者側配置）：按命令的使用者黑白名單，拒絕時回覆"權限不足"
# ② master=True —— 僅框架主人可執行（框架自動檢查，拒絕時回覆"權限不足"）
@command("restart", master=True, help="重啟模組")
async def restart_handler(event):
    await event.reply("模組已重啟")

# ③ permission=呼叫函數 —— 命令自身的控制邏輯（返回 True 才執行）
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="管理面板")
async def panel_handler(event):
    await event.reply("歡迎來到管理面板")
```

**命令使用者 ACL**（`ErisPulse.event.overrides.acl`）：使用者可為任意命令配置使用者黑白名單，
命令名與使用者標識條目均支援精確 / glob / `re:` 正則（如命令名 `"roll*"`、使用者標識
`"onebot11:u_vip*"`），拒絕時回覆"權限不足"：

```toml
# config.toml —— 僅允許 123456 執行 restart；666 一律拒絕
[ErisPulse.event.overrides.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

寫在 `event.command.acl` / `event.command.default_allow` 下不生效：命令載入時檢測到這兩個鍵會告警提示遷移到 `event.overrides.*`。

判定順序：`deny` 命中 → 拒絕；`allow` 非空且未命中 → 拒絕；未配置 ACL 時遵循
`event.overrides.acl_default_allow`（`false` = 嚴格模式，無 ACL 即拒；`true` 時交給開發者預設
`master=True` / `permission`）。運行時 API（命令名支援 glob）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 允許名單
command.deny_user("restart", "onebot11", "666")       # 拒絕名單
command.remove_acl("restart")                          # 清除黑白名單
command.get_acl("restart")                             # 查詢目前名單
```

> 命令處理器從事件包導入：`from ErisPulse.Core.Event import command`；
> 也可經 SDK 事件包訪問：`sdk.Event.command`（兩者為同一單例）。
> 在模組內通常已隨命令裝飾器導入（`from ErisPulse.Core.Event import command`）。

跨命令 / 跨使用者的**事件級**存取控制（某人 / 某群 / 某 Bot 的訊息收不收）
走作用域**身份維度**（`scope.identity`）；**模組級**可用性（哪些模組能用）
走作用域**模組維度**（`scope.platforms / bots / sessions`）。
詳見[作用域（scope）](../advanced/scope.md)。

> 建議：命令內部需要聯動業務邏輯的用 `master=True` / `permission`；純按使用者 / 群做
> 存取控制的用作用域身份維度；控制模組可用性的用作用域模組維度。

### 命令優先級

```python
# 優先級數值越大，執行越早
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("高優先級處理器")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("低優先級處理器")
```

### 並行事件處理

ErisPulse 事件系統採用**同優先級並行、不同優先級串行**的調度模型：

```
事件到達
    ↓
priority=10 組: [處理器C ||處理器D] 並行 → 合併結果
    ↓ (如未中斷)
priority=0 組: [處理器A ||處理器B] 並行 → 合併結果
    ↓
...
```

- **同優先級並行**：優先級相同的多個處理器會同時執行，提高吞吐量
- **跨級串行**：不同優先級的組按順序執行（數值越大越先執行），確保高優先級處理器先運行
- **Copy-On-Write**：處理器無修改時不建立副本，確保零開銷
- **衝突處理**：同優先級多處理器修改同一欄位時，使用最後修改值並記錄警告日誌
- **中斷機制**：任意處理器呼叫 `event.done()`（預設）或 `event.done(claim=False)` 後，跳過後續低優先級組。認領與阻斷的區別見下文[「鏈路控制：認領與阻斷」](#鏈路控制認領與阻斷)

```python
# 範例：同優先級處理器並行執行
@message.on_message(priority=0)
async def handler_a(event):
    # 處理任務A
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # 與 handler_a 並行執行
    event['result_b'] = process_b()

# 不同優先級串行執行
@message.on_message(priority=10)
async def handler_c(event):
    # 優先級最高，最先執行
    pass
```

> **併發上限**：所有匹配 handler 的 Task 會**立即建立**，但透過一個信號量限制**同時在途執行數**，預設上限 **64**（`ErisPulse.framework.handler_max_concurrency`，支援熱更新）。超過上限的 Task 在信號量上排隊，等前面的完成後再進。事件洪峰時這就是你的「泄壓閥」。
>
> **慢日誌**：單個處理器耗時超過 **1 秒**時，框架會在日誌打 WARNING（`handler_slow`）。`wait_reply` 的等待時間會從耗時裡剔除，不會因為「等人回覆」誤報慢。

## 中間件：分發前改寫或否決

中間件在事件分發**之前**順序執行，防火牆、限流、事件脫敏等場景的正統實現點：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 否決：事件被丟棄，不進入任何處理器，無出站副作用
    data["checked"] = True    # 返回 dict：改寫載體（與歷史行為一致）
    # 返回 None：放行，載體不變（歷史行為）
    return data
```

| 返回值 | 行為 |
|--------|------|
| `False` | **否決**：事件立即丟棄，不進入任何處理器 |
| `dict` | 改寫事件載體後繼續分發 |
| `None` | 放行，載體不變 |

否決時框架輸出 TRACE 日誌並觸發 `adapter.event.blocked` 生命週期鉤子（攜帶中間件名與完整事件），供審計「事件為什麼沒響應」。

## 命令分發決策鏈：為什麼命令沒觸發

一條命令消息依次經過：**命令文本判定（前綴匹配，隨後是點名歸屬：`must_at_bot` 要求點名本賬戶，`ignore_other_mentions` 預設開啟——消息以 @ 其它賬戶開頭時不匹配，命令參數裡的 @ 如 `/ban @某人` 不受影響）→ 命令名/別名命中（未命中附拼寫建議）→ 命中即認領 → 作用域 → 用戶 ACL → 主人 → 權限 → 冷卻/限流 → 配額（usage）→ 棄用（deprecated，notice/rejected）→ 參數解析 → 執行**（中間件可在事件層否決，見上一節）。任何一步不滿足即終止；治理命中（冷卻/限流/配額）預設靜默丟棄，權限類拒絕會回覆用戶，棄用按聲明回覆或拒絕。

測試中 `ErisPulse-Testing` 的 `dispatch()` 直接返回這條決策鏈（`DispatchTrace`，`trace.explain()` 輸出逐行因果），生產環境可用 `ErisPulse.Core.Event.start_dispatch_trace()` 采集同樣的記錄。trace 显示 `must_at_bot` / 點名歸屬拒絕時，先確認適配器轉換層是否產出了 mention 段（帶 `user_id`）與事件 `self` 字段——兩者的缺失行為見[事件轉換器 - 點名歸屬判定的事件契約](../developer-guide/adapters/converter.md#點名歸屬判定的事件契約)。

此外 `ErisPulse.runtime` 提供三組排查診斷 API：`explain_module(模組名)` 回答"模組為什麼沒加載"（未註冊 / 懶加載 / 配置禁用 / 依賴缺失 / SDK 版本不滿足，逐項給原因），`explain_event(事件)` 回答"事件為什麼沒響應"（適配器未註冊 / 身份拉黑 / 模組會話屏蔽 / 命令未命中），`explain_trace(trace_id)` 回答"這條消息收到後為什麼沒回"——按 trace-id 從會話 transcript 聚合完整出入站時間線並給出結論（收到未回 / 已回 / transcript 未啟用）；配 `format_report()` 渲染人類可讀結論。`explain_trace` 依賴[會話轉錄](../advanced/transcript.md)，未啟用時明確返回該結論而不是空結果。

## 作用域過濾：為什麼我的模組沒收到訊息

事件到達後有兩道**靜默**過濾（都不回覆、不報錯）：

1. **身份維度**（`ErisPulse.scope.identity`）：事件進入分發入口時，按 使用者 > 群 > Bot > 適配器 判定收不收。
   被拒絕的**整個事件**直接丟棄，任何處理器（含命令分發器）都不會觸發。
2. **模組維度**（`ErisPulse.scope`）：事件到達某模組的處理器/命令時，按 會話 > Bot > 平台 判定
   該模組是否可用，**不通過就靜默跳過**。

```toml
# 例1：某群所有訊息不傳播
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：把 MyModule 屏蔽在某個 Bot
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

此時該群的訊息到達時，`MyModule` 的命令與事件處理器**都不會被調度**。這不是 bug，是過濾機制——排查「模組沒反應」時優先檢查作用域的身份與模組綁定。

- 過濾日誌只在 **TRACE** 級可見（`core.scope.identity_denied` / `core.scope.denied`），預設 INFO 看不到任何痕跡
- 框架級處理器（如命令分發器 `scope_exempt=True`）不受**模組維度**影響，但受**身份維度**影響（整個事件已丟棄）
- 命令執行前還有第三道：命令使用者 ACL（拒絕時回覆"權限不足"，見上節）
- 第四道是**事件覆寫**（見下節）

> [!NOTE]
> **作用域過濾與事件認領（claim）的關係**：兩道靜默過濾都發生在處理器
> **調度之前**——被過濾跳過的處理器沒有機會執行，自然也不參與
> `event.done()` / `mark_processed()` 的認領狀態。事件是否已被認領，
> 只由**實際執行**的處理器（命令命中認領、回覆命中認領、顯式呼叫）決定；
> 作用域拒絕本身既不認領也不阻斷（靜默跳過，訊息繼續走完剩餘分發鏈）。

> 作用域配置、匹配語法、運行時 API 見 [作用域（scope）](../advanced/scope.md)。

## 事件覆寫：不改模組代碼，覆寫任意事件類型的行為

> [!NOTE]  
> 本特性需要 ErisPulse **2.8.0+**。

事件處理器在註冊時聲明的參數（`pattern` / `regex` / `master` / `hidden` 等）只是**開發者預設**。  
統一覆寫系統讓使用者按**事件類型**覆寫任意模組的行為——OneBot12 標準類型  
（meta / message / notice / request）與 ErisPulse 擴展類型（command）各自擁有專屬的可覆寫參數：

| 事件類型 | 可覆寫參數 | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | 文本觸發條件 + 消息子類型白名單 |
| `notice` | `detail_types` / `pattern` / `regex` | 通知子類型白名單 + 文本條件 |
| `request` | `detail_types` / `pattern` / `regex` | 請求子類型白名單 + 文本條件 |
| `meta` | `detail_types` | 元事件子類型白名單（connect / heartbeat 等） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | 命令實現參數（使用者優先） |
| `acl`（command 專屬） | `allow` / `deny` | 命令使用者黑白名單（命令名與使用者標識支援統一匹配語法） |

```toml
# message：覆寫文本觸發條件（與代碼內條件 AND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "閒聊*"

# notice：只響應特定通知子類型
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：覆寫實現參數（使用者優先——可收緊或放開開發者預設）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：命令使用者黑白名單（命令名與使用者標識條目支援精確 / glob / re: 正則）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]

# ACL 兜底（false = 嚴格模式：無 ACL 即拒）
acl_default_allow = true
```

執行時 API（`from ErisPulse.Core.Event import overrides` 或 `sdk.Event.overrides`，  
**類型子命名空間**——每類型對稱的 `set` / `get` / `delete` 三件套）：

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="閒聊*")   # message 文本條件
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # 命令參數
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # 命令使用者黑名單

overrides.message.get("ChatModule")     # {"pattern": "閒聊*"}
overrides.message.delete("ChatModule")  # 恢復開發者預設
```

- 覆寫條件與處理器代碼內條件**同時生效**（AND 語義）；`command` 參數與開發者聲明**深合併**（覆寫優先）  
- `detail_types`：事件缺 `detail_type` 時放行（不誤殺未知事件）  
- `pattern` / `regex`：無文本的事件（connect / heartbeat 等）不受約束，直接放行  
- `command` 覆寫鍵 `master` 同步映射儲存鍵 `must_master`；禁用命令統一走 `acl` deny  
- **鍵名映射說明**：`overrides.command.set("My", "restart", master=True)` 的參數名  
  `master` 僅為配置別名，實際儲存鍵與 `get()` 返回值中的鍵名統一為 **`must_master`**  
  （`get()` 返回 `{"must_master": true}`）——執行時判斷讀取的是儲存鍵，請勿按  
  `master` 鍵名讀取  
- 配置改了立即生效（熱更新），格式校驗告警（未知參數 / 壞條目忽略）

## 鏈路控制：認領與阻斷

> [!NOTE]
> `event.done()` / `event.mark_processed()` 的 `claim=` / `stop=` 參數本特性需要 ErisPulse **2.7.1+**。

ErisPulse 將「認領」與「阻斷」兩個正交語義解耦，透過 `event.done()` 統一控制，便於在命令處理周圍疊加日誌、審計、權限等觀察層。

**兩個概念的準確定義：**

- **認領（claim）**：標記事件已被本處理器處理（寫入 `_processed`）。命令分發器看到已認領的事件會**跳過去重**——避免同一訊息被多個命令處理器重複處理。典型場景：命令匹配成功後認領，阻止命令分發器再介入。
- **阻斷（stop）**：阻止事件向**更低優先級**處理器傳播（寫入 `_propagation_stopped`）。低優先級處理器（如 `on_message`）將不再看到該事件。典型場景：高優先級處理器已完整處理事件，不希望低優先級再執行。

| `event.done(...)` | 認領 | 阻斷 | 場景 |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | 命令 / 處理器處理完的標準做法 |
| `event.done(stop=False)` | ✔ | ✘ | 僅認領，讓低優先級仍會執行（日誌 / 統計） |
| `event.done(claim=False)` | ✘ | ✔ | 僅阻斷（如防火牆 / 限流），但不做命令去重 |

`event.done(claim=, stop=)` 是 `event.mark_processed(claim=, stop=)` 的別名，二者參數與行為完全等價。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 認領 + 阻斷（命令處理完的標準做法）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 僅認領：低優先級仍會執行（日誌 / 統計）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # 僅阻斷：低優先級不執行，但不做去重
```

### 命令與回覆的 block 配置

**命令命中即認領**：訊息一旦匹配到已註冊命令名（含子命令/別名），無論後續作用域或權限判定結果如何，都會被認領並預設阻斷傳播——被權限拒絕的命令再也不會漏給低優先級訊息處理器（消除"命令被拒後 on_message 又響應一次"的雙重響應）。

可透過配置放行阻斷，讓低優先級觀察者（日誌 / 審計 / 權限）也能看到這些訊息：

```toml
[ErisPulse.event.command]
block = false   # 命令訊息繼續流向低優先級處理器（認領不受影響，不會重複消費）

[ErisPulse.event.wait_reply]
block = false   # 被 wait_reply 消費的回覆繼續流向低優先級處理器
```

> 注意：`block` 只控制**阻斷**（stop），不影響**認領**（claim）——命中的命令永遠不會被訊息處理器重複消費；未命中任何命令的訊息照常流向訊息處理器。

## 通知事件處理

### 好友添加

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "新朋友"
    await event.reply(f"歡迎添加我為好友，{nickname}！")
```

### 群成員增加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"歡迎新成員 {user_id} 加入群 {group_id}")
```

### 群成員減少

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"成員 {user_id} 離開了群 {group_id}")
```

## 請求事件處理

### 好友請求

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"收到好友請求: {user_id}, 附言: {comment}")
    
    # 可以透過適配器 API 處理請求
    # 具體實作請參考各適配器文件
```

### 群邀請請求

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"收到群 {group_id} 的邀請，來自 {user_id}")
```

## 元事件處理

### 連接事件

```python
from ErisPulse.Core.Event import meta

@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"{platform} 平台已連接")

@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.warning(f"{platform} 平台已斷開連接")
```

### 心跳事件

```python
@meta.on_heartbeat()
async def heartbeat_handler(event):
    platform = event.get_platform()
    sdk.logger.debug(f"{platform} 心跳檢測")
```

### Bot 狀態查詢

當適配器發送 meta 事件後，框架自動追蹤 Bot 狀態，你可以隨時查詢：

```python
from ErisPulse import sdk

# 檢查某個 Bot 是否在線
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Bot 在線")

# 列出當前所有在線 Bot
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# 獲取完整狀態摘要
summary = sdk.adapter.get_status_summary()
```

## 互動式處理

### 使用 reply 方法發送回覆

`event.reply()` 方法支援多種修飾參數，方便發送帶有 @、回覆等功能的訊息：

```python
# 簡單回覆
await event.reply("你好")

# 發送不同類型的訊息
await event.reply("http://example.com/image.jpg", method="Image")  # 圖片
await event.reply("http://example.com/voice.mp3", method="Voice")  # 語音

# @單個使用者
await event.reply("你好", at_users=["user123"])

# @多個使用者
await event.reply("大家好", at_users=["user1", "user2", "user3"])

# 回覆訊息
await event.reply("回覆內容", reply_to="msg_id")

# @全體成員
await event.reply("公告", at_all=True)

# 組合使用：@使用者 + 回覆訊息
await event.reply("內容", at_users=["user1"], reply_to="msg_id")
```

### 等待使用者回覆

```python
@command("ask", help="詢問使用者")
async def ask_handler(event):
    await event.reply("請輸入你的名字:")
    
    # 等待使用者回覆，超時時間 30 秒
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"你好，{name}！")
    else:
        await event.reply("等待超時，請重新輸入。")
```

> [!TIP]
> **等待期間命令仍然可用**（2.8.3+）：以命令前綴開頭且命中已註冊命令的
> 訊息（如 `/cancel`）會**執行命令**而非作為回覆內容，等待繼續掛起——
> 使用者可以隨時取消/切換，命令執行完仍可繼續回覆。需要"等待吞掉一切文字"
> 的旧行為時：配置 `ErisPulse.event.wait_reply.cmdpass = true`，或單次
> `wait_reply(cmdpass=True)`。

### 帶驗證的等待回覆

```python
@command("age", help="詢問年齡")
async def age_handler(event):
    def validate_age(event_data):
        """驗證年齡是否有效"""
        try:
            age = int(event_data.get_text())
            return 0 <= age <= 150
        except ValueError:
            return False
    
    await event.reply("請輸入你的年齡 (0-150):")
    
    reply = await event.wait_reply(
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"你的年齡是 {age} 歲")
    else:
        await event.reply("輸入無效或超時")
```

### 帶回調的等待回覆

```python
@command("confirm", help="確認操作")
async def confirm_handler(event):
    async def handle_confirmation(reply_event):
        text = reply_event.get_text().lower()
        
        if text in ["是", "yes", "y"]:
            await event.reply("操作已確認！")
        else:
            await event.reply("操作已取消。")
    
    await event.reply("確認執行此操作嗎？(是/否)")
    
    await event.wait_reply(
        timeout=30,
        callback=handle_confirmation
    )
```

### 確認對話 (confirm)

等待使用者確認或否定，自動識別內建中英文確認詞：

```python
@command("confirm", help="確認操作")
async def confirm_handler(event):
    if await event.confirm("確定要執行此操作嗎？"):
        await event.reply("已確認，執行中...")
    else:
        await event.reply("已取消")

# 自定義確認詞
if await event.confirm("繼續嗎？", yes_words={"go", "繼續"}, no_words={"stop", "停止"}):
    pass
```

### 選擇菜單 (choose)

使用者可回覆選項編號或選項文本：

```python
@command("choose", help="選擇")
async def choose_handler(event):
    choice = await event.choose(
        "請選擇顏色：",
        ["紅色", "綠色", "藍色"]
    )
    
    if choice is not None:
        colors = ["紅色", "綠色", "藍色"]
        await event.reply(f"你選擇了：{colors[choice]}")
    else:
        await event.reply("超時未選擇")
```

**合併模式**：`merge_prompt=True` 時將選項拼入提示訊息，用使用者指定的 `method` 一條訊息發送：

```python
# 用 Markdown 發送合併後的提示 + 選項
choice = await event.choose(
    "## 請選擇顏色\n{options}\n請回覆編號",
    ["紅色", "綠色", "藍色"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` 占位符控制選項插入位置；不寫則追加到 prompt 末尾。
> 可透過 `placeholder` 參數自定義占位符（如 `placeholder="[choices]"`）。
> `options_format="auto"`（預設）根據 method 自動選擇樣式：Markdown→無序列表，Html→有序列表，其他→純文本列表。
> 文本類方法（Text/Markdown/Html 等）預設合併選項到末尾；非文本方法（Image 等）預設拆分為兩條訊息。

### 收集表單 (collect)

多步驟收集使用者輸入：

```python
@command("register", help="註冊")
async def register_handler(event):
    data = await event.collect([
        {"key": "name", "prompt": "請輸入姓名："},
        {"key": "age", "prompt": "請輸入年齡：", 
         "validator": lambda e: e.get_text().isdigit()},
        {"key": "email", "prompt": "請輸入電子信箱："}
    ])
    
    if data:
        await event.reply(f"註冊成功！\n姓名：{data['name']}\n年齡：{data['age']}\n電子信箱：{data['email']}")
    else:
        await event.reply("註冊超時或輸入無效")
```

### 等待任意事件 (wait_for)

等待滿足條件的任意事件，不限於同一使用者：

```python
@command("wait_member", help="等待新成員")
async def wait_member_handler(event):
    await event.reply("等待群成員加入...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"歡迎新成員：{evt.get_user_id()}")
    else:
        await event.reply("等待超時")
```

### 多輪對話 (conversation)

建立可互動的多輪對話上下文：

```python
@command("survey", help="問卷調查")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("歡迎參與問卷調查！")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("對話超時，再見！")
            break
        
        text = reply.get_text()
        
        if text == "退出":
            await conv.say("再見！")
            break
        
        await conv.say(f"你說了：{text}，繼續輸入或回覆'退出'結束")
```

### 內建確認詞

ErisPulse 內建了中英文確認詞集合：

- **確認詞** (`CONFIRM_YES_WORDS`): 是、yes、y、確認、確定、好、好的、ok、true、對、嗯、行、同意、沒問題...
- **否定詞** (`CONFIRM_NO_WORDS`): 否、no、n、取消、不、不要、不行、cancel、false、錯、拒絕、不可以...

## 事件資料存取

### Event 物件常用方法

```python
@command("info")
async def info_handler(event):
    # 基礎資訊
    event_id = event.get_id()
    event_time = event.get_time()
    event_type = event.get_type()
    detail_type = event.get_detail_type()
    
    # 發送者資訊
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    
    # 訊息內容
    message_segments = event.get_message()
    alt_message = event.get_alt_message()
    text = event.get_text()
    
    # 群組資訊
    group_id = event.get_group_id()
    
    # 機器人資訊
    self_id = event.get_self_user_id()
    self_platform = event.get_self_platform()
    
    # 原始資料
    raw_data = event.get_raw()
    raw_type = event.get_raw_type()
    
    # 平台資訊
    platform = event.get_platform()
    
    # 訊息類型判斷
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    
    # 命令資訊
    if event.is_command():
        cmd_name = event.get_command_name()
        cmd_args = event.get_command_args()
        cmd_raw = event.get_command_raw()
```

### 平台擴展方法

除了內建方法外，各平台適配器還會註冊平台專有方法，方便你存取平台特有的資料。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # 根據平台呼叫專有方法
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram 專有方法
    elif platform == "email":
        subject = event.get_subject()           # 郵件專有方法
```

如果不確定平台是否註冊了某個方法，可以查詢某個平台註冊了哪些方法：

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> 各平台註冊的專有方法請參閱對應的 [平台文件](../platform-guide/)。

## 事件附件直取

使用者發送的圖片 / 语音 / 视频 / 文件，不需要自己遍歷消息段、區分 file_id 與 URL、再橋接下載。事件物件提供三件套：

| 接口 | 返回 | 解析與 I/O |
|------|------|------------|
| `event.files` | 原始媒體段引用列表 | 零解析、零 I/O |
| `await event.get_files(type="data")` | 全部附件項列表 | 首次解析並落盤為 `ep:` 資源，之後複用事件實例快取 |
| `await event.get_file(type="data")` | 首個附件項；無媒體段返回 `None` | 與 `get_files` 共享快取 |

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def handle_file(event: Event):
    for seg in event.files:              # 原始媒體段引用，零解析零 I/O
        sdk.logger.debug(seg["type"])

    files = await event.get_files()      # 全部附件（字節內容）
    for f in files:
        if "error" in f:                 # 單段解析失敗不會影響其餘附件
            sdk.logger.warning(f"附件解析失敗: {f['error']}")
            continue
        sdk.logger.info(f"{f['segment_type']} {f['name']}: {f['size']} 字節")

    first = await event.get_file()               # 首個附件（無附件時 None）
    paths = await event.get_files(type="path")   # 全部附件落盤為本地路徑
    urls = await event.get_files(type="url")     # 全部附件的平台源 URL
```

框架收集 message 頂層的 `image` / `audio` / `video` / `file` 媒體段，逐段按來源解析並存入框架文件後端（內容尋址，`sdk.file`）：

| 段來源 | 解析方式 |
|--------|---------|
| `data.file_id` 為 `ep:` 前綴 | 框架文件後端（`sdk.file`）解析，跨適配器可用 |
| `data.file_id` 為平台 id | 本事件適配器 `adapter.Api.get_file`；失敗時回退段內自帶的 http(s) 源 URL（`data.url` / `data.file`），仍失敗（如無段內 URL）該項標 `error` |
| `data.file` 為 bytes | 直接儲存 |
| `data.file` 為本地路徑 | 讀取後儲存 |
| `data.file` 為 URL | 經框架 HTTP 客戶端下載後儲存 |

每個附件項恆含 `segment_type` / `name` / `file_id`（恆為 `ep:` 規範 id）/ `source_file_id`（平台原始 id，無則空字串）/ `sha256` / `size`，並按 `type` 附載荷之一：

| type | 附加载荷 | 說明 |
|------|---------|------|
| `data`（預設） | `data`（bytes） | 附件字節內容 |
| `path` | `path` | 框架文件後端的本地路徑 |
| `url` | `url` | 平台源 URL；該段無平台源 URL 時以 `error` 留痕 |
| `ref` | 無 | 僅 id / 元數據 / `size` / `sha256`，不攜帶載荷 |

解析失敗的項以 `error`（str）留痕，**不會炸掉整批**；事件無媒體段時 `get_files()` 返回空列表、`get_file()` 返回 `None`。同一事件實例的解析結果快取複用，重複呼叫不重複下載。

`inbound_pin = true` 時為「到達預取」：事件構造時若存在運行中事件迴圈，即後台解析全部媒體段並存入框架文件後端；`get_files` / `get_file` 优先等待該預取任務（共享結果，不重複下載），預取失敗的段在首次消費時按需重試一次。預設關閉，關閉時在消費時按需解析。

```toml
[ErisPulse.file]
inbound_pin = true   # 入站媒體到達預取：事件構造時後台解析並落盤，簽發 ep: file_id
```

> 文件後端的配額 / TTL / 目錄配置見 [配置指南](../user-guide/configuration.md)。

## 事件處理最佳實踐

### 1. 錯誤處理

```python
@command("process")
async def process_handler(event):
    try:
        # 業務邏輯
        result = await do_some_work()
        await event.reply(f"結果: {result}")
    except ValueError as e:
        # 預期的業務錯誤
        await event.reply(f"參數錯誤: {e}")
    except Exception as e:
        # 未預期的錯誤
        sdk.logger.error(f"處理失敗: {e}")
        await event.reply("處理失敗，請稍後重試")
```

### 2. 日誌記錄

```python
@message.on_message()
async def message_handler(event):
    user_id = event.get_user_id()
    text = event.get_text()
    
    sdk.logger.info(f"處理訊息: {user_id} - {text}")
    
    # 使用模組自己的日誌
    from ErisPulse import sdk
    logger = sdk.logger.get_child("MyHandler")
    logger.debug(f"詳細調試資訊")
```

### 3. 條件處理

```python
@message.on_message(priority=0)
async def conditional_handler(event):
    """條件處理 - 在處理器內部判斷"""
    # 只處理特定使用者的訊息
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # 只處理包含特定關鍵字的訊息
    if "關鍵字" not in event.get_text():
        return
    
    await event.reply("條件滿足，處理訊息")
```



### 常见任务示例

# 常見任務範例

> [!TIP]
> **什麼時候需要閱讀這篇**：當你想為機器人新增某個具體功能時，可以按節查閱——持久化、定時任務、訊息過濾、權限控制、批量發送，每一節都是可以直接複製的完整範例。若想系統學習事件處理的寫法，請先閱讀 [事件處理入門](event-handling.md)；若不需要則可跳過。

## 內容列表

1. 數據持久化
2. 定時任務
3. 訊息過濾
4. 多平台適配
5. 訊息發送進階（重試/超時/批量）
6. 權限控制
7. 訊息統計
8. 搜尋功能
9. 圖片處理

## 數據持久化

### 簡單計數器

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("count", help="查看命令調用次數")
async def count_handler(event):
    # 獲取計數
    count = await sdk.storage.aget("command_count", 0)
    
    # 增加計數
    count += 1
    await sdk.storage.aset("command_count", count)
    
    await event.reply(f"這是第 {count} 次調用此命令")
```

### 使用者數據存儲

```python
@command("profile", help="查看個人資料")
async def profile_handler(event):
    user_id = event.get_user_id()
    
    # 獲取使用者數據
    user_data = await sdk.storage.aget(f"user:{user_id}", {
        "nickname": "",
        "join_date": None,
        "message_count": 0
    })
    
    profile_text = f"""
暱稱: {user_data['nickname']}
加入時間: {user_data['join_date']}
訊息數: {user_data['message_count']}
    """
    
    await event.reply(profile_text.strip())

@command("setnick", help="設定暱稱")
async def setnick_handler(event):
    user_id = event.get_user_id()
    args = event.get_command_args()
    
    if not args:
        await event.reply("請輸入暱稱")
        return
    
    # 更新使用者數據
    user_data = await sdk.storage.aget(f"user:{user_id}", {})
    user_data["nickname"] = " ".join(args)
    await sdk.storage.aset(f"user:{user_id}", user_data)
    
    await event.reply(f"暱稱已設定為: {' '.join(args)}")
```

## 定時任務

### 簡單定時器

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command
import asyncio

class TimerModule:
    def __init__(self):
        self.sdk = sdk
        self._tasks = []
    
    async def on_load(self, event):
        """模組載入時啟動定時任務"""
        self._start_timers()
        
        @command("timer", help="定時器管理")
        async def timer_handler(event):
            await event.reply("定時器正在執行中...")
    
    def _start_timers(self):
        """啟動定時任務"""
        # 每 60 秒執行一次
        task = asyncio.create_task(self._every_minute())
        self._tasks.append(task)
        
        # 每天凌晨執行
        task = asyncio.create_task(self._daily_task())
        self._tasks.append(task)
    
    async def _every_minute(self):
        """每分鐘執行的任務"""
        self.sdk.logger.info("每分鐘任務執行")
        # 你的邏輯...
    
    async def _daily_task(self):
        """每天凌晨執行的任務（注意：基於 UTC 時間計算，如需本地時間請自行調整）"""
        import time
        
        while True:
            # 計算到凌晨的時間
            now = time.time()
            midnight = now + (86400 - now % 86400)
            
            await asyncio.sleep(midnight - now)
            
            # 執行任務
            self.sdk.logger.info("每日任務執行")
            # 你的邏輯...
```

### 使用生命週期事件

```python
@sdk.lifecycle.on("core.init.complete")
async def init_complete_handler(event_data):
    """SDK 初始化完成後啟動定時任務"""
    import asyncio
    
    async def daily_reminder():
        """每日提醒"""
        await asyncio.sleep(86400)  # 24小時
        sdk.logger.info("執行每日任務")
    
    # 啟動背景任務
    asyncio.create_task(daily_reminder())
```

## 訊息過濾

### 關鍵詞過濾

```python
from ErisPulse.Core.Event import message

blocked_words = ["垃圾", "廣告", "釣魚"]

@message.on_message()
async def filter_handler(event):
    text = event.get_text()
    
    # 檢查是否包含敏感詞
    for word in blocked_words:
        if word in text:
            sdk.logger.warning(f"攔截敏感訊息: {word}")
            return  # 不處理此訊息
    
    # 正常處理訊息
    await event.reply(f"收到: {text}")
```

### 黑名單過濾

```python
# 從配置或儲存加載黑名單
blacklist = await sdk.storage.aget("user_blacklist", [])

@message.on_message()
async def blacklist_handler(event):
    user_id = event.get_user_id()
    
    if user_id in blacklist:
        sdk.logger.info(f"黑名單使用者: {user_id}")
        return  # 不處理
    
    # 正常處理
    await event.reply(f"你好，{user_id}")
```

## 多平台適配

### 平台特定回應

```python
@command("help", help="顯示幫助")
async def help_handler(event):
    platform = event.get_platform()
    
    if platform == "yunhu":
        await event.reply("雲湖平台幫助...")
    elif platform == "telegram":
        await event.reply("Telegram platform help...")
    elif platform == "onebot11":
        await event.reply("OneBot11 help...")
    else:
        await event.reply("通用幫助資訊")
```

### 平台特性檢測

```python
@command("rich", help="發送富文本訊息")
async def rich_handler(event):
    platform = event.get_platform()
    
    if platform == "yunhu":
        # 雲湖支援 HTML
        yunhu = sdk.adapter.get("yunhu")
        await yunhu.Send.To("user", event.get_user_id()).Html(
            "<b>粗體文字</b><i>斜體文字</i>"
        )
    elif platform == "telegram":
        # Telegram 支援 Markdown
        telegram = sdk.adapter.get("telegram")
        await telegram.Send.To("user", event.get_user_id()).Markdown(
            "**粗體文字** *斜體文字*"
        )
    else:
        # 其他平台使用純文字
        await event.reply("粗體文字 斜體文字")
```

## 訊息發送進階（重試/超時/批量）

除了簡單的 `event.reply()`，你還可以透過適配器的 Send DSL 實現更複雜的發送場景：失敗自動重試、超時取消、成功後執行邏輯、批量發送多條訊息。

> 下面的範例使用 `event.get_detail_type()` 和 `event.get_target_id()` 從事件中獲取目標類型和 ID（群聊自動取 group_id，私聊自動取 user_id），避免硬編碼。

### 發送成功後執行邏輯

```python
@command("pay", help="模擬支付")
async def pay_handler(event):
    yunhu = sdk.adapter.get(event.get_platform())
    user_id = event.get_user_id()
    # 發送成功後才扣積分
    send_result = await (yunhu.Send.To(event.get_detail_type(), event.get_target_id())
                         .Text("支付成功，已扣除 10 積分"))
    if send_result:
        await sdk.storage.aset(f"points:{user_id}", -10)
```

### 失敗重試 + 超時取消

```python
@command("notice", help="發送重要通知")
async def notice_handler(event):
    adapter_inst = sdk.adapter.get(event.get_platform())
    # 最多重試 3 次，每次超時 10 秒
    task = (adapter_inst.Send.To(event.get_detail_type(), event.get_target_id())
            .Retry(3)
            .Timeout(10)
            .OnError(lambda ctx: sdk.logger.error(f"通知發送失敗: {ctx.error}"))
            .Text("這是一條重要通知"))
    # 不等待，背景發送
```

### 批量發送多條訊息

一條鏈路發多條訊息，統一執行：

```python
@command("announce", help="發送公告")
async def announce_handler(event):
    adapter_inst = sdk.adapter.get(event.get_platform())
    # 建構多條訊息，統一發送（預設並行）
    results = await (adapter_inst.Send.To(event.get_detail_type(), event.get_target_id())
                    .Build()
                    .Text("📋 今日公告")
                    .Image("https://example.com/banner.jpg")
                    .Text("詳細內容見上方圖片")
                    .Retry(2)            # 失敗的項目各自重試
                    .send_all())
    sdk.logger.info(f"批量發送完成，共 {len(results)} 條")
```

> 更完整的規則與批量說明請參考 [平台特性指南](../platform-guide/README.md#發送規則裝飾器)。

## 權限控制

### 管理員檢查

```python
# 配置主人列表
MASTERS = ["user123", "user456"]

def is_master(user_id):
    """檢查是否為框架主人"""
    return user_id in MASTERS

@command("master", help="框架主人命令")
async def master_handler(event):
    user_id = event.get_user_id()
    
    if not is_master(user_id):
        await event.reply("權限不足，此命令僅框架主人可用")
        return
    
    await event.reply("框架主人命令執行成功")

@command("addmaster", help="新增框架主人")
async def addmaster_handler(event):
    if not is_master(event.get_user_id()):
        return
    
    args = event.get("text", "").split()
    if len(args) < 2:
        await event.reply("用法: /addmaster <使用者ID>")
        return
    
    new_master = args[0]
    MASTERS.append(new_master)
    await event.reply(f"已新增框架主人: {new_master}")
```

### 群組權限

```python
@command("groupinfo", help="查看群組資訊")
async def groupinfo_handler(event):
    if not event.is_group_message():
        await event.reply("此命令僅限群聊使用")
        return
    
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"群組 ID: {group_id}, 你的 ID: {user_id}")
```

## 訊息統計

### 訊息計數

> **注意**：以下範例使用 `sdk.storage.get/set` 進行簡單計數。在高併發場景下，建議使用 `sdk.storage.transaction()` 保證原子性。

```python
@message.on_message()
async def count_handler(event):
    # 獲取統計
    stats = await sdk.storage.aget("message_stats", {
        "total": 0,
        "by_user": {},
        "by_day": {}
    })
    
    # 更新統計
    stats["total"] += 1
    
    user_id = event.get_user_id()
    stats["by_user"][user_id] = stats["by_user"].get(user_id, 0) + 1
    
    # 保存
    await sdk.storage.aset("message_stats", stats)

@command("stats", help="查看訊息統計")
async def stats_handler(event):
    stats = await sdk.storage.aget("message_stats", {
        "total": 0,
        "by_user": {},
        "by_day": {}
    })
    
    top_users = sorted(
        stats["by_user"].items(),
        key=lambda x: x[1],
        reverse=True
    )[:5]
    
    top_text = "\n".join(
        f"{uid}: {count} 條訊息" for uid, count in top_users
    )
    
    await event.reply(f"總訊息數: {stats['total']}\n\n活躍使用者:\n{top_text}")
```

## 搜尋功能

### 簡單搜尋

> **注意**：以下範例使用記憶體列表儲存訊息歷史，**程式重啟後資料會遺失**。生產環境建議使用 `sdk.storage` 或 SQLite 表進行持久化儲存。

```python
from ErisPulse.Core.Event import command, message

# 儲存訊息歷史
message_history = []

@message.on_message()
async def store_handler(event):
    """儲存訊息用於搜尋"""
    user_id = event.get_user_id()
    text = event.get_text()
    
    message_history.append({
        "user_id": user_id,
        "text": text,
        "time": event.get_time()
    })
    
    # 限制歷史記錄數量
    if len(message_history) > 1000:
        message_history.pop(0)

@command("search", help="搜尋訊息")
async def search_handler(event):
    args = event.get_command_args()
    
    if not args:
        await event.reply("請輸入搜尋關鍵字")
        return
    
    keyword = " ".join(args)
    results = []
    
    # 搜尋歷史記錄
    for msg in message_history:
        if keyword in msg["text"]:
            results.append(msg)
    
    if not results:
        await event.reply("未找到匹配的訊息")
        return
    
    # 顯示結果
    result_text = f"找到 {len(results)} 條匹配訊息:\n\n"
    for i, msg in enumerate(results[:10], 1):  # 最多顯示 10 條
        result_text += f"{i}. {msg['text']}\n"
    
    await event.reply(result_text)
```

## 圖片處理

### 圖片下載和儲存

```python
from ErisPulse.Core import client

@message.on_message()
async def image_handler(event):
    """處理圖片訊息"""
    message_segments = event.get_message()
    
    for segment in message_segments:
        if segment.get("type") == "image":
            file_url = segment.get("data", {}).get("file")
            
            if file_url:
                # 推薦使用 SDK 內建客戶端下載圖片
                resp = await client.get(file_url)
                if resp.status == 200:
                    image_data = await resp.read()
                    
                    # 儲存到檔案
                    filename = f"images/{event.get_time()}.jpg"
                    with open(filename, "wb") as f:
                        f.write(image_data)
                    
                    sdk.logger.info(f"圖片已儲存: {filename}")
                    await event.reply("圖片已儲存")
```

### 圖片識別範例

> **注意**：以下範例使用占位 API 位址，實際使用時請替換為你自己的圖片識別服務。

```python
from ErisPulse.Core import client

@command("identify", help="識別圖片")
async def identify_handler(event):
    """識別訊息中的圖片"""
    message_segments = event.get_message()
    
    for segment in message_segments:
        if segment.get("type") == "image":
            file_url = segment.get("data", {}).get("file")
            
            # 呼叫圖片識別 API
            result = await _identify_image(file_url)
            
            await event.reply(f"識別結果: {result}")
            return
    
    await event.reply("未找到圖片")

async def _identify_image(url):
    """呼叫圖片識別 API（範例）- 使用 SDK 內建客戶端"""
    resp = await client.post(
        "https://api.example.com/identify",
        json={"url": url}
    )
    data = await resp.json()
    return data.get("description", "識別失敗")
```



### IDE 补全

# 類型存根生成（IDE 補全）

> [!TIP]
> **何時需要閱讀本文**：當 IDE 補全無法顯示適配器的平台特定方法（如雲湖的 `Board`）或模組的自訂方法時，只需執行一條 `epsdk types` 命令生成類型存根即可解決；若不需要則可跳過。

ErisPulse 透過 entry-points 動態發現模組/適配器，入口點無法在靜態層面得知使用者類別的具體類型。  
`epsdk types` 命令透過掃描已安裝的模組/適配器，生成一個類型存根檔案，讓使用者可以將這些類型作為變數標註，進而獲得 IDE 補全功能。

## 核心設計原則

存根檔案**只導出類型**，不提供任何執行時實例：

- 所有匯入都在 ``TYPE_CHECKING`` 下，**零執行時開銷、零行為改變**
- 類型名採用 entry-point 名的 PascalCase 形式（如 ``yunhu`` → ``Yunhu``），與傳入 ``sdk.adapter.get()`` / ``sdk.module.get()`` 的名稱對應
- 使用者在程式碼中照常用 ``sdk.module.get(...)`` / ``sdk.adapter.get(...)`` 取得實例，只是用匯入的類型做**變數標註**

## 基本用法

在專案根目錄執行：

```bash
epsdk types
```

會在當前目錄產生 `_ep_types.py`，包含所有已安裝模組/適配器的類型。

## 在程式碼中使用

```python
from _ep_types import MyModule, Yunhu
from ErisPulse import sdk

# 使用導入的類型作為變數標註，即可讓 IDE 自動補全該類的方法
my_mod: MyModule = sdk.module.get("MyModule")
my_mod.hello()                  # ← IDE 自動補全 hello

my_adapter: Yunhu = sdk.adapter.get("yunhu")
await my_adapter.Send.To("group", "123").Board(...)   # ← 自動補全平台特有方法
```

## 工作原理

1. 掃描 `erispulse.adapter` / `erispulse.module` entry-points  
2. 透過子進程在目標 Python 環境中內省，收集每個適配器/模組的實際類資訊（包含模組路徑與限定名）  
3. 產生 `.py` 檔，其中：  
   - 所有 ``from xxx import Yyy as Zzz`` 都在 ``TYPE_CHECKING`` 下  
   - ``Zzz`` 是 entry-point 名的 PascalCase 形式  
4. IDE 讀取 ``TYPE_CHECKING`` 部分提供補全；執行時不執行任何程式碼  

產生的存根範例：

```python
# _ep_types.py（自動產生）
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # 適配器
    from MyAdapter.Core import MyAdapter as MyAdapter
    from YunhuAdapter.Core import YunhuAdapter as Yunhu

    # 模組
    from MyModule.Core import Main as MyModule

    __all__ = ['MyAdapter', 'Yunhu', 'MyModule']
```

## 命令選項

| 選項 | 說明 |
|------|------|
| `-o, --output PATH` | 指定輸出檔案路徑（預設 `./_ep_types.py`） |
| `--force` | 覆蓋已存在的存根檔案 |
| `--adapters-only` | 僅掃描適配器 |
| `--modules-only` | 僅掃描模組 |

## 何時重新產生

- 安裝/解除安裝新的模組或適配器後
- 模組/適配器更新了公開 API 後
- IDE 自動完成失效或類型過期時

## 與 SendDSL 標準方法的關係

`SendDSL` 基類已內建標準發送方法（Text/Image/Voice/Video/File），無論以何種方式取得的 SendDSL 實例都能補全這些方法。  
`types` 命令主要用於補全**平台特有方法**（如雲湖的 `Board`、沙盒的 `Dice`）以及**模組特有方法**。



====
用户指南
====


### 安装和配置

# 安裝參考

> [!TIP]
> **什麼時候需要閱讀這篇**：需要挑選一種安裝方式（pip / uv / Docker / ErisPulse-App 客戶端），或是安裝失敗需要排查時閱讀。只想最快跑起來，[5 分鐘快速入門](../quick-start.md) 已涵蓋最簡流程，不需要則跳過。

## 系統需求

- Python 3.11 – 3.15（3.15t 自由執行緒 / 無 GIL 建構為實驗性支援，框架以實驗性 CI 冒煙持續監測，不作正式承諾）
- pip 或 uv（推薦）
- 足夠的磁碟空間（至少 100MB）

## 安裝方式

### 方式一：使用 pip 安裝

```bash
# 安裝 ErisPulse
pip install ErisPulse

# 升級到最新版本
pip install ErisPulse --upgrade
```

### 方式二：使用 uv 安裝（推薦）

uv 是一個更快的 Python 工具鏈，推薦用於開發環境。

#### 安裝 uv

```bash
# 使用 pip 安裝 uv
pip install uv

# 驗證安裝
uv --version
```

#### 建立虛擬環境

```bash
# 建立專案目錄
mkdir my_bot && cd my_bot

# 安裝 Python 3.12
uv python install 3.12

# 建立虛擬環境
uv venv
```

#### 激活虛擬環境

```bash
# Windows
.venv\Scripts\activate

# Linux/Mac
source .venv/bin/activate
```

#### 安裝 ErisPulse

```bash
# 安裝 ErisPulse
uv pip install ErisPulse --upgrade
```

### 方式三：使用 uv tool 安裝（全域 CLI，推薦）

只想把 `epsdk` 當全域命令列工具使用時，`uv tool install` 是最乾淨的方式——
epsdk 運行在獨立的工具環境中，不污染任何專案環境：

```bash
# 安裝（epsdk 立即可用，無需激活任何虛擬環境）
uv tool install ErisPulse

# 升級（或直接使用 epsdk self-update，會自動走此通道）
uv tool upgrade ErisPulse
```

> [!NOTE]
> 工具環境裡的 epsdk 在專案目錄內執行時會自動感知專案 `.venv`：
> `epsdk install` 將組件安裝進專案環境、`epsdk run` 使用專案環境執行機器人，
> 框架本體仍由工具環境提供，兩邊互不干擾。
>
> 一鍵安裝腳本（`get.erisdev.com/install`，bash 與 PowerShell 共用同一地址）的選單中
> 同樣提供「全域 CLI 安裝（uv tool）」方式，會自動安裝 uv 並引導完成。

## 專案初始化與模組安裝

安裝完成後，專案初始化、模組安裝、執行的完整流程見 [5 分鐘快速入門](../quick-start.md)。

### 方式四：使用 ErisPulse-App 客戶端（免終端）

不想裝 Python 環境？[ErisPulse-App](../ecosystem/app.md) 是官方全平台客戶端
（Android / Windows / Linux / macOS），**手機直接執行**，桌面版支援最小化到
系統托盤後台常駐；內建 Python 運行時與 ErisPulse SDK，無需終端與手動配置：

- 從 [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) 按平台選擇下載
  （Android `online`/`offline` APK、Windows `setup.exe`/`zip`、Linux `tar.gz`、macOS `zip`）
- 在 App 內建立並啟動實例，透過原生介面管理適配器與模組、瀏覽模組商店

> 完整說明見 [ErisPulse-App 安裝與使用](../ecosystem/app.md)。

## 驗證安裝

### 檢查安裝

```bash
# 檢查 ErisPulse 版本
epsdk --version
```

### 執行測試

```bash
# 執行專案
epsdk run main.py
```

如果看到類似的輸出說明安裝成功：

```
[INFO] 正在初始化 ErisPulse...
[INFO] 適配器已載入: Yunhu
[INFO] 模組已載入: MyModule
[INFO] ErisPulse 初始化完成
```

## 常見問題

### 安裝失敗

1. 檢查 Python 版本是否在支援範圍內（支援 3.11 – 3.15；3.15t 自由執行緒 / 無 GIL 建構為實驗性支援，不作正式承諾）
2. 嘗試使用 `uv pip install ErisPulse` 替代 `pip install`
3. 如果提示權限錯誤，嘗試 `pip install --user ErisPulse` 或使用虛擬環境
4. 如果在企業代理環境下遇到 SSL 證書錯誤，嘗試 `pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org ErisPulse`
5. 確保網路連線正常，pip 源可存取

### 配置錯誤

1. 檢查 `config.toml` 語法是否正確（TOML 格式對縮排和引號敏感）
2. 確認所有必需的配置項目都已填寫
3. 查看終端日誌獲取詳細錯誤資訊
4. 使用 `epsdk init` 重新產生配置檔案

### 模組安裝失敗

1. 確認模組名稱拼寫正確（大小寫敏感）
2. 檢查網路連線
3. 使用 `epsdk list-remote` 查看可用模組列表
4. 確認模組與你目前 SDK 版本相容

### Windows PowerShell 執行策略

如果 PowerShell 提示「無法載入檔案...因為在此系統上禁止執行腳本」：

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### Debian/Ubuntu 虛擬環境建立失敗

如果安裝腳本提示「虛擬環境建立失敗」，且錯誤資訊包含 `ensurepip is not available`，是因為 Debian/Ubuntu 預設未安裝 `python3-venv`（系統 Python 的 `ensurepip` 被禁用）：

```bash
sudo apt install python3.13-venv   # 按實際 Python 版本安裝對應套件
# 或安裝通用元套件：
sudo apt install python3-venv
```

安裝後重新執行安裝腳本即可。新版安裝腳本在偵測到該問題時會主動詢問並嘗試自動安裝對應系統套件；也可以改用 uv（`uv venv` 不依賴 `ensurepip`）。



### CLI 命令参考

# CLI 命令參考

> [!TIP]
> **什麼時候需要看這篇**：忘記某個 `epsdk` 命令的參數、想把組件管理寫進腳本，或要控制 run / stop / restart 行為時查閱。日常只用 `init` / `install` / `run` 的話，記得一條就夠：`epsdk <命令> --help` 隨時可查參數說明，不需要通讀本文。

`epsdk` 是 ErisPulse 的命令列工具：初始化專案、安裝 / 升級模組與適配器、互動式配置組件、運行與停止機器人、診斷環境，都在這一條命令下。

> **提示**：`epsdk`（不帶命令）的主幫助按類別分組展示：**專案**（init / create / run）、**組件管理**（install / uninstall / upgrade / list / list-remote / types）、**配置與診斷**（config / doctor / i18n）、**其他**（self-update / version）。

---

## 包管理命令

| 命令 | 別名 | 參數 | 說明 |
|------|------|------|------|
| `install` | `i`, `add` | `[package]... [--upgrade/-U] [--pre] [-e PATH] [--user] [--no-deps] [-t DIR] [--index-url URL] [--extra-index-url URL] [--no-cache-dir] [-r FILE] [-c FILE] [--force-reinstall] [--ignore-installed] [--compile/--no-compile] [--prefix DIR] [--src DIR] [--config-settings SETTINGS] [--no-binary FORMAT] [--only-binary FORMAT] [--prefer-binary] [--build-isolation/--no-build-isolation] [--upgrade-strategy {eager,only-if-needed,to-satisfy-only}] [--break-system-packages] [--no-uv]` | 安裝模組/適配器 |
| `uninstall` | `rm`, `remove` | `<package>... [--no-uv]` | 卸載模組/適配器 |
| `upgrade` | `up` | `[package]... [--force/-f] [--pre] [--no-uv]` | 升級指定模組或全部 |
| `self-update` | `su`, `update` | `[version] [--pre] [--force/-f] [--no-uv]` | 更新 SDK 本身 |

## 診斷命令

| 命令 | 別名 | 參數 | 說明 |
|------|------|------|------|
| `doctor` | `diag` | `[--verbose] [--fix]` | 診斷環境並輸出健康報告；`--fix` 嘗試自動修復 |

### install

安裝 ErisPulse 模組或適配器包。若不指定包名則進入互動式安裝介面。

**別名：** `i`, `add`

> **uv 專案聯動**（2.11.1+）：在 uv 管理的專案內（存在 `uv.lock` 或 `[tool.uv]`），
> `install` / `upgrade` / `uninstall` 自動改走 `uv add` / `uv remove`——依賴同步寫入
> `pyproject.toml` 與 `uv.lock`，`uv sync` 不再清掉 epsdk 裝的組件；失敗自動回退
> uv pip / pip 通道。`--user` 等 uv 不支援的參數直接走 pip。目標環境解析順序：
> `ERISPULSE_PYTHON` → `UV_PROJECT_ENVIRONMENT` → 專案 `.venv` → `UV_PYTHON` →
> `VIRTUAL_ENV` → 當前解釋器（`epsdk doctor` 可查看完整決策鏈）。

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `[package]...` | | 要安裝的包名稱，可指定多個 |
| `--upgrade` | `-U` | 安裝時升級到最新版本 |
| `--pre` | | 允許安裝預發布版本 |
| `--editable` | `-e` | 以可編輯模式安裝（需指定路徑） |
| `--user` | | 安裝到使用者 site-packages 目錄 |
| `--no-deps` | | 不安裝依賴 |
| `--target` | `-t` | 安裝到指定目錄 |
| `--index-url` | | 指定 PyPI 鏡像來源地址 |
| `--extra-index-url` | | 額外 PyPI 鏡像來源地址（可多次指定） |
| `--no-cache-dir` | | 禁用快取 |
| `--requirement` | `-r` | 從 requirements 檔案安裝 |
| `--constraint` | `-c` | 從約束檔案安裝 |
| `--force-reinstall` | | 強制重新安裝 |
| `--ignore-installed` | | 忽略已安裝的包 |
| `--compile` | | 安裝後編譯 .pyc 檔 |
| `--no-compile` | | 安裝後不編譯 .pyc 檔 |
| `--prefix` | | 安裝到指定前綴目錄 |
| `--src` | | 可編輯安裝時使用的源碼目錄 |
| `--config-settings` | | 傳遞給建構後端的配置（可多次指定） |
| `--no-binary` | | 限制不使用二進制包（格式如 `:all:`） |
| `--only-binary` | | 限制僅使用二進制包（格式如 `:all:`） |
| `--prefer-binary` | | 优先選擇二進制包 |
| `--build-isolation` | | 啟用建構隔離 |
| `--no-build-isolation` | | 禁用建構隔離 |
| `--upgrade-strategy` | | 升級策略：`eager`、`only-if-needed`、`to-satisfy-only` |
| `--break-system-packages` | | 允許修改系統包管理器管理的 Python 包 |
| `--no-uv` | | 使用 pip 代替 uv |

**範例：**

```bash
# 安裝單個模組
epsdk install Weather

# 安裝多個模組
epsdk install Yunhu Weather

# 從鏡像來源安裝並升級
epsdk install Weather -U --index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 可編輯模式安裝（開發模式）
epsdk install -e ./my-adapter
```

### uninstall

卸載已安裝的 ErisPulse 模組或適配器包。若不指定包名則進入互動式卸載介面。

**別名：** `rm`, `remove`

**參數：**

| 參數 | 說明 |
|------|------|
| `<package>...` | 要卸載的包名稱，可指定多個 |
| `--no-uv` | 使用 pip 代替 uv |

**範例：**

```bash
# 卸載單個模組
epsdk uninstall Weather

# 卸載多個模組
epsdk uninstall Yunhu Weather
```

### upgrade

升級已安裝的 ErisPulse 組件。不指定包名則互動式升級全部。

**別名：** `up`

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `[package]...` | | 要升級的包名稱，可指定多個 |
| `--force` | `-f` | 強制升級，跳過確認 |
| `--pre` | | 允許升級到預發布版本 |
| `--no-uv` | | 使用 pip 代替 uv |

**範例：**

```bash
# 升級所有包
epsdk upgrade

# 升級指定包
epsdk upgrade Weather

# 強制升級（跳過確認）
epsdk upgrade -f
```

### self-update

更新 ErisPulse SDK 本身到最新版本。

**別名：** `su`, `update`

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `[version]` | | 指定要更新的目標版本號 |
| `--pre` | | 允許更新到預發布版本 |
| `--force` | `-f` | 強制更新，跳過確認 |
| `--no-uv` | | 使用 pip 代替 uv |

**範例：**

```bash
# 更新到最新穩定版
epsdk self-update

# 更新到指定版本
epsdk self-update 1.2.3

# 允許預發布版本
epsdk self-update --pre

# 強制更新
epsdk self-update -f
```

> [!NOTE]
> 通過 `uv tool install ErisPulse` 安裝時，本命令自動改走 `uv tool upgrade ErisPulse`（指定版本時為 `uv tool install ErisPulse==<版本> --force`），直接 pip 升級工具環境會被 uv 的清單還原抹掉。
> Windows 下更新在新控制台視窗中進行：當前 CLI 需先退出以解除工具環境檔案佔用，視窗提示完成後重新打開終端即可。

---

## 信息查詢命令

| 命令 | 別名 | 參數 | 說明 |
|------|------|------|------|
| `list` | `l`, `ls` | `[--type/-t {modules,adapters,all}] [--outdated/-o]` | 列出已安裝的組件 |
| `list-remote` | `lsr` | `[--type/-t {modules,adapters,all}] [--refresh/-r]` | 列出遠端可用的組件 |
| `version` | `ver` | | 顯示 SDK 與 Python 版本資訊（與 `-V` 等效） |

### list

列出已安裝的 ErisPulse 模組和適配器。

**別名：** `l`, `ls`

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `--type` | `-t` | 指定類型：`modules`、`adapters`、`all`（預設） |
| `--outdated` | `-o` | 僅顯示可升級的包 |

**範例：**

```bash
# 列出所有已安裝的組件
epsdk list

# 只列出模組
epsdk list -t modules

# 只列出適配器
epsdk list -t adapters

# 只顯示可升級的包
epsdk list -o
```

### list-remote

列出遠端倉庫中可用的 ErisPulse 模組和適配器。

**別名：** `lsr`

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `--type` | `-t` | 指定類型：`modules`、`adapters`、`all`（預設） |
| `--refresh` | `-r` | 強制刷新遠端包列表快取 |

**範例：**

```bash
# 列出所有遠端可用組件
epsdk list-remote

# 只列出遠端模組
epsdk list-remote -t modules

# 強制刷新快取後列出
epsdk list-remote -r
```

---

## 配置命令

| 命令 | 別名 | 參數 | 說明 |
|------|------|------|------|
| `config` | `cfg`, `conf` | `[name] [--list/-l] [--json]` | 互動式配置適配器/模組的宣告式配置項目 |

### config

互動式填寫適配器/模組的宣告式配置項目。向導由適配器/模組宣告的配置類（`ConfigClass` / `AccountConfigClass`）驅動，自生成表單並校驗，無需手寫 config.toml。

適配器額外支援多帳戶（bot 帳戶）管理：新增/編輯/刪除帳戶，以及啟用/停用開關。

**別名：** `cfg`, `conf`

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `[name]` | | 目標名稱（適配器平台名或模組名），留空進入互動選擇 |
| `--list` | `-l` | 僅列出所有目標的配置狀態，不進入向導 |
| `--json` | | 以 JSON 輸出全部目標及其配置狀態（供 CI / 腳本消費），不進入向導 |

**範例：**

```bash
# 查看所有適配器/模組的配置狀態
epsdk config --list

# 以 JSON 輸出配置狀態（CI / 腳本消費）
epsdk config --json

# 互動選擇目標進行配置
epsdk config

# 直接配置指定適配器
epsdk config yunhu

# 直接配置指定模組
epsdk config MyModule
```

**說明：**

- 配置狀態分為四檔：`已就緒`（校驗通過）、`待完善`（必填項缺失或校驗失敗）、`未配置`（從未生成）、`無配置`（目標未宣告配置類）
- 字段值帶來源標註：已有配置顯示 `（目前:值）`，未配置時顯示 schema 預設值 `（預設:值）`；直接回車即保留該值
- 密鑰類字段（宣告 `secret`）輸入時不回顯，回車保留已設定的值
- 互動選擇模式下，單個向導結束後會回到選擇菜單（狀態已刷新），可連續配置多個目標，留空退出
- 全局表單校驗失敗且放棄重新填寫時，本次向導中止且不寫入任何配置（避免產生"已啟用但配置不完整"的半成品狀態）
- 保存後立即寫入 `config/config.toml`，Dashboard 與運行中的 SDK 均可見；運行中的適配器如需應用新帳戶配置，重啟進程即可
- `epsdk install`（互動式安裝）與 `epsdk init` 安裝適配器成功後，若檢測到配置宣告會自動引導進入本向導；命令列直接指定包名安裝時僅列印配置提示

---

## 運行控制命令

> [!TIP]
> `epsdk run` 會自動檢測並使用專案目錄下的 `.venv` 虛擬環境運行機器人
> （也可透過 `ERISPULSE_PYTHON` 環境變數顯式指定解釋器）。`epsdk install` /
> `uninstall` / `upgrade` / `list` 同樣作用於專案虛擬環境。

| 命令 | 別名 | 參數 | 說明 |
|------|------|------|------|
| `run` | `r` | `[script] [--reload] [--strict/--no-strict]` | 運行指定腳本或 SDK |
| `stop` | — | `[--force] [--pid PID]` | 停止正在運行的實例（由 `epsdk run` 啟動） |
| `restart` | — | `[--force] [--pid PID]` | 重啟正在運行的實例（停止後按原參數重新啟動） |

### run

運行 ErisPulse 專案腳本或直接啟動 SDK。支援熱重載模式。

**別名：** `r`

**參數：**

| 參數 | 說明 |
|------|------|
| `[script]` | 要運行的腳本檔案，不指定則運行 SDK |
| `--reload` | 啟用熱重載模式：監控檔案變更自動觸發組件級程式碼熱重載（無需整進程重啟）；預設忽略 `.venv`/`.git` 等目錄（可經 `ErisPulse.framework.watch_ignore_dirs` 配置），插件目錄交給插件熱重載 watcher 精確處理 |
| `--strict` / `--no-strict` | 臨時開啟 / 關閉嚴格模式（僅本次生效，不寫入配置）；缺省跟隨 `ErisPulse.framework.strict_mode` |

**範例：**

```bash
# 直接運行 SDK
epsdk run

# 運行指定腳本檔案
epsdk run main.py

# 熱重載模式運行（檔案變更自動觸發程式碼級熱重載）
epsdk run main.py --reload

# SDK 熱重載模式
epsdk run --reload

# 臨時嚴格模式：啟動前自檢失敗即退出，框架嚴格級別本次提升為至少 1
epsdk run main.py --strict

# 臨時寬鬆模式（配置裡開了 strict_mode 但本次想先跑起來）
epsdk run main.py --no-strict
```

**啟動前自檢：** `run` 啟動前會快速檢查 `config/config.toml` 可解析性與已安裝組件的必填配置完整性，嚴格性預設跟隨 `ErisPulse.framework.strict_mode`（非 0 時檢查失敗即退出，0 時僅警告繼續）。配置檔案缺失視為正常首次啟動，僅提示不判失敗。`--strict` 臨時開啟：預檢失敗即退出，同時框架嚴格級別本次提升為至少 1（跳過不合規組件，經 `ERISPULSE_FRAMEWORK_STRICT_MODE` 環境變數傳導到運行進程，不寫入配置檔案）；`--no-strict` 反之臨時壓到寬鬆。自檢自身異常時自動跳過，不含網路探測，不會阻塞啟動。

> **`--reload` 的監督結構**（2.11.1 起）：`epsdk run --reload` 以「監督進程 + 重載 worker 子進程」運行。儲存 `.py` 檔案觸發的熱重載全部在 worker 內完成（互斥串行、風暴合併）；模組側語法錯誤會被整體預檢拒絕，舊實例繼續服務。`sdk.hard_restart()` 時 worker 以退出碼 42 退出，監督進程展示原因後自動重拉全新 worker——升級框架本體後新程式碼即刻生效。

### stop

停止正在運行的 ErisPulse 實例（由 `epsdk run` 啟動、並在同一專案目錄下執行）。
`run` 啟動時會把監督進程 PID、當前框架子進程 PID 與原始啟動命令寫入
`.erispulse/runtime.json`，`stop` 據此定位實例。

**停止順序：** POSIX 下先向監督進程發 SIGINT（與 Ctrl+C 同款優雅收尾路徑——
finally 鏈自動終止框架子進程），超時逐級升級 SIGTERM / SIGKILL；Windows 無
進程信號語義，先終止框架子進程再終止監督進程（避免監督者把強殺誤判為崩潰
重新拉起）。

**參數：**

| 參數 | 說明 |
|------|------|
| `--force` | 跳過優雅停止，直接強制終止 |
| `--pid PID` | 直接指定目標進程 PID（覆蓋運行狀態檔案，用於非標啟動方式） |

**範例：**

```bash
# 停止當前專案的運行實例
epsdk stop

# 強制終止
epsdk stop --force
```

### restart

重啟正在運行的 ErisPulse 實例：按 `stop` 的語意停止後，以狀態檔案中記錄的
**原始啟動命令**重新啟動（前檯接管當前終端，新實例會寫入新的運行狀態檔案）。

**容器內實例（PID 1）**：狀態檔案記錄的實例為容器主進程（`pid == 1`，如官方
鏡像 `CMD ["epsdk", "run"]`）時，終止重拉不可用——PID 1 退出即容器退出。此時
改為向框架進程發送 `SIGUSR1`，觸發**進程內熱重啟**（`sdk.restart()`）：
模組與適配器程式碼級熱重載，`ep i` 新裝的適配器即刻生效，容器保持在線。整進程重啟
（框架自身更新、結構性配置變更）請重啟容器（`docker restart <容器>`）。詳見
[部署 → 容器內重啟](deployment.md#容器內重啟pid-1-實例)。

**參數：** 同 `stop`（`--force` / `--pid PID`）。

**範例：**

```bash
# 優雅重啟（pip 升級適配器/模組後讓程式碼生效；運行中模組也可用
# sdk.reload_module / sdk.adapter.reload 程式碼級熱重載，無需重啟）
epsdk restart
```

> [!NOTE]
> `python main.py` 等繞過 `epsdk run` 的啟動方式不會寫運行狀態檔案——此類
> 進程請用系統工具管理，或用 `epsdk stop --pid <PID>` 指定 PID。

---

## 專案管理命令

| 命令 | 別名 | 參數 | 說明 |
|------|------|------|------|
| `init` | — | `[path] [--project-name/-n <name>] [--path <dir>] [--adapter/-a <name>] [--quick/-q] [--force/-f] [--here] [--no-uv] [--no-venv]` | 初始化 ErisPulse 專案 |
| `create` | — | `{module,adapter,cli,driver,pack} [--name/-n <name>] [--description/-d <desc>] [--author/-a <name>] [--email/-e <mail>] [--homepage <url>] [--output/-o <dir>] [--force/-f] [--local] [--driver-category <storage\|client\|server>]` | 建立模組/適配器/CLI 扩展/驱动脚手架；`pack` 將本地插件转换为可发布项目 |

### init

初始化一個新的 ErisPulse 專案。支援互動式與快速模式，2.8.4 起生成 `pyproject.toml`（依賴清單）、可選建立專案 `.venv` 虛擬環境並安裝框架與適配器，並支援**指定任意目錄**。

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `[path]` | | 目標路徑（可包含父目錄，如 `../apps/mybot`；純名稱等價 `--project-name`） |
| `--project-name` | `-n` | 專案名稱 |
| `--path` | | 專案父目錄（與 `-n` 組合指定建立位置） |
| `--adapter` | `-a` | 預選要安裝的適配器（可重複傳參或逗號分隔），傳入時跳過適配器詢問與選擇 |
| `--quick` | `-q` | 快速模式，跳過互動式向導（預設建立 `.venv` 並安裝依賴） |
| `--force` | `-f` | 強制覆蓋現有配置檔案 |
| `--here` | | 在當前目錄初始化，不建立子目錄 |
| `--no-uv` | | 使用 pip 代替 uv |
| `--no-venv` | | 跳過虛擬環境建立與依賴安裝 |

**範例：**

```bash
# 互動式初始化
epsdk init

# 快速初始化（當前目錄下建立 my_bot/，含 pyproject.toml + .venv）
epsdk init -q -n my_bot

# 快速初始化並預裝適配器（免互動，腳本 / CI 場景）
epsdk init -q -n my_bot --adapter yunhu,telegram

# 指定任意目錄初始化（../apps/mybot）
epsdk init ../apps/mybot

# 組合父目錄與專案名
epsdk init -n my_bot --path ../apps

# 強制覆蓋已有配置
epsdk init -f

# 在當前目錄初始化
epsdk init --here -n my_bot

# 只生成專案結構，不建立虛擬環境
epsdk init --no-venv -n my_bot
```

init 產物：`main.py`、`pyproject.toml`（依賴清單）、`config/config.toml` + `config.full.example`、`config/ssl/`、`logs/`、`.gitignore`、`README.md`；選擇建立虛擬環境時額外建立 `.venv` 並將 `erispulse` 與所選適配器安裝其中。

> [!NOTE]
> `.gitignore` 為分組式樣板：Python 字節碼與建構產物、虛擬環境與 `.env`、工具快取、編輯器與系統檔案，並**整體排除 `config/` 與 `logs/` 運行時目錄**——`config.toml` 含適配器令牌等敏感資訊，不建議入庫；共享配置骨架請使用 `config.full.example`。

> [!WARNING]
> **不要使用 `uv run epsdk run` 運行機器人**。`uv run` 在無 `pyproject.toml` 的目錄執行時建立**一次性隔離環境**——在其中透過 `epsdk install` 安裝的適配器不會持久化。請在專案目錄內使用 `epsdk run`（自動使用專案 `.venv`），或先激活虛擬環境再運行。

### create

建立 ErisPulse 模組、適配器、CLI 扩展或驱动的脚手架项目；`pack` 子命令將本地插件（`plugins/` 目錄）轉換為可發布的標準項目。`driver` 需二級選擇驅動類目：`storage` 生成儲存驅動骨架，`client` / `server` 規劃中（提示暫未開放，不生成項目）。

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `{module,adapter,cli,driver,pack}` | | 要建立的類型：`module` / `adapter` / `cli`（CLI 扩展命令）/ `driver`（驱动）/ `pack`（插件转项目）|
| `--name` | `-n` | 項目名稱（PascalCase） |
| `--description` | `-d` | 項目描述 |
| `--author` | `-a` | 作者名稱 |
| `--email` | `-e` | 作者電子信箱 |
| `--homepage` | | 項目首頁 URL |
| `--output` | `-o` | 輸出目錄（預設當前目錄） |
| `--force` | `-f` | 強制覆蓋已存在的目錄 |
| `--local` | | 建立本地插件（`module` / `adapter` 可用）：生成 `plugins/<name>/` 包結構，免打包安裝 |
| `--driver-category` | | 驅動類目（`driver` 可用）：`storage`（可用）/ `client` / `server`（規劃中）；缺省時互動選擇 |

**範例：**

```bash
# 互動式建立（引導選擇類型和填寫資訊）
epsdk create

# 直接建立 Module 項目
epsdk create module -n MyModule

# 建立本地插件（放入專案 plugins/ 目錄，啟動時自動發現）
epsdk create module -n MyModule --local

# 建立本地適配器插件（同上，免打包開發）
epsdk create adapter -n MyAdapter --local

# 直接建立 Adapter 項目
epsdk create adapter -n MyAdapter

# 建立 CLI 扩展項目（Command 子類 + erispulse.cli.commands 入口點 + 離線測試）
epsdk create cli -n MyCommand

# 建立儲存驅動項目（四件套 + register + erispulse.driver.storage 入口點 + 離線測試）
epsdk create driver -n MyStorage --driver-category storage

# 將本地插件轉換為可發布項目（互動選擇插件 → 補全元資訊 → 生成標準項目）
epsdk create pack

# 完整參數
epsdk create module -n MyModule -d "模組描述" -a "作者" -e "mail@example.com"

# 指定輸出目錄
epsdk create module -n MyModule -o ./projects

# 強制覆蓋已有目錄
epsdk create module -n MyModule -f
```

---

## 語言命令

| 命令 | 別名 | 參數 | 說明 |
|------|------|------|------|
| `i18n` | `language`, `lang` | `[lang] [--list/-l]` | 查看或切換 CLI 顯示語言 |

### i18n

查看當前 CLI 語言、列出支援的語言、切換顯示語言。若不指定參數則進入互動式選擇介面。

**別名：** `language`, `lang`

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `[lang]` | | 要切換的語言代碼（如 `zh-CN`、`en`、`ja`、`ru`） |
| `--list` | `-l` | 列出所有支援的語言 |

**範例：**

```bash
# 互動式選擇語言
epsdk i18n

# 切換到英文
epsdk i18n en

# 切換到日文
epsdk i18n ja

# 列出所有支援的語言
epsdk i18n --list
```

---

## 類型存根命令

| 命令 | 別名 | 參數 | 說明 |
|------|------|------|------|
| `types` | `t`, `stub` | `[--output/-o <path>] [--force] [--adapters-only] [--modules-only]` | 生成類型存根檔案以啟用 IDE 補全 |

### types

掃描已安裝的 ErisPulse 模組和適配器，為它們生成 `.pyi` 類型存根檔案，從而在 IDE 中獲得準確的程式碼補全與類型檢查支援。

**別名：** `t`, `stub`

**參數：**

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `--output` | `-o` | 輸出路徑（預設當前目錄下的 `ep-stubs/`） |
| `--force` | | 強制覆蓋已存在的存根檔案 |
| `--adapters-only` | | 僅生成適配器的類型存根 |
| `--modules-only` | | 僅生成模組的類型存根 |

> **注意：** `--adapters-only` 與 `--modules-only` 互斥，同時指定時後者生效。

**範例：**

```bash
# 為所有已安裝的模組和適配器生成類型存根
epsdk types

# 僅生成適配器存根
epsdk types --adapters-only

# 輸出到指定目錄
epsdk types -o ./typings

# 強制覆蓋已有檔案
epsdk types --force
```

---

## 全局參數

以下參數適用於所有命令：

| 參數 | 短參數 | 說明 |
|------|--------|------|
| `--help` | `-h` | 顯示幫助資訊 |
| `--version` | `-V` | 顯示版本資訊 |
| `--verbose` | `-v` | 顯示詳細輸出（可疊加 `-vv`/`-vvv`） |
| `--no-color` | | 禁用彩色輸出（適合 CI / 日誌採集） |
| `--no-banner` | | 跳過啟動 Banner（腳本化呼叫 / CI 場景；非互動終端與 `ERISPULSE_NO_BANNER=1` 下自動靜默） |
| `--yes` | `-y` | 自動確認所有互動提示（非互動式運行） |

---

## 環境診斷

### doctor

> [!NOTE]
> 本命令需要 ErisPulse **2.7.0+**。

診斷當前 CLI 運行環境，輸出健康報告。用於排查"為什麼裝不上 / 連不上"類問題。

| 參數 | 說明 |
|------|------|
| `--verbose` | 顯示詳細診斷資訊 |
| `--fix` | 診斷後嘗試自動修復可修復的問題 |

**檢查項**：
- **Python**：解釋器版本與路徑
- **安裝後端**：使用 `uv` 還是 `pip`
- **目標解釋器**：包實際安裝到的目標 Python 環境
- **配置檔案**：`config/config.toml` 是否存在
- **組件配置**：已安裝組件的宣告式配置完整性（"裝好了跑不起來"多因必填項缺失）
- **配置污染**（2.11.1+）：掃描歷史升級遺留的殘留鍵（舊版運行時綁定的影子狀態鍵、游離配置節），檢出即提示
- **PyPI 連通性**：能否訪問 PyPI（並顯示發現的組件數）
- **系統代理**：是否檢測到代理

**自動修復（`--fix`）**：
- `config.toml` 缺失 → 按當前語言生成初始配置檔案（與 `init` 建項同源）
- 組件配置"待完善" → 逐個拉起互動式配置向導補全必填項（非互動環境提示改用 `epsdk config <名稱>`）
- 配置污染殘留鍵 → 列明來源並經確認後刪除（tomlclass 無損路徑，註解與順序保真）
- Python 版本過低、PyPI 無法訪問等需人工介入的問題 → 僅輸出行動建議

```bash
# 運行環境診斷
epsdk doctor

# 使用別名
epsdk diag

# 診斷並嘗試自動修復
epsdk doctor --fix
```

---

## 互動式安裝

執行 `epsdk install` 不指定包名時進入互動式安裝：

```bash
epsdk install
```

互動介面提供：
1. 適配器選擇
2. 模組選擇
3. 自訂安裝

## 常見用法

### 安裝模組

```bash
# 安裝單個模組
epsdk install Weather

# 安裝多個模組
epsdk install Yunhu Weather

# 升級模組
epsdk install Weather -U
```

### 列出組件

```bash
# 列出所有組件
epsdk list

# 只列出適配器
epsdk list -t adapters

# 只列出可升級的組件
epsdk list -o

# 查看遠端可用組件
epsdk list-remote
```

### 卸載組件

```bash
# 卸載單個組件
epsdk uninstall Weather

# 卸載多個組件
epsdk uninstall Yunhu Weather
```

### 配置組件

```bash
# 查看配置狀態
epsdk config --list

# 互動選擇目標配置
epsdk config

# 配置指定適配器
epsdk config yunhu
```

### 升級組件

```bash
# 升級所有組件
epsdk upgrade

# 升級指定組件
epsdk upgrade Weather

# 強制升級
epsdk upgrade -f
```

### 運行專案

```bash
# 普通運行
epsdk run main.py

# 熱重載模式
epsdk run main.py --reload
```

### 切換語言

```bash
# 互動式選擇語言
epsdk i18n

# 直接切換到英文
epsdk i18n en

# 列出支援的語言
epsdk i18n --list
```

### 生成類型存根

```bash
# 生成所有類型存根
epsdk types

# 僅生成模組類型存根
epsdk types --modules-only
```

### 初始化專案

```bash
# 互動式初始化
epsdk init

# 快速初始化
epsdk init -q -n my_bot
```

### 建立腳手架

```bash
# 互動式建立（引導選擇類型和填寫資訊）
epsdk create

# 直接建立 Module 項目
epsdk create module -n MyModule

# 直接建立 Adapter 項目
epsdk create adapter -n MyAdapter

# 建立 CLI 扩展 / 儲存驅動項目
epsdk create cli -n MyCommand
epsdk create driver -n MyStorage --driver-category storage

# 完整參數
epsdk create module -n MyModule -d "模組描述" -a "作者" -e "mail@example.com"

# 強制覆蓋已有目錄
epsdk create module -n MyModule -f
```



### 配置文件说明

# 配置文件說明

> [!NOTE]
> **L1 核心必讀**——首頁「閱讀路徑」中的五篇核心文件之一，模組開發必備。

> 這篇講框架自身的配置文件 `config/config.toml`：每個配置節管什麼、哪些支援熱更新、如何用環境變數覆蓋。第三方模組的配置項目請參考模組自己的文件。

ErisPulse 使用 TOML 格式的配置文件 `config/config.toml` 來管理專案配置。

## 配置文件位置

配置文件位於專案根目錄的 `config/` 檔案夾中：

```
project/
├── config/
│   └── config.toml
├── main.py
```

### 多實例提示與鎖檔案

框架啟動時會在專案根的執行狀態目錄 **`.erispulse/`** 下建立 `config.lock` 鎖檔案並持有到進程退出（用於檢測多實例共享配置目錄；2.10 及以前位於 `config/` 目錄的 `.erispulse_config.lock` 會在升級後首次啟動時自動清除）。如果日誌出現「檢測到配置檔案可能正被另一個 ErisPulse 實例同時使用」的警告，說明有**兩個以上的 ErisPulse 進程在寫同一份配置**（典型場景：多個容器掛載了同一個宿主機 `config/` 目錄）——併發寫入會互相覆蓋，請為每個實例使用獨立的配置目錄。

### 敏感配置不入庫

配置檔案含令牌（token / API key）等敏感資訊：框架初始化與 `epsdk init` 會自動在 `config/` 目錄生成 `.gitignore`（內容僅一行 `*`——**目錄內全部檔案不入版本庫，忽略檔案自身也在排除範圍內**）；已存在的 `.gitignore` 不會被覆蓋。`.erispulse/` 運行狀態目錄（實例鎖、CLI 運行狀態檔案）同屬機器本地狀態，專案範本的 `.gitignore` 已預設忽略。

## 配置載入錯誤處理

框架在載入 `config.toml` 時會區分三種錯誤狀態，並給出**可操作的診斷資訊**，而不是靜默回退到預設配置：

| 錯誤狀態 | 觸發條件 | 框架行為 |
|---------|---------|---------|
| 檔案缺失 | `config.toml` 不存在 | 正常首次啟動，靜默使用空配置（不發警告） |
| TOML 語法錯誤 | 檔案存在但格式非法（如少了引號、括號未閉合） | 輸出**出錯行號/列號與原因**，並**保留上次有效配置繼續運行**（本次檔案修改不生效） |
| 權限/其他錯誤 | 無讀權限、IO 錯誤等 | 輸出**明確原因**，並**保留上次有效配置繼續運行** |

> **注意"上次有效配置"≠ 預設配置**：檔案損壞時框架沿用**本次啟動前最後一份解析成功的配置**（運行中熱更新改壞檔案則沿用舊值），而不是把所有配置項重置為出廠預設。故障處置時不要假設"配置已被重置"。

例如，當你不慎把配置寫成了 `port = 8000`（少了引號的字串）時，日誌會輸出類似：

```
[ERROR] [Config] 配置檔案 config/config.toml 語法錯誤（第 3 行 第 1 列）: ...
[WARNING] [Config] 配置檔案讀取失敗。繼續使用上次有效配置運行，本次檔案修改未生效——請修復後重新載入或重啟
```

這樣你可以在**預設 INFO 級別**下立刻定位問題，而不會困惑"為什麼我改的配置沒生效"。

> **運行中改壞配置檔案？** 如果你在機器人運行期間手動編輯 `config.toml` 引入了語法錯誤，框架在下次寫入（合併配置）時會輸出「配置檔案已損壞（語法錯誤，第 X 行），無法合併寫入——請先修復配置檔案後重啟」，而不是令人困惑的「寫入失敗」。待寫入的配置項會被保留，不會丟失。

## 注釋保留與最小化落盤

config.toml 中的**注釋與鍵順序在框架寫入後完整保留**：無論是程式碼 `setConfig()`、
CLI 配置向導保存還是適配器/模組首次生成配置範本，框架都只改變涉及的鍵，
你寫的注釋、整理的順序不會被抹掉或重排（基於 tomlclass 無損 TOML 引擎，
未觸碰的內容逐字節保真，檔案原有的 CRLF/LF 行尾風格也不會被改變）。

框架對落盤內容保持克制：

- **框架預設配置不自動落盤**：`gc`、`scope`、`transcript` 等內建預設值僅駐記憶體，
  config.toml 只包含你顯式設定的鍵，保持最小化。完整可配置項目參考專案內的
  `config/config.full.example`，按需複製到 config.toml 修改即可（未配置項目一律走內建預設值，行為不變）
- **`config.full.example` 自動維護**：無論是否執行過 `epsdk init`，只要啟動框架
  （`epsdk run` / `main.py`），都會在 `config/config.full.example` 缺失時自动生成
  完整配置參考；檔案首行為框架自維護標記，生成器內容更新（如新增配置項目、新裝
  組件）時啟動會刷新一次，刪除/改動首行即轉為手動接管、框架不再覆蓋
- **適配器/模組配置範本**：首次初始化時以帶注釋的範本落盤（字段描述即注釋）；
  聲明為 `example` 標誌的字段不落盤，僅記錄在 config.full.example 供參考
- **宣告式注釋回讀**：配置檔案裡的注釋本身就是文件——`ep doctor` 與配置校驗
  失敗提示會引用該字段在檔案中的注釋原文（即使你手動改過注釋，提示跟隨檔案
  現狀），報錯時無需再翻文件查找字段含義

## 環境變數覆蓋

框架支援用環境變數**覆蓋** `ErisPulse.*` 配置項目（適合 Docker / 容器化 / CI 部署，無需修改 `config.toml`）。

命名規則：把點分路徑 `ErisPulse.<section>.<key>` 改為全大寫、`.` 替換為 `_`，並加上 `ERISPULSE_` 前綴：

| 配置項目 | 環境變數 | 範例值 |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

行為說明：
- **優先級最高**：環境變數覆蓋「配置檔案」與「預設值」，按原值類型自動轉換（`bool` / `int` / `float` / 逗號分隔的 `list` / 字串）
- **不持久化**：覆蓋只在運行期生效，不會寫回 `config.toml`
- **支援熱更新**：運行中修改環境變數後，配合配置監聽的重載即可生效

```bash
# Docker 部署示例：不修改 config.toml，直接覆蓋端口
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> 註：`ErisPulse.server.port` 這類框架配置走 `get_server_config()` 等 API 讀取，均受環境變數覆蓋影響。

### 模組配置的環境變數綁定（2.9.0+）

模組自己的宣告式配置（`ConfigClass`）支援字段級環境變數綁定——在 `field(metadata=...)` 中聲明 `env`：

```python
@dataclass
class MyConfig(BaseConfig):
    api_key: str = field(default="", metadata={
        "description": "API 密鑰",
        "env": "MYMODULE_API_KEY",   # 環境變數綁定
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

行為說明：

- **優先級**：環境變數 > `config.toml` > 宣告預設值（配置檔案熱更新後同樣保持此優先級）
- **類型轉換**：環境變數值按字段註解自動轉換——`str` 原樣、`int` / `float` / `bool`（`true` / `1` / `yes` / `on`）自動轉換、`list` / `dict` 走 JSON 解析；轉換失敗時忽略該覆蓋（回退配置檔案 / 預設值）並輸出警告
- **宣告一處、處處生效**：配置讀取、熱更新、校驗使用同一管道；配置面板 Schema 會標註 `env` 名，`config.toml` 範本注釋也會提示可用的環境變數（範本不寫入環境變數的實際值，避免洩露）
- **完全相容**：未宣告 `env` 的字段行為不變；直接實例化 ConfigClass（不經框架配置管道）不受環境變數影響

```bash
# Docker 部署示例：不修改 config.toml，直接注入模組密鑰
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **配置類 vs 模型字段怎麼選？** 配置類管"模組怎麼運轉"（行為參數、熱更新），
> ORM 的 `Field()` 管"使用者產生了什麼資料"（資料庫表、查詢）。兩者共享同一套
> 約束詞表與校驗器引擎；對照表見
> [資料模型層 · 兩種宣告何時用哪個](../developer-guide/orm.md#兩種宣告何時用哪個)。

## 配置熱更新

從 2.7.0 開始，框架對配置熱更新做了**系統化支援**。外部修改 `config.toml` 後（後台 watcher 每 5 秒檢測一次），或程式碼呼叫 `setConfig()` 後，各元件自動回應：

| 元件 | 支援熱更新的配置 | 行為 |
|------|----------------|------|
| **日誌 Logger** | `logger.level` / `log_files` / `log_dir`（含分段參數）/ `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | 自動重新套用（帶變更檢測） |
| **命令系統 CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | 下一條訊息即生效 |
| **適配器併發** | `framework.handler_max_concurrency` | 失效緩存信號量，按新值重建 |
| **主動 GC** | `framework.proactive_gc_*` | 配置變更即時重啟 GC 任務，支援執行時調整/禁用/重新啟用 |
| **事件去重/跨帳戶** | `framework.event_dedupe` / `cross_account_policy` | 慣性緩存失效，下一次事件按新值重讀 |
| **會話帳戶綁定** | `framework.session_accounts` | 每事件實時讀取，變更即時生效 |
| **記憶體追蹤** | `framework.memory_tracing` | 下一次主動 GC 輪生效（tracemalloc 無法安全熱重置幀數） |
| **慢日誌 / 存儲調優** | `framework.handler_slow_threshold` / `txn_begin_timeout` / `txn_commit_timeout` / `txn_slow_warn` / `sync_warn_cooldown` / `sync_in_async_bridge_wait` / `cross_receipt_window` | 每次使用時實時讀取，變更即時生效 |
| **主人系統 Master** | `master.users` | 每次 `is_master()` 檢查實時讀取，無需重啟 |
| **模組/適配器配置** | 各自的配置項 | 觸發 `on_config_update(old, new)` 回呼 |

**需重啟的配置**（無法安全熱切換，變更時會輸出告警「需重啟程序後生效」）：

| 配置 | 原因 |
|------|------|
| `router.cors.*` / `router.security.*` | 中間件在服務啟動時寫入 FastAPI，執行時無法安全熱切換 |
| `storage.use_global_db` | SQLite 檔案句柄已在執行時開啟，切換路徑不安全 |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | 經 PRAGMA 應用於連接建立時：之後新建的連接按新值，已開啟的連接不隨配置刷新 |

> **中途編輯保存出錯？** 若編輯 `config.toml` 時出現瞬時語法錯誤，框架會**保留上次有效配置**並輸出診斷日誌，不會把空配置廣播給各元件（避免 `on_config_update` 收到空值誤回退預設）。

### 熱更新鏈路內部拆解

「改了配置，各元件怎麼知道的？」——背後是一條檢測 → 重載 → 廣播的鏈路：

```mermaid
flowchart TD
    A["外部編輯 config.toml"] --> B{"誰先發現？"}
    B -->|"後台 watcher 線程<br/>每 5 秒輪詢 mtime"| C["_check_file_change 判定變更"]
    B -->|"程式碼讀取配置時<br/>緩存超 60 秒"| C
    C --> D["_load_config 重新解析 TOML"]
    D --> E{"解析成功？"}
    E -->|"否（語法錯誤）"| F["保留上次有效配置<br/>不廣播，打診斷日誌"]
    E -->|"是"| G["lifecycle.emit config.updated<br/>攜帶 old_config / new_config"]
    G --> H["各元件監聽者回應<br/>（logger / scope / 命令 / GC ...）"]
```

**兩條檢測路徑**（取其一即可，均能兜底）：

| 路徑 | 機制 | 觸發時機 |
|------|------|---------|
| 後台 watcher | daemon 線程 `config-watcher` 每 **5 秒** `wait` 輪詢檔案 `mtime` | 外部改檔案後最多 5 秒內 |
| 慣性檢測 | 任何 `getConfig()` 讀取時，若緩存超過 **60 秒**則先查檔案 | 下次讀取配置時 |

> **框架不會誤傷自己**：`setConfig()` 寫盤時會記錄「自身寫入的 mtime」，watcher 對比時把它排除，只把**外部編輯**視為變更。

**兩類配置變更事件：**

| 事件 | 觸發者 | 數據 | 典型場景 |
|------|--------|------|---------|
| `config.set` | 程式碼 / Dashboard 調 `setConfig()` | `{key, old_value, new_value}` | 單鍵寫入（模板生成、狀態記錄、執行時改配置） |
| `config.updated` | 外部編輯後 watcher/慣性檢測捕獲 | `{old_config, new_config, config_file}` | 手改 `config.toml` |

> `setConfig()` 預設**延遲 5 秒落盤**（合併多次寫入），`immediate=True` 立即寫。watcher 檢測到外部修改後只更新記憶體緩存，**不會**把外部變動回寫檔案。

**自動回應方清單**（兩類事件通常會都訂閱，回應內容一致）：

| 元件 | 監聽 | 回應 |
|------|------|------|
| Logger | `config.set` + `config.updated` | 級別/檔案/目錄分段/記憶體上限/格式/屏蔽等級重新套用（帶變更檢測，無變化不動） |
| Scope | `config.updated` | 作用域綁定緩存重建 |
| 命令系統 | `config.updated` | 前綴/大小寫/空格前綴/點名歸屬（`must_at_bot`、`ignore_other_mentions`）解析參數刷新，下一條訊息生效 |
| 適配器併發 | `config.set` + `config.updated` | `handler_max_concurrency` 失效重建信號量 |
| 主動 GC | `config.set` + `config.updated` | `proactive_gc_*` 即時重啟 GC 後台任務 |
| 適配器 | 路由到 `on_config_update` | 各適配器 `on_config_update(old, new)` 回呼 |
| 模組 | 路由到 `on_config_update` | 各模組 `on_config_update(old, new)` 回呼 |
| 存儲 | `config.updated` | `use_global_db` 變更**僅告警**（需重啟） |
| 路由 | `config.updated` | `cors.*` / `security.*` 變更**僅告警**（需重啟） |

## 配置讀取與刪除 API

### getAllConfig：全量配置快照

替代直接讀取私有 `_cache`（外部讀私有屬性不受版本相容保護）：

```python
config = sdk.config.getAllConfig()     # 深拷貝快照，原地修改不受框架狀態影響
config["ErisPulse"]["server"]["port"]
```

視圖口徑與 `getConfig` 一致：未落盤的 `setConfig` / `delete` 均已反映，
與延遲刷盤後的檔案內容嚴格一致。

### delConfig：刪除配置鍵

`setConfig(key, None)` 只是置空、鍵仍保留在檔案中；`delConfig` 會把鍵從檔案中**移除**：

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # 延遲寫入
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # 立即落盤
```

- 支援點分路徑；鍵不存在時返回 `False`
- 落盤走注釋保留路徑，檔案其餘內容與順序不受影響
- 復用 `config.set` 事件廣播（`new_value=None`）：適配器 / 模組的
  `on_config_update` 等現有監聽方零改動即可感知刪除

## 完整配置示例

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users 支持兩種寫法（二選一）：
#   全局主人（所有平台生效）：users = ["123456", "789012"]
#   按平台指定主人：users = { yunhu = ["123456"], telegram = ["789012"] }
users = {}

[ErisPulse.logger]
level = "INFO"
format = "rich"
log_files = []
log_dir = "logs"
log_rotation = "size"
log_max_size_mb = 10
log_backup_count = 5
log_rotation_when = "midnight"
memory_limit = 1000
exclude_levels = []

[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []

[ErisPulse.storage]
backend = "sqlite"
use_global_db = false

[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true

[ErisPulse.event.message]
ignore_self = true

[ErisPulse.i18n]
language = "auto"
```

## 伺服器配置

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = "/path/to/cert.pem"
ssl_keyfile = "/path/to/key.pem"
# 容器 / 無檔案掛載場景可內聯 PEM 內容（優先級高於 certfile/keyfile 路徑）
# ssl_cert = """-----BEGIN CERTIFICATE-----
# ...
# -----END CERTIFICATE-----"""
# ssl_key = """-----BEGIN PRIVATE KEY-----
# ...
# -----END PRIVATE KEY-----"""
```

| 配置項目 | 類型 | 預設值 | 說明 |
|---------|------|---------|------|
| host | string | 0.0.0.0 | 監聽位址，0.0.0.0 表示所有介面 |
| port | integer | 8000 | 監聽端口號 |
| auto_start | boolean | true | 是否在 `sdk.init()` 時自動啟動路由伺服器。設為 `false` 可跳過路由伺服器啟動（純事件/無 WebUI 場景） |
| ssl_certfile | string | 空 | SSL 證書檔案路徑 |
| ssl_keyfile | string | 空 | SSL 私鑰檔案路徑 |
| ssl_cert | string | 空 | **內聯 PEM 證書內容**（非路徑）。與 `ssl_key` 成對使用時優先於 `ssl_certfile`/`ssl_keyfile`；框架臨時落盤建構 SSL 上下文後立即刪除臨時檔案 |
| ssl_key | string | 空 | **內聯 PEM 私鑰內容**（非路徑），語義同上 |

> **端口佔用不是致命錯誤**：啟動時若檢測到 `port` 已被佔用，框架會跳過路由伺服器啟動並告警，**適配器與模組照常運行**（僅 HTTP/WS/SSE 路由與 WebUI 不可用）。排查"機器人能跑但 WebUI 打不開"時先確認端口。

## 主人系統配置

主人系統用於識別「框架主人」帳號（如 Bot 管理員）。`master.users` 支援三種寫法：

```toml
[ErisPulse.master]
# 寫法一：全局主人（所有平台生效，含之後新增的平台）
users = ["123456", "789012"]

# 寫法二：僅按平台指定主人（dict）
# users = { yunhu = ["123456"], telegram = ["789012"] }

# 寫法三：全局 + 平台專屬共存——dict 中的 global 欄為全局主人桶
# users = { global = ["123456"], yunhu = ["789012"] }
```

| 配置項目 | 類型 | 預設值 | 說明 |
|---------|------|---------|------|
| users | array / object | 空 | 主人帳號列表。`list` 形式為全局主人（所有平台生效）；`dict` 形式按平台指定（鍵為平台名，`global` 欄為全局主人桶），值為該平台的主人帳號列表 |

> **關於新平台**：`list` 形式與 `dict` 中的 `global` 桶都是"定義一次、全平台生效"，
> 之後接入新平台無需再改配置；平台專屬條目則只對同名（含前綴/通配寬容匹配）平台生效。
> `master.add(None, uid)` 持久化時寫入 `global` 桶，已有平台條目不受影響。

程式碼中透過 `master.is_master(event)` 或 `master.is_master(platform, user_id)` 檢查，每次呼叫實時讀取配置（支援熱更新，無需重啟）：

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("主人你好")
```

### 判定鏈與運行時增刪

主人判定鏈為 **配置主人 → 運行時記錄 → provider 鏈**：

```python
from ErisPulse.Core import master

master.is_master(event)                      # 從事件判定
master.is_master("yunhu", "123")             # 顯式判定
master.add("yunhu", "123")                   # 運行時新增（預設持久化；persist=False 僅記憶體）
master.remove("yunhu", "123")                # 移除（預設持久化）
master.list()                                # 匯總：{"global": [...], "<platform>": [...]}
```

### 自定義身份源（provider）

除配置外，還可註冊自定義身份源：`fn(platform, user_id) -> bool`，
內建身份源（配置 + 運行時記錄）未命中時依次嘗試，任一 provider 放行即認定為主人。
適合對接適配器管理員介面、資料庫角色等外部身份體系。

註冊入口 `master.provider` 支援裝飾器 / 函數式兩種寫法，
註銷統一走被註冊函數上的 `fn.unregister()`：

```python
from ErisPulse.Core import master

# 寫法一：裝飾器（常駐身份源，推薦）
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # 自定義判定邏輯

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # 不再需要時註銷

# 寫法二：函數式（模組加載期註冊 / 卸載期註銷）
fn = master.provider(admin_provider)
fn.unregister()
```

> provider 異常會被捕獲並跳過，不阻斷身份判定鏈。
> 綁定實例方法無法掛載 `unregister`，需要註冊/註銷配對的場景請用**模組級函數**。

### 用戶優先：主人生效範圍由用戶最終決定

命令的 `master=True` 只是**開發者預設**：用戶可在
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false`
覆寫收緊或放開（見[統一事件覆寫配置](#統一事件覆寫配置eventoverrides)，用戶顯式配置即生效）。

## 日誌配置

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # 顯式日誌檔案列表（與 log_dir 互斥，優先級更高）
log_dir = "logs"                  # 日誌目錄（設定後自動分段輪轉）
log_rotation = "size"         # 分段方式: "size" / "date" / "none"
log_max_size_mb = 10          # size 模式單檔案上限（MB）
log_backup_count = 5          # 保留的歷史日誌檔案數
log_rotation_when = "midnight"  # date 模式輪轉週期: S/M/H/D/midnight
memory_limit = 1000             # 單模組記憶體日誌條數上限（0 = 關閉記憶體日誌副本）
total_memory_limit = 5000       # 全部模組記憶體日誌總條數上限（0 = 不限）
exclude_levels = ["EVENT"]
```

| 配置項目 | 類型 | 預設值 | 說明 |
|---------|------|---------|------|
| level | string | INFO | 日誌等級：TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL（TRACE 為最低等級，輸出框架內部詳細除錯資訊） |
| format | string | rich | 日誌輸出格式：`rich`（彩色，預設）、`plain`（純文字無顏色，適合日誌採集/管道重定向）、`json`（JSON 機構化，適合 ELK 等） |
| log_files | array | 空 | 日誌輸出檔案列表（顯式路徑，不分段） |
| log_dir | string | "logs" | 日誌輸出目錄（自動建立）。設定後寫入目錄內 `erispulse.log` 並按 `log_rotation` 自動分段；與 `log_files` 互斥，`log_files` 優先 |
| log_rotation | string | size | 分段方式：`size`（按大小）/ `date`（按時間）/ `none`（不分段） |
| log_max_size_mb | float | 10 | size 模式單檔案大小上限（MB），超過後輪轉為 `.1`/`.2` 備份 |
| log_backup_count | integer | 5 | 保留的歷史日誌檔案數，超出的最舊備份自動刪除 |
| log_rotation_when | string | midnight | date 模式輪轉週期：`S`/`M`/`H`/`D`/`midnight`（預設每天零點） |
| memory_limit | integer | 1000 | 單模組記憶體中保存的日誌條數；`0` 表示關閉記憶體日誌副本（不再寫入記憶體，已有記錄保留） |
| total_memory_limit | integer | 5000 | 全部模組記憶體日誌總條數上限；`0` 表示不限。超時限按輪轉策略淘汰最舊記錄（優先削減條數最多的模組隊列），與單模組 `memory_limit` 獨立生效 |
| exclude_levels | array | 空 | 屏蔽指定日誌等級。被屏蔽等級的日誌**完全丟棄**（不寫記憶體、不推送到 Dashboard 等訂閱器、不列印、不寫檔案）。支援熱更新 |

也可在程式碼中動態切換：

```python
from ErisPulse.Core import logger

# 按大小分段：單檔案 10MB，保留 5 份
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# 按時間分段：每天零點輪轉，保留 7 份
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` 及分段相關配置需要 ErisPulse **2.8.0+**。

> **隱私保護**：訊息收發內容以 **EVENT 等級**（數值 21）記錄。設定 `exclude_levels = ["EVENT"]` 即可讓後台（如 Dashboard 日誌面板）無法看到各群/私聊的訊息內容，同時不影響其它等級日誌。

除配置檔案（支援熱更新）外，也可在運行時以程式碼切換同等能力——做
`/privacy on|off` 類管理命令時不必寫配置：

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # 運行時屏蔽某等級（同 exclude_levels 配置語義）
logger.allow_level("EVENT")          # 恢復該等級
logger.list_excluded_levels()        # 查看當前被屏蔽的等級
logger.set_format("json")            # 輸出切 JSON 行協議（與 format 配置鍵同效）
```

> [!NOTE]
> `exclude_levels` 本特性需要 ErisPulse **2.8.0+**。

## 框架配置

```toml
[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []
```

| 配置項 | 類型 | 默認值 | 說明 |
|---------|------|---------|------|
| enable_lazy_loading | boolean | true | 是否啟用模組懶加載 |
| uninit_timeout | integer | 30 | 優雅關閉的總超時時間（秒），超過後強制終止。0 表示不設超時 |
| strict_mode | integer | 0 | 嚴格模式級別，見下方「嚴格模式」說明 |
| handler_max_concurrency | integer | 64 | 事件處理器最大併發 Task 數，設大提高吞吐但增加記憶體佔用 |
| handler_queue_max_pending | integer | 4096 | 事件洪峰入隊背壓：單平台待處理 handler Task 數上限，超時時新事件的處理器 Task 直接丟棄並記 WARNING（丟棄計數可在 troubleshoot 排查中查看）；`0` 表示不限 |
| offline_bot_expiry | integer | 3600 | 離線 Bot 記錄自動過期時間（秒），0 表示不過期 |
| plugins_dir | string / list | "plugins" | 本地插件文件夾（相對項目根目錄）；新增/刪除/修改插件文件會被熱重載 watcher 自動發現 |
| watch_ignore_dirs | list | 內建清單 | 熱重載文件監控忽略的目錄名（`.venv`/`.git`/`__pycache__` 等）；非空列表**整體替換**內建清單，`[]` 表示不忽略任何目錄 |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` 是否把插件目錄交給插件熱重載 watcher 精確處理（單模組重載），並從全量監控中排除 |
| event_dedupe | boolean | true | 事件冪等去重：相同事件 id 的重複投遞（連接層重推 / 網關重發）只分發一次 |
| cross_account_policy | string | "off" | 跨帳戶重複受理策略：同一物理訊息經多個帳戶先後到達時的處理——`off` 不關聯（事件照常逐一分發，預設）；`mark` 副本注入頂層 `multi_receipt` 字段（指向首個受理事件）後照常分發，模組讀取該字段自行裁決；`drop` 副本在分發入口直接丟棄（框架層去重，模組無感）。mention 目標命中接收帳戶自身（`user_id` / `account_id`）的副本不參與關聯（at 點名優待）；策略支援熱更新，變更即時生效 |
| session_accounts | table | {} | 會話帳戶綁定：`{"平台名": {"會話ID": "帳戶bot_id"}}`，把會話精確綁定到唯一歸屬帳戶——綁定會話僅歸屬帳戶分發，其他帳戶副本丟棄（獨立於 `cross_account_policy` 生效，配置即開啟；at 點名優待保留）。會話 ID 推薦 `"group:123"` 前綴格式（隔離同數值的私聊會話），裸鍵 `"123"` 兼容寫法匹配全部會話類型；實時讀配置，熱更新生效 |
| memory_tracing | boolean | false | 記憶體追蹤（tracemalloc）：開啟後 `/metrics` 與記憶體快照可輸出 traced 記憶體與 top 分配點，增長門限不再誤用 RSS；約 2 倍分配路徑 CPU 開銷——排障時開啟，常態關閉；熱更新，下一次主動 GC 輪生效 |
| handler_slow_threshold | number | 10 | 慢日誌閾值（秒）：單個事件處理器 / 生命週期鈎子執行超過該時長記 WARNING（`wait_reply` 等待時間不計入），不中斷執行；熱更新生效 |
| cross_receipt_window | number | 3 | 跨帳戶重複受理判定窗口（秒）：同平台 + 同會話 + 同發送者 + 同內容在窗口內再次到達（無論經哪個 `self_id`）視為同一物理訊息的重複受理，供 `cross_account_policy` 關聯 / 丟棄；熱更新生效 |
| txn_begin_timeout | number | 30 | 存儲事務開啟兜底超時（秒）：超過該時長仍拿不到事務連接或寫鎖則釋放已獲取的連接並拋 `StorageOperationError`（內層為 SQLite `busy_timeout`）；熱更新生效 |
| txn_commit_timeout | number | 30 | 存儲事務提交 / 回滾兜底超時（秒）：連接半死（TCP 未斷無讀超時）時 commit 掛起的上限，超時轉 `StorageOperationError` 並釋放連接；熱更新生效 |
| txn_slow_warn | number | 3 | 長事務持鎖告警閾值（秒）：事務持鎖超過該時長輸出告警並附開啟位置，僅觀測不阻斷；熱更新生效 |
| sync_warn_cooldown | number | 60 | 「存儲同步 API 在異步上下文調用」告警的彙總窗口（秒）：按調用點累計次數，每個窗口輸出一條彙總（總次數與 Top 調用點）；`framework.strict.sync_in_async = true` 時不彙總，直接拋 `StrictModeError`；熱更新生效 |
| sync_in_async_bridge_wait | number | 10 | 異步上下文調用同步存儲 API 時的橋接等待上限（秒）：超過即取消橋接任務並返回 `None` / `False`（純同步線程不受限）；`0` 表示不設限；熱更新生效 |

會話帳戶綁定示例（推薦前綴鍵格式）：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### 已安裝發行版熱重載配置（auto_reload）

監控已加載模組 / 適配器的來源發行版文件，pip 升級或修改包文件後自動重載對應組件。初始化完成後也可隨時調用 `await sdk.enable_hot_reload()`（顯式傳參覆蓋配置；已在運行返回 `False`，先 `await sdk.disable_hot_reload()` 再啟用可更換參數）。

```toml
[ErisPulse.framework.auto_reload]
enabled = false
interval = 2.0
allow = []
deny = []
```

| 配置項 | 類型 | 默認值 | 說明 |
|---------|------|---------|------|
| enabled | boolean | false | 初始化時自動啟用熱重載監控：`true` 時 `init` 按 `interval` / `allow` / `deny` 啟用 |
| interval | number | 2.0 | 輪詢間隔（秒），對本地插件面與發行版面同時生效：mtime / size 快掃，僅在命中時計算 sha256 確認 |
| allow | list | [] | 監控白名單：組件名或發行版名，支援 glob；為空表示除 `deny` 外的全部已加載組件 |
| deny | list | [] | 監控黑名單：優先於 `allow`，命中名單的組件 / 發行版不監控 |

- 僅監控經 entry-points 安裝的組件（帶發行版資訊）；運行時註冊的組件不在監控面，本地插件目錄的變化由 `plugins_dir` 文件監控負責
- 重載失敗不回滾簽名快照——文件再次變化時自然重試，失敗以 WARNING 留痕
- 輪詢為本地文件掃描，不產生網路請求；本節在初始化時讀取，修改後需重啟生效

### 主動 GC 配置

SDK 初始化完成後啟動主動 GC 後台任務，周期性執行 Python GC 與內部資源回收（離線 Bot 清理等）。全部參數均支援熱更新，變更時即時重啟任務。

| 配置項 | 類型 | 默認值 | 說明 |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | 回收間隔（秒），支援小數。0 表示禁用主動 GC |
| proactive_gc_generation | integer | 0 | 常規輪次回收分代（0/1/2，钳制到 0..2）。注意 `gc.collect(2)` 等價於全量回收，預設 0 保持輕量；深度回收由 `proactive_gc_full_every` 周期性觸發 |
| proactive_gc_full_every | integer | 20 | 每 N 輪做一次全量回收，0 表示禁用周期性全量。全量回收受 `proactive_gc_memory_growth_mb` 門限約束 |
| proactive_gc_memory_growth_mb | integer | 32 | 全量回收的記憶體增長門限（MB）：對比上次全量後的記憶體基線（優先 tracemalloc，其次 RSS），僅當增長達到此值才執行全量回收。0 表示不設門限 |
| proactive_gc_idle_only | boolean | false | 開啟後，事件洪峰（存在未完成的 pending handler）時本輪跳過 Python GC，避免停頓與訊息處理競爭；內部資源回收不受影響 |
| proactive_gc_gen0_min | integer | 500 | 常規輪次觸發回收的 gen0 垃圾量下限：`gc.get_count()[0]` 低於此值直接跳過（空轉輪次近乎零開銷）。0 表示始終回收 |

> **2.7.1 變更**：預設 `proactive_gc_generation` 由 `2` 調整為 `0`，預設 `proactive_gc_full_every` 由 `0` 調整為 `20`。此前 `generation=2` 意味著每輪都做最重的全量回收；新預設在保持回收覆蓋的同時顯著降低空轉開銷。顯式配置的舊值仍按字面語義生效。

### 嚴格模式

嚴格模式控制模組/適配器在加載階段不合規或失敗時的處理策略。現代模組/適配器都應繼承對應的基類（`BaseModule`/`BaseAdapter`），未繼承基類的組件會影響框架的上下文系統與兜底清理，可能導致資源洩漏。

> **2.5.2 變更**：預設級別從 `1`（跳過）調整為 `0`（寬鬆），以減少新用戶初次使用時遇到的加載問題。未繼承基類的組件將以 WARNING 提示並嘗試加載，而非直接拒絕。如需恢復旧行為，請顯式設置 `strict_mode = 1`。

| 級別 | 名稱 | 行為 |
|------|------|------|
| 0 | 寬鬆（預設） | 違規僅警告，未繼承基類的組件仍會嘗試加載（相容舊組件） |
| 1 | 嚴格-跳過 | 拒絕未繼承基類的組件並跳過，其餘正常啟動 |
| 2 | 嚴格-致命 | 收集所有違規後統一報告並中止整個啟動 |

各級別下，「加載/註冊/初始化階段報錯」這類組件自身崩潰始終會被跳過；區別在於：

- **0 → 1**：唯一行為變化是「未繼承基類」從「仍加載」變為「跳過」。
- **1 → 2**：所有違規（未繼承基類、加載失敗、註冊失敗、初始化失敗等）升級為致命，會在啟動檢查點收集後一次性輸出違規清單並中止。

#### 豁免清單

如果某些組件確實暫時無法遷移（例如依賴的舊模組），可以將其加入豁免清單，被列名的組件即使不合規也會按寬鬆模式對待，繼續加載：

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> 當某個組件被嚴格模式拒絕時，日誌會明確提示如何恢復加載（加入豁免清單或調低級別）。

#### 與 CLI 的聯動

`epsdk run` 的啟動前自檢（配置文件可解析性、組件必填配置完整性）預設跟隨本配置：非 0 時檢查失敗即拒絕啟動，0 時僅警告繼續。也可以不改配置臨時切換：`epsdk run --strict` 本次將自檢與嚴格級別同時開啟（級別只升不降，經 `ERISPULSE_FRAMEWORK_STRICT_MODE` 環境變數傳導到運行進程），`--no-strict` 本次臨時壓到寬鬆並僅警告。

## 存儲配置

儲存引擎支援三種非同步後端，**API 完全一致、配置一鍵切換**。SQLite 內建；MySQL / PostgreSQL 自 2.13 起由獨立官方後端套件提供，`ErisPulse[mysql]` / `ErisPulse[postgres]` extras 保留為相容入口：

| 後端 | 驅動 | 安裝 | 特點 |
|------|------|------|------|
| SQLite（預設） | aiosqlite | 開箱即用（內建） | 零設定、單檔案、WAL 並發 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（或 `pip install ErisPulse[mysql]`） | 已有 MySQL 基礎設施、多實例共享 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（或 `pip install ErisPulse[postgres]`） | 事務能力強、高併發 |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（預設）/ "mysql" / "postgres" / 已安裝的外部儲存後端
use_global_db = false     # 僅 SQLite：使用套件內全域資料庫 data/config.db

[ErisPulse.storage.sqlite]     # 僅 backend = "sqlite" 時生效
journal_mode = "WAL"           # 日誌模式：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # 同步等級：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # 寫鎖等待上限（毫秒，PRAGMA busy_timeout）

[ErisPulse.storage.mysql]      # backend = "mysql" 時生效（需安裝 ErisPulse-Storage-MySQL）
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # backend = "postgres" 時生效（需安裝 ErisPulse-Storage-Postgres）
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

各後端的設定項由後端自身宣告，未設定的項取預設值；連線參數的逐項說明見[儲存後端](../advanced/storage-backends.md#連線參數)。

| 設定項 | 類型 | 預設值 | 說明 |
|---------|------|---------|------|
| backend | string | sqlite | 儲存後端註冊名：內建 `sqlite`；`mysql` / `postgres` 安裝對應獨立套件後可用；或已安裝的外部儲存後端。切換零程式碼變更；指向未安裝後端時明確報錯，不靜默回退至 sqlite |
| use_global_db | boolean | false | 僅 SQLite：是否使用套件內全域資料庫而非專案獨立資料庫 |
| storage.sqlite.journal_mode | string | WAL | 僅 SQLite：日誌模式（不區分大小寫），`WAL` 支援併發讀寫；其餘取值與風險見[儲存後端](../advanced/storage-backends.md#連線參數) |
| storage.sqlite.synchronous_mode | string | NORMAL | 僅 SQLite：同步等級（不區分大小寫），`NORMAL` 兼顧速度與安全 |
| storage.sqlite.busy_timeout | int | 5000 | 僅 SQLite：寫鎖等待上限（毫秒，PRAGMA busy_timeout）；調大延長寫鎖排隊耐心，變更需重啟生效 |
| storage.mysql.* | table | 見上 | MySQL 連線參數（host / port / user / password / database / charset / pool_min / pool_max）；需安裝 ErisPulse-Storage-MySQL |
| storage.postgres.* | table | 見上 | PostgreSQL 連線參數（host / port / user / password / database / pool_min / pool_max）；需安裝 ErisPulse-Storage-Postgres |

亦支援環境變數覆蓋（Docker / 12-factor）：`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`。

> [!TIP]
> - 連線參數變更後需重啟框架生效；連線池建立瞬時失敗會自動指數退避重試
> - 已使用 mysql / postgres 的用戶升級到 2.13 後需補裝對應獨立套件（或經 extras 安裝），設定取值不變
> - 切換後端前可用驗證腳本自檢：`python tests/devs/test_storage_backend_verify.py --backend mysql`
> - 事務 / 方言差異 / 自訂後端等完整說明見[儲存後端](../advanced/storage-backends.md)

## 檔案資源配置（file）

OneBot12 檔案模型（`upload_file` / `get_file`）的框架預設後端（`sdk.file`，內建 local 後端）：

```toml
[ErisPulse.file]
enabled = true
dir = "config/files"
quota_mb = 512
max_file_mb = 64.0
ttl_hours = 168
cleanup_interval = 3600
inbound_pin = false
```

| 配置項 | 類型 | 默認值 | 說明 |
|---------|------|---------|------|
| enabled | boolean | true | 框架預設檔案後端總開關（false 時檔案動作回到適配器透傳） |
| dir | string | config/files | 本地後端儲存目錄（內容尋址 sha256 去重；相對專案根目錄） |
| quota_mb | int | 512 | 目錄容量上限（MB，0 = 不限；超限按最久未訪問淘汰） |
| max_file_mb | float | 64.0 | 單檔案大小上限（MB，0 = 不限；超限拒絕儲存，防止大附件 / 大媒體瞬間打滿配額） |
| ttl_hours | int | 168 | 檔案過期時間（小時，自最後訪問起算；0 = 永不過期，惰性清理） |
| cleanup_interval | float | 3600.0 | 後台週期清理間隔（秒，0 = 關閉週期清理；惰性清理仍按檔案操作觸發） |
| inbound_pin | boolean | false | 入站媒體到達預取（事件構造時後台解析全部媒體段並存入框架檔案後端、簽發 `ep:` file_id；預設關閉，關閉時在 `event.get_files()` / `event.get_file()` 消費時按需解析） |

> - 框架簽發的 `file_id` 形如 `ep:<sha256>`（同內容同 id）；`ep:` 前綴的 id 由框架解析，平台原生 id 由產生它的適配器解析
> - 檔案動作先透傳適配器；適配器回傳 `10002` 時框架兜底，原生實現回傳成功則照舊透傳（無需能力宣告標記）
> - 各項取值在每次檔案操作時讀取，熱更新即時生效；`dir` 變更後已有檔案不隨配置遷移
> - 動作契約與回傳碼見 [API 動作標準 §3.5](../standards/api-action-spec.md)

## Web 服務與路由配置

Web 伺服器與路由（`[ErisPulse.server]` / `[ErisPulse.router]`）的完整配置項——host / port / auto_start / ssl、CORS 與安全頭（`router.cors.*` / `router.security.*`，變更需重啟）、接口限流（`router.rate_limit.*`，`rate_limit_trust_proxy` 決定限流以代理頭還是對端位址為限流鍵，反代部署時務必核對）——見[路由系統](../advanced/router.md)與[部署指南](deployment.md)。

## 互動會話配置

互動等待 / 會話互斥租約的參數（`[ErisPulse.interaction]`，含 `checkpoint_ttl` 對話檢查點過期時長）見 [Conversation 多輪對話](../advanced/conversation.md)與[互動會話系統](../advanced/interaction.md)。

## 事件配置

### 命令配置

```toml
[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true
```

| 配置項 | 類型 | 默認值 | 說明 |
|---------|------|---------|------|
| prefix | string | / | 命令前綴 |
| case_sensitive | boolean | true | 是否區分大小寫（`/Help` 與 `/help` 是否為不同命令） |
| allow_space_prefix | boolean | false | 是否允許空格作為前綴 |
| must_at_bot | boolean | false | 是否必須@機器人才能觸發命令（私聊不受限制） |
| ignore_other_mentions | boolean | true | 消息以 @ 其它帳戶開頭時不匹配命令，只看消息開頭的 @（首個文本段之前的 mention 段）：`@實例B /help` 不觸發本實例，而 `/ban @某人` 這類把 @ 當命令參數的消息不受影響。判定本帳戶取 `self.user_id` 與 `self.account_id` 兩個身份；點名集合只含帶 `user_id` 的 mention 段（`@全體成員` 等廣播式 @ 不計入），未點名、點名本帳戶的消息照常匹配；事件未攜帶 `self` 字段（適配器未產出）時不做此判定，保持放行；私聊不受限制 |

### 消息配置

```toml
[ErisPulse.event.message]
ignore_self = true
```

| 配置項 | 類型 | 默認值 | 說明 |
|---------|------|---------|------|
| ignore_self | boolean | true | 是否忽略機器人自己的消息 |

> 事件去重共三層，各管一類重複：`event_dedupe`（framework，相同事件 id 的重複投遞）→ `ignore_self`（本節，機器人自身消息）→ `cross_account_policy`（framework，多帳戶同群的內容級副本）。分層職責詳見[適配器核心概念](../developer-guide/adapters/core-concepts.md)。

## 會話收件箱配置（transcript）

```toml
[ErisPulse.transcript]
enabled = true
max_per_session = 50
ttl_hours = 168.0
self_echo = "bot"
```

| 配置項目 | 類型 | 預設值 | 說明 |
|---------|------|---------|------|
| enabled | boolean | true | 是否自動記錄入站/出站訊息（關閉後停止寫入，歷史仍可查詢） |
| max_per_session | int | 50 | 單會話保留條數（0 = 關閉該會話裁剪） |
| ttl_hours | float | 168.0 | 全局保留時長（小時，0 = 永不清理） |
| self_echo | string | bot | 入站 bot 回聲（`self.user_id == user_id`，如 OneBot `report-self-message`）處理：`bot` = 記為 bot 並標記 `meta.self_echo`；`skip` = 不記錄；`user` = 記為 user（旧行為） |

> 保留策略的風險與審計見 [會話收件箱](../advanced/transcript.md)；歸因字段（`sender` / `meta`）與出站歸屬（`meta.module`）同見該文件。

## 事件日誌配置（records）

```toml
[ErisPulse.records]
enabled = true
api = true
connection = true
events = true
meta_events = false
max_rows = 5000
ttl_hours = 72.0
```

| 配置項目 | 類型 | 預設值 | 說明 |
|---------|------|---------|------|
| enabled | boolean | true | 事件日誌總開關（關閉後 API / 連接 / 入站事件均不寫入資料庫） |
| api | boolean | true | 適配器 API 呼叫記錄（動作 / 狀態 / 耗時 / 脫敏參數摘要） |
| connection | boolean | true | 連接狀態記錄（適配器與 Bot 上下線、WebSocket 連線斷開） |
| events | boolean | true | 入站非訊息事件記錄（notice / request 等；訊息正文在收件箱） |
| meta_events | boolean | false | meta 心跳類事件歸檔（資料量大，預設關閉） |
| max_rows | int | 5000 | 全表保留行數上限（保留最新；0 = 不按筆數裁剪） |
| ttl_hours | float | 72.0 | 全局過期時長（小時，0 = 永不過期） |

> 表結構、脫敏契約與面板時間線對接見 [事件日誌](../advanced/records.md)。

## 國際化配置

```toml
[ErisPulse.i18n]
language = "auto"
```

| 配置項目 | 類型 | 預設值 | 說明 |
|---------|------|---------|------|
| language | string | auto | 框架內建文本的顯示語言。設為 `auto` 自動檢測系統語言，也可設為具體代碼：`zh-CN`、`zh-TW`、`en`、`ja`、`ru` |

## 模組配置

每個模組可以在配置檔案中定義自己的配置：

```toml
[MyModule]
api_url = "https://api.example.com"
timeout = 30
enabled = true
```

在模組中讀取和寫入配置：

```python
from ErisPulse import sdk

# 讀取配置
config = sdk.config.getConfig("MyModule", {})
api_url = config.get("api_url", "https://default.api.com")

# 運行時寫入配置（延遲保存）
sdk.config.setConfig("MyModule.timeout", 60)

# 立即保存到檔案
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)
```

> `setConfig` 預設採用延遲寫入（約每 5 秒批量保存到檔案），設定 `immediate=True` 可立即持久化。配置變更會觸發 `config.set` 生命週期事件。

## 作用域配置（scope）

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

作用域宣告"**什麼範圍內生效**"——某平台 / Bot / 會話裡哪些模組可用（① 模組維度）、
某用戶 / 群 / Bot / 適配器的事件收不收（② 身份維度）、
模組能發起哪些出站調用（③ 出站維度）：

```toml
[ErisPulse.scope]
default_allow = true        # 全局兜底（false = 隱式拒絕嚴格模式；不影響出站維度）
cache_size = 1024           # LRU 快取大小

# ① 模組維度（優先級：會話 > Bot > 平台；條目支援精確 / glob / re: 正則）
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# 子級綁定寫 merge = true 時與低優先級逐條目並集（預設整體覆蓋）
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② 身份維度（優先級：用戶 > 會話 > Bot > 適配器；每級只寫 allow 或 deny 之一）
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # 該平台所有事件在入口丟棄
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # 用戶鍵支援 glob / re: 正則
deny = ["u_bad", "spam_*"]

# ③ 出站維度（預設全允許；規則為內聯表，條目支援精確 / glob / re: 正則）
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # 全禁發送
api = { allow = ["get_*"] }               # 僅允許查詢類標準 API
request = { deny = true }                 # 禁止處理請求
```

| 配置項目 | 類型 | 說明 |
|---------|------|------|
| `scope.default_allow` | boolean | 全局兜底：模組/身份未命中規則的放行/拒絕（`true`） |
| `scope.cache_size` | integer | LRU 快取大小（預設 1024） |
| `scope.platforms / bots / sessions` | table | ① 模組三級綁定：`{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② 身份四級綁定：`{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<動作>` | table | ③ 出站規則：`{allow=[...], deny=true|[...]}`（動作取 send / api / request） |

> 詳解與運行時 API（維度化 `sdk.scope.set_module()` / `set_identity()` /
> `set_action()`，判定 `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`，
> 以及字典式兜底 `get()` / `set()` / `delete()`）詳見[作用域（scope）](../advanced/scope.md)。

## 統一事件覆寫配置（event.overrides）

統一覆寫系統：按**事件類型**覆寫任意模組處理器的行為，無需修改模組程式碼。  
OneBot12 標準類型（meta / message / notice / request）與擴展類型（command）  
各自擁有專屬的可覆寫參數：

```toml
[ErisPulse.event.overrides]

# message：文本觸發條件（與程式碼內條件 AND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "閒聊*"

# notice / request / meta：detail_type 白名單（項目支援精確 / glob / re: 正則）
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command（擴展類型）：實現參數覆寫（使用者優先；禁用統一走 acl deny）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # 覆寫為僅框架主人（false 則放開開發者的主人限制）
hidden = true               # 幫助列表中隱藏
aliases = ["rs"]            # 生效別名

# acl（command 專屬）：命令使用者黑白名單（命令名與使用者標識項目均支援精確 / glob / re: 正則）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]  # 使用者標識 "platform:user_id"，glob 如 onebot11:u_vip*
deny = ["onebot11:u_bad"]

# ACL 兜底：未配置 ACL 的命令放行（true）/ 嚴格拒絕（false）
acl_default_allow = true
```

| 配置項目 | 類型 | 說明 |
|---------|------|------|
| `event.overrides.message.<module>` | table | 文本條件：`{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | 模組級參數覆寫（`hidden = true` 等標量） |
| `event.overrides.command.<module>.<command>` | table | 命令級覆寫（命令級優先） |
| `event.overrides.acl.<命令名>` | table | 使用者黑白名單：`{allow=[...], deny=[...]}`（使用者標識項目支援精確 / glob / `re:` 正則） |
| `event.overrides.acl_default_allow` | boolean | ACL 兜底：未配置 ACL 的命令放行（`true`）/ 嚴格拒絕（`false`） |

> 運行時 API（`from ErisPulse.Core.Event import overrides` 後按類型子命名空間呼叫  
> `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` 等，  
> 或經 `sdk.Event.overrides` 訪問）  
> 請參閱 [事件處理入門 · 事件覆寫](../getting-started/event-handling.md#事件覆寫不改模組代碼覆寫任意事件類型的行為)。



### 部署指南

# 部署指南

> [!TIP]
> **什麼時候需要讀這篇**：機器人要長期掛著跑時——Docker 部署、systemd / Supervisor 行程守護、反向代理與 SSL、備份與升級都在這裡。本地開發除錯階段不需要則跳過。

機器人開發完只是開始。這篇涵蓋將它穩定掛在伺服器上所需的三種部署方式（Docker / systemd / Supervisor），以及反向代理、安全強化與備份。

## Docker 部署（推薦）

ErisPulse 提供官方 Docker 映像，內建 ErisPulse 框架與 Dashboard 管理面板，支援 `linux/amd64` 和 `linux/arm64` 架構。

### 快速啟動

```bash
# 拉取映像
docker pull erispulse/erispulse:latest

# 下載 docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# 設定 Dashboard 登入權杖並啟動
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

啟動後存取 `http://localhost:8000/Dashboard`，使用設定的權杖作為密碼登入。

### 國內映像加速

如果 Docker Hub 無法存取，可以使用 GitHub Container Registry 拉取映像：

```bash
docker pull ghcr.io/erispulse/erispulse:latest
```

使用 ghcr.io 映像時，需要修改 `docker-compose.yml` 中的 image：

```yaml
services:
  erispulse:
    image: ghcr.io/erispulse/erispulse:latest
```

### docker-compose.yml

```yaml
services:
  erispulse:
    image: erispulse/erispulse:${ERISPULSE_TAG:-latest}
    container_name: ${CONTAINER_NAME:-erispulse}
    ports:
      - "${ERISPULSE_PORT:-8000}:8000"
    volumes:
      - ./config:/app/config
      # 持久化 Python 套件目錄
      - ./config/.packages:/usr/local/lib/python3.13/site-packages
    environment:
      - TZ=${TZ:-Asia/Shanghai}
      - LANG=${LANG:-en_US.UTF-8}
      - ERISPULSE_LANG=${ERISPULSE_LANG:-}
      - ERISPULSE_DASHBOARD_TOKEN=${ERISPULSE_DASHBOARD_TOKEN:-}
    init: true
    # 優雅停機由框架內訊號處理完成（SIGTERM），此處僅控制寬限時長
    stop_grace_period: 30s
    restart: on-failure:5
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/ping')"]
      interval: 30s
      timeout: 5s
      start_period: 20s
      retries: 3
```

> 以上與儲存庫根目錄的 [docker-compose.yml](https://github.com/ErisPulse/ErisPulse/blob/main/docker-compose.yml) 保持一致（儲存庫版本開頭另有映像加速與環境變數說明註解），建議直接下載使用。

### 環境變數

| 變數 | 預設值 | 說明 |
|------|--------|------|
| `ERISPULSE_PORT` | `8000` | Dashboard 連接埠映射 |
| `ERISPULSE_TAG` | `latest` | 映像 tag（如需鎖定版本可設為具體版本號） |
| `CONTAINER_NAME` | `erispulse` | 容器名稱（多實例部署時區分實例） |
| `ERISPULSE_DASHBOARD_TOKEN` | 自動產生 | Dashboard 登入權杖（強烈建議設定） |
| `TZ` | `Asia/Shanghai` | 時區 |
| `LANG` | `en_US.UTF-8` | 系統語言，自動偵測啟動介面語言 |
| `ERISPULSE_LANG` | 空 | 強制啟動介面語言：`zh` / `zh_TW` / `en` / `ja` / `ru`（覆蓋 `LANG`） |

### 資料持久化

`./config` 目錄掛載了設定檔與資料庫，包含：

- `config/config.toml` — 設定檔
- `config/config.db` — SQLite 儲存資料庫
- `config/.packages` — Python site-packages 持久化磁碟區，儲存框架、配接器和已安裝模組（首次啟動時由進入點從映像內建備份自動初始化，之後的模組安裝與框架熱更新均寫入此目錄）

> **框架升級（含 pre/rc）與映像自我修復**：進入點會在每次容器啟動時做核心套件完整性自我檢查，
> 損壞時按「使用者已安裝版本優先」原則修復——持久化磁碟區內顯式安裝/升級的版本
> （如 Dashboard 安裝的 pre 版本）會從 PyPI **重新安裝同版本**，絕不靜默回退到
> 映像內建版本。因此 Dashboard 升級框架後，無論容器重新啟動多少次都應保持目標版本。

## Dashboard 管理面板

ErisPulse Docker 映像內建 Dashboard 模組，提供 Web 視覺化管理介面。

### 功能概覽

| 功能 | 說明 |
|------|------|
| 儀表板 | 系統概覽、CPU/記憶體監控、執行時長、事件統計 |
| 機器人管理 | 檢視各平台機器人的線上狀態與資訊 |
| 事件檢視 | 即時事件流，支援依類型和平台篩選 |
| 日誌檢視 | 依模組和等級篩選的日誌檢視器 |
| 模組管理 | 檢視、載入、解除安裝已安裝的模組和配接器 |
| 模組商店 | 瀏覽遠端可用套件並一鍵安裝 |
| 設定編輯 | 線上編輯 `config.toml` |
| 儲存管理 | 瀏覽和編輯 Key-Value 儲存資料 |
| 備份 | 匯出/匯入設定和儲存資料 |
| 稽核日誌 | 記錄所有管理操作 |

### 透過 Dashboard 安裝模組

Dashboard 整合了模組商店功能，你可以：

1. **從商店安裝**：瀏覽遠端模組清單，選擇需要的模組一鍵安裝
2. **上傳本機套件**：直接上傳 `.whl` 或 `.zip` 檔案進行安裝，方便測試個人開發的模組

> **模組開發者的快速測試流程**：使用 Docker 部署後，在 Dashboard 中透過「上傳本機套件」功能直接上傳你建置的 `.whl` 檔案進行測試，無需手動操作容器。

## 行程監督與硬重啟

ErisPulse 的硬重啟（`sdk.hard_restart()`）依賴**外部監督者**在行程結束代碼為 42 時重新啟動行程——SDK 自身不會啟動新行程。正式環境務必設定監督者，否則硬重啟後行程不會自動恢復：

- Docker：官方 compose 使用 `restart: on-failure:5`——非零結束代碼即重新啟動（覆蓋硬重啟的結束代碼 42），連續 5 次上限以防無限迴圈；需要不限次數可自行改為 `unless-stopped`
- systemd：`Restart=on-failure` + `RestartForceExitStatus=42`
- PM2 / supervisord：將 42 加入可重新啟動的結束代碼
- 純 Python 自訂監督者：以迴圈呼叫 `Popen` + 偵測 `returncode == 42`

各監督者的完整設定範例與結束代碼 42 契約說明見 [啟動流程 → 監督者指南](../advanced/startup.md#監督者指南)。

### 容器內重啟（PID 1 實例）

> 本節特性需要 ErisPulse **2.12+**。

框架作為容器主行程（PID 1）執行時，`epsdk restart` **不會**終止行程後重新啟動——終止 PID 1 即容器結束。此時改為向框架行程傳送 `SIGUSR1`，框架在行程內完成元件級軟重啟（`sdk.restart()`）：`ep i <套件>` 新安裝的配接器與升級後的模組程式碼即刻熱重載生效。

- 需要整個行程重啟（框架自身更新、結構性設定變更）時，重新啟動容器：`docker restart <容器>`
- `epsdk stop` 對 PID 1 實例仍是終止語義——容器隨之停止（配合 `restart` 策略決定是否自動啟動）

## 健康檢查

SDK 內建健康檢查端點：

```bash
# 健康檢查
curl http://localhost:8000/health
```

官方 docker-compose.yml 已內建以下健康檢查；自行撰寫 compose 檔案時可參考：

```yaml
services:
  erispulse:
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/ping')"]
      interval: 30s
      timeout: 5s
      start_period: 20s
      retries: 3
```

## 反向代理

如果需要透過 Nginx 等反向代理公開 Dashboard：

```nginx
server {
    listen 80;
    server_name bot.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    # WebSocket 支援（Dashboard 即時事件流需要）
    location /Dashboard/ws {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

SSL 可使用 Let's Encrypt：

```bash
sudo certbot --nginx -d bot.example.com
```

## 手動部署（pip）

如果不使用 Docker，也可以手動部署。

### 正式環境設定

```toml
# config/config.toml

[ErisPulse.server]
host = "0.0.0.0"
port = 8000

[ErisPulse.logger]
level = "INFO"
log_files = ["app.log"]
memory_limit = 5000

[ErisPulse.framework]
enable_lazy_loading = true
```

### systemd (Linux)

建立 `/etc/systemd/system/erispulse-bot.service`：

```ini
[Unit]
Description=ErisPulse Bot
After=network.target

[Service]
Type=simple
User=bot
WorkingDirectory=/opt/erispulse-bot
ExecStart=/opt/erispulse-bot/venv/bin/epsdk run main.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

管理：

```bash
sudo systemctl daemon-reload
sudo systemctl start erispulse-bot
sudo systemctl enable erispulse-bot
sudo journalctl -u erispulse-bot -f
```

### Supervisor

建立 `/etc/supervisor/conf.d/erispulse-bot.conf`：

```ini
[program:erispulse-bot]
command=/opt/erispulse-bot/venv/bin/python -m ErisPulse run main.py
directory=/opt/erispulse-bot
user=bot
autostart=true
autorestart=true
stderr_logfile=/var/log/erispulse-bot/err.log
stdout_logfile=/var/log/erispulse-bot/out.log
```

### uv tool 分離部署（CLI 與專案環境隔離）

`uv tool install` 會將 `epsdk` 安裝為**獨立的工具環境**，CLI 自身與專案相依套件徹底隔離：升級 CLI 不會動到專案 `.venv`，專案相依套件的變動也不會影響 CLI。

```bash
# 1. 全域安裝 CLI（自動提供 epsdk / ep 指令）
uv tool install ErisPulse

# 2. 專案內只放機器人相依套件（.venv 由 uv 管理）
cd /opt/erispulse-bot
uv add erispulse ErisPulse-Adapter-Yunhu   # 視需要追加配接器

# 3. 以 CLI 執行（自動偵測並使用專案 .venv 中的直譯器）
epsdk run main.py
```

行為重點：

- `epsdk run` 的目標直譯器解析順序：`ERISPULSE_PYTHON` 環境變數 → 專案 `.venv` → 目前直譯器；工具環境本身只承載 CLI，元件（配接器/模組）應裝進專案 `.venv`
- `epsdk install` / `uninstall` / `upgrade` / `list` 同樣作用於專案 `.venv`，不會污染工具環境
- 升級 CLI：`uv tool upgrade ErisPulse`（或直接 `epsdk self-update`，uv tool 環境下會自動改走 `uv tool upgrade`）；升級專案相依套件：在專案目錄執行 `uv sync` / `uv add`，兩者互不影響
- 伺服器情境下工具環境由 uv 統一管理（以 `uv tool list` 檢視、`uv tool upgrade --all` 批次升級），無需手動維護全域 pip 套件
- 若在沒有專案的目錄中以 `uv run epsdk ...` 執行，會落入**一次性隔離環境**（安裝的元件不會持久化）；在伺服器上請一律直接呼叫 `epsdk`，或先 `cd` 進入專案目錄

## 安全建議

1. **設定 Dashboard 權杖**：使用強隨機權杖，不要使用預設值
2. **不要將連接埠暴露到公網**：除非使用反向代理 + SSL，否則將 Dashboard 連接埠限制在內網
3. **保護資料目錄**：`config/` 目錄包含設定和資料庫，設定適當的檔案權限
4. **定期更新**：使用 `epsdk self-update` 或拉取最新 Docker 映像
5. **不要以 root 執行**：手動部署時建立專用使用者
6. **使用 Docker 重啟策略**：官方 compose 的 `restart: on-failure:5` 已確保異常退出（含硬重啟退出碼 42）後自動重啟
7. **關閉 API 文件端點**：`/docs`、`/redoc`、`/openapi.json` 預設開啟且無鑑權，公網部署時呼叫 `router.disable_docs()` 關閉
8. **Webhook 驗簽**：鷹架產生的 `verify_request` 預設放行，接入公網回呼前必須實現簽章/權杖校驗
9. **安全模型邊界**：主人/作用域體系約束的是平台側使用者；已載入模組視為可信程式碼（scope 未設定預設允許、模組可註冊 provider），不要載入來路不明的模組

## 多實例部署

運行多個機器人實例時：

1. 每個實例使用獨立的專案目錄和 `docker-compose.yml`
2. 使用不同的連接埠：`ERISPULSE_PORT=8001`
3. 使用不同的容器名稱：`container_name: erispulse-bot2`

> **儲存後端注意**：實例間互不共享狀態（會話收件匣 / 對話檢查點 / 命令冷卻均為實例記憶體狀態）。
> 預設 SQLite 為單一檔案後端，**不可**被多實例同時開啟；實例各自的 `config/` 目錄必須獨立，
> 切換 mysql / postgres 也只是各自獨立的資料庫——當前版本不支援多實例協作（共享會話/負載分擔），
> 同群多實例會各自獨立回應，需在平台側或業務側自行去重。

## 更新與維護

### Docker 方式

```bash
# 拉取最新映像
docker compose pull

# 重新啟動以使用新映像
docker compose up -d
```

### pip 方式

```bash
epsdk self-update
epsdk upgrade
```

### uv tool 方式

```bash
# 升級 CLI 工具環境
uv tool upgrade ErisPulse

# 升級專案相依套件（於專案目錄內執行）
uv sync
```

### 執行時熱重載伺服器設定

修改監聽位址 / 連接埠 / SSL 憑證後無需重啟行程，在任意協程中呼叫 `router.reload()`：

```python
await sdk.router.reload(port=9000)                                # 換連接埠
await sdk.router.reload(ssl_cert=new_pem, ssl_key=new_key)        # 熱更換憑證（憑證續期情境）
await sdk.router.reload(host="0.0.0.0", port=9000)                # 預設參數沿用目前設定
```

- 重複使用同一個 FastAPI 應用程式，模組註冊的 HTTP / WebSocket / SSE 路由全部保留
- 先驗證新設定（憑證可建構、連接埠可用）再切換；失敗時以舊設定恢復服務並回傳 `False`，
  保證回傳 `False` = 舊服務保持可用
- 伺服器未執行時回傳 `False`（首次啟動請使用 `sdk.router.start()`）

### 備份

定期備份 `config/` 目錄：

```bash
# Docker 部署
tar czf erispulse-backup-$(date +%Y%m%d).tar.gz config/

# 或在 Dashboard 中使用「備份」功能匯出
```



=====
开发者指南
=====


### 开发者指南总览

# 開發者指南

> [!TIP]
> **什麼時候需要閱讀本文**：當你準備為 ErisPulse 開發擴展時——為機器人增加功能（模組）、接入新平台（適配器）、連接新的儲存後端（驅動）或為 `epsdk` 增加子命令（CLI 擴展）——時。如果你只想使用機器人，則跳過本文，直接閱讀[快速開始](../quick-start.md)。

從這裡找到你的開發路徑：**模組開發**讓你透過命令、訊息處理器擴展機器人的功能；**適配器開發**讓機器人連接到新的訊息平台；**驅動開發**讓 `sdk.storage` 支援你的資料庫；**CLI 擴展開發**讓 `epsdk` 支援你的子命令。這四條路徑都涵蓋了從建立專案到測試、發布的完整流程。

## 內容列表

### 模組開發

1. [模組開發入門](modules/getting-started.md) - 創建第一個模組
2. [模組核心概念](modules/core-concepts.md) - 模組的核心概念和架構
3. [Event 包裝類詳解](modules/event-wrapper.md) - Event 對象的完整說明
4. [模組最佳實踐](modules/best-practices.md) - 開發高品質模組的建議
5. [數據模型層（ORM）](orm.md) - 模組開發進階：宣告式模型、自動建表與增刪改查

### 適配器開發

1. [適配器開發入門](adapters/getting-started.md) - 創建第一個適配器
2. [適配器核心概念](adapters/core-concepts.md) - 適配器的核心概念（含 start() 兩種寫法與 PollingAdapter / WebhookAdapter 連接模式基類）
3. [SendDSL 詳解](adapters/send-dsl.md) - Send 消息發送 DSL 的完整說明
4. [事件轉換器](adapters/converter.md) - 實現事件轉換器
5. [適配器最佳實踐](adapters/best-practices.md) - 開發高品質適配器的建議

### 存儲驅動開發

1. [存儲驅動開發入門](drivers/getting-started.md) - 從模板到裝包即註冊、改配置即啟用
2. [驅動核心概念](drivers/core-concepts.md) - 注冊與發現、四件套宣告契約、方言與執行漏斗
3. [驅動最佳實踐](drivers/best-practices.md) - 離線測試、真機驗證、依賴區間與發布

### CLI 扩展开发

1. [CLI 扩展开发入门](cli/getting-started.md) - 从模板到 `epsdk <你的命令>`
2. [CLI 扩展核心概念](cli/core-concepts.md) - Command 契约、category 分组、入口点发现、软依赖与 i18n
3. [CLI 扩展最佳实践](cli/best-practices.md) - 命令兼容、离线测试与发布

### 測試與排查

1. [模組測試（ErisPulse-Testing）](testing.md) - TestBot、事件工廠與斷言面

### 通用規範

1. [配置與 UI 元數據](configuration.md) - 宣告式配置：widget / 條件顯隱 / 值形態 / 兼容性契約（適配器與模組通用）

### 發布指南

- [發布與模組商店指南](publishing.md) - 將你的作品發布到 PyPI 和 ErisPulse 模組商店

## 開發準備

在開始開發之前，請確保你：

1. 閱讀了[基礎概念](../getting-started/basic-concepts.md)
2. 熟悉了[事件處理](../getting-started/event-handling.md)
3. 安裝了開發環境（Python >= 3.11）
4. 安裝了 ErisPulse SDK

## 開發類型選擇

根據你的需求選擇合適的開發類型：

| 開發類型 | 適用場景 | 入門指南 |
|---------|---------|---------|
| **模組開發** | 擴展機器人功能、實現業務邏輯、提供命令和訊息處理 | [模組開發入門](modules/getting-started.md) |
| **適配器開發** | 連接新的訊息平台、實現跨平台通信、提供平台特定功能 | [適配器開發入門](adapters/getting-started.md) |
| **儲存驅動開發** | 接入新的儲存後端，讓 `sdk.storage` 支援你的資料庫、業務程式碼零修改 | [儲存驅動開發入門](drivers/getting-started.md) |
| **CLI 扩展开发** | 為 `epsdk` 加入子命令：專案運維、腳手架、診斷、發布工具 | [CLI 扩展开发入門](cli/getting-started.md) |

> 擴展機器人功能（命令、訊息處理）選**模組開發**；連接新訊息平台選**適配器開發**；更換資料儲存位置選**儲存驅動開發**；為命令列工具增加功能選**CLI 扩展开发**。驅動是 I/O 實現後端，業務能力是模組，兩者不互相替代。

## 開發工具

### 項目模板

ErisPulse 提供了腳手架模板倉（含骨架、離線測試與 CI 門禁，可直接用作 GitHub template）：

- [ErisPulse-ModuleTemplate](https://github.com/ErisPulse/ErisPulse-ModuleTemplate) - 模塊腳手架
- [ErisPulse-AdapterTemplate](https://github.com/ErisPulse/ErisPulse-AdapterTemplate) - 适配器腳手架
- [ErisPulse-StorageDriverTemplate](https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate) - 存儲驅動腳手架
- [ErisPulse-CliTemplate](https://github.com/ErisPulse/ErisPulse-CliTemplate) - CLI 扩展腳手架

另有示例項目作為參考：

- [模塊示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module) - 模塊的完整項目結構（命令 / 配置 / ORM / 依賴注入）
- [Web 能力示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-web) - 路由裝飾器 / 中間件 / WebSocket 鈎子 / router.app 逃生艙
- [交互進階示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-interactive) - 消息事務與回執 / ORM 聯合唯一與事務 / 請求審批 / 發送鏈
- [運維治理示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-ops) - 線程任務歸屬 / 延遲任務 / 內存體檢 / 隱私開關
- [适配器示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter) - 适配器的完整項目結構（另有 [輪詢](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-polling) / [Webhook](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-webhook) / [按帳戶連接](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-account) 變體）

### 開發模式

使用熱重載模式進行開發，代碼修改後自動重載：

```bash
epsdk run main.py --reload
```

### 調試技巧

在 `config/config.toml` 中啟用 DEBUG 或 TRACE 級別日誌：

```toml
[ErisPulse.logger]
# DEBUG: 輸出模塊加載、路由註冊等開發調試信息
# TRACE: 最低級別，輸出事件分發、存儲寫入、懶加載等框架內部詳細流程
level = "DEBUG"
```

## 發布你的模組

完整的發布流程請參考 [發布與模組商店指南](publishing.md)，包括 PyPI 發布步驟、ErisPulse 模組商店提交流程等。

## 相關文件

- [標準規範](../standards/) - 確保相容性的技術標準
- [平台特性指南](../platform-guide/) - 了解各平台配接器的特性



====
模块开发
====


模块开发
----


### 模块开发入门

# 模組開發入門

> [!NOTE]
> **L1 核心必讀**——首頁「閱讀路徑」中的五篇核心文件之一，模組開發必備。

跟著這篇走完，你會得到一個能響應 `/hello` 命令的可執行模組，並了解模組的專案結構、註冊方式與載入 / 卸載鉤子——後續所有模組文件都建立在這套骨架上。

## 項目結構

一個標準的模組結構：

```
MyModule/
├── pyproject.toml
├── README.md
├── LICENSE
└── MyModule/
    ├── __init__.py
    └── Core.py
```

## pyproject.toml 配置

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "模組功能描述"
readme = "README.md"
requires-python = ">=3.11"
license = { file = "LICENSE" }
authors = [ { name = "yourname", email = "your@mail.com" } ]
dependencies = []

[project.urls]
"homepage" = "https://github.com/yourname/MyModule"

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

## __init__.py

```python
from .Core import Main
```

## Core.py - 基礎模組

```python
from ErisPulse import sdk
# 推薦根導入（2.10+）：常用符號直接從根包導入，深路徑仍相容
from ErisPulse import BaseModule, command

class Main(BaseModule):
    def __init__(self, sdk):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")
        self.storage = sdk.storage
    
    @staticmethod
    def get_load_strategy():
        """返回模組加載策略"""
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(
            lazy_load=True,
            priority=0,
            depends=[],  # 可選：依賴的其他模組列表
            # 可選：事件驅動懶激活——聲明觸發器，首個匹配事件/命令到達時自動加載
            # activate_on=[{"command": {"name": "hello", "help": "發送問候"}}],
        )
    
    async def on_load(self, event):
        """模組加載時調用"""
        @command("hello", help="發送問候")
        async def hello_command(event):
            name = event.get_user_nickname() or "朋友"
            await event.reply(f"你好，{name}！")
        
        self.logger.info("模組已加載")
    
    async def on_unload(self, event):
        """模組卸載時調用"""
        self.logger.info("模組已卸載")
```

> **配置讀取**：上面的基礎範例未使用配置。需要讀取配置時，推薦聲明嵌套的 `ConfigClass` 並透過 `self.cfg` 即時讀取（見 [模組核心概念](core-concepts.md#宣告式配置推薦)）。手動呼叫 `_load_config()` 的舊寫法已廢棄。

## 測試模組

### 本地測試

```bash
# 在專案目錄安裝模組
epsdk install ./MyModule

# 運行專案
epsdk run main.py --reload
```

### 測試命令

發送命令測試：

```
/hello
```

## 核心概念

### BaseModule 基類

所有模組必須繼承 `BaseModule`，提供以下方法：

| 方法 | 說明 | 必須 |
|------|------|------|
| `__init__(self, sdk)` | 建構函數（框架傳入 `sdk` 實例） | 否 |
| `get_load_strategy()` | 返回載入策略 | 否 |
| `get_meta()` | 返回模組介紹元資訊（可選） | 否 |
| `on_load(self, event)` | 模組載入時調用 | 是 |
| `on_unload(self, event)` | 模組卸載時調用 | 是 |

### 模組介紹 meta

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

透過 `get_meta()` 聲明模組的介紹元資訊（這個模組是用來做什麼的、屬於哪一類等）。  
元資訊是模組的**通用介紹資料**，供 help 模組、Dashboard 模組列表、模組商店等各類介面/生態模組消費。

與 `get_load_strategy()` 返回 `ModuleLoadStrategy` 一致，**推薦返回 `ModuleMeta` 配置類實例**（屬性鍵入、IDE 自動補全），也兼容直接返回 dict：

```python
class MyModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="天氣",               # 顯示名（預設註冊名）
            description="查詢城市天氣",  # 模組簡介
            version="1.0.0",
            author="ErisDev",
            group="工具",               # 功能分組
            tags=["天氣", "查詢"],
        )
```

相容寫法（dict）：

```python
class MyModule(BaseModule):
    @staticmethod
    def get_meta() -> dict:
        return {
            "name": "天氣",
            "description": "查詢城市天氣",
            "version": "1.0.0",
            "author": "ErisDev",
            "group": "工具",
            "tags": ["天氣", "查詢"],
        }
```

- `module.get_meta("MyModule")` 讀取已解析的元資訊（類宣告 > 註冊 info，自動補全該模組的指令名）。
- `module.get_commands_overview()` 聚合「模組 meta + 其註冊的指令（別名/分組/幫助）」，按模組組織的指令總覽。
- 指令歸屬模組透過 `cmd_info["owner"]` 獲取（註冊時由上下文系統自動注入）。

#### meta 字段的 i18n 支援

元資訊字段值可用純字串，或 i18n 字典 `{"i18n": "key.path", "default": "兜底文本"}`（與設定 `description` 約定一致）。  
翻譯鍵透過 `I18nClass` 聲明註冊，`module.get_meta()` 讀取時自動解析為當前語言文本：

```python
class MyModule(BaseModule):
    class I18nClass(BaseI18n):
        meta_description: I18nKey = I18nKey(
            default="Weather lookup",
            zh_CN="查詢城市天氣",
            en="Weather lookup",
        )

    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="天氣",
            description={"i18n": "MyModule.meta_description", "default": "Weather lookup"},
        )
```

### SDK 對象

透過 `sdk` 對象存取核心功能：

```python
from ErisPulse import sdk

sdk.storage    # 存儲系統
sdk.config     # 配置系統
sdk.logger     # 日誌系統
sdk.adapter    # 適配器系統
sdk.router     # 路由系統
sdk.lifecycle  # 生命週期系統
```

### 附件直取與檔案動作

> [!NOTE]
> 本特性需要 ErisPulse **2.13.0+**。

事件中的媒體段（圖片 / 語音 / 影片 / 檔案）經 Event 包裝類直取，框架逐段解析為 `ep:` 規範資源（內容尋址儲存）：

```python
# 取當前訊息全部附件（data 字節載荷）；結果按事件實例快取，重複呼叫不重複下載
attachments = await event.get_files()
# 取首個附件（無附件時返回 None），與 get_files() 共享同一份解析快取
first = await event.get_file()
if first is not None:
    # 每項恒含 segment_type / name / file_id（ep: 規範 id）/ sha256 / size
    # 回發 ep: 資源：Send.Image 經框架檔案映射歸一為本地資源後交適配器上傳
    await event.send_chain().Image(first["file_id"])
```

- `type` 取 `data`（字節）/ `path`（本機路徑）/ `url`（平台源 URL）/ `ref`（僅 id 與元數據），預設 `data`。
- `ErisPulse.file.inbound_pin = true` 時事件構造即背景預取，直取優先複用預取結果；預設關閉，消費時按需解析。
- 檔案動作 `upload_file` / `get_file` 由適配器 `Api` 提供：適配器無原生檔案能力時返回 `10002`，框架預設檔案後端（`sdk.file`）兜底儲存與解析。`[ErisPulse.file]` 設定節詳見 [設定指南](../../user-guide/configuration.md)。



### 模块核心概念

# 模組核心概念

> [!NOTE]
> **L1 核心必讀**——首頁「閱讀路徑」中的五篇核心文件之一，模組開發必備。


這篇講清模組從載入到卸載的完整生命週期、宣告式設定與儲存的用法——哪些事框架自動替你做、你只需要寫什麼，看完就有數。

## 模組生命週期

### 載入策略

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        """返回模組載入策略"""
        return ModuleLoadStrategy(
            lazy_load=True,   # 懶載入還是立即載入
            priority=0,       # 載入優先級（數值越大越先載入）
            depends=["OtherModule"]  # 可選：宣告依賴的其他模組
        )
```

> `depends` 宣告的模組如果未註冊，當前模組將被跳過並記錄警告。載入順序由拓撲排序決定，同層級按 `priority` 降序。

> [!NOTE]
> **級聯卸載 / 級聯重載**（ErisPulse **2.8.0+**）：卸載被其它模組依賴的模組時，依賴它的模組會**先被級聯卸載**（日誌說明級聯鏈）；熱重載任意模組（本地外掛 / 執行時註冊 / PyPI 安裝包）時，依賴它的模組同樣**級聯重載**，避免依賴者持有失效實例參考繼續執行。宣告循環依賴會在載入時以 `RuntimeError` 拒絕。
>
> **reload 即全量重載**（ErisPulse **2.11.0+**）：`reload()` 預設按頂層套件名清理 import 快取並重導依賴者程式碼，卸載前自動語法預檢（失敗拒絕卸載、舊實例繼續服務），成功後核對程式碼身分（假重載告警 / `stale` 標記）；load 失敗現場可經 `sdk.module.last_error(名字)` 直接查詢（含 traceback）。

### on_load 方法

模組載入時呼叫，用於初始化資源和註冊事件處理器：

```python
async def on_load(self, event):
    # 註冊事件處理器
    @command("hello", help="問候命令")
    async def hello_handler(event):
        await event.reply("你好！")
    
    # 使用 SDK 內建 HTTP 用戶端（自動管理連線池，無需手動建立 session）
    # 透過 sdk.client 即可發送請求
```

### on_unload 方法

模組卸載時呼叫，用於清理資源：

```python
async def on_unload(self, event):
    # 清理自訂資源
    # sdk.client 由框架管理，無需手動關閉
    
    # 取消事件處理器（框架會自動處理）
    self.logger.info("模組已卸載")
```

> 背景任務的建立與清理（`self.spawn()` / 框架兜底取消）詳見 [生命週期管理](../../advanced/lifecycle.md#背景任務歸屬與自動取消)。

### on_before_unload 方法

> [!NOTE]
> 本鉤子需要 ErisPulse **2.11.0+**。

卸載流水線**第一步**（先於 `on_unload` 與資源回收）觸發的可選鉤子——此時模組的一切
資源仍然完好，適合在卸載 / 歸眠 / 重載前把狀態保存到 `sdk.storage`，下次 `on_load`
恢復（懶載入休眠的狀態接續即基於此）：

```python
async def on_before_unload(self, event):
    # event["reason"] 標註來意：unload / reload / disable / cascade / dormant
    if event["reason"] in ("reload", "dormant"):
        await self.state.aset("snapshot", self.collect_state())
```

鉤子失敗僅告警，不阻塞卸載流程；未宣告該鉤子的模組行為不變。歸眠 / 喚醒語義詳見
[懶載入休眠](../../advanced/lazy-loading.md#懶載入休眠dormant_after)。

### 卸載與徹底卸載（purge）

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

`unload()` 預設只**取消載入**（卸載實例與資源），但保留註冊存根（模組類別與元資訊）——模組仍可被 discover 重新發現、`load()` 重新實例化，無需重新 `register()`。

當需要**徹底卸載**（釋放模組類別參考、清理 `sys.modules`，讓外掛及其獨占依賴可被 GC 回收）時，傳入 `purge=True`：

```python
# 只取消載入：保留註冊存根，可隨時重新 load()
await sdk.module.unload("MyModule")

# 徹底卸載：刪除註冊存根 + 清理 sys.modules（外掛來源）
await sdk.module.unload("MyModule", purge=True)
```

| 語義 | `unload()` 預設 | `unload(purge=True)` |
|------|-----------------|----------------------|
| 卸載實例與資源（事件/task/路由/lifecycle/i18n） | ✅ | ✅ |
| 保留註冊存根（模組類別與元資訊） | ✅ | ❌ 刪除 |
| 清理 `sys.modules`（僅外掛資料夾來源） | ❌ | ✅ |
| 模組類別可被 GC 回收 | ❌ | ✅ |
| 重新載入 | `load()` 直接可用 | 需先 `register()` + `load()` |

> `purge=True` 時級聯卸載的依賴者同樣被 purge；卸載後框架會 `gc.collect()` 並檢查模組類別/實例是否可回收，殘留參考會在日誌中告警（含參考方，DEBUG 級）。

### 生命週期全景

把上面的方法串起來，框架在載入與卸載一個模組時，**在背後為你做的全部事情**：

```mermaid
flowchart TD
    subgraph Load["載入（register → load）"]
        L1["register：登記模組類別與元資訊"] --> L2["依賴校驗<br/>缺失則跳過"]
        L2 --> L3["拓撲排序（Kahn + priority）"]
        L3 --> L4["owner 注入 current_owner"]
        L4 --> L5["產生設定範本 + 註冊 i18n 翻譯鍵"]
        L5 --> L6["實例化模組（注入 sdk）"]
        L6 --> L7["呼叫 on_load()"]
        L7 --> L8["掛載到 sdk 屬性 + emit module.load"]
    end

    subgraph Unload["卸載（unload）"]
        U1["呼叫 on_unload()"] --> U2["兜底取消背景任務（self.spawn 歸屬）"]
        U2 --> U3["清理 i18n 翻譯鍵"]
        U3 --> U4["移除路由 / 命令 / 事件處理器（按 owner）"]
        U4 --> U5["清理 lifecycle 鉤子（按 owner）"]
        U5 --> U6["移除 SDK 屬性 + 懶載入代理"]
        U6 --> U7["emit module.unload"]
    end

    Load --> Unload
```

**載入時框架幫你做了什麼**（你只需寫 `on_load`，其餘自動完成）：

| 環節 | 框架自動做的 |
|------|-------------|
| owner 注入 | 實例化期間用 `owner_scope` 包住模組名——你 `on_load` 裡註冊的命令/事件/鉤子/背景任務**自動歸屬本模組**，卸載時按 owner 一鍵清理 |
| 設定範本 | 宣告了 `ConfigClass` 的模組，框架自動產生/填充 `ErisPulse.<ModuleName>` 設定區段 |
| i18n 翻譯鍵 | 宣告了 `I18nClass` 的模組，翻譯鍵自動註冊（卸載時自動取消註冊） |
| 依賴拓撲 | 按 `depends` 宣告排序，確保被依賴模組先載入；循環依賴以 `RuntimeError` 拒絕 |
| SDK 掛載 | 實例化後掛到 `sdk.<ModuleName>`，你才能 `sdk.MyModule.xxx` 存取 |

**卸載時框架幫你清理的**（對應上面的 U1→U7）：`on_unload` 跑完後再兜底清理——背景任務強制取消（`self.spawn` 建立的，優雅收尾請在 `on_unload` 自行做）、i18n 鍵、路由、命令/事件處理器、lifecycle 鉤子，最後移除 SDK 屬性。`purge=True` 額外刪除註冊存根 + 清理 `sys.modules`。

> 這些自動清理就是「你只需寫 `on_load`/`on_unload`，不用手動 unregister」的底氣——框架用 owner 歸屬把「誰註冊的誰清理」做成了一鍵式。

## SDK 對象

### 訪問核心模組

```python
from ErisPulse import sdk

# 透過 sdk 對象存取所有核心模組
sdk.logger.info("日誌")
await sdk.storage.aset("key", "value")

# 模組自有小狀態（計數器/開關/上次執行時間）優先使用 self.state——
# 鍵自動帶 module.state.<模組名>. 前綴，模組卸載重載後仍在：
count = self.state.get("runs", 0) + 1
self.state.set("runs", count)            # 同步（任意上下文）
await self.state.aset("runs", count)     # 異步路徑
await self.state.aget("runs", 0)
config = sdk.config.getConfig("MyModule")
```

### 模組間通訊

```python
# 訪問其他模組
other_module = sdk.OtherModule
result = await other_module.some_method()
```

## 適配器發送方法查詢

由於新的標準規範要求使用重寫 `__getattr__` 方法來實現兜底發送機制，導致無法使用 `hasattr` 方法來檢查方法是否存在。從 `2.3.5` 開始，新增了查詢發送方法的功能。

### 列出支援的發送方法

```python
# 列出平台支援的所有發送方法
methods = sdk.adapter.list_sends("onebot11")
# 返回: ["Text", "Image", "Voice", "Markdown", ...]
```

### 取得方法詳細資訊

```python
# 取得某個方法的詳細資訊
info = sdk.adapter.send_info("onebot11", "Text")
# 返回:
# {
#     "name": "Text",
#     "parameters": [
#         {"name": "text", "type": "str", "default": null, "annotation": "str"}
#     ],
#     "return_type": "Awaitable[Any]",
#     "docstring": "發送文字訊息..."
# }
```

## 配置管理

### 聲明式配置（推薦）

從 v2.5.2 起，模組可透過 `ConfigClass` 聲明配置類，與適配器使用同一套配置 Schema 系統。配置透過 `self.cfg` 即時讀取，修改後立即生效：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_key: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_module.api_key", "default": "API 密鑰"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 1},
        },
    )
    timeout: int = field(
        default=30,
        metadata={
            "description": {"i18n": "my_module.timeout", "default": "超時時間（秒）"},
            "ui": {"widget": "number", "group": "advanced", "order": 2},
        },
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def __init__(self, sdk):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")

    async def on_load(self, event):
        self.logger.info("模組已載入")

    async def on_unload(self, event):
        pass

    async def do_something(self):
        cfg = self.cfg  # 即時讀取，類型安全
        api_key = cfg.api_key
        timeout = cfg.timeout
```

`BaseConfig` 是通用配置基類，適用於適配器、模組、外部專案等任何場景。配置欄位支援 i18n 多語言描述（詳見 [i18n 文檔](../../advanced/i18n.md#配置欄位多語言)）。

> [!NOTE]
> 模組（含適配器）的載入、卸載、啟停等生命週期由框架統一管理（`module manager` / `scope` 提供查詢與控制 API）。`ConfigClass` 只應承載業務參數，模組無需在內部再次嵌套判斷「自己要不要啟動」的邏輯。

配置 Schema 系統還支援（v2.8.0+，詳見 [適配器 core-concepts](../adapters/core-concepts.md#metadata-約定)）：

- **docstring 自動生成欄位描述**：未聲明 metadata `description` 時，自動從 docstring 的 `:ivar 字段: 說明` 或 `Attributes:` 段提取兜底
- **嵌套 dataclass 配置**：欄位類型為嵌套 dataclass 時，schema/模板/校驗遞迴處理，WebUI 渲染為嵌套分組
- **`example` 不落盤欄位**：`metadata={"example": True}` 的欄位不寫入 config.toml，僅記錄在 `config.full.example`（適合繁雜又很少觸碰的進階配置項目），使用者手動設定後正常持久化

### 配置熱更新（on_config_update）

模組與適配器實作 `on_config_update(old, new)` 方法後，框架在**本模組相關配置實際變化**
時自動路由呼叫（無需自行訂閱配置事件），改 token / 開關 / 限流參數**免重啟**生效：

```python
class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def on_config_update(self, old_config, new_config):
        # 聲明了 ConfigClass 時為類型安全配置物件（未聲明則為 dict）；
        # 運行時 setConfig() 觸發時 old_config 為 None（僅 new 有值）
        if old_config is None or new_config.api_key != old_config.api_key:
            self.logger.info("API key 已更新，重建客戶端")
            self._client = build_client(new_config.api_key)
```

觸發來源與路由規則：

- **運行時寫入**（程式碼或 Dashboard 調用 `setConfig()`）：按配置鍵前綴匹配路由——只有
  落在本模組配置鍵（或其子鍵）內的寫入才觸發，此時 `old_config` 為 `None`
- **配置檔案編輯**（檔案監聽觸發整樹對比）：新舊配置節不相等才觸發，此時 `old` / `new`
  分別為變更前後的配置物件
- 回呼內拋出的例外被框架捕獲記錄，不影響配置寫入本身

使用口徑：

- `self.cfg` 是即時讀取——不需要重建狀態的簡單參數（如超時秒數）在下一行程式碼就是新值，
  無需在此鉤子手動同步
- 需要重建的**有狀態資源**（客戶端連線、連線池、定時器）才在此鉤子處理

### 聲明式翻譯鍵（v2.7.0+）

從 v2.7.0 起，模組還可以像聲明 `ConfigClass` 一樣，透過嵌套類 `I18nClass` 集中聲明翻譯鍵。框架會在載入時**自動註冊**所有聲明的翻譯鍵，無需手動呼叫 `i18n.register()`，且註冊時機早於配置模板生成，確保配置描述中引用的 i18n 鍵已可用。

```python
from ErisPulse.Core.Bases import BaseConfig, BaseI18n, I18nKey

class MyModule(BaseModule):
    # 配置類（可選）
    @dataclass
    class ConfigClass(BaseConfig):
        welcome_msg: str = field(
            default="歡迎",
            metadata={
                "description": {"i18n": "mymodule.welcome_msg", "default": "歡迎訊息"},
            },
        )

    # 翻譯鍵集合類（可選）
    class I18nClass(BaseI18n):
        # 屬性名自動拼接為完整鍵路徑：<模組名>.<屬性名>
        welcome_msg: I18nKey = I18nKey(
            default="Welcome Message",   # 語言無關的兜底
            zh_CN="歡迎訊息",
            zh_TW="歡迎訊息",
            en="Welcome Message",
            ja="ウェルカムメッセージ",
            ru="Приветственное сообщение",
        )
        hello: I18nKey = I18nKey(
            default="Hello, {name}!",
            zh_CN="你好，{name}！",
            zh_TW="你好，{name}！",
            en="Hello, {name}!",
            ja="こんにちは、{name}！",
            ru="Привет, {name}!",
        )
```

詳情見 [i18n 推薦寫法](../../advanced/i18n.md#推薦寫法通過-i18nclass-聲明翻譯鍵-v270)。

### 手動讀取配置（已廢棄）

> **已廢棄**：請改用 [聲明式配置](#聲明式配置推薦) + `self.cfg` 即時讀取。

```python
class MyModule(BaseModule):
    def __init__(self, sdk):
        self.sdk = sdk

    def _load_config(self):
        config = self.sdk.config.getConfig("MyModule")
        if not config:
            self.sdk.config.setConfig("MyModule", {"api_key": "", "timeout": 30})
            return {"api_key": "", "timeout": 30}
        return config
```

## 存儲系統

### 基本使用

```python
# 儲存資料
await sdk.storage.aset("user:123", {"name": "張三"})

# 獲取資料
user = await sdk.storage.aget("user:123", {})

# 刪除資料
sdk.storage.delete("user:123")
```

### 事務使用

```python
# 使用事務確保資料一致性
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
    # 如果任何操作失敗，所有變更都會回滾
```

## 事件處理

### 事件處理器註冊

```python
from ErisPulse.Core.Event import command, message

# 註冊命令
@command("info", help="取得資訊")
async def info_handler(event):
    await event.reply("這是資訊")

# 註冊訊息處理器
@message.on_group_message()
async def group_handler(event):
    sdk.logger.info(f"收到群訊息: {event.get_text()}")
```

### 事件處理器生命週期

框架會自動管理事件處理器的註冊和取消註冊，你只需要在 `on_load` 中註冊即可。

## 懶載入機制

### 工作原理

```python
# 模組首次被存取時才會初始化
result = await sdk.my_module.some_method()
# ↑ 這裡會觸發模組初始化
```

### 立即載入

對於需要立即初始化的模組（如監聽器、定時器）：

```python
@staticmethod
def get_load_strategy():
    return ModuleLoadStrategy(
        lazy_load=False,  # 立即載入
        priority=100
    )
```

## 錯誤處理

### 例外捕獲

```python
async def handle_event(self, event):
    try:
        # 業務邏輯
        await self.process_event(event)
    except ValueError as e:
        self.logger.warning(f"參數錯誤: {e}")
        await event.reply(f"參數錯誤: {e}")
    except Exception as e:
        self.logger.error(f"處理失敗: {e}")
        raise
```

### 日誌記錄

```python
# 使用不同的日誌級別
self.logger.debug("除錯資訊")    # 詳細除錯資訊
self.logger.info("執行狀態")      # 正常執行資訊
self.logger.warning("警告訊息")  # 警告訊息
self.logger.error("錯誤訊息")    # 錯誤訊息
self.logger.critical("致命錯誤") # 致命錯誤
```

## 相關文件

### 繼續學習路徑

- [Event 包裝類別](event-wrapper.md) - 事件處理詳解

### 深入與排查

- [模組最佳實踐](best-practices.md) - 開發高品質模組
- [模組開發入門](getting-started.md) - 回看第一個模組的搭建步驟



### Event 包装类详解

# Event 包裝類詳解

> [!NOTE]
> **L1 核心必讀**——首頁「閱讀路徑」中的五篇核心文件之一，模組開發必備。

處理器裡的 `event` 參數之所以能直接 `.get_text()` / `.reply()` / `.wait_reply()`，靠的就是 Event 包裝類。本篇是它的完整方法清單——寫事件處理器時按需查閱，方法簽名與行為都以這裡為準。

## 為 event 參數添加類型註解

事件處理器的 `event` 參數是 **Event 包裝類**（dict 子類）。**強烈建議**為它添加 `Event` 類型註解（執行時無註解也能跑，註解服務於 IDE 自動補全與靜態檢查）：

```python
from ErisPulse.Core.Event import Event

@message.on_private_message()
async def handler(event: Event):
    text = event.get_text()   # IDE 自動補全所有便捷方法
    await event.reply(text)   # 拼寫錯誤在靜態檢查時即可發現
```

不加註解時 IDE 無法識別 Event 上的方法（`get_text()` / `reply()` / `wait_reply()` / 平台擴展方法均不提示），只能靠記憶拼寫。

> **注意區分**：事件處理器回調的 `event` 是 **Event 包裝類**（註解為 `Event`）；模組生命週期方法 `on_load` / `on_unload` 的 `event` 是普通 **dict**（註解為 `dict`），二者不要混淆。

## 核心特性

- **完全相容字典**：Event 繼承自 dict
- **便捷方法**：提供大量便捷方法
- **點式存取**：支援使用點號存取事件欄位
- **向後相容**：所有方法都是可選的

## 核心欄位方法

```python
from ErisPulse.Core.Event import command, Event

@command("info")
async def info_command(event: Event):
    event_id = event.get_id()
    platform = event.get_platform()
    time = event.get_time()
    print(f"ID: {event_id}, 平台: {platform}, 時間: {time}")
```

## 消息事件方法

```python
from ErisPulse.Core.Event import message, Event

@message.on_private_message()
async def private_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"你好，{nickname}！")
```

## 消息類型判斷

```python
from ErisPulse.Core.Event import message, Event

@message.on_group_message()
async def group_handler(event: Event):
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    await event.reply(f"類型: {'私聊' if is_private else '群聊'}")
```

## 回覆功能

```python
from ErisPulse.Core.Event import command, Event

@command("ask")
async def ask_command(event: Event):
    await event.reply("請輸入你的名字:")
    reply = await event.wait_reply(timeout=30)
    if reply:
        name = reply.get_text()
        await event.reply(f"你好，{name}！")

@command("price")
async def price_command(event: Event):
    await event.reply("請輸入金額（如：5元）:")
    # 回覆必須匹配正則，否則繼續等待直到超時
    reply = await event.wait_reply(timeout=30, regex=r"\d+\s*元")
    if reply:
        await event.reply(f"收到金額：{reply.get_text()}")
```

#### reply 之外：send_chain

`reply()` 覆蓋不了的場景——平台專有修飾方法（如 Expire/Board 類）、連續多個修飾、
無內容參數的動作型發送——用 `event.send_chain` 獲取已設定好目標與發送帳號的發送鏈，
自由追加修飾後發送：

```python
await event.send_chain.At(event.user_id).Text("內容")     # 鏈式修飾 + 發送
```

修飾方法清單見 [發送方法規範](../../standards/send-method-spec.md)。

## 互動會話進階

> [!NOTE]
> 本節能力需要 ErisPulse **2.8.0+**。

```python
# 會話定時提醒：5 分鐘無回覆則提醒，使用者回覆後自動取消
reminder = event.remind(300, "還在嗎？不想聊了回覆「退出」")
reminder.cancel()  # 也可手動取消

# 超時升級：到點必達（不被回覆取消），如長時間未處理通知主人
event.escalate(1800, lambda e: notify_master("工單超時"))

# 多路等待：同時等"同意"與"拒絕"，先到先得
which, reply = await event.select(
    event.expect(pattern="同意*", user="10001"),
    event.expect(pattern="拒絕*", user="10002"),
    timeout=60,
)
if which is None:
    await event.reply("超時未收到審批")

# 會話級等待：同群任何人的回覆均可命中（群協作）
reply = await event.wait_reply(session=True, prompt="哪位大佬幫忙答一下？")

# 會話收件箱：當前會話最近 20 條消息（含機器人，AI 上下文 / 防重複底座）
messages = await event.history(20)

# 消息事務：異常時自動撤回事務內已發送的消息
async with event.message_tx():
    await event.reply("處理中，請稍候...")
    result = await do_something()
    await event.reply(f"完成：{result}")
```

## 命令資訊獲取

```python
from ErisPulse.Core.Event import command, Event

@command("cmdinfo")
async def cmdinfo_command(event: Event):
    cmd_name = event.get_command_name()
    cmd_args = event.get_command_args()
    await event.reply(f"命令: {cmd_name}, 參數: {cmd_args}")
```

## 通知事件方法

```python
from ErisPulse.Core.Event import notice, Event

@notice.on_friend_add()
async def friend_add_handler(event: Event):
    await event.reply("歡迎添加我為好友！")
```

## 方法速查表

### 核心方法

#### 事件基礎資訊
- `get_id()` - 獲取事件ID
- `get_time()` - 獲取事件時間戳（Unix秒級）
- `get_type()` - 獲取事件類型（message/notice/request/meta）
- `get_detail_type()` - 獲取事件詳細類型（private/group/friend等）
- `get_platform()` - 獲取平台名稱

#### 機器人資訊
- `get_self_platform()` - 獲取機器人平台名稱
- `get_self_user_id()` - 獲取機器人用戶ID
- `get_self_bot_id()` - 獲入站 Bot 標識（作用域 / 身份 / 記錄口徑：`self.user_id` 优先，缺失時回退 `self.account_id`）
- `get_self_account_id()` - 獲取機器人帳戶ID（出站路由口徑：`self.account_id` 优先，`get_file` / `Using` 等出站調用据此綁定帳戶）
- `get_self_info()` - 獲取機器人完整資訊字典

#### 會話標識
- `get_target_id()` - 獲取統一目標 ID（群聊返回 `group_id`，頻道返回 `channel_id`，私聊返回 `user_id`，按 group → channel → guild → thread → user 顺序取首个非空值）
- `get_session_id()` - 獲取會話唯一標識，格式為 `{platform}:{detail_type}:{target_id}`

### 消息事件方法

#### 消息內容
- `get_message()` - 獲取消息段數組（OneBot12格式）
- `get_alt_message()` - 獲取消息備用文本
- `get_text()` - 獲取純文本內容（`get_alt_message()` 的別名）
- `get_message_text()` - 獲取純文本內容（`get_alt_message()` 的別名）

#### 發送者資訊
- `get_user_id()` - 獲取發送者用戶ID
- `get_user_nickname()` - 獲取發送者暱稱
- `get_sender()` - 獲取發送者完整資訊字典

#### 群組/頻道資訊
- `get_group_id()` - 獲取群組ID（群聊消息）
- `get_channel_id()` - 獲取頻道ID（頻道消息）
- `get_guild_id()` - 獲取伺服器ID（伺服器消息）
- `get_thread_id()` - 獲取話題/子頻道ID（話題消息）

#### @消息相關
- `has_mention()` - 是否包含@機器人
- `get_mentions()` - 獲取所有被@的用戶ID列表

### 消息類型判斷

#### 基礎判斷
- `is_message()` - 是否為消息事件
- `is_private_message()` - 是否為私聊消息
- `is_group_message()` - 是否為群聊消息
- `is_at_message()` - 是否為@消息（`has_mention()` 的別名）

### 通知事件方法

#### 通知操作者
- `get_operator_id()` - 獲取操作者ID
- `get_operator_nickname()` - 獲取操作者暱稱

#### 通知類型判斷
- `is_notice()` - 是否為通知事件
- `is_group_member_increase()` - 群成員增加事件
- `is_group_member_decrease()` - 群成員減少事件
- `is_friend_add()` - 好友添加事件（匹配 `detail_type == "friend_increase"`）
- `is_friend_delete()` - 好友刪除事件（匹配 `detail_type == "friend_decrease"`）

### 請求事件方法

#### 請求資訊
- `get_comment()` - 獲取請求附言

#### 請求類型判斷
- `is_request()` - 是否為請求事件
- `is_friend_request()` - 是否為好友請求
- `is_group_request()` - 是否為群組請求

#### 請求審批（approve / reject）

註冊請求處理器並對請求做出決策：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend(event):
    request_id = event.get_request_id()   # 請求標識（缺失時 approve/reject 抛 ValueError）
    if event.get_comment() == "暗號":
        result = await event.approve()    # 同意（可帶備註：approve(comment="歡迎")）
    else:
        result = await event.reject()     # 拒絕
    if result.get("status") != "ok":
        # 標準響應格式，失敗時 message 說明原因（如 34001 請求已過期）
        pass

@request.on_group_request()               # 群申請 / 群邀請
async def handle_group(event):
    await event.approve()
```

> 審批動作經適配器 `Request` DSL 執行；返回值、錯誤碼與適配器實現要求見
> [請求操作規範](../../standards/request-action-spec.md)。通用註冊器
> `request.on_request()`（不區分類型）同樣可用。

#### 鏈路控制（done / is_processed / is_stopped）

- `done(claim=True)` - 認領（預設）或僅阻斷後續低優先級處理器
- `is_processed()` - 當前事件是否已被認領
- `is_stopped()` - 當前事件處理鏈是否已被阻斷

認領與阻斷的完整語義（優先級交互、命令認領）見
[事件處理入門 · 鏈路控制：認領與阻斷](../../getting-started/event-handling.md#鏈路控制認領與阻斷)。

### 回覆功能

#### 基礎回覆
- `reply(content, method="Text", at_sender=False, quote=False, at_users=None, reply_to=None, at_all=False, via=None, **kwargs)` - 通用回覆方法
  - `content`: 發送內容（文本、URL等）
  - `method`: 發送方法，預設 "Text"，可選 "Image"/"Voice"/"Video"/"File" 等
  - `at_sender`: 是否@發送者（自動提取 user_id）
  - `quote`: 是否引用回覆當前消息（自動提取 message_id）
  - `at_users`: @用戶列表，如 `["user1", "user2"]`
  - `reply_to`: 手動指定回覆的消息 ID
  - `at_all`: 是否@全體成員
  - `**kwargs`: 額外參數（如 Mention 方法的 user_id）

- `reply_ob12(message)` - 使用 OneBot12 消息段回覆
  - `message`: OneBot12 消息段列表或字典，可配合 MessageBuilder 構建

#### 平台能力查詢
- `supports(method)` - 檢查當前平台是否支援某發送方法（如 `"Image"`、`"Voice"`），回傳 `bool`
- `available_methods()` - 列出當前平台所有可用發送方法，回傳方法名列表

#### 轉發功能

> **注意**：轉發功能需要透過適配器的 Send DSL 實現，Event 包裝類本身不提供直接的轉發方法。

```python
# 轉發消息到群組
adapter = sdk.adapter.get(event.get_platform())
target_id = event.get_group_id()  # 或指定其他群組ID
await adapter.Send.To("group", target_id).Text(event.get_text())
```

> **多帳戶部署**：處理事件的鏈路內發送**無需顯式指定帳戶**——框架在事件分發入口把觸發事件的帳戶標識注入呼叫上下文，`Send` / `Api` / `Request` 鏈路未顯式指定時自動綁定觸發事件的帳戶（顯式 `Using()` 永遠優先；定時器等無事件上下文場景走預設帳戶）。即上例轉發會從「收到這條事件的帳戶」發出，無需額外程式碼。

#### 跨帳戶重複受理

多帳戶同群時，同一物理消息可能經多個帳戶各收到一遍。框架按 `ErisPulse.framework.cross_account_policy` 處理（預設 `off` 不關聯）：

- `mark`：後續副本照常分發，但事件頂層注入 `multi_receipt` 字段（`{"event_id": 首個受理事件id, "self_id": 首個受理帳戶}`）——模組讀取該字段自行裁決是否跳過回應
- `drop`：副本在分發入口直接丟棄，模組無感
- **at 點名優待**：mention 目標命中本帳戶身份（`self.user_id` / `self.account_id`）的副本不參與關聯（不注入 `multi_receipt`、不被 `drop`）——被 @ 的帳戶模組（`on_at_message` 驅動）始終能收到自己的事件
- **會話帳戶綁定**：`ErisPulse.framework.session_accounts` 可把會話精確綁定到唯一歸屬帳戶（綁定會話僅歸屬帳戶分發，其他帳戶副本丟棄；獨立於策略生效，at 點名優待同樣保留）

> 配置格式、前綴鍵寫法與三層去重分工詳見[適配器核心概念](../adapters/core-concepts.md)與[配置文件說明](../../user-guide/configuration.md)。

### 等待回覆功能

- `wait_reply(prompt=None, timeout=60.0, callback=None, validator=None, method="Text", pattern=None, regex=None)` - 等待使用者回覆
  - `prompt`: 提示訊息，如果提供會發送給使用者
  - `timeout`: 等待超時時間（秒），預設60秒
  - `callback`: 回調函數，當收到回覆時執行
  - `validator`: 驗證函數，用於驗證回覆是否有效
  - `method`: 發送提示訊息的方法，預設 "Text"
  - `pattern`: glob 通配符（`*` / `?` / `[seq]`），回覆文本必須匹配，不匹配則繼續等待
  - `regex`: 正則表達式，回覆文本必須匹配（`pattern` 與 `regex` 二選一），不匹配則繼續等待
  - 回傳使用者回覆的 Event 對象，超時回傳 None

#### 互動方法

- `confirm(prompt=None, timeout=60.0, yes_words=None, no_words=None, method="Text", hint=False)` - 確認對話
  - 回傳 `True`（確認）/ `False`（否定）/ `None`（超時）
  - 內建中英文確認詞自動識別，可自訂詞集
  - `method`: 發送方法，預設 "Text"；支援 "Image"/"Markdown" 等非文字方式發送提示
  - `hint`: 是否在提示末尾自動追加確認詞提示（如 "（是/否）"），預設 False

- `choose(prompt, options, timeout=60.0, method="Text", options_format="auto", merge_prompt=False, placeholder="{options}")` - 選擇菜單
  - `options`: 選項文本列表
  - 回傳選項索引（0-based），超時回傳 `None`
  - `method`: 發送方法，預設 "Text"；文字類方法 (Text/Markdown/md/Html/h5) 預設合併選項到末尾
  - `options_format`: 選項格式（預設: "auto"，根據 method 自動選擇內建樣式）
    - `"auto"`：Markdown→無序列表（`- 1.選項`），Html→有序列表（`<ol>`），其他→純文字列表
    - `"list"`：每行一個，如 ``1. 選項A\n2. 選項B``
    - `"inline"`：單行展示，如 ``1.A | 2.B``
    - `"md"`：Markdown 無序列表
    - `"html"`：Html 有序列表
    - `callable`：自訂函數，接收 ``list[str]`` 回傳 ``str``
  - `merge_prompt`: 是否強制合併為一條訊息發送，預設 False
    - `False`（預設）：文字類方法自動合併；非文字方法先發 prompt 再發 Text 選項
    - `True`：無論什麼 method 都合併為一條訊息，用使用者指定的 method 發送
  - `placeholder`: 選項插入占位符，預設 `{options}`；prompt 中出現該標記的位置替換為選項文本，設為空字串則始終追加到末尾

- `collect(fields, timeout_per_field=60.0)` - 表單收集
  - `fields`: 欄位列表，每項包含 `key`、`prompt`、可選 `validator`、可選 `method`
  - 回傳 `{key: value}` 字典，任一欄位超時回傳 `None`
  - 每個 field 支援 `method` 鍵指定發送方法，例如收集圖片時用 `{"key": "avatar", "prompt": "請發送頭像", "method": "Image"}`
  - 每個 field 可選 `options` 鍵（列表），提供時該欄位變為選擇題（自動調用 choose 逻辑）
  - 每個 field 可選 `options_format`、`merge_prompt`、`placeholder` 鍵，控制選項格式、訊息合併行為和占位符

- `wait_for(event_type="message", condition=None, timeout=60.0)` - 等待任意事件
  - `condition`: 過濾函數，回傳 `True` 時匹配
  - 回傳匹配的 Event 對象，超時回傳 None

- `conversation(timeout=60.0)` - 創建多輪對話上下文
  - 回傳 `Conversation` 對象，支援 `say()`/`wait()`/`confirm()`/`choose()`/`collect()`/`stop()`
  - `is_active` 屬性表示對話是否活躍

#### 互動方法示例

**confirm() - 確認對話：**

```python
from ErisPulse.Core.Event import Event
@command("delete", help="刪除資料")
async def delete_handler(event: Event):
    if await event.confirm("確定要刪除所有資料嗎？"):
        sdk.storage.delete("all_data")
        await event.reply("資料已刪除")
    else:
        await event.reply("已取消")
```

**confirm() - 帶提示詞：**

```python
# hint=True 會在提示末尾追加 "（是/否）"
if await event.confirm("確定繼續？", hint=True):
    await event.reply("已繼續")
# 用戶看到：確定繼續？（是/否）
```

**choose() - 選擇菜單：**

```python
from ErisPulse.Core.Event import Event
@command("color", help="選擇顏色")
async def color_handler(event: Event):
    choice = await event.choose("請選擇顏色：", ["紅色", "綠色", "藍色"])
    if choice is not None:
        colors = ["紅色", "綠色", "藍色"]
        await event.reply(f"你選擇了：{colors[choice]}")
```

**choose() - 選項格式化與訊息合併：**

```python
# inline 格式：選項顯示在同一行
choice = await event.choose("請選擇：", ["A", "B", "C"], options_format="inline")
# 輸出：1.A | 2.B | 3.C

# 自訂格式
choice = await event.choose("請選擇：", ["貓", "狗"],
    options_format=lambda opts: " / ".join(opts))
# 輸出：貓 / 狗

# options_format="auto"（預設）：根據 method 自動選擇內建樣式
# Markdown → 無序列表
choice = await event.choose(
    "## 請選擇", ["貓", "狗"],
    method="Markdown",  # auto 自動識別為 md 列表
)
# 輸出：
# ## 請選擇
# - 1. 貓
# - 2. 狗

# Html → 有序列表
choice = await event.choose(
    "<h2>請選擇</h2>", ["貓", "狗"],
    method="Html", merge_prompt=True,  # auto 自動識別為 html 列表
)
# 輸出：
# <h2>請選擇</h2>
# <ol><li>1. 貓</li><li>2. 狗</li></ol>

# 合併模式 + 占位符
choice = await event.choose(
    "## 請選擇\n{options}\n請回覆編號",
    ["貓", "狗"],
    method="Markdown", merge_prompt=True,
)

# 自訂占位符
choice = await event.choose(
    "請選擇: [choices]",
    ["貓", "狗"],
    placeholder="[choices]",
)
```

**collect() - 表單收集：**

```python
from ErisPulse.Core.Event import Event
@command("register", help="註冊")
async def register_handler(event: Event):
    data = await event.collect([
        {"key": "name", "prompt": "請輸入姓名："},
        {"key": "age", "prompt": "請輸入年齡：",
         "validator": lambda e: e.get_text().isdigit()},
    ])
    if data:
        await event.reply(f"註冊成功！{data['name']}，{data['age']}歲")
```

**非 Text 方法的 reply：**

```python
await event.reply("http://example.com/img.jpg", method="Image")
await event.reply("http://example.com/audio.mp3", method="Voice")

from ErisPulse.Core.Event import MessageBuilder
segments = MessageBuilder.text("看這張圖：").image("http://example.com/img.jpg").build()
await event.reply_ob12(segments)
```

> 完整的 Conversation 多輪對話用法請參考 [Conversation 多輪對話](../../advanced/conversation.md)。

### 命令資訊

#### 命令基礎
- `get_command_name()` - 獲取命令名稱
- `get_command_args()` - 獲取命令參數列表
- `get_command_raw()` - 獲取命令原始文本
- `get_command_info()` - 獲取完整命令資訊字典
- `is_command()` - 是否為命令

### 原始資料

- `get_raw()` - 獲取平台原始事件資料
- `get_raw_type()` - 獲取平台原始事件類型

### 平台擴展方法

適配器可以為 Event 包裝類註冊平台專有方法。方法僅在對應平台的 Event 實例上可用，其他平台存取時拋出 `AttributeError`。

平台方法透過 `Event.__getattribute__` 优先於內建方法生效，因此可以覆寫 `confirm`、`choose`、`collect`、`wait_reply` 等內建互動方法，提供平台特色實現（如按鈕、卡片等）。內建實現作為 `_builtin_*` 函數導出供覆寫方調用。

```python
# 郵件事件 - 只有郵件方法
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ 返回 "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram 事件 - 只有 Telegram 方法
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ 返回 "private"
event.get_subject()      # ❌ AttributeError

# 內建方法始終可用
event.get_text()         # ✅ 任何平台
event.reply("hi")        # ✅ 任何平台
```

### 查詢已註冊方法

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("email")
# ["get_subject", "get_from", ...]
```

### `hasattr` 和 `dir` 支援

```python
hasattr(event, "get_subject")   # 僅當 platform="email" 時回傳 True
"get_subject" in dir(event)     # 同上
```

### 跨平台擴展（通配符）

`register_event_method` 和 `register_event_mixin` 支援傳 `"*"` 作為平台名，註冊的方法在**所有平台**的 Event 實例上都可用。適合 AI 對話、上下文管理等需要跨平台複用的功能。

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    # self 為 Event 實例，可存取事件資料和內建方法
    await self.reply(f"AI: {prompt}")
```

註冊後，任何平台的事件處理器都能調用 `event.ai_chat(...)`。

方法解析優先級（從高到低）：平台特定方法 → 通配符方法 → 內建方法 → 字典鍵存取。

> 適配器開發者註冊擴展方法的方式請參閱 [事件系統 API - 跨平台擴展通配符](../../api-reference/event-system.md#跨平台擴展通配符)。

## 相關文件

### 繼續模組開發路徑

- [模組開發入門](getting-started.md) - 創建第一個模組
- [模組最佳實踐](best-practices.md) - 開發高品質模組

### 深入互動能力

- [Conversation 多輪對話](../../advanced/conversation.md) - `wait_reply` 之上的完整會話引擎（收集、校驗、分支跳轉）



### 模块开发最佳实践

# 模組開發最佳實踐

> [!TIP]
> **什麼時候需要讀這篇**：完成第一個模組後建議閱讀（工程化最佳實踐）。不需要則跳過，不會影響其他功能的使用。

這裡匯總模組開發的工程寫法約定：異步操作不阻塞事件循環、配置用宣告式、托管別人的資源要隨卸載釋放——照著寫能避開記憶體洩漏、後台任務殘留、熱重載失效這些模組開發最常見的坑。

## 模組設計

### 1. 單一職責原則

每個模組應該只負責一個核心功能：

```python
# 好的設計：每個模組只負責一個功能
class WeatherModule(BaseModule):
    """天氣查詢模組"""
    pass

class NewsModule(BaseModule):
    """新聞查詢模組"""
    pass

# 不好的設計：一個模組負責多個不相關的功能
class UtilityModule(BaseModule):
    """包含天氣、新聞、笑話等多個功能"""
    pass
```

### 2. 模組命名規範

```toml
[project]
name = "ErisPulse-ModuleName"  # 使用 ErisPulse- 前綴
```

### 3. 清晰的配置管理

推薦使用宣告式配置（`ConfigClass` + `BaseConfig`），獲得類型安全、自動模板生成、WebUI 表單支援等能力：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_url: str = field(default="https://api.example.com", metadata={
        "description": {"i18n": "my_module.api_url", "default": "API 地址"},
    })
    timeout: int = field(default=30, metadata={
        "description": {"i18n": "my_module.timeout", "default": "超時時間（秒）"},
    })
    cache_ttl: int = field(default=3600, metadata={
        "description": {"i18n": "my_module.cache_ttl", "default": "緩存存活時間（秒）"},
    })

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    async def do_something(self):
        cfg = self.cfg  # 類型安全，即時讀取
        await self._fetch(cfg.api_url, timeout=cfg.timeout)
```

也可以繼續使用手動方式讀取寫入配置儲存（見[模組核心概念](core-concepts.md#配置管理)）。

### 宣告式翻譯鍵（v2.7.0+）

模組可以透過 `I18nClass` 集中宣告翻譯鍵，框架自動註冊到 i18n 系統，無需手動呼叫 `i18n.register()`。

```python
from ErisPulse.Core.Bases import BaseI18n, I18nKey

class MyModule(BaseModule):
    class I18nClass(BaseI18n):
        # 帶占位符的業務翻譯鍵
        welcome: I18nKey = I18nKey(
            default="Welcome, {name}!",
            zh_CN="歡迎你，{name}！",
            zh_TW="歡迎你，{name}！",
            en="Welcome, {name}!",
            ja="ようこそ、{name}！",
            ru="Добро пожаловать, {name}!",
        )
        # 配置欄位描述的翻譯
        api_url: I18nKey = I18nKey(
            default="API URL",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API URL",
            ja="API URL",
            ru="API URL",
        )
```

詳細用法見 [i18n 文檔](../../advanced/i18n.md#推薦寫法透過-i18nclass-宣告翻譯鍵-v270)。

## 異步編程

### 1. 使用異步庫

```python
# 推薦使用 SDK 內建 HTTP 客戶端（異步，自動日誌和統計）
from ErisPulse.Core import client

class MyModule(BaseModule):
    async def fetch_data(self, url):
        resp = await client.get(url)
        return await resp.json()

# 也可透過 sdk.client 使用（效果相同）
from ErisPulse import sdk

class MyModule(BaseModule):
    async def fetch_data(self, url):
        resp = await sdk.client.get(url)
        return await resp.json()

# 不要使用 aiohttp 直接匯入（不便於框架統一管理）
import aiohttp

class MyModule(BaseModule):
    async def fetch_data(self, url):
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                return await response.json()

# 不要使用 requests（同步，會阻塞事件循環）
import requests

class MyModule(BaseModule):
    def fetch_data(self, url):
        return requests.get(url).json()  # 會阻塞事件循環
```

### 2. 正確的異步操作

```python
from ErisPulse.Core.Event import Event  # event: Event 注解強烈建議；自定義方法補全見 epsdk types

async def handle_command(self, event: Event):
    # 需要等待結果的耗時操作：直接 await（生命週期明確）
    result = await self._long_operation()

async def on_load(self, event: dict):
    # 後台任務（輪詢/定時/fire-and-forget）：用 self.spawn()，
    # 模組卸載時框架在 on_unload 之後兜底取消，避免持有 self 導致洩漏
    self.spawn(self._poll())
```

> [!NOTE]
> 後台任務推薦 `self.spawn()`（ErisPulse **2.8.0+**）。**2.8.3 起**裸 `asyncio.create_task`
> 也會自動隱式歸屬模組（Task Factory 自動登記，卸載時兜底取消，不再洩漏 `self` 引用）；
> `self.spawn()` 仍是推薦寫法——支援非主迴圈執行緒調度回主迴圈、顯式 `owner=` 指定。
> **2.8.3 之前的版本**裸任務不歸屬、會持有 `self` 引用導致模組實例無法被回收
> （熱重載洩漏），必須用 `self.spawn()`。詳見 [生命週期管理](../../advanced/lifecycle.md#後台任務歸屬與自動取消)。

### 3. 資源管理

```python
async def on_load(self, event):
    # SDK 客戶端已自動管理連接池，無需手動建立 session
    pass
    
async def on_unload(self, event):
    # 如需自訂客戶端，記得清理資源
    pass
```

## 事件處理

### 1. 使用 Event 包裝類

```python
from ErisPulse.Core.Event import Event
# 使用 Event 包裝類的便捷方法
@command("info")
async def info_command(event: Event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"你好，{nickname}！")

# 而非直接存取字典
@command("info")
async def info_command(event: Event):
    user_id = event["user_id"]  # 不夠清晰，容易出錯
```

### 2. 合理使用懶加載

```python
# 低頻命令模組：宣告 activate_on 觸發器，首個匹配命令到達時自動激活（保持懶加載）
class CommandModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True, activate_on=[
            {"command": {"name": "dice", "help": "擲一個骰子", "aliases": ["d"]}},
        ])

# 低頻監聽器模組：宣告事件觸發器，事件到達時自動激活
class ListenerModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True, activate_on=[
            {"notice": "group_member_increase"},
        ])

# 高頻觸發（每條訊息都要處理）或啟動時就必須就緒的模組：立即加載
class HotListenerModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=False)

# 工具模組適合懶加載
class UtilityModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True)
```

> `activate_on` 的完整語法（事件三形式 / 命令簡寫與 dict 聲明 / help 回退鏈）見
> [懶加載模組系統](../../advanced/lazy-loading.md#事件驅動懶激活activate_on)。

### 3. 事件處理器註冊

```python
from ErisPulse.Core.Event import Event
async def on_load(self, event):
    # 在 on_load 中註冊事件處理器
    @command("hello")
    async def hello_handler(event: Event):
        await event.reply("你好！")
    
    @message.on_group_message()
    async def group_handler(event: Event):
        self.logger.info("收到群訊息")
    
    # 不需要手動註銷，框架會自動處理
```

## 工具模組：托管別人東西時要接住"卸載通知"

**什麼時候需要**：你的模組替其他模組保管東西（定時回調、訂閱者、連接、緩存條目……）。這些引用在對方模組卸載後如果一直不丟棄，對方實例就永遠無法被回收——這是工具模組最常見的記憶體洩漏來源。

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class MyToolModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {模組名: 托管的東西}

    def register(self, entry):
        owner = on_cleanup(self._drop)   # ① 登記時掛入清理鏈，自動識別呼叫方
        self._entries.setdefault(owner, []).append(entry)

    def _drop(self, owner: str):
        self._entries.pop(owner, None)   # ② 對方卸載時框架自動呼叫：丟棄它的东西

    async def on_unload(self, event):
        off_cleanup(self._drop)          # ③ 自己卸載前註銷鈎子
```

就這麼多，框架保證：

- 對方模組被**卸載 / 禁用**（或適配器關閉）時，`_drop("對方模組名")` 一定會被呼叫
- **呼叫方識別全自動**：對方在 `on_load` 裡直接調 `sdk.MyToolModule.register(...)`，或經 `sdk.module.call("MyToolModule", "register", ...)` 調用，都能正確識別是誰
- 不用操心時機——鈎子在框架清理鏈內觸發，早於洩漏診斷，不會誤報

不接入的後果：對方 `purge` 彻底卸載時實例無法回收（洩漏診斷報"不可回收"）；若對方自己也不在 `on_unload` 裡向你註銷，洩漏就是永久性的。

**普通模組（不托管別人東西）不需要關心這個**——框架資源（命令 / 處理器 / 路由 / 後台任務……）的卸載清理是全自動的。

> 觸發時機、呼叫方識別規則、超時與容錯等細節見
> [歸屬權系統 · 工具模組指南](../../advanced/ownership.md#工具模組指南托管其它模組的句柄)。

## 錯誤處理

### 1. 分類異常處理

```python
from ErisPulse.Core.Event import Event
from ErisPulse.Core.Bases.errors import ClientError

async def handle_event(self, event: Event):
    try:
        result = await self._process(event)
    except ValueError as e:
        # 預期的業務錯誤
        self.logger.warning(f"業務警告: {e}")
        await event.reply(f"參數錯誤: {e}")
    except ClientError as e:
        # 網路錯誤（sdk.client 的底層 aiohttp 異常已自動轉換）
        self.logger.error(f"網路錯誤 {e.method} {e.url}: {e}")
        await event.reply("網路請求失敗，請稍後重試")
    except Exception as e:
        # 未預期的錯誤
        self.logger.error(f"未知錯誤: {e}", exc_info=True)
        await event.reply("處理失敗，請聯絡管理員")
        raise
```

### 2. 超時處理

```python
# 推薦使用 SDK 內建客戶端（自帶超時和重試）
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import ClientTimeoutError

async def fetch_with_timeout(self, url, timeout=30):
    try:
        resp = await client.get(url, timeout=timeout)
        return await resp.json()
    except ClientTimeoutError:
        self.logger.warning(f"請求超時: {url}")
        raise
```

## 儲存系統

### 1. 使用事務

```python
# 使用事務確保資料一致性
async def update_user(self, user_id, data):
    with self.sdk.storage.transaction():
        self.sdk.storage.set(f"user:{user_id}:profile", data["profile"])
        self.sdk.storage.set(f"user:{user_id}:settings", data["settings"])

# ❌ 不使用事務可能導致資料不一致
async def update_user(self, user_id, data):
    self.sdk.storage.set(f"user:{user_id}:profile", data["profile"])
    # 如果這裡出錯，上面的設定無法回滾
    self.sdk.storage.set(f"user:{user_id}:settings", data["settings"])
```

### 2. 批量操作

```python
# 使用批量操作提高效能
def cache_multiple_items(self, items):
    self.sdk.storage.set_multi({
        f"item:{k}": v for k, v in items.items()
    })

# ❌ 多次調用效率低
def cache_multiple_items(self, items):
    for k, v in items.items():
        self.sdk.storage.set(f"item:{k}", v)
```

## 日誌記錄

### 1. 合理使用日誌層級

```python
# DEBUG: 詳細的除錯資訊（僅開發時）
self.logger.debug(f"輸入參數: {params}")

# INFO: 正常運行資訊
self.logger.info("模組已加載")
self.logger.info(f"處理請求: {request_id}")

# WARNING: 警告資訊，不影響主要功能
self.logger.warning(f"配置項 {key} 未設定，使用預設值")
self.logger.warning("API 回應慢，可能需要優化")

# ERROR: 錯誤資訊
self.logger.error(f"API 請求失敗: {e}")
self.logger.error(f"處理事件失敗: {e}", exc_info=True)

# CRITICAL: 致命錯誤，需要立即處理
self.logger.critical("資料庫連線失敗，機器人無法正常運行")
```

### 2. 條件式日誌

```python
# 使用條件式日誌，便於解析
self.logger.info(f"處理請求: request_id={request_id}, user_id={user_id}, duration={duration}ms")

# ❌ 使用非條件式日誌
self.logger.info(f"處理請求了，來自用戶 {user_id}，用時 {duration} 毫秒")
```

## 性能優化

### 1. 使用緩存

```python
class MyModule(BaseModule):
    def __init__(self):
        self._cache = {}
        self._cache_lock = asyncio.Lock()
    
    async def get_data(self, key):
        async with self._cache_lock:
            if key in self._cache:
                return self._cache[key]
            
            # 從資料庫取得
            data = await self._fetch_from_db(key)
            
            # 緩存資料
            self._cache[key] = data
            return data
```

### 2. 避免阻塞操作

```python
from ErisPulse.Core.Event import Event
# 使用異步操作
async def process_message(self, event: Event):
    # 異步處理
    await self._async_process(event)

# ❌ 阻塞操作
async def process_message(self, event: Event):
    # 同步操作，阻塞事件循環
    result = self._sync_process(event)
```

## 安全性

### 1. 敏感資料保護

```python
# 敏感資料儲存在配置中（宣告式 ConfigClass，secret 欄位不進入日誌/導出）
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseModule, BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_key: str = field(
        default="",
        metadata={"description": "API 密鑰", "secret": True},
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def check_api_key(self):
        if not self.cfg.api_key or self.cfg.api_key == "YOUR_API_KEY_HERE":
            raise ValueError("請在 config.toml 中設定有效的 API 密鑰")

# ❌ 敏感資料硬編碼
class MyModule(BaseModule):
    API_KEY = "sk-1234567890"  # 不要這樣做！
```

### 2. 輸入驗證

```python
from ErisPulse.Core.Event import Event
# 驗證使用者輸入
async def process_command(self, event: Event):
    user_input = event.get_text()
    
    # 驗證輸入長度
    if len(user_input) > 1000:
        await event.reply("輸入過長，請重新輸入")
        return
    
    # 驗證輸入格式
    if not re.match(r'^[a-zA-Z0-9]+$', user_input):
        await event.reply("輸入格式不正確")
        return
```

## 測試

### 1. 單元測試

```python
import pytest
from ErisPulse.Core.Bases import BaseModule

class TestMyModule:
    def test_config_defaults(self):
        """測試配置預設值"""
        config = MyModule.ConfigClass()
        assert config.timeout == 30
```

### 2. 集成測試

```python
@pytest.mark.asyncio
async def test_command_handling():
    """測試命令處理"""
    module = MyModule()
    await module.on_load({})
    
    # 模擬命令事件
    event = create_test_command_event("hello")
    await module.handle_command(event)
```

## HTTP 路由生命週期

模組透過 `router` 註冊的 HTTP/WebSocket 路由，其生命週期由框架按**歸屬原則**自動管理：

- 註冊時的命名空間即歸屬標識；**reload / unload 時框架會自動清理該歸屬下的全部路由與連線資源**，無需手動註銷
- 因此 **`on_load` 中必須無條件重新註冊路由**。不要用實例級布林標誌做"只註冊一次"的優化：配置熱重載會觸發 stop/start 並**複用同一實例**，標誌殘留會導致路由被清理後**永久丟失**，表現為介面 404 且重啟進程才恢復

```python
class MyModule(BaseModule):
    async def on_load(self):
        # 每次加載無條件重註冊
        router.register_http_route("MyModule", "/api/panel", self._panel, methods=["GET"])
```

需要提前手動卸載路由（如動態下線某個入口）時，可主動註銷：

```python
from ErisPulse.Core import router

router.unregister_http_route("MyModule", "/api/panel")
```

- 前端/呼叫方在熱重載窗口可能收到路由 404，屬瞬時現象；面向瀏覽器的互動頁建議對 404 做有限次自動重試

## 部署

### 1. 版本管理

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
```

遵循語意化版本：
- MAJOR.MINOR.PATCH
- 主版本：不相容的 API 變更
- 次版本：向下相容的功能新增
- 修訂號：向下相容的問題修正

### 2. README 頭部

`epsdk create` 生成的 README 已內建 ErisPulse 頭部標識（Logo + 徽章行）。兩種推薦模式：

**模式 A — 僅 ErisPulse Logo（預設）：**

```markdown
<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="MyModule" />

# MyModule

**一句話描述**

<p>
  <a href="https://pypi.org/project/ErisPulse-MyModule/"><img src="https://img.shields.io/pypi/v/ErisPulse-MyModule?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse-MyModule/"><img src="https://img.shields.io/badge/Python-3.11+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://github.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/Powered_by-ErisPulse-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="ErisPulse"></a>
</p>

</div>
```

**模式 B — 模組圖標 × ErisPulse Logo（有自訂圖標時）：**

```markdown
<div align="center">

<img src=".github/assets/MyModuleIcon.svg" width="120" alt="MyModule" />
<span style="font-size:44px;color:#c8c8c8;margin:0 18px;vertical-align:middle;">×</span>
<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" height="120" alt="ErisPulse" />

# MyModule
（徽章行同上）
</div>
```

可按需追加 GitHub Stars、Downloads 等徽章。Logo 也可下載到專案本地（`.github/assets/ErisPulseLogo.png`）改為相對路徑引用。

## 相關文件

### 回到學習路徑

- [模組開發入門](getting-started.md) - 建立第一個模組
- [模組核心概念](core-concepts.md) - 理解模組架構

### 按場景深入

- [Event 包裝類](event-wrapper.md) - 事件處理詳解
- [發布與模組商店指南](../publishing.md) - 模組寫好後發布到 PyPI 與模組商店



### 数据模型层（ORM）

# 資料模型層（ORM）

> [!TIP]
> **什麼時候需要讀這篇**：需要資料模型、自動建表或關聯映射時。不需要則可跳過，不影響其它功能的使用。

> [!NOTE]
> **ORM 是非同步原生的**：全部 CRUD 方法（`create` / `get` / `save` / `delete` / `create_table` / QuerySet 終結操作）皆為 `async def`，直接在事件迴圈內 `await` 呼叫即可——底層驅動為 aiosqlite / aiomysql / asyncpg（隨儲存後端切換），不存在同步阻塞。KV 儲存的同步 `get`/`set` 是相容層，與 ORM 無關。


2.9.0 起框架內建宣告式資料模型層：繼承 `Model` 並用 `Field` 宣告欄位，即可獲得自動建表與增刪改查能力。模型直接構建在內建儲存層之上——SQLite / MySQL / PostgreSQL 由 `ErisPulse.storage.backend` 設定決定，**切換後端無需修改模型程式碼**。

## 宣告模型

```python
from ErisPulse.Core.Bases import Model, Field

class User(Model):
    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)
    age: int = Field(default=0, ge=0, le=150)
    role: str = Field(default="user", choices=["user", "admin"])
    tags: list = Field(default_factory=list)          # JSON 欄位，讀寫自動序列化
    bio: str = Field(default="", description={"i18n": "user.bio", "default": "簡介"})
```

- 資料表名稱預設取類別名稱的 snake_case（`UserProfile → user_profile`），可用 `__tablename__ = "xxx"` 覆寫
- `Field` 的約束詞表與宣告式設定類別一致（`choices` / `ge` / `le` / `max_length`，`description` 同樣支援 i18n 字典）；驗證器引擎與設定驗證同源

## 欄位參數

| 參數 | 說明 |
|------|------|
| `default` | 預設值（未提供且非自動遞增 → 必填 NOT NULL） |
| `default_factory` | 可變預設值工廠（如 `list`） |
| `primary_key` | 主鍵（多個即複合主鍵，收斂為資料表層級的 `PRIMARY KEY (a, b)`） |
| `autoincrement` | 自動遞增主鍵（隱含主鍵，`create` 後自動回填；單欄主鍵專用，與複合主鍵互斥） |
| `max_length` | 字串最大長度（生成 `VARCHAR(n)`，寫入時驗證） |
| `nullable` | 是否允許 NULL（預設 False） |
| `index` | 生成一般索引 |
| `unique` | 唯一約束 |
| `choices` / `ge` / `le` | 列舉 / 數值範圍（寫入時驗證） |
| `description` | 描述（i18n 字典，與設定類別同格式） |
| `column_type` | 覆寫 SQL 欄位類型定義 |
| `foreign_key` | 欄級外鍵約束（`"表.列"`，生成 `REFERENCES`） |
| `on_delete` | 外鍵刪除動作：`CASCADE` / `SET NULL` / `RESTRICT` / `NO ACTION` / `SET DEFAULT` |
| `auto_now_add` | 插入時自動寫入目前時間戳（浮點紀秒） |
| `auto_now` | 插入與實例 `save()` 更新時均自動寫入（`QuerySet.update` 批次路徑不觸發） |

## 複合主鍵與聯合唯一

多個 `primary_key=True` 欄位組成複合主鍵，`get` / `save` / `delete` 按全部主鍵欄位定位；
`__unique_together__` 宣告聯合唯一分組（可多組）：

```python
class Membership(Model):
    __tablename__ = "memberships"
    __unique_together__ = (("user_id", "group_id"),)

    user_id: int = Field(primary_key=True)
    group_id: int = Field(primary_key=True)
    role: str = Field(default="member")

m = await Membership.get(user_id=1, group_id=2)
```

- `autoincrement` 與複合主鍵互斥，共存時模型定義即報錯
- `__unique_together__` 以唯一索引實現（索引名稱帶 `uq_` 前綴）：新建資料表隨建表生成，**已存在的資料表執行 `create_table()` 時自動補建**，無需重建
- 複合主鍵模型暫不支援關聯映射（has-many / belongs-to），實例存取時明確報錯

## 建表與 CRUD

```python
await User.create_table()                      # 冪等（IF NOT EXISTS）

user = await User.create(name="Alice", age=20) # 插入（自動遞增主鍵自動回填）
got = await User.get(id=user.id)               # 等值查詢第一筆

users = await User.where(User.age > 18).order_by("-age").limit(10).all()
first = await User.where(User.name == "Alice").first()
total = await User.count(User.age > 18)

user.age = 21
await user.save()                              # 按主鍵更新（先約束驗證）；主鍵缺失時退化為插入（自動遞增主鍵同樣回填到實例）
await user.save(update_fields=["age"])         # 部分欄位更新（白名單，其餘欄位不寫入）
await user.delete()                            # 按主鍵刪除

user, created = await User.get_or_create({"age": 20}, name="Alice")      # 查到即回傳；無則建立
user, created = await User.update_or_create({"age": 21}, name="Alice")   # 查到則更新 defaults 並儲存；無則建立

await User.update_all(User.age > 18, role="adult")  # 批次更新
await User.delete_all(User.age > 100)               # 批次刪除
```

> [!NOTE]
> `get_or_create` / `update_or_create` 在並行競爭下兩個協程可能同時走到建立分支——唯一約束（主鍵 / `unique` / `__unique_together__`）會讓後到者收到 `StorageOperationError`；需要冪等語義時，捕捉後重查一次即可。

查詢表達式支援 `> >= < <= == !=`，以及 `&`（且）/ `|`（或）組合；IN 條件使用 `where_in`：

```python
await User.where(User.age > 18).all()
await User.where_in("name", ["Alice", "Bob"]).all()                       # IN 條件（對類型檢查友善）
await User.where((User.age > 18) & User.name.in_(["Alice", "Bob"])).all() # IN 與其他條件組合（in_ 為執行時期能力）
```

> [!TIP]
> **對類型檢查友善**：欄位按值類型註解（`age: int = Field(...)`）宣告時，類別存取比較（`User.age > 18`）在 mypy / pyright / ty 看來是 `bool`，執行時期實際產物是條件物件——條件入口（`where` / `count` / `delete_all` / `update_all`）已相容該形態，呼叫點無需任何 `ignore` 註解；真正的布林值入參（無法編譯為 SQL）會在執行時期被明確拒絕。查詢回傳值已靜態類型化：`first()` / `all()` / `get()` / `create()` 的結果即為模型實例，欄位存取有完整類型提示。
>
> 條件物件不可做真值判斷（`if User.age > 18:` 會拋出錯誤），多條件組合請用 `&` / `|` 而非 `and` / `or`。條件建構輔助函式的回傳類型建議標註為 `Condition | bool`。

## 交易

ORM 讀寫與框架儲存層共用同一交易路由：處於 `storage.atransaction()` 環境交易內時，`create` / `save` / `delete` 與查詢自動重複使用交易連線，隨交易統一提交或回滾，不會獨立提交。

```python
async with storage.atransaction():
    await User.create(name="Alice")
    ...  # 區塊內拋出例外時，上面的 INSERT 一併回滾
```

## 與宣告式設定類別的關係

模型宣告與 `ConfigClass`（`@dataclass + field(metadata=...)`）**共享同一套底層**——約束詞表、驗證器引擎（`validate_field_constraints`）、類型類別註冊表（`python_type_category`）；但類別基座有意分立：設定欄位是普通值（TOML 往返、一次載入熱更新），模型欄位是欄描述符（類別存取 = 查詢表達式、逐列實例）。一份宣告語法，兩個各司其職的基座。

### 兩種宣告何時用哪個

| 維度 | 設定類別 `field(metadata=...)` | 模型欄位 `Field()` |
|------|------------------------------|---------------------|
| 適用情境 | 模組行為參數（少量、人工可讀、需熱更新） | 業務資料記錄（多列、程式讀寫、需查詢） |
| 儲存形態 | `config.toml`（保留註解、TOML 往返） | 資料庫資料表（自動建表、SQL 方言） |
| 值形態 | 普通值（`dataclass` 屬性直接讀取） | 描述符（類別存取 = 欄表達式，實例存取 = 列值） |
| 約束宣告 | `metadata={"choices": ..., "min": ..., "max": ...}` | `Field(choices=..., ge=..., le=..., max_length=...)` |
| 共享底層 | 驗證器引擎 + 約束詞表 + 類型類別註冊表（同一套） | 同左 |

經驗法則：**「模組怎麼運轉」用設定類別，「使用者產生了什麼資料」用模型**。

## 邊界與注意事項

- 後端由全域儲存設定決定；模型可用 `__storage__` 類別屬性覆寫為自訂 SQL 儲存後端實例（`SQLStorageBase`，供測試注入用）
- `list` / `dict` 欄位（含參數化泛型如 `list[int]`、`dict[str, int]`）按容器類別以 JSON 文字欄儲存，讀寫自動序列化
- 寫入（`create` / `save`）前自動執行約束驗證，失敗時拋出 `ValueError`（本地化訊息）
- 自動遷移已交付**新增欄位**情境（見下文）；欄位類型變更與刪除欄位需手動處理
- 觸發儲存連線失敗時的行為與儲存層一致：不使框架崩潰，冷卻後自動重新連線

## 自動遷移（階段二）

`create_table()` 在資料表已存在時自動比對現有欄位與模型欄位：**新增欄位**自動執行
`ALTER TABLE ADD COLUMN`（遷移欄位剔除 `NOT NULL` 約束，既有資料列回填 NULL），
宣告了 `index=True` 的新欄位同步建立索引。無需手動撰寫遷移腳本。

```python
# v1 上線後模型演進：新增 email / bio 欄位
class User(Model):
    __tablename__ = "orm_users"

    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)
    age: int = Field(default=0)
    email: str = Field(default="")     # 新增：下次 create_table() 自動 ADD COLUMN
    bio: str = Field(default="")

await User.create_table()              # 冪等：僅遷移新增欄位
```

**邊界**：僅支援新增欄位；主鍵變更、欄位類型變更、刪除欄位需手動處理（避免破壞性
ALTER 誤操作）。

## 外鍵（關聯映射基礎）

`foreign_key="表.列"` 宣告欄級外鍵約束，DDL 生成 `REFERENCES` 子句；`on_delete`
宣告刪除動作（如 `"CASCADE"` 級聯刪除引用資料列）：

```python
class Post(Model):
    __tablename__ = "posts"

    id: int = Field(primary_key=True, autoincrement=True)
    author: int = Field(foreign_key="orm_users.id", on_delete="CASCADE")

    content: str = Field(max_length=255)
```

## 關聯映射（relationship）

在模型類別主體中以類別屬性宣告 `relationship()`，**方向依外鍵欄位宣告在哪張資料表自動判定**：

```python
from ErisPulse.Core.Bases import Model, Field, relationship

class User(Model):
    __tablename__ = "orm_users"

    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)

    posts = relationship("Post", foreign_key="author")   # 外鍵在對方資料表 → has-many

class Post(Model):
    __tablename__ = "posts"

    id: int = Field(primary_key=True, autoincrement=True)
    author: int = Field(foreign_key="orm_users.id")
    content: str = Field(max_length=255)

    writer = relationship("User", foreign_key="author")  # 外鍵在本表 → belongs-to
```

**has-many**：實例屬性回傳查詢集，`QuerySet` 全部鏈式能力皆可用，
`create` 自動將本表主鍵回填到對方的外鍵欄位：

```python
alice = await User.get(name="Alice")

posts = await alice.posts.all()                          # 該使用者的全部文章
latest = await alice.posts.order_by("-id").first()
total = await alice.posts.count()
hot = await alice.posts.where(Post.content != "").all()  # 追加對方資料表欄位條件
await alice.posts.delete()                               # 只刪除該使用者的

new_post = await alice.posts.create(content="hi")        # author 自動 = alice.id
```

**belongs-to**：直接 `await` 即可取得對方實例（無匹配或外鍵為 NULL 時回傳 `None`）：

```python
post = await Post.get(id=1)
writer = await post.writer          # User 實例或 None
await writer.posts.count()          # 雙向互通
```

**要點**：

- `related` 傳入類別名稱字串（按模型類別名稱註冊表惰性解析，兩側定義順序無關）或直接傳入模型類別
- 關聯查詢與對方模型使用各自的儲存後端（不支援跨後端 JOIN——關聯查詢是獨立的兩條 SQL）
- 關聯查詢不快取，每次存取都是即時查詢；改用 `User.where(...)` 仍可進行任意自訂查詢



=====
适配器开发
=====


适配器开发
-----


### 适配器开发入门

# 適配器開發入門

> [!TIP]
> **什麼時候需要讀這篇**：適配器開發路徑的入口篇（必讀）。從零寫一個適配器、了解適配器的職責邊界與專案結構都在這裡；讀完後再按需進入 [事件轉換器](converter.md) 與 [SendDSL 詳解](send-dsl.md)。

跟著這篇走完，你會得到一個能收事件、發消息的最小可用適配器（主類 + 轉換器 + Send），並清楚每個部件的職責邊界——接入一個新平台的所有工作都從這裡展開。

## 適配器簡介

### 什麼是適配器

適配器是 ErisPulse 與各個訊息平台之間的橋樑，負責：

1. **正向轉換**：接收平台事件並轉換為 OneBot12 標準格式（Converter）
2. **反向轉換**：將 OneBot12 訊息段轉換為平台 API 調用（`Raw_ob12`）
3. 管理與平台的連接（WebSocket/WebHook）
4. 提供統一的 SendDSL 訊息發送介面

### 適配器架構

```mermaid
flowchart LR
    subgraph receive["正向轉換（接收）"]
        direction TB
        P1["平台事件"] --> C1["Converter.convert()"] --> O1["OneBot12 標準事件"] --> S1["事件系統"] --> M1["模組處理"]
    end
    subgraph send["反向轉換（發送）"]
        direction TB
        M2["模組建構訊息"] --> R1["Send.Raw_ob12()"] --> N1["平台原生 API 調用"] --> R2["標準回應格式"]
    end
```

## 目錄結構

標準的適配器包結構：

```
MyAdapter/
├── pyproject.toml          # 專案配置
├── README.md               # 專案說明
├── LICENSE                 # 授權證
└── MyAdapter/
    ├── __init__.py          # 包入口
    ├── Core.py               # 適配器主類
    └── Converter.py          # 事件轉換器
```

## 快速開始

### 1. 建立項目

建議直接使用腳手架生成完整骨架（含 pyproject、主類、轉換器）：

```bash
# 標準項目（打包發布用）
epsdk create adapter -n MyAdapter

# 本地適配器插件（免打包，放入 plugins/ 目錄即可被自動加載，見下方"本地開發"）
epsdk create adapter -n MyAdapter --local
```

腳手架預設生成 WebSocket 服務端骨架；平台連接方式不同時可經 `--template`
選擇通訊模式模板（生成即用對應的半成品基類，`start`/`shutdown` 都不需要自己寫）：

```bash
epsdk create adapter -n MyAdapter --template polling   # HTTP 輪詢型（getUpdates 拉取）
epsdk create adapter -n MyAdapter --template webhook   # HTTP 回調型（平台推送）
epsdk create adapter -n MyAdapter --template account   # 按帳戶連接型（每帳戶一條連接）
```

> 四種連接模式的差異與半成品基類的最小實現面見
> [適配器核心概念 - 連接模式半成品基類](core-concepts.md#連接模式半成品基類)。
> 完整可運行示例參考倉庫 `examples/example-adapter-polling/`、
> `examples/example-adapter-webhook/` 與 `examples/example-adapter-account/`。

也可以手動建立：

```bash
mkdir MyAdapter && cd MyAdapter
```

### 2. 建立 pyproject.toml

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "MyAdapter平台適配器"
readme = "README.md"
requires-python = ">=3.11"
license = { file = "LICENSE" }
authors = [ { name = "yourname", email = "your@mail.com" } ]

dependencies = [
    "ErisPulse>=2.4.0"  # ErisPulse 已內建 aiohttp，通常無需單獨依賴
]

[project.urls]
"homepage" = "https://github.com/yourname/MyAdapter"

[project.entry-points."erispulse.adapter"]
"MyAdapter" = "MyAdapter:MyAdapter"
```

### 3. 建立適配器主類

框架提供了 `ConfigClass` / `AccountConfigClass` 聲明式配置管理，適配器只需聲明配置類即可自動加載、校驗和生成配置範本。

```python
# MyAdapter/Core.py
from dataclasses import dataclass, field
# 推薦根匯入（2.10+）：常用符號直接從根包匯入，深路徑仍相容
from ErisPulse import BaseAdapter, BaseConfig

@dataclass
class MyAdapterConfig(BaseConfig):
    """MyAdapter 配置"""
    api_endpoint: str = field(
        default="https://api.example.com",
        metadata={
            "description": {"i18n": "my_adapter.api_endpoint", "default": "API 地址"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "平台 Token"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 2},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # 聲明配置類，框架自動管理
    
    # 不需要覆寫 __init__！框架自動處理：
    # - self.sdk / self.logger 自動設定
    # - self.cfg 實時讀取配置
    # - self.Send / self.Request 自動初始化
    
    def _setup_converter(self):
        from .Converter import MyPlatformConverter
        return MyPlatformConverter()
```

> ⚠️ **關於 `__init__`**：新版本中 `BaseAdapter.__init__(self, sdk=None)` 會自動處理 SDK 引用、日誌初始化和配置加載。大多數適配器**不再需要覆寫 `__init__`**。詳見 [__init__ 注意事項](#init-注意事項)。

> ⚠️ **關於 `super().__init__()`**：`BaseAdapter.__init__()` 負責建立 `Send` 和 `Request` 工廠實例。如果忘記呼叫，所有訊息發送和請求操作都會報 `AttributeError`。詳見 [__init__ 注意事項](#init-注意事項)。

### 4. 實現必需方法

```python
class MyAdapter(BaseAdapter):
    # ... __init__ 代碼 ...
    
    async def start(self):
        """啟動適配器（必須實現）"""
        # 註冊 WebSocket 或 WebHook 路由
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler
        )
        self.logger.info("適配器已啟動")
    
    async def shutdown(self):
        """關閉適配器（必須實現）"""
        router.unregister_websocket(
            module_name="myplatform",
            path="/ws"
        )
        # 清理連接和資源
        self.logger.info("適配器已關閉")
    
    async def call_api(self, endpoint: str, **params):
        """呼叫平台 API（必須實現）"""
        raise NotImplementedError("需要實現 call_api")
```

#### 主動發送 Meta 事件

適配器應主動發送 meta 事件，讓框架追蹤 Bot 的線上狀態。使用 `emit_meta()` 一行即可完成：

```python
class MyAdapter(BaseAdapter):
    async def _ws_handler(self, websocket):
        bot_id = self.platform  # 註冊的平台名即機器人自身標識

        # Bot 上線
        await self.emit_meta("connect", bot_id, user_name="MyBot")

        try:
            while True:
                data = await websocket.receive_text()
                event = self.convert(data)
                if event:
                    await self.emit_event(event)
        except WebSocketDisconnect:
            pass
        finally:
            # Bot 下線
            await self.emit_meta("disconnect", bot_id)
```

> 詳細的 Bot 狀態管理和 Meta 事件說明請參閱 [適配器最佳實踐 - Bot 狀態管理](best-practices.md#bot-狀態管理與-meta-事件)。

### 5. 實現 Send 類

`At`/`AtAll`/`Reply` 修飾器已由框架 SendDSL 基類內建實現，適配器只需實現 `Raw_ob12` 和具體的發送方法即可。

框架提供兩個關鍵輔助方法：
- `self._apply_modifiers(message)` — 自動合併 At/AtAll/Reply 修飾器到訊息段
- `self.send_context` — 獲取發送上下文字典（`target_type`、`target_id`、`account_id`）

```python
import asyncio

class MyAdapter(BaseAdapter):
    # ... 其他代碼 ...

    class Send(BaseAdapter.Send):

        def Raw_ob12(self, message, **kwargs):
            """
            發送 OneBot12 格式訊息（必須實現）

            使用 _apply_modifiers 自動合併修飾器狀態，
            使用 send_context 獲取發送上下文。
            """
            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs
                )
            return asyncio.create_task(_do_send())

        # Text/Image/Voice/Video/File/Location 已從 SendDSL 基類繼承，
        # 預設委託給 Raw_ob12，無需重複實現。
        # 如需平台特定邏輯，可覆蓋單個方法：
        # def Text(self, text: str):
        #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

**媒體類發送方法（Image/Video/File）實現要點：**

- 基類的預設實現會將 `file` 參數封裝為 OneBot12 訊息段傳給 `Raw_ob12`，適配器需在 `Raw_ob12` 中處理下載/上傳
- `file` 參數應同時支援 `bytes` 二進位資料和 `str` URL 兩種類型
- 當傳入 URL 時，需先下載檔案再上傳到平台
- 平台通常需要先呼叫上傳介面獲取檔案標識，再呼叫發送介面

**檔案動作（upload_file / get_file）與 ep: 資源：**

- `Api` 內部類繼承基類的 `upload_file` / `get_file`：預設先透傳 `call_api`，適配器回傳 `10002`（不支援的動作）時由框架預設檔案後端（`sdk.file`）兜底——`upload_file` 存儲並簽發 `ep:<sha256>` file_id，`get_file` 解析 `ep:` 前綴 id（平台原生 id 不兜底，仍透傳產生它的適配器）
- 平台有原生檔案介面時覆蓋 `Api.upload_file` / `Api.get_file` 映射到平台 API；無原生介面則無需實現，走 `10002` 透傳兜底
- 媒體發送方法（Image/Voice/Video/File）的 `file` 參數支援 `ep:` 框架 file_id：基類經框架檔案映射歸一為本地資源後交適配器上傳，適配器只處理平台上傳語意
- 事件附件直取（`event.get_files()` / `event.get_file()`）將媒體段解析為 `ep:` 資源，用法見 [模組開發入門](../modules/getting-started.md)

**`__getattr__` 魔術方法：**

- 實現方法名大小寫不敏感（`Text`、`text`、`TEXT` 都能呼叫）
- 未定義的方法應回傳提示資訊而非報錯

**`Raw_ob12` 方法：**

- 將 OneBot12 標準訊息格式轉換為平台格式發送
- 使用 `self._apply_modifiers(message)` 自動處理 At/AtAll/Reply 修飾器
- 使用 `**self.send_context` 傳遞發送目標資訊和帳號資訊

### 6. 實現轉換器

```python
# MyAdapter/Converter.py
import time
import uuid

class MyPlatformConverter:
    def convert(self, raw_event):
        """將平台原生事件轉換為 OneBot12 標準格式"""
        if not isinstance(raw_event, dict):
            return None
        
        onebot_event = {
            "id": str(raw_event.get("event_id", uuid.uuid4())),
            "time": int(time.time()),
            "type": self._convert_event_type(raw_event.get("type")),
            "detail_type": self._convert_detail_type(raw_event),
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
    
    def _convert_event_type(self, event_type):
        """轉換事件類型"""
        type_map = {
            "message": "message",
            "notice": "notice"
        }
        return type_map.get(event_type, "unknown")
    
    def _convert_detail_type(self, raw_event):
        """轉換詳細類型"""
        return "private"  # 簡化示例
```

### 7. 實現 Request 類（請求操作）

如果你的平台支援好友請求、群邀請等需要 Bot 做出決策的請求，可以實現 `Request` 內部類：

```python
from ErisPulse import BaseAdapter, RequestDSL

class MyAdapter(BaseAdapter):
    # ... Send 和其他代碼 ...

    class Request(RequestDSL):
        """請求操作實現（好友請求、群邀請等）"""

        # 公開入口 accept()/reject() 由基類提供（scope 授權閘口 + 任務包裝），
        # 適配器只重寫 _do_accept / _do_reject，直接回傳標準回應 dict
        async def _do_accept(self, **kwargs) -> dict:
            """同意請求"""
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=True,
                **kwargs,
            )
            return {
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }

        async def _do_reject(self, **kwargs) -> dict:
            """拒絕請求（與 _do_accept 同構：approve=False）"""
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=False,
                **kwargs,
            )
            return {
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }
```

模組開發者使用方式：

```python
from ErisPulse import request

@request.on_friend_request()
async def handle_friend_request(event):
    # 透過 Event 便捷方法
    await event.approve()
    # 或透過適配器直接操作
    await adapter.myplatform.Request("req_id").accept()
```

> 如果平台不支援請求操作，可以不實現 `Request` 內部類。基類預設回傳 `retcode=10002`（不支援的操作）。詳見 [請求操作規範](../../standards/request-action-spec.md)。

### 8. 建立套件入口

```python
# MyAdapter/__init__.py
from .Core import MyAdapter
```

## 本地開發（免打包）

與模組一致，適配器也可以放入專案的本地插件目錄（預設 `plugins/`，可透過 `ErisPulse.framework.plugins_dir` 配置）直接開發，**無需 `pip install -e .`**：

```bash
# 生成本地適配器插件
epsdk create adapter -n MyAdapter --local
# 生成結構：
# plugins/
# └── MyAdapter/
#     ├── __init__.py
#     ├── Core.py
#     └── Converter.py
```

框架啟動時自動掃描插件目錄並加載其中的模組與適配器（與 entry-point 安裝包同等待遇：啟用狀態、配置聲明、熱更新、卸載清理全部一致）：

- **識別規則**：包目錄（含 `__init__.py`）或單 `.py` 檔案均可；優先識別 `Main` 命名類，否則取插件內首個 `BaseAdapter` / `BaseModule` 子類
- **同名覆蓋**：本地插件與 PyPI 安裝的適配器同名時，本地插件優先（便於覆蓋調試）
- **熱重載**：`sdk.enable_plugin_hot_reload()` 開啟的插件目錄監控同樣覆蓋適配器；適配器代碼級熱重載自 2.11 提供——`await sdk.adapter.reload("平台名")` 或 `await sdk.reload_adapter("平台名")`（語法預檢 → 卸載清理 → 清緩存重導 → 重新註冊拉起，失敗自動回滾；詳見[架構概覽](../../architecture.md)）

### 從本地插件到發布

本地驗證完成後，用 `pack` 子命令把插件一鍵轉換為可發布的標準專案（互動式選擇插件、補全元資訊，生成含 entry-point 的 pyproject）：

```bash
epsdk create pack
# 選擇插件目錄中的插件 → 輸入專案名/描述/作者 → 生成 MyAdapter/ 專案目錄
cd MyAdapter
pip install -e .   # 轉為標準安裝；隨後按發布流程上傳 PyPI
```

> **提示**：轉換完成後建議移除 `plugins/` 中的原件，避免本地插件與安裝包重複加載（兩者同名時本地優先，會讓你誤以為安裝包生效）。

## 依賴聲明（可選，2.8.0+）

適配器可以聲明對其它適配器或模組的依賴，實現適配器間聯動與可選功能：

```python
from typing import ClassVar

class MyAdapter(BaseAdapter):
    # 硬依賴：缺失時跳過啟動（警告 + status=skipped-dependency 事件）
    depends: ClassVar[dict] = {
        "adapters": ["onebot11"],   # 依賴的適配器（按平台名）
        "modules": ["TranslateEngine"],  # 依賴的模組（按註冊名）
    }
    # 軟依賴：缺失不影響啟動；模組加載/卸載時收到回調（可選功能模式）
    optional_modules: ClassVar[list] = ["TranslateEngine"]
```

- **啟動順序**：聲明了模組硬依賴的適配器會**延遲到模組初始化完成後**再啟動
- **軟依賴通知**：`optional_modules`（或模組硬依賴）中的模組被加載時呼叫 `on_dependency_ready(module_name)`；被卸載時呼叫 `on_dependency_lost(module_name)`（預設空實現，可覆寫）——覆寫晚加載與熱重載場景：

```python
async def on_dependency_ready(self, module_name):
    """軟依賴模組就緒：啟用對應可選功能"""
    if module_name == "TranslateEngine":
        self._translate = self.sdk.TranslateEngine

async def on_dependency_lost(self, module_name):
    """軟依賴模組丟失：降級功能"""
    if module_name == "TranslateEngine":
        self._translate = None
```

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

## `__init__` 注意事項

適配器開發中有三個層面可能涉及 `__init__` 重寫。以下是每個層面的正確做法。

### 1. BaseAdapter 層（大多數情況不需要重寫）

`BaseAdapter.__init__(self, sdk=None)` 負責建立 `Send` / `Request` 工廠實例，並自動完成以下工作：

- 接受 `sdk` 參數並設定 `self.sdk`、`self.logger`
- 如果聲明了 `ConfigClass`，可透過 `self.cfg` 實時讀取全域配置
- 如果聲明了 `AccountConfigClass`，可透過 `self.accounts` 實時讀取多帳戶配置

**大多數情況下不需要覆寫 `__init__`**，只需聲明 `ConfigClass` 即可：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # 聲明後框架自動管理配置
    
    async def start(self):
        cfg = self.cfg  # 類型安全，實時讀取
        ...
```

如果確實需要自定義初始化，呼叫 `super().__init__(sdk)` 即可：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # 傳入 sdk
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

### 2. Send 內部類（大多數情況不需要重寫）

`SendDSL.__init__` 負責鏈式呼叫的狀態傳遞（目標類型、目標ID、帳戶等）。**大多數情況下，你只需要重寫方法**（`Raw_ob12`、`Text` 等），不需要重寫 `__init__`。

如果確實需要（比如初始化平台特有的狀態），**必須透傳所有參數**：

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        # 參數：adapter, target_type, target_id, account_id
        def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
            super().__init__(adapter, target_type, target_id, account_id)  # ← 必須透傳
            self._my_state = None  # 平台特有初始化
```

**為什麼必須透傳？** 鏈式呼叫的每一步都透過 `self.__class__(...)` 建立新實例：

```python
adapter.Send.To("user", "123")               # → Send(adapter, "user", "123", None)
adapter.Send.To("user", "123").Using("bot1")  # → Send(adapter, "user", "123", "bot1")
```

如果 `__init__` 簽名不匹配或沒調 `super()`，鏈式呼叫就會中斷。

### 3. Request 內部類（大多數情況不需要重寫）

與 Send 同理。參數為 `adapter`, `request_id`, `account_id`：

```python
class MyAdapter(BaseAdapter):
    class Request(RequestDSL):
        # 參數：adapter, request_id, account_id
        def __init__(self, adapter, request_id=None, account_id=None):
            super().__init__(adapter, request_id, account_id)  # ← 必須透傳
            self._my_state = None  # 平台特有初始化
```

### 總結

| 層面 | 什麼時候重寫 | 必須做的事 |
|------|------------|-----------|
| **BaseAdapter** | 需要自定義初始化邏輯時 | `super().__init__(sdk)` （傳入 sdk 參數） |
| **Send 內部類** | 需要初始化發送相關狀態時 | `super().__init__(adapter, target_type, target_id, account_id)` |
| **Request 內部類** | 需要初始化請求相關狀態時 | `super().__init__(adapter, request_id, account_id)` |
| 三個層面 | 大多數情況 | **聲明 ConfigClass 即可，不碰 `__init__`** |

### 9. 連接資訊與路由發現

適配器註冊路由後，框架會記錄所有路由資訊。使用者可以透過以下 API 查看適配器的連接位址：

```python
from ErisPulse import sdk

# 獲取適配器完整連接資訊
info = sdk.adapter.get_connection_info("myplatform")
# {
#   "platform": "myplatform",
#   "status": "started",
#   "connection": {
#     "base_url": "http://localhost:8080",
#     "http_routes": [
#       {"path": "/myplatform/webhook", "method": "POST",
#        "url": "http://localhost:8080/myplatform/webhook"}
#     ],
#     "websocket_routes": [
#       {"path": "/myplatform/ws",
#        "url": "ws://localhost:8080/myplatform/ws"}
#     ]
#   }
# }

# 列出所有命名空間（適配器/模組）的路由
namespaces = sdk.router.list_namespaces()
# {"myplatform": {"http": ["/myplatform/webhook"], "websocket": ["/myplatform/ws"]}}

# 獲取命名空間的完整連接 URL
urls = sdk.router.get_module_urls("myplatform")
# {"base_url": "http://localhost:8080", "http": [...], "websocket": [...]}

# 獲取命名空間的詳細路由資訊
routes = sdk.router.get_module_routes("myplatform")
# {"http": [{"path": "/myplatform/webhook", "methods": ["POST"]}],
#  "websocket": [{"path": "/myplatform/ws", "auth": false}]}
```

> **提示**：`get_connection_info()` 回傳的資訊適合展示給使用者（如 WebUI），幫助使用者配置平台側的回調位址或 WebSocket 連接位址。路由註冊時的 `module_name` 必須與適配器在 ErisPulse 中註冊的 `platform` 名稱完全一致，否則路由發現將無法正確關聯。

### 10. SSE (Server-Sent Events) 支援

ErisPulse 內建了伺服器無關的 SSE 支援，模組和適配器可以透過 `@sdk.router.sse()` 註冊 SSE 端點。

#### 基本使用

```python
import asyncio
from ErisPulse import sdk

@sdk.router.sse("MyModule", "/events")
async def event_stream(sse):
    """推送 SSE 事件"""
    count = 0
    while not sse.closed:
        await sse.send({"count": count}, event="update")
        count += 1
        await asyncio.sleep(1)
```

#### 使用請求參數

處理器可以聲明 `request` 參數來存取客戶端請求資訊：

```python
@sdk.router.sse("MyModule", "/events")
async def event_stream(request, sse):
    token = request.query_params.get("token")
    if not validate_token(token):
        await sse.close()
        return

    while not sse.closed:
        data = await fetch_data(token)
        await sse.send(data)
        await asyncio.sleep(5)
```

#### SseEmitter API

| 方法 | 說明 |
|------|------|
| `sse.send(data, event=None, id=None, retry=None)` | 發送 SSE 事件。非 str 的 data 自動 JSON 序列化 |
| `sse.close()` | 優雅關閉 SSE 連接（安全呼叫，可多次） |
| `sse.closed` | 連接是否已關閉 |
| `sse.request` | 客戶端請求抽象 `HttpRequest`（可用於讀取 query params、headers；未提供時為 `None`） |

#### 在 RouteGroup 中使用

```python
api = sdk.router.group("MyModule", "/api", version="1")

@api.sse("/events")
async def events(sse):
    await sse.send({"msg": "hello"})
```

#### 路由發現

SSE 路由會自動出現在路由發現 API 中：

```python
# list_namespaces 會包含 "sse" 鍵
sdk.router.list_namespaces()
# {"MyModule": {"http": [...], "websocket": [...], "sse": ["/MyModule/events"]}}

# get_module_routes 會標記 streaming: true
sdk.router.get_module_routes("MyModule")
# {"http": [...], "websocket": [...], "sse": [{"path": "/MyModule/events", "streaming": true}]}

# get_module_urls 會生成完整 URL
sdk.router.get_module_urls("MyModule")
# {"sse": [{"path": "/MyModule/events", "url": "http://localhost:8080/MyModule/events"}]}
```

> **伺服器無關設計**：`SseEmitter` 透過回調與底層 HTTP 框架解耦。框架提供了 `register_sse()` 和 `@sse` 裝飾器作為統一的註冊入口，適配器無需直接依賴任何底層 HTTP 框架即可實現 SSE 端點。



### 适配器核心概念

# 適配器核心概念

> [!TIP]
> **何時需要閱讀這篇**：在開發適配器的過程中必讀（BaseAdapter / SendDSL / 生命周期等核心機制的完整說明）。若只想起步，可先閱讀 [適配器開發入門](getting-started.md)，遇到「為什麼」層面的疑問再回到本篇查閱。

本文解釋適配器的運行機制：AdapterManager 如何註冊與分發事件、`BaseAdapter` 在初始化時替你做了什麼、配置與多帳戶如何聲明——寫適配器時遇到「為什麼要這樣寫」的疑問，請在這裡查找。

## 適配器架構

### 組件關係

```
正向轉換（接收方向）                           反向轉換（發送方向）
─────────────────                           ─────────────────
                                             
┌──────────────────┐                        ┌──────────────────┐
│ 平台原生事件     │                        │ 模組建構訊息     │
└────────┬─────────┘                        └────────┬─────────┘
         │                                           │
         ↓                                           ↓
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│                  │   │ 適配器 (MyAdapter) │   │ Send.Raw_ob12()  │
│  Converter       │   │ ┌──────────────┐ │   │ (反向轉換入口)   │
│  (事件轉換器)    │──→│ │              │ │   │                  │
└──────────────────┘   │ │              │ │   └────────┬─────────┘
                       │ └──────────────┘ │            │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ 平台 API 調用    │
                       │ OneBot12 標準事件 │    └────────┬─────────┘
                       └────────┬─────────┘             │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ 標準回應格式     │
                       │ 事件系統         │    └──────────────────┘
                       └────────┬─────────┘
                                │
                                ↓
                       ┌──────────────────┐
                       │ 模組 (處理事件)  │
                       └──────────────────┘
```

**核心對稱性**：
- **正向轉換**（Converter）：平台原生事件 → OneBot12 標準事件，原始資料保留在 `{platform}_raw`
- **反向轉換**（Raw_ob12）：OneBot12 消息段 → 平台 API 調用，回傳標準回應格式

## AdapterManager 適配器管理器

`AdapterManager` 是 ErisPulse 適配器系統的核心組件，負責管理所有平台適配器的註冊、啟動、關閉和事件分發。

### 核心功能

- **適配器註冊**：註冊和管理多個平台適配器
- **生命週期管理**：控制適配器的啟動和關閉
- **事件分發**：分發 OneBot12 標準事件和平台原生事件
- **配置管理**：管理適配器的啟用/禁用狀態
- **中間件支援**：支援 OneBot12 事件中間件

### 基本使用

```python
from ErisPulse import sdk

# 註冊適配器（通常由 Loader 自動完成）
sdk.adapter.register("myplatform", MyPlatformAdapter)

# 啟動所有適配器
await sdk.adapter.startup()

# 啟動指定適配器
await sdk.adapter.startup(["myplatform"])
# 啟動全部適配器
await sdk.adapter.startup()

# 獲取適配器實例
my_adapter = sdk.adapter.get("myplatform")
# 或透過屬性存取
my_adapter = sdk.adapter.myplatform

# 關閉所有適配器
await sdk.adapter.shutdown()
```

### 啟動和關閉

#### 啟動適配器

```python
# 啟動所有已註冊的適配器
await sdk.adapter.startup()

# 啟動指定平台
await sdk.adapter.startup(["platform1", "platform2"])
```

**啟動流程：**

1. 提交 `adapter.start` 生命週期事件
2. 提交 `adapter.status.change` 事件（starting）
3. 並行啟動各個適配器
4. 如果啟動失敗，自動重試（指數退避策略）
5. 啟動成功後提交 `adapter.status.change` 事件（started）

**重試機制：**

- 前 4 次重試：60秒、10分鐘、30分鐘、60分鐘
- 第 5 次及以後：3 小時固定間隔

#### 關閉適配器

```python
# 關閉所有適配器
await sdk.adapter.shutdown()
```

**關閉流程：**

1. 提交 `adapter.stop` 生命週期事件
2. 調用所有適配器的 `shutdown()` 方法
3. 關閉路由伺服器
4. 清空事件處理器
5. 提交 `adapter.stopped` 生命週期事件

### 配置管理

#### 檢查平台狀態

```python
# 檢查平台是否已註冊
exists = sdk.adapter.exists("myplatform")

# 檢查平台是否啟用
enabled = sdk.adapter.is_enabled("myplatform")

# 使用 in 操作符
if "myplatform" in sdk.adapter:
    print("平台存在且已啟用")
```

#### 列出平台

```python
# 列出所有已註冊的平台
platforms = sdk.adapter.list_registered()

# 列出所有平台及其狀態
status_dict = sdk.adapter.list_items()
# 回傳: {"platform1": true, "platform2": false, ...}

# 獲取已啟用的平台列表
enabled_platforms = [p for p, enabled in status_dict.items() if enabled]
```

### 事件監聽

#### OneBot12 標準事件

```python
from ErisPulse import sdk

# 監聽所有平台的標準訊息事件
@sdk.adapter.on("message")
async def handle_message(data):
    print(f"收到OneBot12訊息: {data}")

# 監聽特定平台的標準訊息事件
@sdk.adapter.on("message", platform="myplatform")
async def handle_platform_message(data):
    print(f"收到 myplatform 訊息: {data}")

# 監聽所有事件
@sdk.adapter.on("*")
async def handle_any_event(data):
    print(f"收到事件: {data.get('type')}")
```

#### 平台原生事件

```python
# 監聽特定平台的原生事件
@sdk.adapter.on("raw_event_type", raw=True, platform="myplatform")
async def handle_raw_event(data):
    print(f"收到原生事件: {data}")

# 監聽所有平台的原生事件（通配符）
@sdk.adapter.on("*", raw=True)
async def handle_all_raw_events(data):
    print(f"收到原生事件: {data}")
```

#### 事件分發機制

當呼叫 `adapter.emit(event_data)` 時：

1. **中間件處理**：先執行所有 OneBot12 中間件
2. **標準事件分發**：分發到匹配的 OneBot12 事件處理器
3. **原生事件分發**：如果存在原始資料，分發到原生事件處理器

**匹配規則：**

- 精確匹配：`@sdk.adapter.on("message")` 只匹配 `message` 事件
- 通配符：`@sdk.adapter.on("*")` 匹配所有事件
- 平台過濾：`platform="myplatform"` 只分發指定平台的事件

### 中間件

#### 添加中間件

```python
@sdk.adapter.middleware
async def logging_middleware(data):
    """日誌記錄中間件"""
    print(f"處理事件: {data.get('type')}")
    return data  # 必須回傳資料

@sdk.adapter.middleware
async def filter_middleware(data):
    """事件過濾中間件"""
    # 過濾不需要的事件
    if data.get("type") == "notice":
        return None  # 回傳 None 時中間件鏈會忽略該回傳值，保留原資料繼續傳遞
    return data  # 必須回傳資料以繼續傳遞
```

#### 中間件回傳契約

| 回傳值 | 行為 |
|--------|------|
| `dict` | 改寫事件載荷（後續處理器收到改寫後的事件） |
| `None` | 放行，載荷不變（輸出 WARNING 提示——建議顯式 `return data`） |
| `False` | **否決**：事件被丟棄，不進入任何處理器、無任何出站副作用 |

否決適用於防火牆、限流、黑名單等「在事件層面直接丟棄」的場景（此前只能用高優先級事件處理器繞行實現）。否決時框架輸出 TRACE 日誌並觸發 `adapter.event.blocked` 生命週期鈎子（攜帶 `middleware` 中間件名、完整 `event`、`platform` / `event_type` / `detail_type`），便於排查「事件為什麼沒回應」：

```python
@sdk.adapter.middleware
async def rate_limit_middleware(data):
    """限流中間件"""
    if _is_rate_limited(data):
        return False  # 否決：事件被丟棄
    data["rate_marked"] = True
    return data

@sdk.lifecycle.on("adapter.event.blocked")
async def on_event_blocked(data):
    print(f"事件被 {data['middleware']} 否決: {data['event_type']}")
```

#### 中間件執行順序

中間件按照註冊順序執行，後註冊的中間件先執行。

> **注意**：如果中間件回傳 `None`（例如忘記 `return data`），框架會忽略該回傳值並保留原資料繼續傳遞，同時輸出 warning 級別日誌。這確保了單個中間件的失誤不會導致整個事件鏈中斷。

```python
# 註冊順序
sdk.adapter.middleware(middleware1)  # 最後執行
sdk.adapter.middleware(middleware2)  # 中間執行
sdk.adapter.middleware(middleware3)  # 最先執行

# 執行順序：middleware3 -> middleware2 -> middleware1
```

### 獲取適配器實例

#### get() 方法

```python
adapter = sdk.adapter.get("myplatform")
if adapter:
    await adapter.Send.To("user", "123").Text("Hello")
```

#### 屬性存取

```python
# 透過屬性名存取（不區分大小寫）
adapter = sdk.adapter.myplatform
await adapter.Send.To("user", "123").Text("Hello")
```

## BaseAdapter 基類

### 基本結構

```python
from dataclasses import dataclass, field
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BotAccountConfig

@dataclass
class MyConfig(BaseConfig):
    """適配器配置（聲明後框架自動管理）"""
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 1},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig  # 聲明配置類
    
    # 無需覆寫 __init__，框架自動處理：
    # - self.sdk, self.logger
    # - self.cfg（類型安全的配置實例，即時讀取）
    # - self.Send, self.Request
    
    async def start(self):
        """啟動適配器（必須實現）"""
        cfg = self.cfg  # 自動加載的類型安全配置
        pass
    
    async def shutdown(self):
        """關閉適配器（必須實現）"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """呼叫平台 API（必須實現）"""
        pass
```

### 配置管理

框架提供了宣告式配置管理，透過 dataclass 定義配置結構，框架自動處理加載、驗證和範本生成。

#### 單帳戶配置

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class TelegramConfig(BaseConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "telegram.token", "default": "Bot Token"},
        "required": True,
        "secret": True,
        "ui": {"widget": "password", "group": "basic", "order": 1},
    })
    proxy: str = field(default="", metadata={
        "description": {"i18n": "telegram.proxy", "default": "代理地址"},
        "ui": {"widget": "text", "group": "advanced", "order": 10},
    })

class TelegramAdapter(BaseAdapter):
    ConfigClass = TelegramConfig
    
    async def start(self):
        cfg = self.cfg  # 類型安全，即時讀取
        if not cfg.token:
            raise ValueError("未配置 Token")
        await self._connect(cfg.token, proxy=cfg.proxy)
```

#### 多帳戶配置

`BotAccountConfig` 基類提供 `enabled` 和 `name` 字段。絕大多數適配器能從平台協議或登入回應中自動獲取 bot_id，在事件轉換時注入到帳戶配置中。：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

# 大多數適配器：bot_id 運行時自動獲取，無需配置
@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Token"},
        "required": True,
    })

# 如果登入時無法獲取 bot_id，可以讓使用者在配置中填寫
@dataclass
class YunhuBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={
        "description": {"i18n": "yunhu.bot_id", "default": "機器人ID"},
        "required": True,
    })
    token: str = field(default="", metadata={
        "description": {"i18n": "yunhu.token", "default": "Token"},
        "required": True,
    })

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            user_id = await self._login(name, account)
            await self.emit_meta("connect", user_id)
```

#### metadata 約定

欄位 metadata 同時服務於 TOML 注釋生成和 WebUI 表單渲染：

```python
metadata = {
    "description": str | dict,  # 欄位描述（支援 i18n）
    "required": bool,         # 是否必填（驗證 + WebUI 必填標記）
    "secret": bool,           # 是否敏感（WebUI 顯示為 ***，日誌中脫敏）
    "example": bool,          # 不落盤標誌：不寫入 config.toml（預設值/範本均排除），
                              # 僅渲染進 config.full.example；schema 帶 "example": true 標記，
                              # CLI 配置向導預設跳過；使用者手動設定後正常持久化
    "min": number, "max": number,  # 數值範圍驗證
    "ui": {                   # WebUI 控件配置（舊名 "webui" 仍兼容）
        "widget": str,        # 控件類型: "text" | "switch" | "select" | "number" | "password"
        "group": str,         # 分組: "basic" | "advanced" | "connection" 等
        "order": int,         # 排序權重（越小越靠前）
        "options": list,      # select 控件的可選項 [{label, value}]，label 支援 i18n
        "placeholder": str | dict,  # 輸入框佔位符（支援 i18n）
    },
    "extra": dict,            # 預留擴展欄位（透傳到 schema）
}
```

所有使用者可見的文本欄位均支援 i18n，統一採用 `{"i18n": "key", "default": "文本"}` 格式，
純字串則原樣透傳（向後相容）。支援的 i18n 欄位：

| 欄位 | 位置 | 說明 |
|------|------|------|
| `description` | field metadata | 欄位描述 |
| `options[].label` | `ui.options` | select 控件選項標籤 |
| `placeholder` | `ui.placeholder` | 輸入框佔位符 |
| `group_labels` | `_schema_meta` | 分組顯示名（Dashboard 分區標題） |

使用 i18n 時，需提前將翻譯鍵註冊到 i18n 系統（詳見 [i18n 文檔](../../advanced/i18n.md#配置欄位多語言)）。

**description / placeholder / options label** 範例：

```python
token: str = field(
    default="",
    metadata={
        "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
        "ui": {
            "widget": "text",
            "placeholder": {"i18n": "my_adapter.token.ph", "default": "請輸入 Token"},
        },
    },
)
mode: str = field(
    default="a",
    metadata={
        "description": {"i18n": "my_adapter.mode", "default": "模式"},
        "ui": {
            "widget": "select",
            "options": [
                {"label": {"i18n": "my_adapter.mode.a", "default": "選項A"}, "value": "a"},
                {"label": "純字串標籤", "value": "b"},  # 純字串原樣透傳
            ],
        },
    },
)
```

**group_labels** 範例（在配置類定義後聲明）：

```python
MyConfig._schema_meta = {
    "group_labels": {
        "basic": {"i18n": "my_adapter.group.basic", "default": "基本設定"},
        "advanced": {"i18n": "my_adapter.group.advanced", "default": "進階設定"},
    }
}
```

框架的 `resolve_config_schema()` 會根據當前語言自動解析上述所有欄位的 i18n 鍵；
`get_config_schema()` 則原樣透傳 i18n 字典，由前端自行解析。

#### docstring 自动生成欄位描述（v2.8.0+）

未在 metadata 中聲明 `description` 的欄位，框架會自動從配置類 docstring 中
提取欄位說明作為兜底，支援兩種常見風格（可混用）：

```python
@dataclass
class MyConfig(BaseConfig):
    """
    MyAdapter 配置

    :ivar endpoint: 平台 API 地址        # reST 風格
    :ivar timeout: 請求超時秒數
    """

    endpoint: str = "https://api.example.com"   # 無 metadata description → 注釋/描述取 docstring
    timeout: int = 30

    # Google 風格同樣支援（Attributes: 段）：
    # Attributes:
    #     endpoint: 平台 API 地址
```

優先級：**metadata description > docstring 欄位說明 > 空**。
i18n 字典形式的 description 不受影響（始終優先）。

#### 嵌套配置（v2.8.0+）

欄位類型為嵌套 dataclass 時，框架遞迴處理：schema 以 `"type": "table"` +
`"fields"` 子樹承載（WebUI 渲染為可摺疊嵌套分組），TOML 範本渲染為 `[子表]` 節，
預設值 / 填充 / 驗證 / i18n 解析均遞迴生效。

```python
@dataclass
class RetryConfig(BaseConfig):
    """重試策略

    :ivar max_retries: 最大重試次數
    """
    max_retries: int = 3
    backoff: float = 0.5

@dataclass
class MyConfig(BaseConfig):
    """MyAdapter 配置"""
    endpoint: str = "https://api.example.com"
    retry: RetryConfig = field(default_factory=RetryConfig)   # 嵌套配置段
```

生成的 TOML 範本：

```toml
endpoint = "https://api.example.com"

[retry]
# 最大重試次數
max_retries = 3
backoff = 0.5
```

> 嵌套類型建議使用直接類型註解；字串註解（如延遲求值場景）需保證
> 類型可從配置類所在模組全域、`__qualname__` 外層類命名空間或類屬性中按名解析。

#### 不落盤的 example 字段（v2.8.0+）

```python
gc_interval: int = field(default=300, metadata={"example": True})
```

帶 `example: True` 的欄位：

- 不寫入 config.toml（適配器/模組配置範本與預設值均排除，運行時走代碼預設值）
- 僅渲染進專案內 `config.full.example`（供使用者參考，按需手動複製到 config.toml）
- schema 中帶 `"example": true` 標記（面板可自行決定展示策略），CLI 配置向導預設跳過
- 使用者手動設定該鍵後正常持久化、正常熱更新（使用者顯式意圖優先）

適合「繁雜又很少觸碰」的進階配置項，保持使用者的 config.toml 最小化。

> ⚠️ `_schema_meta` 是類級元資料（非配置欄位）。若在 dataclass 類體內部宣告，
> 必須加 `ClassVar` 註解（`_schema_meta: ClassVar[dict] = {...}`），否則會被
> dataclass 視為普通欄位。框架對下劃線前綴欄位已做防禦性排除（不進入任何
> schema / 範本 / 預設值 / 驗證輸出），但仍建議規範宣告。

### 声明式翻譯鍵（v2.7.0+）

適配器可以像宣告 `ConfigClass` 一樣，透過嵌套類 `I18nClass` 集中宣告翻譯鍵。
框架會在 `__init__` 階段（配置範本生成之前）自動註冊所有宣告的翻譯鍵，
確保配置描述中引用的 i18n 鍵在生成範本時已可用。

```python
from ErisPulse.Core.Bases import BaseAdapter, BaseI18n, I18nKey

class MyAdapter(BaseAdapter):
    class I18nClass(BaseI18n):
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API 地址",
        )
        token: I18nKey = I18nKey(
            default="Platform Token",
            zh_CN="平台 Token",
            zh_TW="平台權杖",
            en="Platform Token",
            ja="プラットフォームトークン",
            ru="Токен платформы",
        )
```

> ``I18nKey.default`` 是**語言無關的兜底文本**，不會註冊到任何語言。
> 要讓翻譯生效，必須顯式傳入至少一個語言參數。

詳細用法（鍵路徑規則、顯式 key 參數等）見 [i18n 文檔](../../advanced/i18n.md#推薦寫法通過-i18nclass-宣告翻譯鍵-v270)。

### 声明式事件擴展方法（v2.7.0+）

適配器可以透過 `EventMixin` 集中宣告平台特有的事件擴展方法，框架自動註冊到當前平台。

```python
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    class EventMixin:
        def get_chat_name(self):
            """獲取聊天名稱"""
            return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

        def is_official_message(self):
            """判斷是否為官方訊息"""
            raw = self.get("myplatform_raw", {})
            return raw.get("sender", {}).get("is_official", False)
```

註冊後，事件物件直接呼叫這些方法：

```python
@message.on_group_message()
async def handler(event):
    if event.is_official_message():
        chat_name = event.get_chat_name()
        await event.reply(f"[{chat_name}] 官方訊息已收到")
```

> 適配器的事件擴展方法註冊到自身平台（``self._platform``）。
> 模組如需跨平台事件擴展，請使用原有的 ``register_event_mixin()`` API。

#### 帳戶解析

適配器實作 `call_api` 時，需要把帳戶標識解析為具體帳戶配置。框架把帳戶綁定（`Using()` 或事件鏈自動綁定的結果）以標準欄位 `account_id` 傳入 `call_api`，並按適配器的實際消費方式自動適配——三種消費形態任選其一，框架按簽名參數名與函數體常量探測，與參數位置無關：

```python
# 形態一（推薦）：簽名聲明標準名
async def call_api(self, endpoint: str, account_id: str | None = None, **params):
    name, account = self._resolve_account(account_id)
    # name: 帳戶名, account: 配置實例

# 形態二（存量相容）：舊名 _account_id，框架自動把 account_id 改寫為舊名下發
async def call_api(self, endpoint: str, _account_id: str | None = None, **params):
    name, account = self._resolve_account(_account_id)

# 形態三：函數體內從 params 取（被常量探測識別）
async def call_api(self, endpoint: str, **params):
    account_id = params.pop("account_id", None)
    name, account = self._resolve_account(account_id)
```

> 適配器未消費帳戶欄位時，框架剔除該欄位（避免洩漏進平台參數）並提示一次 WARNING；單帳戶適配器可不消費（解析回退第一個啟用帳戶）。

解析策略：帳戶名匹配 → `bot_id` 欄位匹配 → 其他 str 欄位匹配 → 第一個啟用帳戶。

**執行期識別與持久化**（2.12+）：適配器在連線建立 / 事件到達時呼叫 `self.update_bot_id(account_name, bot_id)`——框架維護 bot_id → 帳戶註冊表（解析鏈第一優先級），並在值變化時把 `accounts.<帳戶名>.bot_id` 寫入配置儲存：重啟後帳戶實例重建即自帶 bot_id，第二帳戶等場景的解析不再依賴帳戶活動回填（消除重啟窗口期）。

#### 配置熱更新

子類可覆寫 `on_config_update()` 回應配置變更：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def on_config_update(self, old_config, new_config):
        if old_config.token != new_config.token:
            self.logger.info("Token 已更新，將重新連線")
```

### 初始化過程

框架在 `BaseAdapter.__init__(self, sdk=None)` 中自動完成以下工作：

1. **SDK 引用**：設定 `self.sdk`、`self.logger`
2. **Send/Request 工廠**：建立 `self.Send` 和 `self.Request`
3. **配置範本**：如果聲明了 `ConfigClass`，自動產生預設配置範本（首次）
4. **帳戶範本**：如果聲明了 `AccountConfigClass`，自動產生預設帳戶範本（首次）
5. **EventMixin 註冊**：如果聲明了 `EventMixin`，在 `AdapterManager` 注入平台名後自動註冊

配置透過 `self.cfg` / `self.accounts` 即時讀取（每次存取都從配置儲存讀取最新值）。`self.config` 作為 `self.cfg` 的相容別名仍可使用。

大多數適配器無需覆寫 `__init__`。如需自定義初始化：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # 傳入 sdk
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

## Send 消息發送 DSL

### 繼承關係

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        """Send 嵌套類，繼承自 BaseAdapter.Send"""
        pass
```

### 可用屬性

`Send` 類在呼叫時會自動設定以下屬性：

| 屬性 | 說明 | 設定方式 |
|-----|------|---------|
| `_target_id` | 目標ID | `To(id)` 或 `To(type, id)` |
| `_target_type` | 目標類型 | `To(type, id)` |
| `_target_to` | 簡化目標ID | `To(id)` |
| `_account_id` | 發送帳戶ID | `Using(account_id)` |
| `_adapter` | 適配器實例 | 自動設定 |
| `_at_user_ids` | @用戶列表 | `At(user_id)` |
| `_reply_message_id` | 回覆的訊息ID | `Reply(message_id)` |
| `_at_all` | 是否@全體 | `AtAll()` |

> **推薦**：使用 `self.send_context` 屬性一次性獲取 `target_type`、`target_id`、`account_id`，比直接存取實例變數更清晰。

### 框架輔助方法

| 方法/屬性 | 說明 |
|-----------|------|
| `self._apply_modifiers(message)` | 將 At/AtAll/Reply 修飾器狀態合併到訊息段列表 |
| `self.send_context` | 回傳 `{target_type, target_id, account_id}` 字典；`account_id` 未顯式指定時兜底當前事件分發鏈路的觸發帳戶 |

### 基本方法

適配器只需實作 `Raw_ob12`，標準方法（Text/Image/Voice/Video/File）已從 `SendDSL` 基類繼承並預設委託給它：

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """必須實作：OneBot12 消息段 → 平台 API"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    # Text/Image/Voice/Video/File 已從基類繼承，自動委託 Raw_ob12，無需重複實作
    # 如需平台特定邏輯，可覆蓋單個方法：
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 鏈式修飾方法

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self
```

## 事件轉換器

### 轉換流程

```
平台原始事件
    ↓
Converter.convert()
    ↓
OneBot12 標準事件
```

### 必需欄位

所有轉換後的事件必須包含：

```python
{
    "id": "事件唯一標識",          # 同一帳戶重推同一事件必須相同（框架據此去重）
    "time": 1234567890,           # 10位 Unix 時間戳記
    "type": "message/notice/request/meta",
    "detail_type": "事件詳細類型",
    "platform": "平台名稱",
    "message_id": "訊息ID",        # 訊息類事件必須
    "self": {
        "platform": "平台名稱",
        "user_id": "機器人ID"     # 必須與 bot_id 一致
    },
    "{platform}_raw": {...},       # 原始資料（必須）
    "{platform}_raw_type": "..."    # 原始類型（必須）
}
```

> 事件 `id` 需帶帳戶維度：同一帳戶重推同一事件保持相同 `id`，不同帳戶收到同一條群組訊息時 `id` 必須不同（例如 `f"{self.user_id}:{post_type}:{message_id}"`）。

### 跨帳戶重複受理（框架注入欄位）

多帳戶轉接器的多個帳戶在同一群組/會話時，同一物理訊息會經各帳戶先後到達。框架在 `ErisPulse.framework.cross_account_policy != "off"` 時自動做內容級關聯（同平台 + 同會話 + 同發送者 + 同 `alt_message` 在短時間窗口內），轉接器無需參與：

- `mark`：後續副本注入頂層欄位 `"multi_receipt": {"event_id": 首受理事件id, "self_id": 首受理帳戶}` 後照常分發，模組讀取該欄位自行裁決
- `drop`：後續副本在分發入口直接丟棄
- **at 點名優待**：`message` 段的 mention 目標命中接收帳戶自身身份（`self.user_id` / `self.account_id`）的副本不參與關聯（`mark` / `drop` 均豁免）——被點名的帳戶必定收到自己的事件，`drop` 不會誤傷 @ 驅動的多帳戶模組；@ 訊息可能在多個帳戶各分發一次，@ 驅動模組用 `on_at_message` 條件天然只回應一次

#### 會話帳戶綁定（精確歸屬聲明）

內容級關聯靠啟發式判定「誰先到誰贏」；需要**精確聲明會話歸屬**時，用 `ErisPulse.framework.session_accounts` 設定把會話綁定到唯一帳戶：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"   # 推薦前綴鍵：會話類型:會話ID → 歸屬帳戶 bot_id
"643319481" = "1325859446"         # 裸鍵相容寫法：符合該會話 ID 的全部會話類型
```

> 前綴鍵隔離同數值的異類型會話（群組 `group:123` 與私聊 `user:123` 互不影響）；裸鍵是相容寫法，綁定後該會話 ID 的群聊與私聊一併歸屬。

- 綁定**獨立於 `cross_account_policy` 生效**（設定綁定即等於為該會話開啟去重）：歸屬帳戶的事件照常分發，其他帳戶副本在分發入口丟棄
- **at 點名優待同樣生效**：被 @ 的非歸屬帳戶副本仍放行
- 綁定即時讀取設定，熱更新生效；未設定綁定的會話完全不受影響
- 適用於「單會話多帳戶只想讓一個帳戶回應」的部署：比內容級關聯更精確，無 3 秒窗口與內容比對的啟發式誤差

`multi_receipt` 為框架注入的可選欄位，轉接器 Converter 不產出也不消費；策略預設 `off` 時事件結構與既有契約完全一致。

#### 三層去重機制分工

| 機制 | 設定 | 攔截什麼 | 判定依據 |
|------|------|----------|----------|
| 事件冪等去重 | `ErisPulse.framework.event_dedupe`（預設開） | 同一事件 id 的重連重推（同連線） | 事件 `id` |
| 本號回聲過濾 | `ErisPulse.event.message.ignore_self`（預設開） | 接收帳戶自己的訊息（發送者 == 接收帳戶） | `self.user_id` vs `user_id` |
| 跨帳戶重複受理 | `ErisPulse.framework.cross_account_policy`（預設 `off`，`drop` 啟用） | **同一物理訊息經其它帳戶的副本**——多帳戶同群組時 bot A 發言、bot B 也收到一份（mention 命中本帳戶的副本豁免） | 內容級關聯（同平台 + 同會話 + 同發送者 + 同內容，短時間窗口），鍵不含 self_id |

**典型場景——多帳戶同群組複讀**：bot A 發言，同群組的其他帳戶（bot B）也會收到一份，複讀類模組看到同一內容出現兩次。啟用 `cross_account_policy = "drop"` 後，後續帳戶的副本在分發入口丟棄，任何模組至多看到一次。**例外：at 點名訊息**——被 @ 的帳戶副本始終放行（@ 驅動模組依賴它回應），其餘帳戶副本照常去重。

與 `ignore_self` 的語義正交，兩者組合決定可見次數：

| 組合 | 複讀模組看到 bot A 的訊息 |
|------|--------------------------|
| `drop` + `ignore_self = true`（預設） | 0 或 1 次（先到副本若經 A 自身連線則被 ignore_self 攔截）——**永不 2 次** |
| `drop` + `ignore_self = false` | 恆定恰好 1 次 |

> 不建議把 `ignore_self` 的語義擴展為「排除本機全部帳戶」：該判定依賴接收事件的 `self.user_id`（綁定未建立的窗口期會失效，見上文「執行期識別與持久化」），而跨帳戶關聯是內容級判定，不依賴 self 資訊；且「逐帳戶接收」是跨帳戶日誌 / 同步類模組的既有依賴，收窄語義屬於隱式破壞。跨帳戶去重交給 `cross_account_policy`。

### 轉換器範例

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """將平台原生事件轉換為 OneBot12 標準格式"""
        if not isinstance(raw_event, dict):
            return None
        
        # 產生事件 ID
        event_id = raw_event.get("event_id") or str(uuid.uuid4())
        
        # 轉換時間戳記
        timestamp = raw_event.get("timestamp")
        if timestamp and timestamp > 10**12:
            timestamp = int(timestamp / 1000)
        else:
            timestamp = int(timestamp) if timestamp else int(time.time())
        
        # 轉換事件類型
        event_type = self._convert_type(raw_event.get("type"))
        detail_type = self._convert_detail_type(raw_event)
        
        # 建構標準事件
        onebot_event = {
            "id": str(event_id),
            "time": timestamp,
            "type": event_type,
            "detail_type": detail_type,
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
```

## 連接管理

### start() 的兩種正確寫法

客戶端模式的適配器（WebSocket 客戶端、HTTP 輪詢等）需要在 `start()` 裡拉起一個
常駐連接循環。框架支援兩種寫法，**都正確，但只能二選一**：

**寫法一：spawn-返回式（推薦）**——經 `spawn_client_loop()` 把循環調度為歸屬本平台
的後台任務，`start()` 立即返回：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # 循環任務歸屬 self._platform：shutdown 時框架自動取消
        self.spawn_client_loop(self._connect_loop())
        # start 到這裡就結束——"啟動即成功"，連接失敗由循環內重試

    async def _connect_loop(self):
        while True:
            try:
                await self._connect_and_receive()   # 斷開拋異常 → 下方退避
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)              # 循環內自行退避重連
```

**寫法二：常駐式**——`start()` 直接 `await` 連接循環，永不返回：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        await self._connect_loop()   # 常駐不返回；循環拋異常 = start 失敗
```

兩種寫法的差異與共同點：

| | spawn-返回式 | 常駐式 |
|---|---|---|
| `start()` 返回時機 | 拉起循環後立即返回 | 連接循環退出/失敗時（框架按退避策略重試） |
| 連接失敗處理 | 循環內自行捕獲退避 | 異常上拋，交給框架的重試鏈 |
| 適用場景 | 需要快速返回啟動確認（多連接、註冊路由後還要拉起其它任務） | "連接即啟動"語義的簡單實現 |

`spawn_client_loop(coro, *, name="client_loop")` 是寫法一的調度入口：任務按
`self._platform` 歸屬登記，適配器 `shutdown()` 時框架按歸屬自動取消，無需自己
管理任務句柄；循環內未捕獲的異常會自動留痕（預期的斷連重連請在循環內自行捕獲）。

> **唯一錯誤寫法是混用**：spawn 之後又 `await` 同一個循環——這會讓 `start()`
> 失去立即返回語義，任務取消路徑也會變得不可預測。

### 連接模式半成品基類

上一節的兩種寫法之外，最常見的三類連接模式框架直接提供了「半成品」基類
（`ErisPulse.Core.Bases.adapter_patterns`，根包可直接導入）：`start` / `shutdown`
的生命週期編排全部由基類完成，子類只實現業務鈎子。

#### PollingAdapter（HTTP 輪詢型）

適用於「客戶端定時拉取事件」的平台（Telegram getUpdates 型）。基類以
spawn-返回式拉起常駐輪詢循環，拉取失敗自動留痕並指數退避（基數 1 秒、上限
60 秒，成功後歸零；常量 `POLLING_ADAPTER_BACKOFF_BASE_SECS` /
`POLLING_ADAPTER_BACKOFF_MAX_SECS` 可在 `Core/constants.py` 調整）：

```python
from ErisPulse import PollingAdapter

class MyAdapter(PollingAdapter):
    # 輪詢間隔預設 5 秒；ConfigClass 聲明 poll_interval 字段後以配置值為準（熱更新生效）
    poll_interval = 5.0

    async def fetch_events(self):
        """拉一批平台原生事件（異常由基類統一退避，無需 try/except）"""
        resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
        data = await resp.json()
        return data.get("result", [])

    def convert_one(self, raw):
        """單條原生事件轉 OneBot12；返回 None 跳過"""
        return self.converter.convert(raw)

    async def call_api(self, endpoint: str, **params):
        ...  # 與普通適配器相同
```

最小實現面：`fetch_events` / `convert_one` / `call_api`。`start()` 拉起循環後立即
返回；`shutdown()` 無需子類處理（輪詢循環按 owner 歸屬自動取消）。

#### WebhookAdapter（HTTP 回調型）

適用於「平台主動推送回調」的平台。基類的 `start()` 在框架 router 上註冊接收路由
（最終路徑 `/{平台名}/webhook`，POST 方法），註冊包在 `owner_scope` 中——適配器
卸載時按 owner 自動清理，無需手動註銷：

```python
from ErisPulse import WebhookAdapter

class MyAdapter(WebhookAdapter):
    def verify_request(self, request) -> bool:
        """可選鈎子：回調校驗（預設放行；返回 False 時基類以 403 回絕）"""
        cfg = self.cfg
        if not cfg.token:
            return True
        auth = request.headers.get("authorization", "")
        return auth == f"Bearer {cfg.token}"

    def convert(self, payload):
        """回調載荷轉 OneBot12；返回 None 跳過"""
        return self.converter.convert(payload)

    async def call_api(self, endpoint: str, **params):
        ...  # 與普通適配器相同
```

最小實現面：`convert` / `call_api`（`verify_request` 可選）。回調地址經
`sdk.adapter.get_connection_info(platform)` 查詢後填到平台後台；校驗失敗的請求
返回 403、載荷解析失敗返回 400、正常返回 `{"status": "ok"}`。

#### AccountAdapter（按帳戶組織的連接型）

適用於「每個機器人帳戶各自建立連接」的平台（Telegram / Discord / Kook 型，
無論底層是長連接還是長輪詢）。每個啟用的帳戶對應一條連接與一個接收任務：

```python
from ErisPulse import AccountAdapter

class MyAdapter(AccountAdapter):
    def account_ready(self, account) -> bool:
        """可選鈎子：帳戶是否具備啟動條件；返回 False 時留痕並跳過"""
        return bool(account.config.token)

    async def open_account(self, account):
        """為帳戶建連：登入、探測 bot_id、上報上線。拋出異常表示本次建連失敗"""
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me["id"]))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        """在連接上接收事件；連接斷開時返回或拋出異常即可，不寫重試"""
        while True:
            for raw in await self.call_api("/events", _account=account):
                event = self.converter.convert(raw)
                if event is not None:
                    await account.emit(event)

    async def close_account(self, account):
        """可選鈎子：帳戶收尾（關閉帳戶級連接）"""
        ...

    async def call_api(self, endpoint: str, **params):
        ...  # 與普通適配器相同；_account_id 取發送側 DSL 傳入的帳戶
```

最小實現面：`open_account` / `run_account` / `call_api`（`account_ready` /
`close_account` 可選）。`start()` / `shutdown()` 無需子類實現。

基類負責的部分：

- **重連**：`run_account` 返回或拋出異常後，按指數退避重新調用 `open_account`
  與 `run_account`（基數 1 秒、上限 60 秒；連接保持超過 30 秒後斷開視為正常
  斷線，退避歸零；常量 `ACCOUNT_ADAPTER_RECONNECT_*` / `ACCOUNT_ADAPTER_STABLE_SECS`）
- **下線上報**：帳戶任務結束時上報 `disconnect`；`open_account` 未成功的重試不上報
- **事件所屬帳戶**：`account.emit(event)` 補全事件的 `platform`（取適配器註冊的
  平台名，覆蓋轉換器填寫的值）與 `self`（`self.user_id` 取經 `account.set_bot_id()`
  登記的 bot_id，`self.account_id` 取帳戶名；事件自帶的 `self` 值保留）。轉換器
  不需要填寫 `self`
- **帳戶狀態**：`adapter.account_states()` 返回 `{帳戶名: 狀態}`，狀態為
  `connecting` / `online` / `reconnecting` / `offline` / `failed`（對應根包導出的
  `ACCOUNT_CONNECTING` 等常量）

平台自身的事件（含機器人自己發出的消息）由轉換器原樣轉換後提交，是否響應由
框架入口按 `ErisPulse.event.message.ignore_self` 統一判定，適配器不做過濾。
平台不推送機器人自身消息的，模組不會收到這類事件——需要監聽機器人自身消息
的模組須自行確認所用平台是否支援。

#### 四種模式怎麼選

| 平台協議 | 繼承 | 腳手架 |
|---|---|---|
| 平台連過來（WebSocket 服務端） | `BaseAdapter` | `epsdk create adapter`（預設 ws-server） |
| 我們去拉（HTTP 輪詢） | `PollingAdapter` | `epsdk create adapter --template polling` |
| 平台推過來（HTTP 回調） | `WebhookAdapter` | `epsdk create adapter --template webhook` |
| 每個帳戶各自連接（長連接 / 長輪詢） | `AccountAdapter` | `epsdk create adapter --template account` |

完整可執行範例見倉庫 `examples/example-adapter/`（ws-server）、
`examples/example-adapter-polling/`、`examples/example-adapter-webhook/`、
`examples/example-adapter-account/`。

### WebSocket 連接

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """註冊 WebSocket 路由"""
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler,
            auth_handler=self._auth_handler
        )
    
    async def _ws_handler(self, websocket):
        """WebSocket 連接處理器"""
        self.connection = websocket
        
        try:
            while True:
                data = await websocket.receive_text()
                onebot_event = self.convert(data)
                if onebot_event:
                    await self.emit_event(onebot_event)
        except WebSocketDisconnect:
            self.logger.info("連接已斷開")
        finally:
            self.connection = None
    
    async def _auth_handler(self, websocket) -> bool:
        """WebSocket 認證"""
        token = websocket.query_params.get("token")
        return token == "valid_token"
```

### WebHook 連接

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """註冊 WebHook 路由"""
        router.register_http_route(
            module_name="myplatform",
            path="/webhook",
            handler=self._webhook_handler,
            methods=["POST"]
        )
    
    async def _webhook_handler(self, request):
        """WebHook 請求處理器"""
        data = await request.json()
        onebot_event = self.convert(data)
        if onebot_event:
            await self.emit_event(onebot_event)
        return {"status": "ok"}
```

> 純回調型平台不必手寫上面這套註冊/校驗/清理編排——直接繼承
> [`WebhookAdapter` 半成品基類](#連接模式半成品基類)，只實現 `convert`
> （可選覆寫 `verify_request`）即可。

> **路由資訊查詢**：適配器註冊的路由（HTTP、WebSocket、SSE）可以透過 `sdk.adapter.get_connection_info(platform)` 和 `sdk.router.get_module_urls(module_name)` 查詢完整連接地址（包含 `base_url` + 路徑）。詳見 [適配器開發入門 - 連接資訊與路由發現](docs/zh-TW/getting-started.md#9-連接資訊與路由發現) 和 [SSE 支援](docs/zh-TW/getting-started.md#10-sse-server-sent-events-支援)。

## API 回應標準

框架提供 `make_response()` 和 `make_error()` 方法構造標準化回應，無需手動建構回應字典。

### 成功回應

```python
async def call_api(self, endpoint: str, **params):
    try:
        raw_response = await self._platform_api_call(endpoint, **params)
        
        return self.make_response(
            data=raw_response.get("data"),
            message_id=raw_response.get("data", {}).get("message_id", ""),
            raw=raw_response,
        )
    except Exception as e:
        return self.make_error(message=str(e), raw=None)
```

### 手動建構回應（舊版方式仍然相容）

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok",
        "retcode": 0,
        "data": {...},
        "message_id": "msg_id",
        "message": "",
        "myplatform_raw": raw_response
    }
```

## 多帳戶支援

### 聲明式配置（推薦）

使用 `AccountConfigClass` 聲明配置類後，框架自動管理多帳戶加載、驗證和範本生成：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

@dataclass
class MyBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={"description": "Bot ID", "required": True})
    token: str = field(default="", metadata={"description": "Token", "required": True, "secret": True})

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            self.logger.info(f"啟動帳戶 {name}: {account.bot_id}")
            await self._connect(name, account)
    
    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        name, account = self._resolve_account(account_id)
        # 使用 account.token, account.bot_id 等欄位
```

### 帳戶配置檔案

```toml
[MyAdapter.accounts.account1]
bot_id = "bot_001"
token = "token1"
enabled = true

[MyAdapter.accounts.account2]
bot_id = "bot_002"
token = "token2"
enabled = true
```

### 指定帳戶發送

```python
# 使用 Using 方法指定帳戶
my_adapter = adapter.get("myplatform")

# 透過事件中的 self.user_id（推薦，最通用）
await my_adapter.Send.Using(event["self"]["user_id"]).To("user", "123").Text("Hello")

# 透過帳戶名
await my_adapter.Send.Using("account1").To("user", "123").Text("Hello")
```

### 事件的帳戶標識與 Using 的關係

框架的事件回應機制會自動從事件的 `self` 欄位提取帳戶標識（優先 `account_id` 代位，否則 `user_id`），注入 `Using` 後發送。適配器開發者需確保 Converter 產出的帳戶標識能與帳戶配置匹配（帳戶名或 `bot_id` 等欄位）。

**框架注入行為**：

```python
# 框架提取帳戶標識的邏輯（account_id 代位優先，user_id 兜底）
account = self.get("self", {}).get("account_id", "") or self.get("self", {}).get("user_id", "")

# 僅在標識非空時注入 Using
if account:
    send_chain = send_chain.Using(account)
```

> **關鍵點**：即使適配器只使用一個 Bot 配置，只要 Converter 正確設定了帳戶標識，框架就會將其注入 `Using`。適配器需確保該標識與 `AccountConfigClass` 中的帳戶名或 `bot_id` 等欄位一致，從而解析到正確帳戶。標識為空時框架不注入 `Using`，此時發送按未指定帳戶處理——回落第一個啟用的帳戶。

顯式傳入的 `account_id` 無法解析時，框架記錄 WARNING 並回退到第一個啟用帳戶；WARNING 中的 `platform` / `account_id` / `account` 可用於定位未歸屬到帳戶的事件來源。

**事件分發鏈內的自動綁定**：處理事件的鏈路內呼叫發送方法時**無需顯式 `Using()`**——框架在事件分發入口把觸發事件的帳戶標識注入呼叫上下文，`Send` / `Api` / `Request` 鏈路未顯式指定帳戶時據此兜底綁定（顯式 `Using()` 永遠優先；定時器 / 啟動任務等無事件上下文場景維持預設帳戶語義）。事件鏈自動綁定需要 ErisPulse **2.12+**。

> 事件 `self.user_id` / `self.account_id` 代位的產出契約見[事件轉換標準](../../standards/event-conversion.md)；該欄位恆定存在是帳戶解析回退語義的前提——缺失時回落第一個啟用帳戶，多帳戶下即「從預設帳戶發出」。

## 錯誤處理

### 連線重試

```python
import asyncio

class MyAdapter(BaseAdapter):
    async def start(self):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                await self._connect_to_platform()
                break
            except Exception as e:
                retry_count += 1
                if retry_count < max_retries:
                    wait_time = min(60 * (2 ** retry_count), 600)
                    self.logger.warning(f"連線失敗，{wait_time}秒後重試")
                    await asyncio.sleep(wait_time)
                else:
                    raise
```

### API 錯誤處理

```python
async def call_api(self, endpoint: str, **params):
    try:
        # 推薦使用 SDK 內建客戶端
        from ErisPulse.Core import client
        from ErisPulse.Core.Bases.errors import ClientError, ClientTimeoutError
        resp = await client.post(
            f"https://api.platform.com/{endpoint}",
            json=params,
            max_retries=2,
        )
        response = await resp.json()
        return self._standardize_response(response)
    except ClientTimeoutError:
        self.logger.error(f"請求超時: {endpoint}")
        return self._error_response("請求超時", 32000)
    except ClientError as e:
        self.logger.error(f"網路錯誤: {e}")
        return self._error_response("網路請求失敗", 33000)
    except Exception as e:
        self.logger.error(f"未知錯誤: {e}")
        return self._error_response(str(e), 34000)
```

> **向後相容**：直接使用 `aiohttp.ClientSession` 的舊適配器程式碼不受影響，仍然可以捕獲 `aiohttp.ClientError`。兩種方式可以共存。推薦新程式碼使用 `sdk.client` + ErisPulse 異常體系。

## Bot 狀態管理

AdapterManager 內建了 Bot 狀態追蹤系統，自動維護所有已註冊 Bot 的線上狀態、活躍時間和元資訊。

### 自動發現機制

當適配器透過 `adapter.emit()` 發送事件時，框架會自動檢查事件中的 `self` 欄位：

- **meta 事件**：根據 `detail_type` 執行對應操作（connect 註冊 / 斷開標記離線 / heartbeat 更新活躍時間）
- **普通事件**（message/notice/request）：自動發現 Bot 並更新活躍時間

```python
# 所有包含 self 欄位的事件都會觸發自動發現
await self.emit_event({
    "type": "message",
    "platform": "myplatform",
    "self": {"platform": "myplatform", "user_id": "bot123"},
    # ...
})
# Bot "bot123" 已自動註冊（如果首次出現）並更新活躍時間
```

### Meta 事件類型

| `detail_type` | 說明 | 框架行為 |
|---|---|---|
| `connect` | Bot 連接 | 註冊 Bot 並觸發 `adapter.bot.online` 生命週期事件 |
| `disconnect` | Bot 斷開 | 標記 Bot 離線並觸發 `adapter.bot.offline` 生命週期事件 |
| `heartbeat` | Bot 心跳 | 更新 Bot 活躍時間和元資訊 |

### 適配器發送 Meta 事件

發送方式（`emit_meta()` 一行發送、心跳事件與手動建構格式）見 [適配器最佳實踐 - Bot 狀態管理與 Meta 事件](best-practices.md#bot-狀態管理與-meta-事件)。

### `self` 欄位擴展資訊

`self` 欄位除必需的 `platform` 和 `user_id` 外，還支援以下可選欄位：

| 欄位 | 說明 |
|---|---|
| `user_name` | Bot 用戶名 |
| `nickname` | Bot 昵稱 |
| `avatar` | Bot 圖示 URL |
| `account_id` | 多帳戶標識 |

### Bot 狀態查詢

查詢 API（`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`）見 [適配器系統 API - Bot 狀態管理](../../api-reference/adapter-system.md#bot-狀態管理)。

### 監聽 Bot 生命週期

`adapter.bot.online` / `adapter.bot.offline` 生命週期事件表與監聽範例見 [適配器系統 API - Bot 狀態管理](../../api-reference/adapter-system.md#bot-狀態管理)。

## 相關文件

### 實作層面深入

- [SendDSL 詳解](send-dsl.md) - 學習訊息發送
- [適配器最佳實踐](best-practices.md) - 開發高品質適配器

### 回看起步步驟

- [適配器開發入門](getting-started.md) - 創建第一個適配器



### SendDSL 详解

# SendDSL 詳解

> [!TIP]
> **什麼時候需要讀這篇**：配接器開發路徑內必讀（傳送 DSL）。不需要則跳過，不影響其他功能的使用。


SendDSL 讓訊息傳送串成一條鏈完成：指定目標、@ / 回覆、重試 / 逾時 / 延遲、批次傳送，一行鏈式呼叫搞定。本篇涵蓋傳送方法、修飾方法、傳送規則與傳送鏈路的內部機制。

## 基本呼叫方式

### 1. 指定類型和ID

```python
await adapter.Send.To("group", "123").Text("Hello")
```

### 2. 僅指定ID

```python
await adapter.Send.To("123").Text("Hello")
```

### 3. 指定發送帳號

```python
await adapter.Send.Using("bot1").Text("Hello")
```

### 4. 組合使用

```python
await adapter.Send.Using("bot1").To("group", "123").Text("Hello")
```

## 方法鏈

```mermaid
flowchart LR
    A["Using / Account<br/>（選發送帳號，可選）"] --> B["To<br/>（選目標類型與 ID）"]
    B --> C["修飾方法<br/>At / Reply / Expire / ForMember 等"]
    C --> D["發送方法<br/>Text / Image / Voice / Video / File / Location / Raw_ob12"]
    D --> E["返回 asyncio.Task"]
```

## 發送方法

所有發送方法返回 `asyncio.Task` 物件。

### 基本方法（基類內建）

以下標準方法已由 `SendDSL` 基類內建實現，適配器子類無需重複實現即可直接使用，且 IDE 能自動補全。文字 / 位置直接委託 `Raw_ob12`；媒體四方法經媒體中間層（見下節）。

| 方法名 | 說明 | 回傳值 |
|--------|------|---------|
| `Text(text: str)` | 發送文字訊息 | `asyncio.Task` |
| `Image(file: bytes \| str)` | 發送圖片 | `asyncio.Task` |
| `Voice(file: bytes \| str)` | 發送語音（OneBot12 `audio` 段） | `asyncio.Task` |
| `Video(file: bytes \| str)` | 發送影片 | `asyncio.Task` |
| `File(file: bytes \| str, filename: str = None)` | 發送檔案 | `asyncio.Task` |
| `Location(latitude: float, longitude: float, title: str = "", content: str = "")` | 發送位置訊息（OneBot12 `location` 段） | `asyncio.Task` |

### 媒體來源與檔案映射邊界

`Image` / `Voice` / `Video` / `File` 的 `file` 接受四種來源：URL、本地路徑、二進位元、`ep:` 框架 file_id（`sdk.file` 或 `upload_file` 兜底簽發）。

檔案子系統只持有 **id 到具體資源的映射**（store / resolve），不參與發送編排：

1. 基類預設發 `data.file` 直傳擴展段；`ep:` 源經 `sdk.file.resolve` 歸一為本地資源後入段
2. `ep:` 解析失敗返回 `10001` 失敗回應、不發起發送；URL / 路徑 / 二進位元原樣透傳
3. 上傳與平台媒體語義歸適配器：要發 OB12 基線 `file_id` 資源段的適配器自行實現 `upload_file` 與轉換器消費，或覆蓋標準發送方法

業務程式碼不接觸平台 file_id：平台 id 只在簽發它的適配器域內有效，`ep:` id 只在框架域內有效。

適配器可覆蓋單個標準方法以提供平台特定邏輯：

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs):
        # 必須實現
        ...

    # 可選：覆蓋 Text 以提供平台特定邏輯
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 協議方法

| 方法名 | 說明 | 回傳值 | 是否必須 |
|--------|------|---------|---------|
| `Raw_ob12(message)` | 發送 OneBot12 格式訊息 | `asyncio.Task` | **必須實現** |

> **重要**：`Raw_ob12` 是適配器的核心方法，**必須實現**。它是反向轉換（OneBot12 → 平台）的統一入口。未實現時基類會記錄 error 日誌並回傳標準錯誤回應（`status: "failed"`, `retcode: 10002`）。標準方法（`Text`、`Image` 等）預設委託給 `Raw_ob12`。

### 平台特有方法

適配器可在 `Send` 子類中添加平台特有的發送方法（會被 `event.supports()` / `event.available_methods()` 識別）：

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs): ...

    # 平台特有方法
    def Sticker(self, sticker_id: str):
        return self.Raw_ob12([{"type": "sticker", "data": {"id": sticker_id}}])
```

## 修飾方法

修飾方法返回 `self` 以支援鏈式呼叫。

### At 方法

```python
# @單個使用者
await adapter.Send.To("group", "123").At("456").Text("你好")

# @多個使用者
await adapter.Send.To("group", "123").At("456").At("789").Text("你們好")
```

### AtAll 方法

```python
# @全體成員
await adapter.Send.To("group", "123").AtAll().Text("大家好")
```

### Reply 方法

```python
# 回覆訊息
await adapter.Send.To("group", "123").Reply("msg_id").Text("回覆內容")
```

### 組合修飾

```python
await adapter.Send.To("group", "123").At("456").Reply("msg_id").Text("回覆@的訊息")
```

### 平台專有修飾方法

除了內建的 `At`/`AtAll`/`Reply`，適配器可以定義**平台專有的修飾方法**。這類方法**只需返回 `self`**，無需任何裝飾器——框架會自動識別：

- 返回 `self`（SendDSL 實例）→ 修飾方法，不觸發發送包裝/生命週期事件，鏈式繼續
- 返回 `Task`/`Awaitable` → 發送方法

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs): ...

    # 修飾方法：返回 self，不發送
    def Expire(self, seconds: int):
        self._expire = seconds
        return self

    def ForMember(self, user_id: str):
        self._member = user_id
        return self

    # 發送方法：返回 Task，依賴修飾方法設定的狀態
    def Board(self, content: str, **kwargs):
        return self.Raw_ob12([{"type": "board", "data": {"text": content}}])
```

使用：

```python
# 修飾方法可連續鏈式疊加
await adapter.Send.To("group", "big").Expire(3600).ForMember("114").Board("看板內容")
```

## 在 Event 包裝類中使用修飾方法

> [!NOTE]  
> `reply(via=)` 與 `event.send_chain()` 本特性需要 ErisPulse **2.7.0+**。

`event.reply()` 預設只暴露 `at_sender`/`at_users`/`at_all`/`quote` 等內建修飾參數。要使用平台專有修飾方法，有兩種方式：

### 方式一：reply() 的 via 參數

適合少量、已知的修飾方法：

```python
await event.reply("看板內容", method="Board",
                  via=[("Expire", 3600), ("ForMember", "114514")])
```

`via` 是一個列表，每個元素可為：

| 形式 | 等價鏈式呼叫 |
|------|-------------|
| `"Name"` | `.Name()` |
| `("Name", arg1, arg2)` | `.Name(arg1, arg2)` |
| `("Name", (arg1,), {kw: val})` | `.Name(arg1, kw=val)` |

### 方式二：event.send_chain()

適合**連續多個修飾方法**或**無內容參數的動作型方法**（如撤回、刪除）。`send_chain()` 返回已配置好 `To`/`Using` 的發送鏈，可自由追加任意修飾方法和發送方法：

```python
# 平台專有修飾方法 + 看板發送
await event.send_chain().Expire(3600).Board("一小時後過期")

# 連續多個修飾方法
await (event.send_chain()
       .Expire(3600)
       .ForMember("114514")
       .Board("看板內容", content_type="markdown"))

# 內建修飾方法同樣可用
await event.send_chain().At("123").Reply("msg_id").Text("hi")

# 無內容參數的動作型方法
await event.send_chain().DismissBoard()
```

> `send_chain()` 返回的是完整的 SendDSL 實例，因此**所有鏈式特性都可用**——不僅是修飾方法，還包括發送規則和批量建構：

```python
# 發送規則：重試 + 超時 + 成功回調
await (event.send_chain()
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("發送成功"))
       .Text("可靠發送"))

# 延遲發送 + 平台修飾 + 看板
await event.send_chain().Defer(5).Expire(3600).Board("延遲看板")

# 批量建構模式
results = await (event.send_chain()
                 .Build()
                 .Text("第一句").Image("pic.jpg").Text("第二句")
                 .send_all())
```

## 帳戶管理

### Using 方法

`Using()` 用於指定發送訊息的帳戶。傳入的標識符按以下優先級匹配到具體帳戶（解析由框架自動完成）：

1. **帳戶名** — 配置中的鍵名（如 `"default"`、`"bot1"`）
2. **`bot_id` 字段** — 帳戶配置中的 `bot_id` 字段（執行期由適配器回填，通常即機器人的 `self.user_id`）
3. **任意 str 字段** — 配置中其他字串字段
4. **兜底** — 第一個啟用的帳戶

```python
# 使用帳戶名
await adapter.Send.Using("account1").To("user", "123").Text("Hello")

# 使用 bot_id（通常即事件中的 self.user_id）
await adapter.Send.Using("bot_123").To("user", "123").Text("Hello")
```

> 處理事件的鏈路內未顯式 `Using()` 時，框架自動綁定觸發事件的帳戶（見[無感語法糖](#無感語法糖)）；定時器 / 啟動任務等無事件上下文場景走預設帳戶。

### Account 方法

`Account` 方法與 `Using` 等價：

```python
await adapter.Send.Account("account1").To("user", "123").Text("Hello")
```

## 異步處理

### 不等待結果

```python
# 消息在背景中發送
task = adapter.Send.To("user", "123").Text("Hello")

# 繼續執行其他操作
# ...
```

### 等待結果

```python
# 直接 await 獲取結果
result = await adapter.Send.To("user", "123").Text("Hello")
print(f"發送結果: {result}")

# 先保存 Task，稍後等待
task = adapter.Send.To("user", "123").Text("Hello")
# ... 其他操作 ...
result = await task
```

## 發送規則系統

SendDSL 內建了一套發送規則裝飾器，透過鏈式方法附加規則，在最終發送時統一應用。規則涵蓋常見的生產場景：超時控制、失敗重試、成功回調、延遲發送、優先級丟棄、進度監控。

規則方法**返回 self**（與 At/AtAll/Reply 一樣），必須放在發送方法（Text/Image 等）之前調用。規則會隨 `To`/`Using`/`Account` 創建的新實例傳播。

### 規則方法一覽

| 方法 | 說明 |
|--------|------|
| `.Hook(callback)` | 發送成功後執行的回調（可多次調用，按順序執行） |
| `.Retry(times=1)` | 失敗自動重試 N 次（含首次共 N+1 次） |
| `.Timeout(seconds)` | 單次發送超時，超時取消當前嘗試（可與 Retry 叠加） |
| `.Defer(seconds=1.0)` | 延遲發送（進程內定時，不持久化） |
| `.Priority(level, drop_if_busy=False)` | 設置優先級；積壓時可丟棄 |
| `.OnProgress(callback)` | 各階段進度回調（傳入 `SendContext`） |
| `.OnError(callback)` | 最終失敗時的錯誤回調（僅觸發一次） |

### 發送成功後執行邏輯（Hook）

```python
# 同步回調
await (adapter.Send.To("user", "123")
       .Hook(lambda r: print(f"發送成功，訊息ID: {r['message_id']}"))
       .Text("你好"))

# 異步回調
async def deduct_points(result):
    await db.update(user_id="123", points=-1)

await adapter.Send.To("user", "123").Hook(deduct_points).Text("扣積分")
```

Hook 僅在發送最終成功（含重試成功）時執行；失敗、超時、取消不觸發。

### 失敗自動重試（Retry）

```python
# 首次失敗後重試 2 次，共 3 次嘗試
result = await adapter.Send.To("user", "123").Retry(2).Text("帶重試")
```

重試觸發條件：發送拋出異常、發送超時、發送返回 `status == "failed"` 的回應。

### 超時自動取消（Timeout）

```python
# 單次發送超過 10 秒則取消
await adapter.Send.To("user", "123").Timeout(10).Text("帶超時")

# 超時 + 重試：每次嘗試 10 秒，最多 3 次
await adapter.Send.To("user", "123").Timeout(10).Retry(2).Text("超時重試")
```

### 進度監控（OnProgress / OnError）

```python
def on_progress(ctx):
    print(f"階段: {ctx.stage}, 嘗試: {ctx.attempt + 1}/{ctx.max_attempts}, 耗時: {ctx.elapsed:.2f}s")
    if ctx.stage == "failed":
        print(f"  錯誤: {ctx.error!r}")

async def on_error(ctx):
    await notify_admin(f"發送給 {ctx.target_id} 失敗: {ctx.error!r}")

await (adapter.Send.To("user", "123")
       .Retry(3).Timeout(10)
       .OnProgress(on_progress)
       .OnError(on_error)
       .Text("監控"))
```

`SendContext` 包含的欄位：`task_id`、`platform`、`method`、`target_type`、`target_id`、`bot_id`、`stage`、`attempt`、`max_attempts`、`started_at`、`finished_at`、`elapsed`、`error`、`result`、`extra`。

`stage` 可能的值：`pending`、`sending`、`retrying`、`success`、`failed`、`timeout`、`cancelled`、`dropped`。

### 延遲發送（Defer）

```python
# 5 秒後發送
await adapter.Send.To("user", "123").Defer(5).Text("遲到訊息")
```

> 注意：延遲為進程內定時，進程重啟會丟失，不提供持久化。

### 優先級與積壓丟棄（Priority）

```python
# 低優先級訊息，佇列積壓時自動丟棄
result = await (adapter.Send.To("user", "123")
               .Priority(-1, drop_if_busy=True)
               .Text("可放棄的通知"))
# 若被丟棄，result["status"] == "failed"
```

`drop_if_busy` 啟用後，當在途發送任務數超過閾值（預設 64）時直接放棄本次發送。可透過 `.PriorityThreshold(n)` 調整全域閾值。

### 規則組合與背景執行

```python
# 不阻塞主流程，規則照樣生效
task = (adapter.Send.To("user", "123")
        .Hook(lambda r: print("發送成功！"))
        .Retry(3)
        .Timeout(10)
        .OnProgress(on_progress)
        .Text("你好"))

# 繼續執行其他操作
await handle_next_action()
```

### 規則傳播

規則隨 `To`/`Using`/`Account` 創建的新實例傳播，避免鏈式調用中規則遺失：

```python
# 規則在 To 之前設置，也會傳播到 To 創建的實例
builder = adapter.Send.Retry(3).Timeout(10)
send = builder.To("user", "123")  # send 仍攜帶 Retry(3) 和 Timeout(10)
await send.Text("hi")
```

多個實例的規則相互獨立（hooks 列表深拷貝）。

## 批量建構模式（Build）

除了單發模式外，SendDSL 還支援批量建構模式：在一個鏈路中寫多個發送方法，最後統一執行。適用於「一次性發送多條訊息」的場景。

### 進入建構模式

在發送方法之前呼叫 `.Build()`，返回 `SendBuilder`。此後發送方法（Text/Image 等）不再立即執行，而是累積為發送意圖：

```python
results = await (adapter.Send.To("user", "123")
                 .Build()                    # 進入建構模式
                 .Text("第一句")
                 .Image("pic.jpg")
                 .Text("第二句")
                 .send_all())                 # 統一執行
# results = [Text結果, Image結果, Text結果]
```

`.send_all()` 返回 `asyncio.Task`，await 後得到結果列表（按意圖順序）。

### 並行與串行

預設**並行**執行（並發發送，總耗時約等於最慢的一條）。需要保證訊息到達順序時呼叫 `.Sequential()`：

```python
# 串行：按順序依次發送
await (adapter.Send.To("group", "456")
       .Build()
       .Sequential()
       .Text("先發這個").Text("再發這個")
       .send_all())

# 並行（預設，可顯式呼叫）
await (adapter.Send.To("group", "456")
       .Build()
       .Parallel()
       .Text("併發1").Text("併發2")
       .send_all())
```

### 失敗繼續與重試

批量執行採用**失敗繼續**策略：某條失敗不會中斷其他條的發送。配合 `.Retry()` 時，失敗的條目會自動重試（重試作用於單條，不是重試整批）：

```python
await (adapter.Send.To("user", "123")
       .Build()
       .Retry(2)                       # 每條各自重試 2 次
       .Text("可能失敗的").Image("也可能失敗的")
       .send_all())
```

### 整批規則與回調

規則統一作用於整批：

| 方法 | 說明 |
|--------|------|
| `.Timeout(seconds)` | 每條發送的單次超時 |
| `.Retry(times)` | 每條發送各自重試（失敗繼續） |
| `.Defer(seconds)` | 延遲整批發送 |
| `.Hook(callback)` | 整批全部成功後觸發，接收 `results` 列表 |
| `.OnError(callback)` | 批次存在失敗時觸發，接收 `BatchContext` |
| `.OnProgress(callback)` | 每條完成時觸發，接收 `BatchContext` |

```python
def on_progress(ctx):
    print(f"進度: {ctx.completed}/{ctx.total}, 成功 {ctx.succeeded}, 失敗 {ctx.failed}")

async def on_error(ctx):
    print(f"批次有 {ctx.failed} 條失敗")

results = await (adapter.Send.To("user", "123")
               .Build()
               .Retry(2).Timeout(10)
               .OnProgress(on_progress)
               .OnError(on_error)
               .Hook(lambda rs: print("整批完成"))
               .Text("a").Text("b").Text("c")
               .send_all())
```

`BatchContext` 包含：`task_id`、`total`、`completed`、`succeeded`、`failed`、`stage`、`results`、`errors`、`elapsed`、`extra`。

`stage` 可能的值：`pending`、`sending`、`success`（全部成功）、`partial`（部分成功）、`failed`（全部失敗）。

### 修飾器與規則的繼承

`.Build()` 之前的 At/AtAll/Reply 修飾器和規則會繼承到整批，作用於每條訊息：

```python
await (adapter.Send.To("group", "456")
       .At("789")                        # 繼承：每條訊息都 @789
       .Build()
       .Retry(2)                         # 繼承 + 追加：每條各自重試
       .Text("@你的通知")
       .Image("公告圖")
       .send_all())
```

進入 Build 後仍可追加修飾器（作用於整批）：

```python
await (adapter.Send.To("group", "456")
       .Build()
       .At("111").At("222")             # 追加 @，作用於整批
       .Text("@多人")
       .send_all())
```

### 後台執行

與單發一樣，`.send_all()` 返回 Task，可不 await 讓其在後台執行：

```python
task = (adapter.Send.To("user", "123")
        .Build()
        .Hook(lambda rs: print("批量發送完成"))
        .Text("a").Text("b")
        .send_all())

# 不阻塞主流程
await do_something_else()
```

## 命名規範

### PascalCase 命名

所有發送方法使用大駝峰命名法：

```python
# ✅ 正確
def Text(self, text: str):
    pass

def Image(self, file: bytes):
    pass

# ❌ 錯誤
def text(self, text: str):
    pass

def send_image(self, file: bytes):
    pass
```

### 平台特有方法

不推薦添加平台前綴方法：

```python
# ✅ 推薦
def Sticker(self, sticker_id: str):
    pass

# ❌ 不推薦
def TelegramSticker(self, sticker_id: str):
    pass
```

使用 `Raw` 方法替代：

```python
# ✅ 推薦
await adapter.Send.Raw_ob12([{"type": "sticker", ...}])

# ❌ 不推薦
def TelegramSticker(self, ...):
    pass
```

## 發送鏈路內部拆解

一次 `await adapter.Send.To("group", "123").Text("x")` 的背後，框架幫你完成了下面這一串事：

```mermaid
flowchart TD
    A["adapter.Send.To(...).Text(...)"] --> B["To/Using 鏈式方法<br/>每次返回不可變新實例（順序無關）"]
    B --> C["__getattribute__ 拦截發送方法<br/>包一層規則包裝器"]
    C --> D["調用原始方法（如 Text）<br/>內部委託 Raw_ob12"]
    D --> E["Raw_ob12 返回 asyncio.create_task(...)"]
    E --> F["寫 [Send] 日誌"]
    F --> G["emit message.sending（fire-and-forget）"]
    G --> H{"聲明了發送規則？"}
    H -->|"否"| I["Task done_callback → emit message.sent"]
    H -->|"是"| J["apply_send_rules 包成外層 Task<br/>重試/超時/延遲/優先級"]
    J --> I
    I --> K["await 得到標準響應 dict"]
```

**每一步框架做了什麼：**

| 階段 | 框架做了什麼 |
|------|-------------|
| 鏈式合併 | `To`/`Using`/`Account` 每次調用都**新建不可變實例**並繼承已設字段，因此 `To(...).Using(...)` 與 `Using(...).To(...)` **等價**、順序無關 |
| 方法包裝 | 發送方法（`Text` 等）被 `__getattribute__` 拦截包一層；修飾方法（`To`/`Using`/`At`/`Retry` 等）**不包裝**。嵌套的 `Raw_ob12` 調用靠 `_in_rule_wrap` 標記防重複包裝 |
| Task 創建 | `Raw_ob12` 內部 `asyncio.create_task()` 才是 Task 真正的創建點；`Text()` 只是同步返回這個 Task，**不阻塞** |
| 發送日誌 | 寫 `[Send] platform/method -> target` 事件日誌（`exclude_levels=["EVENT"]` 可屏蔽） |
| `message.sending` | 發送方法被調用時**立即**以 fire-and-forget 觸發（僅當存在監聽者，先 `has_handlers` 短路） |
| `message.sent` | 綁定在 Task 的 `done_callback` 上——**有規則時覆蓋整個重試流程的最終結果**，無規則時即原始 Task 完成 |

### 帳戶解析回退鏈

`Using()` 明確指定（含 `reply()` 自動注入）或事件鏈自動綁定的帳戶標識，按以下順序解析到具體帳戶：

1. 單帳戶適配器（無 `AccountConfigClass`）→ 直接返回
2. 帳戶名精確匹配 `account_id`
3. 各帳戶 `bot_id` 字段匹配
4. 各帳戶任意 `str` 字段值匹配（排除 `enabled`/`name`）
5. 兜底第一個啟用的帳戶：未傳 `account_id` 時直接採用（預設帳戶語義）；明確傳入的 `account_id` 無法解析時記錄 WARNING 後採用（WARNING 中的 `platform` / `account_id` / `account` 用於定位未歸屬到帳戶的事件來源）
6. 沒有任何啟用帳戶（含全部帳戶已禁用）→ 抛 `ValueError`：無帳戶可發送

> 你傳的 `account_id` 來自：`Using()` 明確指定（含 `event.reply()` 自動注入的 `self.user_id` / `self.account_id` 代位）> **事件分發鏈兜底**（處理事件時未明確指定的發送，自動綁定觸發事件的帳戶）> 不指定（預設帳戶語義，定時器 / 啟動任務等無事件上下文場景）。

### 無感語法糖

> 「事件鏈內免 `Using()`」「代位帳戶名路由」需要 ErisPulse **2.12+**。

| 語法糖 | 觸發條件 | 效果 |
|--------|----------|------|
| 事件鏈內免 `Using()` | 處理事件的鏈路內調用 `Send` / `Api` / `Request` | 自動綁定觸發事件的帳戶（分發入口注入調用上下文；`send_context` / `api_context` / `request_context` 同口徑） |
| `reply()` 自動引用 | `quote=True` | 自動取事件 `message_id` 構造 `Reply` 段 |
| `reply()` 自動帳戶綁定 | reply 鏈路 | 自動 `Using(self.account_id or self.user_id)`——代位帳戶名直接可路由 |
| 代位帳戶名路由 | 動態帳戶未獲取 user_id | 事件 `self.account_id` = 帳戶名 → 帳戶名匹配解析回正確帳戶 |
| 預設帳戶兜底 | 無事件上下文（定時器 / 啟動任務） | 第一個啟用帳戶（既有語義不變） |

### 發送規則引擎（重試/超時/延遲）

規則在 `Raw_ob12` 返回 Task **之後**包裝成新的外層 Task，不影響主流程。關鍵事實：

| 規則 | 說明 |
|------|------|
| `Retry(n)` | 總嘗試 `n+1` 次；**失敗後立即重發，無指數退避** |
| `Timeout(s)` | 單次發送超時取消（`asyncio.wait_for`），未耗盡則重試 |
| `Defer(s)` | 發送前延遲 sleep |
| `Priority(level, drop_if_busy)` | 积壓超閾值時直接返回 `{status:"failed", retcode:10002, message:"dropped_low_priority"}` |
| `Hook(fn)` | 僅最終成功時按序執行 |
| `on_progress` / `on_error` | 各階段 / 最終失敗回調 |

> **注意**：重試是「立即重發」，沒有退避間隔；若平台限流需要退避，請在 `on_error` 回調裡自行 sleep 後再手動重發。規則的成功判定以返回 dict 的 `status == "ok"` 為準（`retcode == 0`）。

> 標準響應格式與 `retcode` 完整語義見 [API 響應規範](../../standards/api-response.md)。

## 返回值

### Task 物件

所有發送方法返回 `asyncio.Task`。適配器只需實現 `Raw_ob12`，標準方法（Text/Image 等）預設委託給它：

```python
import asyncio

def Raw_ob12(self, message, **kwargs):
    async def _do_send():
        segments = self._apply_modifiers(message)
        return await self._adapter.call_api(
            endpoint="/send_message",
            message=segments,
            **self.send_context,
            **kwargs,
        )
    return asyncio.create_task(_do_send())

# Text/Image/Voice/Video/File/Location 已從基類繼承，自動委託給 Raw_ob12
# 如需覆蓋標準方法，返回 asyncio.Task 即可：
# def Text(self, text: str):
#     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 標準化回應

`call_api` 應返回標準化回應。推薦使用 `make_response()` / `make_error()` 方法：

```python
async def call_api(self, endpoint: str, **params):
    try:
        # _do_api_call 為適配器自行實現的平台請求（範例占位）
        result = await self._do_api_call(endpoint, **params)
        return self.make_response(
            data=result.get("data"),
            message_id=result.get("message_id", ""),
            raw=result,
        )
    except Exception as e:
        return self.make_error(message=str(e))
```

也支援手動構造（舊版方式仍然相容）：

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok" 或 "failed",
        "retcode": 0 或 error_code,
        "data": {...},
        "message_id": "msg_id" 或 "",
        "message": "",
        "{platform}_raw": raw_response
    }
```

## 完整示例

### 基本使用

```python
from ErisPulse.Core import adapter

my_adapter = adapter.get("myplatform")

# 發送文字
await my_adapter.Send.To("user", "123").Text("Hello World!")

# 發送圖片
await my_adapter.Send.To("group", "456").Image("https://example.com/image.jpg")

# 發送文件
with open("document.pdf", "rb") as f:
    await my_adapter.Send.To("user", "123").File(f.read())
```

### 鏈式呼叫

```python
# @用戶 + 回覆
await my_adapter.Send.To("group", "456").At("789").Reply("msg123").Text("回覆@的消息")

# @全體 + 多個修飾
await my_adapter.Send.Using("bot1").To("group", "456").AtAll().Text("公告消息")
```

### 原始訊息與訊息建構

`Raw_ob12` 是反向轉換的核心入口（接收 OB12 訊息段 → 平台 API 呼叫），`MessageBuilder` 是配合其使用的鏈式訊息段建構工具。

> 完整的 `Raw_ob12` 實現規範、`MessageBuilder` 用法及程式碼範例請參閱：
> - [發送方法規範 §6 反向轉換規範](../../standards/send-method-spec.md#6-反向轉換規範onebot12--平台)
> - [發送方法規範 §11 訊息建構器](../../standards/send-method-spec.md#11-訊息建構器-messagebuilder)

## 相關文件

### 繼續轉接器開發路徑

- [轉接器開發入門](getting-started.md) - 建立轉接器
- [轉接器核心概念](core-concepts.md) - 瞭解轉接器架構
- [轉接器最佳實踐](best-practices.md) - 開發高品質轉接器

### 遵循正式規範

- [傳送方法規範](../../standards/send-method-spec.md) - 傳送方法完整規範（`Raw_ob12` 實作與 `MessageBuilder`）



### 适配器开发最佳实践

# 配接器開發最佳實踐

> [!TIP]
> **什麼時候需要讀這篇**：配接器骨架跑通後建議閱讀（工程化最佳實踐）。不需要則跳過，不影響其它功能的使用。


這裡彙整配接器開發的工程約定：Bot 狀態上報、連線重試與心跳、多帳戶解析、標準化錯誤回應——照著做能避開掉線無感知、多帳戶發錯目標、報錯難定位這類接入平台時的常見問題。

## Bot 狀態管理與 Meta 事件

適配器應主動透過 `adapter.emit()` 發送 meta 事件，讓框架自動追蹤 Bot 的連線狀態、上下線和心跳資訊。

### 1. 何時發送 Meta 事件

| 事件 | `detail_type` | 觸發時機 | 框架行為 |
|------|--------------|---------|---------|
| 連接 | `"connect"` | Bot 與平台建立連線時 | 註冊 Bot，觸發 `adapter.bot.online` 生命週期事件 |
| 斷開 | `"disconnect"` | Bot 與平台斷開連線時 | 標記 Bot 離線，觸發 `adapter.bot.offline` 生命週期事件 |
| 心跳 | `"heartbeat"` | 定期發送（建議 30-60 秒） | 更新 Bot 活躍時間和元資訊 |

### 2. 發送 Meta 事件

框架提供 `emit_meta()` 方法，一行即可發送 meta 事件：

```python
class MyAdapter(BaseAdapter):
    async def _ws_handler(self, websocket):
        bot_id = self.platform  # 註冊的平台名即機器人自身標識

        # Bot 上線：一行發送 connect 事件
        await self.emit_meta("connect", bot_id, user_name="MyBot", nickname="我的機器人")

        try:
            while True:
                data = await websocket.receive_text()
                event = self.convert(data)
                if event:
                    await self.emit_event(event)
        except WebSocketDisconnect:
            pass
        finally:
            # Bot 下線
            await self.emit_meta("disconnect", bot_id)
```

也可手動構造標準 meta 事件（舊版方式仍然相容）：

```python
await self.emit_event({
    "id": str(uuid4()),
    "time": int(time.time()),
    "type": "meta",
    "detail_type": "connect",
    "platform": "myplatform",
    "self": {
        "platform": "myplatform",
        "user_id": bot_id,
        "user_name": "MyBot",
        "avatar": "https://example.com/avatar.jpg",
    },
    "myplatform_raw": raw_data,
    "myplatform_raw_type": "connected",
})
```

### 3. 心跳事件

適配器應在連線存活期間定期發送心跳事件，更新 Bot 的活躍時間：

```python
class MyAdapter(BaseAdapter):
    async def _heartbeat_loop(self, bot_id: str):
        while self._connected:
            # 向框架發送 meta heartbeat（一行完成）
            await self.emit_meta("heartbeat", bot_id)
            await asyncio.sleep(30)
```

### 4. `self` 字段自動發現

框架的 `adapter.emit()` 會自動處理所有事件（不僅是 meta 事件）中的 `self` 字段：

- **一般事件**（message/notice/request）中的 `self` 字段會自動發現並註冊 Bot
- **`self` 字段擴展資訊**：支援 `user_name`、`nickname`、`avatar`、`account_id` 可選欄位

```python
# 轉換器中包含 self 字段即可自動註冊 Bot
onebot_event = {
    "type": "message",
    "detail_type": "private",
    "platform": "myplatform",
    "self": {
        "platform": "myplatform",
        "user_id": "bot123",
        "user_name": "MyBot",
        "nickname": "我的機器人",
    },
    # ... 其他欄位
}
await self.emit_event(onebot_event)
# Bot "bot123" 已自動註冊並更新活躍時間
```

### 5. Bot 狀態查詢

查詢 API（`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`）與 Bot 生命週期事件表見 [適配器系統 API - Bot 狀態管理](../../api-reference/adapter-system.md#bot-狀態管理)。

## 連線管理

### 1. 實作連線重試

```python
import asyncio

class MyAdapter(BaseAdapter):
    async def start(self):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                await self._connect_to_platform()
                self.logger.info("連線成功")
                break
            except Exception as e:
                retry_count += 1
                if retry_count < max_retries:
                    # 指數退避策略
                    wait_time = min(60 * (2 ** retry_count), 600)
                    self.logger.warning(
                        f"連線失敗，{wait_time}秒後重試 ({retry_count}/{max_retries}): {e}"
                    )
                    await asyncio.sleep(wait_time)
                else:
                    self.logger.error("連線失敗，已達到最大重試次數")
                    raise
```

### 2. 連線狀態管理

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        self.connection = None
        self._connected = False
    
    async def _ws_handler(self, websocket: WebSocket):
        self.connection = websocket
        self._connected = True
        self.logger.info("連線已建立")
        
        try:
            while True:
                data = await websocket.receive_text()
                await self._process_event(data)
        except WebSocketDisconnect:
            self.logger.info("連線已斷開")
        finally:
            self.connection = None
            self._connected = False
```

### 3. 心跳保活與 Meta 心跳

配接器的心跳應同時完成兩個任務：向平台傳送心跳保活，並向框架傳送 meta heartbeat 事件。

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        self.connection = await self._connect_to_platform()
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def _heartbeat_loop(self):
        while self.connection:
            try:
                # 1. 向平台傳送心跳保活
                await self.connection.send_json({"type": "ping"})

                # 2. 向框架傳送 meta heartbeat（使用 emit_meta 一行完成）
                await self.emit_meta("heartbeat", self._bot_id)

                await asyncio.sleep(30)
            except Exception as e:
                self.logger.error(f"心跳失敗: {e}")
                break
```

### 4. 連線資訊公開

配接器註冊的路由應對使用者可見，便於使用者設定平台側的回呼位址。推薦在 `start()` 中主動輸出連線資訊：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        router.register_websocket(
            module_name=self.platform,
            path="/ws",
            handler=self._ws_handler
        )

        if self.sdk:
            info = self.sdk.adapter.get_connection_info(self.platform)
            if info:
                self.logger.info(f"WebSocket 位址: "
                    f"{info.get('connection', {}).get('base_url', '')}"
                    f"{info.get('connection', {}).get('websocket_routes', [])}")
```

使用者可以透過以下 API 查看配接器的所有路由與連線位址：

```python
from ErisPulse import sdk

# 配接器層級的連線資訊（推薦）
info = sdk.adapter.get_connection_info("myplatform")

# 路由管理器層級的查詢
sdk.router.list_namespaces()              # 列出所有命名空間
sdk.router.get_module_routes("myplatform")  # 詳細路由資訊
sdk.router.get_module_urls("myplatform")    # 完整連線 URL
```

> **注意**：路由註冊時的 `module_name` 必須與配接器在 ErisPulse 中註冊的 `platform` 名稱完全一致，否則 `get_connection_info()` 將無法關聯路由。多帳戶配接器應為每個帳戶註冊子路徑（如 `/account1/webhook`、`/account2/webhook`），而非使用不同的 `module_name`。

### 5. HTTP 路由生命週期

配接器/模組透過 `router` 註冊的 HTTP/WebSocket 路由，其生命週期由框架按**歸屬原則**自動管理：

- 註冊時的 `module_name`（命名空間）即歸屬識別；**reload / stop / unload 時框架會自動清理該歸屬下的全部路由與連線資源**，無需手動註銷
- 因此 **`start()`（模組為 `on_load`）中必須無條件重新註冊路由**。不要用實例層級布林旗標做「只註冊一次」的最佳化：設定熱重載（如帳戶欄位變更即時保存）會觸發 stop/start 且**複用同一實例**，旗標殘留會導致路由被清理後**永久遺失**，表現為介面 404 且重啟行程才恢復

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # 每次啟動無條件重新註冊（reload 後路由已隨上次 stop 自動清理）
        router.register_http_route(self.platform, "/qr/start", self._qr_start, methods=["POST"])
        router.register_http_route(self.platform, "/qr/poll", self._qr_poll, methods=["POST"])
```

模組側同理（`on_load` 中註冊）：

```python
class MyModule(BaseModule):
    async def on_load(self):
        router.register_http_route("MyModule", "/api/panel", self._panel, methods=["GET"])
```

需要**提前手動卸載**路由（如動態下線某個入口）時，可主動註銷：

```python
from ErisPulse.Core import router

router.unregister_http_route(self.platform, "/qr/start")
```

- 前端/呼叫方在熱重載視窗可能收到路由 404，屬瞬時現象；面向瀏覽器的互動頁建議對 404 做有限次自動重試

## 事件轉換

### 1. 嚴格遵循 OneBot12 標準

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """轉換事件"""
        onebot_event = {
            "id": str(raw_event.get("event_id", uuid.uuid4())),
            "time": int(time.time()),
            "type": self._convert_type(raw_event.get("type")),
            "detail_type": self._convert_detail_type(raw_event),
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,  # 保留原始資料（必須）
            "myplatform_raw_type": raw_event.get("type", "")  # 原始類型（必須）
        }
        return onebot_event
```

### 2. 時間戳標準化

```python
def _convert_timestamp(self, timestamp):
    """轉換為 10 位秒級時間戳"""
    if not timestamp:
        return int(time.time())
    
    # 如果是毫秒級時間戳
    if timestamp > 10**12:
        return int(timestamp / 1000)
    
    # 如果是秒級時間戳
    return int(timestamp)
```

### 3. 事件 ID 產生

```python
import uuid

def _generate_event_id(self, raw_event):
    """產生事件 ID"""
    event_id = raw_event.get("event_id")
    if event_id:
        return str(event_id)
    # 如果平台沒有提供 ID，產生 UUID
    return str(uuid.uuid4())
```

## SendDSL 實作

`At`/`AtAll`/`Reply` 修飾器已由框架 SendDSL 基底類別內建，配接器只需實作 `Raw_ob12` 和具體傳送方法。使用 `self._apply_modifiers(message)` 和 `self.send_context` 簡化開發。

### 1. 必須回傳 Task 物件

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """推薦實作：使用框架輔助方法"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    def Text(self, text: str):
        return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 2. 鏈式修飾方法回傳 self

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self # 回傳 self
```

### 3. 支援平台特有方法

```python
class Send(BaseAdapter.Send):
    def Sticker(self, sticker_id: str):
        """傳送貼圖"""
        return asyncio.create_task(
            self._adapter.call_api(
                endpoint="/send_sticker",
                message=[{"type": "sticker", "data": {"id": sticker_id}}],
                **self.send_context
            )
        )
    
    def Card(self, card_data: dict):
        """傳送卡片訊息"""
        return asyncio.create_task(
            self._adapter.call_api(
                endpoint="/send_card",
                message=[{"type": "card", "data": card_data}],
                **self.send_context
            )
        )
```

## API 回應

### 1. 標準化回應格式

框架提供 `make_response()` 和 `make_error()` 方法建構標準化回應：

```python
async def call_api(self, endpoint: str, **params):
    try:
        raw_response = await self._platform_api_call(endpoint, **params)
        
        if raw_response.get("success"):
            return self.make_response(
                data=raw_response.get("data"),
                message_id=raw_response.get("data", {}).get("message_id", ""),
                raw=raw_response,
            )
        else:
            return self.make_error(
                retcode=raw_response.get("code", 10001),
                message=raw_response.get("message", ""),
                raw=raw_response,
            )
    except Exception as e:
        return self.make_error(message=str(e))
```

`make_response()` 會自動產生包含 `{platform}_raw` 鍵的回應字典。`make_error()` 預設使用 `retcode=34000`（Platform Error）。

### 2. 錯誤碼規範

遵循 OneBot12 標準錯誤碼：

```python
# 1xxxx - 動作請求錯誤
10001: Bad Request
10002: Unsupported Action
10003: Bad Param

# 2xxxx - 動作處理器錯誤
20001: Bad Handler
20002: Internal Handler Error

# 3xxxx - 動作執行錯誤
31000: Database Error
32000: Filesystem Error
33000: Network Error
34000: Platform Error
35000: Logic Error
```

## 多帳戶支援

### 1. 宣告式設定（推薦）

使用 `AccountConfigClass` 宣告設定類別後，框架自動管理多帳戶載入、驗證和模板產生。`BotAccountConfig` 基底類別提供 `enabled` 和 `name` 欄位，配接器無需宣告：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Bot Token"},
        "required": True,
        "secret": True,
    })

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            self.logger.info(f"啟動帳戶 {name}")
            await self._connect(name, account.token)
            # bot_id 由框架自動從平台協定/登入回應中取得並回填
    
    async def call_api(self, endpoint: str, **params):
        account_id = params.pop("account_id", None)
        name, account = self._resolve_account(account_id)
        # name: 帳戶名, account: MyBotConfig 實例
```

設定檔自動產生為：

```toml
[MyAdapter.accounts.default]
token = ""
enabled = true
name = ""
```

### 2. 帳戶選擇機制

傳送時指定的帳戶識別（`Using()` / 事件鏈綁定）由框架自動解析，匹配優先順序：

1. **帳戶名** — 設定鍵名精確匹配
2. **`bot_id` 欄位** — 帳戶設定中的 `bot_id`（執行期自動回填，通常即 `event["self"]["user_id"]`）
3. **任意 str 欄位** — 設定中其他字串欄位
4. **後備** — 第一個啟用的帳戶

配接器實作 `call_api` 時用框架內建的帳戶解析完成「識別 → 帳戶設定」映射：

```python
# 按帳戶名匹配
name, account = self._resolve_account("account1")

# 按 bot_id 匹配（最常用的方式，來自事件）
name, account = self._resolve_account("bot_123")

# 取得第一個啟用的帳戶（傳入 None）
name, account = self._resolve_account(None)
```

## 錯誤處理

### 1. 分類例外處理

使用 `make_error()` 建構標準化錯誤回應。透過 `sdk.client` 發出請求時捕捉 ErisPulse 例外：

```python
from ErisPulse.Core.Bases.errors import ClientError, ClientTimeoutError

async def call_api(self, endpoint: str, **params):
    try:
        from ErisPulse.Core import client
        resp = await client.post(
            f"https://api.platform.com/{endpoint}",
            json=params,
            max_retries=2,
        )
        response = await resp.json()
        return self.make_response(data=response, raw=response)
    except ClientTimeoutError:
        self.logger.error(f"請求逾時: {endpoint}")
        return self.make_error(retcode=32000, message="請求逾時")
    except ClientError as e:
        self.logger.error(f"網路錯誤: {e}")
        return self.make_error(retcode=33000, message="網路請求失敗")
    except json.JSONDecodeError:
        self.logger.error("JSON 解析失敗")
        return self.make_error(retcode=10006, message="回應格式錯誤")
    except Exception as e:
        self.logger.error(f"未知錯誤: {e}", exc_info=True)
        return self.make_error(message=str(e))
```

> **向下相容**：直接使用 `aiohttp` 的舊配接器程式碼不受影響，仍可捕捉 `aiohttp.ClientError`。例外轉換僅在透過 `sdk.client` 發起請求時生效。

### 2. 日誌記錄

框架自動為配接器建立子 logger（`sdk.logger.get_child("MyAdapter")`），無需手動初始化：

```python
class MyAdapter(BaseAdapter):
    # ConfigClass = ...  # 宣告設定類別後 self.logger 自動可用
    
    async def start(self):
        self.logger.info("配接器啟動中...")
        # ...
        self.logger.info("配接器啟動完成")
    
    async def shutdown(self):
        self.logger.info("配接器關閉中...")
        # ...
        self.logger.info("配接器關閉完成")
```

## 測試

### 1. 單元測試

```python
import pytest
from ErisPulse.Core.Bases import BaseAdapter

class TestMyAdapter:
    def test_converter(self):
        """測試轉換器"""
        converter = MyPlatformConverter()
        raw_event = {"type": "message", "content": "Hello"}
        result = converter.convert(raw_event)
        assert result is not None
        assert result["platform"] == "myplatform"
        assert "myplatform_raw" in result
    
    def test_api_response(self):
        """測試 API 回應格式"""
        adapter = MyAdapter()
        response = adapter.call_api("/test", param="value")
        assert "status" in response
        assert "retcode" in response
```

### 2. 整合測試

```python
@pytest.mark.asyncio
async def test_adapter_start():
    """測試配接器啟動"""
    adapter = MyAdapter()
    await adapter.start()
    assert adapter._connected is True

@pytest.mark.asyncio
async def test_send_message():
    """測試傳送訊息"""
    adapter = MyAdapter()
    await adapter.start()
    
    result = await adapter.Send.To("user", "123").Text("Hello")
    assert result is not None
```

## 反向轉換與訊息建構

`Raw_ob12` 是配接器**必須實作**的方法，是反向轉換（OneBot12 → 平台）的統一入口。標準方法（`Text`、`Image` 等）應委託給 `Raw_ob12`，修飾器狀態（`At`/`Reply`/`AtAll`）需在 `Raw_ob12` 內合併為訊息段。

`MessageBuilder` 是配合 `Raw_ob12` 使用的訊息段建構工具，支援鏈式呼叫和快速建構。

> 完整的實作規範、程式碼範例和使用方法請參閱：
> - [傳送方法規範 §6 反向轉換規範](../../standards/send-method-spec.md#6-反向轉換規範onebot12--平台)
> - [傳送方法規範 §11 訊息建構器](../../standards/send-method-spec.md#11-訊息建構器-messagebuilder)

## 平台事件方法擴充

配接器可以為 Event 包裝類別註冊平台專有方法，讓模組開發者能更方便地存取平台特有資料。

### 1. 使用 Mixin 類別批次註冊（推薦）

當平台有多個專有方法時，推薦使用 Mixin 類別：

```python
# 在配接器的 start() 或模組層級註冊
from ErisPulse.Core.Event import register_event_mixin

class MyPlatformEventMixin:
    def get_chat_name(self):
        """取得聊天名稱"""
        return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

    def is_official_message(self):
        """判斷是否為官方訊息"""
        raw = self.get("myplatform_raw", {})
        return raw.get("sender", {}).get("is_official", False)

    def get_message_type(self):
        """取得平台訊息類型"""
        return self.get("myplatform_raw", {}).get("msg_type", "text")

# 批次註冊
register_event_mixin("myplatform", MyPlatformEventMixin)
```

### 2. 使用裝飾器註冊單一方法

```python
from ErisPulse.Core.Event import register_event_method

@register_event_method("myplatform")
def get_chat_name(self):
    return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")
```

### 3. 配接器關閉時清理

```python
from ErisPulse.Core.Event import unregister_platform_event_methods

class MyAdapter(BaseAdapter):
    async def shutdown(self):
        # 清理平台事件方法註冊
        unregister_platform_event_methods("myplatform")
        # ... 其他清理
```

> 更詳細的註冊和註銷說明請參閱 [事件系統 API - 註冊平台擴充方法](../../api-reference/event-system.md#配接器註冊平台擴充方法)。

## 文件維護

### 1. 維護平台特性文件

在 `docs/zh-TW/platform-guide/` 下建立 `{platform}.md` 文件(其它語言版本會自動產生)：

```markdown
# 平台名稱配接器文件

## 基本資訊
- 對應模組版本: 1.0.0
- 維護者: Your Name

## 支援的訊息傳送類型
...

## 特有事件類型
...

## 設定選項
...
```

### 2. 更新版本資訊

發布新版本時，更新文件中的版本資訊：

```toml
[project]
version = "2.0.0"  # 更新版本號
```

## 相關文件

### 回顧前置知識

- [配接器開發入門](getting-started.md) - 建立第一個配接器
- [配接器核心概念](core-concepts.md) - 了解配接器架構
- [SendDSL 詳解](send-dsl.md) - 學習訊息傳送

### 配接器完善之後

- [發布與模組商店指南](../publishing.md) - 發布到 PyPI 與模組商店



### 事件转换器

# 事件轉換器實現指南

> [!TIP]
> **什麼時候需要閱讀這篇**：適配器開發路徑內必讀（事件轉換器）。不需要則跳過，不影響其它功能的使用。

適配器收到平台原生事件後，由事件轉換器 (Converter) 把它轉換為 ErisPulse 統一的 OneBot12 標準格式——平台事件怎麼進框架，就由這一個類決定。

## Converter 職責

```
平台原生事件 ──→ Converter.convert() ──→ OneBot12 標準事件
```

Converter 只負責**正向轉換**（接收方向），即將平台的原生事件數據轉換為 OneBot12 標準格式。反向轉換（發送方向）由 `Send.Raw_ob12()` 方法處理。

### 核心原則

1. **無損轉換**：原始數據必須完整保留在 `{platform}_raw` 字段中
2. **標準兼容**：轉換後的事件必須符合 OneBot12 標準格式
3. **平台擴展**：平台特有數據使用 `{platform}_` 前綴字段存儲

## BaseConverter 基類（推薦）

從 2.7.0 起，框架提供 `BaseConverter` 基類（`ErisPulse.Core.Bases`），封裝 OneBot12 事件的**公共字段建構**與**常用消息段輔助**，讓轉換器只需聚焦類型映射：

```python
from ErisPulse.Core.Bases import BaseConverter


class MyConverter(BaseConverter):
    def __init__(self):
        super().__init__(platform="myplatform")

    def convert(self, raw_event: dict) -> dict | None:
        if not isinstance(raw_event, dict):
            return None
        event_type = raw_event.get("type", "")
        base = self.build_base_event(raw_event, event_type)  # id/time/platform/self/raw
        if event_type == "message":
            base["type"] = "message"
            base["detail_type"] = "group" if raw_event.get("group_id") else "private"
            base["user_id"] = str(raw_event.get("sender_id", ""))
            base["message"] = [self.text(raw_event.get("content", ""))]
            base["alt_message"] = raw_event.get("content", "")
            return base
        return None
```

`build_base_event()` 已填充的公共字段：

| 字段 | 來源 |
|------|------|
| `id` | `raw_event["event_id"]`，缺省自生成 UUID |
| `time` | `raw_event["timestamp"]`，缺省當前時間 |
| `platform` | 建構時傳入的 `platform` |
| `self` | `{"platform": ..., "user_id": raw_event["bot_id"]}` |
| `{platform}_raw` | 原始事件（滿足"無損轉換"原則） |
| `{platform}_raw_type` | 原始事件類型 |

常用消息段輔助方法（均為靜態方法，直接複用）：

```python
converter.text("hi")          # {"type": "text", "data": {"text": "hi"}}
converter.at("123456")        # {"type": "mention", "data": {"user_id": "123456"}}
converter.image("file.png")   # {"type": "image", "data": {"file": "file.png"}}
```

> 手動實現時 `build_base_event` 的公共字段建構是必須重複寫的樣板代碼，使用 `BaseConverter` 可省去這部分，且天然滿足"無損轉換"（原始事件始終進 `{platform}_raw`）。

## convert() 方法

### 方法簽名

```python
def convert(self, raw_event: dict) -> dict:
    """
    將平台原生事件轉換為 OneBot12 標準格式

    :param raw_event: 平台原生事件數據
    :return: OneBot12 標準格式事件字典
    """
    pass
```

### 返回值結構

轉換後的事件字典應包含以下標準字段：

```python
{
    "id": "事件唯一ID",
    "time": 1234567890,           # Unix 時間戳（秒）
    "type": "message",             # 事件類型
    "detail_type": "private",      # 詳細類型
    "platform": "myplatform",      # 平台名稱
    "self": {
        "platform": "myplatform",
        "user_id": "bot_user_id"
    },

    # 消息事件字段
    "user_id": "sender_id",
    "message": [...],              # OneBot12 消息段列表
    "alt_message": "純文本內容",

    # 必須保留原始數據
    "myplatform_raw": { ... },     # 平台原生事件完整數據
    "myplatform_raw_type": "原生事件類型名",
}
```

## 必填字段映射

### 通用字段（所有事件類型）

| OB12 字段 | 類型 | 說明 |
|-----------|------|------|
| `id` | str | 事件唯一標識符 |
| `time` | int | Unix 時間戳（秒） |
| `type` | str | 事件類型：`message` / `notice` / `request` / `meta` |
| `detail_type` | str | 詳細類型：`private` / `group` / `friend` 等 |
| `platform` | str | 平台名稱，與適配器註冊名一致 |
| `self` | dict | 机器人信息：`{"platform": "...", "user_id": "..."}` |

### 消息事件額外字段

| OB12 字段 | 類型 | 說明 |
|-----------|------|------|
| `user_id` | str | 發送者 ID |
| `message` | list[dict] | OneBot12 消息段列表 |
| `alt_message` | str | 純文本備用內容 |

### 通知事件額外字段

| OB12 字段 | 類型 | 說明 |
|-----------|------|------|
| `user_id` | str | 相關用戶 ID |
| `operator_id` | str | 操作者 ID（如群成員變動） |

## 點名歸屬判定的事件契約

框架的命令點名歸屬（`must_at_bot` / `ignore_other_mentions`）、@ 點名優待（被 @ 的帳戶豁免跨帳戶去重）與回聲過濾都依賴兩個轉換產物：

1. **mention 段**：平台 @ 事件轉為 `{"type": "mention", "data": {"user_id": "..."}}`，`user_id` 缺失時框架看不到這次點名（`@全體成員` 等廣播形態不產 `user_id`，本就不計入點名）
2. **`self` 字段**：`{"platform": ..., "user_id": "機器人ID"}`，多帳戶適配器還應帶 `account_id`（帳戶名）——框架據此判定「被 @ 的是不是本帳戶」

轉換產物缺失時框架的行為（也是「命令沒觸發 / 點名攔截不生效」類問題的排查方向）：

| 缺失產物 | 表現 |
|---|---|
| 不產 mention 段 | 框架看不到任何點名：`must_at_bot` 永不滿足（全部群命令被拒）；`ignore_other_mentions` 不攔任何消息（點名其它帳戶的命令照常觸發） |
| 不產 `self` 字段 | 本帳戶身份未知：`must_at_bot` 一律視為未點名（群命令被拒）；`ignore_other_mentions` 不生效（保持放行，不做點名他人拒絕）；回聲過濾退化為 `user_id` 比對 |

繼承 `AccountAdapter` 基類時 `self` 字段由基類按帳戶自動補全（見[適配器核心概念](core-concepts.md)），轉換器只需產出 mention 段。

## 消息段轉換

OneBot12 標準定義了以下消息段類型：

```python
# 文本
{"type": "text", "data": {"text": "Hello"}}

# 圖片
{"type": "image", "data": {"file": "https://example.com/img.jpg"}}

# 音頻
{"type": "audio", "data": {"file": "https://example.com/audio.mp3"}}

# 視頻
{"type": "video", "data": {"file": "https://example.com/video.mp4"}}

# 文件
{"type": "file", "data": {"file": "https://example.com/doc.pdf"}}

# @提及
{"type": "mention", "data": {"user_id": "123"}}

# @全體
{"type": "mention_all", "data": {}}

# 回覆
{"type": "reply", "data": {"message_id": "msg_123"}}
```

如果平台有不支援的消息段類型，可以省略該段或轉換為最接近的標準類型。

## alt_message 渲染約定

`alt_message` 是消息事件的純文本備用內容，供日誌歸檔、`extract_text` 文本匹配與命令分發兜底使用。各適配器生成 `alt_message` 時應遵循以下約定（尤其注意 mention 段）：

- **mention 段**優先渲染為 `@暱稱`；平台未提供暱稱時回退為 `@{user_id}`；`user_id` 為 `all`（@全體成員）時渲染為 `@全體成員`
- 暱稱與 `user_id` **兩者皆缺時省略該段**，不得輸出空的 `"@"`——如 `"@ 幫助"` 會污染文本匹配與命令解析口徑
- 注意 `data.get("user_name", fallback)` 陷阱：若建構消息段時 `user_name` 預設存了空字串，鍵存在會導致 fallback 永不生效；應使用 `data.get("user_name") or data.get("user_id")` 的寫法
- 其餘消息段的渲染風格（如 `[圖片]`、`[語音]`）與各段之間的拼接方式（`""` 或 `" "`）保持適配器自身既有口徑，不做强制統一

```python
# mention 段渲染示例
data = seg.get("data") or {}
user_id = str(data.get("user_id") or "").strip()
user_name = str(data.get("user_name") or "").strip()
if user_id == "all":
    parts.append("@全體成員")
elif user_name:
    parts.append(f"@{user_name}")
elif user_id:
    parts.append(f"@{user_id}")
```

## 平台擴展字段

平台特有的數據應使用 `{platform}_` 前綴存儲，避免與標準字段衝突：

```python
{
    # 標準字段
    "type": "message",
    "detail_type": "group",
    # ...

    # 平台擴展字段
    "myplatform_raw": { ... },          # 原始事件數據（必須）
    "myplatform_raw_type": "chat",      # 原始事件類型（必須）

    # 其他平台特有字段
    "myplatform_group_name": "群名稱",
    "myplatform_sender_role": "admin",
}
```

> **重要**：`{platform}_raw` 字段是必須的，ErisPulse 的事件系統和模組可能依賴它來存取平台原始數據。

## 完整示例

以下是一個完整的 Converter 實現：

```python
class MyConverter:
    def __init__(self, platform: str):
        self.platform = platform

    def convert(self, raw_event: dict) -> dict:
        event_type = raw_event.get("type", "")

        base_event = {
            "id": raw_event.get("id", ""),
            "time": raw_event.get("timestamp", 0),
            "platform": self.platform,
            "self": {
                "platform": self.platform,
                "user_id": raw_event.get("self_id", ""),
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": event_type,
        }

        if event_type == "chat":
            return self._convert_message(raw_event, base_event)
        elif event_type == "notification":
            return self._convert_notice(raw_event, base_event)
        elif event_type == "request":
            return self._convert_request(raw_event, base_event)

        return base_event

    def _convert_message(self, raw: dict, base: dict) -> dict:
        base["type"] = "message"
        base["detail_type"] = "group" if raw.get("group_id") else "private"
        base["user_id"] = raw.get("sender_id", "")
        base["message"] = self._convert_message_segments(raw.get("content", ""))
        base["alt_message"] = raw.get("content", "")

        if raw.get("group_id"):
            base["group_id"] = raw["group_id"]

        return base

    def _convert_message_segments(self, content: str) -> list:
        segments = []
        if content:
            segments.append({"type": "text", "data": {"text": content}})
        return segments

    def _convert_notice(self, raw: dict, base: dict) -> dict:
        base["type"] = "notice"
        notification_type = raw.get("notification_type", "")

        if notification_type == "member_join":
            base["detail_type"] = "group_member_increase"
            base["user_id"] = raw.get("user_id", "")
            base["group_id"] = raw.get("group_id", "")
            base["operator_id"] = raw.get("operator_id", "")
        elif notification_type == "friend_add":
            base["detail_type"] = "friend_increase"
            base["user_id"] = raw.get("user_id", "")

        return base

    def _convert_request(self, raw: dict, base: dict) -> dict:
        base["type"] = "request"
        request_type = raw.get("request_type", "")

        if request_type == "friend":
            base["detail_type"] = "friend"
            base["user_id"] = raw.get("user_id", "")
            base["comment"] = raw.get("message", "")
        elif request_type == "group_invite":
            base["detail_type"] = "group"
            base["group_id"] = raw.get("group_id", "")
            base["user_id"] = raw.get("inviter_id", "")

        return base
```

## 富媒體消息轉換示例

實際平台的消息通常包含圖片、@提及、回覆等富媒體內容。以下是 `_convert_message_segments` 處理多種消息類型的示例：

```python
def _convert_message_segments(self, raw_content: list) -> list:
    """將平台原生消息段列表轉換為 OneBot12 標準消息段"""
    segments = []

    for item in raw_content:
        item_type = item.get("type", "")

        if item_type == "text":
            segments.append({
                "type": "text",
                "data": {"text": item.get("content", "")}
            })

        elif item_type == "image":
            file_url = item.get("url") or item.get("file_id", "")
            segments.append({
                "type": "image",
                "data": {"file": file_url}
            })

        elif item_type == "at":
            segments.append({
                "type": "mention",
                "data": {"user_id": item.get("target_id", "")}
            })

        elif item_type == "reply":
            segments.append({
                "type": "reply",
                "data": {"message_id": item.get("reply_to_id", "")}
            })

        elif item_type == "at_all":
            segments.append({"type": "mention_all", "data": {}})

        else:
            segments.append({
                "type": "text",
                "data": {"text": f"[不支援的消息類型: {item_type}]"}
            })

    return segments
```

## 常見陷阱

### 1. 缺少 `{platform}_raw` 字段

這是常見的錯誤。缺少原始數據字段會導致模組無法存取平台特有的資訊。

```python
base_event["myplatform_raw"] = raw_event        # 必須！
base_event["myplatform_raw_type"] = event_type   # 必須！
```

### 2. 時間戳格式錯誤

OneBot12 標準要求 `time` 字段為 Unix 秒級時間戳（整數）。如果你的平台返回毫秒時間戳或 ISO 格式字串，需要轉換：

```python
import time

# 毫秒 → 秒
"time": raw_event.get("timestamp", 0) // 1000

# ISO 字串 → 秒
"time": int(time.mktime(time.strptime(raw_event["created_at"], "%Y-%m-%dT%H:%M:%S")))
```

### 3. 缺少 `self` 字段

`self` 字段包含機器人自身資訊，`user_id` 為機器人的帳號 ID。多 Bot 場景下此字段至關重要：

```python
"self": {
    "platform": self.platform,
    "user_id": raw_event.get("bot_id", ""),   # 機器人自身的 ID
}
```

### 4. detail_type 使用了非標準值

`detail_type` 必須使用 OneBot12 標準定義的值，如 `private`、`group`、`friend_increase`、`group_member_increase` 等。不要使用平台特有的命名。

### 5. 往返一致性

確保 Converter 生成的消息段類型與 Send 端支援的方法對應。例如，如果 Converter 將平台的圖片消息轉換為 `{"type": "image", ...}`，那麼 Send 端的 `Image()` 方法必須能處理圖片發送。

## 最佳實踐

1. **總是保留原始數據**：`{platform}_raw` 字段不能省略
2. **使用標準消息段**：盡量將平台消息轉換為 OneBot12 標準消息段
3. **合理設定 detail_type**：使用標準類型（`private`/`group`/`channel` 等），不要自訂
4. **處理邊界情況**：原始事件可能缺少某些字段，使用 `.get()` 並提供合理預設值
5. **效能考量**：`convert()` 在每個事件上呼叫，避免在其中執行耗時操作

## 相關文件

### 繼續適配器開發路徑

- [適配器核心概念](core-concepts.md) - 適配器整體架構
- [SendDSL 詳解](send-dsl.md) - 反向轉換（發送方向）

### 遵循正式規範

- [事件轉換標準](../../standards/event-conversion.md) - 正式的事件轉換規範
- [會話類型系統](../../standards/session-types.md) - 會話類型映射規則



======
存储驱动开发
======


存储驱动开发
------


### 存储驱动开发入门

# 存儲驅動開發入門

> [!TIP]
> **什麼時候需要閱讀這篇**：當你需要為 ErisPulse 接入新的存儲後端（自研資料庫、Redis、雲端儲存），讓 `sdk.storage` 直接支援你的後端，且業務程式碼無需修改。如果你只使用 sqlite / mysql / postgres 則跳過，請閱讀[存儲後端](../../advanced/storage-backends.md)。

跟著這篇完成，你將得到一個安裝即註冊、修改設定即啟用的存儲驅動。

## 使用 epsdk create 生成

SDK 腳手架會直接生成與模板倉同口徑的骨架（ConfigClass / I18nClass / Dialect / Storage 四件套 + register、入口點聲明與離線測試）：

```bash
epsdk create driver -n MyStorage --driver-category storage
```

互動模式 `epsdk create` 選 `4. Driver` 後再選 `1. Storage` 等效。驅動類目 `client` / `server` 規劃中，選擇後提示暫未開放、不生成項目。生成目錄 `MyStorage/`：驅動實現在 `src/erispulse_my_storage/driver.py`，按下文改名清單替換註冊名與方言細節即可。

## 從模板開始

模板倉庫已備齊骨架、離線測試與 CI 門禁：

```bash
git clone https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate.git my-storage
cd my-storage
```

骨架結構：

```
my-storage/
├── pyproject.toml                          # entry-points 組 erispulse.driver.storage
├── src/erispulse_storage_template/
│   ├── __init__.py                         # 導入即調用 register()
│   └── driver.py                           # ConfigClass + I18nClass + Dialect + Storage
└── tests/                                  # 離線單元測試（不連資料庫）
```

## 改名清單

四處名稱必須一致，改一處漏一處就會註冊不上或讀不到配置：

| 位置 | 模板值 | 改成 |
|---|---|---|
| 包目錄 / `pyproject.toml` 的 `name` | `erispulse_storage_template` / `ErisPulse-StorageDriverTemplate` | 你的套件名 |
| `TemplateDialect.name` | `template` | 註冊名（例如 `mydb`） |
| `pyproject.toml` entry-point 鍵 | `template` | 同上註冊名 |
| i18n 鍵路徑 | `core.storage.cfg.template.*` | `core.storage.cfg.<註冊名>.*` |

註冊名同時也是設定區段名：`ErisPulse.storage.<註冊名>`。

## 聲明驅動依賴

資料庫客戶端的依賴由你的套件宣告、隨套件安裝，框架在執行時不會安裝任何依賴：

```toml
[project]
dependencies = [
    "ErisPulse>=x.y.z,<3",
    "your-db-client>=x.y.z",
]

[project.entry-points."erispulse.driver.storage"]
mydb = "erispulse_storage_mydb"
```

方言中使用 `driver_module` 聲明客戶端的導入名，若缺失，框架會報錯並附上安裝指引：

```python
class MyDialect(SQLDialect):
    name = "mydb"
    driver_module = "your_db_client"
```

## 安裝並啟用

```bash
pip install -e .
```

`config/config.toml`：

```toml
[ErisPulse.storage]
backend = "mydb"

[ErisPulse.storage.mydb]
host = "127.0.0.1"
port = 5432
database = "erispulse"
```

配置項由你的 `ConfigClass` 進行宣告，未設定的項目會取用欄位的預設值。

## 驗證註冊

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # 若包含 'mydb' 即表示註冊成功
```

業務程式碼一律透過門面呼叫，不直接 import 後端類別：

```python
from ErisPulse import sdk

await sdk.storage.aset("greeting", {"hello": "world"})
value = await sdk.storage.aget("greeting")
```



### 驱动核心概念

# 存儲驅動核心概念

> [!TIP]
> **什麼時候需要閱讀本文**：當你已經跑通範本，想要搞清楚註冊名 / 方言名 / 配置節 / i18n 鍵之間的契約，或者想要實現連接池、事務連接與語句執行漏斗。還沒有跑通範本的話，請先閱讀[驅動開發入門](getting-started.md)。

## 注冊與發現

後端經註冊表發現，不限於內建三種。內建 sqlite 導入時自註冊；mysql / postgres 由獨立官方包（`ErisPulse-Storage-MySQL` / `ErisPulse-Storage-Postgres`）經 entry-points 註冊，外部後端與內建後端地位相同。

| Item / 項 | Description / 說明 |
|---|---|
| 注冊 / Register | 包模組導入時調用 `register_storage_backend(name, cls)`；`ErisPulse.storage.backend` 填註冊名即啟用 |
| 發現 / Discovery | `pyproject.toml` 聲明 entry-points 組 `erispulse.driver.storage`（第二字段 driver、第三字段類目；舊組 `erispulse.storage.backends` 兼容掃描），框架建立儲存實例前掃描並載入 |
| 版本聲明 / min_sdk_version | 包模組級屬性 `min_sdk_version = "x.y.z"`（腳手架地板 `2.13.0.dev0`）；框架載入期校驗，不滿足時明確報錯並跳過載入，未聲明放行 |
| 名字一致 / Naming | 註冊名 = `dialect.name` = 配置節名 `ErisPulse.storage.<註冊名>`，三處一致 |
| 未註冊的後端 | 報錯並列出當前可用後端，不靜默回落 sqlite |

註冊表查詢：

```python
from ErisPulse.Core.storage import (
    get_backend_config_class,
    get_backend_schema,
    get_registered_backends,
)

print(get_registered_backends())        # 已註冊後端名
print(get_backend_schema("mydb"))       # 配置宣告渲染出的表單 schema
print(get_backend_config_class("mydb")) # ConfigClass 本身
```

## 四件套契約

一個 SQL 驅動由四個聲明組成，框架根據這些聲明生成配置模板、面板表單與翻譯鍵：

| 聲明 | 基類 | 作用 |
|---|---|---|
| `ConfigClass` | `BaseConfig`（dataclass） | 欄位即配置項，預設值 / 描述 / 控件由此聲明；配置節 `ErisPulse.storage.<註冊名>` |
| `I18nClass` | `BaseI18n` | 翻譯鍵聲明，註冊時自動登記；未顯式指定 `key` 的鍵取 `core.storage.cfg.<註冊名>.<屬性名>`，i18n 域 `storage.<註冊名>` |
| `dialect` | `SQLDialect` 實例 | 註冊名、驅動導入名、占位符風格、欄位類型、UPSERT 與 DDL |
| `Storage` | `SQLStorageBase` | 連線管理與執行漏斗；類屬性掛 `ConfigClass` / `I18nClass` / `dialect` |

配置欄位的描述引用 i18n 鍵，控件與分組寫在 `metadata`：

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey


class MyI18nKeys(BaseI18n):
    host = I18nKey(default="Host", zh_CN="主機", zh_TW="主機", en="Host", ja="ホスト", ru="Хост")


@dataclass
class MyConfig(BaseConfig):
    host: str = field(
        default="127.0.0.1",
        metadata={
            "description": {"i18n": "core.storage.cfg.mydb.host", "default": "Host"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
```

完整可執行骨架見模板倉 `src/erispulse_storage_template/driver.py`。

## 方言要覆寫什麼

| 成員 | 預設值 | 何時覆寫 |
|---|---|---|
| `name` | `""` | 必填，註冊名 |
| `extra_name` | `""` | 兼容舊配置節名時填入 |
| `driver_module` | `""`（零依賴內建驅動） | 需要第三方客戶端時填入其導入名 |
| `translate_sql(sql)` | 原樣返回 | 通用 `?` 占位符轉平台風格（`%s` / `$1..$n`） |
| `quote(name)` | `"name"` | 平台標識符引用風格不同（反引號 / 方括號） |
| `key_column_type` / `value_column_type` | `TEXT` / `TEXT` | KV 表主鍵需要長度限制或二進制類型 |
| `kv_table_ddl(...)` / `upsert_kv_sql(...)` | 通用建表與 UPSERT | 平台語法不同（`ON CONFLICT` / `ON DUPLICATE KEY`） |

## 連接與執行漏斗

`SQLStorageBase` 將平台相關部分收斂成七個鈎子，其餘（KV / 表查詢 / 事務編排 / 失敗語義）由基類提供：

| 鈎子 | 職責 |
|---|---|
| `_create_loop_resource()` | 建立當前事件循環的連接池 |
| `_destroy_loop_resource(resource)` | 關閉連接池 |
| `_acquire_resource_conn(resource)` | 從池中取得連接 |
| `_release_resource_conn(resource, conn)` | 釋放連接 |
| `_open_txn_conn()` | 開啟事務專用連接 |
| `_close_txn_conn(conn)` | 關閉事務連接 |
| `_exec_query_on(kind, sql, params, conn)` | 語句執行漏斗，根據 kind 分派讀 / 寫操作 |

配置在 `__init__` 內經由 `self._load_backend_config()` 讀取，得到 `ConfigClass` 實例。

## 能力聲明

| 類屬性 | 預設 | 含義 |
|---|---|---|
| `_SUPPORTS_THREAD_BRIDGE` | `False` | 真並發後端：sync-in-async 調用走有界線程池橋接 |
| `_SUPPORTS_CONN_ROUTING` | `False` | 同步事務連接路由 |

## 故障軟降級

連接失敗不會阻塞或導致框架崩潰：當建立連接池的重試次數耗盡後，進入冷卻期，在此期間存儲操作會快速失敗，冷卻結束後會自動嘗試重新連接，並發送 `storage.unreachable` / `storage.recovered` 事件。連接參數的變更需要重啟後才會生效。這套語義由基類提供，驅動只需負責如實拋出連接異常。

## 非 SQL 後端

Redis 一類 KV 後端繼承 `BaseStorage` 實現異步 KV 接口後，可直接用 `KVQueryBuilder` 獲得鏈式表查詢能力（內存過濾，適合中小數據量）。



### 驱动最佳实践

# 儲存驅動最佳實踐

> [!TIP]
> **何時需要閱讀本文**：當你的驅動要發布給他人使用，或是 CI 紅燈、真機行為與預期不符時。若只想先讓驅動跑通，請先閱讀[驅動開發入門](getting-started.md)。

## 測試離線

單元測試禁用真實資料庫連接、禁用真實網路請求、禁用讀取使用者 config。註冊與宣告是純記憶體行為，可離線斷言：

```python
import importlib

import erispulse_storage_mydb  # 導入即註冊

storage_mod = importlib.import_module("ErisPulse.Core.storage")


def test_registered():
    assert "mydb" in storage_mod.get_registered_backends()


def test_config_defaults():
    from erispulse_storage_mydb import MyConfig

    cfg = MyConfig()
    assert cfg.host == "127.0.0.1"
```

`ErisPulse.Core.storage` 屬性被單例遮蔽，要取得真實子模組須使用 `importlib.import_module`。

異常路徑與正常路徑同等對待：連線失敗、驅動遺失、未註冊後端都要有斷言。修 bug 先有紅測試。

## 真機驗證

真機腳本放入 `tests/manual/`，由 `conftest` 的 `collect_ignore` 排除，不進入 CI：

```
tests/
├── conftest.py          # collect_ignore = ["manual"]
├── test_driver.py       # 離線
└── manual/
    └── verify_mydb.py   # 真機：建表 / 讀寫 / 事務 / 斷連冷卻
```

真機至少需覆蓋：KV 讀寫、表查詢、事務提交與回滾、斷連後快速失敗與冷卻恢復。

## 依賴與相容性

- 聲明 `ErisPulse>=x.y.z,<3` 相容區間；腳手架地板 `2.13.0.dev0`（驅動入口點掃描與加載期 `min_sdk_version` 檢查為 2.13 契約），pip 規格顯式含 dev 號時接受預發布版本
- 包模組級聲明 `min_sdk_version`：使用者環境 SDK 過低時框架在加載期明確報錯並跳過加載，未聲明則放行
- 資料庫用戶端依賴隨包聲明，框架不在執行時安裝依賴
- 已發布的配置鍵不得改名或改語意；新增項目給預設值，舊配置零變動可用
- 註冊名一旦發布即固定，改名等於換後端

## 版本與發布

版本號三處一致：`pyproject.toml`、套件內 `__version__`、`CHANGELOG.md`。CHANGELOG 記錄淨差異，同主題更新既有條目為最終形態。

發布走 GitHub Release 觸發 PyPI（可信發布者），不本地上傳：

```bash
git tag vx.y.z
git push origin vx.y.z
gh release create vx.y.z --title "vx.y.z" --notes-from-tag
```

新套件首次發布前需在 PyPI 設定 pending publisher（owner / repo / workflow 名三者與倉庫一致）。

## 倉庫門禁

每個活躍倉庫須有 lint + test + build 門禁，預設分支 CI 為綠色且阻斷。範本倉庫已帶 `.github/workflows/`，改名後沿用即可。



========
CLI 扩展开发
========


CLI 扩展开发
--------


### CLI 扩展开发入门

# CLI 扩展開發入門

> [!TIP]  
> **何時需要閱讀本文**：當你想要為 `epsdk` 加入一個子命令（專案運維、腳手架、診斷、發布工具），並在安裝套件後即可出現在幫助訊息中。若只想使用現有的命令則可跳過，請參考[CLI 參考](../../user-guide/cli-reference.md)。

依照本文完成後，你將會得到一個可用的外部命令 `epsdk <你的命令>`。

## 使用 epsdk create 生成

SDK 腳手架會直接生成與模板倉庫相同標準的骨架（Command 子類、入口點聲明、離線測試與手動預覽腳本）：

```bash
epsdk create cli -n MyCommand
```

互動模式下，使用 `epsdk create` 選擇 `3. CLI` 等效。生成的目錄為 `MyCommand/`，命令實現在 `src/erispulse_my_command/command.py`，`pyproject.toml` 已聲明 `erispulse.cli.commands` 入口點；按下文的重命名清單替換命令名與類路徑即可。

## 從模板開始

```bash
git clone https://github.com/ErisPulse/ErisPulse-CliTemplate.git my-cli
cd my-cli
```

骨架結構：

```
my-cli/
├── pyproject.toml                          # entry-points 組 erispulse.cli.commands
├── src/erispulse_cli_template/
│   ├── __init__.py                         # __version__
│   └── command.py                          # DemoCommand(Command)
└── tests/
    ├── test_command.py                     # 離線單元測試
    └── manual/preview.py                   # 本地預覽，不依賴入口點掃描
```

## 改名清單

| 位置 | 模板值 | 改成 |
|---|---|---|
| 包目錄 / `pyproject.toml` 的 `name` | `erispulse_cli_template` / `ErisPulse-CliTemplate` | 你的套件名 |
| 命令類別 `name` | `demo` | 你的子命令名 |
| `aliases` | `["dm"]` | 你的簡寫 |
| `pyproject.toml` entry-point 鍵與值 | `demo = "erispulse_cli_template.command:DemoCommand"` | 指向你的類別 |

## 實現命令

`add_arguments` 僅註冊參數，`execute` 僅執行，兩者都是同步方法：

```python
from argparse import ArgumentParser, Namespace

from ErisPulse.CLI.base import Command


class HelloCommand(Command):
    name = "hello"
    description = "打印問候"
    aliases = ["hi"]
    category = "misc"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--name", default="ErisPulse", help="稱呼")

    def execute(self, args: Namespace) -> None:
        print(f"你好，{args.name}")
```

## 聲明入口點

```toml
[project.entry-points."erispulse.cli.commands"]
hello = "erispulse_cli_hello.command:HelloCommand"
```

入口點可以指向 `Command` 子類，也可以指向包含多個 `Command` 子類的模組——後者會將模組內的所有子類逐一註冊。

## 安裝並驗證

```bash
pip install -e .
epsdk hello --name 世界
epsdk hi --name 世界
epsdk --help
```

幫助主表會依 `category` 分類，你的指令會出現在對應的分類下。

## 本地預覽

不裝包也能看命令樣式（模板內建，屬手動腳本，不進 CI）：

```bash
PYTHONPATH=src python tests/manual/preview.py hello --name 世界
PYTHONPATH=src python tests/manual/preview.py hello --help
```



### CLI 扩展核心概念

# CLI 扩展核心概念

> [!TIP]
> **何時需要閱讀本文**：當你已成功運行模板，並希望了解命令分類、入口點發現順序、框架軟依賴探測與文案 i18n 回落機制。若尚未成功運行模板，請先閱讀[CLI 扩展开发入门](getting-started.md)。

## Command 契約

| 成員 | 必填 | 說明 |
|---|---|---|
| `name` | 是 | 子命令名，`epsdk <name>` |
| `description` | 是 | 幫助文本，同時是 `help` 屬性的返回值 |
| `aliases` | 否 | 簡寫列表，如 `["i", "add"]` |
| `category` | 否 | 主幫助分組標識，空字串歸入 `misc` |
| `min_sdk_version` | 否 | 類屬性，運行時最低 SDK 版本（腳手架地板 `2.13.0.dev0`）；`epsdk` 加載期校驗，不滿足時報錯並跳過註冊 |
| `add_arguments(parser)` | 是 | 只註冊參數，不執行副作用 |
| `execute(args)` | 是 | 同步方法，接收解析後的 `Namespace` |

`category` 取值：

| 值 | 歸類 |
|---|---|
| `project` | 項目級操作 |
| `components` | 適配器 / 模塊 / 驅動等組件管理 |
| `config` | 配置讀寫 |
| `misc` | 其它（預設） |

## 發現機制

`epsdk` 啟動時有兩條發現路徑並存：

1. 內建命令：包內掃描 `ErisPulse/CLI/commands/`
2. 外部命令：掃描 entry-points 組 `erispulse.cli.commands`

外部入口點的值可以是 `Command` 子類，也可以是模組；指向模組時，模組內所有 `Command` 子類會被逐一實例化註冊。

載入失敗不中斷 CLI：入口點導入失敗、實例化失敗分別列印警告並跳過該命令，其餘命令照常可用。

外部命令註冊前校驗 `min_sdk_version` 聲明（與模組 / 適配器同口徑）：不滿足時明確報錯並跳過該命令，未聲明則放行。

命令名在註冊表內互斥，與內建命令同名會衝突——取名前先 `epsdk --help` 查一遍。

## 框架軟依賴

CLI 扩展不硬绑定框架版本：`dependencies` 留空，運行時探測。這樣框架未安裝時包仍可導入，便於離線測試。

```python
def _framework_version() -> str:
    try:
        from ErisPulse import __version__ as fw_version
    except Exception:
        return "unknown"
    return str(fw_version)
```

用到新 API 時在文件中註明最低版本，不在運行時做版本分支兜底。

## 文案 i18n

文案集中在鍵表，缺語言回落 `en`，不散落硬編碼：

```python
_I18N = {
    "greeting": {"zh-CN": "你好，{name}", "en": "Hello, {name}"},
}


def _t(key: str, lang: str, **fmt: str) -> str:
    table = _I18N.get(key, {})
    text = table.get(lang) or table.get("en") or key
    return text.format(**fmt) if fmt else text
```

語言來源優先取用戶顯式參數，其次框架語言設定。

## 輸出與退出

`execute` 內使用 `print` 或框架 `console` 進行輸出；結構化輸出提供給 `--json` 開關，便於腳本使用。`execute` 不得拋出未捕獲的例外——失敗路徑會列印可讀的錯誤訊息並返回，不會讓 traceback 直接丟給使用者。



### CLI 扩展最佳实践

# CLI 扩展最佳實踐

> [!TIP]
> **什麼時候需要閱讀本文**：當你的命令要發布給別人使用，或要確保已發布命令的相容性。只想先讓命令運行起來，請先看[CLI 扩展开发入门](getting-started.md)。

## 相容性優先

已發布的命令名、別名、參數名與輸出結構是對外契約：

- 命令名與別名不改、不刪；要換名就加新命令，舊名保留一個過渡版本
- 參數只增不改語義；新增參數給預設值，舊呼叫零變動可用
- `--json` 輸出結構只增欄位，不改欄位名與類型
- 行為變更走新開關，不靜默改預設行為

## 測試離線

單元測試禁真實網路請求、禁讀用戶 config、禁硬編碼真實憑證。命令的參數註冊與執行是純本地行為，可離線斷言：

```python
from argparse import ArgumentParser, Namespace

from erispulse_cli_hello.command import HelloCommand


def test_metadata():
    cmd = HelloCommand()
    assert cmd.name == "hello"
    assert cmd.description


def test_add_arguments():
    parser = ArgumentParser()
    HelloCommand().add_arguments(parser)
    args = parser.parse_args(["--name", "世界"])
    assert args.name == "世界"


def test_execute(capsys):
    HelloCommand().execute(Namespace(name="世界"))
    assert "世界" in capsys.readouterr().out
```

異常路徑與正常路徑同等對待：缺參數、非法取值、框架未安裝都要有斷言。修 bug 先有紅測試。

手動預覽腳本入 `tests/manual/`，由 conftest `collect_ignore` 排除，不進 CI。

## 入口點契約

entry-point 鍵與命令 `name` 保持一致，值指向真實的類路徑。改名後先驗證入口點可解析：

```python
import importlib

module, _, attr = "erispulse_cli_hello.command:HelloCommand".partition(":")
cls = getattr(importlib.import_module(module), attr)
assert cls.name == "hello"
```

## 版本與發布

版本號三處一致：`pyproject.toml`、包內 `__version__`、`CHANGELOG.md`。CHANGELOG 記淨差異，同主題更新既有條目為最終形態。

發布走 GitHub Release 觸發 PyPI（trusted publisher），不本地上傳。新包首次發布前需在 PyPI 配置 pending publisher（owner / repo / workflow 名三者與倉庫一致）。

## 倉庫門禁

每個活躍倉庫須有 lint + test + build 門禁，預設分支 CI 綠且阻斷。模板倉已帶 `.github/workflows/`，改名後沿用即可。



### 发布与模块商店指南

# 發布與模組商店指南

> [!TIP]
> **什麼時候需要閱讀這篇**：將作品發布到 PyPI / 模組商店時。不需要則跳過，不影響其它功能的使用。


將你開發的模組或適配器發布到 ErisPulse 模組商店，讓其他使用者可以方便地發現和安裝。

## 模組商店概述

ErisPulse 模組商店是一個集中式的模組註冊表，使用者可以透過 CLI 工具瀏覽、搜尋和安裝社群貢獻的模組、適配器。

### 瀏覽與發現

```bash
# 列出遠端可用的所有套件
epsdk list-remote

# 只查看模組
epsdk list-remote -t modules

# 只查看適配器
epsdk list-remote -t adapters

# 強制刷新遠端套件列表
epsdk list-remote -r
```

你也可以造訪 [ErisPulse 官網](https://www.erisdev.com/#market) 或 [ErisPulse Workbench](https://workbench.erisdev.com/) 的「模組列表」在線瀏覽模組商店。工作台的帳號、模組管理與託管域名等全部功能見 [ErisPulse 工作台](../ecosystem/workbench.md)。

### 支援的提交類型

| 類型 | 說明 | Entry-point 組 |
|------|------|----------------|
| 模組 (Module) | 擴展機器人功能、實現業務邏輯 | `erispulse.module` |
| 適配器 (Adapter) | 連接新的訊息平台 | `erispulse.adapter` |

## 快速發布

整個過程只需要三步：配置專案 → 發布到 PyPI → 提交到模組商店。

### 1. 配置 pyproject.toml

確保專案目錄包含 `pyproject.toml`、`README.md`，並根據類型配置 entry-points：

#### 模組

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "模組功能描述"
requires-python = ">=3.11"
license = { text = "MIT" }
authors = [ { name = "yourname" } ]
dependencies = [
    "ErisPulse>=2.0.0",
]

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

#### 適配器

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "適配器功能描述"
requires-python = ">=3.11"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **注意**：套件名建議以 `ErisPulse-` 開頭，便於使用者識別。Entry-point 的鍵名（如 `"MyModule"`）將作為模組在 SDK 中的存取名稱。

### 2. 發布到 PyPI

```bash
# 建構 + 發布（需要 PyPI 帳號）
pip install build twine
python -m build
python -m twine upload dist/*
```

發布成功後驗證安裝：

```bash
pip install ErisPulse-MyModule
```

### 3. 提交到模組商店（ErisPulse Workbench）

模組收錄與認證統一由 **ErisPulse Workbench** 承載：**[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**。提交後經 `repository_dispatch` 下發到模組索引倉庫，workflow 完成即入商店（通常數分鐘）。工作台的登入、令牌、歸屬認領與託管域名見 [ErisPulse 工作台](../ecosystem/workbench.md)。

#### 方式一：網頁提交（推薦首次使用）

1. 打開工作台，用 **GitHub / Codeberg** 帳號登入（歷史時期的模組可在模組詳情頁走「認領此模組」找歸屬）
2. 左側「提交新模組」→ 按表單填寫：名稱 / 類型（module · adapter）/ PyPI 套件名 / 描述（≥10 字符）/ 作者 / 倉庫地址（github.com 或 codeberg.org）/ 分類（1 工具 · 2 娛樂 · 3 管理 · 4 通知 · 5 AI · 6 平台 · 7 分析）/ 標籤 / 最低 SDK 版本
3. 提交即生效並標記「未驗證」（僅表示尚未官方審核，使用者安裝時會收到風險提示需確認）；「認證審核」通過後轉為「已驗證」

#### 方式二：API 自主提交（CLI / CI 場景）

**① 生成存取令牌**：工作台「開放介面 → 存取令牌」頁 → 填寫名稱 →「生成令牌」。格式為 `epat_` + 40 位十六進位，**僅生成時顯示一次**；開啟兩步驗證的帳戶可勾選「免動態碼」，之後敏感介面不再要求 `totp_code`。

**② 調用約定**：

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

請求體必須為 **UTF-8 編碼的 JSON**。Windows 終端預設 GBK，中文會被寫成非 UTF-8 字節，服務端直接拒絕（報錯 `415 ENCODING_INVALID` 並指出問題欄位）——先執行 `chcp 65001`，或把請求體存成 UTF-8 檔案後用 `curl --data-binary @body.json` 提交。

**③ 提交模組**：

```bash
curl -X POST https://workbench.erisdev.com/api/modules/submit \
  -H "Authorization: Bearer epat_…" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModule",
    "type": "module",
    "package": "ErisPulse-MyModule",
    "description": "模組描述，至少 10 字符",
    "author": "Your Name",
    "repository": "https://github.com/you/MyModule",
    "category": 1,
    "tags": ["工具"],
    "i18n": ["zh", "en"],
    "min_sdk_version": ">=2.7.0"
  }'
```

**④ 查詢與管理**：`GET /api/modules/ops?name=MyModule&type=module` 查提交/審核進度；`POST /api/modules/manage` 編輯 / 轉正 / 刪除；`POST /api/modules/batch` 批量操作。完整端點表見工作台內置「使用文件」（令牌 / 歸屬認領 / 模組管理 / FAQ）。

### 4. 管理已發布的模組

登入工作台「模組列表」→ 自己的模組詳情頁，可編輯描述、倉庫、標籤等（版本號自動從 PyPI 同步）、刪除模組、發起歸屬認領；API 側走 `manage` / `batch` 端點。

> 剛提交的模組可能需要幾分鐘才會出現在列表中。

## 更新已發布模組

1. 更新 `pyproject.toml` 中的 `version`
2. 重新建構並上傳：`python -m build && python -m twine upload dist/*`
3. 模組商店會自動同步 PyPI 上的最新版本

使用者透過 `epsdk upgrade MyModule` 即可升級。

## 發布前檢查清單

在推送到 PyPI 之前，請逐項確認以下內容：

### 程式碼品質

- [ ] 所有公開 API 有類型註解（函數簽名和回傳值）
- [ ] 所有公開方法有文件字串（`"""..."""` 格式，包含 `:param` / `:return` / `:raises`）
- [ ] 通過 `ruff check`（無警告）
- [ ] 測試覆蓋率 ≥ 80%
- [ ] 通過 `pytest` 全部用例

### 兼容性

- [ ] `pyproject.toml` 聲明了最低 SDK 版本：`dependencies = ["ErisPulse>=x.y.z"]`
- [ ] 模組在 `get_meta()` 的 `ModuleMeta(min_sdk_version="x.y.z")` 聲明了運行時最低 SDK 版本（適配器用類屬性 `min_sdk_version`；驅動用包模組級屬性；CLI 擴展用 `Command` 子類類屬性）——使用者環境 SDK 過低時框架在載入期明確報錯並跳過，而非報出難以定位的運行時異常
- [ ] 測試了 Python 3.11 / 3.12 / 3.13 / 3.14 / 3.15
- [ ] 測試了目標作業系統（Windows / Linux / macOS，如適用）
- [ ] 無循環導入依賴

### 配置

- [ ] 如果使用宣告式配置（`ConfigClass` + `BaseConfig` / `BotAccountConfig`），配置欄位有 `description`（推薦 i18n 格式）和 `ui` 元資料
- [ ] 如果註冊了 i18n 翻譯鍵，已覆蓋所有 5 種語言（zh-CN / zh-TW / en / ja / ru）
- [ ] 敏感欄位標記了 `secret=True`

### 文件

- [ ] `README.md` 有安裝說明和基本使用範例
- [ ] `README.md` 說明了配置方式（配置檔案範例 + 環境變數）
- [ ] `CHANGELOG.md` 記錄了所有變更
- [ ] 適配器更新了平台特性文件（支援的 Send 類型、事件類型等）

### 發布

- [ ] `pyproject.toml` 版本號已更新
- [ ] 建構通過：`python -m build`
- [ ] 已推送到 PyPI：`python -m twine upload dist/*`
- [ ] 安裝驗證通過：`pip install ErisPulse-xxx && epsdk run`

## 開發模式測試

在正式發布前，可以使用可編輯模式在本機測試：

```bash
epsdk install -e /path/to/MyModule
# 或
pip install -e /path/to/MyModule
```

## 常見問題

### 套件名必須以 `ErisPulse-` 開頭嗎？

不強制，但強烈推薦。這有助於使用者在 PyPI 上識別 ErisPulse 生態的套件。

### 一個套件可以註冊多個模組嗎？

可以。在 `entry-points` 中配置多個鍵值對即可：

```toml
[project.entry-points."erispulse.module"]
"ModuleA" = "MyPackage:ModuleA"
"ModuleB" = "MyPackage:ModuleB"
```

### 審核需要多長時間？

通常在 1-3 個工作日內完成。你可以在模組商店「我的模組」中查看驗證狀態。

## 透過 Docker 鏡像分發應用

如果你的應用不適合發布到 PyPI（如包含私有依賴、需要預先配置環境），可以透過 **GitHub Container Registry (GHCR)** 發布 Docker 鏡像，讓其他使用者 `docker pull` 一鍵啟動。

### 適用場景

- 你有一個**完整的機器人應用**（模組 + 配置 + 入口腳本），想一鍵分發
- 模組/適配器依賴**私有套件**或有特殊安裝流程，不適合 PyPI
- 想提供**開箱即用**的部署方案，降低使用者使用門檻

### 1. 建立 Dockerfile

基於 ErisPulse 官方鏡像建構，只需新增你的模組即可：

```dockerfile
FROM erispulse/erispulse:latest

LABEL org.opencontainers.image.title="ErisPulse-MyModule" \
      org.opencontainers.image.description="模組描述" \
      org.opencontainers.image.url="https://github.com/yourname/ErisPulse-MyModule" \
      org.opencontainers.image.source="https://github.com/yourname/ErisPulse-MyModule"

COPY pyproject.toml README.md ./
COPY MyModule/ ./MyModule/

RUN uv pip install --system -e .
```

如果模組需要額外的系統依賴（如 SSH 客戶端等），在 `RUN uv pip install` 之後新增：

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*
```

> `erispulse/erispulse:latest` 已包含 ErisPulse、ErisPulse-Dashboard、Python 運行時和 uv，無需重複安裝。

### 2. 建立 GitHub Actions 工作流程

在 `.github/workflows/docker-publish.yml` 中建立：

```yaml
name: 發布 Docker 鏡像

on:
  workflow_dispatch:
  push:
    branches:
      - main
    tags:
      - "v*"

permissions:
  contents: read
  packages: write

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository_owner }}/my-bot

jobs:
  docker-publish:
    runs-on: ubuntu-latest

    steps:
      - name: 檢出程式碼
        uses: actions/checkout@v4

      - name: 設定 QEMU (多架構支援)
        uses: docker/setup-qemu-action@v3

      - name: 設定 Docker Buildx
        uses: docker/setup-buildx-action@v3

      - name: 登入 GitHub Container Registry
        uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: 提取 Docker 元資料
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=semver,pattern={{version}}
            type=semver,pattern={{major}}.{{minor}}
            type=raw,value=latest

      - name: 建構並推送 Docker 鏡像
        uses: docker/build-push-action@v6
        with:
          context: .
          file: ./Dockerfile
          platforms: linux/amd64,linux/arm64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

> `GITHUB_TOKEN` 由 GitHub Actions 自動提供，無需手動建立密鑰。

### 3. 觸發建構

推送程式碼或打 Tag 即可自動建構：

```bash
# 推送到 main 分支觸發
git push origin main

# 或打 Tag 觸發
git tag v1.0.0
git push origin v1.0.0
```

也可在 GitHub 倉庫的 **Actions** 頁面手動觸發。

### 4. 設定鏡像為公開

GHCR 鏡像預設為 **private**，需要在 GitHub 設定為 Public 後其他使用者才能免登入拉取：

1. 進入倉庫 → **Packages** → 點擊對應 Package
2. **Package settings** → **Danger Zone** → **Change visibility** → **Public**

### 5. 使用者使用

建構完成後，使用者可用 `docker run` 一行啟動：

```bash
docker run -d \
  --name my-bot \
  -p 8000:8000 \
  -v $(pwd)/config:/app/config \
  -e TZ=Asia/Shanghai \
  -e ERISPULSE_DASHBOARD_TOKEN=your-token \
  --restart unless-stopped \
  ghcr.io/<your-username>/my-bot:latest
```

或使用 `docker-compose.yml`：

```yaml
services:
  my-bot:
    image: ghcr.io/<your-username>/my-bot:latest
    container_name: my-bot
    ports:
      - "8000:8000"
    volumes:
      - ./config:/app/config
    environment:
      - TZ=Asia/Shanghai
      - ERISPULSE_DASHBOARD_TOKEN=${ERISPULSE_DASHBOARD_TOKEN:-}
    restart: unless-stopped
```

### 同時發布到 Docker Hub

擴展工作流程，在登入步驟前新增 Docker Hub 登入，並在 `images` 中增加 Docker Hub 地址：

```yaml
      - name: 登入 Docker Hub
        uses: docker/login-action@v3
        with:
          registry: docker.io
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: 提取 Docker 元資料
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: |
            docker.io/<your-dockerhub-username>/my-bot
            ghcr.io/${{ github.repository_owner }}/my-bot
```

> 需要在倉庫 **Settings → Secrets** 中新增 `DOCKERHUB_USERNAME` 和 `DOCKERHUB_TOKEN`。

### Docker 鏡像 vs PyPI 發布

| 特性 | Docker 鏡像 (GHCR) | PyPI 發布 |
|------|---------------------|-----------|
| 分發方式 | `docker pull` 一鍵運行 | `pip install` + 手動配置 |
| 適用範圍 | 完整應用/解決方案 | 單個模組/適配器 |
| 私有依賴 | 天然支援 | 需要私有 PyPI 源 |
| 模組商店 | 不適用 | 可提交到模組商店 |
| 多架構 | 支援 amd64/arm64 | 與架構無關 |

兩種方式不衝突——你可以同時透過 PyPI 發布模組到模組商店，又透過 GHCR 提供開箱即用的 Docker 鏡像。



======
API 参考
======


### 核心模块 API

# 核心模組 API

> [!TIP]
> **什麼時候需要讀這篇**：當你需要用儲存、設定、日誌、模組管理、路由、HTTP 客戶端等核心能力，記不清具體方法簽名時快速查閱本文。不需要則跳過。

本文件提供 ErisPulse 核心模組的 API 快速參考，包含方法簽名和簡要說明。詳細用法和範例請點擊各模組的「完整文件」連結。

## Storage 模組

基於可配置後端（SQLite/MySQL/PostgreSQL）的鍵值儲存系統，支援通用 SQL 串接查詢，後端透過設定檔輕鬆切換，詳見 [儲存後端](../advanced/storage-backends.md)。

### 基本操作

```python
from ErisPulse import sdk

await sdk.storage.aset("key", "value")
value = await sdk.storage.aget("key", default_value)
keys = sdk.storage.keys()
sdk.storage.delete("key")
```

### 批次操作

```python
await sdk.storage.aset_multi({"key1": "val1", "key2": "val2"})
values = sdk.storage.get_multi(["key1", "key2"])
sdk.storage.delete_multi(["key1", "key2"])
```

### 事務操作

```python
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
```

### 屬性存取

```python
sdk.storage.my_key          # 等價於 await sdk.storage.aget("my_key")
sdk.storage.my_key = "val"  # 等價於 await sdk.storage.aset("my_key", "val")
```

### SQL 串接查詢

Storage 模組提供串接呼叫風格的通用 SQL 查詢建構器，支援自訂表的 CRUD 操作。

```python
sdk.storage.CreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
})

sdk.storage.Table("users").Insert({"name": "Alice"}).Execute()
rows = sdk.storage.Table("users").Select("name").Where("id > ?", 0).Execute()
```

> 完整的串接查詢 API（Select/Insert/Update/Delete/Where/OrderBy/Limit、AlterTable、事務等）請參考 [SQL 查詢建構器](../advanced/sql-builder.md)。

### 儲存後端抽象

`StorageManager` 繼承自 `BaseStorage` 抽象基類，支援擴展其他儲存介質（Redis、MySQL 等）。

```python
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder
```

### 異步介面

Storage 和 Config 模組均提供異步方法（前綴 `a`）：**異步為原生主介面，同步方法為相容層**（內部橋接到背景事件迴圈執行）。現有同步程式碼無需修改；新程式碼在異步處理器中請優先使用異步方法。

```python
# 異步儲存
value = await sdk.storage.aget("key")
await sdk.storage.aset("key", "value")
await sdk.storage.adelete("key")
keys = await sdk.storage.aget_all_keys()
await sdk.storage.aclear()

# 異步批次操作
values = await sdk.storage.aget_multi(["k1", "k2"])
await sdk.storage.aset_multi({"k1": "v1", "k2": "v2"})
await sdk.storage.adelete_multi(["k1", "k2"])

# 異步設定
value = await sdk.config.agetConfig("MyModule.key")
await sdk.config.asetConfig("MyModule.key", "value")
await sdk.config.aforce_save()
await sdk.config.areload()
```

## Config 模組

TOML 格式的設定檔管理，支援點號分隔的鍵路徑。

### API 概覽

| 方法 | 說明 |
|------|------|
| `getConfig(key, default)` | 讀取設定，支援點號路徑如 `"MyModule.subkey"` |
| `getAllConfig()` | 全量設定快照（深拷貝，含未落盤的待寫值檢視） |
| `setConfig(key, value, immediate=False)` | 寫入設定。`immediate=True` 時立即儲存到檔案 |
| `delConfig(key, immediate=False)` | 刪除設定鍵（有別於置空），從檔案中移除；觸發 `config.set` 事件（`new_value=None`） |
| `force_save()` | 強制將記憶體中的設定寫入檔案 |
| `reload()` | 從檔案重新載入設定 |
| `agetConfig(key, default)` | 非同步讀取設定 |
| `agetAllConfig()` | 非同步取得全量設定快照 |
| `asetConfig(key, value, immediate)` | 非同步寫入設定 |
| `adelConfig(key, immediate)` | 非同步刪除設定鍵（行為同 `delConfig`） |
| `aforce_save()` | 非同步強制儲存 |
| `areload()` | 非同步重新載入 |

### 範例

```python
config = sdk.config.getConfig("MyModule", {})
value = sdk.config.getConfig("MyModule.timeout", 30)

snapshot = sdk.config.getAllConfig()          # 全量快照（深拷貝）
sdk.config.delConfig("MyModule.deprecated")  # 刪除鍵（延遲寫入）

sdk.config.setConfig("MyModule", {"key": "value"})
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)

# 非同步介面（非同步處理器中優先使用）
snapshot = await sdk.config.agetAllConfig()
await sdk.config.adelConfig("MyModule.deprecated")  # 非同步刪除鍵
```

> `setConfig` 預設採用延遲寫入（每 5 秒批次儲存），設定 `immediate=True` 可立即持久化到設定檔。設定變更會觸發 `config.set` 生命週期事件。
> `delete` 同樣支援延遲寫入與 `config.set` 事件（`new_value=None`），現有 `on_config_update` 監聽方零修改即可感知刪除。

## Logger 模組

模組化日誌系統，基於 Rich 輸出，支援子日誌器和模組層級控制。

### 基本用法

```python
sdk.logger.debug("偵錯資訊")
sdk.logger.info("執行資訊")
sdk.logger.warning("警告資訊")
sdk.logger.error("錯誤資訊")
sdk.logger.critical("致命錯誤")
```

### 子日誌器

```python
child_logger = sdk.logger.get_child("MyModule")
child_logger.info("子模組日誌")

child_logger.get_child("utils")  # 支援巢狀
```

### 日誌層級控制

```python
sdk.logger.set_level("DEBUG")                          # 全域層級
sdk.logger.set_module_level("MyModule", "DEBUG")       # 模組層級

# 支援的層級（由低到高）：
# TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL
# TRACE 為最低層級，輸出框架內部詳細偵錯資訊（事件分發、路由註冊等）
sdk.logger.set_level("TRACE")                          # 開啟全部日誌
```

### 日誌訂閱（推播模式）

供 Dashboard 等模組即時接收結構化日誌，支援等級篩選和歷史補發。

> **顯式訂閱低層級日誌**：訂閱器的 `min_level` 可低於全域日誌層級。此時低層級日誌**僅推播給符合條件的訂閱器**，不會輸出到主控台，也不會寫入記憶體，從而避免污染主日誌流。
>
> ```python
> # 全域為 INFO，仍可單獨訂閱 DEBUG 日誌
> @sdk.logger.handler("debug-tracer", min_level="DEBUG")
> def on_debug(log_data: dict): ...
> ```

```python
# 裝飾器方式
@sdk.logger.handler("my-handler", min_level="INFO")
def on_log(log_data: dict):
    # log_data = {
    #     "timestamp": "2026-06-29T22:00:00.123456",
    #     "level": "WARNING", "level_num": 30,
    #     "module": "ErisPulse.Core.adapter",
    #     "message": "嚴格模式：...",
    # }
    pass

# 直接呼叫方式
sdk.logger.handler("my-handler", min_level="INFO")(on_log)
sdk.logger.remove_handler("my-handler")
```

| 方法 | 說明 |
|------|------|
| `handler(id, *, min_level)(func)` | 裝飾器/直接呼叫兩用。`id` 為空時取函式名稱。`min_level` 可低於全域層級（低層級日誌僅推播給訂閱器，不進主控台/記憶體）。註冊時自動補發歷史日誌 |
| `remove_handler(id)` | 移除訂閱器 |

### 輸出控制

```python
sdk.logger.set_output_file("app.log")
sdk.logger.save_logs("log.txt")
sdk.logger.get_logs("MyModule")
sdk.logger.set_memory_limit(1000)
```

## Adapter 模組

適配器管理器，管理多平台適配器的註冊、啟動和關閉。

### API 概覽

| 方法 | 說明 |
|------|------|
| `get(platform)` | 取得適配器實例 |
| `exists(platform)` | 檢查適配器是否已註冊 |
| `enable(platform)` / `disable(platform)` | 啟用/停用適配器 |
| `is_enabled(platform)` | 檢查是否啟用 |
| `startup(platforms)` / `shutdown(platforms)` | 啟動/關閉適配器 |
| `is_running(platform)` | 檢查適配器是否正在執行 |
| `list_running()` | 列出所有正在執行的適配器 |
| `platforms` | 取得所有平台名稱清單 |
| `get_info(platform)` | 適配器註冊資訊（json-safe：meta + 類別名稱） |
| `get_meta(platform, resolve_i18n=True)` | 適配器介紹元資訊（對齊 `module.get_meta`，支援 i18n 解析） |

### 適配器事件

```python
@sdk.adapter.on("message")
async def handle_message(event):
    pass

@sdk.adapter.on("message", platform="yunhu")
async def handle_yunhu_message(event):
    pass
```

### Bot 狀態查詢

```python
sdk.adapter.get_bot_info("telegram", "123456")
sdk.adapter.list_bots("telegram")
sdk.adapter.is_bot_online("telegram", "123456")
sdk.adapter.get_status_summary()
```

> 完整的適配器管理 API 請參考 [適配器系統 API](adapter-system.md)。

## Module 模組

模組管理器，管理外掛的註冊、載入和卸載。

### API 概覽

| 方法 | 說明 |
|------|------|
| `get(name)` | 取得模組實例或惰性載入代理（已註冊但未載入時回傳代理） |
| `exists(name)` | 檢查是否已註冊 |
| `is_loaded(name)` | 檢查是否已載入 |
| `is_enabled(name)` | 檢查是否啟用 |
| `enable(name)` / `disable(name)` | 啟用/停用模組 |
| `load(name)` / `unload(name)` | 載入/卸載模組 |
| `call(module, method, *args, timeout=None, **kwargs)` | 跨模組呼叫目標模組的服務方法（協定化 RPC） |
| `list_registered()` | 列出已註冊模組 |
| `list_loaded()` | 列出已載入模組 |
| `get_info(name)` | 取得模組資訊 |
| `get_status_summary()` | 取得模組狀態摘要 |

### 屬性存取

```python
module = sdk.module.get("ModuleName")
module = sdk.module.ModuleName
module = sdk.ModuleName  # 等價捷徑
```

### 模組間呼叫（RPC）

```python
# 協定化呼叫：型別化錯誤 / 惰性模組自動喚醒 / owner 歸因 / 逾時語義
result = await sdk.module.call("Chat", "get_history", session_id, n=20)
```

與服務方裸屬性存取 `sdk.module.Chat.get_history(...)` 的差異：

| | `module.call()` | 裸屬性存取 |
|---|---|---|
| 目標未註冊/未啟用 | 拋 `ModuleNotAvailableError` | 拋 `AttributeError` |
| 惰性載入模組 | 自動喚醒 | 非同步初始化模組拋 RuntimeError |
| `current_owner` | 歸因到目標模組 | 保持呼叫方 |
| 逾時 | 預設 30s，可覆寫 | 無 |
| scope 審計 | `actions.<呼叫方>.call` | 無 |

### 服務契約（meta.services）

服務方在 `get_meta()` 的 `services` 欄位宣告對外白名單（與 `commands` 對稱），宣告後呼叫面收緊：

```python
class ChatModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(services=["get_history", "translate"])

    async def get_history(self, session_id, n=20): ...
```

- **預設 = 開發者無感**：未宣告 `services` 時任意**公開**方法可被呼叫（向後相容），底線私有方法一律禁止；限制的主控制權在使用者端 scope 設定
- 宣告後：僅白名單內方法可呼叫，越界拋 `ServiceNotProvidedError`
- 呼叫方限制：`scope.set_action("CallerModule", "call", deny="Chat.get_history")`

**服務介紹（description）**：`services` 支援 dict 形態為每個服務宣告介紹
（支援純字串或 i18n 字典），供服務目錄 / AI 呼叫點描述使用：

```python
return ModuleMeta(
    services=[
        "get_history",                              # 簡單形態：介紹自動取方法 docstring 首行
        {"name": "translate", "description": "把文字翻譯成指定語言"},
        {"name": "summarize", "description": {"i18n": "Chat.meta.svc.summarize", "default": "摘要對話"}},
    ],
)
```

介紹解析優先順序：**顯式 description（i18n 解析為目前語言）> 方法 docstring 首行 > 空字串**。

### 服務目錄（services）

```python
sdk.module.services()
# {'Chat': [{'name': 'get_history', 'signature': '(session_id, n=20)',
#            'description': '取得會話歷史'}]}

sdk.module.services("Chat")  # 僅查詢指定模組
```

僅列出**顯式宣告** `meta.services` 的模組；每個服務附方法簽名字串
與介紹文字，為 MCP 化（呼叫點暴露給 AI）提供資料基礎。

> 定向事件投遞屬於生命週期層：`lifecycle.emit(event, data, to="ModuleName")`，
> 詳見 [模組間通訊](../advanced/module-communication.md)。

## Lifecycle 模組

事件驅動的生命週期管理器，提供事件提交和監聽功能。

### API 概覽

| 方法 | 說明 |
|------|------|
| `on(event, priority=0)` | 裝飾器註冊事件處理器，支援點號匹配和萬用字元 `*` |
| `register(event, handler, priority=0)` | 函式式註冊處理器 |
| `unregister(event, handler=None)` | 移除處理器 |
| `emit(event, data, to=None)` | 非同步觸發事件；`to` 指定 owner 時定向投遞 |
| `emit_sync(event, data, to=None)` | 同步觸發事件（非同步處理器以 create_task 排程） |
| `submit_event(event_type, msg, data, source, to=None)` | 提交標準格式事件（相容舊版） |
| `start_timer(id)` / `stop_timer(id)` | 效能計時器 |

### 範例

```python
@sdk.lifecycle.on("module.init")
async def handle_module_init(event_data):
    print(f"模組初始化: {event_data}")

@sdk.lifecycle.on("module")
async def handle_any_module_event(event_data):
    print(f"模組事件: {event_data}")

await sdk.lifecycle.emit("custom.event", {"key": "value"})

# 定向投遞：僅分發給 Chat 模組註冊的鉤子
await sdk.lifecycle.emit("message_received", {"text": "hi"}, to="Chat")
```

> 完整的標準事件列表和詳細用法請參考 [生命週期管理](../advanced/lifecycle.md)。

## Router 模組

HTTP/WebSocket 路由管理器，基於 FastAPI + Uvicorn，支援裝飾器路由、中介層、分組、限流、CORS。

> 完整的路由 API 文件（裝飾器路由、WebSocket、中介層、速率限制、CORS、安全標頭等）請參考 [路由管理器](../advanced/router.md)。

### 快速參考

```python
# HTTP 路由
@sdk.router.get("MyModule", "/api")
async def handler(request: HttpRequest):
    return {"status": "ok"}

# WebSocket 路由
@sdk.router.ws("MyModule", "/ws")
async def ws_handler(ws: WebSocketConnection):
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")

# 路由分組
group = sdk.router.group("MyModule", prefix="/v1")
@group.get("/users")
async def list_users(request: HttpRequest):
    return {"users": []}
```

## HTTP Client 模塊

統一的網路客戶端，聚合 HTTP 請求、WebSocket 連接、連接池管理、自動重試、請求統計和生命週期事件整合。

> 完整的網路客戶端文件（請求方法、回應物件、WebSocket 客戶端、例外體系等）請參考 [網路客戶端](../advanced/client.md)。

### 快速參考

```python
from ErisPulse.Core import client

# HTTP 請求
resp = await client.get("https://api.example.com/users")
data = await resp.json()

# WebSocket
ws = await client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

## SDK 偵錯

### dump_state()

匯出框架目前執行狀態的快照，用於偵錯和診斷。

```python
import json
state = sdk.dump_state()
print(json.dumps(state, indent=2, ensure_ascii=False, default=str))
```

回傳結構包含以下子系統的狀態：

| 欄位 | 說明 |
|------|------|
| `sdk` | SDK 初始化狀態、Python 版本、執行平台、時間戳記 |
| `adapters` | 已註冊/已啟動的適配器清單、各平台 Bot 上線狀態 |
| `modules` | 已註冊/已啟用/已停用/惰性載入的模組清單 |
| `events` | 各類事件處理器數量（message/notice/request/meta/commands） |
| `router` | 伺服器執行狀態、HTTP/WebSocket 路由數量 |

> [!NOTE]
> 新增於 ErisPulse **2.5.2+**

## Interaction 互動會話

管理 wait_reply 掛起等待與會話互斥租約（`sdk.interaction`）。

### 常用方法

```python
# 會話定時提醒：5 分鐘無回覆則提醒，使用者回覆自動取消
reminder = event.remind(300, "還在嗎？")
reminder.cancel()  # 手動取消

# 逾時升級：時間到必達（不被回覆取消）
event.escalate(1800, lambda e: notify_master("30 分鐘未處理"))

# 多路等待：先到先得
which, reply = await event.select(
    event.expect(pattern="同意*", user="A"),
    event.expect(pattern="拒絕*", user="B"),
    timeout=60,
)

# 會話層級等待：同群組任何人的回覆均可命中
reply = await event.wait_reply(session=True, prompt="誰能幫忙答一下？")

# 查詢會話目前歸屬（誰正在與該使用者互動）
owner = sdk.interaction.get_owner_of(event)

# 宣告會話互斥租約（被佔用回傳 None）
lease = sdk.interaction.acquire(event)
if lease:
    try:
        ...  # 獨佔互動
    finally:
        lease.release()

# 上下文管理器形式（被佔用拋 SessionOccupiedError）
with sdk.interaction.hold(event) as lease:
    ...

# 掛起會話統計
sdk.interaction.counts()  # {'waits': 2, 'leases': 1, 'timers': 3, 'owners': {'Chat': 3}}
```

模組卸載 / 適配器關閉時其掛起的等待與計時器自動取消（等待方立即回傳 `None`），
回覆命中時自動複查 scope 權限（使用者被封鎖 / 模組被解除綁定則終止等待）。

> [!NOTE]
> 本節能力新增於 ErisPulse **2.8.0+**

## Transcript 會話收件匣

每個會話近期訊息流的自動記錄與查詢（`sdk.transcript`），作為 AI 對話、
防重複發言等上下文記憶類模組的共用基礎。

### 常用方法

```python
# 便捷查詢（推薦）：目前會話最近 20 條（含使用者與機器人，時間遞增）
messages = await event.history(20)
for m in messages:
    print(m["role"], ":", m["text"])

# 管理器 API
sdk.transcript.append(event, "user", "文字")
sdk.transcript.get(event, n=20)
sdk.transcript.clear(event)
```

設定（`ErisPulse.transcript`）：`enabled`（預設開啟）、`max_per_session`（每會話上限，預設 50）、
`ttl_hours`（全域過期時間，預設 168 小時）。資料存於獨立 SQLite 資料表，超限/過期時惰性清理。

> [!NOTE]
> 本節能力新增於 ErisPulse **2.8.0+**

## 相關文件

**繼續查看 API**：
- [事件系統 API](event-system.md) - Event 模組 API
- [適配器系統 API](adapter-system.md) - Adapter 管理 API

**深入某個子系統的完整文件**：
- [SQL 查詢建構器](../advanced/sql-builder.md) - SQL 鏈式查詢完整文件
- [路由管理器](../advanced/router.md) - 路由管理器完整文件
- [網路客戶端](../advanced/client.md) - 網路客戶端完整文件
- [生命週期管理](../advanced/lifecycle.md) - 生命週期完整文件



### 事件系统 API

# 事件系統 API

> [!TIP]
> **什麼時候需要閱讀這篇**：當你需要註冊命令、監聽訊息/通知/請求事件，或使用 `event.reply()` / `wait_reply()` / `confirm()` 等事件互動方法時查閱本文。不需要則跳過。

本文檔詳細介紹了 ErisPulse 事件系統的 API。

事件系統將平台事件按類型分發到五類處理器：

```mermaid
flowchart LR
    A["平台事件<br/>（OneBot12 標準）"] --> B{"事件類型"}
    B --> C["command<br/>命令處理器"]
    B --> D["message<br/>訊息處理器"]
    B --> E["notice<br/>通知處理器"]
    B --> F["request<br/>請求處理器"]
    B --> G["meta<br/>元事件處理器"]
    C & D & E & F & G --> H["Event 包裝類<br/>reply / get_text / done 等"]
```

## Command 命令模組

### 註冊命令

```python
from ErisPulse.Core.Event import command

# 基本命令
@command("hello", help="發送問候")
async def hello_handler(event):
    await event.reply("你好！")

# 帶別名的命令
@command(["help", "h"], aliases=["幫助"], help="顯示幫助")
async def help_handler(event):
    pass

# 帶權限的命令
def is_admin(event):
    return event.get("user_id") in admin_ids

@command("admin", permission=is_admin, help="管理員命令")
async def admin_handler(event):
    pass

# 隱藏命令
@command("secret", hidden=True, help="秘密命令")
async def secret_handler(event):
    pass

# 命令組
@command("admin.reload", group="admin", help="重新載入模組")
async def reload_handler(event):
    pass

# 子命令（以空格分隔的多 token 命令名）
# 匹配採用最長前綴：/admin add x 會優先命中 admin add（args 為 ["x"]）；
# 子命令未聲明 permission 時會繼承父鏈上最近聲明權限的祖先命令
@command("admin add", help="新增管理員")
async def admin_add_handler(event):
    pass
```

**命名衝突規則**：命令名優先於別名。註冊與既有命令重名的別名時，該別名無效並輸出警告；註冊與既有別名重名的命令時，命令名優先生效、死別名自動移除——這兩類衝突均有 WARNING 日誌，不會靜默劫持。

### 命令資訊

所有命令查詢 API 均支援可選的**會話上下文**：傳 `event=`（Event 或 dict）或顯式 `platform=` / `bot_id=` / `session_id=`（與 event 重疊時，顯式參數優先），即按作用域模組維度過濾當前會話不可用模組的命令（詳見 advanced/scope.md）；全部為可選關鍵字參數，不傳時保持原有全量行為。

```python
# 獲取命令幫助
help_text = command.help()

# 會話感知幫助：僅列出當前會話可用的命令
help_text = command.help(event=event)

# 獲取特定命令（返回合併覆蓋後的生效參數；會話不可用時返回 None）
cmd_info = command.get_command("admin")
cmd_info = command.get_command("admin", event=event)

# 獲取所有命令（會話感知時過濾不可用模組的命令）
all_commands = command.get_commands()
all_commands = command.get_commands(event=event)

# 獲取命令組中的所有命令（支援會話感知過濾）
admin_commands = command.get_group_commands("admin")
admin_commands = command.get_group_commands("admin", event=event)

# 獲取所有可見命令
visible_commands = command.get_visible_commands()

# 會話感知的可見命令（event 或顯式關鍵字任一即可）
visible_commands = command.get_visible_commands(event=event)
visible_commands = command.get_visible_commands(
    platform=event.get("platform"),
    bot_id=event.get_self_bot_id(),
    session_id=event.get_session_id(),
)
```

### 等待回覆

```python
# 等待使用者回覆
@command("ask", help="詢問使用者資訊")
async def ask_command(event):
    reply = await command.wait_reply(
        event,
        prompt="請輸入你的名字:",  # 已在上面發送
        timeout=30.0
    )
    
    if reply:
        name = reply.get_text()
        await event.reply(f"你好，{name}！")

# 帶驗證的等待回覆
def validate_age(event_data):
    try:
        age = int(event_data.get_text())
        return 0 <= age <= 150
    except ValueError:
        return False

@command("age", help="詢問使用者年齡")
async def age_command(event):
    await event.reply("請輸入你的年齡:")
    
    reply = await command.wait_reply(
        event,
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"你的年齡是 {age} 歲")

# 帶回調的等待回覆
async def handle_confirmation(reply_event):
    text = reply_event.get_text().lower()
    if text in ["是", "yes", "y"]:
        await event.reply("操作已確認！")
    else:
        await event.reply("操作已取消。")

@command("confirm", help="確認操作")
async def confirm_command(event):
    await command.wait_reply(
        event,
        prompt="請輸入'是'或'否':",
        callback=handle_confirmation
    )
```

## Message 訊息模組

### 訊息事件

```python
from ErisPulse.Core.Event import message

# 監聽所有訊息
@message.on_message()
async def message_handler(event):
    sdk.logger.info(f"收到訊息: {event.get_text()}")

# 監聽私聊訊息
@message.on_private_message()
async def private_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"私聊來自: {user_id}")

# 監聽群聊訊息
@message.on_group_message()
async def group_handler(event):
    group_id = event.get_group_id()
    sdk.logger.info(f"群聊來自: {group_id}")

# 監聽@訊息
@message.on_at_message()
async def at_handler(event):
    mentions = event.get_mentions()
    sdk.logger.info(f"被@的使用者: {mentions}")
```

### 條件監聽

```python
# 使用優先級控制執行順序
@message.on_message(priority=10)  # 數值越大優先級越高
async def high_priority_handler(event):
    pass

# 在處理器內部實現條件過濾
@message.on_message()
async def filtered_handler(event):
    if "關鍵詞" not in event.get_text():
        return
    # 處理包含關鍵詞的訊息
    pass
```

## Notice 通知模組

### 通知事件

```python
from ErisPulse.Core.Event import notice

# 好友新增
@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    await event.reply("歡迎新增我為好友！")

# 好友刪除
@notice.on_friend_remove()
async def friend_remove_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"好友刪除: {user_id}")

# 群成員增加
@notice.on_group_increase()
async def member_increase_handler(event):
    user_id = event.get_user_id()
    await event.reply(f"歡迎新成員！")

# 群成員減少
@notice.on_group_decrease()
async def member_decrease_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"群成員離開: {user_id}")
```

## Request 請求模組

### 請求事件

```python
from ErisPulse.Core.Event import request

# 好友請求
@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    sdk.logger.info(f"好友請求: {user_id}, 備註: {comment}")

# 群邀請請求
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"群邀請: {group_id}, 來自: {user_id}")
```

## Meta 元事件模組

### 元事件

```python
from ErisPulse.Core.Event import meta

# 連接事件
@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"平台 {platform} 連接成功")

# 斷開連接事件
@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"平台 {platform} 斷開連接")

# 心跳事件
@meta.on_heartbeat()
async def heartbeat_handler(event):
    sdk.logger.debug("收到心跳")
```

### Bot 狀態查詢

當適配器發送 meta 事件後，框架會自動追蹤 Bot 狀態。查詢 API 和生命週期事件監聽請參考 [適配器系統 API - Bot 狀態管理](adapter-system.md#bot-狀態管理)。

## Event 包裝類

Event 模組的事件處理器接收一個 Event 包裝類實例，它繼承自 dict 並提供了便捷方法。完整方法清單、參數簽名與行為以 [Event 包裝類詳解](../developer-guide/modules/event-wrapper.md) 為準，本節僅作速覽。

### 能力速覽

- **事件基礎資訊**：`get_id()` / `get_time()` / `get_type()` / `get_detail_type()` / `get_platform()`
- **機器人資訊**：`get_self_platform()` / `get_self_user_id()` / `get_self_bot_id()` / `get_self_account_id()` / `get_self_info()`
- **會話標識**：`get_target_id()`（統一目標 ID，按 `group_id` → `channel_id` → `guild_id` → `thread_id` → `user_id` 取首個非空值）；`get_session_id()`（格式 `{platform}:{detail_type}:{target_id}`，如 `"telegram:private:12345"`）
- **訊息內容與發送者**：`get_message()` / `get_alt_message()` / `get_text()` / `get_user_id()` / `get_sender()` / `get_group_id()` 等
- **訊息類型判斷**：`is_message()` / `is_private_message()` / `is_group_message()` / `is_at_message()` / `has_mention()` / `get_mentions()`
- **回覆**：`reply(content, method=..., at_sender=..., quote=..., at_users=..., reply_to=..., at_all=..., via=...)` / `reply_ob12()`；平台能力查詢 `supports()` / `available_methods()`；自由發送鏈 `send_chain()` 見 [SendDSL 詳解](../developer-guide/adapters/send-dsl.md#方式二eventsend_chain)
- **命令資訊**：`get_command_name()` / `get_command_args()` / `is_command()` 等
- **互動會話**：`wait_reply()` / `confirm()` / `choose()` / `collect()` / `wait_for()` / `conversation()`
- **工具**：`to_dict()`（過濾內部鍵）/ `get_raw()` / `get_raw_type()`

> 各方法的完整參數說明與範例見 [Event 包裝類詳解](../developer-guide/modules/event-wrapper.md)；
> 多輪對話進階見 [Conversation 多輪對話](../advanced/conversation.md)。

### 鏈路控制

`event.done(claim=, stop=)` 統一控制「認領」與「阻斷」兩個正交語義：

- **認領（claim）**：標記事件已被處理（`_processed`），命令分發器據此跳過去重
- **阻斷（stop）**：阻止向低優先級處理器傳播（`_propagation_stopped`）

```python
# 認領 + 阻斷（預設）
event.done()

# 僅認領，不阻斷（低優先級觀察者仍能看到）
event.done(stop=False)

# 僅阻斷，不認領（如防火牆 / 限流）
event.done(claim=False)

# mark_processed 是主方法，done 是其別名
event.mark_processed()             # 等價 event.done()
event.mark_processed(stop=False)   # 等價 event.done(stop=False)

# 查詢狀態
event.is_processed()  # 是否已認領
event.is_stopped()    # 是否已阻斷傳播
```

### 平台擴展方法

適配器可以為 Event 註冊平台專有方法，僅在對應平台的實例上可用。

#### 使用平台擴展方法

當適配器註冊了平台專有方法後，你可以在事件處理器中直接調用。各平台的方法不同，請參閱對應的 [平台文件](../platform-guide/)。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # 根據平台調用專有方法
    if platform == "email":
        subject = event.get_subject()           # 郵件專有
        attachments = event.get_attachments()   # 郵件專有
```

#### 查詢平台已註冊方法

```python
from ErisPulse.Core.Event import get_platform_event_methods

# 查看某平台註冊了哪些方法
methods = get_platform_event_methods("email")
# ["get_subject", "get_from", "get_attachments", ...]

# 動態判斷並調用
for method_name in get_platform_event_methods(event.get_platform()):
    method = getattr(event, method_name)
    print(f"{method_name}: {method()}")
```

#### 平台方法隔離

不同平台註冊的方法互不干擾：

```python
# 郵件事件 - 只有郵件方法
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram 事件 - 只有 Telegram 方法
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ "private"
event.get_subject()      # ❌ AttributeError
```

#### `hasattr` / `dir` 支持

```python
hasattr(event, "get_subject")   # 僅當 platform="email" 時返回 True
"get_subject" in dir(event)     # 同上
```

### 適配器：註冊平台擴展方法

適配器可以透過裝飾器為 Event 註冊平台專有方法，方法的第一個參數為 `self`（Event 實例），可以自由存取事件資料。

#### 單個方法註冊

```python
from ErisPulse.Core.Event import register_event_method

@register_event_method("email")
def get_subject(self):
    """取得郵件主題"""
    return self.get("email_raw", {}).get("subject", "")

@register_event_method("email")
def get_from(self):
    """取得寄件人"""
    return self.get("email_raw", {}).get("from", {})
```

#### 批量註冊（Mixin 類）

當方法較多時，推薦使用 Mixin 類批量註冊：

```python
from ErisPulse.Core.Event import register_event_mixin

class EmailEventMixin:
    def get_subject(self):
        return self.get("email_raw", {}).get("subject", "")

    def get_from(self):
        return self.get("email_raw", {}).get("from", {})

    def get_attachments(self):
        return self.get("email_raw", {}).get("attachments", [])

# 一次性註冊所有方法
register_event_mixin("email", EmailEventMixin)
```

#### 回傳值規範

| 情境 | 回傳值 | 用戶使用方式 |
|------|--------|------------|
| 回傳資料（文字、字典等） | 直接回傳值 | `subject = event.get_subject()` |
| 執行操作（發送訊息等） | 回傳 `asyncio.Task` | `task = event.do_something()` 可選 `await` |

> **建議**：非資料回傳的方法回傳 `asyncio.Task`，這樣用戶可以自行決定是否 `await`，即使不 `await` 操作也會執行完成。

```python
@register_event_method("email")
def forward_email(self, to_address: str):
    """轉發郵件 — 回傳 Task，用戶可自行決定是否 await"""
    import asyncio
    return asyncio.create_task(
        self._do_forward(to_address)
    )

# 用戶可以 await 等待結果
await event.forward_email("user@example.com")

# 也可以不 await，操作在背景執行
event.forward_email("user@example.com")
```

#### 注銷方法

```python
from ErisPulse.Core.Event import unregister_event_method, unregister_platform_event_methods

# 注銷單個方法
unregister_event_method("email", "get_subject")

# 注銷某平台全部方法（適配器 shutdown 時呼叫）
unregister_platform_event_methods("email")
```

#### 覆寫內建方法

`register_event_mixin` / `register_event_method` 支援覆寫 Event 內建方法（如 `confirm`、`choose`、`collect`、`wait_reply`、`reply` 等）。註冊的平台方法透過 `Event.__getattribute__` 會優先於內建方法生效，因此適配器可以提供平台特色的互動實作。

內建實作作為 `_builtin_*` 函數導出，覆寫方可以呼叫它們作為回退：

```python
from ErisPulse.Core.Event import register_event_mixin, _builtin_choose

class YunhuEventMixin:
    async def choose(self, prompt, options, timeout=60, method="Text"):
        # 云湖平台使用按鈕元件
        buttons = [[{"text": opt} for opt in options]]
        await self.reply(prompt)
        # ...等待按鈕回調或文字回覆...
        # 回退到內建邏輯
        return await _builtin_choose(self, None, options, timeout, "Text")

register_event_mixin("yunhu", YunhuEventMixin)
```

## 跨平台擴展（通配符）

`register_event_method` 和 `register_event_mixin` 支援傳 `"*"` 作為平台名，註冊的方法在**所有平台**的 Event 實例上都可用。適合 AI 對話、上下文管理等需要跨平台複用的功能模組。

### 註冊跨平台方法

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    """self 為 Event 實例，可自由存取事件資料和內建方法"""
    await self.reply(f"AI: {prompt}")
```

註冊後，所有平台的事件處理器都能呼叫：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handler(event):
    await event.ai_chat(event.get_text())
```

### 方法解析優先級

透過屬性存取 Event 方法時，解析順序為：

1. **平台特定方法**（當前平台的覆寫）
2. **通配符方法**（`"*"` 註冊的跨平台方法）
3. **內建方法**（`reply`、`confirm` 等）
4. **字典鍵存取**

> 因此通配符方法可以覆寫內建方法（如 `reply`），但會被同名的平台特定方法進一步覆寫。

## 優先級系統

事件處理器支援優先級，數值越大優先級越高：

```python
# 高優先級處理器先執行
@message.on_message(priority=10)
async def high_priority_handler(event):
    pass

# 低優先級處理器後執行
@message.on_message(priority=0)
async def low_priority_handler(event):
    pass
```

## 相關文件

**繼續查 API**：
- [核心模組 API](core-modules.md) - 核心模組 API
- [適配器系統 API](adapter-system.md) - Adapter 管理 API

**從範例學事件處理**：
- [模組開發指南](../developer-guide/modules/) - 開發自定義模組
- [事件處理](../getting-started/event-handling.md) - 事件處理入門教程



### 适配器系统 API

# 適配器系統 API

> [!TIP]
> **什麼時候需要閱讀這篇**：當你需要管理適配器（獲取實例、啟停、查詢 Bot 的線上狀態）、使用 Send DSL 發送訊息、註冊中間件，或為適配器接入 Bot 狀態上報（meta 事件）時請參閱本文。不需要則可跳過。

本文檔詳細介紹了 ErisPulse 適配器系統的 API。

## Adapter 管理器

### 獲取適配器

```python
from ErisPulse import sdk

# 透過名稱獲取適配器
adapter = sdk.adapter.get("platform_name")

# 或者也可以直接透過屬性存取
adapter = sdk.adapter.platform_name
```

### 使用適配器事件監聽
> 一般情況下，更建議使用`Event`模組進行事件的監聽/處理;
>
> 同時`Event`模組提供了強大的包裝器，可以為您的模組開發帶來更多便利

```python
# 監聽 OneBot12 標準事件
@sdk.adapter.on("message")
async def handle_message(event):
    pass

# 監聽特定平台的標準事件
@sdk.adapter.on("message", platform="yunhu")
async def handle_yunhu_message(event):
    pass

# 監聽平台原生事件
@sdk.adapter.on("raw_event", raw=True, platform="yunhu")
async def handle_raw_event(data):
    pass
```

### 適配器管理

```python
# 獲取所有平台
platforms = sdk.adapter.platforms

# 檢查適配器是否存在
exists = sdk.adapter.exists("platform_name")

# 啟用/禁用適配器
sdk.adapter.enable("platform_name")
sdk.adapter.disable("platform_name")

# 啟動/關閉適配器
# 以下方法都只展示了傳入參數的情況，無參數時代表啟動/停止全部已註冊適配器
await sdk.adapter.startup(["platform1", "platform2"])
await sdk.adapter.shutdown(["platform1", "platform2"])

# 檢查適配器是否正在運行
is_running = sdk.adapter.is_running("platform_name")

# 列出所有正在運行的適配器
running = sdk.adapter.list_running()

# 讀取適配器元資訊（對齊 module.get_meta，供面板 / 商店等消費）
info = sdk.adapter.get_info("platform_name")   # 注冊資訊（meta + 類名，json-safe）
meta = sdk.adapter.get_meta("platform_name")   # 介紹元資訊（description 支持 i18n 解析）
raw = sdk.adapter.get_meta("platform_name", resolve_i18n=False)  # 透傳原始 i18n 字典
```

## 中間件

中間件在事件分發到處理器之前執行，可以對事件資料進行修改、過濾或記錄。

### 註冊中間件

```python
@sdk.adapter.middleware
async def my_middleware(event):
    sdk.logger.info(f"中間件處理: {event}")
    return event
```

### 中間件執行模型

- **執行順序**：中間件按註冊順序執行（先註冊先執行）
- **資料傳遞**：每個中間件接收上一個中間件返回的 `event` 資料；如果某個中間件返回 `None`，則忽略該返回值並保留原資料繼續傳遞（同時輸出 `warning` 級別日誌）
- **修改資料**：中間件可以修改事件資料並返回修改後的字典
- **事件否決**：中間件顯式返回 `False` 時否決事件——事件被丟棄，不進入任何處理器、無任何出站副作用；否決時輸出 TRACE 日誌並觸發 `adapter.event.blocked` 生命週期鉤子（攜帶中間件名與完整事件）

```python
@sdk.adapter.middleware
async def add_timestamp(event):
    event["processed_at"] = time.time()
    return event

@sdk.adapter.middleware
async def filter_spam(event):
    if event.get("detail_type") == "private":
        text = event.get("alt_message", "")
        if "垃圾廣告" in text:
            return False  # 否決：事件被丟棄，不進入任何處理器
    return event
```

> **注意**：只有顯式返回 `False` 才否決事件（返回空字典 / `0` / `""` 等 falsy 值不否決）；
> 返回 `None` 仍然是放行且載荷不變。否決後的事件可透過監聽
> `adapter.event.blocked` 鉤子進行審計與排查"事件為什麼沒響應"。

## Send 消息發送

### 基本發送

```python
# 獲取適配器
adapter = sdk.adapter.get("platform")

# 發送文字訊息
await adapter.Send.To("user", "123").Text("Hello")

# 發送圖片訊息
await adapter.Send.To("group", "456").Image("https://example.com/image.jpg")
```

### 指定發送帳號

```python
# 使用帳號名
await adapter.Send.Using("account1").To("user", "123").Text("Hello")

# 使用帳號 ID
await adapter.Send.Using("bot_id").To("user", "123").Text("Hello")
```

### 查詢支援的發送方法

```python
# 列出平台支援的所有發送方法
methods = sdk.adapter.list_sends("onebot11")
# 返回: ["Text", "Image", "Voice", "Markdown", ...]

# 獲取某個方法的詳細資訊
info = sdk.adapter.send_info("onebot11", "Text")
# 返回:
# {
#     "name": "Text",
#     "parameters": [
#         {"name": "text", "type": "str", "default": null, "annotation": "str"}
#     ],
#     "return_type": "Awaitable[Any]",
#     "docstring": "發送文字訊息..."
# }
```

### 鏈式修飾

```python
# @用戶
await adapter.Send.To("group", "456").At("789").Text("你好")

# @全體成員
await adapter.Send.To("group", "456").AtAll().Text("大家好")

# 回覆訊息
await adapter.Send.To("group", "456").Reply("msg_id").Text("回覆內容")

# 組合使用
await adapter.Send.To("group", "456").At("789").Reply("msg_id").Text("回覆@的訊息")
```

## API 調用

### call_api 方法

> **注意**：`call_api` 是直接調用平台原生 API 的底層方法，各平台的參數和回傳值可能不同，請參考對應平台適配器文件。**推薦使用 Send DSL 發送訊息**，僅在 Send DSL 不支援的場景（如獲取平台特有的資料、呼叫平台管理介面等）中使用 `call_api`。

```python
# 調用平台 API
result = await adapter.call_api(
    endpoint="/send",
    content="Hello",
    recvId="123",
    recvType="user"
)

# 標準化回應
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "msg_id",
    "message": "",
    "{platform}_raw": raw_response
}
```

## 適配器基類

### BaseAdapter 方法

```python
from ErisPulse import sdk
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    def __init__(self):
        super().__init__()
        self.sdk = sdk
        # 初始化適配器
        pass
    
    async def start(self):
        """啟動適配器（必須實現）"""
        pass
    
    async def shutdown(self):
        """關閉適配器（必須實現）"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """調用平台 API（必須實現）"""
        pass
```

### Send 嵌套類

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        def Text(self, text: str):
            """發送文字訊息"""
            import asyncio
            return asyncio.create_task(
                self._adapter.call_api(
                    endpoint="/send",
                    content=text,
                    recvId=self._target_id,
                    recvType=self._target_type
                )
            )
```

## Bot 狀態管理

適配器透過發送 OneBot12 標準的 **`meta` 事件**來告知框架 Bot 的連線狀態。系統會自動從中提取 Bot 資訊進行狀態追蹤。

### meta 事件上報

適配器透過 `meta` 事件上報 Bot 狀態，三種 `detail_type`：`connect`（註冊上線）、`heartbeat`（心跳保活）、`disconnect`（標記離線）。推薦使用 `emit_meta()` 一行發送；即使不發送 meta 事件，框架也會從普通事件（message/notice/request）的 `self` 欄位自動發現 Bot。

- **meta 事件格式與發送方式**（何時發送、`emit_meta()` 用法、手動構造格式）請見 [適配器最佳實踐 - Bot 狀態管理與 Meta 事件](../developer-guide/adapters/best-practices.md#bot-狀態管理與-meta-事件)
- **自動發現機制與框架行為**請見 [適配器核心概念 - Bot 狀態管理](../developer-guide/adapters/core-concepts.md#bot-狀態管理)

### 查詢 Bot 狀態

```python
# 獲取所有適配器與 Bot 的完整狀態（WebUI 友好）
summary = sdk.adapter.get_status_summary()
# {
#     "adapters": {
#         "telegram": {
#             "status": "started",
#             "bots": {
#                 "123456": {
#                     "status": "online",
#                     "last_active": 1712345678.0,
#                     "info": {"nickname": "MyBot"}
#                 }
#             }
#         }
#     }
# }

# 列出所有 Bot
all_bots = sdk.adapter.list_bots()

# 列出指定平台的 Bot
tg_bots = sdk.adapter.list_bots("telegram")

# 獲取單個 Bot 詳情
info = sdk.adapter.get_bot_info("telegram", "123456")

# 檢查 Bot 是否在線
if sdk.adapter.is_bot_online("telegram", "123456"):
    print("Bot 在線")
```

### Bot 狀態值

| 狀態 | 說明 |
|------|------|
| `online` | 在線（持續收到事件或適配器主動標記） |
| `offline` | 離線（適配器主動標記或系統關閉時自動設定） |
| `unknown` | 未知（僅註冊但未確認狀態） |

### 生命週期事件

| 事件名 | 觸發時機 | 資料 |
|--------|---------|------|
| `adapter.bot.online` | 首次自動發現新 Bot | `{platform, bot_id, status}` |
| `adapter.status.change` | 適配器狀態變化 | `{platform, status}`，status 完整取值：`starting` / `started` / `start_failed` / `stopping` / `stopped` / `stop_failed` / `skipped-dependency`（所依賴的適配器未就緒而跳過啟動）/ `disabled`（配置禁用） |

```python
# 監聽 Bot 上線事件
@sdk.lifecycle.on("adapter.bot.online")
def on_bot_online(event):
    print(f"Bot 上線: {event['data']['platform']}/{event['data']['bot_id']}")

# 監聽適配器狀態變化
@sdk.lifecycle.on("adapter.status.change")
def on_status_change(event):
    print(f"適配器狀態: {event['data']['platform']} -> {event['data']['status']}")
```

> 系統關閉時（`shutdown`），所有 Bot 會自動被標記為 `offline`。

## 相關文件

**繼續查 API**：
- [核心模組 API](core-modules.md) - 核心模組 API
- [事件系統 API](event-system.md) - Event 模組 API

**動手寫適配器**：
- [適配器開發指南](../developer-guide/adapters/) - 開發平台適配器
- [適配器標準化指南（總綱）](../standards/standardization-guide.md) - 實現新適配器前的標準對照與 Checklist



====
技术标准
====


### 会话类型标准

# ErisPulse 會話類型標準

> [!TIP]
> **何時需要閱讀本文**：當你在適配器中將平台原生會話映射到標準類型（private/group/channel/guild/thread），或在模組中不確定 `Send.To()` 應傳入什麼目標類型、想釐清 `event.reply()` 的自動轉換時對照本文。不需要則跳過。

本文檔定義了 ErisPulse 支援的會話類型標準，包括接收事件類型和發送目標類型。

## 1. 核心概念

### 1.1 接收類型 && 發送類型

ErisPulse 區分兩種會話類型：

- **接收類型（Receive Type）**：用於接收的事件的 `detail_type` 欄位
- **發送類型（Send Type）**：用於發送訊息時 `Send.To()` 方法的目標類型

### 1.2 類型映射關係

```
接收類型 (detail_type)     發送類型 (Send.To)
─────────────────        ────────────────
private                 →        user
group                   →        group
channel                 →        channel
guild                   →        guild
thread                  →        thread
user                    →        user
```

**關鍵點**：
- `private` 是 OB12 私聊訊息的接收類型與 `send_message.detail_type`；`user` 是 ErisPulse `Send.To()` 的便利目標名，協定適配器發送到 OB12 後端時須映射回 `private`
- `group`、`channel`、`guild`、`thread` 在接收和發送時類型相同
- **推薦路徑**：直接使用 `event.reply()`——自動完成類型轉換與目標推斷，無需手動處理（`private` → `user` 的自動轉換即在此發生）
- **手動發送時**：請直接傳發送類型（如 `Send.To("user", ...)`）；手動 `Send.To("private", ...)` 傳接收類型雖也能被自動轉換，但不推薦（見 §6.1）

## 2. 標準會話類型

### 2.1 OneBot12 標準類型

#### private
- **接收類型**：`private`
- **發送類型**：`user`
- **說明**：一對一私聊訊息
- **ID 欄位**：`user_id`
- **適用平台**：所有支援私聊的平台

#### group
- **接收類型**：`group`
- **發送類型**：`group`
- **說明**：群聊訊息，包括各種形式的群組（如 Telegram supergroup）
- **ID 欄位**：`group_id`
- **適用平台**：所有支援群聊的平台

#### channel
- **接收類型**：`channel`
- **發送類型**：`channel`
- **說明**：OneBot12 標準頻道訊息，包含所屬 guild 與 channel 標識
- **事件 ID 欄位**：`guild_id`、`channel_id`、`user_id`
- **發送定位欄位**：`guild_id`、`channel_id`
- **適用平台**：具有對應頻道模型的平台；無法提供的標準欄位依規範保留對應類型空值

### 2.2 ErisPulse 擴展類型

#### user
- **接收類型**：`user`（框架接受的擴展類型，OB12 私聊事件使用 `private`）
- **發送類型**：`user`（`Send.To()` 的便利目標名）
- **說明**：不是 OneBot12 標準 detail_type；OB12 協定發送端應轉換為 `private`
- **ID 欄位**：`user_id`

#### guild
- **接收類型**：`guild`
- **發送類型**：`guild`
- **說明**：伺服器/社群訊息，通常用於 Discord Guild 級別的事件
- **ID 欄位**：`guild_id`
- **適用平台**：Discord 等

#### thread
- **接收類型**：`thread`
- **發送類型**：`thread`
- **說明**：話題/子頻道訊息，用於社群中的子討論區
- **ID 欄位**：`thread_id`
- **適用平台**：Discord Threads, Telegram Topics 等

## 3. 平台類型映射

### 3.1 映射原則

適配器負責將平台的原生類型映射到 ErisPulse 標準類型：

```
平台原生類型 → ErisPulse 標準類型 → 發送類型
```

### 3.2 常見平台映射示例

#### Telegram
```
Telegram 類型          ErisPulse 接收類型    發送類型
─────────────────      ────────────────       ───────────
private                private                 user
group                  group                   group
supergroup             group                   group  # 映射到 group
channel                channel                 channel
```

#### Discord
```
Discord 類型          ErisPulse 接收類型    發送類型
─────────────────      ────────────────       ───────────
Direct Message         private                user
Text Channel           channel                channel
Guild                  guild                  guild
Thread                 thread                 thread
```

#### OneBot11
```
OneBot11 類型        ErisPulse 接收類型    發送類型
─────────────────      ────────────────       ───────────
private                private                user
group                  group                  group
discuss                group                  group  # 映射到 group
```

## 4. 自訂類型擴展

### 4.1 註冊自訂類型

適配器可以註冊自訂會話類型：

```python
from ErisPulse.Core.Event import register_custom_type

# 註冊自訂類型
register_custom_type(
    receive_type="my_custom_type",
    send_type="custom",
    id_field="custom_id",
    platform="MyPlatform"
)
```

### 4.2 使用自訂類型

註冊後，系統會自動處理該類型的轉換和推斷：

```python
# 自動推斷
receive_type = infer_receive_type(event, platform="MyPlatform")
# 返回: "my_custom_type"

# 轉換為發送類型
send_type = convert_to_send_type(receive_type, platform="MyPlatform")
# 返回: "custom"

# 獲取對應ID
target_id = get_target_id(event, platform="MyPlatform")
# 返回: event["custom_id"]
```

### 4.3 解除註冊自訂類型

```python
from ErisPulse.Core.Event import unregister_custom_type

unregister_custom_type("my_custom_type", platform="MyPlatform")
```

## 5. 自動類型推斷

當事件沒有明確的 `detail_type` 欄位時，系統會根據存在的 ID 欄位自動推斷類型：

> [!NOTE]  
> **2.7.0+ 行為變更**：`detail_type` 只有在是**已知會話類型**（標準或自定義）時才直接採用。notice/request 事件的 `detail_type`（如 `group_member_increase`、`friend_increase`）是**語義子類型**而非會話類型，會轉而根據 ID 欄位推斷正確的會話類型。

### 5.1 推斷優先級

```
優先級（從高到低）：
1. group_id     → group
2. channel_id   → channel
3. guild_id     → guild
4. thread_id    → thread
5. user_id      → private
```

### 5.2 使用範例

```python
# 事件只有 group_id
event = {"group_id": "123", "user_id": "456"}
receive_type = infer_receive_type(event)
# 返回: "group"（優先使用 group_id）

# 事件只有 user_id
event = {"user_id": "123"}
receive_type = infer_receive_type(event)
# 返回: "private"

# notice 事件的 detail_type 是語義子類型，2.7.0+ 會從 ID 欄位推斷
event = {"type": "notice", "detail_type": "group_member_increase", "group_id": "123"}
receive_type = infer_receive_type(event)
# 返回: "group"（而非 "group_member_increase"）
```

## 6. API 使用示例

### 6.1 發送訊息

```python
from ErisPulse import adapter

# 發送給使用者
await adapter.myplatform.Send.To("user", "123").Text("Hello")

# 發送給群組
await adapter.myplatform.Send.To("group", "456").Text("Hello")

# 自動轉換 private → user：手動傳遞接收類型屬不推薦寫法（可能有相容性問題）
await adapter.myplatform.Send.To("private", "789").Text("Hello")
# 內部自動轉換為: Send.To("user", "789")
# 推薦做法：手動發送時直接用發送類型 user，或用 event.reply() 自動完成轉換（見 6.2）
```

### 6.2 事件回覆

```python
from ErisPulse.Core.Event import Event

# Event.reply() 自動處理類型轉換（推薦路徑）
await event.reply("回覆內容")
# 內部自動使用正確的發送類型（private → user 等轉換在此自動完成）
```

### 6.3 命令處理

```python
from ErisPulse.Core.Event import command

@command(name="test")
async def handle_test(event):
    # 系統自動處理會話類型
    # 無需手動判斷 group_id 還是 user_id
    await event.reply("命令執行成功")
```

## 7. 核心 API 參考

### 7.1 類型轉換

```python
from ErisPulse.Core.Event import convert_to_send_type, convert_to_receive_type

# 接收類型 → 發送類型
convert_to_send_type("private")  # → "user"
convert_to_send_type("group")    # → "group"

# 發送類型 → 接收類型
convert_to_receive_type("user")   # → "private"
convert_to_receive_type("group")  # → "group"
```

### 7.2 ID 欄位查詢

```python
from ErisPulse.Core.Event import get_id_field, get_receive_type

get_id_field("group")    # → "group_id"
get_id_field("private")  # → "user_id"

get_receive_type("group_id")  # → "group"
get_receive_type("user_id")   # → "private"
```

### 7.3 一步獲取發送資訊

```python
from ErisPulse.Core.Event import get_send_type_and_target_id

event = {"detail_type": "private", "user_id": "123"}
send_type, target_id = get_send_type_and_target_id(event)
# send_type = "user", target_id = "123"

# 直接用於 Send.To()
await adapter.Send.To(send_type, target_id).Text("Hello")
```

### 7.4 獲取目標 ID

```python
from ErisPulse.Core.Event import get_target_id

event = {"detail_type": "group", "group_id": "456"}
get_target_id(event)  # → "456"
```

## 8. 工具方法

```python
from ErisPulse.Core.Event import (
    is_standard_type,
    is_valid_send_type,
    get_standard_types,
    get_send_types,
    clear_custom_types,
)

is_standard_type("private")     # True
is_standard_type("custom_type") # False

is_valid_send_type("user")      # True
is_valid_send_type("invalid")   # False

get_standard_types()  # {"private", "group", "channel", "guild", "thread", "user"}
get_send_types()      # {"user", "group", "channel", "guild", "thread"}

clear_custom_types()                # 清除所有
clear_custom_types(platform="discord")  # 只清除指定平台的
```

## 9. 最佳實踐

### 7.1 適配器開發者

1. **使用標準映射**：盡可能映射到標準類型，而不是創建新類型
2. **正確轉換**：確保接收類型和發送類型的映射關係正確
3. **保留原始數據**：在 `{platform}_raw` 中保留原始事件類型
4. **文檔說明**：在適配器文檔中說明類型映射關係

### 7.2 模塊開發者

1. **使用工具方法**：使用 `get_send_type_and_target_id()` 等工具方法
2. **避免硬編碼**：不要寫 `if group_id else "private"` 這樣的代碼
3. **考慮所有類型**：代碼要支持所有標準類型，不僅僅是 private/group
4. **靈活設計**：使用事件包裝器的方法，而不是直接訪問字段

### 7.3 類型推斷

- **優先使用 detail_type**：如果有明確字段，不進行推斷
- **合理使用推斷**：只有在沒有明確類型時才使用
- **注意優先級**：了解推斷優先級，避免意外結果

## 10. 常見問題

### Q1: 為什麼發送時 private 要轉換為 user？

A: 這是 OneBot12 標準的要求。`private` 是接收時的概念，發送時使用 `user` 更符合語義。

### Q2: 如何支援新的會話類型？

A: 透過 `register_custom_type()` 註冊自定義類型，或直接使用標準類型中的 `channel`、`guild` 等。

### Q3: 事件沒有 detail_type 怎麼辦？

A: 系統會根據存在的 ID 欄位自動推斷。優先級為：group > channel > guild > thread > user。

### Q4: 適配器如何映射 Telegram supergroup？

A: 在適配器的轉換邏輯中，將 `supergroup` 映射為標準的 `group` 類型。

### Q5: 郵箱等特殊平台如何處理？

A: 對於不通用或平台特有的類型，使用 `{platform}_raw` 和 `{platform}_raw_type` 保留原始數據，適配器自行處理。

## 11. 相關文件

**適配器側（映射與轉換）**：
- [事件轉換標準](event-conversion.md) - 完整的事件轉換規範
- [發送方法規範](send-method-spec.md) - Send 類的方法命名和參數規範
- [適配器開發指南](../developer-guide/adapters/) - 適配器開發完整指南

**模組側（不想手動處理類型轉換）**：
- 使用 `event.reply()` 即可自動完成類型轉換與目標推斷，詳見 [Event 包裝類詳解](../developer-guide/modules/event-wrapper.md)



### 事件转换标准

# 適配器標準化轉換規範

> [!TIP]
> **什麼時候需要讀這篇**：當你在適配器中把平台原生事件轉換為 OneBot12 標準事件時——確認必須欄位、訊息段結構、擴展欄位命名（`{platform}_` 前綴）、對話類型推斷時對照本文。不需要則跳過。

## 1. 核心原則
1. 標準與擴展分層：OneBot12 基線欄位遵循原規範；ErisPulse 共享擴展和平台擴展不得標為 OneBot12 標準。
2. 明確擴展：既有平台擴展沿用已發布名稱；新增擴展推薦 OneBot12 的 `<prefix>.` 命名，聲明要求見[標準化指南](standardization-guide.md#3-標準化工作流新能力如何進入標準)。
3. 數據完整：原始事件數據以深拷貝保存在 `{platform}_raw`，原始事件類型保存在 `{platform}_raw_type`；這兩個欄位屬於 ErisPulse 約定。
4. 時間統一：事件時間為秒級 Unix 時間戳，保留小數精度；平台毫秒時間由轉換器換算，不按固定十位整數截斷。
5. 平台統一：ErisPulse 頂層 `platform` 與適配器註冊的平台標識一致；OB12 的機器人平台標識位於 `self.platform`。

## 2. 標準欄位要求

### 2.1 基本欄位
| 欄位 | 類型 | 說明 |
|------|------|------|
| id | string | 所有事件必有的唯一標識符，不等同於訊息 ID |
| time | float64 | 所有事件必有的 Unix 時間戳，單位為秒，允許小數 |
| type | string | 所有事件必有；僅為 `meta`、`message`、`notice`、`request` 之一 |
| detail_type | string | 所有事件必有的詳細類型；僅訊息事件按對話類型解釋 |
| sub_type | string | 所有事件必有的子類型；無細分時為空字串 |
| self | object | OB12 非元事件必有的機器人自身標識；元事件按其具體定義提供 |
| self.platform | string | self 對象中的機器人平台名稱 |
| self.user_id | string | self 對象中的機器人使用者 ID |
| platform | string | ErisPulse 路由使用的頂層擴展欄位，不是 OB12 基本欄位 |

`BaseConverter.build_base_event()` 生成公共骨架和空 `sub_type`，子類仍須填入 `type`、`detail_type` 及具體事件欄位；它不是完整事件的校驗器。2.13 起預設時間保留小數精度，原始事件按深拷貝保存。

> **帳戶擴展邊界**：`self.account_id` 是 ErisPulse 的帳戶路由擴展，不替代 OB12 非元事件的 `self.user_id` 欄位；平台尚未提供使用者標識時保留空字串，並按 §6.6 提供帳戶路由資訊。

**detail_type 規範**：
- OB12 標準訊息類型為 `private`、`group`、`channel`。
- `user`、`guild`、`thread` 是 ErisPulse 接受的擴展類型，不是 OB12 標準訊息類型。
- notice / request 使用各自的事件語義類型，不能一律填對話類型；詳見 §9 和[對話類型標準](session-types.md)。

### 2.2 訊息事件欄位
| 欄位 | 類型 | 說明 |
|------|------|------|
| message_id | string | 訊息ID（OneBot12 基線標準必選欄位，適配器必須產出事件頂層） |
| message | array | 訊息段陣列 |
| alt_message | string | 訊息段備用文字 |
| user_id | string | 使用者ID |
| user_nickname | string | 使用者暱稱（可選） |

### 2.3 通知事件欄位
| 欄位 | 類型 | 說明 |
|------|------|------|
| user_id | string | 使用者ID |
| user_nickname | string | 使用者暱稱（可選） |
| operator_id | string | 操作者ID（可選） |

### 2.4 請求事件欄位

以下為 ErisPulse Request DSL 使用的擴展契約；OB12 定義了 `request` 基本類型，不據此規定通用的好友/群請求動作。

| 欄位 | 類型 | 說明 |
|------|------|------|
| user_id | string | 使用者ID |
| user_nickname | string | 使用者暱稱（可選） |
| comment | string | 請求附言（可選） |
| request_id | string | 請求標識符（**強烈推薦**，用於同意/拒絕請求操作） |

**`request_id` 欄位說明**：
- `request_id` 是請求事件的唯一操作標識符，用於通過 `Request` DSL 執行同意/拒絕操作
- 適配器在轉換請求事件時，應將平台原生的請求標識映射到此欄位
- 如果平台本身沒有請求ID，適配器應生成一個唯一標識（如基於時間戳+使用者ID的雜湊）
- 當 `request_id` 缺失時，`event.approve()` / `event.reject()` 將拋出 `ValueError`

## 3. 事件格式範例

### 3.1 訊息事件 (message)
```json
{
  "id": "1234567890",
  "time": 1752241223,
  "type": "message",
  "detail_type": "group",
  "sub_type": "",
  "message_id": "message_123",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "message": [
    {
      "type": "text",
      "data": {
        "text": "抽獎 超級大獎"
      }
    }
  ],
  "alt_message": "抽獎 超級大獎",
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "yunhu_raw": {},
  "yunhu_raw_type": "message.receive.normal",
  "yunhu_command": {
    "name": "抽獎",
    "args": "超級大獎"
  }
}
```

### 3.2 通知事件 (notice)
```json
{
  "id": "1234567891",
  "time": 1752241224,
  "type": "notice",
  "detail_type": "group_member_increase",
  "sub_type": "",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "operator_id": "",
  "yunhu_raw": {},
  "yunhu_raw_type": "bot.followed"
}
```

### 3.3 請求事件 (request)
```json
{
  "id": "1234567892",
  "time": 1752241225,
  "type": "request",
  "detail_type": "friend",
  "sub_type": "",
  "platform": "onebot11",
  "self": {
    "platform": "onebot11",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "comment": "請加好友",
  "request_id": "req_abc123",
  "onebot11_raw": {},
  "onebot11_raw_type": "request"
}
```

## 4. 消息段標準

### 4.1 標準消息段

標準消息段**不需要**平台前綴。

| 類型 | 說明 | data 字段 |
|------|------|----------|
| `text` | 純文本 | `text: str` |
| `image` | 圖片 | `file_id: str` |
| `voice` | 語音（當場錄製的聲音，區別於 `audio`） | `file_id: str` |
| `audio` | 音頻（可直接播放的音樂文件，區別於 `voice`） | `file_id: str` |
| `video` | 視頻 | `file_id: str` |
| `file` | 文件 | `file_id: str` |
| `mention` | @用戶 | `user_id: str` |
| `mention_all` | @全體成員 | `data: {}`，不省略 data 對象 |
| `reply` | 回覆 | `message_id: str`, `user_id: str`（回覆的原發送者，發送時可省略 user_id） |
| `location` | 位置 | `latitude: float`, `longitude: float`, `title: str`, `content: str` |

`face`（`id: str`）和 `keyboard`（`rows: list[list[button]]`，見 §4.1.1）是 ErisPulse 共享擴展段，不是 OneBot12 基線消息段；既有段名保持不變。

> **便利接口不等於協定字段**：`file`（URL / 本地路徑 / bytes）、`url`、`filename`、`mention.data.user_name` 屬於 ErisPulse 或平台擴展。`BaseConverter.image(file)` 當前生成 `data.file` 直傳形態，不自動註冊 OB12 文件資源；需要輸出 OB12 媒體段時使用 `file_id`，其可解析性由適配器的文件動作實現保證。框架已內置統一預設文件資源後端（`sdk.file`，`ep:` 前綴 file_id），詳見 [API 動作標準 §3.5](api-action-spec.md#35-文件資源操作)。

**媒體段 `file` 字段格式**（發送方向，`image` / `audio` / `video` / `file` 通用）：

| 形態 | 示例 | 適配器要求 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/a.png` | **必須**接受 |
| 本地文件路徑 | `/tmp/a.png`、`C:\tmp\a.png` | **必須**接受 |
| 二進制數據 | `bytes` | **必須**接受 |
| `file://` URI / Base64 / Data URI | `file:///tmp/a.png`、`data:image/png;base64,...` | **應當**接受 |

> 完整的媒體發送協定（形態判定順序、文件名推導、能力降級階梯）見
> [發送方法規範 §2.1](send-method-spec.md#21-媒體消息發送協定image--voice--video--file)。

**字段方向語義**：

- `file`：**發送方向**的內容來源（上述形態）；**接收方向**由適配器填平台可取回的形態
  （通常為可下載 URL，或 `get_file` 類動作可用的資源標識）
- `url`：接收方向的平台回鏈（適配器轉換平台事件時儘可能填入，供模組直接取用）；發送方向可不填
- `filename`：`file` 段的文件名（發送方向可選，缺省時適配器按
  [發送方法規範 §2.1.3](send-method-spec.md) 的推導順序生成；接收方向**應當**填平台原始文件名）

```json
{
  "type": "text",
  "data": {
    "text": "Hello World"
  }
}
```

### 4.1.1 keyboard 按鈕/內聯鍵盤段（跨平台通用）

按鈕/內聯鍵盤在多個平台（Telegram / 雲湖 / QQBot / Kook / Discord 等）均有對應能力，
屬於**ErisPulse 跨平台共享擴展**，沿用既有 `keyboard` 段名，不歸入 OB12 基線。適配器應將該段轉換為
平台原生結構；平台原生擴展段（如 `telegram_inline_keyboard`）繼續保留透傳。

```json
{
  "type": "keyboard",
  "data": {
    "rows": [
      [
        {"label": "選項A", "type": "callback", "data": "vote:A"},
        {"label": "官網",   "type": "link",     "data": "https://example.com"}
      ]
    ]
  }
}
```

**字段說明：**

| 字段 | 類型 | 必填 | 說明 |
|------|------|------|------|
| `rows` | 二維數組 | 是 | 每個子數組為一行按鈕 |
| `rows[][].label` | str | 是 | 按鈕顯示文本 |
| `rows[][].type` | str | 是 | `callback`（點擊回傳數據）/ `link`（跳轉URL） |
| `rows[][].data` | str | 是 | 回調數據（type=callback）或跳轉地址（type=link） |
| `rows[][].*` | Any | 否 | 平台特有可選字段（如 `web_app`、`menus`），適配器按能力映射或忽略 |

**適配器轉換參考**（完整映射與互動回調事件標準見 [跨平台互動組件標準](standardization-guide.md)）：

| 平台 | 標準段 → 平台原生 |
|------|------------------|
| Telegram | `inline_keyboard`：`[{text, callback_data \| url}]` |
| 雲湖 | `buttons`：`[{label, action_type: 2=回調 \| 1=跳轉, ...}]` |
| QQBot | `keyboard.content.rows`：`[{label, type: 2=回調 \| 0=跳轉, data}]`（需 markdown 類型消息） |
| Kook | 卡片 action-group 模塊 |
| Discord | components：`action_row` + `buttons`（custom_id/url） |

### 4.2 平台擴展消息段

平台特有的消息段需要添加平台前綴：

```json
// 雲湖 - 表單
{"type": "yunhu_form", "data": {"form_id": "123456", "form_name": "報名表"}}

// Telegram - 貼紙
{"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA...", "emoji": "😂"}}
```

**擴展消息段要求**：
1. **data 內部字段不加前綴**：`{"type": "yunhu_form", "data": {"form_id": "..."}}` 而非 `{"type": "yunhu_form", "data": {"yunhu_form_id": "..."}}`
2. **提供降級方案**：模組可能不識別擴展消息段，適配器應在 `alt_message` 中提供文本替代
3. **文件齊全**：每個擴展消息段必須在適配器文件中說明 `type`、`data` 結構和使用場景

## 5. 未知事件處理

無法識別且無法映射的原始事件，可以記錄診斷並返回 `None`；不得新增 `type="unknown"`。如需上報擴展通知，使用 `type="notice"`，在 `detail_type` 中聲明擴展語義，並保留必需欄位：

```json
{
  "id": "1234567893",
  "time": 1752241223.125,
  "type": "notice",
  "detail_type": "yunhu.unrecognized_event",
  "sub_type": "",
  "platform": "yunhu",
  "self": {"platform": "yunhu", "user_id": "bot_123"},
  "yunhu_raw": {"type": "special_event"},
  "yunhu_raw_type": "special_event"
}
```

此處的擴展通知名稱僅為示例，需要由適配器聲明和實現，框架不會自动生成。

---

## 6. 擴展命名規範

OneBot12 推薦擴展名稱使用 `<prefix>.` 前綴，前綴格式為 `[_a-z]+`，但不強制所有擴展帶前綴。ErisPulse 已發布的 `{platform}_` 欄位和訊息段繼續按既有名稱消費，不機械改名；新增擴展推薦點號命名，名稱、版本和相容範圍應隨適配器公開。

命名中的點號屬於完整鍵名，例如 `event.get("telegram.topic_id")`，不表示嵌套屬性存取。給標準段添加額外參數與定義新擴展段是不同情況：前者推薦參數帶前綴，後者的 `data` 欄位可自行命名，但不得使用頂層參數名 `type`。

### 6.1 欄位命名

**既有欄位約定**：`{platform}_{field_name}`

```
平台前綴    欄位名            完整欄位名
────────    ───────          ──────────
yunhu       command           yunhu_command
telegram    sticker_file_id   telegram_sticker_file_id
onebot11    anonymous         onebot11_anonymous
email       subject           email_subject
```

**要求**：
- `platform` 必須與適配器註冊時的平台名完全一致（大小寫敏感）
- `field_name` 使用 `snake_case` 命名
- 禁止使用雙底線 `__` 開頭（Python 保留）
- 禁止與標準欄位同名（如 `type`、`time`、`message` 等）

### 6.2 訊息段類型命名

**既有訊息段約定**：`{platform}_{segment_type}`；新增擴展段推薦 `<prefix>.<segment_type>`。

標準訊息段類型（`text`、`image`、`audio`、`video`、`mention`、`reply` 等）**不得**添加平台前綴。只有平台特有的訊息段類型才需要添加前綴。

### 6.3 原始數據欄位命名

以下欄位名是**保留欄位**，所有適配器必須遵循：

| 保留欄位 | 類型 | 說明 |
|---------|------|------|
| `{platform}_raw` | `any` | 平台原始事件數據的完整副本 |
| `{platform}_raw_type` | `string` | 平台原始事件類型標識 |

**要求**：
- `{platform}_raw` 必須是原始數據的深拷貝，而非引用
- `{platform}_raw_type` 必須是字串，即使平台使用數字類型也要轉換為字串
- 這兩個欄位在所有事件中**必須存在**（無法取得時為 `null` 和空字串 `""`）

### 6.4 平台特有欄位示例

```json
{
  "yunhu_command": {
    "name": "抽獎",
    "args": "超級大獎"
  },
  "yunhu_form": {
    "form_id": "123456"
  },
  "telegram_sticker": {
    "file_id": "CAACAgIAAxkBAA..."
  }
}
```

### 6.5 嵌套擴展欄位

擴展欄位可以是簡單值，也可以是嵌套物件：

```json
{
  "telegram_chat": {
    "id": 123456,
    "type": "supergroup",
    "title": "My Group"
  },
  "telegram_forward_from": {
    "user_id": "789",
    "user_name": "ForwardUser"
  }
}
```

**嵌套欄位要求**：
- 頂層鍵必須帶平台前綴
- 嵌套內部欄位**不添加**平台前綴
- 嵌套深度建議不超過 3 層

### 6.6 `self` 欄位擴展

`self` 對象的標準必選欄位（`platform`、`user_id`）見 §2.1，以下是 ErisPulse 擴展的可選欄位：

| 欄位 | 類型 | 說明 |
|------|------|------|
| `self.user_name` | `string` | 機器人暱稱 |
| `self.avatar` | `string` | 機器人頭像 URL |
| `self.account_id` | `string` | **限定擴展鍵（帳戶名代位）**：動態注入的帳戶在尚未取得機器人 `user_id` 時，以帳戶名 / 帳戶標識代位填補，保證事件可歸屬；`self.user_id` 可用後必須優先填入。框架按 `account_id or user_id` 口徑兼容兩者——帳戶名代位時 `reply()` 綁定經帳戶名匹配解析回正確帳戶；入站作用域 / 身份 Bot 級判定以 `self.user_id` 為鍵（缺失時回退 `self.account_id`），`account_id` 不用於入站 Bot 級綁定 |

> **執行期邊界：事件必須始終攜帶 `self.user_id`（含綁定未建立的窗口）**。連接層在綁定表回填、connect meta 到達之前收到的事件，同樣要注入已知標識：機器人 `user_id` 尚未取得時以帳戶名填補 `self.account_id` 代位（框架按 `account_id or user_id` 口徑解析，帳戶名可經帳戶名匹配路由回正確帳戶），已取得則優先填 `self.user_id`——框架在事件的任何階段都需要能判斷「這條事件來自哪個帳戶」。缺失時的後果是確定的：`event.reply()` 不注入帳戶、未指定帳戶的發送回落第一個啟用帳戶，多帳戶適配器即表現為「從預設帳戶發出」。

> **Bot 狀態追蹤**：適配器通過發送 `type: "meta"` 事件告知框架 Bot 的連接狀態。支援的 `detail_type`：`connect`（上線）、`heartbeat`（心跳）、`disconnect`（離線）。系統自動從中提取 `self` 欄位的 Bot 元資訊進行狀態追蹤。此外，普通事件中的 `self` 欄位也會自動發現 Bot。詳見 [適配器系統 API - Bot 狀態管理](../api-reference/adapter-system.md)。

---

## 7. 對話類型擴展

OneBot12 標準訊息類型與 ErisPulse 擴展類型應分別識別：

| 類型 | 歸屬 | 說明 |
|------|------|------|
| `private` | OneBot12 | 一對一私聊，包含 `user_id` |
| `group` | OneBot12 | 群聊，包含 `group_id`、`user_id` |
| `channel` | OneBot12 | 頻道訊息，包含 `guild_id`、`channel_id`、`user_id` |
| `user` | ErisPulse 擴展 | SDK 私聊發送目標名，也接受為擴展接收類型 |
| `guild` | ErisPulse 擴展 | 伺服器/社群會話；不同於 OB12 channel 訊息中的 guild_id |
| `thread` | ErisPulse 擴展 | 話題/子頻道會話 |

**適配器自定義類型擴展**：

```python
from ErisPulse.Core.Event.session_type import register_custom_type

# 在適配器啟動時註冊
register_custom_type(
    receive_type="email",      # 接收事件中的 detail_type
    send_type="email",         # 發送時的目標類型
    id_field="email_id",       # 對應的 ID 欄位名
    platform="email"           # 平台標識
)
```

**自定義類型要求**：
- 必須在適配器 `start()` 時註冊，在 `shutdown()` 時註銷
- `receive_type` 不應與標準類型重名
- `id_field` 應遵循 `{目標}_id` 的命名模式

> 完整的對話類型定義和映射關係參見 [對話類型標準](session-types.md)。

---

## 8. 模組開發者指南

### 8.1 訪問擴展欄位

```python
from ErisPulse.Core.Event import message

@message()
async def handle_message(event):
    # 訪問標準欄位
    text = event.get_text()
    user_id = event.get_user_id()

    # 訪問平台擴展欄位 - 方式1：直接 get
    yunhu_command = event.get("yunhu_command")

    # 訪問平台擴展欄位 - 方式2：點式存取（Event 包裝類）
    # event.yunhu_command

    # 訪問原始數據
    raw_data = event.get("yunhu_raw")
    raw_type = event.get_raw_type()

    # 判斷平台
    platform = event.get_platform()
    if platform == "yunhu":
        pass
    elif platform == "telegram":
        pass
```

### 8.2 處理擴展訊息段

```python
@message()
async def handle_message(event):
    message_segments = event.get("message", [])

    for segment in message_segments:
        seg_type = segment.get("type")
        seg_data = segment.get("data", {})

        if seg_type == "text":
            text = seg_data["text"]
        elif seg_type.startswith("yunhu_"):
            if seg_type == "yunhu_form":
                form_id = seg_data["form_id"]
        elif seg_type.startswith("telegram_"):
            if seg_type == "telegram_sticker":
                file_id = seg_data["file_id"]
```

### 8.3 最佳實踐

1. **優先使用標準欄位**：不要假設擴展欄位一定存在
2. **平台判斷**：透過 `event.get_platform()` 判斷平台，而非透過擴展欄位是否存在來推斷
3. **優雅降級**：無法處理擴展訊息段時，使用 `alt_message` 作為兜底
4. **不要硬編碼前綴**：使用 `platform` 變數動態拼接

```python
# ✅ 推薦
platform = event.get_platform()
raw_data = event.get(f"{platform}_raw")

# ❌ 不推薦
raw_data = event.get("yunhu_raw")
```

### 8.4 請求事件處理

模組開發者可以透過 `event.approve()` 和 `event.reject()` 對請求事件進行操作：

```python
from ErisPulse.Core.Event import request

# 好友請求：自動同意
@request.on_friend_request()
async def handle_friend_request(event):
    user_name = event.get_user_nickname() or event.get_user_id()
    comment = event.get_comment()
    
    # 同意請求
    result = await event.approve()
    if result.get("status") == "ok":
        print(f"已同意 {user_name} 的好友請求")
    else:
        print(f"同意好友請求失敗: {result.get('message')}")

# 群邀請：根據條件決定
@request.on_group_request()
async def handle_group_request(event):
    comment = event.get_comment()
    
    # 拒絕請求
    result = await event.reject(comment="暫不加入新群")
```

**透過適配器直接操作**（適用於非事件處理器場景）：

```python
from ErisPulse import adapter

# 透過 request_id 直接操作
await adapter.myplatform.Request("req_abc123").accept()
await adapter.myplatform.Request("req_abc123").reject()

# 指定 Bot 帳號操作
await adapter.myplatform.Request("req_abc123").Using("bot1").accept()

# 附帶備註
await adapter.myplatform.Request("req_abc123").accept(comment="歡迎")
```

---

## 9. notice / request 事件的對話類型推斷

### 9.1 問題背景

notice 事件和 request 事件的 `detail_type` 是**語義子類型**（如 `group_member_increase`、`friend_increase`），不是對話類型（如 `group`、`private`）。

```
type        detail_type                  含義            對話類型
────        ───────────                  ────            ────────
message     group                        群聊訊息         group（detail_type 即對話類型）
message     private                      私聊訊息         private（detail_type 即對話類型）
notice      group_member_increase        群成員增加       group（需從 group_id 推斷）
notice      friend_increase              好友增加         private（需從 user_id 推斷）
request     friend                       好友請求         private（需從 user_id 推斷）
request     group                        群請求           group（detail_type 即對話類型）
```

### 9.2 推斷規則

`infer_receive_type()` 的推斷順序：

1. 如果 `detail_type` 是已知對話類型（`private`/`group`/`channel`/`guild`/`thread`/`user`），直接使用
2. 如果 `detail_type` 是自定義對話類型，直接使用
3. 否則（notice/request 的語義子類型），根據 ID 欄位推斷：
   - 有 `group_id` → `"group"`
   - 有 `channel_id` → `"channel"`
   - 有 `guild_id` → `"guild"`
   - 有 `thread_id` → `"thread"`
   - 有 `user_id` → `"private"`

### 9.3 `event.reply()` 目標推斷

notice/request 事件中 `event.reply()` 的發送目標由對話類型推斷決定：

- 群通知事件（含 `group_id`）→ 回覆到**群**
- 好友通知事件（僅含 `user_id`）→ 回覆到**使用者私聊**

```python
from ErisPulse.Core.Event import notice

@notice.on_group_increase()
async def handle_welcome(event):
    group_id = event.get("group_id")    # "group_789"
    user_id = event.get("user_id")      # "user_456"

    # event.reply() 發送到群（group/group_789）
    await event.reply("歡迎入群！")

    # 如需通知管理員（私聊），顯式指定目標：
    await adapter.Send.To("user", "admin_id").Text(f"新成員 {user_id} 加入了 {group_id}")
```

### 9.4 適配器開發建議

確保 notice/request 事件中包含正確的 ID 欄位：

| detail_type | 必須包含的 ID 欄位 | 推斷的對話類型 |
|-------------|-------------------|---------------|
| `group_member_increase` | `group_id` + `user_id` | `group` |
| `group_member_decrease` | `group_id` + `user_id` | `group` |
| `friend_increase` | `user_id` | `private` |
| `friend_decrease` | `user_id` | `private` |
| `friend`（請求） | `user_id` | `private` |
| `group`（請求） | `group_id` | `group` |

---

## 10. 相關文件

**實現轉換器時配套對照**：
- [對話類型標準](session-types.md) - 對話類型定義和映射關係
- [API 回應標準](api-response.md) - 適配器 API 回應格式標準

**同一適配器的發送側**：
- [發送方法規範](send-method-spec.md) - Send 類的方法命名、參數規範及反向轉換要求
- [API 動作標準](api-action-spec.md) - OneBot12 標準 API 動作的統一介面

**查各平台已知的擴展事件與訊息段**：
- [各平台特性文件](../platform-guide/README.md) - 你可以訪問此文件來了解各個平台特性以及已知的擴展事件和訊息段等。



### API 响应标准

# ErisPulse 轉接器標準化回傳規範

> [!TIP]
> **什麼時候需要讀這篇**：當你在轉接器中實作 `call_api` / Send / Request 的回傳值，需要確認回應結構與回傳碼是否符合 ErisPulse 標準，或排查某個 `retcode` 的含義時對照本文。不需要則跳過。

## 1. 說明  
為什麼會有這個規範？

為了確保各平台發送介面回傳的統一性與 OneBot12 的相容性，ErisPulse 適配器在 API 回應格式上採用了 OneBot12 定義的消息發送回傳結構標準。

但 ErisPulse 的協定有一些特殊性定義：  
- 1. 基礎欄位中，`message_id` 是必須的，但 OneBot12 標準中沒有此欄位  
- 2. 回傳內容中需要添加 `{platform_name}_raw` 欄位，用於存放原始回應資料

## 2. 基礎返回結構  
所有動作回應必須包含以下基礎欄位：

| 欄位名 | 資料類型 | 必選 | 說明 |
|-------|---------|------|------|
| status | string | 是 | 執行狀態，必須是"ok"或"failed" |
| retcode | int64 | 是 | 返回碼，遵循OneBot12返回碼規則 |
| data | any | 是 | 回應資料，成功時包含請求結果，失敗時為null |
| message_id | string | 是 | 消息ID，用於標識消息，沒有則為空字串 |
| message | string | 是 | 錯誤資訊，成功時為空字串 |
| {platform_name}_raw | any | 否 | 原始回應資料 |

可選欄位：
| 欄位名 | 資料類型 | 必選 | 說明 |
|-------|---------|------|------|
| echo | string | 否 | 當請求中包含echo欄位時，原樣返回 |

## 3. 完整欄位規範

### 3.1 通用欄位

#### 成功回應範例
```json
{
    "status": "ok",
    "retcode": 0,
    "data": {
        "message_id": "1234",
        "time": 1632847927.599013
    },
    "message_id": "1234",
    "message": "",
    "echo": "1234",
    "telegram_raw": {...}
}
```

#### 失敗回應範例
```json
{
    "status": "failed",
    "retcode": 10003,
    "data": null,
    "message_id": "",
    "message": "缺少必要參數: user_id",
    "echo": "1234",
    "telegram_raw": {...}
}
```

### 3.2 回傳碼規範

#### 0 成功（OK）
- 0: 成功（OK）

#### 1xxxx 動作請求錯誤（Request Error）
| 錯誤碼 | 錯誤名 | 說明 |
|-------|-------|------|
| 10001 | Bad Request | 無效的動作請求 |
| 10002 | Unsupported Action | 不支援的動作請求 |
| 10003 | Bad Param | 無效的動作請求參數 |
| 10004 | Unsupported Param | 不支援的動作請求參數 |
| 10005 | Unsupported Segment | 不支援的訊息段類型 |
| 10006 | Bad Segment Data | 無效的訊息段參數 |
| 10007 | Unsupported Segment Data | 不支援的訊息段參數 |
| 10101 | Who Am I | 未指定機器人帳號 |
| 10102 | Unknown Self | 未知的機器人帳號 |

#### 2xxxx 動作處理器錯誤（Handler Error）
| 錯誤碼 | 錯誤名 | 說明 |
|-------|-------|------|
| 20001 | Bad Handler | 動作處理器實作錯誤 |
| 20002 | Internal Handler Error | 動作處理器執行時拋出例外 |

#### 3xxxx 動作執行錯誤（Execution Error）
| 錯誤碼範圍 | 錯誤類型 | 說明 |
|-----------|---------|------|
| 31xxx | Database Error | 資料庫錯誤 |
| 32xxx | Filesystem Error | 檔案系統錯誤 |
| 33xxx | Network Error | 網路錯誤 |
| 34xxx | Platform Error | 機器人平台錯誤 |
| 35xxx | Logic Error | 動作邏輯錯誤 |
| 36xxx | I Am Tired | 實現決定罷工 |

#### 保留錯誤段
- 4xxxx、5xxxx: 保留段，不應使用
- 6xxxx～9xxxx: 其他錯誤段，供實現自訂使用

## 4. 實作要求
1. 所有回應必須包含status、retcode、data和message欄位
2. 當請求中包含非空echo欄位時，回應必須包含相同值的echo欄位
3. 回傳碼必須嚴格遵循OneBot12規範
4. 錯誤訊息(message)應當是人類可讀的描述

### 4.1 回應建構助手：`make_response` / `make_error`

轉接器建構標準回應統一用 `BaseAdapter` 上的兩個助手，不必手寫 dict：

```python
# 成功（send / call_api / _do_accept 等所有回傳標準回應的位置）
return self.make_response(
    data=result,                    # 回應資料
    message_id=result.get("message_id", ""),
    raw=result,                     # 平台原始回應 → 自動掛到 {platform}_raw 欄位
)

# 失敗（status 固定 "failed"）
return self.make_error(
    retcode=34100,                  # 預設 34600（SDK Failure）；平台錯誤應傳自訂的 34xxx
    message="平台風控拒絕",
    raw=response,
)
```

| 助手 | 簽名 | 語意 |
|------|------|------|
| `make_response` | `(*, status="ok", retcode=0, data=None, message_id="", message="", raw=None)` | 依標準結構組裝；`raw` 非 `None` 時自動掛 `{platform}_raw` 鍵（平台名取 `self._platform`） |
| `make_error` | `(retcode=34600, message="", raw=None)` | `make_response(status="failed", ...)` 的快捷方式 |

> 手寫等價 dict 亦合法（結構一致即可）；助手的價值是 `{platform}_raw` 的平台名串接與欄位完整性不遺漏。

## 5. 擴充規範

ErisPulse 在 OneBot12 標準回傳結構之上做了以下擴充：

### 5.1 `message_id` 必選欄位

OneBot12 標準中 `message_id` 位於 `data` 物件內部且非強制。ErisPulse 將其提升為頂層**必選**欄位：

- 無法取得 `message_id` 時應設為空字串 `""`
- 確保 `message_id` 始終存在，模組無需做 null 檢查

> **注意區分兩側**：本節的頂層提升僅針對**動作回應**（出站）。入站 message **事件**的 `message_id` 是 OneBot12 基線頂層必選欄位，見[事件轉換標準](event-conversion.md)。

### 5.2 `{platform}_raw` 原始回應欄位

回傳值中應包含 `{platform}_raw` 欄位，存放平台原始回應資料的完整副本：

```json
{
    "status": "ok",
    "retcode": 0,
    "data": {"message_id": "1234", "time": 1632847927},
    "message_id": "1234",
    "message": "",
    "telegram_raw": {
        "ok": true,
        "result": {"message_id": 1234, "date": 1632847927, ...}
    }
}
```

**要求**：
- `{platform}_raw` 必須是原始回應的深層複製，而非參考
- `platform` 必須與轉接器註冊時的平台名稱完全一致（區分大小寫）
- 原始回應中的錯誤訊息也應保留，便於偵錯

### 5.3 框架擴充回傳碼（34xxx 平台錯誤段的低三位自訂）

OneBot12 規範允許實作自訂 `3xxxx` 的低三位。`34xxx` 語意為 **Platform Error**
（機器人平台錯誤，如平台限制導致失敗）。`34xxx` 內部按職責分層使用：

| 低三位段 | 歸屬 | 用途 |
|---------|------|------|
| `340xx` | 轉接器實作 | 請求操作族（Request Not Found / Already Handled / Not Supported / Permission Denied，見 request-action-spec §7） |
| `341xx`～`345xx` | 轉接器實作 | 平台側權限 / 風控 / 帳號限制等錯誤（實作自訂低三位，原始錯誤放 `{platform}_raw`） |
| `346xx` | **ErisPulse 框架（保留）** | 框架自身攔截與通用失敗，轉接器/模組請勿佔用 |
| `347xx`～`349xx` | 轉接器實作 | 其它平台執行錯誤 |

ErisPulse 框架目前使用的 `346xx` 碼：

| 錯誤碼 | 錯誤名 | 說明 |
|-------|-------|------|
| 34600 | SDK Failure | 框架通用失敗（`make_error()` 預設回傳碼） |
| 34601 | Action Denied | 出站動作被作用域停用（`scope.actions`），呼叫未發起，直接回傳該回應 |

> 職責區分：`34601` 是**框架在呼叫前攔截**（模組根本沒資格發起動作）；
> `34004` / `34xxx` 平台碼是**動作已發出但平台拒絕**（如 Bot 無權限、被風控）。
> 模組判斷權限問題時同時檢查這兩種：先看 `34601`（自己模組被 scope 禁），
> 再看 `34xxx`（平台側限制）。

回傳結構為 §2 標準失敗回應：

```json
{
    "status": "failed",
    "retcode": 34601,
    "data": null,
    "message_id": "",
    "message": "action 'send' denied by scope.actions"
}
```

### 5.4 轉接器實作檢查清單

- [ ] 包含 `status`, `retcode`, `data`, `message_id`, `message` 欄位
- [ ] 回傳碼遵循 OneBot12 規範（詳見 §3.2）
- [ ] `message_id` 始終存在（無法取得時為空字串）
- [ ] `{platform}_raw` 包含平台原始回應資料

## 6. 注意事項
- 對於 3xxxx 錯誤碼，低三位可由實作自行定義
- 避免使用保留錯誤段(4xxxx、5xxxx)
- **`34600` / `34601` 為 ErisPulse 框架保留碼**（見 §5.3），適配器/模組避免使用
- 錯誤訊息應當簡潔明瞭，便於除錯

---



### 发送方法规范

# ErisPulse 發送方法規範

> [!TIP]
> **什麼時候需要讀這篇**：當你在適配器中實現 Send 類別——方法命名、媒體參數（URL/路徑/bytes）的形態支援、`Raw_ob12` 反向轉換、合併轉發能力時對照本文。不需要則跳過。

本文件定義了 ErisPulse 適配器中 Send 類別發送方法的命名規範、參數規範和反向轉換要求。

## 0. 關鍵詞約定

本文件中的 **必須（MUST）**、**應當（SHOULD）**、**可以（MAY）** 按以下語義解釋（參照 RFC 2119）：

| 關鍵詞 | 語義 | 違反後果 |
|--------|------|---------|
| **必須** | 強制要求，框架行為/跨平台一致性依賴它 | 適配器視為不符合標準，模組程式碼可能無法運作 |
| **應當** | 強烈建議；除非有充分理由，否則遵循 | 偏離時須在適配器文件中說明原因與替代行為 |
| **可以** | 可選項，按平台能力自行決定 | 無 |

## 1. 標準方法命名

所有發送方法使用 **大駝峰命名法（PascalCase）**，首字母大寫。

### 1.1 標準發送方法

| 方法名 | 說明 | 參數類型 | 實現要求 |
|-------|------|---------|---------|
| `Text` | 發送文字訊息 | `str` | 必須 |
| `Image` | 發送圖片 | `str` \| `bytes` | 必須（基類已內建，見 §6.4） |
| `Voice` | 發送語音 | `str` \| `bytes` | 必須（基類已內建；平台不支援語音時按 §2.1.5 降級） |
| `Video` | 發送影片 | `str` \| `bytes` | 必須（基類已內建；平台不支援影片時按 §2.1.5 降級） |
| `File` | 發送檔案 | `str` \| `bytes`，`filename: str \| None = None` | 必須（基類已內建） |
| `Location` | 發送位置訊息 | `float` (latitude/longitude)，`title: str = ""`，`content: str = ""` | 必須（基類已內建） |
| `At` | @使用者/群組 | `str` (user_id) | 修飾方法，按需 |
| `Face` | 發送表情 | `str` (emoji) | 可以 |
| `Reply` | 回覆訊息 | `str` (message_id) | 修飾方法，按需 |
| `Forward` | 轉發訊息 | `str` (message_id) | 可以 |
| `Markdown` | 發送 Markdown 訊息 | `str` | 可以 |
| `HTML` | 發送 HTML 訊息 | `str` | 可以 |
| `Card` | 發送卡片訊息 | `dict` | 可以 |

> 標準方法（`Text`/`Image`/`Voice`/`Video`/`File`/`Location`）由基類 `SendDSL` 內建並預設委派 `Raw_ob12`，適配器**無需重複實現**即可獲得型別簽名；僅當平台需要特殊邏輯時才覆寫單個方法（見 §6.4）。

### 1.2 鏈式修飾方法

| 方法名 | 說明 | 參數類型 |
|-------|------|---------|
| `At` | @使用者（可多次調用） | `str` (user_id) |
| `AtAll` | @全體成員 | 無 |
| `Reply` | 回覆訊息 | `str` (message_id) |

### 1.3 協定方法

| 方法名 | 說明 | 是否必須 |
|-------|------|---------|
| `Raw_ob12` | 發送 OneBot12 格式訊息段 | 必須 |

**`Raw_ob12` 是必須實現的方法**。這是適配器的核心職責之一：接收 OneBot12 標準訊息段並將其轉換為平台原生 API 調用。`Raw_ob12` 是反向轉換（OneBot12 → 平台）的統一入口，確保模組可以不依賴平台特有方法，直接使用標準訊息段發送訊息。

**未重寫 `Raw_ob12` 時的行為**：基類預設實現會記錄 **error 級別**日誌並回傳標準錯誤回應格式（`status: "failed"`, `retcode: 10002`），提示適配器開發者必須實現此方法。

### 1.4 推薦的擴充命名慣例

適配器如需支援發送非 OneBot12 格式的原始資料（如平台特定 JSON、XML 等），推薦使用以下命名慣例：

| 推薦方法名 | 說明 |
|-----------|------|
| `Raw_json` | 發送任意 JSON 資料 |
| `Raw_xml` | 發送任意 XML 資料 |

**注意**：這些方法**不是**基類提供的預設方法，也不強制要求實現。它們僅作為命名慣例，適配器可根據需要自行定義。如果適配器不支援這些格式，則無需定義。

**訊息建構器（MessageBuilder）**：ErisPulse 提供了 `MessageBuilder` 工具類別，用於方便地建構 OneBot12 訊息段列表，配合 `Raw_ob12` 使用。詳見 [MessageBuilder 詳解](../advanced/message-builder.md)。

## 2. 參數規範詳解

### 2.1 媒體訊息發送協定（`Image` / `Voice` / `Video` / `File`）

本節是媒體發送的**統一協定標準**：模組以同一份程式碼呼叫四個媒體方法，適配器負責把
`file` 參數的各種形態轉換為平台原生上傳/發送行為。

#### 2.1.1 `file` 參數的合法形態

| 形態 | 範例 | 適配器要求 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/image.jpg` | **必須**接受 |
| 本機檔案路徑 | `/path/to/file.jpg`、`C:\path\to\file.jpg` | **必須**接受 |
| 二進位資料 | `b"\x89PNG..."` | **必須**接受 |
| `file://` URI | `file:///path/to/file.jpg` | **應當**接受（可轉為本機路徑處理） |
| Base64 字串 / Data URI | `iVBORw0KGgo=...`、`data:image/png;base64,...` | **應當**接受（與 OneBot12 生態慣例相容） |

> 適配器**必須**在三種必須形態上行為一致——模組無論傳 URL、路徑還是 bytes，
> 收到的都是同一條訊息。平台無法直接使用某形態時（如平台 API 不支援引用外部 URL），
> 由適配器自行下載/讀取後上傳，**不得**要求模組換形態重試。

#### 2.1.2 形態判定順序

適配器實現媒體參數處理時，**應當**按以下順序判定形態：

1. `bytes` 類型 → 直接上傳
2. 字串以 `http://` / `https://` 開頭 → 按 URL 處理（直接引用或下載後上傳，按平台能力）
3. 字串以 `file://` 開頭 → 剝離前綴按本機路徑處理
4. 其餘字串 → 按本機路徑處理（存在則讀取上傳；不存在則回傳標準錯誤回應）

```python
def _resolve_media(self, file: "str | bytes") -> bytes:
    """形態判定與正規化（範例）"""
    if isinstance(file, (bytes, bytearray)):
        return bytes(file)
    if file.startswith(("http://", "https://")):
        return self._download(file)          # 平台不能引用 URL 時下載
    if file.startswith("file://"):
        file = file[len("file://"):]
    with open(file, "rb") as f:              # 本機路徑
        return f.read()
```

#### 2.1.3 `File` 的檔案名稱語義

`File` 方法簽名：`File(file, filename=None)`（`filename` 為可選參數，基類已內建）。

檔案名稱**推導順序**（適配器在未顯式提供 `filename` 時按此生成）：

1. 顯式 `filename` 參數（最高優先）
2. URL 的 basename（如 `https://host/a/b/report.pdf` → `report.pdf`，須剝離 query string）
3. 本機路徑的 basename（如 `/tmp/data/backup.zip` → `backup.zip`）
4. 平台預設生成（如 `file_{timestamp}`；**應當**保留真實副檔名——副檔名影響平台側的
   類型識別與預覽行為）

> `Image` / `Voice` / `Video` 同樣**可以**接受 `filename`（經訊息段 `data.filename` 傳遞），
> 但僅 `File` 的檔案名稱有跨平台語義保證。

#### 2.1.4 平台限制的宣告義務

各平台對媒體的大小上限、格式（MIME）、時長（音訊/影片）等限制不同。適配器**應當**：

- 在適配器文件中宣告支援的媒體類型與限制範圍
- 超限或不支援的輸入回傳**標準錯誤回應**（`status: "failed"`；`retcode` 使用
  `10002` 或平台語義化錯誤碼，`message` 說明原因），**不得**拋出例外中斷模組邏輯

#### 2.1.5 能力降級階梯

平台不支援某個媒體**類型**時，按以下階梯降級（遵循總綱「能力降級不報錯」原則）：

| 情境 | 降級行為 |
|------|---------|
| `Voice` 不支援語音訊息 | **應當**按 `File`（或平台近緣形態）發送；無法表達時回傳 `retcode=10002` |
| `Video` 不支援影片訊息 | 同上 |
| 媒體類型完全不支援（無檔案能力） | 回傳 `retcode=10002`，`message` 註明不支援的資料類型 |
| 形態不支援（如無法處理 base64） | 回傳 `retcode=10002`，**可以**在 `message` 中提示模組改用 URL/bytes |

**禁止**的行為：靜默丟棄（無回傳）、拋出例外、要求模組撰寫平台分支處理。

### 2.2 @使用者參數規範

**方法：** `At`（修飾方法）

**參數：** `user_id` (`str`)

**要求：**
- `user_id` 應為字串類型的使用者識別碼
- 不同平台的 `user_id` 格式可能不同（數字、UUID、字串等）
- 適配器負責將 `user_id` 轉換為平台特定的格式
- 注意需要把真正的發送方法呼叫放在最後的位置

**範例：**
```python
# 單個 @ 使用者
Send.To("group", "g123").At("123456").Text("你好")

# 多個 @ 使用者（鏈式呼叫）
send.To("group", "g123").At("123456").At("789012").Text("大家好")
```

### 2.3 回覆訊息參數規範

**方法：** `Reply`（修飾方法）

**參數：** `message_id` (`str`)

**要求：**
- `message_id` 應為字串類型的訊息識別碼
- 應為之前收到的訊息的 ID
- 某些平台可能不支援回覆功能，適配器應優雅降級

**範例：**
```python
send.To("group", "g123").Reply("msg_123456").Text("收到")
```

### 2.4 合併轉發能力（`MergeForward`，可選）

`MergeForward(nodes)` 是**可選的能力方法**：把多段內容打包為「合併轉發 / 富文本摺疊」形式發送，
由適配器按平台能力決定最佳呈現。與 §1.1 的 `Forward(from_chat_id, message_id)`（轉發**已有**訊息）
語義不同，二者並存。

> **標準背景**：OneBot12 核心標準沒有 node 訊息段，也沒有合併轉發 API——「訊息結點」是 OneBot v11
> 生態（go-cqhttp 擴展）的實現層概念，v12 把這類平台特有能力下放給擴展機制。ErisPulse 的落地方式
> 即擴展機制等價物：**不新增標準訊息段，而是可選能力方法 + `list_sends` 執行時探測**——實現了
> `MergeForward` 的適配器自動獲得能力，未實現的呼叫方自動回退普通文字，模組零改動。

**方法簽名：**

```python
def MergeForward(self, nodes: List[Dict]) -> asyncio.Task:
    """
    發送合併轉發 / 富文本摺疊訊息

    :param nodes: 合併轉發節點陣列（go-cqhttp 擴展的 OneBot v11 節點格式）：
        [
            {
                "type": "node",
                "data": {
                    "user_id": "10000",     # 展示用發送者 id
                    "nickname": "MyBot",     # 展示用發送者暱稱
                    "content": [            # 訊息段陣列，當前為 text 段
                        {"type": "text", "data": {"text": "【1/3】標題\n正文…"}}
                    ],
                },
            },
        ]
    :return: asyncio.Task，await 後回傳標準回應格式
    """
```

**實現要求：**

1. **平台有原生合併轉發**（OneBot11 系）：**必須**呼叫協定端專用端點
   （`send_group_forward_msg` / `send_private_forward_msg`）——NapCat 等實現會拒絕
   `send_msg` 攜帶的 node 段（retcode 1400）；專用端點失敗時**可以**回退 `send_msg` 直發 node 段
2. **平台無原生轉發但有富文本**（雲湖 / Telegram / Kook / Discord / Matrix 等）：
   **應當**將節點渲染為平台的富文本摺疊形態（HTML 摺疊卡 / Card / Embed / blockquote 列表），
   參考樣式與逐適配器任務清單見 `SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`
3. **兩者皆無**：**不得**實現本方法（更不得回傳成功卻把 node 字典當純文字發出）——
   不實現時 `list_sends` 不含 `MergeForward`，呼叫方自動回退普通文字
4. **失敗語義**：回傳標準錯誤回應（`status: "failed"`）或拋出例外均可，呼叫方會回退純文字發送，內容不遺失
5. **不得**在 `MergeForward` 內部再呼叫 `Raw_ob12` 發送同樣的 nodes（OneBot11 的 `Raw_ob12`
   已內建純 node 段自動路由，會形成循環）
6. **出站 node 段解析**（全適配器約定）：各適配器的 `Raw_ob12` 段分發應註冊 `node` 段——
   純 node 列表自動路由到本適配器的合併轉發呈現（有 `MergeForward` 的平台等價於直接呼叫；
   無該方法的平台提取各節點文字以「暱稱: 正文」逐行**原文輸出**）；混合列表中 node 段的文字併入正文。
   任何適配器收到 node 段都不得靜默丟棄。

**平台實現形態（詳見 `SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`）：**

- 原生端點：OneBot11、SnowLuma（三級回退：`send_group/private_forward_msg` 專用端點 → `upload_forward_msg`
  取 resid 發 forward 段 → 直發 node 段；SnowLuma API 全面向 NapCat 對齊，適配器可直接連接 NapCat 後端）
- 摺疊 HTML `<details>` 卡：雲湖（bot/使用者協定）、Email、Sandbox、Allons(Ideaura)
- 白名單 HTML / 引用區塊：Telegram（`<b>`+`<blockquote>`）、Matrix（blockquote 變體，白名單剝離 details/行內樣式）
- 平台卡片：Kook（Card header+section）、Discord（Embed fields）
- 官方 Markdown 引用列表：QQBot（官方 md 無摺疊語法，伺服器端驗證拒絕無效標籤 40034011）
- 不實現（node 段原文輸出降級）：OneBot12（標準無 node 段）、WeCom、Terminal、Webhook、WechatMp

**呼叫方探測範例：**

```python
sends = adapter.list_sends(platform)
if "MergeForward" in sends:
    await adapter.Send.To("group", "123").MergeForward(nodes)
else:
    await adapter.Send.To("group", "123").Text(plain_text)
```

> 參考實現：`ErisPulse-OneBot11Adapter`（專用端點 → `send_msg` 回退）；渲染模板與各適配器任務清單見
> `SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`。

## 3. 平台特有方法命名

**不建議**在 Send 類別中直接添加平台前綴方法。建議使用通用方法名或 `Raw_{協定}` 方法。

**不建議：**
```python
def YunhuForm(self, form_id: str):  # ❌ 不建議
    pass

def TelegramSticker(self, sticker_id: str):  # ❌ 不建議
    pass
```

**建議：**
```python
def Form(self, form_id: str):  # ✅ 通用方法名
    pass

def Sticker(self, sticker_id: str):  # ✅ 通用方法名
    pass

def Raw_ob12(self, message):  # ✅ 發送 OneBot12 格式
    pass
```

**擴展方法要求**：
- 方法名使用 PascalCase，不加平台前綴
- 必須回傳 `asyncio.Task` 物件
- 必須提供完整的類型註解和文件字串
- 參數設計應盡量與標準方法風格一致

## 4. 參數命名規範

| 參數名 | 說明 | 類型 |
|-------|------|------|
| `text` | 文字內容 | `str` |
| `file` | 媒體內容（URL / 路徑 / 二進位，見 §2.1.1） | `str` / `bytes` |
| `filename` | 檔案名稱（`File` 可選，見 §2.1.3） | `str` / `None` |
| `user_id` | 使用者 ID | `str` / `int` |
| `group_id` | 群組 ID | `str` / `int` |
| `message_id` | 訊息 ID | `str` |
| `data` | 資料物件（如卡片資料） | `dict` |

## 5. 回傳值規範

- **發送方法**（如 `Text`, `Image`）：必須回傳 `asyncio.Task` 物件
- **修飾方法**（如 `At`, `Reply`, `AtAll`）：必須回傳 `self` 以支援鏈式呼叫

---

## 6. 反向轉換規範（OneBot12 → 平台）

適配器不僅需要將平台原生事件轉換為 OneBot12 格式（正向轉換），還**必須**提供將 OneBot12 訊息段轉換回平台原生 API 呼叫的能力（反向轉換）。反向轉換的統一入口是 `Raw_ob12` 方法。

### 6.1 轉換模型

```
正向轉換（接收方向）                反向轉換（發送方向）
─────────────────                ─────────────────
平台原生事件                       OneBot12 訊息段列表
    │                                  │
    ▼                                  ▼
Converter.convert()               Send.Raw_ob12()
    │                                  │
    ▼                                  ▼
OneBot12 標準事件                  平台原生 API 呼叫
（含 {platform}_raw）             （返回標準響應格式）
```

**核心對稱性**：正向轉換保留原始資料在 `{platform}_raw` 中，反向轉換接受 OneBot12 標準格式並還原為平台呼叫。

### 6.2 `Raw_ob12` 實現規範

`Raw_ob12` 接收 OneBot12 標準訊息段列表，必須將其轉換為平台原生 API 呼叫。

**方法簽名**：

```python
def Raw_ob12(self, message_segments: List[Dict]) -> asyncio.Task:
    """
    發送 OneBot12 標準訊息段

    :param message_segments: OneBot12 訊息段列表
        [
            {"type": "text", "data": {"text": "Hello"}},
            {"type": "image", "data": {"file": "https://..."}},
            {"type": "mention", "data": {"user_id": "123"}},
        ]
    :return: asyncio.Task，await 後返回標準響應格式
    """
```

**實現要求**：

1. **必須處理所有標準訊息段類型**：至少支援 `text`、`image`、`audio`、`video`、`file`、`mention`、`reply`
2. **必須處理平台擴展訊息段**：對於 `{platform}_xxx` 類型的訊息段，轉換為平台對應的原生呼叫
3. **必須返回標準響應格式**：遵循 [API 響應標準](api-response.md)
4. **不支援的訊息段應跳過並記錄警告**，不應拋出異常導致整條訊息發送失敗

### 6.3 訊息段轉換規則

#### 6.3.1 標準訊息段轉換

適配器必須實現以下標準訊息段的轉換：

| OneBot12 訊息段 | 轉換要求 |
|----------------|---------|
| `text` | 直接使用 `data.text` |
| `image` | `data.file` 按 §2.1 媒體協議處理（三必須形態 + 判定順序） |
| `audio` | 同 image 處理邏輯 |
| `video` | 同 image 處理邏輯 |
| `file` | 同 image 處理邏輯；檔案名按 §2.1.3 推導順序處理 `data.filename` |
| `mention` | 轉換為平台的 @使用者 機制（如 Telegram 的 `entities`，雲湖的 `at_uid`） |
| `reply` | 轉換為平台的回覆引用機制 |
| `face` | 轉換為平台的表情發送機制，不支援則跳過 |
| `location` | 轉換為平台的位置發送機制，不支援則跳過 |

#### 6.3.2 平台擴展訊息段轉換

對於帶平台前綴的訊息段，適配器應識別並轉換：

```python
def _convert_ob12_segments(self, segments: List[Dict]) -> Any:
    """將 OneBot12 訊息段轉換為平台原生格式"""
    platform_prefix = f"{self._platform_name}_"
    
    for segment in segments:
        seg_type = segment["type"]
        seg_data = segment["data"]
        
        if seg_type.startswith(platform_prefix):
            # 平台擴展訊息段 → 平台原生呼叫
            self._handle_platform_segment(seg_type, seg_data)
        elif seg_type in self._standard_segment_handlers:
            # 標準訊息段 → 平台等價操作
            self._standard_segment_handlers[seg_type](seg_data)
        else:
            # 未知訊息段 → 記錄警告並跳過
            logger.warning(f"不支援的訊息段類型: {seg_type}")
```

#### 6.3.3 複合訊息段處理

一條訊息可能包含多個訊息段，適配器需要正確處理複合訊息：

```python
# 模組發送包含文字+圖片+@使用者 的訊息
await send.Raw_ob12([
    {"type": "mention", "data": {"user_id": "123"}},
    {"type": "text", "data": {"text": "你好"}},
    {"type": "image", "data": {"file": "https://example.com/img.jpg"}}
])
```

**處理策略**：
- **優先合併**：如果平台支援在一條訊息中同時包含文字、圖片、@等，應合併發送
- **退而拆分**：如果平台不支援合併，按順序拆分為多條訊息發送
- **保持順序**：訊息段的發送順序應與列表順序一致

### 6.4 `Raw_ob12` 與標準方法的關係

適配器的標準發送方法（`Text`、`Image` 等）**已由 `SendDSL` 基類內置實現並默認委託給 `Raw_ob12`**，適配器子類無需重複實現：

```python
class Send(SendDSL):
    def Raw_ob12(self, message_segments: List[Dict]) -> asyncio.Task:
        """核心實現：OneBot12 訊息段 → 平台 API（必須實現）"""
        return asyncio.create_task(self._send_ob12(message_segments))

    # Text/Image/Voice/Video/File/Location 已從基類繼承，自動委託 Raw_ob12
    # 如需平台特定邏輯，可覆寫單個方法：
    # def Text(self, text: str) -> asyncio.Task:
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

**好處**：
- 轉換邏輯集中在 `Raw_ob12` 一處，減少重複程式碼
- 標準方法和 `Raw_ob12` 行為完全一致
- 模組無論使用 `Text()` 還是 `Raw_ob12()` 都能得到相同結果
- 基類提供類型簽名，IDE 能補全標準方法

### 6.5 實現示例

```python
class YunhuSend(SendDSL):
    """雲湖平台 Send 實現"""
    
    def Raw_ob12(self, message_segments: list) -> asyncio.Task:
        """OneBot12 訊息段 → 雲湖 API 呼叫"""
        return asyncio.create_task(self._do_send(message_segments))
    
    async def _do_send(self, segments: list) -> dict:
        """實際發送邏輯"""
        # 1. 解析修飾器狀態
        at_users = self._at_users or []
        reply_to = self._reply_to
        at_all = self._at_all
        
        # 2. 轉換訊息段
        yunhu_elements = []
        for seg in segments:
            seg_type = seg["type"]
            seg_data = seg["data"]
            
            if seg_type == "text":
                yunhu_elements.append({"type": "text", "content": seg_data["text"]})
            elif seg_type == "image":
                yunhu_elements.append({"type": "image", "url": seg_data["file"]})
            elif seg_type == "mention":
                at_users.append(seg_data["user_id"])
            elif seg_type == "reply":
                reply_to = seg_data["message_id"]
            elif seg_type == "yunhu_form":
                # 平台擴展訊息段
                yunhu_elements.append({"type": "form", "form_id": seg_data["form_id"]})
            else:
                logger.warning(f"雲湖不支援的訊息段: {seg_type}")
        
        # 3. 呼叫雲湖 API
        response = await self._call_yunhu_api(yunhu_elements, at_users, reply_to, at_all)
        
        # 4. 返回標準響應格式
        return {
            "status": "ok" if response["code"] == 0 else "failed",
            "retcode": response["code"],
            "data": {"message_id": response.get("msg_id", ""), "time": int(time.time())},
            "message_id": response.get("msg_id", ""),
            "message": "",
            "yunhu_raw": response
        }
```

---

## 7. 方法發現

模組開發者可以透過 API 查詢適配器支援的發送方法（**不要**在模組中寫死某平台的方法
清單——各適配器的擴展方法隨版本演進，以執行時發現為準）：

```python
from ErisPulse import adapter

# 列出所有發送方法
methods = adapter.list_sends("myplatform")
# ["Batch", "Form", "Image", "Recall", "Sticker", "Text", ...]

# 查看方法詳情
info = adapter.send_info("myplatform", "Form")
# {
#     "name": "Form",
#     "parameters": [{"name": "form_id", "type": "str", ...}],
#     "return_type": "Awaitable[Any]",
#     "docstring": "發送雲湖表單"
# }
```

---

## 9. 適配器開發注意事項

關於如何正確覆寫 `BaseAdapter`、`Send`、`Request` 的 `__init__`，詳見 [適配器開發入門 - `__init__` 注意事項](../developer-guide/adapters/getting-started.md#init-注意事項)。

---

---

## 10. 適配器實現檢查清單

### 發送方法
- [ ] 標準方法（`Text`, `Image` 等）已實現
- [ ] 回傳值均為 `asyncio.Task`
- [ ] 修飾方法（`At`, `Reply`, `AtAll`）回傳 `self`
- [ ] 平台擴展方法使用 PascalCase，無平台前綴
- [ ] 所有方法有完整的類型註解和文件字串

### 媒體發送協定
- [ ] `file` 參數**必須形態**全部支援：HTTP(S) URL / 本機路徑 / `bytes`（見 §2.1.1）
- [ ] 形態判定順序符合 §2.1.2（bytes → URL → `file://` → 路徑）
- [ ] `File` 的檔案名稱推導順序符合 §2.1.3（顯式 `filename` > URL basename > 路徑 basename > 平台預設）
- [ ] 平台的媒體限制（大小 / MIME / 時長）已在適配器文件宣告（§2.1.4）
- [ ] 不支援的媒體類型按 §2.1.5 降級階梯處理：近緣類型降級或回傳 `retcode=10002`，不拋例外、不靜默丟棄

### 合併轉發（可選，見 §2.4）
- [ ] 平台有原生合併轉發時，`MergeForward` 走協定專用端點，失敗回退 `send_msg`（OneBot11 系）
- [ ] 平台無原生轉發但有富文本時，`MergeForward` 渲染為平台摺疊形態（HTML 卡 / Card / Embed / blockquote）
- [ ] 兩者皆無時**不實現** `MergeForward`，不回傳成功卻發出 node 字典純文字
- [ ] `MergeForward` 內部不再呼叫 `Raw_ob12` 轉發同樣 nodes

### 反向轉換
- [ ] `Raw_ob12` **已實現**（必須，不可跳過）
- [ ] `Raw_ob12` 能處理所有標準訊息段（`text`, `image`, `audio`, `video`, `file`, `mention`, `reply`）
- [ ] `Raw_ob12` 能處理平台擴展訊息段（`{platform}_xxx` 類型）
- [ ] 標準發送方法（`Text`, `Image` 等）內部委派給 `Raw_ob12`，而非獨立實現轉換邏輯
- [ ] 不支援的訊息段跳過並記錄警告，不拋出例外
- [ ] 複合訊息段正確處理（合併或按序拆分）

---

## 11. 訊息建構器——適配器側須知

`MessageBuilder` 是 ErisPulse 提供的 OneBot12 訊息段建構工具，供**模組側**建構訊息：
鏈式呼叫（或靜態快速建構）最終產出標準訊息段列表 `[{"type": ..., "data": ...}]`，
由呼叫方直接傳給 `Raw_ob12`。

**適配器側只需知道這一點**：`Raw_ob12` 接收到的就是這份產物——與手寫的訊息段列表
完全同構，按 §6.2 的段分發邏輯處理即可，無需感知它來自 MessageBuilder 還是字面值。

> 完整用法（雙模式機制、全部訊息段方法、`copy()` / `clear()` 工具方法與範例）見
> [MessageBuilder 詳解](../advanced/message-builder.md)，本篇不再重複。

---

## 12. 相關文件

**實作傳送回傳值時的配套對照**：
- [API 回應標準](api-response.md) - 轉接器 API 回應格式標準

**同一轉接器的其他側**：
- [事件轉換標準](event-conversion.md) - 完整的事件轉換規範、擴充命名和訊息段標準
- [會話類型標準](session-types.md) - 會話類型定義和映射關係
- [請求操作規範](request-action-spec.md) - 請求事件欄位要求、Request DSL（approve/reject）及轉接器實作要求



### 请求操作规范

# ErisPulse 請求操作規範

> [!TIP]
> **什麼時候需要讀這篇**：當你的適配器需要處理好友請求/群邀請（轉換請求事件、實現 `accept`/`reject`，含異構端點的請求類型上下文留存），或模組中要用 `event.approve()` / `event.reject()` 審批請求時對照本文。不需要則跳過。

本文件定義了 ErisPulse 適配器中請求事件操作的標準化規範，包括請求事件的欄位要求、Request DSL 的使用方式和適配器實現要求。

## 1. 概述

請求事件（`type: "request"`）是 OneBot12 標準中定義的特殊事件類型，代表需要 Bot 做出決策的請求（如好友請求、群邀請等）。

與訊息事件不同，請求事件需要**雙向互動**：
1. **接收**：適配器將平台原生請求轉換為標準請求事件
2. **回應**：模組透過 `Request` DSL 或 `Event.approve()`/`Event.reject()` 執行操作

```
平台原生請求事件
    │
    ▼
Converter.convert()        ← 適配器實現（正向轉換）
    │
    ▼
標準請求事件 (含 request_id)
    │
    ├─→ 模組處理器 @request.on_friend_request()
    │       │
    │       ├─→ event.approve()     ← 同意請求
    │       └─→ event.reject()      ← 拒絕請求
    │               │
    │               ▼
    │       adapter.Request(request_id).accept()
    │               │
    │               ▼
    │       BaseAdapter.Request.accept()  ← 適配器重寫
    │               │
    │               ▼
    │       平台 API 調用
    │
    └─→ 或直接透過適配器操作
            await adapter.Request("req_id").accept()
```

## 2. 請求事件欄位要求

### 2.1 標準欄位

請求事件除必須包含 OneBot12 標準欄位外，還需包含以下欄位：

| 欄位 | 類型 | 必選 | 說明 |
|------|------|------|------|
| `request_id` | string | **強烈推薦** | 請求識別符，用於同意/拒絕操作 |
| `user_id` | string | 是 | 請求發起者ID |
| `user_nickname` | string | 否 | 請求發起者暱稱 |
| `comment` | string | 否 | 請求附言 |

### 2.2 `request_id` 欄位

`request_id` 是請求操作的核心識別符：

- **用途**：標識一個可操作的請求，供 `Request` DSL 使用
- **生成規則**：
  - 優先使用平台原生的請求標識（如 OneBot11 的 `flag` 欄位、Telegram 的 `chat_invite_link` 等）
  - 如果平台沒有原生請求ID，適配器應生成一個唯一標識（建議格式：`{platform}_{timestamp}_{user_id}`）
- **唯一性**：在同一平台範圍內應保持唯一
- **缺失行為**：當 `request_id` 缺失時，`event.approve()` / `event.reject()` 將拋出 `ValueError`

### 2.3 請求事件範例

```json
{
  "id": "evt_123456",
  "time": 1752241225,
  "type": "request",
  "detail_type": "friend",
  "platform": "onebot11",
  "self": {
    "platform": "onebot11",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "comment": "請加好友",
  "request_id": "flag_abc123",
  "onebot11_raw": {...},
  "onebot11_raw_type": "request"
}
```

## 3. Request DSL

### 3.1 鏈式調用

`Request` 提供與 `Send` 風格一致的鏈式調用介面：

```python
# 基本用法
await adapter.Request("req_id").accept()
await adapter.Request("req_id").reject()

# 指定 Bot 帳號
await adapter.Request("req_id").Using("bot1").accept()

# 附帶備註（透過 kwargs）
await adapter.Request("req_id").accept(comment="歡迎")
await adapter.Request("req_id").reject(comment="暫不添加")

# 組合使用
await adapter.Request("req_id").Using("bot1").accept(comment="歡迎")
```

### 3.2 方法列表

| 方法 | 說明 | 返回值 |
|------|------|--------|
| `Using(account_id)` | 指定執行操作的 Bot 帳號 | `RequestDSL`（支援鏈式調用） |
| `accept(**kwargs)` | 同意請求 | `asyncio.Task`（await 後返回標準回應） |
| `reject(**kwargs)` | 拒絕請求 | `asyncio.Task`（await 後返回標準回應） |

### 3.3 返回值格式

操作返回標準 API 回應格式：

**成功**：
```json
{
    "status": "ok",
    "retcode": 0,
    "data": null,
    "message_id": "",
    "message": ""
}
```

**失敗**：
```json
{
    "status": "failed",
    "retcode": 34001,
    "data": null,
    "message_id": "",
    "message": "請求已過期或不存在"
}
```

**未實現**（適配器未重寫 `_do_accept`/`_do_reject`）：
```json
{
    "status": "failed",
    "retcode": 10002,
    "data": null,
    "message_id": "",
    "message": "平台 MyAdapter 未實現請求操作 (accept)"
}
```

## 4. Event 便捷方法

`Event` 包裝類提供了便捷方法，適合在請求事件處理器中使用：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    # 檢查請求ID
    request_id = event.get_request_id()
    if not request_id:
        print("警告：請求事件缺少 request_id")
        return
    
    # 同意請求
    result = await event.approve()
    
    # 或拒絕請求
    # result = await event.reject(comment="暫不添加好友")
    
    # 檢查結果
    if result.get("status") == "ok":
        print("操作成功")
    else:
        print(f"操作失敗: {result.get('message')}")
```

### 4.1 Event 方法列表

| 方法 | 說明 | 返回值 |
|------|------|--------|
| `get_request_id()` | 獲取請求ID | `str` |
| `approve(comment=None)` | 同意當前請求事件 | 標準回應格式 |
| `reject(comment=None)` | 拒絕當前請求事件 | 標準回應格式 |

## 5. 適配器實現要求

### 5.1 轉換器要求

適配器的轉換器在轉換請求事件時，**必須**正確設置 `request_id` 欄位：

```python
def convert_request_event(self, raw_event: dict) -> dict:
    """轉換平台原生請求事件"""
    return {
        "id": self._generate_event_id(raw_event),
        "time": int(time.time()),
        "type": "request",
        "detail_type": self._map_request_type(raw_event),  # "friend" 或 "group"
        "platform": self._platform_name,
        "self": {
            "platform": self._platform_name,
            "user_id": str(self._bot_id),
        },
        "user_id": str(raw_event.get("user_id", "")),
        "user_nickname": raw_event.get("nickname", ""),
        "comment": raw_event.get("message", ""),
        "request_id": self._extract_request_id(raw_event),  # ← 關鍵欄位
        f"{self._platform_name}_raw": raw_event,
        f"{self._platform_name}_raw_type": raw_event.get("type", ""),
    }

def _extract_request_id(self, raw_event: dict) -> str:
    """
    從平台原生事件提取請求ID
    
    優先使用平台原生的請求標識，若無則生成唯一ID
    """
    # 優先使用平台原生ID
    if flag := raw_event.get("flag"):
        return str(flag)
    if request_key := raw_event.get("request_key"):
        return str(request_key)
    
    # 兜底：生成唯一ID
    import hashlib
    raw = f"{self._platform_name}_{raw_event.get('user_id')}_{raw_event.get('timestamp')}"
    return hashlib.md5(raw.encode()).hexdigest()
```

### 5.2 Request 內部類實現

基類的 `accept()` / `reject()` 是公開入口：內建 scope 授權閘口（`scope.actions.<owner>.request`，禁用時直接返回 34601 拒絕回應）與任務包裝，**適配器不要重寫公開入口**——重寫會繞過授權閘口。適配器重寫 `_do_accept` / `_do_reject`（非同步方法，直接返回標準回應 dict）。

> **多帳戶提醒**：`_do_accept` / `_do_reject` 內是適配器自己調 `call_api`，帳戶不會自動注入——帳戶經 `self.request_context.get("account_id")` 獲取（`Using()` 顯式指定 > 事件鏈自動綁定，與 Send 的 `send_context` 同口徑），並作為 `account_id` 參數傳給 `call_api`，否則多帳戶部署下會落到預設帳戶。

```python
from ErisPulse.Core import BaseAdapter, RequestDSL

class MyAdapter(BaseAdapter):
    
    class Request(RequestDSL):
        """MyPlatform 請求操作實現"""
        
        async def _do_accept(self, **kwargs) -> dict:
            """
            同意請求
            
            :param kwargs: 擴充參數，如 comment="備註"
            :return: 標準回應格式 dict
            """
            try:
                result = await self._adapter.call_api(
                    endpoint="/set_request",
                    request_id=self._request_id,
                    account_id=self.request_context.get("account_id"),
                    approve=True,
                    **kwargs,
                )
                return {
                    "status": "ok" if result.get("code") == 0 else "failed",
                    "retcode": result.get("code", 0),
                    "data": None,
                    "message_id": "",
                    "message": result.get("message", ""),
                }
            except Exception as e:
                return {
                    "status": "failed",
                    "retcode": 34001,
                    "data": None,
                    "message_id": "",
                    "message": f"請求操作失敗: {e}",
                }
        
        async def _do_reject(self, **kwargs) -> dict:
            """拒絕請求（與 _do_accept 同構：approve=False）"""
```

### 5.3 請求類型上下文留存（異構端點適配器必須）

#### 5.3.1 契約缺口

`Request` DSL 是無狀態句柄：調用方只持 `request_id`（[§3](#3-request-dsl)），請求類型不在調用參數裡。而不少平台的同意/拒絕端點是**異構**的——以 OneBot11 系為例：

| 請求類型 | 端點 |
|---|---|
| 好友添加 | `set_friend_add_request(flag, approve)` |
| 群申請 / 群邀請 | `set_group_add_request(flag, sub_type, approve)`，`sub_type ∈ {"add", "invite"}` |

調用方只知道 `request_id`，端點選擇卻需要類型。這段上下文只可能由適配器補齊：請求事件本就是適配器接收並轉換的（類型資訊在轉換時就在手上），且一個 `request_id` 對應的請求類型不會變。適配器若不自行留存，只能猜測端點或依賴調用方傳非標準參數——典型故障形態是**群邀請被送進好友端點**，flag 被協議端按 user_id 解析而報錯。

#### 5.3.2 規範要求

平台端點異構（同意/拒絕需要按請求類型路由）的適配器，`accept` / `reject` 實現必須滿足：

1. **事件側留存**：適配器收到請求事件的入口處，把 `request_id → {請求類型, sub_type, group_id, 帳戶}` 寫入實例內快取（統一欄位見 §5.3.3），並順手清理過期條目
2. **操作側路由**：`_do_accept` / `_do_reject` 內的端點選擇順序為 **kwargs 顯式傳參 > 快取 > 回退預設端點並記 WARNING**——類型未知必須打日誌（可觀測），不得靜默選端點
3. **kwargs 保留名**：顯式覆蓋參數統一命名 `request_type` / `sub_type` / `group_id`（無底線前綴、跨適配器同名同義）；不使用 `_request_type` 一類私有約定名（標準調用方不會傳）
4. **帳戶讀取與歸屬校驗**：操作帳戶統一經基類屬性 `self.request_context.get("account_id")` 獲取（`Using()` 顯式指定 > 事件鏈自動綁定，與 Send 的 `send_context` 同口徑）；留存條目的事件到達帳戶作為事件鏈缺失時的兜底（如輪詢合成事件、跨重啟重建）。**帳戶無法解析到具體帳戶實例時必須快速失敗**（返回 34005），不得靜默回退預設帳戶——回退會把操作打到錯誤連線（flag 在預設帳戶會話不存在，平台報 invalid，多帳戶下表現為「只有第一個帳戶能操作」）
5. **預設持久化**：留存介質預設為框架統一儲存（`self.sdk.storage`）**單鍵整快照**——請求為低頻批覆類事件，事件到達時即寫透（庫內足跡恆為 1 個鍵）；啟動時一次載入回記憶體，執行時讀路徑零開銷；儲存不可用時降級僅記憶體（WARNING），不阻斷事件流
6. **處理後清理**：操作提交成功後刪除該 `request_id` 條目並同步寫透快照

單一請求端點的平台（如統一 `/set_request`）無需留存，透傳即可。本節是適配器實現口徑，`Request` DSL 契約不受影響。

#### 5.3.3 統一條目欄位（介質無關）

上下文條目按以下統一欄位形狀留存。**欄位形狀是互操作契約**：記憶體 dict、KV value、ORM 行均按同一形狀落存，後續跨適配器聚合或遷移時形狀一致；儲存介質自選，不因介質改變欄位語義。

| 欄位 | 類型 | 必含 | 語義與來源 |
|---|---|---|---|
| `request_type` | `str` | 是 | 請求類型，取自事件 `detail_type`（`"friend"` / `"group"`） |
| `sub_type` | `str \| None` | 群請求必含 | 群請求子類型 `"add"` / `"invite"`，取自平台原生事件（OB11 系 `sub_type`） |
| `group_id` | `str \| None` | 群請求必含 | 目標群 ID，取自平台原生事件 |
| `account` | `str \| None` | 多帳戶必含 | 事件到達帳戶，取自事件 `self.user_id` |
| `ts` | `float` | 是 | 事件到達 Unix 時間戳（秒），TTL 判定基準 |

條目一致性規則：

- **一一對應**：一個 `request_id` 至多對應一個條目；同 `request_id` 的重複事件覆蓋寫入（冪等）
- **處理後刪除**：操作提交成功即刪除條目
- **TTL**：以 `ts` 為基準，建議 1 小時級（覆蓋平台側請求有效期）；過期視同未留存，走回退預設端點 + WARNING
- **鍵名（KV 持久化時）**：`{適配器配置鍵}:request_ctx:{request_id}`，避免跨適配器衝突

#### 5.3.4 參考實現（統一儲存單鍵快照，預設）

留存介質**預設為框架統一儲存**（`self.sdk.storage`）：請求事件是批覆類低頻事件（好友/群請求，非訊息流），**事件到達時即寫透**不會造成寫入壓力。儲存形式為**單鍵整快照**——整個上下文字典作為一個鍵一次寫入（庫內足跡恆為 1 個鍵，隨處理自動收斂），不做逐 flag 分鍵。重啟後啟動時一次載入回記憶體，執行時讀路徑零開銷。

```python
import time

from ErisPulse.Core import BaseAdapter, RequestDSL


class MyAdapter(BaseAdapter):
    """請求端點異構平台（好友與群請求分端點）"""

    _REQ_CTX_TTL = 86400   # 留存秒數（覆蓋平台側 flag 有效期，重啟不丟）
    _REQ_CTX_MAX = 512     # 條目容量上限

    def __init__(self, sdk=None):
        super().__init__(sdk)
        self._request_ctx: dict[str, dict] = {}   # request_id → 請求上下文（記憶體態）
        self._ctx_key = f"{self._get_config_key()}:request_ctx"   # 單鍵整快照

    async def start(self):
        # 啟動載入（重啟後仍可審批）；儲存不可用按冷啟動處理
        try:
            loaded = self.sdk.storage.get(self._ctx_key, {}) or {}
            now = time.time()
            self._request_ctx = {k: v for k, v in loaded.items()
                                 if now - v.get("ts", 0) <= self._REQ_CTX_TTL}
        except Exception as e:
            self.logger.warning(f"請求上下文載入失敗（按冷啟動處理）: {e}")
            self._request_ctx = {}

    def _persist_ctx(self) -> None:
        """單鍵整快照寫透（儲存不可用時降級僅記憶體，不阻斷事件流）"""
        try:
            self.sdk.storage.set(self._ctx_key, self._request_ctx)
        except Exception as e:
            self.logger.warning(f"請求上下文寫透失敗（降級僅記憶體）: {e}")

    def remember_request(self, request_id: str, *, request_type: str,
                         sub_type: str | None = None, group_id: str | None = None,
                         account: str | None = None) -> None:
        """事件側留存請求上下文（適配器收到請求事件的入口處調用）"""
        now = time.time()
        expired = [k for k, c in self._request_ctx.items() if now - c["ts"] > self._REQ_CTX_TTL]
        for k in expired:
            self._request_ctx.pop(k)
        while len(self._request_ctx) >= self._REQ_CTX_MAX:
            self._request_ctx.pop(min(self._request_ctx, key=lambda k: self._request_ctx[k]["ts"]))
        self._request_ctx[request_id] = {
            "request_type": request_type,   # "friend" / "group"
            "sub_type": sub_type,           # 群請求子類型："add" / "invite"
            "group_id": group_id,
            "account": account,             # 事件到達帳戶（事件的 self.user_id / 代位帳戶名）
            "ts": now,
        }
        self._persist_ctx()

    class Request(RequestDSL):
        """端點路由：kwargs 顯式傳參 > 快取 > 回退預設端點 + WARNING"""

        def _route(self, **kwargs) -> dict:
            ctx = {k: kwargs[k] for k in ("request_type", "sub_type", "group_id") if kwargs.get(k)}
            cached = self._adapter._request_ctx.get(self._request_id, {})
            if not ctx.get("request_type"):
                ctx.update({k: v for k, v in cached.items()
                            if k in ("request_type", "sub_type", "group_id") and v})
                ctx.setdefault("account", cached.get("account"))
            if not ctx.get("request_type"):
                self._adapter.logger.warning(f"請求 {self._request_id} 類型未知，按好友端點回退")
                ctx["request_type"] = "friend"
            return ctx

        def _resolve_or_fail(self, account):
            """
            審批帳戶歸屬校驗：解析失敗快速失敗（34005），不回退預設帳戶。

            回退預設帳戶會把操作打到錯誤連線上（flag 在該帳戶會話不存在，
            平台報 invalid，表現為「只有第一個帳戶能操作」的玄學故障）。
            """
            if not account:
                return None, None            # 無任何帳戶資訊時維持預設帳戶語義
            name, inst = self._adapter._resolve_account(account)
            hit = str(account) == str(name) or str(account) == str(getattr(inst, "bot_id", "") or "")
            if not hit:
                self._adapter.logger.warning(
                    f"請求 {self._request_id} 的帳戶 {account} 無法解析，拒絕回退預設帳戶")
                return None, "34005"
            return (name, inst), None

        async def _do_accept(self, **kwargs) -> dict:
            """同意請求；kwargs 類型路由可用 request_type / sub_type / group_id 顯式覆蓋"""
            return await self._do_action(approve=True, **kwargs)

        async def _do_reject(self, **kwargs) -> dict:
            """拒絕請求（與 _do_accept 同構：approve=False）"""
            return await self._do_action(approve=False, **kwargs)

        async def _do_action(self, approve: bool, **kwargs) -> dict:
            ctx = self._route(**kwargs)
            account = self.request_context.get("account_id") or ctx.get("account")
            resolved, fail = self._resolve_or_fail(account)
            if fail:
                return {
                    "status": "failed", "retcode": 34005, "data": None,
                    "message_id": "", "message": f"請求帳戶 {account} 無法解析到帳戶實例",
                }
            try:
                if ctx["request_type"] == "group":
                    result = await self._adapter.call_api(
                        endpoint="/set_group_add_request",
                        flag=self._request_id,
                        sub_type=ctx.get("sub_type") or "add",
                        approve=approve,
                        account_id=account,
                    )
                else:
                    result = await self._adapter.call_api(
                        endpoint="/set_friend_add_request",
                        flag=self._request_id,
                        approve=approve,
                        account_id=account,
                    )
                response = {
                    "status": "ok" if result.get("code") == 0 else "failed",
                    "retcode": result.get("code", 0),
                    "data": None,
                    "message_id": "",
                    "message": result.get("message", ""),
                }
            except Exception as e:
                response = {
                    "status": "failed", "retcode": 34001, "data": None,
                    "message_id": "", "message": f"請求操作失敗: {e}",
                }
            if response["status"] == "ok":
                self._adapter._request_ctx.pop(self._request_id, None)   # 處理後清理
                self._adapter._persist_ctx()
            return response
```

#### 5.3.5 邊界與降級

**降級語義**：統一儲存不可用（連線失敗冷卻期 fast-fail）時寫透降級為僅記憶體（WARNING 可觀測），事件照常分發；重啟後條目丟失走「類型未知回退 + WARNING」路徑。

**等價介質**：內建 ORM（`request_id` 主鍵建表，見 [資料模型層](../developer-guide/orm.md)）語義等價，適配器可按需選用；不引入額外檔案或新依賴。

**多實例邊界**：本規範不覆蓋多進程實例協同——ErisPulse 為單進程多 bot 模型（多帳戶同進程，請求與其所屬帳戶天然同側），統一儲存即滿足重啟語義；跨實例共享（多進程分攤帳戶）需要時再行立項。

### 5.4 平台不支援請求操作

如果平台本身不支援好友請求/群邀請操作（如某些平台自動處理請求），適配器可以：

1. **不重寫 `Request` 內部類**：使用基類預設實現，調用 `accept()`/`reject()` 時返回 `retcode=10002`
2. **在轉換時跳過 `request_id`**：不生成 `request_id`，讓 `event.approve()` 拋出 `ValueError`
3. **記錄日誌**：在 `_do_accept` / `_do_reject` 中記錄警告並返回適當錯誤碼

### 5.5 總結：Send 與 Request 並行

適配器有兩個並行的 DSL 內部類，各司其職：

```
BaseAdapter
├── Send(SendDSL)     ← 訊息發送
│   ├── Raw_ob12()    ← 必須實現
│   ├── Text()        ← 推薦實現
│   └── Image()       ← 按需實現
│
└── Request(RequestDSL) ← 請求操作
    ├── accept()        ← 公開入口（scope 閘口 + 任務包裝，勿重寫）
    ├── reject()        ← 公開入口（同上）
    ├── _do_accept()    ← 按需重寫
    └── _do_reject()    ← 按需重寫
```

### 5.6 適配器 `__init__` 注意事項

重寫 `Request` 內部類的 `__init__` 時，必須透傳參數並調用 `super().__init__()`，詳見 [適配器開發入門 - `__init__` 注意事項](../developer-guide/adapters/getting-started.md#init-注意事項)（`Request` 同理，參數為 `adapter, request_id, account_id`）。

## 6. 適配器實現檢查清單

### 基礎要求
- [ ] 若重寫了 `__init__`，已調用 `super().__init__()`（確保 Send / Request 工廠初始化）

### 請求事件轉換
- [ ] 請求事件包含 `request_id` 欄位（強烈推薦）
- [ ] `detail_type` 正確映射為 `"friend"` 或 `"group"`
- [ ] 保留平台原始資料在 `{platform}_raw` 欄位中
- [ ] `request_id` 生成規則有文件說明

### 請求操作
- [ ] `Request` 內部類已實現（如平台支援請求操作）
- [ ] `_do_accept()` / `_do_reject()` 已重寫（公開入口 `accept()` / `reject()` 勿重寫——繞過 scope 授權閘口）
- [ ] 操作返回標準 API 回應格式
- [ ] 不支援的操作返回 `retcode=10002`
- [ ] 網路錯誤返回 `retcode=33xxx`（遵循 API 回應標準）

### 請求類型上下文留存（異構端點平台，見 §5.3）
- [ ] 請求事件入口已留存 `request_id → {請求類型, sub_type, group_id, 帳戶}` 上下文
- [ ] 條目欄位與 §5.3.3 統一欄位表一致（含 `ts` 時間戳；`request_id` 一一對應、處理後刪除）
- [ ] `accept` / `reject` 端點路由順序為 kwargs 顯式傳參 > 快取 > 回退預設端點 + WARNING
- [ ] 類型覆蓋參數使用保留名 `request_type` / `sub_type` / `group_id`（無 `_request_type` 一類私有約定名）
- [ ] 快取有 TTL 與容量上限，操作提交成功後清理對應條目
- [ ] 多帳戶：操作帳戶經 `self.request_context.get("account_id")` 讀取（`Using()` > 事件鏈兜底），留存帳戶作事件鏈缺失時兜底
- [ ] 審批帳戶解析失敗快速失敗（34005），不回退預設帳戶
- [ ] 預設統一儲存單鍵快照：啟動載入、事件到達/處理後寫透、儲存不可用降級僅記憶體

## 7. 錯誤碼擴展

請求操作相關的**適配器實現層**推薦錯誤碼（遵循 [API 回應標準](api-response.md) §3.2，
落在 `34xxx` 平台錯誤段的低三位自定義）：

| 錯誤碼 | 錯誤名 | 說明 |
|-------|-------|------|
| 34001 | Request Not Found | 請求不存在或已過期 |
| 34002 | Request Already Handled | 請求已被處理 |
| 34003 | Request Not Supported | 平台不支援該類型的請求操作 |
| 34004 | Permission Denied | Bot 無權處理此請求（平台返回） |
| 34005 | Request Account Unresolved | 請求所屬帳戶無法解析到帳戶實例（快速失敗，不回退預設帳戶） |

> **與框架碼的邊界**：以上 `340xx` 是**平台/適配器**返回的請求處理失敗；
> ErisPulse 框架在 `scope.actions` 禁用某模組的 request 動作時，**在調用適配器之前**
> 直接返回 `34601`（Action Denied，見 [API 回應標準 §5.3](api-response.md#53-框架擴展返回碼34xxx-平台錯誤段的低三位自定義)），
> 兩者互不替代：先過 `34601` 框架閘口，再落到平台層 `340xx` 錯誤。

## 8. 相關文件

**實現請求操作時配套對照**：
- [事件轉換標準](event-conversion.md) - 完整的事件轉換規範（含 `request_id` 欄位要求）
- [API 回應標準](api-response.md) - 適配器 API 回應格式標準（操作返回值與錯誤碼）
- [儲存後端](../advanced/storage-backends.md) - 需要跨重啟留存請求上下文時的統一 KV 儲存

**同一適配器的其它 DSL**：
- [發送方法規範](send-method-spec.md) - Send 類的方法命名和參數規範
- [會話類型標準](session-types.md) - 會話類型定義和映射關係



### API 动作标准

# ErisPulse API 動作標準

> [!TIP]
> **什麼時候需要讀這篇**：當你在適配器中實作 Api DSL 標準動作（get_user_info / delete_message 等），或在模組中跨平台調用這些標準動作、需要確認參數與 data 字段時對照本文。不需要則跳過。

本文檔定義 ErisPulse 适配器中 **OneBot12 標準 API 動作**的統一接口規範，使模組開發者可以面向標準接口編程，由适配器負責映射到平台原生 API。

> **覆蓋範圍**：OneBot12 標準動作中，`ApiDSL` 提供用戶 / 群組 / 頻道（Guild）/
> 消息管理 / 元（Meta）常規接口的強類型方法（`send_message` 由
> `SendDSL.Raw_ob12` 承擔）。文件資源動作（upload_file / get_file）框架預設可用，見 §3.5。
> 平台擴展動作經 `Api.call("prefix.action", ...)` 調用。
> 規範中的 31 個動作均有 SDK 調用入口：用戶 3、群組 6、頻道 12、消息 2、文件 4、元動作 4；
> 兩個分片動作按階段拆成 Python 方法。入口存在不代表具體适配器支持，必須核對實際實現與 `get_supported_actions`。

## 1. 設計背景

ErisPulse 以 OneBot12 為消息、事件和動作的協議基線，並提供框架便利接口與擴展；各适配器的實際覆蓋需要分別驗證，不能由 SDK 存在方法推斷為全面兼容。

`ApiDSL` 通過提供強類型的標準動作方法，解決這一問題：

```
模組代碼（跨平台統一）             适配器實現（平台特定）
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  适配器 call_api / 覆蓋
adapter.Api.get_group_list()      →  适配器 call_api / 覆蓋
adapter.Api.delete_message("id")  →  适配器 call_api / 覆蓋
```

## 2. 三層 DSL 並行結構

ErisPulse 适配器有三個並行的 DSL 內部類，各司其職：

```
BaseAdapter
├── Send(SendDSL)       ← 消息發送（Text/Image/Raw_ob12）
├── Request(RequestDSL)  ← 請求操作（accept/reject）
└── Api(ApiDSL)          ← 標準 API 動作（用戶/群組/頻道/消息管理/文件/元）★
```

| DSL | 職責 | 方法風格 | 回傳值 |
|-----|------|---------|--------|
| `Send` | 發送消息 | 串鏈 + `asyncio.Task` | 標準回應 |
| `Request` | 處理請求事件 | `asyncio.Task` | 標準回應 |
| `Api` | 查詢/管理操作 | `async` 方法 | 標準回應 |

## 3. 標準動作列表

### 3.1 用戶相關

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | 無 | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | 無 | `list[get_user_info 回應]` |

### 3.2 群組相關

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | 無 | `list[get_group_info 回應]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info 回應]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | 無 |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | 無 |

### 3.3 消息管理

| 方法 | OB12 動作 | 參數 | 說明 |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | 撤回/刪除消息 |

> **發送消息**（`send_message`）由 `SendDSL` 的 `Raw_ob12` 處理，不在 `ApiDSL` 中重複。

### 3.4 頻道（Guild）相關

OneBot12 頻道體系分兩級：**頻道（guild）** 與 **子頻道（channel）**。

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `get_guild_info(guild_id)` | `get_guild_info` | `guild_id: str` | `guild_id`, `guild_name` |
| `get_guild_list()` | `get_guild_list` | 無 | `list[get_guild_info 回應]` |
| `set_guild_name(guild_id, guild_name)` | `set_guild_name` | `guild_id: str`, `guild_name: str` | 無 |
| `get_guild_member_info(guild_id, user_id)` | `get_guild_member_info` | `guild_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_guild_member_list(guild_id)` | `get_guild_member_list` | `guild_id: str` | `list[get_guild_member_info 回應]` |
| `leave_guild(guild_id)` | `leave_guild` | `guild_id: str` | 無 |
| `get_channel_info(guild_id, channel_id)` | `get_channel_info` | `guild_id: str`, `channel_id: str` | `channel_id`, `channel_name` |
| `get_channel_list(guild_id, *, joined_only)` | `get_channel_list` | `guild_id: str`, `joined_only: bool=false` | `list[get_channel_info 回應]` |
| `set_channel_name(guild_id, channel_id, channel_name)` | `set_channel_name` | `guild_id`, `channel_id`, `channel_name` | 無 |
| `get_channel_member_info(guild_id, channel_id, user_id)` | `get_channel_member_info` | `guild_id`, `channel_id`, `user_id` | `user_id`, `user_name`, `user_displayname` |
| `get_channel_member_list(guild_id, channel_id)` | `get_channel_member_list` | `guild_id`, `channel_id` | `list[get_channel_member_info 回應]` |
| `leave_channel(guild_id, channel_id)` | `leave_channel` | `guild_id`, `channel_id` | 無 |

> 頻道體系與群組（group）彼此獨立：Discord / QQ 頻道 / Kook 等平台實現頻道接口，
> 傳統 QQ / 微信實現群組接口，兩者可同時存在或僅其一。

### 3.5 文件資源操作

> [!TIP]
> **框架預設可用**：`upload_file` / `get_file` 先透傳适配器；适配器回傳 `10002 Unsupported Action` 時由框架預設文件後端（`sdk.file`，內建 local 後端）兜底，零配置收 / 取閉環，無需能力聲明標記。
> 适配器原生實現回傳成功時照舊透傳，行為不變。
> 框架簽發的 `file_id` 形如 `ep:<sha256>`（內容尋址，同內容同 id）；`ep:` 前綴的 id 無論當前适配器是誰都由框架解析。平台原生 id 不帶前綴，必須交給產生該引用的适配器解析，不能僅憑消息段裡存在這個字段，就認定當前适配器可以下載或跨帳戶復用該資源。
> 适配器對非 `ep:` id 不支持時回傳 `10002 Unsupported Action`（框架不兜底平台 id）；動作已實現但不支持所請求的獲取方式時，按規範回傳 `10004 Unsupported Param`，不要回傳不可訪問的 URL 或路徑（框架 local 後端支持 `path` / `data`，不產出 URL）。
> 配置節 `[ErisPulse.file]`：`enabled`（預設 true，false 時回到适配器透傳）/ `dir` / `quota_mb` / `max_file_mb`（預設 64.0，單文件大小上限 MB，0 = 不限，超限拒絕存儲）/ `ttl_hours` / `cleanup_interval`（預設 3600 秒，0 = 關閉周期清理）/ `inbound_pin`（預設 false，true 時事件構造即後台預取入站媒體段並存入框架文件後端、簽發 `ep:` file_id）。
>
> `SendDSL.File(file, filename)` 仍是 URL / 路徑 / 字節的直傳便利入口（見[發送方法規範](send-method-spec.md)），不等同於 `upload_file` 已完成資源登記。

整包傳輸（小文件）：

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256`（框架預設後端）, `url`/`path`/`data` |

`get_file` 的 `type` 缺省時按來源對齊：框架 `ep:` id 預設 `data`，平台原生 id 預設 `url`；顯式 `type="url"` 解析 `ep:` 仍回傳 `10004`。

`upload_file` 的 `type` 參數：
- `"url"`：通過 URL 上傳（需提供 `url`）
- `"path"`：通過本地路徑上傳（需提供 `path`）
- `"data"`：通過二進制數據上傳（需提供 `data`）

#### 3.5.1 分片傳輸（大文件）

OneBot12 的 `upload_file_fragmented` / `get_file_fragmented` 按 `stage` 區分階段。
`ApiDSL` 將同一動作的三/兩階段拆分為獨立方法（`offset` 為字節偏移，`data` 在 JSON 中為 Base64）；
适配器需要實際實現或委託支持這些動作的後端，不能因 SDK 有階段方法就聲明已經支持：

**分片上傳三步**：`prepare` → `transfer`（循環逐片）→ `finish`

| 方法 | 對應 stage | 參數 | data 回傳 |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id`（傳輸期用） |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | 無 |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str`（整文件校驗） | `file_id` |

```python
total = os.path.getsize(path)
r = await adapter.Api.upload_file_fragmented_prepare(os.path.basename(path), total)
fid = r["data"]["file_id"]
offset = 0
with open(path, "rb") as f:
    while chunk := f.read(65536):
        await adapter.Api.upload_file_fragmented_transfer(fid, offset, chunk)
        offset += len(chunk)
sha256 = hashlib.sha256(open(path, "rb").read()).hexdigest()
await adapter.Api.upload_file_fragmented_finish(fid, sha256)
```

**分片下載兩步**：`prepare` → `transfer`（循環取片）

| 方法 | 對應 stage | 參數 | data 回傳 |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data`（本次分片字節） |

#### 3.5.2 平台資源動作與消息附件的邊界

兩個層不混用：

- **平台資源動作**（`upload_file` / `get_file` / 分片）只在平台有資源登記表時成立：QQBot `file_info`、Kook 資源 url、微信公眾號 / 企業微信 `media_id`、Matrix `mxc://`、Yunhu `fileKey`。無登記表平台（Discord、Email、Minecraft、Terminal、Sandbox、Webhook）回傳 `10002` 屬語義正確，不是能力缺失。
- **消息附件**（媒體段）每個平台都有，形態各異：URL、multipart、`media_id`、`mxc://`、`file_path`、MIME base64、`base64://`。這一層由框架內部 file 模型統一：
  - 入站：`event.get_files()` / `event.get_file()` 把任一形態解析為 bytes 並經 `sdk.file.store` 鑄 `ep:`（內容尋址去重，配額 / TTL / `max_file_mb` 治理）；`source_file_id` 保留平台原值。段內 URL 僅作 source 元數據——URL 會過期、需鑑權頭或不可外鏈，不作主存儲。
  - 平台 id 解析失敗但段內帶 http(s) URL 時，回退下載該 URL（Discord 等 CDN 直鏈場景）。
  - 出站：業務給 `ep:` / url / path / bytes，适配器轉換器映射平台形態；無登記表平台直接內嵌 bytes（如 Email MIME 附件）。
- 無文件模型平台的附件不經過 upload / get-id 流程，仍完整收發；`10002` 不代表附件能力缺失。

### 3.6 元（Meta）動作

元動作不針對具體帳戶，無需 `Using()` 指定 Bot。

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | 事件對象數組（不含元事件） |
| `get_supported_actions()` | `get_supported_actions` | 無 | `list[str]` 支持的動作名 |
| `get_status()` | `get_status` | 無 | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | 無 | `impl`, `version`, `onebot_version` |

### 3.7 通用擴展動作

| 方法 | 說明 |
|------|------|
| `call(action, **params)` | 平台擴展動作的逃生艙，遵循 OB12 擴展命名規則 `{prefix}.{action}` |

## 4. 使用方式

### 4.1 基本調用

```python
from ErisPulse import adapter

# 獲取用戶信息（跨平台統一）
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"用戶名: {user_name}")

# 獲取群列表
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# 撤回消息
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 指定 Bot 帳號（多帳戶模式）

```python
# 使用指定 Bot 帳號執行操作
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 平台擴展動作

```python
# 調用平台特有的擴展動作（建議使用 {prefix}.{action} 命名）
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 在事件處理器中使用

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # 獲取發送者詳細信息
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"你好，{user_name}！")
```

## 5. 适配器實現

### 5.1 預設行為（零配置）

`ApiDSL` 的預設實現將標準動作名作為 `endpoint` 直接傳遞給 `adapter.call_api()`：

```python
# ApiDSL 預設實現等價於：
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **帳戶字段**：框架按适配器 `call_api` 的實際消費方式自動適配帳戶綁定（標準名 `account_id`；舊名 `_account_id` 自動改寫；函數體 `params.pop` 同樣識別），未消費時剔除該字段避免洩漏進平台參數並提示一次——消費形態詳見 [适配器開發 - 帳戶解析](../developer-guide/adapters/core-concepts.md#帳戶解析)。

**適用場景**：當适配器的底層後端自身即遵循 OneBot12 標準動作協議時，
`call_api` 天然支持標準動作名（如直接對接遵循該協議的服務端）。

### 5.2 覆蓋標準方法（映射到平台原生 API）

适配器可覆蓋單個標準方法，將其映射到平台原生 API：

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform 標準 API 動作實現"""

        async def get_user_info(self, user_id: str) -> dict:
            # 映射到平台原生 API
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # 平台側錯誤：用 341xx～345xx 段自定義低三位（346xx 為框架保留，勿佔用）
                return self._adapter.make_error(retcode=34400, message="用戶不存在")

            user = raw["data"]
            return self._adapter.make_response(
                data={
                    "user_id": str(user["id"]),
                    "user_name": user.get("nick", ""),
                    "user_displayname": user.get("display_name", ""),
                    "user_remark": user.get("remark", ""),
                },
                raw=raw,
            )

        async def get_friend_list(self) -> dict:
            raw = await self._adapter._request("GET", "/friends")
            friends = [
                {
                    "user_id": str(u["id"]),
                    "user_name": u.get("nick", ""),
                    "user_displayname": u.get("display_name", ""),
                    "user_remark": u.get("remark", ""),
                }
                for u in raw.get("data", [])
            ]
            return self._adapter.make_response(data=friends, raw=raw)
```

### 5.3 未支持的動作

适配器未覆蓋的標準方法走預設實現（委託給 `call_api`）。如果 `call_api` 也不支持該動作，應回傳標準錯誤回應：

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"不支持的動作: {endpoint}")
    # ... 平台 API 調用
```

模組開發者可透過回傳值的 `retcode` 判斷是否支持：

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("該平台不支持獲取好友列表")
```

## 6. 回應格式

所有 `ApiDSL` 方法回傳標準 API 回應格式（詳見 [API 回應標準](api-response.md)）：

```json
{
    "status": "ok",
    "retcode": 0,
    "data": { ... },
    "message_id": "",
    "message": "",
    "myplatform_raw": { ... }
}
```

> **注意**：資訊查詢類動作的 `message_id` 為空字串（僅消息發送類動作才有 `message_id`）。

## 7. 與 SendDSL / RequestDSL 的關係

| 場景 | 使用 DSL | 示例 |
|------|---------|------|
| 發送消息 | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| 同意/拒絕請求 | `Request` | `adapter.Request("req_id").accept()` |
| 獲取用戶/群信息 | `Api` | `adapter.Api.get_user_info("123")` |
| 撤回消息 | `Api` | `adapter.Api.delete_message("msg_id")` |
| 退出群 | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. 适配器實現檢查清單

### 標準動作
- [ ] `call_api` 能處理標準動作名（或覆蓋對應 `ApiDSL` 方法）
- [ ] 不支持的動作回傳 `retcode=10002`
- [ ] 回傳值遵循標準 API 回應格式
- [ ] `data` 字段包含 OB12 標準定義的字段
- [ ] 頻道平台需實現 `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel`
- [ ] 按 OneBot12 實現要求提供標準元動作；`get_latest_events` 僅 HTTP 通信方式必須支持
- [ ] `get_supported_actions` 的 data 是動作名數組；列出所有已實現動作（可不包含 `get_latest_events`），不是 SDK 方法列表
- [ ] 文件動作的支持情況、獲取方式和 file_id 有效範圍已說明；直傳 `SendDSL.File` 不作為文件資源動作已實現的證據

### 擴展動作
- [ ] 平台擴展動作使用 `{prefix}.{action}` 命名
- [ ] 擴展動作的參數和回應仍遵循 OB12 動作請求/回應結構

## 9. 相關文檔

**實現 Api DSL 回傳值時配套對照**：
- [API 回應標準](api-response.md) - 适配器 API 回應格式標準

**同一适配器的其它 DSL**：
- [發送方法規範](send-method-spec.md) - Send 類的方法命名和參數規範
- [請求操作規範](request-action-spec.md) - Request DSL 的使用方式

**事件側配套**：
- [事件轉換標準](event-conversion.md) - 事件格式和消息段標準



### 标准动作覆盖对照

# OneBot12 標準動作適配器覆蓋對照

> [!TIP]
> **何時需要閱讀本文**：當你的模組跨平台調用標準動作（`get_group_member_list` / `upload_file` 等），需要確認目標適配器是否支援該動作、不支援時回傳什麼；或審核適配器標準動作覆蓋、核對某家 unsupported 清單時對照本文。不需要則跳過。

本文是 [API 動作標準](api-action-spec.md) 31 個標準動作對各官方適配器的靜態審計：逐家讀取 `Core.py` 的 `call_api` 路由、`Api` 內嵌類覆蓋與 10002 集合後判定。**審計時點：2026-12-11**，基於各適配器倉庫當時源碼（版本見[縮寫對照](#適配器縮寫對照)）。適配器持續迭代，執行時支援性以 `get_supported_actions` 與實際回傳的 `retcode` 為準。

## 圖例

| 標記 | 含義 |
|------|------|
| **N** | 原生實現：`Api` 覆蓋或 `call_api` 路由映射到平台 API（`send_message` 經 `Send.Raw_ob12`），平台能力有公開文件可依據，或為適配器本地行為 |
| **P** | 透傳：動作名原樣轉發給協定服務端，按協定可期望支援（OB12 服務端可期望全部 31 動作；OB11 服務端僅同名動作） |
| **U** | 不支援：適配器顯式返回 `10002`，或無實現且無協定期望（部分家的未實現動作落入原始端點透傳，實際表現為平台錯誤碼，見[通用註記](#通用註記)） |
| **?** | 無法核驗：適配器有實現程式碼或透傳路徑，但平台 / 服務端無公開文件，實際可用性無法核驗（見[無公開文件平台](#無公開文件平台)） |

`†` 表示簽名偏離標準（需額外上下文參數），見[簽名偏離註記](#簽名偏離註記)。

## 覆蓋矩陣

行 = 31 標準動作（按類別分組），列 = 適配器縮寫。`send_message` 行按標準入口 `Send.Raw_ob12` 判定。

| 動作 | OB11 | OB12 | SL | DC | Kook | QQ | Oopz | TG | MX | YH | YHU | BILI | Allons | WeCom | MP | Email | MC | Term | SB | WH |
|------|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
| **用戶（3）** | | | | | | | | | | | | | | | | | | | | |
| `get_self_info` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | U | N | N | N | N | N | N | N |
| `get_user_info` | N | P | ? | N | N | U | ? | N | N | N | U | ? | U | N | U | U | U | N | U | U |
| `get_friend_list` | P | P | ? | U | U | U | ? | U | U | U | U | U | U | U | U | U | U | N | U | U |
| **群組（6）** | | | | | | | | | | | | | | | | | | | | |
| `get_group_info` | P | P | ? | U | U | N | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U |
| `get_group_list` | P | P | ? | U | U | U | ? | U | N | U | U | U | U | U | U | U | U | N | U | U |
| `get_group_member_info` | P | P | ? | U | U | N | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| `get_group_member_list` | P | P | ? | U | U | N | U | U | N | U | ? | U | U | U | U | U | U | U | U | U |
| `set_group_name` | P | P | ? | U | U | U | U | U | N | U | U | U | U | U | U | U | U | U | U | U |
| `leave_group` | N | P | ? | U | U | U | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| **消息（2）** | | | | | | | | | | | | | | | | | | | | |
| `send_message` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | ? | N | N | N | N | N | N | N |
| `delete_message` | N | P | ? | N | N | N | ? | N | N | N† | ?† | U | ? | U | U | U | U | U | U | U |
| **頻道（12）** | | | | | | | | | | | | | | | | | | | | |
| `get_guild_info` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_guild_name` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_info` | U | P | ? | N | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_list` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_guild` | U | P | ? | N | U | U | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_info` | U | P | ? | N | N | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_channel_name` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_info` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_list` | U | P | ? | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_channel` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **文件（4）** | | | | | | | | | | | | | | | | | | | | |
| `upload_file` | N† | P | ?† | U | N | N† | U | U | N | N | U | U | U | N | N | U | U | U | U | U |
| `get_file` | U | P | ? | U | N | U | ? | N | N | N | U | U | U | N | N | U | U | U | U | U |
| `upload_file_fragmented` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_file_fragmented` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **元（4）** | | | | | | | | | | | | | | | | | | | | |
| `get_latest_events` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_supported_actions` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_status` | P | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_version` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |

## 適配器縮寫對照

| 縮寫 | 適配器倉庫 | 審計版本 |
|------|-----------|---------|
| OB11 | ErisPulse-OneBotAdapter | 4.6.6 |
| OB12 | ErisPulse-OneBot12Adapter | 4.6.4 |
| SL | ErisPulse-SnowLumaAdapter | 0.3.7 |
| DC | ErisPulse-DiscordAdapter | 4.4.7 |
| Kook | ErisPulse-KookAdapter | 4.3.11 |
| QQ | ErisPulse-QQBotAdapter | 5.3.8 |
| Oopz | ErisPulse-OopzAdapter | 0.1.4 |
| TG | ErisPulse-TelegramAdapter | 4.3.7 |
| MX | ErisPulse-MatrixAdapter | 4.6.6 |
| YH | ErisPulse-YunhuAdapter | 4.6.7 |
| YHU | ErisPulse-YunhuUserAdapter | 4.6.3 |
| BILI | ErisPulse-BilibiliAdapter | 0.3.4 |
| Allons | ErisPulse-AllonsAdapter | 4.3.6 |
| WeCom | ErisPulse-WeComAdapter | 0.1.5 |
| MP | ErisPulse-WechatMpAdapter | 4.3.5 |
| Email | ErisPulse-EmailAdapter | 4.3.5 |
| MC | ErisPulse-MinecraftAdapter | 0.1.4 |
| Term | ErisPulse-TerminalAdapter | 1.2.3 |
| SB | ErisPulse-SandboxAdapter | 4.2.6 |
| WH | ErisPulse-WebhookAdapter | 4.3.3 |

## 通用註記

- **文件動作的 U 不等於調用必失敗**：`upload_file` / `get_file` / 兩個分片動作返回 `10002` 時，框架預設文件後端（`sdk.file`）兜底，簽發 `ep:` 前綴 file_id；矩陣記錄的是適配器層行為。平台原生 id 不帶 `ep:` 前綴，框架不兜底。詳見 [API 動作標準 §3.5](api-action-spec.md#35-%E6%96%87%E4%BB%B6%E8%B3%87%E6%BA%90%E6%93%8D%E4%BD%9C)。
- **U 的兩種表現**：Kook / QQ / Oopz / Allons / BILI / YHU / Email / MC / Term / SB / WH 對未實現動作顯式返回 `10002`；DC / TG / MX / WeCom / MP / YH 的部分未實現動作（下表逐家列出）落入原始端點透傳，實際返回平台錯誤碼（如 `34100`）而非 `10002`。模組判斷支援性以 `retcode == 10002` 為準，透傳失敗同樣不可用。
- **分片動作按基礎動作名路由**：`ApiDSL` 的階段方法（prepare / transfer / finish）以 `upload_file_fragmented` / `get_file_fragmented` 動作名加 `stage` 參數調用 `call_api`，矩陣按基礎動作名判定。
- **OB11 的 P 僅限 OB11 同名動作**（`get_friend_list` / 群組 5 個 / `get_status`）：data 為 OB11 協定字段，未歸一為 OB12 標準字段；OB12 特有動作名（頻道 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`）在 OB11 協定無對應，標準 OB11 服務端返回不支援錯誤，記 U。

## 各家 unsupported 摘要與註記

### OB11（OneBot11）

- N 映射：`get_self_info`→`get_login_info`、`get_user_info`→`get_stranger_info`、`delete_message`→`delete_msg`、`leave_group`→`set_group_leave`、`send_message`→`send_msg`；`upload_file` 需 `group_id` / `user_id`（†）。
- U（18）：頻道 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`——動作名透傳 OB11 服務端，協定無對應。

### OB12（OneBot12）

- 31 動作全 P：動作名原樣轉發 OB12 服務端，實際覆蓋取決於所連接服務端的實現。

### SL（SnowLuma）

- 31 動作全 ?：機制為 OB11 協定透傳 + 5 個標準映射（同 OB11）+ `upload_file` 需 `group_id` / `user_id`（†）；SnowLuma 服務端實現無公開文件，可用性無法核驗。

### DC（Discord）

- 明確 10002：`set_guild_name`、`get_guild_member_list`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、文件 4。
- 透傳失敗（34100）：`get_friend_list`、群組 6、`set_channel_name`、`get_latest_events`。
- `get_guild_info` / `get_guild_list` 的 data 同時保留舊 `group_*` 字段；`get_channel_info` 兼容舊單參數簽名。

### Kook

- U（17，均明確 10002）：`get_friend_list`、群組 6、`get_guild_member_info`、`get_guild_member_list`、`set_guild_name`、`leave_guild`、`get_channel_member_info`、`set_channel_name`、`leave_channel`、分片 2、`get_latest_events`。
- `upload_file` 經 `asset/create`，file_id 為資源 URL；`get_file` 僅解析 http(s) file_id（返回 URL 或下載位元組），其餘 id 返回 10002。
- `get_channel_list` 的 `joined_only=True` 返回 10004。

### QQ（QQBot）

- U（12）：`get_user_info`、`get_friend_list`、`get_group_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_channel_member_info`、`get_channel_member_list`、`get_file`、`get_file_fragmented`、`get_latest_events`（不緩存事件歷史）。
- `upload_file` / 分片上傳需 `target_type` + `target_id`（†，兼容 `group_id` / `user_id`）；file_id 為平台 `file_info`（帶 TTL），僅用於同一目標的富媒體發送；QQ 開放平台無文件下載接口，`get_file` 明確 10002。
- `leave_channel` 映射為 `DELETE /channels/{channel_id}`。

### Oopz

- ?（12）：原生路由 `get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`、`get_group_list`、`get_guild_info`、`get_guild_list`、`get_channel_list`、`delete_message`、`get_file`、`leave_guild`，及 `send_message`（Send DSL）。
- U（16）：`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_guild_member_info`、`get_guild_member_list`、`get_channel_info`、`set_channel_name`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、`upload_file`、分片 2、`get_latest_events`。
- `call_api("send_message")` 明確 10002，發送經 Send DSL；元動作 3 為本地狀態（N）。

### TG（Telegram）

- 明確 10002：`get_friend_list`、`get_group_list`、`upload_file`、分片 2。
- 透傳失敗（34100）：`get_group_member_list`、`set_group_name`、頻道 12、`get_latest_events`。
- `get_file` 經 `getFile` + 文件下載；`get_user_info` / `get_group_info` 經 `getChat`。

### MX（Matrix）

- 明確 10002：`get_friend_list`（協定無好友概念）、分片 2。
- 透傳失敗（34100）：頻道 12、`get_latest_events`。
- `upload_file` 上傳內容倉庫返回 `mxc://` file_id；`get_file` 下載位元組，`type=url` 返回 10004。

### YH（雲湖 Bot）

- 明確 10002：`get_friend_list`、`get_group_list`、`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、分片 2。
- 透傳失敗（34100）：頻道 12、元動作 4（`get_latest_events` / `get_supported_actions` / `get_status` / `get_version` 均未實現）。
- 信息查詢（`get_self_info` / `get_user_info` / `get_group_info`）走非官方公開 Web API；`delete_message` 需 `chat_id` / `chat_type`（†）；`get_file` 經 CDN 下載（Referer 防盜鏈），`call_api` 路徑返回 base64。

### YHU（雲湖用戶端）

- ?（5）：`get_self_info`、`get_group_info`、`get_group_member_list`、`delete_message`（†）、`send_message`（Send DSL）。
- U（23）：`call_api` 僅路由 `/send`、`/edit`、`/recall` 等平台端點，其餘標準動作名明確 10002；`get_user_info` 未實現（平台擴展為 `get_user`）。
- 元動作 3 為本地狀態（N）；`get_group_member_list` 帶可選擴展參數 `keywords`。

### BILI（Bilibili）

- ?（3）：`get_self_info`、`get_user_info`、`send_message`。
- U（25）：其餘動作 `call_api` 兜底 10002。
- 元動作 3 本地實現（N）；`get_status` 的 data 為 `{"status": "ok"}`，不含 `good` / `bots`。

### Allons

- ?（2）：`send_message`（Send DSL）、`delete_message`。
- U（29）：其餘標準動作名（含元動作 3）明確 10002，不作為 HTTP 路徑透傳。

### WeCom（企業微信）

- U（23）：`get_friend_list`、群組 6、`delete_message`、頻道 12、`get_latest_events` 落入端點透傳（34100）；分片 2 明確 10002。
- `upload_file` / `get_file` 經 `media/upload` / `media/get`（臨時素材 `media_id`）。

### MP（微信公眾號）

- U（24）：`get_user_info`、`get_friend_list`、群組 6、`delete_message`、頻道 12、`get_latest_events` 落入端點透傳（34100）；分片 2 明確 10002。
- `upload_file` / `get_file` 經臨時素材 `media_id`；未認證號主動推送受限（被動回覆上下文外返回 10003）。

### Email / MC（Minecraft）/ SB（Sandbox）/ WH（Webhook）

- 四家同構：N = `get_self_info`、`send_message`、元動作 3；其餘 26 動作 U（`call_api` 兜底 10002）。
- MC 的 `send_message` 經 RCON，僅 text 段（空消息 / 非法 target_id 返回 10002）；平台擴展 `get_player_list` / `exec`。
- WH 的 `send_message` 需配置 `outgoing_url`，未配置返回 10002。

### Term（Terminal）

- N（8）：`get_self_info`、`get_user_info`、`get_friend_list`、`get_group_list`（恆空列表）、`send_message`、元動作 3。
- U（23）：`get_group_info`、`get_group_member_info`、`get_group_member_list`、`delete_message` 明確 10002；`set_group_name`、`leave_group`、頻道 12、文件 4、`get_latest_events` 兜底 10002。

## 無公開文件平台

以下平台 / 服務端無公開 API 文件，矩陣中依賴其平台行為的單元格記 ?（適配器側實現代碼可在對應 `Core.py` 審計，但能力可用性無法據公開文件核驗）：

| 平台 | ? 範圍 | 說明 |
|------|--------|------|
| SnowLuma | 全部 31 | OB11 協議透傳 + 標準映射，服務端實現無公開文件 |
| Oopz | 12 個原生路由動作 + send_message | 私有 Web API |
| Allons | send_message、delete_message | 私有 HTTP API |
| Bilibili IM | get_self_info、get_user_info、send_message | IM 收發無公開文件 |
| YunhuUser | get_self_info、get_group_info、get_group_member_list、delete_message、send_message | 用戶端協議無公開文件 |

這些家的 U 單元格是適配器顯式行為（10002），不受文件缺失影響；本地元動作（N）同樣不依賴平台能力。

## 簽名偏離註記

| 適配器 | 動作 | 偏離 |
|--------|------|------|
| YH | `delete_message` | 需關鍵字參數 `chat_id`、`chat_type`（`group` / `user`），缺失返回 10003 |
| YHU | `delete_message` | 需位置參數 `chat_id`、`chat_type`（int），標準單參數呼叫不成立 |
| OB11 / SL | `upload_file` | 需 `group_id` 或 `user_id`（映射 `upload_group_file` / `upload_private_file`），缺失返回 10003 |
| QQ | `upload_file` | 需 `target_type`（user / group）+ `target_id`（相容 `group_id` / `user_id`），缺失返回 10003 |
| YHU | `get_group_member_list` | 預設可選參數 `keywords`（搜尋過濾） |

## 相關文件

**想確認動作的參數與回傳欄位**：
- [API 動作標準](api-action-spec.md) - 31 個動作的統一介面規範與檔案動作框架兜底
- [API 回應標準](api-response.md) - retcode 分段與標準回應結構

**想實作 / 補齊適配器的標準動作**：
- [適配器標準化指南（總綱）](standardization-guide.md) - OB12 基線與擴展發布流程
- [發送方法規範](send-method-spec.md) - Send DSL 與 Raw_ob12 反向轉換

**想查看某平台的完整特性與擴展動作**：
- [平台特性指南](../platform-guide/README.md) - 各平台能力與擴展宣告



====
高级主题
====


### 网络客户端

# 網路客戶端

> [!TIP]
> **什麼時候需要閱讀這篇**：需要出站 HTTP / WebSocket / SSE 請求時。不需要則跳過，不影響其它功能的使用。


ErisPulse 提供了統一的網路客戶端，聚合了 HTTP 請求、WebSocket 連接、SSE 事件流和連接池管理。客戶端公共訪問面（回應、訊息、事件、頭映射、異常族）均為 ErisPulse 自有抽象類型（後端無關），模組和適配器**必須優先使用**此客戶端，而非自行導入第三方 HTTP 庫；目前內部實現基於 aiohttp，底層物件僅透過 `raw` 逃生艙暴露。

## 概述

網路客戶端的主要功能：

- **統一介面**：提供 `get` / `post` / `put` / `delete` / `patch` / `request` 方法
- **WebSocket 客戶端**：透過 `ws_connect` 建立客戶端 WebSocket 連接，統一產出自有 `WSMessage`
- **SSE 客戶端**：透過 `sse` 建立 `text/event-stream` 長連接，增量解析為自有 `SseEvent`
- **自動日誌**：所有請求自動記錄日誌和統計資訊
- **生命週期集成**：每次請求觸發 `client.request` 生命週期事件，WS 連接觸發 `client.ws.connect` 事件
- **重試支援**：可配置自動重試次數和間隔
- **超時控制**：獨立的連接超時和請求超時
- **連接池複用**：內建 HTTP 會話連接池管理（目前實現基於 aiohttp）
- **異常體系**：底層請求庫異常自動轉換為 ErisPulse 異常 (`ClientError` 體系)

## 快速開始

### HTTP 請求

```python
from ErisPulse.Core import client

# GET 請求
resp = await client.get("https://httpbin.org/get")
data = await resp.json()
print(resp.status)  # 200

# POST 請求
resp = await client.post(
    "https://httpbin.org/post",
    json={"key": "value"},
)
data = await resp.json()
```

### WebSocket 連接

```python
from ErisPulse import client   # 2.10+ 根導入（ErisPulse.Core.client 深路徑仍兼容）

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### 出站連接自動入池（2.10+）

`ws_connect` 建立的連接**預設自動登記**進框架連接池（`track=False` 可關閉）：
可被 `connections.list(owner=...)` 查看、向其廣播；連接關閉 / 遠端斷開自動註銷；
**模組卸載 / 適配器停止時框架統一關閉**其名下全部出站連接，杜絕泄漏。

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # 已登記：連接 id 與歸屬

# owner 上下文不可用（如工具線程回調）時顯式指定歸屬，卸載才能自動回收：
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

詳見[連接池與廣播](connections.md)。

## HttpResponse

所有請求方法返回 `HttpResponse` 對象，公共訪問面均為 ErisPulse 自有類型：

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP 狀態碼 (如 200, 404)
resp.reason       # str | None - 狀態描述 (如 "OK")
resp.headers      # HttpHeaders - 只讀、大小寫不敏感的回應頭映射
resp.content      # bytes - 回應體原始字節（已預讀緩存）
resp.content_type # str | None - Content-Type
resp.charset      # str | None - 字元編碼
resp.url          # str - 最終 URL (可能因重定向變化)
resp.raw          # 底層原生回應物件（逃生艙，非穩定契約）

# 標準讀取面
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # 解析 JSON
text = await resp.text("gbk")  # 指定編碼
```

**標準面與逃生艙**：

- **標準面**：`status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` 與 `read()` / `text()` / `json()`。其中 `headers` 為 ErisPulse 自有只讀大小寫不敏感映射（支援 `headers["Content-Type"]`、`in`、`.get()`），`url` 為字串，`content` 為 `bytes`；業務程式碼不接觸底層庫類型。
- **逃生艙**：`raw` 保留底層原生回應物件（逃生艙，非穩定契約），僅在抽象面表達不了時使用；框架更換後端實現時 `raw` 的結構可能破壞性變更。`read()` / `text()` / `json()` 與 `content` 始終是推薦訪問面。

## 請求方法

### GET

```python
from ErisPulse.Core import client

resp = await client.get(
    "https://api.example.com/users",
    params={"page": "1", "limit": "10"},
    headers={"Authorization": "Bearer token"},
)
```

### POST

```python
from ErisPulse.Core import client

# JSON 請求體
resp = await client.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 30},
)

# 表單請求體
resp = await client.post(
    "https://api.example.com/login",
    data={"username": "admin", "password": "123"},
)

# 原始資料
resp = await client.post(
    "https://api.example.com/upload",
    data=b"raw bytes",
    headers={"Content-Type": "application/octet-stream"},
)

# 檔案上傳 (使用 files 參數，無需導入底層請求庫)
# 格式: {欄位名: 檔案物件/bytes/(filename, file)/(filename, file, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "頭像"},            # 可選: 同時攜帶普通表單欄位
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# 簡化寫法: 直接傳檔案物件
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# 內存資料直接上傳 (無需落盤)
import io

resp = await client.post(
    "https://api.example.com/upload",
    files={"file": ("data.txt", io.BytesIO(b"file content"), "text/plain")},
)
```

### PUT / DELETE / PATCH

```python
from ErisPulse.Core import client

resp = await client.put("https://api.example.com/users/1", json={"name": "Bob"})
resp = await client.delete("https://api.example.com/users/1")
resp = await client.patch("https://api.example.com/users/1", json={"age": 31})
```

### 通用 request

```python
from ErisPulse.Core import client

resp = await client.request(
    "OPTIONS",
    "https://api.example.com/resource",
    headers={"Origin": "https://example.com"},
)
```

## 參數說明

### HTTP 請求參數

| 參數 | 類型 | 說明 |
|------|------|------|
| `url` | `str` | 請求 URL |
| `params` | `dict[str, str]` | 查詢參數 (可選) |
| `headers` | `dict[str, str]` | 額外請求頭 (可選) |
| `data` | `Any` | 請求體 (表單或原始資料) (可選) |
| `json` | `Any` | JSON 請求體 (可選) |
| `files` | `dict[str, Any]` | 檔案上傳欄位 (可選, 自動建構 multipart/form-data) |
| `timeout` | `float` | 本次請求超時 (秒) (可選, 覆蓋預設值) |
| `max_retries` | `int` | 本次最大重試次數 (可選, 覆蓋預設值) |

### ws_connect 參數

| 參數 | 類型 | 說明 |
|------|------|------|
| `url` | `str` | WebSocket 伺服器 URL |
| `headers` | `dict[str, str]` | 額外請求頭 (可選) |
| `heartbeat` | `float` | 心跳間隔秒數 (可選) |

## 超時與重試

```python
from ErisPulse.Core import Client

# 建立帶自訂超時的客戶端
client = Client(
    timeout=60,           # 請求總超時 60s
    connect_timeout=5,    # 連接超時 5s
    max_retries=3,        # 失敗自動重試 3 次
    retry_delay=2,        # 重試間隔 2s
)

# 單次請求覆蓋超時
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> 客戶端類從 2.8.0 起更名為 `Client`（`sdk.client` 屬性名不變）；舊名 `HttpClient` 保留為相容別名，老程式碼無需修改。

## 自訂預設頭

```python
client = Client(
    headers={
        "Authorization": "Bearer token",
        "X-App-Id": "my-app",
    },
    user_agent="MyBot/1.0",
)
```

## 請求統計

```python
from ErisPulse.Core import client

# 查看統計
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# 重置統計
client.reset_stats()
```

## 生命週期事件

### HTTP 請求事件

每次請求完成後觸發 `client.request` 事件，可用於監控：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### WebSocket 連接事件

每次 WebSocket 連接建立後觸發 `client.ws.connect` 事件：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS 連接: {event_data['url']}")
```

## 上下文管理

```python
# 作為上下文管理器，自動關閉會話
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket 客戶端

透過 `client.ws_connect()` 建立 WebSocket 客戶端連接，回傳 `ClientWebSocket` 對象。客戶端和伺服器端 WebSocket 共享相同的 `WebSocketConnectionBase` 基類，send/receive/iter 接口完全一致；客戶端公共面均為 ErisPulse 自有類型（`WSMessage` / `HttpHeaders` / `str` / `WSMessage.type` 語義），底層物件僅經 `raw` 逃生艙暴露。

### 基本用法

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### 接收訊息

#### 高級方法 (推薦)

自動過濾訊息類型，斷開時拋出 `WebSocketDisconnect`（屬於 `ClientError` 家族）：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# 單條接收
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# 迭代接收 (自動在斷開時停止)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### 低級方法

使用 `receive()` 和 `iter_messages()` 處理原始訊息類型，可區分 `text` / `bytes` / `close` / `error`：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# 單條接收原始訊息
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BYTES / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# 迭代原始訊息 (CLOSE/ERROR 時自動停止)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"文本: {msg.data}")
    elif msg.type == WSMessage.BYTES:
        print(f"二進位: {len(msg.data)} bytes")
    elif msg.type == WSMessage.CLOSE:
        print(f"關閉: code={msg.close_code}, reason={msg.reason}")
```

### WSMessage

`WSMessage` 是統一的 WebSocket 訊息類型，不依賴底層庫：

| 屬性 | 類型 | 說明 |
|------|------|------|
| `type` | `str` | 訊息類型: `WSMessage.TEXT` / `WSMessage.BYTES` / `WSMessage.CLOSE` / `WSMessage.ERROR`（`WSMessage.BINARY` 為 `BYTES` 兼容別名） |
| `data` | `Any` | 文本為 `str`、二進位為 `bytes`、關閉為 `None`、錯誤為描述字串 |
| `close_code` | `int \| None` | 關閉碼（僅 `CLOSE` 訊息提供） |
| `reason` | `str \| None` | 關閉原因（僅 `CLOSE` 訊息提供） |

### ClientWebSocket 屬性

| 屬性 | 類型 | 說明 |
|------|------|------|
| `url` | `str` | 握手請求 URL |
| `headers` | `HttpHeaders` | 握手請求頭（只讀大小寫不敏感映射） |
| `closed` | `bool` | 連接是否已關閉 |
| `close_code` | `int \| None` | 關閉碼（未知或未關閉時為 `None`） |
| `raw` | `object` | 底層原生物件（逃生艙，非穩定契約） |

### 生命週期鈎子

與 `服務端 WebSocketConnection` 一致，支援 `on_disconnect` 和 `on_error` 回呼：

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"連接斷開: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"連接錯誤: {error}")
```

### 關閉連接

```python
await ws.close(code=1000, reason="Normal closure")
```

## SSE 客戶端

透過 `client.sse()` 建立 `text/event-stream` 長連接，回傳 `ClientSseStream`：同時是異步上下文管理器與異步迭代器，按順序產出 `SseEvent`。

### 基本用法

```python
from ErisPulse.Core import client

async with client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
        if event.event == "close":
            break
```

### 斷線重連

`last_event_id` 會作為 `Last-Event-ID` 請求頭發送（請求頭中已有同名頭時不覆蓋）；`stream.last_event_id` 記錄已接收事件的最近有效事件 ID：

```python
async with client.sse(
    "https://example.com/events",
    last_event_id=last_seen_id,
) as stream:
    async for event in stream:
        last_seen_id = stream.last_event_id or last_seen_id
```

### SseEvent

`SseEvent` 是統一的事件模型，不依賴底層 HTTP 庫：

| 屬性 | 類型 | 說明 |
|------|------|------|
| `event` | `str` | 事件類型，預設 `message` |
| `data` | `str` | 事件資料（多行 `data:` 以換行符拼接） |
| `id` | `str \| None` | 當前幀的 `id:` 字段值 |
| `retry` | `int \| None` | 當前幀的 `retry:` 重連間隔（毫秒） |

### 解析與生命週期

- 支援 LF / CRLF / CR 行尾與跨 chunk 行重組；位元輸入按 UTF-8 增量解碼
- `data:` 多行拼接；註解/心跳行（以 `:` 開頭）忽略；空行分幀，無 data 的塊不分發
- 非 2xx（>= 400）回應拋 `HTTPStatusError`，傳輸失敗拋 `ClientConnectionError` / `ClientTimeoutError` 等 `ClientError` 家族異常
- 退出 `async with`、提前 `break` 後離開上下文或任務取消都會關閉底層連接；`aclose()` 幂等

## 異常體系

ErisPulse 定義了統一的異常層級，透過 `sdk.client` 發起的請求會自動將底層請求庫異常轉換為 ErisPulse 異常。

> **向後相容**：直接使用底層庫（目前為 aiohttp）的舊模組/適配器完全不受影響。異常轉換僅在透過 `sdk.client` 發起請求時生效，直接使用底層庫的程式碼仍按其原生異常捕獲；兩種方式可以共存。
>
> **後端無關**：客戶端公共面（HTTP 回應、WS 訊息與連接屬性、SSE 事件與流）與異常體系不暴露底層庫類型；`raw` 為原生物件逃生艙。目前實現基於 aiohttp，後續可替換底層請求實現而保持公共契約不變。

### 異常層級

```
ErisPulseError
└── ClientError                  # 所有 HTTP/WS/SSE 客戶端請求異常的基類
    ├── ClientConnectionError    # 連接失敗 (DNS 解析失敗、連接被拒絕、網路不可達)
    ├── ClientTimeoutError       # 連接超時或請求超時
    ├── HTTPStatusError          # HTTP 4xx/5xx 狀態碼錯誤
    └── WebSocketError           # WebSocket 異常基類
        ├── WebSocketDisconnect  # WebSocket 連接斷開 (客戶端和伺服器通用)
        └── WebSocketHandshakeError  # WebSocket 握手失敗 (status / url)
```

### 異常捕獲

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import (
    ClientError,
    ClientConnectionError,
    ClientTimeoutError,
    HTTPStatusError,
    WebSocketDisconnect,
    WebSocketError,
    WebSocketHandshakeError,
)

# HTTP 請求異常處理
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("無法連接到伺服器")
except ClientTimeoutError:
    print("請求超時")
except ClientError as e:
    print(f"請求失敗: {e}")

# WebSocket 異常處理
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"連接斷開: code={e.code}, reason={e.reason}")
except WebSocketHandshakeError as e:
    print(f"握手失敗: status={e.status}, url={e.url}")
except WebSocketError as e:
    print(f"WebSocket 錯誤: {e}")
```

### 統一捕獲

使用 `ClientError` 統一捕獲所有 HTTP/WS 客戶端請求異常：

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"客戶端錯誤: {e}")
```

### HTTPStatusError

當需要在請求後檢查狀態碼並拋出異常時，可手動使用：

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## 適配器中使用

適配器可使用全域客戶端或自行建立客戶端實例發送平台 API 請求：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases import BaseAdapter
from ErisPulse.Core.Bases.errors import ClientError

class MyAdapter(BaseAdapter):
    async def call_api(self, endpoint, **params):
        try:
            resp = await client.post(
                f"https://api.platform.com/{endpoint}",
                json=params,
                headers={"Authorization": f"Bearer {self.token}"},
            )
            return await resp.json()
        except ClientError as e:
            self.logger.error(f"API 調用失敗: {e}")
            raise
```

> 也可透過 `from ErisPulse import sdk` 使用 `sdk.client`，效果相同。

## 最佳實踐

1. **優先使用全域客戶端**：使用 `from ErisPulse.Core import client` 獲取全域單例，便於框架統一管理和監控
2. **使用客戶端標準面**：用 `text()` / `json()` / `content` 與 `headers` / `url` 等自有類型訪問回應，未來更換底層實現無需修改程式碼；僅在抽象面表達不了時使用 `raw` 逃生艙
3. **使用 ErisPulse 異常體系**：透過 `sdk.client` 請求時捕獲 `ClientError` 而非底層庫異常，確保程式碼不依賴特定 HTTP 庫。直接使用底層庫的舊程式碼不受影響
4. **合理設定超時**：根據 API 回應速度設定合理的超時時間，避免長時間阻塞
5. **使用重試機制**：對不穩定的 API 啟用重試，提高可靠性
6. **監控請求統計**：透過 `sdk.client.stats` 或 `client.request` 生命週期事件監控請求情況
7. **WebSocket 使用高級方法**：優先使用 `iter_text` / `iter_json` 等高級方法，僅在需要區分訊息類型時使用 `iter_messages`；WS/SSE 公共面只使用自有類型與 `ClientError` 家族異常
8. **SSE 使用異步上下文**：用 `async with client.sse(url) as stream` 管理生命週期，提前退出或取消時自動釋放連接

## 相關文件

- [路由管理器](router.md) - HTTP/WebSocket 伺服器端路由（伺服器端 WebSocketConnection 與客戶端共享同一基類）
- [適配器開發指南](../developer-guide/adapters/getting-started.md) - 適配器中使用 HTTP 客戶端
- [生命週期管理](lifecycle.md) - 監聽請求事件



### SQL 查询构建器

# SQL 查詢建構器

> [!TIP]
> **什麼時候需要閱讀這篇**：需要鏈式 SQL 查詢或自定義儲存後端時。不需要則跳過，不影響其他功能的使用。

ErisPulse 的 Storage 模塊提供鏈式呼叫風格的通用 SQL 查詢建構器，支援自定義表的建立、查詢、更新和刪除操作。

## 架構設計

```
Bases/storage.py                    Core/storage.py
┌─────────────────────┐             ┌──────────────────────────┐
│  BaseStorage (ABC)  │◄────────────│  StorageManager          │
│  BaseQueryBuilder   │             │  (backend dispatch:      │
│    (ABC)            │             │   sqlite/mysql/postgres) │
└─────────────────────┘             │  SQLiteQueryBuilder      │
                                    │  AlterTableBuilder       │
                                    └──────────────────────────┘
```

- `BaseStorage` / `BaseQueryBuilder` 是抽象基類，定義統一介面；框架內建 SQLite / MySQL / PostgreSQL 三種實現（自定義後端亦可按此擴展，見[儲存後端](storage-backends.md)）
- `StorageManager` 按 `ErisPulse.storage.backend` 配置調度具體後端，預設 SQLite，完全向後兼容

## 導入

```python
from ErisPulse import sdk
# 或
from ErisPulse.Core import storage

# ABC 基類（用於型別標註或自定義實現）
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder
```

## 表管理

### 建立表

```python
sdk.storage.CreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
    "age": "INTEGER DEFAULT 0",
    "email": "TEXT"
})
```

### 檢查表是否存在

```python
if sdk.storage.HasTable("users"):
    print("users 表已存在")
```

### 刪除表

```python
sdk.storage.DropTable("users")
```

### 修改表結構

```python
# 添加欄位
sdk.storage.AlterTable("users").AddColumn("email", "TEXT").Execute()

# 重新命名表
sdk.storage.AlterTable("users").RenameTo("members").Execute()

# 串連多個操作
sdk.storage.AlterTable("users") \
    .AddColumn("phone", "TEXT") \
    .AddColumn("address", "TEXT") \
    .Execute()
```

## 鏈式查詢

### 插入資料

```python
# 單筆插入（傳入字典）
sdk.storage.Table("users").Insert({"name": "Alice", "age": 30}).Execute()

# 批量插入（傳入字典列表）
sdk.storage.Table("users").InsertMulti([
    {"name": "Bob", "age": 25},
    {"name": "Charlie", "age": 35},
    {"name": "Dave", "age": 40}
]).Execute()
```

### 查詢資料

> **重要**：`Select()` 返回的是 `list[tuple]`（元組列表），不是字典。你需要按欄位順序用索引存取。

```python
# 查詢所有欄位
rows = sdk.storage.Table("users").Select().Execute()
# rows: [(1, "Alice", 30), (2, "Bob", 25), ...]

# 查詢指定欄位
rows = sdk.storage.Table("users").Select("name", "age").Execute()
# rows: [("Alice", 30), ("Bob", 25), ...]

# 按索引取值
for row in rows:
    name = row[0]   # "Alice"
    age = row[1]    # 30
```

#### 將元組轉為字典

推薦直接在鏈上呼叫 `ToDict()`，SELECT 結果自動以字典返回（欄位名 → 值）：

```python
# ToDict 鏈：結果為 list[dict]，欄位名自動取自查詢元數據（SELECT * 同樣支援）
rows = sdk.storage.Table("users").Select("name", "age").ToDict().Execute()
# rows: [{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}, ...]

for row in rows:
    print(row["name"], row["age"])

# ExecuteOne 同樣生效
row = sdk.storage.Table("users").Select("name", "age") \
    .Where("id = ?", 1) \
    .ToDict() \
    .ExecuteOne()
# row: {"name": "Alice", "age": 30} 或 None
```

> `ToDict()` 是鏈式標記（返回 self）：未呼叫它的鏈保持原有 `list[tuple]` 行為，完全向後兼容；`copy()` 會保留該標記。

手動 zip 方式（與 ToDict 等價，適合無法改鏈的場景）：

```python
columns = ["id", "name", "age"]
rows = sdk.storage.Table("users").Select(*columns).Execute()

# 方式一：循環中 zip
for row in rows:
    record = dict(zip(columns, row))
    print(record["name"], record["age"])

# 方式二：一次性轉為字典列表
records = [dict(zip(columns, row)) for row in rows]
```

#### 獲取單筆記錄

```python
row = sdk.storage.Table("users").Select("name", "age") \
    .Where("id = ?", 1) \
    .ExecuteOne()

# row 是 tuple 或 None
if row is not None:
    name = row[0]  # "Alice"
    age = row[1]   # 30
```

### 條件過濾

> `Where(condition, *params)` 支援傳入多個參數，對應多個 `?` 佔位符。

```python
# 單條件（一個佔位符，一個參數）
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ?", 18) \
    .Execute()

# 一個 Where 中使用多個佔位符
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ? AND age < ?", 20, 40) \
    .Execute()

# 多次呼叫 Where（AND 連接）
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ?", 20) \
    .Where("age < ?", 40) \
    .Execute()
```

### 排序、分頁

```python
# 升序
rows = sdk.storage.Table("users").Select("name", "age") \
    .OrderBy("name") \
    .Execute()

# 降序
rows = sdk.storage.Table("users").Select("name") \
    .OrderBy("age", desc=True) \
    .Execute()

# 分頁
rows = sdk.storage.Table("users").Select("name") \
    .OrderBy("id") \
    .Limit(10) \
    .Offset(20) \
    .Execute()
```

### 更新資料

```python
# 條件更新
sdk.storage.Table("users") \
    .Update({"age": 31}) \
    .Where("name = ?", "Alice") \
    .Execute()

# 全量更新
sdk.storage.Table("users") \
    .Update({"status": "active"}) \
    .Execute()
```

### 刪除資料

```python
# 條件刪除
sdk.storage.Table("users") \
    .Delete() \
    .Where("name = ?", "Bob") \
    .Execute()

# 全量刪除
sdk.storage.Table("users").Delete().Execute()
```

### 計數與存在性檢查

```python
# 計數
count = sdk.storage.Table("users").Count()
count = sdk.storage.Table("users").Where("age > ?", 18).Count()

# 存在性檢查
exists = sdk.storage.Table("users").Where("name = ?", "Alice").Exists()
```

## 復用查詢條件

使用 `copy()` 深拷貝建構器，復用基礎條件：

```python
base = sdk.storage.Table("users").Where("age > ?", 20)

# 基於相同條件查詢
rows = base.copy().Select("name").OrderBy("name").Limit(5).Execute()

# 基於相同條件計數
count = base.copy().Count()

# 基於相同條件檢查存在性
exists = base.copy().Where("name = ?", "Alice").Exists()
```

## 重設建構器

```python
builder = sdk.storage.Table("users").Select("name").Where("age > ?", 18)
builder.clear()

# 重新建構查詢
builder.Select("name", "age").Where("name = ?", "Alice")
rows = builder.Execute()
```

## 事務中使用

鏈式操作完全支援事務：

```python
# 提交事務
async with sdk.storage.atransaction():
    sdk.storage.Table("users").Insert({"name": "Eve", "age": 22}).Execute()
    sdk.storage.Table("users").Update({"age": 23}).Where("name = ?", "Eve").Execute()

# 回滾示例
try:
    async with sdk.storage.atransaction():
        sdk.storage.Table("users").Delete().Where("name = ?", "Alice").Execute()
        raise Exception("force rollback")
except Exception:
    pass
# Alice 的記錄仍然存在
```

## 異步原生 API

2.8.0 起儲存層以異步為原生主介面，所有終止方法都有對應的 a 前綴異步版本，
異步 handler 內推薦使用（避免同步相容層短暫阻塞事件迴圈）：

```python
# 異步事務
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", {"nested": True})

# 異步鏈式查詢
rows = await sdk.storage.Table("users").Select("name", "age").ToDict().aExecute()
row = await sdk.storage.Table("users").Select("*").Where("id = ?", 1).aExecuteOne()
total = await sdk.storage.Table("users").Where("age > ?", 18).aCount()
exists = await sdk.storage.Table("users").Where("name = ?", "Alice").aExists()

# 異步 KV
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()
```

| 同步（相容層） | 異步原生 |
|------|------|
| `get` / `set` / `delete` | `aget` / `aset` / `adelete` |
| `get_all_keys` / `clear` | `aget_all_keys` / `aclear` |
| `get_multi` / `set_multi` / `delete_multi` | `aget_multi` / `aset_multi` / `adelete_multi` |
| `transaction()` | `atransaction()` |
| `CreateTable` / `DropTable` / `HasTable` | `aCreateTable` / `aDropTable` / `aHasTable` |
| `Execute` / `ExecuteOne` / `Count` / `Exists` | `aExecute` / `aExecuteOne` / `aCount` / `aExists` |

## 回傳值說明

| 操作 | 回傳型別 | 說明 |
|------|---------|------|
| `Select().Execute()` | `list[tuple]` | 元組列表，按欄位順序排列 |
| `Select().ExecuteOne()` | `tuple \| None` | 單筆元組或 None |
| `Insert().Execute()` | `int` | 受影響行數 |
| `InsertMulti().Execute()` | `int` | 插入行數 |
| `Update().Execute()` | `int` | 受影響行數 |
| `Delete().Execute()` | `int` | 受影響行數 |
| `Count()` | `int` | 匹配行數 |
| `Exists()` | `bool` | 是否存在 |

### 回傳值處理示例

```python
# Select 回傳元組，按索引取值
rows = sdk.storage.Table("users").Select("name", "age").Execute()
first_name = rows[0][0]  # 第一行第一欄 name
first_age = rows[0][1]   # 第一行第二欄 age

# 推薦：用欄位名列表 + zip 轉為字典，程式碼更可讀
cols = ["name", "age"]
rows = sdk.storage.Table("users").Select(*cols).Execute()
for row in rows:
    d = dict(zip(cols, row))
    print(d["name"], d["age"])

# ExecuteOne 回傳單筆元組或 None
row = sdk.storage.Table("users").Select("name").Where("id = ?", 1).ExecuteOne()
name = row[0] if row else None

# Insert/Update/Delete 回傳受影響行數
affected = sdk.storage.Table("users").Delete().Where("age < ?", 18).Execute()
print(f"刪除了 {affected} 條記錄")
```

## 參數化查詢

所有 WHERE 參數使用 `?` 佔位符，參數作為 `Where()` 的後續參數傳入（**不是**元組或列表）：

```python
# 正確 ✓ — 多個參數逐一傳入
sdk.storage.Table("users").Where("age > ? AND name = ?", 18, "Alice").Execute()

# 正確 ✓ — 多次 Where 呼叫
sdk.storage.Table("users").Where("age > ?", 18).Where("name = ?", "Alice").Execute()

# 錯誤 ✗ — 不要傳入元組
sdk.storage.Table("users").Where("age > ? AND name = ?", (18, "Alice")).Execute()
# 這會把整個元組當成第一個佔位符的值

# 錯誤 ✗ — 存在 SQL 注入風險
sdk.storage.Table("users").Where(f"name = '{user_input}'").Execute()
```

### Where 參數傳遞規則

```python
# Where(condition: str, *params: Any)
# params 是可變參數，逐一傳入即可

# 單個參數
.Where("name = ?", "Alice")

# 多個參數
.Where("age > ? AND age < ?", 18, 60)

# LIKE 查詢
.Where("name LIKE ?", "A%")

# IN 查詢（需要手動建構佔位符）
.Where("name IN (?, ?, ?)", "Alice", "Bob", "Charlie")
```

## 自定義儲存後端

2.8.0 起抽象層以**異步方法為原生契約**：繼承 `BaseStorage` 實現異步抽象方法，
同步 `get/set/Execute` 等由基類自動橋接提供：

```python
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder

class MyQueryBuilder(BaseQueryBuilder):
    async def aExecute(self):
        # 實現具體執行邏輯
        ...

    async def aExecuteOne(self):
        ...

    async def aCount(self):
        ...

    async def aExists(self):
        ...


class MyStorage(BaseStorage):
    async def aget(self, key, default=None):
        ...

    async def aset(self, key, value):
        ...

    # 實現其他異步抽象方法與事務連接 hook ...
    def Table(self, table_name):
        return MyQueryBuilder(self, table_name)
```

> [!TIP]
> 若不想實現事務連接路由（`conn` 關鍵字參數），保持類屬性
> `_SUPPORTS_CONN_ROUTING = False`（預設）即可，事務功能仍可用（隔離性受限）。
> 純 SQL 後端可直接繼承 `Core/Bases/sql_base.py` 的 `SQLStorageBase` +
> `SQLQueryBuilder`，只需提供連接管理與方言執行漏斗，詳見
> [儲存後端](storage-backends.md)。

## 相關文件

- [儲存後端](storage-backends.md) - sqlite / mysql / postgres 後端選擇與配置
- [核心模組 API](../api-reference/core-modules.md) - Storage 模組完整 API
- [儲存基類 API](../api-reference/auto_api/ErisPulse/Core/Bases/storage.md) - BaseStorage/BaseQueryBuilder 抽象介面
- [訊息建構器](message-builder.md) - MessageBuilder 鏈式呼叫風格參考



### 懶加载系统

# 慢載模組系統

> [!TIP]  
> **何時需要閱讀本文**：使用慢載模組或 activate_on 事件驅動激活時。若不需要則可跳過，這不會影響其他功能的使用。

ErisPulse SDK 的慢載模組系統讓模組延遲到**實際被存取時**才初始化——啟動階段只註冊占位代理，未被使用的模組不會占用啟動時間與記憶體。

## 概述

懶加載模組系統是 ErisPulse 的核心特性之一，它透過以下方式運作：

- **延遲初始化**：模組只有在第一次被存取時才會實際載入和初始化
- **透明使用**：對於開發者而言，懶加載模組與一般模組在使用上幾乎沒有差別
- **自動依賴管理**：模組依賴會在被使用時自動初始化
- **生命週期支援**：對於繼承自 `BaseModule` 的模組，會自動呼叫生命週期方法

## 工作原理

### LazyModule 類

懶加載系統的核心是 `LazyModule` 類，它是一個封裝器，在首次存取時才實際初始化模組。

### 初始化過程

當模組首次被存取時，`LazyModule` 會執行以下操作：

1. 獲取模組類的 `__init__` 參數資訊
2. 根據參數決定是否傳入 `sdk` 引用
3. 設定模組的 `moduleInfo` 屬性
4. 對於繼承自 `BaseModule` 的模組，呼叫 `on_load` 方法
5. 觸發 `module.init` 生命週期事件

## 事件驅動懶激活（activate_on）

> [!NOTE]  
> 此功能需要 ErisPulse **2.8.0+**。

`lazy_load=True` 的模組預設只在**首次屬性存取**時載入。若模組註冊了命令/事件處理器，  
傳統做法只能 `lazy_load=False` 立即載入。`activate_on` 提供了第三種選擇：**宣告觸發器，  
首個匹配事件/命令到達時自動激活模組**——既不常駐記憶體，又不遺失觸發入口。

```python
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,
            activate_on=[
                # ---- 事件觸發（被動到達，無需使用者感知）----
                "message",                                    # 類型級：任何訊息事件
                {"notice": "group_member_increase"},          # 類型 + 單個 detail_type
                {"message": ["private", "group"]},            # 類型 + 多個 detail_type

                # ---- 命令觸發（主動輸入，占位命令對 Help 可見）----
                {"command": "roll"},                          # 簡寫：命令名
                {"command": ["roll", "dice"]},                # 命令名列表
                {"command": {                                 # dict 聲明（name 必填）
                    "name": "dice",
                    "help": "擲一個骰子",
                    "usage": "/dice",
                    "group": "娛樂",
                    "aliases": ["d"],
                    "hidden": False,
                }},
            ],
        )
```

### 命令 dict 聲明參數

dict 形式鏡像 `@command()` 裝飾器的使用者級參數，用於在模組載入前就註冊占位命令：

| 參數 | 類型 | 預設 | 說明 |
|------|------|------|------|
| `name` | `str` | **必填** | 命令名；須與 `on_load` 中 `@command(name)` 一致，否則激活後占位註銷、命令不存在 |
| `help` | `str` | 回退鏈 | Help 中顯示的介紹；未聲明時按回退鏈取值（見下） |
| `usage` | `str` | 自動生成 | 用法行，預設 `{prefix}{name}` |
| `group` | `str` | `None` | 命令分組 |
| `aliases` | `list[str]` | `[]` | 別名同時註冊，**輸入別名同樣觸發激活** |
| `hidden` | `bool` | `False` | `True` 時占位命令同樣隱藏（與激活後真實命令的隱藏語義對齊）；知道命令名的使用者輸入仍可觸發 |

**不支援** `priority` / `permission` / `master`：占位命令的使命只是觸發激活，  
權限檢查由激活後的真實命令執行（占位階段攔截權限反而會讓「輸入命令激活」失效）。

### 占位命令 help 回退鏈

模組未載入時 Help 顯示的命令介紹，按以下順序取值（取到即止）：

1. dict 聲明的命令級 `help`（最精確）  
2. 模組 `get_meta()` 的 `description`  
3. 模組 `__description__` 屬性  
4. 包元數據的 `Summary`（PyPI 包簡介）  
5. 通用提示：「此命令來自懶載入模組 X，首次使用將自動載入該模組」

### 觸發語義

- **事件 stub**：以極低優先級（`ACTIVATION_STUB_PRIORITY`）註冊到對應事件管理器，  
  在所有普通處理器之後兜底觸發；激活後將當前事件轉發給模組的真實處理器  
- **命令 stub**：註冊占位命令；激活後占位註銷、真實命令接管當次觸發  
- **防重入**：`asyncio.Lock` 保證併發觸發下只激活一次  
- **作用域過濾**：stub 帶模組 owner 身份，模組未對該 Bot / 會話 / 平台啟用時不觸發  
- **失敗語義**：激活失敗進入冷卻期（`ACTIVATE_RETRY_COOLDOWN_SECS`，30 秒），  
  冷卻內事件短路避免重複嘗試；冷卻結束後再次觸發自動重試，stub 全程保留  
- **去重**：同名命令以簡寫 + dict 混合聲明時去重（dict 优先）；dict 缺 `name`  
  或事件 `detail_type` 误寫 dict 時告警並忽略  

> 架構圖與完整語義詳見 [架構概覽](../architecture.md#事件驅動懶激活activate_on觸發架構)。

## 懶加載休眠（dormant_after）

> [!NOTE]  
> 此功能需要 ErisPulse **2.11.0+**。

當懶加載的模組長期閒置時，框架可將其**歸眠**：釋放運行時資源（包括任務、連接、事件註冊等），  
但保留懶加載代理與註冊存根——模組回到「已註冊未加載」狀態。下次透過屬性存取、  
`module.call` 或 `activate_on` 事件將**透明地喚醒**（重新實例化並執行 `on_load`），  
無需任何額外的喚醒 API。歸眠後的系統狀態與「從未激活」完全一致。

### 聲明方式

```python
@staticmethod
def get_load_strategy():
    return ModuleLoadStrategy(
        lazy_load=True,
        dormant_after="30m",   # 閒置 30 分鐘自動歸眠；不聲明則永不休眠（預設）
    )
```

時間長度語法與命令治理的 `cooldown` 完全一致（例如：`90s`、`1h30m`、`1d`）。  
掃描器會以固定間隔（60 秒）進行掃描，實際歸眠時間 = 閾值 + 最多一個掃描間隔；  
也可隨時手動歸眠：`await sdk.module.sleep("模組名")`。顯式呼叫 `unload` 仍是徹底卸載（懶代理一併移除）。

### 狀態接續

歸眠前框架會觸發 `on_before_unload(reason="dormant")`（卸載流程的第一步，資源仍完好），  
模組將狀態儲存到 `sdk.storage`；喚醒後在 `on_load` 中恢復：

```python
async def on_before_unload(self, event):
    if event["reason"] in ("dormant", "reload", "disable"):
        await self.sdk.storage.aset(f"{self._module_name}:counter", self._count)

async def on_load(self, event):
    self._count = await self.sdk.storage.aget(f"{self._module_name}:counter") or 0
```

### 語意與限制

- **依賴方安全**：懶模組的依賴方透過持久代理（`sdk.<Name>`）或 `module.call` 訪問，  
  歸眠前後行為一致；直接持有真實實例引用屬反模式（會被泄漏審計器檢測到）
- **事件不達**：歸眠模組不再接收事件——需要事件喚醒的模組請同時聲明 `activate_on`  
  （事件先喚醒再轉發）；排查「命令沒反應」時，請確認模組是否處於歸眠狀態
- **喚醒失敗可自愈**：喚醒（重新初始化）失敗將進入 30 秒冷卻，冷卻後再次訪問會自動重試，  
  不會永久失效

## 配置懶加載

### 全局配置

在配置文件中啟用/禁用全局懶加載：

```toml
[ErisPulse.framework]
enable_lazy_loading = true  # true=啟用懶加載(預設)，false=禁用懶加載
```

### 模組層級控制

模組可以透過實作 `get_load_strategy()` 靜態方法來控制加載策略：

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        """返回模組加載策略"""
        return ModuleLoadStrategy(
            lazy_load=False,  # 返回 False 表示立即加載
            priority=100      # 加載優先級，數值越大優先級越高
        )
```

## 使用懶加載模組

### 基本使用

對於開發者來說，懶加載模組與普通模組在使用上幾乎沒有區別：

```python
# 透過 SDK 訪問懶加載模組
from ErisPulse import sdk

# 以下訪問會觸發模組懶加載
result = await sdk.my_module.my_method()
```

### 統一的模組獲取入口

無論是透過 SDK 屬性、模組管理器屬性訪問，還是透過 `module.get()` 查詢，
對於「已註冊但尚未加載」的懶加載模組，都會返回同一個懶加載代理，訪問其屬性才會真正觸發初始化：

```python
# 三種方式拿到的都是懶加載代理（在模組未加載時），行為一致、對使用者透明
sdk.my_module          # 觸發加載的入口
sdk.module.my_module   # 同樣返回懶加載代理
sdk.module.get("my_module")  # 也返回懶加載代理，本身不會觸發加載

# 訪問代理的任意屬性才會真正初始化模組
result = await sdk.my_module.my_method()
```

`module.get()` 是**查詢**介面，本身不觸發加載：
- 模組已加載 → 返回真實實例
- 模組已註冊但未加載 → 返回懶加載代理（訪問屬性才初始化）
- 模組未註冊 → 返回 `None`

如需顯式觸發加載，請使用 `await sdk.load_module("my_module")`。

### 異步初始化

對於需要異步初始化的模組，建議先顯式加載：

```python
# 先顯式加載模組
await sdk.load_module("my_module")

# 然後使用模組
result = await sdk.my_module.my_method()
```

### 同步初始化

對於不需要異步初始化的模組，可以直接訪問：

```python
# 直接訪問會自動同步初始化
result = sdk.my_module.some_sync_method()
```

## 最佳實踐

選擇載入策略時，可參考以下決策流程：

```mermaid
flowchart TD
    A["模組宣告<br/>get_load_strategy()"] --> B{"需要啟動即就緒<br/>或高頻觸發？"}
    B -->|"是"| C["lazy_load=False<br/>立即載入"]
    B -->|"否"| D{"註冊了命令 / 事件處理器？"}
    D -->|"是"| E["lazy_load=True + activate_on<br/>事件/命令到達時激活"]
    D -->|"否"| F["lazy_load=True<br/>首次屬性存取時載入"]
    C --> G["啟動時呼叫 on_load()"]
    E --> H["註冊 stub → 觸發時實例化"]
    F --> I["LazyModule 代理"]
```

### 推薦使用懶載入的場景（lazy_load=True）

- 被動呼叫的工具類（如資料查詢模組、格式轉換器等，僅在其他模組呼叫時才需要）
- 註冊命令/事件處理器但非高頻使用的模組——配合 `activate_on` 聲明觸發器，首個匹配事件/命令到達時自動激活，無需放棄懶載入

### 推薦禁用懶載入的場景（lazy_load=False）

- 需要在啟動時立即就緒的模組（如為其它模組提供基礎服務的核心模組）
- 高頻觸發的監聽器（每條訊息都要處理）——`activate_on` 轉發有一次激活開銷，高頻場景立即載入更直接
- 定時任務模組
- 需要在應用啟動時就初始化的模組

> `priority` 參數控制立即載入模組間的初始化順序，數值越大越先初始化。同優先級的模組按註冊順序載入。

## 注意事項

1. 如果您的模組使用了懶加載，如果其他模組從未在 ErisPulse 內進行過呼叫，則您的模組永遠不會被初始化。
2. 如果您的模組中包含了例如監聽事件的模組，或其它主動監聽類似模組，有兩種選擇：聲明 `activate_on` 觸發器（保持懶加載，事件到達時自動激活），或聲明需要立即被加載（`lazy_load=False`），否則會影響您模組的正常業務。
3. 我們不建議您禁用懶加載，除非有特殊需求，否則它可能為您帶來例如依賴管理和生命週期事件等的問題。
4. `activate_on` 的命令 dict 聲明中，`name` 必須與模組 `on_load` 中 `@command()` 註冊的真實命令名一致——否則模組激活後占位命令註銷，聲明與實現不一致的命令將不存在。

## 相關文件

請依下一步意圖選擇：

- **不清楚該選哪種載入策略（立即載入 / 懶載入 / activate_on）** → [模組最佳實踐](../developer-guide/modules/best-practices.md)
- **休眠與卸載時，背景任務、連線等資源的回收鏈路** → [所有權（owner）系統](ownership.md)
- **從頭開發一個模組** → [模組開發指南](../developer-guide/modules/getting-started.md)



### 生命周期管理

# 生命周期管理

> [!TIP]
> **什麼時候需要讀這篇**：需要訂閱框架生命周期事件（啟動 / 加載 / 狀態變化）時。不需要則跳過，不影響其它功能的使用。

> **讀完你會知道**：生命周期事件的註冊 / 觸發 / 定向傳播機制，四套觸發 API 的
> 差異與選用，以及框架預埋的全部鈎子斷點（core / module / adapter / server / message
> 等）各自的資料格式。
>
> **本篇不涉及**：模組自身要實現的生命周期方法（`on_load` / `on_unload`，見
> [模組開發指南](../developer-guide/modules/getting-started.md)）；啟動鏈路各階段的
> 來龍去脈（見[啟動流程與手動控制](startup.md)）。

想在模組加載失敗、配置被修改、訊息發出、命令執行這些節點上收到通知並執行自己的
邏輯（審計、統計、告警、聯動），訂閱框架生命周期事件即可——框架在每個關鍵節點
預埋了鈎子斷點，`@sdk.lifecycle.on("事件名")` 一行接入，本文末尾附全部斷點一覽。

系統支援三種觸發方式：
- `await lifecycle.emit("event", data)` — 精簡版，傳遞任意資料（`to="Owner"` 時定向投遞）
- `lifecycle.emit_sync("event", data)` — 同步版（用於非異步上下文）
- `await lifecycle.submit_event("event", ...)` — 兼容舊版，自動建構標準事件格式

## 事件處理機制

### 註冊處理器

```python
from ErisPulse import sdk

# 裝飾器模式
@sdk.lifecycle.on("module.load")
async def on_module_load(data):
    print(f"模組加載: {data}")

# 程式化註冊
sdk.lifecycle.register("module.load", on_module_load, priority=10)

# 取消註冊
sdk.lifecycle.unregister("module.load", on_module_load)

# 按所有者批量取消註冊（模組/適配器卸載時框架自動調用）
removed = sdk.lifecycle.unregister_by_owner("MyModule")
print(f"清理了 {removed} 個生命周期鈎子")
```

### 優先級

處理器支援 `priority` 參數，數值越大越先執行（與模組加載器一致）：

```python
@sdk.lifecycle.on("adapter.event.receive", priority=10)  # 最先執行
async def first_handler(data):
    pass

@sdk.lifecycle.on("adapter.event.receive", priority=0)  # 後執行
async def second_handler(data):
    pass
```

### 點式結構事件

觸發具體事件時，也會觸發其父級事件：
- 觸發 `module.load` 時，也會觸發 `module`
- 觸發 `adapter.event.receive` 時，也會觸發 `adapter.event` 和 `adapter`

### 通配符

註冊 `*` 捕獲所有事件：

```python
@sdk.lifecycle.on("*")
async def on_anything(data):
    print(f"收到事件: {data}")
```

### 定向傳播（emit to=）

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

`emit()` 指定 `to` 參數後進入定向傳播：事件只分發給以該擁有者（owner）身份註冊的
處理器（模組在 `on_load` 內註冊的鈎子自動歸屬本模組），其它模組與通配符 `*`
處理器不感知。

```python
# 投遞方：事件只投給 Chat 模組註冊的鈎子
await sdk.lifecycle.emit("message_received", {"text": "hi"}, to="Chat")

# 訂閱方（Chat 模組內）：註冊同名鈎子，owner 在註冊時自動記錄
@sdk.lifecycle.on("message_received")
async def on_message_received(data): ...

@sdk.lifecycle.on("message")   # 點式父級前綴同樣生效（按 owner 過濾）
async def on_any(data): ...
```

- 目標 owner 無已註冊鈎子 → 事件**不被消費**（可用 `has_handlers()` 提前探測）
- `data` 為 dict 時自動攜帶 `_trace_id`（不覆蓋已有值）
- `emit_sync` / `submit_event` 同樣支援 `to=` 參數
- 模組間通訊的三層模型（RPC / 定向 / 廣播）見
  [模組間通訊](module-communication.md)

### 一次性註冊（once）

從 2.7.0 起，`lifecycle.once()` 註冊的處理器在**觸發一次後自動註銷**，適合"首次就緒"這類一次性鈎子：

```python
@sdk.lifecycle.once("core.init.complete")
async def on_first_ready(data):
    print("首次就緒，後續不再觸發")
```

- 與 `on()` 同優先級參數語意（`priority` 數值越大越先執行）
- 自動註銷，無需手動 `unregister`
- 同步/異步處理器均支援

### 監聽者查詢（has_handlers）

熱路徑短路場景可先用 `has_handlers()` 判斷是否有監聽者，避免無謂的事件遍歷與任務調度：

```python
if sdk.lifecycle.has_handlers("message.sending"):
    await sdk.lifecycle.emit("message.sending", send_ctx)
```

- 覆蓋**精確事件名、通配符 `*`、父級事件**三種匹配
- 無任何監聽者時返回 `False`，可安全跳過 `emit`

## 鈎子斷點一覽

一條訊息從平台進入框架到處理完成的典型生命週期事件時序：

```mermaid
sequenceDiagram
    participant P as 平台
    participant A as 适配器
    participant F as 框架核心
    participant M as 模块处理器

    P->>A: 原生事件到达
    A->>F: adapter.event.receive（最早期）
    F->>F: event.pre_process（处理器执行前）
    F->>M: 分发到处理器（命令/消息/通知等）
    M->>M: command.matched / command.executed
    M->>F: event.reply()
    F->>F: message.sending（发送前）
    F->>A: SendDSL 发送
    A->>P: 发送到平台
    A->>F: message.sent（发送完成）
    F->>F: adapter.event.dispatched（分发完成）
```

框架內建了以下鈎子斷點，使用者可以透過 `@sdk.lifecycle.on()` 監聽任意斷點以實現自訂邏輯。

### 核心初始化

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `core.init.start` | SDK 初始化開始 | `{}` |
| `core.init.stage` | 初始化各階段開始（背景發射） | `{"stage": str}`，取值 `discovery` / `adapter_register` / `adapter_start` / `module_register` / `module_init` / `adapter_start_deferred` / `router_start` |
| `core.init.complete` | SDK 初始化完成 | `{"duration": float, "success": bool, "stages": {stage: float}, "adapters": {"enabled": [str], "disabled": [str]}, "modules": {"enabled": [str], "disabled": [str]}, "error": str(僅失敗時)}` |
| `core.uninit.complete` | SDK 反初始化完成 | `{"duration": float, "success": bool, "adapters_closed": int, "modules_unloaded": int, "module_properties_cleared": int, "module_properties_to_clear": [str], "error": str(僅失敗時)}` |

**範例：啟動進度展示**

```python
@sdk.lifecycle.on("core.init.stage")
def show_stage(data):
    print(f"[啟動] 進入階段: {data['stage']}")
```

### 配置變更

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `config.set` | 配置項被修改 | `{"key": str, "old_value": Any, "new_value": Any}` |
| `config.updated` | 外部編輯 config.toml 後檢測到整樹變更 | `{"old_config": dict, "new_config": dict, "config_file": str}` |

**範例：配置審計**

```python
@sdk.lifecycle.on("config.set")
def audit_config(data):
    print(f"[審計] {data['key']}: {data['old_value']} -> {data['new_value']}")
```

### 模組生命週期

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `module.register` | 模組類註冊到管理器 | `{"module_name": str, "success": bool}` |
| `module.load` | 模組載入完成（實例化成功）；失敗時 payload 預留額外攜帶 `"error": str, "traceback": str`（失敗現場亦可經 `module.last_error(名字)` 查詢） | `{"module_name": str, "success": bool}` |
| `module.init` | 模組初始化完畢（含懶加載） | `{"module_name": str, "success": bool}` |
| `module.before_unload` | 卸載流水線第一步（先於 `on_unload` 與資源回收；模組實例鈎子 `on_before_unload` 同步觸發） | `{"module_name": str, "reason": str}`；`reason` 取值：`unload` / `reload` / `disable` / `cascade` / `dormant` |
| `module.sleep` | 模組歸眠完成（懶加載休眠：資源已釋放，存取時自動喚醒） | `{"module_name": str, "success": bool}` |
| `module.unload` | 模組卸載或禁用（`disable` 與 `unload` 對等通知依賴方，`on_dependency_lost` 契約含"禁用"） | `{"module_name": str, "success": bool, "reason": str}`；`reason` 取值：`unload` / `reload` / `disable` / `cascade` / `dormant` |
| `module.rollback` | 熱重載失敗回滾完成（快照恢復 + 重放舊實例 `on_load` 之後） | `{"module_name": str, "success": bool}`；`success` 表示重放 `on_load` 是否成功（False 時舊實例停留在已收尾態） |
| `module.reload` | 模組熱重載完成（含級聯重載依賴者） | `{"module_name": str, "success": bool, "full": bool, "duration_ms": int}`；單模組額外攜帶 `"identity_changed": bool`（False = 進程內可能仍運行舊程式碼，如 C 扩展快取）與 `"version_old": str, "version_new": str`；全量重載（`reload_all`）時 `module_name` 為 `"All"`，payload 預留額外攜帶 `"results": dict[str, bool]` |

> **模組實例鈎子 `on_before_unload`**：與 `module.before_unload` 事件對應的可選生命週期方法——`event["reason"]` 標註來意，適合在資源釋放前把狀態保存到 `sdk.storage`，喚醒 / 重載後在 `on_load` 中恢復（懶加載休眠的狀態接續即基於此）。鈎子失敗僅告警，不阻塞卸載流程。

### 适配器生命週期

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `adapter.load` | 适配器註冊完成 | `{"platform": str, "success": bool}` |
| `adapter.reload` | 适配器程式級熱重載完成 | `{"adapter_name": str, "success": bool, "full": bool, "duration_ms": int, "identity_changed": bool, "version_old": str, "version_new": str, "was_started": bool, "source": str}`；`identity_changed=False` = 進程內可能仍運行舊程式碼 |
| `adapter.rollback` | 适配器熱重載失敗回滾完成（恢復舊註冊態之後） | `{"adapter_name": str, "replayed": bool, "success": bool}`；`replayed=True` 表示已重放舊實例的 `start()`，`success` 表示重放是否成功 |
| `adapter.start` | 适配器啟動 | `{"platforms": [str]}` |
| `adapter.status.change` | 适配器狀態變化 | `{"platform": str, "status": str, "retry_count": int, "error": str(僅失敗時)}`；status 完整取值：`starting` / `started` / `start_failed` / `stopping` / `stopped` / `stop_failed` / `skipped-dependency` / `disabled` |
| `adapter.stop` | 适配器關閉 | `{"platforms": [str]}` |
| `adapter.stopped` | 适配器關閉完成 | `{"platforms": [str]}` |
| `adapter.bot.online` | Bot 上線 | `{"platform": str, "bot_id": str, "info": dict, "status": str}` |
| `adapter.bot.offline` | Bot 下線 | `{"platform": str, "bot_id": str, "status": str}` |

### 事件接收與處理

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `adapter.event.receive` | 收到外部平台事件（最早期） | `{"platform": str, "event_type": str, "raw_event_type": str}` |
| `adapter.event.blocked` | 中間件否決事件（返回 `False`，事件被丟棄不進入任何處理器） | `{"middleware": str, "platform": str, "event_type": str, "detail_type": str, "event": dict, "_trace_id": str}` |
| `adapter.event.dispatched` | 事件分發完成 | `{"platform": str, "event_type": str, "raw_event_type": str, "onebot_handlers_count": int}` |
| `event.pre_process` | 事件處理器開始執行前 | `{"event_type": str, "platform": str, "detail_type": str}` |

**範例：事件統計**

```python
event_counter = {}

@sdk.lifecycle.on("adapter.event.receive")
def count_events(data):
    platform = data["platform"]
    event_counter[platform] = event_counter.get(platform, 0) + 1

@sdk.lifecycle.on("adapter.event.dispatched")
def log_unhandled(data):
    if data["onebot_handlers_count"] == 0:
        print(f"[未處理] {data['platform']}/{data['event_type']}")
```

### 消息發送

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `message.sending` | 消息即將發送 | `{"platform": str, "method": str, "detail_type": str, "target_id": str, "bot_id": str}` |
| `message.sent` | 消息發送完成 | `{"platform": str, "method": str, "detail_type": str, "target_id": str, "bot_id": str}` |

**範例：消息發送審計**

```python
@sdk.lifecycle.on("message.sending")
def log_sending(data):
    print(f"[發送] -> {data['platform']}/{data['detail_type']}/{data['target_id']} via {data['method']}")
```

### 命令系統

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `command.matched` | 命令被匹配並即將執行 | `{"command": str, "args": list[str], "platform": str, "user_id": str}` |
| `command.executed` | 命令執行完成 | `{"command": str, "args": list[str], "platform": str, "user_id": str, "success": bool, "error": str(僅失敗時)}` |

**範例：命令統計**

```python
@sdk.lifecycle.on("command.matched")
def count_commands(data):
    print(f"[命令] /{data['command']} from {data['user_id']}@{data['platform']}")
```

### HTTP 路由

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `server.request` | HTTP 請求接收 | `{"method": str, "path": str, "client_ip": str, "request_id": str}` |
| `server.response` | HTTP 回應發送 | `{"method": str, "path": str, "status_code": int, "client_ip": str, "request_id": str}` |

> `request_id` 即 [X-Request-ID 請求關聯 ID](router.md#請求關聯-idx-request-id)：優先沿用客戶端請求頭，否則自行產生 UUID，可用它把請求與回應兩條事件串聯。

**範例：請求日誌**

```python
@sdk.lifecycle.on("server.response")
def log_http(data):
    print(f"[HTTP] {data['method']} {data['path']} -> {data['status_code']}")
```

### WebSocket

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `server.start` | 路由伺服器啟動 | `{"base_url": str, "host": str, "port": int, "success": bool, "error": str(僅失敗時)}` |
| `server.stop` | 路由伺服器停止 | `{}` |
| `server.websocket.connect` | WebSocket 連接建立 | `{"path": str, "module_name": str, "client_ip": str}` |
| `server.websocket.disconnect` | WebSocket 連接斷開 | `{"path": str, "module_name": str, "reason": str, "error": str(僅異常時)}` |

**範例：WebSocket 連接監控**

```python
@sdk.lifecycle.on("server.websocket.connect")
def on_ws_connect(data):
    print(f"[WS] 連接: {data['path']} from {data['client_ip']}")

@sdk.lifecycle.on("server.websocket.disconnect")
def on_ws_disconnect(data):
    print(f"[WS] 斷開: {data['path']} ({data['reason']})")
```

### 存儲連接狀態

儲存後端連接池的建立、故障與恢復（均背景發射，不阻塞儲存操作）：

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `storage.ready` | 儲存後端連接池就緒（每事件循環首次建池成功） | `{"backend": str}` |
| `storage.unreachable` | 連接重試耗盡進入冷卻期（期間操作快速失敗） | `{"backend": str, "error": str, "cooldown": float}` |
| `storage.recovered` | 冷卻結束重連成功，儲存恢復可用 | `{"backend": str}` |

**範例：儲存故障告警**

```python
@sdk.lifecycle.on("storage.unreachable")
def alert_storage_down(data):
    print(f"[告警] 儲存後端 {data['backend']} 不可達: {data['error']}，{data['cooldown']}s 後自動重連")

@sdk.lifecycle.on("storage.recovered")
def notify_storage_back(data):
    print(f"[恢復] 儲存後端 {data['backend']} 已恢復可用")
```

### HTTP 客戶端

`sdk.client` 的請求與連接事件（均背景發射）：

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `client.request.success` | HTTP 請求成功 | `{"method": str, "url": str, "status": int, "elapsed": float}` |
| `client.request.failed` | HTTP 請求重試耗盡最終失敗 | `{"method": str, "url": str, "error": str, "attempts": int, "elapsed": float}` |
| `client.ws.connect` | WebSocket 連接建立 | `{"url": str}` |

### 國際化

| 鈎子名稱 | 觸發時機 | 資料 |
|---------|---------|------|
| `i18n.language.changed` | 框架語言切換（`i18n.set_language`） | `{"language": str, "previous": str}` |

## 標準事件定義

```python
STANDARD_EVENTS = {
    "core": ["init.start", "init.stage", "init.complete", "uninit.complete"],
    "module": ["load", "before_unload", "init", "sleep", "unload", "register", "reload"],
    "adapter": [
        "load", "start", "status.change", "reload", "stop", "stopped",
        "event.receive", "event.blocked", "event.dispatched",
        "bot.online", "bot.offline",
    ],
    "server": [
        "start", "stop",
        "request", "response",
        "websocket.connect", "websocket.disconnect",
    ],
    "event": ["pre_process"],
    "message": ["sending", "sent"],
    "command": ["matched", "executed"],
    "config": ["set", "updated"],
    "storage": ["ready", "unreachable", "recovered"],
    "client": ["request.success", "request.failed", "ws.connect"],
    "i18n": ["language.changed"],
}
```

## 完整 API 參考

### 註冊與取消

| 方法 | 說明 |
|------|------|
| `@lifecycle.on(event, *, priority=0)` | 裝飾器註冊處理器 |
| `lifecycle.register(event, handler, *, priority=0)` | 程式化註冊 |
| `lifecycle.unregister(event, handler=None)` | 取消註冊（handler=None 時取消該事件全部處理器） |

### 觸發

| 方法 | 說明 |
|------|------|
| `await lifecycle.emit(event, data=None, *, to=None)` | 異步觸發，處理器**並行執行**（互不阻塞，返回時全部完成），返回非 None 值按優先級順序回放鏈式替換 data；`to` 指定 owner 時定向投遞 |
| `lifecycle.fire(event, data=None, *, to=None)` | **後台發射（扔桶即走）**：處理器在後台任務中並行執行、不等待、無返回值；無監聽者時零開銷。適用於高頻熱路徑與純觀測事件；關停序列與順序敏感消費（如 `config.set`）請用 `emit` |
| `lifecycle.emit_sync(event, data=None, *, to=None)` | 同步觸發，異步處理器以 create_task 調度 |
| `await lifecycle.submit_event(event_type, *, source, msg, data, to=None, background=False)` | 兼容舊版，自動建構標準事件格式；`background=True` 時走 `fire` 後台發射 |

**四套觸發 API 對照**：

| 方法 | 調用形態 | 是否等待處理器完成 | 典型場景 |
|------|---------|------------------|---------|
| `emit` | `await`（異步） | **等待**——處理器並行執行，返回時全部完成，返回值鏈式回放 | 常規觸發；順序敏感消費（`config.set`）與關停序列必須用它 |
| `fire` | 直接調用（同步返回） | **不等待**——後台任務並行執行，無返回值；無監聽者時零開銷 | 高頻熱路徑與純觀測事件（`server.request` / `storage.ready`） |
| `emit_sync` | 直接調用（同步） | 同步處理器立即完成；異步處理器以 `create_task` 調度（返回值無法回傳） | 非異步上下文（同步代碼）中觸發事件 |
| `submit_event` | `await`（異步） | 等待（`background=True` 時同 `fire` 不等待） | 兼容舊版：自動建構標準事件格式（`source` / `msg` / `timestamp`） |

### 工具

| 方法 | 說明 |
|------|------|
| `lifecycle.start_timer(timer_id)` | 開始計時 |
| `lifecycle.get_duration(timer_id)` | 獲取已持續時間（秒） |
| `lifecycle.stop_timer(timer_id)` | 停止計時並返回持續時間 |
| `lifecycle.list_hooks()` | 列出所有已註冊鈎子及處理器數量 |
| `lifecycle.clear()` | 清除所有處理器和計時器 |

## 模組中使用示例

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse import sdk

class Main(BaseModule):
    async def on_load(self, event):
        # 實現簡單的訊息統計
        self.msg_count = 0
        
        @sdk.lifecycle.on("adapter.event.receive")
        async def count(data):
            if data["event_type"] == "message":
                self.msg_count += 1
        
        # 監控所有命令
        @sdk.lifecycle.on("command.matched")
        async def log_cmd(data):
            sdk.logger.info(f"命令執行: /{data['command']} by {data['user_id']}")
        
        # 配置變更審計
        @sdk.lifecycle.on("config.set")
        def audit(data):
            sdk.logger.info(f"配置變更: {data['key']} = {data['new_value']}")
```

## 後台任務歸屬與自動取消

> [!NOTE]  
> 本特性需要 ErisPulse **2.8.0+**。

模組建立的 asyncio 後台任務若未在 `on_unload` 中取消，會持有 `self` 引用導致模組實例無法被回收（熱重載後舊實例殘留）。框架提供以下兜底機制：

- **`self.spawn(coro)`**（模組內推薦）：任務自動歸屬模組名，模組卸載時框架在 `on_unload` **之後**兜底取消未結束的任務並記錄警告  
- **`spawn_background(coro)`**（`ErisPulse.runtime`）：自動捕獲當前 `owner_scope` 上下文；`cancel_owner_tasks(owner)` 按歸屬取消，`cancel_all_background_tasks()` 供 `sdk.uninit()` 兜底  
- **`await_with_timeout(awaitable, timeout)`**（`ErisPulse.runtime`）：到點即返回的帶超時等待——超時後對內部任務發起取消並立即拋 `TimeoutError`，不像 `asyncio.wait_for` 那樣等吞掉取消的協程退出；關閉 / 卸載鏈路裡的框架超時統一走它  
- **適配器**：關閉時對平台名下的後台任務同樣兜底取消  

**主迴圈註冊前的任務**（2.12+）：`spawn_background()` 與 `run_main_loop()`  
在無可用主迴圈時不再建立臨時事件迴圈，而是進入待發佇列（上限  
`PENDING_TASK_QUEUE_MAX`，預設 1024）；`sdk.run()` 註冊主迴圈時統一沖佇列。  
佇列滿時丟棄新任務並告警；按 owner 取消會同時移除該 owner 的待發任務；  
退出時仍有滯留任務會告警並丟棄。`run_main_loop()` 在入隊路徑返回 `None`。

```python
async def on_load(self, event):
    # 推薦：後台任務用 self.spawn()，卸載時框架自動兜底取消
    self.spawn(self._poll())

async def on_unload(self, event):
    # 精細控制的場景仍建議自行取消並等待收尾
    if self._poll_task:
        self._poll_task.cancel()
        await asyncio.gather(self._poll_task, return_exceptions=True)

async def _poll(self):
    while True:
        await asyncio.sleep(60)
        ...
```

> [!IMPORTANT]  
> 框架兜底是**強制 cancel**（`cancel_owner_tasks`），它發生在 `on_unload` 返回之後。因此需要優雅收尾的任務（flush 缓衝、持久化狀態、關閉連接）**必須**在 `on_unload` 裡自行 `cancel()` + `await` 完成——別指望兜底能保留收尾邏輯。框架只保證「不殘留持有 `self` 的任務」，不保證「優雅」。需要 `await` 結果的任務請直接 `await`，不要丟給後台任務。

## 注意事項

1. **處理器可以是同步或異步**：系統自動識別並正確調用
2. **資料傳遞**：`emit()` 模式下，處理器返回非 None 值會修改傳遞給後續處理器的 data
3. **事件命名規範**：建議使用點式結構命名事件，便於使用父級監聽
4. **錯誤隔離**：單個處理器異常不會影響其他處理器執行
5. **同步觸發限制**：`emit_sync()` 中異步處理器以 fire-and-forget 方式調度，返回值無法回傳
6. **生命周期清理**：調用 `sdk.uninit()` 時，所有已註冊的處理器和計時器會被清理
7. **加載優先性**：如需在框架初始化階段就監聽事件，建議設置高優先級並禁用懶加載

## 相關文件

按下一步意圖選擇：

- **想看事件從適配器到處理器的全鏈路怎麼流動** → [架構概覽](../architecture.md)
- **寫模組時該實現哪些生命周期方法（on_load / on_unload）** → [模組開發指南](../developer-guide/modules/getting-started.md)
- **想兜底後台任務與資源回收** → [歸屬權（owner）系統](ownership.md)
- **啟動鏈路各階段（`core.init.*` 事件的來源）** → [啟動流程與手動控制](startup.md)
- **生命周期事件的使用建議** → [模組最佳實踐](../developer-guide/modules/best-practices.md)



### 路由系统

# 路由管理器

> [!TIP]
> **什麼時候需要閱讀這篇**：需要 HTTP / WebSocket / SSE 路由（含連接池廣播）時。不需要則跳過，不會影響其他功能的使用。

ErisPulse 路由管理器提供統一的 HTTP、WebSocket 和 SSE 路由管理，支援多適配器路由註冊和生命週期管理。路由、請求、WebSocket/SSE 與回應均透過 ErisPulse 自有抽象層表達（後端無關），邊界層負責翻譯到目前的 web 栈（目前為 FastAPI + Uvicorn）。

## 概述

路由管理器的主要功能：

- **裝飾器路由**：支援 `@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` / `@sse` 裝飾器快速註冊
- **自動注入**：路由處理器無需導入 FastAPI 類型，框架自動注入抽象物件
- **回應抽象**：處理器返回 ErisPulse 自有回應類別（JSON / 文字 / HTML / 重定向 / 檔案 / 流），後端無關、統一翻譯
- **路由分組**：支援帶前綴和版本號的 `RouteGroup`
- **路由中間件**：支援 glob 模式匹配的請求攔截
- **速率限制**：內建滑動視窗限流
- **CORS 支援**：一鍵開啟跨域資源共用
- **安全頭**：自動添加安全回應頭
- **自動文件**：基於 OpenAPI 的互動式文件
- **WebSocket 支援**：完整的 WebSocket 連線管理、自訂驗證和生命週期鉤子
- **生命週期整合**：與 ErisPulse 生命週期系統深度整合
- **SSL/TLS 支援**：支援 HTTPS 和 WSS 安全連線
- **主頁入口**：支援模組在根路由 `/` 註冊快速入口按鈕，支援國際化

## 抽象類型

ErisPulse 提供了服務端抽象類型，使模組無需直接依賴底層 web 框架：

| 抽象類型 | 說明 |
|---------|------|
| `HttpRequest` | HTTP 請求封裝（後端無關，`.raw` 為逃生艙） |
| `WebSocketConnection` | 服務端 WebSocket 連接抽象（自有收發方法 / 載荷模型 / 生命週期鉤子） |
| `WebSocketDisconnect` | WebSocket 斷開異常（自有異常體系，屬性 `code` / `reason`） |
| `WSMessage` | WebSocket 消息載荷模型（`TEXT` / `BINARY` / `CLOSE` / `ERROR`） |
| `WebSocketCloseCode` | WebSocket 關閉碼常量（`NORMAL` / `GOING_AWAY` / `POLICY_VIOLATION` / `INTERNAL_ERROR` 等） |
| `ClientAddress` | 客戶端地址（`host` / `port`） |
| `ConnectionState` | 連接級狀態儲存（屬性與字典訪問） |
| `SseEmitter` | SSE 事件發送器（後端無關，`request` 為 `HttpRequest \| None`） |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | JSON / 純文本 / HTML 响應語義模型 |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | 重定向 / 文件 / 流式響應語義模型 |

> `WebSocketConnection` 繼承自 `WebSocketConnectionBase`，與客戶端 WebSocket (`ClientWebSocket`) 共享相同的 send/receive/iter/close 接口。客戶端和服務端 WebSocket 可以使用相同的業務邏輯代碼。  
>  
> 請求、WebSocket 與 SSE 的公共契約全部為 ErisPulse 自有類型；底層原生物件僅通過 `.raw` 訪問，或由處理器標註原生 `fastapi.WebSocket` / 返回原生 `fastapi.Response` 時透傳。這些原生透傳均為**逃生艙**（非穩定契約），業務代碼應優先使用自有抽象類型。

### 响應模型（後端無關）

路由處理器可直接返回 ErisPulse 自有響應類（從根包導入），由路由邊界統一翻譯為當前 web 栈響應；公共契約不依賴任何具體 web 框架的響應類型。所有響應類共用 `status_code`（默認 200）、`headers`（`dict[str, str]`）與 `media_type` 字段。

| 响應類 | 構造參數 | 說明 |
|--------|---------|------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSON 數據，默認 `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | 純文本，默認 `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML 文本，默認 `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | 重定向，默認 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | 文件響應，可指定下載文件名 |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | 流式響應，同步/異步字節迭代器均可 |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | 原始字節響應基類（`ErisPulse.Core.Bases.HttpResponse`） |

```python
from ErisPulse import (
    JsonResponse,
    TextResponse,
    HtmlResponse,
    RedirectResponse,
    FileResponse,
    StreamResponse,
)

@router.get("/json")
async def get_json():
    return JsonResponse({"ok": True}, status_code=200, headers={"X-Custom": "1"})

@router.get("/text")
async def get_text():
    return TextResponse("plain text")

@router.get("/page")
async def get_page():
    return HtmlResponse("<h1>Hello</h1>")

@router.get("/old")
async def old_path():
    return RedirectResponse("/new", status_code=307)

@router.get("/file")
async def download():
    return FileResponse("/srv/files/report.pdf", filename="report.pdf")

@router.get("/stream")
async def stream():
    async def gen():
        yield b"chunk1"
        yield b"chunk2"
    return StreamResponse(gen(), media_type="application/octet-stream")
```

> 狀態碼、響應頭與媒體類型在邊界翻譯時原樣保留；`FileResponse` / `StreamResponse` 由當前 web 栈的對應傳輸實現承載。

## 裝飾器路由（推薦）

### 註冊形態：單參（推薦）與雙參

裝飾器路由支援兩種形態，**推薦單參**——與命令 / 事件觸發器一致，命名空間自動歸屬當前模組：

```python
from ErisPulse import router

# 單參（推薦）：自動歸屬 模組名/hello → 實際路徑 /my_module/hello
@router.get("/hello")
async def hello():
    return {"ok": True}

# 單參 WebSocket：@ws("chat") → /my_module/chat
@router.ws("chat")
async def chat(ws):
    ...

# 雙參：顯式指定模組名（規則不變，跨模組/工具程式碼註冊時使用）
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> 單參形態要求在模組/適配器**載入上下文**中註冊（載入期框架已注入歸屬）；
> 在無歸屬上下文處呼叫會拋 `ValueError` 並提示顯式傳入模組名。

### HTTP 裝飾器

```python
from ErisPulse import router, HttpRequest

# 也可顯式標註抽象類型
@router.post("/data")
async def post_data(request: HttpRequest):
    data = await request.json()
    return {"received": data}

@router.put("/data/{item_id}")
async def update_data(request):
    return {"updated": True}

@router.delete("/data/{item_id}")
async def delete_data(request):
    return {"deleted": True}
```

> **自動注入規則**：當處理器第一個參數名為 `request` 或 `req` 且無 FastAPI 類型註解時，框架自動注入 `HttpRequest`。無參數或非請求參數名的處理器不受影響。

#### 回應返回約定（2.10+）

處理器可返回自有回應物件、元組約定或 `respond()` 幫助函數，邊界層統一翻譯：

```python
from ErisPulse import JsonResponse, TextResponse, respond

# 直接返回自有回應物件（推薦）
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# 元組約定：按 body 類型智能落型
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → 文本回應；bytes/bytearray → 原始字節回應；dict/list → JSON 回應
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# respond() 返回自有 JsonResponse，message 僅合併進 dict 回應體
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **元組約定**：`(body, status_code)` / `(body, status_code, headers)`；`str` → `TextResponse`、`bytes` / `bytearray` → 原始字節 `HttpResponse`、`dict` / `list` → `JsonResponse`，其餘類型按 JSON 處理
- **裸返回**：dict / str 保持既有原生行為不變
- **原生透傳**：返回當前 web 栈的原生 `Response` 對象時原樣透傳，作為**逃生艙**（非穩定契約，優先使用自有回應類）

路徑 / 查詢參數直接用 FastAPI 原生註解即可（`item_id: int`、`page: int = 1`），
中間件見[路由中間件](#路由中間件)一節。

### WebSocket 裝飾器

```python
from ErisPulse import (
    WebSocketConnection,
    WebSocketDisconnect,
    WebSocketCloseCode,
    WSMessage,
)

# 基本 WebSocket（單參形態）：顯式捕獲自有斷開異常
@router.ws("ws")
async def websocket_handler(ws: WebSocketConnection):
    while True:
        try:
            msg = await ws.receive_text()
        except WebSocketDisconnect as e:
            print(f"斷開: code={e.code}, reason={e.reason}")
            break
        await ws.send_text(f"Echo: {msg}")

# 帶生命週期鈎子的 WebSocket
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"用戶斷開: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"連接錯誤: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 自有消息載荷模型：按類型分發文字 / 二進位 / 關閉事件
@router.ws("/ws/room")
async def room(ws: WebSocketConnection):
    async for msg in ws.iter_messages():
        if msg.type == WSMessage.TEXT:
            await ws.send_text(msg.data)
        elif msg.type == WSMessage.BINARY:
            await ws.send_bytes(msg.data)
    print(f"連接已關閉: code={ws.close_code}, reason={ws.close_reason}")

# 主動關閉：關閉碼使用自有常量
@router.ws("/ws/guarded", auto_accept=False)
async def guarded(ws: WebSocketConnection):
    if ws.query_params.get("token") != "secret":
        await ws.close(code=WebSocketCloseCode.POLICY_VIOLATION, reason="denied")
        return
    await ws.accept()

# 帶認證的 WebSocket（令牌從環境變數讀取，勿在程式碼中硬編碼）
import os

async def ws_auth(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    expected = os.environ.get("ERISPULSE_WS_TOKEN", "")
    return bool(expected) and token == expected

@router.ws("secure_ws", auth_handler=ws_auth)
async def secure_ws_handler(ws):
    while True:
        data = await ws.receive_text()
        await ws.send_text(f"Echo: {data}")
```

`WebSocketConnection` 的公共屬性與狀態：

| 屬性 / 方法 | 類型 | 說明 |
|-------------|------|------|
| `ws.url` / `ws.base_url` | `str` | 連接 URL / 基礎 URL |
| `ws.headers` | `HttpHeaders` | 請求頭（只讀、大小寫不敏感） |
| `ws.query_params` / `ws.path_params` / `ws.cookies` | `dict` | 查詢參數 / 路徑參數 / Cookie |
| `ws.client` | `ClientAddress \| None` | 客戶端位址（`host` / `port`） |
| `ws.state` | `ConnectionState` | 連接級狀態（屬性與字典讀寫） |
| `ws.closed` / `ws.close_code` / `ws.close_reason` | `bool` / `int \| None` / `str \| None` | 連接關閉狀態與關閉原因 |
| `receive_text` / `receive_bytes` / `receive_json` | `str` / `bytes` / `dict` | 語義接收；斷開時拋出 `WebSocketDisconnect` |
| `receive_message` / `iter_messages` | `WSMessage` | 自有載荷模型接收（`TEXT` / `BINARY` / `CLOSE` / `ERROR`） |
| `send_text` / `send_bytes` / `send_json` | `None` | 語義發送 |
| `close(code=1000, reason=None)` | `None` | 關閉連接，預設校驗歸屬權限 |
| `accept(subprotocol=None, headers=None)` | `None` | 接受連接 |
| `ws.raw` | `object` | 底層原生物件（逃生艙，非穩定契約） |

> **注意**：WebSocket 處理器和認證處理器也支援自動注入。無需參數註解即可獲得 `WebSocketConnection`；僅在逃生艙場景才標註原生 WebSocket 類型（如 `fastapi.WebSocket`，非穩定契約），推薦始終使用抽象類型。

### SSE（Server-Sent Events）

```python
from ErisPulse import HttpRequest, SseEmitter

@router.sse("/events")
async def event_stream(sse: SseEmitter):
    await sse.send({"msg": "hello"}, event="update")
    await sse.close()

# 處理器第一參宣告 request / HttpRequest 時注入 HttpRequest
@router.sse("/logs")
async def log_stream(request: HttpRequest, sse: SseEmitter):
    token = request.query_params.get("token")
    # sse.request 與會話請求同為 HttpRequest 抽象
    client_token = sse.request.query_params.get("token")
    await sse.send(f"token={token == client_token}", event="log")
```

`SseEmitter` 公共面只使用自有類型（`request` 為 `HttpRequest | None`）：

| 方法 / 屬性 | 說明 |
|-------------|------|
| `sse.send(data, event=None, id=None, retry=None)` | 發送 SSE 事件；非 `str` 的 `data` 自動 JSON 序列化 |
| `sse.close(force=False)` | 關閉 SSE 連接（預設校驗歸屬權限，可多次呼叫） |
| `sse.closed` | 連接是否已關閉 |
| `sse.request` | 客戶端請求抽象（`HttpRequest \| None`，可讀取查詢參數、請求頭等） |

### 連接自動登記（連接池，2.10+）

`@ws` / `@sse` 建立的連接**預設自動登記**進框架連接池（`track=False` 可關閉）：
handler 內 `ws.id` / `ws.join_group(...)` 可用，任意模組可
`connections.list(namespace=...)` 查看本模組連接、向分組廣播。
詳見[連接池與廣播](connections.md)。

## 傳統註冊方式

```python
async def hello_handler(request):
    return {"message": "Hello World"}

# 基本註冊
router.register_http_route(
    module_name="my_module",
    path="/hello",
    handler=hello_handler,
    methods=["GET"],
)

# 帶限流和文件資訊
router.register_http_route(
    module_name="my_module",
    path="/api/data",
    handler=data_handler,
    methods=["POST"],
    rate_limit="10/minute",
    summary="數據接口",
    tags=["API"],
)
```

### WebSocket 註冊

```python
from ErisPulse.Core import WebSocketConnection

async def websocket_handler(ws: WebSocketConnection):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 基本註冊
router.register_websocket(
    module_name="my_module",
    path="/ws",
    handler=websocket_handler,
)

# 帶認證的註冊（推薦）
async def auth_handler(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    return token == "secret"

router.register_websocket(
    module_name="my_module",
    path="/secure_ws",
    handler=websocket_handler,
    auth_handler=auth_handler,
)
```

**參數說明：**

| 參數 | 說明 | 預設值 |
|------|------|--------|
| `module_name` | 模組名稱（必須） | - |
| `path` | WebSocket 路徑 | - |
| `handler` | 處理函數 | - |
| `auth_handler` | 認證函數，返回 `False` 會自動關閉連接 | `None` |
| `auto_accept` | 是否自動 `accept()` | `True` |

> **推薦**：使用 `auth_handler` 進行連接確認，而非關閉 `auto_accept`。僅在你需要完全控制連接流程時才設置 `auto_accept=False`。

## WebSocket 生命週期鉤子

`WebSocketConnection` 提供了斷開連接和錯誤的回調註冊，無需手動 try/catch：

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # 裝飾器方式註冊
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"斷開原因: {reason}")

    # 也可直接呼叫
    async def on_err(ws, error=""):
        print(f"錯誤: {error}")
    ws.on_error(on_err)

    # 正常業務邏輯
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```

## 路由分組

```python
# 建立帶前綴的路由組
group = router.group("my_module", prefix="/v1")

@group.get("/users")
async def list_users(request):
    return {"users": []}

@group.post("/users")
async def create_user(request):
    return {"created": True}

# 實際路徑: /my_module/v1/users
```

## 路由中間件

中間件支援 glob 模式匹配路徑，並依據參數自動區分前置 / 後置：參數中含名為 `response` 的項（且參數數 ≥ 2）即為後置中間件，否則為前置中間件。

```python
from ErisPulse import JsonResponse

# 前置中間件：(request) -> request | Response
# 返回 Response（自有響應類或原生響應）即短路：後續中間件與處理器不再執行
@router.middleware("/my_module/*")
async def auth_middleware(request):
    if not request.headers.get("Authorization"):
        return JsonResponse({"error": "Unauthorized"}, status_code=401)
    return request

# 後置中間件：(request, response) -> response
# 返回 Response（自有響應類或原生響應）即替換響應；返回 None 表示保持原響應
@router.middleware("/my_module/admin/*")
async def admin_middleware(request, response):
    return response
```

執行順序：全域前置 → 路由前置 → 處理器 → 路由後置（逆序）→ 全域後置（逆序）。

## 請求關聯 ID（X-Request-ID）

從 2.7.0 起，每個 HTTP 請求都會攜帶一個 `X-Request-ID` 關聯 ID，用於日誌 / 鏈路追蹤串聯：

- **生成規則**：優先沿用客戶端傳入的 `X-Request-ID` 請求頭（分佈式追蹤場景）；否則自生成 UUID
- **響應頭**：響應會回寫 `X-Request-ID`，方便客戶端把請求與日誌對應
- **生命週期事件**：`server.request` 與 `server.response` 事件資料中新增 `request_id` 字段

```python
# 在模組中監聽請求事件，按 request_id 串聯請求-響應
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

客戶端可自定義 ID 以便跨服務追蹤：

```bash
curl -H "X-Request-ID: my-trace-id" http://localhost:8080/my_module/health
```

## 速率限制

使用滑動窗口演算法對路由進行限流：

```python
@router.get("my_module", "/limited", rate_limit="10/minute")
async def limited_endpoint(request):
    return {"ok": True}

@router.post("my_module", "/submit", rate_limit="5/minute")
async def submit_data(request):
    return {"submitted": True}
```

速率限制格式：`{次數}/{時間窗口}`，如 `10/minute`、`100/hour`。

## CORS 配置

```python
router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

也可透過 `config.toml` 配置：

```toml
[router.cors]
allow_origins = ["https://example.com"]
allow_methods = ["GET", "POST"]
allow_headers = ["*"]
```

## 安全頭

```python
router.setup_security_headers()
```

自動添加 `X-Content-Type-Options`、`X-Frame-Options`、`X-XSS-Protection` 等安全頭。

也可透過 `config.toml` 配置：

```toml
[router.security]
enabled = true
```

## 自動文件

Router 預設啟用 OpenAPI 互動式文件：

```python
# 禁用文件
router.disable_docs()

# 自訂文件資訊
router.set_docs_info(
    title="My API",
    description="API 文件",
    version="1.0.0"
)
```

## 路徑處理

路由路徑會自動添加模組名稱作為前綴，避免衝突：

```python
# 註冊路徑 "/api" 到模組 "my_module"
# 實際存取路徑為 "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> 路由路徑（含模組名前綴）**大小寫敏感**。註冊時的模組名是什麼大小寫，實際路徑就是什麼大小寫：模組名為 `Test` 時註冊 `/api` 的實際路徑是 `/Test/api`，存取 `/test/api` 將回傳 404。

## 系統路由

路由管理器自動提供以下系統路由：

### 健康檢查

```
GET /health
# 回傳:
{"status": "ok", "service": "ErisPulse Router"}
```

### 根頁面

```
GET /
# 回傳 ErisPulse 品牌頁
```

根路由 `/` 顯示 ErisPulse 品牌頁面，自動偵測 Dashboard 可用性並添加入口按鈕。

## 主頁入口

路由管理器允許外部模組在根路由 `/` 上註冊快捷入口按鈕，方便使用者快速存取各模組的管理頁面。

### 註冊入口

```python
# 簡單註冊
router.register_home_entry(
    name="我的面板",
    url="/mymodule/admin",
)

# 帶圖標的註冊（SVG）
router.register_home_entry(
    name="控制台",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 17l6-6-6-6"/><path d="M12 19h8"/></svg>',
)

# 支援國際化的註冊（項目 i18n 字典格式）
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "我的面板"},
    url="/mymodule/admin",
)
```

**參數說明：**

| 參數 | 類型 | 說明 | 必填 |
|------|------|------|------|
| `name` | `str` / `dict` | 按鈕顯示文本；傳入 `{"i18n": "key", "default": "文本"}` 字典時使用國際化 | 是 |
| `url` | `str` | 按鈕連結地址 | 是 |
| `icon_svg` | `str` | 可選 SVG 圖標標記 | 否 |

### Dashboard 自動註冊

當偵測到 `sdk.Dashboard` 可用時，路由管理器自動在入口列表首位添加 Dashboard 按鈕，無需手動註冊。

## 生命週期集成

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("server.start")
async def on_server_start(event):
    print(f"伺服器已啟動: {event['data']['base_url']}")

@lifecycle.on("server.stop")
async def on_server_stop(event):
    print("伺服器正在停止...")
```

## 請求物件高階屬性

`HttpRequest` 除 `method` / `query` / `headers` / `json` / `body` 基礎面外，
還透出高階能力（鑑權中間件、斷連感知長任務常用）：

| 屬性 / 方法 | 說明 |
|-------------|------|
| `request.session` | 會話 dict（需會話中間件支援），跨請求保持 |
| `request.auth` | 鑑權資訊（鑑權中間件寫入） |
| `request.user` | 當前使用者物件（鑑權中間件寫入） |
| `request.url_for(name, **params)` | 反向路由：按路由名生成 URL |
| `await request.is_disconnected()` | 客戶端是否已斷連（SSE / 長任務輪詢退出用） |
| `request.raw` | 底層 Starlette 請求物件（逃生艙，見下節相容性說明） |

## 逃生艙：router.app 與原生物件

`router.app` 直接暴露底層 FastAPI 應用實例（惰性建立，首次存取時載入 web 棧並註冊核心路由），覆蓋裝飾器無法表達的場景——掛載子應用、全域中間件、接入目前 web 生態：

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # 依賴目前 FastAPI/Starlette 原生能力
```

> [!WARNING]
> **相容性邊界**：`router.app`、`.raw` 屬性（`request.raw` / `ws.raw` / `sse.request.raw`）、
> 處理器標註原生 WebSocket 類型（`fastapi.WebSocket`）以及直接回傳原生 `fastapi.Response`
> 都是逃生艙而非穩定契約——拿到的是目前 web 棧（FastAPI/Starlette）的實例/回應。
> 框架未來若遷移底層 web 實現，依賴 `app` 內部結構（中間件順序、Starlette 特定 API）
> 或原生類型建構的程式碼會遇到**破壞性變更**。優先使用 `@router.http` / `HttpRequest` /
> `WebSocketConnection` / `SseEmitter` 與自有回應類（`JsonResponse` / `TextResponse` 等）
> 抽象層，把原生呼叫的使用收斂在模組的獨立適配層裡——遷移時只需改一處。

## 最佳實踐

1. **優先使用抽象類型**：使用 `HttpRequest` / `WebSocketConnection` / `SseEmitter` / `WSMessage` / `WebSocketCloseCode` 與自有回應類別（`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`），避免硬性依賴底層框架
2. **利用自動注入**：處理器第一個參數命名為 `request` 或 `req`，無需任何類型註解即可獲得 `HttpRequest`
3. **優先使用單參數形態**：模組載入上下文中優先使用單參數形態（自動歸屬命名空間）；跨模組/工具程式碼註冊時顯式傳遞模組名
4. **使用路由分組**：對同一模組的多個路由使用 `group()` 進行組織
5. **安全性考量**：為敏感操作實現認證機制和安全標頭
6. **合理限流**：對高頻接口設定速率限制
7. **使用生命週期鉤子與自有異常**：透過 `@ws.on_disconnect` / `@ws.on_error` 處理 WebSocket 生命週期，收發斷開統一捕獲 `WebSocketDisconnect`
8. **逃生艙收斂使用**：`router.app` / `.raw` / 原生類型註解 / 原生回應透傳僅在抽象層無法表達時使用，並將依賴收斂到單點，降低框架底層遷移時的適配面

## 相關文件

- [網路客戶端](client.md) - 使用內建請求客戶端發送請求
- [模組開發指南](../developer-guide/modules/getting-started.md) - 了解模組路由註冊
- [最佳實踐](../developer-guide/modules/best-practices.md) - 路由使用建議



### MessageBuilder 详解

# MessageBuilder 詳解

> [!TIP]
> **什麼時候需要閱讀這篇**：當需要建構複雜或多段消息時。若不需要則可跳過，這不會影響其他功能的使用。

`MessageBuilder` 是 ErisPulse 提供的 OneBot12 標準訊息段建構工具，用於建構結構化的訊息內容，並配合 `Send.Raw_ob12()` 使用。

## 導入方式

`MessageBuilder` 支援以下兩種導入方式（效果相同，推薦使用第一種）：

```python
from ErisPulse.Core.Event import MessageBuilder        # 推薦，透過套件匯出
from ErisPulse.Core.Event.message_builder import MessageBuilder  # 直接導入模組
```

## 雙模式機制

MessageBuilder 提供兩種使用模式，透過 Python 描述符機制（`__get__`）實現類別層級和實例層級的不同行為：當透過類別呼叫方法時，`__get__` 返回靜態方法的執行結果；當透過實例呼叫時，返回 `self` 以支援鏈式呼叫。

### 鏈式呼叫模式（實例）

透過實例化 `MessageBuilder()` 使用，每個方法返回 `self`，支援鏈式呼叫，最後用 `.build()` 取得訊息段列表：

```python
from ErisPulse.Core.Event.message_builder import MessageBuilder

segments = (
    MessageBuilder()
    .text("你好！")
    .image("https://example.com/photo.jpg")
    .build()
)
# [
#     {"type": "text", "data": {"text": "你好！"}},
#     {"type": "image", "data": {"file": "https://example.com/photo.jpg"}}
# ]
```

### 快速建立模式（靜態）

透過類別直接呼叫方法，每個方法直接返回訊息段列表，適合單段訊息：

```python
# 直接返回 list[dict]，無需 .build()
segments = MessageBuilder.text("你好！")
# [{"type": "text", "data": {"text": "你好！"}}]
```

## 消息段類型

| 方法 | 類型 | 數據參數 | 說明 |
|------|------|---------|------|
| `text(text)` | text | `text` | 文本消息 |
| `image(file)` | image | `file` | 圖片消息 |
| `audio(file)` | audio | `file` | 音頻消息 |
| `video(file)` | video | `file` | 視頻消息 |
| `file(file, filename?)` | file | `file`, `filename` | 文件消息 |
| `mention(user_id, user_name?)` | mention | `user_id`, `user_name` | @提及用戶 |
| `at(user_id, user_name?)` | mention | `user_id`, `user_name` | `mention` 的別名 |
| `reply(message_id)` | reply | `message_id` | 回覆消息 |
| `at_all()` | mention_all | - | @全體成員 |
| `custom(type, data)` | 自定義 | 自定義 | 自定義消息段 |

## 配合 Send 使用

建構的消息段列表透過 `Send.Raw_ob12()` 發送：

```python
from ErisPulse import sdk
from ErisPulse.Core.Event.message_builder import MessageBuilder

# 鏈式建構 + 發送
segments = (
    MessageBuilder()
    .mention("user123", "張三")
    .text(" 請查看這張圖片")
    .image("https://example.com/photo.jpg")
    .build()
)
await sdk.adapter.myplatform.Send.To("group", "group456").Raw_ob12(segments)
```

### 配合 Event 回覆

```python
from ErisPulse.Core.Event import command

@command("report")
async def report_handler(event):
    await event.reply_ob12(
        MessageBuilder()
        .text("📊 日報彙總\n")
        .text("今日完成任務: 5\n")
        .text("進行中任務: 3")
        .build()
    )
```

## 工具方法

### copy()

複製當前的建構器，用於基於相同的基礎內容建立多個訊息變體：

```python
base = MessageBuilder().text("基礎內容").mention("admin")

# 基於相同的前綴建立不同的訊息
msg1 = base.copy().text(" 變體A").build()
msg2 = base.copy().text(" 變體B").image("img.jpg").build()
```

### clear()

清除已添加的訊息段，重用同一個建構器：

```python
builder = MessageBuilder()

for user_id in ["user1", "user2", "user3"]:
    builder.clear()
    msg = builder.mention(user_id).text(" 你好！").build()
    await adapter.Send.To("user", user_id).Raw_ob12(msg)
```

### len() / bool()

```python
builder = MessageBuilder()
print(bool(builder))   # False

builder.text("Hello")
print(len(builder))    # 1
print(bool(builder))   # True
```

## 自訂消息段

使用 `custom()` 方法添加平台擴展消息段：

```python
# 添加平台特有的消息段
segments = (
    MessageBuilder()
    .text("請填寫表單：")
    .custom("yunhu_form", {"form_id": "12345"})
    .build()
)
```

> 自訂消息段只在對應平台的適配器中有效，其他適配器會忽略不認識的消息段。

## 完整範例

### 多元素訊息

```python
segments = (
    MessageBuilder()
    .reply(event.get_id())                    # 回覆原訊息
    .mention(event.get_user_id())             # @發送者
    .text(" 這是你的查詢結果：\n")             # 文字
    .image("https://example.com/chart.png")   # 圖片
    .text("\n詳細資料見附件：")
    .file("https://example.com/data.csv", filename="data.csv")
    .build()
)
await event.reply_ob12(segments)
```

### 靜態工廠 + 鏈式混合

```python
# 快速建構單段訊息
simple_msg = MessageBuilder.text("簡單文字")

# 鏈式建構複雜訊息
complex_msg = (
    MessageBuilder()
    .at_all()
    .text(" 📢 公告：")
    .text("今天下午3點開會")
    .build()
)
```

## 相關文件

- [適配器 SendDSL 詳解](../developer-guide/adapters/send-dsl.md) - Send 鏈式發送介面
- [事件轉換標準](../standards/event-conversion.md) - 消息段轉換規範
- [Event 包裝類](../developer-guide/modules/event-wrapper.md) - Event.reply_ob12() 方法



### Conversation 多轮对话

# Conversation 多輪對話

> [!TIP]
> **何時需要閱讀本文**：當需要多輪對話狀態機與檢查點恢復時。若不需要則可跳過，這不會影響其他功能的使用。

當一條命令需要連續向用戶追問多步資訊（如註冊收集資料、問卷、設定嚮導），可使用 `Conversation` 在同一會話中串起「提問 → 等待回覆 → 校驗 → 下一步」的流程，並在超時或重新啟動後從檢查點恢復。

## 創建對話

透過 `Event` 對象的 `conversation()` 方法創建：

```python
from ErisPulse.Core.Event import command

@command("quiz")
async def quiz_handler(event):
    conv = event.conversation(timeout=30)

    await conv.say("🎮 歡迎參加知識問答！")

    answer = await conv.choose("第一題：Python 的創造者是誰？", [
        "Guido van Rossum",
        "James Gosling",
        "Dennis Ritchie",
    ])

    if answer is None:
        await conv.say("超時了，下次再來吧！")
        return

    if answer == 0:
        await conv.say("正確！")
    else:
        await conv.say("錯誤了，正確答案是 Guido van Rossum")

    conv.stop()
```

## 核心 API

### say(content, **kwargs)

發送訊息，返回 `self` 支持鏈式呼叫：

```python
await conv.say("第一行").say("第二行").say("第三行")
```

也可以指定發送方法：

```python
await conv.say("https://example.com/image.jpg", method="Image")
```

### wait(prompt=None, timeout=None)

等待使用者回覆，返回 `Event` 對象或 `None`（超時）：

```python
# 簡單等待
resp = await conv.wait()
if resp:
    text = resp.get_text()

# 發送提示後等待
resp = await conv.wait(prompt="請輸入你的名字：")

# 使用自訂超時（覆蓋對話預設超時）
resp = await conv.wait(prompt="請在10秒內回覆：", timeout=10)
```

### confirm(prompt=None, **kwargs)

等待使用者確認（是/否），返回 `True` / `False` / `None`（超時）：

```python
result = await conv.confirm("確定要刪除所有資料嗎？")
if result is True:
    await conv.say("已刪除")
elif result is False:
    await conv.say("已取消")
else:
    await conv.say("超時未回覆")
```

內建識別的確認詞：`是/yes/y/確認/確定/好/ok/true/對/嗯/行/同意/沒問題/可以/當然...`

內建識別的否定詞：`否/no/n/取消/不/不要/不行/cancel/false/錯/不對/別/拒絕...`

### choose(prompt, options, **kwargs)

等待使用者從選項中選擇，返回選項索引（0-based）或 `None`：

```python
choice = await conv.choose("請選擇顏色：", ["紅色", "綠色", "藍色"])
if choice is not None:
    colors = ["紅色", "綠色", "藍色"]
    await conv.say(f"你選擇了 {colors[choice]}")
```

使用者可以透過輸入編號（`1`/`2`/`3`）或選項文字（`紅色`）來選擇。

`options_format="auto"`（預設）根據 method 自動選擇內建樣式：Markdown→無序列表，Html→有序列表，其他→純文字列表。
也支援 `"list"`、`"inline"`、`"md"`、`"html"` 或自訂函數。

支援 `merge_prompt=True` 合併為一條訊息，以及占位符控制選項插入位置（預設 `{options}`，可透過 `placeholder` 自訂）：

```python
choice = await conv.choose(
    "## 請選擇\n{options}",
    ["選項A", "選項B"],
    method="Markdown",
    merge_prompt=True,
)

# 自訂占位符
choice = await conv.choose(
    "請選擇: [choices]",
    ["選項A", "選項B"],
    placeholder="[choices]",
)
```

### collect(fields, **kwargs)

多步驟收集資訊，返回資料字典或 `None`：

```python
data = await conv.collect([
    {"key": "name", "prompt": "請輸入姓名"},
    {"key": "age", "prompt": "請輸入年齡",
     "validator": lambda e: e.get("alt_message", "").strip().isdigit(),
     "retry_prompt": "年齡必須是數字，請重新輸入"},
    {"key": "city", "prompt": "請輸入城市"},
])

if data:
    await conv.say(f"註冊成功！\n姓名: {data['name']}\n年齡: {data['age']}\n城市: {data['city']}")
else:
    await conv.say("註冊過程中斷")
```

欄位配置：

| 參數 | 說明 | 預設值 |
|------|------|--------|
| `key` | 欄位鍵名（必須） | - |
| `prompt` | 提示訊息 | `"請輸入 {key}"` |
| `validator` | 驗證函數，接收 Event，回傳 bool | 無 |
| `retry_prompt` | 驗證失敗重試提示 | `"輸入無效，請重新輸入"` |
| `max_retries` | 最大重試次數 | 3 |
| `condition` | 條件函數，接收已收集資料 dict，回傳 bool | 無 |

**條件欄位**：使用 `condition` 可以實現動態表單，只有條件滿足時才收集該欄位：

```python
data = await conv.collect([
    {"key": "has_car", "prompt": "你有車嗎？（是/否）"},
    {"key": "car_brand", "prompt": "請輸入車型",
     "condition": lambda d: d.get("has_car", "").lower() in ("是", "yes", "y")},
])
```

### stop()

手動結束對話，設定 `is_active` 為 `False`：

```python
conv.stop()
```

### is_active

對話是否處於活躍狀態：

```python
if conv.is_active:
    await conv.say("對話還在進行中")
```

## 活躍狀態管理

```mermaid
stateDiagram-v2
    state "活躍" as active
    state "非活躍" as inactive
    [*] --> active: event.conversation()
    active --> active: say / wait / confirm / choose / collect
    active --> inactive: stop()
    active --> inactive: wait() 超時
    active --> inactive: collect() 超時或重試耗盡
    inactive --> [*]
```

對話在以下情況會自動變為非活躍狀態：

1. 調用 `stop()` 方法
2. `wait()` 超時回傳 `None`
3. `collect()` 因任何步驟超時或重試耗盡而回傳 `None`

非活躍後，所有互動方法（`wait`/`confirm`/`choose`/`collect`）會立即回傳 `None`，不會繼續等待使用者輸入。

## 分支與跳轉

### @conv.branch(name) 裝飾器

使用 `branch()` 註冊對話分支，透過 `goto()` 在分支間跳轉：

```python
@command("menu")
async def menu_handler(event):
    conv = event.conversation(timeout=60)

    @conv.branch("main")
    async def main_menu():
        await conv.say("=== 主菜單 ===\n1. 個人資訊\n2. 設定\n3. 退出")
        resp = await conv.wait()
        if resp is None:
            return
        text = resp.get_text().strip()
        if text == "1":
            await conv.goto("profile")
        elif text == "2":
            await conv.goto("settings")
        elif text == "3":
            await conv.say("再見！")
            conv.stop()

    @conv.branch("profile")
    async def profile():
        await conv.say("=== 個人資訊 ===\n姓名: Alice\n0. 返回")
        resp = await conv.wait()
        if resp and resp.get_text().strip() == "0":
            await conv.goto("main")

    @conv.branch("settings")
    async def settings():
        await conv.say("=== 設定 ===\n1. 通知開關\n0. 返回")
        resp = await conv.wait()
        if resp and resp.get_text().strip() == "0":
            await conv.goto("main")

    await conv.start()  # 從第一個註冊的分支開始
```

### conv.start(name=None)

啟動對話，預設從第一個註冊的分支開始：

```python
await conv.start()          # 從第一個分支開始
await conv.start("settings") # 從指定分支開始
```

## 上下文與持久化

### conv.context

每個對話實例內建 `context` 字典，用於在分支間共享狀態：

```python
@conv.branch("step1")
async def step1():
    conv.context["username"] = resp.get_text().strip()
    await conv.goto("step2")

@conv.branch("step2")
async def step2():
    name = conv.context.get("username", "未知")
    await conv.say(f"你好，{name}！")
```

### save() / resume() / clear_saved()

對話支援持久化，可在超時或中斷後恢復：

```python
# 保存對話狀態（通常無需手動呼叫，見下方"自動檢查點"）
await conv.save()

# ... 之後在同一會話中恢復 ...
conv2 = event.conversation()
if await conv2.resume():
    await conv2.say("歡迎回來！繼續之前的對話")
else:
    await conv2.say("沒有找到之前的對話")

# 清除保存的對話
await conv.clear_saved()
```

儲存鍵含 target 維度（`conversation:{platform}:{user_id}:{target_id}`），同一使用者在不同會話中的對話互不覆蓋；舊格式（不含 target）的存檔在 `resume()` 時自動遷移。

## 自動檢查點與重啟恢復

### 自動存檔

框架在以下時機自動維護檢查點，通常無需手動呼叫 `save()`：

| 時機 | 行為 |
|------|------|
| `goto()` / `start()` 跳轉分支 | 自動保存（當前分支 + context） |
| `stop()` / `wait()` 超時 / `collect()` 失敗 | 自動清除（對話終態） |

### 檢查點 TTL

存檔帶時間戳，超過 `ErisPulse.interaction.checkpoint_ttl`（預設 24 小時）的存檔會被清理：

- **惰性丟棄**：恢復時發現存檔已過期，自動丟棄
- **後台主動清理**：框架有周期 GC 任務（首次使用檢查點後惰性啟動）主動枚舉並刪除過期存檔，避免長期運行時 storage 中過期檢查點無限累積。被主動清理的存檔若之後收到會話訊息，按"無檢查點"處理

```toml
[ErisPulse.interaction]
checkpoint_ttl = 86400  # 秒
```

### 重啟自動恢復

框架重啟後，進行中的對話（記憶體中的等待協程）會丟失，但檢查點仍在。透過 `register_resume_handler` 註冊**恢復工廠**，框架即可在重啟後收到該會話首條訊息時自動續接對話：

```python
from ErisPulse.Core.Event.wrapper import Conversation

@Conversation.register_resume_handler()  # 可傳 platform="onebot11" 限定平台
def make_conversation(event) -> Conversation:
    # 工廠職責：重建對話並重新註冊所有分支
    conv = event.conversation(timeout=60)

    @conv.branch("menu")
    async def menu(conv, event):
        ...

    return conv
```

註冊後，重啟前處於 `menu` 分支的使用者發來首條訊息時，框架自動：恢復 context → 認領該訊息 → 從存檔分支繼續對話。未註冊工廠時此機制零開銷。

### 恢復即接管

`resume()` 成功時框架自動完成兩件事：

1. **會話接管**：自動 acquire 該會話的互斥租約——其他模組可透過 `sdk.interaction.get_owner_of(event)` 感知"這個使用者正被對話佔用"；會話已被其他模組佔用時放棄恢復（回傳 False），避免兩個對話打架
2. **歷史帶回**：從會話收件箱取最近 10 條訊息到 `conv.recent_history`（AI 模組恢復後 LLM 上下文不斷檔）；`resume(with_history=0)` 可關閉

```python
if await conv.resume(with_history=20):
    for m in conv.recent_history:
        print(m["role"], ":", m["text"])
```

### 手動恢復（不用自動機制時）

```python
@command("continue")
async def continue_handler(event):
    conv = event.conversation()
    # ... 註冊分支 ...
    if await conv.resume():
        conv.goto(conv.get_current_branch())
```

## 典型流程模式

### 引導式註冊

```python
@command("register")
async def register_handler(event):
    conv = event.conversation(timeout=60)

    await conv.say("歡迎註冊！")

    data = await conv.collect([
        {"key": "username", "prompt": "請輸入使用者名稱（3-20個字元）",
         "validator": lambda e: 3 <= len(e.get_text().strip()) <= 20},
        {"key": "email", "prompt": "請輸入電子信箱",
         "validator": lambda e: "@" in e.get_text() and "." in e.get_text(),
         "retry_prompt": "電子信箱格式不正確，請重新輸入"},
    ])

    if not data:
        await event.reply("註冊已取消")
        return

    confirmed = await conv.confirm(
        f"確認註冊資訊？\n使用者名稱: {data['username']}\n電子信箱: {data['email']}"
    )

    if confirmed:
        await conv.say("✅ 註冊成功！")
    else:
        await conv.say("❌ 已取消註冊")
```

### 循環對話

```python
@command("chat")
async def chat_handler(event):
    conv = event.conversation(timeout=120)
    await conv.say("進入對話模式，輸入「退出」結束")

    while conv.is_active:
        resp = await conv.wait()
        if resp is None:
            await conv.say("超時，對話結束")
            break

        text = resp.get_text().strip()

        if text == "退出":
            await conv.say("再見！")
            conv.stop()
        elif text == "幫助":
            await conv.say("可用命令：退出、幫助、狀態")
        elif text == "狀態":
            await conv.say("對話活躍中")
        else:
            await conv.say(f"你說的是：{text}")
```

## 相關文件

- [Event 包裝類](../developer-guide/modules/event-wrapper.md) - Event 對象的所有方法
- [事件處理入門](../getting-started/event-handling.md) - 事件處理基礎



### 交互会话系统

# 互動會話系統

> [!TIP]
> **何時需要閱讀本文**：需要使用 `wait_reply`、多輪對話、定時提醒、會話互斥或鏈路追蹤時。若不需要則可跳過，這不會影響其他功能的使用。

> **閱讀本文後你將了解**：`wait_reply` 的完整參數用法與取消原因、`.got()` 聲明式多輪鏈、
> 會話定時器（remind / escalate）、多路等待（expect / select）與會話互斥租約。
>
> **本文未涵蓋**：多輪對話的分支狀態機與重啟恢復（請見[Conversation 多輪對話](conversation.md)）；
> 收件箱保留策略旋鈕與執行時覆蓋（請見[會話收件箱](transcript.md)）。

> [!NOTE]
> 本章內容需要 ErisPulse **2.8.0+**。

ErisPulse 將「與使用者的持續互動」建構為框架級基礎設施：從一條 `wait_reply`，
到定時提醒、多路等待、會話互斥、重啟恢復，全部由統一的
**互動會話管理器**（`Core/Event/interaction.py`，`sdk.interaction`）調度。

{!--< tips >!--}
本文涵蓋的每一項能力都附帶**歸屬（owner）**：互動等待、租約、定時器全部記錄
註冊時的模組名，模組卸載 / 适配器關閉時由框架自動清理，等待方立即得到通知
而非干等超時——這是歸屬權系統在互動維度的延伸（請見 [歸屬權系統](ownership.md)）。
{!--< /tips >!--}

## 等待回覆：wait_reply

**簡介**：掛起當前協程，等待目標用戶的下一個消息，命中則返回回覆事件，超時或被取消則返回 `None`，`pattern` / `regex` / `validator` 可過濾不合格的回覆。

`wait_reply` 是交互會話的基石——掛起當前協程，等待目標用戶在下一個消息中「回覆」。

```python
from ErisPulse.Core.Event import command

@command("ask")
async def ask_command(event):
    reply = await event.wait_reply(prompt="請輸入你的名字:", timeout=30)
    if reply is None:
        await event.reply("超時了")
        return
    await event.reply(f"你好，{reply.get_text()}！")
```

### 全參數一覽

| 參數 | 說明 | 預設值 |
|------|------|------|
| `prompt` | 掛起前發送的提示訊息 | None |
| `timeout` | 等待超時（秒） | 60 |
| `pattern` | glob 過濾（`*` / `?` / `[seq]`），不匹配則繼續等待 | None |
| `regex` | 正則過濾（與 pattern 同時設定時須都匹配），不匹配則繼續等待 | None |
| `validator` | 校驗函數（接收 Event，返回 bool），失敗則繼續等待 | None |
| `callback` | 收到回覆時的回調（替代回傳值式的一種寫法） | None |
| `method` | prompt 的發送方法 | "Text" |
| `session` | **會話級等待**：同會話（群 / 頻道）中任何人的回覆均可命中 | False |

```python
# 只接受數字金額，否則繼續等
reply = await event.wait_reply("請輸入金額:", regex=r"\d+\s*元", timeout=30)

# 會話級等待：群協作場景，任何群友回答均可
reply = await event.wait_reply(session=True, prompt="哪位大神幫忙答一下？")
```

### 等待與命令的邊界（命令穿透）

等待期間收到**已註冊命令**（如 `/cancel`）的訊息時，預設放行給命令分發器執行、
不作為回覆消費（設定項 `ErisPulse.event.wait_reply.cmdpass`，`True` 則反轉——
訊息一律作為回覆）。判定文字口徑與命令分發一致：`alt_message` 優先、
缺失時回退訊息段拼接（2.10.1 起純 message 段適配器同樣生效）。

### 等待何時會被取消

等待不再是「只能等超時」——以下情況會讓等待**立即終止**（`wait_reply` 返回 `None`），
而不是讓呼叫方一直等到超時：

| 觸發 | 取消原因（`InteractionCancelled.reason`） | 說明 |
|------|------|------|
| 歸屬模組被卸載 / 禁用 | `owner_unload` | 歸屬清理：誰註冊的等待，誰消失時一併回收 |
| 適配器關閉 / 重啟 | `platform_stop` | 該平台掛起的等待全部取消 |
| 同會話被新的等待 / 租約取代 | `conflict` | 見下方「會話仲裁」 |
| 回覆者被拉黑 / owner 模組被解綁 | `revoked` | 回覆命中的**權限复查**：scope 身份維度 + 模組維度 |
| 用戶回覆命中 | —— | 正常路徑，返回回覆事件 |

底層異常為 `InteractionCancelled`（掛在 `InteractionError` 異常體系下），
`wait_reply` 已將其轉換為返回 `None`；需要原因的呼叫方可直接使用
`sdk.interaction.register()` 低層 API。

### 回覆命中的完整判定鏈

一條回覆訊息到達時，交互管理器按以下順序判定（在命令匹配**之前**執行，
對話連續性優先——即使訊息已被其他高優先級處理器認領，掛起的對話也能完成）：

```
會話鍵命中（精確 user 維度 → 會話級回退）
  → pattern / regex 文本過濾（不匹配則繼續等）
  → validator 校驗（失敗則繼續等）
  → 權限复查（scope 身份維度 + owner 模組維度，失敗則終止等待）
  → 喚醒等待方 + 認領事件（mark_processed）
```

## 聲明式多輪：`.got()` 鏈（2.11+）

`@command` 返回**多輪流控代理**，用 `.got()` 逐步聲明收集步驟——步驟函數按
參數名接收已收集的值（含命令入口參數），類型跟隨 `type=` / 注解自動解析。
底層編譯到 Conversation：每步一個分支、跳轉自動保存檢查點，**重啟後使用者
回覆會從存檔步驟繼續**（恢復工廠在裝飾期自動註冊，隨模組卸載自動註銷）。

```python
@command("weather")
async def weather(event):
    pass  # 入口：首個 .got 的 prompt 會自動發送，無需手動提問

@weather.got("city", prompt="請直接回覆城市名")
async def weather_city(event, city: str):
    await event.reply(f"{city}：晴，25℃")

@weather.got("days", prompt="預報幾天？", type=int, retry_prompt="請輸入數字")
async def weather_days(event, city: str, days: int):
    await event.reply(f"{city} 未來 {days} 天……")
```

### 參數說明

| 參數 | 說明 |
|------|------|
| `name` | 收集值名稱（注入後續步驟函數的參數名；流程內唯一，重複聲明註冊期報錯） |
| `prompt` | 進入該步驟時自動發送的提問 |
| `timeout` | 單步等待超時（秒數或 `"90s"` / `"1h30m"` 時長串，預設 60s） |
| `type` | 值類型（`int` / `float` / `str`…；解析失敗自動重發 `retry_prompt`，最多 `max_retries` 次） |
| `validator` / `pattern` / `regex` | 回覆過濾與校驗（語義與 [`wait_reply`](#等待回覆wait_reply) 一致） |
| `session` | 會話級等待（同會話任何人可命中） |
| `cmdpass` | 命令放行三態（預設 `/cancel` 等命令在等待期間照常執行） |

### 語義與邊界

- **任一步超時 / 被打斷 → 整條流程結束**並清除檢查點（與 `wait_reply` 語義一致）；
  步驟函數內可隨時 `event.reply(...)` 輸出中間結果
- **同一使用者同時只能有一條掛起互動**——第二個流程的等待會頂掉前一個
  （`InteractionCancelled("conflict")`）；需要互斥提示請配合
  [會話租約](#會話互斥acquire--hold--get_owner_of)
- 收集值僅存在於流程內；需要跨重啟攜帶複雜狀態的編排請直接使用
  [Conversation](conversation.md)（`context` + `branch/goto` + 手動檢查點）
- `@command` 返回的是代理物件：呼叫行為、`__name__`、docstring、自定義屬性
  與原函數完全一致；`command.unregister(代理)` 自動解包

## 會話定時器：remind / escalate

把「超時」從回傳值變成可編排的原語。定時器掛在互動會話上，
隨模組卸載 / 適配器關閉自動取消，單會話活躍 remind 上限 5 個。

### remind：沒回覆就提醒

```python
@command("ticket")
async def ticket_command(event):
    await event.reply("工單已提交，處理結果會在這裡通知")
    # 5 分鐘無回覆則溫和催一次；使用者任何回覆都會自動取消它
    event.remind(300, "還在嗎？有結果了會第一時間告訴你")
    reply = await event.wait_reply(timeout=3600)
    ...
```

- `event.remind(delay, text=None, *, callback=None)`：到期向當前會話發送 `text`
  （或執行 `callback(event)`，支援同步 / 異步）。**強制校驗**：`text` 與
  `callback` 必須二選一（都不給拋 `ValueError`）
- 返回 `Reminder` 句柄：`reminder.cancel()` 手動取消、`reminder.expired` 查詢狀態
- 使用者在該會話**回覆後自動取消**——這正是「提醒」語義：
  提醒只在使用者沉默時出現
- `Conversation` 內同樣可用：`conv.remind(120, "還在考慮嗎？")`

### escalate：到點必達的升級

```python
event.escalate(1800, lambda e: notify_master(f"工單 30 分鐘未處理：{event.get_command_args()}"))
```

與 `remind` 的唯一區別：**不被使用者回覆取消**——升級動作（通知主人、轉人工）
是「超時必達」承諾，僅手動 `cancel()` / 模組卸載 / 適配器關閉才取消。

| | `remind` | `escalate` |
|---|---|---|
| 到期行為 | 發文字 / 執行 callback | 執行 callback |
| 使用者回覆 | **自動取消** | 不受影響 |
| 歸屬清理（卸載 / 關平台） | 取消 | 取消 |
| 單會話上限 | 5 | 不限（隨歸屬清理兜底） |

## 多路等待：expect + select

**一句話**：`expect` 只描述期望而不註冊等待，`select` 綜合掛起多條期望，任一先命中即返回 `(下標, 回覆事件)`，未命中的自動清理。

同時掛起多條期望，**先到先得**——典型場景：等待管理員審批的同時等待使用者撤回、多人協作投票。

```python
which, reply = await event.select(
    event.expect(pattern="同意*", user="10001"),
    event.expect(pattern="拒絕*", user="10002"),
    event.expect(validator=lambda e: e.get_text() == "擱置", session=True),
    timeout=60,
)
if which is None:
    await event.reply("60 秒內未收到任何審批結果")
elif which == 0:
    await event.reply("已同意")
elif which == 1:
    await event.reply("已拒絕")
```

- `event.expect(...)` 構造**期望描述**（不註冊任何等待）：支援
  `pattern` / `regex` / `validator` / `user`（限定回覆者）/ `session`（任何人可答）
- `event.select(*expectations, timeout=60)`：統一註冊 → 任一命中即返回
  `(下標, 回覆事件)` → 未命中的等待自動取消；全部超時返回 `(None, None)`。
  **強制校驗**：至少傳入一條 expectation，否則拋 `ValueError`
- 命中的事件已被框架認領（`mark_processed`），不會被其他處理器重複消費

{!--< tips >!--}
`select` 與多線程 `asyncio.wait` 手工編排相比：期望未命中時自動清理、
命中事件自動認領、權限复查與歸屬清理全部生效——不需要自己管任何 Future。
{!--< /tips >!--}

> [!NOTE]
> 2.10.1 起 `select` 為**聚合等待**：全部期望合併為單條目 + 自定義命中判定，
> 同鍵多路（如同一 user 掛兩條不同 pattern）不再互相取消，任一路先命中即返回。
> 回覆文本的判定口徑為 `alt_message` 优先 + 消息段回退（與命令分發一致）。
>
> 边界說明：`event.wait_for(...)` 直掛在適配器事件總線上，**不經過**中間件與
> detail_type 條件過濾（身份准入由分發入口兜底）；需要完整管線的等待請用
> `wait_reply` / `select`。

## 會話互斥：acquire / hold / get_owner_of

歸屬權從「資源」走向「會話」——「這個使用者目前正被誰佔用」成為一等查詢。

```python
# 查詢：這個會話正被誰互動？（空閒返回 None）
owner = sdk.interaction.get_owner_of(event)
if owner and owner != "MyModule":
    return  # 其他模組正在對話中，避免打擾

# 互斥租約：獨佔會話（deny 策略，被佔用返回 None）
lease = sdk.interaction.acquire(event)          # 預設 TTL 1 小時，可傳 ttl=
if lease is None:
    return  # 已被佔用
try:
    ...  # 獨佔互動
finally:
    lease.release()
```

上下文管理器形式（獲取失敗拋 `SessionOccupiedError`）：

```python
with sdk.interaction.hold(event) as lease:
    ...  # 退出自動釋放
```

租約支援 `renew(ttl)` 續期；TTL 慢性過期——過期的租約在下次訪問時自動清理。

`Conversation.resume()` 恢復對話時框架會自動 acquire 租約（見
[Conversation 多輪對話](conversation.md)的「恢復即接管」）——
恢復的對話天然持有會話，其他模組不會插入。

## 會話收件箱：event.history

> 保留策略（7 天 / 條數上限）與運行時覆蓋 API、風險與審計見[會話收件箱](transcript.md)專題。

每會話近期訊息流的統一記錄（使用者 + 機器人雙方），作為 AI 上下文、
防重複、行為分析類模組的**共享事實底座**——各模組不再各自存歷史。

```python
messages = await event.history(20)   # 當前會話最近 20 條，時間升序
for m in messages:
    print(m["role"], ":", m["text"])  # role: "user" / "bot"
```

- 自動記錄：入站訊息（role=user）+ 機器人出站文字（role=bot）
- 存儲：獨立 SQLite 表，保留策略 = 每會話上限（預設 50）+ 全局 TTL（預設 7 天）
- 寫入方式：記憶體緩衝 + 後台批量落盤（延遲至多 1 秒），查詢介面自動合併未落盤的緩衝行——同進程「讀你的寫」不受影響；正常退出（`sdk.uninit` / 進程退出）自動刷盤。**硬崩潰 / 強殺時最近約 1 秒的記錄可能遺失**：該底座定位為近期上下文緩存，不適合作為審計級持久化
- 配置：`ErisPulse.transcript = {enabled = true, max_per_session = 50, ttl_hours = 168}`
- 管理器 API：`sdk.transcript.append() / get() / clear()`，`aflush()` / `flush()` 手動刷盤

## 消息事務：message_tx

事務內的所有出站發送自動記帳；**異常退出時逆序自動撤回**已發送的消息  
（適配器未實作 `delete_message` 時跳過，帳本仍正常記錄）。

```python
async with event.message_tx():
    await event.reply("正在處理，請稍候")
    result = await do_something()          # 這裡拋異常 →
    await event.reply(f"完成: {result}")   # 前面的"處理中"自動撤回
```

事務外發送不記帳（零開銷）；事務內隨時可讀回執帳本，典型用途是**自刪機器人**  
（發出即安排延時撤回）與發送審計：

```python
import asyncio
from ErisPulse.runtime import get_send_receipts

async def delayed_delete(adapter, message_id: str, delay: float):
    await asyncio.sleep(delay)
    await adapter.delete_message(message_id)

async with event.message_tx():
    await event.reply("臨時提示")
    for r in get_send_receipts() or []:
        # 每條回執含 platform / bot_id / message_id / trace_id
        asyncio.create_task(delayed_delete(adapter, r["message_id"], 30))
```

回執讀取是**事務作用域**的：僅在 `message_tx()` 事務內返回非 `None`，  
事務外恆為 `None`；需要捕獲全部出站（含事務外）請用 `message.sending/sent`  
鉤子（見[鏈路追蹤](#鏈路追蹤trace-id)的 `trace_id` 字段）。

## 鏈路追蹤：trace-id

每個入站事件自動獲得追蹤 ID（複用 `event["id"]`，缺失則生成），貫穿：

- handler 上下文（`get_current_trace_id()` 讀取）
- 出站發送（`[Send]` 日誌行附加 `[trace:...]`，`message.sending/sent` 鉤子的 `trace_id` 字段）
- 生命週期鉤子資料（dict 自動補 `_trace_id`）
- 定向事件（`lifecycle.emit(..., to=...)`）與訊息事務回執

一條訊息被多個模組接力處理時，全鏈路可用同一 ID 串聯（日誌 / 慢查詢 / 審計）。

## 與其他系統的關係

- **歸屬權**：等待 / 租約 / 定時器全部記錄 owner，卸載即回收（[歸屬權系統](ownership.md)）
- **作用域**：回覆命中复查身份 + 模組維度；跨模組呼叫審計走出站維度（[作用域](scope.md)）
- **Conversation**：多輪對話是互動會話之上的分支狀態機（[Conversation](conversation.md)），
  其等待同樣享有本頁全部取消 / 复查 / 归属语义

## 相關文件

- [Conversation 多輪對話](conversation.md) - 分支狀態機、自動檢查點與重啟恢復
- [歸屬權（owner）系統](ownership.md) - 歸屬清理的全景與設計邊界
- [作用域（scope）](scope.md) - 權限复查與出站審計的配置方式
- [模組間通信](module-communication.md) - 跨模組呼叫與定向事件



### 跨事件聚合与会话串行




### 模块间通信

# 模塊間通信

> [!TIP]
> **什麼時候需要閱讀這篇**：需要跨模組呼叫（RPC）、服務契約、定向事件或冷啟動回放時。不需要則跳過，不會影響其他功能的使用。

> **讀完你會知道**：三層通信模型（RPC / 定向事件 / 廣播）的選型口訣、
> `meta.services` 服務契約與服務目錄、出站審計的配置方式、懶喚醒與冷啟動回放。
>
> **本篇不涉及**：生命週期事件系統本身的註冊 / 觸發 / 優先級機制
> （見[生命週期管理](lifecycle.md)）；懶加載的配置與 activate_on 聲明
> （見[懶加載系統](lazy-loading.md)）。

> [!NOTE]
> 本章內容需要 ErisPulse **2.8.0+**。

ErisPulse 的模組之間有**三層通信模型**，依「點對點 → 定向 → 廣播」排列：

| 層 | API | 語義 | 典型場景 |
|---|---|---|---|
| **RPC** | `await sdk.module.call("Chat", "get_history", ...)` | 點對點請求-回應，帶契約 / 審計 / 超時 | 呼叫另一模組的能力（查詢歷史、翻譯、退款） |
| **定向事件** | `await lifecycle.emit("message_received", {...}, to="Chat")` | 僅分發給指定模組註冊的生命週期鉤子 | 上游狀態變化的通知下游（「收到新訊息了」） |
| **廣播** | `await lifecycle.emit("config.updated", {...})` | 全框架可見的生命週期事件 | 配置熱更新、模組上下線 |

{!--< tips >!--}
選型口訣：**要回傳值用 `call`，只通知一個模組的鉤子用 `emit(..., to=...)`，通知所有人用 `emit(...)`**。
{!--< /tips >!--}

## RPC：module.call

```python
result = await sdk.module.call("Chat", "get_history", session_id, n=20)
```

與裸屬性存取 `sdk.module.Chat.get_history(...)`（保持不變）的差異：

| | `module.call()` | 裸屬性存取 |
|---|---|---|
| 目標未註冊 / 未啟用 | 抛 `ModuleNotAvailableError` | 抛 `AttributeError` |
| 慢載入模組 | **自動喚醒**（事件驅動模組走激活鎖） | 異步初始化模組拋 RuntimeError |
| `current_owner` | 歸因到**目標模組**（其內部 wait_reply / 發送 / 日誌正確歸屬） | 保持呼叫方 |
| 超時 | 預設 30 秒（`timeout=` 覆蓋，None 不限時） | 無 |
| scope 審計 | 呼叫方過出站閘口 `actions.<呼叫方>.call` | 無 |
| 契約校驗 | `meta.services` 白名單 | 無 |

### 異常體系

```
ModuleError                      # 模組系統異常基類
└── ModuleCallError              # 跨模組呼叫基類（含 module / method 屬性）
    ├── ModuleNotAvailableError  # 目標未註冊 / 未啟用 / 喚醒失敗
    ├── ServiceNotProvidedError  # 方法不在 services 白名單 / 私有方法 / 不存在
    └── ModuleCallTimeoutError   # 協程方法超時
```

均掛在 `ErisPulseError` 體系下，可 `from ErisPulse.Core import ModuleCallError` 捕獲。

## 服務契約：meta.services

服務方在 `get_meta()` 中宣告所提供的白名單（與 `commands` 欄位對稱）：

```python
from ErisPulse.Core.Bases import BaseModule, ModuleMeta

class ChatModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="聊天",
            services=[
                "get_history",                                       # 簡單形態
                {"name": "translate", "description": "把文本翻譯成指定語言"},  # 帶介紹
            ],
        )

    async def get_history(self, session_id, n=20): ...
    async def translate(self, text, target_lang): ...
    def _internal_helper(self): ...   # 下劃線方法始終禁止被外部呼叫
```

**開發者無感是預設**：

- 未宣告 `services` → 所有**公開**方法天然可被 `module.call()` 呼叫（與裸屬性存取一致），
  無需任何宣告
- 宣告後 → 收緊為白名單，越界呼叫拋 `ServiceNotProvidedError`——用於標記
  "這些方法才是對外承諾"
- 限制的**主控制權在用戶端**：`scope.actions` 配置決定"誰能呼叫誰"（見下文審計），
  模組作者的 `services` 只是服務面宣告，兩層互不替代

**服務介紹**：為每個服務配上人類 / AI 可讀的描述——不需要就什麼都不寫，
介紹自動取**方法 docstring 首行**（框架本就要求 docstring 風格）：

```python
async def translate(self, text, target_lang):
    """把文本翻譯成指定語言"""    # ← 這一行自動成為服務介紹
    ...
```

**參數提示**：呼叫方（尤其是 AI 智能體）需要知道每個參數的含義。不需要就什麼都不寫，
提示自動取方法 docstring 的 **`:param:` 行**：

```python
async def render_card(self, html, width=800, height=0):
    """渲染 HTML 為圖片檔案

    :param html: 要渲染的 HTML 文本          ← 自動成為參數提示
    :param width: 畫布寬度像素，0 為按內容自適應
    :param height: 畫布高度像素，0 為按內容自適應
    """
```

需要精細控制（覆蓋 docstring / 多語言）時用 dict 形態宣告 description 與 parameters
（均支援 i18n 字典；`parameters` 按**參數**與 docstring 合併，單參數內顯式宣告優先，
宣告了簽名中不存在的參數會被過濾）：

```python
services=[
    {"name": "translate", "description": "把文本翻譯成指定語言"},
    {"name": "summarize", "description": {"i18n": "Chat.meta.svc.summarize", "default": "摘要對話"}},
    {
        "name": "render_card",
        "description": "渲染 HTML 為圖片檔案",
        "parameters": {"html": "HTML 文本", "width": "寬度像素，0 為自適應"},
    },
]
```

## 服務目錄：services()

```python
sdk.module.services()
# {'Chat': [{'name': 'get_history', 'signature': '(session_id, n=20)',
#            'description': '把文本翻譯成指定語言',
#            'parameters': {'session_id': '會話 ID', 'n': '返回條數'}}]}

sdk.module.services("Chat")   # 僅查詢指定模組
```

- 僅列出**明確聲明** `meta.services` 的模組（未聲明模組不出現在目錄中）
- 每個服務帶有方法簽名字串（由 `inspect.signature` 提取）、介紹文字與參數提示
- **懶加載模組同樣會進入目錄**（服務發現先於加載發生）——呼叫方可據此決定是否
  `call()` 喚醒目標模組
- 同時進入拓撲：`sdk.module.get_topology()` 的各模組條目帶有 `services` 字段

{!--< tips >!--}
**MCP 化路線**：服務目錄（名稱 + 簽名 + 描述 + 參數提示）即 MCP tool 的形狀——
每個服務天然長成 ``{"name", "description", "parameters"}``。
未來框架可把 ``services()`` 直接暴露為 MCP server 端點，讓 AI 發現並呼叫模組能力；
``scope.actions.call`` 審計天然成為 AI 調用的安全閘口。
{!--< /tips >!--}

## 出站審計：誰能呼叫誰

每次 `module.call()` 都會以**呼叫方模組**的身份過**出站閘口**的審計：

```toml
[ErisPulse.scope.actions.CallerModule.call]
deny = ["Chat.get_history"]        # 禁止 CallerModule 呼叫 Chat 的 get_history
# allow = ["Chat.get_*"]           # 或白名單：僅允許呼叫 Chat 的 get 開頭服務
```

- `name` 格式為 `<目標模組>.<方法名>`，支援精確 / glob / `re:` 正則
- 框架層呼叫（無 owner 上下文，例如啟動腳本）不受審計約束
- 被拒絕的呼叫會拋出 `ModuleCallError`（TRACE 日誌 `core.module.call_denied`）

配置方式詳見 [作用域（scope）](docs/zh-TW/scope.md) 的出站維度。

## 定向事件：lifecycle.emit 的 to 參數

生命週期事件支援定向傳播：`to` 指定目標擁有者（owner）後，事件只分發給以該
owner 身份註冊的鉤子（模組在 `on_load` 內註冊的鉤子自動歸屬本模組），
其它模組與通配符 `*` 處理器不感知。

```python
from ErisPulse.Core.lifecycle import lifecycle

# 投遞方：事件只投給 Chat 模組註冊的鉤子
await lifecycle.emit("message_received", {"text": "hi", "from": "u1"}, to="Chat")

# 訂閱方（Chat 模組內）：註冊同名鉤子，owner 在註冊時自動記錄
@lifecycle.on("message_received")
async def on_message_received(data): ...

@lifecycle.on("message")          # 點式父級前綴同樣生效（按 owner 過濾）
async def on_any(data): ...
```

語義細節：

- 目標 owner 無已註冊鉤子 → 事件**靜默丟棄**（**不發往不存在的地方**），
  可用 `lifecycle.has_handlers("message_received")` 提前探測
- `data` 為 dict 時自動攜帶 `_trace_id`（不覆蓋已有值），與全鏈路追蹤打通
- 廣播與定向共用一套鉤子註冊：`emit(...)` 不帶 `to` 即全框架廣播，
  帶 `to` 則同一事件只對目標模組可見
- `emit_sync` / `submit_event`（相容 API）同樣支援 `to=` 參數

> [!NOTE]
> 定向事件是輕量通知，**不做目標校驗與懶喚醒**；需要目標存在性校驗、
> 契約審計或返回值時，改用 [RPC：module.call](#rpcmodulecall)。

## 慢載與呼叫

`module.call()` 對慢載模組是**透明喚醒**：

- 事件驅動慢載模組（`activate_on` 聲明）→ 走激活鎖 `_activate()`，激活後觸發器 stub 自動註銷
- 普通慢載模組 → 同步初始化或常規載入路徑（冪等）
- 喚醒失敗 → `ModuleNotAvailableError`

也就是說：**呼叫方不需要關心目標模組是否已載入**，也不需要為了喚醒它而等待任何事件。

定向事件（`lifecycle.emit(..., to=...)`）不做慢載喚醒——目標未載入即無鉤子，  
事件靜默丟棄；需要確保傳送到時改用 `module.call()`。

## 冷啟動回放

新裝 / 重啟的模組錯過了一段聊天——`get_load_strategy(replay=...)` 讓框架在模組
就緒後，把會話收件箱裡最近的訊息**回放給該模組自己**：

```python
from ErisPulse.loaders import ModuleLoadStrategy

class MyAIModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=False,
            priority=100,
            replay="5m",        # 回放最近 5 分鐘（"1h" / "300" 秒寫法均可）
        )

    async def on_load(self, event):
        @message.on_message()
        async def handle(e):
            if e.get("replayed"):
                # 合成事件：僅補上下文，不要觸發發送等副作用
                ...
```

語義細節：

- 數據來源是[會話收件箱](interaction.md#會話收件箱eventhistory)（`sdk.transcript.recent()`），
  模組加載完成後後台執行，不阻塞啟動
- 合成事件帶 `replayed: True` 標誌、完整的 `platform / detail_type / user_id / alt_message`，
  **只分發給本模組的處理器**——其他模組不受回放影響
- 收件箱未啟用 / 無記錄 / 時長聲明非法（`replay_invalid` 警告）時靜默跳過

## 事件冪等去重

平台 websocket 重新連接後，經常會重複推送同一事件（相同的 `event["id"]`）——分發入口會根據 id 做 LRU 去重（容量 4096），相同 id 的事件只會分發一次。

```toml
[ErisPulse.framework]
event_dedupe = true   # 預設開啟；測試環境固定 id 合成事件可關閉
```

適配器**註冊**（新連接生命週期的起點）時會自動重置去重緩存。

## 相關文件

- [互動對話系統](interaction.md) - wait_reply / 定時器 / 多路等待 / 對話互斥
- [作用域（scope）](scope.md) - 出站維度審計的完整設定
- [歸屬權（owner）系統](ownership.md) - owner 上下文如何貫穿跨模組呼叫
- [懶加載系統](lazy-loading.md) - 懶加載與事件驅動懶激活（activate_on）
- [生命週期管理](lifecycle.md) - 廣播層事件總線的機制



### 国际化（i18n）系统

# 國際化 (i18n) 系統

> [!TIP]
> **什麼時候需要讀這篇**：需要多語言文案、翻譯註冊或語言檢測時。不需要則跳過，不影響其它功能的使用。


ErisPulse v2.5.0 起內建了完整的國際化支援。框架核心及 CLI 界面均可根據您的系統語言自動切換顯示文本，也支援外部模組註冊自己的翻譯。

## 支援的語言

| 語言 | 代碼 | 說明 |
|------|------|------|
| 簡體中文 | `zh-CN` | 預設語言（框架原生語言） |
| 繁體中文 | `zh-TW` | 繁體中文（香港/澳門/台灣） |
| English | `en` | 英文（通用回退語言） |
| 日本語 | `ja` | 日文 |
| Русский | `ru` | 俄文 |

## 快速體驗

### 透過環境變數切換

```bash
# Windows PowerShell
$env:ERISPULSE_LANG = "en"
epsdk run

# macOS / Linux
ERISPULSE_LANG=ja epsdk run
```

### 透過配置文件切換

在 `config/config.toml` 中新增：

```toml
[ErisPulse.i18n]
language = "zh-TW"
```

設為 `"auto"`（預設值）則自動檢測系統語言。

### 在程式碼中手動切換

```python
from ErisPulse import i18n

# 手動設定語言
i18n.set_language("en")
print(i18n.get_language())  # "en"

# 重置為自動檢測
i18n.reset_language()
```

---

## 語言檢測機制

框架按以下優先級檢測使用者語言：

1. **環境變數 `ERISPULSE_LANG`** — 最高優先級，用於測試和臨時切換
2. **Windows API** — `GetUserDefaultLocaleName`（僅 Windows，不受 Git Bash 等工具覆蓋 `LANG` 的影響）
3. **環境變數** — `LANGUAGE` > `LC_ALL` > `LC_MESSAGES` > `LANG`（Unix/macOS 標準）
4. **系統 Locale** — `locale.getlocale()` / `locale.getdefaultlocale()`
5. **兜底** — en（英文）

### 就近映射原則

當檢測到的語言不是精確匹配時，按就近原則映射到支援的語言：

- `zh-TW`, `zh-HK`, `zh-MO`, `zh-Hant` → **繁體中文**
- 其他所有 `zh-*`（如 `zh-CN`, `zh-SG`）→ **簡體中文**
- `en-US`, `en-GB`, `en-AU` 等 → **英文**
- `ja-JP` → **日文**
- `ru-RU` → **俄文**
- 其他未識別語言 → **簡體中文（兜底）**

---

## 在模組中使用 i18n

您可以為自己的模組註冊翻譯文本，讓您的模組也支援多語言。

### 推薦寫法：透過 I18nClass 聲明翻譯鍵（v2.7.0+）

從 v2.7.0 起，模組/適配器可以像聲明 `ConfigClass` 一樣，透過嵌套類 `I18nClass` 聲明翻譯鍵。框架會在載入時**自動註冊**所有聲明的翻譯鍵，無需手動呼叫 `i18n.register()`。

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases import BaseConfig, BaseI18n, BaseModule, I18nKey


class MyModule(BaseModule):
    # 配置類（可選）
    @dataclass
    class ConfigClass(BaseConfig):
        welcome_msg: str = field(
            default="欢迎",
            metadata={
                # 這裡引用了 i18n 鍵 mymodule.welcome_msg
                "description": {"i18n": "mymodule.welcome_msg", "default": "欢迎消息"},
            },
        )

    # 翻譯鍵集合類（可選）
    # 聲明的鍵會被框架自動註冊，優先級早於 ConfigClass 生成預設配置
    class I18nClass(BaseI18n):
        # 屬性名自動拼接為完整鍵路徑：<模組名>.<屬性名>
        welcome_msg: I18nKey = I18nKey(
            default="Welcome Message",   # 語言無關的兜底，不註冊到任何語言
            zh_CN="欢迎消息",
            en="Welcome Message",
            ja="ウェルカムメッセージ",
            ru="Приветственное сообщение",
            zh_TW="歡迎訊息",
        )
        # 業務用到的其他翻譯鍵
        hello: I18nKey = I18nKey(
            default="Hello, {name}!",
            zh_CN="你好，{name}！",
            zh_TW="你好，{name}！",
            en="Hello, {name}!",
            ja="こんにちは、{name}！",
            ru="Привет, {name}!",
        )

        # 也可以顯式指定完整鍵路徑（不使用屬性名拼接）
        custom: I18nKey = I18nKey(
            key="mymodule.deep.nested.key",
            default="Default text",
            zh_CN="默认文本",
            zh_TW="預設文本",
            en="Default text",
            ja="デフォルトテキスト",
            ru="Текст по умолчанию",
        )
```

#### 為什麼推薦 I18nClass？

| 場景 | 手動 i18n.register() | I18nClass 聲明式 |
|------|-----------------------|------------------|
| 配置描述引用的 i18n 鍵 | 需手動註冊，且要趕在配置生成前 | 框架自動在配置生成前註冊 |
| 多語言翻譯聲明 | 散落在各個 on_load() 中 | 集中在類裡，一目了然 |
| 鍵名命名一致性 | 容易拼寫錯誤 | 屬性名作為鍵名後綴，IDE 可補全 |
| 卸載時清理 | 需手動 unregister_domain() | 框架使用統一 domain 註冊 |

#### I18nClass 的鍵路徑規則

- **預設**：使用 ``<模組註冊名>.<屬性名>`` 作為完整鍵路徑
  - 範例：模組名為 ``MyModule``，屬性 ``welcome`` → 鍵路徑 ``MyModule.welcome``
- **顯式**：透過 ``I18nKey(key="...")`` 參數指定任意點分路徑
  - 適合深層嵌套的鍵名（如 ``mymodule.config.basic.token``）

#### 在適配器中使用

適配器同樣支援 `I18nClass`，使用方式完全一致：

```python
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BaseI18n, I18nKey


class MyAdapter(BaseAdapter):
    @dataclass
    class ConfigClass(BaseConfig):
        endpoint: str = field(
            default="",
            metadata={
                # 配置描述引用了 adapter.MyAdapter.endpoint 鍵
                "description": {"i18n": "MyAdapter.endpoint", "default": "API 地址"},
            },
        )

    class I18nClass(BaseI18n):
        # 集中聲明配置描述引用的鍵與其他業務鍵的多語言譯文
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
```

適配器的 `I18nClass` 會在 `__init__` 階段（即配置模板生成之前）自動註冊，確保配置描述引用的 i18n 鍵已可用。

### 手動註冊自定義翻譯（舊寫法）

如果不使用 `I18nClass`，也可以直接呼叫 `i18n.register()` 註冊翻譯文本。

```python
from ErisPulse import i18n

# 註冊中文翻譯
i18n.register("zh-CN", {
    "my_module.welcome": "欢迎使用我的模块！",
    "my_module.goodbye": "再见！",
    "my_module.hello": "你好，{name}！",
}, domain="my_module")

# 註冊英文翻譯
i18n.register("en", {
    "my_module.welcome": "Welcome to my module!",
    "my_module.goodbye": "Goodbye!",
    "my_module.hello": "Hello, {name}!",
}, domain="my_module")
```

### 使用翻譯

```python
from ErisPulse import i18n

# 簡單翻譯
i18n.t("my_module.welcome")  # 自動使用當前語言

# 帶格式化參數
i18n.t("my_module.hello", name="Alice")

# 指定預設值（翻譯鍵不存在時返回）
i18n.t("my_module.unknown_key", default="預設文本")
```

### 在模組類中使用

```python
from dataclasses import dataclass, field
from ErisPulse import i18n
from ErisPulse.Core.Bases import BaseConfig, BaseModule

@dataclass
class MyModuleConfig(BaseConfig):
    welcome_msg: str = field(
        default="欢迎",
        metadata={
            "description": {"i18n": "my_module.welcome_msg", "default": "欢迎消息"},
            "ui": {"widget": "text", "group": "basic", "order": 1},
        },
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    async def on_load(self, event):
        # 實時讀取配置（每次訪問都反映最新值）
        self.logger.info(self.cfg.welcome_msg)
        self.logger.info(i18n.t("my_module.welcome"))

    @command("hello")
    async def hello_handler(self, event):
        name = event.get_user_nickname() or "friend"
        await event.reply(i18n.t("my_module.hello", name=name))

    async def on_unload(self, event):
        pass
```

### 卸載翻譯

```python
# 卸載整個域的翻譯
i18n.unregister_domain("my_module")
```

---

## 配置欄位多語言

從 v2.5.2 起，配置 Schema 全面支援 i18n。所有使用者可見的文本欄位均可引用 i18n 鍵，WebUI 和其他消費者會自動根據當前語言解析為對應文本。

### 支援的 i18n 欄位

| 欄位 | 位置 | 說明 |
|------|------|------|
| `description` | field metadata | 欄位描述 |
| `options[].label` | `ui.options` | select 控制項選項標籤 |
| `placeholder` | `ui.placeholder` | 輸入框佔位符 |
| `group_labels` | `_schema_meta` | 分組顯示名（Dashboard 分區標題） |

統一採用 `{"i18n": "key", "default": "文本"}` 格式，純字串則原樣透傳（向後相容）。

### 聲明 i18n 欄位

所有使用者可見文本欄位都支援 i18n：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyAdapterConfig(BaseConfig):
    # description i18n
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "平台 Token"},
            "required": True,
            "secret": True,
            "ui": {
                "widget": "password",
                "group": "basic",
                "order": 1,
                # placeholder i18n
                "placeholder": {"i18n": "my_adapter.token.ph", "default": "請輸入 Token"},
            },
        },
    )
    # options label i18n
    mode: str = field(
        default="a",
        metadata={
            "description": {"i18n": "my_adapter.mode", "default": "運行模式"},
            "ui": {
                "widget": "select",
                "group": "basic",
                "order": 2,
                "options": [
                    {"label": {"i18n": "my_adapter.mode.a", "default": "模式A"}, "value": "a"},
                    {"label": {"i18n": "my_adapter.mode.b", "default": "模式B"}, "value": "b"},
                ],
            },
        },
    )

    # group_labels i18n（分組顯示名）
    _schema_meta = {
        "group_labels": {
            "basic": {"i18n": "my_adapter.group.basic", "default": "基本設置"},
        }
    }
```

`default` 是兜底文本——當翻譯未註冊或查找失敗時顯示。

### secret 脫敏與配置校驗

標記為 `"secret": True` 的欄位會自動獲得**脫敏保護**（2.7.0 起）：

- **模板生成脫敏**：`dataclass_to_toml_with_comments()` 生成配置模板時，secret 欄位的真實值不會寫入檔案（顯示為空占位），避免敏感資訊落盤
- **通用脫敏工具**：`redact_secret(value)` 將非空值替換為 `***`，空值原樣返回，可用於日誌輸出等場景

```python
from ErisPulse.Core.Bases.config_schema import redact_secret

redact_secret("sk-xxxxxx")  # '***'
redact_secret("")           # ''
```

**配置校驗**（`validate_config()`）除 `required` 非空檢查外，2.7.0 起支援：

| 校驗項 | 元資料 | 範例 |
|--------|--------|------|
| 類型匹配 | 欄位聲明類型 | `int` 欄位傳入字串報錯 |
| 枚舉約束 | `ui.options` 或頂層 `options` | 值必須屬於允許選項 |
| 數值範圍 | 頂層 `min` / `max` | `metadata={"min": 1, "max": 65535}` |

```python
from ErisPulse.Core.Bases.config_schema import validate_config

@dataclass
class C(BaseConfig):
    mode: str = field(default="a", metadata={"ui": {"widget": "select", "options": ["a", "b"]}})
    port: int = field(default=80, metadata={"min": 1, "max": 65535})

errors = validate_config(C(mode="x", port=70000))  # 兩條錯誤：枚舉 + 範圍
```

### 註冊配置翻譯

配置欄位的 i18n 鍵和普通翻譯鍵一樣，使用 `i18n.register()` 註冊：

```python
from ErisPulse import i18n

# 註冊中文（與 default 一致，也可以不同）
i18n.register("zh-CN", {
    "my_adapter.token": "平台 Token",
}, domain="my_adapter")

# 註冊英文
i18n.register("en", {
    "my_adapter.token": "Platform Token",
}, domain="my_adapter")
```
> **推薦寫法**：使用 `I18nClass` 聲明翻譯鍵，框架會自動註冊（詳見上文「推薦寫法」章節），
> 無需手動呼叫 `i18n.register()` 或 `register_config_i18n()`。

也提供了便捷函數 `register_config_i18n()`，可自動從配置類提取鍵並註冊：

```python
from ErisPulse.Core.Bases.config_schema import register_config_i18n

# 自動提取 description.default 作為 zh-CN 翻譯
register_config_i18n(MyAdapterConfig, "zh-CN")

# 手動提供英文翻譯
register_config_i18n(MyAdapterConfig, "en", {
    "my_adapter.token": "Platform Token",
})
```

### WebUI 如何消費

`get_config_schema()` 返回的 schema 中，i18n 字典會原樣透傳。WebUI 前端可以根據當前語言呼叫 `i18n.t()` 解析。

如果需要服務端直接解析為字串（如返回給不支援 i18n 的前端），使用 `resolve_config_schema()`，它會將 `description`、`options[].label`、`placeholder`、`group_labels` 全部解析為當前語言的字串：

```python
from ErisPulse.Core.Bases.config_schema import resolve_config_schema

# 所有 i18n 欄位已解析為當前語言的字串
schema = resolve_config_schema(MyAdapterConfig)
print(schema["fields"]["token"]["description"])    # "平台 Token" 或 "Platform Token"
print(schema["fields"]["token"]["placeholder"])   # "請輸入 Token" 或 "Enter Token"
print(schema["fields"]["mode"]["options"][0]["label"])  # "模式A" 或 "Mode A"
print(schema["group_labels"]["basic"])             # "基本設置" 或 "Basic"
```

> `BaseConfig`、`BotAccountConfig`、`register_config_i18n()`、`resolve_config_schema()`
> 等類型與工具函數的實際定義位於 `ErisPulse.Core.Bases.config_schema`。
> `ErisPulse.runtime.config_schema` 保留為相容性 shims，
> **推薦從 `ErisPulse.Core.Bases` 統一匯入**（i18n 翻譯鍵相關類型除外，
> 它們位於 `ErisPulse.Core.Bases.i18n_schema`）。

## API 參考

### I18nManager

#### 核心方法

| 方法 | 說明 |
|------|------|
| `t(key, default=None, **kwargs)` | 取得翻譯文本（`gettext()` 是別名） |
| `set_language(lang)` | 手動設定語言 |
| `get_language()` | 取得當前語言 |
| `reset_language()` | 重置為自動檢測（並重新檢測環境） |
| `get_supported_languages()` | 取得所有支援的語言列表 |
| `has_translation(key, lang=None)` | 檢查翻譯鍵是否存在 |
| `register(lang, translations, domain)` | 註冊自定義翻譯 |
| `unregister_domain(domain)` | 卸載指定域的所有翻譯 |
| `reload()` | 重新載入內建翻譯並重新檢測語言 |

#### `t()` 方法詳解

```python
def t(self, key, /, default=None, **kwargs):
```

- `key` — 翻譯鍵（僅位置參數，不與 `**kwargs` 中的 `key=` 衝突）
- `default` — 翻譯不存在時返回的預設值，預設為 `None`（返回鍵名本身）
- `**kwargs` — 格式化參數，用於填補翻譯值中的 `{placeholder}`

範例：

```python
# 翻譯定義: "greeting": "你好，{name}！歡迎來到{place}。"
i18n.t("greeting", name="Alice", place="ErisPulse")
# 返回: "你好，Alice！歡迎來到ErisPulse。"
```

### BaseI18n / I18nKey（聲明式翻譯鍵）

從 v2.7.0 起，`ErisPulse.Core.Bases` 提供了基於類屬性的翻譯鍵聲明工具（推薦從 `ErisPulse.Core.Bases` 統一匯入）：

> ``I18nKey.default`` 是**語言無關的兜底文本**，不會註冊到任何語言。
> 要讓翻譯生效，必須顯式傳入至少一個語言參數（``zh_CN=`` / ``en=`` / ``ja=`` 等）。
> 這樣各國開發者可以自由使用自己母語填寫 ``default``，框架不做任何假設。

| 名稱 | 說明 |
|------|------|
| `I18nKey(default, *, key=None, zh_CN, zh_TW, en, ja, ru)` | 單個翻譯鍵聲明，`default` 為語言無關的兜底 |
| `BaseI18n` | 翻譯鍵集合基類（命名對應 `BaseConfig`），子類以類屬性聲明多個 `I18nKey` |
| `BaseI18n.register(prefix="", domain="app")` | 類方法：註冊所有聲明的鍵到 i18n系統 |
| `key` | `I18nKey` 的別名（書寫更簡潔） |

使用範例：

```python
from ErisPulse.Core.Bases import BaseI18n, key

class MyKeys(BaseI18n):
    # 簡潔別名寫法
    hello = key(
        default="Hello",
        zh_CN="你好",
        zh_TW="你好",
        en="Hello",
        ja="こんにちは",
        ru="Привет",
    )
    bye = key(
        default="Bye",
        zh_CN="再見",
        zh_TW="再見",
        en="Bye",
        ja="さようなら",
        ru="До свидания",
    )

# 獨立使用（手動註冊）
MyKeys.register(prefix="myapp.", domain="myapp")
```

### 從 SDK 實例存取

```python
from ErisPulse import sdk

# sdk.i18n 與直接匯入的 i18n 是同一個物件
sdk.i18n.set_language("en")
print(sdk.i18n.t("core.sdk.init.starting"))
```

---

## 運行時配置

### 透過配置 API 讀取 i18n 配置

```python
from ErisPulse.Core.Bases import I18nConfig
from ErisPulse.runtime import get_i18n_config

config = get_i18n_config()
print(config["language"])  # "auto" 或具體語言代碼

# I18nConfig 是 dataclass，可用於生成配置模板
schema = I18nConfig.__dataclass_fields__
```

### 配置項說明

在 `config/config.toml` 的 `[ErisPulse.i18n]` 部分：

```toml
[ErisPulse.i18n]
# 顯示語言，可選值:
# - "auto"      — 自動檢測系統語言（預設）
# - "zh-CN"     — 簡體中文
# - "zh-TW"     — 繁體中文
# - "en"        — 英文
# - "ja"        — 日文
# - "ru"        — 俄文
language = "auto"
```

---

## 最佳實踐

### 翻譯鍵命名

建議使用點號分隔的命名空間格式：

```
<模組名>.<類別>.<描述>
```

例如：`my_module.command.hello_desc`、`core.adapter.start_failed`

### 多語言覆蓋

不必一次提供所有語言的翻譯，缺失的語言會自動回退到英文，如果英文也沒有則顯示鍵名本身。

### 動態內容

對於動態產生的內容（如使用者名、數量等），使用 `{placeholder}` 格式化：

```python
# 翻譯定義
"user_count": "當前線上使用者：{count} 人"

# 使用
i18n.t("user_count", count=len(users))
```

### 日誌訊息

如果您的模組使用了框架的 Logger，這些訊息也會自動使用當前語言：

```python
self.logger.info(i18n.t("my_module.startup"))
```

---

## 與 CLI i18n 的關係

CLI 擁有**獨立**的國際化模組（`ErisPulse.CLI.i18n`），與框架核心的國際化模組完全解耦。

- **Core i18n** — 框架核心模組使用，外部模組可註冊翻譯
- **CLI i18n** — 命令列介面內部使用，不與 Core 共享翻譯資料

這種設計確保 CLI 的翻譯變更不會影響框架核心的穩定性。

## 相關文件

- **給模組配置欄位加多語言描述（ConfigClass）** → [配置指南](../user-guide/configuration.md)
- **模組卸載時翻譯域的自動回收** → [歸屬權（owner）系統](ownership.md)
- **從頭開發一個支援多語言的模組** → [模組開發指南](../developer-guide/modules/getting-started.md)



### 统一控制面（scope）

# 作用域（scope）

> [!TIP]
> **何時需要閱讀本文**：當需要控制模組可用性、事件准入或出站動作限制時。若不需要則跳過，不會影響其他功能的使用。

> **閱讀完你會知道**：三個作用域維度（模組可用性 / 事件准入 / 出站動作）各自的配置路徑、
> 判定優先級與拒絕行為，運行時 API 的用法，以及如何監控攔截（`scope.blocked` 事件）。
>
> **本文不涉及**：資源的歸屬與卸載回收（請見[歸屬權（owner）系統](ownership.md)）；
> 命令 ACL 與事件覆寫（請見[事件處理入門](../getting-started/event-handling.md)）。

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

作用域回答四個問題：**哪些模組可用、誰的事件收不收、某模組處理什麼文字、
模組能向外做什麼**。
控制權完全交給使用者：在模組 / 適配器 / 處理器 / 出站呼叫註冊的**上層**（配置
`ErisPulse.scope` 或運行時 `sdk.scope`）統一聲明，事件管線在入口、處理器過濾
與出站閘口自動讀取並執行。

| 維度 | 控制什麼 | 拒絕行為 | 配置路徑 |
|------|---------|---------|---------|
| **① 模組** | 哪些模組可用（平台 / Bot / 會話三級） | 被過濾的模組不觸發、不回覆（攔截廣播 `scope.blocked` 事件；命中的命令仍被認領阻斷） | `scope.platforms / bots / sessions` |
| **② 身份** | 事件收不收（適配器 / Bot / 會話 / 用戶四級） | 入口完全丟棄（攔截廣播 `scope.blocked` 事件） | `scope.identity.*` |
| **③ 出站** | 模組能發起哪些出站呼叫（訊息 / API / 請求，方法級白名單與黑名單） | 失敗回應（`retcode=34601`） | `scope.actions` |

> **相關系統**：命令是特殊的訊息事件處理器，其用戶黑白名單（ACL）與
> 實現參數覆寫由命令系統自持（`ErisPulse.event.command`），
> 請見 [事件處理入門](../getting-started/event-handling.md) 與 [配置指南](../user-guide/configuration.md)。

> **Bot 級鍵口徑**：`scope.bots` / `scope.identity.bots` 的鍵為平台 Bot 用戶 ID
> （事件 `self.user_id`，缺失時回退 `self.account_id`）。事件裡的 `self.account_id`
> （帳戶名）屬出站帳戶路由口徑（`Using` / `Api` / `get_file`），不適用於入站 Bot 級綁定；
> 運行時可經 `event.get_self_bot_id()` / `scope.bot_id_from_event(event)` 取綁定鍵，
> 出站帳戶標識經 `event.get_self_account_id()` / `scope.account_id_from_event(event)` 取。
> 歷史按帳戶名寫的 Bot 級綁定在主鍵未命中時回退命中（每平台每帳戶名警告一次提示遷移），
> 遷移到用戶 ID 後警告消失。

{!--< tips >!--}
1. 透過 `from ErisPulse.Core import scope` 導入單例（`sdk.scope` 同物件）
2. 判定：`scope.is_allowed(...)` / `scope.is_identity_allowed(...)` /
   `scope.is_action_allowed(...)` 對應 ①②③ 三個閘口
3. 讀寫：維度化參數方法（IDE 可補全）——
   `scope.set_module(...)` / `scope.set_identity(...)` / `scope.set_action(...)`；
   另有字典式兜底 `scope.get(path)` / `scope.set(path, v)` / `scope.delete(path)`
4. 事件處理器文字條件覆寫請見
   [事件處理入門 · 事件覆寫](../getting-started/event-handling.md#事件覆寫不改模組代碼覆寫任意事件類型的行為)；
   命令 ACL / 參數覆寫請見[事件處理入門](../getting-started/event-handling.md)
{!--< /tips >!--}

## 匹配條目語法（全系統統一）

作用域所有"名字列表"（模組名、身份鍵、出站條目）共用同一套匹配語法
（`ErisPulse.Core.text_match`）：

| 語法 | 示例 | 說明 |
|------|------|------|
| 精確名 | `"Chat"` | 全值比較，**大小寫不敏感** |
| glob | `"Tool*"`、`"spam_*"` | `*` 任意串 / `?` 单字符 / `[seq]` 字符集，大小寫不敏感 |
| 正則 | `"re:^Danger.*"` | 以 `re:` 前綴聲明，正則 `search` 匹配，預設大小寫不敏感 |

- 非法正則**靜默降級**為"不匹配"（不拋錯、不崩潰）
- 裝飾器參數（`pattern=` / `regex=`）為固定語義：`pattern` 是 glob、`regex` 是正則源碼
  （不加 `re:` 前綴）；作用域配置裡的正則條目**必須**帶 `re:` 前綴

## 全局兜底：`default_allow`

`default_allow` 是**全域唯一**的兜底開關（預設值為 `true`），  
對兩個判定維度統一生效：

- **模組維度**：未命中任何綁定 → `default_allow` 決定放行 / 拒絕  
- **身份維度**：未命中任何策略 → `default_allow` 決定放行 / 拒絕  

設為 `false` 即開啟「隱式拒絕」嚴格模式：白名單式管理，  
**未明確允許的全部拒絕**。

> **例外**：③ 出站維度**不受** `default_allow` 影響——它是獨立的收緊開關，  
> 預設全允許，僅顯式規則才限制（框架層 owner 為空的呼叫恆放行）。  
> 這樣嚴格的全域模式不會意外掐斷所有模組的消息回覆。  
> 命令 ACL 有獨立的 `ErisPulse.event.overrides.acl_default_allow` 兜底，互不影響。

## 配置文件

```toml
[ErisPulse.scope]
default_allow = true        # 全局兜底（false = 隱式拒絕嚴格模式）
cache_size = 1024           # LRU 緩存大小

# ── ① 模組維度（優先級：會話 > Bot > 平台）──
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]   # 白名單：精確名 / glob / re: 正則
blocked = ["re:^Danger"]
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Chat"]
merge = true                  # 在平台級綁定基礎上追加（預設整體覆蓋）
[ErisPulse.scope.sessions.onebot11."789012345"]
modules = ["Chat"]

# ── ② 身份維度（優先級：使用者 > 會話 > Bot > 適配器）──
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                   # 整個適配器的事件全部丟棄
[ErisPulse.scope.identity.bots.onebot11."123456"]
deny = true
[ErisPulse.scope.identity.sessions.onebot11."g_blocked"]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true
[ErisPulse.scope.identity.users.onebot11."u_bad"]
deny = true
[ErisPulse.scope.identity.users.onebot11."spam_*"]   # 表名支援 glob / re: 正則
deny = true

# ── ③ 出站維度（預設全允許，顯式收緊才禁）──
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                    # 全禁發送
api = { allow = ["get_*"] }                               # 僅允許查詢類標準 API
request = { deny = true }                                 # 禁止處理請求
```

## ① 模組維度

**一句話**：按平台 / Bot / 會話三級綁定控制「這個上下文裡哪些模組可用」，被過濾模組不觸發、不回覆（命中的命令仍被認領阻斷）。

回答「某個上下文裡，哪些模組可用」。預設全部開放；配置綁定後才開始過濾，
**模組與適配器無需任何改動**。

```mermaid
flowchart TD
    A["事件到達某模組的處理器/命令"] --> B{"scope.is_allowed<br/>(platform, bot, module, session)"}
    B --> C{"解析鏈：會話級 > Bot 級 > 平台級<br/>（子級 merge = true 時逐級聯集）"}
    C -->|"命中"| D["blocked 命中 → 拒絕<br/>modules 非空 → 僅白名單放行<br/>都空 → default_allow"]
    C -->|"未命中"| E["default_allow（預設 true = 放行）"]
    D -->|"拒絕"| Z["不回覆<br/>（攔截廣播 `scope.blocked` 事件；命中的命令仍被認領阻斷）"]
```

- **解析優先級：會話級 > Bot 級 > 平台級**，高優先級綁定**整體覆蓋**低優先級；
  子級綁定寫 `merge = true` 時改為與低優先級**逐條目聯集**（modules / blocked 各自合併，
  `merge` 本身是控制鍵，不算條目）
- **預設語義**：被過濾模組的命令與處理器不觸發、不回覆，TRACE 級日誌可見
  （`core.scope.denied`）；攔截同時廣播 `scope.blocked` 生命週期事件（訂閱
  即可觀測誰被攔、為何被攔）；命中的**命令**仍會被認領阻斷——命令文字不再漏給
  低優先級訊息處理器，消除「命令被拒後訊息處理器又回應一次」的雙重回應歧義
- **框架級處理器**（`scope_exempt=True` 或 owner 為空）不受影響；模組名為空（框架層資源）始終放行
- **會話感知說明與命令查詢**：命令查詢 API（`command.help` /
  `get_command` / `get_commands` / `get_group_commands` / `get_visible_commands`，
  以及 `module.get_commands_overview`）均支援可選 `event=` 或顯式
  `platform=` / `bot_id=` / `session_id=` 關鍵字——當前會話不可用模組的命令
  不再出現在結果中（`get_command` 回傳 None、單命令說明按「未註冊」處理，
  與預設語義一致）；不傳上下文則保持全量行為

### 綁定繼承（merge）

預設整體覆蓋的語義清晰可預測；需要在上級基礎上**追加**時，在子級寫 `merge = true`：

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool"]      # 平台級：允許 Chat、Tool

[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true                    # 該 Bot 實際生效 = ["Chat", "Tool", "Music"]
```

- 合併規則：`modules` 與 `blocked` 各自取**聯集**；綁定內 `blocked` 仍優先於 `modules`
- 鏈式合併：平台 → Bot → 會話逐級疊加，每一級獨立決定 `merge` 或覆蓋

## ② 身份維度（事件准入）

**一句話**：按用戶 / 會話 / Bot / 適配器四級策略在分發入口完全丟棄「不該收的事件」，deny 优先于 allow。

回答「誰的事件收不收」。被拒絕的事件在**分發入口完全丟棄**——
不進入中間件與任何處理器（含框架級），僅 TRACE 級日誌可見（`core.scope.identity_denied`）。

- **解析優先級：用戶 > 會話 > Bot > 適配器**，取最具體的已配置策略；deny 优先于 allow
- 每個身份一條綁定，綁定為二元策略：`allow = true` 或 `deny = true`；身份 ID（適配器名 / Bot ID / 會話 ID / 用戶 ID）作表名
- 身份 ID 作表名時支援 glob / 正則（如 `"spam_*"` 拉黑一批垃圾用戶）
- 典型用法——上級 deny、個人 allow 做「例外放行」：

```toml
[ErisPulse.scope.identity.adapters.onebot11]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true   # 即使適配器級拒絕，u_admin 的事件仍然放行
```

## ③ 出站維度（限制模組發起出站呼叫）

**一句話**：以方法級白黑名單約束模組發起的訊息 / API / 請求呼叫，被拒呼叫不發起任何網路請求、直接回傳 `retcode=34601`。

約束模組**發起的出站動作**：訊息傳送 / 標準 API 動作 / 請求操作。
三類動作對應底層 DSL：`Event.reply` 與 `Send`（send）、`Api` / `call_api`（api）、
`Request` 的 accept/reject（request）。模組在事件 handler 執行期發起的出站呼叫
攜帶模組 owner，由本維度統一判定。

### 規則形態（內聯表）

每個動作的規則是一張內聯表：`{ allow = [...], deny = true|[...] }`。
同一動作只能有一種規則（TOML 鍵不可重複，全禁與細粒度二選一）：

```toml
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                  # 全禁傳送（Event.reply / Send DSL）
# 或方法級細粒度：send = { allow = ["Text", "Image*"], deny = ["File"] }
api = { allow = ["get_*"] }                             # 僅放行查詢類標準 API
# 或動作級黑名單：api = { deny = ["set_*", "leave_*"] }
request = { deny = true }                               # 禁止處理請求 accept/reject
```

- `send` 的條目符合**傳送方法名**（`Text` / `Image` / `File` ...），
  `api` 的條目符合**標準動作名**（`get_group_info` / `set_group_name` ...）
- 條目支援精確名 / glob / `re:` 正規表示式（與全系統統一語法一致，不區分大小寫）
- `allow` 寫單個字串等價於單條目列表：`send = { allow = "Text" }`

### 判定語義

**預設全允許**——未設定、或 owner 為空（框架層內部呼叫）均放行。
設定規則後按以下順序判定：

1. `deny = true` → 拒絕
2. `deny` 列表命中呼叫名 → 拒絕
3. `allow` 列表非空且呼叫名未命中（或呼叫無名稱）→ 拒絕
4. 其餘放行

被拒呼叫不發起任何網路請求，直接回傳標準失敗回應
（`retcode = 34601`，見 [api-response §5.3](../standards/api-response.md#53-框架擴充回傳碼34xxx-平台錯誤段的低三位自訂)）。
三個動作互相獨立，可只限其一。

```python
# 執行階段 API
sdk.scope.set_action("MyModule", "send", deny=True)              # 全禁傳訊息
sdk.scope.set_action("MyModule", "send", allow=["Text"])         # 僅允許傳文字
sdk.scope.is_action_allowed("MyModule", "send", name="Image")    # False
sdk.scope.is_action_allowed("MyModule", "api", name="get_user_info")  # 按規則判定
sdk.scope.delete_action("MyModule", "send")                      # 恢復允許
sdk.scope.get_action("MyModule", "send")                         # 該動作目前規則
```

## 運行時 API

作用域運行時 API 分三層：**判定**（三問）、**維度化讀寫**（每維 `set` / `get` / `delete`
參數化方法，簽名全類型標註，IDE 可補全）、**字典式兜底**（點分路徑直達任意節）。

```python
from ErisPulse import sdk

scope = sdk.scope
```

### 判定（三問）

```python
scope.is_allowed("onebot11", "123456", "Chat")                 # ① 模組維度
scope.is_allowed("onebot11", "123456", "Chat", "789012345")    # 含會話級
scope.is_allowed("onebot11", "123456", None)                   # 框架層資源 -> True

scope.is_identity_allowed("onebot11", "123456", "group_9", "u1")   # ② 身份維度

scope.is_action_allowed("MyModule", "send")                    # ④ 出站維度
scope.is_action_allowed("MyModule", "send", name="Image")      # 方法級細粒度
```

### ① 模組維度

```python
# 綁定（層級由參數決定：session_id > bot_id > 平台級）
scope.set_module("onebot11", bot_id="123456", modules=["Chat", "Tool*"])
scope.set_module("onebot11", blocked=["re:^Danger"])                       # 平台級
scope.set_module("onebot11", bot_id="123456", session_id="g9", modules=["Chat"])  # 會話級
scope.set_module("onebot11", bot_id="123456", modules=["Music"], merge=True)      # 與現有條目並集
scope.set_module("onebot11", bot_id="123456", modules=["Chat"], persist=False)    # 僅運行時

# 讀 / 刪
scope.get_module("onebot11", bot_id="123456")   # {"modules": ["Chat"], "blocked": []}
scope.delete_module("onebot11", bot_id="123456")
```

> `merge=True` 是**寫時並集**（與該級現有綁定合併條目）；跨級解析期的
> `merge = true` 配置鍵見上文[綁定繼承](#綁定繼承merge)——兩者是獨立機制。

> **運行時綁定（`persist=False`）語義**：運行時綁定保存在獨立的覆蓋層中，
> **任意後續配置寫入 / 配置檔案熱更新都不會沖掉它們**（配置樹重建後按寫入順序
> 自動重放，含運行時刪除）。它們不落盤，進程重啟後丟失；模組卸載時該模組寫入的
> 運行時綁定會被兜底清理。隨後對同一路徑執行 `persist=True` 寫入（用戶持久化語義）
> 將取代運行時規則。

### ② 身份維度

```python
# 綁定策略（層級由參數決定：user > session > bot > adapter；allow / deny 二選一）
scope.set_identity("onebot11", user_id="u_bad", deny=True)
scope.set_identity("onebot11", user_id="spam_*", deny=True)    # 鍵支援 glob / re: 正則
scope.set_identity("onebot11", bot_id="123456", session_id="g9", allow=True)

# 讀 / 刪
scope.get_identity("onebot11", user_id="u_bad")   # {"deny": True}
scope.delete_identity("onebot11", user_id="u_bad")
```

### ③ 出站維度

```python
# 設置限制規則（allow: str|list；deny: bool|str|list；整規則替換語義）
scope.set_action("MyModule", "send", deny=True)                    # 全禁發送
scope.set_action("MyModule", "send", allow=["Text"])               # 僅允許發文本
scope.set_action("MyModule", "api", deny=["set_*", "leave_*"])     # 禁管理類 API

# 讀 / 刪
scope.get_action("MyModule", "send")       # {"allow": ["Text"]} 原始規則
scope.delete_action("MyModule", "send")    # 移除單動作
scope.delete_action("MyModule")            # 移除該模組全部動作限制
```

### 通用

```python
scope.get("platforms")   # 字典式兜底：點分路徑讀任意節
scope.topology()         # 全量配置樹（供 Dashboard）
scope.stats()
# {"module_calls": .., "module_filtered": .., "identity_checks": .., "identity_denied": ..,
#  "action_checks": .., "action_denied": .., "cache_hits": .., "cache_misses": ..}
scope.reset_stats()
scope.clear()           # 清空全部配置（僅記憶體生效）
```

### 高級：字典式點分路徑兜底

維度化方法覆蓋日常場景；需要直達任意節點（或未來新增的維度）時，
可用字典式 API——`get` / `set` / `delete` 接受點分路徑（dict 深合併、寫後立讀），
並提供 `scope[path]` / `scope[path] = v` / `del scope[path]` / `path in scope` 協議：

```python
scope.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []})
scope.set("identity.users.onebot11.u_bad", {"deny": True})
scope.get("actions.MyModule.send")

scope["platforms.onebot11"]        # 讀（不存在拋 KeyError）
scope["platforms.onebot11"] = {...}  # 寫
del scope["platforms.onebot11"]      # 刪
"actions.MyModule" in scope          # 存在性
```

## 拦截可觀測：`scope.blocked` 事件

作用域攔截（模組過濾 / 身份拒絕）發生時會廣播生命週期事件 **`scope.blocked`**，
讓"誰被擋、在哪一層被擋"可訂閱、可統計、可在 Dashboard 呈現——攔截預設
不回覆，但不再是不可知的黑盒。

| 字段 | 說明 |
|------|------|
| `dimension` | `"module"`（模組維度過濾）/ `"identity"`（身份准入拒絕） |
| `module` | 被過濾的模組名（僅模組維度） |
| `platform` / `bot_id` / `session_id` / `user_id` | 攔截發生的來源上下文 |

```python
from ErisPulse.Core.lifecycle import lifecycle

@lifecycle.on("scope.blocked")
def on_blocked(data):
    print(f"已攔截：{data['dimension']} {data.get('module') or data.get('user_id')}")
```

- 事件經 `fire` 後台廣播（無監聽者時零開銷，不拖熱路徑）
- 緩存命中的重複攔截**不**重複廣播——同一組合只在緩存失效時廣播一次
- 與 `adapter.event.blocked`（中間件否決）相區分：那個是事件級丟棄，本
  事件是作用域准入門的模組 / 身份過濾

## 緩存與熱更新

- `is_allowed` / `is_identity_allowed` / `is_action_allowed` 結果帶 **LRU 緩存**
  （`scope.cache_size` 可調），`set` / `delete` /
  配置熱更新（`config.updated` / `config.set`）自動失效
- 所有維度配置改了**立即生效**，無需重啟
- 作用域是"逐事件"判斷，不跨事件記憶：配置變了，下一條事件即按新規則

## 配置格式校驗

加載 / 熱更新時逐節校驗配置格式：類型錯誤的節（如 `platforms` 寫成了字串）、
非法的出站規則（如 `allow` 寫成數字）、未知動作名、未知的頂層鍵（如 `alow` 拼寫錯誤）
會輸出 **WARNING** 並忽略對應節 / 條目，其餘合法配置照常生效——寫錯不再靜默失效。

## 常見問題與注意事項

### 1. 配置層級與覆蓋

- 模組維度：會話級 > Bot 級 > 平台級，**整體覆蓋**（子級 `merge = true` 時逐條目並集）。
  想「平台允許 Chat，Bot 再加 Music」，可在 Bot 級寫 `merge = true`，或同時列出兩者
- 身份維度：使用者 > 會話 > Bot > 適配器，取**最具體**的已配置策略（可做例外放行）
- 命令使用者黑白名單：精確命令名優先於 glob 鍵（見 `event.overrides.acl`）

### 2. 模組/命令沒反應

先懷疑作用域而不是模組本身：

```python
from ErisPulse import sdk

print(sdk.scope.is_allowed(event.get_platform(), bot_id, "MyModule", session_id))
print(sdk.scope.is_identity_allowed(event.get_platform(), bot_id, session_id, user_id))
print(sdk.scope.stats())   # module_filtered / identity_denied > 0 說明有拦截記錄
```

被過濾預設不回應（模組維度與身份維度，避免暴露規則），但會廣播 `scope.blocked` 生命週期事件、統計持續累計；
命令維度被 ACL 拒絕會顯式回應「權限不足」。

### 3. 出站動作被拒時排查

```python
from ErisPulse import sdk

print(sdk.scope.get("actions.MyModule"))
print(sdk.scope.stats())   # action_denied > 0 說明有呼叫被拦截
```

拦截是**顯式**的：被拒呼叫返回 `retcode = 34601` 的標準失敗回應（不發起網路請求）。

### 4. 會話標識跨平台隔離

`(platform, session_id)` 組合才是唯一標識。`scope.sessions.onebot11."789"`
只作用於 onebot11，不會影響 telegram 上同為 `789` 的會話。身份維度的使用者鍵同理。

## 拓撲樹 API

`ModuleManager.get_topology()` 與 `AdapterManager.get_topology()` 提供模組/適配器歸屬關係資料，
`sdk.get_topology()` 一鍵聚合（含作用域 `scope`）：

```python
from ErisPulse import sdk

topology = sdk.get_topology()
# {
#   "modules": {                                   # 模組 → 擁有的資源
#     "Chat": {
#       "loaded": True, "enabled": True,
#       "commands": ["chat", "translate"],
#       "handlers": {"message": 2, "notice": 1},
#       "routes": {"http": ["/Chat/api"], "ws": [], "sse": []},
#       "lifecycle_hooks": 3,
#     }
#   },
#   "adapters": {                                  # 適配器 → Bot → 作用域
#     "onebot11": {
#       "status": "started", "enabled": True,
#       "bots": {"123456": {"status": "online", "scope": {...}}},
#       "scope": {"modules": [...], "blocked": [...]},
#     }
#   },
#   "scope": {                                     # 作用域（模組 / 身份 / 出站動作）
#     "platforms": {...}, "bots": {...}, "sessions": {...},
#     "identity": {"adapters": {...}, "bots": {...}, "sessions": {...}, "users": {...}},
#     "actions": {...},
#   },
# }
```

- 模組拓撲聚合了該模組註冊的命令、事件處理器、HTTP/WS/SSE 路由與生命週期鉤子，便於繪製模組資源樹。
- 適配器拓撲聚合了各適配器狀態、下屬 Bot 狀態及平台級/Bot 級作用域綁定（模組維度）。
- **JSON 安全輸出**：`get_topology(json_safe=...)` 預設 `True`，返回的結構可直接 `json.dumps`——模組 `info` 僅保留純資料的 `meta` 子表（丟棄 `module_class` / `strategy` 等執行時物件），並對其餘節點（含適配器作者塞入 Bot `info` 的任意物件）做兜底淨化（類物件取 `__name__`、不可序列化物件退化 `str()`）。Dashboard / WebUI 可直接序列化返回；需要原始物件時傳 `json_safe=False`。

## 相關文件

依下一步意圖選擇：

- **想控制資源歸屬與卸載回收** → [歸屬權（owner）系統](ownership.md)——作用域管「資源是否生效」，歸屬權管「資源歸誰、誰卸載時被回收」
- **想稽核跨模組呼叫** → [模組間通訊](module-communication.md)——`module.call` 如何以呼叫方身分通過出站閘口
- **想灰度發布模組新版本** → [影子模組與灰度轉正](shadow.md)——以獨立 owner 並行試運行
- **查配置節寫法與熱更新行為** → [配置指南](../user-guide/configuration.md)



### 归属权（owner）系统

# 归屬權（owner）系統

> [!TIP]
> **什麼時候需要讀這篇**：排查資源泄漏、理解卸載清理鏈路或聲明歸屬資源時。不需要則跳過，不影響其它功能的使用。

> **讀完你會知道**：owner 上下文如何自動歸屬資源、歸屬資源全景表、卸載/禁用時
> 清理鏈的完整時序，以及哪些資源不隨卸載清理（設計邊界）。
>
> **本篇不涉及**：資源"何時生效"的權限判定（見[作用域（scope）](scope.md)）；
> 後台任務的推薦寫法與強制取消邊界（見[生命週期管理 · 後台任務歸屬與自動取消](lifecycle.md#後台任務歸屬與自動取消)）。

歸屬權是模組"即插即用"的基石：模組在加載期間註冊的一切框架資源自動記名，
卸載/禁用時按記名一鍵回收——模組作者只需聲明資源，無需手寫清理邏輯。

> **相關系統**：作用域（scope）在事件分發時決定"資源是否生效"，
> 归屬權在生命週期中決定"資源歸誰、誰卸載時被回收"。
> 作用域詳見[統一控制面（scope）](scope.md)，後台任務詳見
> [生命週期管理](lifecycle.md#後台任務歸屬與自動取消)。

{!--< tips >!--}
1. 归屬在**註冊瞬間**按 `current_owner` 自動記錄，模組代碼零改動
2. 卸載/禁用共用同一條清理鏈（`_cleanup_module_registrations`），每步失敗僅告警不中斷
3. 用戶配置語義的資源（持久化覆寫 / scope 規則 / 命令 ACL）**不**隨模組卸載清理
4. 工具模組托管的外部句柄可用 `on_cleanup(cb)` 掛入清理鏈，對方模組卸載時自動回調（見[工具模組指南](#工具模組指南托管其它模組的句柄)）
{!--< /tips >!--}

## owner 上下文機制

owner 透過上下文變數 `current_owner` 傳遞（`ErisPulse.runtime.context`）：

```python
from ErisPulse.runtime import owner_scope, get_current_owner

with owner_scope("MyModule"):
    # 此區間內註冊的一切資源自動歸屬 MyModule
    assert get_current_owner() == "MyModule"
```

框架在以下時機自動注入 owner（模組/適配器程式碼無需手動包裝）：

| 時機 | owner 值 | 位置 |
|------|----------|------|
| 模組 `load()` | 模組名 | 實例化 + `on_load` 全程 |
| 適配器 `start()` / `restart()` | 平台名 | 適配器啟動全程 |
| `activate_on` 懶加載 stub 注冊 | 模組名 | 占位命令/處理器註冊 |
| 事件處理器執行期 | 處理器歸屬模組名 | handler / 命令入口重注入 |
| 入口腳本（`__main__`）頂層直接調用註冊型 API | `__main__`（入口 owner） | 無 owner 上下文時的隱式歸屬，見下節 |

執行期重注入意味著：模組在 `on_load` 裡宣告的命令處理器**運行中**調用
註冊型 API（如 `sdk.adapter.on()`、`overrides.*.set(persist=False)`），
同樣會自動歸屬本模組。

### 入口腳本的隱式歸屬

內嵌式寫法（直接在 `main.py` 裡寫處理器）沒有模組 / 適配器承載。入口腳本
頂層**直接調用**的註冊型 API 在無 owner 上下文時歸屬入口 owner `__main__`，
覆蓋：命令、事件處理器、`sdk.adapter.on()` / `middleware`、路由（裝飾器與
`register_*_route`）、路由中間件與首頁入口、生命週期鈎子、日誌訂閱、主人身源
provider、自定義會話類型、平台事件方法注入、對話恢復工廠、連接登記。

- **回收**：`ownership.reclaim("__main__")` 一次性回收；`sdk.uninit()` 自動執行，
  同進程反覆 `init()` / `uninit()` 不會疊加
- **可見性**：`ownership.counts("__main__")` 查看在冊資源；入口 owner 隨進程存活，
  不計入孤兒掃描
- **作用域**：入口腳本資源不參與模組維度的作用域過濾（與歸屬前行為一致）
- **執行期**：入口處理器運行期間 `current_owner == "__main__"`，其內派生的後台
  任務歸屬入口 owner

邊界：歸屬只認**直接調用方**——只有在入口腳本頂層、或入口腳本內定義的函數 /
處理器裡直接註冊才歸屬。經入口腳本導入的其它檔案（如 `handlers.py`）裡註冊的
資源仍無歸屬，需要回收時用 `owner_scope("名字")` 显式包住；處理器之外直接
創建的後台任務無歸屬，由 `sdk.uninit()` 的全局兜底取消；路由裝飾器仍需顯式
命名空間（`@sdk.router.get("MyApi", "/path")`）。

### bind_owner：把歸屬縫進回調與執行緒入口

`owner_scope` 作用於程式碼塊；`bind_owner(fn)` 把上下文"縫進"函數本身——
包裝瞬間捕獲 `current_owner`，此後無論誰、從哪個執行緒或事件循環調用，都以
原 owner 身份執行。新執行緒預設空上下文（Timer / watcher / 第三方執行緒池的
觸發路徑 `current_owner` 為 None），其內創建的任務不進歸屬表、模組卸載時
取消不掉（跨 loop 殘留的來源之一），經包裝後歸屬隨身攜帶：

```python
from ErisPulse.runtime import bind_owner

class MyModule(BaseModule):
    async def on_load(self, event):
        # 交給第三方調度器 / 執行緒池前先包裝：
        external_scheduler.submit(bind_owner(self._poll))

    async def _poll(self):
        # 運行期間 current_owner == "MyModule"，卸載時可被正確回收
        ...
```

- `async` 函數保持 `async`，owner 跨全部 `await` 生效；普通函數僅在同步
  執行期間生效
- 框架自有入口（`self.spawn()` / 命令處理器）已自動攜帶歸屬，本函數只用於
  **框架之外的觸發路徑**（外部調度器、`threading.Timer`、回調註冊表等）

## 歸屬資源全景

模組在載入上下文內註冊的以下資源均記錄歸屬，卸載/停用時自動回收：

| 資源 | 註冊方式 | 清理調用 |
|------|----------|----------|
| 命令 | `@command()` / 命令 dict 聲明 | `command.unregister_by_owner()` |
| 事件處理器 | `@message` / `@notice` / `@request` / `@meta` | `handler.unregister_by_owner()` |
| 適配器事件監聽 | `sdk.adapter.on()` / `raw=True` | `adapter.unregister_handlers_by_owner()` |
| 適配器中間件 | `@sdk.adapter.middleware` | 同上 |
| 路由（HTTP/WS/SSE） | `router.http()` / `websocket()` / `sse()` | 按命名空間 + 按 owner 双重兜底 |
| 路由中間件 | `@router.middleware()` / `add_middleware()` | `router.unregister_all_by_owner()` |
| Dashboard 首頁入口 | `router.register_home_entry()` | `unregister_home_entries_by_owner()` |
| 自訂會話類型 | `register_custom_type()` | `unregister_custom_types_by_owner()` |
| 平台事件方法注入 | `register_event_method()` / `register_event_mixin()` | `unregister_event_methods_by_owner()`（模組卸載自動回收，舊閉包不再洩漏） |
| 後台任務 | `self.spawn()` | `cancel_owner_tasks()` |
| 外部歸屬清理鉤子（工具模組托管） | `runtime.on_cleanup(cb)` | `run_owner_cleanups()`（卸載/停用/適配器關閉鏈內觸發） |
| 生命週期鉤子 | `lifecycle.register()` | `lifecycle.unregister_by_owner()` |
| 主人身源 provider | `master.provider` | `master.unregister_by_owner()` |
| i18n 翻譯鍵 | `I18nClass` 聲明（domain=模組名） | `i18n.unregister_domain()` |
| 事件覆寫（執行時） | `overrides.*.set(persist=False)` | `overrides.unregister_by_owner()` |
| 互動會話（wait_reply 等待 / 租約） | `event.wait_reply()` / `sdk.interaction.acquire()` | `interaction.cancel_by_owner()`（等待方立即收到取消） |
| 上下文資料 | `runtime/context` 按 owner 記錄 | 按模組精確清理 |

適配器端的對應資源（以平台名為 owner）在適配器 `shutdown()` / `restart()`
時由 `_cleanup_adapter_resources` 回收，另含：

| 資源 | 清理調用 |
|------|----------|
| 適配器自有的 `on()` 處理器與中間件 | `adapter.unregister_handlers_by_owner(platform)` |
| 平台事件方法擴展（`EventMixin`） | `unregister_platform_event_methods(platform)` |
| 自訂會話類型 | `unregister_custom_types_by_owner(platform)` |
| 互動會話（該平台掛起的 wait_reply / 租約） | `interaction.cancel_by_platform(platform)` |
| i18n 翻譯域（domain=配置鍵） | `i18n.unregister_domain(配置鍵)` |
| 細顆粒命名空間路由 | `router.unregister_all_by_owner(platform)` |
| 外部歸屬清理鉤子 | `run_owner_cleanups(platform)` |
| 經 `track()` 登記的外部資源 | `release_owner_tracked(platform)` |

## 卸載/禁用清理序列

`unload()` 與 `disable()` 共用同一條清理鏈（每步獨立 try/except，
失敗僅記日誌，**不中斷後續清理**）：

```mermaid
flowchart TD
    A["unload / disable"] --> B["on_unload()（超時保護）"]
    B --> C["兜底取消後台任務（cancel_owner_tasks）"]
    C --> C1["外部歸屬清理鈎子<br/>（工具模組 on_cleanup 登記，run_owner_cleanups 觸發）"]
    C1 --> D["_cleanup_module_registrations<br/>＝ 归屬權門面 ownership.reclaim_sync()"]
    D --> D1["i18n 翻譯域"]
    D1 --> D2["路由：命名空間 + owner 兜底<br/>（按路由物件同一性精確刪除，<br/>含中間件 / 首頁入口）"]
    D2 --> D3["適配器事件處理器 / 中間件"]
    D3 --> D4["命令 + 事件處理器"]
    D4 --> D5["自定義會話類型"]
    D5 --> D5b["平台事件方法注入"]
    D5b --> D6["運行時事件覆寫（persist=False）"]
    D6 --> D7["主人身源 provider"]
    D7 --> D8["生命週期鈎子"]
    D8 --> E["移除 SDK 屬性 + 慢加載代理"]
    E --> F["自動輕審計：孤兒 owner 告警"]
```

`sdk.uninit()` 退出時另有全局兜底：全部適配器 shutdown → 全部模組 unload →
`router.stop()`（清空路由/中間件/首頁入口）→ `cancel_all_background_tasks()` →
清空事件處理器與鈎子。

## 归属权统一门面（ownership）

清理链的十六个步骤收敛在归属权统一门面 `ErisPulse.Core.ownership` 下，
四个动词覆盖"注销、计数、扫描、审计"——子系统各自的 `*_by_owner` 注销
函数保持不变，作为门面的内部实现：

| 动词 | 用途 |
|------|------|
| `ownership.reclaim(owner)` | 统一注销 owner 名下全部资源（任务取消 → 清理钩子 → 注册类资源；异步完整版） |
| `ownership.reclaim_sync(owner)` | 注册类资源注销（同步版，供同步卸载路径） |
| `ownership.counts(owner=None)` | 只读统计 owner 在册资源（None 为全部 owner） |
| `ownership.orphans()` | 孤儿扫描：资源在册而 owner 已注销（泄漏实锤清单） |
| `ownership.audit(owner, deep=)` | 泄漏审计报告（计数 + 孤儿 + 可选 gc 实例普查） |

```python
from ErisPulse.Core import ownership

ownership.reclaim_sync("MyModule")       # {'commands': 1, 'routes_http': 2, ...}
ownership.counts("MyModule")             # 在册资源计数
ownership.orphans()                      # [{"owner": "ghost", "total": 2, ...}]
```

**审计入口**：

- 卸载 / 重载后**自动轻审计**：发现孤儿 owner 资源即 WARNING 告警（零开销计数扫描）
- `sdk.module.audit(name, deep=True)`：模组实例 gc 普查——实例不可回收时
  给出引用方类型（定位"谁攥着旧实例"）；有全局暂停开销，仅显式排障使用
- 深普查属显式操作，不设配置键、不做自动修复

## 嵌套生命週期（ownership.nest）

> 本节特性需要 ErisPulse **2.12+**。

允许一个模组（父）托管另一批 owner（子），父被回收时子整体回收。典型场景：
脚本引擎模组内跑子插件、Dashboard 托管面板扩展、工具模组代管外部注册表条目。

```python
from ErisPulse.Core import ownership

ownership.nest("ScriptEngine", "ScriptEngine.plugin_a")
ownership.nest("ScriptEngine", "ScriptEngine.plugin_b")

ownership.nested_children("ScriptEngine")
# frozenset({"ScriptEngine.plugin_a", "ScriptEngine.plugin_b"})

ownership.unnest("ScriptEngine", "ScriptEngine.plugin_a")
```

| 项 | 约定 |
|----|------|
| 回收顺序 | 子先于父；同级按注册逆序（后注册的先回收） |
| 回收范围 | 资源级（任务 / 连接 / 路由 / 命令 / tracked 资源 / 清理钩子），**不触发子的模组级 `on_unload`** |
| 环检测 | `nest` 拒绝自环与已存在的反向链，返回 `False` 并告警 |
| 子先亡 | 子被独立回收（`reclaim` / `reclaim_sync`）时自动 `unnest`，父侧不保留悬挂关系 |
| 超时 | 单个子回收受 `CLEANUP_CALLBACK_TIMEOUT_SECS` 约束；超时告警、移除父子关系并继续 |
| 可观测 | `ownership.counts(parent)` 增加 `nested` 计数；`ownership.orphans()` 对嵌套关系做传递闭包，父已消失的残留关系仍会暴露 |

**为什么不触发子的 `on_unload`**：模组完整卸载需要走管理器级流程（慢代理、
sdk 属性、事件广播），而 `ownership` 门面只负责资源回收，跨层调用会引入
卸载锁重入风险。需要子的 `on_unload` 时，由父在自己的 `on_unload` 里显式调用：

```python
await self.sdk.module.unload(child, reason="cascade")
```

同步入口（如 `sdk.module.disable`）会先标记异步级联，后台任务回收子资源；
`reclaim_sync` 只在没有异步级联进行时自行级联子的注册类资源。

## 热重载失败回滚

热重载为"**卸载前快照 → 失败自动恢复 → 重放 on_load**"：新版本语法错误、
依赖缺失、加载失败时，旧实例与注册状态（注册表条目、sdk 属性、sys.modules
条目）自动还原，随后在归属上下文内**重放旧实例的 `on_load`**（`reason`
为 `"rollback"`），让卸载阶段断开的外部资源重新建立；结束后发射
`module.rollback` 事件（载荷 `{module_name, success}`）。

适配器热重载失败同样恢复旧注册态；旧实例原处于运行态且旧启动任务已结束时，
回滚后会重放 `start()`，并发射 `adapter.rollback` 事件（载荷
`{adapter_name, replayed, success}`）。断连 / bot offline 等 unload 副作用
仍不可撤销。重放与 `adapter.rollback` 事件需要 ErisPulse **2.12+**。

边界说明：

- 重放失败或超时**只告警**，不回滚回滚——旧实例停留在"已收尾"状态
  （与 2.11.2 及更早行为一致），日志会明确提示
- 第三方在运行期手动缓存的对旧实例的引用不在恢复范围
- 目标包已被卸载（entry-point 消失）视作卸载成功，不做回滚
- `on_unload` 载荷携带 `reason`（`unload` / `reload` / `disable` /
  `cascade` / `dormant` / `load-failed`），模组可在 `reload` 时推迟关闭
  需要跨重载存活的资源

热重载的完整能力边界、跨迴圈语义与模组侧守则见下节。

## 熱重載邊界

熱重載可以替換程式碼、重建註冊、回滾失敗的重載——但它**不是進程重啟**。  
回收的是**所有權系統登記在案的執行時資源**；不屬於任何 owner 的資源、用戶  
配置語義的資料、第三方庫內部快取的引用，都不會隨重載消失。

### 能力邊界

| 對象 | 重載後行為 | 說明 |
|------|-----------|------|
| 模組程式碼 / 類定義 | 支援，重新導入 | 舊 `sys.modules` 項目被清除 |
| `on_unload` / `on_load` | 支援，依序觸發 | 失敗回滾時重放 `on_load`（見上節） |
| 命令 / 處理器 / 路由 / 生命週期鉤子 | 支援，自動註銷再註冊 | 經所有權回收鏈清理 |
| `spawn_background` / `spawn_later` / `spawn_thread` | 支援，依 owner 取消 | 線程只登記觀測、無法強制終止 |
| 主迴圈上任何 `asyncio.create_task` | 支援，自動歸屬取消 | 任務工廠攔截（含第三方庫內部建立） |
| 儲存橋接迴圈上衍生的任務 | 支援，自動歸屬取消 | 橋接迴圈同樣裝了任務工廠 |
| `ownership.track()` 登記的資源 | 支援，調用 `release()` | 任務工廠無法觸及的 Loop-bound 資源 |
| `on_cleanup` 鉤子 | 支援，觸發 | 工具模組藉此拋棄托管的句柄 |
| 持久化覆寫（`persist=True`）/ 配置文件 | 不處理，保留 | 用戶資產 |
| 第三方庫內部快取的物件引用 | 不處理 | 框架看不到，需模組自行解引用 |
| 模組自己 `new` 的事件迴圈 / 裸線程 | 不回收 | 見下方守則 |

### 三層資源治理

1. **無感攔截層**——事件迴圈級任務工廠。owner 上下文內任何任務建立自動歸屬，  
   覆蓋主迴圈與儲存橋接迴圈。
2. **歸屬化調度層**——`spawn_background` / `spawn_later` / `spawn_thread`。
3. **合作式登記層**——`ownership.track()` / `on_cleanup()`，用於結構性  
   無法觸及的資源（Loop-bound 連接池、第三方 client）。

### 事件迴圈邊界

| 迴圈 | 誰建立 | 安裝任務工廠 | 用途 |
|------|--------|-----------|------|
| 主迴圈 | `sdk.run()` / `sdk.init()` | 已安裝 | 全部業務程式碼 |
| 儲存橋接迴圈 | `AsyncBridge`（首次同步儲存呼叫） | 已安裝 | 同步儲存 API 的後台執行 |
| 臨時迴圈 | `spawn_background` 兜底 | 未安裝，用完即關 | 主迴圈未就緒時的最後手段 |

**臨時迴圈是最後手段**：它會同步阻塞呼叫執行緒，且迴圈關閉後協程內部再衍生的  
子任務會丟失（日誌有 `temp_loop_fallback` 警告）。看到該警告說明模組在錯誤  
的時機調度了後台任務。

**跨迴圈取消是盡力而為**：`cancel_owner_tasks` 發現任務在其它仍在運行的迴圈  
上時，用 `call_soon_threadsafe` 投遞取消並打 `cross_loop_task_residual`  
警告，但**不等待**其結束（跨迴圈等待不安全）。看到該警告應檢查是否自建了  
事件迴圈。

**取消等待有上限**：`cancel_owner_tasks` 對同迴圈任務發出取消後，最多等待  
超時時間即返回。任務吞掉 `CancelledError` 時不會被無限等待，該任務會殘留到  
自行結束或進程退出——處理器與後台任務不應吞掉取消。

### 模組側守則

```python
# 推薦
spawn_background(self._poll())            # 歸屬化後台任務
spawn_later(30, lambda: self._cleanup())  # 歸屬化延遲任務
spawn_thread("poller", self._loop_body)   # 歸屬化線程（入口自動帶 owner）
ownership.track(pool)                     # 明確登記 Loop-bound 資源
await sdk.storage.aget(key)               # 異步上下文直接用異步 API

# 避免
asyncio.create_task(self._poll())         # 裸呼叫：無引用易被 GC
asyncio.new_event_loop()                  # 自建迴圈：所有權體系完全觸及不到
threading.Thread(target=self._loop_body)  # 裸線程：入口無 owner 上下文
self._storage.get(key)                    # 異步上下文裡同步調儲存：阻塞主迴圈
```

### 排查清單

1. 日誌有 `cross_loop_task_residual`？→ 有資源落在自建迴圈上
2. 日誌有 `temp_loop_fallback`？→ 後台任務在主迴圈就緒前被調度
3. 報 `attached to a different loop`？→ 檢查是否自建迴圈或跨迴圈複用連接物件
4. `ownership.orphans()` 有輸出？→ 有 owner 名下資源在卸載後仍存活

## 设计边界：哪些资源不随卸载清理

归属权只回收**模组代码注册的运行时资源**。以下资源属**用户配置语义**
（控制权在用户，可能刻意配置），模组卸载后随配置持久保留：

| 资源 | 语义 | 说明 |
|------|------|------|
| `overrides.*.set(persist=True)` | 持久化覆写 | 写入配置文件，跨重启生效；模组卸载不删（用户显式配置） |
| `scope.set_action()` 等作用域规则 | 权限控制面 | 由用户/Dashboard 管理，卸载模组不回收规则 |
| `overrides.acl.set(persist=True)` | 命令 ACL | 同上 |
| Conversation `save()` 持久化 | 多轮对话存档 | 数据资产不清理 |

运行时临时写入（`persist=False`）则随 owner 回收——**持久化与否即
"用户资产"与"模组运行时状态"的分界线**。

## 内部实现：归属如何工作

**一句话**：归因链（contextvar 传播）决定"记在谁头上"，取消链（任务登记表）决定"卸载时能否被取消"——两条链路独立运作，资源被正确清理需二者兼备。

归属系统由**两条独立链路**构成，理解它们的分工是排查归属问题的前提：

### 归因链（contextvar 传播）

`runtime/context.py` 的 `current_owner` 等 ContextVar 负责**归因**——
"此刻这段代码注册的资源/发起的调用记在谁头上"。传播规则遵循 Python
contextvars 语义：

| 执行路径 | context 是否传播 | 归因结果 |
|---------|----------------|---------|
| 同步调用链 / `await` 链 | ✅ 传播 | 正确归因 |
| `owner_scope` 内 `asyncio.create_task` | ✅ 传播（task 拷贝创建时刻的 context） | 任务**内部**的框架调用正确归因 |
| `run_in_executor` / 裸线程 | ❌ 不传播 | 归因丢失 |
| 自建事件迴圈 | ❌ 不传播 | 归因丢失 |

> 归因 ≠ 登记：context 传播只影响"记在谁头上"，资源能否被清理
> 取决于是否进入了下述取消链。

### 取消链（任务登记表）

`runtime/tasks.py` 的 `_owner_tasks` 登记表负责**生命週期**——
"owner 名下有哪些未完成任务，卸载时统一取消"。任务进入登记表的途径：

1. **显式调度**：`spawn_background()` / `self.spawn()` → 创建时捕获
   `current_owner`（或显式 `owner=` 参数）→ 登记入表；
2. **Task Factory 自动登记**（2.8.3）：`install_owner_task_factory()`
   在框架启动时安装到主事件迴圈——**任何**任务创建（含第三方库内部的
   `create_task`）经过工厂时读取 `current_owner`，非 None 即登记。

登记表自清理：每个任务带 `done_callback`，完成即从表中移除，无泄漏。

### 取消时序（模组卸载）

```
module.unload()
  → on_unload(event)                    # 模组自行清理（兜底超时保护）
  → 框架注销该 owner 的命令/事件/钩子/路由
  → cancel_owner_tasks(owner)           # 任务登记表兜底取消
      → 逐个 task.cancel()              # 排除当前执行取消逻辑的任务自身
      → await gather(pending, timeout)  # 等待回收（超时不再阻塞）
```

### 排查思路

- **资源没被清理** → 查登记表：`get_owner_tasks("MyModule")` 是否含该任务；
  不含即注册路径未经过归属链（import 期 / 线程 / 独立迴圈），对照上表定位。
- **归因错误** → 查 `get_current_owner()` 在出错时刻的值；异步延迟执行
  （回调/任务）的归因取自创建时刻 context，而非执行时刻。

## 模組作者指南

### 推薦寫法

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command
from ErisPulse.runtime import owner_scope, spawn_background

class MyModule(BaseModule):
    async def on_load(self, event):
        # 框架資源：自動歸屬，無需手動清理
        self.task = self.spawn(self.polling())      # 後台任務
        sdk.router.register_home_entry("我的模組", "/my")  # 首頁入口

        # 模組自有資源：包進 owner_scope 即納入歸屬體系
        with owner_scope("MyModule"):
            self.client.on_event(self._handle)      # 假想的自定義註冊

    async def on_unload(self, event):
        # 框架資源已被自動回收，只需清理 owner_scope 覆蓋不到的自有資源
        await self.client.close()
```

### 注意事項

- **import 期註冊無歸屬**：模組頂層（import 時）註冊的鉤子/處理器發生在
  `owner_scope` 之前，會被視為框架級資源（owner=None）而**不被清理**。
  一律放到 `on_load()` 內註冊。入口腳本 `__main__` 的頂層註冊是例外：隱式
  歸屬入口 owner（見上文[入口腳本的隱式歸屬](#入口腳本的隱式歸屬)）。
- **自定義 domain 的 i18n 註冊**：`i18n.register(domain=...)` 的 domain
  不等於模組名時不會被自動回收，請保持 domain=模組名。
- **後台任務推薦 `self.spawn()`**：2.8.3 起裸 `asyncio.create_task` 也會**自動隱式歸屬**
  （Task Factory 自動登記，卸載時兜底取消）；但 `self.spawn()` 仍是推薦寫法——
  支援非主迴圈線程調度回主迴圈、顯式 `owner=` 指定與 fire-and-forget 防 GC。
  **2.8.3 之前**的版本裸任務不歸屬，必須用 `self.spawn()`。
- 清理鏈"失敗僅告警"：單步清理異常不會阻斷其餘資源回收，日誌 DEBUG/WARNING
  級別可見，排障時可開啟 TRACE。

### 註冊時機 → 歸屬結果對照表

| 註冊場景 | 歸屬結果 | 說明 |
|---------|---------|------|
| `on_load()` 內經框架 API（命令/事件/lifecycle/路由裝飾器）註冊 | 歸屬模組 | 卸載時自動註銷 |
| 模組頂層（import 期）註冊 | **無歸屬**（owner=None） | 不被清理，請勿使用 |
| 入口腳本（`__main__`）頂層直接註冊 | 歸屬入口 owner `__main__` | `sdk.uninit()` 回收；見[入口腳本的隱式歸屬](#入口腳本的隱式歸屬) |
| `self.spawn()` 創建的後台任務 | 歸屬模組 | 卸載時自動取消 |
| `owner_scope("Name")` 內經第三方 API 註冊 | 歸屬模組 | 依賴第三方回調在 scope 內同步執行 |
| 裸 `asyncio.create_task`（含 `loop.create_task` / `ensure_future`） | **自動歸屬**（Task Factory，2.8.3+） | 創建瞬間讀取 `current_owner`，owner 上下文內自動登記、卸載兜底取消；見下文[內部實現](#內部實現歸屬如何工作) |
| 第三方庫異步回調（aiohttp / APScheduler 等）內部創建的任務 | **自動歸屬**（Task Factory，2.8.3+） | 回調執行時若 `current_owner` 已注入（如框架處理器執行期間），任務自動登記 |
| `run_in_executor`（執行緒池） | **無歸屬**（非 asyncio.Task） | 執行緒不受任務工廠管轄，須自行管理生命週期 |
| 獨立事件迴圈（自建 loop）中的註冊 | **無歸屬** | Task Factory 僅安裝於主迴圈；contextvars 也不跨事件迴圈傳播 |

> 原則：**歸屬跟隨註冊瞬間的 `current_owner` 上下文**；任何異步延遲、
> 執行緒池、獨立迴圈都會脫離該上下文——需要歸屬時請顯式進入 `owner_scope`。

## 工具模组指南：托管其它模组的句柄

**场景**：定时任务、注册表、连接池这类"工具模组"会替其它模组保管东西——
对方在 `on_load` 里调用 `sdk.Cron.on_trigger(handler)`，你的容器里就存下了
一个指向对方实例的回调。框架会自动清理对方注册的一切框架资源，但清理不了
你**私有容器里的引用**：对方卸载后你的容器还拉着它的实例，它就无法被
GC 回收（内存泄漏，`purge` 泄漏诊断报"不可回收"）。

**解法**：在登记对方东西的同一个函数里调用 `on_cleanup()`，
框架会在对方卸载 / 禁用时自动回调你的清理函数：

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class CronModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {模组名: 该模组托管的回调列表}

    def on_trigger(self, handler):
        # 自动识别调用方模组名（on_load 直接调用 / module.call 均正确），
        # 返回值是解析出的 owner，可直接用作记名键
        owner = on_cleanup(self._drop)
        self._entries.setdefault(owner, []).append(handler)

    def _drop(self, owner: str):
        """对方模组被卸载/禁用时由框架自动调用：抛弃它的句柄即可"""
        self._entries.pop(owner, None)

    async def on_unload(self, event):
        off_cleanup(self._drop)  # ③ 自己卸载前注销鈎子，避免鈎子表持有 self
```

框架保证的行为：

| 关注点 | 行为 |
|--------|------|
| 触发时机 | 对方模组 unload / disable，或适配器关闭——均在框架清理链内触发，早于 purge 泄漏诊断 |
| 调用方识别 | 直接调用取 `current_owner`；经 `module.call()` 被调用取调用方（`current_caller`）；也可 `on_cleanup(cb, owner="模组名")` 显式指定。**强制校验**：owner 无法解析（三种来源均缺失）时抛 `ValueError`——私有工具模组应在自身加载上下文内登记鈎子 |
| 回调签名 | `cb(owner: str)`，同步 / 异步均可；异步带超时保护（`CLEANUP_CALLBACK_TIMEOUT_SECS`，默认 10 秒） |
| 容错 | 单个回调异常 / 超时只记日誌，不影响其余鈎子与清理链 |
| 重复登记 | 同一 `(owner, callback)` 幂等去重 |

**什么时候不需要**：如果对方注册的是框架资源（命令、事件处理器、路由、
后台任务……），框架已全自动清理（见上文[归属资源全景](#归属资源全景)）。
只有你私有容器里持有的对方句柄才需要 `on_cleanup`。
模组开发视角的速查版见
[最佳实践 · 工具模组](../developer-guide/modules/best-practices.md#工具模组托管别人东西时要接住卸载通知)。

## 相关文件

按下一步意圖選擇：

- **想控制"資源是否生效"（權限面）** → [作用域（scope）](scope.md)——归属权管"资源归谁、卸载谁回收"，作用域管"资源何时生效"
- **后台任务 / 定时器的兜底取消** → [生命週期管理 · 后台任务归属与自动取消](lifecycle.md#后台任务归属与自动取消)
- **以独立 owner 隔离做灰度发布** → [影子模组与灰度转正](shadow.md)
- **模组开发视角的速查与推荐写法** → [模组最佳实践](../developer-guide/modules/best-practices.md)



### 影子模块与灰度转正

# 影子模組與灰度轉正

> [!TIP]
> **什麼時候需要閱讀這篇**：需要灰度發佈——新版本並行試運行、行為對比與轉正回滾時。不需要則跳過，不影響其它功能的使用。

> **讀完你會知道**：影子模組的五道隔離閘、行為 diff 的對齊方式、
> `promote` 轉正與失敗回滾流程，以及框架攔不住的誠實邊界。
>
> **本篇不涉及**：普通模組的熱重載與歸屬清理通用機制
> （見[歸屬權（owner）系統](ownership.md)）。

影子 = 同一模組的**新版本**，以獨立 owner（如 `roll_shadow`）與線上舊版
並存試運行：它收到真實事件的**副本**、其出站被**拦截記帳**而非真正發出——
在 `shadow_diff` 裡對比兩個版本的行為，確認無害後 `promote` 一鍵轉正，
`dismiss` 隨時放棄。**模組程式碼零變動，全程運行時 API 驅動**：與
`load / unload / reload` 同類的維運動作，Dashboard / 自訂管理模組直接
呼叫，沒有任何設定項要寫。

{!--< tips >!--}
1. 啟動：``await sdk.module.shadow_start("roll", source="路徑/到/v2")``
   ——新版本程式碼以獨立 owner（預設取路徑名）與舊版並存
2. 影子不參與真實分發與依賴圖：同名命令進影子目錄、路由只登記不掛載、
   生命週期廣播靜默、平台事件方法注入不生效、`module.call` 與依賴解析仍指向 v1
3. 轉正永遠由人確認：``await sdk.module.promote_shadow("roll")``，失敗
   自動回滾舊實例繼續服務；``dismiss_shadow`` 隨時放棄
{!--< /tips >!--}

影子 owner 預設取源路徑名；路徑名為空、非法或**與被灰度的模組名相同**時
（上傳同名 whl 時源目錄即套件名），owner 回退為 ``<模組名>_shadow``。

## 快速上手

```python
# v2 代碼：普通模組寫法，零影子感知（任意目錄，如 downloads/roll_v2/）
```

```python
# 線上機器人裡（Dashboard / 管理模組呼叫），一行啟動灰度：
await sdk.module.shadow_start("roll", source="downloads/roll_v2")
# → 影子以獨立 owner "roll_v2" 與 v1 並存，出站被攔截記帳

# 試運行期間對比行為：
report = sdk.module.shadow_diff("roll")
# {"shadow_owner": "roll_v2", "count": 3, "aligned": [...]}
```

- **v1 實際發送**：來自收件箱（transcript）的 bot 時間線
- **v2 意向發送**：影子帳本（出站閘記錄的"想發什麼"）
- 兩者按 `trace_id` 對齊——同一條訊息，兩個版本各自為什麼觸發/沒觸發、
  想發什麼/實際發了什麼，一目了然

確認無誤後轉正：

```python
await sdk.module.promote_shadow("roll")   # 轉正，失敗自動回滾 v1
await sdk.module.dismiss_shadow("roll")   # 或：放棄影子
```

## 五道隔離閘

| 閘 | 機制 |
|----|------|
| 事件副本 | 影子處理器收到事件的**獨立副本**（帶 `shadow` 標記）——影子的改寫 / 認領 / 停止傳播只作用於副本，不影響原事件鏈 |
| 出站閘門 | 影子的 `Send` DSL 與 `Api` 調用全部拦截記賬（成功形狀假回應），不真正發出——影子不會重複回覆 |
| 存儲覆蓋層 | 影子的 KV 寫進入記憶體覆蓋層並丟棄落庫；讀先查覆蓋層、未命中透傳真庫（灰度對著真實數據跑）；刪除記墓碑 |
| 路由屏蔽 | 影子的 HTTP/WS/SSE 路由只登記不掛載；同名命令進影子命令目錄、平台事件方法注入不生效 |
| 生命週期靜默 | 影子不廣播自身的生命週期事件、不參與生態依賴圖（`module.call` 與依賴解析仍指向 v1，避免半成品被依賴） |

配置繼承：影子預設**繼承原模組的配置節**（否則灰度失真），轉正後配置原地生效。

## 誠實邊界（攔不住的）

- 走框架的發送 / API / KV 存儲 / 統一 HTTP 客戶端**全部攔得住**；
  模塊繞過框架裸起 `aiohttp`、開線程寫外部系統——框架攔不住
- **ORM 讀寫不在覆蓋層語義內**（按行 overlay 無法在 SQL 層乾淨實現）——
  影子期間建議避免依賴 ORM 寫隔離
- **影子源為本地路徑**：新版代碼以路徑導入、獨立 owner 裝載。源與已安裝的
  同名包並存——影子以帶前綴的別名鍵導入，包內子模組解析到影子目錄，
  已安裝包不受影響（上傳同名 whl 的灰度即此路徑）
- 影子源包內若以**絕對導入自身包名**（`from mypkg import x`、`import mypkg.y`），
  解析到的仍是已安裝的舊版子模組——只有相對導入（`from . import x`）解析到
  影子目錄。包內互引用相對導入的模組灰度才是完整的新版行為
- 泄漏審計器（`sdk.module.audit`）可見影子資源歸屬；繞過框架的副作用
  至少不會無聲

## 轉正與回滾

`promote` 流程：快照當前版本（含級聯依賴者）→ 完全卸載 → 影子實例退場 →
影子以真名註冊加載 → 任一步失敗自動回滾、舊實例繼續服務（盡力而為語義：
`on_unload` 已執行的副作用不可撤銷，回滾後舊實例處於已收尾態）。轉正成功的
影子資源被回收、綁定解除；原模組配置節原地生效。`dismiss` 同樣走標準卸載
（執行影子的 `on_unload`），不留殘留實例。

**持久化提醒**：promote 是執行時切換——重啟後仍以 v2 運行，需要將新版本
**持久化安裝**（`pip install -U` 新版本 / 替換插件檔案）。執行時切換不會
替你完成套件管理。Dashboard 的「轉正並持久化」會在轉正成功後後台 pip 安裝
上傳時落盤的 whl 原件，把這一步自動化；普通 `promote` 不落盤。

## 三條硬邊界

| 邊界 | 說明 |
|------|------|
| pip 排他 | 影子期**只解包不安裝**：whl 原件落盤到 `shadows/<module>/`，僅供轉正後持久化；影子運行期間不會 pip 安裝，避免覆蓋已安裝包導致線上行為漂移 |
| promote 不落盤 | `promote_shadow` 只做運行時切換，不寫包管理器；重啟後回退 v1（配置中仍指向舊版本）。需要重啟保持 v2 時用「轉正並持久化」或手動 `pip install` |
| 第三方依賴 = 進程已安裝版本 | 影子 import 的第三方庫用的是**當前進程已安裝的版本**；whl 聲明的新依賴不會自動安裝，缺依賴時影子載入失敗（錯誤原樣拋出） |

> whl 摄取、`list_shadows` 與「轉正並持久化」（`shadow_ingest_whl` /
> `shadow_promote_persist` / `shadow_persist_status`）需要 ErisPulse **2.12+**；
> 舊版 SDK 自動降級為基礎影子（僅解包啟動，無持久化），Dashboard 能力探測自動切換。

運維查詢面：`sdk.module.list_shadows()` 返回當前全部綁定
`{原模組名: 影子 owner 名}`，供 Dashboard / 腳本聚合展示。

whl 摄取與「轉正並持久化」的實現歸屬 SDK：解包 / 落盤 / pip
編排跟隨 SDK 版本演進，Dashboard 只是呼叫入口。

## 相關文件

- [所有權（owner）系統](ownership.md)——影子以獨立 owner 隔離的機制基礎
- [互動會話](interaction.md)——`trace_id` 與收件箱（diff 對齊的資料來源）
- [作用域（scope）](scope.md)——事件准入與出站控制面



### 启动流程与手动控制

# 啟動流程與手動控制

> [!TIP]
> **何時需要閱讀本文**：需要手動驅動啟動鏈路、自訂啟動順序或排查啟動失敗時。不需要則跳過，不影響其他功能的使用。

ErisPulse 的 `await sdk.run()` / `await sdk.init()` 將一整條啟動鏈路封裝成「一行程式碼」。但當你需要完全自訂啟動流程（例如部分載入、動態註冊、熱插拔、注入自訂載入策略）時，就需要了解這條鏈路內部到底發生了什麼、以及如何手動驅動每一步。

本文將啟動鏈路拆解成獨立的環節，說明各自的職責、呼叫順序，並給出手動完整啟動的示例。

> 本文假設你已經跑過 [第一個機器人](../getting-started/first-bot.md)，了解 `sdk.run(keep_running=True/False)` 兩種模式。本文聚焦於 `init()` **內部**的鏈路拆解，以及 `init()`/`init_task()`/`init_sync()` 等更底層的入口。

## SDK 頂層入口一覽

除了 `run()` 的兩種 `keep_running` 模式，SDK 還提供幾個更底層的初始化入口，區別在於**異步性、傳回值、以及是否包裝例外**：

| 入口 | 異步性 | 傳回值 | 例外處理 | 適用場景 |
|------|--------|--------|----------|----------|
| `await sdk.run(True)` | async，阻塞維持 | `None`（關閉時自動 `uninit`） | 模組/適配器錯誤被攔截，不拖垮進程 | 純 bot 應用 |
| `await sdk.run(False)` | async，不阻塞 | `None`（不自動卸載） | 同上 | 初始化後執行自訂邏輯 |
| `await sdk.init()` | async，需 await | `bool` | 內部捕獲元件例外，失敗傳回 `False` | 手動控制生命週期（配 `uninit()`） |
| `sdk.init_task()` | async，傳回 Task 不阻塞 | `asyncio.Task` | 同 `init()` | 並發執行別的初始化、或事件迴圈尚未運行 |
| `sdk.init_sync()` | **同步**，阻塞目前執行緒 | `bool` | 同 `init()` | 命令列腳本、無事件迴圈的同步入口 |

> **常見誤區**：`await sdk.init()` **不等於** `await sdk.run(keep_running=False)`。兩點不同：① `init()` 傳回 `bool`（失敗時傳回 `False`），`run()` 傳回 `None`；② `init()` 只做初始化、**不自動卸載**，`run()` 在事件迴圈結束時自動 `uninit()`。因此需要手動配對卸載或自訂生命週期時，用 `init()` + `uninit()`。

## 啟動鏈路總覽

`sdk.init()`（確切說是其內部的 `Initializer.init()`）按以下順序拉起整個框架：

```mermaid
flowchart TD
    A[0. 準備環境<br/>配置載入 / 例外處理] --> B
    B[1. 並行發現與載入<br/>AdapterLoader.load / ModuleLoader.load<br/>內部呼叫 Finder.find_all] --> C
    C[2. 註冊適配器<br/>AdapterLoader.register_to_manager] --> D
    D[3. 啟動適配器<br/>adapter.startup] --> E
    E[4. 註冊模組<br/>ModuleLoader.register_to_manager] --> F
    F[5. 初始化模組<br/>ModuleLoader.initialize_modules<br/>實例化並掛載到 sdk] --> G
    G[6. 啟動路由伺服器<br/>router.start]
```

對應的核心元件：

| 層 | 元件 | 職責 |
|----|------|------|
| 發現 | `AdapterFinder` / `ModuleFinder` | 從已安裝套件的 entry-points 中**發現**適配器/模組 |
| 載入 | `AdapterLoader` / `ModuleLoader` | 發現 + 導入 + 讀取元資料 + 判斷啟用/禁用，傳回物件清單 |
| 註冊 | `*Loader.register_to_manager` | 把物件登記到對應管理器 |
| 管理 | `sdk.adapter` / `sdk.module` | 維護適配器/模組實例，提供啟停介面 |
| 初始化 | `ModuleLoader.initialize_modules` | 建立模組實例並掛載到 `sdk`（處理依賴拓撲排序） |
| 路由 | `sdk.router` | HTTP / WebSocket 伺服器 |

> **重要**：`Finder` 和 `Loader` 是兩層。`Loader` 內部**已經持有**一個 `Finder`（`AdapterLoader` 自帶 `AdapterFinder`，`ModuleLoader` 自帶 `ModuleFinder`）。絕大多數場景你只需要用 `Loader`，只有需要「只列出不導入」時才會單獨用 `Finder`。

## 各環節詳解

### 1. 發現層：Finder

Finder 僅負責「找到有哪些套件提供了適配器/模組」，不進行導入或實例化。

```python
from ErisPulse.finders import AdapterFinder, ModuleFinder

adapter_finder = AdapterFinder()
module_finder = ModuleFinder()

# 查找所有已安裝的適配器/模組 entry-points
adapter_entries = adapter_finder.find_all()    # list[EntryPoint]
module_entries = module_finder.find_all()      # list[EntryPoint]

# 按名稱查找單個
entry = module_finder.find_by_name("MyModule")  # EntryPoint | None
```

每個 `EntryPoint` 可以 `.load()` 得到對應的類，但通常不需要手動調用——Loader 會自動處理。

#### 可插拔擴展點：entry-points

Finder 的發現協議就是 Python 的 entry-points：任何已安裝的套件在 `pyproject.toml` 中聲明對應分組，安裝即被發現、卸載即消失，框架無需任何更改。框架開放的分組如下：

| 分組 | 發現方 | 登記內容 |
|------|--------|----------|
| `erispulse.adapter` | `AdapterFinder`（載入期讀取） | 適配器類 |
| `erispulse.module` | `ModuleFinder`（載入期讀取） | 模組類 |
| `erispulse.driver.storage` | `create_storage()`（建立儲存實例前掃描；舊分組 `erispulse.storage.backends` 兼容掃描） | 儲存後端類 |

以自訂儲存後端為例，套件只需聲明分組與導入路徑：

```toml
[project.entry-points."erispulse.driver.storage"]
mydb = "my_erispulse_backend:MyStorage"
```

```toml
# 使用者端：改一行設定即可啟用
[ErisPulse.storage]
backend = "mydb"
```

適配器 / 模組同樣只需聲明分組，語法詳見 [發布指南](../developer-guide/publishing.md)。不使用 entry-points 的場景（執行時動態註冊）可在導入後直接調用註冊函數：

```python
from ErisPulse.Core.storage import register_storage_backend

from my_erispulse_backend import MyStorage

register_storage_backend("mydb", MyStorage)
```

儲存後端的完整契約（基類、方言、能力聲明、設定聲明）請參閱 [儲存後端](storage-backends.md)。

### 2. 加載層：Loader

Loader 在 Finder 之上做了「導入 + 讀取元數據 + 判斷啟用/禁用」的工作。

```python
from ErisPulse.loaders import AdapterLoader, ModuleLoader
from ErisPulse import sdk

adapter_loader = AdapterLoader()
module_loader = ModuleLoader()

# load() 內部：調用 finder.find_all() → 逐個處理 entry-point → 返回三元組
adapter_objs, enabled_adapters, disabled_adapters = await adapter_loader.load(sdk.adapter)
module_objs, enabled_modules, disabled_modules = await module_loader.load(sdk.module)
```

`load()` 返回的三元組：

| 返回值 | 含義 |
|--------|------|
| `objs` (`dict`) | 名稱 → 對象（適配器類 / 模組包裝物件） |
| `enabled` (`list[str]`) | 被啟用的名稱（設定中未禁用） |
| `disabled` (`list[str]`) | 被禁用的名稱 |

#### 加載失敗時的診斷資訊

當某個模組/適配器在加載或初始化階段拋出異常時，框架會跳過該元件並繼續加載其他元件，同時輸出**使用者程式碼框架摘要**，讓你能在預設 INFO 級別下即可定位出錯位置，無需手動重開 DEBUG：

```
[ERROR] [ModuleLoader] 從 entry-point 加載模組 MyModule 失敗，已跳過: 'NoneType' object has no attribute 'platform'
  → MyModule/Core.py:42 in on_load
      adapter = sdk.platform
  → AttributeError: 'NoneType' object has no attribute 'platform'
  → 提示: 將日誌等級提高到 DEBUG 可查看完整堆疊；檢查模組 MyModule 的實作程式碼
```

診斷資訊透過 `ErisPulse.runtime.diagnostics` 模組產生，會自動過濾掉框架內部框架，只保留你的程式碼框架。如需在自訂加載邏輯中重用：

```python
from ErisPulse.runtime import log_diagnostic

try:
    risky_init()
except Exception as e:
    log_diagnostic(e)  # 自動提取使用者程式碼框架並寫入 ERROR 日誌
```

該模組還提供 `extract_user_frame()`（返回結構化框架資訊）和 `format_diagnostic_block()`（返回多行文字）兩個底層函數。

### 3. 註冊層：register_to_manager

將 Loader 產出的物件登記到管理器，讓 `sdk.adapter` / `sdk.module` 能識別它們。

```python
# 註冊適配器（返回 bool，表示是否全部成功）
await adapter_loader.register_to_manager(enabled_adapters, adapter_objs, sdk.adapter)

# 註冊模組
await module_loader.register_to_manager(enabled_modules, module_objs, sdk.module)
```

註冊後，適配器已登記到適配器管理器、模組已登記到模組管理器，但**都還未啟動/實例化**。

### 4. 啟動適配器

```python
# 啟動所有已登記的適配器
await sdk.adapter.startup()
# 或指定平台
await sdk.adapter.startup("yunhu")
await sdk.adapter.startup(["yunhu", "telegram"])
```

> 註冊 ≠ 啟動。`register_to_manager` 只是登記；`startup` 才會呼叫適配器的 `start()`，建立與平台的連接。

### 5. 初始化模組

模組比適配器多一步——需要**實例化**並掛載到 `sdk` 上（這樣你才能 `sdk.MyModule.xxx` 調用）。這一步還處理模組間的依賴聲明與拓撲排序。

```python
success = await module_loader.initialize_modules(
    enabled_modules, module_objs, sdk.module, sdk
)
```

實例化成功後，模組會出現在 `sdk.<ModuleName>` 上。

### 6. 啟動路由伺服器

```python
await sdk.router.start(
    host="0.0.0.0",
    port=8000,
    ssl_certfile=None,
    ssl_keyfile=None,
)
```

路由伺服器負責接收適配器的 Webhook / WebSocket 回調。若不啟動它，server 模式的適配器無法接收訊息。

## 完整手動啟動範例

下面這段程式碼**等價於** `await sdk.init()` 的核心流程，但每一步都暴露在你手裡，可以在任意環節插入自訂邏輯：

```python
import asyncio
from ErisPulse import sdk
from ErisPulse.loaders import AdapterLoader, ModuleLoader

async def manual_startup():
    # 0. 準備環境（載入配置、註冊全域例外處理）
    #    _prepare_environment 是 init() 內部的前置步驟；手動流程也需先呼叫，
    #    否則 Loader 讀不到配置，會把所有適配器/模組誤判為禁用。
    if not await sdk._prepare_environment():
        print("環境準備失敗")
        return False

    # 1. 建立載入器（內部各自持有 Finder）
    adapter_loader = AdapterLoader()
    module_loader = ModuleLoader()

    # 2. 並行發現與載入（與 init() 內部一致用 gather）
    (adapter_objs, enabled_adapters, disabled_adapters), \
    (module_objs, enabled_modules, disabled_modules) = await asyncio.gather(
        adapter_loader.load(sdk.adapter),
        module_loader.load(sdk.module),
    )

    # 3. 註冊適配器
    await adapter_loader.register_to_manager(
        enabled_adapters, adapter_objs, sdk.adapter
    )

    # 4. 啟動適配器
    if enabled_adapters:
        await sdk.adapter.startup()

    # 5. 註冊模組
    await module_loader.register_to_manager(
        enabled_modules, module_objs, sdk.module
    )

    # 6. 初始化模組（實例化 + 掛載到 sdk）
    if enabled_modules:
        await module_loader.initialize_modules(
            enabled_modules, module_objs, sdk.module, sdk
        )

    # 7. 啟動路由伺服器
    await sdk.router.start(host="0.0.0.0", port=8000)

    print("手動啟動完成")
    return True

async def main():
    ok = await manual_startup()
    if ok:
        # 阻塞維持運行（手動流程不會自動阻塞）
        await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
```

### 何時該手動啟動？

絕大多數情況下**不需要**手動啟動，`await sdk.run()` 已經把上面這些都做好了。手動啟動僅在這些場景才有價值：

- **部分載入**：只載入指定的適配器/模組，跳過其他
- **動態註冊**：執行期根據條件註冊新的適配器/模組
- **自訂順序**：需要打亂預設的載入順序（如先啟動某模組再啟動適配器）
- **注入策略**：對 Loader 注入自訂的嚴格模式管理器、載入策略等
- **除錯/診斷**：在某個環節失敗時，手動驅動以定位問題

## 執行期細粒度控制

### 本地插件熱重載

`sdk.enable_plugin_hot_reload()` 監控本地插件目錄（`plugins/`）的原始碼變更並自動重載：
`epsdk run` 已自動開啟，無需手動呼叫；**裸 `sdk.run()` 啟動**時如需插件熱重載，
在 `run()` 之前呼叫一次（只覆蓋本地插件目錄，不影響 pip 安裝的模組/適配器）：

```python
sdk.enable_plugin_hot_reload()
sdk.run()
```

即使用了 `sdk.run()` 完成啟動，你仍然可以在執行期單獨控制各子系統，而不必重啟整個 SDK：

### 適配器熱啟停

```python
# 熱重啟某個適配器（修復連接，不受其他平台影響）
await sdk.adapter.shutdown("yunhu")
await sdk.adapter.startup("yunhu")

# 執行中拉起一個新平台
await sdk.adapter.startup("telegram")

# 臨時下線某平台
await sdk.adapter.shutdown("telegram")
```

> `adapter.startup()` 要求適配器**已被註冊**到管理器。註冊發生在 `init()`/`run()` 內部，所以這是啟動**之後**的細粒度控制。

### 路由伺服器

```python
# 臨時下線 webhook 伺服器
await sdk.router.stop()

# 重新啟動（例如換了端口）
await sdk.router.start(host="0.0.0.0", port=9000)
```

### 模組按需載入

```python
# 手動載入一個（可能是懶載入的）模組
await sdk.load_module("MyModule")
```

## 優雅關閉

從 2.7.0 起，`sdk.shutdown()` 提供**程序化優雅關閉**：設定關閉事件，讓正在 `await sdk.run(keep_running=True)` 掛起的主迴圈返回，進而觸發 `uninit()` 完成資源清理。

```python
# 在任意協程中呼叫，觸發優雅退出（run() 掛起返回並自動 uninit）
sdk.shutdown()
```

典型用途：

```python
async def shutdown_after_idle():
    await asyncio.sleep(3600)
    sdk.shutdown()  # 空閒 1 小時後優雅退出
```

**信號處理**：`run()` 內部會註冊 `SIGTERM` / `SIGHUP` 處理器，將系統信號轉為優雅關閉——容器編排（Docker `docker stop`）或 `systemd` 停止服務時，進程會走完 `uninit()` 清理而非被強殺。另註冊 `SIGUSR1` 處理器轉為進程內軟重啟（`sdk.restart()`）——`epsdk restart` 對容器內 PID 1 實例（終止即容器退出，無法外部重拉）改發此信號觸發元件熱重載。SIGUSR1 熱重啟通道需要 ErisPulse **2.12+**。

- Windows 不支援 `loop.add_signal_handler`，信號處理器會自動跳過（仍可用 `sdk.shutdown()` 或 Ctrl+C 觸發關閉）
- 反覆呼叫 `sdk.shutdown()` 是安全的（事件已設定後再次呼叫為無操作）

## 卸載流程

啟動的反向操作是 `await sdk.uninit()`，它按相反順序清理：

1. 關閉所有適配器（`adapter.shutdown()`）
2. 卸載所有模組
3. 清理所有事件處理器
4. 清理管理器與 SDK 上的模組屬性

手動啟動場景下，記得在退出前呼叫 `uninit()` 保證優雅關閉：

```python
try:
    await asyncio.Event().wait()   # 維持運行
finally:
    await sdk.uninit()
```

## 重啟

SDK 提供兩種重啟方式，都不需要你自己先卸載——框架會自行處理：

| 方式 | 呼叫 | 行為 | 適用場景 |
|------|------|------|----------|
| 熱重啟 | `await sdk.restart()` | 同一進程內**元件層代碼級熱重載**：全部模組走統一重載管線（整體語法預檢 / 快照回滾 / 身份核對），適配器先**重發現 entry-point**（執行期新安裝/卸載的適配器即刻生效）再逐個代碼級重載 | pip 升級或安裝元件後讓代碼生效、熱更新模組 |
| 硬重啟 | `await sdk.hard_restart()` | `uninit()` 後以**退出碼 42** 退出進程，由外部監督者拉起全新進程 | 框架自身升級（升級後的框架代碼只有新進程生效）、C 擴展副作用、懷疑資源泄漏 |

```python
# 熱重啟：元件層代碼級熱重載（最常用；pip 新安裝的適配器也會被拉起）
await sdk.restart()

# 硬重啟：退出進程，交由外部監督者重啟（見下方「監督者指南」）
await sdk.hard_restart("sdk self-update")  # 可選 reason 供監督者展示
```

> **兩點注意**：
> 1. 這兩個方法都用背景任務執行重啟，**立即傳回 `True` 表示「重啟任務已排程」**，而非「重啟已完成」。實際重啟在背景進行，避免中斷目前事件鏈路。
> 2. `hard_restart()` 的原理是：卸載並刷盤配置後，以**退出碼 42**（`HARD_RESTART_EXIT_CODE`）退出進程——**它自身不拉起新進程**，必須由外部監督者檢測到退出碼 42 後重新啟動。若直接 `python main.py` 運行且無任何監督者，進程以碼 42 退出後就結束了，**不會自動重啟**（框架會打警告提示）。

> **熱重啟的互斥與合併**（2.11.1 起）：所有熱重載操作（單模組重載 / 全量重載 / 適配器重載 / 歸眠 / 新插件熱裝載）全程互斥——保存風暴下連續觸發不會併發交叉，進行中的 restart 收到新請求時自動合併（請求落在普通重載持鎖期間同樣合併排隊），完成後至多補跑一輪。保存含語法錯誤的檔案時，整輪重載會在卸載前被**彙總式語法預檢**拒絕（一次性列出全部錯誤檔案與行號），適配器層跳過本輪重載、`restart` 判定失敗，所有舊實例繼續服務；修復後再次 `restart` 即可。

### 什麼時候該用硬重啟？

熱重啟已經涵蓋了絕大多數場景（pip 升級/安裝元件、熱更新模組代碼，**含執行期新安裝的適配器**）。以下場景才需要硬重啟：

- **框架自身升級**：升級 ErisPulse 本體後，新的框架代碼只有全新進程才會生效（Python 不會重新 import 已載入的框架代碼）。
- **二進位庫（C 擴展）副作用**：熱重啟在同一進程內進行，無法釋放 C 擴展、打開的檔案描述符、線程等進程級資源；硬重啟換一個全新進程，這些副作用隨之徹底清零。
- **資源泄漏排查**：懷疑存在記憶體或句柄泄漏時，硬重啟能拿到一個乾淨的環境。

> Dashboard 管理介面裡的「框架重啟」功能，底層呼叫的就是 `hard_restart()`。

### 退出碼 42 契約

硬重啟是跨進程協作：**SDK 負責退出（碼 42），監督者負責拉起**。

| 角色 | 行為 |
|------|------|
| SDK（被硬重啟時） | `uninit()` → 刷盤配置 → 寫入硬重啟標記（原因 / PID，供監督者展示）→ `os._exit(42)` |
| 監督者 | 檢測到子進程退出碼為 42 → 展示硬重啟原因 → 重新啟動同一命令 |

> `sdk.is_supervised()` 可查詢目前進程是否由監督者啟動（檢測環境變數 `ERISPULSE_SUPERVISED`）。CLI `run` 命令啟動子進程時會自動注入該標記；systemd / Docker 等外部監督者不會注入，`is_supervised()` 傳回 `False`，此時硬重啟後框架會打「未檢測到監督者」警告。

### 監督者指南

選擇適合你的監督者，讓硬重啟真正生效：

#### 1. CLI run 命令（開發/簡單部署，推薦）

`epsdk run main.py` 內建監督迴圈：檢測子進程退出碼，42 時立即重啟（並展示硬重啟原因）；其他異常退出碼按指數退避自動重試；`Ctrl+C` 會先優雅終止子進程（碼 0 視為正常退出，不再拉起）。

```bash
epsdk run main.py
```

`epsdk run --reload`（開發熱重載模式，2.11.1 起）同樣走「監督進程 + 重載 worker 子進程」結構：worker 內保存 `.py` 檔案即觸發**元件級熱重載**（不整框架重啟）；硬重啟由監督進程重拉全新 worker，升級框架後新代碼即刻生效。

#### 細粒度重載判定（2.12+）

保存 `.py` 後按執行期原始碼歸屬選擇最小重載單元，不按路徑字串猜：

| 變更檔案 | 處理 |
|----------|------|
| 插件目錄（`ErisPulse.framework.plugins_dir`）內 | 由插件熱重載 watcher 處理，dev watcher 不重複觸發 |
| 已載入模組的原始碼（含 `pip install -e` 與 site-packages） | `sdk.reload_module(模組名)` |
| 已註冊適配器的原始碼 | `sdk.reload_adapter(平台名)` |
| 入口腳本 | 進程級重啟（退出碼 42，由監督者重拉） |
| 框架自身原始碼（`ErisPulse` 包內） | 進程級重啟 |
| 同時匹配多個 owner / 無法歸屬 | 保守走進程級重啟 |

`epsdk upgrade` 等批量升級場景可用 `sdk.reload_all_modules()` 一次重載全部已註冊
模組（按依賴拓撲序，單模組失敗跳過不回滾），無需重啟進程。

腳本模式（`epsdk run main.py --reload`）不把腳本 worker 化：腳本子進程內掛載
dev watcher，並把 `component_reload_pid` 寫入 `.erispulse/runtime.json`；父進程
看到該標記後，模組/適配器/插件變更交給子進程處理，只有入口腳本或框架源碼
變更才重啟腳本進程。

#### 2. systemd（Linux 伺服器）

`RestartForceExitStatus=42` 讓退出碼 42 也觸發重啟（預設 `on-failure` 只對非零碼生效）：

```ini
[Service]
ExecStart=/usr/bin/python3 /opt/mybot/main.py
Restart=on-failure
RestartForceExitStatus=42
RestartSec=2
User=mybot
```

#### 3. Docker / docker-compose

容器內 PID 1 是應用進程，退出碼 42 後容器退出——用 `restart` 策略讓它自動重啟：

```yaml
services:
  bot:
    build: .
    restart: unless-stopped   # 任何退出（含 42）都重啟
```

> 容器內 `epsdk restart` 對 PID 1 實例走 SIGUSR1 進程內熱重啟，不會退出容器；
> 整進程重啟由 `restart` 策略承載。詳見 [部署 → 容器內重啟](../user-guide/deployment.md#容器內重啟pid-1-實例)。

#### 4. PM2（Node 生態維運）

```bash
pm2 start main.py --name mybot --interpreter python3
# 42 被視為退出碼，PM2 預設重啟；設定 restart_delay 防抖
pm2 set mybot.restart_delay 2000
```

#### 5. supervisord

```ini
[program:mybot]
command=python3 /opt/mybot/main.py
autorestart=true
exitcodes=0,2,42    # 42 也視為"正常退出需重啟"
```

#### 6. 純 Python 自訂監督者

```python
import subprocess, sys, time

while True:
    p = subprocess.Popen([sys.executable, "main.py"])
    code = p.wait()
    if code == 42:          # 硬重啟請求
        time.sleep(0.5)
        continue
    if code == 0:           # 正常退出
        break
    time.sleep(3)           # 異常退出，退避重試
```

> **無監督者時的行為**：直接 `python main.py` 運行，呼叫 `hard_restart()` 後進程以碼 42 退出、不會重啟。此時應接入上述任一監督者。

## 相關文件

- [建立第一個機器人](../getting-started/first-bot.md) - `keep_running` 兩種基礎模式入門
- [生命週期管理](lifecycle.md) - 監聽 `core.init.start` / `core.init.complete` 等啟動事件
- [懶載入系統](lazy-loading.md) - 模組懶載入機制與 `load_module`



### 性能基准与调优

# 效能基準與調優

> [!TIP]
> **什麼時候需要讀這篇**：關心事件吞吐與延遲數字、部署前容量評估、版本升級前後想對比效能回歸時。不需要則跳過，不影響其它功能的使用。

## 實測基準（2026-10-05，Python 3.13.14）

同一台機器前後兩輪實測（預熱 + 多輪取樣取百分位），NoneBot2 2.5.0 為獨立環境對照。
全部數字可用倉庫自帶基準重現：`python tests/performance/benchmark.py`。

### 事件分發（ops/s，越高越好）

| 基準項 | ErisPulse | NoneBot2 2.5.0 | 對比 |
|---|---|---|---|
| 匯流排單處理器序列延遲 | **9,189** | 3,021 | 3.0× |
| 匯流排洪泛吞吐（1000 事件/輪） | **9,877** | 2,055 | 4.8× |
| 10 處理器/事件吞吐 | **4,309** | 435 | 9.9× |
| 指令命中（/指令） | **2,165** | 677 | 3.2× |
| 指令 miss（非指令訊息） | **10,818** | 921 | 11.7× |
| 訊息橋單處理器（預設全鏈路） | **2,804** | 2,144 | 1.3× |

### 其它子系統能力（優化後）

| 基準項 | ops/s | 基準項 | 數值 |
|---|---|---|---|
| getConfig 熱讀 | 1,086,957 | ORM 單筆 create | 407/s |
| KV aset（sqlite） | 1,659 | GET /health（ASGI） | 1,188/s |
| KV aget（sqlite） | 3,333 | module.call RPC | 148,905/s |
| 端對端訊息往返 | 298 | 混合負載 | 142/s |

### 啟動耗時

| 階段 | ErisPulse | NoneBot2 |
|---|---|---|
| 直譯器空轉對照 | 59.5ms | — |
| 冷匯入 | 241.7ms | 249.6ms |
| sdk.init / NoneBot init | 30.8ms | 162.3ms |

## 自跑基準與回歸對比

```bash
# 快速檔（樣本數約 1/4，冒煙用）
python tests/performance/benchmark.py --quick

# 完整基線落盤（8 套件：config/event/storage/send/router/module/overall/startup）
python tests/performance/benchmark.py --json baseline.json

# 與舊基線對比（差值 ±5% 閾值內視為噪聲）
python tests/performance/benchmark.py --compare baseline.json

# HTML 報告 / 指定儲存套件後端
python tests/performance/benchmark.py --html report.html
python tests/performance/benchmark.py --backend mysql
```

> CI 注意：基準數字隨機器浮動，`--compare` 的 ±5% 閾值只適合**同一台機器**的前後對比（升級驗證），不適合跨機器門禁。

## 調優要點

1. **訊息橋全鏈路瓶頸在會話記錄**：預設開啟 transcript 記錄（2.9 起記憶體緩衝 + 背景批次寫入磁碟）；無稽核需求時可關閉，全鏈路吞吐約 2,804 → 3,774 ops/s
2. **GC 治理**：`ErisPulse.framework` 的 proactive_gc 配置組（interval / full_every / memory_growth_mb / `idle_only`）——事件洪峰期自動跳過 GC；init 階段 `gc.freeze()` 已內建
3. **儲存後端**：本地單機 sqlite（WAL）足夠；多實例共享資料層切換 mysql / postgres（見[儲存後端](storage-backends.md)）
4. **熱路徑已內建優化**（2.9 起，無需配置）：transcript 批次寫入磁碟、i18n 快取、日誌等級守衛、匹配器預編譯、配置延遲寫入統一沖刷至磁碟
5. **指令治理狀態上限**：冷卻/限流/配額狀態表上限 4096 筆（超限淘汰最舊），超大群規模部署無需調整

## 記憶體診斷

排查「越跑越吃記憶體」時，在可疑路徑前後各打一個帶 label 的快照，同名 label
自動計算增量（RSS + tracemalloc 雙指標）：

```python
from ErisPulse.runtime import log_snapshot, snapshot

class MyModule(BaseModule):
    async def on_load(self, event):
        snapshot("MyModule.load")            # 採集並回傳 dict（含按 label 的 RSS delta）

    async def on_unload(self, event):
        log_snapshot("MyModule.unload")      # 同口徑採集並記錄 TRACE 級日誌
```

- `snapshot(label)` 回傳機器可讀 dict，適合斷言與上報；`log_snapshot(label)`
  直接寫日誌（TRACE 級），適合臨時排查
- label 快取有界，不會隨呼叫次數增長洩漏；配合 `/metrics` 端點的行程指標
  可做長期趨勢觀察
- 模組卸載後的殘留增長通常指向歸屬缺失（見[歸屬權系統](ownership.md)的
  `bind_owner` 背景任務條目）

## 相關文件

- **執行指標觀測**：`/health`（實例身分 / 事件計數）與 `/metrics`（Prometheus 文字，`ErisPulse.server.metrics_enabled` 開啟）見[部署指南](../user-guide/deployment.md)



### runtime 工具带

# runtime 工具帶

> [!TIP]
> **何時需要閱讀本文**：想一站式了解 `ErisPulse.runtime` 包提供了哪些
> 可直接 import 的運行時工具時。各能力的詳細用法在對應主題文件，本頁是
> 速查索引 + 少量無主題歸屬能力的用法說明。

`ErisPulse.runtime` 是框架的聚合導出層：把散落在各模組的運行時工具收進
單一入口，腳本、模組、適配器代碼統一 `from ErisPulse.runtime import X`
取用，不必記深層路徑。

## 能力速查表

| 類別 | 名稱 | 用途 | 詳見 |
|------|------|------|------|
| 歸屬權 | `bind_owner` | 將 owner 上下文綫程入口 | [歸屬權系統](ownership.md) |
| 歸屬權 | `owner_scope` / `get_current_owner` | 代碼塊級歸屬上下文 | [歸屬權系統](ownership.md) |
| 歸屬權 | `get_owner_tasks` / `cancel_owner_tasks` | 查詢 / 取消某 owner 的後台任務 | [歸屬權系統](ownership.md) |
| 後台任務 | `spawn_background` / `spawn_later` / `spawn_thread` | 後台協程 / 延遲任務 / 線程任務 | [生命週期管理](lifecycle.md) |
| 後台任務 | `cancel_all_background_tasks` / `run_main_loop` | 後台任務收口與主迴圈註冊 | [生命週期管理](lifecycle.md) |
| 事件上下文 | `get_current_trace_id` | 讀取當前鏈路追蹤 ID | [鏈路追蹤](interaction.md#鏈路追蹤trace-id) |
| 事件上下文 | `get_send_receipts` | 讀取消息事務的發送回執帳本 | [消息事務](interaction.md#消息事務message_tx) |
| 事件上下文 | `get_current_event_account` / `get_current_caller` / `get_handler_waits` | 事件帳戶 / 調用方 / 等待表讀取 | [互動會話系統](interaction.md) |
| 內存 | `snapshot` / `log_snapshot` | 帶 label 的 RSS + tracemalloc 快照（自動計算增量） | [內存診斷](performance.md#內存診斷) |
| 內存 | `get_rss_mb` / `get_traced_mb` | 當前進程內存讀數 | [內存診斷](performance.md#內存診斷) |
| 配置解析 | `dict_to_dataclass` | dict → 類型安全 dataclass 實例 | 請見下節 |
| 配置解析 | `dataclass_to_defaults_dict` / `dataclass_to_toml_with_comments` | dataclass → 預設值 dict / 帶 TOML 序列化 | [宣告式配置](../developer-guide/configuration.md) |
| 排障 | `explain_module` / `explain_event` / `explain_trace` | 模組 / 事件 / 消息鏈路診斷 | [啟動排查](startup.md) 與 [事件處理](../getting-started/event-handling.md) |
| 排障 | `format_diagnostic_block` / `log_diagnostic` / `extract_user_frame` | 異常診斷塊渲染與使用者幀提取 | [啟動流程](startup.md) |
| 異常兜底 | `setup_exception_handling` / `global_exception_handler` | 全域異常處理器掛載 | [啟動流程](startup.md) |
| 安全 | `redact_secret` | 日誌 / 報告中的敏感值脫敏 | [啟動流程](startup.md) |
| 指標 | `metrics` / `MetricsRegistry` | 運行指標註冊表（`/metrics` 端點資料源） | [部署指南](../user-guide/deployment.md) |

## dict_to_dataclass：dict → 類型安全物件

宣告式 dataclass 配置的「反方向」——將任意 dict（API 回應、webhook payload、使用者輸入）依照宣告解析成類型安全的實例，取代手寫 `data.get("x", default)` 鏈：

```python
from dataclasses import dataclass, field
from ErisPulse.runtime import dict_to_dataclass

@dataclass
class WebhookPayload:
    order_id: str
    amount: float = 0.0
    tags: list = field(default_factory=list)
    remark: str = ""

payload = dict_to_dataclass(WebhookPayload, {
    "order_id": "A-1024",
    "amount": "99.5",          # str → float 自動轉換
    "unknown_key": "忽略",      # 未宣告欄位自動忽略
})
payload.amount                   # 99.5（float）
```

- 類型轉換（str → int/float 等）、預設值填充、巢狀 dataclass 的遞迴填充
- 環境變數覆蓋：欄位 `metadata={"env": "NAME"}` 時，優先順序為 環境變數 > 數據 > 預設值
- 宣告式配置類（`ConfigClass` / `BaseConfig`）的熱更新回調內部即由它完成 dict → 配置物件的轉換

## 相關文件

- [宣告式設定](../developer-guide/configuration.md) - ConfigClass / BaseConfig 宣告式設定
- [歸屬權（owner）系統](ownership.md) - 資源歸屬與自動回收
- [生命週期管理](lifecycle.md) - 後台任務與主迴圈



====
生态模块
====


### ErisPulse-App 安装与使用

# ErisPulse-App

> [!TIP]
> **什麼時候需要閱讀這篇**：當你想在手機或電腦上使用圖形介面建立、執行、管理機器人實例——不碰終端、不單獨安裝 Python 環境時閱讀這篇。不需要則跳過。

[ErisPulse-App](https://github.com/ErisPulse/ErisPulse-App) 是 ErisDev 直接維護的 **官方多端客戶端**（Android / Windows / Linux / macOS 均已發布），
提供完全原生的圖形化管理介面：在手機或電腦上建立、執行、管理多個機器人實例，
無需終端，也無需單獨安裝 Python 環境。

> [!IMPORTANT]
> ErisPulse-App 是**獨立安裝的客戶端程式**，不是 `epsdk install` 安裝的模組。
> 它內建了 Python 運行時與 ErisPulse SDK，安裝即用——**手機上也能直接執行**。

## 功能速覽

- **多實例管理**：建立 / 啟動 / 停止 / 刪除多個實例，端口與存取令牌自動分配，支援全新環境或複製既有環境
- **概覽儀表板**：適配器 / 模組 / 在線機器人 / 事件總數統計，CPU / 內存佔用警示變色
- **模組商店**：搜尋與標籤篩選、一鍵安裝 / 升級 / 卸載、指定版本安裝、pip 鏡像源與 Git 套件支援
- **事件流 + 事件建構器**：即時事件檢視，以視覺化方式建構測試事件並提交至適配器
- **監控**：日誌 / 生命週期 / 審計三合一視圖
- **命令管理**：前綴與別名等全域設定、啟停與平台黑白名單
- **機器人總覽 / 配置 / 檔案管理**：透過原生介面直接操作實例
- **後台常駐**：Android 前台服務保活；Windows 最小化至系統托盤，關閉視窗不中斷實例
- **模組動態視窗**：模組註冊的頁面自動出現在側邊導航（與 Dashboard 同分組），點擊即達

## 支援平台

所有平台的安裝包均可從 [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) 下載，依需求選擇即可：

| 平台 | 安裝包 | 說明 |
|------|--------|------|
| Android | `online-*.apk` / `offline-*.apk` | **手機直接執行**，無需電腦 |
| Windows | `windows-x64-setup.exe` / `windows-x64.zip` | 安裝版 / 免安裝版 |
| Linux | `linux-x64.tar.gz` | 解壓即用 |
| macOS | `macos-arm64.zip` | Apple Silicon（arm64） |

一個 Flutter 程式碼庫涵蓋所有平台。

## 安裝方式（Android / 手機直接運行）

從 [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) 下載 APK 安裝即可，有兩種構建：

| 構建 | 運行時鏡像 | 適用場景 |
|------|-----------|---------|
| `erispulse-app-online-*.apk` | 首次啟動時下載 | 安裝包更小，適合網路良好 |
| `erispulse-app-offline-*.apk` | 已打包進 APK | 離線自包含，安裝後無需聯網 |

兩種構建安裝步驟相同：

1. 下載並安裝 APK，啟動時允許通知權限（用於保持後台服務存活）
2. 首頁出現初始化橫幅後點擊運行首次初始化（含進度與日誌視圖）
3. 建立一個實例並啟動
4. 在 App 內建的管理介面配置適配器與模型 API Key

> 離線包自包含——安裝後無需網路。如果首次啟動下載慢或不穩定，  
> 可在設定頁將下載源切換為鏡像（ghfast / gh-proxy）。

### 安裝方式（桌面端：Windows / Linux / macOS）

1. 從 [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) 下載對應平台安裝包  
   （Windows `setup.exe` 或免安裝 `zip`、Linux `tar.gz`、macOS `zip`）
2. 安裝並啟動
3. 在歡迎頁選擇要安裝的 ErisPulse SDK 版本（預設最新）並安裝
4. 建立實例並啟動

---

## 工作原理

```
┌────────────────────────────────────────────────────┐
│  ErisPulse-App (Flutter)                            │
│                                                    │
│  原生 UI ── Dashboard REST / WS API                │
│       │                                            │
│       ├── Android：前台服務 + proot + Ubuntu rootfs│
│       │        + Python + ErisPulse 實例           │
│       └── 桌面端：內建 Python + 直接進程管理         │
└────────────────────────────────────────────────────┘
```

- **Android**：實例運行在前台服務（background isolate）托管的 proot（使用者態 chroot）內，UI 關閉後機器人仍持續運行，崩潰自動重啟
- **桌面端**：實例作為 App 的直接子進程運行；Windows 支援最小化到系統托盤後台常駐（關閉視窗不中斷實例），App 重啟後自動恢復對仍在運行實例的管理，退出時統一停止全部實例
- 所有平台的原生 UI 都透過 `127.0.0.1:<port>/Dashboard/*` 的 REST / WebSocket API 與實例通訊，與 [ErisPulse-Dashboard](dashboard.md) 共用同一套 API

## 與 SDK 的關係

- App 內建 ErisPulse SDK：Android 端打包於 Ubuntu 鏡像中，桌面端從 PyPI 安裝  
  （歡迎頁可選版本，預設為最新）
- App 中的實例與命令列 `epsdk` 創建的實例等價，可使用相同的模組 / 適配器
- 模組開發者可透過 [Dashboard 視窗註冊 API](dashboard.md) 註冊自訂頁面：  
  視窗會自動出現在 App 邊欄導航（分組與 Dashboard 一致），點擊後跳轉至對應頁面進行渲染

---



### 工作台使用指南

# ErisPulse 工作台

> [!TIP]
> **什麼時候需要閱讀這篇**：當你要把模組 / 適配器提交到模組商店、為模組申請一個 `plugin-xxx.erisdev.com` 網站地址、用腳本或 CI 自動提交模組、或讓自己的網站支援「用 ErisPulse 帳號登入」時閱讀這篇。不需要則跳過。

[ErisPulse 工作台](https://workbench.erisdev.com/) 是生態的**統一帳號中心與創作者後台**：一個帳號貫通模組商店、託管域名與開放介面。它是純線上服務，**無需安裝任何套件**——打開網頁、登入即可使用。

```text
GitHub / Codeberg / 雲湖 / 郵箱 登入
            │
            ▼
      ErisPulse 帳號 ──── 兩步驗證（可選）
            │
   ┌────────┼─────────────┬──────────────┐
   ▼        ▼             ▼              ▼
模組管理   托管域名      訪問令牌      OAuth 應用
（商店）  （網站地址）  （腳本/CI）  （第三方登入）
```

---

## 登入與帳號

工作台支援四種登入方式，未設定的登入方式不會顯示在登入頁面：

| 方式 | 適用場景 |
|------|---------|
| GitHub | 作品碼托管於 GitHub 的作者 |
| Codeberg | 作品碼托管於 Codeberg 的作者 |
| 雲湖 | 使用雲湖平台的使用者 |
| 郵箱 | 沒有上述帳號的使用者：使用者名 + 郵件 + 密碼，註冊時需填寫收到的 6 位驗證碼 |

> [!NOTE]
> 同一個帳號可以在「個人資料」頁面綁定多個登入身份。使用不同方式登入後綁定到一起，下次使用任一種方式都能進入同一個帳號。

**雙重驗證**：在「個人資料」頁面可以開啟基於動態口令（TOTP）的雙重驗證，使用任何驗證器 App 掃碼即可。開啟後，登入以及刪除作品、刪除域名等敏感操作都需要輸入動態碼。

> [!WARNING]
> 動態口令的密鑰**僅在開啟時顯示一次**。遺失密鑰將無法登入，請務必妥善保存。

## 模組管理

模組商店中收錄的所有模組與適配器皆可在工作台中進行管理。

### 提交模組

1. 左側進入「提交新模組」
2. 填寫表單：

| 字段 | 說明 |
|------|------|
| 名稱 | 模組名，與 entry-point 的鍵名一致 |
| 類型 | `module`（功能模組）或 `adapter`（適配器） |
| PyPI 包名 | 如 `ErisPulse-MyModule` |
| 描述 | 至少 10 個字元 |
| 作者 | 顯示在商店中的作者名 |
| 倉庫地址 | `github.com` 或 `codeberg.org` 上的倉庫 |
| 分類 | 工具 / 娛樂 / 管理 / 通知 / AI / 平台 / 分析 |
| 標籤、多語言、最低 SDK 版本 | 可選 |

3. 提交後經模組索引倉庫發佈，**通常數分鐘內**會出現在商店中

新提交的模組初始為「未驗證」——表示尚未通過官方審核，使用者安裝時會收到風險提示。審核通過後轉為「已驗證」。

### 編輯與批量操作

在「模組列表」進入自己的模組詳情頁，可以修改描述、倉庫地址、分類、標籤等全部元數據，並上傳模組圖標；也可以開啟多選模式，對多個模組**批量認證 / 取消認證 / 刪除**（整批操作只需輸入一次動態碼）。

### 歸屬認領

模組商店中已有、但不是由你提交的模組（例如早期由他人代為收錄），可以認領回自己的帳號：

- **自動認領**：使用與模組倉庫相同的 GitHub / Codeberg 帳號登入，系統識別到倉庫歸屬一致時自動完成認領
- **手動認領**：在模組詳情頁點「認領此模組」並填寫理由，由管理員審核後轉移

## 托管域名

每個已收錄的模組可以申請一個免費的網站地址，形如 `plugin-模組名.erisdev.com`，用於放置模組主頁、文件或演示站。

| 限制 | 數值 |
|------|------|
| 每個模組 | 2 個域名 |
| 每個帳號 | 10 個域名 |
| 未完成驗證 | 7 天後釋放，域名可被他人再次申請 |

### 四種接入方式

| 方式 | 怎麼用 | 適合 |
|------|--------|------|
| **倉庫分支**（推薦） | 填倉庫地址 + 分支名，工作台直接讀取該分支下的靜態檔案 | 站點源碼就在模組倉庫裡，推送即更新 |
| **重定向** | 訪問該域名時 301 跳轉到你指定的 `https://` 地址 | 已有自己的網站，只想要一個好記的入口 |
| **自有伺服器** | 添加一條 CNAME / A / AAAA 記錄指向你的伺服器 | 自己部署了站點 |
| 上傳靜態站點 | 上傳 zip 包，由平台物件儲存托管 | 暫僅限內測，未全面開放 |

「倉庫分支」的分支名預設填 `ep-site`——約定俗成的站點分支名，建議把站點檔案放在這個獨立分支裡，不污染主分支程式碼。

### 申請流程

1. 左側進入「托管域名」，選擇要掛域名的模組（只能選自己名下的模組）
2. 填寫前綴，輸入時會即時檢查是否可用。前綴只允許小寫字母、數字和中間的連字號
3. 選擇接入方式並填寫對應資訊，提交

**審核規則**：每個模組的**第一個域名直接生效**；從第二個起需要管理員審核，審核結果會透過郵件通知。

### 所有权驗證

為防止有人把域名指到不屬於自己倉庫或伺服器，「倉庫分支」與「自有伺服器」兩種方式需要驗證所有權：

| 方式 | 驗證方法 |
|------|---------|
| 倉庫分支 | 在該分支根目錄放一個檔案 `erisdev-site-verify.txt`，內容為工作台給出的驗證碼 |
| 自有伺服器 | 在你的伺服器上提供 `/.well-known/erisdev-verify.txt`，內容同上 |

放好檔案後回到工作台點「完成驗證」。驗證通過前，訪問該域名會顯示「等待所有權驗證」的提示頁。

### 管理操作

每個域名卡片上可以：

- **暫停 / 恢復**：暫停後訪問顯示「站點已暫停」，內容保留
- **刪除**：釋放該域名與全部托管資源，需輸入動態碼
- **更換倉庫或分支**：修改後回到待驗證狀態，重新驗證即可生效

## 開放介面

工作台同時是一個 OAuth 2.0 授權伺服器，對外提供兩類能力。

### 訪問令牌

在腳本或 CI 中呼叫工作台介面（如自動提交模組）時，使用訪問令牌取代帳號密碼：

1. 進入「開放平台 → 訪問令牌」，填寫名稱後點擊「生成令牌」
2. 令牌格式為 `epat_` + 40 位十六進位，**僅在生成時顯示一次**
3. 請求時放在 `Authorization: Bearer epat_…` 標頭中

每個帳號最多可擁有 10 個令牌。若已啟用雙重驗證的帳號，可以勾選「免動態碼」——之後使用這個令牌呼叫敏感介面時不再要求動態碼，適合無人值守的 CI。

> [!TIP]  
> 請求主體必須是 UTF-8 編碼的 JSON。Windows 終端預設為 GBK，直接傳中文會被伺服器拒絕——請先執行 `chcp 65001`，或將請求主體儲存為檔案後使用 `curl --data-binary @body.json` 提交。

### OAuth 應用

若您希望自己的網站或工具支援「使用 ErisPulse 帳號登入」：

1. 進入「開放平台」，註冊一個應用：填寫名稱和回調地址（可填多個）
2. 獲得 `client_id` 和 `client_secret`——**密鑰僅顯示一次**，可隨時重設
3. 按標準 OAuth 2.0 授權碼流程進行整合：

| 端點 | 用途 |
|------|------|
| `/oauth/authorize` | 引導用戶授權 |
| `/oauth/token` | 使用授權碼換取令牌 |
| `/api/userinfo` | 使用令牌獲取用戶資訊（不含電子信箱） |

每個帳號最多可註冊 5 個應用。

## 其它頁面

- **生態動態**：彙總 ErisPulse 主倉庫與模組索引倉庫的版本發布和議題
- **使用文件**：工作台內建的使用說明，與本文內容對應，支援五種語言

---

## 常見問題

### 提交後模組沒有立刻出現在商店裡？

模組收錄經模組索引倉庫異步下發，通常數分鐘內生效。可在模組列表查看操作狀態，顯示「已應用」即為成功。

### 域名驗證一直不通過？

確認驗證檔案的**路徑和內容**都與工作台顯示的完全一致（路徑區分大小寫、內容不要有多餘空格或換行）。倉庫分支方式還需確認檔案在**你填寫的那個分支**上。

### 域名申請後多久生效？

「倉庫分支」和「重定向」不需要等待，驗證通過後立即生效。「自有伺服器」方式還需要等 DNS 記錄在全球傳播，通常幾分鐘。



### Dashboard 使用与视窗注册

# ErisPulse-Dashboard

> [!TIP]  
> **什麼時候需要閱讀這篇**：當你想使用網頁可視化管理機器人（啟停模組、編輯設定、查看日誌、監控事件流），或想為自己的模組註冊一個 Dashboard 管理頁面時閱讀這篇。不需要則跳過。

[ErisPulse-Dashboard](https://pypi.org/project/ErisPulse-Dashboard/) 是 ErisDev 直接維護的 **Web 管理面板模組**，為 ErisPulse 提供可視化的運行時管理介面：模組啟停、設定編輯、日誌查看、事件流監控等。

> [!IMPORTANT]  
> Dashboard **不是** ErisPulse 框架的內建功能，需要單獨安裝：  
>  
> ```bash
> epsdk install Dashboard
> ```

Dashboard 還支援其他 ErisPulse 模組將自訂的管理頁面註冊到側邊欄。註冊後，使用者可以直接在 Dashboard 中切換到該模組的專屬視窗頁面，無需額外開發獨立的前端介面。

> [!NOTE]  
> 視窗註冊是**可選功能**。  
> - 如果 Dashboard 模組**未安裝**或**未載入**，呼叫 `sdk.Dashboard.register_view()` 會拋出異常  
> - 請務必使用 `try/except` 包裹註冊程式碼，確保模組本身的其他功能不受影響  
> - 建議在註冊前檢查 Dashboard 是否可用：`hasattr(sdk, 'Dashboard') and sdk.Dashboard`

---

## 工作原理

```
模組 on_load()
  → 調用 sdk.Dashboard.register_view(...)
  → Dashboard 後端儲存視窗資訊
  → WebSocket 通知前端
  → 前端動態建立側邊欄導航項目 + 頁面容器
  → 使用者點擊即可查看模組視窗
```

---

## 註冊 API

```python
sdk.Dashboard.register_view(
    id="MyModule",                    # 必填，唯一標識
    title="我的模組",                  # 中文名稱
    title_en="My Module",             # 英文名稱
    icon_svg='<svg>...</svg>',        # 側邊欄圖標 SVG
    html_content='<div>...</div>',     # 頁面 HTML 內容
    js_content='function xxx() {}',    # 頁面 JavaScript 逻辑
    css_content='.my-style {}',        # 可選自訂 CSS
    iframe_url='',                     # iframe 模式 URL（與 html_content 二選一）
    loader="loadMyModuleView",         # 切換到該頁面時調用的 JS 函數名
    group="group_extensions",          # 側邊欄分組
    group_title="",                    # 自訂分組中文名
    group_title_en="",                 # 自訂分組英文名
)
```

### 參數說明

| 參數 | 類型 | 必填 | 說明 |
|------|------|------|------|
| `id` | `str` | 是 | 視窗唯一標識，建議使用模組名稱 |
| `title` | `str` | 否 | 中文顯示名稱，預設使用 `id` |
| `title_en` | `str` | 否 | 英文顯示名稱，預設使用 `title` |
| `icon_svg` | `str` | 否 | 側邊欄圖標的完整 SVG 字串 |
| `html_content` | `str` | 否* | 注入模式的頁面 HTML 內容 |
| `js_content` | `str` | 否 | 頁面 JavaScript 代碼 |
| `css_content` | `str` | 否 | 頁面自訂 CSS 樣式 |
| `iframe_url` | `str` | 否* | iframe 模式的 URL，設置後忽略 `html_content` |
| `loader` | `str` | 否 | 頁面激活時自動調用的 JS 函數名 |
| `group` | `str` | 否 | 側邊欄分組標識，預設 `group_extensions` |
| `group_title` | `str` | 否 | 自訂分組的中文標題 |
| `group_title_en` | `str` | 否 | 自訂分組的英文標題 |

> *`html_content` 和 `iframe_url` 至少提供一個，否則頁面為空白。

---

## 兩種注入模式

### 模式一：HTML/JS 注入（推薦）

直接提供 HTML、JS、CSS 字串，Dashboard 會將內容注入到頁面中。該模式與 Dashboard 樣式完全一致，推薦使用 Dashboard 提供的 CSS 類名。

```python
sdk.Dashboard.register_view(
    id="HelloPage",
    title="你好頁面", title_en="Hello",
    icon_svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/></svg>',
    html_content='<h1 class="page-title">Hello World</h1><div class="card"><div class="card-body">這是一個示例頁面</div></div>',
    group="group_tools",
)
```

> 完整的天氣模組示例（包含 API 路由、JS 互動等）請見下方 [完整模組示例](#完整模組示例)。

### 模式二：iframe 嵌入

模組提供自己的 HTML 頁面 URL（需自行註冊路由），Dashboard 以 iframe 方式嵌入。適合需要完全獨立 UI 或複雜互動的場景。

```python
sdk.Dashboard.register_view(
    id="MyVisualizer",
    title="數據可視化", title_en="Data Visualizer",
    iframe_url="/MyVisualizer/view",
    group="group_tools",
)
```

> iframe 模式會自動在 URL 後追加 `token` 參數用於認證。

---

## 側邊欄分組

模組可指定視窗所在的側邊欄分組。Dashboard 內建以下分組：

| 分組標識 | 中文名 | 位置 |
|---------|--------|------|
| `group_overview` | 概覽 | 第1組 |
| `group_events` | 事件 | 第2組 |
| `group_extensions` | 扩展 | 第3組（預設） |
| `group_system` | 系統 | 第4組 |
| `group_tools` | 工具 | 第5組 |

指定內建分組名，模組視窗會追加到該分組末尾：

```python
group="group_tools"  # 追加到"工具"分組
```

也可以使用自訂分組名（不以 `group_` 開頭），Dashboard 會自動創建新分組：

```python
group="my_group",
group_title="我的分組",
group_title_en="My Group",
```

---

## 常用 CSS 類名

模組視窗使用 HTML 注入模式時，可直接使用 Dashboard 已有的 CSS 類名來保持視覺一致性：

| 類名 | 用途 |
|------|------|
| `page-title` | 頁面標題，如 `<h1 class="page-title">標題</h1>` |
| `card` | 卡片容器 |
| `card-header` | 卡片標題欄 |
| `card-body` | 卡片內容區域 |
| `grid-2` | 兩列網格佈局 |
| `grid-3` | 三列網格佈局 |
| `btn` | 基礎按鈕 |
| `btn-primary` | 主按鈕（藍色） |
| `btn-secondary` | 次要按鈕 |
| `btn-icon` | 圖標按鈕 |
| `btn-danger` | 危險操作按鈕 |

Dashboard 使用 CSS 變數控制主題色，你可以在模組視窗中直接引用：

| CSS 變數 | 用途 |
|----------|------|
| `var(--bg-p)` | 主背景色 |
| `var(--bg-s)` | 次背景色 |
| `var(--bg-t)` | 三級背景色（卡片等） |
| `var(--tx-p)` | 主文字色 |
| `var(--tx-s)` | 次文字色 |
| `var(--tx-t)` | 輔助文字色 |
| `var(--bd)` | 邊框色 |
| `var(--accent)` | 強調色 |
| `var(--ok-c)` | 成功色 |
| `var(--er-c)` | 錯誤色 |

這些變數會根據 Dashboard 的亮色/暗色主題自動切換，模組無需額外處理。

---

## 認證與 API 調用

在模組視窗的 JS 中調用模組自己的 API 時，需要攜帶 Dashboard 的 Token 進行認證：

```javascript
var token = localStorage.getItem('__ep_tk__');
var resp = await fetch('/YourModule/api/data', {
    headers: { 'Authorization': 'Bearer ' + token }
});
var data = await resp.json();
```

模組的 API 端點可以自行決定是否驗證 Token。如果需要驗證，可從請求頭中提取：

```python
async def _api_data(self, request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    if not token:
        return {"error": "Unauthorized"}, 401
    return {"data": "hello"}
```

---

## 完整模組示例

以下是一個完整的天氣模組示例，展示如何註冊視窗、提供 API 數據、以及在卸載時清理資源：

```python
from ErisPulse import sdk
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Event import command


class Main(BaseModule):
    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("Weather")
        self.config = self._load_config()

    @staticmethod
    def get_load_strategy():
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(lazy_load=False, priority=50)

    async def on_load(self, event):
        self._register_routes()
        self._register_dashboard_view()
        self.logger.info("天氣模組已載入")

    async def on_unload(self, event):
        self._unregister_routes()
        if hasattr(self.sdk, 'Dashboard') and self.sdk.Dashboard:
            self.sdk.Dashboard.unregister_view("Weather")
        self.logger.info("天氣模組已卸載")

    def _load_config(self):
        config = self.sdk.config.getConfig("Weather")
        if not config:
            default = {"city": "北京", "api_key": ""}
            self.sdk.config.setConfig("Weather", default)
            return default
        return config

    def _register_routes(self):
        r = self.sdk.router
        r.register_http_route("Weather", "/api/current",
                              handler=self._api_current, methods=["GET"])

    def _unregister_routes(self):
        r = self.sdk.router
        try:
            r.unregister_http_route("Weather", "/api/current")
        except Exception:
            pass

    async def _api_current(self, request):
        return {
            "city": self.config.get("city", "北京"),
            "temp": 25,
            "humidity": 60,
        }

    def _register_dashboard_view(self):
        try:
            dashboard = self.sdk.Dashboard
            dashboard.register_view(
                id="Weather",
                title="天氣", title_en="Weather",
                icon_svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>',
                html_content='''
                    <h1 class="page-title">天氣查詢</h1>
                    <p style="color:var(--tx-s);margin-bottom:16px">查看當前天氣資訊</p>
                    <div class="grid-2">
                        <div class="card">
                            <div class="card-header">當前天氣</div>
                            <div class="card-body">
                                <div id="weather-info" style="font-size:14px;color:var(--tx-s)">點擊刷新加載</div>
                            </div>
                        </div>
                        <div class="card">
                            <div class="card-header">操作</div>
                            <div class="card-body">
                                <button class="btn btn-primary" onclick="refreshWeather()">刷新</button>
                            </div>
                        </div>
                    </div>
                ''',
                js_content='''
                    async function loadWeatherView() { await refreshWeather(); }
                    async function refreshWeather() {
                        var el = document.getElementById('weather-info');
                        if (!el) return;
                        el.textContent = '加載中...';
                        try {
                            var resp = await fetch('/Weather/api/current', {
                                headers: { 'Authorization': 'Bearer ' + localStorage.getItem('__ep_tk__') }
                            });
                            var data = await resp.json();
                            el.innerHTML = '<p>城市: ' + (data.city || '--') + '</p>' +
                                           '<p>溫度: ' + (data.temp || '--') + '°C</p>' +
                                           '<p>濕度: ' + (data.humidity || '--') + '%</p>';
                        } catch (e) {
                            el.textContent = '加載失敗: ' + e.message;
                        }
                    }
                ''',
                loader="loadWeatherView",
                group="group_tools",
            )
        except Exception as e:
            self.logger.warning(f"註冊 Dashboard 視窗失敗: {e}")
```

---

## 注銷視窗

模組卸載時應呼叫 `unregister_view()` 清理已註冊的視窗：

```python
async def on_unload(self, event):
    if hasattr(self.sdk, 'Dashboard') and self.sdk.Dashboard:
        self.sdk.Dashboard.unregister_view("Weather")
```

註銷後 Dashboard 前端會透過 WebSocket 實時移除側邊欄導航項目和頁面內容，無需使用者刷新。

---

## 注意事項

1. **載入順序** — Dashboard 的載入優先級為 `99999`（高優先級），你的模組優先級應低於此值（如 `50`），確保 Dashboard 先載入完成
2. **防禦性編程** — 註冊視窗時使用 `try/except` 包裹，因為 Dashboard 模組可能未安裝或未載入
3. **資源清理** — 在 `on_unload` 中呼叫 `unregister_view()` 移除已註冊的視窗
4. **ID 唯一性** — `id` 參數在整個 Dashboard 中必須唯一，建議直接使用模組名稱
5. **SVG 圖標** — `icon_svg` 應為完整的 `<svg>` 標籤，建議尺寸使用 `viewBox="0 0 24 24"`，使用 `stroke="currentColor"` 繼承 Dashboard 主題色
6. **JS 函數命名** — `js_content` 中的函數名應具有唯一性（如 `loadWeatherView`），避免與其他模組衝突
7. **動態更新** — 模組註冊/註銷視窗後，Dashboard 前端會透過 WebSocket 實時更新側邊欄，無需刷新頁面

---



### Cron 定时任务

# ErisPulse-Cron

> [!TIP]
> **什麼時候需要讀這篇**：當你的模組需要定時/延時觸發邏輯（定時提醒、週期監控、Cron 表達式調度），且希望任務在框架重啟後不遺失時讀這篇。不需要則跳過。

[ErisPulse-Cron](https://github.com/wsu2059q/ErisPulse-Cron) 是 ErisPulse 生態的**定時任務調度模組**，為其他模組提供統一的定時任務 API：支援一次性定時、間隔循環、Cron 表達式三種任務類型，回呼傳參，SQLite 持久化（重啟不丟任務）。

> [!IMPORTANT]
> Cron **不是** ErisPulse 框架的內建功能，需要單獨安裝：
>
> ```bash
> epsdk install Cron
> ```

安裝後透過 `sdk.Cron` 存取全部介面。

---

## 功能速覽

- **三種定時類型**：一次性（`once`）、間隔循環（`interval`）、Cron 表達式（`cron`）
- **回調傳參**：建立時傳入 `callback_data`，觸發時原樣返回，方便識別任務來源
- **持久化**：任務儲存在 SQLite（經 `sdk.storage`），框架重啟後自動恢復
- **錯過策略**：立即觸發 / 跳過 / 重新排程，可按任務選擇
- **任務管理**：暫停、恢復、取消、手動觸發、清理過期任務
- **Dashboard 集成**：已安裝 [ErisPulse-Dashboard](dashboard.md) 時自動註冊管理視窗

## 快速開始

```python
from ErisPulse import sdk

# 1. 註冊回調處理器
@sdk.Cron.on_trigger
async def handle_trigger(info):
    data = info["callback_data"]
    print(f"任務觸發: {info['task_id']}, 數據: {data}")

# 2. 創建定時任務
task_id = sdk.Cron.once(
    delay=60,
    callback_data={"type": "reminder", "msg": "該喝水了"},
)
```

---

## API 概覽

### 創建任務

```python
# 一次性：延遲 600 秒觸發
sdk.Cron.once(delay=600, callback_data={"order_id": "123"}, label="訂單超時提醒")

# 間隔循環：每 300 秒觸發，最多 100 次
sdk.Cron.interval(interval_seconds=300, callback_data={"monitor": "server-1"}, max_runs=100)

# Cron 表達式：工作日每天 9:30
sdk.Cron.cron(expression="30 9 * * 1-5", callback_data={"type": "daily_report"})

# 通用可選參數：trigger_at（絕對時間戳）、delay（首次延遲）、timezone、
# max_runs（0=無限）、label、source（創建者模組名）、missed_policy（錯過策略）
```

常用 Cron 表達式：`*/5 * * * *`（每 5 分鐘）、`0 8 * * *`（每天早 8 點）、`30 9 * * 1-5`（工作日 9:30）、`0 0 1 * *`（每月 1 號）。

### 回調

```python
@sdk.Cron.on_trigger
async def my_handler(info):
    # info 含 task_id / task_type / callback_data / label / source /
    # run_count / max_runs / created_at / last_run / trigger_time
    ...
```

支援註冊多個 handler，全部依次調用，單個 handler 異常不會影響其他 handler。

### 管理任務

```python
sdk.Cron.cancel(task_id)                  # 取消
sdk.Cron.pause(task_id)                   # 暫停
sdk.Cron.resume(task_id)                  # 恢復（reschedule=True 重新計算下次觸發）
await sdk.Cron.trigger_now(task_id)       # 手動立即觸發（不影響原計劃）
sdk.Cron.get_task(task_id)                # 查看單個任務
sdk.Cron.list_tasks(source="MyModule")    # 列出任務（支援 source/status/task_type 過濾）
sdk.Cron.delete_task(task_id)             # 刪除任務記錄
sdk.Cron.cleanup()                        # 清理 7 天前的已完成/已取消任務
```

### 錯過策略（missed_policy）

框架重啟後，對於錯過觸發時間的任務：

| 策略 | 行為 |
|------|------|
| `fire_immediately` | 立即觸發（預設） |
| `skip` | 跳過本次，等下次 |
| `reschedule` | 從當前時間重新計算下次觸發 |

## 模組卸載時的行為

Cron 的任務資料是**持久化資產**：任務創建方模組被卸載或停用不會刪除已建立的任務。但該模組註冊的回呼句柄會被清除——基於歸屬權系統的[外部清理鉤子](../advanced/ownership.md#工具模組指南托管其它模組的句柄)，Cron 在替其他模組托管回呼時會自動記名，當對方模組被卸載/停用時會自動拋棄其回呼句柄，確保對方模組實例可以被正常回收。

- 任務創建方**重新載入**後重新 `on_trigger` 即恢復接收觸發
- 不再需要的任務可用 `sdk.Cron.cancel(task_id)` / `delete_task(task_id)` 清理



### Takumi 图片渲染

# ErisPulse-Takumi

> [!TIP]
> **什麼時候需要讀這篇**：當你需要把 HTML / 節點樹 / Jinja 範本渲染成圖片傳送到聊天平台（統計卡片、排行榜、圖文長文）時讀這篇。不需要則跳過。

[ErisPulse-Takumi](https://pypi.org/project/ErisPulse-Takumi/) 是 ccd2s 維護的 **第三方圖片渲染模組**，基於 [takumi-py](https://github.com/BalconyJH/takumi-py)，讓 Bot 能夠將 HTML、節點樹、Jinja 範本、SVG、動畫渲染為圖片。模組 **內建中英文字型**（Noto Sans SC / Roboto / Source Code Pro），無需額外設定。

> [!IMPORTANT]
> Takumi **不是** ErisPulse 框架的內建功能，需要單獨安裝：
>
> ```bash
> epsdk install Takumi
> ```

適用情境：

- 將資料/統計渲染為卡片圖片
- 將 Markdown / 長文字渲染為排版穩定的圖片，規避平台樣式差異
- 產生 SVG / 動畫，實現動態視覺效果
- 中英混排圖文（內建字型開箱即用）

---

## 安裝與啟用

```bash
epsdk install Takumi
```

安裝後模組自動載入，在設定中確認啟用：

```toml
[Takumi]
enabled = true
```

---

## 快速上手

模組自動載入後，透過模組管理器取得，或使用 `sdk` 捷徑：

```python
from ErisPulse import sdk

takumi = sdk.module.get("Takumi")
# 等價寫法：takumi = sdk.Takumi
```

### 渲染 HTML

```python
png = takumi.render_html(
    """
    <div class="card">
      <h1>你好，ErisPulse</h1>
      <p>由 Takumi 渲染</p>
    </div>
    """,
    stylesheets=["""
    .card {
      width: 800px;
      padding: 48px;
      color: white;
      background: #111827;
      font-family: "Noto Sans SC";
    }
    """],
    width=800,
    height=None,   # 依內容自動撐高
    lang="zh-CN",
)
```

### 渲染節點樹

```python
png = takumi.render_node(
    {
        "type": "text",
        "text": "中文和 English 都可直接渲染",
        "style": {"fontSize": 48, "color": "#111827"},
    },
    width=800,
    height=None,
    lang="zh-CN",
)
```

`png` 是 `bytes`，可透過 `event.reply(png, method="Image")` 傳送（詳見 [傳送渲染結果](#傳送渲染結果)）。

---

## 渲染 API

`sdk.Takumi` 代理了底層 `takumi_py.Renderer` 的全部能力：所有渲染、測量、SVG、動畫、範本方法都可直接在 `sdk.Takumi` 上呼叫。對這些方法，模組會在呼叫時**自動注入內建字型後備堆疊**（`takumi.families`），無需手動傳 `font_families`；若明確傳入則尊重呼叫方設定。

### 方法總覽

| 類別 | 方法 | 回傳 | 說明 |
|------|------|------|------|
| 靜態渲染 | `render_html(html, ...)` | `bytes` | 渲染 HTML 字串 |
| | `render_node(node, ...)` | `bytes` | 渲染節點樹（dict） |
| | `render_template(name, ctx, ...)` | `bytes` | 渲染 Jinja 範本 |
| | `render_compiled(node, ...)` | `bytes` | 渲染預先編譯節點 |
| SVG 輸出 | `render_svg_html(html, ...)` | `str` | 輸出 SVG（HTML 輸入） |
| | `render_svg_node(node, ...)` | `str` | 輸出 SVG（節點樹輸入） |
| | `render_svg_template(name, ctx, ...)` | `str` | 輸出 SVG（範本輸入） |
| | `render_svg_compiled(node, ...)` | `str` | 輸出 SVG（預先編譯輸入） |
| 動畫 | `render_animation(scenes, ...)` | `bytes` | 編碼多幀動畫 |
| | `render_sequence_at_time(scenes, time_ms, ...)` | `bytes` | 取序列某一時刻幀 |
| 測量 | `measure_node(node, ...)` | `dict` | 測量節點樹版面 |
| | `measure_html(html, ...)` | `dict` | 測量 HTML 版面 |
| | `measure_compiled(node, ...)` | `dict` | 測量預先編譯節點 |
| 編譯 | `compile_node(node)` | `CompiledNode` | 編譯節點樹 |
| | `compile_html(html, ...)` | `CompiledNode` | 編譯 HTML |
| 字型 | `register_font(font)` | `list[str]` | 註冊自訂字型，回傳 family 清單 |
| | `register_fonts(fonts)` | `list[str]` | 批次註冊 |

> `CompiledNode` 提供 `resource_urls()` 方法，可預先找出待載入的 HTTP(S) 圖片引用，便於提前準備資源。

### 通用參數

以下參數適用於靜態渲染與 SVG 方法（動畫方法另有 `fps` 等，見對應範例）：

| 參數 | 類型 | 預設值 | 說明 |
|------|------|--------|------|
| `stylesheets` | `list[str]` | `None` | 文件層級 CSS 字串清單；內嵌 `style` 仍會隨 HTML 一起解析 |
| `width` | `int \| None` | `1200` | 視埠寬度（像素）；`None` 依版面推斷 |
| `height` | `int \| None` | `630` | 畫布高度（像素）；`None` 依內容自動撐高（見 [視埠與輸出格式](#視埠與輸出格式)） |
| `lang` | `str \| None` | `None` | BCP-47 語言標籤（如 `zh-CN`），影響文字塑形與換行 |
| `font_families` | `list[str]` | 自動注入 | 字型後備堆疊；便利方法預設注入內建字型 |
| `format` | `str` | `"png"` | 輸出格式（見 [視埠與輸出格式](#視埠與輸出格式)） |
| `device_pixel_ratio` | `float` | `1.0` | 裝置像素比，控制輸出解析度 |
| `time_ms` | `int` | `0` | 動畫取樣時刻（毫秒） |
| `dithering` | `str` | `"none"` | 抖動演算法：`none` / `ordered-bayer` / `floyd-steinberg` |
| `quality` | `int \| None` | `None` | 有損編碼品質 |
| `lossless` | `bool \| None` | `None` | 是否無損編碼 |
| `images` | `list` | `None` | 本次渲染的圖片資源（`ImageResource` 或 `(src, bytes)` 元組） |
| `keyframes` | `Mapping` | `None` | 結構化關鍵影格，無需寫入 `@keyframes` |
| `options` | `RenderOptions` | — | 以 `RenderOptions(...)` 彙整參數傳入，欄位與上表一致 |

完整欄位定義見 `takumi_py.RenderOptions`。

### 節點樹範例

```python
png = takumi.render_node(
    {
        "type": "container",
        "style": {"padding": "32px", "backgroundColor": "#111827"},
        "children": [
            {"type": "text", "text": "標題", "style": {"fontSize": 32, "color": "white"}},
            {"type": "text", "text": "正文", "style": {"fontSize": 18, "color": "#9ca3af"}},
        ],
    },
    width=800,
    height=None,
    lang="zh-CN",
)
```

### Jinja 範本範例

```python
png = takumi.render_template(
    "card.html.jinja",
    {"title": "Takumi", "subtitle": "Jinja to image"},
    stylesheets=["""
    .card {
      width: 800px;
      padding: 48px;
      color: white;
      background: #111827;
    }
    """],
    width=800,
    height=None,
    lang="zh-CN",
)
```

> 可透過 `filters={...}` 注入自訂 Jinja 過濾器，或以 `environment=...` 傳入完整 `jinja2.Environment`。範本目錄與環境設定詳見 [takumi-py 範本文件](https://github.com/BalconyJH/takumi-py/blob/main/docs/guides/templates.md)。

### SVG 輸出範例

```python
svg = takumi.render_svg_html(
    '<div class="card">Hello</div>',
    stylesheets=[".card { width: 800px; color: black; }"],
    width=800,
    height=None,
)
```

### 動畫範例

```python
from takumi_py import AnimationScene

webp = takumi.render_animation(
    [
        AnimationScene(
            {"type": "container", "style": {"width": "100%", "height": "100%", "backgroundColor": "black"}},
            duration_ms=100,
        ),
        AnimationScene(
            {"type": "container", "style": {"width": "100%", "height": "100%", "backgroundColor": "white"}},
            duration_ms=100,
        ),
    ],
    width=64,
    height=64,
    fps=20,
    format="webp",
)
```

> 每幀由 `AnimationScene(node, duration_ms=...)` 構成，`duration_ms` 必須為正數。

---

## 視埠與輸出格式

### 輸出格式

| 情境 | `format` 取值 |
|------|---------------|
| 靜態圖片 | `png`（預設） / `jpeg` / `jpg` / `webp` / `ico` / `raw` |
| 動畫 | `webp`（預設） / `apng` / `gif` |

`format="raw"` 回傳列主序 RGBA 位元組串流，用於自訂像素級處理。

### 關於 width 與 height

`width` 與 `height` 的角色不對稱：

- `width` 是**視埠寬度**，文字與版面依它換行、迴流。**應固定**為具體數值（如 `800`），否則畫布會依內容自然寬度延展、文字不換行，尺寸不可控。
- `height` 是**畫布高度**，隨內容增長。`height` 預設值為 `630`；傳入 `height=None` 時，Takumi 會**依內容自動撐高畫布**（auto viewport）。

> [!TIP]
> **建議組合：固定 `width` + `height=None`。** 僅在需要固定尺寸畫布或裁切效果時，才傳入具體的 `height`。

> [!NOTE]
> `width` / `height` 任一在技術上皆可傳 `None` 讓其依版面推斷（如節點自身已宣告尺寸時）；兩者都給定時，輸出尺寸為確定值。

---

## 字型

### 內建字型

| 字型 | family | 類別 |
|------|--------|------|
| Noto Sans SC | `Noto Sans SC` | sans-serif |
| Roboto | `Roboto` | sans-serif |
| Roboto Italic | `Roboto` | sans-serif（italic） |
| Source Code Pro | `Source Code Pro` | monospace |
| Source Code Pro Italic | `Source Code Pro` | monospace（italic） |

模組屬性：

| 屬性 | 說明 |
|------|------|
| `takumi.fonts` | 內建字型檔案名稱清單 |
| `takumi.families` | 已註冊的字型 family 清單 |

### 自動注入

`sdk.Takumi` 上的全部渲染、測量、SVG、動畫、範本方法會自動注入 `takumi.families` 作為字型後備堆疊。若直接呼叫 `takumi.renderer`（原生實例）或透過 `create_renderer()` 建立的獨立實例，則需手動傳入 `font_families=takumi.families`。

### 自訂字型

```python
from takumi_py import FontResource

families = takumi.renderer.register_font(
    FontResource(
        font_bytes,
        name="MyFont",
        weight=400,
        style="normal",
        generic_family="sans-serif",
    )
)
```

`register_font` 回傳註冊的 family 名稱清單，可在後續渲染時作為 `font_families` 傳入。

---

## 渲染器實例

### 原生 Renderer

`takumi.renderer` 是原始的 `takumi_py.Renderer` 實例。直接呼叫時需手動傳入 `font_families`：

```python
png = takumi.renderer.render_html(
    "<div>你好</div>",
    font_families=takumi.families,
    lang="zh-CN",
)
```

### 獨立 Renderer

需要隔離字型 / 圖片 / 資源快取時（長生命週期程序、多租戶情境），可建立獨立的 `Renderer`，內建字型會自動註冊：

```python
renderer = takumi.create_renderer(cache_max_bytes=64 * 1024 * 1024)

png = renderer.render_html(
    "<div>獨立 Renderer</div>",
    font_families=takumi.families,
    width=800,
    height=None,
    lang="zh-CN",
)
```

`create_renderer()` 接受 `takumi_py.Renderer` 的建構參數：

| 參數 | 類型 | 預設值 | 說明 |
|------|------|--------|------|
| `load_default_fonts` | `bool` | `False` | 是否載入 takumi-py 自帶字型（內建字型始終載入） |
| `fonts` | `list[FontResource]` | `None` | 額外註冊的自訂字型 |
| `cache_max_bytes` | `int \| None` | `None` | 資源快取上限（位元組）；`0` 停用 |
| `persistent_images` | `list` | `None` | 持久化圖片資源 |

> 獨立實例不經過模組代理，因此若要保留統一的內建字型後備堆疊，需明確傳入 `font_families=takumi.families`。若明確傳入 `font_families`，模組會尊重呼叫方設定，不再注入預設後備堆疊；`RenderOptions(font_families=...)` 同樣有效。

---

## 傳送渲染結果

渲染得到的圖片為 `bytes`，可透過事件回覆直接傳送：

```python
from ErisPulse import sdk

takumi = sdk.Takumi
png = takumi.render_html("<div>hello</div>", lang="zh-CN")

# 方式一：以 Image 方法回覆
await event.reply(png, method="Image")

# 方式二：透過 OneBot12 訊息段回覆
from ErisPulse.Core.Event import MessageBuilder
await event.reply_ob12(
    MessageBuilder().image(png).build()
)
```

> 不同平台對圖片的封裝由轉接器統一處理。詳見 [MessageBuilder 詳解](../advanced/message-builder.md) 與 [傳送方法規範](../standards/send-method-spec.md)。

---

## 設定

```toml
[Takumi]
enabled = true
```

---



======
平台特性指南
======


### 平台特性总览

# ErisPulse PlatformFeatures 文件

> 基線協議：[OneBot12](https://12.onebot.dev/)  
> 
> 本文檔為**平台特定功能指南**，包含：
> - 各適配器支援的Send方法鏈式呼叫範例
> - 平台特有的事件/訊息格式說明
> 
> 通用使用方法請參考：
> - [基礎概念](../getting-started/basic-concepts.md)
> - [事件轉換標準](../standards/event-conversion.md)  
> - [API回應規範](../standards/api-response.md)

---

## 平台特定功能

此部分由各适配器开发者维护，用于说明该适配器与 OneBot12 标準的差異和擴展功能。請參考以下各平台的詳細文件：

- [維護說明](maintain-notes.md)

- [雲湖平台特性](yunhu.md)
- [雲湖使用者平台特性](yunhu_user.md)
- [Oopz平台特性](oopz.md)
- [Telegram平台特性](telegram.md)
- [OneBot11平台特性](onebot11.md)
- [OneBot12平台特性](onebot12.md)
- [SnowLuma平台特性](snowluma.md)
- [郵件平台特性](email.md)
- [Kook(開黑啦)平台特性](kook.md)
- [Matrix平台特性](matrix.md)
- [企業微信平台特性](wecom.md)
- [Bilibili 平台特性](bilibili.md)
- [Minecraft 平台特性](minecraft.md)
- [QQ官方機器人平台特性](qqbot.md)
- [花楓咖啡館](ideaura.md)
- [Discord](discord.md)
- [Webhook協定橋](webhook.md)
- [微信公眾號](wechatmp.md)
- [微信ClawBot](wechatclaw.md)
- [Sandbox 沙盒](sandbox.md)
- [Terminal 終端](terminal.md)

---

## 通用介面

### Send 鏈式呼叫
所有適配器都支援以下標準呼叫方式：

> **注意：** 文件中的 `{AdapterName}` 需替換為實際適配器名稱（如 `yunhu`、`telegram`、`onebot11`、`email` 等）。

1. 指定類型和ID: `To(type,id).Func()`
   ```python
   # 獲取適配器實例
   my_adapter = adapter.get("{AdapterName}")
   
   # 發送訊息
   await my_adapter.Send.To("user", "U1001").Text("Hello")
   
   # 例如：
   yunhu = adapter.get("yunhu")
   await yunhu.Send.To("user", "U1001").Text("Hello")
   ```
2. 僅指定ID: `To(id).Func()`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.To("U1001").Text("Hello")
   
   # 例如：
   telegram = adapter.get("telegram")
   await telegram.Send.To("U1001").Text("Hello")
   ```
3. 指定發送帳號: `Using(account_id)`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.Using("bot1").To("U1001").Text("Hello")
   
   # 例如：
   onebot11 = adapter.get("onebot11")
   await onebot11.Send.Using("bot1").To("U1001").Text("Hello")
   ```
4. 直接呼叫: `Func()`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.Text("廣播訊息")
   
   # 例如：
   email = adapter.get("email")
   await email.Send.Text("廣播訊息")
   ```

#### 異步發送與結果處理

Send DSL 的方法返回 `asyncio.Task` 對象，這意味著您可以選擇是否立即等待結果：

```python
# 獲取適配器實例
my_adapter = adapter.get("{AdapterName}")

# 不等待結果，訊息在背景發送
task = my_adapter.Send.To("user", "123").Text("Hello")

# 如果需要獲取發送結果，稍後可以等待
result = await task
```

#### 發送規則裝飾器

在實際開發中，經常需要：發送成功後才執行後續邏輯、失敗自動重試、超時取消、發送進度監控等。Send DSL 內建了一套發送規則裝飾器，透過鏈式方法附加規則：

| 方法 | 說明 |
|--------|------|
| `.Hook(callback)` | 發送成功後執行的回調（可多次呼叫） |
| `.Retry(times=1)` | 失敗自動重試 N 次（含首次共 N+1 次） |
| `.Timeout(seconds)` | 單次發送超時，超時取消（可與 Retry 叠加） |
| `.Defer(seconds)` | 延遲發送（進程內定時，不持久化） |
| `.OnProgress(callback)` | 各階段進度回調，傳入 SendContext |
| `.OnError(callback)` | 最終失敗時的錯誤回調（僅觸發一次） |

```python
yunhu = adapter.get("yunhu")

# 發送成功後才扣積分
await (yunhu.Send.To("user", "123")
       .Hook(lambda r: deduct_points("123"))
       .Text("消費成功"))

# 失敗重試 + 超時取消 + 進度監控
def on_progress(ctx):
    print(f"階段: {ctx.stage}, 嘗試: {ctx.attempt + 1}/{ctx.max_attempts}")

task = (yunhu.Send.To("user", "123")
        .Retry(3)              # 最多重試 3 次
        .Timeout(10)           # 每次超時 10 秒
        .OnProgress(on_progress)
        .OnError(lambda ctx: notify_admin(ctx.error))
        .Text("重要通知"))
```

規則方法返回 `self`，必須放在發送方法（Text/Image 等）之前呼叫。`SendContext` 包含 `stage`（pending/sending/retrying/success/failed/timeout）、`attempt`、`elapsed`、`error`、`result` 等欄位，便於監控。

#### 批量建構模式（Build）

一條鏈路中建構多個發送方法，最後統一執行。適用於「一口氣發多條訊息」的場景：

```python
yunhu = adapter.get("yunhu")

# 建構多條訊息，統一發送
results = await (yunhu.Send.To("user", "123")
                .Build()                     # 進入建構模式
                .Text("通知一")
                .Image("pic.jpg")
                .Text("通知二")
                .send_all())                 # 統一執行
# results = [Text結果, Image結果, Text結果]
```

`.send_all()` 默認**並行**執行（併發發送，效率高）。需要保證訊息到達順序時呼叫 `.Sequential()` 串行執行：

```python
# 串行執行（保證順序）+ 失敗重試
await (yunhu.Send.To("group", "456")
       .Build()
       .Sequential()                # 按順序依次發送
       .Retry(2)                     # 失敗的條目各自重試
       .Text("第一條").Text("第二條")
       .send_all())
```

批量執行採用**失敗繼續**策略：某條失敗不會中斷其他條，失敗的條目自動重試。批量也支援整批的 `Hook`（全部成功後觸發）、`OnError`（有失敗時觸發）、`OnProgress`（進度回調）。

> 更詳細的規則與批量建構說明請參考 [SendDSL 詳解](../developer-guide/adapters/send-dsl.md)。

### 事件監聽
有三種事件監聽方式：

1. 平台原生事件監聽：
   ```python
   from ErisPulse.Core import adapter, logger
   
   @adapter.on("event_type", raw=True, platform="{AdapterName}")
   async def handler(data):
       logger.info(f"收到{AdapterName}原生事件: {data}")
   ```

2. OneBot12標準事件監聽：
   ```python
   from ErisPulse.Core import adapter, logger

   # 監聽OneBot12標準事件
   @adapter.on("event_type")
   async def handler(data):
       logger.info(f"收到標準事件: {data}")

   # 監聽特定平台的標準事件
   @adapter.on("event_type", platform="{AdapterName}")
   async def handler(data):
       logger.info(f"收到{AdapterName}標準事件: {data}")
   ```

3. Event模組監聽：
    `Event`的事件基於 `adapter.on()` 函數，因此`Event`提供的事件格式是一個OneBot12標準事件

    ```python
    from ErisPulse.Core.Event import message, notice, request, command

    message.on_message()(message_handler)
    notice.on_notice()(notice_handler)
    request.on_request()(request_handler)
    command("hello", help="發送問候訊息", usage="hello")(command_handler)

    async def message_handler(event):
        logger.info(f"收到訊息: {event}")
    async def notice_handler(event):
        logger.info(f"收到通知: {event}")
    async def request_handler(event):
        logger.info(f"收到請求: {event}")
    async def command_handler(event):
        logger.info(f"收到命令: {event}")
    ```

其中，最推薦的是使用 `Event` 模組進行事件處理，因為 `Event` 模組提供了豐富的事件類型，以及豐富的事件處理方法。

## 標準格式  
為方便參考，這裡給出了簡單的事件格式，如果需要詳細資訊，請參考上方的連結。  

> **注意：** 以下格式為基礎 OneBot12 標準格式，各適配器可能在此基礎上有擴展欄位。具體請參考各適配器的特定功能說明。  

### 標準事件格式  
所有適配器必須實現的事件轉換格式：  
```json
{
  "id": "event_123",
  "time": 1752241220,
  "type": "message",
  "detail_type": "group",
  "platform": "example_platform",
  "self": {"platform": "example_platform", "user_id": "bot_123"},
  "message_id": "msg_abc",
  "message": [
    {"type": "text", "data": {"text": "你好"}}
  ],
  "alt_message": "你好",
  "user_id": "user_456",
  "user_nickname": "ExampleUser",
  "group_id": "group_789"
}
```

### 標準回應格式  
#### 消息發送成功  
```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "message_id": "1234",
    "time": 1632847927.599013
  },
  "message_id": "1234",
  "message": "",
  "echo": "1234",
  "{platform}_raw": {...}
}
```

#### 消息發送失敗  
```json
{
  "status": "failed",
  "retcode": 10003,
  "data": null,
  "message_id": "",
  "message": "缺少必要參數",
  "echo": "1234",
  "{platform}_raw": {...}
}
```  

---

## 參考連結
ErisPulse 項目：
- [主程式庫](https://github.com/ErisPulse/ErisPulse/)
- [Yunhu 適配器程式庫](https://github.com/ErisPulse/ErisPulse-YunhuAdapter)
- [Telegram 適配器程式庫](https://github.com/ErisPulse/ErisPulse-TelegramAdapter)
- [OneBot 適配器程式庫](https://github.com/ErisPulse/ErisPulse-OneBotAdapter)

相關官方文件：
- [OneBot V11 協定文件](https://github.com/botuniverse/onebot-11)
- [Telegram Bot API 官方文件](https://core.telegram.org/bots/api)
- [雲湖官方文件](https://www.yhchat.com/document/1-3)

## 參與貢獻

我們歡迎更多開發者參與編寫和維護適配器文件！請按照以下步驟提交貢獻：

1. Fork [ErisPuls](https://github.com/ErisPulse/ErisPulse) 倉庫。
2. 在 `docs/platform-features/` 目錄下建立一個 Markdown 檔案，並以 `<平台名稱>.md` 命名。
3. 在本 `README.md` 檔案中新增您貢獻的適配器連結以及相關官方文件。
4. 提交 Pull Request。

感謝您的支持！



### OneBot11 适配

# OneBot11平台特性文件

OneBot11Adapter 是基於 OneBot V11 協定構建的適配器。

---

## 文件資訊

- 對應模組版本： 4.6.2
- 維護者： ErisPulse
- 最後更新： 2026-11-10

## 基本資訊

- 平台簡介：OneBot 是一個聊天機器人應用介面標準
- 適配器名稱：OneBotAdapter
- 支援的協定/API版本：OneBot V11
- 多帳戶支援：預設多帳戶架構，支援同時配置和執行多個 OneBot 帳戶
- 配置鍵名：`OneBotAdapter`

## v5 範式更新（4.3.0 起）

本適配器已完成 v5 範式對齊（增量升級，API 相容）：

- **BaseConverter 繼承**：轉換器公共欄位（id/time/platform/self/raw）由框架 build_base_event 構建，按 OB11 欄位名稱（echo/time/self_id）覆蓋
- **spawn_background 任務歸屬**：Client 模式連線任務改用 Runtime.spawn_background（owner 歸屬，shutdown 自動回收）
- **框架軟依賴**：安裝適配器不再宣告 ErisPulse 硬依賴，避免 pip 解析時調整框架版本；執行時偵測 ErisPulse>=2.7.1 並在版本過低時輸出日誌提示
- **啟動版本日誌**：初始化時輸出 OneBotAdapter vX.Y.Z 已載入

已有能力（4.2.0 起支援）：多帳戶、Api DSL 標準動作映射（get_self_info→get_login_info 等）、Request DSL（好友/群組請求審核：event.approve() / event.reject()）、EventMixin、i18n。

4.3.1 起請求事件處理按規範實現，詳見下文[標準化對齊](#標準化對齊)章節。

---

## 標準Api動作（Api DSL）

適配器將 OneBot12 標準動作名稱自動映射到 OB11 動作名稱，模組可跨平台統一呼叫：

| OB12 標準動作 | OB11 動作 | 說明 |
|--------------|-----------|------|
| get_self_info | get_login_info | 欄位標準化 user_id/user_name/user_displayname |
| get_user_info | get_stranger_info | 欄位標準化 |
| delete_message | delete_msg | 撤回訊息 |
| leave_group | set_group_leave | 退出群組 |
| get_friend_list | get_friend_list | 動作名稱一致，預設透傳 |
| get_group_info | get_group_info | 動作名稱一致，預設透傳 |
| upload_file | upload_group_file / upload_private_file | 擴充 group_id/user_id 可選參數，filetype 自動偵測類型路由 |

### 基本用法

```python
from ErisPulse import sdk
onebot = sdk.adapter.get("onebot11")

# 取得機器人資訊
result = await onebot.Api.get_self_info()
print(result["data"]["user_id"], result["data"]["user_name"])

# 撤回訊息
await onebot.Api.delete_message(message_id=123456)

# 上傳群組檔案（filetype 自動偵測類型路由到 upload_group_file）
result = await onebot.Api.upload_file(group_id=123456, file="/path/to/file.zip")

# 指定帳戶（多帳戶）
result = await onebot.Api.Using("main").get_self_info()

# 未映射的 OB11 動作透過 call() 逃生艙呼叫（NapCat/Lagrange 等擴充通用）
result = await onebot.Api.call("send_poke", group_id=123, user_id=456)
```

### OB11 協定擴充（NapCat/go-cqhttp/SnowLuma 通用）

高頻擴充動作已封裝為型別化方法（`OB11ExtensionApi` mixin），支援 IDE 補全：

```python
await onebot.Api.send_poke(user_id=789, group_id=123456)
await onebot.Api.set_msg_emoji_like(message_id=123, emoji_id="76")
await onebot.Api.mark_msg_as_read(group_id=123456)
result = await onebot.Api.get_group_msg_history(group_id=123456, count=20)
await onebot.Api.set_essence_msg(message_id=123)
result = await onebot.Api.ocr_image(image="https://example.com/img.png")
```

> 擴充動作直接用 OB11 動作名稱，不加平台前綴。少數未封裝的動作用 `Api.call("action_name", ...)` 呼叫。

### Send 查詢方法（已棄用）

以下 Send 方法仍可用但已標註棄用，推薦使用 Api DSL 替代：

| Send 方法（棄用） | Api DSL 替代 |
|------------------|-------------|
| `Send.GetLoginInfo()` | `Api.get_self_info()` |
| `Send.GetFriendList()` | `Api.get_friend_list()` |
| `Send.GetGroupInfo()` | `Api.get_group_info(group_id)` |
| `Send.GetGroupList()` | `Api.get_group_list()` |
| `Send.GetGroupMemberInfo(uid)` | `Api.get_group_member_info(gid, uid)` |
| `Send.GetGroupMemberList()` | `Api.get_group_member_list(gid)` |
| `Send.GetMsg(mid)` | `Api.call("get_msg", message_id=mid)` |
| `Send.GetForwardMsg(id)` | `Api.call("get_forward_msg", id=id)` |

## 標準化對齊

本節說明適配器與 ErisPulse 標準化規範對齊的行為。規範詳情參見 SDK 文件《請求操作規範》（`docs/zh-TW/standards/request-action-spec.md`）與《API 回應規範》（`docs/zh-TW/standards/api-response.md`）。

### 請求事件處理（4.3.1 起）

適配器按請求操作規範實現請求事件的接收與回應：

- **上下文留存**：事件入口將 `request_id` 映射到 `{request_type, sub_type, group_id, account, ts}` 並快取（TTL 3600 秒、上限 512 條，請求處理成功後清理），供後續 `accept()`/`reject()` 路由使用
- **端點路由優先順序**：`accept()`/`reject()` 的 kwargs 顯式傳參（`request_type`/`sub_type`/`group_id` 為保留名）> 事件留存上下文 > 回退好友端點（`set_friend_add_request`）並輸出 WARNING
- **群組邀請/加群請求**：`request_type == "group"` 時正確路由到 `set_group_add_request`（加群 `sub_type="add"`、邀請 `sub_type="invite"`）
- **棄用說明**：4.3.1 之前透過私有參數 `_request_type` 指定請求類型的方式已棄用，傳入會被忽略

### call_api 錯誤處理

- 帳戶未連線或連線已關閉時，`call_api` 不再拋出 `ConnectionError`，而是回傳標準失敗回應（`status="failed"`、`retcode=33001`）
- API 呼叫逾時同樣回傳標準失敗回應（`retcode=33001`）

### 帳戶欄位雙相容

- `call_api` 同時接受標準欄位 `account_id` 與舊欄位名稱 `_account_id`（標準名稱優先）；框架 ApiDSL 自動適配，模組程式碼推薦使用 `account_id`
- Send DSL 全方法讀取 `send_context`：事件鏈內自動使用目前事件來源帳戶，顯式 `Using()` 指定的帳戶優先

### 錯誤碼規範

| retcode | 含義 | 觸發情境 |
|---------|------|----------|
| 0 | 成功 | 動作執行成功 |
| 33001 | 網路錯誤 | 帳戶未連線、連線已關閉、API 呼叫逾時 |
| 10002 | 不支援的動作 | 呼叫未實現的動作 |
| 10003 | 參數錯誤 | 缺少必要參數 |

> 平台原始回應資料保留在 `onebot11_raw` 欄位。

---

## 支援的訊息發送類型

所有發送方法均透過鏈式語法實現，例如：
```python
from ErisPulse.Core import adapter
onebot = adapter.get("onebot11")

# 使用預設帳戶發送
await onebot.Send.To("group", group_id).Text("Hello World!")

# 指定特定帳戶發送
await onebot.Send.Using("main").To("group", group_id).Text("來自主帳戶的訊息")

# 鏈式修飾：@使用者 + 回覆
await onebot.Send.To("group", group_id).At(123456).Reply(msg_id).Text("回覆訊息")

# @全體成員
await onebot.Send.To("group", group_id).AtAll().Text("公告訊息")
```

### 基礎發送方法

- `.Text(text: str)`：發送純文字訊息。
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：發送圖片（支援 URL、Base64 或 bytes）。
- `.Voice(file: Union[str, bytes], filename: str = "voice.amr")`：發送語音訊息。
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：發送影片訊息。
- `.Face(id: Union[str, int])`：發送 QQ 表情。
- `.File(file: Union[str, bytes], filename: str = "file.dat")`：發送檔案（自動判斷類型）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：發送 OneBot12 格式訊息（自動轉換為 OB11）。
- `.Recall(message_id: Union[str, int])`：撤回訊息。

### 群組操作方法

以下方法需透過 `To("group", group_id)` 指定目標群組，使用群組上下文執行操作：

- `.Kick(user_id, reject_add_request=False)`：踢出群組成員。
- `.Ban(user_id, duration=1800)`：禁言群組成員（秒），0 表示解禁。
- `.WholeBan(enable=True)`：開啟/關閉全員禁言。
- `.SetAdmin(user_id, enable=True)`：設定/取消群組管理員。
- `.SetCard(user_id, card="")`：設定群名片。
- `.SetGroupName(name)`：修改群組名稱。
- `.Leave(is_dismiss=False)`：退群（群主可解散）。
- `.SetTitle(user_id, title="")`：設定群組頭銜。
- `.SetPortrait(file)`：設定群組頭像。

### 查詢方法

- `.GetMsg(message_id)`：取得訊息內容。
- `.GetForwardMsg(id)`：取得合併轉發訊息。
- `.GetLoginInfo()`：取得目前登入帳號資訊。
- `.GetFriendList()`：取得好友列表。
- `.GetGroupInfo()`：取得群組資訊（需 `To("group", group_id)`）。
- `.GetGroupList()`：取得群組列表。
- `.GetGroupMemberInfo(user_id)`：取得群組成員資訊（需 `To("group", group_id)`）。
- `.GetGroupMemberList()`：取得群組成員列表（需 `To("group", group_id)`）。

### 好友操作方法

- `.Like(user_id, times=1)`：發送好友讚（最大 10 次）。

### 鏈式修飾方法（可組合使用）

鏈式修飾方法回傳 `self`，支援鏈式呼叫，必須在最終發送方法前呼叫：

- `.At(user_id: Union[str, int], name: str = None)`：@指定使用者（可多次呼叫）。
- `.AtAll()`：@全體成員。
- `.Reply(message_id: Union[str, int])`：回覆指定訊息。

### 鏈式呼叫範例

```python
# 基礎發送
await onebot.Send.To("group", 123456).Text("Hello")

# @單個使用者
await onebot.Send.To("group", 123456).At(789012).Text("你好")

# @多個使用者
await onebot.Send.To("group", 123456).At(111).At(222).At(333).Text("大家好")

# 發送 OneBot12 格式訊息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await onebot.Send.To("group", 123456).Raw_ob12(ob12_msg)

# 點讚
await onebot.Send.Like(123456, times=10)

# 禁言群組成員
await onebot.Send.To("group", 123456).Ban(789012, duration=3600)

# 解禁
await onebot.Send.To("group", 123456).Ban(789012, duration=0)

# 踢人
await onebot.Send.To("group", 123456).Kick(789012)

# 設定群組管理員
await onebot.Send.To("group", 123456).SetAdmin(789012)

# 修改群組名稱
await onebot.Send.To("group", 123456).SetGroupName("新群組名稱")

# 取得群組資訊
result = await onebot.Send.To("group", 123456).GetGroupInfo()

# 指定帳戶操作
await onebot.Send.Using("main").To("group", 123456).Ban(789012)
```

### 不支援的類型處理

如果呼叫未定義的發送方法，適配器會回傳文字提示：
```python
# 呼叫不存在的方法
await onebot.Send.To("group", 123456).SomeUnsupportedMethod(arg1, arg2)
# 實際發送： “[不支援的發送類型] 方法名稱： SomeUnsupportedMethod, 參數： [...]"
```

## 請求操作（Request DSL）

適配器提供請求操作 DSL，用於處理好友請求和群組請求（加群/邀請）的同意/拒絕操作。

### Event 快捷方法

請求事件支援 `event.approve()` 和 `event.reject()` 快捷方法，內部自動呼叫 Request DSL：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    comment = event.get("comment", "")

    if comment == "passphrase":
        await event.approve()
    else:
        await event.reject()

@request.on_group_request()
async def handle_group_request(event):
    group_id = event.get("group_id")
    await event.approve()
```

### 手動呼叫 Request DSL

```python
# 同意請求
await onebot.Request("flag_string").accept()

# 拒絕請求
await onebot.Request("flag_string").reject()

# 指定帳戶操作
await onebot.Request("flag_string").Using("main").accept()
```

### 完整範例

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    comment = event.get("comment", "")

    # 方式一：使用 Event 快捷方法
    if comment == "passphrase":
        await event.approve()
    else:
        await event.reject()

    # 方式二：使用 Request DSL
    flag = event.get("flag")
    if comment == "passphrase":
        await onebot.Request(flag).accept()
    else:
        await onebot.Request(flag).reject()
```

### 請求操作回傳值

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "",
    "message": ""
}
```

## 事件類型映射

### 標準 OB12 映射

| OB11 原始類型 | 轉換後 detail_type | 說明 |
|--------------|-------------------|------|
| message_type: private | `private` | 私聊訊息 |
| message_type: group | `group` | 群聊訊息 |
| request_type: friend | `friend` | 好友請求 |
| request_type: group | `group` | 群組請求 |
| meta_event_type: heartbeat | `heartbeat` | 心跳 |
| notice_type: group_upload | `group_file_upload` | 群組檔案上傳 |
| notice_type: group_admin | `group_admin_change` | 群組管理員變動 |
| notice_type: group_increase | `group_member_increase` | 群組成員增加 |
| notice_type: group_decrease | `group_member_decrease` | 群組成員減少 |
| notice_type: group_ban | `group_ban` | 群組禁言 |
| notice_type: friend_add | `friend_increase` | 好友新增 |
| notice_type: friend_delete | `friend_decrease` | 好友刪除 |
| notice_type: group_recall / friend_recall | `message_recall` | 訊息撤回 |

### 平台特有事件（onebot11_ 前綴）

| OB11 原始類型 | 轉換後 detail_type | 說明 |
|--------------|-------------------|------|
| meta_event_type: lifecycle | `onebot11_lifecycle` | OneBot 實現生命週期 |
| notify + sub_type: honor | `onebot11_honor` | 群組榮譽變更 |
| notify + sub_type: poke | `onebot11_poke` | 戳一戳 |
| notify + sub_type: lucky_king | `onebot11_lucky_king` | 群組紅包運氣王 |
| CQ 碼未知類型 | 訊息段 `onebot11_{type}` | 未識別的 CQ 碼 |

### 事件範例

```json
// 好友請求
{
  "type": "request",
  "detail_type": "friend",
  "user_id": "789012",
  "comment": "請加好友",
  "request_id": "flag_abc123",
  "flag": "flag_abc123"
}

// 心跳
{
  "type": "meta_event",
  "detail_type": "heartbeat",
  "interval": 5000,
  "status": {...}
}

// 生命週期（平台特有）
{
  "type": "meta_event",
  "detail_type": "onebot11_lifecycle",
  "sub_type": "enable"
}

// 戳一戳（平台特有）
{
  "type": "notice",
  "detail_type": "onebot11_poke",
  "group_id": "123456",
  "user_id": "789012",
  "target_id": "345678"
}

// 群組紅包運氣王（平台特有）
{
  "type": "notice",
  "detail_type": "onebot11_lucky_king",
  "group_id": "123456",
  "user_id": "789012",
  "target_id": "345678"
}

// 榮譽變更（平台特有）
{
  "type": "notice",
  "detail_type": "onebot11_honor",
  "group_id": "123456",
  "user_id": "789012",
  "honor_type": "talkative"
}

// CQ 碼擴充訊息段
{
  "type": "message",
  "message": [
    {"type": "onebot11_shake", "data": {}}
  ]
}
```

### 擴充欄位說明

- 所有特有欄位均以 `onebot11_` 前綴標識
- 保留原始事件資料在 `onebot11_raw` 欄位
- 保留原始事件類型在 `onebot11_raw_type` 欄位
- 訊息內容中的 CQ 碼會轉換為相應的訊息段（標準類型無前綴，未知類型加 `onebot11_` 前綴）
- 回覆訊息會新增 `reply` 類型的訊息段
- @訊息會新增 `mention` 類型的訊息段

## 事件擴充方法

OneBot11 適配器為事件物件註冊了以下平台專有方法，可在事件處理器中直接呼叫：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    raw_event = event.get_raw_event()
    raw_self_id = event.get_raw_self_id()
    sender_info = event.get_sender_info()
    sender_role = event.get_sender_role()
```

### 方法列表

| 方法 | 回傳類型 | 說明 |
|------|----------|------|
| `get_raw_event()` | `dict` | 取得 OneBot11 完整原始事件資料 |
| `get_raw_self_id()` | `str` | 取得原始 self_id（Bot 的 QQ 號碼） |
| `get_sender_info()` | `dict` | 取得完整的發送者資訊（包含 nickname、role、level 等） |
| `get_sender_role()` | `str` | 取得發送者在群組內的角色（owner/admin/member） |
| `get_sender_level()` | `int` | 取得發送者等級 |
| `get_sender_title()` | `str` | 取得發送者群組頭銜 |
| `is_system_message()` | `bool` | 判斷是否為系統訊息（sub_type == "system"） |

### 使用範例

```python
from ErisPulse.Core.Event import message, command

@message.on_group_message()
async def handle_group(event):
    role = event.get_sender_role()
    if role == "admin" or role == "owner":
        await event.reply("管理員好！")

    title = event.get_sender_title()
    if title:
        await event.reply(f"你的頭銜是： {title}")

@command("whoami")
async def whoami(event):
    info = event.get_sender_info()
    nickname = info.get("nickname", "未知")
    level = event.get_sender_level()
    await event.reply(f"暱稱： {nickname}, 等級： {level}")
```

## 配置選項

OneBot11 適配器採用多帳戶架構，每個帳戶獨立配置。配置鍵名為 `OneBotAdapter`。

### 帳戶配置欄位

| 欄位 | 類型 | 必填 | 預設值 | 說明 |
|------|------|------|--------|------|
| `bot_id` | `str` | 是 | `""` | 機器人 QQ 號碼，用於標識帳戶 |
| `mode` | `str` | 否 | `"server"` | 執行模式：`"server"`（被動監聽）或 `"client"`（主動連線） |
| `url` | `str` | 否 | `"ws://127.0.0.1:3001"` | Client 模式的 WebSocket 位址 |
| `token` | `str` | 否 | `""` | 認證 Token（Client 模式連線 Token / Server 模式驗證 Token） |
| `server_path` | `str` | 否 | `"/"` | Server 模式的 WebSocket 路徑 |
| `enabled` | `bool` | 否 | `true` | 是否啟用該帳戶 |
| `name` | `str` | 否 | `""` | 帳戶備註名稱 |

### 內建預設值

- 重連間隔：30秒
- API呼叫逾時：30秒

### 配置範例

```toml
[OneBotAdapter.accounts.main]
bot_id = "123456789"
mode = "server"
server_path = "/onebot-main"
token = "main_token"
enabled = true

[OneBotAdapter.accounts.backup]
bot_id = "987654321"
mode = "client"
url = "ws://127.0.0.1:3002"
token = "backup_token"
enabled = true

[OneBotAdapter.accounts.test]
bot_id = "111222333"
mode = "client"
url = "ws://127.0.0.1:3003"
enabled = false
```

### 預設配置

如果未配置任何帳戶，適配器會自動建立：
```toml
[OneBotAdapter.accounts.default]
bot_id = ""
mode = "server"
server_path = "/"
enabled = true
```

## 發送方法回傳值

所有發送方法均回傳一個 Task 物件，可以直接 await 取得發送結果。回傳結果遵循 ErisPulse 適配器標準化回傳規範：

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "123456",
    "message": "",
    "onebot11_raw": {...}
}
```

### 多帳戶發送語法

```python
# 帳戶選擇方法
await onebot.Send.Using("main").To("group", 123456).Text("主帳戶訊息")
await onebot.Send.Using("backup").To("group", 123456).Image("http://example.com/image.jpg")

# 透過 bot_id 選擇帳戶
await onebot.Send.Using("123456789").To("group", 123456).Text("透過QQ號碼選擇")

# API呼叫方式
await onebot.call_api("send_msg", account_id="main", group_id=123456, message="Hello")
```

### 帳戶解析優先順序

`call_api` 和 `Using()` 中 `account_id` 參數的解析優先順序：
1. 精確匹配帳戶名稱
2. 匹配 `bot_id` 欄位
3. 匹配帳戶的任意 `str` 類型欄位
4. 回退到第一個已啟用的帳戶

## 非同步處理機制

OneBot11 適配器採用非同步非阻塞設計，確保：
1. 訊息發送不會阻塞事件處理循環
2. 多個並行發送操作可以同時進行
3. API 回應能夠及時處理
4. WebSocket 連線保持活躍狀態
5. 多帳戶並行處理，每個帳戶獨立執行

## 錯誤處理

適配器提供完善的錯誤處理機制：
1. 網路連線異常自動重連（支援每個帳戶獨立重連，間隔30秒）
2. API 呼叫逾時處理（固定30秒逾時，逾時回傳 `retcode=33001` 標準失敗回應）
3. 帳戶未連線/連線已關閉時 `call_api` 回傳 `retcode=33001` 標準失敗回應，不再拋出 `ConnectionError`
4. 連線失敗時自動按間隔重試

## 事件處理增強

多帳戶模式下，所有事件都會自動新增帳戶資訊：
```python
{
    "type": "message",
    "detail_type": "private",
    "self": {"user_id": "123456789", "platform": "onebot11"},
    "platform": "onebot11",
    // ... 其他事件欄位
}
```

適配器自動維護 `self_id → account_name` 映射，`event.reply()` 無需手動指定帳戶即可正確路由到來源帳戶。

## 管理介面

```python
# 取得所有帳戶資訊
accounts = onebot.accounts

# 檢查帳戶連線狀態
connection_status = {
    account_id: connection is not None and not connection.closed
    for account_id, connection in onebot.connections.items()
}

# 動態啟用/停用帳戶（需要重新啟動適配器）
onebot.accounts["test"].enabled = False
```

## self_id 自動映射

適配器會自動建立 OneBot `self_id`（QQ號碼）到 `account_name` 的映射關係，用於事件回路由：

```python
# 適配器內部自動完成
# 當收到事件時，self.user_id 欄位填充為 bot_id
# 適配器自動記錄： self_id("123456789") → account_name("main")

# 因此 event.reply() 可以自動找到正確的帳戶發送訊息
@message.on_message()
async def handler(event):
    await event.reply("自動路由到正確的帳戶")
```



### OneBot12 适配

# OneBot12 平台特性文件

OneBot12Adapter 是基於 OneBot V12 協議所建構的適配器，作為 ErisPulse 框架的基準協議適配器。

---

## 文檔資訊

- 對應模組版本: 4.6.2
- 維護者: ErisPulse
- 協定版本: OneBot V12
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：OneBot V12 是一個通用的聊天機器人應用介面標準，是ErisPulse框架的基線協議
- 適配器名稱：OneBot12Adapter
- 支援的協議/API版本：OneBot V12
- 多帳戶支援：完全多帳戶架構，支援同時設定和運行多個OneBot12帳戶

## v5 範式更新（4.3.0）

本適配器已完成 v5 範式對齊（增量升級，API 相容）：

- **BaseConverter 繼承**：轉換器公共欄位（id/time/platform/self/raw）由框架 build_base_event 建構，按 OB11 欄位名（echo/time/self_id）覆蓋
- **spawn_background 任務歸屬**：Client 模式連線任務改用 Runtime.spawn_background（owner 歸屬，shutdown 自動回收）
- **框架軟依賴**：安裝適配器不再宣告 ErisPulse 硬依賴，避免 pip 解析時調整框架版本；執行時檢測 ErisPulse>=2.7.1 並在版本過低時記錄日誌提示
- **啟動版本日誌**：初始化時輸出 OneBot12Adapter vX.Y.Z 已載入

既有能力（4.2.0 起支援）：多帳戶、Api DSL 標準動作映射（get_self_info→get_login_info 等）、Request DSL（好友/群組請求審核：event.approve() / event.reject()）、EventMixin、i18n。

## 標準化對齊

本節說明適配器與 ErisPulse 標準化規範對齊的行為。規範詳情參見 SDK 文件《請求操作規範》（`docs/zh-TW/standards/request-action-spec.md`）與《API 回應規範》（`docs/zh-TW/standards/api-response.md`）。

### 請求事件與 Request DSL

- **request_id 保障**：請求事件透傳時保障頂層 `request_id` 欄位（優先原生 `request_id`，OB11 風格實作回退映射 `flag` 欄位；兩者皆無時不合成），供 Request DSL 使用
- **預設帳戶回退**：`Request` DSL（基於 `handle_quick_request` 動作）未顯式 `Using()` 指定帳戶時，回退使用請求事件的來源帳戶（`request_context`），確保事件鏈內 `event.approve()`/`event.reject()` 正確路由

### call_api 錯誤處理

- 帳戶未連線或連線已關閉時，`call_api` 不再拋出 `ConnectionError`，而是返回標準失敗回應（`status="failed"`、`retcode=33001`）
- API 呼叫逾時同樣返回標準失敗回應（`retcode=33001`）

### 帳戶欄位雙相容與 send_context

- `call_api` 同時接受標準欄位 `account_id` 與舊欄位名 `_account_id`（標準名優先）；框架 ApiDSL 自動適配，模組程式碼推薦使用 `account_id`
- `Send`/`Recall`/`Edit`/`Batch` 全方法讀取 `send_context`：事件鏈內自動使用當前事件來源帳戶，顯式 `Using()` 指定的帳戶優先

### 事件欄位注入

- 所有事件注入 `self.account_id`（來源帳戶名），多帳戶模式下事件可正確回路由到來源帳戶
- 所有事件必含 `onebot12_raw_type` 欄位（原始事件類型，符合事件轉換規範）
- 表情包/貼圖訊息段名為 `onebot12_sticker`（`.Sticker()` 方法內部發送該段）

### 錯誤碼規範

| retcode | 含義 | 觸發場景 |
|---------|------|----------|
| 0 | 成功 | 動作執行成功 |
| 33001 | 網路錯誤 | 帳戶未連線、連線已關閉、API 呼叫逾時 |
| 10002 | 不支援的動作 | 後端不支援的動作請求 |
| 10003 | 參數錯誤 | 缺少必要參數 |

> 後端返回的原始回應資料保留在 `onebot12_raw` 欄位。

---

## 標準 Api 動作（Api DSL）

OneBot12 後端原生支援所有 OB12 標準動作名，Api DSL 預設直接委派 call_api 透傳（無需映射）：

```python
from ErisPulse import sdk
ob12 = sdk.adapter.get("onebot12")

result = await ob12.Api.get_self_info()
result = await ob12.Api.get_friend_list()
await ob12.Api.delete_message(message_id="MSG_ID")

# 指定帳戶（多帳戶）
result = await ob12.Api.Using("main").get_self_info()

# 平台擴展動作
result = await ob12.Api.call("extend_action", param=1)
```

> 支援的動作以後端實作為準（NapCat/Lagrange/LLOneBot 等）；不支援的動作由後端回傳錯誤並透傳。

## 請求操作（Request DSL）

基於 OneBot12 標準的 handle_quick_request 動作，處理好友請求與加群邀請的同意/拒絕：

### Event 便捷方法

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    if event.get("platform") != "onebot12":
        return
    comment = event.get("comment", "")
    if comment == "passphrase":
        await event.approve()      # 同意
    else:
        await event.reject()       # 拒絕
```

### 手動呼叫 Request DSL

```python
await ob12.Request("request_flag").accept()
await ob12.Request("request_flag").reject()
await ob12.Request("request_flag").Using("main").accept()
```

---

## 支援的訊息發送類型

所有發送方法均透過鏈式語法實現，例如：

```python
from ErisPulse.Core import adapter
onebot12 = adapter.get("onebot12")

# 使用預設帳戶發送
await onebot12.Send.To("group", group_id).Text("Hello World!")

# 指定特定帳戶發送
await onebot12.Send.To("group", group_id).Account("main").Text("來自主帳戶的訊息")
```

### 大小寫不敏感呼叫

所有發送方法和鏈式修飾方法均支援大小寫不敏感呼叫，配接器會自動映射到正確的標準方法名稱：

```python
# 以下所有呼叫方式等價
await onebot12.Send.To("user", 123).Text("hello")
await onebot12.Send.To("user", 123).text("hello")
await onebot12.Send.To("user", 123).TEXT("hello")

# 鏈式修飾方法同樣支援
await onebot12.Send.To("group", 123).At(456).Text("hello")
await onebot12.Send.To("group", 123).at(456).TEXT("hello")
await onebot12.Send.To("group", 123).AT(456).text("hello")
```

### 不支援的方法呼叫

當呼叫不存在的方法時，配接器會回傳友善的文字提示，而不是拋出例外：

```python
# 呼叫不支援的方法
result = await onebot12.Send.To("user", 123).UnsupportedMethod("test")

# 回傳的結果是發送的文字訊息
# 訊息內容: [不支援的發送類型] 方法名稱: UnsupportedMethod, 參數: [args[0]: 'test']
```

### 基礎訊息類型

- `.Text(text: str)`：發送純文字訊息
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：發送圖片訊息（支援URL、Base64或bytes）
- `.Audio(file: Union[str, bytes], filename: str = "audio.ogg")`：發送音訊訊息
- `.Voice(file: Union[str, bytes], filename: str = "voice.ogg")`：發送語音訊息（Audio 的別名，相容 OneBot11）
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：發送影片訊息

### 鏈式修飾方法（回傳self支援鏈式呼叫）

- `.At(user_id: Union[str, int])`：@使用者（可多次呼叫）
- `.AtAll()`：@全體成員
- `.Reply(message_id: Union[str, int])`：回覆訊息

### 原始訊息發送

- `.Raw_ob12(message: Union[Dict, List[Dict]], **kwargs)`：發送OneBot12原始格式訊息（符合命名規範）

### 其他訊息類型

- `.Sticker(file_id: str)`：發送表情包/貼圖（`onebot12_sticker` 訊息段）
- `.Location(latitude: float, longitude: float, title: str = "", content: str = "")`：發送位置

### 管理功能

- `.Recall(message_id: Union[str, int])`：撤回訊息
- `.Edit(message_id: Union[str, int], content: Union[str, List[Dict]])`：編輯訊息
- `.Raw(message_segments: List[Dict])`：發送原生OneBot12訊息段
- `.Batch(target_ids: List[str], message: Union[str, List[Dict]], target_type: str = "user")`：批次發送訊息

## OneBot12 標準事件

OneBot12 適配器完全遵循 OneBot12 標準，事件格式無需轉換，直接提交到框架。

### 新增特性：原始事件類型欄位

符合 `standards/event-conversion.md` 規範，所有事件都會保留原始事件類型欄位 `onebot12_raw_type`：

```python
{
    "id": "event-id",
    "type": "message",              # 事件類型
    "onebot12_raw_type": "message", # 原始事件類型（與 type 相同）
    "detail_type": "private",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "message": [{"type": "text", "data": {"text": "Hello"}}],
    "alt_message": "Hello",
    "time": 1234567890
}
```

### 訊息事件 (Message Events)

```python
# 私聊訊息
{
    "id": "event-id",
    "type": "message",
    "onebot12_raw_type": "message",
    "detail_type": "private",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "message": [{"type": "text", "data": {"text": "Hello"}}],
    "alt_message": "Hello",
    "time": 1234567890
}

# 群聊訊息
{
    "id": "event-id",
    "type": "message",
    "onebot12_raw_type": "message",
    "detail_type": "group",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "group_id": "group-id",
    "message": [{"type": "text", "data": {"text": "Hello group"}}],
    "alt_message": "Hello group",
    "time": 1234567890
}
```

### 通知事件 (Notice Events)

```python
# 群成員增加
{
    "id": "event-id",
    "type": "notice",
    "onebot12_raw_type": "notice",
    "detail_type": "group_member_increase",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "operator_id": "operator-id",
    "sub_type": "approve",
    "time": 1234567890
}

# 群成員減少
{
    "id": "event-id",
    "type": "notice",
    "onebot12_raw_type": "notice",
    "detail_type": "group_member_decrease",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "operator_id": "operator-id",
    "sub_type": "leave",
    "time": 1234567890
}
```

### 請求事件 (Request Events)

```python
# 好友請求
{
    "id": "event-id",
    "type": "request",
    "onebot12_raw_type": "request",
    "detail_type": "friend",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "comment": "申請訊息",
    "request_id": "request-flag",
    "flag": "request-flag",
    "time": 1234567890
}

# 群邀請請求
{
    "id": "event-id",
    "type": "request",
    "onebot12_raw_type": "request",
    "detail_type": "group",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "comment": "申請訊息",
    "request_id": "request-flag",
    "flag": "request-flag",
    "sub_type": "invite",
    "time": 1234567890
}
```

### 元事件 (Meta Events)

```python
# 生命週期事件
{
    "id": "event-id",
    "type": "meta_event",
    "onebot12_raw_type": "meta_event",
    "detail_type": "lifecycle",
    "self": {"user_id": "bot-id"},
    "sub_type": "enable",
    "time": 1234567890
}

# 心跳事件
{
    "id": "event-id",
    "type": "meta_event",
    "onebot12_raw_type": "meta_event",
    "detail_type": "heartbeat",
    "self": {"user_id": "bot-id"},
    "interval": 5000,
    "status": {"online": true},
    "time": 1234567890
}
```

## 配置選項

### 帳戶配置

每個帳戶獨立配置以下選項：

- `mode`: 該帳戶的運行模式 ("server" 或 "client")
- `server_path`: Server模式下的WebSocket路徑
- `server_token`: Server模式下的認證Token（可選）
- `client_url`: Client模式下要連接的WebSocket地址
- `client_token`: Client模式下的認證Token（可選）
- `enabled`: 是否啟用該帳戶
- `platform`: 平台標識，預設為 "onebot12"
- `implementation`: 實現標識，如 "go-cqhttp"（可選）

### 配置範例

```toml
[OneBotv12_Adapter.accounts.main]
mode = "server"
server_path = "/onebot12-main"
server_token = "main_token"
enabled = true
platform = "onebot12"
implementation = "go-cqhttp"

[OneBotv12_Adapter.accounts.backup]
mode = "client"
client_url = "ws://127.0.0.1:3002"
client_token = "backup_token"
enabled = true
platform = "onebot12"
implementation = "shinonome"

[OneBotv12_Adapter.accounts.test]
mode = "client"
client_url = "ws://127.0.0.1:3003"
enabled = false
```

### 預設配置

如果未配置任何帳戶，適配器會自動建立：

```toml
[OneBotv12_Adapter.accounts.default]
mode = "server"
server_path = "/onebot12"
enabled = true
platform = "onebot12"
```

## 發送方法返回值

### 消息發送方法
所有消息發送方法（如 `.Text()`, `.Image()`, `.Raw_ob12()` 等）均返回一個 `asyncio.Task` 對象，可以直接 await 獲取發送結果：

```python
task = await onebot12.Send.To("group", 123456).Text("Hello")
```

### 鏈式修飾方法
所有鏈式修飾方法（如 `.At()`, `.AtAll()`, `.Reply()`）均返回 `self`，支援鏈式調用：

```python
# 組合使用多個修飾方法
await onebot12.Send.To("group", 123456).Reply("msg123").At(789).At(790).Text("文本")
```

## API 响應標準

適配器遵循 ErisPulse 標準化返回規範（`standards/api-response.md`）：

```python
# 成功響應
{
    "status": "ok",              # 必須：執行狀態
    "retcode": 0,                # 必須：返回碼（0 表示成功）
    "data": {                     # 必須：響應數據
        "message_id": "123456",
        "time": 1632847927.599013
    },
    "message_id": "123456",       # 必須：消息 ID（無則為空字串）
    "message": "",                # 必須：錯誤訊息（成功時為空）
    "echo": "1234",               # 可選：原樣返回請求中的 echo
    "onebot12_raw": {...}        # 可選：原始響應數據
}

# 失敗響應
{
    "status": "failed",           # 必須：執行狀態
    "retcode": 10003,            # 必須：返回碼（非 0 表示失敗）
    "data": None,                # 必須：失敗時為 null
    "message_id": "",            # 必須：失敗時為空字串
    "message": "缺少必要參數",    # 必須：錯誤描述
    "echo": "1234",              # 可選：原樣返回請求中的 echo
    "onebot12_raw": {...}        # 可選：原始響應數據
}
```

### 錯誤碼規範

遵循 OneBot12 標準錯誤碼：

- **0**: 成功
- **1xxxx**: 動作請求錯誤
- **2xxxx**: 動作處理器錯誤
- **3xxxx**: 動作執行錯誤（33001 為網路超時）

### 多帳號發送語法

```python
# 帳號選擇方法
await onebot12.Send.Using("main").To("group", 123456).Text("主帳號訊息")
await onebot12.Send.Using("backup").To("group", 123456).Image("http://example.com/image.jpg")

# API 調用方式
await onebot12.call_api("send_message", account_id="main", 
    detail_type="group", group_id=123456, 
    content=[{"type": "text", "data": {"text": "Hello"}}])
```

## 異步處理機制

OneBot12 适配器采用异步非阻塞设计：

1. 消息发送不会阻塞事件处理循环  
2. 多个并发发送操作可以同时进行  
3. API 响应能够及时处理  
4. WebSocket 连接保持活跃状态  
5. 多账户并发处理，每个账户独立运行

## 錯誤處理

轉接器提供完善的錯誤處理機制：

1. 網路連線異常自動重連（支援每個帳戶獨立重連，間隔30秒）
2. API 呼叫逾時處理（固定30秒逾時，逾時回傳 `retcode=33001` 標準失敗回應）
3. 帳戶未連線/連線已關閉時 `call_api` 回傳 `retcode=33001` 標準失敗回應，不再擲出 `ConnectionError`
4. 不支援的方法呼叫會回傳友善的文字提示

## 事件處理增強

多帳戶模式下，所有事件都會自動添加帳戶資訊：

```python
{
    "type": "message",
    "onebot12_raw_type": "message",  // 原始事件類型
    "detail_type": "private",
    "self": {"user_id": "123456"},  // 發送事件的帳戶ID（標準欄位）
    "platform": "onebot12",
    // ... 其他事件欄位
}
```

## 管理介面

```python
# 獲取所有帳戶資訊
accounts = onebot12.accounts

# 檢查帳戶連接狀態
connection_status = {
    account_id: connection is not None and not connection.closed
    for account_id, connection in onebot12.connections.items()
}

# 動態啟用/停用帳戶（需要重新啟動適配器）
onebot12.accounts["test"].enabled = False
```

## OneBot12 標準特性

### 消息段標準

OneBot12 使用標準化的消息段格式：

```python
# 文本消息段
{"type": "text", "data": {"text": "Hello"}}

# 圖片消息段
{"type": "image", "data": {"file_id": "image-id"}}

# 提及消息段
{"type": "mention", "data": {"user_id": "user-id", "user_name": "Username"}}

# 回覆消息段
{"type": "reply", "data": {"message_id": "msg-id"}}
```

### API 標準

遵循 OneBot12 標準 API 規範：

- `send_message`: 發送訊息
- `delete_message`: 撤回訊息
- `edit_message`: 編輯訊息
- `get_message`: 獲取訊息
- `get_self_info`: 獲取自身資訊
- `get_user_info`: 獲取使用者資訊
- `get_group_info`: 獲取群組資訊

## 最佳實踐

1. **配置管理**: 建議使用多帳戶配置，將不同用途的機器人分開管理  
2. **錯誤處理**: 始終檢查 API 調用的返回狀態  
3. **訊息發送**: 使用合適的訊息類型，避免發送不支援的訊息  
4. **連接監控**: 定期檢查連接狀態，確保服務可用性  
5. **效能優化**: 批量發送時使用 Batch 方法，減少網路開銷  
6. **方法呼叫**: 推薦使用標準的大駝峰命名（如 `.Text()`），但也支援小寫形式以兼容不同程式設計風格（這種方式可能會不相容舊版本）



### SnowLuma 适配

# SnowLuma 平台特性文件

SnowLumaAdapter 是基於 SnowLuma 後端（NTQQ hook）所建構的適配器，使用 OneBot v11 協議進行通訊。作為 `ErisPulse-OneBot11Adapter[snowluma]` 的可選擴展安裝（`pip install "ErisPulse-OneBot11Adapter[snowluma]"`）。

---

## 文件資訊

- 對應模組版本: 0.3.4
- 維護者: ErisPulse
- 協議版本: OneBot v11（NapCat/go-cqhttp 兼容擴展）
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：SnowLuma 是基於 NTQQ hook 的 QQ 協議實現，API 全面向 NapCat 對齊，透過 OneBot v11 協議對外提供服務（預設端口：HTTP 3000、WS 3001）
- 適配器名稱：SnowLumaAdapter
- 支援的協議/API 版本：OneBot V11（官方動作目錄共 200 個動作，適配器全量覆蓋；全面兼容 NapCat，可直接連接 NapCat 後端）
- 多帳戶支援：預設多帳戶架構，支援同時配置和運行多個帳戶
- 配置鍵名：`SnowLuma_Adapter`
- i18n：支援 5 種語言（zh-CN / zh-TW / en / ja / ru）

### 與 OneBot11 適配器的關係

SnowLuma 使用 OB11 協議，標準動作與事件轉換與 OneBot11 適配器同構（OB12 標準動作名自動映射）。  
主要差異：

1. **預設 client 模式**：主動連接 SnowLuma WS（`ws://127.0.0.1:3001`），無需公開網域監聽；另支援 server（反向 WS）/ http（API+輪詢）/ webhook（API+上報）共四種模式
2. **bot_id 自動識別**：無需在帳戶配置中填寫 QQ 號，適配器啟動後自動偵測並維護 `self_id → account_name` 映射
3. **200 個動作全量封裝**：類型化方法 169 個（127 個通用擴展 + 42 個 SnowLuma 特有），其餘為 Core 直調 / ApiDSL 透傳 / 服務端別名，完整對照見適配器倉庫 [docs/api-coverage.md](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter/blob/main/docs/api-coverage.md)
4. **合併轉發擴展鏈路**：專用端點 + `upload_forward_msg`（上傳節點取 resid）+ `get_forward_msg`（解析轉發內容）三級回退

---

## 標準 Api 動作（Api DSL）

適配器將 OneBot12 標準動作名自動映射到 OB11 動作名，模組可跨平台統一呼叫：

| OB12 標準動作 | OB11 動作 | 說明 |
|--------------|-----------|------|
| get_self_info | get_login_info | 欄位標準化 user_id/user_name/user_displayname |
| get_user_info | get_stranger_info | 欄位標準化 |
| delete_message | delete_msg | 撤回訊息 |
| leave_group | set_group_leave | 退出群 |
| upload_file | upload_group_file / upload_private_file | 扩展 group_id/user_id 可选参数 |

### 基本用法

```python
from ErisPulse import sdk
snowluma = sdk.adapter.get("snowluma")

# 获取机器人信息
result = await snowluma.Api.get_self_info()
print(result["data"]["user_id"], result["data"]["user_name"])

# 撤回消息
await snowluma.Api.delete_message(message_id=123456)

# upload_file 扩展参数（OB11 文件上传绑定目标，group_id/user_id 可选）
await snowluma.Api.upload_file(type="path", name="doc.pdf", path="./doc.pdf", group_id="123456")
await snowluma.Api.upload_file(type="url", name="img.jpg", url="https://...", user_id="789")

# 指定账户（多账户）
result = await snowluma.Api.Using("main").get_self_info()

# 服务端别名等少数动作通过 call() 逃生舱调用（SnowLuma/NapCat 通用）
result = await snowluma.Api.call("upload_foward_msg", messages=[...])  # upload_forward_msg 别名
```

> **命名约定**：OB11 协议扩展直接用动作名（`send_poke`），不加 `snowluma.` 前缀。只有真正平台独有的功能才用 `{prefix}.xxx`。

## 标准化对齐

本节说明适配器与 ErisPulse 标准化规范对齐的行为。规范详情参见 SDK 文档《请求操作规范》（`docs/zh-TW/standards/request-action-spec.md`）与《API 响应规范》（`docs/zh-TW/standards/api-response.md`）。

### 请求事件处理（0.3.3 起）

适配器按请求操作规范实现请求事件的接收与响应（与 OneBot11 适配器同构）：

- **上下文留存**：事件入口将 `request_id` 映射到 `{request_type, sub_type, group_id, account, ts}` 并缓存（TTL 3600 秒、上限 512 条，请求处理成功后清理），供后续 `accept()`/`reject()` 路由使用
- **端点路由优先级**：`accept()`/`reject()` 的 kwargs 显式传参（`request_type`/`sub_type`/`group_id` 为保留名）> 事件留存上下文 > 回退好友端点（`set_friend_add_request`）并输出 WARNING
- **群邀请/加群请求**：`request_type == "group"` 时正确路由到 `set_group_add_request`（加群 `sub_type="add"`、邀请 `sub_type="invite"`）
- **废弃说明**：通过私有参数 `_request_type` 指定请求类型的方式已废弃，传入会被忽略

### call_api 错误码

- HTTP 调用失败（连接异常/超时）返回 `retcode=33001` 标准失败响应
- 响应格式异常（无法解析为标准结构）返回 `retcode=34100`，原始数据保留在 `snowluma_raw` 字段

| retcode | 含义 | 触发场景 |
|---------|------|----------|
| 0 | 成功 | 动作执行成功 |
| 33001 | 网络错误 | HTTP 调用失败、API 调用超时 |
| 34100 | 平台错误 | 响应格式异常（原始数据保留在 `snowluma_raw`） |

### 账户字段双兼容与 send_context

- `call_api` 同时接受标准字段 `account_id` 与旧字段名 `_account_id`（标准名优先）；框架 ApiDSL 自动适配，模块代码推荐使用 `account_id`
- Send DSL 全方法读取 `send_context`：事件链内自动使用当前事件来源账户，显式 `Using()` 指定的账户优先

### 事件字段规范化

- meta 事件顶层 `type` 统一为 `"meta"`（原 `meta_event` 不再使用）
- 所有特有字段均以 `snowluma_` 前缀标识，原始数据保留在 `snowluma_raw`

---

## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：

```python
from ErisPulse import sdk
snowluma = sdk.adapter.get("snowluma")

# 使用默认账户发送
await snowluma.Send.To("group", group_id).Text("Hello World!")

# 指定特定账户发送
await snowluma.Send.Using("main").To("group", group_id).Text("来自主账户的消息")

# 链式修饰：@用户 + 回复
await snowluma.Send.To("group", group_id).At(123456).Reply(msg_id).Text("回复消息")
```

### 基础发送方法

- `.Text(text: str)`：发送纯文本消息。
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：发送图片（支持 URL、Base64 或 bytes）。
- `.Voice(file: Union[str, bytes], filename: str = "voice.amr")`：发送语音消息。
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：发送视频消息。
- `.Face(id: Union[str, int])`：发送 QQ 表情。
- `.File(file: Union[str, bytes], filename: str = "file.dat")`：发送文件。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（见下节）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息（自动转换为 OB11；纯 node 段列表自动路由合并转发）。
- `.Recall(message_id: Union[str, int])`：撤回消息。

### 合并转发

```python
nodes = [
    {
        "type": "node",
        "data": {
            "user_id": "10000",
            "nickname": "MyBot",
            "content": [{"type": "text", "data": {"text": "【1/3】标题\n正文…"}}],
        },
    },
]

# 发送合并转发（三级回退，SnowLuma / NapCat 后端均适用）：
# ① send_group/private_forward_msg 专用端点（NapCat 原生，SnowLuma 兼容）
# ② upload_forward_msg 取 resid → send_msg 发 forward 段（SnowLuma 扩展链路）
# ③ send_msg 直发 node 段
await snowluma.Send.To("group", group_id).MergeForward(nodes)

# 解析已收到的合并转发消息（入站 forward 段以 onebot11_forward 透传，data.id 为 resid）
result = await snowluma.Api.get_forward_msg(id="resid_xxx")
```

### 群操作方法

以下方法需通过 `To("group", group_id)` 指定目标群：

- `.Kick(user_id, reject_add_request=False)`：踢出群成员。
- `.Ban(user_id, duration=1800)`：禁言群成员（秒），0 表示解禁。
- `.WholeBan(enable=True)`：开启/关闭全员禁言。
- `.SetAdmin(user_id, enable=True)`：设置/取消群管理员。
- `.SetCard(user_id, card="")`：设置群名片。
- `.SetGroupName(name)`：修改群名称。
- `.Leave(is_dismiss=False)`：退群（群主可解散）。
- `.SetTitle(user_id, title="")`：设置群头衔。
- `.SetPortrait(file)`：设置群头像。

### 拍一戳 / 社交

- `.GroupPoke(user_id)`：群内戳一戳（需 `To("group", group_id)`）。
- `.FriendPoke(user_id)`：好友戳一戳。
- `.SendPoke(user_id)`：发送戳一戳（通用）。
- `.SetMsgEmojiLike(message_id, emoji_id)`：消息表情回应。

### QQ空间

- `.QzoneMsg(content)`：发表 QQ 空间说说。
- `.QzoneLike(tid)` / `.QzoneUnlike(tid)`：点赞/取消点赞。
- `.QzoneComment(tid, content)`：评论。
- `.QzoneDelete(tid)`：删除。

### 群文件 / 消息历史 / 已读状态

- `.UploadGroupFile(file, name)`：上传群文件（需 `To("group", group_id)`）。
- `.GetGroupFileUrl(file_id)`：获取群文件下载链接。
- `.GetGroupMsgHistory(message_id=0, count=20)`：获取群消息历史（message_id=0 从最新开始）。
- `.GetFriendMsgHistory(user_id, count=20)`：获取好友消息历史。
- `.MarkMsgAsRead(message_id)`：按消息 ID 标记已读。
- `.SetOnlineStatus(status)`：设置在线状态。

### 发送到会话（SnowLuma 扩展，群聊/私聊自动路由）

- `.AIRecord(character, text, chat_type=1)`：发送 AI 语音到群（需 `To("group", group_id)`；角色来自 `Api.get_ai_characters`）。
- `.CustomFace(emoji_id, reply_to=None)`：发送账号收藏表情（保留表情显示样式）。
- `.FlashMsg(fileset_id)`：发送闪传消息（对端收到后可下载）。
- `.ForwardSingle(message_id)`：转发单条消息到当前会话。
- `.TuwenArk(title, desc, jump_url, summary="[分享]", preview_url=...)`：发送图文 Ark 卡片。

### 更多 Send 便捷方法

| 方法 | 对应动作 | 说明 |
|------|---------|------|
| `.GroupReaction(msg_id, emoji_id)` | `set_group_reaction` | 群表情回应 |
| `.SetEssenceMsg(msg_id)` | `set_essence_msg` | 设置精华消息 |
| `.DeleteEssenceMsg(msg_id)` | `delete_essence_msg` | 移除精华消息 |
| `.SetFriendRemark(uid, remark)` | `set_friend_remark` | 设置好友备注 |
| `.OcrImage(image)` | `ocr_image` | OCR 图片识别 |
| `.GetImage(file)` | `get_image` | 获取图片信息 |
| `.GetRecord(file)` | `get_record` | 获取语音信息 |
| `.FetchPttText(message_id)` | `fetch_ptt_text` | 语音转文字 |

### 链式修饰方法（可组合使用）

- `.At(user_id: Union[str, int])`：@指定用户（可多次调用）。
- `.AtAll()`：@全体成员。
- `.Reply(message_id: Union[str, int])`：回复指定消息。

---

## OB11 扩展动作（Api DSL）

官方动作目录共 **200 个动作**，适配器类型化封装 169 个（`OB11ExtensionApi` 127 个通用 + `SnowLumaExtensionApi` 42 个 SnowLuma 特有），其余为 Core 直调 / ApiDSL 透传 / 服务端别名，逐条状态见适配器仓库 [覆盖对照表](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter/blob/main/docs/api-coverage.md)。
全部动作均可通过 `Api.call("action_name", ...)` 直接调用（SnowLuma/NapCat 通用部分跨后端可移植）。分组概览：

| 分组 | 代表动作 |
|------|----------|
| 拍一戳 / 社交 | send_poke / group_poke / friend_poke / send_like |
| 消息回应 / 精华 | set_msg_emoji_like / get_msg_emoji_likes / fetch_emoji_like / set_essence_msg / get_essence_msg_list |
| 已读 / 状态 | mark_msg_as_read / mark_all_as_read / set_online_status / set_diy_online_status / set_input_status / nc_get_user_status |
| 消息历史 | get_group_msg_history / get_friend_msg_history |
| 群管理扩展 | set_group_reaction / set_group_remark / set_group_sign / set_group_todo（含 cancel/complete/list）/ get_group_info_ex / get_group_shut_list / get_group_at_all_remain / set_group_kick_members / set_group_member_invite_policy / set_group_search / set_group_robot_add_option |
| 群标签 / 管理设置 | add_group_tag / delete_group_tag / get_group_tags / get_group_admin_settings / set_group_add_option / set_group_member_permissions / set_group_new_member_history_visibility |
| 好友 / 联系人 | set_friend_remark / delete_friend / set_friends_category / get_unidirectional_friend_list / get_friends_with_category / get_doubt_friends_add_request（含处理） |
| 群文件 | get_group_file_url / get_private_file_url / get_group_root_files / get_group_files_by_folder / create_group_file_folder / delete_group_file（含文件夹删除/重命名）/ move_group_file / trans_group_file / get_group_file_system_info |
| 群信息 | get_group_honor_info / get_group_share_link / get_group_system_msg / get_group_ignore_add_request / get_group_ignored_notifies |
| 群相册（列表） | get_group_album_list / get_group_album_media_list |
| QQ空间 | send_qzone_msg / get_qzone_msg_list / get_qzone_feeds / like_qzone / unlike_qzone / comment_qzone / delete_qzone_msg |
| 合并转发 / 单条转发 | get_forward_msg / upload_forward_msg / send_forward_msg / forward_group_single_msg / forward_friend_single_msg |
| Ark 卡片 / 小程序 | send_ark_share / send_group_ark_share / share_peer / share_group_ex / send_tuwen_ark / get_mini_app_ark / get_share_link |
| AI 语音 | get_ai_characters / get_ai_record / send_group_ai_record |
| 群公告 / 机型 / 装扮 | get_group_notice / send_group_notice / delete_group_notice / get_model_show / set_model_show / get_friend_dress |
| 媒体 / OCR | ocr_image / get_image / get_record / fetch_ptt_text |
| 凭证 / 能力 | get_cookies / get_csrf_token / get_credentials / get_clientkey / can_send_image / can_send_record / get_version_info |
| 工具 / 杂项 | check_url_safely / clean_cache / get_file / get_rkey / get_rkey_server / translate_en2zh / get_online_clients / get_profile_like / click_inline_keyboard_button |

### 使用示例

```python
snowluma = sdk.adapter.get("snowluma")

# 已读（按消息 ID 定位）
await snowluma.Api.mark_msg_as_read(message_id=123)

# 语音转文字（按消息 ID 定位）
result = await snowluma.Api.fetch_ptt_text(message_id=123)

# 表情回应详情
result = await snowluma.Api.get_msg_emoji_likes(message_id=123)

# 群公告
await snowluma.Api.send_group_notice(group_id=123456, content="公告", pinned=1)

# AI 语音
await snowluma.Api.send_group_ai_record(group_id=123456, character="1002", text="你好")
```

## SnowLuma 特有动作（SnowLumaExtensionApi）

以下动作为 SnowLuma 服务端特有（非 NapCat/Lagrange 通用），同样以类型化方法提供：

### QQ 空间扩展

```python
# 说说详情与一页评论（需有访问权限）
result = await snowluma.Api.get_qzone_msg_detail(tid="tid_xxx", num=20)
# 修改已发说说的查看权限：1=所有人，4=好友，16=部分好友，64=仅自己，128=部分好友不可见
await snowluma.Api.set_qzone_msg_right(tid="tid_xxx", ugc_right=64)
# 拉黑/解除拉黑某人（机器人自己的空间黑名单）
await snowluma.Api.set_qzone_ban(user_id=789, enable=True)
```

### 群相册

```python
result = await snowluma.Api.get_qun_album_list(group_id=123456)
await snowluma.Api.upload_image_to_qun_album(group_id=123456, album_id="a1", album_name="相册", file="https://a.jpg")
await snowluma.Api.upload_video_to_qun_album(group_id=123456, album_id="a1", album_name="相册", file="./v.mp4")
await snowluma.Api.do_group_album_comment(group_id=123456, album_id="a1", lloc="xxx", content="拍得不错")
await snowluma.Api.del_group_album_media(group_id=123456, album_id="a1", lloc="xxx")
```

### 系统表情

```python
result = await snowluma.Api.fetch_sys_faces()            # 完整目录（按分组）
result = await snowluma.Api.search_sys_faces(query="微笑")  # 按名称/别名/编号搜索
result = await snowluma.Api.fetch_face_entity(face_id=1)   # 按编号查询
result = await snowluma.Api.fetch_super_face_id(face_id=1) # 是否超级表情格式
```

### 流式接口

```python
# 分块上传文件到机器人本地（新流 → 逐块 → is_complete 合并，返回可发送的本地路径）
await snowluma.Api.upload_file_stream(stream_id="uuid", total_chunks=2, file_size=1024, filename="a.txt")
# 流式下载（file_info → file_chunk* → file_complete 分帧返回）
await snowluma.Api.download_file_stream(file_id="cached-id", chunk_size=65536)
await snowluma.Api.download_file_image_stream(file="https://a.jpg")
await snowluma.Api.download_file_record_stream(file_id="cached-record")
await snowluma.Api.clean_stream_temp_file()
```

### 闪传 / 收藏表情 / 底层通道

```python
# QQ 闪传：分享码 → fileset_id → 发送/列表/直链
fileset = await snowluma.Api.get_fileset_id(share_code="abcd1234")
await snowluma.Api.send_flash_msg(fileset_id="fs_xxx", group_id=123456)
result = await snowluma.Api.get_flash_file_list(fileset_id="fs_xxx")
result = await snowluma.Api.download_fileset(fileset_id="fs_xxx")

# 收藏表情
await snowluma.Api.add_custom_face(file="https://a.gif")
result = await snowluma.Api.fetch_custom_face(count=10, return_type="url")
await snowluma.Api.send_custom_face(emoji_id="emoji_id_or_md5", group_id=123456)

# 底层通道（高级用法）
await snowluma.Api.send_packet(cmd="Oidb.0xxxx", data="hex...")
await snowluma.Api.request_decrypt_key(db_path="./db")
await snowluma.Api.bot_exit()
```

---

## 事件类型映射

### 标准 OB12 映射

| OB11 原始类型 | 转换后 detail_type | 说明 |
|--------------|-------------------|------|
| message_type: private | `private` | 私聊消息 |
| message_type: group | `group` | 群聊消息 |
| request_type: friend | `friend` | 好友请求 |
| request_type: group | `group` | 群请求（加群/邀请） |
| notice_type: group_upload | `group_file_upload` | 群文件上传 |
| notice_type: group_admin | `group_admin_change` | 群管理员变动 |
| notice_type: group_increase | `group_member_increase` | 群成员增加 |
| notice_type: group_decrease | `group_member_decrease` | 群成员减少 |
| notice_type: group_ban | `group_ban` | 群禁言 |
| notice_type: friend_add | `friend_increase` | 好友添加 |
| notice_type: friend_delete | `friend_decrease` | 好友删除 |
| notice_type: group_recall / friend_recall | `message_recall` | 消息撤回 |

### 平台特有事件与扩展段

- 平台特有事件（poke/honor 等）使用 `snowluma_` 前缀的 detail_type
- 未识别的 CQ 码类型以 `onebot11_{type}` 前缀透传（协议级前缀）
- 入站合并转发消息段为 `onebot11_forward`（`data.id` 为 resid，可用 `Api.get_forward_msg(id=...)` 解析内容）

### 扩展字段说明

- 所有特有字段均以 `snowluma_` 前缀标识
- 保留原始事件数据在 `snowluma_raw` 字段
- 保留原始事件类型在 `snowluma_raw_type` 字段
- meta 事件顶层 `type` 统一为 `"meta"`

---

## 事件扩展方法

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    raw_self_id = event.get_raw_self_id()
    sender_info = event.get_sender_info()
    sender_role = event.get_sender_role()
```

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_raw_event()` | `dict` | 获取 SnowLuma 完整原始事件数据 |
| `get_raw_self_id()` | `str` | 获取原始 self_id（Bot 的 QQ 号） |
| `get_sender_info()` | `dict` | 获取完整的发送者信息（包含 nickname、role、level 等） |
| `get_sender_role()` | `str` | 获取发送者在群内的角色（owner/admin/member） |
| `get_sender_level()` | `int` | 获取发送者等级 |
| `get_sender_title()` | `str` | 获取发送者群头衔 |
| `is_system_message()` | `bool` | 判断是否为系统消息 |

---

## 配置选项

SnowLuma 适配器采用多账户架构，每个账户独立配置。配置键名为 `SnowLuma_Adapter`。

### 账户配置字段

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| `mode` | `str` | 否 | `"client"` | `client`(主动连 WS) / `server`(反向 WS) / `http`(HTTP API+轮询) / `webhook`(HTTP API+上报) |
| `url` | `str` | 否 | `"ws://127.0.0.1:3001"` | Client 模式的 WebSocket 地址（SnowLuma 默认 WS 端口 3001） |
| `token` | `str` | 否 | `""` | 访问令牌（Bearer 认证） |
| `server_path` | `str` | 否 | `"/"` | Server 模式的 WebSocket 路径 |
| `http_url` | `str` | 否 | `"http://127.0.0.1:3000"` | http/webhook 模式的 API 地址 |
| `poll_interval` | `float` | 否 | `1.0` | http 模式事件轮询间隔（秒） |
| `webhook_path` | `str` | 否 | `"/snowluma_{account}"` | webhook 模式上报路由前缀 |
| `enabled` | `bool` | 否 | `true` | 是否启用该账户 |
| `name` | `str` | 否 | `""` | 账户备注名称 |

> bot_id（QQ 号）无需配置：适配器连接后自动识别，并维护 `self_id → account_name` 映射，  
> `event.reply()` 自动路由到来源账户。

### 配置示例

```toml
[SnowLuma_Adapter.accounts.main]
mode = "client"
url = "ws://127.0.0.1:3001"
token = ""
enabled = true

[SnowLuma_Adapter.accounts.second]
mode = "client"
url = "ws://192.168.1.100:3001"
token = "second_token"
enabled = true
```

---

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "123456",
    "message": "",
    "snowluma_raw": {...}
}
```

### 多账户发送语法

```python
# 账户选择方法
await snowluma.Send.Using("main").To("group", 123456).Text("主账户消息")

# API调用方式
await snowluma.call_api("send_msg", account_id="main", group_id=123456, message="Hello")
```

## self_id 自动映射

适配器会自动建立 OneBot `self_id`（QQ号）到 `account_name` 的映射关系，用于事件回路由：

```python
@message.on_message()
async def handler(event):
    # 自动路由到正确的账户
    await event.reply("自动路由到来源账户")
```



### Telegram 适配

# Telegram 平台特性文件

TelegramAdapter 是基於 Telegram Bot API 建構的適配器，支援多種訊息類型和事件處理。

---

## 文件資訊

- 對應模組版本: 4.3.3
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：Telegram 是一個跨平台的即時通訊軟體
- 適配器名稱：TelegramAdapter
- 支援的協定/API版本：Telegram Bot API
- 會話類型映射：`private` → 發送時用 `user`，`group`/`supergroup` → `group`，`channel` → `channel`

## 標準化對齊（4.3.3）

本章節說明 4.3.3 版本完成的標準化對齊內容：事件變更、多帳戶約定、錯誤碼規範與 Send 規範。

### 事件變更

1. **群加入申請事件標準化**：
   - `detail_type` 由 `telegram_chat_join_request` 改為標準 `"group"`，`sub_type="join"`
   - `@request.on_group_request()` 現在能直接命中該事件
   - `request_id` 合成規則不變：`tjr_{chat_id}_{user_id}_{date}`
   - 事件可用 `event.approve()` / `event.reject()` 審批（對應 `approveChatJoinRequest` / `declineChatJoinRequest`）
2. **事件 `self.account_id` 注入**：所有事件攜帶產生它的帳戶名，多帳戶下 `event.reply()` 自動按該帳戶受理發送
3. **unknown 事件**：`self.user_id` 填 bot_id（與訊息事件行為一致）

請求事件接口約定遵循 SDK 標準：[請求與審批動作規範](../standards/request-action-spec.md)。

### 帳戶與多帳戶

`call_api` 支持雙兼容帳戶字段：標準字段 `account_id`（ApiDSL.Using 傳此名）/ 舊別名 `_account_id`；框架 ApiDSL 自動適配新舊適配器。

```python
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")

await telegram.Api.Using("main").get_self_info()        # 標準方式指定帳戶
await telegram.Api.get_self_info(account_id="main")     # 明確傳標準字段 account_id
```

### 錯誤碼規範

| retcode | 說明 |
|---------|------|
| 0 | 成功 |
| 33001 | 網路錯誤（連接失敗、超時等） |
| 34100 | 平台拒絕（原始回應保留在 `telegram_raw` 字段） |
| 10002 | 不支援的動作（如 `get_friend_list` / `get_group_list`，Telegram Bot API 無對應接口） |

### Send 規範

- HTML 方法名為 `HTML`，`Html` 為保留別名
- `Location` 簽名補全 `title` / `content` 可選參數
- `AnswerCallback` / `Raw_json` 走 send_context 帳戶：在事件處理鏈內調用發送 DSL 時自動使用當前事件所屬帳戶發送

## 標準 Api 動作（Api DSL）

適配器將 OB12 標準動作映射到 Telegram Bot API 並標準化 data 字段：

| OB12 標準動作 | Telegram API | data 字段 |
|--------------|--------------|----------|
| get_self_info | getMe | user_id / user_name / user_displayname |
| get_user_info(user_id) | getChat | user_id / user_name / user_displayname |
| get_group_info(group_id) | getChat | group_id / group_name |
| get_group_member_info(group_id, user_id) | getChatMember | user_id / user_name / telegram_role |
| delete_message(message_id) | deleteMessage | 自動按消息登記表補全 chat_id |
| leave_group(group_id) | leaveChat | - |

擴展動作：get_group_admin_list(group_id)（管理員列表）、get_chat_member_count(chat_id)（成員數）。

```python
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")

result = await telegram.Api.get_self_info()
result = await telegram.Api.get_group_info(group_id=-100123)
result = await telegram.Api.get_group_admin_list(-100123)
await telegram.Api.delete_message(message_id=55)   # 自動補全 chat_id
result = await telegram.Api.Using("main").get_self_info()
```

> Telegram Bot API 無獲取好友列表/群列表接口，get_friend_list/get_group_list 明確返回
> retcode=10002（不支援的動作）。

---

## 請求操作（Request DSL）

處理加群申請，基於 approveChatJoinRequest / declineChatJoinRequest。4.3.3 起 `chat_join_request` 映射為標準 `group` 請求事件（`sub_type="join"`），`@request.on_group_request()` 現在能直接命中：

```python
from ErisPulse.Core.Event import request

@request.on_group_request()
async def handle_join_request(event):
    if event.get("platform") != "telegram":
        return
    # event["request_id"] 為合成標識（tjr_{chat_id}_{user_id}_{date}，規則不變）
    if event.get("sub_type") == "join":
        await event.approve()          # 同意（approveChatJoinRequest）
    # await event.reject()             # 拒絕（declineChatJoinRequest）

# 手動調用（需先收到過對應請求事件以登記上下文）
await telegram.Request(event["request_id"]).accept()
await telegram.Request(event["request_id"]).reject()
await telegram.Request(event["request_id"]).Using("main").accept()
```

---

## 支援的消息傳送類型

所有傳送方法均透過鏈式語法實作，例如：
```python
from ErisPulse.Core import adapter
telegram = adapter.get("telegram")

await telegram.Send.To("user", user_id).Text("Hello World!")
```

### 基本傳送方法

| 方法 | 說明 | 參數 |
|------|------|------|
| `.Text(text)` | 發送純文字訊息 | `text: str` |
| `.Face(emoji)` | 發送表情骰子 | `emoji: str`（如 🎲 🎯 🏀） |
| `.Markdown(text, content_type)` | 發送 Markdown 格式訊息 | `content_type` 預設為 `"MarkdownV2"` |
| `.HTML(text)` | 發送 HTML 格式訊息（`Html` 為保留別名） | `text: str` |
| `.MergeForward(nodes, title)` | 發送合併轉發訊息（標題 + 每條 blockquote 引用塊，4096 截斷） | `nodes: List[Dict]`, `title: str` |
| `.Sticker(file)` | 發送貼紙 | `file: str (file_id/URL) \| bytes` |
| `.Location(lat, lng, title="", content="")` | 發送位置（可選標題與內容） | `latitude: float, longitude: float, title: str, content: str` |
| `.Venue(lat, lng, title, addr)` | 發送地點 | 含標題和地址 |
| `.Contact(phone, first, last)` | 發送聯絡人 | 含電話號碼和姓名 |

### 媒體傳送方法

所有媒體方法支援 `bytes`（上傳）和 `str`（file_id / URL）兩種輸入：

| 方法 | 說明 |
|------|------|
| `.Image(file, caption, content_type)` | 發送圖片 |
| `.Video(file, caption, content_type)` | 發送影片 |
| `.Voice(file, caption)` | 發送語音 |
| `.Audio(file, caption, content_type)` | 發送音訊 |
| `.File(file, caption)` | 發送檔案 |
| `.Document(file, caption, content_type)` | File 的別名 |

### 訊息管理方法

| 方法 | 說明 |
|------|------|
| `.Edit(message_id, text, content_type)` | 編輯已有訊息 |
| `.Recall(message_id)` | 刪除指定訊息 |
| `.Forward(from_chat_id, message_id)` | 轉發訊息（保留來源） |
| `.CopyMessage(from_chat_id, message_id)` | 複製訊息（不帶來源） |
| `.AnswerCallback(callback_query_id, text, show_alert)` | 回應回調查詢（走 send_context 帳戶） |

### 原始訊息傳送

- `.Raw_ob12(message: List[Dict])`：發送 OneBot12 標準格式訊息
- `.Raw_json(json_str: str)`：發送原始 JSON 格式訊息（走 send_context 帳戶）

### 鏈式修飾方法

| 方法 | 說明 |
|------|------|
| `.At(user_id)` | @指定用戶（透過 Telegram entities 實現，可多次調用） |
| `.AtAll()` | @全體成員（發送 `@All` 文本） |
| `.Reply(message_id)` | 回覆指定訊息 |
| `.Keyboard(inline_keyboard)` | 設定內聯鍵盤（`list[list[dict]]`） |
| `.ProtectContent(protect)` | 保護內容（防止轉發和保存） |
| `.Silent(silent)` | 靜默傳送（不通知使用者） |

### 傳送範例

```python
# 基本文本傳送
await telegram.Send.To("user", user_id).Text("Hello World!")

# 帶內聯鍵盤的訊息
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")
keyboard = [
    [{"text": "按鈕1", "callback_data": "btn1"}, {"text": "按鈕2", "callback_data": "btn2"}],
    [{"text": "訪問官網", "url": "https://example.com"}],
]
await telegram.Send.To("group", group_id).Keyboard(keyboard).Text("請選擇：")

# 媒體傳送（URL 方式）
await telegram.Send.To("group", group_id).Image("https://example.com/image.jpg", caption="圖片")

# @用戶
await telegram.Send.To("group", group_id).At("6117725680").Text("你好！")

# 回覆 + 保護內容
await telegram.Send.To("group", group_id).Reply("12345").ProtectContent().Text("機密訊息")

# 靜默傳送
await telegram.Send.To("group", group_id).Silent().Text("靜默通知")

# HTML 格式訊息（Html 為舊名別名）
await telegram.Send.To("user", user_id).HTML("<b>加粗</b> <i>斜體</i>")

# 發送位置（帶標題）
await telegram.Send.To("user", user_id).Location(39.9042, 116.4074, title="天安門", content="北京市中心")

# 回應回調查詢
await telegram.Send.AnswerCallback(callback_query_id, text="已處理", show_alert=False)

# OneBot12 組合訊息
ob12_message = [
    {"type": "text", "data": {"text": "複雜訊息："}},
    {"type": "mention", "data": {"user_id": "6117725680", "user_name": "用戶名"}},
    {"type": "reply", "data": {"message_id": "12345"}},
    {"type": "image", "data": {"file": "https://http.cat/200"}}
]
await telegram.Send.To("group", group_id).Raw_ob12(ob12_message)

# 發送貼紙
await telegram.Send.To("user", user_id).Sticker("CAACAgIAAxkBAA...")  # file_id
```

## 特有事件類型

Telegram 事件轉換遵循 OneBot12 標準，同時透過 `telegram_` 前綴提供平台擴展。

### 消息事件 detail_type 映射

| Telegram chat.type | OneBot12 detail_type | 發送目標類型 |
|---|---|---|
| `private` | `private` | `user` |
| `group` | `group` | `group` |
| `supergroup` | `group` | `group` |
| `channel` | `channel` | `channel` |

### 特有事件類型

| detail_type | 說明 |
|---|---|
| `telegram_callback_query` | 回調查詢（內聯鍵盤按鈕點擊） |
| `telegram_inline_query` | 內聯查詢 |
| `telegram_chosen_inline_result` | 選擇的內聯結果 |
| `telegram_poll` | 投票事件 |
| `telegram_poll_answer` | 投票答案 |
| `telegram_my_chat_member` | Bot 自身成員狀態變更 |
| `telegram_chat_member` | 聊天成員變更 |
| `telegram_shipping_query` | 運費查詢 |
| `telegram_pre_checkout_query` | 預付款查詢 |

> 加入聊天請求（chat_join_request）已標準化為 `group` 請求事件（`sub_type="join"`），
> 不再使用 `telegram_chat_join_request` 作為 detail_type；相關平台字段
> （`telegram_chat_join_request_id`、`telegram_chat` 等）仍保留。

### 標準消息段類型

轉換後的消息段使用 OneBot12 標準格式：

| 消息段類型 | 說明 | data 字段 |
|---|---|---|
| `text` | 純文字（不含 @使用者名稱） | `text` |
| `mention` | @使用者（標準 OB12） | `user_id`, `user_name` |
| `reply` | 回覆引用 | `message_id`, `user_id` |
| `image` | 圖片 | `file_id`, `url` |
| `video` | 影片 | `file_id`, `url`, `duration`, `width`, `height` |
| `voice` | 語音 | `file_id`, `url`, `duration` |
| `audio` | 音訊 | `file_id`, `url`, `duration`, `title`, `performer` |
| `file` | 檔案 | `file_id`, `url`, `file_name`, `file_size`, `mime_type` |
| `location` | 位置 | `latitude`, `longitude`, 可選 `title`, `address` |

### 平台擴展消息段

以 `telegram_` 前綴標識的擴展消息段：

| 消息段類型 | 說明 | data 字段 |
|---|---|---|
| `telegram_sticker` | 貼紙 | `file_id`, `emoji`, `sticker_type`, `url` |
| `telegram_animation` | GIF 動畫 | `file_id`, `url`, `duration`, `caption` |
| `telegram_contact` | 聯絡人 | `phone_number`, `first_name`, `last_name`, `user_id` |
| `telegram_inline_keyboard` | 內聯鍵盤 | `inline_keyboard` |

### 事件範例

#### 群聊消息（含 @提及）
```python
{
  "type": "message",
  "detail_type": "group",
  "platform": "telegram",
  "user_id": "6117725680",
  "user_nickname": "WSu2059",
  "group_id": "-1002850921906",
  "message_id": "172",
  "message": [
    {"type": "text", "data": {"text": "/it.echo "}},
    {"type": "mention", "data": {"user_id": "", "user_name": "@nm123_91178"}}
  ],
  "alt_message": "/it.echo @nm123_91178",
  "self": {
    "platform": "telegram",
    "user_id": "6117725680",
    "account_id": "default"
  },
  "telegram_chat": {
    "id": -1002850921906,
    "title": "ErisPulse",
    "username": "erispulse",
    "type": "supergroup"
  }
}
```

#### 群加入申請事件（標準化後）
```python
{
  "type": "request",
  "detail_type": "group",
  "sub_type": "join",
  "platform": "telegram",
  "user_id": "6117725680",
  "user_nickname": "申請者暱稱",
  "request_id": "tjr_-1002850921906_6117725680_1731212345",
  "group_id": "-1002850921906",
  "comment": "邀請連結名稱",
  "self": {
    "platform": "telegram",
    "user_id": "6117725680",
    "account_id": "default"
  },
  "telegram_chat_join_request_id": "",
  "telegram_chat": {
    "id": -1002850921906,
    "title": "ErisPulse",
    "type": "supergroup"
  }
}
```

#### 回調查詢事件
```python
{
  "type": "notice",
  "detail_type": "telegram_callback_query",
  "user_id": "123456",
  "user_nickname": "YingXinche",
  "telegram_callback_id": "cb_123",
  "telegram_callback_data": "callback_data",
  "message_id": "msg_456"
}
```

#### 內聯查詢事件
```python
{
  "type": "request",
  "detail_type": "telegram_inline_query",
  "user_id": "789012",
  "user_nickname": "YingXinche",
  "telegram_query_id": "iq_789",
  "telegram_query_text": "search_text",
  "telegram_query_offset": "0"
}
```

#### 帶內聯鍵盤的消息
```python
{
  "type": "message",
  "detail_type": "group",
  "message": [
    {"type": "text", "data": {"text": "請選擇："}},
    {
      "type": "telegram_inline_keyboard",
      "data": {
        "inline_keyboard": [
          [{"text": "按鈕1", "callback_data": "btn1"}],
          [{"text": "訪問", "url": "https://example.com"}]
        ]
      }
    }
  ]
}
```

## Event Mixin 扩展方法

適配器註冊了以下平台專有方法，僅在 `platform == "telegram"` 時可用：

### 消息相關

| 方法 | 返回類型 | 說明 |
|------|----------|------|
| `is_bot_message()` | `bool` | 判斷消息是否來自機器人 |
| `is_edited_message()` | `bool` | 判斷是否為編輯過的消息 |
| `is_topic_message()` | `bool` | 判斷是否為主題/Topic 消息 |
| `get_update_id()` | `int` | 獲取 Telegram update ID |
| `get_chat_title()` | `str` | 獲取聊天標題 |
| `get_chat_username()` | `str` | 獲取聊天用戶名 |
| `get_forward_from()` | `dict` | 獲取轉發來源資訊 |
| `get_topic_id()` | `str` | 獲取主題 ID |

### 回調查詢相關

| 方法 | 返回類型 | 說明 |
|------|----------|------|
| `get_callback_data()` | `str` | 獲取回調查詢的 callback_data |
| `get_callback_id()` | `str` | 獲取回調查詢 ID（用於應答） |

### 消息段資料提取

| 方法 | 返回類型 | 說明 |
|------|----------|------|
| `get_inline_keyboard()` | `list` | 獲取消息中的內聯鍵盤 |
| `get_sticker_info()` | `dict` | 獲取貼紙資訊 |
| `get_contact_info()` | `dict` | 獲取聯絡人資訊 |
| `get_location()` | `dict` | 獲取位置資訊 |

### 使用範例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_message(event):
    if event.get("platform") != "telegram":
        return

    # 消息屬性
    if event.is_bot_message():
        return  # 忽略機器人消息

    if event.is_edited_message():
        print("這是編輯過的消息")

    # 聊天資訊
    title = event.get_chat_title()
    username = event.get_chat_username()

    # 轉發來源
    forward = event.get_forward_from()

    # 消息段資料
    sticker = event.get_sticker_info()
    contact = event.get_contact_info()
    location = event.get_location()
    keyboard = event.get_inline_keyboard()

    # 主題
    if event.is_topic_message():
        topic_id = event.get_topic_id()

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "telegram":
        return

    if event.get("detail_type") == "telegram_callback_query":
        callback_data = event.get_callback_data()
        callback_id = event.get_callback_id()

        # 應答回調查詢
        telegram = sdk.adapter.get("telegram")
        await telegram.Send.AnswerCallback(callback_id, text="已點擊")

        # 回覆消息（多帳戶下自動按事件所屬帳戶受理）
        await event.reply(f"你點擊了：{callback_data}")
```

## 扩展字段說明

- 所有特有字段均以 `telegram_` 前綴標識
- 保留原始數據在 `telegram_raw` 字段
- 保留原始事件類型在 `telegram_raw_type` 字段
- 事件 `self.account_id` 為產生事件的帳戶名（多帳戶下 `event.reply()` 自動按該帳戶受理）
- 頻道消息使用 `detail_type="channel"`
- 私聊消息使用 `detail_type="private"`（發送時需轉換為 `user`）
- 話題消息包含 `thread_id` 字段
- `@` 提及使用標準 `mention` 消息段類型（`type: "mention"`），文本中不含 @使用者名

## 配置選項

Telegram 适配器支援多帳號配置：

### 配置示例
```toml
[Telegram_Adapter.accounts.default]
token = "YOUR_BOT_TOKEN"
enabled = true

[Telegram_Adapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
enabled = true
```

### 運行模式

Telegram 适配器僅支援 **Polling（輪詢）** 模式，Webhook 模式已移除。

### 代理配置

如需透過代理連線 Telegram API，請使用系統級代理（環境變數 `ALL_PROXY` / `HTTPS_PROXY`）。

### 舊版配置遷移

舊版單 token 配置會自動相容：
```toml
# 舊版格式（仍可使用，但建議遷移）
[Telegram_Adapter]
token = "YOUR_BOT_TOKEN"
```

建議遷移到新格式：
```toml
[Telegram_Adapter.accounts.default]
token = "YOUR_BOT_TOKEN"
enabled = true
```



### Discord 适配

# Discord 平台特性文件

DiscordAdapter 是基於 Discord Gateway (WebSocket) 和 REST API v10 協議建構的適配器，整合了 Discord Bot 的核心功能，提供統一的事件處理和訊息操作介面。

---

## 文件資訊

- 對應模組版本: 4.4.3
- 維護者: ErisPulse
- Discord API 版本: v10
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：Discord 是一款廣受歡迎的社群通訊平台，支援伺服器、頻道、私訊等多種對話形式，提供完善的 Bot 開發介面
- 适配器名稱：DiscordAdapter
- 多帳號支援：支援同時設定多個 Discord 機器人
- 連接方式：Gateway WebSocket（接收事件）+ REST API（傳送訊息/呼叫介面）
- 認證方式：Bot Token（HTTP 標頭 `Authorization: Bot {token}`，Gateway IDENTIFY payload 攜帶 token）
- 鏈式修飾支援：支援 `.Reply()`、`.At()`、`.AtAll()` 等鏈式修飾方法
- OneBot12 兼容：支援傳送 OneBot12 格式訊息

## 配置說明

DiscordAdapter 支援多帳戶設定，每個帳戶對應一個獨立的 Discord Bot。

```toml
# config.toml

# 帳戶1
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"       # Discord Bot Token（必填）
intents = 33281                 # Gateway Intents（可選，預設 33281）
enabled = true                  # 是否啟用（可選，預設 true）

# 帳戶2
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

**設定項目說明（每個帳戶）：**

- `token`：Discord Bot Token（必填），從 [Discord Developer Portal](https://discord.com/developers/applications) 獲取
- `intents`：Gateway Intents 位遮罩（可選，預設 `33281`），決定 Bot 訂閱的事件類型
- `bot_id`：Bot 的使用者 ID（可選，執行時從 READY 事件自動獲取，無需手動填寫）
- `enabled`：是否啟用該帳戶（可選，預設 `true`）

### Gateway Intents

Intents 使用位遮罩，計算方式為各 Intent 值按位或（`|`）：

| Intent | 位 | 值 | 說明 | Privileged |
|-------|------|------|------|------|
| GUILDS | `1 << 0` | 1 | 伺服器建立/刪除/更新、頻道、角色變更 | 否 |
| GUILD_MEMBERS | `1 << 1` | 2 | 成員加入/離開/更新 | 是 |
| GUILD_MESSAGES | `1 << 9` | 512 | 伺服器訊息收發 | 否 |
| MESSAGE_CONTENT | `1 << 15` | 32768 | 訊息內容（無此 Intent 時 content 為空） | 是 |

預設值 `33281` = `GUILDS(1) | GUILD_MESSAGES(512) | MESSAGE_CONTENT(32768)`。

> **注意**：Privileged Intents 需在 Discord Developer Portal → Bot → Privileged Gateway Intents 中開啟。如果 Bot 在超過 100 個伺服器中，還需透過 Discord 審核。

**API 環境：**
- Discord REST API 基礎位址：`https://discord.com/api/v10`
- Gateway WebSocket 位址：透過 `GET /gateway/bot` 動態獲取，通常為 `wss://gateway.discord.gg/?v=10&encoding=json`

## 標準化對齊（4.4.3）

### 事件變更

1. **事件 id 唯一性**：MESSAGE_UPDATE / MESSAGE_DELETE、REACTION_ADD / REMOVE（含 REMOVE_ALL / REMOVE_EMOJI）等衍生事件的 `id` 改為 `"事件名:原始id"`（如 `MESSAGE_UPDATE:123456`），不再與 CREATE 事件撞 id 而被框架去重
2. **事件 `self.account_id` 注入**：所有事件攜帶產生它的帳戶名，多帳戶下 `event.reply()` 自動按該帳戶受理發送
3. **INTERACTION_CREATE 事件修正**：原誤標為 `type="request"`（detail_type `interaction`），現改為 `type="notice"`、`detail_type="discord_interaction"`；互動資料保留在 `discord_interaction` 字段

### Api 簽名對齊

| 動作 | 簽名 | 說明 |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | 新簽名 guild_id 首參；僅傳一個位置參數時相容舊簽名（視為 channel_id） |
| get_channel_list | `(guild_id, joined_only=False)` | 新增 joined_only 關鍵字參數 |
| get_guild_info / get_guild_list | - | data 使用 `guild_id` / `guild_name`（舊 `group_id` / `group_name` 字段保留，避免破壞已有呼叫方） |

### 錯誤碼規範

錯誤碼已按 SDK 標準化（原 `34000` 不再使用）：

| retcode | 說明 |
|---------|------|
| 0 | 成功 |
| 33001 | 網路錯誤（連接失敗、超時等） |
| 34100 | 平台拒絕（原始回應保留在 `discord_raw` 字段） |
| 10002 | 不支援的動作（`get_guild_member_list` / `set_guild_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel` 明確回傳，Discord REST 無對應語義） |
| 10003 | 參數錯誤（如訊息登記表中無對應上下文導致無法撤回） |

## v5 範式更新（4.2.0）

本適配器已完成 v5 範式對齊（增量升級，API 兼容）：

- **BaseConverter 繼承**：轉換器公共欄位由框架 `build_base_event` 構建
- **Api DSL**：標準 Api 動作映射（見下）
- **標準 keyboard 段**：轉換為 Discord components（action row + buttons）；.Keyboard(rows) 修飾器接受通用結構
- **互動回調標準欄位**：INTERACTION_CREATE 事件包含 interaction_id / button_data
- **spawn_background 任務歸屬**：連接任務改用 runtime.spawn_background
- **框架軟依賴**：運行時檢測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌

### 標準 Api 動作

```python
from ErisPulse import sdk
discord = sdk.adapter.get("discord")

result = await discord.Api.get_self_info()                # GET /users/@me
result = await discord.Api.get_user_info(user_id)         # GET /users/{id}
result = await discord.Api.get_guild_info(guild_id)       # GET /guilds/{id}（data 用 guild_id / guild_name）
result = await discord.Api.get_guild_list()               # GET /users/@me/guilds
result = await discord.Api.get_channel_info(guild_id, channel_id)  # GET /channels/{id}（新簽名 guild_id 首參）
result = await discord.Api.get_channel_list(guild_id)     # GET /guilds/{id}/channels
result = await discord.Api.get_guild_member_info(gid, uid)
await discord.Api.delete_message(message_id)              # 登記表自動補全 channel_id
await discord.Api.leave_guild(guild_id)
result = await discord.Api.Using("main").get_self_info()
```

### 按鈕（keyboard / components）

```python
rows = [[{"label": "點擊", "type": "callback", "data": "btn:1"},
         {"label": "官網",  "type": "link",     "data": "https://example.com"}]]
await discord.Send.To("channel", channel_id).Keyboard(rows).Text("請選擇")
# 自動轉換為 components: callback → custom_id / link → url
```

---

## 支援的消息傳送類型

所有發送方法均透過鏈式語法實現，例如：
```python
from ErisPulse.Core import adapter
discord = adapter.get("discord")

await discord.Send.To("group", channel_id).Text("Hello World!")
```

支援的發送類型包括：
- `.Text(text: str)`：發送純文字訊息。
- `.Embed(embed: dict | list)`：發送 Embed 嵌入訊息，支援單個或多個 Embed。
- `.MergeForward(nodes, title="合併聊天記錄")`：發送合併轉發訊息（Embed：標題 + 每條訊息一個 field，≤25 fields，value ≤1024）。
- `.Image(file: bytes | str, filename: str = "image.png")`：發送圖片，支援二進位數據或 URL。
- `.File(file: bytes | str, filename: str = None)`：發送檔案，支援二進位數據或 URL。
- `.Reply(content: str, message_id: str)`：回覆指定訊息（便捷終端方法）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：發送 OneBot12 格式訊息。
- `.Raw_json(json_str: str)`：發送任意 Discord API 請求 JSON。

### 鏈式修飾方法（可組合使用）

鏈式修飾方法返回 `self`，支援鏈式呼叫，必須在最終發送方法前呼叫：

- `.Reply(message_id: str)`：回覆（引用）指定訊息，設定 `message_reference`。
- `.At(user_id: str)`：@指定用戶，轉換為 `<@user_id>`，可多次呼叫。
- `.AtAll()`：@所有人，轉換為 `@everyone`。

### 鏈式呼叫示例

```python
# 基礎發送
await discord.Send.To("group", channel_id).Text("Hello")

# 回覆訊息
await discord.Send.To("group", channel_id).Reply(msg_id).Text("回覆訊息")

# 便捷回覆（一步到位）
await discord.Send.To("group", channel_id).Reply("回覆內容", msg_id)

# @用戶
await discord.Send.To("group", channel_id).At("user_id").Text("你好")

# @多個用戶
await discord.Send.To("group", channel_id).At("user1").At("user2").Text("多用戶@")

# @全體
await discord.Send.To("group", channel_id).AtAll().Text("公告")

# 組合使用
await discord.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("複合訊息")

# Embed 嵌入訊息
embed = {
    "title": "通知",
    "description": "這是一條嵌入訊息",
    "color": 5814783,
    "fields": [{"name": "字段", "value": "值", "inline": True}],
}
await discord.Send.To("group", channel_id).Embed(embed)

# 發送圖片
await discord.Send.To("group", channel_id).Image("https://example.com/image.png")
```

### 私訊發送

私訊發送時，適配器會自動建立 DM 頻道：

```python
# 發送私訊
await discord.Send.To("user", user_id).Text("私訊內容")
await discord.Send.To("user", user_id).Embed(embed)
```

### 訊息操作

```python
# 撤回訊息
await discord.Send.To("group", channel_id).Recall(msg_id)

# OneBot12 格式
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
]
await discord.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

## 發送方法返回值

所有發送方法均返回一個 Task 對象，可以直接 await 獲取發送結果。返回結果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 執行狀態: "ok" 或 "failed"
    "retcode": 0,             // 返回碼（0 為成功）
    "data": {...},            // Discord API 原始響應
    "message_id": "xxx",      // 消息ID（發送消息時）
    "message": "",            // 錯誤信息
    "discord_raw": {...}      // 原始響應數據
}
```

### 錯誤碼說明

| retcode | 說明 |
|---------|------|
| 0 | 成功 |
| 33001 | 網絡錯誤（連接失敗、超時等） |
| 34100 | 平台拒絕（權限不足、參數錯誤等，原始響應保留在 `discord_raw` 字段） |
| 10002 | 不支援的動作（見「標準化對齊（4.4.3）」錯誤碼規範） |
| 10003 | 參數錯誤（如撤回時無對應消息上下文） |

## 特有事件類型

需要 `platform == "discord"` 檢測再使用本平台特性。

### 核心差異點

1. **伺服器/頻道系統**：Discord 使用伺服器（Guild）和頻道（Channel）兩層結構，頻道是訊息的基本發送目標
2. **Gateway 事件**：所有事件透過 WebSocket Gateway 接收，使用 Opcode + Dispatch 機制
3. **Intents 訂閱**：透過位遮罩訂閱事件類型，`MESSAGE_CONTENT` 需 Privileged 權限
4. **訊息段類型**：支援文字、圖片、檔案、影片、音訊、Embed、Sticker 等訊息段
5. **Mention 格式**：Discord 使用 `<@user_id>` 格式表示使用者提及

### 擴展欄位

所有特有欄位均以 `discord_` 前綴標識：
- `discord_raw`：原始 Discord 事件資料
- `discord_raw_type`：原始事件類型名（如 `MESSAGE_CREATE`）
- `discord_guild_id`：伺服器 ID
- `discord_channel_id`：頻道 ID
- `discord_interaction`：互動事件資料（INTERACTION_CREATE）

### detail_type 映射

| Discord 場景 | detail_type | 說明 |
|---|---|---|
| 頻道訊息 | `channel` | ErisPulse 擴展類型 |
| 私訊（DM） | `private` | OneBot12 標準類型 |

### 事件類型映射

| Discord 事件 | OneBot12 type | detail_type | 說明 |
|---|---|---|---|
| MESSAGE_CREATE | message | channel/private | 訊息建立 |
| MESSAGE_UPDATE | message | channel/private | 訊息編輯（id 為 `MESSAGE_UPDATE:原始id`） |
| MESSAGE_DELETE | notice | group_message_delete / private_message_delete | 訊息刪除（id 為 `MESSAGE_DELETE:原始id`） |
| MESSAGE_REACTION_ADD | notice | group_message_reaction_add | 表情回應新增（id 為 `MESSAGE_REACTION_ADD:原始id`） |
| MESSAGE_REACTION_REMOVE | notice | group_message_reaction_remove | 表情回應移除（id 為 `MESSAGE_REACTION_REMOVE:原始id`） |
| GUILD_MEMBER_ADD | notice | group_member_increase | 成員加入 |
| GUILD_MEMBER_REMOVE | notice | group_member_decrease | 成員離開 |
| GUILD_MEMBER_UPDATE | notice | group_member_update | 成員資訊更新 |
| GUILD_ROLE_CREATE | notice | group_role_create | 角色建立 |
| GUILD_ROLE_DELETE | notice | group_role_delete | 角色刪除 |
| CHANNEL_CREATE | notice | channel_create | 頻道建立 |
| CHANNEL_DELETE | notice | channel_delete | 頻道刪除 |
| INTERACTION_CREATE | notice | discord_interaction | 互動（按鈕、指令等） |

> 4.4.3 起，MESSAGE_UPDATE / MESSAGE_DELETE、REACTION_ADD / REMOVE 等非建立類事件的
> `id` 均改為 `"事件名:原始id"`，避免與 MESSAGE_CREATE 事件 id 相衝突而被框架去重。

### 特殊欄位範例

```python
# 頻道文字訊息
{
  "type": "message",
  "detail_type": "channel",
  "user_id": "發送者ID",
  "user_nickname": "使用者名稱",
  "group_id": "頻道ID",
  "message_id": "訊息ID",
  "self": {
    "platform": "discord",
    "user_id": "BotID",
    "account_id": "default"
  },
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_guild_id": "伺服器ID",
  "discord_channel_id": "頻道ID",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# 私訊訊息
{
  "type": "message",
  "detail_type": "private",
  "user_id": "發送者ID",
  "user_nickname": "使用者名稱",
  "message_id": "訊息ID",
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_channel_id": "DM頻道ID",
  "message": [
    {"type": "text", "data": {"text": "私訊內容"}}
  ],
  "alt_message": "私訊內容"
}

# 帶 Embed 的訊息
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "discord_embed", "data": {"embed": {...}}}
  ],
  "alt_message": "[嵌入訊息]"
}

# 帶附件的訊息
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "text", "data": {"text": "看這張圖"}},
    {"type": "image", "data": {"file": "圖片URL", "url": "圖片URL", "file_name": "image.png"}}
  ],
  "alt_message": "看這張圖[圖片]"
}
```

### 訊息段類型

Discord 訊息內容根據 `content`、`attachments`、`embeds` 欄位自動轉換為對應訊息段：

| 來源 | 轉換類型 | 說明 |
|---|---|---|
| content 文本 | `text` | 純文字內容 |
| content `<@id>` | `mention` | 使用者提及 |
| content `<@&id>` | `discord_role_mention` | 角色提及 |
| content `<#id>` | `discord_channel_mention` | 頻道提及 |
| attachments (image/*) | `image` | 圖片附件 |
| attachments (video/*) | `video` | 影片附件 |
| attachments (audio/*) | `audio` | 音訊附件 |
| attachments (其他) | `file` | 檔案附件 |
| embeds | `discord_embed` | 嵌入訊息 |
| sticker_items | `discord_sticker` | 貼紙 |

### discord_embed 訊息段

```json
{
  "type": "discord_embed",
  "data": {
    "embed": {
      "title": "標題",
      "description": "描述",
      "color": 12345,
      "fields": [...],
      "image": {"url": "..."},
      "thumbnail": {"url": "..."},
      "footer": {"text": "..."}
    }
  }
}
```

## 網關連接

### 連接流程

1. 呼叫 `GET /gateway/bot` 以獲取 WebSocket 網關 URL
2. 連接到 `wss://gateway.discord.gg/?v=10&encoding=json`
3. 收到 opcode 10 HELLO：包含 `heartbeat_interval`
4. 發送 opcode 2 IDENTIFY：攜帶 token、intents、properties
5. 開始心跳循環：依照 `heartbeat_interval` 定期發送 opcode 1 Heartbeat
6. 收到 opcode 0 Dispatch：事件分發（`t`=事件名, `s`=序號, `d`=資料）
7. 收到 opcode 11 Heartbeat ACK：心跳確認

### Opcode 說明

| Opcode | 名稱 | 方向 | 說明 |
|--------|------|------|------|
| 0 | Dispatch | 接收 | 事件分發（含 `t`、`s`、`d` 欄位） |
| 1 | Heartbeat | 發送/接收 | 心跳（攜帶最後 seq） |
| 2 | Identify | 發送 | 身份驗證 |
| 6 | Resume | 发送 | 恢復會話 |
| 7 | Reconnect | 接收 | 伺服器要求重連 |
| 9 | Invalid Session | 接收 | 無效會話 |
| 10 | Hello | 接收 | 連接握手（含 heartbeat_interval） |
| 11 | Heartbeat ACK | 接收 | 心跳確認 |

### 斷線重連與 RESUME

- 連接斷開後，適配器自動嘗試重連
- 如果之前有 `session_id`，優先嘗試 RESUME（opcode 6）以恢復會話
- RESUME 攜帶 `token`、`session_id`、最後 `seq`，恢復後補發遺漏事件
- 收到 opcode 7（Reconnect）時，保持會話狀態並重連
- 收到 opcode 9（Invalid Session）且 `d=false` 時，清除會話並重新 IDENTIFY

### 心跳機制

- 收到 HELLO 後，等待 `heartbeat_interval * random()` 毫秒發送首次心跳
- 此後每隔 `heartbeat_interval` 毫秒發送一次心跳
- 心跳攜帶最後的 `seq` 值（opcode 1，`d: seq`）
- 若發送心跳後 `heartbeat_interval` 內未收到 ACK（opcode 11），視為連接異常並重連

## 使用示例

### 處理頻道訊息

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

discord = sdk.adapter.get("discord")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "discord":
        return

    text = event.get_text()
    channel_id = event.get("group_id")

    if text == "hello":
        await discord.Send.To("group", channel_id).Text("Hello!")
```

### 處理私訊

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "discord":
        return
    if not event.is_dm():
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await discord.Send.To("user", user_id).Text(f"你說了: {text}")
```

### 發送 Embed 訊息

```python
embed = {
    "title": "伺服器公告",
    "description": "歡迎使用 ErisPulse Discord 適配器",
    "color": 3447003,
    "fields": [
        {"name": "版本", "value": "4.4.3", "inline": True},
        {"name": "框架", "value": "ErisPulse", "inline": True},
    ],
    "footer": {"text": "Powered by ErisPulse"},
    "timestamp": "2025-01-01T00:00:00.000Z",
}
await discord.Send.To("group", channel_id).Embed(embed)
```

### 使用 Discord 特有方法

```python
@message.on_message()
async def handle(event):
    if event.get("platform") != "discord":
        return

    channel_id = event.get_channel_id()
    guild_id = event.get_guild_id()
    is_dm = event.is_dm()
    embeds = event.get_embeds()
    attachments = event.get_attachments()

    if embeds:
        await discord.Send.To("group", channel_id).Text(
            f"收到 {len(embeds)} 個 Embed"
        )
```

### 處理互動事件

4.4.3 起 INTERACTION_CREATE 按 `notice` / `discord_interaction` 分發：

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("platform") != "discord":
        return
    if event.get("detail_type") != "discord_interaction":
        return

    interaction = event.get_interaction_data()  # 等價於 event["discord_interaction"]
    if interaction.get("type") == 3:  # MESSAGE_COMPONENT
        await event.reply("按鈕已點擊！")
```



### Kook 适配

# Kook平台特性文檔

KookAdapter 是基於Kook（開黑啦）Bot WebSocket 協定建構的適配器，整合了Kook所有功能模組，提供統一的事件處理和訊息操作介面。

---

## 文檔資訊

- 對應模組版本: 4.3.2
- 維護者: ShanFish
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：Kook（原開黑啦）是一款支援文字、語音、視訊通訊的社群平台，提供完整的 Bot 開發介面
- 適配器名稱：KookAdapter
- 多帳戶支援：支援同時配置多個 Kook 機器人
- 連線方式：WebSocket 長連線（透過Kook閘道）
- 認證方式：基於 Bot Token 進行身分認證
- 鏈式修飾支援：支援 `.Reply()`、`.At()`、`.AtAll()` 等鏈式修飾方法
- OneBot12相容：支援發送 OneBot12 格式訊息

## 配置說明

KookAdapter 支援多帳戶配置，每個帳戶對應一個獨立的 Kook 機器人。

```toml
# config.toml
# 帳戶1
[KookAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"     # Kook Bot Token（必填，格式: Bot xxx/xxx）
bot_id = ""                   # Bot 使用者ID（可選，不填則從 token 中解析）
compress = true               # 是否啟用 WebSocket 壓縮（可選，預設為 true）
enabled = true                # 是否啟用（可選，預設為true）

# 帳戶2
[KookAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
bot_id = ""
enabled = true
```

> 相容舊配置：若偵測到舊的單帳戶 `[KookAdapter]` 配置（含 token），會自動遷移為 `accounts.default`。

**配置項說明（每個帳戶）：**
- `token`：Kook Bot 的 Token（必填），從 [Kook開發者中心](https://developer.kookapp.cn) 取得，格式為 `Bot xxx/xxx`
- `bot_id`：Bot 的使用者ID（可選），如果不填寫，適配器會嘗試從 token 中自動解析。建議手動填寫以確保準確性
- `compress`：是否啟用 WebSocket 資料壓縮（可選，預設為 `true`），啟用後使用 zlib 解壓縮資料
- `enabled`：是否啟用該帳戶（可選，預設為true）

**API環境：**
- Kook API 基礎位址：`https://www.kookapp.cn/api/v3`
- WebSocket 閘道透過 API 動態取得：`POST /gateway/index`

## 標準化對齊（4.3.2）

### 事件與帳戶

- **事件 `self.account_id` 注入**：所有事件攜帶產生它的帳戶名，多帳戶下 `event.reply()` 自動按該帳戶受理發送

### Api 簽名對齊

| 動作 | 簽名 | 說明 |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | 新簽名 guild_id 為首參；僅傳一個位置參數時相容舊簽名（視為 channel_id） |
| get_channel_member_list | `(guild_id, channel_id)` | 同上相容規則 |
| get_guild_info / get_guild_list | - | data 使用 `guild_id` / `guild_name` 等欄位（舊 `group_*` 欄位保留，避免破壞已有呼叫方） |

### 錯誤碼規範

錯誤碼已按 SDK 標準化，Kook 平台原始錯誤碼（401xx/4xxxx 等）不再直接作為 retcode：

| retcode | 說明 |
|---------|------|
| 0 | 成功（成功回應 `message` 為空字串） |
| 33001 | 網路錯誤（請求異常、帳戶 API 實例未初始化等） |
| 34100 | 平台錯誤（Kook 回傳非 0 code；原始回應保留在 `kook_raw`，原始 code 另存 `kook_code` 欄位） |
| 10002 | 不支援的動作（`get_guild_member_info` / `get_guild_member_list` / `set_guild_name` / `leave_guild` / `leave_channel` 顯式回傳；未知 API endpoint 不再拋出例外，統一回傳 10002） |

## v5 範式更新（4.1.0）

本適配器已完成 v5 範式對齊（增量升級，API 相容）：

- **BaseConverter 繼承**：轉換器公共欄位由框架 `build_base_event` 建構
- **Api DSL**：標準Api動作映射（見下）
- **標準 keyboard 段**：`{"type": "keyboard", "data": {"rows": [[{"label", "type": "callback|link", "data"}]]}}` 文字+鍵盤自動組合為 Kook 卡片訊息（section + action-group）；.Keyboard(rows) 修飾器接受通用結構
- **spawn_background 任務歸屬**：連線任務改用 runtime.spawn_background
- **框架軟依賴**：執行時偵測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌

### 標準Api動作

```python
from ErisPulse import sdk
kook = sdk.adapter.get("kook")

result = await kook.Api.get_self_info()              # GET /users/@me
result = await kook.Api.get_user_info(user_id)       # POST /user/view
result = await kook.Api.get_guild_info(guild_id)     # POST /guild/view（data 用 guild_id / guild_name）
result = await kook.Api.get_guild_list()             # POST /guild/list
result = await kook.Api.get_channel_info(guild_id, channel_id)  # POST /channel/view（新簽名 guild_id 為首參）
result = await kook.Api.get_channel_list(guild_id)   # POST /channel/list
await kook.Api.delete_message(msg_id)                # POST /message/delete
result = await kook.Api.Using("main").get_self_info()
```

### 按鈕（keyboard）

```python
rows = [[{"label": "選項A", "type": "callback", "data": "vote:A"},
         {"label": "官網",  "type": "link",     "data": "https://example.com"}]]
await kook.Send.To("channel", channel_id).Keyboard(rows).Text("請選擇")
# 文字與按鈕自動組合為 Kook 卡片訊息（section + action-group）

# 按鈕點擊回呼（標準欄位）
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_button(event):
    if event.get("platform") == "kook" and event.get("button_data"):
        data = event["button_data"]
```

---

## 支援的訊息發送類型

所有發送方法均透過鏈式語法實現，例如：
```python
from ErisPulse.Core import adapter
kook = adapter.get("kook")

await kook.Send.To("group", channel_id).Text("Hello World!")
```

支援的發送類型包括：
- `.Text(text: str)`：發送純文字訊息。
- `.Image(file: bytes | str)`：發送圖片訊息，支援檔案路徑、URL、二進位資料。
- `.Video(file: bytes | str)`：發送影片訊息，支援檔案路徑、URL、二進位資料。
- `.File(file: bytes | str, filename: str = None)`：發送檔案訊息，支援檔案路徑、URL、二進位資料。
- `.Voice(file: bytes | str)`：發送語音訊息，支援檔案路徑、URL、二進位資料。
- `.Markdown(text: str)`：發送KMarkdown格式訊息。
- `.Card(card_data: dict)`：發送卡片訊息（CardMessage）。
- `.MergeForward(nodes, title="合併聊天記錄")`：發送合併轉發訊息（渲染為卡片：標題 header + 每條訊息一個 section，KMD 跳脫，≤40 節點）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：發送 OneBot12 格式訊息。

### 鏈式修飾方法（可組合使用）

鏈式修飾方法回傳 `self`，支援鏈式呼叫，必須在最終發送方法前呼叫：

- `.Reply(message_id: str)`：回覆（引用）指定訊息。
- `.At(user_id: str)`：@指定使用者，可多次呼叫以@多個使用者。
- `.AtAll()`：@所有人。

### 鏈式呼叫範例

```python
# 基礎發送
await kook.Send.To("group", channel_id).Text("Hello")

# 回覆訊息
await kook.Send.To("group", channel_id).Reply(msg_id).Text("回覆訊息")

# @使用者
await kook.Send.To("group", channel_id).At("user_id").Text("你好")

# @多個使用者
await kook.Send.To("group", channel_id).At("user1").At("user2").Text("多使用者@")

# @全體
await kook.Send.To("group", channel_id).AtAll().Text("公告")

# 組合使用
await kook.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("複合訊息")
```

### OneBot12訊息支援

適配器支援發送 OneBot12 格式的訊息，便於跨平台訊息相容：

```python
# 發送 OneBot12 格式訊息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await kook.Send.To("group", channel_id).Raw_ob12(ob12_msg)

# 配合鏈式修飾
ob12_msg = [{"type": "text", "data": {"text": "回覆訊息"}}]
await kook.Send.To("group", channel_id).Reply(msg_id).Raw_ob12(ob12_msg)

# 在 Raw_ob12 中使用 mention 和 reply 訊息段
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
    {"type": "reply", "data": {"message_id": "msg_id"}}
]
await kook.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

### 額外操作方法

除發送訊息外，Kook適配器還支援以下操作：

```python
# 編輯訊息（僅支援 KMarkdown type=9 和 CardMessage type=10）
await kook.Send.To("group", channel_id).Edit(msg_id, "**更新後的內容**")

# 撤回訊息
await kook.Send.To("group", channel_id).Recall(msg_id)

# 上傳檔案（取得檔案URL）
result = await kook.Send.Upload("C:/path/to/file.jpg")
file_url = result["data"]["url"]
```

## 發送方法回傳值

所有發送方法均回傳一個 Task 物件，可以直接 await 取得發送結果。回傳結果遵循 ErisPulse 適配器標準化回傳規範：

```python
{
    "status": "ok",           // 執行狀態: "ok" 或 "failed"
    "retcode": 0,             // 回傳碼（0 為成功，平台錯誤統一 34100）
    "data": {...},            // 回應資料
    "message_id": "xxx",      // 訊息ID
    "message": "",            // 錯誤訊息（成功回應為空字串）
    "kook_raw": {...},        // 原始回應資料
    "kook_code": 0            // Kook 原始 code（錯誤時保留）
}
```

### 錯誤碼說明

| retcode | 說明 |
|---------|------|
| 0 | 成功 |
| 33001 | 網路錯誤（請求異常、帳戶 API 實例未初始化等） |
| 34100 | 平台錯誤（Kook 回傳非 0 code，原始回應保留在 `kook_raw`，原始 code 另存 `kook_code`） |
| 10002 | 不支援的動作（見「標準化對齊（4.3.2）」錯誤碼規範） |

## 特有事件類型

需要 `platform=="kook"` 偵測再使用本平台特性

### 核心差異點

1. **頻道系統**：Kook 使用伺服器（Guild）和頻道（Channel）兩層結構，頻道是訊息的基本發送目標
2. **訊息類型**：Kook 支援文字(1)、圖片(2)、影片(3)、檔案(4)、語音(8)、KMarkdown(9)、卡片訊息(10)等多種訊息類型
3. **私訊系統**：Kook 區分頻道訊息和私訊，使用不同的 API 端點
4. **訊息序號**：Kook WebSocket 使用 `sn` 序號保證訊息有序性，支援訊息暫存和亂序重排
5. **訊息編輯與撤回**：支援編輯已發送的訊息（僅 KMarkdown 和 CardMessage）和撤回訊息

### 擴充欄位

- 所有特有欄位均以 `kook_` 前綴標識
- 保留原始資料在 `kook_raw` 欄位
- `kook_raw_type` 標識原始Kook訊息類型編號（如 `1` 為文字、`255` 為通知事件）
- 事件 `self.account_id` 為產生事件的帳戶名（多帳戶下 `event.reply()` 自動按該帳戶受理）

### 特殊欄位範例

```python
# 頻道文字訊息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "使用者ID",
  "group_id": "頻道ID",
  "channel_id": "頻道ID",
  "message_id": "訊息ID",
  "self": {
    "platform": "kook",
    "user_id": "BotID",
    "account_id": "default"
  },
  "kook_raw": {...},
  "kook_raw_type": "1",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# 帶圖片的訊息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "使用者ID",
  "group_id": "頻道ID",
  "channel_id": "頻道ID",
  "message_id": "訊息ID",
  "kook_raw": {...},
  "kook_raw_type": "2",
  "message": [
    {"type": "image", "data": {"file": "圖片URL", "url": "圖片URL"}}
  ],
  "alt_message": "圖片內容"
}

# KMarkdown訊息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "使用者ID",
  "group_id": "頻道ID",
  "message_id": "訊息ID",
  "kook_raw": {...},
  "kook_raw_type": "9",
  "message": [
    {"type": "text", "data": {"text": "解析後的純文字"}}
  ]
}

# 卡片訊息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "使用者ID",
  "group_id": "頻道ID",
  "message_id": "訊息ID",
  "kook_raw": {...},
  "kook_raw_type": "10",
  "message": [
    {"type": "json", "data": {"data": "卡片JSON內容"}}
  ]
}

# 私聊訊息
{
  "type": "message",
  "detail_type": "private",
  "user_id": "使用者ID",
  "message_id": "訊息ID",
  "kook_raw": {...},
  "kook_raw_type": "1",
  "message": [
    {"type": "text", "data": {"text": "私聊內容"}}
  ]
}
```

### 訊息段類型

Kook 的訊息類型根據 `type` 欄位自動轉換為對應訊息段：

| Kook type | 轉換類型 | 說明 |
|---|---|---|
| 1 | `text` | 文字訊息 |
| 2 | `image` | 圖片訊息 |
| 3 | `video` | 影片訊息 |
| 4 | `file` | 檔案訊息 |
| 8 | `record` | 語音訊息 |
| 9 | `text` | KMarkdown訊息（提取純文字內容） |
| 10 | `json` | 卡片訊息（原始JSON） |

訊息段結構範例：
```json
{
  "type": "image",
  "data": {
    "file": "圖片URL",
    "url": "圖片URL"
  }
}
```

### Mention訊息段

當訊息中包含@資訊時，會在訊息段前插入 `mention` 訊息段：

```json
{
  "type": "mention",
  "data": {
    "user_id": "被@使用者ID"
  }
}
```

### mention_all訊息段

當訊息為@全體時，會插入 `mention_all` 訊息段：

```json
{
  "type": "mention_all",
  "data": {}
}
```

## WebSocket連線

### 連線流程

1. 使用 Bot Token 呼叫 `POST /gateway/index` 取得 WebSocket 閘道位址
2. 連線到 WebSocket 閘道
3. 收到 HELLO（s=1）信令，驗證連線狀態
4. 開始心跳循環（PING，s=2，每30秒一次）
5. 接收訊息事件（s=0），使用 sn 序號保證有序性
6. 收到心跳回應 PONG（s=3）

### 信令類型

| 信令 | s值 | 說明 |
|------|-----|------|
| HELLO | 1 | 伺服器歡迎信令，連線成功後收到 |
| PING | 2 | 客戶端心跳，每30秒發送一次，攜帶當前 sn |
| PONG | 3 | 心跳回應 |
| RESUME | 4 | 恢復連線信令，攜帶 sn 恢復會話 |
| RECONNECT | 5 | 伺服器要求重連，需要重新取得閘道 |
| RESUME_ACK | 6 | RESUME 成功回應 |

### 斷線重連

- 連線異常斷開後，適配器自動重試連線
- 如果之前有 `sn > 0`，會首先嘗試 RESUME（s=4）恢復連線
- RESUME 失敗後，重置 sn 和訊息佇列，重新進行全新連線（HELLO 流程）
- 收到 RECONNECT（s=5）信令時，清空狀態並重新連線

### 訊息序號機制

Kook WebSocket 使用 `sn`（遞增序號）保證訊息有序性：

- 每收到一條訊息事件（s=0），sn 遞增
- 如果收到的訊息 sn 不連續，進入暫存模式
- 暫存區中的訊息按 sn 排序，等待缺失訊息到達後按序處理
- 暫存區清空後自動退出暫存模式

## 使用範例

### 處理頻道訊息

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

kook = sdk.adapter.get("kook")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "kook":
        return
    if event.get("detail_type") != "group":
        return

    text = event.get_text()
    channel_id = event.get("group_id")

    if text == "hello":
        await kook.Send.To("group", channel_id).Text("Hello!")
```

### 處理私聊訊息

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "kook":
        return
    if event.get("detail_type") != "private":
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await kook.Send.To("user", user_id).Text(f"你說了: {text}")
```

### 處理通知事件（表情回應等）

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "kook":
        return

    sub_type = event.get("sub_type")

    if sub_type == "added_reaction":
        emoji = event.get("emoji", {})
        user_id = event.get("user_id")
        msg_id = event.get("message_id")
        print(f"使用者 {user_id} 對訊息 {msg_id} 新增了表情回應")

    elif sub_type == "deleted_reaction":
        emoji = event.get("emoji", {})
        user_id = event.get("user_id")
        msg_id = event.get("message_id")
        print(f"使用者 {user_id} 移除了訊息 {msg_id} 的表情回應")
```

### 發送媒體訊息

```python
# 發送圖片（URL）
await kook.Send.To("group", channel_id).Image("https://example.com/image.png")

# 發送圖片（二進位）
with open("image.png", "rb") as f:
    image_bytes = f.read()
await kook.Send.To("group", channel_id).Image(image_bytes)

# 發送影片
await kook.Send.To("group", channel_id).Video("https://example.com/video.mp4")

# 發送檔案
await kook.Send.To("group", channel_id).File("https://example.com/file.pdf", filename="document.pdf")

# 發送語音
await kook.Send.To("group", channel_id).Voice("https://example.com/voice.mp3")
```

### 發送KMarkdown和卡片訊息

```python
# KMarkdown
await kook.Send.To("group", channel_id).Markdown("**粗體** *斜體* [連結](https://example.com)")

# 卡片訊息
card = {
    "type": "card",
    "theme": "primary",
    "size": "lg",
    "modules": [
        {"type": "header", "text": {"type": "plain-text", "content": "標題"}},
        {"type": "section", "text": {"type": "kmarkdown", "content": "內容"}}
    ]
}
await kook.Send.To("group", channel_id).Card(card)
```

### 訊息編輯與撤回

```python
# 發送訊息
result = await kook.Send.To("group", channel_id).Markdown("**原始內容**")
msg_id = result["data"]["msg_id"]

# 編輯訊息（僅支援 KMarkdown 和 CardMessage）
await kook.Send.To("group", channel_id).Edit(msg_id, "**更新後的內容**")

# 撤回訊息
await kook.Send.To("group", channel_id).Recall(msg_id)
```

### 處理私訊的編輯和刪除通知

```python
@notice.on_notice()
async def handle_private_notice(event):
    if event.get("platform") != "kook":
        return

    sub_type = event.get("sub_type")

    if sub_type == "updated_private_message":
        msg_id = event.get("message_id")
        content = event.get("content")
        print(f"私訊已更新: {msg_id}, 新內容: {content}")

    elif sub_type == "deleted_private_message":
        msg_id = event.get("message_id")
        print(f"私訊已刪除: {msg_id}")
```



### Matrix 适配

# Matrix平台特性文件

MatrixAdapter 是基於 [Matrix協議](https://spec.matrix.org/) 建構的適配器，整合了 Matrix 協議的所有核心功能模組，提供統一的事件處理和訊息操作介面。

---

## 文件資訊

- 對應模組版本: 4.6.1
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：Matrix 是一個開放的去中心化通訊協議，支援私聊、群組等多種場景
- 適配器名稱：MatrixAdapter
- 多帳號支援：支援同時配置多個 Matrix 帳號
- 連接方式：Long Polling（透過 Matrix Sync API `/sync`）
- 認證方式：基於 access_token 或 user_id + password 登入獲取 token
- 鏈式修飾支援：支援 `.Reply()`、`.At()`、`.AtAll()` 等鏈式修飾方法
- OneBot12 兼容：支援發送 OneBot12 格式訊息

## 配置說明

MatrixAdapter 支援多帳戶配置，每個帳戶獨立配置 homeserver 和認證資訊。

```toml
# config.toml
# 帳戶1
[Matrix_Adapter.accounts.default]
homeserver = "https://matrix.org"          # Matrix 伺服器地址（必填）
access_token = "YOUR_ACCESS_TOKEN"          # 訪問令牌（與 user_id+password 二選一）
user_id = ""                                # Matrix 用戶 ID（如 @bot:matrix.org）
password = ""                               # Matrix 用戶密碼
auto_accept_invites = true                  # 是否自動接受房間邀請（可選，預設為 true）
enabled = true                              # 是否啟用（可選，預設為 true）

# 帳戶2
[Matrix_Adapter.accounts.bot2]
homeserver = "https://matrix.example.com"
access_token = "ANOTHER_TOKEN"
enabled = true
```

> 兼容舊配置：若檢測到舊的單帳戶 `[Matrix_Adapter]` 配置（含 access_token），會自動遷移為 `accounts.default`。

**配置項說明（每個帳戶）：**
- `homeserver`：Matrix 伺服器地址（必填），預設為 `https://matrix.org`
- `access_token`：訪問令牌，可從 Matrix 客戶端獲取。如果已有 token，直接填寫即可
- `user_id`：Matrix 用戶 ID（如 `@bot:matrix.org`），與 `password` 配合使用進行登入
- `password`：Matrix 用戶密碼，用於自動登入獲取 access_token
- `auto_accept_invites`：是否自動接受房間邀請，預設為 `true`
- `enabled`：是否啟用該帳戶（可選，預設為 true）
- `encryption_enabled`：是否啟用端到端加密，預設為 `false`
- `trust_all_devices`：是否自動信任未驗證裝置（E2EE），預設為 `true`
- `device_id`：裝置 ID（E2EE，通常自動獲取，無需填寫）
- `store_path`：加密會話儲存目錄（E2EE），預設為 `data/matrix/<帳戶名>`

**認證方式：**
- 方式一（推薦）：直接提供 `access_token`
- 方式二：提供 `user_id` 和 `password`，適配器會自動呼叫登入介面獲取 token

## v5 範式更新（4.2.0）

- **BaseConverter 繼承**：轉換器公共欄位由框架 build_base_event 建構
- **Api DSL**：get_self_info/get_user_info/get_group_info/get_group_list/get_group_member_list/leave_group/delete_message(redact) + 元動作
- **訊息事件補充 message_id**（event_id）；訊息登記表支援 delete_message
- **spawn_background 任務歸屬**：同步/心跳任務改用 runtime.spawn_background
- **框架軟依賴**：運行時檢測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌
- Matrix 無原生按鈕能力，標準 keyboard 段優雅忽略（不報錯）

## 端到端加密（4.3.0）

4.3.0 起適配器原生支援加密房間的端到端加密（基於 matrix-nio[e2e] / vodozemac）：

```toml
[Matrix_Adapter.accounts.default]
user_id = "@bot:matrix.org"
password = "YOUR_PASSWORD"
encryption_enabled = true       # 啟用（預設 false，存量部署不受影響）
trust_all_devices = true        # 自動信任未驗證裝置（預設；false 為嚴格模式）
```

- 加密房間訊息收發自動解密/加密，媒體端到端加密（`m.file.encrypted`）
- `device_id` 自動解析與持久化；會話儲存於 `store_path`（預設 `data/matrix/<帳號名>`，**請勿刪除**，否則歷史訊息無法解密）
- 事件 Mixin 新增 `event.is_encrypted()`；媒體段攜帶 `matrix_encrypted_file`（JWK），可用 `MatrixAdapter.decrypt_media()` 解密
- 不支援交叉簽名與伺服器端密鑰備份；需要 Python >= 3.10
- 未啟用或未安裝 matrix-nio 時自動降級為明文模式

詳細說明見下文[端到端加密（E2EE）](#端到端加密e2ee)章節與[適配器 README](https://github.com/ErisPulse/ErisPulse-MatrixAdapter)。

## 標準化對齊

本節說明適配器與 ErisPulse 標準化規範對齊的行為。規範詳情參見 SDK 文件《API 回應規範》（`docs/zh-TW/standards/api-response.md`）與《發送方法規範》（`docs/zh-TW/standards/send-method-spec.md`）。

### 多帳戶受理（4.6.1 起）

- 所有事件注入 `self.account_id`（來源帳戶名）；access_token 登入帳戶在 `user_id` 為空時也能正確完成多帳戶受理與事件回路由

### 錯誤碼規範化（4.6.x）

- **媒體上傳/下載失敗與請求超時統一 33001**（網路錯誤）
- **平台 API 失敗統一 34100**（平台錯誤），Matrix errcode 保留在 `message` 與 `matrix_raw` 欄位
- **撤回上下文缺失 10003**：`delete_message` 未找到訊息歸屬上下文時返回參數錯誤

| retcode | 說明 |
|---------|------|
| 0 | 成功 |
| 10002 | 不支援的動作（如 get_friend_list，Matrix 無好友概念） |
| 10003 | 發送目標無效（無法解析為 Matrix 房間）、撤回上下文缺失 |
| 33001 | 網路錯誤（媒體上傳/下載失敗、請求超時） |
| 34100 | 平台 API 失敗（Matrix errcode 保留在 message 與 matrix_raw） |

### Send 規範

- Send 全方法讀取 `send_context`：事件鏈內自動使用當前事件來源帳戶，顯式 `Using()` 指定的帳戶優先
- HTML 方法：`.Html(html, fallback)` 發送富文本訊息；`HTML` 為規範拼寫別名（`Html` 保留相容既有模組）
- `get_group_list` 返回每項補齊 `group_name` 欄位（與 `get_group_info` 一致）

### 標準 Api 動作示例

```python
from ErisPulse import sdk
matrix = sdk.adapter.get("matrix")
result = await matrix.Api.get_self_info()            # /account/whoami
result = await matrix.Api.get_group_info(room_id)    # m.room.name
result = await matrix.Api.get_group_list()           # /joined_rooms（每項含 group_name）
await matrix.Api.delete_message(event_id)            # redact（登記表補全 room_id）
```

---

### 已對接平台能力

- **事件**：訊息（m.room.message：文本/圖片/文件/音視頻/回覆/編輯）、成員增減（m.room.member）、房間名稱變更等狀態事件
- **會話**：私聊（DM 房間自動發現）/ 群組（房間）；發送支援 Text/Image/File/Voice/Video/Markdown/Raw_ob12
- **API**：whoami/profile/joined_rooms/房間狀態/成員列表/leave/redact（見上方 Api DSL）

## 支援的消息傳送類型

所有傳送方法均透過鏈式語法實作，例如：
```python
from ErisPulse.Core import adapter
matrix = adapter.get("matrix")

await matrix.Send.To("group", room_id).Text("Hello World!")
```

支援的傳送類型包括：
- `.Text(text: str)`：傳送純文字訊息。
- `.Image(file: bytes | str)`：傳送圖片訊息，支援檔案路徑、URL、MXC URI、二進制資料。
- `.Voice(file: bytes | str)`：傳送語音訊息，支援檔案路徑、URL、MXC URI、二進制資料。
- `.Video(file: bytes | str)`：傳送影片訊息，支援檔案路徑、URL、MXC URI、二進制資料。
- `.File(file: bytes | str, filename: str = "")`：傳送檔案訊息，支援檔案路徑、URL、MXC URI、二進制資料。
- `.Notice(text: str)`：傳送通知訊息（Matrix 的 m.notice 類型）。
- `.Html(html: str, fallback: str = "")`：傳送 HTML 格式訊息，支援富文本內容（`HTML` 為規範拼寫別名）。
- `.MergeForward(nodes, title="合併聊天記錄")`：傳送合併轉發訊息（formatted_body blockquote 引用塊形態；白名單會剝離 details/內聯樣式）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：傳送 OneBot12 格式訊息。

### 鏈式修飾方法（可組合使用）

鏈式修飾方法返回 `self`，支援鏈式呼叫，必須在最終傳送方法前呼叫：

- `.Reply(message_id: str)`：回覆指定訊息（透過 Matrix `m.in_reply_to` 關係）。
- `.At(user_id: str)`：@指定用戶（透過 Matrix `m.mentions` 字段實作）。
- `.AtAll()`：@房間內所有人（透過 Matrix `@room` 提及實作）。

### 鏈式呼叫示例

```python
# 基礎傳送（"user" 目標支援用戶 ID（@user:server，自動反查 DM 房間）或房間 ID（!room:server））
await matrix.Send.To("user", "@alice:matrix.org").Text("Hello")

# 回覆訊息
await matrix.Send.To("group", room_id).Reply("$event_id").Text("回覆訊息")

# @用戶
await matrix.Send.To("group", room_id).At("@user:matrix.org").Text("你好")

# @所有人
await matrix.Send.To("group", room_id).AtAll().Text("公告通知")

# 組合使用：回覆 + @
await matrix.Send.To("group", room_id).Reply("$event_id").At("@user:matrix.org").Text("複合訊息")

# 發送 HTML 訊息
await matrix.Send.To("group", room_id).Html("<h1>標題</h1><p>內容</p>", fallback="標題\n內容")

# 發送通知訊息
await matrix.Send.To("group", room_id).Notice("系統通知")
```

### OneBot12 訊息支援

適配器支援傳送 OneBot12 格式的訊息，便於跨平台訊息相容：

```python
# 發送 OneBot12 格式訊息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await matrix.Send.To("user", dm_room_id).Raw_ob12(ob12_msg)

# 配合鏈式修飾
ob12_msg = [{"type": "text", "data": {"text": "回覆訊息"}}]
await matrix.Send.To("group", room_id).Reply("$event_id").Raw_ob12(ob12_msg)

# 複雜訊息
ob12_msg = [
    {"type": "text", "data": {"text": "看這張圖片："}},
    {"type": "image", "data": {"file": "https://example.com/image.png"}},
    {"type": "text", "data": {"text": "不錯吧？"}}
]
await matrix.Send.To("group", room_id).Raw_ob12(ob12_msg)

# 位置訊息（標準 location 段 → Matrix m.location；與文字共存時拆分為獨立事件）
ob12_msg = [
    {"type": "text", "data": {"text": "我在這裡"}},
    {"type": "location", "data": {"latitude": 39.9, "longitude": 116.4, "title": "北京市"}}
]
await matrix.Send.To("group", room_id).Raw_ob12(ob12_msg)
```

## 發送方法返回值

所有發送方法均返回一個 Task 對象，可以直接 await 獲取發送結果。返回結果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 執行狀態: "ok" 或 "failed"
    "retcode": 0,             // 返回碼
    "data": {...},            // 响應數據
    "message_id": "$event_id", // Matrix事件ID
    "message": "",            // 錯誤信息
    "matrix_raw": {...}       // 原始響應數據
}
```

錯誤碼規範見上文[標準化對齊](#標準化對齊)章節。

## 特有事件類型

需要 `platform=="matrix"` 檢測再使用本平台特性

### 核心差異點

1. **去中心化架構**：Matrix 是一個去中心化的通信協議，使用者ID格式為 `@user:server.domain`，房間ID格式為 `!room_id:server.domain`
2. **房間概念**：Matrix 不區分群聊和私聊，所有對話都是「房間」。適配器透過 DM（Direct Message）帳戶資料自動識別私聊房間
3. **Long Polling 同步**：使用 `/sync` API 進行長輪詢以獲取新事件，而非 WebSocket
4. **MXC URI**：媒體檔案透過 `mxc://server.domain/media_id` 格式引用
5. **HTML 富文本**：支援透過 `formatted_body` 發送 HTML 格式訊息
6. **表情回應**：支援訊息層級的表情回應（Reaction），有別於傳統的回覆訊息
7. **訊息編輯**：支援透過 `m.replace` 關係編輯已發送的訊息
8. **訊息撤回**：支援透過 `m.room.redaction` 撤回/刪除訊息

### 擴展欄位

- 所有特有欄位均以 `matrix_` 前綴標識
- 保留原始資料在 `matrix_raw` 欄位
- `matrix_raw_type` 標識原始Matrix事件類型（如 `m.room.message`、`m.room.member`）

### 特殊欄位範例

```python
# 群組訊息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "@user:matrix.org",
  "group_id": "!room_id:matrix.org",
  "matrix_room_id": "!room_id:matrix.org"
}

# 私聊訊息
{
  "type": "message",
  "detail_type": "private",
  "user_id": "@user:matrix.org",
  "matrix_room_id": "!dm_room_id:matrix.org"
}

# 表情回應
{
  "type": "notice",
  "detail_type": "matrix_reaction",
  "matrix_reaction_event_id": "$reacted_msg_id",
  "matrix_reaction_key": "👍"
}

# 訊息撤回
{
  "type": "notice",
  "detail_type": "matrix_redaction",
  "matrix_redacted_event_id": "$deleted_msg_id"
}

# 訊息編輯
{
  "type": "message",
  "detail_type": "group",
  "matrix_edit": True,
  "matrix_original_event_id": "$original_event_id"
}

# 線程訊息
{
  "type": "message",
  "detail_type": "group",
  "thread_id": "$thread_root_id"
}
```

### 訊息段類型

Matrix訊息根據 `msgtype` 自動轉換為對應的訊息段：

| msgtype | 轉換類型 | 說明 |
|---|---|---|
| m.text | `text` | 文本訊息 |
| m.notice | `text` | 通知訊息 |
| m.emote | `text` | 動作訊息 |
| m.image | `image` | 圖片訊息 |
| m.audio | `audio` | 音訊訊息（標準訊息段名為 `audio`；`voice` 是發送方法名，不是段名） |
| m.video | `video` | 影片訊息 |
| m.file | `file` | 檔案訊息 |
| m.location | `location` | 位置訊息（latitude/longitude 由 geo URI 解析） |

> 提及（mention）：訊息 content 中的 `m.mentions`（Matrix v1.11+ 規範）會轉換為標準 `mention` 段——
> `m.mentions.user_ids` → `mention(user_id=...)`，`m.mentions.room` → `mention(user_id="all")`。

訊息段結構範例：

```json
// 文本訊息（帶HTML）
{
  "type": "text",
  "data": {
    "text": "純文本內容",
    "html": "<b>HTML內容</b>"
  }
}

// 圖片訊息
{
  "type": "image",
  "data": {
    "url": "mxc://matrix.org/abc123",
    "filename": "photo.png",
    "matrix_mxc": "mxc://matrix.org/abc123",
    "info": {
      "mimetype": "image/png",
      "w": 800,
      "h": 600,
      "size": 123456
    }
  }
}

// 位置訊息（latitude/longitude 從 geo URI 解析）
{
  "type": "location",
  "data": {
    "latitude": 39.9,
    "longitude": 116.4,
    "matrix_geo_uri": "geo:39.9,116.4",
    "text": "北京市"
  }
}
```

### Event Mixin 方法

MatrixAdapter 註冊了以下事件混入方法，可在事件處理中直接調用：

| 方法 | 回傳類型 | 說明 |
|------|----------|------|
| `get_room_id()` | `str` | 獲取房間ID |
| `get_matrix_event_type()` | `str` | 獲取原始Matrix事件類型 |
| `get_matrix_sender()` | `str` | 獲取原始發送者ID |
| `get_reaction_key()` | `str` | 獲取回應表情 |
| `is_edited()` | `bool` | 判斷訊息是否為編輯訊息 |
| `is_notice()` | `bool` | 判斷訊息是否為 m.notice 類型 |

```python
@message.on_message()
async def handle_message(event):
    if event.get("platform") != "matrix":
        return

    room_id = event.get_room_id()
    event_type = event.get_matrix_event_type()
    sender = event.get_matrix_sender()
    is_edited = event.is_edited()
    is_notice = event.is_notice()
```

## Sync API 連接

### 同步流程

1. 使用 access_token 或 user_id + password 進行認證
2. 呼叫 `/_matrix/client/v3/account/whoami` 獲取 bot_user_id
3. 發出 connect 元事件
4. 執行初始同步（`/_matrix/client/v3/sync?timeout=0`）獲取 `next_batch` token
5. 發現 DM 房間（`/_matrix/client/v3/user/{user_id}/account_data/m.direct`）
6. 開始 Long Polling 同步迴圈（`/_matrix/client/v3/sync?since={next_batch}&timeout=30000`）
7. 處理每次同步回傳的新事件並轉換發出

### 心跳機制

- 適配器每 30 秒發出一次 `heartbeat` 元事件
- 連接成功時發出 `connect` 元事件
- 關閉時發出 `disconnect` 元事件

### 房間邀請

- 收到房間邀請（`invite` 狀態的房間）時，如果 `auto_accept_invites` 配置為 `true`（預設），適配器會自動加入房間
- 加入房間呼叫 `/_matrix/client/v3/join/{room_id}` 接口

## 端到端加密（E2EE）

適配器自 4.3.0 起原生支援加密房間的端到端加密（基於 matrix-nio[e2e] / vodozemac），`encryption_enabled = true` 啟用。

### 工作機制

- **同步**：啟用後同步走 nio E2EE 會話，裝置密鑰上傳、一次性密鑰補充、to-device 消息（Olm/Megolm 會話密鑰分發）全部自動處理；timeline 中的 `m.room.encrypted` 事件自動解密為明文事件再走統一轉換
- **發送**：目標房間為加密房間時自動分享 Megolm 會話並加密載荷；解密失敗的事件跳過並記錄警告
- **媒體**：加密房間中的媒體上傳為端到端加密（`m.file.encrypted`）；接收端媒體段攜帶 `matrix_encrypted_file`（JWK，含 url/key/iv/hashes），下載密文後可透過 `MatrixAdapter.decrypt_media(ciphertext, key, iv, sha256)` 解密
- **裝置**：`device_id` 自動解析（登入回應 → `/whoami` → 本地持久化），密碼重登復用同一裝置；`trust_all_devices = true`（預設）自動信任未驗證裝置（bot 場景慣例），`false` 為嚴格模式
- **降級**：E2EE 未啟用或 matrix-nio 未安裝時自動回退明文 REST 路徑，行為與舊版完全一致

### 模組側介面

- 事件 Mixin：`event.is_encrypted()` 判斷訊息是否來自加密房間
- 媒體段標記：`encrypted: true` 與 `matrix_encrypted_file`（JWK）
- 解密輔助：`MatrixAdapter.decrypt_media(file_bytes, key, iv, hash_value) -> bytes`

### 已知限制

- 不支援交叉簽名（cross-signing）與伺服器端密鑰備份（room key backup）
- 本地會話儲存目錄（`store_path`，預設 `data/matrix/<帳號名>`）刪除後歷史訊息無法解密
- 互動式 SAS（emoji）驗證暫未支援，計畫後續版本提供

## 使用示例

### 處理群組訊息

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

matrix = sdk.adapter.get("matrix")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "matrix":
        return
    if event.get("detail_type") != "group":
        return

    text = event.get_text()
    room_id = event.get("group_id")

    if text == "hello":
        await matrix.Send.To("group", room_id).Reply(
            event.get("message_id")
        ).Text("Hello!")
```

### 處理表情回應

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_reaction(event):
    if event.get("platform") != "matrix":
        return

    if event.get("detail_type") == "matrix_reaction":
        reaction_key = event.get("matrix_reaction_key")
        reacted_event_id = event.get("matrix_reaction_event_id")
        room_id = event.get_room_id()
        # 處理表情回應...
```

### 發送媒體訊息

```python
# 發送圖片（URL）
await matrix.Send.To("group", room_id).Image("https://example.com/image.png")

# 發送圖片（MXC URI）
await matrix.Send.To("group", room_id).Image("mxc://matrix.org/abc123")

# 發送圖片（二進制數據）
with open("image.png", "rb") as f:
    image_bytes = f.read()
await matrix.Send.To("group", room_id).Image(image_bytes)

# 發送圖片（本地檔案路徑）
await matrix.Send.To("group", room_id).Image("/path/to/image.png")

# 發送檔案（附檔名）
await matrix.Send.To("group", room_id).File("/path/to/document.pdf", filename="文件.pdf")
```

### 處理訊息編輯

```python
@message.on_message()
async def handle_edited_message(event):
    if event.get("platform") != "matrix":
        return

    if event.is_edited():
        original_id = event.get("matrix_original_event_id")
        # 處理編輯訊息...
```

### 監聽成員變更

```python
@notice.on_notice()
async def handle_member_change(event):
    if event.get("platform") != "matrix":
        return

    detail_type = event.get("detail_type")

    if detail_type == "group_member_increase":
        user_id = event.get("user_id")
        nickname = event.get("user_nickname")
        print(f"使用者 {nickname} ({user_id}) 加入了房間")

    elif detail_type == "group_member_decrease":
        user_id = event.get("user_id")
        operator_id = event.get("operator_id")
        print(f"使用者 {user_id} 被移除，操作者: {operator_id}")
```



### QQBot 适配

# QQBot平台特性文件

QQBotAdapter 是基於 QQ 官方機器人（QQ OpenAPI）協議構建的適配器，整合群聊、私聊、頻道等全場景功能，提供 OneBot12 標準事件、標準 Api 動作與請求操作介面。

---

## 文件資訊

- 對應模組版本: 5.3.3
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：QQ 官方機器人開發介面，支援群聊、私聊、頻道等多種場景
- 適配器名稱：QQBotAdapter
- 連接方式：**WebSocket 長連線**（預設）或 **Webhook HTTP 回調**（依帳戶設定，Ed25519 驗簽）
- 認證方式：appId + clientSecret 取得 access_token（7200s，提前45s自動刷新）
- API 根位址：`https://api.bot.qq.com`（v5 起官方統一域名，sandbox 已廢棄）
- OneBot12 兼容：訊息收發、事件、**標準Api 動作**、**請求操作**全面覆蓋
- 多帳戶：支援，`accounts` 下任意帳戶並行（可混合 websocket/webhook 模式）

## 配置說明

```toml
# config.toml
[QQBot_Adapter]
intents = "[0, 9, 12, 25, 26, 27]"   # 全域：訂閱的事件 intents（JSON陣列，支援事件名）

[QQBot_Adapter.accounts.default]
appid = "YOUR_APPID"                 # QQ 機器人應用 ID（必填）
secret = "YOUR_CLIENT_SECRET"        # QQ 機器人客戶端密鑰（必填）
mode = "websocket"                   # 事件接收方式：websocket / webhook
bot_id = ""                          # 機器人 ID（留空自動獲取；可手動填寫用於 Using() 定位）
gateway_url = ""                     # WebSocket 網關位址（留空透過 /gateway/bot 動態獲取）
api_base_url = "https://api.bot.qq.com"  # API 根位址（可自訂用於代理）
access_token_url = ""                # 自訂 token 介面（留空使用官方介面）
webhook_path = "/webhook"            # Webhook 回調路徑（mode=webhook 時生效）
enabled = true
```

**v5 破壞性變更：**
- `sandbox` 字段已廢棄：官方統一使用 `api.bot.qq.com`，舊配置中的 sandbox 會自動遷移並忽略（列印警告）
- 舊版扁平配置（`[QQBot_Adapter]` 下直接寫 appid/secret）會自動遷移到 `accounts.default`
- 框架為**軟依賴**：安裝適配器不會拉取框架版本；執行時檢測 `ErisPulse>=2.7.1` 並提示

**intents 說明（支援位序號或事件名）：**

| 位 | 事件名 | 說明 |
|----|--------|------|
| 0 | GUILDS | 頻道變更 |
| 1 | GUILD_MEMBERS | 頻道成員變更 |
| 9 | GUILD_MESSAGES | 頻道訊息（私域需審核） |
| 10 | GUILD_MESSAGE_REACTIONS | 頻道訊息表態 |
| 12 | DIRECT_MESSAGE | 頻道私信 |
| 24 | GROUP_MEMBER | 群成員變更（**v5 新增**） |
| 25 | GROUP_AND_C2C_EVENT | 群@訊息與私聊訊息 |
| 26 | INTERACTION | 交互事件（按鈕等） |
| 27 | MESSAGE_AUDIT | 消息審核事件 |
| 28 | FORUMS_EVENT | 論壇事件（僅私域） |
| 29 | AUDIO_ACTION | 音頻操作 |
| 30 | PUBLIC_GUILD_MESSAGES | 頻道訊息（公域） |

```toml
# 兩種寫法等價
intents = "[0, 9, 12, 25, 26, 27]"
intents = '["GUILDS", "GUILD_MESSAGES", "DIRECT_MESSAGE", "GROUP_AND_C2C_EVENT", "INTERACTION", "MESSAGE_AUDIT"]'
```

## 標準化對齊

本節說明適配器與 ErisPulse 標準化規範對齊的行為。規範詳情參見 SDK 文件《請求操作規範》（`docs/zh-TW/standards/request-action-spec.md`）與《API 回應規範》（`docs/zh-TW/standards/api-response.md`）。

### 錯誤碼規範化（5.3.x）

- **平台錯誤統一 34100**：QQ 官方 API 回傳錯誤時回傳 `retcode=34100`，原始回應（含官方 `code`/`message`）保留在 `qqbot_raw` 字段（媒體上傳失敗同樣使用 34100）
- **超時 33001**：API 調用超時回傳 `retcode=33001`（原 32000 不再使用）
- **撤回上下文缺失 10003**：`delete_message` 未找到訊息歸屬上下文時回傳 `retcode=10003`（參數錯誤）
- **請求族保留 34001/34003**：請求不存在或已過期回傳 `34001`；請求上下文缺少路由參數回傳 `34003`

| retcode | 說明 |
|---------|------|
| 0 | 成功 |
| 10001 | 參數缺失/端點為空 |
| 10002 | 不支援的動作 |
| 10003 | 無法確定發送目標/帳戶、撤回上下文缺失等參數錯誤 |
| 33000 | 網路/API 調用異常 |
| 33001 | 請求超時 |
| 34001 | 請求不存在或已過期（Request DSL） |
| 34003 | 請求上下文缺少路由參數（Request DSL） |
| 34100 | 平台業務錯誤（原始回應與官方 code 保留在 `qqbot_raw`） |

### 通知事件命名（5.3.x）

好友增刪通知事件統一為標準命名：

| 官方事件 | 轉換後 detail_type | 說明 |
|----------|-------------------|------|
| FRIEND_ADD | `friend_increase` | 好友新增（原 `friend_add` 已廢棄） |
| FRIEND_DEL | `friend_decrease` | 好友刪除（原 `friend_del` 已廢棄） |

### 請求上下文留存（5.3.2 起）

入群申請事件入口將 `request_id` 映射到申請上下文（群/申請人 openid）並快取（TTL 3600 秒、上限 512 條，請求處理成功後清除），執行審批時路由到 `POST /v2/groups/{group_openid}/approval_join_request/{member_openid}`。

### 擴展動作路由（5.3.x）

頻道成員權限查詢透過帶平台前綴的擴展動作提供：

```python
result = await qqbot.Api.call("qqbot.get_channel_member_permissions", channel_id="...", member_id="...")
```

### Stream 發送 read send_context

流式訊息（`.Stream()`）讀取 `send_context`：事件鏈內自動使用當前事件來源帳戶，顯式 `Using()` 指定的帳戶優先。

## 訊息發送

### 基礎發送

```python
from ErisPulse import sdk
qqbot = sdk.adapter.get("qqbot")

# 發送文字
await qqbot.Send.To("user", user_openid).Text("Hello World!")

# 群聊@訊息（自動使用 <qqbot-at-user id="x" /> 格式）
await qqbot.Send.To("group", group_openid).At("member_openid").Text("@你")
await qqbot.Send.To("group", group_openid).AtAll().Text("公告")

# 頻道訊息（@ 自動使用 <@user_id> 格式）
await qqbot.Send.To("channel", channel_id).Text("頻道訊息")

# 頻道私信（先建立會話）
dms = await qqbot.create_dms(user_id, source_guild_id)
await qqbot.Send.To("dms", dms["data"]["guild_id"]).Text("私信")

# 回覆訊息（被動回覆，自動攜帶 msg_id）
await qqbot.Send.To("group", group_openid).Reply(msg_id).Text("回覆內容")

# 多帳戶（Using/Account 指定帳戶名或 bot_id）
await qqbot.Send.Using("account2").To("group", group_openid).Text("來自第二個機器人")
```

### 富媒體

```python
# URL / 本地路徑 / 二進制三態支援；超過5MB自動分片上傳
await qqbot.Send.To("group", gid).Image("https://example.com/img.png")
await qqbot.Send.To("user", uid).Image("/path/to/local.png")
await qqbot.Send.To("user", uid).Voice(open("audio.mp3", "rb").read())
await qqbot.Send.To("user", uid).Video("https://example.com/v.mp4")
await qqbot.Send.To("user", uid).File(b"...", filename="doc.pdf")

# 頻道圖片走 multipart 直傳（file_image）
await qqbot.Send.To("channel", cid).Image(open("img.png", "rb").read())
```

`file_type` 映射：圖片=1、影片=2、語音=3、文件=4（按訊息段類型自動判定，`file` 段按副檔名推斷）。

### Markdown / Ark / Embed / Keyboard

```python
# 原生 Markdown
await qqbot.Send.To("group", gid).Markdown("# 标題\n- 列表項")

# 模板 Markdown
await qqbot.Send.To("user", uid).Markdown(template_id=1, kv=[{"key": "title", "value": "通知"}])
await qqbot.Send.To("user", uid).Markdown(custom_template_id="23456", kv=[...])

# Ark 模板
await qqbot.Send.To("user", uid).Ark(23, [{"key": "a", "value": "b"}])

# Embed（僅頻道/頻道私信）
await qqbot.Send.To("channel", cid).Embed({"title": "標題", "content": "內容"})

# 鍵盤（自動置為 markdown 類型並附帶 bot_appid）
keyboard = {"content": {"rows": [[{"label": "確認", "type": 2, "data": "ok"}]]}}
await qqbot.Send.To("group", gid).Keyboard(keyboard).Text("請選擇")

# 合併轉發（官方 md 無摺疊語法，渲染為引用列表；需原生 Markdown 權限，失敗自動回退純文字）
await qqbot.Send.To("group", gid).MergeForward(nodes)
```

### 流式訊息（v5 新增，單聊）

```python
# 一次性流式發送（input_state=10 直接完成）
await qqbot.Send.To("user", openid).Stream("回答內容")

# 多輪追加流式
r = await qqbot.stream_message(openid, "第一段", input_state=1, msg_id=被動msg_id)
stream_id = r["data"]["id"]
r = await qqbot.stream_message(openid, "第二段", stream_msg_id=stream_id, index=1, input_state=1)
r = await qqbot.stream_message(openid, "最後一段", stream_msg_id=stream_id, index=2, input_state=10)
```

### 撤回訊息

```python
# 標準 Api 動作：自動按訊息來源（群/私聊/頻道/私信）路由到對應撤回端點
await qqbot.Api.delete_message(message_id)
```

適配器自動登記收發訊息的歸屬目標，無需手動傳入 group_id/channel_id；上下文缺失時回傳 `retcode=10003`。

## OneBot12 標準Api 動作（v5 新增）

```python
# 機器人資訊
result = await qqbot.Api.get_self_info()

# 群管理
result = await qqbot.Api.get_group_info(group_openid)          # {group_id, group_name}
result = await qqbot.Api.get_group_member_list(group_openid)   # 自動分頁聚合
result = await qqbot.Api.get_group_member_info(group_openid, member_openid)

# 頻道
result = await qqbot.Api.get_guild_list()
result = await qqbot.Api.get_guild_info(guild_id)
result = await qqbot.Api.get_guild_member_list(guild_id)
result = await qqbot.Api.get_channel_list(guild_id)
result = await qqbot.Api.get_channel_info(guild_id, channel_id)
await qqbot.Api.set_channel_name(guild_id, channel_id, "新名稱")
await qqbot.Api.leave_channel(guild_id, channel_id)            # 刪除子頻道

# 元動作
result = await qqbot.Api.get_status()   # {"good": bool, "bots": [...]}
result = await qqbot.Api.get_version()  # {"impl": "ErisPulse-QQBotAdapter", "onebot_version": "12"}

# 多帳戶
result = await qqbot.Api.Using("account2").get_self_info()
```

支援的標準動作：`get_self_info` / `get_group_info` / `get_group_member_info` / `get_group_member_list` / `get_guild_info` / `get_guild_list` / `get_guild_member_info` / `get_guild_member_list` / `get_channel_info` / `get_channel_list` / `set_channel_name` / `leave_channel` / `delete_message` / `get_status` / `get_version` / `get_supported_actions`。不支援的動作回傳 `retcode=10002`（如 `get_friend_list`，QQ 官方無對應介面）。

## 請求操作（Request DSL，v5 新增）

`GROUP_JOIN_REQUEST`（入群申請）事件轉換為一對一互動的 `request` 事件，支援標準化審批：

```python
from ErisPulse.Core.Event import request as request_event

@request_event.on_request()
async def handle_join_request(event):
    if event.get("platform") != "qqbot":
        return
    # 自動審批通過
    result = await event.approve()
    # 或拒絕：await event.reject(comment="不符條件")
    # 或指定帳戶：await qqbot.Request(event["request_id"]).Using("account2").accept()
```

- `request_id` = 官方 `join_request_id`
- 適配器自動快取申請上下文（群/申請人 openid），執行時路由到 `POST /v2/groups/{group_openid}/approval_join_request/{member_openid}`
- 拒絕可附 `reject_reason`；上下文過期回傳 `retcode=34001`

也可以直接調用平台方法：

```python
await qqbot.approve_group_join(group_openid, member_openid, join_request_id, approve=True)
await qqbot.approve_group_join(group_openid, member_openid, approve=False, reject_reason="理由")
```

## 平台原生API 方法族

適配器暴露完整 QQ 官方 API（第一個參數多為目標 ID，`account_id` 可選指定帳戶）：

### 機器人 / 互動
`get_me()`、`reply_interaction(interaction_id, code=0)`

### 頻道（Guild）
`get_guilds()`、`get_guild(guild_id)`、`mute_guild_all(guild_id, mute_seconds)`、
`get_guild_roles` / `create_guild_role` / `update_guild_role` / `delete_guild_role`、
`get_guild_api_permission`、`demand_guild_api_permission(guild_id, channel_id, path, method, desc)`

### 子頻道（Channel）
`get_channels`、`get_channel`、`create_channel(guild_id, name, type=0, ...)`、`update_channel(channel_id, name=..., ...)`、`delete_channel`、
`get_channel_pins`、`pin_message`、`unpin_message`

### 頻道成員
`get_guild_members`、`get_guild_member`、`mute_guild_members`（批量/全頻道）、`mute_guild_member`、
`add_guild_member_role` / `remove_guild_member_role`、`kick_guild_member`

### 權限 / 公告 / 表態
`get_channel_role_permissions`、`update_channel_role_permissions`、`get_channel_member_permissions`（擴展動作 `qqbot.get_channel_member_permissions`）、`update_channel_member_permissions`、`create_announce`、
`add_reaction`、`delete_reaction`、`get_reaction_users`

### 日程 / 帖子 / 音頻
`get_schedules`、`get_schedule`、`create_schedule`、`update_schedule`、`delete_schedule`、
`get_threads`、`get_thread`、`publish_thread(channel_id, title, content, format=3)`、`delete_thread`、
`control_audio(channel_id, audio_url, text, status)`、`mic_online`、`mic_offline`

### 群管理（v2，**部分介面僅白名單機器人開放**）
```python
await qqbot.get_group_info_raw(group_openid)          # 群資訊
await qqbot.get_group_bot_state(group_openid)         # 機器人在群狀態
await qqbot.get_group_members(group_openid)           # 成員列表（含 next_cursor）
await qqbot.get_group_member(group_openid, member_openid)
await qqbot.batch_remove_group_members(group_openid, [member_openid], add_to_blacklist=False)
await qqbot.get_group_member_blacklist(group_openid)
await qqbot.update_group_member_blacklist(group_openid, "add", [member_openid])
await qqbot.get_group_join_requests(group_openid)     # 入群申請列表
await qqbot.approve_group_join(...)                   # 審批入群
await qqbot.get_group_restrict_setting(group_openid)  # 禁言設定
await qqbot.set_group_restrict(group_openid, [{"op": "add", "member_openid": "...", "mute_expire_at": 123}])
# 入群審批策略
await qqbot.get_join_approval_strategies()
await qqbot.create_join_approval_strategy(strategy_dict)
await qqbot.update_join_approval_strategy(strategy_id, **fields)
await qqbot.delete_join_approval_strategy(strategy_id)
await qqbot.execute_join_approval_strategy(strategy_id)
await qqbot.update_join_approval_strategy_whitelist(strategy_id, "add", [user_ids])
```

### 自訂選單 / 指令面板（v5 新增）
```python
# 全域自訂選單（僅 C2C 生效；子選單最多5項不可嵌套）
menu_items = [
    {"type": "send_message", "content": {"label": "幫助", "content": "/help"}},
    {"type": "link", "content": {"label": "官網", "content": "https://example.com"}},
]
await qqbot.update_custom_menu(menu_items)
result = await qqbot.get_custom_menu()

# 指令面板（scope: c2c/group/channel/dm；每機器人最多20個）
await qqbot.create_command_panel("c2c", [
    {"type": "command", "content": {"label": "查詢天氣", "content": "/weather"}},
    {"type": "link", "content": {"label": "更多", "content": "https://example.com"}},
], remark="面板備註", target_type="all")
await qqbot.get_command_panels("c2c")
await qqbot.get_command_panel(panel_id)
await qqbot.update_command_panel(panel_id, items)
await qqbot.delete_command_panel(panel_id)
await qqbot.update_command_panel_targets(panel_id, "add", user_openids=[...])
```

## WebSocket 連線

### 連線流程

1. appId + clientSecret 取得 access_token（`POST https://bots.qq.com/app/getAppAccessToken`）
2. 透過 `GET /gateway/bot` 動態取得網關位址（設定 `gateway_url` 時直接使用）
3. 收到 OP_HELLO（op=10），取得心跳間隔
4. 發送 OP_IDENTIFY（op=2）鑑權（intents 支援位運算組合）
5. 收到 READY，取得 session_id 與 bot_id，發送 connect meta 事件
6. 心跳循環（op=1）與事件分發（op=0）

### 斷線重連

- 最大重連 50 次，指數退避 `min(5 * 2^n, 300)` 秒
- 收到 OP_RECONNECT（op=7）保留會話（Resume）；OP_INVALID_SESSION（op=9）重新 Identify
- 收發正常時自動重置重連計數

### Token 管理

- access_token 有效期 7200 秒，**提前 45 秒自動刷新**（請求時懶惰檢查）
- 刷新失敗自動重試 3 次（遞增延遲）
- 請求頭：`Authorization: QQBot {token}` + **`X-Union-Appid: {appid}`**（v5 新增）

## Webhook 接入（v5 新增）

將帳戶 `mode` 設為 `webhook` 即可改用 HTTP 回調接收事件：

```toml
[QQBot_Adapter.accounts.mybot]
appid = "..."
secret = "..."
mode = "webhook"
webhook_path = "/webhook"    # 多 webhook 帳戶自動追加帳戶名避免衝突
```

- 適配器透過 ErisPulse router 註冊 HTTP 路由，啟動日誌會輸出完整回調位址
- **Ed25519 驗簽**：種子 = secret 循環填補至 32 位元組；驗證 `X-Signature-Ed25519` 對 `X-Signature-Timestamp + body` 的簽名
- 自動處理 op=13 簽名驗證握手（回調位址配置校驗）與 op=0 事件分發
- 依賴 `cryptography` 庫（已隨適配器安裝）

## 事件訂閱與 openid 體系

1. QQBot 使用 openid 體系而非QQ號，使用者/群標識均為 openid 字串
2. 群訊息預設僅在使用者@機器人時收到（`GROUP_AT_MESSAGE_CREATE`）
3. **接收全部群訊息**：需在 [QQ開放平台](https://q.qq.com/) 機器人管理後台開啟相應權限（無API可設定）；開通後非@群訊息以 `GROUP_MESSAGE_CREATE` 推送，適配器已完整支援轉換（標記 `qqbot_is_at_message=false`；若訊息中含@機器人標記則自動識別為@訊息）
4. **@檢測**：QQ 的"被@"由事件名承載，且群訊息 @ 標記為 `<@{群空間openid}>`（與 READY bot_id 不同 id 體系）。適配器自動解析兩種標記風格並注入/歸一化機器人 mention 段，保證 `on_at_message()`/`is_at_message()` 可用；同時自動學習機器人在各群的 openid，使"接收全部群訊息"模式下的 `GROUP_MESSAGE_CREATE` 中@訊息也能被識別（原始 openid 保留在 mention 段 `data.qqbot_openid`）
5. 被動回覆：群/私聊訊息需攜帶 `msg_id` 或 `event_id`，適配器自動快取並附加
6. `event_id` 不能與富媒體混發（官方限制），適配器自動降級處理
7. 發送可能觸發審核，結果透過 `qqbot_audit_pass` / `qqbot_audit_reject` 事件通知
8. 程式退出調用 `shutdown()` 釋放資源

## 使用範例

### 處理群訊息（@檢測）

```python
from ErisPulse.Core.Event import message

@message.on_at_message()
async def handle_at(event):
    if event.get("platform") != "qqbot":
        return
    text = event.get_text()
    if text == "簽到":
        await event.reply("已簽到")
```

### 處理按鈕互動

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("detail_type") != "qqbot_interaction":
        return
    button_id = event.get("qqbot_button_id")
    await qqbot.reply_interaction(event.get("qqbot_interaction_id"), code=0)
    if button_id == "確認":
        await qqbot.Send.To("group", event.get("group_id")).Text("已確認")
```

### 多帳戶啟動

```toml
[QQBot_Adapter.accounts.bot_a]
appid = "A_APPID"
secret = "..."
enabled = true

[QQBot_Adapter.accounts.bot_b]
appid = "B_APPID"
secret = "..."
mode = "webhook"
enabled = true
```

兩個帳戶並行啟動：bot_a 走 WebSocket，bot_b 走 Webhook，互不影響。



### 云湖适配

# 雲湖平台特性文件

YunhuAdapter 是基於雲湖協議建構的適配器，整合了所有雲湖功能模組，提供統一的事件處理和訊息操作介面。

---

## 文件資訊

- 對應模組版本: 4.7.0
- 維護者: ErisPulse
- 最後更新: 2026-12-13

## 基本資訊

- 平台簡介：雲湖（Yunhu）是一個企業級即時通訊平台
- 適配器名稱：YunhuAdapter
- 多帳號支援：支援透過 bot_id 識別並設定多個雲湖機器人帳號
- 鏈式修飾支援：支援 `.Reply()` 等鏈式修飾方法
- OneBot12相容：支援發送 OneBot12 格式訊息

## v5 範式更新（4.4.0）

本適配器已完成 v5 範式對齊（增量升級，API 相容）：

- **官方服務端API全集**（Api DSL 扩展方法）：編輯訊息、批量發送、訊息列表、使用者/全局看板、群成員禁言、移除群成員、群訊息類型控制、群標籤 CRUD、使用者打標籤
- **標準 keyboard 段**（跨平台互動元件標準）：{"type": "keyboard", "data": {"rows": [[{"label", "type": "callback|link", "data"}]]}} 段自動轉換為雲湖 buttons；.Buttons(rows) / .Keyboard(rows) 修飾器接受通用結構（原生結構向後相容）
- **互動回調標準字段**：按鈕點擊/A2UI 事件包含 interaction_id / button_data 標準字段
- **spawn_background 任務歸屬**：WS 連接任務改用 `runtime.spawn_background`
- **框架軟依賴**：運行時檢測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌

### 平台擴展動作（call / Api 方法）

```python
from ErisPulse import sdk
yunhu = sdk.adapter.get("yunhu")

# Api 方法（官方服務端API）
await yunhu.Api.edit_message(msg_id, recv_id, "group", "text", {"text": "新內容"})
await yunhu.Api.batch_send(["userId1", "userId2"], "text", {"text": "公告"})
await yunhu.Api.get_message_list(group_id, "group", before=10)
await yunhu.Api.set_user_board(chat_id, "group", "看板內容", expire_time=3600)
await yunhu.Api.dismiss_global_board()
await yunhu.Api.gag_group_member(group_id, user_id, 600)      # 禁言600秒，0=解除
await yunhu.Api.remove_group_member(group_id, user_id)
await yunhu.Api.set_group_msg_type_limit(group_id, "text,image")
await yunhu.Api.create_group_tag(group_id, "VIP", color="#FF5733")
await yunhu.Api.add_user_tag(group_id, user_id, "VIP")

# 按鈕點擊回調（標準字段）
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_button(event):
    if event.get("platform") == "yunhu" and event.get("button_data"):
        data = event["button_data"]     # 跨平台統一取值
        interaction_id = event["interaction_id"]
```

> 完整標準說明見 [跨平台互動元件標準](../standards/standardization-guide.md)。

## v4.7.0 官方開放 API 升級

本版本對齊雲湖官方文件 v2 的服務端 API 與事件欄位：

- **官方群組查詢**：`get_group_list`（GET /bot/groups）、`get_group_member_list` / `get_group_member_info`（GET /group/members，需群組管理者開啟成員列表授權）
- **機器人資訊官方化**：`get_self_info` 使用 GET /bot/info（含停用/封禁狀態）；啟動 bot_id 獲取改用官方介面，空群探測僅作兜底
- **群資訊官方化**：`get_group_info` 使用 GET /group/info，回傳權限（allowEditGroupInfo 等）、訊息類型限制與封禁狀態
- **@ 通知**：群訊息發送寫入 `content.at` 用戶 ID 列表（被 @ 用戶會收到通知）
- **按鈕規範**：標準化按鈕行輸出 `text` / `actionType`（1 跳轉、2 複製、3 點擊回報）；原生 `{text, actionType}` 結構原樣透傳
- **內容類型**：新增文章 `yunhu_post`、音視訊通話 `yunhu_live` 與未知類型降級段 `yunhu_content`
- **錯誤碼**：平台 1002 → 10003；1003/1004/1005/1007 → 34100（message 透傳）
- **媒體限制**：上傳圖片上限 10MB、音訊/檔案上限 20MB；禁言時長僅接受 0/600/3600/21600/43200/-1
- **未識別事件**：改為 `notice` + `detail_type="yunhu.unrecognized_event"`（不再產出 `type="unknown"`）

## 標準化對齊（4.6.2）

本版本完成適配器標準化對齊，回應結構與錯誤碼遵循 [API 回應規範](../standards/api-response.md)。

### 帳戶與多帳戶封閉

- **事件注入 `self.account_id`**（內部帳戶名）：接收到的事件 `self` 對象攜帶產生該事件的帳戶名，`event.reply()` 會自動路由到**受理該事件的帳戶**，多帳戶場景無需再手動 `Using(bot_id)`
- **`call_api` 雙兼容字段**：`account_id`（標準名）/ `_account_id`（舊名）均可指定帳戶，框架 ApiDSL（`Api.Using(...)`）自動適配
- **`Send` 讀取 `send_context`**（事件帳戶兜底）：在事件處理上下文中調用 `Send` 時預設回落到來源帳戶

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 網路錯誤 | 連接雲湖伺服器失敗等網路類異常 |
| 34100 | 平台失敗 | 雲湖回傳失敗；原始回應保留在 `yunhu_raw` |
| 10002 | 不支援 | 資源不存在（機器人/使用者/群不存在）或平台無對應能力的標準動作 |
| 10003 | 參數錯誤 | 缺少或無效參數 |

> **4.6.2 變化**：適配器補齊 `_platform` 後，`make_response` 由框架自動攜帶 `yunhu_raw`，平台失敗統一回傳 `34100`；"機器人/使用者/群不存在" 從 `34001` 調整為 `10002`（資源不存在）。

### 回應結構調整

原回應頂層的非標準 `self` 字段移入 `data.self_info`（含 bot_id），頂層僅保留標準字段與 `yunhu_raw`：

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "self_info": {"user_id": "bot_id"},
    "messageInfo": {"msgId": "..."}
  },
  "message_id": "123456",
  "message": "",
  "yunhu_raw": {}
}
```

### 未知事件不再靜默丟棄

無法識別的雲湖事件現產出 `type="unknown"` 事件（`detail_type` 為原始事件類型，原始數據保留在 `yunhu_raw`）並輸出 warning 日誌，模組可據此排查未接入的事件類型。

### 平台擴展方法約定

歷史平台擴展方法（`edit_message` / `batch_send` / `set_user_board` / `gag_group_member` / `create_group_tag` 等）繼續保留可用；**新增平台擴展統一走 `Api.call("yunhu.xxx", **params)`**（見下文「平台擴展動作」）。

---

## 支援的訊息發送類型

所有發送方法均透過鏈式語法實現，例如：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("user", user_id).Text("Hello World!")
```

支援的發送類型包括：
- `.Text(text: str)`：發送純文字訊息。
- `.Html(html: str)`：發送HTML格式訊息。`.HTML(html)` 為別名（與標準 Send 方法命名保持一致）。
- `.Markdown(markdown: str)`：發送Markdown格式訊息。
- `.MergeForward(nodes, title="合併聊天記錄")`：發送合併轉發訊息（渲染為 `<details>` 折疊 HTML 卡片，經 html 通道發出）。
- `.A2UI(text: str)`：發送A2UI格式訊息。
- `.Image(file: bytes, stream: bool = False, filename: str = None)`：發送圖片訊息，支援流式上傳和自訂檔案名。
- `.Video(file: bytes, stream: bool = False, filename: str = None)`：發送影片訊息，支援流式上傳和自訂檔案名。
- `.File(file: bytes, stream: bool = False, filename: str = None)`：發送檔案訊息，支援流式上傳和自訂檔案名。
- `.Batch(target_ids: List[str], message: str, content_type: str = "text", **kwargs)`：批量發送訊息。
- `.Edit(msg_id: str, text: str, content_type: str = "text", buttons: List = None)`：編輯已有訊息。
- `.Recall(msg_id: str)`：撤回訊息。
- `.Board(content: str, content_type: str = "text")`：發布公告看板。作用域由 `To()` 推斷（指定目標=本地看板，未指定=全球看板）。鏈式修飾：`.Expire(duration)` 相對過期（秒）、`.ExpireAt(timestamp)` 絕對過期（秒級時間戳）、`.ForMember(member_id)` 群成員看板；**內容為空時自動轉為撤銷看板**。仍相容舊式 `Board("local", "公告")` 显式 scope 寫法。
- `.DismissBoard()`：撤銷公告看板。作用域同樣由 `To()` 推斷，支援 `.ForMember(member_id)`；仍相容舊式 `DismissBoard("local")` 寫法。
- `.Stream(content_type: str, content_generator: AsyncGenerator, **kwargs)`：發送流式訊息。

### 群組管理方法

所有群組管理方法需要透過鏈式語法指定群組，例如：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("group", group_id).Kick(user_id)
```

- `.Kick(user_id: str)`：移除群成員。機器人需要`允許移除群成員`權限。
- `.Ban(user_id: str, duration: int = 600)`：使用者禁言。`duration`為禁言時長（秒），0為解禁，-1為永久禁言。機器人需要`允許禁言使用者`權限。
- `.CreateTag(tag: str, color: str = None, desc: str = None, sort: int = None)`：建立群標籤。`color`格式為#RRGGBB，`sort`越小越靠前。機器人需要`允許控制標籤組`權限。
- `.EditTag(tag: str, new_tag: str = None, color: str = None, desc: str = None, sort: int = None)`：修改群標籤。各參數可選，不傳則不修改。機器人需要`允許控制標籤組`權限。
- `.DeleteTag(tag: str)`：刪除群標籤。機器人需要`允許控制標籤組`權限。
- `.GetTagList()`：獲取群標籤列表。回傳包含`list`陣列的回應資料。
- `.AddUserTag(user_id: str, tag: str)`：給使用者添加標籤。機器人需要`允許控制標籤組`權限。
- `.RemoveUserTag(user_id: str, tag: str)`：給使用者移除標籤。機器人需要`允許控制標籤組`權限。
- `.SetMsgTypeLimit(types: str)`：控制群內訊息類型。`types`為訊息類型名稱，多個用逗號分隔（如`"text,image,video"`），空字串表示不限制。機器人需要`允許修改群資訊`權限。

### 訊息查詢方法

獲取指定會話（使用者/群）的歷史訊息列表，需要透過鏈式語法指定目標，例如：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

result = await yunhu.Send.To("group", group_id).GetMessages(before=10)
```

- `.GetMessages(message_id: str = None, before: int = None, after: int = None)`：獲取會話歷史訊息。回傳包含`list`陣列和`total`總數的回應資料。
  - `message_id`：訊息ID（可選）。不填時配合`before`回傳最近的N條訊息。
  - `before`：回傳指定訊息ID前N條。
  - `after`：回傳指定訊息ID後N條。
  - > **注意：** `before` 和 `after` 至少需指定一個且大於0，否則伺服器不會回傳任何訊息。

Board 作用域由 `To()` 自動推斷：
- 指定 `To(target_type, target_id)` → 本地看板（指定使用者/群組）
- 未指定 `To()` → 全球看板

```python
# 本地看板（60 秒後相對過期）
await yunhu.Send.To("group", group_id).Expire(60).Board("公告", content_type="markdown")

# 群成員看板（僅指定成員可見）
await yunhu.Send.To("group", group_id).ForMember(user_id).Board("僅你可見")

# 絕對時間戳過期
await yunhu.Send.To("group", group_id).ExpireAt(1785208268).Board("指定時間過期")

# 全球看板
await yunhu.Send.Board("全球公告")

# 清空本地看板（內容為空 → 自動撤銷）
await yunhu.Send.To("group", group_id).Board("")
```

### 按鈕參數說明

`buttons` 參數是一個嵌套列表，表示按鈕的佈局和功能。每個按鈕物件包含以下欄位：

| 欄位         | 類型   | 是否必填 | 說明                                                                 |
|--------------|--------|----------|----------------------------------------------------------------------|
| `text`       | string | 是       | 按鈕上的文字                                                         |
| `actionType` | int    | 是       | 動作類型：<br>`1`: 跳轉 URL<br>`2`: 複製<br>`3`: 點擊彙報            |
| `url`        | string | 否       | 當 `actionType=1` 時使用，表示跳轉的目標 URL                         |
| `value`      | string | 否       | 當 `actionType=2` 時，該值會複製到剪貼簿<br>當 `actionType=3` 時，該值會發送給訂閱端 |

範例：
```python
buttons = [
    [
        {"text": "複製", "actionType": 2, "value": "xxxx"},
        {"text": "點擊跳轉", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "彙報事件", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu.Send.To("user", user_id).Buttons(buttons).Text("帶按鈕的訊息")
```
> **注意：**
> - 只有使用者點擊了**按鈕彙報事件**的按鈕才會收到推送，**複製**和**跳轉URL**均無法收到推送。

### 鏈式修飾方法（可組合使用）

鏈式修飾方法回傳 `self`，支援鏈式呼叫，必須在最終發送方法前呼叫：

- `.Reply(message_id: str)`：回覆指定訊息。
- `.At(user_id: str)`：@指定使用者。
- `.AtAll()`：@所有人。
- `.Buttons(buttons: List)`：新增按鈕。

### 鏈式呼叫範例

```python
# 基礎發送
await yunhu.Send.To("user", user_id).Text("Hello")

# 回覆訊息
await yunhu.Send.To("group", group_id).Reply(msg_id).Text("回覆訊息")

# 回覆 + 按鈕
await yunhu.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("帶回覆和按鈕的訊息")
```

### 群組管理範例

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 移除群成員
await yunhu.Send.To("group", group_id).Kick(user_id)

# 使用者禁言（10分鐘）
await yunhu.Send.To("group", group_id).Ban(user_id, duration=600)

# 解除禁言
await yunhu.Send.To("group", group_id).Ban(user_id, duration=0)

# 永久禁言
await yunhu.Send.To("group", group_id).Ban(user_id, duration=-1)

# 建立群標籤
await yunhu.Send.To("group", group_id).CreateTag("VIP使用者", color="#FF5733", desc="VIP會員")

# 修改群標籤
await yunhu.Send.To("group", group_id).EditTag("VIP使用者", new_tag="SVIP使用者", color="#33C4FF")

# 刪除群標籤
await yunhu.Send.To("group", group_id).DeleteTag("VIP使用者")

# 獲取群標籤列表
result = await yunhu.Send.To("group", group_id).GetTagList()

# 給使用者添加標籤
await yunhu.Send.To("group", group_id).AddUserTag(user_id, "VIP使用者")

# 移除使用者標籤
await yunhu.Send.To("group", group_id).RemoveUserTag(user_id, "VIP使用者")

# 設定訊息類型限制
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("text,image,video")

# 取消訊息類型限制
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("")
```

### 訊息查詢範例

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 獲取群最近10條訊息（共回傳10條）
result = await yunhu.Send.To("group", group_id).GetMessages(before=10)

# 獲取群中指定訊息ID前10條（共回傳11條）
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10)

# 獲取群中指定訊息ID前後各10條（共回傳21條）
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10, after=10)

# 獲取使用者會話歷史訊息
result = await yunhu.Send.To("user", user_id).GetMessages(message_id="msg_xxx", before=10)
```

### OneBot12訊息支援

適配器支援發送 OneBot12 格式訊息，便於跨平台訊息相容：

- `.Raw_ob12(message: List[Dict], **kwargs)`：發送 OneBot12 格式訊息。

```python
# 發送 OneBot12 格式訊息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu.Send.To("user", user_id).Raw_ob12(ob12_msg)

# 配合鏈式修飾
ob12_msg = [{"type": "text", "data": {"text": "回覆訊息"}}]
await yunhu.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

## 標準 API 動作（ApiDSL）

> [!NOTE]  
> 本特性需要 ErisPulse **2.7.0+** 且 YunhuAdapter **4.3.0+**。

除了 `Send` 鏈式發送，適配器還提供 `Api` 內部類，暴露 OneBot12 標準 API 動作與雲湖平台擴展動作。所有方法返回標準響應格式。

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 信息查詢（get_self_info/get_group_info/get_group_list 等走官方開放 API；get_user_info 走公開 Web API）
result = await yunhu.Api.get_self_info()              # 机器人自身信息（含封禁状态）
result = await yunhu.Api.get_user_info("7058262")     # 任意用户信息（公开 Web API）
result = await yunhu.Api.get_group_info("635409929")  # 群信息（含机器人权限）
result = await yunhu.Api.get_group_list()             # 机器人所在群列表
result = await yunhu.Api.get_group_member_list("635409929")  # 群成员（需授权）
result = await yunhu.Api.get_status()                 # 运行状态
result = await yunhu.Api.get_version()                # 版本信息

# 文件操作
result = await yunhu.Api.upload_file(type="path", name="a.png", path="./a.png")
result = await yunhu.Api.get_file("https://chat-file.jwznb.com/xxx")

# 撤回消息（需额外提供 chat_id + chat_type）
await yunhu.Api.delete_message("msg_id", chat_id="123", chat_type="group")

# 多账户：指定 Bot 账号
info = await yunhu.Api.Using("bot1").get_self_info()
```

### 支持的标准动作

| 方法 | 说明 | 数据来源 |
|------|------|---------|
| `get_self_info()` | 机器人自身信息 | 官方开放 API（GET /bot/info；失败回退公开 Web API） |
| `get_user_info(user_id)` | 用户信息（任意用户可查） | 公开 Web API（user/homepage） |
| `get_group_info(group_id)` | 群信息（资料/权限/封禁/消息类型限制） | 官方开放 API（GET /group/info） |
| `get_group_list(page=1, size=20)` | 机器人所在群列表 | 官方开放 API（GET /bot/groups） |
| `get_group_member_list(group_id, page=1, size=100)` | 群成员列表（需成员列表授权） | 官方开放 API（GET /group/members） |
| `get_group_member_info(group_id, user_id)` | 单个群成员信息（分页扫描匹配） | 官方开放 API（GET /group/members） |
| `upload_file(*, type, name, ...)` | 上传文件（image/video/file，图片 10MB、视频/文件 20MB 上限）；`call_api("upload_file", ...)` 同路由 | Bot 开放 API |
| `get_file(file_id)` | 获取文件（file_id 即 URL，自动携带 Referer 下载并返回 base64）；`call_api("get_file", ...)` 同路由 | 代理下载 |
| `delete_message(message_id, *, chat_id, chat_type)` | 撤回消息 | Bot 开放 API（/bot/recall） |
| `get_status()` | 运行状态（本地应答） | 适配器本地 |
| `get_version()` | 版本信息（本地应答） | 适配器本地 |
| `get_supported_actions()` | 支持的动作名列表（本地应答，不依赖账户与网络）；`call_api("get_supported_actions")` 同 | 适配器本地 |

#### 动作声明（get_supported_actions）

data 为排序动作名数组，仅列适配器侧有本地实现的标准动作：

`delete_message` / `get_file` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `get_self_info` / `get_status` / `get_supported_actions` / `get_user_info` / `get_version` / `upload_file`

- `delete_message` 需额外 `chat_id` + `chat_type`（缺省返回 10003）；`upload_file` 自动判定 image/video/file 类别
- 未实现的标准动作（见下节）在账户解析与网络之前本地返回 10002，不列入声明
- 平台端点（如 `/bot/send`）与 `yunhu.*` 扩展动作透传开放 API，不列入声明
- `send_message` 经 Send DSL 发送，不在 call_api 动作声明内；`call_api("send_message")` 直调返回 10002

#### 媒体消息与防盗链（4.6.3）

雲湖媒體 CDN（`chat-img.jwznb.com` 等）啟用 **Referer 防盜鏈**：裸 `GET` 一律 `403`，必須攜帶 `Referer: https://im.jwzhd.com/`。

- 收到媒體消息（image/video/file/audio）時，事件內媒體段的 `data.headers.Referer` 已附帶該值；自行下載的模組請攜帶此頭
- 或者直接用 `call_api("get_file", file_id=<url>)`，適配器代理下載並返回 base64（自動處理防盜鏈）

```python
seg = event["message"][0]          # {"type": "image", "data": {...}}
img = await bot.call_api("get_file", file_id=seg["data"]["url"])
raw_bytes = base64.b64decode(img["data"]["base64"])
```

> **注意**：`get_user_info` 通過**非官方公開 Web API**（chat-web-go.jwzhd.com）實現；`get_self_info` / `get_group_info` 已切換到官方開放 API；`get_self_info` 失敗時回退公開 Web API。失敗統一返回標準錯誤響應。

### 不支持的标准动作

以下标准动作雲湖無對應 API，調用時返回 `retcode=10002`（不支持的操作）：
- `get_friend_list`（Bot 開放 API 的"機器人用戶列表"尚在待上線狀態）
- `set_group_name` / `leave_group`
- 頻道（Guild）體系動作：`get_guild_info` / `get_guild_list` / `set_guild_name` / `get_guild_member_info` / `get_guild_member_list` / `leave_guild` / `get_channel_info` / `get_channel_list` / `set_channel_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel`
- 元動作 `get_latest_events`
- `send_message`（僅 `call_api` 直調；發送請走 Send DSL）
- `upload_file_fragmented` / `get_file_fragmented`（含 prepare/transfer/finish 階段方法；雲湖無分片傳輸接口）

### 平台擴展動作

透過 `Api.call("yunhu.xxx", **params)` 調用雲湖特有動作（參數採用 OB12 風格命名，適配器自動翻譯為雲湖字段）：

| 扩展动作 | 说明 | 等价 Send 方法 |
|---------|------|---------------|
| `yunhu.recall` | 撤回消息（msg_id, chat_id, chat_type） | `Send.To(...).Recall(msg_id)` |
| `yunhu.kick` | 移除群成员（group_id, user_id） | `Send.To("group", g).Kick(uid)` |
| `yunhu.ban` | 禁言（group_id, user_id, duration） | `Send.To("group", g).Ban(uid, duration)` |
| `yunhu.unban` | 解除禁言（group_id, user_id） | `Send.To("group", g).Ban(uid, duration=0)` |
| `yunhu.tag.create/edit/delete/list` | 群标签 CRUD（group_id, ...） | `Send.To("group", g).CreateTag(...)` 等 |
| `yunhu.tag.relate` / `yunhu.tag.relate_cancel` | 給用戶添加/移除標籤 | `Send.To("group", g).AddUserTag(...)` 等 |
| `yunhu.set_member_title` / `yunhu.unset_member_title` | **成员头衔语义别名**（标签≈头衔，内部映射到 tag.relate） | — |
| `yunhu.msg_type_limit` | 群消息类型限制（group_id, type） | `Send.To("group", g).SetMsgTypeLimit(...)` |
| `yunhu.get_messages` | 获取历史消息（chat_id, chat_type, message_id?, before?, after?） | `Send.To(...).GetMessages(...)` |
| `yunhu.bot_info` | 公开 bot-info 查询（bot_id） | — |
| `yunhu.user_homepage` | 公开用户主页查询（user_id） | — |

```python
# 平台扩展示例
await yunhu.Api.call("yunhu.kick", group_id="123", user_id="456")
await yunhu.Api.call("yunhu.set_member_title", group_id="123", user_id="456", title="VIP")
result = await yunhu.Api.call("yunhu.get_messages", chat_id="123", chat_type="group", before=10)
```

> **标签与头衔**：雲湖的"标签"语义等同 OneBot12 群成员 `title`。`yunhu.set_member_title` 是 `yunhu.tag.relate` 的原生语义别名，二者内部映射到同一端点。群消息事件中发送者角色由 `senderUserLevel` 映射到标准 `role` 字段（owner/admin/member）。

## 發送方法回傳值

所有發送方法均回傳一個 Task 物件，可以直接 await 獲取發送結果。回傳結果遵循 ErisPulse 適配器標準化回傳規範：

```python
{
    "status": "ok",           // 執行狀態
    "retcode": 0,             // 回傳碼
    "data": {...},            // 回應資料（self_info 含 bot_id，見「回應結構調整」）
    "message_id": "123456",   // 訊息ID
    "message": "",            // 錯誤資訊
    "yunhu_raw": {...}        // 原始回應資料
}
```

> **4.6.2 變化**：原回應頂層的非標準 `self` 字段已移入 `data.self_info`。獲取 bot_id 請改用 `result["data"]["self_info"]["user_id"]`。

## 特有事件類型

需要 platform=="yunhu" 檢測再使用本平台特性

### 核心差異點

1. 特有事件類型：
    - 表單（如表單指令）：yunhu_form
    - 表情包/貼紙訊息段：yunhu_expression
    - 文章訊息段：yunhu_post（post_id/post_title/post_content/post_content_type）
    - 音視頻通話訊息段：yunhu_live（live_video/live_audio）
    - 按鈕點擊：yunhu_button_click
    - A2UI按鈕點擊：yunhu_a2ui_button
    - 機器人設定：yunhu_bot_setting
    - 快捷選單：yunhu_shortcut_menu
    - 未識別事件：notice + `detail_type="yunhu.unrecognized_event"`（原始類型在 yunhu_raw_type）
    - 未識別訊息類型：yunhu_content 訊息段（原始 content 保留）
2. 標準欄位擴展（4.3.0+）：
    - 訊息事件新增標準 `role` 欄位（由雲湖 `senderUserLevel` 映射為 `owner`/`admin`/`member`）
    - 新增 `user_avatar` 欄位（發送者頭像 URL）
3. 擴展欄位：
    - 所有特有欄位均以yunhu_前綴標識
    - 保留原始資料在yunhu_raw欄位
    - 私聊中self.user_id表示機器人ID

### 特殊欄位示例

```python
# 表單命令
{
  "type": "message",
  "detail_type": "private",
  "yunhu_command": {
    "name": "表單指令名",
    "id": "指令ID",
    "form": {
      "字段ID1": {
        "id": "字段ID1",
        "type": "input/textarea/select/radio/checkbox/switch",
        "label": "字段標籤",
        "value": "字段值"
      }
    }
  }
}

# 按鈕事件
{
  "type": "notice",
  "detail_type": "yunhu_button_click",
  "user_id": "點擊按鈕的用戶ID",
  "user_nickname": "用戶暱稱",
  "message_id": "訊息ID",
  "yunhu_button": {
    "id": "按鈕ID（平台未提供時為空）",
    "value": "按鈕值",
    "msg_id": "訊息ID",
    "recv_id": "接收者ID",
    "recv_type": "接收者類型"
  }
}

# A2UI按鈕事件
{
  "type": "notice",
  "detail_type": "yunhu_a2ui_button",
  "user_id": "操作用戶ID",
  "user_nickname": "用戶暱稱",
  "message_id": "訊息ID",
  "yunhu_a2ui": {
    "recv_id": "接收者ID",
    "recv_type": "接收者類型",
    "action_name": "操作名稱",
    "source_component_id": "來源組件ID",
    "form_context": {},
    "interaction_json": "交互資料JSON字串"
  }
}

### 按鈕點擊事件處理示例

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    """處理雲湖通知事件

    使用通用的 on_notice() 裝飾器來處理所有通知事件，
    然後透過 detail_type 區分不同類型的通知
    event.reply() 會自動透過雲湖平台回覆
    """

# 檢查是否是按鈕點擊事件
    if event.get("detail_type") == "yunhu_button_click":
        user_id = event.get_user_id()
        user_nickname = event.get_user_nickname()
        button_value = event.get("yunhu_button", {}).get("value", "")

        print(f"使用者 {user_nickname}({user_id}) 點擊了按鈕: {button_value}")

# 使用 event.reply() 自動回覆（會根據平台自動選擇正確的發送方式）
        if button_value == "confirm":
            await event.reply("你點擊了確認按鈕！")
        elif button_value == "cancel":
            await event.reply("操作已取消")
        else:
            await event.reply(f"收到你的選擇: {button_value}")

# 處理快捷選單事件
    elif event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get("yunhu_menu", {}).get("id", "")
        await event.reply(f"觸發了快捷選單: {menu_id}")

# 處理機器人設定變更
    elif event.get("detail_type") == "yunhu_bot_setting":
        settings = event.get("yunhu_setting", {})
        await event.reply(f"設定已更新: {settings}")

# 處理A2UI按鈕事件
    elif event.get("detail_type") == "yunhu_a2ui_button":
        a2ui = event.get("yunhu_a2ui", {})
        action_name = a2ui.get("action_name", "")
        form_context = a2ui.get("form_context", {})
        await event.reply(f"A2UI操作: {action_name}, 表單資料: {form_context}")
```

### 使用鏈式呼叫發送帶按鈕訊息

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

buttons = [
    [
        {"text": "確認", "actionType": 3, "value": "confirm"},
        {"text": "取消", "actionType": 3, "value": "cancel"},
        {"text": "檢視詳情", "actionType": 1, "url": "http://example.com/detail"}
    ]
]

# 發送帶按鈕的訊息到群組
await yunhu.Send.To("group", "123456").Buttons(buttons).Text("請確認以下操作")

# 發送帶按鈕的訊息到使用者私聊
await yunhu.Send.To("user", "789").Buttons(buttons).Text("請選擇你的偏好設定")
```

### 發送A2UI訊息

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

# 發送A2UI訊息
await yunhu.Send.To("user", user_id).A2UI("A2UI互動卡片內容")
```

# 機器人設定
{
  "type": "notice",
  "detail_type": "yunhu_bot_setting",
  "group_id": "群組ID（可能為空）",
  "user_nickname": "使用者暱稱",
  "yunhu_setting": {
    "設定項ID": {
      "id": "設定項ID",
      "type": "input/radio/checkbox/select/switch",
      "value": "設定值"
    }
  }
}

# 快捷選單
{
  "type": "notice",
  "detail_type": "yunhu_shortcut_menu",
  "user_id": "觸發選單的使用者ID",
  "user_nickname": "使用者暱稱",
  "group_id": "群組ID（如果是群聊）",
  "yunhu_menu": {
    "id": "選單ID",
    "type": "選單類型(整數)",
    "action": "選單動作(整數)"
  }
}
```

## Event Mixin 擴展方法

適配器註冊了以下平台專有方法，僅在 `platform == "yunhu"` 時可用：

| 方法 | 回傳類型 | 說明 |
|------|----------|------|
| `get_raw_event()` | `dict` | 獲取雲湖原始事件資料（`yunhu_raw`） |
| `get_sender_level()` | `str` | 發送者雲湖原生等級（owner/administrator/member/unknown） |
| `get_sender_role()` | `str` | 發送者 OneBot12 標準 role（owner/admin/member） |
| `get_sender_title()` | `str` | 發送者頭銜（標準 `title` 字段存取器，預留） |
| `get_sender_avatar()` | `str` | 發送者頭像 URL |
| `get_command()` | `dict` | 指令資料（僅指令訊息事件，`yunhu_command`） |
| `get_button_value()` | `str` | 按鈕點擊事件的 value（`yunhu_button.value`） |
| `get_a2ui_action()` | `str` | A2UI 按鈕事件的 actionName |
| `get_a2ui_form_context()` | `dict` | A2UI 按鈕事件的表單上下文 |
| `get_menu_id()` | `str` | 快捷選單事件 ID（`yunhu_menu.id`） |
| `get_setting()` | `dict` | 機器人設定事件的設定資料（`yunhu_setting`） |
| `is_command_message()` | `bool` | 是否為指令訊息 |
| `is_button_click()` | `bool` | 是否為按鈕點擊事件 |
| `is_a2ui_button()` | `bool` | 是否為 A2UI 按鈕事件 |

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    if event.get("platform") != "yunhu":
        return

    if event.is_button_click():
        value = event.get_button_value()
        await event.reply(f"你點擊了按鈕: {value}")

    if event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get_menu_id()
```

## 擴展字段說明

- 所有特有字段均以 `yunhu_` 前綴標識，避免與標準字段衝突
- 保留原始資料在 `yunhu_raw` 字段，便於存取雲湖平台的完整原始資料
- `self.user_id` 表示機器人ID（從配置中的bot_id獲取）
- 表單指令透過 `yunhu_command` 字段提供結構化資料
- 按鈕點擊事件透過 `yunhu_button` 字段提供按鈕相關資訊
- A2UI按鈕事件透過 `yunhu_a2ui` 字段提供A2UI互動相關資訊
- 機器人設定變更透過 `yunhu_setting` 字段提供設定項資料
- 快捷選單操作透過 `yunhu_menu` 字段提供選單相關資訊
- 表情包/貼紙訊息段透過 `yunhu_expression` 消息段提供貼紙資料（sticker_id、貼紙包ID、圖片尺寸等）

### 表情包/貼紙訊息段 (yunhu_expression)

當使用者發送表情包或貼紙時，訊息段類型為 `yunhu_expression`：

```json
{
  "type": "yunhu_expression",
  "data": {
    "sticker_id": "35154",
    "sticker_pack_id": "1670",
    "expression_id": "0",
    "image_name": "sticker/fabb9077f2ba302402ea871cab3686ad7a3fc52c.gif",
    "width": 500,
    "height": 500
  }
}
```

| 字段 | 類型 | 說明 |
|------|------|------|
| `sticker_id` | string | 貼紙唯一標識 |
| `sticker_pack_id` | string | 貼紙包ID |
| `expression_id` | string | 表情ID |
| `image_name` | string | 表情圖片檔案路徑 |
| `width` | int | 圖片寬度（可選） |
| `height` | int | 圖片高度（可選） |

使用範例：
```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event.get_platform() == "yunhu":
        for segment in event.get("message", []):
            if segment.get("type") == "yunhu_expression":
                data = segment["data"]
                print(f"收到表情包: sticker_id={data['sticker_id']}, 包ID={data['sticker_pack_id']}")
```

---

## 多Bot配置

### 配置說明

雲湖適配器支援同時配置和運行多個雲湖機器人帳戶。

```toml
# config.toml
[Yunhu_Adapter.accounts.bot1]
token = "your_bot1_token"  # 機器人token（必填）
mode = "ws"  # 接收模式（可選，預設為"ws"，可選值："ws"、"webhook"）
webhook_path = "/webhook/bot1"  # Webhook路徑（可選，預設為"/webhook"）
enabled = true  # 是否啟用（可選，預設為true）

[Yunhu_Adapter.accounts.bot2]
token = "your_bot2_token"  # 第二個機器人的token
webhook_path = "/webhook/bot2"  # 獨立的webhook路徑
enabled = true
```

**配置項說明：**
- `token`：雲湖平台提供的API token（必填）
- `mode`：接收模式（可選，預設為 `"ws"`，可選值 `"ws"`、`"webhook"`）
- `webhook_path`：接收雲湖事件的HTTP路徑（可選，預設為"/webhook"，僅 webhook 模式使用）
- `enabled`：是否啟用該帳戶（可選，預設為true）

**重要提示：**
1. 雲湖平台的機器人ID在**運行時自動檢測**，無需在配置中指定
2. webhook 模式下每個bot都應該有獨立的`webhook_path`，以便接收各自的webhook事件
3. 在雲湖平台配置webhook時，請為每個bot配置對應的URL，例如：
   - Bot1: `https://your-domain.com/webhook/bot1`
   - Bot2: `https://your-domain.com/webhook/bot2`

### 使用Send DSL指定Bot

可以透過`Using()`方法指定使用哪個bot發送訊息。該方法支援兩種參數：
- **帳戶名**：配置中的 bot 名稱（如 `bot1`, `bot2`）
- **bot_id**：配置中的 `bot_id` 值

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 使用帳戶名發送訊息
await yunhu.Send.Using("bot1").To("user", "user123").Text("Hello from bot1!")

# 使用 bot_id 發送訊息（自動匹配對應帳戶）
await yunhu.Send.Using("30535459").To("group", "group456").Text("Hello from bot!")

# 不指定時使用第一個啟用的bot
await yunhu.Send.To("user", "user123").Text("Hello from default bot!")
```

> **提示：** 使用 `bot_id` 時，系統會自動查找配置中匹配的帳戶。這在處理事件回覆時特別有用，可以直接使用 `event["self"]["user_id"]` 來回覆同一帳戶。

### 事件中的Bot標識

接收到的事件會自動包含對應的`bot_id`資訊（4.6.2 起同時注入內部帳戶名 `self.account_id`）：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu":
        # 獲取觸發事件的機器人ID
        bot_id = event["self"]["user_id"]
        account_id = event["self"].get("account_id", "")  # 內部帳戶名（如 bot1）
        print(f"訊息來自Bot: {bot_id}（帳戶: {account_id}）")

        # 4.6.2 起 event.reply() 自動路由到受理帳戶，直接回覆即可
        await event.reply("回覆訊息")

        # 仍可顯式指定帳戶發送
        yunhu = adapter.get("yunhu")
        await yunhu.Send.Using(bot_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("回覆訊息")
```

> **提示**：`call_api` 支援雙兼容帳戶字段：`account_id`（標準名）與 `_account_id`（舊名），框架 ApiDSL 的 `Using()` 與事件帳戶兜底（`send_context`）均自動適配。

### 日誌資訊

適配器會在日誌中自動包含 `bot_id` 資訊，便於除錯和追蹤：

```
[INFO] [yunhu] [bot:30535459] 收到來自使用者 user123 的私聊訊息
[INFO] [yunhu] [bot:12345678] 訊息發送成功，message_id: abc123
```

### 管理介面

```python
# 獲取所有帳戶資訊
bots = yunhu.bots

# 檢查帳戶是否啟用
bot_status = {
    bot_name: bot_config.enabled
    for bot_name, bot_config in yunhu.bots.items()
}

# 動態啟用/禁用帳戶（需要重啟適配器）
yunhu.bots["bot1"].enabled = False
```

### 舊配置相容

舊版 `[Yunhu_Adapter.bots.*]` 配置（含 `bot_id` 字段）會自動遷移到 `accounts` 格式（`bot_id` 已改為運行時自動檢測，配置中的值會被忽略）；建議盡快遷移到新格式。



### 云湖用户端适配

# 雲湖使用者平台特性文件

YunhuUserAdapter 是基於雲湖使用者帳戶協議建構的適配器，透過使用者電郵帳戶登入，使用 WebSocket 接收事件，提供統一的事件處理和訊息操作介面。

---

## 文件資訊

- 對應模組版本: 4.7.0
- 維護者: wsu2059
- 最後更新: 2026-12-13

## 基本資訊

- 平台簡介：雲湖（Yunhu）是一個企業級即時通訊平台，本適配器透過**使用者帳戶**（而非機器人帳戶）與之互動
- 適配器名稱：YunhuUserAdapter
- 多帳戶支援：支援透過帳戶名識別並配置多個使用者帳戶
- 串鏈修飾支援：支援 `.Reply()` 等串鏈修飾方法
- OneBot12 兼容：支援發送 OneBot12 格式訊息
- 通訊方式：透過電郵登入獲取 token，使用 WebSocket 接收事件，HTTP + Protobuf 協議發送訊息
- 會話類型：支援私聊（user）、群聊（group）、機器人會話（chat_type=3，4.6.1 起映射為 `private`）

## v4.7.0 協議與契約升級

- **請求體對齊 yhchatAPI 文件**：`friend/apply` → `{chatId, chatType, remark}`；`agree-apply`/`ignore-apply` → `{id, agree/ignore}`；`delete-friend` → `{chatId, chatType}`；`group/invite` 逐成員 `{chatId, chatType, groupId}`；`gag-member` → `gag`
- **好友申請 request_id**：合成事件的 `request_id` 改為平台申請 ID（兼容按申請方 user_id 解析），`Request.accept/reject` 端對端可用
- **WS 登入平台**：取值歸一化（`mac`→`macos`、`web`→`Web`，新增 `fuchsia`）
- **WS 事件擴展**：`blocked_message`、`bot_board_message_dismiss`、`invite_apply`、`live_*`、`risk_warning`、`group_live_invite_add`、通用信令（new/bye/offer/answer/candidate/leave/keepalive）
- **訊息欄位**：入站 @（Content `at` 欄位）、`post_image_url`、`video_duration`、`live_*`；發送回應補充 `sequence` / `live_join_token`
- **標準動作**：新增 `get_user_info`、`get_friend_list`、`get_group_list`、`get_group_member_info`、`set_group_name`、`upload_file`、`get_file`；`get_group_info` / `get_group_member_list` 回應歸一化 data
- **端點擴展**：訊息刪除/轉發/A2UI 提交/圖片列表/下載記錄、群標籤全套、群訊息類型限制/編輯群資訊/移除機器人/同意進群/指令列表/語音房間、會話已讀/排序/刪除、好友免打擾/刪除申請、在線設備/下線設備/退出登入/個人資料/好友備註/封禁申訴

## v5 範式更新（4.2.0）

- **BaseConverter 繼承**；**spawn_background 任務歸屬**（WS 監聽任務）
- **使用者API全集**（基於 yhchatAPI full.proto / v1 端點，protobuf over HTTP）：
  - 使用者：get_user / edit_nickname / edit_avatar
  - 好友：通訊錄 / 申請列表 / 申請 / 同意 / 忽略 / 刪除
  - 群組：群資訊 / 成員列表 / 創建 / 解散 / 邀請 / 移出 / 禁言 / 機器人列表
  - 會話：會話列表；訊息：列表 / 撤回 / 按鈕上報
- **框架軟依賴**：運行時偵測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌

## 已對接平台功能清單

### 事件接收（WebSocket，protobuf 編碼）

| WS cmd | 事件 | 說明 |
|--------|------|------|
| `push_message` | `message` | 私聊/群聊/Bot 會話訊息（文字/HTML/Markdown/圖片/影片/語音/檔案/表情/表單/文章/貼紙/按鈕/A2UI） |
| `blocked_message` | `notice` (`yunhu_user_blocked_message`) | 被擋截/封禁訊息推送 |
| `edit_message` | `notice` (`message_edit`) | 訊息編輯通知 |
| `file_send_message` | `notice` (`yunhu_user_file_send`) | 超級檔案分享（官方 FileSend 結構） |
| `bot_board_message` | `notice` (`yunhu_user_bot_board`) | 機器人公告看板（action=set） |
| `bot_board_message_dismiss` | `notice` (`yunhu_user_bot_board`) | 機器人看板撤銷（action=dismiss） |
| `invite_apply` | `notice` (`yunhu_user_invite_apply`) | 有人邀請我（僅狀態） |
| `live_*` | `notice` (`yunhu_user_live`) | 音視頻通話事件 |
| `risk_warning` | `notice` (`yunhu_user_risk_warning`) | 風險警告 |
| `group_live_invite_add` | `notice` (`yunhu_user_live_invite`) | 群語音邀請 |
| `new`/`bye`/`offer`/`answer`/`candidate`/`leave`/`keepalive` | `notice` (`yunhu_user_signal`) | 通用信令 |

### Api DSL 方法對照（ YunhuHTTPClient → 使用者API v1 端點 ）

| 分類 | Api 方法 | 端點 | 說明 |
|------|---------|------|------|
| 帳戶 | `get_self_info()` | `/user/info` | 登入使用者資訊（暱稱/頭像/user_id） |
| 使用者 | `get_user(user_id)` | `/user/get-user` | 使用者詳細資訊 |
| 使用者 | `edit_nickname(nickname)` | `/user/edit-nickname` | 修改自己暱稱 |
| 使用者 | `edit_avatar(url)` | `/user/edit-avatar` | 修改自己頭像 |
| 好友 | `get_friend_address_book(md5)` | `/friend/address-book-list` | 通訊錄（游標翻頁） |
| 好友 | `get_friend_requests()` | `/friend/request-list` | 好友/加群申請列表 |
| 好友 | `get_friend_list()` | `/friend/address-book-list` | 標準動作：好友列表（chat_type=1） |
| 好友 | `friend_apply(user_id, desc, chat_type=1)` | `/friend/apply` | 申請添加（chatId/chatType/remark） |
| 好友 | `friend_agree_apply(id)` / `friend_handle_apply(id, agree)` | `/friend/agree-apply` | 處理申請（按申請 ID；兼容 user_id 解析） |
| 好友 | `friend_ignore_apply(id)` / `friend_ignore_apply_by_id(id)` | `/friend/ignore-apply` | 忽略申請 |
| 好友 | `friend_delete(user_id, chat_type=1)` | `/friend/delete-friend` | 刪除好友/群/機器人 |
| 好友 | `friend_no_notify(chat_id, no_notify)` | `/friend/no-notify` | 會話免打擾 |
| 好友 | `friend_delete_request(id)` | `/friend/delete-request` | 刪除申請記錄 |
| 群組 | `get_group_info(group_id)` | `/group/info` | 群組資訊（歸一化 data） |
| 群組 | `get_group_list()` | `/friend/address-book-list` | 標準動作：群列表（chat_type=2） |
| 群組 | `get_group_member_list(group_id, keywords)` | `/group/list-member` | 群成員列表（歸一化 data） |
| 群組 | `get_group_member_info(group_id, user_id)` | `/group/list-member` | 標準動作：單個群成員 |
| 群組 | `create_group(name, ...)` | `/group/create-group` | 創建群組 |
| 群組 | `dismiss_group(group_id)` | `/group/dismiss-group` | 解散群組 |
| 群組 | `edit_group(group_id, **fields)` | `/group/edit-group` | 編輯群資訊（覆蓋式） |
| 群組 | `set_group_name(group_id, name)` | `/group/edit-group` | 標準動作：讀資料後合併寫入 |
| 群組 | `group_invite(group_id, user_ids, chat_type=1)` | `/group/invite` | 邀請進群（逐成員調用） |
| 群組 | `group_remove_member(group_id, user_id)` | `/group/remove-member` | 移出群成員 |
| 群組 | `group_gag_member(group_id, user_id, 秒)` | `/group/gag-member` | 禁言群成員（欄位 `gag`） |
| 群組 | `group_remove_bot(group_id, bot_id)` | `/group/remove-bot` | 移除群內機器人 |
| 群組 | `group_agree_invite(id, agree)` | `/group/agree-invite` | 同意進群申請/機器人進群 |
| 群組 | `group_msg_type_limit(group_id, types)` | `/group/msg-type-limit` | 訊息類型限制（數字 ID） |
| 群組 | `get_group_instruction_list(group_id)` | `/group/instruction-list` | 群指令列表 |
| 群組 | `get_group_live_room(group_id)` | `/group/live-room` | 群語音房間 |
| 群組 | `get_group_bot_list(group_id)` | `/group/bot-list` | 群內機器人列表 |
| 會話 | `get_conversation_list(md5)` | `/conversation/list` | 會話列表（游標翻頁） |
| 會話 | `dismiss_conversation(chat_id)` / `sort_conversation(user_id)` / `remove_conversation(chat_id)` | `/conversation/*` | 已讀/排序/刪除 |
| 訊息 | `get_message_list(chat_id, chat_type, ...)` | `/msg/list-message` | 訊息列表（多種翻頁變體見 HTTP 客戶端） |
| 訊息 | `delete_message(msg_id, chat_id, chat_type)` | `/msg/recall-msg` | 撤回訊息（批量撤回見 HTTP 客戶端） |
| 訊息 | `msg_delete(chat_id, chat_type, msg_id)` | `/msg/delete` | 刪除訊息（長按刪除） |
| 訊息 | `msg_forward(msg_id, chat_type, targets)` | `/msg/msg-forward` | 轉發訊息 |
| 訊息 | `a2ui_form_report(...)` | `/msg/a2ui-form-report` | A2UI 表單提交 |
| 訊息 | `get_pic_list(...)` | `/msg/pic-list-message-by-mid-seq` | 訊息列表內圖片 |
| 訊息 | `file_download_record(msg_id, path)` | `/msg/file-download-record` | 檔案下載記錄 |
| 訊息 | `button_report(...)` | `/msg/button-report` | 按鈕點擊上報 |
| 群標籤 | `group_tag_list/create/edit/delete/relate/relate_cancel/members` | `/group-tag/*` | 群標籤全套 |
| 使用者 | `get_online_devices()` / `device_offline(id)` / `logout(id)` | `/user/clients` 等 | 在線設備/下線/退出登入 |
| 使用者 | `get_own_profile()` / `save_own_profile(**fields)` | `/user/get-user-data` 等 | 個人資料 |
| 使用者 | `save_user_remarks(...)` / `ban_appeal(...)` | `/user/save-user-remarks` 等 | 好友備註/封禁申訴 |
| 檔案 | `upload_file(*, type, name, ...)` / `get_file(file_id)` | `/misc/qiniu-*` 等 | 標準檔案動作（上傳到七牛；下載僅支援 URL） |
| 元動作 | `get_status` / `get_version` / `get_supported_actions` | - | 運行狀態/版本/支援動作 |

### 標準動作（OneBot12）

已實現：`get_self_info` / `get_user_info` / `get_friend_list` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `set_group_name` / `delete_message`（需 chat_id + chat_type）/ `upload_file` / `get_file` / `get_status` / `get_version` / `get_supported_actions`；`send_message` 經 Send DSL。

### 尚未對接（按需擴展）

- 使用者：驗證碼登入、勛章、金豆記錄、綁定手機/電郵、通知設定、註銷帳號、推薦/搜尋/分享
- 群組：分類/推薦、編輯我的群暱稱/群口令、入群自動審批、群檔案限制、群事件 SSE（框架 HTTP 客戶端為緩衝讀取，暫不提供流式監聽）
- 會話：置頂（sticky）接口、添加/刪除群 WebDAV 掛載
- 訊息：群語音/直播細節（live add/close/hang_up）、文章（community）全套
- 客戶端內部：coin/vip/captcha/check/mount-setting/report 等

> 擴展方式：在 `YunhuHTTPClient` 中按既有模式追加方法（`_proto_request` / `_json_request` 通用封裝），再在 `Api` 類暴露即可。端點與訊息定義參考 `yhchatAPI/src/api/v1/*.md` 與 `yhchatAPI/src/full.proto`。

### 使用者API範例

```python
from ErisPulse import sdk
yunhu_user = sdk.adapter.get("yunhu_user")

result = await yunhu_user.Api.get_self_info()
result = await yunhu_user.Api.get_friend_requests()          # 好友申請列表
await yunhu_user.Api.friend_agree_apply(user_id)             # 同意好友申請
result = await yunhu_user.Api.get_group_member_list(group_id)
result = await yunhu_user.Api.get_conversation_list()        # 會話列表
await yunhu_user.Api.delete_message(msg_id, chat_id, chat_type)  # 撤回
```

## 好友申請處理（4.6.0 新增）

雲湖使用者端 WebSocket **不推送好友申請事件**，適配器預設開啟輪詢拉取申請列表並合成標準請求事件（遵循 [請求操作規範](../standards/request-action-spec.md)）：

- **帳戶配置**：`poll_friend_requests = true`（預設開啟）、`poll_interval = 60`（輪詢間隔秒，最小 5 秒）；設為 `false` 可關閉輪詢
- **輪詢邏輯**：按間隔拉取 `/friend/request-list`，diff 出**新增申請**後合成標準 request 事件：
  - `type="request"`、`detail_type="friend"`
  - `request_id` = **平台申請 ID**（兼容按申請方 user_id 解析）
  - `user_id` = 申請方 user_id；`user_nickname` / `comment` 來自申請資料，原始條目保留在 `yunhu_user_raw`
- **事件去重**：已處理的申請不會重複產出事件

### 模組側審批（事件方式）

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    if event.get("platform") != "yunhu_user":
        return

    applicant = event.get("user_id")
    nickname = event.get("user_nickname", "")
    comment = event.get("comment", "")
    print(f"好友申請: {nickname}({applicant}) 附言: {comment}")

    # 同意好友申請（accept = 同意好友）
    await event.approve()
    # 或忽略申請（reject = 忽略）
    # await event.reject()
```

### 直接調用適配器（Request DSL）

```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

# request_id 即申請方 user_id
await yunhu_user.Request("申請人user_id").accept()   # accept = 同意好友
await yunhu_user.Request("申請人user_id").reject()   # reject = 忽略申請

# 多帳戶：指定帳戶審批
await yunhu_user.Request("申請人user_id").Using("default").accept()
```

> `accept()` 內部調用 `/friend/agree-apply`，`reject()` 調用 `/friend/ignore-apply`；兩者均返回標準回應（`status` / `retcode` / `message` / `yunhu_user_raw`）。

## 標準化對齊（4.6.1）

回應結構與錯誤碼遵循 [API 回應規範](../standards/api-response.md)。

### 標準回應

Api DSL 20 個方法統一返回標準回應：`status` / `retcode` / `data` / `message_id` / `message`，平台原始資料同時位於 `data` 與頂層 `yunhu_user_raw`。`get_self_info` 的原始資料移至回應頂層 `yunhu_user_raw`。

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 網路錯誤 | HTTP/WS 連線類異常 |
| 34100 | 平台失敗 | 雲湖使用者端回傳失敗；原始回應保留在 `yunhu_user_raw` |
| 10002 | 不支援 | 平台無對應能力的標準動作 |
| 10003 | 參數錯誤 | 缺少 request_id、無可用帳戶等 |

### 事件欄位修正

- **`chat_type=3`（機器人會話）映射為 `private`**（原 `"bot"` 非標準接收類型；原始 chat_type 保留在 `yunhu_user_raw`）
- **`edit_message` 事件 id 加 `edit:` 前綴**：不再與 create 事件產生相同 id 而被下游去重吞掉
- **`message_id` 始終存在**：缺失空字串兜底
- **事件 `time` 使用訊息自身時間戳**（秒級），不再統一取適配器處理時刻

### 帳戶與多帳戶

- `call_api` 支持雙兼容帳戶欄位：`account_id`（標準名）/ `_account_id`（舊名），框架 ApiDSL（`Api.Using(...)`）自動適配
- `Send` 讀取 `send_context`（事件帳戶兜底）：從事件上下文調用 `Send` 時預設回落到來源帳戶
- 事件回覆建議直接使用 `event.reply()`，自動路由到受理帳戶

---

## 支援的訊息發送類型

所有發送方法均透過鏈式語法實現，例如：
```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

await yunhu_user.Send.To("user", user_id).Text("Hello World!")
```

支援的發送類型包括：
- `.Text(text: str, buttons: Optional[List] = None)`：發送純文字訊息。
- `.Html(html: str, buttons: Optional[List] = None)`：發送HTML格式訊息。
- `.Markdown(markdown: str, buttons: Optional[List] = None)`：發送Markdown格式訊息。
- `.MergeForward(nodes, title="合併聊天記錄")`：發送合併轉發訊息（渲染為 `<details>` 折疊 HTML 卡片，msg_type=8 HTML 通道發出）。
- `.Image(file: Union[str, bytes], buttons: Optional[List] = None)`：發送圖片訊息，支援URL、本地路徑或二進位數據。
- `.Video(file: Union[str, bytes], buttons: Optional[List] = None)`：發送影片訊息，支援URL、本地路徑或二進位數據。
- `.Audio(file: Union[str, bytes], buttons: Optional[List] = None)`：發送語音訊息，支援URL、本地路徑或二進位數據，自動偵測音頻時長。
- `.Voice(file: Union[str, bytes], buttons: Optional[List] = None)`：`.Audio()` 的別名。
- `.File(file: Union[str, bytes], file_name: Optional[str] = None, buttons: Optional[List] = None)`：發送檔案訊息，支援URL、本地路徑或二進位數據。
- `.Face(file: Union[str, bytes], buttons: Optional[List] = None)`：發送表情/貼紙訊息，支援貼紙ID、貼紙URL或二進位圖片數據。
- `.A2ui(a2ui_data: Union[str, Dict, List], buttons: Optional[List] = None)`：發送A2UI訊息（訊息類型14），A2UI JSON 數據會填入 text 欄位發送。
- `.Edit(msg_id: str, text: str, content_type: str = "text")`：編輯已有訊息。
- `.Recall(msg_id: str)`：撤回訊息。
- `.Raw_ob12(message: Union[List, Dict])`：發送 OneBot12 格式訊息。

### 媒體檔案處理

所有媒體類型（圖片、影片、語音、檔案）支援以下輸入方式：
- **URL**：`"https://example.com/image.jpg"` — 自動下載後上傳
- **本地路徑**：`"/path/to/file.jpg"` — 自動讀取後上傳
- **二進位數據**：`open("file.jpg", "rb").read()` — 直接上傳

媒體檔案會自動上傳到七牛雲儲存，支援以下特性：
- 自動透過 `filetype` 庫偵測檔案類型和 MIME
- 自動計算檔案大小
- 音頻檔案自動偵測時長（支援 MP3、MP4/M4A 格式）

### 按鈕參數說明

`buttons` 參數是一個嵌套列表，表示按鈕的佈局和功能。每個按鈕物件包含以下欄位：

| 欄位         | 類型   | 是否必填 | 說明                                                                 |
|--------------|--------|----------|----------------------------------------------------------------------|
| `text`       | string | 是       | 按鈕上的文字                                                         |
| `actionType` | int    | 是       | 動作類型：<br>`1`: 跳轉 URL<br>`2`: 複製<br>`3`: 點擊上報            |
| `url`        | string | 否       | 當 `actionType=1` 時使用，表示跳轉的目標 URL                         |
| `value`      | string | 否       | 當 `actionType=2` 時，該值會複製到剪貼板<br>當 `actionType=3` 時，該值會發送給訂閱端 |

範例：
```python
buttons = [
    [
        {"text": "複製", "actionType": 2, "value": "xxxx"},
        {"text": "點擊跳轉", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "上報事件", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu_user.Send.To("user", user_id).Buttons(buttons).Text("帶按鈕的訊息")
```

### 鏈式修飾方法（可組合使用）

鏈式修飾方法返回 `self`，支援鏈式呼叫，必須在最終發送方法前呼叫：

- `.Reply(message_id: str)`：回覆指定訊息。
- `.At(user_id: str)`：@指定使用者（文字形式 @user_id）。
- `.AtAll()`：@所有人（偽@全體，發送 @all 文本）。
- `.Buttons(buttons: List)`：添加按鈕。

> **注意：** 因為使用者帳戶較為特殊，即便不是管理員也可以 @全體，但這裡的 `AtAll()` 只會發送一個艾特全體的文本，是一個偽@全體。

### 鏈式呼叫範例

```python
# 基礎發送
await yunhu_user.Send.To("user", user_id).Text("Hello")

# 回覆訊息
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Text("回覆訊息")

# 回覆 + 按鈕
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("帶回覆和按鈕的訊息")

# 指定帳戶 + 回覆 + 按鈕
await yunhu_user.Send.Using("default").To("group", group_id).Reply(msg_id).Buttons(buttons).Text("完整鏈式呼叫")
```

### OneBot12訊息支援

適配器支援發送 OneBot12 格式的訊息，便於跨平台訊息相容：

- `.Raw_ob12(message: List[Dict], **kwargs)`：發送 OneBot12 格式訊息。

```python
# 發送 OneBot12 格式訊息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu_user.Send.To("user", user_id).Raw_ob12(ob12_msg)

# 配合鏈式修飾
ob12_msg = [{"type": "text", "data": {"text": "回覆訊息"}}]
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

Raw_ob12 支援自動將混合訊息段分組處理：
- `text`、`mention` 類型可合併為一組發送
- `image`、`video`、`audio`、`file`、`face`、`markdown`、`html`、`a2ui` 等類型各自獨立成組
- `reply` 類型可附加到任何組

## 發送方法回傳值

所有發送方法均回傳一個 Task 物件，可以直接 await 獲取發送結果。回傳結果遵循 ErisPulse 適配器標準化回傳規範：

```python
{
    "status": "ok",           // 執行狀態
    "retcode": 0,             // 回傳碼
    "data": {...},            // 回應資料
    "message_id": "123456",   // 訊息ID
    "message": "",            // 錯誤資訊
    "yunhu_user_raw": {...}   // 原始回應資料
}
```

## 特有事件類型

需要 `platform == "yunhu_user"` 檢測再使用本平台特性

### 核心差異點

1. 特有事件類型：
    - 超級檔案分享：`yunhu_user_file_send`
    - 機器人公告看板：`yunhu_user_bot_board`
    - 訊息編輯通知：`message_edit`
    - 訊息刪除通知：`message_delete`（撤回）
2. 特有訊息段類型：
    - 表單訊息段：`yunhu_user_form`
    - 文章訊息段：`yunhu_user_post`
    - 貼紙訊息段：`yunhu_user_sticker`
    - 按鈕訊息段：`yunhu_user_button`
    - A2UI 訊息段：`a2ui`
3. 擴展欄位：
    - 所有特有欄位均以 `yunhu_user_` 前綴標識
    - 保留原始資料在 `yunhu_user_raw` 欄位
    - 原始事件類型記錄在 `yunhu_user_raw_type` 欄位
    - 私聊中 `self.user_id` 表示當前登入使用者ID

### 支援的原始事件類型

| 原始事件類型 | OneBot12 類型 | 說明 |
|-------------|--------------|------|
| `push_message` | `message` | 推送訊息（私聊、群聊、Bot 會話） |
| `edit_message` | `notice` (`message_edit`) | 訊息編輯事件 |
| `file_send_message` | `notice` (`yunhu_user_file_send`) | 超級檔案分享事件 |
| `bot_board_message` | `notice` (`yunhu_user_bot_board`) | 機器人公告看板事件 |

> 其他事件類型（如 `heartbeat_ack`、`draft_input`、`stream_message` 等）會被忽略。

### OneBot12 支援的 detail_type

| OneBot12 detail_type | 雲湖 chat_type | 說明 |
|---------------------|---------------|------|
| `private` | 1 | 私聊訊息 |
| `group` | 2 | 群聊訊息 |
| `private` | 3 | 機器人會話（4.6.1 起映射為 `private`，原 `"bot"` 非標準；原始 chat_type 保留在 `yunhu_user_raw`） |

### 訊息事件範例

```python
{
    "id": "event_id",
    "time": 1234567890,
    "type": "message",
    "detail_type": "group",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "message": [
        {"type": "text", "data": {"text": "訊息內容"}}
    ],
    "alt_message": "訊息內容",
    "user_id": "sender_user_id",
    "user_nickname": "發送者暱稱",
    "group_id": "group_id",
    "message_id": "msg_id",
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "push_message"
}
```

### 訊息編輯通知範例

```python
{
    "type": "notice",
    "detail_type": "message_edit",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "message_id": "msg_id",
    "user_id": "sender_user_id",
    "user_nickname": "發送者暱稱",
    "edit_time": 1234567890,
    "group_id": "group_id",
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "edit_message"
}
```

### 超級檔案分享事件範例

```python
{
    "type": "notice",
    "detail_type": "yunhu_user_file_send",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "user_id": "send_user_id",
    "user_nickname": "",
    "yunhu_user_file_send": {
        "send_user_id": "發送者ID",
        "user_id": "接收使用者ID",
        "send_type": "發送類型",
        "data": "檔案資料"
    },
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "file_send_message"
}
```

### 機器人公告看板事件範例

```python
{
    "type": "notice",
    "detail_type": "yunhu_user_bot_board",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "bot_id": "bot_id",
    "bot_name": "機器人名稱",
    "yunhu_user_bot_board": {
        "bot_id": "bot_id",
        "chat_id": "chat_id",
        "chat_type": 1,
        "content": "公告內容",
        "content_type": 1,
        "last_update_time": 1234567890
    },
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "bot_board_message"
}
```

### 事件處理範例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_yunhu_user_message(event):
    """處理雲湖使用者訊息"""
    if event.get("platform") != "yunhu_user":
        return
    
    user_id = event.get("user_id", "")
    user_nickname = event.get("user_nickname", "")
    alt_message = event.get("alt_message", "")
    
    print(f"使用者 {user_nickname}({user_id}): {alt_message}")
    
    # 檢查訊息段中的特有類型
    for segment in event.get("message", []):
        seg_type = segment.get("type", "")
        
        if seg_type == "yunhu_user_form":
            form_data = segment["data"]["form"]
            print(f"收到表單訊息: {form_data}")
        
        elif seg_type == "yunhu_user_post":
            post_data = segment["data"]
            print(f"收到文章訊息: {post_data.get('post_title', '')}")
        
        elif seg_type == "yunhu_user_sticker":
            sticker_url = segment["data"]["file_id"]
            print(f"收到貼紙訊息: {sticker_url}")
        
        elif seg_type == "yunhu_user_button":
            buttons = segment["data"]["buttons"]
            print(f"訊息包含按鈕: {buttons}")
        
        elif seg_type == "a2ui":
            a2ui_data = segment["data"]["a2ui"]
            print(f"收到A2UI訊息: {a2ui_data}")
    
    # 使用 event.reply() 自動回覆
    await event.reply(f"Echo: {alt_message}")

@notice.on_notice()
async def handle_yunhu_user_notice(event):
    """處理雲湖使用者通知事件"""
    if event.get("platform") != "yunhu_user":
        return
    
    detail_type = event.get("detail_type", "")
    
    if detail_type == "message_edit":
        message_id = event.get("message_id", "")
        user_nickname = event.get("user_nickname", "")
        edit_time = event.get("edit_time", 0)
        print(f"使用者 {user_nickname} 編輯了訊息 {message_id}")
    
    elif detail_type == "yunhu_user_file_send":
        file_data = event.get("yunhu_user_file_send", {})
        print(f"收到超級檔案分享: {file_data}")
    
    elif detail_type == "yunhu_user_bot_board":
        board_data = event.get("yunhu_user_bot_board", {})
        bot_name = event.get("bot_name", "")
        print(f"機器人 {bot_name} 發布了公告: {board_data.get('content', '')}")
```

## 擴展欄位說明

- 所有特有欄位均以 `yunhu_user_` 前綴標識，避免與標準欄位衝突
- 保留原始資料在 `yunhu_user_raw` 欄位，便於存取雲湖平台的完整原始資料
- 原始事件類型記錄在 `yunhu_user_raw_type` 欄位（如 `push_message`、`edit_message` 等）
- `self.user_id` 表示當前登入使用者ID（從登入回應中獲取）
- 超級檔案分享透過 `yunhu_user_file_send` 欄位提供檔案分享資料
- 機器人公告看板透過 `yunhu_user_bot_board` 欄位提供公告資料

### 特有訊息段類型

#### 表單訊息段 (yunhu_user_form)

當 content_type 為 5 時，訊息段類型為 `yunhu_user_form`：

```json
{
    "type": "yunhu_user_form",
    "data": {
        "form": "表單資料"
    }
}
```

#### 文章訊息段 (yunhu_user_post)

當 content_type 為 6 時，訊息段類型為 `yunhu_user_post`：

```json
{
    "type": "yunhu_user_post",
    "data": {
        "post_id": "文章ID",
        "post_title": "文章標題",
        "post_content": "文章內容"
    }
}
```

| 欄位 | 類型 | 說明 |
|------|------|------|
| `post_id` | string | 文章唯一標識 |
| `post_title` | string | 文章標題 |
| `post_content` | string | 文章內容 |

#### 貼紙訊息段 (yunhu_user_sticker)

當 content_type 為 7 時，訊息段類型為 `yunhu_user_sticker`：

```json
{
    "type": "yunhu_user_sticker",
    "data": {
        "file_id": "貼紙圖片URL"
    }
}
```

| 欄位 | 類型 | 說明 |
|------|------|------|
| `file_id` | string | 貼紙圖片URL |

#### 按鈕訊息段 (yunhu_user_button)

訊息中包含按鈕時，會附加 `yunhu_user_button` 訊息段：

```json
{
    "type": "yunhu_user_button",
    "data": {
        "buttons": [[{"text": "按鈕文字", "actionType": 3, "value": "值"}]]
    }
}
```

#### A2UI 訊息段 (a2ui)

當 content_type 為 14 時，訊息段類型為 `a2ui`：

```json
{
    "type": "a2ui",
    "data": {
        "a2ui": "A2UI JSON資料"
    }
}
```

---

## 多帳戶配置

### 配置說明

YunhuUserAdapter 支援同時配置和運行多個使用者帳戶。

```toml
# config.toml
[YunhuUserAdapter]
ws_reconnect_interval = 30  # WebSocket重連間隔（秒）
ws_timeout = 70             # WebSocket超時時間（秒）

[YunhuUserAdapter.accounts.default]
email = "user1@example.com"  # 使用者電郵（必填）
password = "password1"       # 使用者密碼（必填）
platform = "windows"         # 登入平台（可選，預設windows）
device_id = ""               # 設備ID（可選，不填自生成）
poll_friend_requests = true  # 輪詢好友申請（可選，預設true）
poll_interval = 60           # 好友申請輪詢間隔（秒，可選，預設60）
enabled = true               # 是否啟用（可選，預設為true）

[YunhuUserAdapter.accounts.account2]
email = "user2@example.com"
password = "password2"
platform = "android"
device_id = "fixed_device_id_2"
enabled = true
```

**配置項說明：**
- `email`：使用者電郵（必填），用於登入雲湖平台
- `password`：使用者密碼（必填）
- `platform`：登入平台標識（可選，預設為 `windows`），可選值：`windows`、`macos`、`linux`、`ios`、`android`
- `device_id`：設備ID（可選，不填自生成），建議填寫固定值以保持會話一致性
- `poll_friend_requests`：是否輪詢好友申請（可選，預設 `true`；見「好友申請處理」）
- `poll_interval`：好友申請輪詢間隔（秒，可選，預設 60，最小 5）
- `enabled`：是否啟用該帳戶（可選，預設為 `true`）

**適配器級別配置：**
- `ws_reconnect_interval`：WebSocket 重連間隔（秒，預設 30）
- `ws_timeout`：WebSocket 超時時間（秒，預設 70）

**重要提示：**
1. 適配器使用電郵登入方式獲取 token，登入後透過 WebSocket 接收事件
2. WebSocket 連線中斷後會自動重連，最多重試 3 次
3. 建議為每個帳戶設定固定的 `device_id`，以保持會話一致性
4. 未修改的模板帳戶（預設電郵和密碼）會被自動跳過

### 使用Send DSL指定帳戶

可以透過 `Using()` 方法指定使用哪個帳戶發送訊息。該方法支援兩種參數：
- **帳戶名**：配置中的帳戶名稱（如 `default`、`account2`）
- **user_id**：登入後獲取的使用者 ID

```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

# 使用帳戶名發送訊息
await yunhu_user.Send.Using("default").To("user", "user123").Text("Hello from account1!")

# 使用 user_id 發送訊息（自動匹配對應帳戶）
await yunhu_user.Send.Using("user_id_here").To("group", "group456").Text("Hello from user!")

# 不指定時使用第一個啟用的帳戶
await yunhu_user.Send.To("user", "user123").Text("Hello from default account!")
```

> **提示：** 使用 `user_id` 時，系統會自動查找配置中匹配的帳戶。這在處理事件回覆時特別有用，可以直接使用 `event["self"]["user_id"]` 來回覆同一帳戶。

### 事件中的帳戶標識

接收到的事件會自動包含對應的使用者ID資訊：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu_user":
        # 獲取當前登入使用者ID
        my_user_id = event["self"]["user_id"]
        print(f"訊息來自帳戶: {my_user_id}"
        
        # 使用相同帳戶回覆訊息
        yunhu_user = adapter.get("yunhu_user")
        await yunhu_user.Send.Using(my_user_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("回覆訊息")
```

### 日誌資訊

適配器會在日誌中自動包含帳戶資訊，便於除錯和追蹤：

```
[INFO] 帳戶 default (user1@example.com) 登入成功，使用者ID: 12345678
[INFO] 帳戶 default WebSocket 監聽任務已啟動
[INFO] 帳戶 account2 (user2@example.com) 登入成功，使用者ID: 87654321
```

### 管理介面

```python
# 獲取所有帳戶資訊
accounts = yunhu_user.accounts
# 回傳格式: {"default": {"name": "default", "email": "...", "token": "...", "user_id": "...", ...}, ...}

# 檢查帳戶是否啟用
for account_name, account_config in yunhu_user._account_configs.items():
    print(f"{account_name}: enabled={account_config.enabled}")

# 透過帳戶名獲取 HTTP 客戶端
http_client = yunhu_user._get_http_client("default")

# 透過 user_id 查找帳戶
account_name = yunhu_user._get_account_by_user_id("12345678")
```

## API 調用

適配器提供 `call_api` 方法，支援直接調用平台 API：

```python
# 發送訊息
result = await yunhu_user.call_api("/send", 
    target_type="group", 
    target_id="group_id",
    account_id="default",
    message={"text": "Hello", "msg_type": 1}
)

# 編輯訊息
result = await yunhu_user.call_api("/edit",
    target_type="group",
    target_id="group_id",
    msg_id="msg_id",
    text="新內容",
    content_type="text"
)

# 撤回訊息
result = await yunhu_user.call_api("/recall",
    target_type="group",
    target_id="group_id",
    msg_id="msg_id"
)

# 批量撤回訊息
result = await yunhu_user.call_api("/recall_batch",
    target_type="group",
    target_id="group_id",
    msg_id_list=["msg_id_1", "msg_id_2"]
)

# 獲取訊息列表
result = await yunhu_user.call_api("/list",
    chat_id="group_id",
    chat_type=2,
    msg_count=10,
    msg_id=""
)

# 獲取消息編輯記錄
result = await yunhu_user.call_api("/list_edit_record",
    msg_id="msg_id",
    size=10,
    page=1
)

# 按鈕事件報告
result = await yunhu_user.call_api("/button_report",
    chat_id="group_id",
    chat_type=2,
    msg_id="msg_id",
    user_id="user_id",
    button_value="button_value"
)
```

**支援的 API 端點：**

| 端點 | 說明 |
|------|------|
| `/send` | 發送訊息 |
| `/edit` | 編輯訊息 |
| `/recall` | 撤回訊息 |
| `/recall_batch` | 批量撤回訊息 |
| `/list` | 獲取消息列表 |
| `/list_by_seq` | 透過序列獲取消息 |
| `/list_by_mid_seq` | 透過訊息ID和序列獲取消息 |
| `/list_edit_record` | 獲取消息編輯記錄 |
| `/button_report` | 按鈕事件報告 |



### Oopz 适配

# Oopz 平台特性文檔

## 文件資訊

| 項目 | 內容 |
|---|---|
| 模組版本 | 0.1.0 |
| 平台識別 | `oopz` |
| 維護者 | ErisPulse 團隊 |
| 最後更新 | 2026-11-13 |

> [!IMPORTANT]
> 本專案與 Oopz 沒有任何關係（未獲官方授權、非官方合作、官方不提供支援）。Oopz 無官方機器人平台，本適配器基於社群逆向協定以**使用者帳號身份**接入，隨時可能失效，請使用小號。詳見 README 聲明與風險提示。

## 基本資訊

- 適配器類別：`OopzAdapter`（entry-point `oopz`）
- 接入方式：WebSocket（`wss://ws.oopz.cn`）+ REST 閘道（`https://gateway.oopz.cn`），RSA 簽名請求標頭 + JWT
- 憑據：「帳密二選一」——`password`（手機號+密碼+客戶端私鑰，自動登入續期，**推薦**）或 `token`（uid/JWT/device_id/私鑰四件套，僅密碼登入被風控時的備用，JWT 過期需手動重新提取）
- 多帳戶：支援（`[Oopz_Adapter.accounts.<name>]`），事件 `self.account_id` 標記來源
- 框架軟依賴：ErisPulse ≥ 2.7.1

## 會話模型

| ErisPulse 目標 | Oopz 概念 | 說明 |
|---|---|---|
| `Send.To("group", <頻道ID>)` | 頻道（channel） | 域由適配器經「channel→area 快取 + 已加入域掃描」自動解析 |
| `Send.To("user", <對方UID>)` | 私信會話 | 自動 `PATCH /client/v1/chat/v1/to` 開會話並快取 sessionId |
| `guild_id` 欄位 / guild 語義 | 域（area） | 域級操作走 `get_guild_*` 與 `oopz.*` 管理擴充 |

## 標準化對齊（0.1.0）

### 錯誤碼規範

| retcode | 含義 |
|---|---|
| 0 | 成功 |
| 10002 | 不支援的動作/訊息段降級（語音影片檔案傳送、upload_file、keyboard 等） |
| 10003 | 參數缺失/不合法（如頻道無法定位所屬域） |
| 33001 | 網路異常/限流（429 尊重 Retry-After 重試一次） |
| 34100 | 平台回傳失敗（原始回應在 `oopz_raw`） |
| 34005 | 帳戶未解析（未設定或未建立工作階段） |

### 回應結構

所有回應包含 `status / retcode / data / message_id / message / oopz_raw`；傳送回應的 `message_id` 取自平台回傳的 `messageId`；`data.self_info.user_id` 在 `get_self_info` 中回填。

### 事件欄位完備性

- 所有事件必備 `id / time / type / detail_type / sub_type / platform / self`，且 `oopz_raw` + `oopz_raw_type` 永遠存在
- 訊息事件頂層必帶 `message_id`；時間戳微秒字串統一歸一為秒
- 事件 `id` 以帳戶域去重（`<account>:<類型>:<平台ID>`）
- 未知事件轉為 `type="unknown"` + `warning`，不靜默丟棄
- 協定內部幀（握手/認證/心跳/訂閱）不產生平台事件

### 降級語義

- `voice/audio/video/file` 傳送段 → `retcode=10002`（平台僅支援圖片上傳），不拋出例外
- `guild` 傳送目標 → `retcode=10003`（請指定頻道）
- token 模式 JWT 失效 → `retcode=34100` 提示更新憑證；password 模式自動重新登入後重試一次

## 支援的訊息發送類型

| 方法 | 平台實作 |
|---|---|
| `Text` | 文字（text/content 雙寫） |
| `Image` | COS 簽名票上傳（僅圖片），文字佔位符 `![IMAGEw{w}h{h}]({fileKey})` + attachments |
| `At / AtAll / Reply` | `mentionList` / `isMentionAll` / `referenceMessageId` |
| `Important()` 修飾符 | `styleTags=["IMPORTANT"]` 公告樣式 |
| `Recall(messageId)` | `recallGim`（頻道）/ `recallIm`（私訊，僅撤回自己發的） |
| `Raw_ob12` | OneBot12 段 → 平台 payload（text/mention/mention_all/reply/image；其餘段降級 10002） |
| Voice/Video/File/Keyboard | 不支援 → 10002 |

## 標準 API 動作（ApiDSL）

### 支援的標準動作

`get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`（頻道+所屬域合併資訊）、`get_group_list`（已加入域的頻道扁平表）、`get_guild_info`、`get_guild_list`、`get_channel_list`、`get_guild_members`、`delete_message`（需 `channel_id` 或 `user_id` 上下文）、`get_file`（附件 URL → base64）、`leave_guild`、`get_status`、`get_version`、`get_supported_actions`

### 不支援的標準動作（retcode=10002）

`send_message`（走 Send DSL）、`upload_file`、`get_latest_events`、`set_group_name`、`set_group_admin`、`set_group_leave`、`set_group_card`、`leave_group`、`leave_channel`

### 平台擴充動作（oopz.*）

| 動作 | 必填參數 | 說明 |
|---|---|---|
| `oopz.create_channel` | `area_id, name` | 可選 `channel_type/group_id/secret/max_member` |
| `oopz.delete_channel` | `area_id, channel_id` | |
| `oopz.mute_member` / `oopz.unmute_member` | `area_id, user_id` | 禁言，`duration` 分鐘數自動吸附檔位（5分鐘/1小時/1天/3天/7天） |
| `oopz.mute_mic` / `oopz.unmute_mic` | `area_id, user_id` | 禁麥 |
| `oopz.kick_member` | `area_id, user_id` | 移出域 |
| `oopz.block_user` / `oopz.unblock_user` | `area_id, user_id` | 域黑名單 |
| `oopz.get_area_members` | `area_id` | 可選 `offset_start/offset_end` |
| `oopz.get_assignable_roles` | `area_id, target_id` | 可分配身分組 |
| `oopz.assign_role` / `oopz.revoke_role` | `area_id, target_id, role_id` | 內部讀全量角色後整體提交 |
| `oopz.react_message` / `oopz.unreact_message` | `message_id, channel_id, emoji` | 可選 `user_id`（私訊）/`area_id` |
| `oopz.get_reactions` | `message_id` | 可選 `message_ids`（≤50）/`user_id` |
| `oopz.get_reaction_persons` | `message_id, channel_id, emoji` | 回應者分頁 |
| `oopz.top_message` | `message_id, area_id, channel_id` | 置頂/取消（`cancel=True`） |
| `oopz.get_history_messages` | `area_id, channel_id` | 可選 `size`（預設 50） |
| `oopz.get_friend_requests` | — | 好友申請列表 |
| `oopz.respond_friend_request` | `target, friend_request_id, agree` | 審批（一般用 Request DSL） |

## 好友申請處理

- 事件：`request/friend`，`request_id` 為**無狀態複合鍵** `<target>:<friendRequestId>`
- `event.approve()` / `event.reject()` → POST `/client/v1/friendship/v1/response`
- 單端點同構，無需請求類型上下文留存表

## 發送方法返回值

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {"message_id": "14283..."},
  "message_id": "14283...",
  "message": "",
  "oopz_raw": {"messageId": "14283...", "timestamp": "..."}
}
```

## 特有事件類型

- 訊息事件擴充欄位：`oopz_area_id`、`guild_id`（頻道訊息）；`oopz_reference_message_id`（回覆）
- 通知擴充：`oopz_edited_text`、`oopz_emoji`、`oopz_reaction_type`、`oopz_persons`、`oopz_from_channel`、`oopz_channel_name`、`oopz_channel_type`、`oopz_area_name`、`oopz_role_id`、`oopz_role_name`、`oopz_ban_until`、`oopz_login_state`
- `EventMixin` 便捷方法：`get_raw_event()`、`get_area_id()`、`get_edited_text()`、`get_emoji()`、`get_reaction_type()`、`get_voice_persons()`



### Bilibili 适配

# Bilibili 平台特性文件

BilibiliAdapter 是基於 bilibili-api-python 的 B 站私信適配器，支援 Cookie / 掃碼雙登入與事件驅動的私信收發。

---

## 文件資訊

- 對應模組版本: 0.3.1
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：B 站私信機器人（無官方個人 Bot API，透過模擬登入使用 Web 私信介面）
- 适配器名稱：BilibiliAdapter
- 多賬戶支援：支援（每個賬戶一個 B 站帳號，獨立會話監聽）
- 連接方式：事件驅動會話監聽（bilibili-api `Session`）
- 認證方式：Cookie（SESSDATA / bili_jct / buvid3 / dedeuserid）或面板掃碼登入
- 鏈式修飾支援：支援 `.Reply()` 等鏈式修飾方法
- OneBot12 兼容：支援標準消息段（text / image）

## 配置說明

```toml
[BilibiliAdapter.accounts.default]
login_mode = "cookie"          # cookie=手動填寫憑證 / qrcode=面板掃碼（推薦）
sessdata = "YOUR_SESSDATA"     # cookie 模式必填
bili_jct = "YOUR_BILI_JCT"     # cookie 模式必填
buvid3 = "YOUR_BUVID3"         # 可選，降低風險概率
dedeuserid = "YOUR_UID"        # 可選，即帳號 UID
bot_id = ""                    # 留空登錄後自動獲取
enabled = true
```

**配置項說明（每個帳號）：**

- `login_mode`：登入方式。`cookie` 手動填寫憑證；`qrcode` 面板掃碼（推薦）。兩種模式的憑證最終都落在 sessdata/bili_jct 等欄位
- `sessdata` / `bili_jct`：登入狀態 Cookie（cookie 模式必填；面板中密碼形態顯示）
- `buvid3`：設備指紋 Cookie（可選），攜帶後可顯著降低風險概率
- `dedeuserid`：帳號 UID（可選），同時作為 `bot_id` 的預設來源
- `bot_id`：帳號 UID，留空則在登入後透過 `get_self_info` 自動獲取

**掃碼登入流程**：`login_mode = "qrcode"` 保存後，在 Dashboard → 組件配置 → 新增帳號嚮導中選擇「掃碼登入 B 站」→ B 站 APP 掃碼 → 手機確認 → 适配器輪詢登入狀態（scan → confirm → done），憑證自動寫入該帳號配置並生效。

> 适配器同時註冊 `POST /bilibili/qr/start`（獲取二維碼，返回圖片 URL + 會話令牌）與 `POST /bilibili/qr/poll`（輪詢登入狀態）端點，第三方前端也可直接對接。輪詢請求需攜帶 start 返回的 `poll_token`，防止未授權輪詢。

## 標準化對齊

本節說明適配器與 ErisPulse 標準化規範對齊的行為。規範詳情參見 SDK 文件《API 回應規範》（`docs/zh-TW/standards/api-response.md`）。

### Api.Using() 賬戶路由修復（0.3.1）

`Api` DSL 各方法先前未正確消費 `Using()` 指定的賬戶，現已修復：顯式 `Using()` 傳入的 `_account_id` 與事件鏈路的 `api_context`（事件來源賬戶）均可正確路由至對應賬戶的 runtime，失效時回退至首個賬戶。

### 消息事件補頂層 message_id

消息事件補充頂層 `message_id` 欄位（取自 `msg_key`），與標準回應結構一致，可直接用於 `Reply()` 鏈式修飾。

### 錯誤碼規範化（0.3.1）

bilibili_api 異常按類歸類：網路類異常（`NetworkException` 等）回傳 `33001`，平台接口錯誤回傳 `34100`（原 34000/10004 不再使用），原始回應保留在 `bilibili_raw`。

| retcode | 說明 |
|---------|------|
| 0 | 成功 |
| 10002 | 不支援的動作/訊息段 |
| 10003 | 參數/目標錯誤 |
| 33001 | 網路錯誤（連線異常、超時） |
| 34100 | B 站接口錯誤（原始回應保留在 `bilibili_raw`） |

### 元動作標準化

- `get_self_info` / `get_user_info` 的 `data` 含標準欄位：`user_id` / `user_name` / `user_displayname` / `user_remark`（B 站無備註概念，`user_remark` 恆為空）及 `avatar`
- `get_version` 回傳 `{"impl": "ErisPulse-BilibiliAdapter", "version": "...", "onebot_version": "12"}`
- `get_supported_actions` 回傳支援的動作名稱列表

### 其他

- `call_api` 同時接受標準欄位 `account_id` 與舊欄位名 `_account_id`（標準名優先）；框架 ApiDSL 自動適配
- Converter 繼承框架 `BaseConverter`，公共欄位（id/time/platform/self/raw）由框架統一建構

## 消息發送

所有發送方法返回 Task，await 後得到標準響應（見「返回值格式」）。

### 基礎發送

```python
from ErisPulse import sdk
bili = sdk.adapter.get("bilibili")

# 文本私信（target 為對方 UID）
await bili.Send.To("user", "123456789").Text("Hello Bilibili!")

# 圖片私信（URL 或本地路徑，轉 B 站私信圖片）
await bili.Send.To("user", "123456789").Image("https://example.com/pic.jpg")
await bili.Send.To("user", "123456789").Image("./local.png")
```

### 鏈式修飾方法

```python
# 回覆指定消息（msg_key 來自收到消息的 message_id）
await bili.Send.To("user", "123456789").Reply("msg_key").Text("收到！")
```

### OneBot12 標準段發送

```python
message = [
    {"type": "text", "data": {"text": "第一行"}},
    {"type": "image", "data": {"file": "https://example.com/img.jpg"}},
]
await bili.Send.To("user", "123456789").Raw_ob12(message)
```

### 多帳號發送

```python
await bili.Send.Using("account2").To("user", "123456789").Text("來自第二個帳號")
```

### 支援與不支援的消息段

| 段 | 支援 | 說明 |
|----|------|------|
| `text` | 支援 | 拼接後通過 `send_msg`（TEXT）發送 |
| `image` | 支援 | `file` 為 URL / 本地路徑，通過 `send_msg`（PICTURE）發送 |
| `reply` | 部分支援 | 修飾器接受，B 站私信無引用展示，僅作發送上下文 |
| `mention` / `face` / `voice` / `video` / `file` 等 | 不支援 | 回傳 `retcode=10002` 並列出收到的段類型 |

## 標準 API 動作（Api）

```python
from ErisPulse import sdk
bili = sdk.adapter.get("bilibili")

# 自身資訊（暱稱/頭像/UID）
result = await bili.Api.get_self_info()

# 用戶公開資訊（任意用戶，暱稱/頭像）
result = await bili.Api.get_user_info("123456789")

# 拉取指定會話的歷史訊息（begin_seqno 用於翻頁）
result = await bili.Api.get_session_msgs("123456789", begin_seqno=0)

# 狀態與版本
result = await bili.Api.get_status()
result = await bili.Api.get_version()

# 多帳戶
result = await bili.Api.Using("account2").get_self_info()
```

### 支援的標準動作

| 方法 | 說明 | 資料來源 |
|------|------|---------|
| `get_self_info()` | 自身資訊（mid/name/face） | Web API（空間資訊） |
| `get_user_info(user_id)` | 用戶公開資訊（暱稱/頭像） | Web API（用戶資訊卡） |
| `get_session_msgs(talker_id, begin_seqno)` | 會話歷史訊息 | Web 私信介面（session_msgs） |
| `get_status()` | 適配器運行狀態 | 本地 |
| `get_version()` | 適配器版本（impl/version/onebot_version） | 本地 |
| `get_supported_actions()` | 支援的動作名稱列表 | 本地 |

### 不支援的標準動作

以下標準動作 B 站私信無對應能力，呼叫回傳 `retcode=10002`：

- `get_friend_list` / `get_group_list` / `get_group_member_info`
- `delete_message`（B 站私信僅對方可撤回自己的訊息）
- `set_group_name` / `leave_group` 等群管理類

### 通用動作入口

```python
# send_message：文字與圖片段組合發送（等價於 Send 鏈）
result = await bili.call_api(
    "send_message",
    account_id="default",
    target_id="123456789",
    message=[{"type": "text", "data": {"text": "hi"}}],
)
```

### 內容瀏覽擴展動作（供生態模組使用）

透過 `Api.call()` / `call_api()` 提供內容瀏覽擴展（供 `call_adapter_api` 等生態模組使用）：

```python
result = await bili.Api.call("get_user_dynamics", uid="123456789")   # 用戶動態（簡化條目）
result = await bili.Api.call("search_video", keyword="關鍵字", page=1)  # 影片搜尋
result = await bili.Api.call("get_popular")                          # 熱門內容
```

## 返回值格式

所有發送與 API 方法遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",              # ok / failed
    "retcode": 0,                # 0 成功；10002 不支援；10003 參數/目標錯誤；33001 網路錯誤；34100 B 站接口錯誤
    "data": {...},               # 响应数据（send_msg 原始返回）
    "self": {"platform": "bilibili", "user_id": "..."},
    "message_id": "123456",      # B 站 msg_key
    "message": "",               # 錯誤信息
    "bilibili_raw": {...}        # 原始响应
}
```

## 事件類型

需要 `platform == "bilibili"` 檢測再使用本平台特性。

### 事件映射

| B 站私信事件 | Adapter 事件 | 說明 |
|--------------|--------------|------|
| TEXT（文本消息） | message（text 段） | 常規私聊文本 |
| PICTURE（圖片消息） | message（image 段） | content.pictures → image 段（URL） |
| WITHDRAW（撤回） | 僅記錄日誌 | 對方撤回消息 |

### 事件欄位示例

```python
{
  "id": "uuid",
  "time": 1793277000,
  "type": "message",
  "detail_type": "private",
  "platform": "bilibili",
  "self": {"platform": "bilibili", "user_id": "10000", "user_name": "Bot 昵稱", "account_id": "default"},
  "user_id": "123456789",                  # 對方 UID（sender_uid）
  "user_nickname": "小王",                  # content.sender_name（可能缺失）
  "message": [{"type": "text", "data": {"text": "你好"}}],
  "alt_message": "你好",
  "bilibili_raw": {...},                   # B 站原始私信數據
  "bilibili_raw_type": "text"              # text / picture
}
```

### 擴展欄位說明

- 所有特有欄位均以 `bilibili_` 前綴標識（`bilibili_raw` / `bilibili_raw_type`）
- 接收圖片為 image 段，`data.file` 是 B 站圖床 URL
- `user_nickname` 來自消息 content 的 `sender_name`，部分消息類型可能缺失

## 注意事項

1. **B 站無官方個人 Bot API**：本適配器透過模擬登入使用 Web 私信介面，屬非官方用法，介面可能隨 B 站更新而變動
2. **風險控制**：高頻率/批量私信極易觸發風險控制（帳號私信功能被臨時禁言）。請務必在模組側做節流；`buvid3` 攜帶後可降低概率
3. **登入狀態失效**：Cookie 過期後適配器會記錄錯誤日誌，請重新掃碼或更新 Cookie；憑據面板中密碼以形態顯示
4. 個人對話限制：僅支援一對一私信；粉絲群聊暫不支援
5. 合規：請勿用於騷擾、營銷群發等違規用途，遵守 B 站社區規則



### Minecraft 适配

# Minecraft 平台特性文件

MinecraftAdapter 是基於 RCON 協議的 Minecraft Java 版伺服器適配器，支援命令執行、訊息傳送與日誌事件監聽。

---

## 文檔資訊

- 對應模組版本: 0.1.2
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：Minecraft Java 版伺服器機器人（透過 RCON 遠端控制台）
- 适配器名稱：MinecraftAdapter
- 多伺服器支援：支援（每帳號一臺伺服器，斷線自動重連）
- 連接方式：RCON TCP 長連線（保活 + 指數退避重連）
- 認證方式：RCON 密碼（server.properties 的 rcon.password）
- 事件監聽：日誌 tail（可選，聊天/加入/退出）
- 鏈式修飾支援：支援 `.At()` 等鏈式修飾方法
- OneBot12 兼容：僅 text 段（RCON 無法發送媒體）

## 伺服器前置設定

`server.properties`：

```properties
enable-rcon=true
rcon.port=25575
rcon.password=your_rcon_password
```

## 配置說明

```toml
[MinecraftAdapter.accounts.default]
host = "127.0.0.1"             # RCON 伺服器位址
port = 25575                   # RCON 端口
password = "your_rcon_password"
bot_id = ""                    # 留空預設為帳戶名
enable_log_tail = false        # 啟用日誌監聽（聊天/加入/退出事件）
log_path = "logs/latest.log"   # 日誌檔案路徑
poll_interval = 1.0            # 日誌掃描間隔（秒）
enabled = true
```

**配置項說明（每個帳戶）：**

- `host` / `port` / `password`：RCON 端點（必填）
- `bot_id`：事件中的機器人標識（預設為帳戶名），同時作為全服廣播的 `group_id`
- `enable_log_tail`：日誌事件開關（預設關閉）。關閉時適配器為純命令模式（只發送、不產生事件）
- `log_path`：日誌檔案路徑。要求適配器與伺服器**同機執行**或日誌目錄已掛載；支援日誌滾動（latest.log 輪轉後自動重置讀取位置）
- `poll_interval`：日誌掃描間隔（秒，最小 0.2）

## 標準化對齊

本節說明適配器與 ErisPulse 標準化規範對齊的行為。規範詳情參見 SDK 文件《API 回應規範》（`docs/zh-TW/standards/api-response.md`）。

### Api.Using() 帳戶路由修復（0.1.2）

`Api` DSL 各方法此前未正確消費 `Using()` 指定的帳戶，現已修復：顯式 `Using()` 傳入的 `_account_id` 與事件鏈路的 `api_context`（事件來源帳戶）均能正確路由到對應伺服器的 runtime，未指定時回退首個帳戶。

### 訊息事件補頂層 message_id

訊息事件補充頂層 `message_id` 欄位（UUID；tellraw/say 無真實訊息 ID，為產生的訊息標識）。

### 加入/退出事件 detail_type 標準化（0.1.2）

玩家加入/退出事件的 `detail_type` 從 `server_joined` / `server_left` 標準化為 `group_member_increase` / `group_member_decrease`，原始類型保留在 `sub_type`：

| 原生類型 | 標準化 detail_type | sub_type |
|----------|-------------------|----------|
| server_joined | `group_member_increase` | `server_joined` |
| server_left | `group_member_decrease` | `server_left` |

### 擴展動作標準化（0.1.2）

擴展動作提供帶平台前綴的呼叫形式，舊方法名保留相容：

- `Api.call("minecraft.get_player_list")` / `call_api("minecraft.get_player_list")`（舊 `get_player_list` 保留）
- `Api.call("minecraft.exec", command="...")` / `call_api("minecraft.exec", ...)`（舊 `exec` 保留）

### 元動作標準化

- `get_self_info` 的 `data` 含標準欄位：`user_id` / `user_name` / `user_displayname` 及 `host`
- `get_version` 回傳 `{"impl": "ErisPulse-MinecraftAdapter", "version": "...", "onebot_version": "12"}`
- `get_supported_actions` 回傳支援的動作名列表

### 其他

- `call_api` 同時接受標準欄位 `account_id` 與舊欄位名 `_account_id`（標準名優先）；框架 ApiDSL 自動適配

## 消息發送

所有發送方法返回 Task，await 後得到標準響應（見「返回值格式」）。

### 基礎發送

```python
from ErisPulse import sdk
mc = sdk.adapter.get("minecraft")

# 單人消息（tellraw 純文本）
await mc.Send.To("user", "Steve").Text("Hello Steve")

# 全服廣播（say）
await mc.Send.To("server", "myserver").Text("伺服器廣播")
```

### 鏈式修飾方法

```python
# @玩家（tellraw 中內聯渲染為玩家名）
await mc.Send.To("server", "myserver").At("Steve").Text(" 看看這個")
```

### 多伺服器發送

```python
await mc.Send.Using("server2").To("server", "s2").Text("來自第二台伺服器")
```

### 支援與不支援的消息段

| 段 | 支援 | 說明 |
|----|------|------|
| `text` | 支援 | 拼接後按目標類型轉 tellraw / say |
| `mention` | 支援 | 渲染為玩家名內聯 |
| `reply` | 部分支援 | 接受但 Minecraft 無引用展示 |
| `image` / `audio` / `video` / `file` | 不支援 | 回傳 `retcode=10002` 並列出段類型 |

### 目標類型

| target_type | 行為 |
|-------------|------|
| `user` | `tellraw <玩家名> {"text":"..."}` 僅該玩家可見 |
| `server` / `group` | `say <內容>` 全服廣播（group_id 為 bot_id） |

## 標準 API 動作（Api）

```python
from ErisPulse import sdk
mc = sdk.adapter.get("minecraft")

# 線上玩家列表（解析 list 命令輸出）
result = await mc.Api.get_player_list()       # {"players": ["Steve", "Alex"], "raw": "..."}
# 也可用帶前綴的擴展動作形式
result = await mc.Api.call("minecraft.get_player_list")

# 連線狀態
result = await mc.Api.get_status()            # {"status": "ok", "connected": true}

# 伺服器身份
result = await mc.Api.get_self_info()         # {user_id, user_name, host}

# 版本
result = await mc.Api.get_version()

# 多伺服器
result = await mc.Api.Using("server2").get_player_list()
```

### 支援的標準動作

| 方法 | 說明 | 資料來源 |
|------|------|---------|
| `get_status()` | RCON 連線狀態 | 本地 |
| `get_self_info()` | 伺服器身份（bot_id/帳戶名/host:port） | 本地 |
| `get_player_list()` | 線上玩家列表（解析 `list` 命令輸出；擴展名 `minecraft.get_player_list`） | RCON |
| `get_version()` | 適配器版本（impl/version/onebot_version） | 本地 |
| `get_supported_actions()` | 支援的動作名列表 | 本地 |

### 平台擴展動作

透過 `Api.exec(cmd)` 執行任意 RCON 命令（等價於 `call_api("minecraft.exec", command=...)`，舊名 `exec` 保留相容）：

```python
# 白名單管理
await mc.Api.exec("whitelist add Alex")
await mc.Api.exec("whitelist remove Alex")

# 伺服器管理
await mc.Api.exec("time set day")
await mc.Api.exec("weather clear")
await mc.Api.exec("op Alex")
await mc.Api.exec("kick Steve")

# 資料與計分板
await mc.Api.exec("scoreboard objectives add kills deathCount")
```

> **安全提醒**：`Api.exec` 擁有伺服器主控台完整權限（包括 stop/deop 等），請勿將未鑑權的入口暴露給不可信呼叫方。

### 不支援的標準動作

以下標準動作 RCON 無對應能力，呼叫回傳 `retcode=10002` 或 `33001`（未連線）：

- `delete_message`（Minecraft 無訊息撤回）
- `get_friend_list` / `get_group_list`（用 `get_player_list` 替代）

### 通用動作入口

```python
# send_message：等價於 Send 鏈
result = await mc.call_api(
    "send_message",
    account_id="default",
    target_type="user", target_id="Steve",
    message=[{"type": "text", "data": {"text": "hi"}}],
)
```

## 發送方法返回值

```python
{
    "status": "ok",                  # ok / failed
    "retcode": 0,                    # 0 成功；33001 未連接/執行失敗；10002 不支援
    "data": {"command_output": "..."},  # RCON 命令回顯
    "self": {"platform": "minecraft", "user_id": "mc1"},
    "message_id": "uuid",            # 生成的消息標識（tellraw/say 無真實消息 ID）
    "message": "",
    "minecraft_raw": {"output": "..."}
}
```

## 事件類型（enable_log_tail = true）

需要 `platform == "minecraft"` 偵測再使用本平台特性。**RCON 協定收不到聊天事件**（純請求-回應協定），事件面依賴日誌監聽。

### 事件對應

| 伺服器日誌行 | Adapter 事件 | 說明 |
|--------------|--------------|------|
| `[12:34:56] [...]: <Steve> 你好` | message（`detail_type: server`） | 玩家聊天 |
| `[12:35:00] [...]: Alex joined the game` | notice（`detail_type: group_member_increase`，`sub_type: server_joined`） | 玩家加入 |
| `[12:36:00] [...]: Alex left the game` | notice（`detail_type: group_member_decrease`，`sub_type: server_left`） | 玩家退出 |

### 事件欄位範例

```python
# 聊天
{
  "id": "uuid",
  "time": 1793277000,
  "type": "message",
  "detail_type": "server",
  "platform": "minecraft",
  "self": {"platform": "minecraft", "user_id": "mc1", "user_name": "mc1", "account_id": "default"},
  "user_id": "Steve",                      # 玩家名
  "message": [{"type": "text", "data": {"text": "你好世界"}}],
  "alt_message": "你好世界",
  "group_id": "mc1",                       # bot_id
  "minecraft_raw": {"line": "[12:34:56] [Server thread/INFO]: <Steve> 你好世界"},
  "minecraft_raw_type": "log_line"
}

# 加入（notice）
{
  "type": "notice",
  "detail_type": "group_member_increase",  # 退出為 group_member_decrease
  "sub_type": "server_joined",             # 原生類型保留在 sub_type（退出為 server_left）
  "user_id": "Alex",
  "operator_id": "Alex",
  "group_id": "mc1",
  "minecraft_raw": {"line": "..."},
  "minecraft_raw_type": "log_line"
}
```

### 回環去重

`say` / `tellraw` 指令的回顯同樣會寫入日誌。適配器在發送時記錄內容指紋（30 秒窗口），日誌中出現相同內容時跳過發出，避免 bot 發出的訊息被當成收到的事件回環。

## 注意事項

1. **RCON 無法接收聊天事件**：協議本身的限制（純請求-回應），事件面必須啟用日誌監聽
2. **日誌路徑可達性**：適配器與伺服器同機運行，或日誌目錄已掛載（容器場景掛載 `logs/`）
3. **日誌格式**：依賴 vanilla / 主流服務端（Paper、Fabric 等）預設格式；修改過日誌格式的插件（如自定義 chat 插件）可能解析不到
4. **RCON 併發限制**：Minecraft RCON 為單連接串行處理；適配器內建鎖與保活（30 秒空命令）
5. **回環去重視窗**：30 秒內相同內容只發射一次
6. **安全**：`Api.exec` 為控制台級權限，請勿暴露給不可信調用方



### 邮件适配

# 郵件平台特性文件

EmailAdapter 是基於 SMTP/IMAP 協議的郵件適配器，支援郵件發送、接收和處理。

---

## 文件資訊

- 對應模組版本: 4.3.2
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：透過標準 SMTP/IMAP 協議收發郵件的通用適配器
- 適配器名稱：EmailAdapter
- 多帳戶支援：支援同時設定多個電子郵箱帳戶
- 連接方式：IMAP 長輪詢接收 + SMTP 發送
- 認證方式：電子郵箱地址 + 密碼/授權碼
- OneBot12 兼容：支援發送 OneBot12 格式訊息

## 配置說明

### 全局配置（EmailAdapter）

| 配置項 | 類型 | 默認值 | 說明 |
|--------|------|--------|------|
| `imap_server` | str | `imap.example.com` | 默認 IMAP 伺服器地址 |
| `imap_port` | int | `993` | 默認 IMAP 端口 |
| `smtp_server` | str | `smtp.example.com` | 默認 SMTP 伺服器地址 |
| `smtp_port` | int | `465` | 默認 SMTP 端口 |
| `ssl` | bool | `true` | 是否默認啟用 SSL |
| `timeout` | int | `30` | 默認連接超時（秒） |
| `poll_interval` | int | `60` | IMAP 輪詢間隔（秒） |
| `max_retries` | int | `3` | 連接失敗最大重試次數 |

### 帳戶配置（EmailAdapter.accounts）

每個帳戶對應一個獨立的郵箱。帳戶級配置優先於全局配置。

```toml
[EmailAdapter.accounts.default]
email = "user@example.com"
password = "your-password-or-auth-code"
imap_server = "imap.example.com"    # 可選，留空使用全局默認
imap_port = 993                      # 可選
smtp_server = "smtp.example.com"    # 可選
smtp_port = 465                      # 可選
ssl = true                           # 可選
timeout = 30                         # 可選
enabled = true

[EmailAdapter.accounts.backup]
email = "backup@example.com"
password = "another-password"
enabled = true
```

## v5 範式更新 (4.2.0)

- **Api DSL 最小集**：get_self_info（電子信箱）/get_status/get_version/get_supported_actions
- **spawn_background 任務歸屬**：IMAP 輪詢任務改用 runtime.spawn_background
- **框架軟依賴**：運行時檢測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌
- 導入路徑更新至 Core.Bases；_load_accounts 保留（全域預設值合併為該適配器特有邏輯）

## 標準化對齊（4.3.2）

響應結構與錯誤碼遵循 [API 響應規範](../standards/api-response.md)。

### 事件與響應欄位

- **消息事件補齊頂層 `message_id`**：取郵件 `Message-ID` 頭
- **無 `Message-ID` 的郵件事件 id 回退 uuid**：事件 `id` 與 `message_id` 不再為空，避免事件因 id 重複被下游去重吞掉
- **`get_self_info` 原始數據位於響應頂層 `email_raw`**，標準欄位含 `user_id`（郵箱地址）

### HTML 發送方法

- `.Html(html: str)`：發送 HTML 格式郵件
- `.HTML(html: str)`：`.Html()` 的別名（與標準 Send 方法命名保持一致）

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 網路錯誤 | SMTP/IMAP 連接類失敗（超時、拒連等） |
| 34100 | 平台失敗 | SMTP 拒絕（收件人/發件人/數據/認證被拒）；原始錯誤保留在 `email_raw` |
| 10003 | 參數錯誤 | 缺少或無效參數 |

### 帳戶與多帳戶

- `Send` 讀取 `send_context`（事件帳戶兜底）：從事件上下文調用 `Send` 時預設回落到來源帳戶
- 多帳戶發送用 `Send.Using("帳戶名")` 明確指定

---

### 已對接平台能力

- **接收**：IMAP 輪詢收信（正文/HTML/附件解析為消息段），未讀增量檢測
- **發送**：SMTP 發信（Subject/Text/Html/Cc/Bcc/ReplyTo/Attachment），支援多帳戶
- **API**：帳戶資訊與運行狀態（最小集）；郵件撤回/群組等概念不適用

---

## 支援的消息發送類型

所有發送方法均透過鏈式語法實現：

```python
from ErisPulse.Core import adapter
mail = adapter.get("email")

# 簡單純文字郵件
await mail.Send.To("private", "to@example.com").Subject("測試").Text("內容")

# 帶附件的 HTML 郵件
await mail.Send.To("private", "to@example.com") \
    .Subject("HTML郵件") \
    .Cc(["cc1@example.com", "cc2@example.com"]) \
    .Attachment("report.pdf") \
    .Html("<h1>HTML內容</h1>")

# 使用 Raw_ob12 發送標準 OB12 消息
await mail.Send.To("private", "to@example.com").Raw_ob12([
    {"type": "text", "data": {"text": "郵件正文"}},
    {"type": "file", "data": {"file": "/path/to/attachment.pdf"}},
])

# 指定發送帳戶（多帳戶）
await mail.Send.Using("default").To("private", "to@example.com").Text("內容")
```

> 注意：使用鏈式語法時，參數方法（Subject / Cc / Attachment 等）必須在發送方法（Text / Html / Raw_ob12）之前調用。

### 基礎發送方法

| 方法 | 說明 |
|------|------|
| `.Text(text: str)` | 發送純文字郵件 |
| `.Html(html: str)` | 發送 HTML 格式郵件（`.HTML(html)` 為別名） |
| `.MergeForward(nodes, title)` | 發送合併轉發郵件（正文為 `<details>` 折疊 HTML 卡片，主題預設取標題） |
| `.Raw_ob12(message, **kwargs)` | 發送 OneBot12 格式消息 |

### 鏈式修飾方法（返回 self，可組合使用）

| 方法 | 說明 |
|------|------|
| `.Subject(subject: str)` | 設置郵件主題 |
| `.Cc(emails: Union[str, List[str]])` | 設置抄送地址 |
| `.Bcc(emails: Union[str, List[str]])` | 設置密送地址 |
| `.ReplyTo(email: str)` | 設置回覆地址 |
| `.Attachment(file, filename: str = None)` | 添加附件 |

### OB12 消息段反向轉換（Raw_ob12）

| OB12 消息段 | 轉換為郵件內容 |
|------------|--------------|
| `text` | 純文字正文 |
| `image` | 圖片附件 |
| `video` | 影片附件 |
| `file` | 檔案附件 |
| `audio` | 音訊附件 |
| `markdown` | 轉為 HTML 正文 |

## 特有事件類型

### 核心差異點

1. 郵件事件均為 `message` 類型，`detail_type` 固定為 `private`
2. `user_id` 為寄件人**純郵箱地址**，`user_nickname` 為寄件人顯示名
3. `message` 消息段為標準 OB12 格式（text 段 + file 段）
4. 郵件主題透過 `email_subject` 擴展欄位取得
5. 完整原始資料保留在 `email_raw` 欄位中

### 新郵件事件（email_new）

```json
{
  "id": "<message-id@example.com>",
  "time": 1751990446,
  "type": "message",
  "detail_type": "private",
  "platform": "email",
  "self": {
    "platform": "email",
    "user_id": "bot@example.com"
  },
  "message_id": "<message-id@example.com>",
  "message": [
    {
      "type": "text",
      "data": {
        "text": "郵件正文內容"
      }
    }
  ],
  "alt_message": "郵件主題",
  "user_id": "sender@example.com",
  "user_nickname": "Saber"
}
```

### 帶附件的郵件

```json
{
  "message": [
    {
      "type": "text",
      "data": {
        "text": "請查收附件"
      }
    },
    {
      "type": "file",
      "data": {
        "file_id": "document.pdf",
        "file_name": "document.pdf",
        "size": 102400
      }
    }
  ]
}
```

### 回覆郵件事件（email_reply）

當郵件包含 `References` 或 `In-Reply-To` 頭時，`email_raw_type` 為 `email_reply`：

```json
{
  "email_raw_type": "email_reply",
  "email_raw": {
    "references": "<original-msg-id@example.com>",
    "in_reply_to": "<original-msg-id@example.com>"
  }
}
```

## 擴展欄位說明

| 欄位 | 類型 | 說明 |
|------|------|------|
| `email_raw` | dict | 完整原始郵件資料（subject/from/to/date/cc/bcc/text_content/html_content/attachments 等） |
| `email_raw_type` | str | 原始事件類型：`email_new`（新郵件）或 `email_reply`（回覆郵件） |
| `email_subject` | str | 郵件主旨（便捷存取） |
| `email_from` | str | 寄件人純郵件地址（便捷存取） |
| `attachments` | list | 附件資料清單（含二進位 `data` 欄位，向後相容） |

## 標準事件示例

### 完整郵件事件

```json
{
  "id": "<abc123@example.com>",
  "time": 1751990446,
  "type": "message",
  "detail_type": "private",
  "platform": "email",
  "self": {
    "platform": "email",
    "user_id": "bot@example.com"
  },
  "message_id": "<abc123@example.com>",
  "message": [
    {
      "type": "text",
      "data": {
        "text": "請查收附件"
      }
    },
    {
      "type": "file",
      "data": {
        "file_id": "document.pdf",
        "file_name": "document.pdf",
        "size": 102400
      }
    }
  ],
  "alt_message": "會議通知",
  "user_id": "sender@example.com",
  "user_nickname": "Sender",
  "email_subject": "會議通知",
  "email_from": "sender@example.com",
  "email_raw": {
    "subject": "會議通知",
    "from": "\"Sender\" <sender@example.com>",
    "to": "<bot@example.com>",
    "date": "Wed, 9 Jul 2026 02:00:46 +0800",
    "message_id": "<abc123@example.com>",
    "references": "",
    "in_reply_to": "",
    "cc": "",
    "bcc": "",
    "text_content": "請查收附件",
    "html_content": "<p>請查收附件</p>",
    "attachments": ["document.pdf"]
  },
  "email_raw_type": "email_new",
  "attachments": [
    {
      "filename": "document.pdf",
      "content_type": "application/pdf",
      "size": 102400,
      "data": "..."
    }
  ]
}
```

## 發送方法返回值

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "message_id": "<sent-msg-id@example.com>",
    "time": 1751990446
  },
  "message_id": "<sent-msg-id@example.com>",
  "message": "",
  "email_raw": {
    "success": true,
    "message": "Email sent successfully"
  }
}
```

## 事件處理示例

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_email(event):
    if event.get("platform") != "email":
        return
    # 寄件人純郵箱地址
    sender = event["user_id"]              # sender@example.com
    
    # 寄件人顯示名
    nickname = event.get("user_nickname")  # Sender
    
    # 郵件主題
    subject = event.get("email_subject")   # 會議通知
    
    # 純文本正文（第一個 text 段）
    text = event.get_text()
    
    # 完整原始數據
    raw = event.get("email_raw", {})
    html = raw.get("html_content", "")
    
    # 處理附件
    for seg in event.get("message", []):
        if seg["type"] == "file":
            filename = seg["data"]["file_name"]
            size = seg["data"]["size"]
    
    # 回覆郵件
    await event.reply(f"已收到：{subject}")
```



### Webhook 适配

# Webhook 通用橋接適配器平台特性文件

WebhookAdapter 是一個協議級雙向橋接適配器，不綁定任何特定平台：入站將外部系統 POST 的 JSON 轉為 OneBot12 事件，出站將模組 Send 轉為 POST 到外部系統。

---

## 文件資訊

- 對應模組版本: 4.3.2
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：任意能發起 HTTP 請求的系統均可透過本適配器接入 ErisPulse
- 適配器名稱：WebhookAdapter
- 平台標識：`webhook`
- 多帳戶支援：每個帳戶是獨立的橋接配置（bot_id / callback_path / outgoing_url / secret）
- 框架要求：軟依賴 `ErisPulse>=2.7.1`（執行時偵測提示，不強制）

## 已對接平台能力

- **入站**：外部系統 POST 到 callback_path → 轉為 OneBot12 事件（json/text 段透傳）
- **出站**：模組 Send → POST 到 outgoing_url（雙橋接）
- **API**：橋接身份資訊與執行狀態（最小集）

## v5 範式更新（4.2.0）

- **Api DSL 最小集**：get_self_info/get_status/get_version/get_supported_actions
- **框架軟依賴**：執行時偵測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌
- 匯入路徑更新至 Core.Bases

## 標準化對齊（4.3.2）

回應結構與錯誤碼遵循 [API 回應規範](../standards/api-response.md)。

### 事件欄位

- **訊息事件補齊頂層 `message_id`**：優先透傳入站 body 的 `message_id`，缺失時以 uuid 兜底（避免下游按 message_id 去重/回覆時拿到空值）
- **事件注入 `self.account_id`**（帳戶名）：多帳戶場景下 `event.reply()` 自動路由到受理該事件的帳戶
- **`alt_message` 空字串兜底**：入站未提供時補空字串，保證標準欄位完整
- **JSON 段名改為 `webhook_json`**：未加平台前綴的裸 `json` 段統一歸一為 `webhook_json`（遵循平台擴展段命名規則）
- Converter 復用框架 `BaseConverter`（公共欄位由 `build_base_event` 統一建構）
- `get_self_info` 補齊標準欄位：`user_id`（帳戶 bot_id）/ `user_name` / `user_displayname`（`webhook:{帳戶名}`）

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 網路錯誤 | 出站 POST 目標失敗（連線/逾時等） |
| 10003 | 參數錯誤 | 出站 URL 未配置、參數缺失等 |

### 帳戶與多帳戶

- `call_api` 支援雙相容帳戶欄位：`account_id`（標準名）/ `_account_id`（舊名），框架 ApiDSL（`Api.Using(...)`）自動適配
- `Send` 讀取 `send_context`（事件帳戶兜底）：從事件上下文呼叫 `Send` 時預設回落到來源帳戶

## 總覽

Webhook 適配器是一個**協議級橋接器**，不綁定任何特定平台。它透過 HTTP 收發訊息，使任何能發起 HTTP 請求的系統都能接入 ErisPulse。

```
入站方向                                出站方向
────────                                ────────
外部系統                                ErisPulse 模組
   │                                       │
   │ POST JSON                             │ Send.Text(...)
   ▼                                       ▼
┌──────────────────────────────────────────────────┐
│              WebhookAdapter                       │
│  ┌──────────────────┐   ┌──────────────────┐    │
│  │ 入站路由          │   │ 出站轉發          │    │
│  │ GET  (健康檢查)   │   │ client.post()    │    │
│  │ POST (接收事件)   │   │ → outgoing_url   │    │
│  └────────┬─────────┘   └────────▲─────────┘    │
│           │                      │               │
│           ▼                      │               │
│  ┌──────────────────┐   ┌──────────────────┐    │
│  │ WebhookConverter │   │ Send 類          │    │
│  │ JSON → OneBot12  │   │ 訊息段 → JSON    │    │
│  └────────┬─────────┘   └────────▲─────────┘    │
└───────────┼──────────────────────┼───────────────┘
            ▼                      │
     adapter.emit(event)    call_api("send_message")
            │                      │
            ▼                      │
       ErisPulse 事件系統 ◄────────┘
```

## 多帳戶模型

每個帳戶是一個獨立的橋接配置，互不干擾：

| 帳戶 | bot_id | callback_path | outgoing_url | secret |
|------|--------|---------------|--------------|--------|
| `default` | `webhook_bot` | `/webhook/default` | `https://a.com/recv` | `key1` |
| `discord` | `discord_bot` | `/webhook/discord` | `https://b.com/send` | `key2` |

每個帳戶啟動時獨立註冊路由、獨立 emit connect。

### 帳戶配置欄位

| 欄位 | 必填 | 說明 |
|------|------|------|
| `bot_id` | 否 | Bot 身份 ID（由此橋接表示） |
| `callback_path` | 否 | 入站回呼路徑（支援 `{account}` 佔位符） |
| `outgoing_url` | 否 | 出站目標 URL（模組發送訊息時 POST 到此地址） |
| `secret` | 否 | 鑑權金鑰（留空則停用驗證；配置面板中以密文儲存） |

## 入站協議

### 1. 健康檢查（GET）

- **路徑**：`{callback_path}`
- **方法**：`GET`
- **鑑權**：無
- **回應**：

```json
{"status": "ok", "account": "default"}
```

### 2. 接收事件（POST）

- **路徑**：`{callback_path}`
- **方法**：`POST`
- **Content-Type**：`application/json`
- **鑑權**（配置 secret 時）：Header `X-Webhook-Secret` 或 Query `?secret=`

#### 請求 Body

```json
{
  "user_id": "u123",
  "user_nickname": "使用者名稱",
  "group_id": "群組ID（僅群組會話）",
  "detail_type": "private",
  "message_id": "可選，透傳為事件 message_id（缺失時自動生成 uuid）",
  "alt_message": "可選，純文字備援",
  "message": [
    {"type": "text", "data": {"text": "訊息內容"}}
  ],
  "raw": {}
}
```

| 欄位 | 必填 | 說明 |
|------|------|------|
| `user_id` | 是 | 發送者 ID |
| `user_nickname` | 否 | 發送者暱稱 |
| `group_id` | 否 | 群組/頻道 ID（群組會話時提供） |
| `detail_type` | 否 | 會話類型（`private`/`group`），未指定時使用帳戶預設 |
| `message_id` | 否 | 訊息 ID，透傳為事件頂層 `message_id`（缺失時 uuid 兜底） |
| `alt_message` | 否 | 純文字備援，缺失時空字串兜底 |
| `message` | 是 | OneBot12 訊息段陣列 |
| `raw` | 否 | 原始資料，原樣存入 `webhook_raw` |

#### 回應

```json
{"status": "ok"}
```

錯誤回應帶 HTTP 狀態碼：

| 狀態碼 | 含義 |
|--------|------|
| 400 | 無效 JSON / body 非物件 |
| 401 | 鑑權失敗 |
| 404 | 未知帳戶 |
| 500 | 事件分發失敗 |

### 3. 欄位映射（入站 JSON → OneBot12 事件）

| 入站 JSON | OneBot12 事件欄位 | 說明 |
|-----------|-------------------|------|
| — | `id` | 自動生成 |
| — | `time` | 目前 Unix 時間戳（秒） |
| — | `type` | 固定 `message` |
| `detail_type` | `detail_type` | 未指定時使用帳戶預設值 |
| — | `platform` | 固定 `webhook` |
| — | `self.platform` | 固定 `webhook` |
| — | `self.user_id` | 帳戶 `bot_id` |
| — | `self.account_id` | 帳戶名（4.3.2 注入，多帳戶路由） |
| `user_id` | `user_id` | 透傳 |
| `user_nickname` | `user_nickname` | 透傳（可選） |
| `group_id` | `group_id` | 透傳（可選） |
| `message_id` | `message_id` | 透傳，缺失時 uuid 兜底（4.3.2） |
| `alt_message` | `alt_message` | 透傳，缺失時空字串兜底（4.3.2） |
| `message` | `message` | 透傳 |
| 完整 body | `webhook_raw` | 原始請求 |
| 帳戶名 | `webhook_account` | 產生事件的帳戶名 |
| `type` 或 `message` | `webhook_raw_type` | 原始事件類型 |

> 裸 `json` 段（`{"type": "json", ...}`）在入站/出站兩側均歸一為 `webhook_json` 段。

## 出站協議

### 1. 發送訊息

當模組呼叫 `Send.To(...).Text(...)` 等方法時，適配器向 `outgoing_url` 發起 POST：

- **方法**：`POST`
- **Content-Type**：`application/json`
- **鑑權 Header**（配置 secret 時）：`X-Webhook-Secret: {secret}`

#### 請求 Body

```json
{
  "target_type": "private",
  "target_id": "target_user_id",
  "account": "default",
  "message": [
    {"type": "text", "data": {"text": "訊息內容"}}
  ],
  "timestamp": 1700000000
}
```

| 欄位 | 說明 |
|------|------|
| `target_type` | 目標類型（來自 `Send.To(type, id)`），未指定時使用帳戶預設 |
| `target_id` | 目標 ID（來自 `Send.To`） |
| `account` | 發送帳戶名 |
| `message` | OneBot12 訊息段陣列 |
| `timestamp` | 發送時間戳（秒） |

### 2. 回應標準化

適配器把出站目標回傳的回應標準化為 ErisPulse 標準回應格式：

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {"message_id": "...", ...},
  "message_id": "...",
  "message": "",
  "webhook_raw": {}
}
```

從目標回應 JSON 的 `message_id` 欄位擷取訊息 ID。若目標未回傳 `message_id`，則為空字串。

請求失敗時回傳錯誤回應（`status: "failed"`, `retcode: 33001`）。

## Send 方法

| 方法 | 說明 |
|------|------|
| `Text(text)` | 發送文字，封裝為 `[{"type":"text","data":{"text":text}}]` |
| `Image(file)` | 發送圖片，封裝為 `[{"type":"image","data":{"file":file}}]` |
| `Raw_ob12(message)` | 發送 OneBot12 原始訊息段 |
| `Json(data)` | 原始 JSON 透傳，封裝為 `[{"type":"webhook_json","data":{"raw":data}}]` |

`At` / `AtAll` / `Reply` 修飾器由框架基底類別提供，透過 `_apply_modifiers` 合併到訊息段。

## 事件擴展方法（WebhookEventMixin）

| 方法 | 說明 |
|------|------|
| `get_raw_data()` | 取得原始請求 body（`webhook_raw`） |
| `get_detail_type()` | 取得會話類型 |
| `get_webhook_account()` | 取得產生該事件的帳戶名 |

## 特性矩陣

| 特性 | 支援情況 |
|------|----------|
| 多帳戶 | ✅ 每個帳戶獨立橋接 |
| 入站鑑權 | ✅ Header / Query 雙模式 |
| 健康檢查 | ✅ GET 回傳狀態 |
| 出站鑑權 | ✅ Header 攜帶 secret |
| OneBot12 標準事件 | ✅ 完整標準欄位 |
| Meta 事件 | ✅ connect / disconnect |
| 路由發現 | ✅ 註冊到 `webhook` 命名空間 |
| WebSocket | ❌ 僅 HTTP |
| 媒體上傳 | ❌ 透過 URL 透傳，不代傳二進位 |

## 注意事項

1. **單向出站**：若 `outgoing_url` 留空，該帳戶僅作入站接收，發送操作會回傳錯誤（`retcode: 10003`）
2. **金鑰安全**：`secret` 在配置中以密文儲存（metadata secret），傳輸建議使用 HTTPS
3. **路徑唯一**：多個帳戶的 `callback_path` 必須互不相同，避免路由衝突
4. **冪等性**：適配器不保證入站事件去重，外部系統應自行處理重試
5. **逾時**：出站請求使用 ErisPulse 內建 `client`，繼承全域逾時配置



### 微信公众号适配

# 微信公眾號（WechatMp）適配器 - 平台特性文件

## 基本資訊
- 模組名稱: `ErisPulse-WechatMpAdapter`
- 平台識別: `mp`（別名: `wechat_mp`）
- 模組版本: 4.3.2
- 維護者: ErisPulse
- 最後更新: 2026-11-10
- 依賴: `cryptography`

## v5 範式更新（4.2.0）

- **BaseConverter 繼承**：轉換器公共欄位由框架 build_base_event 建構
- **Api DSL 最小集**：get_self_info（appid）/get_status/get_version/get_supported_actions
- **框架軟依賴**：執行時偵測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌

## 標準化對齊（4.3.2）

回應結構與錯誤碼遵循 [API 回應規範](../standards/api-response.md)。

### 訊息事件補齊 message_id

訊息事件頂層補齊標準 `message_id` 欄位（取微信 MsgId，缺失時以空字串兜底），模組無需再從 `mp_msg_id` 讀取。

### 標準回應

所有 `call_api` / Send 呼叫回傳標準回應：`status` / `retcode` / `data` / `message_id` / `message` + 頂層 `mp_raw`。**被動回覆成功時 `message` 為空字串**（`data.passive_reply=true` 標識攔截為被動回覆）。

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 34100 | 平台失敗 | 微信 API 回傳 errcode != 0；**原始 errcode 保留在 `mp_raw`**。token 取得失敗同屬此碼 |
| 10003 | 參數錯誤 / 未認證 | 未認證帳戶（`verified=false`）在非被動回覆上下文呼叫客服訊息 |

### 帳戶與多帳戶

- `call_api` 支援雙相容帳戶欄位：`account_id`（標準名）/ `_account_id`（舊名），框架 ApiDSL（`Api.Using(...)`）自動適配
- `Send` 讀取 `send_context`（事件帳戶兜底）
- `get_self_info` 補齊標準欄位：`user_id`（公眾號 AppID）/ `user_name` / `user_displayname`（`wechatmp:{帳戶名}`）

---

### 已對接平台能力

- **接收**：公眾號回呼訊息與關注/取消關注等事件（明文/安全模式），簽章驗證
- **發送**：客服訊息（Text/Image 等，經 Send DSL）
- **API**：帳戶資訊（appid）與執行狀態（最小集）

---

## 支援的消息傳送類型

| 方法 | 說明 | 微信 API |
|------|------|---------|
| `Text(text)` | 發送文字 | 客服消息 `message/custom/send` |
| `Image(file)` | 發送圖片（自動上傳獲取 media_id） | 客服消息 + `media/upload` |
| `Voice(file)` | 發送語音（自動上傳獲取 media_id） | 客服消息 + `media/upload` |
| `Video(file, title, description)` | 發送影片（自動上傳獲取 media_id） | 客服消息 + `media/upload` |
| `Music(url, title, description, ...)` | 發送音樂 | 客服消息 |
| `News(articles)` | 發送圖文消息 | 客服消息 |
| `Template(template_id, data, url)` | 發送模板消息 | `message/template/send` |
| `Menu(head_content, list, tail_content)` | 發送選單消息 | 客服消息 `msgmenu` |
| `Raw_ob12(message)` | 發送 OneBot12 標準消息段 | - |

### 媒體文件說明
- 支援三種參數類型：
  - `str` URL（以 `http://` 或 `https://` 開頭）：自動下載後上傳
  - `str` 本地檔案路徑：自動讀取後上傳
  - `bytes` 二進位資料：直接上傳
  - `str` media_id：以 `media:` 前綴可直接重複使用已上傳的 media_id
- 上傳後獲得臨時素材 `media_id`，有效期 3 天

### 重要限制
- 客服消息只能在使用者與公眾號互動後 **48 小時內** 主動發送
- 超過 48 小時需使用模板消息（需使用者授權場景）
- 未認證服務號（`verified=false`）無法主動發送，只能被動回覆（見上方「認證服務號與被動回覆」）

## 事件類型

### 消息事件 (message)
所有使用者訊息均為 `detail_type: private`（公眾號 1v1 場景）。

| 微信 MsgType | 消息段類型 | 說明 |
|-------------|-----------|------|
| `text` | `text` | 文字訊息 |
| `image` | `image` | 圖片訊息 |
| `voice` | `voice` | 語音訊息（含語音辨識結果） |
| `video` | `video` | 影片訊息 |
| `shortvideo` | `video` | 小影片（標記 `mp_shortvideo`） |
| `location` | `location` | 地理位置訊息 |
| `link` | `text` | 鏈結訊息（轉為文字） |

### 通知事件 (notice)
事件透過 `mp_event` 字段區分具體類型。

| 微信 Event | `mp_event` | 說明 |
|-----------|-----------|------|
| `subscribe` | `subscribe` | 關注公眾號 |
| `unsubscribe` | `unsubscribe` | 取消關注 |
| `SCAN` | `scan` | 掃描附帶參數二維碼 |
| `LOCATION` | `location_report` | 上報地理位置 |
| `CLICK` | `menu_click` | 自訂選單點擊 |
| `VIEW` | `menu_view` | 選單跳轉連結 |
| `TEMPLATESENDJOBFINISH` | `template_send_finish` | 模板訊息發送結果 |
| `MASSSENDJOBFINISH` | `mass_send_finish` | 群發訊息發送結果 |

## 平台擴展字段

事件物件中的微信特有字段（`mp_` 前綴）：

| 字段 | 類型 | 說明 |
|------|------|------|
| `mp_raw` | str | 原始 XML 數據 |
| `mp_raw_type` | str | 原始消息/事件類型 |
| `mp_msg_id` | str | 微信消息 ID |
| `mp_event` | str | 事件類型（僅事件通知） |
| `mp_event_key` | str | 事件 Key（菜單點擊/掃碼等） |
| `mp_to_user` | str | 接收方微信號（公眾號原始 ID） |
| `mp_from_user` | str | 發送方 OpenID |
| `mp_data` | dict | 解析後的 XML 字典數據 |

## 事件擴展方法

透過 `register_event_mixin("mp", ...)` 註冊，在事件物件上可直接呼叫：

| 方法 | 回傳值 | 說明 |
|------|--------|------|
| `get_openid()` | str | 發送者 OpenID |
| `get_msg_type()` | str | 微信原始訊息類型 |
| `get_event()` | str | 事件類型（僅事件通知） |
| `get_content()` | str | 訊息純文字內容 |
| `get_raw_xml()` | str | 原始 XML 數據 |

## 設定選項

### 多帳戶設定

每個帳戶對應一個公眾號：

```toml
[WechatMpAdapter.accounts.main]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"
encoding_aes_key = ""                    # 安全模式/相容模式才需要（43位）
callback_path = "/mp/main"               # 回呼路徑
verified = true                          # 是否為認證服務號（影響主動傳送能力）
enable = true

[WechatMpAdapter.accounts.secondary]
appid = "wx0987654321fedcba"
appsecret = "another_app_secret"
token = "another_callback_token"
callback_path = "/mp/secondary"
enable = true
```

### 設定欄位說明

| 欄位 | 必填 | 說明 |
|------|------|------|
| `appid` | 是 | 公眾號 AppID |
| `appsecret` | 是 | 公眾號 AppSecret（secret） |
| `token` | 否 | 回呼驗證 Token（建議填寫以啟用簽章驗證） |
| `encoding_aes_key` | 否 | 訊息加解密金鑰（43位，安全模式必需） |
| `callback_path` | 否 | 回呼路徑範本，預設 `/mp/{account}`，`{account}` 會被帳戶名取代 |
| `verified` | 否 | 是否為**認證服務號**，預設 `true`（見下方說明） |
| `enable` | 否 | 是否啟用，預設 true |

### 認證服務號與被動回覆（verified）

- `verified = true`（預設，認證服務號）：可隨時使用**客服訊息**主動推送（48 小時窗口內）與範本訊息
- `verified = false`（未認證訂閱號）：
  - 客服訊息 / 範本訊息**只能在 webhook 被動回覆上下文中傳送**（收到使用者訊息後 15 秒內、一次回覆）——轉接器會自動將傳送攔截為被動回覆
  - 主動推送（如排程任務）回傳 `retcode=10003` 錯誤（未認證）

## 加密模式說明

微信公眾號提供三種訊息加解密模式：

| 模式 | 說明 | encoding_aes_key | 驗證欄位 |
|------|------|-----------------|---------|
| 明文模式 | XML 明文傳輸 | 不需要 | `signature` |
| 兼容模式 | 明文+密文同時存在 | 可選 | `signature` / `msg_signature` |
| 安全模式 | 全部加密 | 必需 | `msg_signature` |

本適配器自動處理：
- 明文模式：驗證 `signature`，直接解析 XML
- 安全/兼容模式：檢測 `Encrypt` 欄位，驗證 `msg_signature`，使用 AES-256-CBC 解密
- 解密依賴 `cryptography` 庫（已宣告在 dependencies 中）

## 回調路由

適配器為每個已啟用的帳戶註冊兩個路由（GET + POST）：

- **GET**：微信伺服器接入驗證，驗證簽名後返回 `echostr`
- **POST**：接收使用者訊息和事件，驗證簽名→解密（如需）→轉換→emit

實際的存取路徑會自動加上模組前綴，例如註冊路徑 `/mp/main`，
實際的存取路徑為 `/mp_{account}_verify/mp/main` 和 `/mp_{account}_message/mp/main`。

## API 回應

所有 `call_api` 呼叫回傳標準化回應：

- 成功：`status: "ok"`, `retcode: 0`
- 失敗：`status: "failed"`, `retcode: 34100`（平台失敗；**原始 errcode 保留在 `mp_raw`**）或 `10003`（參數錯誤 / 未認證）
- 始終包含 `mp_raw`（原始回應）與頂層 `message_id`（缺失時為空字串）



### 企业微信适配

# 企業微信（WeCom）平台特性文件

WeComAdapter 是基於企業微信自建應用 API 建構的適配器，透過回呼接收訊息、應用訊息介面主動發送，並提供通訊錄與訊息卡片能力。

---

## 文件資訊

- 對應模組版本： 0.1.2
- 維護者： ErisPulse
- 最後更新： 2026-11-10

## 基本資訊

- 平台簡介：企業微信自建應用機器人，適用於企業內部通知、智能問答、辦公自動化等場景
- 適配器名稱：WeComAdapter
- 平台註冊名：`wecom`（別名 `wxwork`）
- 多帳戶支援：支援同時配置多個企業（每個帳戶對應一個 corpid + 應用）
- 連接方式：HTTP 回呼接收（企業微信後台配置接收訊息 URL）+ 主動 API 傳送
- 認證方式：corpid + secret 換取 access_token（自動更新）
- 回呼加解密：Token + EncodingAESKey（企業微信官方加解密協定）
- 會話類型映射：應用訊息 → `private`（成員私訊），應用群聊 → `group`
- 鏈式修飾支援：支援 `.Reply()` 等鏈式修飾方法
- OneBot12 相容：傳送支援 OneBot12 標準訊息段

## 標準化對齊（0.1.2）

本版本完成轉接器標準化對齊，回應結構與錯誤碼遵循 [API 回應規範](../standards/api-response.md)。

### 帳戶與多帳戶

- `call_api` 支援雙相容帳戶欄位：`account_id`（標準名稱）/ `_account_id`（舊名稱），框架 ApiDSL（`Api.Using(...)`）自動適配
- **`get_user_info` 等 6 個通訊錄 Api 方法（`get_user_info` / `get_department_list` / `get_department_users` / `get_user_by_mobile` / `userid_to_openid` / `openid_to_userid`）已修復 `Using()` 兜底**：帳戶未指定時回落至 `Api.Using(...)` 指定的帳戶，不再被忽略
- `Send` 讀取 `send_context`（事件帳戶兜底）：從事件上下文呼叫 `Send` 時預設回落至來源帳戶

### 標準欄位

- **訊息事件補齊頂層 `message_id`**（取企業微信 MsgId，缺失時以 uuid 兜底）
- **`get_user_info` 等查詢回傳標準化欄位**：`user_id` / `user_name` / `user_displayname`，原始資料保留於 `wecom_raw`
- **`get_self_info` 補齊 `user_displayname`**（`user_id` 為 corpid，`user_name` / `user_displayname` 為 `wecom:{帳戶名稱}`）
- Converter 重用框架 `BaseConverter`（共用欄位 id/time/platform/self/wecom_raw 由 `build_base_event` 統一建構）

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 34100 | 平台失敗 | 企業微信回傳失敗（errcode != 0）；原始回應保留於 `wecom_raw` |
| 10003 | 參數錯誤 | 缺少或無效參數 |

## 設定說明

```toml
# config.toml
[WeComAdapter.accounts.default]
corpid = "YOUR_CORP_ID"        # 企業 ID（必填，企業微信後台-我的企業）
secret = "YOUR_APP_SECRET"     # 應用 Secret（必填，自建應用詳情頁）
agentid = 1000002              # 應用 AgentId（必填，自建應用詳情頁）
callback_enabled = true        # 啟用回調接收（預設 true；關閉後僅能主動發送）
token = "YOUR_CALLBACK_TOKEN"  # 回調驗證 Token（企業微信後台接收訊息設定）
encoding_aes_key = "YOUR_AES_KEY_43CHARS"  # 回調加解密金鑰（43 位）
callback_path = "/wecom/{account}"         # 回調路徑，支援 {account} 佔位符
enabled = true
```

**設定項說明（每個帳戶）：**

| 欄位 | 類型 | 必填 | 說明 |
|------|------|------|------|
| `corpid` | string | 是 | 企業 ID |
| `secret` | string | 是 | 應用 Secret |
| `agentid` | int | 建議 | 應用 AgentID |
| `callback_enabled` | bool | 否 | 回調接收開關（預設開啟） |
| `token` | string | 否 | 回調驗證 Token |
| `encoding_aes_key` | string | 否 | 回調加解密金鑰（43 位） |
| `callback_path` | string | 否 | 回調路徑，支援 `{account}` 佔位符 |
| `enabled` | bool | 否 | 是否啟用（預設 true） |

- `corpid` / `secret` / `agentid`：從[企業微信管理後台](https://work.weixin.qq.com)的自建應用頁取得（前兩項必填）
- `callback_enabled`：回調接收開關（預設開啟）。**關閉後轉接器跳過回調路由註冊，僅保留主動發送能力**；面板中回調相關欄位隨之隱藏
- `token` / `encoding_aes_key`：回調訊息驗證與加解密，與企業微信後台「接收訊息」設定一致
- `callback_path`：回調接收路徑（預設 `/wecom/{帳戶名}`），企業微信後台需設定完整 URL：`http(s)://你的位址:連接埠/wecom/<帳戶名>`

**接收訊息前置條件**：企業微信後台 → 自建應用 → 「接收訊息」設定 API 接收，URL 填上述完整回調位址，Token 與 EncodingAESKey 與設定一致。**注意**：企業微信要求回調 URL 可公網存取（建議搭配反向代理）。

**API 環境**：
- API 基礎位址：`https://qyapi.weixin.qq.com/cgi-bin`
- access_token 自動取得與快取重新整理，無需手動管理

## 支援的訊息傳送類型

所有傳送方法均透過鏈式語法實現，例如：

```python
from ErisPulse import sdk
wecom = sdk.adapter.get("wecom")

# 基礎訊息（target_type: "user"=成員 "group"=應用群聊）
await wecom.Send.To("user", "zhangsan").Text("你好")
await wecom.Send.To("group", "group_chat_id").Markdown("**粗體**通知")

# 媒體（本地路徑 / bytes / URL；自動上傳臨時素材後傳送）
await wecom.Send.To("user", "zhangsan").Image("banner.png")
await wecom.Send.To("user", "zhangsan").Voice("voice.amr")
await wecom.Send.To("user", "zhangsan").Video("demo.mp4")
await wecom.Send.To("user", "zhangsan").File("report.pdf")

# 圖文與卡片
await wecom.Send.To("user", "zhangsan").News([
    {"title": "標題", "description": "摘要", "url": "https://...", "picurl": "https://.../img.png"},
])  # 最多 8 則

await wecom.Send.To("user", "zhangsan").TextCard(
    title="審批提醒",
    description="您有一筆待審批單據",
    url="https://oa.example.com/approval/1",
    btntxt="去處理",
)

await wecom.Send.To("user", "zhangsan").TemplateCard(
    card_type="text_notice",  # 企業微信卡片類型，其餘參數按官方卡片 JSON 透傳
    source={"icon_url": "...", "desc": "OA"},
    main_title={"title": "會議提醒"},
)

# 被動回覆：收到訊息的 event.reply() 直接回覆來源使用者

# 多帳戶指定帳戶傳送
await wecom.Send.To("user", "UserID", account_id="app2").Text("透過 app2 傳送")
```

### 基本傳送方法

| 方法 | 說明 | 參數 |
|------|------|------|
| `.Text(text)` | 傳送純文字訊息 | `text: str` |
| `.Markdown(content)` | 傳送 Markdown 訊息（應用訊息支援） | `content: str` |

### 媒體傳送方法

媒體方法支援 `bytes`（自動上傳取得 media_id）和 `str`（已上傳的 media_id 或路徑/URL）兩種輸入：

| 方法 | 說明 |
|------|------|
| `.Image(file, filename)` | 傳送圖片 |
| `.Voice(file, filename)` | 傳送語音（需 AMR 格式，企業微信限制） |
| `.Audio(file, filename)` | Voice 的別名 |
| `.Video(file, filename)` | 傳送影片 |
| `.File(file, filename)` | 傳送檔案 |

### 富文本卡片方法

| 方法 | 說明 |
|------|------|
| `.News(articles)` | 傳送圖文訊息（最多 8 則） |
| `.TextCard(title, description, url, btntxt)` | 傳送文字卡片 |
| `.TextCardMiniProgram(**kwargs)` | 傳送小程式通知卡片 |
| `.TemplateCard(card_type, **kwargs)` | 傳送範本卡片 |

### 原始訊息傳送

- `.Raw_ob12(message: List[Dict])`：傳送 OneBot12 標準格式訊息

### 鏈式修飾方法

| 方法 | 說明 |
|------|------|
| `.At(user_id)` | @指定使用者（由框架 SendDSL 基底類別實現） |
| `.AtAll()` | @全體成員（由框架 SendDSL 基底類別實現） |
| `.Reply(message_id)` | 回覆指定訊息（由框架 SendDSL 基底類別實現） |

### 傳送目標映射

| OB12 target_type | 企業微信目標欄位 | API 介面 |
|---|---|---|
| `user` / `private` | `touser` | `message/send` |
| `group` | `chatid` | `appchat/send` |

## 標準 API 動作

```python
info = await wecom.Api.get_self_info()          # 應用資訊（corpid/agentid）
status = await wecom.Api.get_status()           # 執行狀態
ver = await wecom.Api.get_version()             # 適配器版本

# 通訊錄（自動注入 access_token；0.1.2 起 Using() 兜底生效）
user = await wecom.Api.get_user_info("zhangsan")            # 成員詳情（姓名/部門/職務/頭像）
depts = await wecom.Api.get_department_list(0)              # 部門列表（0=根部門）
members = await wecom.Api.get_department_users(2)           # 部門成員列表
uid = await wecom.Api.get_user_by_mobile("13800000000")     # 手機號碼查詢 userid
openid = await wecom.Api.userid_to_openid("zhangsan")       # userid → openid（紅包/對外支付）
userid = await wecom.Api.openid_to_userid("oXXXX")          # openid → userid

# 多帳戶：指定企業帳戶
result = await wecom.Api.Using("corp2").get_user_info("lisi")

# 任意企業微信 API 直調（endpoint 相對 cgi-bin，自動帶 access_token）
result = await wecom.Api.call("message/send", touser="zhangsan", msgtype="text", agentid=1000002, text={"content": "hi"})
```

## 特有事件類型

需要 `platform == "wecom"` 偵測後再使用本平台特性。企業微信事件轉換遵循 OneBot12 標準，同時透過 `wecom_` 前綴提供平台擴充。

### 訊息事件 detail_type 映射

企業微信應用接收的訊息統一映射為 `private`（私訊）：

| 企業微信訊息 | OneBot12 type / detail_type |
|---|---|
| `text` | `message` / `private` |
| `image` | `message` / `private` |
| `voice` | `message` / `private` |
| `video` / `shortvideo` | `message` / `private` |
| `location` | `message` / `private` |
| `link` | `message` / `private` |

### 特有事件類型（notice）

| detail_type | 說明 |
|---|---|
| `wecom_subscribe` | 使用者關注 / 進入應用（subscribe / enter_agent） |
| `wecom_unsubscribe` | 使用者取消關注 |
| `wecom_location_report` | 上報地理位置 |
| `wecom_menu_click` | 點擊選單跳轉事件（click） |
| `wecom_menu_view` | 點擊選單連結跳轉（view） |
| `wecom_scancode` | 掃碼推事件 |
| `wecom_menu_photo` | 拍照/相簿事件 |

> 上報事件（訂閱/選單點擊等）轉換為 `request` / `notice` 類事件。

### 標準訊息段類型

轉換後的訊息段使用 OneBot12 標準格式：

| 訊息段類型 | 說明 | data 欄位 |
|---|---|---|
| `text` | 純文字 | `text` |
| `image` | 圖片 | `file`（PicUrl 或 MediaId），`url` |
| `audio` | 語音 | `file`（MediaId） |
| `video` | 影片 | `file`（MediaId），`thumbnail` |
| `location` | 位置 | `latitude`, `longitude`, `title` |
| `file` | 檔案/連結 | `file`, `filename`, `url` |

### 平台擴充訊息段

以 `wecom_` 前綴標識的擴充訊息段（傳送方向）：

| 訊息段類型 | 說明 | data 欄位 |
|---|---|---|
| `wecom_markdown` | Markdown 訊息 | `content` |
| `wecom_news` | 圖文訊息 | `articles`（list） |
| `wecom_textcard` | 文字卡片 | `title`, `description`, `url`, `btntxt` |
| `wecom_miniprogram_notice` | 小程式通知 | 原生欄位透傳 |
| `wecom_template_card` | 範本卡片 | `card_type` + 原生欄位 |

### 事件範例

#### 文字訊息

```python
{
  "id": "1234567890123456",
  "time": 1348831860,
  "type": "message",
  "detail_type": "private",
  "platform": "wecom",
  "self": {"platform": "wecom", "user_id": "Corpid"},
  "message_id": "1234567890123456",
  "user_id": "UserID",
  "user_nickname": "UserID",
  "message": [{"type": "text", "data": {"text": "訊息內容"}}],
  "alt_message": "訊息內容",
  "wecom_raw": {"MsgType": "text", "Content": "訊息內容", "...": "..."},
  "wecom_raw_type": "text",
  "wecom_agentid": "1000002",
  "wecom_corpid": "Corpid",
  "wecom_msg_id": "1234567890123456"
}
```

> **0.1.2 變化**：訊息事件補齊頂層 `message_id`（取企業微信 MsgId，缺失時以 uuid 兜底）。

#### 選單點擊事件

```python
{
  "type": "notice",
  "detail_type": "wecom_menu_click",
  "platform": "wecom",
  "user_id": "UserID",
  "wecom_event_key": "menu_key_1",
  "wecom_raw_type": "event"
}
```

## Event Mixin 擴充方法

適配器註冊了以下平台專有方法，僅在 `platform == "wecom"` 時可用：

| 方法 | 回傳類型 | 說明 |
|------|----------|------|
| `get_user_id()` | `str` | 獲取傳送者 UserID |
| `get_msg_type()` | `str` | 獲取企業微信訊息類型（text/image/...） |
| `get_content()` | `str` | 獲取訊息純文字內容 |
| `get_agentid()` | `str` | 獲取應用 AgentID |
| `get_corpid()` | `str` | 獲取企業 Corpid |
| `get_msg_id()` | `str` | 獲取訊息 MsgId |
| `get_raw_xml()` | `str` | 獲取解密後的原始 XML |
| `get_raw()` | `dict` | 獲取解析後的原始資料字典 |
| `get_event_key()` | `str` | 獲取選單事件的 EventKey |
| `get_media_id()` | `str` | 獲取媒體訊息的 MediaId |

### 使用範例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_message(event):
    if event.get("platform") != "wecom":
        return

    msg_type = event.get_msg_type()
    user_id = event.get_user_id()
    content = event.get_content()

    if msg_type == "text":
        await event.reply(f"收到: {content}")

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "wecom":
        return

    if event.get("detail_type") == "wecom_menu_click":
        key = event.get_event_key()
        await event.reply(f"你點擊了選單: {key}")
```

## 擴充欄位說明

- 所有特有欄位均以 `wecom_` 前綴標識
- 保留原始資料在 `wecom_raw` 欄位（解析後的字典）
- 保留解密後原始 XML 在 `wecom_raw_xml` 欄位
- 保留原始事件類型在 `wecom_raw_type` 欄位
- `wecom_corpid`：企業ID
- `wecom_agentid`：應用 AgentID
- `wecom_msg_id`：企業微信訊息 ID

## 認證與加解密

### access_token 管理

- 每個帳戶獨立快取 access_token
- 有效期 7200 秒，提前 5 分鐘自動重新整理
- token 失效（errcode 40014/42001）時自動清除快取並重試

### 訊息加解密

- 演算法：AES-256-CBC（PKCS7 填充）
- 金鑰：`base64decode(EncodingAESKey + "=")`（32位元組）
- IV：金鑰前 16 位元組
- 簽章：`sha1("".join(sorted([token, timestamp, nonce, encrypt])))`
- 相依套件：`cryptography`

## 注意事項

1. **回呼 URL 必須公網可達**：本機開發可用內網穿透；正式環境建議以 Nginx 反向代理到 ErisPulse router 埠
2. **主動傳送頻率**：受企業微信應用程式訊息介面限制（每應用程式每日量與企業規模相關），群發場景請用 `TaskCard`/`TemplateCard` 結合標籤
3. **access_token 有效性**：配接器自動重新整理；多實例部署同一 corpid+secret 時注意官方 token 互踢限制（建議由單一實例收發為宜）
4. **媒體檔案**：Voice 需 AMR 格式（企業微信限制）；大檔案走臨時素材介面（配接器自動處理）



### 微信 ClawBot 适配

# 微信 ClawBot（WechatClaw）適配器 - 平台特性文件

## 基本資訊
- 模組名稱: `ErisPulse-WechatClaw`
- 平台標識: `wechatclaw`
- 模組版本: 0.1.0
- 維護者: wsu2059q
- 最後更新: 2026-11-17
- 依賴: `qrcode`、`pycryptodome`

## 平台定位

基於**騰訊官方 iLink Bot API**（微信 ClawBot 机器人通道）的微信個人號接入適配器：掃碼綁定、令牌自動寫回、長輪詢接收。官方合規渠道，非逆向協議；能力範圍以微信官方開放為準。

## 接入與綁定

- `token` 配置留空時，適配器啟動即列印登入二維碼（終端 ASCII 圖案 + 鏈接兜底），手機微信掃碼確認後完成綁定
- **Dashboard 面板掃碼**（推薦）：適配器向「新增帳戶嚮導」註冊「掃碼登入微信」擴展區，面板內直接掃碼綁定（對齊 bilibili 適配器的面板掃碼約定）
- 綁定成功後 `token` / `bot_user_id` / `base_url` 經框架無損 TOML 引擎自動寫回 `config.toml`（保留使用者註釋），重啟免重掃
- 令牌失效（長輪詢返回 401/403）時日誌明示「清除 token 重新掃碼」

### 掃碼登入端點（第三方前端可對接）

適配器隨啟動註冊 `POST /wechatclaw/qr/start` 與 `POST /wechatclaw/qr/poll`：

- `qr/start`：獲取二維碼，回傳 `{success, task_id, poll_token, qr_img}`（`qr_img` 為 SVG data URI）
- `qr/poll`：請求攜帶 `task_id` + `poll_token`（防未授權輪詢，缺失回傳 403），回傳 `{success, status}`，status ∈ `pending` / `scan` / `done` / `timeout`
- `done` 時憑證已自動寫入配置，回應附帶 `account`

## 標準化對齊

事件與響應遵循 [事件轉換標準](../standards/event-conversion.md) 與 [API 響應規範](../standards/api-response.md)。

- 消息事件頂層攜帶標準 `message_id`（取官方 message_id，缺失回退 client_id/seq）
- 事件 `id` 帶帳戶維度（`{bot_id}:{message_id}`），冪等去重與跨帳戶隔離由框架處理
- 發送返回標準響應：`status` / `retcode` / `data` / `message_id` / `message` + 頂層 `wechatclaw_raw`

### 消息事件

- 事件類型：`message` / `private`（官方通道為個人號私信，無群聊能力）
- 入站消息段：`text`、`image`、`voice`、`file`、`video`
- 媒體段不落地文件：攜帶 `wechatclaw_cdn`（CDN 描述 + 密鑰），經 `call_api("download_media")` 按需下載解密

### 上下文令牌與回覆

協議要求回覆攜帶 `context_token`（隨收到的消息下發）。適配器按用戶緩存最近上下文：

- 事件鏈內回覆（`event.reply()` / `Send.To("user", ...)`）自動攜帶該用戶上下文
- **主動私信**受協議限制：無會話上下文的用戶可能被平台拒絕（響應 errcode 反饋）

## 支援的消息發送類型

| 方法 | 說明 | 官方 API |
|------|------|---------|
| `Text(text)` | 發送文字（Markdown 自動降級為純文字） | `sendmessage` |
| `Image(file)` | 發送圖片（URL/路徑/base64:///bytes，自動加密上傳） | `getuploadurl` + CDN |
| `Video(file)` | 發送影片 | 同上 |
| `File(file)` | 發送檔案 | 同上 |
| `Voice(file)` | 發送語音（僅支援 SILK 編碼；其餘音訊會降級為檔案訊息） | 同上 |
| `Reply(message_id)` | 引用回覆（引用目標為該對話最近收到的一條訊息） | `sendmessage` + ref_msg |

> `mention` / `at` 段在個人號私信中無語義，發送時會靜默忽略。

## 扩展 API（call_api）

| 端點 | 參數 | 說明 |
|------|------|------|
| `download_media` | `media`（入站媒體段的 `wechatclaw_cdn`） | 下載並解密，`data.path` 返回本地路徑 |
| `send_typing` | `user_id`，可選 `status`（1=輸入中 2=取消） | 「正在輸入」狀態（需有效對話上下文） |

## 平台限制

- 僅私信（官方通道不開放群聊）
- 部分視頻訊息可能缺少解密密鑰（官方通道已知問題），此類媒體無法下載
- 語音要求 SILK 編碼（encode_type=6，24kHz）

## 配置參考

| 配置項 | 預設值 | 說明 |
|---|---|---|
| `token` | "" | 留空即掃碼登錄，綁定後自動寫回 |
| `bot_user_id` | "" | 官方賬號 ID，綁定後自動寫回 |
| `base_url` | 官方預設 | API 基址，綁定後可能自動更新 |
| `login_timeout` | 300 | 掃碼等待時長（秒） |
| `poll_interval` | 1.0 | 長輪詢批次間隔（秒，服務端單次掛起約 35 秒） |



### 花枫咖啡馆适配

# 花楓咖啡館（RockyChat）平台特性文件

IdeauraAdapter 是基於花楓咖啡館（RockyChat）平台 API 建構的適配器，整合了所有平台功能模組，提供統一的事件處理和訊息操作介面。

---

## 文件資訊

- 對應模組： ErisPulse-Ideaura
- 對應模組版本： 4.3.2
- 維護者： ErisPulse
- 最後更新： 2026-11-10

## 基本資訊

- 平台簡介：花楓咖啡館（RockyChat）是一個即時通訊平台
- 適配器名稱：IdeauraAdapter
- 多帳戶支援：支援透過 Bot Token 配置多個帳戶
- 鏈式修飾支援：支援 `.At()`、`.AtAll()`、`.Reply()`、`.Command()` 等鏈式修飾方法
- OneBot12 兼容：支援發送 OneBot12 格式訊息

## 標準化對齊（4.3.2）

### 事件與帳戶

1. **事件 `self.account_id` 注入**：所有事件攜帶產生它的帳戶名，多帳戶下 `event.reply()` 自動按該帳戶受理發送
2. **帳戶配置新增 `bot_id` 可選欄位**：`IdeauraAccountConfig` 支援 `bot_id`，用於顯式指定帳戶對應的 Bot 使用者 ID
3. **好友申請事件補標準 `request_id`**：`friend_request` / `friend_event` 事件頂層新增 `request_id`（與 `ideaura_request_id` 同值），事件可用 `event.approve()` / `event.reject()` 審批

好友申請處理範例：

```python
from ErisPulse.Core.Event import request

@request.on_request()
async def handle_friend_request(event):
    if event.get("platform") != "ideaura":
        return
    # event["request_id"] 與 ideaura_request_id 同值
    if event.get("detail_type") == "friend":
        await event.approve()    # 同意好友申請
    # await event.reject()       # 拒絕好友申請
```

介面約定遵循 SDK 標準：[請求與審批動作規範](../standards/request-action-spec.md)。

### 動作與錯誤碼規範

1. **標準動作名不再當 HTTP 路徑轉發**：`call_api` 傳入未實作的標準動作名（如 `get_self_info`）時顯式回傳 10002，不再當作 HTTP 路徑轉發給平台；平台 HTTP 路徑呼叫需使用 `/api/` 前綴
2. 錯誤碼已標準化（原 HTTP 狀態碼、`-1`、`34000` 等舊值全部清理）：

| retcode | 說明 |
|---------|------|
| 0 | 成功 |
| 33001 | 網路錯誤（請求異常、逾時等） |
| 34100 | 平台錯誤（原始回應保留在 `ideaura_raw` 欄位） |
| 10002 | 不支援的動作 / 訊息段（未實作的標準動作、Face 表情段等） |

### Send 規範

- HTML 方法名為 `HTML`（`Html` 為保留別名）
- `Face` 段回傳 10002 錯誤結果（不再降級為純文字發送），並輸出 warning 日誌
- Raw_ob12 中未知訊息段跳過並輸出 warning；全部訊息段均無法處理時回傳 10002

## v5 範式更新（4.1.0）

- **BaseConverter 繼承**：轉換器公共欄位由框架 build_base_event 建構
- **spawn_background 任務歸屬**：帳戶連線任務改用 runtime.spawn_background
- **框架軟依賴**：執行時偵測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌
- Request DSL 查詢式介面（`Request(request_id)`）暫緩；好友申請審核已可透過事件 `event.approve()` / `event.reject()` 處理（見「標準化對齊（4.3.2）」）


### 已對接平台能力

- **事件**：訊息編輯/撤回/轉發/已讀（ideaura_message_*）、好友申請（friend_request）、好友增刪（friend_increase/decrease）、線上狀態（friend_online/offline）
- **傳送**：Text / Image / Markdown / Raw_ob12（鏈式 Reply/At/AtAll 修飾）
- **好友申請審核**：4.3.2 起透過事件 `event.approve()` / `event.reject()` 支援
- **未對接**：Api DSL（平台 REST 面待開放後補充）、Request DSL 查詢式介面

---

## 支援的訊息傳送類型

所有傳送方法均透過鏈式語法實現，例如：
```python
from ErisPulse.Core import adapter
ideaura = adapter.get("ideaura")

await ideaura.Send.To("group", "chatroom").Text("Hello World!")
```

支援的傳送類型包括：
- `.Text(text: str)`：傳送純文字訊息。
- `.Image(file, filename: str = None)`：傳送圖片訊息，支援 bytes/URL/本地路徑。
- `.Video(file, filename: str = None)`：傳送影片訊息，支援 bytes/URL/本地路徑。
- `.File(file, filename: str = None)`：傳送檔案訊息，支援 bytes/URL/本地路徑。
- `.Voice(file, filename: str = None)`：傳送語音訊息（作為檔案傳送）。
- `.Face(face_id: str)`：傳送表情（4.3.2 起**不受平台支援**，回傳 retcode=10002 並跳過，不再降級為文字）。
- `.Markdown(text: str)`：傳送 Markdown 格式訊息。
- `.HTML(html: str)`：傳送 HTML 格式訊息（`Html` 為保留別名）。
- `.MergeForward(nodes, title="合併聊天記錄")`：傳送合併轉發訊息（渲染為 `<details>` 摺疊 HTML 卡片）。
- `.Edit(message_id: str, text: str, content_type: str = "text")`：編輯已有訊息。
- `.Recall(message_id: str)`：撤回訊息。

### 鏈式修飾方法（可組合使用）

鏈式修飾方法回傳 `self`，支援鏈式呼叫，必須在最終傳送方法前呼叫：

- `.At(user_id: str, name: str = None)`：@指定使用者。
- `.AtAll()`：@所有人。
- `.Reply(message_id: str)`：回覆指定訊息。
- `.Command(command_id: str)`：觸發 Bot 指令，配合傳送方法使用（將訊息作為指定指令傳送）。

### 鏈式呼叫範例

```python
# 基礎傳送
await ideaura.Send.To("user", user_id).Text("Hello")

# 觸發 Bot 指令
await ideaura.Send.To("group", "chatroom").Command("550e8400-e29b-41d4-a716-446655440000").Text("/weather 北京")

# @使用者
await ideaura.Send.To("group", "chatroom").At("456").Text("@李四 你好")

# @多人
await ideaura.Send.To("group", "chatroom").At("456").At("789").Text("@多人")

# 回覆訊息
await ideaura.Send.To("group", "chatroom").Reply(msg_id).Text("回覆訊息")

# 回覆 + @
await ideaura.Send.To("group", "chatroom").Reply(msg_id).At("456").Text("回覆並@")

# HTML 格式訊息
await ideaura.Send.To("group", "chatroom").HTML("<p>HTML 訊息</p>")
```

### 傳送到不同目標

```python
# 傳送到聊天室
await ideaura.Send.To("group", "chatroom").Text("聊天室訊息")

# 傳送到話題
await ideaura.Send.To("group", "topic_id").Text("話題訊息")

# 傳送私聊訊息
await ideaura.Send.To("user", "user_id").Text("私聊訊息")
```

### OneBot12訊息支援

配接器支援傳送 OneBot12 格式的訊息，便於跨平台訊息相容：

- `.Raw_ob12(message: List[Dict], **kwargs)`：傳送 OneBot12 格式訊息。

```python
# 傳送 OneBot12 格式訊息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await ideaura.Send.To("user", user_id).Raw_ob12(ob12_msg)

# 配合鏈式修飾
ob12_msg = [{"type": "text", "data": {"text": "回覆訊息"}}]
await ideaura.Send.To("group", "chatroom").Reply(msg_id).Raw_ob12(ob12_msg)
```

> 未知訊息段會被跳過並輸出 warning 日誌；若全部訊息段均無法處理，回傳 retcode=10002。

## 發送方法返回值

所有發送方法均返回一個 Task 物件，可以直接 await 獲取發送結果。返回結果遵循 ErisPulse 適配器標準化返回規範：

```python
{
    "status": "ok",           // 執行狀態
    "retcode": 0,             // 返回碼（0 為成功，錯誤碼見「標準化對齊（4.3.2）」）
    "data": {...},            // 回應資料
    "self": {...},            // 自身資訊（包含 user_id）
    "message_id": "123456",   // 訊息ID
    "message": "",            // 錯誤訊息
    "ideaura_raw": {...}      // 原始回應資料
}
```

## 特有事件類型

需要 `platform=="ideaura"` 偵測再使用本平台特性

### 核心差異點

1. 特有事件類型：
    - 訊息編輯：ideaura_message_edit
    - 訊息撤回：ideaura_message_recall
    - 訊息轉發：ideaura_message_forward
    - 訊息已讀：ideaura_message_read
    - 好友被拒：ideaura_friend_rejected
    - 好友上線：ideaura_friend_online
    - 好友下線：ideaura_friend_offline
    - 使用者狀態變更：ideaura_user_status_change
    - 轉發訊息段：ideaura_forwarded
    - 編輯標記段：ideaura_edited
    - Markdown訊息段：ideaura_markdown
    - HTML訊息段：ideaura_html
    - Bot指令訊息段：ideaura_command
2. 擴充欄位：
    - 所有特有欄位均以 `ideaura_` 前綴標識
    - 保留原始資料在 `ideaura_raw` 欄位
    - 事件 `self.user_id` 表示目前帳戶的使用者ID，`self.account_id` 為帳戶名

### 訊息編輯事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_edit",
  "platform": "ideaura",
  "message_id": "訊息ID",
  "user_id": "編輯者ID",
  "ideaura_new_content": "編輯後的內容",
  "ideaura_updated_message": { ... },
  "ideaura_source_type": "chatroom/topic/private"
}
```

### 訊息撤回事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_recall",
  "platform": "ideaura",
  "message_id": "被撤回的訊息ID",
  "user_id": "撤回者ID",
  "group_id": "chatroom",
  "ideaura_source_type": "chatroom",
  "ideaura_recall_time": "撤回時間",
  "ideaura_is_self": false
}
```

### 訊息轉發事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_forward",
  "platform": "ideaura",
  "message_id": "原始訊息ID",
  "user_id": "轉發者ID",
  "ideaura_forward_to": "目標話題ID",
  "ideaura_original_message_id": "原始訊息ID",
  "ideaura_forwarded_message_id": "轉發後的新訊息ID"
}
```

### 訊息已讀事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_read",
  "platform": "ideaura",
  "message_id": "訊息ID",
  "ideaura_reader_id": "已讀者ID",
  "ideaura_reader_name": "已讀者暱稱"
}
```

### 好友上線事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_online",
  "platform": "ideaura",
  "user_id": "好友ID",
  "user_nickname": "好友暱稱",
  "ideaura_friend_avatar": "頭像URL",
  "ideaura_presence_status": "online"
}
```

### 好友下線事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_offline",
  "platform": "ideaura",
  "user_id": "好友ID",
  "ideaura_presence_status": "offline"
}
```

### 使用者狀態變更事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_user_status_change",
  "platform": "ideaura",
  "user_id": "使用者ID",
  "ideaura_status": "新狀態",
  "ideaura_previous_status": "舊狀態"
}
```

### 好友請求事件

4.3.2 起頂層新增標準 `request_id` 欄位（與 `ideaura_request_id` 同值），可用 `event.approve()` / `event.reject()` 審批：

```python
{
  "type": "request",
  "detail_type": "friend",
  "platform": "ideaura",
  "user_id": "請求者ID",
  "user_nickname": "請求者暱稱",
  "request_id": "請求ID",
  "ideaura_request_id": "請求ID",
  "ideaura_message": "驗證訊息"
}
```

### 好友被拒事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_rejected",
  "platform": "ideaura",
  "user_id": "拒絕者ID",
  "user_nickname": "拒絕者暱稱",
  "ideaura_request_id": "請求ID",
  "ideaura_requester_id": "請求發起者ID",
  "ideaura_requester_name": "請求發起者暱稱"
}
```

### 轉發訊息段 (ideaura_forwarded)

當收到轉發訊息時，訊息段類型為 `ideaura_forwarded`：

```json
{
  "type": "ideaura_forwarded",
  "data": {
    "forward_source_id": "1001",
    "original_message_id": "1001"
  }
}
```

| 欄位 | 類型 | 說明 |
|------|------|------|
| `forward_source_id` | string | 轉發源訊息ID |
| `original_message_id` | string | 原始訊息ID |

### Bot 指令訊息段 (ideaura_command)

當使用者觸發 Bot 指令時，訊息段類型為 `ideaura_command`：

```json
{
  "type": "ideaura_command",
  "data": {
    "command_id": "550e8400-e29b-41d4-a716-446655440000"
  }
}
```

| 欄位 | 類型 | 說明 |
|------|------|------|
| `command_id` | string | 指令 UUID |

### 事件處理範例

```python
from ErisPulse.Core.Event import notice, message

@message.on_message()
async def handle_message(event):
    if event.get_platform() == "ideaura":
        # 處理訊息事件
        for segment in event.get("message", []):
            if segment.get("type") == "ideaura_forwarded":
                data = segment["data"]
                print(f"轉發訊息，源ID: {data['forward_source_id']}")

@notice.on_notice()
async def handle_notice(event):
    if event.get_platform() != "ideaura":
        return

    detail_type = event.get("detail_type")

    if detail_type == "ideaura_message_edit":
        new_content = event.get("ideaura_new_content", "")
        print(f"訊息被編輯: {new_content}")

    elif detail_type == "ideaura_message_recall":
        message_id = event.get("message_id")
        print(f"訊息被撤回: {message_id}")

    elif detail_type == "ideaura_friend_online":
        friend_name = event.get_user_nickname()
        print(f"好友上線: {friend_name}")

    elif detail_type == "ideaura_user_status_change":
        status = event.get("ideaura_status")
        print(f"使用者狀態變更: {status}")
```

## Event Mixin 扩展方法

適配器註冊了以下平台專有方法，僅在 `platform == "ideaura"` 時可用：

| 方法 | 回傳類型 | 說明 |
|------|----------|------|
| `get_source_type()` | `str` | 消息來源類型（`chatroom`/`topic`/`private`） |
| `get_sender_name()` | `str` | 發送者暱稱 |
| `get_sender_avatar()` | `str` | 發送者頭像 URL |
| `is_sender_bot()` | `bool` | 發送者是否為機器人 |
| `is_receiver_bot()` | `bool` | 接收者是否為機器人 |
| `get_command_id()` | `str` | 觸發的 Bot 指令 ID（若有，`ideaura_command_id`） |
| `get_command()` | `str` | `get_command_id()` 的別名 |
| `get_topic_name()` | `str` | 主題名稱 |
| `get_message_type()` | `str` | 消息類型（normal/edited/forwarded/quoted） |
| `get_message_subtype()` | `str` | 消息子類型（text/image/video/file/markdown/html） |
| `is_self_message()` | `bool` | 是否為自己發送的消息 |

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event.get_platform() != "ideaura":
        return

    # 獲取觸發的 Bot 指令 ID（若有）
    cmd_id = event.get_command_id()
    if cmd_id:
        print(f"收到指令: {cmd_id}")
```

---

## 多帳戶配置

### 配置說明

IdeauraAdapter 支援同時配置和執行多個帳戶，使用 **Bot Token** 認證。

> [!WARNING]
> 4.0.1 起**移除電子郵件密碼登入**，僅支援 Bot Token。Bot Token 需前往 [MSCPO 開放平台](https://open.mscpo.com/rockychat/bots) 取得（以 `bot-token-` 開頭）。

```toml
# config.toml
# 帳戶1
[IdeauraAdapter.accounts.default]
token = "bot-token-xxxxxx1"      # 機器人 API Token（必填）
bot_id = ""                      # Bot 使用者ID（可選，明確指定帳戶對應 Bot）
enabled = true                   # 是否啟用（可選，預設為true）

# 帳戶2
[IdeauraAdapter.accounts.bot2]
token = "bot-token-xxxxxx2"
bot_id = ""
enabled = true

# 可選：自訂伺服器位址
[IdeauraAdapter]
base_url = "https://api.mscpo.com/api/rockychat"
ws_url = "wss://api-cofe.allons-y.uk:3009/mqtt"
heartbeat_interval = 30
```

**配置項說明：**
- `token`：機器人 API Token（必填，以 `bot-token-` 開頭）
- `bot_id`：Bot 使用者ID（可選，4.3.2 起支援，用於明確指定帳戶對應 Bot）
- `enabled`：是否啟用該帳戶（可選，預設為true）

**全域配置項：**
- `base_url`：API 伺服器位址（可選，預設為 `https://api.mscpo.com/api/rockychat`）
- `ws_url`：WebSocket 伺服器位址（可選，預設為花楓咖啡館官方位址）
- `heartbeat_interval`：心跳間隔秒數（可選，預設30秒）

### 使用 Send DSL 指定帳戶

可以透過 `Using()` 方法指定使用哪個帳戶傳送訊息：

```python
from ErisPulse.Core import adapter
ideaura = adapter.get("ideaura")

# 使用帳戶名稱傳送訊息
await ideaura.Send.Using("default").To("user", "user123").Text("Hello from account 1!")

# 使用 user_id 傳送訊息（自動匹配對應帳戶）
await ideaura.Send.Using("456").To("group", "chatroom").Text("Hello from account 2!")

# 不指定時使用第一個啟用的帳戶
await ideaura.Send.To("user", "user123").Text("Hello from default account!")
```

### 事件中的帳戶識別

接收到的事件會自動包含對應的帳戶資訊（4.3.2 起 `self.account_id` 為帳戶名稱）：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "ideaura":
        account_id = event["self"]["account_id"]
        print(f"訊息來自帳戶: {account_id}")
```

---

## 擴充欄位說明

- 所有特有欄位均以 `ideaura_` 前綴標識，避免與標準欄位衝突
- 保留原始資料在 `ideaura_raw` 欄位，便於存取平台的完整原始資料
- `self.user_id` 表示目前登入帳戶的使用者ID，`self.account_id` 為帳戶名稱
- `ideaura_source_type`：訊息來源類型（`chatroom`/`topic`/`private`）
- `ideaura_sender_name`：發送者暱稱
- `ideaura_sender_avatar`：發送者頭像URL
- `ideaura_sender_is_bot`：發送者是否為機器人
- `ideaura_is_self`：是否為自己發送的訊息（自訊息已被過濾）
- `ideaura_topic_name`：話題名稱
- `ideaura_message_type`：訊息類型（normal/edited/forwarded/quoted）
- `ideaura_message_subtype`：訊息子類型（text/image/video/file/markdown/html）

### 檔案處理特性

- 檔案大小限制：10MB（下載和本機讀取均有限制）
- 自動檔案類型偵測：透過檔案頭魔術位元組偵測實際類型
- 智慧檔名解析：對 `.bin`/`.dat`/`.tmp` 等無意義副檔名自動修正
- 支援 bytes、URL、本機路徑三種檔案輸入方式
- URL 檔案自動下載並上傳到伺服器

### 支援的檔案類型

透過魔術位元組自動偵測：

| 類型 | 副檔名 |
|------|--------|
| 圖片 | png, jpg, gif, webp |
| 影片 | mp4, avi, flv |
| 音訊 | mp3, wav, ogg |
| 文件 | pdf, docx |

---

## 注意事項

1. API 伺服器預設位址為 `https://api.mscpo.com/api/rockychat`（可透過 `base_url` 自訂）；WebSocket 位址 `wss://api-cofe.allons-y.uk:3009/mqtt` 為平台固有位址，不隨適配器名稱變化
2. 適配器使用 WebSocket 長連線接收事件，支援自動重新連線（固定5秒延遲）
3. 自身發送的訊息（`isSelf: true`）會被自動過濾，不會產生事件
4. @全體（`AtAll()`）需要管理員權限
5. 檔案上傳大小限制為 10MB
6. 音訊檔案作為 `file` 子類型發送（平台不區分獨立音訊類型）
7. 表情（`Face()`）不受平台支援，回傳 retcode=10002 並跳過（不再降級為純文字）
8. 程式結束時請呼叫 `shutdown()` 確保資源釋放



### Sandbox 沙盒适配

# Sandbox 平台特性文件

SandboxAdapter 是 ErisPulse 內建的沙盒適配器，用於本地開發與模組除錯——無需真實平台即可模擬訊息收發。

---

## 文件資訊

- 對應模組版本: 4.2.3
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：本地沙盒環境，提供虛擬用戶/群組、Web 調試面板與訊息持久化
- 适配器名稱：SandboxAdapter
- 平台標識：`sandbox`
- 單帳戶設計（本地調試場景）
- 框架要求：軟依賴 `ErisPulse>=2.7.1`（執行時檢測提示，不強制）

## v5 範式更新（4.1.0）

- **Api DSL 最小集**：`get_self_info` / `get_status` / `get_version` / `get_supported_actions`
- **spawn_background 任務歸屬**：心跳任務改用 `runtime.spawn_background`
- **框架軟依賴**：執行時偵測 `ErisPulse>=2.7.1` 並提示
- 導入路徑更新至 `Core.Bases`（BaseConfig）

## 標準化對齊（4.2.3）

響應結構與錯誤碼遵循 [API 響應規範](../standards/api-response.md)。

### HTML 發送方法

- `.Html(html: str)`：發送 HTML 消息（經 html 通道渲染到 Web 面板）
- `.HTML(html: str)`：`.Html()` 的別名（與標準 Send 方法命名保持一致）

### 元動作（已標準）

標準元動作返回標準響應：

| 動作 | data 內容 |
|------|----------|
| `get_self_info` | `user_id`（配置的 `self_id`）/ `user_name`（`sandbox`） |
| `get_status` | `good`（運行狀態）/ `bots`（帳戶列表） |
| `get_version` | `impl`（ErisPulse-SandboxAdapter）/ `version` / `onebot_version` |
| `get_supported_actions` | 支持的動作名列表 |

```python
from ErisPulse import sdk
sandbox = sdk.adapter.get("sandbox")

result = await sandbox.Api.get_self_info()   # 沙盒機器人身份
result = await sandbox.Api.get_status()
result = await sandbox.Api.get_version()
result = await sandbox.Api.get_supported_actions()
```

### 請求事件處理（Request stub）

沙盒會合成 `type="request"` 事件（好友/群申請，`request_id` 透傳自模擬事件），模組可用標準方式審批（完整規範見 [請求操作規範](../standards/request-action-spec.md)）：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    await event.approve()   # 或 event.reject()
```

適配器側 Request DSL 為**模擬樁**：`accept()` / `reject()` 校驗 `request_id`（缺失時返回標準錯誤 `retcode=34001`，屬於請求操作族錯誤碼），校驗通過後模擬審批成功返回標準成功響應，便於下游聯調 `approve()` / `reject()` 流程。

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 10002 | 不支援 | 平台無對應能力 |
| 10003 | 參數錯誤 | 缺少或無效參數 |
| 10006 | 無效訊息段資料 | `MergeForward` 節點無有效文字內容 |
| 34001 | 請求不存在 | `Request.accept()/reject()` 缺少 `request_id`（請求操作族） |

## 配置說明

```toml
[Sandbox]
self_id = "sandbox_bot"  # 沙盒機器人ID
enable = true            # 是否啟用
```

## 使用說明

- 沙盒提供虛擬用戶與群組，模組可像真實平台一樣收發訊息
- Web 調試面板可手動發送訊息觸發模組處理邏輯
- 訊息資料持久化儲存（`sdk.storage`），重啟後可恢復

## 支援的消息發送類型

所有發送方法均透過鏈式語法實現，例如：

```python
from ErisPulse import sdk
sandbox = sdk.adapter.get("sandbox")

await sandbox.Send.To("private", "user1").Text("Hello")
await sandbox.Send.To("group", "group1").Markdown("**加粗**")
```

支援的發送類型包括：

| 方法 | 說明 |
|------|------|
| `.Text(text)` | 發送文字訊息 |
| `.Image(file, summary=None)` | 發送圖片 |
| `.Face(face_id)` | 發送表情 |
| `.Record(file, magic=False)` | 發送語音 |
| `.Voice(file)` | 發送語音（audio 通道） |
| `.Video(file)` | 發送影片 |
| `.File(file, filename=None)` | 發送檔案 |
| `.Html(html)` / `.HTML(html)` | 發送 HTML 訊息（後者為別名） |
| `.Markdown(markdown)` | 發送 Markdown 訊息 |
| `.Json(json_data)` | 發送 JSON 卡片訊息 |
| `.Xml(xml_data)` | 發送 XML 卡片訊息 |
| `.Music(platform, id, title=None)` | 發送音樂訊息 |
| `.Share(url, title, content=None, image=None)` | 發送連結分享 |
| `.Location(lat, lon, title=None, content=None)` | 發送位置訊息 |
| `.Dice()` | 發送骰子 |
| `.Rps()` | 發送猜拳 |
| `.Poke(user_id, type="poke")` | 戳一戳 |
| `.Recall(message_id)` | 模擬撤回訊息 |
| `.MergeForward(nodes, title="合併聊天記錄")` | 發送合併轉發訊息（渲染為 `<details>` 折疊 HTML 卡片，html 通道發出），用於驗證模組的合併轉發邏輯 |
| `.Raw_ob12(message)` | 發送 OneBot12 原始訊息段（純 node 列表自動路由合併轉發，混合列表 node 段降級為純文字） |

`At` / `AtAll` / `Reply` 修飾器由框架 SendDSL 基類提供。



### Terminal 终端适配

# Terminal 平台特性文件

TerminalAdapter 是命令行終端適配器——終端即聊天對話，用於本地快速調試模組邏輯。

---

## 文件資訊

- 對應模組版本: 1.2.2
- 維護者: ErisPulse
- 最後更新: 2026-11-10

## 基本資訊

- 平台簡介：將本地命令列當作聊天對話，stdin 輸入即訊息，模組回應直接列印到終端機
- 适配器名稱：TerminalAdapter
- 平台標識：`terminal`
- 單帳號設計（本地調試場景）
- 框架要求：軟依賴 `ErisPulse>=2.7.1`（執行時偵測提示，不強制）

## 配置說明

```toml
[Terminal]
bot_id = "terminal_bot"    # Bot 的用戶 ID
bot_name = "TerminalBot"   # Bot 昵稱
user_id = "terminal_user"  # 模擬用戶的 ID（與 Bot 對話的終端用戶）
user_name = "User"         # 模擬用戶暱稱
prompt = "> "              # 輸入提示符
reply_prefix = "[Bot] "    # Bot 回覆的行前綴（留空則不加前綴）
echo_input = false         # 是否回顯用戶輸入（管道輸入場景下開啟）
```

## v5 範式更新（1.1.0）

- **spawn_background 任務歸屬**：stdin 讀取迴圈改用 `runtime.spawn_background`
- **框架軟依賴**：運行時偵測 `ErisPulse>=2.7.1` 並提示；啟動輸出版本日誌

## 標準化對齊（1.2.2）

響應結構與錯誤碼遵循 [API 響應規範](../standards/api-response.md)。

### 消息事件补齐 message_id

stdin 消息事件补齐頂層標準 `message_id` 字段（uuid 生成），模組可穩定引用終端消息進行回覆/去重。

### Send 繼承 BaseAdapter.Send

`Send` 繼承框架 `BaseAdapter.Send`，**標準修飾器鏈（`At` / `AtAll` / `Reply` 等）生效**，修飾段與文字段一併渲染輸出；`node`（合併轉發）段降級為純文字原文輸出（內容不遺失）。

### 元動作补齐

標準元動作已补齐，返回標準響應：

| 動作 | data 內容 |
|------|----------|
| `get_status` | `enabled`（運行狀態）/ `boot_time`（啟動時間戳） |
| `get_version` | `impl`（TerminalAdapter）/ `version` / `onebot_version` |
| `get_supported_actions` | 支持的動作名列表 |

```python
from ErisPulse import sdk
terminal = sdk.adapter.get("terminal")

result = await terminal.Api.get_status()
result = await terminal.Api.get_version()
result = await terminal.Api.get_supported_actions()
result = await terminal.Api.get_self_info()    # user_id/user_name
result = await terminal.Api.get_user_info("terminal_user")
result = await terminal.Api.get_friend_list()
```

### delete_message 能力降級語義修正

終端無撤回能力：`delete_message` 從「返回成功」修正為**能力降級標準語義**——返回 `retcode=10002`（不支援的操作），模組可據此判定降級。

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 10002 | 不支援 | 群組操作、消息撤回、未實現的標準動作 |

## 使用說明

```python
# 模組照常監聽訊息即可
from ErisPulse.Core.Event import message

@message.on_message()
async def handle(event):
    if event.get("platform") == "terminal":
        await event.reply("收到：" + event.get_text())
```

- 終端輸入的文本即使用者訊息，支援多行（以空行結束）
- 事件結構示例（stdin 消息）：

```json
{
  "id": "<uuid>",
  "time": 1700000000,
  "message_id": "<uuid>",
  "type": "message",
  "detail_type": "private",
  "platform": "terminal",
  "self": {"platform": "terminal", "user_id": "terminal_bot", "user_name": "TerminalBot"},
  "user_id": "terminal_user",
  "message": [{"type": "text", "data": {"text": "輸入內容"}}],
  "alt_message": "輸入內容",
  "terminal_raw": {"text": "輸入內容"},
  "terminal_raw_type": "stdin_line"
}
```

- 發送示例（修飾器鏈可用）：

```python
terminal = sdk.adapter.get("terminal")

await terminal.Send.To("private", "terminal_user").Text("Hello")
await terminal.Send.To("private", "terminal_user").At("terminal_user").Text("帶修飾器的訊息")
await terminal.Send.To("private", "terminal_user").Raw_ob12([
    {"type": "text", "data": {"text": "OneBot12 段"}}
])
```

- 適用於開發期快速驗證模組邏輯，無需接入真實平台



### 平台文档维护说明

# 文件維護說明

此文件由各適配器開發者維護，用於說明該適配器與 OneBot12 標準的差異和擴展功能。  
請適配器開發者在發布新版本時同步更新此文件。

## 更新要求

1. 準確描述平台特有的發送方法和參數  
2. 詳細說明與 OneBot12 標準的差異點  
3. 提供清晰的程式碼範例和參數說明  
4. 保持文件格式統一，便於使用者查閱  
5. 及時更新版本資訊和維護者聯絡方式

## 文件結構規範

### 1. 基本資訊部分
每個平台特性文件應包含以下基本資訊：
```markdown
# 平台名稱適配器文件

適配器名稱：[適配器類名]
平台簡介：[平台簡要介紹]
支援的協定/API版本：[具體協定或API版本]
維護者：[維護者姓名/團隊]
對應模組版本: [版本號]
```

### 2. 支援的訊息發送類型
詳細列出所有支援的發送方法及其參數：
```markdown
## 支援的訊息發送類型

所有發送方法均透過串接語法實現，例如：
[程式碼範例]

支援的發送類型包括：
- 方法1：說明
- 方法2：說明
- ...

### 參數說明
| 參數 | 類型 | 說明 |
|------|------|------|
| 參數名 | 類型 | 說明 |
```

### 3. 特有事件類型
詳細描述平台特有的事件類型及格式：
```markdown
## 特有事件類型

[平台名稱]事件轉換至OneBot12協定，其中標準欄位完全遵守OneBot12協定，但存在以下差異：

### 核心差異點
1. 特有事件類型：
   - 事件類型1：說明
   - 事件類型2：說明
2. 擴展欄位：
   - 欄位說明

### 特殊欄位範例
[JSON範例]
```

### 4. 擴展欄位說明
```markdown
## 擴展欄位說明

- 所有特有欄位均以 `[platform]_` 前綴標示
- 保留原始資料在 `[platform]_raw` 欄位
- [其他特殊欄位說明]
```

### 5. 配置選項（如適用）
```markdown
## 配置選項

[平台名稱] 適配器支援以下配置選項：

### 基本配置
- 配置項1: 說明
- 配置項2: 說明

### 特殊配置
- 特殊配置項1: 說明
```

## 內容編寫規範

### 程式碼範例規範
1. 所有程式碼範例必須是可執行的完整範例
2. 使用標準的匯入方式：
```python
from ErisPulse.Core import adapter
[適配器實例] = adapter.get("[適配器名稱]")
```
3. 提供多種使用場景的範例

### 文件格式規範
1. 使用標準的 Markdown 語法
2. 標題層級清晰，最多使用 4 級標題
3. 表格使用標準的 Markdown 表格格式
4. 程式碼區塊使用適當的語言標識

### 版本更新說明
每次更新文件時，應在文件頂部更新版本資訊：
```markdown
## 文件資訊

- 對應模組版本: [新版本號]
- 維護者: [維護者資訊]
- 最後更新: [日期]
```

## 質量檢查清單

在提交文件更新之前，請檢查以下內容：

- [ ] 文件結構符合規範要求
- [ ] 所有程式碼範例可以正常執行
- [ ] 參數說明完整且準確
- [ ] 事件格式範例符合實際輸出
- [ ] 鏈接和引用正確無誤
- [ ] 語法和拼字無錯誤
- [ ] 版本資訊已更新
- [ ] 維護者資訊準確

## 參考文件

撰寫時請參考以下文件以確保一致性：
- [OneBot12 標準文件](https://12.onebot.dev/)
- [ErisPulse 核心概念](../getting-started/basic-concepts.md)
- [事件轉換標準](../standards/event-conversion.md)
- [API 回應規範](../standards/api-response.md)
- [其他平台適配器文件](./)

## 貢獻流程

1. Fork [ErisPulse](https://github.com/ErisPulse/ErisPulse) 倉庫
2. 在 `docs/platform-features/` 目錄下修改對應的平台文件
3. 確保文件符合上述規範要求
4. 提交 Pull Request 並詳細說明修改內容

如有疑問，請聯繫相關適配器維護者或在項目 Issues 中提問。

