# インストールリファレンス

> [!TIP]
> **このページを読むべきタイミング**：インストール方法（pip / uv / Docker / ErisPulse-App クライアント）を選ぶ必要があるときや、インストールに失敗してトラブルシューティングが必要なときに読んでください。とにかく最速で動かしたいだけなら、[5分クイックスタート](../quick-start.md) に最短の手順がまとめられているため、不要であればスキップしてください。

## システム要件

- Python 3.11 – 3.15（3.15t 自由スレッド / GIL 無しのビルドは実験的サポート、フレームワークは実験的 CI スモークテストで継続的に監視、正式な保証は行いません）
- pip または uv（推奨）
- 十分なディスク容量（少なくとも 100MB）

## インストール方法

### 方法1：pipを使用したインストール

```bash
# ErisPulse をインストール
pip install ErisPulse

# 最新バージョンにアップグレード
pip install ErisPulse --upgrade
```

### 方法2：uvを使用したインストール（推奨）

uvはより高速なPythonツールチェーンであり、開発環境での使用が推奨されます。

#### uvのインストール

```bash
# pipを使用してuvをインストール
pip install uv

# インストールの確認
uv --version
```

#### 仮想環境の作成

```bash
# プロジェクトディレクトリを作成
mkdir my_bot && cd my_bot

# Python 3.12 をインストール
uv python install 3.12

# 仮想環境を作成
uv venv
```

#### 仮想環境の有効化

```bash
# Windows
.venv\Scripts\activate

# Linux/Mac
source .venv/bin/activate
```

#### ErisPulseのインストール

```bash
# ErisPulse をインストール
uv pip install ErisPulse --upgrade
```

### 方法3：uv toolを使用したインストール（グローバルCLI、推奨）

`epsdk`をグローバルなコマンドラインツールとして使用したい場合、`uv tool install`が最もクリーンな方法です。epsdkは独立したツール環境で動作し、プロジェクト環境を汚染しません。

```bash
# インストール（.venvをアクティブ化する必要なく、epsdkがすぐに使用可能）
uv tool install ErisPulse

# アップグレード（または直接epsdk self-updateを使用、このプロセスを自動的に実行）
uv tool upgrade ErisPulse
```

> [!NOTE]
> ツール環境内のepsdkは、プロジェクトディレクトリ内で実行された際に、プロジェクトの`.venv`を自動的に認識します。  
> `epsdk install`はコンポーネントをプロジェクト環境にインストールし、`epsdk run`はプロジェクト環境でロボットを実行します。  
> フレームワーク本体はツール環境から提供され、両者は互いに干渉しません。  
> 一括インストールスクリプト（`get.erisdev.com/install`、bashとPowerShellで共通のアドレス）のメニューにも「グローバルCLIインストール（uv tool）」オプションが提供されており、uvの自動インストールと手順の誘導を行います。

## プロジェクトの初期化とモジュールのインストール

インストールが完了したら、プロジェクトの初期化、モジュールのインストール、実行の全手順は、[5分間で始める](../quick-start.md)を参照してください。

### 方法4：ErisPulse-Appクライアントを使用する（ターミナル不要）

Python環境をインストールしたくないですか？[ErisPulse-App](../ecosystem/app.md) は公式の全プラットフォーム対応クライアントです（Android / Windows / Linux / macOS）。**スマートフォンで直接実行**でき、デスクトップ版はシステムトレイに最小化して常駐させることができます。Python実行環境とErisPulse SDKが内蔵されており、ターミナルや手動設定は不要です。

- [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) から、プラットフォームに応じてダウンロードを選択してください（Android `online`/`offline` APK、Windows `setup.exe`/`zip`、Linux `tar.gz`、macOS `zip`）
- App内でインスタンスを作成して起動し、ネイティブのインターフェースでアダプタとモジュールを管理し、モジュールストアを閲覧します

> 詳細な説明は、[ErisPulse-Appのインストールと使用方法](../ecosystem/app.md)をご覧ください。

## インストールの確認

### インストールの確認

```bash
# ErisPulse のバージョンを確認
epsdk --version
```

### テストの実行

```bash
# プロジェクトを実行
epsdk run main.py
```

上記のような出力が表示された場合、インストールが正常に完了しています。

```
[INFO] ErisPulse の初期化を開始しています...
[INFO] アダプタをロードしました: Yunhu
[INFO] モジュールをロードしました: MyModule
[INFO] ErisPulse の初期化が完了しました
```

## 常見問題

### インストール失敗

1. Python のバージョンがサポート範囲内かどうかを確認してください（サポート対象は 3.11 – 3.15；3.15t 自由スレッド / GIL 無し構築は実験的サポート、正式な保証はされません）
2. `uv pip install ErisPulse` を `pip install` に代えて試してください
3. 権限エラーが発生した場合は、`pip install --user ErisPulse` を試すか、仮想環境を使用してください
4. 企業のプロキシ環境で SSL 証明書エラーが発生した場合は、`pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org ErisPulse` を試してください
5. ネットワーク接続が正常であることを確認し、pip ソースにアクセスできるか確認してください

### 設定エラー

1. `config.toml` の構文が正しいかどうかを確認してください（TOML 形式はインデントと引用符に敏感です）
2. 必須の設定項目がすべて記入されていることを確認してください
3. 端末ログを確認して詳細なエラー情報を取得してください
4. `epsdk init` を使用して設定ファイルを再生成してください

### モジュールのインストール失敗

1. モジュール名のスペルが正しいかどうかを確認してください（大文字小文字が区別されます）
2. ネットワーク接続を確認してください
3. `epsdk list-remote` を使用して利用可能なモジュール一覧を確認してください
4. モジュールが現在の SDK バージョンと互換性があるかどうかを確認してください

### Windows PowerShell 実行ポリシー

PowerShell が「ファイルをロードできません...このシステムではスクリプトの実行が禁止されています」と表示された場合：

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### Debian/Ubuntu 仮想環境作成失敗

インストールスクリプトが「仮想環境の作成に失敗しました」と表示され、エラーメッセージに `ensurepip is not available` が含まれる場合、Debian/Ubuntu ではデフォルトで `python3-venv` がインストールされていないため（システム Python の `ensurepip` が無効化されています）：

```bash
sudo apt install python3.13-venv   # 実際の Python バージョンに応じて対応するパッケージをインストール
# または、汎用のメタパッケージをインストール：
sudo apt install python3-venv
```

インストール後にインストールスクリプトを再実行してください。新しいインストールスクリプトでは、この問題が検出された場合、自動的に対応するシステムパッケージのインストールを促すか、`ensurepip` に依存しない `uv`（`uv venv`）を使用することもできます。

## 次のステップ

- **インストール後にプロジェクトを初期化し、アダプターをインストールする**：[5分クイックスタート](../quick-start.md) に沿って残りの手順を完了しましょう
- **日常的にコマンドラインでコンポーネントを管理する**：[CLI コマンドリファレンス](cli-reference.md) を参照
- **トークンの設定やポートの調整**：[設定ファイルの説明](configuration.md) をご覧ください