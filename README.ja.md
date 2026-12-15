<img src=".github/assets/mascot-hero.png" align="right" width="300" alt="ErisPulse" style="margin-left: 24px; margin-bottom: 16px; border-radius: 12px;" />

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

# ErisPulse

**一次書き込み、QQ / Telegram / Kook / 雲湖 / 微信公式アカウント / OneBot12 / ... など、複数プラットフォームにデプロイ。**

OneBot12 標準インターフェースを基盤とした、イベント駆動型のモジュール化された非同期ロボットフレームワーク。ビジネスロジックは一度だけ記述し、アダプターが各プラットフォームの差異を抽象化する。プラグインシステム、ホットリロード、および完全な開発者ツールチェーンがすぐに使用可能。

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
  <a href="https://www.erisdev.com"><img src="https://img.shields.io/badge/ドキュメント-erisdev.com-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="ドキュメント"></a>
  <a href="https://deepwiki.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/DeepWiki-ErisPulse-8A2BE2?style=for-the-badge&logo=readthedocs&logoColor=white" alt="DeepWiki"></a>
  <a href="https://www.erisdev.com/#market"><img src="https://img.shields.io/badge/モジュール市場-erisdev.com-C724B1?style=for-the-badge&logo=webpack&logoColor=white" alt="モジュール市場"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/discussions"><img src="https://img.shields.io/badge/GitHub-ディスカッション-181717?style=for-the-badge&logo=github" alt="ディスカッション"></a>
</p>

<br clear="both">

---

<div align="center">

### 主な特徴

</div>

<table>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_event_driven.png.png" width="50" alt="イベント駆動アーキテクチャ" /></td><td width="12"></td><td><img src=".github/assets/eris/event.gif" width="64" alt="" /></td></tr></table>

### イベント駆動アーキテクチャ

OneBot12 の統一イベントモデルに基づき、1 つのハンドラで全てのアダプターに対応

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_cross_platform.png.png" width="50" alt="クロスプラットフォーム互換性" /></td><td width="12"></td><td><img src=".github/assets/eris/cross-platform.gif" width="64" alt="" /></td></tr></table>

### クロスプラットフォーム互換性

QQ / Telegram / Kook / 雲湖 など 15 以上のプラットフォームに対応、ビジネスロジックは変更なし

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_modular.png" width="50" alt="モジュール化設計" /></td><td width="12"></td><td><img src=".github/assets/eris/modular.gif" width="64" alt="" /></td></tr></table>

### モジュール化設計

プラグインのホットプラグイン/プラグアウトが可能で、再起動不要、作用域はプラットフォーム / Bot / 会話単位で管理

</td>
</tr>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_hot_reload.png" width="50" alt="ホットリロード" /></td><td width="12"></td><td><img src=".github/assets/eris/hot-reload.gif" width="64" alt="" /></td></tr></table>

### ホットリロード

保存すると即座に有効化、ホットリロードは軽量で無感覚

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_ai_assist.png" width="50" alt="AI補助" /></td><td width="12"></td><td><img src=".github/assets/eris/ai-assist.gif" width="64" alt="" /></td></tr></table>

### AI補助

自然言語で要件を記述し、直接使用可能なモジュールを生成

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_lightweight.png" width="50" alt="シンプルでエレガント" /></td><td width="12"></td><td><img src=".github/assets/eris/lightweight.gif" width="64" alt="" /></td></tr></table>

### シンプルでエレガント

チェーン式 API：@ユーザー、返信、再試行、一括送信を 1 行で完了

</td>
</tr>
</table>

---

## 動作原理

ErisPulse はアダプタ層を介してプラットフォームの差異を抽象化し、ビジネスコードはイベント自体のみを意識するようにします。

```mermaid
graph LR
    P["15+ プラットフォーム<br/>QQ · Telegram · Kook · 雲湖 · 微信公眾號 · メール · Webhook ..."]
    A["アダプタ層<br/>ネイティブプロトコル → OneBot12 標準イベント"]
    Event["Event イベントバス<br/>ミドルウェア → 分散 command/message/notice/request/meta"]
    M["ビジネスモジュール<br/>@command / @message ハンドラ · あなたのモジュール"]
    P --> A --> Event --> M
    M -.->|"event.reply() / SendDSL"| Event
```

- **アダプタ層**は各プラットフォームのネイティブプロトコルを OneBot12 標準イベントに変換し、ビジネスモジュールはプラットフォームの差異を見えなくします。
- **Event バス**はミドルウェアチェーンを実行した後、イベントの種類に応じて5種類のハンドラに分散します。
- **あなたのコード**はデコレータを使ってイベントをサブスクライブし、`event.reply()` または SendDSL を使って返信します。返信メッセージは同じ経路を逆流してプラットフォームに送り返されます。

モジュールの構成、初期化プロセス、ライフサイクルイベントなどの設計詳細については、[アーキテクチャ概要](docs/ja/architecture.md)をご覧ください。

## 快速開始

### 一鍵インストールスクリプト（推奨）

インストールスクリプトは、環境（Docker、Python、uv）を自動的に検出し、最も適切なインストール方法を選択して導きます。多言語（中国語/English/日本語/Русский/繁體中文）をサポートしています。

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> macOS に付属の bash は 3.2 であるため、`brew install bash` を先に実行する必要があります。

<table>
<tr>
<td align="center" width="50%">

**Docker インストールデモ**

<a href="https://asciinema.org/a/wer52CAbD3IAnpR5"><img src=".github/assets/install/install_docker.svg" alt="ErisPulse Docker インストールデモ" width="100%"></a>

</td>
<td align="center" width="50%">

**uv tool インストールデモ**

<a href="https://asciinema.org/a/baydIQctPL4p7TX1"><img src=".github/assets/install/install_uv_tool.svg" alt="ErisPulse uv tool インストールデモ" width="100%"></a>

</td>
</tr>
</table>

### Docker を使用する（推奨）

```bash
docker pull erispulse/erispulse:latest
```

<details>
<summary>Docker Hub が利用できない場合？</summary>

Docker Hub にアクセスできない場合は、GitHub Container Registry を使用できます：

```bash
docker pull ghcr.io/erispulse/erispulse:latest
```

ghcr.io のイメージを使用する場合、`docker-compose.yml` の image を変更する必要があります：
```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

<details>
<summary>クイックスタート</summary>

```bash
# docker-compose.yml をダウンロード
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# Dashboard のログイントークンを設定して起動
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

起動後、`http://<host>:8000/Dashboard` にアクセスし、設定したトークンで Dashboard 管理パネルにログインします。

> イメージには ErisPulse フレームワークと Dashboard 管理パネルが内蔵されており、`linux/amd64` および `linux/arm64` アーキテクチャをサポートしています。
>
> **永続化**：設定ファイルとインストール済みのモジュール/アダプターは、ホストマシンにボリュームマウントされて永続化され、コンテナの再起動後も失われません。フレームワーク自体の更新は Dashboard でホットアップデートされます。

</details>

<details>
<summary>Docker 環境変数</summary>

| 変数 | デフォルト値 | 説明 |
|------|--------|------|
| `ERISPULSE_DASHBOARD_TOKEN` | 空 | Dashboard のログイントークン（設定すると自動的に設定ファイルに書き込まれます）|
| `ERISPULSE_PORT` | `8000` | Dashboard のポートマッピング |
| `ERISPULSE_TAG` | `latest` | イメージタグ、`dev` に設定するとプレリリースイメージを使用します |
| `CONTAINER_NAME` | `erispulse` | コンテナ名 |
| `TZ` | `Asia/Shanghai` | コンテナのタイムゾーン |
| `LANG` | `en_US.UTF-8` | システム言語、起動時のインターフェース言語を自動検出します |
| `ERISPULSE_LANG` | 空 | 起動時のインターフェース言語を強制設定：`zh` / `zh_TW` / `en` / `ja` / `ru`（`LANG` を上書きします）|

</details>

### 1Panel アプリストア

[1Panel](https://1panel.cn) アプリストアから ErisPulse をワンクリックでインストールできます。詳しくは [ErisPulse-1Panel](https://github.com/ErisPulse/ErisPulse-1Panel) を参照してください。

```bash
bash <(curl -sL https://get-1panel.erisdev.com/install.sh)
```

ErisPulse は 1Panel のサードパーティアプリストアに登録されており、[okxlin/appstore](https://github.com/okxlin/appstore) サードパーティリポジトリを使用してインストールできます。

### pip を使用してインストール

```bash
pip install ErisPulse
```

`epsdk` をグローバルなコマンドラインツールとして使用したい場合、仮想環境にインストールせずに `uv tool install` を推奨します：

```bash
uv tool install ErisPulse
```

> 上記の一鍵インストールスクリプトを使用することもでき、環境を自動的に検出して設定を導きます（スクリプトメニューには「グローバル CLI インストール（uv tool）」の方法も提供されています）。

### プロジェクトの初期化

```bash
# インタラクティブな初期化
epsdk init

# 快速初期化（プロジェクト名を指定）
epsdk init -q -n my_bot
```

### 最初のロボットを作成する

`main.py` ファイルを作成します：

<table>
<tr>
<td width="50%" valign="top">

**コマンドハンドラー**

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="挨拶メッセージを送信")
async def hello_handler(event):
    user_name = event.get_user_nickname() or "友達"
    await event.reply(f"こんにちは、{user_name}！")

@command("ping", help="ロボットがオンラインかどうかをテスト")
async def ping_handler(event):
    await event.reply("Pong！ロボットは正常に動作しています。")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

</td>
<td width="50%" valign="top">

**効果の説明**

`/hello` を送信

ロボットの返信：`こんにちは、{ユーザー名}！`

---

`/ping` を送信

ロボットの返信：`Pong！ロボットは正常に動作しています。`

---

**実行方法**

```bash
epsdk run main.py
# または開発モード
epsdk run main.py --reload
```

</td>
</tr>
</table>

詳細な説明は以下のドキュメントを参照してください：
- [クイックスタートガイド](docs/ja/quick-start.md)
- [入門ガイド](docs/ja/getting-started/)

---

## 同じコード。複数のプラットフォーム。

*まったく同じコマンドハンドラ。異なるプラットフォーム。ビジネスロジックを一切変更することなく。*

<table>
<tr>
<td align="center" width="33%">

**Kook**

<img src=".github/assets/demo-kook.png" alt="Kook デモ" />

</td>
<td align="center" width="33%">

**QQ**

<img src=".github/assets/demo-qq.png" alt="QQ デモ" />

</td>
<td align="center" width="33%">

**云湖**

<img src=".github/assets/demo-yunhu.png" alt="云湖 デモ" />

</td>
</tr>
</table>

## 生態系モジュール

公式とコミュニティが共同でメンテナンスしているモジュールエコシステム——[Dashboard](https://github.com/ErisPulse/ErisPulse-Dashboard) 管理パネル、[MyServer](https://github.com/wsu2059q/ErisPulse-MyServer) チャット内のAI原生のサーバールーム、[QvQChat](https://github.com/wsu2059q/ErisPulse-QvQChat) AIエージェントモジュール、および数十のコミュニティが提供する機能モジュール：

<table>
<tr>
<td align="center" width="33%">

**Dashboard** — Web管理パネル

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse-Dashboard/main/.github/assets/overview.png" alt="Dashboard" />

</td>
<td align="center" width="33%">

**MyServer** — チャット内のAI原生のサーバールーム

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-MyServer/main/.github/assets/console.png" alt="MyServer" />

</td>
<td align="center" width="33%">

**QvQChat** — AIエージェントモジュール

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-QvQChat/main/.github/assets/fleet-demo.png" alt="QvQChat" />

</td>
</tr>
</table>

モジュールマーケット: https://www.erisdev.com/#market

---

## 鏈式送信 DSL

@ ユーザー、返信、再試行、タイムアウト、成功コールバック — 複雑な送信ロジックを、1 つのチェーンで完結：

```python
yunhu = sdk.adapter.get("yunhu")

# 単発送信：@ユーザー + 返信 + 再試行 + 成功コールバック
await (yunhu.Send.To("group", "123").At("456").Reply("msg_789")
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("送信成功！")).Text("你好"))

# バッチ送信：1 つのチェーンで複数のメッセージを送信
results = await (yunhu.Send.To("user", "123").Build()
                 .Text("通知一").Image("pic.jpg").Retry(2).send_all())
```

> Hook / Retry / Timeout / OnProgress / Defer / Build などのすべてのチェーンメソッドは、[SendDSL ドキュメント](docs/ja/developer-guide/adapters/send-dsl.md)をご覧ください。

---

## 複数ラウンドの対話の例

会話の状態を自分で管理することなく、情報を収集、入力の検証、送信の確認が可能です。

```python
from ErisPulse.Core.Event import command

@command("register")
async def register_handler(event):
    conv = event.conversation(timeout=60)
    await conv.say("ようこそ登録へ！")
    data = await conv.collect([
        {"key": "name", "prompt": "名前を入力してください"},
        {"key": "age", "prompt": "年齢を入力してください",
         "validator": lambda e: e.get_text().strip().isdigit(),
         "retry_prompt": "年齢は数字でなければなりません。もう一度入力してください"},
    ])
    if data and await conv.confirm(f"登録を確認しますか？名前: {data['name']}, 年齢: {data['age']}"):
        await event.reply(f"登録に成功しました！{data['name']}さん、ようこそ！")
```

> 選択肢による質問（choose）、分岐およびジャンプ（branch / goto）、永続化など、完全な機能については、[Conversation 複数ラウンドの対話](docs/ja/advanced/conversation.md) を参照してください。

---

## コアモジュール

`sdk` のエントリーポイントで、すべてのコア機能をつなぎます。

```mermaid
graph LR
    SDK["sdk 統一エントリーポイント"]
    SDK --> Ext["イベントと拡張機能<br/>Event · Adapter · Module · SendDSL"]
    SDK --> Infra["インフラストラクチャ<br/>Router · Storage · Config"]
    SDK --> Runtime["実行時<br/>Lifecycle · Logger · HttpClient"]
```

| モジュール | 説明 |
|------|------|
| **Event** | イベントシステム。command / message / notice / request / meta の 5 種類のイベントと、Conversation 多段対話機能を提供します。|
| **Adapter** | アダプタ管理。BaseAdapter 基底クラスでイベントの変換と SendDSL 送信を統一。QQ / Telegram / Kook / 云湖 / 微信公众号 等 15 以上のプラットフォームに対応します。|
| **Module** | モジュール管理。BaseModule 基底クラス + 依存関係の宣言とトポロジカルソートによるロード。|
| **SendDSL** | 鏈式送信。@/返信/再試行/タイムアウト/一括送信などの複雑なロジックを 1 行で実行できます。|
| **Router** | HTTP/WebSocket ルーティングシステム（FastAPI + Uvicorn）|
| **Storage** | SQLite を基盤としたキーバリューストレージ + 一般的な SQL 鏈式クエリ |
| **Config** | TOML 形式の設定管理 |
| **Lifecycle** | ライフサイクルイベントフック（core.init / adapter.* / module.*）|
| **Logger** | モジュール化されたログシステム。サブロガーもサポートします。|
| **HttpClient** | 統一された HTTP/WS クライアント（aiohttp を基盤）。再試行機能と ErisPulse 例外体系を内蔵しています。|

初期化プロセス、ライフサイクルイベント、モジュールロード戦略などの詳細な設計については、[アーキテクチャ概要](docs/ja/architecture.md)をご覧ください。

## スコープ（Scope）—— 3次元の権限制御面

モジュールのコードを一切変更せず、設定で「どの範囲で有効か」を一括で宣言：

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]           # ① モジュール次元：このプラットフォームではこれらのモジュールのみ有効（glob / 正規表現）

[ErisPulse.scope.identity.users.onebot11]
deny = ["u_bad", "spam_*"]            # ② 身元次元：ブラックリストのユーザーのイベントは直接破棄

[ErisPulse.scope.actions.MyModule]
send = { allow = ["Text"] }           # ③ 出力次元：このモジュールはテキストのみ送信可能
api = { deny = ["set_*", "leave_*"] } #    管理系APIは禁止
```

```python
# 実行時にも呼び出し可能で、即座に有効（ドット区切りパスの辞書式読み書きが可能）
sdk.scope.set_action("MyModule", "api", deny=["set_*"])
```

> 詳しくは [作用域（scope）](docs/ja/advanced/scope.md) を参照

---

## イベントオーバーライド —— モジュールのコードを変更せず、任意のイベントタイプの動作を上書き

トリガーの単語を変更したり、コマンドに管理者制限を追加したり、モジュールのソースコードを変更せずに、設定を反映させることができます：

```toml
# メッセージハンドラのトリガー条件を上書き（コード内の条件とANDで結合；meta/message/notice/request/commandの全タイプをサポート）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# コマンド実装のパラメータを上書き（master / hidden / aliases / prefixなど、ユーザーの設定が優先）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
```

> 詳細は [イベント覆写](docs/ja/getting-started/event-handling.md) を参照してください。

---

## エコシステム

ErisPulse は単なるフレームワークではありません。インストール後すぐに始められ、ゼロから車輪を作らなくても済みます。

<table>
<tr>
<td align="center" width="25%">

**フレームワーク**

コアランタイム

イベントとメッセージの統一モデル

</td>
<td align="center" width="25%">

**ダッシュボード**

可視化管理

プラグイン・ログ・設定

[オンラインデモ →](https://dashdemo.erisdev.com/)

</td>
<td align="center" width="25%">

**AI ビルダー**

自然言語 → 使用可能なモジュール

[今すぐ体験 →](https://builder.erisdev.com)

</td>
<td align="center" width="25%">

**モジュールマーケット**

即座に使用可能なプラグイン

[モジュールを閲覧 →](https://www.erisdev.com/#market)

</td>
</tr>
<tr>
<td align="center" width="25%">

**アダプター**

15 以上のプラットフォーム接続

</td>
<td align="center" width="25%">

**ErisPulse-App**

公式のマルチエンドクライアント

スマートフォンで直接実行・デスクトップのトレイに常駐

[ダウンロード・インストール →](https://github.com/ErisPulse/ErisPulse-App/releases)

</td>
<td align="center" width="25%">

**Docker**

マルチアーキテクチャ対応

`erispulse/erispulse`

</td>
<td align="center" width="25%">

**ドキュメント & CLI**

[erisdev.com](https://www.erisdev.com)

`epsdk` フッターツール

</td>
</tr>
</table>

---

## サポートされているプラットフォーム

アダプターの貢献を歓迎します！どこから始めたらよいかわからない場合は、[貢献ガイド](docs/ja/contributing/README.md) をご覧ください。

| アダプター | 説明 |
|--------|------|
| <img src=".github/assets/adapter_logo/kook.svg" height="20" alt="Kook" /> [Kook](https://github.com/shanfishapp/ErisPulse-KookAdapter) | Kook（開黑啦）即時メッセージングプラットフォーム |
| <img src=".github/assets/adapter_logo/matrix.svg" height="20" alt="Matrix" /> [Matrix](https://github.com/ErisPulse/ErisPulse-MatrixAdapter) | Matrix 去中心化コミュニケーションプロトコル |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot11](https://github.com/ErisPulse/ErisPulse-OneBot11Adapter) | OneBot v11 一般的なロボットプロトコル |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot12](https://github.com/ErisPulse/ErisPulse-OneBot12Adapter) | OneBot v12 標準プロトコル |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [SnowLuma](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter) | SnowLuma バックエンド（NTQQ hook）を基にした OneBot v11 アダプター |
| <img src=".github/assets/adapter_logo/qqbot.svg" height="20" alt="QQ" /> [QQ](https://github.com/ErisPulse/ErisPulse-QQBotAdapter) | QQ 公式ロボットプラットフォーム |
| <img src=".github/assets/adapter_logo/sandbox.png" height="20" alt="Sandbox" /> [Sandbox](https://github.com/ErisPulse/ErisPulse-SandboxAdapter) | ウェブベースのデバッグ環境、実際のプラットフォームに接続する必要なし |
| <img src=".github/assets/adapter_logo/terminal.svg" height="20" alt="Terminal" /> [Terminal](https://github.com/ErisPulse/ErisPulse-TerminalAdapter) | コマンドライン上でチャット、ゼロ設定で開発・デバッグ |
| <img src=".github/assets/adapter_logo/telegram.svg" height="20" alt="Telegram" /> [Telegram](https://github.com/ErisPulse/ErisPulse-TelegramAdapter) | グローバルな即時メッセージングプラットフォーム |
| [Bilibili](https://github.com/ErisPulse/ErisPulse-BilibiliAdapter) | B 站のプライベートメッセージ、Cookie / スキャンログインの両方をサポート |
| <img src=".github/assets/adapter_logo/email.svg" height="20" alt="Email" /> [Email](https://github.com/ErisPulse/ErisPulse-EmailAdapter) | メールプロトコルの送受信アダプター |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [Yunhu](https://github.com/ErisPulse/ErisPulse-YunhuAdapter) | 企業向け即時メッセージングプラットフォーム（ロボット接続） |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [Yunhu User](https://github.com/wsu2059q/ErisPulse-YunhuUserAdapter) | Yunhu ユーザプロトコルに基づく接続アダプター |
| [Oopz](https://github.com/ErisPulse/ErisPulse-OopzAdapter) | Oopz 音声コミュニティ（コミュニティプロトコル、ユーザアカウント接続、サブアカウントの使用が推奨） |
| [花枫咖啡馆](https://github.com/ErisPulse/ErisPulse-Ideaura/) | Allons! \(・ω・) / |
| <img src=".github/assets/adapter_logo/discord.svg" height="20" alt="Discord" /> [Discord](https://github.com/ErisPulse/ErisPulse-DiscordAdapter) | グローバルなコミュニティコミュニケーションプラットフォーム、サーバー、チャンネル、プライベートメッセージをサポート |
| [Minecraft](https://github.com/ErisPulse/ErisPulse-MinecraftAdapter) | Minecraft Java 版サーバー（RCON）、コマンド実行とログの監視 |
| <img src=".github/assets/adapter_logo/webhook.svg" height="20" alt="Webhook" /> [Webhook](https://github.com/ErisPulse/ErisPulse-WebhookAdapter) | 一般的な HTTP ブリッジアダプター、任意のシステムと接続 |
| <img src=".github/assets/adapter_logo/wechatmp.svg" height="20" alt="WechatMp" /> [WeChat 公衆号](https://github.com/ErisPulse/ErisPulse-WechatMpAdapter) | WeChat 公式の公衆号プラットフォーム |
| [企業WeChat](https://github.com/ErisPulse/ErisPulse-WeComAdapter) | 企業WeChat 自作アプリのロボット、コールバック受信と自動メッセージ送信 |
| [WeChat ClawBot](https://github.com/ErisPulse/ErisPulse-WechatClaw) | WeChat 公式 ClawBot チャネル（iLink Bot API）、スキャンログインで個人アカウントと接続 |

アダプターの詳細については、[アダプター詳細](docs/ja/platform-guide/README.md) をご覧ください。

---


## コミュニティ

私たちと交流しましょう：

- Telegram: <https://t.me/ErisPulse>
- QQ グループ: <https://qm.qq.com/q/TOwnCmypcy>
- 雲湖グループ: <https://yhfx.jwznb.com/share?key=VWJL4fTWXepa&ts=1781889199>

このプロジェクトが役立つと思われますか？開発を継続するために[愛发电](https://ifdian.net/a/YingXinche)で私たちをサポートしてください！

## 賛助

ErisPulse は MIT ライセンスのオープンソースプロジェクトです。すべてのコードとドキュメントは永遠に無料でオープンソースであり、賛助はこの点を絶対に変えません。

[![ErisPulse Sponsors](https://raw.githubusercontent.com/ErisPulse/ErisPulse/Develop/v2/.github/assets/sponsors/sponsor-card.png)](https://ifdian.net/a/YingXinche)

---

## Star History

ErisPulse が役立った場合は、Star ⭐ を押していただければ幸いです。これは、他の開発者がプロジェクトに気づくための最も直接的な方法です。

[![Star History Chart](https://api.star-history.com/svg?repos=ErisPulse/ErisPulse&type=Date)](https://star-history.com/#ErisPulse/ErisPulse&Date)

---

### 貢献ガイド

ErisPulse プロジェクトの健全性は、皆様の貢献によって支えられています！私たちはあらゆる形態の貢献を歓迎します：

1. **問題の報告** — [GitHub Issues](https://github.com/ErisPulse/ErisPulse/issues) でバグ報告を投稿してください
2. **機能リクエスト** — [コミュニティの議論](https://github.com/ErisPulse/ErisPulse/discussions)を通じて新しいアイデアを提案してください
3. **コードの貢献** — PR を送る前に [コードスタイル](docs/ja/styleguide/) および [貢献ガイド](CONTRIBUTING.md) をご確認ください
4. **ドキュメントの改善** — ドキュメントとサンプルコードの充実を支援してください

**初めての貢献ですか？** ここから始めましょう 👉 [初めての貢献の実践](docs/ja/contributing/first-contribution.md)

[コミュニティの議論に参加する](https://github.com/ErisPulse/ErisPulse/discussions)

---

<div align="center">

### 謝辞

<img src=".github/assets/thanks.png" width="200" alt="感謝" />

コアアダプタの標準化層は、[OneBot12 規格](https://12.onebot.dev/)を参考にしており、その恩恵を受けています。

ErisPulse の初期の探求と成長は、雲湖開発者コミュニティの支援に深く支えられています。多くのアイデア、アダプタ、実践的な経験は、ここから生まれました。

また、ErisPulse、OneBot エコシステム、およびオープンソースコミュニティに貢献してくださったすべての開発者とプロジェクト作者に感謝いたします。

</div>