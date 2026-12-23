# CLI 拡張のベストプラクティス

> [!TIP]
> **この記事を読むタイミング**： 自分のコマンドを他の人に公開する場合、または公開済みのコマンドの互換性を維持する必要がある場合。まずはコマンドを実行するだけの場合は、[CLI 拡張の開発入門](getting-started.md)をご覧ください。

## 兼容性優先

公開されたコマンド名、エイリアス、パラメータ名、および出力構造は、外部契約として扱います。

- コマンド名とエイリアスは変更・削除しない。名前を変更する場合は新しいコマンドを追加し、旧名は移行用に暫定的に保持する。
- パラメータは意味を変更せず、増やすだけ。新しいパラメータにはデフォルト値を設定し、従来の呼び出しに影響を与えないようにする。
- `--json` 出力構造はフィールドを増やすのみで、フィールド名や型は変更しない。
- 行為の変更は新しいスイッチを追加して行い、デフォルトの動作を静かに変更しない。

## テストのオフライン実行

ユニットテストでは、本物のネットワーク要求、ユーザーの config の読み込み、本物の認証情報のハードコードを禁止します。コマンドのパラメータ登録と実行は純粋にローカルでの動作であり、オフラインでアサーションが可能です。

```python
from argparse import ArgumentParser, Namespace

from erispulse_cli_hello.command import HelloCommand


def test_metadata():
    cmd = HelloCommand()
    assert cmd.name == "hello"
    assert cmd.description


def test_add_arguments():
    parser = ArgumentParser()
    HelloCommand().add_arguments(parser)
    args = parser.parse_args(["--name", "世界"])
    assert args.name == "世界"


def test_execute(capsys):
    HelloCommand().execute(Namespace(name="世界"))
    assert "世界" in capsys.readouterr().out
```

異常パスと正常パスは同様に扱います：パラメータの欠損、無効な値、フレームワークの未インストールなどもアサーションで対応します。バグの修正はまず赤いテストを書くことから始めます。

手動でプレビュースクリプトは `tests/manual/` に入れて、conftest で `collect_ignore` を使って除外し、CI には含まれません。

## エントリーポイント契約

`entry-point` キーはコマンドの `name` と一致し、値は実際のクラスパスを指します。名前変更後は、まずエントリーポイントが解析可能であることを確認してください：

```python
import importlib

module, _, attr = "erispulse_cli_hello.command:HelloCommand".partition(":")
cls = getattr(importlib.import_module(module), attr)
assert cls.name == "hello"
```

## バージョンとリリース

バージョン番号は、`pyproject.toml`、パッケージ内の `__version__`、`CHANGELOG.md` の3か所で一致しています。CHANGLOG には、差分のみを記録し、同じトピックの更新は既存の項目を最終的な形に更新します。

リリースは GitHub Release をトリガーして PyPI にアップロードします（信頼されたパブリッシャー）。ローカルでのアップロードは行いません。新しいパッケージを初めてリリースする前に、PyPI で pending publisher を設定する必要があります（owner / repo / workflow 名の3つはリポジトリと一致する必要があります）。

## リポジトリのアクセス制限

アクティブなリポジトリには、デフォルトで lint + test + build のアクセス制限を設ける必要があります。デフォルトブランチの CI が成功した場合にのみ、ブランチのマージを許可し、失敗した場合はブランチのマージをブロックします。テンプレートリポジトリにはすでに `.github/workflows/` が含まれており、リポジトリ名を変更した後もそのまま使用できます。

## 次のステップ

- 契約と発見メカニズムの詳細を忘れてしまった場合 → [CLI 拡張のコアコンセプト](core-concepts.md)
- モジュールストアへの公開の手順 → [公開とモジュールストアのガイド](../publishing.md)
- 公式の組み込みコマンドの書き方を参考したい場合 → [CLI リファレンス](../../user-guide/cli-reference.md)