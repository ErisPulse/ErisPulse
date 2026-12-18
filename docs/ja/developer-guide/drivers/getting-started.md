# ストレージドライバー開発入門

> [!TIP]
> **この記事を読むべきタイミング**：ErisPulse に新しいストレージバックエンド（独自開発のデータベース、Redis、クラウドストレージなど）を接続し、`sdk.storage` が直接あなたのバックエンドを認識し、業務コードを変更せずに利用できるようにしたい場合。sqlite / mysql / postgres だけを使用する場合はスキップし、[ストレージバックエンド](../../advanced/storage-backends.md)をご覧ください。

この記事に従って実行すると、パッケージとして装備し、設定を変更するだけで有効化できるストレージドライバーを手に入れることができます。

## `epsdk create` を使用した生成

SDK フッテースキルは、テンプレートリポジトリと同じ規格の骨格（ConfigClass / I18nClass / Dialect / Storage 四件套 + register、エントリーポイントの宣言とオフラインテスト）を直接生成します。

```bash
epsdk create driver -n MyStorage --driver-category storage
```

インタラクティブモードで `epsdk create` を実行し、`4. Driver` を選択した後、`1. Storage` を選択しても同様です。ドライバーのカテゴリ `client` / `server` は現在開発中です。選択しても、現時点ではまだ利用できず、プロジェクトは生成されません。生成されるディレクトリは `MyStorage/` です。ドライバーの実装は `src/erispulse_my_storage/driver.py` にあり、下記のリネームリストに従って、登録名と方言の詳細を置き換えるだけです。

## テンプレートから始める

テンプレートリポジトリには、骨格、オフラインテスト、CIのゲートが用意されています。

```bash
git clone https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate.git my-storage
cd my-storage
```

骨格構造：

```
my-storage/
├── pyproject.toml                          # entry-points 組 erispulse.driver.storage
├── src/erispulse_storage_template/
│   ├── __init__.py                         # インポート時に register() を呼び出す
│   └── driver.py                           # ConfigClass + I18nClass + Dialect + Storage
└── tests/                                  # オフラインのユニットテスト（データベースに接続しない）
```

## 名前変更リスト

4か所の名前は一貫性が必須です。1か所だけ変更した場合、登録が失敗したり設定が読み込めなくなったりします。

| 位置 | テンプレート値 | 変更後 |
|---|---|---|
| パッケージディレクトリ / `pyproject.toml` の `name` | `erispulse_storage_template` / `ErisPulse-StorageDriverTemplate` | あなたのパッケージ名 |
| `TemplateDialect.name` | `template` | 登録名（例: `mydb`） |
| `pyproject.toml` entry-point キー | `template` | 同上、登録名 |
| i18n キーのパス | `core.storage.cfg.template.*` | `core.storage.cfg.<登録名>.*` |

登録名は設定セクション名としても使用されます: `ErisPulse.storage.<登録名>`。

## ドライバー依存関係の宣言

データベースクライアントの依存関係は、パッケージの宣言に従い、パッケージのインストール時にインストールされます。フレームワークは実行時に依存関係をインストールしません。

```toml
[project]
dependencies = [
    "ErisPulse>=x.y.z,<3",
    "your-db-client>=x.y.z",
]

[project.entry-points."erispulse.driver.storage"]
mydb = "erispulse_storage_mydb"
```

方言では、`driver_module` を使用してクライアントのインポート名を宣言します。この項目が欠落している場合、フレームワークはエラーを発生させ、インストールの手順を提示します。

```python
class MyDialect(SQLDialect):
    name = "mydb"
    driver_module = "your_db_client"
```

## インストールと有効化

```bash
pip install -e .
```

`config/config.toml`：

```toml
[ErisPulse.storage]
backend = "mydb"

[ErisPulse.storage.mydb]
host = "127.0.0.1"
port = 5432
database = "erispulse"
```

設定項目は、あなたの `ConfigClass` で宣言されます。未記述の項目は、フィールドのデフォルト値が使用されます。

## 登録の検証

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # 'mydb' を含む場合、登録が成功しました
```

業務コードはすべてフェイスプレートを通じて行い、バックエンドクラスを直接インポートしないでください：

```python
from ErisPulse import sdk

await sdk.storage.aset("greeting", {"hello": "world"})
value = await sdk.storage.aget("greeting")
```

## 次のステップ

- 登録名 / 方言 / 設定節 / i18n キーの契約を理解したい、または接続プールと実行フールを実装したい場合 → [ドライバーのコア概念](core-concepts.md)
- ドライバーを公開して他人に使ってもらいたい、または実機の動作が予想と一致しない場合 → [ドライバーのベストプラクティス](best-practices.md)
- 既存のストレージバックエンドの選択方法や接続パラメータの入力方法を知りたい場合のみ → [ストレージバックエンド](../../advanced/storage-backends.md)