# アダプターの基本概念

> [!TIP]
> **この記事を読むべきタイミング**：アダプター開発経路内では必読（BaseAdapter / SendDSL / ライフサイクルなどの全メカニズムの説明）。初心者向けは先に [アダプター開発入門](getting-started.md) を読んで、"なぜこう書くのか"という疑問が生じたときに本記事に戻って確認。

この記事は、アダプターの実行メカニズムについて説明します：AdapterManager がどのようにアダプターを登録・イベントを配信するか、`BaseAdapter` が初期化時に何をするか、設定と複数アカウントの宣言方法は？アダプターを開発する際に「なぜこう書くのか」の疑問が生じたときは、ここを参照してください。

## アダプターのアーキテクチャ

### コンポーネントの関係

```
正方向転換（受信方向）                           反方向転換（送信方向）
─────────────────                           ─────────────────
                                             
┌──────────────────┐                        ┌──────────────────┐
│ プラットフォームの原生イベント     │                        │ モジュールが構築するメッセージ     │
└────────┬─────────┘                        └────────┬─────────┘
         │                                           │
         ↓                                           ↓
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│                  │   │  アダプター (MyAdapter) │   │ Send.Raw_ob12()  │
│  Converter       │   │ ┌──────────────┐ │   │ (反方向転換のエントリポイント)   │
│  (イベント変換器)    │──→│ │              │ │   │                  │
│                  │   │ │              │ │   │                  │
└──────────────────┘   │ └──────────────┘ │   └────────┬─────────┘
                       └──────────────────┘            │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ プラットフォーム API 呼び出し    │
                       │ OneBot12 標準イベント │    └────────┬─────────┘
                       └────────┬─────────┘             │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ 標準レスポンス形式     │
                       │ イベントシステム         │    └──────────────────┘
                       └────────┬─────────┘
                                │
                                ↓
                       ┌──────────────────┐
                       │ モジュール (イベント処理)  │
                       └──────────────────┘
```

**コアの対称性**：
- **正方向転換**（Converter）：プラットフォームの原生イベント → OneBot12 標準イベント、元データは `{platform}_raw` に保持
- **反方向転換**（Raw_ob12）：OneBot12 メッセージセグメント → プラットフォーム API 呼び出し、返却は標準レスポンス形式

## AdapterManager アダプター管理器

`AdapterManager` は ErisPulse アダプター システムのコアコンポーネントで、すべてのプラットフォームアダプターの登録、起動、停止、イベント配信を管理します。

### コア機能

- **アダプターの登録**：複数のプラットフォームアダプターを登録・管理
- **ライフサイクル管理**：アダプターの起動と停止を制御
- **イベント配信**：OneBot12 標準イベントとプラットフォーム原生イベントを配信
- **設定管理**：アダプターの有効/無効状態を管理
- **ミドルウェアサポート**：OneBot12 イベントミドルウェアをサポート

### 基本的な使用法

```python
from ErisPulse import sdk

# アダプターの登録（通常は Loader が自動的に行います）
sdk.adapter.register("myplatform", MyPlatformAdapter)

# すべてのアダプターの起動
await sdk.adapter.startup()

# 指定されたアダプターの起動
await sdk.adapter.startup(["myplatform"])
# すべてのアダプターの起動
await sdk.adapter.startup()

# アダプターのインスタンスを取得
my_adapter = sdk.adapter.get("myplatform")
# または属性アクセス
my_adapter = sdk.adapter.myplatform

# すべてのアダプターの停止
await sdk.adapter.shutdown()
```

### 起動と停止

#### アダプターの起動

```python
# すべての登録済みアダプターを起動
await sdk.adapter.startup()

# 指定されたプラットフォームを起動
await sdk.adapter.startup(["platform1", "platform2"])
```

**起動の流れ**：

1. `adapter.start` ライフサイクルイベントを送信
2. `adapter.status.change` イベントを送信（starting）
3. 各アダプターを並行して起動
4. 起動に失敗した場合は自動的に再試行（指数バックオフ戦略）
5. 起動に成功したら `adapter.status.change` イベントを送信（started）

**再試行メカニズム**：

- 最初の4回の再試行：60秒、10分、30分、60分
- 5回目以降：3時間固定間隔

#### アダプターの停止

```python
# すべてのアダプターを停止
await sdk.adapter.shutdown()
```

**停止の流れ**：

1. `adapter.stop` ライフサイクルイベントを送信
2. すべてのアダプターの `shutdown()` メソッドを呼び出す
3. ルーティングサーバーを停止
4. イベントハンドラをクリア
5. `adapter.stopped` ライフサイクルイベントを送信

### 設定管理

#### プラットフォームの状態を確認

```python
# プラットフォームが登録されているか確認
exists = sdk.adapter.exists("myplatform")

# プラットフォームが有効かどうか確認
enabled = sdk.adapter.is_enabled("myplatform")

# in 操作子を使用
if "myplatform" in sdk.adapter:
    print("プラットフォームは存在し、有効です")
```

#### プラットフォームのリスト

```python
# すべての登録済みプラットフォームをリスト
platforms = sdk.adapter.list_registered()

# すべてのプラットフォームとその状態をリスト
status_dict = sdk.adapter.list_items()
# 戻り値: {"platform1": true, "platform2": false, ...}

# 有効なプラットフォームのリストを取得
enabled_platforms = [p for p, enabled in status_dict.items() if enabled]
```

### イベントのリッスナー

#### OneBot12 標準イベント

```python
from ErisPulse import sdk

# すべてのプラットフォームの標準メッセージイベントをリッスン
@sdk.adapter.on("message")
async def handle_message(data):
    print(f"OneBot12 メッセージを受け取りました: {data}")

# 特定のプラットフォームの標準メッセージイベントをリッスン
@sdk.adapter.on("message", platform="myplatform")
async def handle_platform_message(data):
    print(f"myplatform メッセージを受け取りました: {data}")

# すべてのイベントをリッスン
@sdk.adapter.on("*")
async def handle_any_event(data):
    print(f"イベントを受け取りました: {data.get('type')}")
```

#### プラットフォームの原生イベント

```python
# 特定のプラットフォームの原生イベントをリッスン
@sdk.adapter.on("raw_event_type", raw=True, platform="myplatform")
async def handle_raw_event(data):
    print(f"原生イベントを受け取りました: {data}")

# すべてのプラットフォームの原生イベントをリッスン（ワイルドカード）
@sdk.adapter.on("*", raw=True)
async def handle_all_raw_events(data):
    print(f"原生イベントを受け取りました: {data}")
```

#### イベント配信メカニズム

`adapter.emit(event_data)` を呼び出すと：

1. **ミドルウェア処理**：まずすべての OneBot12 ミドルウェアを実行
2. **標準イベント配信**：マッチする OneBot12 イベントハンドラに配信
3. **原生イベント配信**：元データがあれば、原生イベントハンドラに配信

**マッチルール**：

- 精密マッチ：`@sdk.adapter.on("message")` は `message` イベントのみマッチ
- ワイルドカード：`@sdk.adapter.on("*")` はすべてのイベントにマッチ
- プラットフォームフィルタ：`platform="myplatform"` は指定されたプラットフォームのイベントのみ配信

### ミドルウェア

#### ミドルウェアの追加

```python
@sdk.adapter.middleware
async def logging_middleware(data):
    """ログ記録ミドルウェア"""
    print(f"イベントを処理します: {data.get('type')}")
    return data  # 必ずデータを返す

@sdk.adapter.middleware
async def filter_middleware(data):
    """イベントフィルタミドルウェア"""
    # 不要なイベントをフィルタ
    if data.get("type") == "notice":
        return None  # None を返すとミドルウェアチェーンはその値を無視し、元のデータをそのまま伝播
    return data  # 必ずデータを返すことで伝播を続ける
```

#### ミドルウェアの返却契約

| 返却値 | 機能 |
|--------|------|
| `dict` | イベントペイロードを上書き（後続のハンドラは変更後のイベントを受け取る） |
| `None` | 通す、ペイロードは変更なし（WARNING ログが出力されるが、明示的に `return data` を推奨） |
| `False` | **拒否**：イベントは破棄され、ハンドラには一切の副作用が発生しない |

拒否はファイアウォール、リクエスト制限、ブラックリストなど「イベントレベルで直接破棄」する場面に適しています（以前は高優先度のイベントハンドラで回避するしかありませんでした）。拒否した場合、フレームワークは TRACE ログを出力し、`adapter.event.blocked` ライフサイクルフックをトリガー（`middleware` ミドルウェア名、完全な `event`、`platform` / `event_type` / `detail_type` を含む）し、イベントがなぜレスポンスされなかったかを調査しやすくなります：

```python
@sdk.adapter.middleware
async def rate_limit_middleware(data):
    """リクエスト制限ミドルウェア"""
    if _is_rate_limited(data):
        return False  # 拒否：イベントは破棄
    data["rate_marked"] = True
    return data

@sdk.lifecycle.on("adapter.event.blocked")
async def on_event_blocked(data):
    print(f"イベントは {data['middleware']} によって拒否されました: {data['event_type']}")
```

#### ミドルウェアの実行順序

ミドルウェアは登録順に実行され、後から登録されたミドルウェアが先に実行されます。

> **注意**：ミドルウェアが `None` を返した場合（たとえば `return data` を忘れている場合）、フレームワークはその返り値を無視して元のデータをそのまま伝播し、WARNING レベルのログを出力します。これにより、個々のミドルウェアのミスがイベントチェーン全体の中断を引き起こすことはありません。

```python
# 登録順
sdk.adapter.middleware(middleware1)  # 最後に実行
sdk.adapter.middleware(middleware2)  # 中間に実行
sdk.adapter.middleware(middleware3)  # 最初に実行

# 実行順序：middleware3 -> middleware2 -> middleware1
```

### アダプターインスタンスの取得

#### get() メソッド

```python
adapter = sdk.adapter.get("myplatform")
if adapter:
    await adapter.Send.To("user", "123").Text("Hello")
```

#### 属性アクセス

```python
# 属性名でアクセス（大文字小文字を区別しない）
adapter = sdk.adapter.myplatform
await adapter.Send.To("user", "123").Text("Hello")
```

## BaseAdapter 基底クラス

### 基本構造

```python
from dataclasses import dataclass, field
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BotAccountConfig

@dataclass
class MyConfig(BaseConfig):
    """アダプターの設定（宣言後、フレームワークが自動的に管理）"""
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
    ConfigClass = MyConfig  # 設定クラスを宣言
    
    # __init__ をオーバーライドする必要はありません。フレームワークが自動的に処理します：
    # - self.sdk, self.logger
    # - self.cfg（型安全な設定インスタンス、リアルタイムで読み取り）
    # - self.Send, self.Request
    
    async def start(self):
        """アダプターを起動する（必須実装）"""
        cfg = self.cfg  # 自動的にロードされる型安全な設定
        pass
    
    async def shutdown(self):
        """アダプターを停止する（必須実装）"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """プラットフォームの API を呼び出す（必須実装）"""
        pass
```

### 設定管理

フレームワークは宣言的な設定管理を提供し、dataclass を使って設定構造を定義し、フレームワークが自動的にロード、検証、テンプレート生成を処理します。

#### 単一アカウントの設定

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
        "description": {"i18n": "telegram.proxy", "default": "プロキシアドレス"},
        "ui": {"widget": "text", "group": "advanced", "order": 10},
    })

class TelegramAdapter(BaseAdapter):
    ConfigClass = TelegramConfig
    
    async def start(self):
        cfg = self.cfg  # 型安全、リアルタイムで読み取り
        if not cfg.token:
            raise ValueError("Token が設定されていません")
        await self._connect(cfg.token, proxy=cfg.proxy)
```

#### 複数アカウントの設定

`BotAccountConfig` 基底クラスは `enabled` と `name` フィールドを提供します。ほとんどのアダプターはプラットフォームプロトコルやログイン応答から `bot_id` を自動的に取得できます。イベント変換時にアカウント設定に注入されます。

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

# 多くのアダプターでは、bot_id は実行時に自動的に取得され、設定に必要ありません
@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Token"},
        "required": True,
    })

# ログイン時に bot_id を取得できない場合、ユーザーに設定を入力させることができます
@dataclass
class YunhuBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={
        "description": {"i18n": "yunhu.bot_id", "default": "ロボットID"},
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

フィールドの metadata は TOML 注釈の生成と WebUI フォームのレンダリングに役立ちます：

```python
metadata = {
    "description": str | dict,  # フィールドの説明（i18n をサポート）
    "required": bool,         # 必須フィールド（検証 + WebUI 必須マーク）
    "secret": bool,           # 机密情報かどうか（WebUI では *** に表示、ログでは脱敏）
    "example": bool,          # ファイルに書き込まないフラグ：config.toml には含まれず、config.full.example にのみ含まれる；
                              # schema に "example": true が付くと、CLI 設定ウィザードはデフォルトでスキップされる；
                              # ユーザーが手動で設定した場合は通常永続化される
    "min": number, "max": number,  # 数値の範囲検証
    "ui": {                   # WebUI コントロール設定（旧名 "webui" も互換）
        "widget": str,        # コントロールタイプ: "text" | "switch" | "select" | "number" | "password"
        "group": str,         # グループ: "basic" | "advanced" | "connection" 等
        "order": int,         # ソートの重み（小さいほど先に表示）
        "options": list,      # select コントロールの選択肢 [{label, value}]、label は i18n をサポート
        "placeholder": str | dict,  # 入力欄のプレースホルダー（i18n をサポート）
    },
    "extra": dict,            # 余分な拡張フィールド（schema に透かし）
}
```

すべてのユーザーが見られるテキストフィールドは i18n をサポートし、`{"i18n": "key", "default": "テキスト"}` の形式で統一されます。
純粋な文字列はそのまま透かし（後方互換）。サポートされる i18n フィールド：

| フィールド | 位置 | 説明 |
|------|------|------|
| `description` | field metadata | フィールドの説明 |
| `options[].label` | `ui.options` | select コントロールの選択肢のラベル |
| `placeholder` | `ui.placeholder` | 入力欄のプレースホルダー |
| `group_labels` | `_schema_meta` | グループの表示名（ダッシュボードのセクションタイトル） |

i18n を使用する場合、翻訳キーを i18n システムに事前に登録する必要があります（[i18n ドキュメント](../../advanced/i18n.md#設定フィールド多言語)を参照）。

**description / placeholder / options label** の例：

```python
token: str = field(
    default="",
    metadata={
        "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
        "ui": {
            "widget": "text",
            "placeholder": {"i18n": "my_adapter.token.ph", "default": "Token を入力してください"},
        },
    },
)
mode: str = field(
    default="a",
    metadata={
        "description": {"i18n": "my_adapter.mode", "default": "モード"},
        "ui": {
            "widget": "select",
            "options": [
                {"label": {"i18n": "my_adapter.mode.a", "default": "オプションA"}, "value": "a"},
                {"label": "純粋な文字列のラベル", "value": "b"},  # 純粋な文字列はそのまま透かし
            ],
        },
    },
)
```

**group_labels** の例（設定クラスの定義後に宣言）：

```python
MyConfig._schema_meta = {
    "group_labels": {
        "basic": {"i18n": "my_adapter.group.basic", "default": "基本設定"},
        "advanced": {"i18n": "my_adapter.group.advanced", "default": "高度設定"},
    }
}
```

フレームワークの `resolve_config_schema()` は現在の言語に応じて上記のすべてのフィールドの i18n キーを自動的に解決します；
`get_config_schema()` は i18n ディクショナリをそのまま透かし、フロントエンドが独自に解決します。

#### docstring から自動生成されるフィールド説明（v2.8.0+）

metadata に `description` を宣言していないフィールドは、フレームワークが設定クラスの docstring からフィールド説明を自動的に抽出してバックアップとして使用し、2 つの一般的なスタイル（混在可）をサポートします：

```python
@dataclass
class MyConfig(BaseConfig):
    """
    MyAdapter 配置

    :ivar endpoint: プラットフォーム API アドレス        # reST スタイル
    :ivar timeout: リクエストのタイムアウト秒数
    """

    endpoint: str = "https://api.example.com"   # metadata description がない → 注釈/説明は docstring から取得
    timeout: int = 30

    # Google スタイルもサポート（Attributes: 段）：
    # Attributes:
    #     endpoint: プラットフォーム API アドレス
```

優先度は：**metadata description > docstring フィールド説明 > 空**。
i18n ディクショナリ形式の description は影響を受けません（常に優先）。

#### 嵌套設定（v2.8.0+）

フィールドの型がネストされた dataclass の場合、フレームワークは再帰的に処理します：schema は `"type": "table"` + `"fields"` サブツリーで保持（WebUI は折りたたみ可能なネストされたグループとしてレンダリング）、TOML テンプレートは `[サブテーブル]` セクションとしてレンダリングされ、デフォルト値/埋め込み/検証/i18n 解析は再帰的に有効になります。

```python
@dataclass
class RetryConfig(BaseConfig):
    """リトライ戦略

    :ivar max_retries: 最大リトライ回数
    """
    max_retries: int = 3
    backoff: float = 0.5

@dataclass
class MyConfig(BaseConfig):
    """MyAdapter 配置"""
    endpoint: str = "https://api.example.com"
    retry: RetryConfig = field(default_factory=RetryConfig)   # 嵌套設定セグメント
```

生成される TOML テンプレート：

```toml
endpoint = "https://api.example.com"

[retry]
# 最大リトライ回数
max_retries = 3
backoff = 0.5
```

> 嵌套型は直接型注釈を使用することを推奨します；文字列注釈（遅延評価の場面）は、型が配置クラスのモジュール全体、`__qualname__` 外側のクラス名前空間、またはクラス属性から名前で解決できることを保証する必要があります。

#### ファイルに書き込まれない example フィールド（v2.8.0+）

```python
gc_interval: int = field(default=300, metadata={"example": True})
```

`example: True` を持つフィールド：

- `config.toml` に書き込まれない（アダプター/モジュールの設定テンプレートとデフォルト値は除外され、実行時はコードのデフォルト値を使用）
- `config.full.example` にのみレンダリングされる（ユーザーが手動で `config.toml` にコピーするため）
- schema には `"example": true` が付く（パネルは表示戦略を独自に決定）、CLI 設定ウィザードはデフォルトでスキップ
- ユーザーがこのキーを手動で設定した後は、通常永続化され、通常のホットアップデート（ユーザーの明示的な意図が優先）

`_schema_meta` はクラスレベルのメタデータ（フィールドではない）です。dataclass のクラス本体内で宣言する場合は、`ClassVar` 注釈を付ける必要があります（`_schema_meta: ClassVar[dict] = {...}`）、そうでなければ dataclass は普通のフィールドとして扱われます。フレームワークはアンダースコアで始まるフィールドをすべて防御的に除外しています（すべての schema / テンプレート / デフォルト値 / 検証出力に含まれません）、それでも明示的に宣言することを推奨します。

### 宣言的な翻訳キー（v2.7.0+）

アダプターは `ConfigClass` を宣言するように、`I18nClass` というネストされたクラスを使って翻訳キーを一括宣言することもできます。フレームワークは `__init__` 階段（設定テンプレート生成の前）にすべての宣言された翻訳キーを自動的に登録し、設定説明で参照される i18n キーがテンプレート生成時に利用可能になることを保証します。

```python
from ErisPulse.Core.Bases import BaseAdapter, BaseI18n, I18nKey

class MyAdapter(BaseAdapter):
    class I18nClass(BaseI18n):
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API アドレス",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
        token: I18nKey = I18nKey(
            default="Platform Token",
            zh_CN="プラットフォーム Token",
            zh_TW="平台權杖",
            en="Platform Token",
            ja="プラットフォームトークン",
            ru="Токен платформы",
        )
```

> ``I18nKey.default`` は**言語に依存しないバックアップのテキスト**で、どの言語にも登録されません。翻訳を有効にするには、少なくとも1つの言語パラメータを明示的に渡す必要があります。

詳細な使い方（キーのパスルール、明示的な key パラメータなど）は [i18n ドキュメント](../../advanced/i18n.md#推奨書き方-through-i18nclass-宣言翻訳キー-v270) を参照してください。

### 宣言的なイベント拡張メソッド（v2.7.0+）

アダプターは `EventMixin` を使ってプラットフォーム固有のイベント拡張メソッドを一括宣言し、フレームワークが自動的に現在のプラットフォームに登録します。

```python
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    class EventMixin:
        def get_chat_name(self):
            """チャット名を取得"""
            return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

        def is_official_message(self):
            """公式メッセージかどうか判定"""
            raw = self.get("myplatform_raw", {})
            return raw.get("sender", {}).get("is_official", False)
```

登録後、イベントオブジェクトはこれらのメソッドを直接呼び出すことができます：

```python
@message.on_group_message()
async def handler(event):
    if event.is_official_message():
        chat_name = event.get_chat_name()
        await event.reply(f"[{chat_name}] 公式メッセージを受け取りました")
```

> アダプターのイベント拡張メソッドは自身のプラットフォーム（``self._platform``）に登録されます。
> モジュールがプラットフォーム間のイベント拡張を使用する場合は、既存の ``register_event_mixin()`` API を使用してください。

#### アカウントの解決

アダプターが `call_api` を実装する際、アカウント識別子を具体的なアカウント設定に解決する必要があります。フレームワークはアカウントのバインディング（`Using()` またはイベントチェーンの自動バインディングの結果）を `account_id` として `call_api` に標準フィールドとして渡し、アダプターの実際の消費方法に応じて自動的に適応します——3つの消費形態からいずれかを選択できます。フレームワークはサインチャネル名と関数本体の定数を検出することで、パラメータの位置に依存せず、サインチャネル名と関数本体の定数を検出します。

```python
# 形態一（推奨）：サインチャネル名を宣言
async def call_api(self, endpoint: str, account_id: str | None = None, **params):
    name, account = self._resolve_account(account_id)
    # name: アカウント名, account: 設定インスタンス

# 形態二（存量互換）：旧名 _account_id、フレームワークが account_id を旧名に書き換えて渡す
async def call_api(self, endpoint: str, _account_id: str | None = None, **params):
    name, account = self._resolve_account(_account_id)

# 形態三：関数本体内から params から取得（定数検出で識別される）
async def call_api(self, endpoint: str, **params):
    account_id = params.pop("account_id", None)
    name, account = self._resolve_account(account_id)
```

> アダプターがアカウントフィールドを消費しない場合、フレームワークはそのフィールドを削除し（プラットフォームパラメータに漏れることを防ぐ）一次 WARNING を出力します。単一アカウントのアダプターは消費しなくてもよい（解析は最初の有効なアカウントに回帰）。

解析戦略：アカウント名マッチ → `bot_id` フィールドマッチ → 他の str フィールドマッチ → 最初の有効なアカウント。

**実行時識別と永続化**（2.12+）：アダプターは接続確立時 / イベント到着時に `self.update_bot_id(account_name, bot_id)` を呼び出すことで、フレームワークは bot_id → アカウント登録表を維持し（解析チェーンの第一優先順位）、値が変化したときに `accounts.<アカウント名>.bot_id` を設定ストアに書き込む：再起動後にアカウントインスタンスが再構築され、bot_id が付与され、第二アカウントなどの解析はイベントのアクティブな回帰に依存しなくなる（再起動時のウィンドウを排除）。

#### 設定のホットアップデート

サブクラスは `on_config_update()` をオーバーライドして設定の変更に反応できます：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def on_config_update(self, old_config, new_config):
        if old_config.token != new_config.token:
            self.logger.info("Token が更新されました、再接続します")
```

### 初期化プロセス

フレームワークは `BaseAdapter.__init__(self, sdk=None)` で自動的に以下の作業を完了します：

1. **SDK リファレンス**：`self.sdk`、`self.logger` を設定
2. **Send/Request ファクトリ**：`self.Send` と `self.Request` を作成
3. **設定テンプレート**：`ConfigClass` を宣言した場合、自動的にデフォルト設定テンプレートを生成（初回）
4. **アカウントテンプレート**：`AccountConfigClass` を宣言した場合、自動的にデフォルトアカウントテンプレートを生成（初回）
5. **EventMixin 登録**：`EventMixin` を宣言した場合、`AdapterManager` がプラットフォーム名を注入した後に自動的に登録

設定は `self.cfg` / `self.accounts` でリアルタイムに読み取る（毎回アクセスするたびに設定ストアから最新値を読み取る）。`self.config` は `self.cfg` の互換エイリアスとして引き続き使用できます。

ほとんどのアダプターは `__init__` をオーバーライドする必要はありません。独自の初期化が必要な場合：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # sdk を渡す
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

## Send メッセージ送信 DSL

### 継承関係

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        """Send 嵌套クラス、BaseAdapter.Send から継承"""
        pass
```

### 利用可能な属性

`Send` クラスは呼び出し時に自動的に以下の属性を設定します：

| 属性 | 説明 | 設定方法 |
|-----|------|---------|
| `_target_id` | 目標ID | `To(id)` または `To(type, id)` |
| `_target_type` | 目標タイプ | `To(type, id)` |
| `_target_to` | 簡略化された目標ID | `To(id)` |
| `_account_id` | 送信アカウントID | `Using(account_id)` |
| `_adapter` | アダプターインスタンス | 自動設定 |
| `_at_user_ids` | @ユーザーIDリスト | `At(user_id)` |
| `_reply_message_id` | 返信メッセージID | `Reply(message_id)` |
| `_at_all` | @全員かどうか | `AtAll()` |

> **推奨**：`self.send_context` 属性を使って `target_type`、`target_id`、`account_id` を一括して取得する方が明確です。

### フレームワーク補助メソッド

| メソッド/属性 | 説明 |
|-----------|------|
| `self._apply_modifiers(message)` | At/AtAll/Reply 修飾子の状態をメッセージセグメントリストにマージ |
| `self.send_context` | `{target_type, target_id, account_id}` の辞書を返す；`account_id` が明示的に指定されていない場合、イベント配信チェーンのトリガーアカウントをデフォルトとして返す |

### 基本メソッド

アダプターは `Raw_ob12` を実装するだけで、標準メソッド（Text/Image/Voice/Video/File）は `SendDSL` 基底クラスから継承され、デフォルトで `Raw_ob12` に委譲されます：

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """必須実装：OneBot12 メッセージセグメント → プラットフォーム API"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    # Text/Image/Voice/Video/File は基底クラスから継承され、Raw_ob12 に自動的に委譲されるため、
    # 重複実装する必要はない。プラットフォーム固有のロジックが必要な場合は、個別メソッドをオーバーライドする：
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### チェーン式修飾メソッド

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self
```

## イベント変換器

### 変換フロー

```
プラットフォームの原生イベント
    ↓
Converter.convert()
    ↓
OneBot12 標準イベント
```

### 必須フィールド

変換後のイベントは以下のフィールドを含む必要があります：

```python
{
    "id": "イベントの唯一識別子",          # 同一アカウントで再送信する同一イベントは同じ id でなければなりません（フレームワークが重複を防ぐため）
    "time": 1234567890,           # 10桁の Unix タイムスタンプ
    "type": "message/notice/request/meta",
    "detail_type": "イベントの詳細タイプ",
    "platform": "プラットフォーム名",
    "message_id": "メッセージID",        # メッセージ系イベントは必須
    "self": {
        "platform": "プラットフォーム名",
        "user_id": "ロボットID"     # bot_id と一致する必要があります
    },
    "{platform}_raw": {...},       # 原始データ（必須）
    "{platform}_raw_type": "..."    # 原始型（必須）
}
```

> イベント `id` はアカウント次元で保持する必要があります：同一アカウントで再送信する同一イベントは同じ `id` を保持し、異なるアカウントが同じグループ/会話で同じメッセージを受け取る場合、`id` は異なっていなければなりません（たとえば `f"{self.user_id}:{post_type}:{message_id}"` のように）。

### 複数アカウントの重複受信（フレームワークが注入するフィールド）

複数アカウントのアダプターが複数のアカウントで同じグループ/会話に存在する場合、同一物理メッセージは各アカウントを通って順次到着します。フレームワークは `ErisPulse.framework.cross_account_policy != "off"` の場合、自動的に内容ベースの関連付け（同プラットフォーム + 同会話 + 同送信者 + 同 `alt_message` が短い時間内に一致する）を行い、アダプターは関与する必要はありません：

- `mark`：後続のコピーは `multi_receipt` フィールドを `{"event_id": 初回受理イベントid, "self_id": 初回受理アカウント}` として注入し、そのまま配信され、モジュールはこのフィールドを読み取って裁決します
- `drop`：後続のコピーは配信の入口で直接破棄されます
- **@メンション優遇**：`message` セグメントのメンションターゲットが受信アカウント自身のアイデンティティ（`self.user_id` / `self.account_id`）に一致するコピーは、`mark` / `drop` から除外されます——メンションされたアカウントは必ず自分のイベントを受け取り、`drop` は誤って @ 駆動のマルチアカウントモジュールを破棄しません；@ メッセージは複数アカウントでそれぞれ1回配信される可能性があり、@ 駆動のモジュールは `on_at_message` 条件で1回だけ応答します

#### 会話アカウントのバインディング（正確な所有権宣言）

内容ベースの関連付けはヒューリスティックな判定（先着順）に頼っています。**正確な会話所有権を宣言する必要がある場合**、`ErisPulse.framework.session_accounts` 設定を使って会話を特定のアカウントにバインドします：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"   # 推奨のプレフィックスキー：会話タイプ:会話ID → 所属アカウント bot_id
"643319481" = "1325859446"         # ノーマルキーの互換書き方：この会話IDの全ての会話タイプにバインド

```

> プレフィックスキーは同数値の異種会話（グループ `group:123` とプライベート `user:123`）を互いに影響させません；ノーマルキーは互換書き方で、バインドされた会話IDのグループチャットとプライベートチャットを一括してバインドします。

- バインドは `cross_account_policy` とは別に有効になります（設定バインドは該当会話の重複排除を有効にします）：所属アカウントのイベントは通常通り配信され、他のアカウントのコピーは配信の入口で破棄されます
- **@メンション優遇**も同様に有効です：メンションされた非所属アカウントのコピーは配信されます
- バインドは設定をリアルタイムで読み込み、ホットアップデートで有効になります；バインドが設定されていない会話は影響を受けません
- 「1つの会話に複数のアカウントが1つのアカウントに反応させたい」ような展開に適しています：内容ベースの関連付けよりも正確で、3秒のウィンドウと内容比較のヒューリスティックな誤差がありません

`multi_receipt` はフレームワークが注入するオプションフィールドで、アダプターの Converter は生成せず消費しません；ポリシーが `off` の場合、イベント構造は既存の契約と完全に一致します。

#### 3段階の重複排除メカニズムの役割分担

| メカニズム | 設定 | 拒否するもの | 判定根拠 |
|------|------|----------|----------|
| イベントの冪等性重複排除 | `ErisPulse.framework.event_dedupe`（デフォルト有効） | 同一イベントの再接続、再送信（同じ接続） | イベント `id` |
| 自己発信フィルタ | `ErisPulse.event.message.ignore_self`（デフォルト有効） | 受信アカウント自身のメッセージ（送信者 == 受信アカウント） | `self.user_id` vs `user_id` |
| 跨アカウント重複受理 | `ErisPulse.framework.cross_account_policy`（デフォルト `off`、`drop` 有効） | **同一物理メッセージが他のアカウントのコピー**——複数アカウントが同じグループにいる場合、bot Aが発言し、bot Bも1つのコピーを受け取ります（@がアカウント自身に命中したコピーは除外） | 内容ベースの関連（同プラットフォーム + 同会話 + 同送信者 + 同内容、短い時間ウィンドウ）、キーには self_id が含まれません |

**典型的なシナリオ——複数アカウントが同じグループで繰り返し発言**：bot Aが発言し、同じグループにいる他のアカウント（bot B）も1つのコピーを受け取り、繰り返しモジュールは同じ内容が2回表示されます。`cross_account_policy = "drop"` を有効にすると、他のアカウントのコピーは配信の入口で破棄され、どのモジュールも1回しか見ません。**例外：@メンションメッセージ**——メンションされたアカウントのコピーは常に配信されます（@駆動モジュールが応答するのに必要）、他のアカウントのコピーは重複排除されます。

`ignore_self` との意味は直交し、両方を組み合わせて表示回数を決定します：

| 組み合わせ | 繰り返しモジュールが bot A のメッセージを見る |
|------|--------------------------|
| `drop` + `ignore_self = true`（デフォルト） | 0 または 1 回（先に到着したコピーが bot A 自身の接続から `ignore_self` でブロックされた場合）——**2 回は決してない** |
| `drop` + `ignore_self = false` | 恒定して 1 回 |

> `ignore_self` の意味を「自身のすべてのアカウントを除外する」に拡張しないでください：この判定は受信イベントの `self.user_id` に依存します（バインディングが確立されていないウィンドウ期には失敗する可能性があります、上記の「実行時の識別と永続化」を参照）、跨アカウントの関連は内容ベースの判定であり、`self` 情報に依存しません；また「アカウントごとに受信する」は既存の跨アカウントログや同期モジュールの依存関係であり、意味を狭めるのは暗黙の破壊です。跨アカウントの重複排除は `cross_account_policy` に任せてください。

### 変換器の例

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """プラットフォームの原生イベントを OneBot12 標準形式に変換"""
        if not isinstance(raw_event, dict):
            return None
        
        # イベントIDの生成
        event_id = raw_event.get("event_id") or str(uuid.uuid4())
        
        # 時間スタンプの変換
        timestamp = raw_event.get("timestamp")
        if timestamp and timestamp > 10**12:
            timestamp = int(timestamp / 1000)
        else:
            timestamp = int(timestamp) if timestamp else int(time.time())
        
        # イベントタイプの変換
        event_type = self._convert_type(raw_event.get("type"))
        detail_type = self._convert_detail_type(raw_event)
        
        # 標準イベントの構築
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

## 接続管理

### start() の2つの正しい書き方

クライアントモードのアダプター（WebSocketクライアント、HTTPポーリングなど）は、`start()` で常駐接続ループを起動する必要があります。フレームワークは2つの書き方をサポートしていますが、**どちらか一方のみ選択してください**：

**書き方1：spawn-返却式（推奨）**——`spawn_client_loop()` を使ってループをプラットフォーム固有のバックグラウンドタスクとしてスケジュールし、`start()` は即座に返ります：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # ループタスクは self._platform に帰属するため、shutdown で自動的にキャンセルされる
        self.spawn_client_loop(self._connect_loop())
        # start はここで終了——"起動成功"とみなされ、接続失敗はループ内で再試行

    async def _connect_loop(self):
        while True:
            try:
                await self._connect_and_receive()   # 断線で例外が発生 → 下の退避
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)              # ループ内で再試行
```

**書き方2：常駐式**——`start()` でループを `await` し、返り値がなくなります：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        await self._connect_loop()   # 常駐で返り値がない；ループが例外を投げると start 失敗
```

2つの書き方の違いと共通点：

| | spawn-返却式 | 常駐式 |
|---|---|---|
| `start()` の返り時刻 | ループを起動した後即座に返る | 接続ループが終了/失敗した時（フレームワークが退避戦略で再試行） |
| 接続失敗処理 | ループ内で例外を捕まえて退避 | 例外を上に投げ、フレームワークの再試行チェーンに任せる |
| 適用場面 | 複数接続、ルーティング登録後に他のタスクを起動する必要がある場合 | "接続即起動"の意味を持つシンプルな実装 |

`spawn_client_loop(coro, *, name="client_loop")` は書き方1のスケジューリングエントリポイントです：タスクは `self._platform` に帰属して登録され、アダプターの `shutdown()` 時にフレームワークが自動的にキャンセルするため、タスクハンドルを自分で管理する必要はありません；ループ内で例外を捕まえなかった場合は、自動的にログに残されます（意図した断線再接続はループ内で捕まえてください）。

> **唯一の誤った書き方は混在すること**：spawn した後に同じループを `await` することは、`start()` が即座に返る意味を失い、タスクのキャンセル経路が予測不能になります。

### 接続モードの半完成基底クラス

前節の2つの書き方の他に、最も一般的な3つの接続モードに対してフレームワークは「半完成」の基底クラス（`ErisPulse.Core.Bases.adapter_patterns`、ルートパッケージから直接インポート可能）を提供しています：`start` / `shutdown` のライフサイクルの編排はすべて基底クラスが完了し、サブクラスは業務フックを実装するだけです。

#### PollingAdapter（HTTPポーリング型）

「クライアントが定期的にイベントを取得する」プラットフォーム（Telegram getUpdates型）に適しています。基底クラスはspawn-返却式で常駐ポーリングループを起動し、失敗した場合自動的に退避（基数1秒、上限60秒、成功後はゼロに戻る；定数 `POLLING_ADAPTER_BACKOFF_BASE_SECS` / `POLLING_ADAPTER_BACKOFF_MAX_SECS` は `Core/constants.py` で調整可能）：

```python
from ErisPulse import PollingAdapter

class MyAdapter(PollingAdapter):
    # ポーリング間隔はデフォルト5秒；ConfigClass に poll_interval フィールドを宣言した場合、設定値で上書き（ホットアップデート有効）
    poll_interval = 5.0

    async def fetch_events(self):
        """1件のプラットフォーム原生イベントを取得（基底クラスが退避を統一管理、try/except は不要）"""
        resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
        data = await resp.json()
        return data.get("result", [])

    def convert_one(self, raw):
        """1件の原生イベントをOneBot12に変換；Noneを返すとスキップ"""
        return self.converter.convert(raw)

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプターと同じ
```

最小実装面：`fetch_events` / `convert_one` / `call_api`。`start()` はループを起動して即座に返る；`shutdown()` はサブクラスで処理不要（ポーリングループは `owner` 归属で自動的にキャンセル）。

#### WebhookAdapter（HTTPコールバック型）

「プラットフォームがコールバックをプッシュする」プラットフォームに適しています。基底クラスの `start()` はフレームワークの router に受信ルートを登録（最終的なパス `/{プラットフォーム名}/webhook`、POSTメソッド）、登録は `owner_scope` に含まれる——アダプターのアンロード時に `owner` で自動的にクリーンアップされ、手動でアン登録する必要はない：

```python
from ErisPulse import WebhookAdapter

class MyAdapter(WebhookAdapter):
    def verify_request(self, request) -> bool:
        """オプションフック：コールバックの検証（デフォルトでは許可；Falseを返すと基底クラスが403で拒絶）"""
        cfg = self.cfg
        if not cfg.token:
            return True
        auth = request.headers.get("authorization", "")
        return auth == f"Bearer {cfg.token}"

    def convert(self, payload):
        """コールバックのペイロードをOneBot12に変換；Noneを返すとスキップ"""
        return self.converter.convert(payload)

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプターと同じ
```

最小実装面：`convert` / `call_api`（`verify_request` はオプション）。コールバックアドレスは `sdk.adapter.get_connection_info(platform)` で取得してプラットフォームのバックエンドに設定する；検証失敗のリクエストは403、ペイロード解析失敗は400、正常は `{"status": "ok"}` を返す。

#### AccountAdapter（アカウントごとに接続する型）

「各ロボットアカウントが個別に接続する」プラットフォーム（Telegram / Discord / Kook型、長接続でも長ポーリングでも）に適しています。有効なアカウントごとに1つの接続と1つの受信タスクがあります：

```python
from ErisPulse import AccountAdapter

class MyAdapter(AccountAdapter):
    def account_ready(self, account) -> bool:
        """オプションフック：アカウントが起動条件を満たしているか；Falseを返すとログに残してスキップ"""
        return bool(account.config.token)

    async def open_account(self, account):
        """アカウントごとに接続を確立：ログイン、bot_idの取得、オンライン通知。接続失敗は例外を投げる"""
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me["id"]))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        """接続上でイベントを受信する；接続が切断されたら返すか例外を投げる（再試行は書かない）"""
        while True:
            for raw in await self.call_api("/events", _account=account):
                event = self.converter.convert(raw)
                if event is not None:
                    await account.emit(event)

    async def close_account(self, account):
        """オプションフック：アカウントの終了処理（アカウントレベルの接続を閉じる）"""
        ...

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプターと同じ；_account_id は送信側の DSL から渡される
```

最小実装面：`open_account` / `run_account` / `call_api`（`account_ready` / `close_account` はオプション）。`start()` / `shutdown()` はサブクラスで実装不要。

基底クラスが処理する部分：

- **再接続**：`run_account` が返却または例外を投げた後、指数バックオフで `open_account` と `run_account` を再実行（基数1秒、上限60秒；接続が30秒以上保持された後は切断と見なし、バックオフはゼロに戻る；定数 `ACCOUNT_ADAPTER_RECONNECT_*` / `ACCOUNT_ADAPTER_STABLE_SECS`）
- **オンライン/オフライン通知**：アカウントのタスクが終了した後、`disconnect` を通知；`open_account` が失敗した再試行では通知しない
- **イベントの所属アカウント**：`account.emit(event)` はイベントの `platform`（アダプターが登録したプラットフォーム名を上書き）、`self`（`self.user_id` は `account.set_bot_id()` で登録した bot_id、`self.account_id` はアカウント名；イベントに既に `self` が含まれている場合は保持）。変換器は `self` を記入する必要がない
- **アカウントの状態**：`adapter.account_states()` は `{アカウント名: 状態}` を返し、状態は `connecting` / `online` / `reconnecting` / `offline` / `failed`（根パッケージからインポートされた `ACCOUNT_CONNECTING` などの定数に対応）

プラットフォーム自身のイベント（ロボットが発信したメッセージを含む）は変換器が元のイベントをそのまま送信し、どのイベントが反応するかはフレームワークの入口で `ErisPulse.event.message.ignore_self` によって統一判定される。プラットフォームがロボット自身のメッセージを送信しない場合、モジュールはそのようなイベントを受け取らない——ロボット自身のメッセージを監視するモジュールは、使用するプラットフォームがサポートしているか確認する必要がある。

#### 4つのモードの使い分け

| プラットフォームプロトコル | 継承 | フットスクリプト |
|---|---|---|
| プラットフォームが接続してくる（WebSocket サーバー） | `BaseAdapter` | `epsdk create adapter`（デフォルト ws-server） |
| 私が引っ張る（HTTP ポーリング） | `PollingAdapter` | `epsdk create adapter --template polling` |
| プラットフォームが送ってくる（HTTP コールバック） | `WebhookAdapter` | `epsdk create adapter --template webhook` |
| 各アカウントが個別に接続する（長接続 / 長ポーリング） | `AccountAdapter` | `epsdk create adapter --template account` |

完全な実行可能な例はリポジトリの `examples/example-adapter/`（ws-server）、`examples/example-adapter-polling/`、`examples/example-adapter-webhook/`、`examples/example-adapter-account/` を参照してください。

### WebSocket 接続

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """WebSocket ルートの登録"""
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler,
            auth_handler=self._auth_handler
        )
    
    async def _ws_handler(self, websocket):
        """WebSocket 接続ハンドラ"""
        self.connection = websocket
        
        try:
            while True:
                data = await websocket.receive_text()
                onebot_event = self.convert(data)
                if onebot_event:
                    await self.emit_event(onebot_event)
        except WebSocketDisconnect:
            self.logger.info("接続が切断されました")
        finally:
            self.connection = None
    
    async def _auth_handler(self, websocket) -> bool:
        """WebSocket 認証"""
        token = websocket.query_params.get("token")
        return token == "valid_token"
```

### WebHook 接続

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """WebHook ルートの登録"""
        router.register_http_route(
            module_name="myplatform",
            path="/webhook",
            handler=self._webhook_handler,
            methods=["POST"]
        )
    
    async def _webhook_handler(self, request):
        """WebHook リクエストハンドラ"""
        data = await request.json()
        onebot_event = self.convert(data)
        if onebot_event:
            await self.emit_event(onebot_event)
        return {"status": "ok"}
```

> 純粋にコールバック型のプラットフォームでは、上記の登録/認証/クリーンアップの編集を手動で書く必要はありません——代わりに [`WebhookAdapter` 半完成基底クラス](#连接模式半成品基类) を継承し、`convert`（`verify_request` をオーバーライドする場合も可）を実装するだけです。

> **ルート情報の照会**：アダプターが登録したルート（HTTP、WebSocket、SSE）は `sdk.adapter.get_connection_info(platform)` と `sdk.router.get_module_urls(module_name)` を使って完全な接続アドレス（`base_url` + パス）を照会できます。詳しくは [アダプター開発入門 - 接続情報とルート発見](getting-started.md#9-接続情報とルート発見) と [SSE サポート](getting-started.md#10-sse-server-sent-events-サポート) を参照してください。

## API 応答標準

フレームワークは `make_response()` と `make_error()` メソッドを使って標準化された応答を構築し、手動で応答辞書を構築する必要はありません。

### 成功応答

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

### 手動で応答を構築（旧版方式は互換性あり）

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

## 多アカウントサポート

### 宣言的設定（推奨）

`AccountConfigClass` を宣言して設定クラスを定義した後、フレームワークが自動的に多アカウントのロード、検証、テンプレート生成を管理します：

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
            self.logger.info(f"アカウント {name}: {account.bot_id} を起動します")
            await self._connect(name, account)
    
    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        name, account = self._resolve_account(account_id)
        # account.token, account.bot_id などのフィールドを使用
```

### アカウント設定ファイル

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

### 指定アカウントで送信

```python
# Using メソッドでアカウントを指定
my_adapter = adapter.get("myplatform")

# event["self"]["user_id"] を使って（推奨、最も汎用的）
await my_adapter.Send.Using(event["self"]["user_id"]).To("user", "123").Text("Hello")

# アカウント名を使って
await my_adapter.Send.Using("account1").To("user", "123").Text("Hello")
```

### イベントのアカウント識別子と Using の関係

フレームワークのイベント返信メカニズムは、イベントの `self` フィールドからアカウント識別子（`account_id` が優先、`user_id` がバックアップ）を抽出し、`Using` に注入します。アダプター開発者は、`Converter` が生成するアカウント識別子がアカウント設定と一致することを保証する必要があります（アカウント名や `bot_id` などのフィールド）。

**フレームワークの注入動作**：

```python
# フレームワークがアカウント識別子を抽出するロジック（account_id が優先、user_id がバックアップ）
account = self.get("self", {}).get("account_id", "") or self.get("self", {}).get("user_id", "")

# 識別子が空でない場合に Using を注入
if account:
    send_chain = send_chain.Using(account)
```

> **重要な点**：アダプターが1つの Bot 設定を使用しても、`Converter` がアカウント識別子を正しく設定している限り、フレームワークは `Using` に注入します。アダプターは、この識別子が `AccountConfigClass` のアカウント名や `bot_id` などのフィールドと一致することを保証する必要があります。識別子が空の場合、フレームワークは `Using` を注入せず、この場合、未指定アカウントとして扱い、最初の有効なアカウントに回帰します。

明示的に指定された `account_id` が解析できない場合、フレームワークは WARNING を記録し、最初の有効なアカウントに回帰します。WARNING に含まれる `platform` / `account_id` / `account` は、アカウントに属さないイベントのソースを特定するのに役立ちます。

**イベント配信チェーン内の自動バインディング**：イベントの処理チェーン内で送信メソッドを呼び出す際は、**明示的に `Using()` を呼ぶ必要はありません**——フレームワークはイベント配信の入口でトリガーアカウントの識別子をコンテキストに注入し、`Send` / `Api` / `Request` チェーンが明示的にアカウントを指定していない場合、このデフォルトアカウントをバインドします（明示的に `Using()` を指定した場合は常に優先）。タイマー / スタートタスクなどのイベントコンテキストがない場面では、デフォルトアカウントの意味が維持されます。イベントチェーン内の自動バインディングは ErisPulse **2.12+** が必要です。

> 事件 `self.user_id` / `self.account_id` 代位の产出契約は[イベント変換標準](../../standards/event-conversion.md)を参照してください。このフィールドが恒常的に存在することがアカウント解析回帰意味の前提です—存在しない場合、回帰して最初の有効なアカウントになります、多アカウント下では「デフォルトアカウントから発信」になります。

## エラーハンドリング

### 接続再試行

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
                    self.logger.warning(f"接続失敗、{wait_time}秒後に再試行")
                    await asyncio.sleep(wait_time)
                else:
                    raise
```

### API エラー処理

```python
async def call_api(self, endpoint: str, **params):
    try:
        # 推奨は SDK 内部クライアントを使用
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
        self.logger.error(f"リクエストタイムアウト: {endpoint}")
        return self._error_response("リクエストタイムアウト", 32000)
    except ClientError as e:
        self.logger.error(f"ネットワークエラー: {e}")
        return self._error_response("ネットワークリクエスト失敗", 33000)
    except Exception as e:
        self.logger.error(f"未知のエラー: {e}")
        return self._error_response(str(e), 34000)
```

> **互換性**：`aiohttp.ClientSession` を使用する旧アダプターのコードは影響を受けず、`aiohttp.ClientError` を捕まえることができます。2種類の方法は共存できます。新規コードは `sdk.client` + ErisPulse 異常体系を使用することを推奨します。

## Bot 状態管理

AdapterManager には Bot 状態の追跡システムが内蔵されており、すべての登録済み Bot のオンライン状態、アクティブ時間、メタ情報を自動的に維持します。

### 自動発見メカニズム

アダプターが `adapter.emit()` を使用してイベントを送信する際、フレームワークは `self` フィールドをチェックします：

- **meta イベント**：`detail_type` に応じて対応する操作を実行（connect で登録/オフラインをマーク/heartbeat でアクティブ時間を更新）
- **通常イベント**（message/notice/request）：Bot の自動発見とアクティブ時間の更新

```python
# self フィールドを含むすべてのイベントが自動発見をトリガ
await self.emit_event({
    "type": "message",
    "platform": "myplatform",
    "self": {"platform": "myplatform", "user_id": "bot123"},
    # ...
})
# Bot "bot123" が自動で登録（初めて出現した場合）され、アクティブ時間を更新
```

### Meta イベントタイプ

| `detail_type` | 説明 | フレームワークの動作 |
|---|---|---|
| `connect` | Bot が接続 | Bot を登録し、`adapter.bot.online` ライフサイクルイベントをトリガ |
| `disconnect` | Bot が切断 | Bot をオフラインにマークし、`adapter.bot.offline` ライフサイクルイベントをトリガ |
| `heartbeat` | Bot のハートビート | Bot のアクティブ時間とメタ情報を更新 |

### アダプターが Meta イベントを送信

送信方法（`emit_meta()` で1行送信、ハートビートイベントと手動構成の形式）は [アダプターのベストプラクティス - Bot 状態管理と Meta イベント](best-practices.md#bot-状態管理と-meta-イベント) を参照してください。

### `self` フィールドの拡張情報

`self` フィールドは必須の `platform` と `user_id` の他に、以下のオプションフィールドをサポートします：

| フィールド | 説明 |
|---|---|
| `user_name` | Bot のユーザー名 |
| `nickname` | Bot のニックネーム |
| `avatar` | Bot のアバター URL |
| `account_id` | 多アカウント識別子 |

### Bot 状態の照会

照会 API（`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`）は [アダプター システム API - Bot 状態管理](../../api-reference/adapter-system.md#bot-状態管理) を参照してください。

### Bot ライフサイクルの監視

`adapter.bot.online` / `adapter.bot.offline` ライフサイクルイベント表と監視例は [アダプター システム API - Bot 状態管理](../../api-reference/adapter-system.md#bot-状態管理) を参照してください。

## 関連ドキュメント

### 実装面の詳細

- [SendDSL 詳解](send-dsl.md) - メッセージ送信を学ぶ
- [アダプターのベストプラクティス](best-practices.md) - 高品質なアダプターを開発する

### スタートステップを振り返る

- [アダプター開発入門](getting-started.md) - 最初のアダプターを作成する