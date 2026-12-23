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

## 速報

全体のプロセスは3つのステップで完了します：プロジェクトの設定 → PyPI への公開 → モジュールストアへの登録。

### 1. pyproject.toml の設定

プロジェクトディレクトリに `pyproject.toml`、`README.md` が含まれていることを確認し、タイプに応じて entry-points を設定します。

#### モジュール

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "モジュールの機能説明"
requires-python = ">=3.11"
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
description = "アダプターの機能説明"
requires-python = ">=3.11"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **注意**：パッケージ名は `ErisPulse-` で始めるのが推奨です。entry-point のキー名（例：`"MyModule"`）は、SDK 内でのモジュールのアクセス名として使用されます。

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

### 3. モジュールストア（ErisPulse Workbench）への登録

モジュールの収録と認証はすべて **ErisPulse Workbench** で行います：**[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**。登録後、`repository_dispatch` によってモジュールインデックスリポジトリに通知され、ワークフローが完了するとストアに追加されます（通常数分）。ワークベンチのログイン、トークン、所有権の認証、ホスティングドメインについては [ErisPulse Workbench](../ecosystem/workbench.md) を参照してください。

#### 方法1: ウェブページからの登録（初回使用を推奨）

1. ワークベンチを開き、**GitHub / Codeberg** アカウントでログインします（過去のモジュールは、モジュール詳細ページから「このモジュールを認証」をクリックして所有権を取得できます）。
2. 左側の「新規モジュールを登録」→ フォームに記入：名前 / タイプ（module · adapter）/ PyPI パッケージ名 / 説明（10文字以上）/ 作者 / リポジトリアドレス（github.com または codeberg.org）/ カテゴリ（1 工具 · 2 娯楽 · 3 管理 · 4 通知 · 5 AI · 6 プラットフォーム · 7 分析）/ タグ / 最低 SDK バージョン
3. 登録すると即座に有効になり、「未検証」にマークされます（公式の審査がまだ行われていないことを示し、ユーザーがインストール時にリスク警告を受け、確認が必要です）。「認証審査」が通ると「検証済み」に変更されます。

#### 方法2: API による自主登録（CLI / CI 環境）

**① アクセストークンの生成**：ワークベンチの「オープンインターフェース → アクセストークン」ページで、名前を入力して「トークンを生成」をクリックします。形式は `epat_` + 40桁の16進数で、**生成時に一度だけ表示されます**。2段階認証を有効にしているアカウントは「動的コード不要」にチェックを入れることで、その後のセキュアなインターフェースで `totp_code` の入力が不要になります。

**② 呼び出しの規約**：

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

リクエストボディは **UTF-8 エンコードの JSON** でなければなりません。Windows ターミナルのデフォルトは GBK であるため、日本語が UTF-8 以外のバイト列として書き込まれ、サーバーは直接拒否します（エラー `415 ENCODING_INVALID` が返され、問題のあるフィールドが明示されます）。そのため、`chcp 65001` を実行するか、リクエストボディを UTF-8 ファイルに保存して `curl --data-binary @body.json` を使用して送信してください。

**③ モジュールの登録**：

```bash
curl -X POST https://workbench.erisdev.com/api/modules/submit \
  -H "Authorization: Bearer epat_…" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModule",
    "type": "module",
    "package": "ErisPulse-MyModule",
    "description": "モジュールの説明、10文字以上",
    "author": "Your Name",
    "repository": "https://github.com/you/MyModule",
    "category": 1,
    "tags": ["工具"],
    "i18n": ["zh", "en"],
    "min_sdk_version": ">=2.7.0"
  }'
```

**④ 検索と管理**：`GET /api/modules/ops?name=MyModule&type=module` で登録・審査の進捗を確認できます。`POST /api/modules/manage` で編集・認証・削除が可能。`POST /api/modules/batch` で一括操作が可能です。詳細なエンドポイント一覧は、ワークベンチの「使用文書」（トークン / 所有権認証 / モジュール管理 / FAQ）を参照してください。

### 4. 公開済みのモジュールの管理

ワークベンチの「モジュールリスト」にログイン → 自分のモジュールの詳細ページで、説明、リポジトリ、タグなどを編集できます（バージョン番号は自動的に PyPI から同期されます）、モジュールの削除、所有権の認証を開始できます。API 側では `manage` / `batch` エンドポイントを使用します。

> 新しく登録したモジュールは、リストに表示されるまで数分かかる場合があります。

## 公開済みモジュールの更新

1. `pyproject.toml` の `version` を更新します。
2. 再びビルドしてアップロードします：`python -m build && python -m twine upload dist/*`
3. モジュールストアは自動的に PyPI 上の最新バージョンを同期します。

ユーザーは `epsdk upgrade MyModule` でアップグレードできます。

## リリース前のチェックリスト

PyPI にプッシュする前に、以下の項目を一つずつ確認してください。

### コード品質

- [ ] 公開 API にはすべての型アノテーション（関数シグネチャと戻り値）が存在する
- [ ] 公開メソッドにはすべてのドキュメント文字列（`"""..."""` 形式、`:param` / `:return` / `:raises` を含む）が存在する
- [ ] `ruff check` で警告が一切出ない
- [ ] テストカバレッジが 80% 以上
- [ ] `pytest` で全テストケースが通過する

### 兼容性

- [ ] `pyproject.toml` に最低 SDK バージョンが宣言されている：`dependencies = ["ErisPulse>=x.y.z"]`
- [ ] モジュールは `get_meta()` の `ModuleMeta(min_sdk_version="x.y.z")` で実行時の最低 SDK バージョンを宣言している（アダプタはクラス属性 `min_sdk_version` を使用、ドライバはパッケージモジュールレベル属性を使用、CLI 拡張は `Command` 子クラスのクラス属性を使用）——ユーザー環境の SDK バージョンが低すぎる場合、フレームワークはロード時に明確なエラーを発生させ、読み込みをスキップし、不明瞭なランタイムエラーを引き起こさない
- [ ] Python 3.11 / 3.12 / 3.13 / 3.14 / 3.15 でテスト済み
- [ ] 対象とするオペレーティングシステム（Windows / Linux / macOS、該当する場合）でテスト済み
- [ ] 循環依存が存在しない

### 設定

- [ ] 宣言的設定（`ConfigClass` + `BaseConfig` / `BotAccountConfig`）を使用している場合、設定フィールドには `description`（i18n 形式が推奨）と `ui` メタデータが存在する
- [ ] i18n 翻訳キーを登録している場合、5 言語すべて（zh-CN / zh-TW / en / ja / ru）をカバーしている
- [ ] 敏感なフィールドには `secret=True` が設定されている

### ドキュメント

- [ ] `README.md` にインストール方法と基本的な使用例が記載されている
- [ ] `README.md` に設定方法（設定ファイルの例 + 環境変数）が記載されている
- [ ] `CHANGELOG.md` にすべての変更履歴が記録されている
- [ ] アダプタはプラットフォームの機能ドキュメントを更新している（サポートする Send タイプ、イベントタイプなど）

### リリース

- [ ] `pyproject.toml` のバージョン番号が更新されている
- [ ] ビルドが成功する：`python -m build`
- [ ] PyPI にアップロード済み：`python -m twine upload dist/*`
- [ ] インストールの検証が成功する：`pip install ErisPulse-xxx && epsdk run`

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