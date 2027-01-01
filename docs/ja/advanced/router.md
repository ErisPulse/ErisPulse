# ルーティングマネージャー

> [!TIP]
> **読むタイミング**：HTTP / WebSocket / SSE ルーティング（含む接続プールによるブロードキャスト）が必要な場合。不要であればスキップしても、他の機能の使用に影響はありません。

ErisPulse ルーティングマネージャーは、HTTP、WebSocket、SSE ルーティングを統一的に管理し、複数アダプターのルーティング登録とライフサイクル管理をサポートします。ルーティング、リクエスト、WebSocket/SSE、レスポンスはすべて ErisPulse の独自抽象層で表現され、エッジ層が現在の web スタック（現在は FastAPI + Uvicorn）に翻訳します。

## 概要

ルーティングマネージャーの主な機能：

- **デコレータルーティング**：`@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` / `@sse` デコレータによる高速登録
- **自動注入**：ルーティングハンドラは FastAPI クラスをインポートする必要がなく、フレームワークが自動的に抽象オブジェクトを注入
- **レスポンス抽象**：ハンドラは ErisPulse の独自レスポンスクラス（JSON / テキスト / HTML / リダイレクト / ファイル / ストリーム）を返し、バックエンドに依存せず統一的に翻訳
- **ルーティンググループ**：プレフィックスとバージョン番号付きの `RouteGroup` をサポート
- **ルーティングミドルウェア**：glob モードマッチングによるリクエストのインターセプト
- **レート制限**：スライディングウィンドウによるリクエスト制限
- **CORSサポート**：ワンクリックで CORS（クロスオリジンリソース共有）を有効化
- **セキュリティヘッダー**：自動的にセキュアなレスポンスヘッダーを追加
- **自動ドキュメント**：OpenAPI に基づくインタラクティブなドキュメント
- **WebSocketサポート**：WebSocket 接続の完全な管理、カスタム認証、ライフサイクルフック
- **ライフサイクル統合**：ErisPulse のライフサイクルシステムと深く統合
- **SSL/TLSサポート**：HTTPS と WSS セキュア接続をサポート
- **ホームエントリ**：モジュールがルートルート `/` に登録可能なクイックエントリボタンをサポート、国際化に対応

## 抽象型

ErisPulse はサーバーサイドの抽象型を提供し、モジュールが下位の web フレームワークに直接依存しないようにします：

| 抽象型 | 説明 |
|---------|------|
| `HttpRequest` | HTTP リクエストのラッパー（バックエンドに依存せず、`.raw` はエスケープハッチ） |
| `WebSocketConnection` | サーバーサイド WebSocket 接続の抽象（独自の送受信メソッド / ペイロードモデル / ライフサイクルフック） |
| `WebSocketDisconnect` | WebSocket 断接の例外（独自の例外体系、属性 `code` / `reason`） |
| `WSMessage` | WebSocket メッセージのペイロードモデル（`TEXT` / `BINARY` / `CLOSE` / `ERROR`） |
| `WebSocketCloseCode` | WebSocket 閉じコード定数（`NORMAL` / `GOING_AWAY` / `POLICY_VIOLATION` / `INTERNAL_ERROR` など） |
| `ClientAddress` | クライアントアドレス（`host` / `port`） |
| `ConnectionState` | 接続レベルのステートストレージ（属性と辞書アクセス） |
| `SseEmitter` | SSE イベント送信器（バックエンドに依存せず、`request` は `HttpRequest \| None`） |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | JSON / 純テキスト / HTML レスポンスの意味モデル |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | リダイレクト / ファイル / ストリームレスポンスの意味モデル |

> `WebSocketConnection` は `WebSocketConnectionBase` を継承し、クライアント WebSocket (`ClientWebSocket`) と同じ send/receive/iter/close インターフェースを共有します。クライアントとサーバーサイドの WebSocket は同じビジネスロジックコードを使用できます。
>
> リクエスト、WebSocket、SSE の共通契約はすべて ErisPulse の独自型です。下位の生オブジェクトは `.raw` でアクセスするか、ハンドラに `fastapi.WebSocket` / `fastapi.Response` を明示的に指定した場合に透過されます。これらの生オブジェクトの透過は**エスケープハッチ**（安定した契約ではない）であり、ビジネスコードでは優先的に独自抽象型を使用する必要があります。

### レスポンスモデル（バックエンドに依存しない）

ルーティングハンドラは ErisPulse の独自レスポンスクラスを直接返すことができ、ルーティング境界が現在の web スタックのレスポンスに統一的に翻訳します。共通契約は特定の web フレームワークのレスポンス型に依存しません。すべてのレスポンスクラスは `status_code`（デフォルト 200）、`headers`（`dict[str, str]`）および `media_type` フィールドを共用します。

| レスポンスクラス | 引数 | 説明 |
|--------|---------|------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSON データ、デフォルト `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | 純テキスト、デフォルト `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML テキスト、デフォルト `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | リダイレクト、デフォルト 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | ファイルレスポンス、ダウンロードファイル名を指定可能 |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | ストリームレスポンス、同期/非同期のバイトイテレータが使用可能 |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | 原始バイトレスポンス基底クラス（`ErisPulse.Core.Bases.HttpResponse`） |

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

> 状態コード、レスポンスヘッダー、メディアタイプは境界翻訳時にそのまま保持されます。`FileResponse` / `StreamResponse` は現在の web スタックの対応する転送実装によって保持されます。

## デコレータルーティング（推奨）

### 登録形態：単引数（推奨）と二引数

デコレータルーティングは二つの形態をサポートします。**単引数を推奨**します。これはコマンド/イベントトリガと一致し、名前空間はモジュールに自動的に割り当てられます：

```python
from ErisPulse import router

# 単引数（推奨）：自動的にモジュール名/hello → 実際のパス /my_module/hello
@router.get("/hello")
async def hello():
    return {"ok": True}

# 単引数 WebSocket：@ws("chat") → /my_module/chat
@router.ws("chat")
async def chat(ws):
    ...

# 二引数：明示的にモジュール名を指定（ルールは変更なし、モジュール間/ツールコードの登録時に使用）
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> 単引数の形態はモジュール/アダプターの**ロードコンテキスト**で登録する必要があります（ロード時にフレームワークが割り当てを注入）；
> 割り当てコンテキストがない場所で呼び出すと `ValueError` を投げ、明示的にモジュール名を渡すように指示されます。

### HTTPデコレータ

```python
from ErisPulse import router, HttpRequest

# 抽象型を明示的に指定することも可能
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

> **自動注入ルール**：ハンドラの最初の引数が `request` または `req` であり、FastAPIの型注釈がない場合、フレームワークは自動的に `HttpRequest` を注入します。引数がなく、またはリクエスト引数名でないハンドラは影響を受けません。

#### レスポンス返却約定（2.10+）

ハンドラは独自のレスポンスオブジェクト、タプル約定、または `respond()` ヘルパー関数を返すことができ、境界層が統一的に翻訳します：

```python
from ErisPulse import JsonResponse, TextResponse, respond

# 独自のレスポンスオブジェクトを直接返す（推奨）
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# タプル約定：bodyの型に応じてスマートに型を割り当てる
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → テキストレスポンス；bytes/bytearray → 原始バイトレスポンス；dict/list → JSONレスポンス
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# respond() は独自の JsonResponse を返す。message は dictレスポンス体にのみマージされる
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **タプル約定**：`(body, status_code)` / `(body, status_code, headers)`；`str` → `TextResponse`、`bytes` / `bytearray` → 原始バイト `HttpResponse`、`dict` / `list` → `JsonResponse`、それ以外の型は JSON として扱う
- **裸の返却**：dict / str は既存の生の振る舞いのまま
- **生の透過**：現在の web スタックの生の `Response` オブジェクトを返す場合はそのまま透過し、**エスケープハッチ**（安定した契約ではなく、優先的に独自のレスポンスクラスを使用）

パス/クエリパラメータは FastAPI の生の注釈を使用できます（`item_id: int`、`page: int = 1`），
ミドルウェアは[ルーティングミドルウェア](#ルーティングミドルウェア)節をご覧ください。

### WebSocketデコレータ

```python
from ErisPulse import (
    WebSocketConnection,
    WebSocketDisconnect,
    WebSocketCloseCode,
    WSMessage,
)

# 基本的な WebSocket（単引数形態）：独自の断開例外を明示的にキャッチ
@router.ws("ws")
async def websocket_handler(ws: WebSocketConnection):
    while True:
        try:
            msg = await ws.receive_text()
        except WebSocketDisconnect as e:
            print(f"切断: code={e.code}, reason={e.reason}")
            break
        await ws.send_text(f"Echo: {msg}")

# ライフサイクルフック付きの WebSocket
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"ユーザー切断: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"接続エラー: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 独自のメッセージペイロードモデル：型に応じてテキスト / バイナリ / クローズイベントに分ける
@router.ws("/ws/room")
async def room(ws: WebSocketConnection):
    async for msg in ws.iter_messages():
        if msg.type == WSMessage.TEXT:
            await ws.send_text(msg.data)
        elif msg.type == WSMessage.BINARY:
            await ws.send_bytes(msg.data)
    print(f"接続が閉じられました: code={ws.close_code}, reason={ws.close_reason}")

# 主動的な切断：切断コードには独自の定数を使用
@router.ws("/ws/guarded", auto_accept=False)
async def guarded(ws: WebSocketConnection):
    if ws.query_params.get("token") != "secret":
        await ws.close(code=WebSocketCloseCode.POLICY_VIOLATION, reason="denied")
        return
    await ws.accept()

# 認証付きの WebSocket（トークンは環境変数から読み込み、コード内にハードコードしないでください）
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

`WebSocketConnection` の共通属性とステート：

| 属性 / メソッド | 型 | 説明 |
|-------------|------|------|
| `ws.url` / `ws.base_url` | `str` | 接続 URL / 基本 URL |
| `ws.headers` | `HttpHeaders` | リクエストヘッダー（読み取り専用、大文字小文字を区別しない） |
| `ws.query_params` / `ws.path_params` / `ws.cookies` | `dict` | クエリパラメータ / パスパラメータ / Cookie |
| `ws.client` | `ClientAddress \| None` | クライアントアドレス（`host` / `port`） |
| `ws.state` | `ConnectionState` | 接続レベルのステート（属性と辞書の読み書き） |
| `ws.closed` / `ws.close_code` / `ws.close_reason` | `bool` / `int \| None` / `str \| None` | 接続の閉鎖状態と理由 |
| `receive_text` / `receive_bytes` / `receive_json` | `str` / `bytes` / `dict` | 言語的に受信；切断時は `WebSocketDisconnect` を投げる |
| `receive_message` / `iter_messages` | `WSMessage` | 独自のペイロードモデルで受信（`TEXT` / `BINARY` / `CLOSE` / `ERROR`） |
| `send_text` / `send_bytes` / `send_json` | `None` | 言語的に送信 |
| `close(code=1000, reason=None)` | `None` | 接続を閉じる、デフォルトで権限を検証 |
| `accept(subprotocol=None, headers=None)` | `None` | 接続を受諾する |
| `ws.raw` | `object` | ローバックエンドオブジェクト（エスケープハッチ、安定した契約ではない） |

> **注意**：WebSocketハンドラと認証ハンドラも自動的に注入されます。型注釈を指定しなくても `WebSocketConnection` を取得できます。エスケープハッチの場面でのみ、`fastapi.WebSocket`（安定した契約ではない）などの生のWebSocket型を指定し、抽象型の使用を推奨します。

### SSE（Server-Sent Events）

```python
from ErisPulse import HttpRequest, SseEmitter

@router.sse("/events")
async def event_stream(sse: SseEmitter):
    await sse.send({"msg": "hello"}, event="update")
    await sse.close()

# ハンドラの最初の引数に request / HttpRequest を宣言すると HttpRequest が注入される
@router.sse("/logs")
async def log_stream(request: HttpRequest, sse: SseEmitter):
    token = request.query_params.get("token")
    # sse.request とセッションリクエストは同じ HttpRequest 抽象
    client_token = sse.request.query_params.get("token")
    await sse.send(f"token={token == client_token}", event="log")
```

`SseEmitter` の共通面はすべて独自の型を使用します（`request` は `HttpRequest | None`）：

| メソッド / 属性 | 説明 |
|-------------|------|
| `sse.send(data, event=None, id=None, retry=None)` | SSE イベントを送信；`str` 以外の `data` は自動的に JSON シリアライズされる |
| `sse.close(force=False)` | SSE 接続を閉じる（デフォルトで権限を検証し、複数回呼び出し可能） |
| `sse.closed` | 接続が閉じられているかどうか |
| `sse.request` | クライアントリクエスト抽象（`HttpRequest \| None`、クエリパラメータ、リクエストヘッダーなどを読み取れる） |

### 接続自動登録（接続プール、2.10+）

`@ws` / `@sse` で確立された接続は**デフォルトでフレームワーク接続プールに自動的に登録される**（`track=False` で無効化可能）：
ハンドラ内で `ws.id` / `ws.join_group(...)` が使用可能で、任意のモジュールが
`connections.list(namespace=...)` で本モジュールの接続を確認し、グループにブロードキャストできる。
[接続プールとブロードキャスト](connections.md)を参照してください。

## 伝統的な登録方法

```python
async def hello_handler(request):
    return {"message": "Hello World"}

# 基本的な登録
router.register_http_route(
    module_name="my_module",
    path="/hello",
    handler=hello_handler,
    methods=["GET"],
)

# レート制限とドキュメント情報付き
router.register_http_route(
    module_name="my_module",
    path="/api/data",
    handler=data_handler,
    methods=["POST"],
    rate_limit="10/minute",
    summary="データエンドポイント",
    tags=["API"],
)
```

### WebSocket登録

```python
from ErisPulse.Core import WebSocketConnection

async def websocket_handler(ws: WebSocketConnection):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 基本的な登録
router.register_websocket(
    module_name="my_module",
    path="/ws",
    handler=websocket_handler,
)

# 認証付きの登録（推奨）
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

**パラメータの説明：**

| パラメータ | 説明 | デフォルト値 |
|------|------|--------|
| `module_name` | モジュール名（必須） | - |
| `path` | WebSocket パス | - |
| `handler` | ハンドラ関数 | - |
| `auth_handler` | 認証関数、`False` を返すと自動的に接続を閉じる | `None` |
| `auto_accept` | 自動的に `accept()` するかどうか | `True` |

> **推奨**：`auth_handler` を使用して接続を確認する。`auto_accept=False` は接続フローを完全に制御したい場合にのみ設定する。`auth_handler` による接続確認を推奨する。

## WebSocketライフサイクルフック

`WebSocketConnection` は切断とエラーのコールバックを登録できるようになっており、手動で try/catch する必要がない：

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # デコレータ方式で登録
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"切断原因: {reason}")

    # 直接呼び出しても可能
    async def on_err(ws, error=""):
        print(f"エラー: {error}")
    ws.on_error(on_err)

    # 通常のビジネスロジック
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```

## ルーティンググループ

```python
# プレフィックス付きのルーティンググループを作成
group = router.group("my_module", prefix="/v1")

@group.get("/users")
async def list_users(request):
    return {"users": []}

@group.post("/users")
async def create_user(request):
    return {"created": True}

# 実際のパス: /my_module/v1/users
```

## ルーティングミドルウェア

ミドルウェアは、パスに対して glob パターンマッチをサポートし、引数によって自動的に前置ミドルウェアと後置ミドルウェアを区別します。引数に `response` という名前の項目が含まれており、引数数が 2 以上である場合、後置ミドルウェアとみなされます。それ以外は前置ミドルウェアとみなされます。

```python
from ErisPulse import JsonResponse

# 前置ミドルウェア: (request) -> request | Response
# Response（独自のレスポンスクラスまたはネイティブレスポンス）を返すと、短絡処理が行われ、
# 以降のミドルウェアとハンドラは実行されません。
@router.middleware("/my_module/*")
async def auth_middleware(request):
    if not request.headers.get("Authorization"):
        return JsonResponse({"error": "Unauthorized"}, status_code=401)
    return request

# 後置ミドルウェア: (request, response) -> response
# Response（独自のレスポンスクラスまたはネイティブレスポンス）を返すと、レスポンスが置き換えられます。
# None を返すと、元のレスポンスが保持されます。
@router.middleware("/my_module/admin/*")
async def admin_middleware(request, response):
    return response
```

実行順序: グローバル前置 → ルート前置 → ハンドラ → ルート後置（逆順）→ グローバル後置（逆順）。

## リクエスト関連ID（X-Request-ID）

2.7.0から、各HTTPリクエストには`X-Request-ID`関連IDが含まれ、ログ/トレース連携に使用されます：

- **生成ルール**：クライアントが送信した`X-Request-ID`リクエストヘッダーを優先的に使用（分散トレースの場面）。それ以外はUUIDを生成
- **レスポンスヘッダー**：レスポンスに`X-Request-ID`を返し、クライアントがリクエストとログを対応させる
- **ライフサイクルイベント**：`server.request`と`server.response`イベントのデータに`request_id`フィールドを追加

```python
# モジュールでリクエストイベントをリッスンし、request_idでリクエスト-レスポンスを連携
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

クライアントはIDをカスタマイズして、サービス間のトレースも可能：

```bash
curl -H "X-Request-ID: my-trace-id" http://localhost:8080/my_module/health
```

## レート制限

スライディングウィンドウアルゴリズムを使用してルーティングのリクエスト制限を実行します：

```python
@router.get("my_module", "/limited", rate_limit="10/minute")
async def limited_endpoint(request):
    return {"ok": True}

@router.post("my_module", "/submit", rate_limit="5/minute")
async def submit_data(request):
    return {"submitted": True}
```

レート制限の形式：`{回数}/{時間ウィンドウ}`、例えば `10/minute`、`100/hour`。

## CORS設定

```python
router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

`config.toml` でも設定可能：

```toml
[router.cors]
allow_origins = ["https://example.com"]
allow_methods = ["GET", "POST"]
allow_headers = ["*"]
```

## セキュリティヘッダー

```python
router.setup_security_headers()
```

`X-Content-Type-Options`、`X-Frame-Options`、`X-XSS-Protection`などのセキュリティヘッダーを自動的に追加。

`config.toml` でも設定可能：

```toml
[router.security]
enabled = true
```

## 自動ドキュメント

RouterはデフォルトでOpenAPIのインタラクティブなドキュメントを有効にします：

```python
# ドキュメントを無効化
router.disable_docs()

# ドキュメント情報をカスタマイズ
router.set_docs_info(
    title="My API",
    description="APIドキュメント",
    version="1.0.0"
)
```

## パス処理

ルーティングパスはモジュール名をプレフィックスとして自動的に追加され、重複を避ける：

```python
# モジュール "my_module" にパス "/api" を登録
# 実際のアクセスパスは "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> ルーティングパス（モジュール名プレフィックス含む）は**大文字小文字を区別**します。登録時のモジュール名が大文字小文字で、実際のパスもその通りです：モジュール名が `Test` の場合、`/api` を登録した実際のパスは `/Test/api` であり、`/test/api` にアクセスすると 404 が返されます。

## システムルーティング

ルーティングマネージャーは以下のシステムルーティングを自動的に提供します：

### ヘルスチェック

```
GET /health
# 返却:
{"status": "ok", "service": "ErisPulse Router"}
```

### ホームページ

```
GET /
# 返却: ErisPulseブランドページ
```

ルートルート `/` は ErisPulse ブランドページを表示し、ダッシュボードの可用性を自動検出し、エントリーボタンを追加します。

## ホームエントリ

ルーティングマネージャーは外部モジュールがルートルート `/` にクイックエントリーボタンを登録できるようにし、ユーザーが各モジュールの管理ページにすばやくアクセスできるようにします。

### エントリの登録

```python
# 簡単な登録
router.register_home_entry(
    name="私のパネル",
    url="/mymodule/admin",
)

# イコン付きの登録（SVG）
router.register_home_entry(
    name="コンソール",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 17l6-6-6-6"/><path d="M12 19h8"/></svg>',
)

# 国際化対応の登録（i18n辞書形式）
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "私のパネル"},
    url="/mymodule/admin",
)
```

**パラメータの説明：**

| パラメータ | 型 | 説明 | 必須 |
|------|------|------|------|
| `name` | `str` / `dict` | ボタン表示テキスト；`{"i18n": "key", "default": "テキスト"}`辞書を渡すと国際化を使用 | はい |
| `url` | `str` | ボタンリンクアドレス | はい |
| `icon_svg` | `str` | オプションのSVGアイコンマーク | いいえ |

### ダッシュボードの自動登録

`sdk.Dashboard` が利用可能であることを検出した場合、ルーティングマネージャーはダッシュボードボタンを自動的にエントリーリストの先頭に追加し、手動で登録する必要はありません。

## ライフサイクル統合

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("server.start")
async def on_server_start(event):
    print(f"サーバーが起動しました: {event['data']['base_url']}")

@lifecycle.on("server.stop")
async def on_server_stop(event):
    print("サーバーが停止しています...")
```

## リクエストオブジェクトの高度な属性

`HttpRequest` は `method` / `query` / `headers` / `json` / `body` の基本属性に加え、
認証ミドルウェア、切断感知長時間タスクでよく使用される高階機能も透出します：

| 属性 / メソッド | 説明 |
|-------------|------|
| `request.session` | セッション dict（セッションミドルウェアが必要）、リクエスト間で保持 |
| `request.auth` | 認証情報（認証ミドルウェアが書き込む） |
| `request.user` | 現在のユーザーオブジェクト（認証ミドルウェアが書き込む） |
| `request.url_for(name, **params)` | 逆ルーティング：ルート名からURLを生成 |
| `await request.is_disconnected()` | クライアントが切断されているか（SSE / 長時間タスクのループ終了に使用） |
| `request.raw` | ローバックエンドリクエストオブジェクト（エスケープハッチ、下節の互換性説明参照） |

## エスケープハッチ：router.app と生オブジェクト

`router.app` は惰性で作成され、最初のアクセス時に web スタックをロードしてコアルーティングを登録し、デコレータ表現ではカバーできない場面をカバーします—サブアプリのマウント、グローバルミドルウェア、現在の web エコシステムへの接続：

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # FastAPI/Starletteの生の機能に依存
```

> [!WARNING]
> **互換性の境界**：`router.app`、`.raw` 属性（`request.raw` / `ws.raw` / `sse.request.raw`）、
> ハンドラに生の WebSocket 型を明示的に指定（`fastapi.WebSocket`）し、生の `fastapi.Response`
> を直接返すことはエスケープハッチであり、安定した契約ではありません—得られるのは現在の web スタック（FastAPI/Starlette）のインスタンス/レスポンスです。
> フレームワークが将来下位の web 実装に移行した場合、`app` 内部構造（ミドルウェアの順序、Starlette 特定 API）や生の型構造に依存するコードは**破壊的な変更**に遭遇します。優先的に `@router.http` / `HttpRequest` /
> `WebSocketConnection` / `SseEmitter` と独自のレスポンスクラス（`JsonResponse` / `TextResponse` 等）の抽象層を使用し、生の呼び出しを適切な場面に限定し、モジュールの独立したアダプタ層に依存を収束させます—移行時には変更箇所を最小限に抑えることができます。

## 最適実践

1. **抽象型の優先使用**：`HttpRequest` / `WebSocketConnection` / `SseEmitter` / `WSMessage` / `WebSocketCloseCode` と独自のレスポンスクラス（`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`）を使用し、下位フレームワークへのハード依存を避ける
2. **自動注入の活用**：ハンドラの最初の引数を `request` または `req` とし、型注釈を一切指定しなくても `HttpRequest` を取得できる
3. **単引数形態の優先**：モジュールロードコンテキストでは単引数形態を優先し（自動的に名前空間に割り当てる）；モジュール間/ツールコードの登録時は明示的にモジュール名を渡す
4. **ルーティンググループの使用**：同一モジュールの複数のルーティングを `group()` で整理する
5. **セキュリティの考慮**：機密操作には認証メカニズムとセキュリティヘッダーを実装する
6. **適切なレート制限**：高頻度のエンドポイントにレート制限を設定する
7. **ライフサイクルフックと独自例外の使用**：`@ws.on_disconnect` / `@ws.on_error` で WebSocket のライフサイクルを処理し、切断やエラーを `WebSocketDisconnect` で一括してキャッチする
8. **エスケープハッチの適切な使用**：`router.app` / `.raw` / 生の型の指定 / 生のレスポンスの透過は、抽象層で表現できない場合に使用し、依存を単一地点に収束させ、フレームワークの下位実装の移行時に適応範囲を最小限に抑える

## 関連ドキュメント

- [ネットワーククライアント](client.md) - 内部リクエストクライアントを使用してリクエストを送信
- [モジュール開発ガイド](../developer-guide/modules/getting-started.md) - モジュールルーティング登録の理解
- [ベストプラクティス](../developer-guide/modules/best-practices.md) - ルーティング使用の推奨事項