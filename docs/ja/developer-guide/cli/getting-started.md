# CLI 拡張の開発入門

> [!TIP]
> **この記事を読むタイミング**：`epsdk` にサブコマンド（プロジェクトの運用、フッターライツ、診断、リリースツールなど）を追加し、パッケージをインストールすればヘルプに表示されるような場合に読んでください。既存のコマンドのみを使用したい場合は、スキップして[CLI リファレンス](../../user-guide/cli-reference.md)をご覧ください。

この記事を読み進めて完了すると、`epsdk <あなたのコマンド>` が利用できる外部コマンドが得られます。

## epsdk create を使用した生成

SDK ファーストジェネレータは、テンプレートリポジトリと同一の基盤（Command サブクラス、エントリポイントの宣言、オフラインテストおよび手動プレビュースクリプト）を直接生成します：

```bash
epsdk create cli -n MyCommand
```

インタラクティブモード `epsdk create` で `3. CLI` を選択しても同様です。生成されるディレクトリ `MyCommand/` では、コマンドの実装は `src/erispulse_my_command/command.py` にあり、`pyproject.toml` には `erispulse.cli.commands` エントリポイントが宣言されています。以下に示すリネームリストに従って、コマンド名とクラスパスを置き換えてください。

## テンプレートから始める

```bash
git clone https://github.com/ErisPulse/ErisPulse-CliTemplate.git my-cli
cd my-cli
```

基本構造：

```
my-cli/
├── pyproject.toml                          # entry-points 組 erispulse.cli.commands
├── src/erispulse_cli_template/
│   ├── __init__.py                         # __version__
│   └── command.py                          # DemoCommand(Command)
└── tests/
    ├── test_command.py                     # オフラインのユニットテスト
    └── manual/preview.py                   # エントリーポイントのスキャンに依存しないローカルプレビュー
```

## 改名リスト

| 位置 | テンプレート値 | 変更後 |
|---|---|---|
| パッケージディレクトリ / `pyproject.toml` の `name` | `erispulse_cli_template` / `ErisPulse-CliTemplate` | あなたのパッケージ名 |
| コマンドクラスの `name` | `demo` | あなたのサブコマンド名 |
| `aliases` | `["dm"]` | あなたの略称 |
| `pyproject.toml` のエントリーポイントのキーと値 | `demo = "erispulse_cli_template.command:DemoCommand"` | あなたのクラスを指す |

## コマンドの実装

`add_arguments` は引数を登録するだけで、`execute` は実行のみを行う。両方とも同期メソッドです：

```python
from argparse import ArgumentParser, Namespace

from ErisPulse.CLI.base import Command


class HelloCommand(Command):
    name = "hello"
    description = "挨拶を表示する"
    aliases = ["hi"]
    category = "misc"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--name", default="ErisPulse", help="呼びかけ")

    def execute(self, args: Namespace) -> None:
        print(f"こんにちは、{args.name}")
```

## エントリーポイントの宣言

```toml
[project.entry-points."erispulse.cli.commands"]
hello = "erispulse_cli_hello.command:HelloCommand"
```

エントリーポイントは `Command` のサブクラスを指すことも、複数の `Command` サブクラスを含むモジュールを指すこともできます。後者の場合、モジュール内のすべてのサブクラスが個別に登録されます。

## インストールと検証

```bash
pip install -e .
epsdk hello --name 世界
epsdk hi --name 世界
epsdk --help
```

ヘルプのメインテーブルは `category` でグループ分けされ、あなたのコマンドは対応するグループに表示されます。

## ローカルプレビュー

パッケージをインストールせずにコマンドのスタイルを確認できます（テンプレートに含まれる手動スクリプトで、CIには含まれません）：

```bash
PYTHONPATH=src python tests/manual/preview.py hello --name 世界
PYTHONPATH=src python tests/manual/preview.py hello --help
```

## 次のステップ

- `category` の値、発見メカニズム、ソフト依存関係、i18n フォールバックについて理解したい → [CLI 拡張のコアコンセプト](core-concepts.md)
- コマンドを他の人に公開したい → [CLI 拡張のベストプラクティス](best-practices.md)
- 既存のコマンドの使い方を確認したいだけ → [CLI リファレンス](../../user-guide/cli-reference.md)