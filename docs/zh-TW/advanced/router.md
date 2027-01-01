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