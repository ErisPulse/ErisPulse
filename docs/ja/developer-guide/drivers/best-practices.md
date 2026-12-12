# ストレージドライバーのベストプラクティス

> [!TIP]
> **この記事を読むタイミング**：ドライバーを他者に公開する場合、または CI でエラーが発生し、実機の動作が期待通りにならない場合。ドライバーを動かすだけなら、まずは[ドライバー開発入門](getting-started.md)をご覧ください。

## オフラインでのテスト

ユニットテストでは、実際のデータベース接続、実際のネットワークリクエスト、ユーザーの設定ファイルの読み込みを禁止します。登録と宣言は純粋にメモリ上で行われ、オフラインでアサーションが可能です。

```python
import importlib

import erispulse_storage_mydb  # インポート時に登録されます

storage_mod = importlib.import_module("ErisPulse.Core.storage")


def test_registered():
    assert "mydb" in storage_mod.get_registered_backends()


def test_config_defaults():
    from erispulse_storage_mydb import MyConfig

    cfg = MyConfig()
    assert cfg.host == "127.0.0.1"
```

`ErisPulse.Core.storage` の属性はシングルトンによって上書きされています。実際のサブモジュールを取得するには `importlib.import_module` を使用する必要があります。

エラーパスも正常パスと同じように扱います：接続失敗、ドライバーの欠落、未登録のバックエンドなど、すべてのケースに対してアサーションを行う必要があります。バグを修正する前に、まず赤いテストを作成します。

## 本番機器での検証

本番機器用のスクリプトは `tests/manual/` に配置し、`conftest.py` の `collect_ignore` により CI から除外されます。

```
tests/
├── conftest.py          # collect_ignore = ["manual"]
├── test_driver.py       # オフライン
└── manual/
    └── verify_mydb.py   # 本番機器：テーブル作成 / 読み書き / トランザクション / 接続切断と冷却
```

本番機器による検証は、少なくとも以下の内容をカバーする必要があります：KV の読み書き、テーブルのクエリ、トランザクションのコミットとロールバック、接続切断後の即時失敗と冷却復旧、並行する書き込みロック競合。

## 依存関係と互換性

- `ErisPulse>=x.y.z,<3` の互換性範囲を宣言； scaffolding のバージョンは `2.13.0.dev0`（ドライバーのエントリポイントスキャンと初期化時の `min_sdk_version` 検査が 2.13 の契約を満たす）、pip の仕様では明示的に dev 番号が含まれる場合、プレリリース版を受け入れる
- パッケージモジュールレベルで `min_sdk_version` を宣言：ユーザー環境の SDK が低すぎる場合、フレームワークは初期化時に明確なエラーを発生させ、読み込みをスキップする。宣言しない場合は読み込みを許可する
- データベースクライアントの依存関係はパッケージに宣言される。フレームワークは実行時に依存関係をインストールしない
- 既に公開された設定キーは名前や意味を変更しない。新規項目にはデフォルト値を付与し、旧設定は変更なしで使用可能
- 登録名は一度公開されると固定される。名前を変更することは、バックエンドの変更を意味する

## バージョンとリリース

バージョン番号は `pyproject.toml`、パッケージ内の `__version__`、`CHANGELOG.md` の 3 か所で一致しています。CHANGELOG には差分のみを記録し、同じテーマの更新は既存の項目を最終的な形に更新します。

リリースは GitHub Release をトリガーし、PyPI にアップロードします（信頼できるパブリッシャー）。ローカルでのアップロードは行いません：

```bash
git tag vx.y.z
git push origin vx.y.z
gh release create vx.y.z --title "vx.y.z" --notes-from-tag
```

新規パッケージを初めてリリースする前に、PyPI で pending publisher を設定する必要があります（owner / repo / workflow 名の 3 つはリポジトリと一致している必要があります）。

## 仓库のアクセス制限

アクティブなリポジトリには、すべて lint + test + build のアクセス制限が必要です。デフォルトのブランチの CI は緑色でブロックされます。テンプレートリポジトリにはすでに `.github/workflows/` が含まれており、名前を変更した後もそのまま使用できます。

## 次のステップ

- 契約とフックの詳細を忘れてしまった → [ドライバーの基本概念](core-concepts.md)
- 公式ドライバーの実装方法を知りたい → [ErisPulse-Storage-MySQL](https://github.com/ErisPulse/ErisPulse-Storage-MySQL) / [ErisPulse-Storage-Postgres](https://github.com/ErisPulse/ErisPulse-Storage-Postgres)
- モジュールストアへの公開手順 → [公開とモジュールストアガイド](../publishing.md)
- ユーザー視点でのバックエンド選択と接続パラメータ → [ストレージバックエンド](../../advanced/storage-backends.md)