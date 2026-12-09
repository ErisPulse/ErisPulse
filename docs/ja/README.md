# ErisPulse ドキュメント

ErisPulse はイベント駆動型のモジュラーアシンクロナスなロボットフレームワークです。ビジネスコードは一度だけ書けば、アダプタを介して QQ、Telegram、Kook、雲湖など複数のプラットフォームにデプロイできます。プラグインシステム、ホットリロード、そして開発者向けの完全なツールチェーンがすぐに利用できます。

> **初めて使う？** [5分で始める](quick-start.md)を直接見てください — インストールから最初のロボットの実行まで、一連の流れを完了します。

---

## あなたの道を選ぶ

目的に応じて、適切な学習パスを選択してください。各パスは、基本から応用へと順序が整っています。

> [!IMPORTANT]
> **すべてのドキュメントを読む必要はありません。** 大多数の開発者は、**L1 核心五篇**（約1〜2時間）を順番に読めば、90%の機能を独自に開発できます。残りのドキュメントは、特定の状況での参照資料です。必要に応じて、各ページの冒頭に「このページを読む必要があるのはいつか」が明記されています。
>
> **L1 核心五篇**：[モジュール開発入門](developer-guide/modules/getting-started.md) → [基礎概念](getting-started/basic-concepts.md) → [Event 包装クラス](developer-guide/modules/event-wrapper.md) → [設定ファイルの説明](user-guide/configuration.md) → [例外のキャッチ](advanced/errors.md)
>
> また、アダプタ開発者は追加で：[アダプタ開発入門](developer-guide/adapters/getting-started.md) → [イベント変換器](developer-guide/adapters/converter.md) → [SendDSL 詳解](developer-guide/adapters/send-dsl.md) を読む必要があります。

### 1. ロボットを使いたい

ロボットを起動し、モジュールをインストール、設定を行う。

| 進捗 | ドキュメント | 説明 |
|------|------|------|
| **① 入門** | [5 分鐘で始める](quick-start.md) | インストール、初期化、実行 —— すべての出発点 |
| App 直接インストール | [ErisPulse-App クライアント](ecosystem/app.md) | 公式の全プラットフォーム対応クライアント：スマホ / PC でグラフィカルインターフェースで直接実行・管理、ターミナル不要 |
| ② 深入 | [最初のロボットを作成する](getting-started/first-bot.md) | 最初のコマンドハンドラを書く |
| ③ 概念 | [基礎概念](getting-started/basic-concepts.md) | アダプタ / モジュール / イベントの設計を理解する |
| ④ 実践 | [よくあるタスクの例](getting-started/common-tasks.md) | ストレージ、タイマー、権限制御 |
| 参考 | [設定ファイルの説明](user-guide/configuration.md) · [CLI コマンド](user-guide/cli-reference.md) · [デプロイガイド](user-guide/deployment.md) · [アップグレード・移行ガイド](user-guide/migration.md) · [よくある質問](user-guide/faq.md) | アップグレード前に移行作業を確認する；トラブルシューティングはまず FAQ を確認 |
| 参考 | [プラットフォーム特性ガイド](platform-guide/README.md) | 各プラットフォーム（云湖 / QQ / Telegram…）の違い |
| 選定 | [選定ガイド](showcase/README.md) | NoneBot2 / AstrBot / LangBot との比較と移行 |

### 2. モジュール / アダプタを開発したい

ErisPulse 用の拡張機能を開発する。

| タイプ | 入門 | 深入 |
|------|------|------|
| **モジュール開発**（推奨） | [モジュール開発入門](developer-guide/modules/getting-started.md) | [コアコンセプト](developer-guide/modules/core-concepts.md) · [Event 包装クラス](developer-guide/modules/event-wrapper.md) · [ベストプラクティス](developer-guide/modules/best-practices.md) |
| **アダプタ開発** | [アダプタ開発入門](developer-guide/adapters/getting-started.md) | [コアコンセプト](developer-guide/adapters/core-concepts.md) · [SendDSL 詳解](developer-guide/adapters/send-dsl.md) · [イベント変換器](developer-guide/adapters/converter.md) · [ベストプラクティス](developer-guide/adapters/best-practices.md) |
| **技術標準** | [標準規格概要](standards/README.md) | [OB12 基準と拡張リリースプロセス](standards/standardization-guide.md) · [セッションタイプ](standards/session-types.md) · [イベント変換](standards/event-conversion.md) · [API アクション](standards/api-action-spec.md) · [送信メソッド](standards/send-method-spec.md) · [API 応答](standards/api-response.md) · [リクエスト操作](standards/request-action-spec.md) |
| **テストとトラブルシューティング** | [モジュールテスト（ErisPulse-Testing）](developer-guide/testing.md) | モジュールがなぜトリガーされないかを分離して確認する |
| **公開** | [公開とモジュールストア](developer-guide/publishing.md) | 作品を PyPI とモジュールストアに公開する |

### 3. フレームワークの内部を詳しく知りたい

フレームワークの内部動作を理解する。まずアーキテクチャと API リファレンスを読む。その後、以下の対照表を参照して、各トピックに進む。

**アーキテクチャと API リファレンス**

| ドキュメント | 説明 |
|------|------|
| [アーキテクチャ概要](architecture.md) | 可視化図：コアアーキテクチャ、初期化プロセス、イベント処理、ライフサイクル、モジュールロード戦略（`activate_on` イベント駆動のラグジュアリー起動）、ローカルプラグインフォルダとモジュールのホットリロードアーキテクチャ（すべてのモジュールソースをサポート） |
| [イベントシステム](api-reference/event-system.md) | 5大イベントの完全な API |
| [アダプタシステム](api-reference/adapter-system.md) | アダプタの登録、起動・停止、API 呼び出し |
| [コアモジュール](api-reference/core-modules.md) | Storage / Config / Logger / Router などの基本機能 |

**L2 必読（プロダクションモジュールを開発するには避けて通れない）**

| ドキュメント | 説明 |
|------|------|
| [スコープ（scope）](advanced/scope.md) | 3次元スコープ制御：モジュールの可用性 / イベントのアクセス制限 / 出力アクションの制限（メソッドレベルの細かいルール、バインディング継承 merge 含む） |
| [所有権（owner）システム](advanced/ownership.md) | リソースの所有と自動回収：owner コンテキスト、所有リソースの全体像、アンロード時のクリーンアップ、設計の境界とモジュール開発者ガイド |
| [ライフサイクル管理](advanced/lifecycle.md) | ライフサイクルイベントシステム：モジュール / アダプタのロード、アンロード、リロード、無効化時のそれぞれの処理 |
| [対話セッションシステム](advanced/interaction.md) | wait_reply の全解説、セッションタイマー（remind/escalate）、多路待ち（select）、セッション排他リース、受信箱、メッセージトランザクション、リンク追跡 |

**状況別分類（必要に応じて参照）**

| 分類 | ドキュメント | 1番目のドキュメントを理解しないと陥る落とし穴 |
|------|------|------|
| 実行と起動 | [起動プロセスと手動制御](advanced/startup.md) · [ラグジュアリー起動](advanced/lazy-loading.md) | 起動の流れ（Finder / Loader / Manager / Router）を理解していないと、モジュールのロード失敗時にログを眺めるだけになってしまう |
| 通信と接続 | [モジュール間通信](advanced/module-communication.md) · [接続プールとブロードキャスト](advanced/connections.md) · [ルーティングシステム](advanced/router.md) | サービス契約（`meta.services`）ホワイトリストを理解していないと、`module.call` が `ServiceNotProvidedError` で拒否され、原因が分からないままになる |
| データストレージ | [ストレージバックエンド](advanced/storage-backends.md) · [SQL ビルダー](advanced/sql-builder.md) · [ネットワーククライアント](advanced/client.md) | 接続失敗のクールダウンの意味を理解していないと、データベースの不安定時に「フレームワークが落ちた」と誤解してしまう（実際はストレージ操作が失敗し、クールダウン後に自動的に再接続される） |
| メッセージと会話 | [Conversation 多輪対話](advanced/conversation.md) · [セッション受信箱](advanced/transcript.md) · [イベント台帳](advanced/records.md) · [MessageBuilder](advanced/message-builder.md) · [国際化](advanced/i18n.md) | 会話排他リースを理解していないと、2つのモジュールが同じユーザーの返信を同時に待つと、お互いにキャンセルしてしまう |
| パフォーマンス観測 | [パフォーマンスベンチマークとチューニング](advanced/performance.md) | 部署前にベンチマークの数値を見ないで容量計画を行うと、すべてが推測になる；アップグレード後に回帰テストを行わないと、パフォーマンスの低下に気づかない |
| グレーディングと影 | [影モジュールとグレーディングの転正](advanced/shadow.md) | 5つの隔離ゲートを理解せずに転正すると、影モジュールの出力が本物のユーザーに外漏れしてしまう |

**概念関係表**

どのサブシステムが何を担当しているか分からない場合は、この表を参照してください。

| サブシステム | 回答する問題 | 一言で覚える口訣 |
|--------|------------|-----------|
| [通信](advanced/module-communication.md)（module-communication） | モジュール間でどのように相互に呼び出し、イベントを送信するか？ | 跨モジュールは `module.call` を使う；相手が `meta.services` を宣言している場合は、ホワイトリスト内のメソッドのみを呼び出せる |
| [権限](advanced/scope.md)（scope） | 誰がこのモジュールを使えるか、誰がイベントをトリガーできるか、どのアクションが実行できるか？ | 3つのゲート——モジュールのバインディング、アイデンティティのアクセス、出力制限、すべてはユーザー設定で決定される |
| [所有](advanced/ownership.md)（ownership） | モジュールがアンロードされた後、その開いた接続、タイマー、サブスクリプションはどこに行くのか？ | 誰が登録したかが所有者となり、アンロード時にリソースは回収され、残りのリソースは残らない |
| [ラグジュアリー起動と休眠](advanced/lazy-loading.md)（lazy-loading） | モジュールはいつ実際のロードが行われ、無駄な状態になったらどこに行くのか？ | `activate_on` で使用されるまで起動せず、`dormant_after` で無駄な状態になったら休眠する |
| [対話](advanced/interaction.md)（interaction） | ユーザーからの次の返信を待つにはどうすればいいか、多輪の収集はどのように書くか？ | `wait_reply` で1つを待つ、`.got()` で連鎖的に複数を収集し、リースにより競合を防ぐ |
| [影とグレーディング](advanced/shadow.md)（shadow） | 新しいモジュールを本番環境に影響を与えることなく試行するにはどうすればいいか？ | 影モジュールはコピーを受け取り、出力は記録のみ、`promote` で人間が確認して転正する |
| [ストレージ](advanced/storage-backends.md)（storage-backends） | データはどこに保存され、バックエンドはどのように切り替えるか？ | 同じストレージ API を使用し、sqlite / mysql / postgres は設定で切り替えられる |

### 4. エコシステムと公式クライアント

公式クライアント + 必要に応じてインストール、すぐに使えるエコシステムモジュール（フレームワークの内蔵機能ではない）。

| ドキュメント | 説明 |
|------|------|
| [エコシステム概要](ecosystem/README.md) | エコシステムモジュールのインストール方法、なぜこれらの機能が内蔵されていないか |
| [ErisPulse-QvQChat](ecosystem/qvqchat.md) | 一般的なインテリジェントエージェントモジュール：ツールループ / MCP / 長期記憶 / 知識ベース、サービスを宣言したモジュールは自動的に AI ツールとなる |
| [ErisPulse-ApiMCP](ecosystem/apimcp.md) | ロボットを逆方向に MCP ツールとして公開し、Claude などの AI クライアントが直接操作できるようにする |
| [ErisPulse-App](ecosystem/app.md) | 公式の全プラットフォーム対応クライアント（Android / Windows / Linux / macOS）：ネイティブインターフェースで複数のインスタンスを管理、**スマホで直接実行**、デスクトップのトレイに常駐 |
| [ErisPulse ワークベンチ](ecosystem/workbench.md) | 統一されたアカウントセンター：モジュールの収録と認証、`plugin-xxx.erisdev.com` のホストドメイン、アクセストークンと OAuth ログインの統合（オンラインサービス、インストール不要） |
| [ErisPulse ダッシュボード](ecosystem/dashboard.md) | Web 管理パネル + ウィンドウ登録 API（モジュールはサイドバーにカスタムページを登録できる） |
| [ErisPulse クロン](ecosystem/cron.md) | タイマーのスケジューラモジュール：1回限り / 間隔 / Cron 表式、コールバックに引数を渡す、SQLite で永続化、他のモジュールがタイマーのコールバックを委託できる |
| [ErisPulse タクミ](ecosystem/takumi.md) | 画像レンダリング（HTML / ノードツリー / SVG / アニメーション、内蔵中英文字体） |

### 5. ErisPulse に貢献したい

フレームワークをより良くする

| ドキュメント | 説明 |
|------|------|
| [ErisPulse への貢献](contributing/README.md) | 貢献方法の概要：ドキュメント / i18n / Bug / モジュール / アダプタ |
| [初めての貢献](contributing/first-contribution.md) | fork から PR への流れ |

---
[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

## 高度な機能のバージョン別速查表

バージョンの互換性を判断するとき、または古いプロジェクトを引き継いで「この機能はどのバージョンで導入されたのか」を知りたいときに、この表で照合してください（リポジトリルートの[CHANGELOG.md](https://github.com/ErisPulse/ErisPulse/blob/main/CHANGELOG.md)の各バージョンの項目を基準とします）。

| バージョン | 導入された機能 |
|------|-----------|
| **2.7** | プロダクション基盤：OneBot12標準化された基底クラス（`ApiDSL` / `BaseConverter`）、設定のホットアップデートシステム化、優雅なシャットダウンとSIGTERM/SIGHUPシグナル処理、環境変数による設定上書き、ライフサイクルコールバックフック、Webスタックの遅延ロード；2.7.1では設定の書き込みの信頼性とGCの世代管理が補完された |
| **2.8** | 権限と通信の骨格：スコープの3次元体系（scope）、インタラクションセッションのインフラ（リース / チェックポイント / メッセージトランザクション / セッション受信箱 transcript）、モジュール間RPCプロトコル化（`module.call` / `meta.services`サービス契約 / 定向イベントemit(to=)）、複数バックエンドの非同期ストレージ（sqlite / mysql / postgres、接続失敗でフレームワークをブロックしない）、所有権のクリーンアップ、設定のコメント保持；2.8.x以降はCLIフッターライブラリ、サブコマンドなどに磨きをかけた |
| **2.9** | 「モジュール開発体験」メインライン（EPRFC-2026-001）：宣言的コマンド引数（`args=` / `options=`）とコマンド管理（`cooldown=` / `rate_limit=`）、一貫した依存注入（`Depends`）、ミドルウェアのイベント否決権、内蔵ORM（自動マイグレーション + 関係マッピング）、影モジュールのグレーディングプロセス、配布決定チェーンの追跡とトラブルシューティング、正式にPython 3.14をサポート |
| **2.10** | 接続を一等リソースとして扱う（`connections`レジストリ：ブロードキャスト / ビジネスグループ / 跨モジュールの再利用 / アンロード時の自動回収）、ルートインポート契約（一般的なAPIはすべて`from ErisPulse import`で使用可能）、所有権体系の補完、受信箱の保持戦略を実行時に上書き可能；2.10.2ではアダプタのローカルプラグインディレクトリ（`plugins/`）+ `epsdk create pack` + tomlclassによる無損失設定書き込み |
| **2.11**（dev） | 「コードを変更 → 効果を確認」の開発ループ：ホットリロードのデフォルトの全量意味（構文検査 + コードアイデンティティ確認 + 依存者連鎖再インポート）、休眠（`dormant_after`）、アダプタコードレベルのホットリロード（`sdk.adapter.reload`）、`.got()`コマンドフロースyntax糖、`epsdk stop` / `restart`による実行時制御 |
| **2.12**（dev） | ライフサイクルの管理と運用性：ネストされたライフサイクル（`ownership.nest()`）、細かいホットリロード（個々のモジュール/アダプタの判定、フレームワークのソース変更はプロセス再起動）、バックグラウンドタスクの待発送キュー、イベント配布チェーンのアカウント自動バインディング（`send_context` / `api_context` / `request_context`が同一口径、複数アカウントモジュールは変更なし）、跨アカウントの重複受理の関連付け（`framework.cross_account_policy`）、影モジュールのwhl取り込みと永続化によるプロセス閉環、コンテナ内`epsdk restart`によるプロセス内ソフトリスタート、`SendDSL.Location()` |

## 開発方法

ErisPulseは2つの開発方法をサポートしています：

- **モジュール開発（推奨）**：独立したモジュールパッケージを作成し、パッケージマネージャーでインストールすることで、配布や管理が容易になります。
- **埋め込み開発**：プロジェクト内で直接ハンドラを記述し、プロトタイプの作成に適しています。詳しくは[快速开始](quick-start.md)を参照してください。

## その他

- [ドキュメントスタイルガイド](styleguide/docstring.md) — ドキュメントを貢献する際の書き方の規範
- [ErisPulseに貢献する](contributing/README.md) — プロジェクトの共同開発への入口
- [AI支援開発](ai-support/README.md) — AIプログラミングアシスタントに使用できるプロジェクトのプロンプト

## ヘルプを得る

- GitHubリポジトリ: [https://github.com/ErisPulse/ErisPulse](https://github.com/ErisPulse/ErisPulse)
- 問題報告: Issueを投稿
- 技術的な議論: Discussionsを参照

## 関連リンク

- [OneBot12標準](https://12.onebot.dev/)
- [雲湖公式ドキュメント](https://www.yhchat.com/document/)
- [Telegram Bot API](https://core.telegram.org/bots/api)