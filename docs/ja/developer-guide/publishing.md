# リリースとモジュールストアガイド

> [!TIP]
> **このページを読むタイミング**：作品を PyPI / モジュールストアに公開する場合。必要ない場合は飛ばしても、他の機能の使用には影響ありません。

ErisPulse モジュールストアに独自開発のモジュールやアダプターを公開し、他のユーザーが簡単に発見・インストールできるようにしましょう。

## モジュールストア概要

ErisPulse モジュールストアは、集中管理されたモジュール登録表です。ユーザーは CLI ツールを使って、コミュニティが提供するモジュールやアダプターを閲覧、検索、インストールできます。

### 一覧表示と発見

```bash
# リモートに利用可能なすべてのパッケージを表示
epsdk list-remote

# モジュールのみを表示
epsdk list-remote -t modules

# アダプターのみを表示
epsdk list-remote -t adapters

# リモートパッケージリストを強制的に更新
epsdk list-remote -r
```

また、[ErisPulse 公式サイト](https://www.erisdev.com/#market)または[ErisPulse Workbench](https://workbench.erisdev.com/)の「モジュールリスト」からオンラインでモジュールストアを閲覧することもできます。Workbench のアカウント、モジュール管理、ホスティングドメインなどの機能は、[ErisPulse Workbench](../ecosystem/workbench.md)をご覧ください。

### 提出可能なタイプ

| タイプ | 説明 | Entry-point グループ |
|------|------|----------------|
| モジュール (Module) | ロボット機能の拡張、業務ロジックの実装 | `erispulse.module` |
| アダプター (Adapter) | 新しいメッセージプラットフォームへの接続 | `erispulse.adapter` |

## 速攻リリース

3ステップで完了：プロジェクトの設定 → PyPI に公開 → モジュールストアに登録。

### 1. pyproject.toml の設定

プロジェクトディレクトリに `pyproject.toml`、`README.md` が存在し、タイプに応じて entry-points を設定していることを確認してください。

#### モジュール

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "モジュール機能説明"
requires-python = ">=3.10"
license = { text = "MIT" }
authors = [ { name = "yourname" } ]
dependencies = [
    "ErisPulse>=2.0.0",
]

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

#### アダプター

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "アダプター機能説明"
requires-python = ">=3.10"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **注意**：パッケージ名は `ErisPulse-` で始めるのが推奨です。Entry-point のキー名（例：`"MyModule"`）は、SDK でのモジュールのアクセス名になります。

### 2. PyPI への公開

```bash
# ビルド + 公開（PyPI アカウントが必要）
pip install build twine
python -m build
python -m twine upload dist/*
```

公開が成功したら、インストールを確認します：

```bash
pip install ErisPulse-MyModule
```

### 3. モジュールストアへの登録（ErisPulse Workbench）

モジュールの収録と認証はすべて **ErisPulse Workbench** で行われます：**[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**。登録後、`repository_dispatch` でモジュールインデックスリポジトリに送信され、ワークフローが完了するとすぐにストアに追加されます（通常数分）。Workbench のログイン、トークン、所有権の認定、ホスティングドメインについては、[ErisPulse Workbench](../ecosystem/workbench.md)をご覧ください。

#### 方法1：ウェブから登録（初回推奨）

1. Workbench にアクセスし、**GitHub / Codeberg** アカウントでログインします（過去のモジュールは、モジュール詳細ページの「このモジュールを認定」から所有権を取得できます）。
2. 左側の「新規モジュールを登録」→ フォームに記入：名前 / タイプ（module · adapter）/ PyPI パッケージ名 / 説明（10文字以上）/ 作者 / リポジトリアドレス（github.com または codeberg.org）/ カテゴリ（1 ツール · 2 娯楽 · 3 管理 · 4 通知 · 5 AI · 6 プラットフォーム · 7 分析）/ タグ / 最低 SDK バージョン
3. 提出すると即時反映され、「未検証」にマークされます（公式審査がまだ行われていないことを示し、ユーザーがインストール時にリスク警告を確認する必要があります）。「認証審査」が通過すると「検証済み」に変わります。

#### 方法2：API による自主登録（CLI / CI 環境）

**① アクセストークンの生成**：Workbench の「オープンインターフェース → アクセストークン」ページで、名前を入力して「トークンを生成」します。形式は `epat_` + 40桁の16進数で、**生成時に一度だけ表示されます**。2段階認証を有効にしているアカウントは「動的コード不要」にチェックを入れると、その後のセキュアなインターフェースでは `totp_code` を要求されなくなります。

**② リクエストの形式**：

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

リクエストボディは **UTF-8 エンコードの JSON** でなければなりません。Windows 終端ではデフォルトが GBK で、日本語が UTF-8 でないバイト列として書き込まれ、サーバー側で拒否されます（`415 ENCODING_INVALID` とエラーが返され、問題のあるフィールドが指摘されます）—— 事前に `chcp 65001` を実行するか、リクエストボディを UTF-8 ファイルに保存して `curl --data-binary @body.json` で送信してください。

**③ モジュールの登録**：

```bash
curl -X POST https://workbench.erisdev.com/api/modules/submit \
  -H "Authorization: Bearer epat_…" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModule",
    "type": "module",
    "package": "ErisPulse-MyModule",
    "description": "モジュール説明、10文字以上",
    "author": "Your Name",
    "repository": "https://github.com/you/MyModule",
    "category": 1,
    "tags": ["ツール"],
    "i18n": ["ja", "en"],
    "min_sdk_version": ">=2.7.0"
  }'
```

**④ 確認と管理**：`GET /api/modules/ops?name=MyModule&type=module` で提出・審査の進捗を確認できます。`POST /api/modules/manage` で編集 / 認定 / 削除、`POST /api/modules/batch` で一括操作が可能です。完全なエンドポイント一覧は Workbench の「使用文書」（トークン / 所有権認定 / モジュール管理 / FAQ）をご覧ください。

### 4. 公開済みモジュールの管理

Workbench にログインして「モジュールリスト」→ 自分のモジュールの詳細ページにアクセスすると、説明、リポジトリ、タグなどの編集が可能です（バージョン番号は PyPI から自動同期されます）、モジュールの削除、所有権の認定を依頼できます。API 側では `manage` / `batch` エンドポイントを使用します。

> 提出直後のモジュールは、リストに反映されるまで数分かかる場合があります。

## 公開済みモジュールの更新

1. `pyproject.toml` の `version` を更新します。
2. 再びビルドしてアップロードします：`python -m build && python -m twine upload dist/*`
3. モジュールストアは自動的に PyPI 上の最新バージョンを同期します。

ユーザーは `epsdk upgrade MyModule` でアップグレードできます。

## 公開前チェックリスト

PyPI に送信する前に、以下の項目を1つずつ確認してください：

### コード品質

- [ ] 公開 API にはすべての型注釈（関数の引数と戻り値）が付いています。
- [ ] 公開メソッドにはすべてのドキュメント文字列（`"""..."""` 形式、`:param` / `:return` / `:raises` を含む）が付いています。
- [ ] `ruff check` で警告がありません。
- [ ] テストカバレッジは 80% 以上です。
- [ ] `pytest` で全テストが通過しています。

### 兼容性

- [ ] `pyproject.toml` に最低 SDK バージョンが宣言されています：`dependencies = ["ErisPulse>=x.y.z"]`
- [ ] `get_meta()` の `ModuleMeta(min_sdk_version="x.y.z")` で、実行時の最低 SDK バージョンが宣言されています（アダプターはクラス属性 `min_sdk_version`、ドライバーはパッケージモジュールレベル属性、CLI 拡張は `Command` サブクラスのクラス属性）—— SDK バージョンが低すぎると、フレームワークが読み込み時に明確なエラーを報告してロードをスキップし、実行時に不明瞭な例外が発生するのを防ぎます。
- [ ] Python 3.10 / 3.11 / 3.12 / 3.13 でテスト済みです。
- [ ] 対象のオペレーティングシステム（Windows / Linux / macOS、該当する場合）でテスト済みです。
- [ ] 循環依存がありません。

### 設定

- [ ] 宣言的設定（`ConfigClass` + `BaseConfig` / `BotAccountConfig`）を使用している場合、設定フィールドには `description`（i18n 形式が推奨）と `ui` メタデータが付いています。
- [ ] i18n 翻訳キーを登録している場合、5つの言語（zh-CN / zh-TW / en / ja / ru）すべてをカバーしています。
- [ ] 敏感なフィールドには `secret=True` が付いています。

### ドキュメント

- [ ] `README.md` にインストール方法と基本的な使用例が記載されています。
- [ ] `README.md` に設定方法（設定ファイルの例 + 環境変数）が記載されています。
- [ ] `CHANGELOG.md` にすべての変更が記録されています。
- [ ] アダプターの場合は、プラットフォームの特徴に関するドキュメント（サポートする Send の種類、イベントの種類など）が更新されています。

### 公開

- [ ] `pyproject.toml` のバージョン番号が更新されています。
- [ ] ビルドが通っています：`python -m build`
- [ ] PyPI にアップロードされています：`python -m twine upload dist/*`
- [ ] インストールの検証が通っています：`pip install ErisPulse-xxx && epsdk run`

## 開発モードでのテスト

正式公開前に、ローカルで編集可能なモードでテストすることができます：

```bash
epsdk install -e /path/to/MyModule
# または
pip install -e /path/to/MyModule
```

## よくある質問

### パッケージ名は `ErisPulse-` で始める必要がありますか？

必須ではありませんが、推奨します。これは、PyPI 上で ErisPulse エコシステムのパッケージを識別するのに役立ちます。

### 1つのパッケージで複数のモジュールを登録できますか？

できます。`entry-points` に複数のキー/値を設定できます：

```toml
[project.entry-points."erispulse.module"]
"ModuleA" = "MyPackage:ModuleA"
"ModuleB" = "MyPackage:ModuleB"
```

### 審査にはどのくらい時間がかかりますか？

通常、1〜3営業日で完了します。モジュールストアの「マイモジュール」で検証ステータスを確認できます。

## Docker イメージによるアプリケーションの配布

PyPI に公開するのに適していないアプリケーション（プライベート依存、事前構成が必要な場合）は、**GitHub Container Registry (GHCR)** を使って Docker イメージを公開し、他のユーザーが `docker pull` でワンクリックで起動できるようにすることができます。

### 適用場面

- あなたが**完全なロボットアプリケーション**（モジュール + 設定 + エントリースクリプト）を持っていて、ワンクリックで配布したい
- モジュール/アダプターが**プライベートパッケージ**や特別なインストールフローを必要としており、PyPI には適していない
- **開梱即用**のデプロイメント方式を提供して、ユーザーの使用のハードルを下げたい

### 1. Dockerfile の作成

ErisPulse 公式のイメージをベースに、あなたのモジュールを追加するだけです：

```dockerfile
FROM erispulse/erispulse:latest

LABEL org.opencontainers.image.title="ErisPulse-MyModule" \
      org.opencontainers.image.description="モジュール説明" \
      org.opencontainers.image.url="https://github.com/yourname/ErisPulse-MyModule" \
      org.opencontainers.image.source="https://github.com/yourname/ErisPulse-MyModule"

COPY pyproject.toml README.md ./
COPY MyModule/ ./MyModule/

RUN uv pip install --system -e .
```

モジュールに追加のシステム依存（例：SSH クライアントなど）が必要な場合は、`RUN uv pip install` の後に追加します：

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*
```

> `erispulse/erispulse:latest` には ErisPulse、ErisPulse-Dashboard、Python 実行時環境、uv が含まれており、再度インストールする必要はありません。

### 2. GitHub Actions ワークフローの作成

`.github/workflows/docker-publish.yml` に作成します：

```yaml
name: Docker イメージの公開

on:
  workflow_dispatch:
  push:
    branches:
      - main
    tags:
      - "v*"

permissions:
  contents: read
  packages: write

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository_owner }}/my-bot

jobs:
  docker-publish:
    runs-on: ubuntu-latest

    steps:
      - name: コードのチェックアウト
        uses: actions/checkout@v4

      - name: QEMU の設定 (マルチアーキテクチャ対応)
        uses: docker/setup-qemu-action@v3

      - name: Docker Buildx の設定
        uses: docker/setup-buildx-action@v3

      - name: GitHub Container Registry へのログイン
        uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Docker メタデータの抽出
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=semver,pattern={{version}}
            type=semver,pattern={{major}}.{{minor}}
            type=raw,value=latest

      - name: Docker イメージのビルドとプッシュ
        uses: docker/build-push-action@v6
        with:
          context: .
          file: ./Dockerfile
          platforms: linux/amd64,linux/arm64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

> `GITHUB_TOKEN` は GitHub Actions が自動的に提供するため、手動でキーを作成する必要はありません。

### 3. ビルドのトリガー

コードをプッシュするか、タグを打つことで自動的にビルドされます：

```bash
# main ブランチにプッシュしてトリガー
git push origin main

# またはタグを打ってトリガー
git tag v1.0.0
git push origin v1.0.0
```

GitHub リポジトリの **Actions** ページから手動でトリガーすることもできます。

### 4. イメージを公開にする

GHCR のイメージはデフォルトで **private** です。他のユーザーがログインなしでプルできるようにするには、GitHub で公開設定に変更する必要があります：

1. リポジトリにアクセス → **Packages** → 対象の Package をクリック
2. **Package settings** → **Danger Zone** → **Change visibility** → **Public**

### 5. ユーザーの使用

ビルドが完了したら、ユーザーは `docker run` で1行で起動できます：

```bash
docker run -d \
  --name my-bot \
  -p 8000:8000 \
  -v $(pwd)/config:/app/config \
  -e TZ=Asia/Shanghai \
  -e ERISPULSE_DASHBOARD_TOKEN=your-token \
  --restart unless-stopped \
  ghcr.io/<your-username>/my-bot:latest
```

または `docker-compose.yml` を使用します：

```yaml
services:
  my-bot:
    image: ghcr.io/<your-username>/my-bot:latest
    container_name: my-bot
    ports:
      - "8000:8000"
    volumes:
      - ./config:/app/config
    environment:
      - TZ=Asia/Shanghai
      - ERISPULSE_DASHBOARD_TOKEN=${ERISPULSE_DASHBOARD_TOKEN:-}
    restart: unless-stopped
```

### Docker Hub への同時公開

ワークフローを拡張して、ログインステップの前に Docker Hub へのログインを追加し、`images` に Docker Hub アドレスを追加します：

```yaml
      - name: Docker Hub へのログイン
        uses: docker/login-action@v3
        with:
          registry: docker.io
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: Docker メタデータの抽出
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: |
            docker.io/<your-dockerhub-username>/my-bot
            ghcr.io/${{ github.repository_owner }}/my-bot
```

> `DOCKERHUB_USERNAME` と `DOCKERHUB_TOKEN` は、リポジトリの **Settings → Secrets** に追加する必要があります。

### Docker イメージ vs PyPI 公開

| 特性 | Docker イメージ (GHCR) | PyPI 公開 |
|------|---------------------|-----------|
| 分布方法 | `docker pull` でワンクリック実行 | `pip install` + 手動設定 |
| 適用範囲 | 完全なアプリケーション/ソリューション | 単一のモジュール/アダプター |
| プライベート依存 | 天然にサポート | プライベート PyPI ソースが必要 |
| モジュールストア | 不適切 | モジュールストアに登録可能 |
| マルチアーキテクチャ | amd64/arm64 をサポート | アーキテクチャに依存しない |

2つの方法は互いに矛盾しません。モジュールを PyPI でモジュールストアに公開すると同時に、GHCR で開梱即用の Docker イメージを提供することもできます。

## 次に進む

### 公開前に品質を確保する

- [モジュールテスト（ErisPulse-Testing）](testing.md) — 上記のチェックリストを自動テストで実行
- [モジュールのベストプラクティス](modules/best-practices.md) / [アダプターのベストプラクティス](adapters/best-practices.md) — 公開前のエンジニアリングの仕上げ

### 公開後にユーザーが使いやすいようにする

- [CLI コマンド](../user-guide/cli-reference.md) — ユーザー側の `epsdk install` / `epsdk upgrade` の動作
- [プラットフォーム特性ガイド](../platform-guide/README.md) — アダプター開発者がプラットフォームのドキュメントを維持する場所