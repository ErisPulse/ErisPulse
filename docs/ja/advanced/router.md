# ルーティングマネージャー

> [!TIP]  
> **この記事を読むべきタイミング**：HTTP / WebSocket / SSEルーティング（接続プールによるブロードキャスト含む）が必要な場合。不要な場合はスキップしても、他の機能の使用に影響はありません。

ErisPulseのルーティングマネージャーは、HTTPおよびWebSocketルーティングを一元的に管理し、複数のアダプタのルーティング登録とライフサイクル管理をサポートします。ルーティング、リクエスト、およびレスポンスはすべてErisPulse独自の抽象層を通じて表現され（バックエンドに依存しない）、境界層が現在のウェブスタック（現在はFastAPI + Uvicorn）に翻訳します。

## 概要

ルーティングマネージャーの主な機能：

- **デコレータによるルーティング**：`@http` / `@get` / `@post` / `@put` / `@delete` / `@ws`デコレータで簡単に登録可能
- **自動注入**：ルーティングハンドラはFastAPIの型をインポートする必要がなく、フレームワークが抽象オブジェクトを自動的に注入
- **レスポンス抽象**：ハンドラはErisPulse独自のレスポンスクラス（JSON / テキスト / HTML / リダイレクト / ファイル / ストリーム）を返すことができ、バックエンドに依存せず、一貫した翻訳が可能
- **ルーティンググループ**：プレフィックスとバージョン番号付きの`RouteGroup`をサポート
- **ルーティングミドルウェア**：golbパターンマッチングによるリクエストのインターセプト
- **レート制限**：スライディングウィンドウによるリクエスト制限
- **CORSサポート**：ワンクリックでクロスオリジンリソース共有を有効化
- **セキュリティヘッダー**：自動的にセキュリティレスポンスヘッダーを追加
- **自動ドキュメント**：OpenAPIに基づくインタラクティブなドキュメント
- **WebSocketサポート**：WebSocket接続の完全な管理、カスタム認証、ライフサイクルフック
- **ライフサイクル統合**：ErisPulseのライフサイクルシステムと深く統合
- **SSL/TLSサポート**：HTTPSおよびWSSセキュア接続をサポート
- **ホームエントリ**：モジュールがルートルート`/`に登録されたクイックエントリボタンをサポートし、国際化も可能

## 抽象型

ErisPulseはサーバーサイドの抽象型を提供し、モジュールがFastAPIに直接依存する必要がありません：

| 抽象型 | 説明 |
|---------|------|
| `HttpRequest` | HTTPリクエストのラッパー、`fastapi.Request`と同様のインターフェース |
| `WebSocketConnection` | WebSocket接続のラッパー、ライフサイクルフックを追加 |
| `WebSocketDisconnect` | WebSocket切断例外 |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | JSON / テキスト / HTMLレスポンスの意味モデル |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | リダイレクト / ファイル / ストリームレスポンスの意味モデル |

> `WebSocketConnection`は`WebSocketConnectionBase`を継承し、クライアントのWebSocket(`ClientWebSocket`)と`send/receive/iter/close`インターフェースを共有します。クライアントとサーバーサイドのWebSocketは同じビジネスロジックコードを使用できます。
>
> リクエストとWebSocketオブジェクトは`.raw`属性で下層の原生オブジェクトにアクセスできます。ルーティングが原生`fastapi.Response`を返す場合もそのまま透過されます。原生オブジェクトの透過は**エスケープハッチ**（安定した契約ではない）であり、業務コードは優先的に独自の抽象型を使用する必要があります。

### レスポンスモデル（バックエンドに依存しない）

ルーティングハンドラはErisPulse独自のレスポンスクラス（ルートパッケージからインポート）を直接返すことができ、ルーティング境界が現在のウェブスタックのレスポンスに統一的に翻訳されます。共通契約は特定のウェブフレームワークのレスポンス型に依存しません。すべてのレスポンスクラスは`status_code`（デフォルト200）、`headers`（`dict[str, str]`）および`media_type`フィールドを共有します。

| レスポンスクラス | パラメータ | 説明 |
|--------|---------|------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSONデータ、デフォルト`application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | 純粋なテキスト、デフォルト`text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTMLテキスト、デフォルト`text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | リダイレクト、デフォルト307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | ファイルレスポンス、ダウンロードファイル名を指定可能 |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | ストリームレスポンス、同期/非同期のバイトイテレータが可能 |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | 原始バイトレスポンスの基底クラス（`ErisPulse.Core.Bases.HttpResponse`） |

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

> 状態コード、レスポンスヘッダー、メディアタイプは境界翻訳時にそのまま保持されます。`FileResponse` / `StreamResponse`は現在のウェブスタックの対応する転送実装によって提供されます。

## デコレータルーティング（推奨）

### 登録形態：単一パラメータ（推奨）と二重パラメータ

デコレータルーティングは二つの形態をサポートし、**単一パラメータ**を推奨します。これはコマンド/イベントトリガーと一致し、名前空間は自動的に現在のモジュールに帰属します：

```python
from ErisPulse import router

# 単一パラメータ（推奨）：自動的にモジュール名/hello → 実際のパス /my_module/hello
@router.get("/hello")
async def hello():
    return {"ok": True}

# 単一パラメータWebSocket：@ws("chat") → /my_module/chat
@router.ws("chat")
async def chat(ws):
    ...

# 二重パラメータ：明示的にモジュール名を指定（ルールは変わらない、モジュール間/ツールコードの登録時に使用）
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]  
> 単一パラメータの形態はモジュール/アダプタの**ロードコンテキスト**内で登録する必要があります（ロード時にフレームワークが帰属を注入）；帰属コンテキストがない場所で呼び出すと`ValueError`が発生し、明示的にモジュール名を渡すように指示されます。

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

> **自動注入ルール**：ハンドラの最初の引数が`request`または`req`で、FastAPIの型注釈がない場合、フレームワークは`HttpRequest`を自動的に注入します。引数がないまたはリクエスト引数名ではないハンドラには影響しません。

#### レスポンス返却の約定（2.10+）

ハンドラは独自のレスポンスオブジェクト、タプルの約定、または`respond()`ヘルパー関数を返すことができ、境界層が統一的に翻訳します：

```python
from ErisPulse import JsonResponse, TextResponse, respond

# 独自のレスポンスオブジェクトを直接返す（推奨）
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# タプルの約定：bodyの型に応じてスマートに型を割り当てる
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → テキストレスポンス；bytes/bytearray → 原始バイトレスポンス；dict/list → JSONレスポンス
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# respond()は独自のJsonResponseを返す。messageはdictレスポンス体にマージされるだけ
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **タプルの約定**：`(body, status_code)` / `(body, status_code, headers)`；`str` → `TextResponse`、`bytes` / `bytearray` → 原始バイト`HttpResponse`、`dict` / `list` → `JsonResponse`、それ以外の型はJSONとして処理
- **裸の返却**：dict / strは既存の原生動作を維持
- **原生透過**：現在のウェブスタックの原生`Response`オブジェクトを返す場合はそのまま透過され、**エスケープハッチ**（安定した契約ではなく、優先的に独自のレスポンスクラスを使用）

パス/クエリーパラメータはFastAPIの原生注釈（`item_id: int`、`page: int = 1`）で直接使用可能。ミドルウェアは[ルーティングミドルウェア](#ルーティングミドルウェア)の節を参照。

### WebSocketデコレータ

```python
from ErisPulse import WebSocketConnection, WebSocketDisconnect

# 基本WebSocket（単一パラメータ形態）
@router.ws("ws")
async def websocket_handler(ws):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# ライフサイクルフック付きのWebSocket
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"ユーザーが切断: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"接続エラー: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 認証付きのWebSocket（トークンは環境変数から読み込み、コード内にハードコードしないでください）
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

> **注意**：WebSocketハンドラと認証ハンドラも自動注入がサポートされています。`WebSocketConnection`を取得するためにパラメータの注釈は必要ありません。エスケープハッチの場面でのみ原生WebSocket型を注釈し、抽象型の使用を推奨します。

### 接続の自動登録（接続プール、2.10+）

`@ws` / `@sse`で確立された接続は**デフォルトでフレームワークの接続プールに自動登録**されます（`track=False`でオフにできます）：  
ハンドラ内では`ws.id` / `ws.join_group(...)`が使用でき、任意のモジュールで`connections.list(namespace=...)`を呼び出すことで、本モジュールの接続を確認し、グループにブロードキャストできます。  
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
    summary="データインターフェース",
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
| `path` | WebSocketのパス | - |
| `handler` | 処理関数 | - |
| `auth_handler` | 認証関数、`False`を返すと接続が自動的に閉じられる | `None` |
| `auto_accept` | 自動的に`accept()`するかどうか | `True` |

> **推奨**：`auth_handler`を使用して接続の確認を行うことを推奨します。`auto_accept`を`False`に設定するのは、接続のフローを完全に制御したい場合に限って使用してください。

## WebSocketライフサイクルフック

`WebSocketConnection`は切断とエラーのコールバックを登録する機能を提供し、手動のtry/catchが不要です：

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # デコレータ方式で登録
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"切断原因: {reason}")

    # 直接呼び出すことも可能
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

ミドルウェアはgolbパターンマッチによるパスのマッチをサポートします：

```python
@router.middleware("/my_module/*")
async def auth_middleware(request, call_next):
    token = request.headers.get("Authorization")
    if not token:
        return {"error": "Unauthorized"}
    return await call_next(request)

@router.middleware("/my_module/admin/*")
async def admin_middleware(request, call_next):
    return await call_next(request)
```

## 要求関連ID（X-Request-ID）

2.7.0以降、各HTTPリクエストには`X-Request-ID`関連IDが付与され、ログ/連絡追跡に使用されます：

- **生成ルール**：まず、クライアントから渡された`X-Request-ID`リクエストヘッダーを優先的に使用（分散追跡の場面）。なければ、UUIDを生成
- **レスポンスヘッダー**：レスポンスに`X-Request-ID`を回写し、クライアントがリクエストとログを対応させる
- **ライフサイクルイベント**：`server.request`および`server.response`イベントデータに`request_id`フィールドが追加

```python
# モジュール内で要求イベントをリッスンし、request_idで要求-レスポンスを連鎖させる
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

クライアントはIDをカスタマイズして、サービス間の追跡が可能です：

```bash
curl -H "X-Request-ID: my-trace-id" http://localhost:8080/my_module/health
```

## レート制限

ルーティングにスライディングウィンドウアルゴリズムを使用してリクエスト制限を適用します：

```python
@router.get("my_module", "/limited", rate_limit="10/minute")
async def limited_endpoint(request):
    return {"ok": True}

@router.post("my_module", "/submit", rate_limit="5/minute")
async def submit_data(request):
    return {"submitted": True}
```

レート制限の形式：`{回数}/{時間ウィンドウ}`、例：`10/minute`、`100/hour`。

## CORS設定

```python
router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

`config.toml`で設定することも可能です：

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

`X-Content-Type-Options`、`X-Frame-Options`、`X-XSS-Protection`などのセキュリティヘッダーを自動的に追加します。

`config.toml`で設定することも可能です：

```toml
[router.security]
enabled = true
```

## 自動ドキュメント

ルーターはデフォルトでOpenAPIインタラクティブドキュメントを有効にします：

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

ルーティングパスにはモジュール名がプレフィックスとして自動的に追加され、衝突を回避します：

```python
# モジュール"my_module"にパス"/api"を登録
# 実際のアクセスパスは"/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]  
> ルーティングパス（モジュール名のプレフィックスを含む）は**大文字小文字を区別**します。登録時のモジュール名の大小文字がそのまま実際のパスになります：モジュール名が`Test`の場合は`/api`を登録すると実際のパスは`/Test/api`となり、`/test/api`にアクセスすると404エラーになります。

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

ルートルート`/`はErisPulseブランドページを表示し、ダッシュボードの可用性を自動的に検出し、エントリーボタンを追加します。

## ホームエントリ

ルーティングマネージャーは外部モジュールがルートルート`/`にクイックエントリーボタンを登録できるようにし、ユーザーがモジュールの管理ページにすばやくアクセスできるようにします。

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

# 国際化対応の登録（プロジェクトのi18n辞書形式）
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "私のパネル"},
    url="/mymodule/admin",
)
```

**パラメータの説明：**

| パラメータ | 型 | 説明 | 必須 |
|------|------|------|------|
| `name` | `str` / `dict` | ボタンの表示テキスト；`{"i18n": "key", "default": "テキスト"}`の辞書を渡すと国際化を使用 | はい |
| `url` | `str` | ボタンのリンク先 | はい |
| `icon_svg` | `str` | オプションのSVGアイコンマーク | いいえ |

### ダッシュボードの自動登録

`sdk.Dashboard`が利用可能であることを検出すると、ルーティングマネージャーはダッシュボードボタンをエントリーリストの先頭に自動的に追加し、手動で登録する必要がありません。

## ライフサイクル統合

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("server.start")
async def on_server_start(event):
    print(f"サーバーが起動しました: {event['data']['base_url']}")

@lifecycle.on("server.stop")
async def on_server_stop(event):
    print("サーバーが停止中です...")
```

## 要求オブジェクトの高度な属性

`HttpRequest`は`method` / `query` / `headers` / `json` / `body`の基本面に加え、
認証ミドルウェア、切断感知長時間タスクでよく使用される高度な機能を透出します：

| 属性 / メソッド | 説明 |
|-------------|------|
| `request.session` | セッションdict（セッションミドルウェアが必要）、リクエスト間で保持 |
| `request.auth` | 認証情報（認証ミドルウェアが書き込む） |
| `request.user` | 現在のユーザーオブジェクト（認証ミドルウェアが書き込む） |
| `request.url_for(name, **params)` | リバースルーティング：ルート名からURLを生成 |
| `await request.is_disconnected()` | クライアントが切断されているかどうか（SSE / 長時間タスクのループ終了用） |
| `request.raw` | 下層のStarlette要求オブジェクト（エスケープハッチ、下節の互換性説明を参照） |

## エスケープハッチ：router.app と原生レスポンス

`router.app`は下層のFastAPIアプリケーションインスタンスを直接公開します（遅延作成、最初のアクセス時にウェブスタックをロードし、コアルーティングを登録）、デコレータ表現ではカバーできない状況をカバーするためのもの—サブアプリのマウント、グローバルミドルウェア、現在のウェブエコシステムへの接続：

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # FastAPI/Starletteの原生機能に依存
```

> [!WARNING]  
> **互換性の境界**：`router.app`とハンドラが直接原生`fastapi.Response`を返すことはエスケープハッチであり、安定した契約ではない—得られるのは現在のウェブスタック（FastAPI/Starlette）のインスタンス/レスポンスである。フレームワークが後で下層のウェブ実装を移行した場合、`app`の内部構造（ミドルウェアの順序、Starlette特有のAPI）や原生レスポンス構造に依存するコードは**破壊的な変更**に遭遇する。優先的に`@router.http` / `HttpRequest`と独自のレスポンスクラス（`JsonResponse` / `TextResponse`など）の抽象層を使用し、`app`と原生レスポンスの使用は適切な場面に限定し、モジュールの独立したアダプタ層に依存を収束させる—移行時に変更箇所を最小限に抑える。

## 最適実践

1. **優先的に抽象型を使用する**：`HttpRequest` / `WebSocketConnection`と独自のレスポンスクラス（`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`）を使用し、下層フレームワークへのハード依存を避ける
2. **自動注入を使用する**：ハンドラの最初の引数を`request`または`req`とし、型注釈なしで`HttpRequest`を取得できる
3. **単一パラメータ形態を優先する**：モジュールのロードコンテキストでは優先的に単一パラメータ形態（自動的に名前空間に帰属）を使用；モジュール間/ツールコードの登録時には明示的にモジュール名を渡す
4. **ルーティンググループを使用する**：同一モジュールの複数のルーティングは`group()`で整理する
5. **セキュリティを考慮する**：敏感な操作には認証メカニズムとセキュリティヘッダーを実装する
6. **適切なレート制限を設定する**：高頻度のインターフェースにはレート制限を設定する
7. **ライフサイクルフックを使用する**：`@ws.on_disconnect` / `@ws.on_error`でWebSocketの異常を処理し、手動のtry/catchを避ける
8. **エスケープハッチの使用を限定する**：`router.app` / `request.raw` / 原生レスポンスの透過は抽象層で表現できない場合に使用し、依存を単一箇所に収束させ、フレームワークの下層移行時の適応範囲を最小限に抑える

## 関連ドキュメント

- [ネットワーククライアント](client.md) - 内部リクエストクライアントを使用してリクエストを送信
- [モジュール開発ガイド](../developer-guide/modules/getting-started.md) - モジュールルーティング登録の理解
- [最適実践](../developer-guide/modules/best-practices.md) - ルーティングの使用に関する提案