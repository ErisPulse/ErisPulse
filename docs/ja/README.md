# ErisPulse ドキュメント

ErisPulse は、イベント駆動型でモジュラーディスパッチ可能な非同期ロボットフレームワークです。業務コードは一度だけ書けば、アダプターを介して QQ、Telegram、Kook、雲湖など複数のプラットフォームに展開できます。プラグインシステム、ホットリロード、そして完全な開発者ツールチェーンがオプションで利用可能です。

> **初めて使う？** [5 分間で始める](quick-start.md)を見てください —— インストールから最初のロボットの実行まで、一連の流れを完結します。

---

## あなたの道を選択してください

目標に応じて、適切な学習パスを選択してください。各パスは、基本から応用へと順序づけられています。

> [!IMPORTANT]
> **すべてのドキュメントを読む必要はありません。** 大多数の開発者は、**L1コア5編**（約1–2時間）を順に読めば、90%の機能を自立して開発できます。残りのドキュメントは、特定の状況で必要なときに参照してください。各編の冒頭に「いつ読む必要があるか」が明記されています。
>
> **L1コア5編**：[モジュール開発入門](developer-guide/modules/getting-started.md) → [基本概念](getting-started/basic-concepts.md) → [Event 包装クラス](developer-guide/modules/event-wrapper.md) → [設定ファイルの説明](user-guide/configuration.md) → [例外のキャッチ](advanced/errors.md)
>
> アダプタ作成者の場合、さらに：[アダプタ開発入門](developer-guide/adapters/getting-started.md) → [イベント変換器](developer-guide/adapters/converter.md) → [SendDSL 詳解](developer-guide/adapters/send-dsl.md)

### 1. ロボットを使いたい

ロボットを起動し、モジュールをインストール、設定を行います。

| 進捗 | ドキュメント | 説明 |
|------|------|------|
| **① 入門** | [5分間で始める](quick-start.md) | インストール、初期化、実行 —— 唯一の入門ページ |
| App 直接インストール | [ErisPulse-App クライアント](ecosystem/app.md) | 公式の全プラットフォーム対応クライアント：スマートフォン / パソコンのグラフィカルインターフェースで直接実行・管理、ターミナルなし |
| ② 深入 | [最初のロボットを作成する](getting-started/first-bot.md) | 最初のコマンドハンドラの作成 |
| ③ 概念 | [基本概念](getting-started/basic-concepts.md) | アダプタ / モジュール / イベントの設計を理解する |
| ④ 実践 | [一般的なタスクの例](getting-started/common-tasks.md) | ストレージ、スケジューリング、権限制御 |
| 参考 | [設定ファイルの説明](user-guide/configuration.md) · [CLI コマンド](user-guide/cli-reference.md) · [デプロイガイド](user-guide/deployment.md) · [アップグレード・移行ガイド](user-guide/migration.md) · [FAQ](user-guide/faq.md) | アップグレード前に移行作業を確認；トラブルはまずFAQを参照 |
| 参考 | [プラットフォーム特徴ガイド](platform-guide/README.md) | 各プラットフォーム（雲湖 / QQ / Telegram…）の違い |

### 2. モジュール / アダプタを開発したい

ErisPulse 用に配布可能な拡張機能を開発します。

| タイプ | 入門 | 応用 |
|------|------|------|
| **モジュール開発**（推奨） | [モジュール開発入門](developer-guide/modules/getting-started.md) | [コア概念](developer-guide/modules/core-concepts.md) · [Event 包装クラス](developer-guide/modules/event-wrapper.md) · [ベストプラクティス](developer-guide/modules/best-practices.md) |
| **アダプタ開発** | [アダプタ開発入門](developer-guide/adapters/getting-started.md) | [コア概念](developer-guide/adapters/core-concepts.md) · [SendDSL 詳解](developer-guide/adapters/send-dsl.md) · [イベント変換器](developer-guide/adapters/converter.md) · [ベストプラクティス](developer-guide/adapters/best-practices.md) |
| **ストレージドライバ開発** | [ストレージドライバ開発入門](developer-guide/drivers/getting-started.md) | [コア概念](developer-guide/drivers/core-concepts.md) · [ベストプラクティス](developer-guide/drivers/best-practices.md) |
| **CLI 拡張開発** | [CLI 拡張開発入門](developer-guide/cli/getting-started.md) | [コア概念](developer-guide/cli/core-concepts.md) · [ベストプラクティス](developer-guide/cli/best-practices.md) |
| **技術規格** | [規格仕様の概要](standards/README.md) | [OB12 基準と拡張のリリースプロセス](standards/standardization-guide.md) · [セッションタイプ](standards/session-types.md) · [イベント変換](standards/event-conversion.md) · [API アクション](standards/api-action-spec.md) · [アクションのオーバーライド対照表](standards/action-coverage.md) · [送信方法](standards/send-method-spec.md) · [API レスポンス](standards/api-response.md) · [リクエスト操作](standards/request-action-spec.md) |
| **テストとトラブルシューティング** | [モジュールテスト（ErisPulse-Testing）](developer-guide/testing.md) | モジュールがなぜトリガーされないかを分岐で検証 |
| **リリース** | [リリースとモジュールストア](developer-guide/publishing.md) | 作品を PyPI とモジュールストアにリリースする |

### 3. フレームワークの内部構造を深く理解したい

フレームワークの内部がどのように動作しているかを理解します。まずアーキテクチャと API リファレンスを確認し、次に以下の対照表から該当するトピックに進んでください。

**アーキテクチャと API リファレンス**

| ドキュメント | 説明 |
|------|------|
| [アーキテクチャ概要](architecture.md) | 可視化図：コアアーキテクチャ、初期化フロー、イベント処理、ライフサイクル、モジュールロード戦略（`activate_on` イベント駆動のラグジュアリー起動）、ローカルプラグインフォルダとモジュールのホットリロードアーキテクチャ（すべてのモジュールソースをサポート） |
| [イベントシステム](api-reference/event-system.md) | 5大イベントの完全な API |
| [アダプタシステム](api-reference/adapter-system.md) | アダプタの登録、起動 / 停止、API 呼び出し |
| [コアモジュール](api-reference/core-modules.md) | Storage / Config / Logger / Router などの基本機能 |

**L2 必読（プロフェッショナルなモジュール開発には欠かせない）**

| ドキュメント | 説明 |
|------|------|
| [スコープ（scope）](advanced/scope.md) | 3次元スコープ制御：モジュールの可用性 / イベントのアクセス制限 / 出力アクションの制限（メソッドレベルの細かいルール、バインディングの継承 merge を含む） |
| [所有権（owner）システム](advanced/ownership.md) | リソースの所有と自動回収：owner コンテキスト、所有リソースの全貌、アンロード時のクリーンアップ、設計境界とモジュール作成者ガイド |
| [ライフサイクル管理](advanced/lifecycle.md) | ライフサイクルイベントシステム：モジュール / アダプタのロード、アンロード、リロード、無効化時のそれぞれの処理 |
| [インタラクションセッションシステム](advanced/interaction.md) | wait_reply の完全解説、セッションタイマー（remind/escalate）、複数ルートの待機（select）、セッションの排他リース、受信箱、メッセージトランザクション、リンクトレース |

**状況別分類（必要に応じて参照）**

| 分類 | ドキュメント | 1編目を理解しないと失敗するポイント |
|------|------|------|
| 実行と起動 | [起動フローと手動制御](advanced/startup.md) · [ラグジュアリー起動](advanced/lazy-loading.md) | 起動の流れ（Finder / Loader / Manager / Router）を理解しないと、モジュールのロード失敗時にログをただ見ているだけになる |
| 通信と接続 | [モジュール間通信](advanced/module-communication.md) · [接続プールとブロードキャスト](advanced/connections.md) · [ルーティングシステム](advanced/router.md) | サービス契約（`meta.services`）のホワイトリストを理解しないと、`module.call` が `ServiceNotProvidedError` で拒否され、原因が分からないままになる |
| データストレージ | [ストレージバックエンド](advanced/storage-backends.md) · [SQL ビルダー](advanced/sql-builder.md) · [ネットワーククライアント](advanced/client.md) | 接続失敗のクールダウン期間の意味を理解しないと、データベースの不安定性で「フレームワークが落ちた」と誤解する（実際はストレージ操作が失敗し、クールダウン後に自動的に再接続される） |
| メッセージと会話 | [Conversation 多段会話](advanced/conversation.md) · [セッション受信箱](advanced/transcript.md) · [イベントレコード](advanced/records.md) · [MessageBuilder](advanced/message-builder.md) · [国際化](advanced/i18n.md) | セッションの排他リースを理解しないと、2つのモジュールが同じユーザーの返信を同時に待つと、お互いにキャンセルされる |
| パフォーマンス観測 | [パフォーマンスのベンチマークとチューニング](advanced/performance.md) | 部署前にベンチマークの数値を確認しないと、容量計画がすべて推測になる；アップグレード後に回帰テストをしないと、パフォーマンスの低下に気づかない |
| グレーディングと影モジュール | [影モジュールとグレーディングの正式化](advanced/shadow.md) | 5つの隔離ゲートを理解しないで正式化すると、影モジュールの出力が本番ユーザーに外漏れする |

**概念関係表**

どのサブシステムが何を担当しているかが分からないときは、この表を参照してください。

| サブシステム | 回答する問題 | 一言口訣 |
|--------|------------|-----------|
| [通信](advanced/module-communication.md)（module-communication） | モジュール間でどのように相互に呼び出したり、イベントを送信したりしますか？ | 跨モジュールは `module.call` を使用；相手が `meta.services` を宣言している場合は、ホワイトリスト内のメソッドのみ呼び出せる |
| [権限](advanced/scope.md)（scope） | どのユーザーがこのモジュールを使えるか、どのユーザーがイベントをトリガーできるか、どのアクションが実行できるか？ | 3つのゲート——モジュールのバインディング、身分のアクセス制限、出力の制限、すべてはユーザーの設定で決まる |
| [所有](advanced/ownership.md)（ownership） | モジュールがアンロードされた後、その開いた接続、タイマー、サブスクリプションはどこに行きますか？ | 登録した者が所有し、アンロード時にリソースを回収、ホワッティングなリソースを残さない |
| [ラグジュアリー起動と休眠](advanced/lazy-loading.md)（lazy-loading） | モジュールはいつ実際にロードされ、放置された後はどこに行きますか？ | `activate_on` が使われるまで起動せず、`dormant_after` で放置されたら休眠 |
| [インタラクション](advanced/interaction.md)（interaction） | ユーザーからの次の返信をどのように待つのか、複数段の収集はどのように書くのか？ | `wait_reply` で1つを待つ、`.got()` で複数段を連鎖収集、リースで競合を防ぐ |
| [影モジュールとグレーディング](advanced/shadow.md)（shadow） | 新しいモジュールを本番に影響を与えない状態で試験的に実行するには？ | 影モジュールはコピーを受け取り、出力は記録のみ、`promote` で人間が確認して正式化 |
| [ストレージ](advanced/storage-backends.md)（storage-backends） | データはどこに保存され、バックエンドはどのように切り替えますか？ | 同じストレージ API を使用し、sqlite / mysql / postgres は設定で切り替え |

### 4. エコシステムと公式クライアント

公式クライアント + 必要に応じてインストール可能なエコシステムモジュール（フレームワークの内蔵機能ではありません）。

| ドキュメント | 説明 |
|------|------|
| [エコシステム概要](ecosystem/README.md) | エコシステムモジュールのインストール方法、なぜこれらが内蔵機能ではないのか |
| [ErisPulse-QvQChat](ecosystem/qvqchat.md) | 一般的なインテリジェントエージェントモジュール：ツールループ / MCP / 長期記憶 / 知識ベース、サービスを宣言したモジュールは自動的にAIツールとなる |
| [ErisPulse-ApiMCP](ecosystem/apimcp.md) | ロボットをMCPツールとして逆に公開し、ClaudeなどのAIクライアントが直接操作できるようにする |
| [ErisPulse-App](ecosystem/app.md) | 公式の全プラットフォーム対応クライアント（Android / Windows / Linux / macOS）：ネイティブインターフェースで複数のインスタンスを管理、**スマートフォンで直接実行**、デスクトップのトレイに常駐 |
| [ErisPulse ワークベンチ](ecosystem/workbench.md) | 統一されたアカウントセンター：モジュールの収録と認証、`plugin-xxx.erisdev.com` のホスティングドメイン、アクセストークンとOAuthログインの統合（オンラインサービス、インストール不要） |
| [ErisPulse ダッシュボード](ecosystem/dashboard.md) | Web管理パネル + ウィンドウ登録API（モジュールはサイドバーに独自ページを登録可能） |
| [ErisPulse-Cron](ecosystem/cron.md) | タイマーのスケジューラーモジュール：一回限り / 間隔 / Cron式、コールバックパラメータ、SQLite永続化、他のモジュールがコールバックを委任できる |
| [ErisPulse-Takumi](ecosystem/takumi.md) | 画像レンダリング（HTML / ノードツリー / SVG / アニメーション、内蔵中英文字体） |

### 5. ErisPulse に貢献したい

フレームワークをより良くする

| ドキュメント | 説明 |
|------|------|
| [ErisPulse への貢献](contributing/README.md) | 貢献方法の概要：ドキュメント / i18n / バグ / モジュール / アダプタ |
| [初めての貢献](contributing/first-contribution.md) | Fork からPRの提出まで |

---
[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

## 高度な機能のバージョン別速見表

バージョンの互換性を判断するとき、または古いプロジェクトを引き継いで「この機能がどのバージョンで導入されたのか」を知りたいときに、この表を参照してください（リポジトリのルートにある [CHANGELOG.md](https://github.com/ErisPulse/ErisPulse/blob/main/CHANGELOG.md) の各バージョンの項目を基準とします）。

| バージョン | 導入された機能 |
|------------|----------------|
| **2.7** | プロダクション基盤：OneBot12 標準化ベースクラス（`ApiDSL` / `BaseConverter`）、設定のホットアップデートシステム化、優雅なシャットダウンと SIGTERM/SIGHUP シグナル処理、環境変数による設定の上書き、ライフサイクルコールバックフック、Web スタックのラグジュアスロード；2.7.1 では設定の書き込みの信頼性と GC の世代管理を補強 |
| **2.8** | 権限と通信の基盤：スコープの3次元体系（scope）、インタラクションセッションのインフラ（リース / チェックポイント / メッセージトランザクション / セッション受信箱 transcript）、モジュール間の RPC 協定化（`module.call` / `meta.services` サービス契約 / 定向イベント emit(to=)）、複数バックエンドの非同期ストレージ（sqlite / mysql / postgres、接続失敗でフレームワークをブロックしない）、所有権のクリーンアップ、設定のコメント保持；2.8.x 後のバージョンでは CLI フットスターター、サブコマンドなどを整備 |
| **2.9** | 「モジュール開発体験」メインライン（EPRFC-2026-001）：宣言的コマンドパラメータ（`args=` / `options=`）とコマンド管理（`cooldown=` / `rate_limit=`）、統一された依存注入（`Depends`）、ミドルウェアによるイベントの拒否権、内蔵 ORM（自動マイグレーション + 関係マッピング）、影モジュールのグレーディングプロセス、配布決定チェーンのトレースとトラブルシューティング、正式に Python 3.14 をサポート |
| **2.10** | 「接続」を一等のリソースとして扱う（`connections` 登録表：ブロードキャスト / ビジネスグループ / 跨モジュールの再利用 / アンロード時の自動回収）、ルートインポート契約（一般的な API はすべて `from ErisPulse import` で利用可能）、所有権体系の補完、受信箱の保持ポリシーのランタイムオーバーライド；2.10.2 ではアダプターのローカルプラグインディレクトリ（`plugins/`）+ `epsdk create pack` + tomlclass による無損失設定書き込み |
| **2.11**（dev） | 「コードを変更 → 効果を確認」の開発ループ：ホットリロードのデフォルトで全量意味（構文検査 + コードアイデンティティ確認 + 依存者連鎖再インポート）、ラグジュアスロードと休眠（`dormant_after`）、アダプターのコードレベルホットリロード（`sdk.adapter.reload`）、`.got()` コマンドフローサポート、`epsdk stop` / `restart` によるランタイム制御 |
| **2.12**（dev） | ライフサイクルの管理と運用性の向上：ネストされたライフサイクル（`ownership.nest()`）、細かいホットリロード（単一モジュール/アダプターの判定、フレームワークのソース変更はプロセス再起動）、バックグラウンドタスクの未発送キュー、イベント配布チェーンのアカウント自動バインディング（`send_context` / `api_context` / `request_context` 同口径、複数アカウントモジュールは変更なし）、跨アカウントの重複受理関連（`framework.cross_account_policy`）、影モジュール whl 取得と永続化による本番移行の完結、コンテナ内 `epsdk restart` によるプロセス内ソフトリスタート、`SendDSL.Location()` |

## 開発方法

ErisPulse は2つの開発方法をサポートしています：

- **モジュール開発（推奨）**：独立したモジュールパッケージを作成し、パッケージマネージャーでインストールすることで、配布や管理が容易です。
- **埋め込み開発**：プロジェクト内で直接ハンドラを書く方法で、迅速なプロトタイプ開発に適しています。詳しくは [5 分間で始める](quick-start.md) を参照してください。

## その他

- [ドキュメントスタイルガイド](styleguide/docstring.md) — ドキュメントを貢献する際の書式規則
- [ErisPulse に貢献する](contributing/README.md) — プロジェクトの共同開発への入口
- [AI支援開発](ai-support/README.md) — AIプログラミングアシスタントに使用するプロジェクトのプロンプト

## ヘルプの取得

- GitHub リポジトリ: [https://github.com/ErisPulse/ErisPulse](https://github.com/ErisPulse/ErisPulse)
- バグ報告: Issue を作成
- 技術的な議論: Discussions を参照

## 関連リンク

- [OneBot12 標準](https://12.onebot.dev/)
- [雲湖公式ドキュメント](https://www.yhchat.com/document/)
- [Telegram Bot API](https://core.telegram.org/bots/api)