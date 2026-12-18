# 開発者ガイド

> [!TIP]
> **このドキュメントを読むタイミング**：ErisPulse に拡張機能を開発する場合に読む必要があります。具体的には、ロボットに機能（モジュール）を追加する、新しいメッセージプラットフォーム（アダプター）に接続する、新しいストレージバックエンド（ドライバー）を接続する、または `epsdk` にサブコマンド（CLI拡張）を追加する場合です。ロボットの使用のみを目的とする場合は、このドキュメントを飛ばして、[クイックスタート](../quick-start.md)をご覧ください。

ここから、あなたの開発の道筋を見つけてください：**モジュール開発**では、コマンドやメッセージハンドラーを使ってロボットの機能を拡張します。**アダプター開発**では、ロボットを新しいメッセージプラットフォームに接続します。**ドライバー開発**では、`sdk.storage` が独自のデータベースに対応します。**CLI拡張開発**では、`epsdk` に独自のサブコマンドを追加します。これら4つの開発方法は、プロジェクトの作成からテスト、リリースまでの完全なプロセスをカバーしています。

## 内容リスト

### モジュール開発

1. [モジュール開発入門](modules/getting-started.md) - 最初のモジュールを作成する
2. [モジュールのコアコンセプト](modules/core-concepts.md) - モジュールのコアコンセプトとアーキテクチャ
3. [Event ウェラープラグインの詳細](modules/event-wrapper.md) - Event オブジェクトの完全な説明
4. [モジュールのベストプラクティス](modules/best-practices.md) - 高品質なモジュールを開発するための提案
5. [データモデル層（ORM）](orm.md) - モジュール開発の進階：宣言型モデル、自動テーブル作成、CRUD 操作

### アダプタ開発

1. [アダプタ開発入門](adapters/getting-started.md) - 最初のアダプタを作成する
2. [アダプタのコアコンセプト](adapters/core-concepts.md) - アダプタのコアコンセプト（start() の2種類の書き方と、PollingAdapter / WebhookAdapter 接続モードの基底クラスを含む）
3. [SendDSL 詳解](adapters/send-dsl.md) - Send メッセージ送信 DSL の完全な説明
4. [イベントコンバーター](adapters/converter.md) - イベントコンバーターの実装
5. [アダプタのベストプラクティス](adapters/best-practices.md) - 高品質なアダプタを開発するための提案

### ストレージドライバ開発

1. [ドライバ開発入門](drivers/getting-started.md) - テンプレートから始めて、パッケージ化即ち登録、設定変更即ち有効化
2. [ドライバのコアコンセプト](drivers/core-concepts.md) - 登録と発見、4つの契約の宣言、方言と実行漏斗
3. [ドライバのベストプラクティス](drivers/best-practices.md) - オフラインテスト、実機検証、依存関係の範囲とリリース

### CLI 拡張開発

1. [CLI 拡張開発入門](cli/getting-started.md) - テンプレートから始めて `epsdk <あなたのコマンド>`
2. [CLI 拡張のコアコンセプト](cli/core-concepts.md) - Command 契約、category 分類、エントリーポイントの発見、ソフト依存と i18n
3. [CLI 拡張のベストプラクティス](cli/best-practices.md) - コマンドの互換性、オフラインテストとリリース

### テストとトラブルシューティング

1. [モジュールテスト（ErisPulse-Testing）](testing.md) - TestBot、イベントファクトリー、アサーション面

### 一般的な規約

1. [設定と UI メタデータ](configuration.md) - 宣言的設定：widget / 条件付き表示 / 値の形態 / 兼容性契約（アダプタとモジュール共通）

### リリースガイド

- [リリースとモジュールストアガイド](publishing.md) - あなたの作品を PyPI と ErisPulse モジュールストアにリリースする

## 開発の準備

開発を始める前に、以下を確認してください：

1. [基本概念](../getting-started/basic-concepts.md)を読んでいること
2. [イベント処理](../getting-started/event-handling.md)に精通していること
3. 開発環境（Python >= 3.10）がインストールされていること
4. ErisPulse SDK がインストールされていること

## 開発タイプの選択

ニーズに応じて適切な開発タイプを選択してください：

| 開発タイプ | 適用シーン | 入門ガイド |
|---------|---------|---------|
| **モジュール開発** | ロボット機能の拡張、業務ロジックの実装、コマンドやメッセージ処理の提供 | [モジュール開発入門](modules/getting-started.md) |
| **アダプタ開発** | 新しいメッセージプラットフォームの接続、クロスプラットフォーム通信の実現、プラットフォーム固有機能の提供 | [アダプタ開発入門](adapters/getting-started.md) |
| **ストレージドライバ開発** | 新しいストレージバックエンドを接続し、`sdk.storage` にあなたのデータベースを認識させ、業務コードを変更せずに利用 | [ストレージドライバ開発入門](drivers/getting-started.md) |
| **CLI 拡張開発** | `epsdk` にサブコマンドを追加：プロジェクトの運用、フッターツール、診断、リリースツール | [CLI 拡張開発入門](cli/getting-started.md) |

> ロボット機能を拡張する場合（コマンド、メッセージ処理）は **モジュール開発** を選択してください。新しいメッセージプラットフォームを接続する場合は **アダプタ開発** を選択してください。データの保存先を変更する場合は **ストレージドライバ開発** を選択してください。コマンドラインに機能を追加する場合は **CLI 拡張開発** を選択してください。ドライバは I/O の実装後端であり、業務機能はモジュールです。これらは互いに代替ではありません。

## 開発ツール

### プロジェクトテンプレート

ErisPulse は、スケルトン、オフラインテスト、CI プルリクエスト検査を含む、フロントエンドテンプレートリポジトリを提供しています。GitHub 用のテンプレートとして直接使用できます。

- [ErisPulse-ModuleTemplate](https://github.com/ErisPulse/ErisPulse-ModuleTemplate) - モジュールのスケルトン
- [ErisPulse-AdapterTemplate](https://github.com/ErisPulse/ErisPulse-AdapterTemplate) - アダプターのスケルトン
- [ErisPulse-StorageDriverTemplate](https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate) - ストレージドライバーのスケルトン
- [ErisPulse-CliTemplate](https://github.com/ErisPulse/ErisPulse-CliTemplate) - CLI 拡張のスケルトン

さらに、参考となるサンプルプロジェクトも用意されています：

- [モジュールの例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module) - コマンド / 設定 / ORM / 依存性注入を含むモジュールの完全なプロジェクト構造
- [Web 機能の例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-web) - ルーティングデコレーター / ミドルウェア / WebSocket ハック / router.app 逃げ道
- [高度な対話の例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-interactive) - メッセージのトランザクションと返信 / ORM の一意性とトランザクション / 要求の承認 / 送信チェーン
- [運用管理の例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-ops) - スレッドタスクの所属 / 延期タスク / メモリの診断 / プライバシースイッチ
- [アダプターの例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter) - アダプターの完全なプロジェクト構造（さらに [ポーリング](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-polling) / [Webhook](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-webhook) / [アカウント別接続](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-account) などのバリエーションも存在）

### 開発モード

コードを変更すると自動的にリロードされるホットリロードモードを使用して開発を行います：

```bash
epsdk run main.py --reload
```

### デバッグのテクニック

`config/config.toml` で DEBUG または TRACE レベルのログを有効化します：

```toml
[ErisPulse.logger]
# DEBUG: モジュールのロード、ルーティングの登録などの開発デバッグ情報を出力
# TRACE: 最低レベルで、イベントの配信、ストレージへの書き込み、遅延読み込みなどのフレームワーク内部の詳細なフローを出力
level = "DEBUG"
```

## モジュールの公開

完全な公開フローについては [公開とモジュールストアガイド](publishing.md) を参照してください。PyPI の公開手順や ErisPulse モジュールストアへの提出フローなどが含まれます。

## 関連ドキュメント

- [標準規格](../standards/) - 互換性を確保するための技術標準
- [プラットフォーム特性ガイド](../platform-guide/) - 各プラットフォームアダプターの特性を理解する