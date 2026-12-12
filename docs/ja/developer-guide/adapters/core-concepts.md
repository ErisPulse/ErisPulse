# アダプタのコア概念

> [!TIP]
> **この記事を読むべきタイミング**: アダプタ開発経路の必読（BaseAdapter / SendDSL / ライフサイクルなどのコアメカニズムの完全な説明）。入門したいだけなら[アダプタ開発入門](getting-started.md)を先に読んで、なぜこう書くのかという疑問が生じたらここに戻って確認してください。

このドキュメントは、アダプタの動作メカニズムを説明します。AdapterManager がどのようにイベントを登録・配信するか、`BaseAdapter` が初期化時に何をしてくれるか、設定と複数アカウントの宣言方法など。アダプタを書く際に「なぜこう書くのか」という疑問が生じたときは、ここに来て確認してください。

## アダプタアーキテクチャ

### コンポーネント関係

```
正方向変換（受信方向）                           逆方向変換（送信方向）
─────────────────                           ─────────────────
                                             
┌──────────────────┐                        ┌──────────────────┐
│ プラットフォーム固有イベント     │                        │ モジュールが構築するメッセージ     │
└────────┬─────────┘                        └────────┬─────────┘
         │                                           │
         ↓                                           ↓
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│                  │   │  アダプタ (MyAdapter) │   │                  │
│  Converter       │   │ ┌──────────────┐ │   │ Send.Raw_ob12()  │
│  (イベント変換器)    │──→│ │              │ │   │ (逆方向変換エントリ)   │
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
                       │  イベントシステム         │    └──────────────────┘
                       └────────┬─────────┘
                                │
                                ↓
                       ┌──────────────────┐
                       │  モジュール (イベント処理)  │
                       └──────────────────┘
```

**コアの対称性**：
- **正方向変換**（Converter）：プラットフォーム固有イベント → OneBot12 標準イベント、元データは `{platform}_raw` に保持
- **逆方向変換**（Raw_ob12）：OneBot12 メッセージセグメント → プラットフォーム API 呼び出し、返却は標準レスポンス形式

## AdapterManager アダプタマネージャー

`AdapterManager` は ErisPulse アダプタシステムのコアコンポーネントで、すべてのプラットフォームアダプタの登録、起動、停止、イベント配信を管理します。

### 核心機能

- **アダプタ登録**：複数のプラットフォームアダプタを登録・管理
- **ライフサイクル管理**：アダプタの起動と停止を制御
- **イベント配信**：OneBot12 標準イベントとプラットフォーム固有イベントを配信
- **設定管理**：アダプタの有効/無効状態を管理
- **ミドルウェアサポート**：OneBot12 イベントミドルウェアをサポート

### 基本的な使用

```python
from ErisPulse import sdk

# アダプタの登録（通常 Loader が自動的に実行）
sdk.adapter.register("myplatform", MyPlatformAdapter)

# すべてのアダプタを起動
await sdk.adapter.startup()

# 指定したプラットフォームを起動
await sdk.adapter.startup(["myplatform"])
# すべてのアダプタを起動
await sdk.adapter.startup()

# アダプタのインスタンスを取得
my_adapter = sdk.adapter.get("myplatform")
# または属性でアクセス
my_adapter = sdk.adapter.myplatform

# すべてのアダプタを停止
await sdk.adapter.shutdown()
```

### 起動と停止

#### アダプタの起動

```python
# すべての登録済みアダプタを起動
await sdk.adapter.startup()

# 指定したプラットフォームを起動
await sdk.adapter.startup(["platform1", "platform2"])
```

**起動フロー**：

1. `adapter.start` ライフサイクルイベントを送信
2. `adapter.status.change` イベントを送信（starting）
3. 各アダプタを並列に起動
4. 起動に失敗した場合は自動的に再試行（指数バックオフ戦略）
5. 起動成功後、`adapter.status.change` イベントを送信（started）

**再試行メカニズム**：

- 最初の4回の再試行：60秒、10分、30分、60分
- 5回目以降：3時間固定間隔

#### アダプタの停止

```python
# すべてのアダプタを停止
await sdk.adapter.shutdown()
```

**停止フロー**：

1. `adapter.stop` ライフサイクルイベントを送信
2. 各アダプタの `shutdown()` メソッドを呼び出す
3. ルーティングサーバーを停止
4. イベントハンドラをクリア
5. `adapter.stopped` ライフサイクルイベントを送信

### 設定管理

#### プラットフォームの状態をチェック

```python
# プラットフォームが登録されているかチェック
exists = sdk.adapter.exists("myplatform")

# プラットフォームが有効かチェック
enabled = sdk.adapter.is_enabled("myplatform")

# in 操作子を使用
if "myplatform" in sdk.adapter:
    print("プラットフォームが存在し、有効です")
```

#### プラットフォームの一覧表示

```python
# すべての登録済みプラットフォームをリスト
platforms = sdk.adapter.list_registered()

# すべてのプラットフォームとその状態をリスト
status_dict = sdk.adapter.list_items()
# 戻り値: {"platform1": true, "platform2": false, ...}

# 有効なプラットフォームのリストを取得
enabled_platforms = [p for p, enabled in status_dict.items() if enabled]
```

### イベントの監視

#### OneBot12 標準イベント

```python
from ErisPulse import sdk

# すべてのプラットフォームの標準メッセージイベントを監視
@sdk.adapter.on("message")
async def handle_message(data):
    print(f"OneBot12 メッセージを受信: {data}")

# 特定のプラットフォームの標準メッセージイベントを監視
@sdk.adapter.on("message", platform="myplatform")
async def handle_platform_message(data):
    print(f"myplatform メッセージを受信: {data}")

# すべてのイベントを監視
@sdk.adapter.on("*")
async def handle_any_event(data):
    print(f"イベントを受信: {data.get('type')}")
```

#### プラットフォーム固有イベント

```python
# 特定のプラットフォームの固有イベントを監視
@sdk.adapter.on("raw_event_type", raw=True, platform="myplatform")
async def handle_raw_event(data):
    print(f"固有イベントを受信: {data}")

# すべてのプラットフォームの固有イベントを監視（ワイルドカード）
@sdk.adapter.on("*", raw=True)
async def handle_all_raw_events(data):
    print(f"固有イベントを受信: {data}")
```

#### イベント配信メカニズム

`adapter.emit(event_data)` を呼び出すと：

1. **ミドルウェア処理**：まずすべての OneBot12 ミドルウェアを実行
2. **標準イベント配信**：一致する OneBot12 イベントハンドラに配信
3. **固有イベント配信**：元データがあれば、固有イベントハンドラに配信

**一致ルール**：

- 精密一致：`@sdk.adapter.on("message")` は `message` イベントのみに一致
- ワイルドカード：`@sdk.adapter.on("*")` はすべてのイベントに一致
- プラットフォームフィルタ：`platform="myplatform"` は指定されたプラットフォームのイベントのみに配信

### ミドルウェア

#### ミドルウェアの追加

```python
@sdk.adapter.middleware
async def logging_middleware(data):
    """ログ記録ミドルウェア"""
    print(f"イベントを処理: {data.get('type')}")
    return data  # 必須でデータを返す

@sdk.adapter.middleware
async def filter_middleware(data):
    """イベントフィルタミドルウェア"""
    # 必要のないイベントをフィルタ
    if data.get("type") == "notice":
        return None  # 戻り値が None の場合、ミドルウェアチェーンは元のデータを保持して次の処理に進む
    return data  # 必須でデータを返して次の処理に進む
```

#### ミドルウェアの戻り値契約

| 戻り値 | 挙動 |
|--------|------|
| `dict` | イベントの負荷を上書き（後続のハンドラは変更後のイベントを受信） |
| `None` | 通過、負荷は変更なし（WARNING ログを出力するが、明示的に `return data` を推奨） |
| `False` | **拒否**：イベントは破棄され、どのハンドラにも渡らず、出力副作用も一切発生しない |

拒否は、ファイアウォール、リクエスト制限、ブラックリストなどの「イベントレベルで直接破棄」のシナリオに適しています（以前は高優先度のイベントハンドラを迂回して実現していた）。拒否された場合、フレームワークは TRACE ログを出力し、`adapter.event.blocked` ライフサイクルフック（ミドルウェア名、完全なイベント、`platform` / `event_type` / `detail_type` を含む）をトリガーし、"なぜイベントが応答されなかったのか"を調査するのに便利です：

```python
@sdk.adapter.middleware
async def rate_limit_middleware(data):
    """リクエスト制限ミドルウェア"""
    if _is_rate_limited(data):
        return False  # 拒否：イベントは破棄される
    data["rate_marked"] = True
    return data

@sdk.lifecycle.on("adapter.event.blocked")
async def on_event_blocked(data):
    print(f"イベントは {data['middleware']} によって拒否されました: {data['event_type']}")
```

#### ミドルウェアの実行順序

ミドルウェアは登録順に実行され、後から登録されたミドルウェアが先に実行されます。

> **注意**：ミドルウェアが `None` を返した場合（たとえば `return data` を忘れている場合）、フレームワークはその戻り値を無視して元のデータを保持して次の処理に進み、warning レベルのログを出力します。これにより、1つのミドルウェアのミスがイベントチェーン全体の中断を引き起こすことはありません。

```python
# 登録順
sdk.adapter.middleware(middleware1)  # 最後に実行
sdk.adapter.middleware(middleware2)  # 中間に実行
sdk.adapter.middleware(middleware3)  # 最初に実行

# 実行順序：middleware3 -> middleware2 -> middleware1
```

### アダプタインスタンスの取得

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
    """アダプタの設定（宣言後、フレームワークが自動的に管理）"""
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
    
    # __init__ はオーバーライド不要、フレームワークが自動処理：
    # - self.sdk, self.logger
    # - self.cfg（型安全な設定インスタンス、リアルタイム読み取り）
    # - self.Send, self.Request
    
    async def start(self):
        """アダプタを起動する（必須実装）"""
        cfg = self.cfg  # 自動ロードされた型安全な設定
        pass
    
    async def shutdown(self):
        """アダプタを停止する（必須実装）"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """プラットフォーム API を呼び出す（必須実装）"""
        pass
```

### 設定管理

フレームワークは宣言的設定管理を提供し、dataclass で設定構造を定義し、フレームワークが自動的にロード、検証、テンプレート生成を処理します。

#### 単一アカウント設定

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
        cfg = self.cfg  # 型安全、リアルタイム読み取り
        if not cfg.token:
            raise ValueError("Token が設定されていません")
        await self._connect(cfg.token, proxy=cfg.proxy)
```

#### 複数アカウント設定

`BotAccountConfig` 基底クラスは `enabled` と `name` フィールドを提供します。ほとんどのアダプタは、プラットフォームプロトコルやログイン応答から `bot_id` を自動的に取得できます。イベント変換時にアカウント設定に注入されます。：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

# 多くのアダプタでは、`bot_id` は実行時に自動的に取得され、設定は不要です
@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Token"},
        "required": True,
    })

# ログイン時に `bot_id` を取得できない場合、ユーザーに設定を入力させるようにできます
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

フィールドの metadata は、TOML 注釈生成と WebUI フォームレンダリングの両方に役立ちます：

```python
metadata = {
    "description": str | dict,  # フィールドの説明（i18n をサポート）
    "required": bool,         # 必須かどうか（検証 + WebUI 必須マーク）
    "secret": bool,           # 重要かどうか（WebUI では *** として表示、ログでは脱敏）
    "example": bool,          # ファイルに書き込まないフラグ：config.toml には書き込まない（デフォルト値/テンプレートは除外）、config.full.example にのみレンダリング；schema に "example": true が付いている場合、CLI 設定ウィザードはデフォルトでスキップ；手動で設定した後は通常の永続化を行う
    "min": number, "max": number,  # 数値の範囲検証
    "ui": {                   # WebUI コントロール設定（旧名 "webui" も互換性あり）
        "widget": str,        # コントロールタイプ: "text" | "switch" | "select" | "number" | "password"
        "group": str,         # グループ: "basic" | "advanced" | "connection" など
        "order": int,         # 並び順の重み（小さいほど先に表示）
        "options": list,      # select コントロールの選択肢 [{label, value}]、label は i18n をサポート
        "placeholder": str | dict,  # 入力欄のプレースホルダー（i18n をサポート）
    },
    "extra": dict,            # 余分な拡張フィールド（schema に透かし渡す）
}
```

すべてのユーザーが見えるテキストフィールドは i18n をサポートし、統一された `{"i18n": "key", "default": "text"}` 形式を使用し、純粋な文字列はそのまま透かし渡されます（後方互換性）。サポートされる i18n フィールド：

| フィールド | 位置 | 説明 |
|------|------|------|
| `description` | field metadata | フィールドの説明 |
| `options[].label` | `ui.options` | select コントロールの選択肢のラベル |
| `placeholder` | `ui.placeholder` | 入力欄のプレースホルダー |
| `group_labels` | `_schema_meta` | 分区の表示名（ダッシュボードのセクションタイトル） |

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
                {"label": "純粋な文字列のラベル", "value": "b"},  # 純粋な文字列はそのまま透かし渡す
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

フレームワークの `resolve_config_schema()` は、現在の言語に応じて上記のすべてのフィールドの i18n キーを自動的に解析します；
`get_config_schema()` は i18n ディクショナリをそのまま透かし渡し、フロントエンドが独自に解析します。

#### docstring から自動生成されるフィールド説明（v2.8.0+）

metadata で `description` を宣言していないフィールドは、フレームワークが設定クラスの docstring からフィールド説明を抽出してバックアップとして使用します。2 つの一般的なスタイルがサポートされています（混用可能）：

```python
@dataclass
class MyConfig(BaseConfig):
    """
    MyAdapter 配置

    :ivar endpoint: 平台 API アドレス        # reST スタイル
    :ivar timeout: リクエストのタイムアウト秒数
    """

    endpoint: str = "https://api.example.com"   # metadata description がない → 注釈/説明は docstring から
    timeout: int = 30

    # Google スタイルもサポート（Attributes: 段）
    # Attributes:
    #     endpoint: 平台 API アドレス
```

優先順位: **metadata description > docstring フィールド説明 > 空**。
i18n ディクショナリ形式の description は影響を受けません（常に優先されます）。

#### 嵌套設定（v2.8.0+）

フィールドの型がネストされた dataclass の場合、フレームワークは再帰的に処理します: schema は `"type": "table"` + `"fields"` サブツリーで保持されます（WebUI では折りたたみ可能なネストされたグループとしてレンダリング）、TOML テンプレートは `[サブテーブル]` セクションとしてレンダリングされ、デフォルト値 / 埋め込み / 検証 / i18n 解析は再帰的に有効になります。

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

> 嵌套型は直接型注釈を使用することを推奨します；文字列注釈（遅延評価の場面など）は、型が構成クラスのモジュール全体、`__qualname__` 外部クラス名前空間、またはクラス属性から名前で解決可能であることを保証する必要があります。

#### ファイルに書き込まない example フィールド（v2.8.0+）

```python
gc_interval: int = field(default=300, metadata={"example": True})
```

`example: True` を持つフィールドは：

- `config.toml` に書き込まれません（アダプタ/モジュールのテンプレートとデフォルト値は除外され、実行時はコードのデフォルト値を使用）
- すべての `config.full.example` にレンダリングされます（ユーザーが `config.toml` に手動でコピーするため）
- schema に `"example": true` が付いています（パネルは独自の表示戦略を決定できます）、CLI 設定ウィザードはデフォルトでスキップ
- ユーザーがこのキーを手動で設定した後は、通常の永続化、通常のホットアップデート（ユーザーの明示的な意図が優先）

`_schema_meta` はクラスレベルのメタデータ（通常のフィールドではありません）。dataclass のクラス本体内で宣言する場合は、`ClassVar` 注釈を付ける必要があります（`_schema_meta: ClassVar[dict] = {...}`）、そうでなければ dataclass は通常のフィールドとして扱われます。フレームワークはアンダースコアで始まるフィールドを防御的に除外しています（すべての schema / テンプレート / デフォルト値 / 検証出力に含まれません）、それでも正しく宣言することを推奨します。

### 宣言的翻訳キー（v2.7.0+）

アダプタは `ConfigClass` を宣言するように、`I18nClass` というネストされたクラスで翻訳キーを集中宣言することができます。フレームワークは `__init__` 階段（設定テンプレート生成の前に）で自動的に宣言されたすべての翻訳キーを登録し、設定説明で参照される i18n キーがテンプレート生成時に利用可能になるようにします。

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

> ``I18nKey.default`` は**言語に依存しないバックアップテキスト**であり、どの言語にも登録されません。翻訳を有効にするには、少なくとも1つの言語パラメータを明示的に渡す必要があります。

詳細な使い方（キーのパスルール、明示的な key パラメータなど）は [i18n ドキュメント](../../advanced/i18n.md#推奨書き方-through-i18nclass-宣言翻訳キー-v270) を参照してください。

### 宣言的イベント拡張メソッド（v2.7.0+）

アダプタは `EventMixin` を使ってプラットフォーム固有のイベント拡張メソッドを宣言し、フレームワークが自動的に現在のプラットフォームに登録します。

```python
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    class EventMixin:
        def get_chat_name(self):
            """チャット名を取得"""
            return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

        def is_official_message(self):
            """公式メッセージかどうかを判断"""
            raw = self.get("myplatform_raw", {})
            return raw.get("sender", {}).get("is_official", False)
```

登録後、イベントオブジェクトは直接これらのメソッドを呼び出せます：

```python
@message.on_group_message()
async def handler(event):
    if event.is_official_message():
        chat_name = event.get_chat_name()
        await event.reply(f"[{chat_name}] 公式メッセージを受信しました")
```

> アダプタのイベント拡張メソッドは自身のプラットフォーム（``self._platform``）に登録されます。
> モジュールがプラットフォーム間のイベント拡張を使用する場合は、既存の ``register_event_mixin()`` API を使用してください。

#### アカウントの解析

アダプタが `call_api` を実装する際、アカウント識別子を具体的なアカウント設定に解析する必要があります。フレームワークはアカウントのバインディング（`Using()` またはイベントチェーン自動バインディングの結果）を `account_id` として `call_api` に標準フィールドとして渡し、アダプタの実際の消費方法に応じて自動的に適応します——3つの消費形態から1つを選択し、フレームワークはサインチャート名と関数体の定数を検出して、パラメータの位置に関係なく処理します：

```python
# 推奨の形態一：サインチャートに標準名を宣言
async def call_api(self, endpoint: str, account_id: str | None = None, **params):
    name, account = self._resolve_account(account_id)
    # name: アカウント名, account: 設定インスタンス

# 形態二（従来の互換性）：旧名 _account_id、フレームワークが account_id を旧名に書き換えて配信
async def call_api(self, endpoint: str, _account_id: str | None = None, **params):
    name, account = self._resolve_account(_account_id)

# 形態三：関数体内から params から取得（定数検出で識別される）
async def call_api(self, endpoint: str, **params):
    account_id = params.pop("account_id", None)
    name, account = self._resolve_account(account_id)
```

> アダプタがアカウントフィールドを消費しない場合、フレームワークは該当フィールドを削除し（プラットフォームパラメータへの漏洩を防ぐ）、1回 WARNING を出力します。単一アカウントアダプタは消費しなくてもよい（解析は最初の有効アカウントに回帰）。

解析戦略：アカウント名一致 → `bot_id` フィールド一致 → 他の str フィールド一致 → 最初の有効アカウント。

**実行時識別と永続化**（2.12+）：アダプタが接続確立時 / イベント到着時に `self.update_bot_id(account_name, bot_id)` を呼び出すと——フレームワークは bot_id → アカウント登録表を維持し（解析チェーンの第一優先度）、値が変化した場合に `accounts.<アカウント名>.bot_id` を設定ストアに書き込む：再起動後はアカウントインスタンスが bot_id を持つ状態で再構築され、第二アカウントなどの解析はイベントのアクティビティによる再入力に頼らなくなる（再起動の窓期を解消）。

#### 設定のホットアップデート

サブクラスは `on_config_update()` をオーバーライドして設定の変更に応答できます：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def on_config_update(self, old_config, new_config):
        if old_config.token != new_config.token:
            self.logger.info("Token が更新されました、再接続します")
```

### 初期化プロセス

フレームワークは `BaseAdapter.__init__(self, sdk=None)` で以下の作業を自動的に行います：

1. **SDK リファレンス**：`self.sdk`、`self.logger` を設定
2. **Send/Request ファクトリ**：`self.Send` と `self.Request` を作成
3. **設定テンプレート**：`ConfigClass` を宣言した場合、最初にデフォルト設定テンプレートを生成
4. **アカウントテンプレート**：`AccountConfigClass` を宣言した場合、最初にデフォルトアカウントテンプレートを生成
5. **EventMixin 登録**：`EventMixin` を宣言した場合、`AdapterManager` がプラットフォーム名を注入した後に自動的に登録

設定は `self.cfg` / `self.accounts` でリアルタイムに読み取ります（各アクセスで設定ストアから最新値を読み取ります）。`self.config` は `self.cfg` の互換エイリアスとして引き続き使用できます。

ほとんどのアダプタは `__init__` をオーバーライドする必要はありません。独自の初期化が必要な場合：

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

`Send` クラスは呼び出し時に以下の属性を自動的に設定します：

| 属性 | 説明 | 設定方法 |
|-----|------|---------|
| `_target_id` | 目標ID | `To(id)` または `To(type, id)` |
| `_target_type` | 目標タイプ | `To(type, id)` |
| `_target_to` | 簡易目標ID | `To(id)` |
| `_account_id` | 送信アカウントID | `Using(account_id)` |
| `_adapter` | アダプタインスタンス | 自動設定 |
| `_at_user_ids` | @ユーザーIDリスト | `At(user_id)` |
| `_reply_message_id` | 返信するメッセージID | `Reply(message_id)` |
| `_at_all` | @全員 | `AtAll()` |

> **推奨**：`self.send_context` 属性を使用して `target_type`、`target_id`、`account_id` を一度に取得する方が明確です。

### フレームワーク補助メソッド

| メソッド/属性 | 説明 |
|-----------|------|
| `self._apply_modifiers(message)` | At/AtAll/Reply モディファイアの状態をメッセージセグメントリストにマージする |
| `self.send_context` | `{target_type, target_id, account_id}` ディクショナリを返す；`account_id` が明示的に指定されていない場合、イベント配信チェーンのトリガーアカウントをデフォルトとして返す |

### 基本メソッド

アダプタは `Raw_ob12` を実装するだけで、標準メソッド（Text/Image/Voice/Video/File）は `SendDSL` 基底クラスから継承され、デフォルトで `Raw_ob12` に委譲されます：

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """OneBot12 メッセージセグメント → プラットフォーム API"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    # Text/Image/Voice/Video/File は基底クラスから継承され、Raw_ob12 に自動的に委譲される
    # プラットフォーム固有のロジックが必要な場合は、個別のメソッドをオーバーライドできる：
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
プラットフォームの元イベント
    ↓
Converter.convert()
    ↓
OneBot12 標準イベント
```

### 必須フィールド

変換後のイベントはすべて以下のフィールドを含む必要があります：

```python
{
    "id": "イベントの一意な識別子",          # 同じアカウントで再送信する同じイベントは同じでなければなりません（フレームワークはこれで重複を防ぎます）
    "time": 1234567890,           # 10桁 Unix タイムスタンプ
    "type": "message/notice/request/meta",
    "detail_type": "イベントの詳細タイプ",
    "platform": "プラットフォーム名",
    "message_id": "メッセージID",        # メッセージイベントは必須
    "self": {
        "platform": "プラットフォーム名",
        "user_id": "ロボットID"     # bot_id と一致する必要があります
    },
    "{platform}_raw": {...},       # 元データ（必須）
    "{platform}_raw_type": "..."    # 元のタイプ（必須）
}
```

> イベント `id` はアカウント次元で保持する必要があります：同じアカウントで同じイベントを再送信する際には同じ `id` を使用し、異なるアカウントが同じグループ/会話で同じメッセージを受け取る際には `id` が異なる必要があります（例: `f"{self.user_id}:{post_type}:{message_id}"`）。

### 複数アカウントの重複受信（フレームワークが注入するフィールド）

複数アカウントアダプタの複数アカウントが同じグループ/会話で同じ物理メッセージを受け取る場合、フレームワークは `ErisPulse.framework.cross_account_policy != "off"` の場合、自動的に内容ベースの関連付け（同じプラットフォーム + 同じ会話 + 同じ送信者 + 同じ `alt_message` が短い時間内に一致）を行い、アダプタは関与する必要はありません：

- `mark`：後続のコピーは `multi_receipt` というトップレベルのフィールドを注入した後、通常通り配信され、モジュールはこのフィールドを読み取って裁決します
- `drop`：後続のコピーは配信の入口で直接破棄されます
- **@メンションの優待**：`message` セグメントのメンションターゲットが受信アカウント自身（`self.user_id` / `self.account_id`）に一致するコピーは、`mark` / `drop` の両方から除外されます——メンションされたアカウントは必ず自分のイベントを受け取り、`drop` は誤って@ドライブの多アカウントモジュールを破棄しません；@メッセージは複数のアカウントにそれぞれ1回配信される可能性があり、@ドライブのモジュールは `on_at_message` 条件で1回だけ応答します

#### 会話アカウントのバインディング（正確な所有権の宣言）

内容ベースの関連付けは、誰が先に到着したかに基づくヒューリスティックな判定に頼っています。会話の正確な所有権を宣言したい場合は、`ErisPulse.framework.session_accounts` 配置で会話を特定のアカウントにバインディングします：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"   # 推奨のプレフィックスキー：会話タイプ:会話ID → 所属アカウント bot_id
"643319481" = "1325859446"         # ノーマルキーの互換性書き方：この会話IDのすべての会話タイプにバインド
```

> プレフィックスキーは同じ数値の異種会話（グループ `group:123` とプライベート `user:123`）を互いに影響させないように分離します；ノーマルキーは互換性の書き方で、バインドした後はその会話IDのグループチャットとプライベートチャットがすべて所属します。

- バインディングは `cross_account_policy` とは別に有効になります（配置バインディングは、その会話の重複を無効にするのと同じです）：所属アカウントのイベントは通常通り配信され、他のアカウントのコピーは配信の入口で破棄されます
- **@メンションの優待**は同様に有効です：メンションされた非所属アカウントのコピーは依然として配信されます
- バインディングはリアルタイムに設定を読み込み、ホットアップデートが有効になります；バインディングが設定されていない会話は影響を受けません
- 「1つの会話に複数のアカウントが1つのアカウントに応答したい」の展開に適しています：内容ベースの関連付けよりも正確で、3秒の窓と内容比較のヒューリスティックな誤差がありません

`multi_receipt` はフレームワークが注入するオプションフィールドで、アダプタの Converter は生成せず消費しません；ポリシーが `off` の場合、イベント構造は既存の契約と完全に一致します。

#### 3層の重複防止メカニズムの役割分担

| メカニズム | 配置 | ブロック対象 | 判定基準 |
|------|------|----------|----------|
| イベントの冪等性重複防止 | `ErisPulse.framework.event_dedupe`（デフォルト有効） | 同一イベントの再接続再送信（同じ接続） | イベント `id` |
| 本アカウントのエコー防止 | `ErisPulse.event.message.ignore_self`（デフォルト有効） | 自分のアカウントのメッセージ（送信者 == 受信アカウント） | `self.user_id` vs `user_id` |
| 跨アカウントの重複受信 | `ErisPulse.framework.cross_account_policy`（デフォルト `off`、`drop` 有効） | **同じ物理メッセージが他のアカウントのコピー**——複数アカウントが同じグループで bot A が発言し、bot B もそのコピーを受け取る（メンションが自分のアカウントに命中したコピーは除外） | 内容ベースの関連（同じプラットフォーム + 同じ会話 + 同じ送信者 + 同じ内容、短い窓）、キーには self_id は含まれない |

**典型的なシナリオ——複数アカウントのグループでの重複発言**：bot A が発言し、同じグループの他のアカウント（bot B）もそのコピーを受け取るため、重複発言モジュールは同じ内容が2回表示される。`cross_account_policy = "drop"` を有効にすると、他のアカウントのコピーは配信の入口で破棄され、どのモジュールでも1回だけ表示される。**例外：メンション発言**——メンションされたアカウントのコピーは常に配信される（@ドライブのモジュールはそれによって応答する必要がある）、他のアカウントのコピーは通常の重複防止に従う。

`ignore_self` の意味は直交しており、両方を組み合わせることで表示回数が決まります：

| 組み合わせ | bot A のメッセージを重複モジュールが bot A から受信する回数 |
|------|--------------------------|
| `drop` + `ignore_self = true`（デフォルト） | 0 または 1 回（先に到着したコピーが A 自身の接続経由であれば ignore_self でブロックされる）——**2 回は決してない** |
| `drop` + `ignore_self = false` | 恒定して 1 回 |

> `ignore_self` の意味を「すべてのローカルアカウントを除外する」に拡張することは推奨されません：この判定は受信イベントの `self.user_id` に依存します（バインディングが確立されていない窓期では失敗する可能性がある、上記「実行時識別と永続化」を参照）、跨アカウントの関連は内容ベースの判定であり、self 情報に依存しない。また、「アカウントごとに受信する」は跨アカウントのログ/同期モジュールの既存の依存関係であり、意味を狭めるのは暗黙の破壊です。跨アカウントの重複は `cross_account_policy` に任せるべきです。

### 変換器の例

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """プラットフォーム固有イベントを OneBot12 標準形式に変換"""
        if not isinstance(raw_event, dict):
            return None
        
        # イベントIDを生成
        event_id = raw_event.get("event_id") or str(uuid.uuid4())
        
        # 時間スタンプを変換
        timestamp = raw_event.get("timestamp")
        if timestamp and timestamp > 10**12:
            timestamp = int(timestamp / 1000)
        else:
            timestamp = int(timestamp) if timestamp else int(time.time())
        
        # イベントタイプを変換
        event_type = self._convert_type(raw_event.get("type"))
        detail_type = self._convert_detail_type(raw_event)
        
        # 標準イベントを構築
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

クライアントモードのアダプタ（WebSocketクライアント、HTTPポーリングなど）は、`start()` で常駐接続ループを起動する必要があります。フレームワークは2つの正しい書き方をサポートしていますが、どちらか一方のみを使用してください：

**書き方1：spawn-返却式（推奨）** —— `spawn_client_loop()` を使ってループをプラットフォームに属するバックグラウンドタスクとしてスケジュールし、`start()` は即座に返ります：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # ループタスクは self._platform に属して登録され、shutdown でフレームワークが自動的にキャンセル
        self.spawn_client_loop(self._connect_loop())
        # start はここで終了——"起動は成功"、接続失敗はループ内で再試行

    async def _connect_loop(self):
        while True:
            try:
                await self._connect_and_receive()   # 断線は例外 → 下方の退避
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)              # ループ内で退避して再接続
```

**書き方2：常駐式** —— `start()` でループを `await` し、返りません：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        await self._connect_loop()   # 常駐で返りません；ループが例外を投げると start が失敗
```

2つの書き方の違いと共通点：

| | spawn-返却式 | 常駐式 |
|---|---|---|
| `start()` の返り時機 | ループを起動した後即座に返る | 接続ループが終了/失敗した時（フレームワークが退避戦略で再試行） |
| 接続失敗処理 | ループ内で例外を捕獲して退避 | 例外を投げて、フレームワークの再試行チェーンに任せる |
| 適用場面 | 複数接続、ルーティング登録後に他のタスクを起動する必要がある場合 | "接続即起動"の意味を持つ単純な実装 |

`spawn_client_loop(coro, *, name="client_loop")` は書き方1のスケジューラ入口です：タスクは `self._platform` に属して登録され、アダプタの `shutdown()` 時にフレームワークが自動的にキャンセルされ、タスクハンドルを自分で管理する必要はありません；ループ内で例外を捕獲しないと、予期しない断線再接続はフレームワークに自動的に記録されます。

> **唯一の誤った書き方は混用すること**：spawn の後に同じループを `await` すると、`start()` が即座に返る意味を失い、タスクのキャンセル経路も予測不能になります。

### 接続モードの半完成基底クラス

前節の2つの書き方以外に、最も一般的な3つの接続モードに対してフレームワークは「半完成」の基底クラス（`ErisPulse.Core.Bases.adapter_patterns`、ルートパッケージから直接インポート可能）を提供しています：`start` / `shutdown` のライフサイクルの編排はすべて基底クラスが完了し、サブクラスはビジネスフックだけを実装します。

#### PollingAdapter（HTTPポーリング型）

「クライアントが定期的にイベントを取得する」プラットフォームに適しています（Telegram getUpdates型）。基底クラスはspawn-返却式で常駐ポーリングループを起動し、失敗した場合のリトライは自動的に記録され指数退避します（基数1秒、上限60秒、成功後はゼロに戻る；定数 `POLLING_ADAPTER_BACKOFF_BASE_SECS` / `POLLING_ADAPTER_BACKOFF_MAX_SECS` は `Core/constants.py` で調整可能）：

```python
from ErisPulse import PollingAdapter

class MyAdapter(PollingAdapter):
    # ポーリング間隔はデフォルト5秒、ConfigClassでpoll_intervalフィールドを宣言すると設定値で上書き（ホットアップデート有効）
    poll_interval = 5.0

    async def fetch_events(self):
        """1回のプラットフォーム固有イベントを取得する（失敗は基底クラスが退避し、try/exceptは不要）"""
        resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
        data = await resp.json()
        return data.get("result", [])

    def convert_one(self, raw):
        """1つの固有イベントをOneBot12に変換；Noneを返すとスキップ"""
        return self.converter.convert(raw)

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプタと同じ
```

最小実装面：`fetch_events` / `convert_one` / `call_api`。`start()` はループを起動した後即座に返る；`shutdown()` はサブクラスで処理する必要がない（ポーリングループはownerに属して自動的にキャンセルされる）。

#### WebhookAdapter（HTTPコールバック型）

「プラットフォームがコールバックをプッシュする」プラットフォームに適しています。基底クラスの `start()` はフレームワークのrouterにコールバック受信ルートを登録します（最終的なパスは `/{プラットフォーム名}/webhook`、POSTメソッド）、登録は `owner_scope` に含まれるため、アダプタがアンロードされたときに自動的にクリーンアップされる、手動で登録解除する必要はない：

```python
from ErisPulse import WebhookAdapter

class MyAdapter(WebhookAdapter):
    def verify_request(self, request) -> bool:
        """オプションのフック：コールバックの検証（デフォルトは通す；Falseを返すと基底クラスが403で拒絶）"""
        cfg = self.cfg
        if not cfg.token:
            return True
        auth = request.headers.get("authorization", "")
        return auth == f"Bearer {cfg.token}"

    def convert(self, payload):
        """コールバックの負荷をOneBot12に変換；Noneを返すとスキップ"""
        return self.converter.convert(payload)

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプタと同じ
```

最小実装面：`convert` / `call_api`（`verify_request`はオプション）。コールバックアドレスは `sdk.adapter.get_connection_info(platform)` で取得してプラットフォームのバックエンドに設定する；検証失敗のリクエストは403を返し、負荷解析失敗は400を返し、正常は `{"status": "ok"}` を返す。

#### AccountAdapter（アカウントごとに接続する型）

「各ロボットアカウントごとに接続を確立する」プラットフォームに適しています（Telegram / Discord / Kook型、下層が長接続でも長ポーリングでも）。有効なアカウントごとに1つの接続と1つの受信タスクが対応します：

```python
from ErisPulse import AccountAdapter

class MyAdapter(AccountAdapter):
    def account_ready(self, account) -> bool:
        """オプションのフック：アカウントが起動条件を満たしているか；Falseを返すとログに残してスキップ"""
        return bool(account.config.token)

    async def open_account(self, account):
        """アカウントごとに接続を確立：ログイン、bot_idの検出、オンラインの報告。接続失敗は例外を投げる"""
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me["id"]))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        """接続上でイベントを受信する；接続が切断された場合は返すか、例外を投げれば、再試行は書かない"""
        while True:
            for raw in await self.call_api("/events", _account=account):
                event = self.converter.convert(raw)
                if event is not None:
                    await account.emit(event)

    async def close_account(self, account):
        """オプションのフック：アカウントの終了（アカウントレベルの接続を閉じる）"""
        ...

    async def call_api(self, endpoint: str, **params):
        ...  # 普通のアダプタと同じ；_account_id は送信側の DSL から渡されたアカウント
```

最小実装面：`open_account` / `run_account` / `call_api`（`account_ready` / `close_account` はオプション）。`start()` / `shutdown()` はサブクラスで実装する必要がない。

基底クラスが処理する部分：

- **再接続**：`run_account` が返すか、例外を投げた後、`open_account` と `run_account` を指数退避で再実行（基数1秒、上限60秒；接続が30秒以上保持された後は正常切断とし、退避はゼロに戻る；定数 `ACCOUNT_ADAPTER_RECONNECT_*` / `ACCOUNT_ADAPTER_STABLE_SECS`）
- **接続の報告**：アカウントのタスクが終了した後、`disconnect` を報告する；`open_account` が失敗した再試行は報告しない
- **イベントの所属アカウント**：`account.emit(event)` はイベントの `platform`（アダプタが登録したプラットフォーム名、変換器が記入した値を上書き）、`self`（`self.user_id` は `account.set_bot_id()` で登録した bot_id、`self.account_id` はアカウント名；イベントが持っている `self` の値は保持される）を補完する。変換器は `self` を記入する必要がない
- **アカウントの状態**：`adapter.account_states()` は `{アカウント名: 状態}` を返す、状態は `connecting` / `online` / `reconnecting` / `offline` / `failed`（根パッケージからエクスポートされた `ACCOUNT_CONNECTING` などの定数）

プラットフォーム自身のイベント（ロボットが発信したメッセージを含む）は変換器がそのまま変換して送信され、反応するかどうかはフレームワークのエントリが `ErisPulse.event.message.ignore_self` で統一的に判定する、アダプタはフィルタしない。プラットフォームがロボット自身のメッセージを送信しない場合、モジュールはそのようなイベントを受け取らない——ロボット自身のメッセージを監視したいモジュールは、使用するプラットフォームがサポートしているか確認する必要がある。

#### 4つのモードの選択

| プラットフォームプロトコル | 継承 | フットスクリプト |
|---|---|---|
| プラットフォームが接続してくる（WebSocket サーバー） | `BaseAdapter` | `epsdk create adapter`（デフォルト ws-server） |
| 私が引っ張る（HTTP ポーリング） | `PollingAdapter` | `epsdk create adapter --template polling` |
| プラットフォームが送ってくる（HTTP コールバック） | `WebhookAdapter` | `epsdk create adapter --template webhook` |
| 各アカウントが個別に接続する（長接続 / 長ポーリング） | `AccountAdapter` | `epsdk create adapter --template account` |

完全な実行可能な例はリポジトリの `examples/example-adapter/`（ws-server）、`examples/example-adapter-polling/`、`examples/example-adapter-webhook/`、`examples/example-adapter-account/` にあります。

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
                    await self.adapter.emit(onebot_event)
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
            await self.adapter.emit(onebot_event)
        return {"status": "ok"}
```

> 純粋なコールバック型のプラットフォームは、上記の登録/認証/クリーンアップの編集を手動で書く必要はありません——`[WebhookAdapter` 半成品基底クラス](#接続モード半成品基底クラス)を継承し、`convert`（`verify_request` をオーバーライドする場合も可）を実装するだけです。

> **ルート情報の照会**：アダプタが登録したルート（HTTP、WebSocket、SSE）は `sdk.adapter.get_connection_info(platform)` と `sdk.router.get_module_urls(module_name)` を使って完全な接続アドレス（`base_url` + パス）を照会できます。[アダプタ開発入門 - 接続情報とルート発見](getting-started.md#9-接続情報とルート発見) と [SSE 支持](getting-started.md#10-sse-server-sent-events-サポート) を参照してください。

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

### 手動で構築する応答（旧版方式は互換性あり）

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

`AccountConfigClass` を宣言して設定クラスを定義すると、フレームワークが自動的に複数アカウントの読み込み、検証、テンプレート生成を管理します：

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
            self.logger.info(f"アカウント {name}: {account.bot_id} を起動")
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

### 指定アカウントでの送信

```python
# Using メソッドでアカウントを指定
my_adapter = adapter.get("myplatform")

# event の self.user_id を推奨（最も汎用的）
await my_adapter.Send.Using(event["self"]["user_id"]).To("user", "123").Text("Hello")

# アカウント名で指定
await my_adapter.Send.Using("account1").To("user", "123").Text("Hello")
```

### イベントのアカウント識別子と Using の関係

フレームワークの返信メカニズムは、イベントの `self` フィールドからアカウント識別子（`account_id` が優先、`user_id` がデフォルト）を抽出し、`Using` に注入します。アダプタ開発者は、Converter がアカウント識別子を正しく設定していることを保証する必要があります（アカウント名や `bot_id` などのフィールドと一致するように）。

**フレームワークの注入動作**:

```python
# アカウント識別子を抽出するロジック（account_id が優先、user_id がデフォルト）
account = self.get("self", {}).get("account_id", "") or self.get("self", {}).get("user_id", "")

# 识别子が空でない場合に Using を注入
if account:
    send_chain = send_chain.Using(account)
```

> **重要な点**: アダプタが1つの Bot 設定を使用している場合でも、Converter がアカウント識別子を正しく設定している場合、フレームワークはそれを Using に注入します。アダプタは、該当する識別子が `AccountConfigClass` のアカウント名や `bot_id` などのフィールドと一致していることを保証する必要があります。識別子が空の場合、フレームワークは Using を注入せず、未指定アカウントとして扱います——最初の有効アカウントに回帰します。

明示的に指定された `account_id` が解析できない場合、フレームワークは WARNING を出力し、最初の有効アカウントに回帰します；WARNING に含まれる `platform` / `account_id` / `account` は、アカウントに属さないイベントのソースを特定するのに使用できます。

**イベント配信チェーン内の自動バインディング**: イベントの処理チェーン内で送信メソッドを呼び出す場合、**明示的に `Using()` を指定する必要はありません**——フレームワークはイベント配信の入口でトリガーイベントのアカウント識別子を注入し、`Send` / `Api` / `Request` チェーンが明示的に `Using()` を指定していない場合、デフォルトでアカウントをバインディングします（明示的な `Using()` は常に優先されます；タイマー / スタートタスクなどイベントコンテキストがない場面では、デフォルトアカウントの意味を維持します）。イベントチェーンの自動バインディングは ErisPulse **2.12+** が必要です。

> イベント `self.user_id` / `self.account_id` が代位で出力される契約は[イベント変換標準](../../standards/event-conversion.md)を参照してください；該当するフィールドが常に存在することがアカウント解析の回帰意味の前提です——存在しない場合、最初の有効アカウントに回帰し、多アカウント下では「デフォルトアカウントから発信」になります。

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

### API エラーハンドリング

```python
async def call_api(self, endpoint: str, **params):
    try:
        # 推奨は SDK 内部クライアントの使用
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

> **後方互換性**：`aiohttp.ClientSession` を直接使用する旧アダプタのコードは影響を受けず、`aiohttp.ClientError` をキャッチできます。2つの方法は共存できます。新規コードは `sdk.client` + ErisPulse 異常体系を使用することを推奨します。

## Bot 状態管理

AdapterManager 内部に Bot 状態追跡システムが搭載されており、すべての登録済み Bot のオンライン状態、アクティブ時間、およびメタ情報を自動的に管理します。

### 自動発見メカニズム

アダプタが `adapter.emit()` を使用してイベントを送信するとき、フレームワークはイベント内の `self` フィールドをチェックします：

- **meta イベント**：`detail_type` に応じて対応する操作を実行（connect で登録/offline でオフラインをマーク/heartbeat でアクティブ時間を更新）
- **普通のイベント**（message/notice/request）：Bot の自動発見とアクティブ時間の更新

```python
# self フィールドを含むすべてのイベントが自動発見をトリガー
await self.adapter.emit({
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
| `connect` | Bot 接続 | Bot を登録し、`adapter.bot.online` ライフサイクルイベントをトリガー |
| `disconnect` | Bot 断開 | Bot をオフラインにマークし、`adapter.bot.offline` ライフサイクルイベントをトリガー |
| `heartbeat` | Bot ハートビート | Bot のアクティブ時間とメタ情報を更新 |

### アダプタが Meta イベントを送信

送信方法（`emit_meta()` で1行送信、ハートビートイベントと手動構造化フォーマット）は[アダプタのベストプラクティス - Bot 状態管理と Meta イベント](best-practices.md#bot-状態管理と-meta-イベント)を参照してください。

### `self` フィールドの拡張情報

`self` フィールドは必須の `platform` と `user_id` の他に、以下のオプションフィールドをサポートします：

| フィールド | 説明 |
|---|---|
| `user_name` | Bot ユーザー名 |
| `nickname` | Bot ニックネーム |
| `avatar` | Bot アイコン URL |
| `account_id` | 多アカウント識別子 |

### Bot 状態の照会

照会 API（`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`）は[アダプタシステム API - Bot 状態管理](../../api-reference/adapter-system.md#bot-状態管理)を参照してください。

### Bot ライフサイクルの監視

`adapter.bot.online` / `adapter.bot.offline` ライフサイクルイベントの表と監視例は[アダプタシステム API - Bot 状態管理](../../api-reference/adapter-system.md#bot-状態管理)を参照してください。

## 関連ドキュメント

### 実装面の詳細

- [SendDSL 詳解](send-dsl.md) - メッセージ送信を学ぶ
- [アダプタのベストプラクティス](best-practices.md) - 高品質なアダプタを開発する

### 再び入門ステップを振り返る

- [アダプタ開発入門](getting-started.md) - 最初のアダプタを作成する