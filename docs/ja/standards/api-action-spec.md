# ErisPulse API アクション標準

> [!TIP]
> **この記事を読む必要があるとき**：アダプターで Api DSL 標準アクション（get_user_info / delete_message など）を実装するとき、またはモジュール内で標準アクションをプラットフォーム間で呼び出すときに、パラメータと data フィールドを確認するときに参照してください。必要なければスキップしてください。

本文書では、ErisPulse アダプターにおける **OneBot12 標準 API アクション**の統一インターフェース規格を定義し、モジュール開発者が標準インターフェースに従ってプログラミングできるようにし、アダプターがプラットフォーム固有の API にマッピングするようにします。

> **対象範囲**：OneBot12 標準アクションのうち、`ApiDSL` が提供するユーザー / グループ / チャンネル（Guild）/ メッセージ管理 / 元（Meta）の一般的なインターフェースの強タイプメソッド（`send_message` は `SendDSL.Raw_ob12` が担当）。ファイルリソースアクション（upload_file / get_file）はフレームワークでデフォルトで利用可能で、§3.5 を参照してください。プラットフォーム拡張アクションは `Api.call("prefix.action", ...)` で呼び出されます。規格に定められた 31 個のアクションにはすべて SDK の呼び出しエントリがあります：ユーザー 3、グループ 6、チャンネル 12、メッセージ 2、ファイル 4、メタアクション 4；2 つのスライスアクションは段階的に Python メソッドに分割されます。エントリが存在しても、具体的なアダプターがサポートしているとは限りません。必ず実際の実装と `get_supported_actions` を確認してください。

## 1. 設計背景

ErisPulse は OneBot12 をメッセージ、イベント、アクションのプロトコルベースラインとして採用し、フレームワークの便利なインターフェースと拡張を提供します。各アダプターの実際のカバレッジは個別に検証する必要があり、SDK にメソッドが存在するからといって完全に互換性があるとは限りません。

`ApiDSL` は強タイプの標準アクションメソッドを提供することで、この問題を解決します：

```
モジュールコード（跨プラットフォーム統一）             アダプター実装（プラットフォーム固有）
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  アダプター call_api / オーバーライド
adapter.Api.get_group_list()      →  アダプター call_api / オーバーライド
adapter.Api.delete_message("id")  →  アダプター call_api / オーバーライド
```

## 2. 3層の DSL 並列構造

ErisPulse アダプターには、それぞれ異なる役割を持つ 3 つの並列の DSL 内部クラスがあります：

```
BaseAdapter
├── Send(SendDSL)       ← メッセージ送信（Text/Image/Raw_ob12）
├── Request(RequestDSL)  ← 要求操作（accept/reject）
└── Api(ApiDSL)          ← 標準 API アクション（ユーザー/グループ/チャンネル/メッセージ管理/ファイル/メタ）★
```

| DSL | 職責 | メソッドスタイル | 戻り値 |
|-----|------|---------|--------|
| `Send` | メッセージ送信 | チェーン + `asyncio.Task` | 標準レスポンス |
| `Request` | 要求イベント処理 | `asyncio.Task` | 標準レスポンス |
| `Api` | 検索/管理操作 | `async` メソッド | 標準レスポンス |

## 3. 標準アクションリスト

### 3.1 ユーザー関連

| メソッド | OB12 アクション | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | 無 | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | 無 | `list[get_user_info 応答]` |

### 3.2 グループ関連

| メソッド | OB12 アクション | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | 無 | `list[get_group_info 応答]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info 応答]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | 無 |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | 無 |

### 3.3 メッセージ管理

| メソッド | OB12 アクション | パラメータ | 説明 |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | メッセージの撤回/削除 |

> **メッセージ送信**（`send_message`）は `SendDSL` の `Raw_ob12` で処理され、`ApiDSL` には含まれません。

### 3.4 チャンネル（Guild）関連

OneBot12 のチャンネル体系は 2 段階です：**チャンネル（guild）** と **サブチャンネル（channel）**。

| メソッド | OB12 アクション | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_guild_info(guild_id)` | `get_guild_info` | `guild_id: str` | `guild_id`, `guild_name` |
| `get_guild_list()` | `get_guild_list` | 無 | `list[get_guild_info 応答]` |
| `set_guild_name(guild_id, guild_name)` | `set_guild_name` | `guild_id: str`, `guild_name: str` | 無 |
| `get_guild_member_info(guild_id, user_id)` | `get_guild_member_info` | `guild_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_guild_member_list(guild_id)` | `get_guild_member_list` | `guild_id: str` | `list[get_guild_member_info 応答]` |
| `leave_guild(guild_id)` | `leave_guild` | `guild_id: str` | 無 |
| `get_channel_info(guild_id, channel_id)` | `get_channel_info` | `guild_id: str`, `channel_id: str` | `channel_id`, `channel_name` |
| `get_channel_list(guild_id, *, joined_only)` | `get_channel_list` | `guild_id: str`, `joined_only: bool=false` | `list[get_channel_info 応答]` |
| `set_channel_name(guild_id, channel_id, channel_name)` | `set_channel_name` | `guild_id`, `channel_id`, `channel_name` | 無 |
| `get_channel_member_info(guild_id, channel_id, user_id)` | `get_channel_member_info` | `guild_id`, `channel_id`, `user_id` | `user_id`, `user_name`, `user_displayname` |
| `get_channel_member_list(guild_id, channel_id)` | `get_channel_member_list` | `guild_id`, `channel_id` | `list[get_channel_member_info 応答]` |
| `leave_channel(guild_id, channel_id)` | `leave_channel` | `guild_id`, `channel_id` | 無 |

> チャンネル体系はグループ（group）とは独立です：Discord / QQ チャンネル / Kook などのプラットフォームはチャンネルインターフェースを実装し、従来の QQ / WeChat はグループインターフェースを実装します。両者は同時に存在するか、または一方のみが存在します。

### 3.5 ファイルリソース操作

> [!TIP]
> **フレームワークデフォルトで利用可能**：`upload_file` / `get_file` はまずアダプターに透過的に渡されます。アダプターが `10002 Unsupported Action` を返した場合は、フレームワークのデフォルトファイルバックエンド（`sdk.file`、内蔵の local バックエンド）がバックアップし、ゼロ構成で送受信の閉ループが完了します。能力宣言のマーキングは不要です。
> アダプターのネイティブ実装が成功を返した場合はそのまま透過的に渡され、動作は変わりません。
> フレームワークが発行する `file_id` は `ep:<sha256>` の形式（内容アドレス、同じ内容は同じ ID）です。`ep:` プレフィックスの ID は、現在のアダプターが何であってもフレームワークが解析します。プラットフォームネイティブの ID はプレフィックスがなく、その参照を生成したアダプターに解析を任せる必要があります。メッセージセグメントにこのフィールドが存在するからといって、現在のアダプターがそのリソースをダウンロードまたはアカウント間で再利用できると仮定してはなりません。
> アダプターが `ep:` 以外の ID をサポートしない場合は `10002 Unsupported Action` を返します（フレームワークはプラットフォーム ID をバックアップしません）。アクションは実装されていますが、要求された取得方法をサポートしない場合は、規格に従って `10004 Unsupported Param` を返します。アクセスできない URL やパスを返してはいけません（フレームワークの local バックエンドは `path` / `data` をサポートし、URL を生成しません）。
> 設定節 `[ErisPulse.file]`：`enabled`（デフォルト true、false の場合はアダプターに透過的に戻る）/ `dir` / `quota_mb` / `max_file_mb`（デフォルト 64.0、単ファイルサイズ上限 MB、0 = 無制限、超過は保存を拒否）/ `ttl_hours` / `inbound_pin`（デフォルト false、true の場合はイベント構築時にバックグラウンドで入力メディアセグメントを事前取得し、フレームワークファイルバックエンドに保存し、`ep:` file_id を発行）。
>
> `SendDSL.File(file, filename)` は URL / パス / バイトの直送便利エントリです（[送信メソッド規格](send-method-spec.md)を参照してください）。`upload_file` がリソース登録を完了したとは限りません。

**小ファイルの整包転送**：

| メソッド | OB12 アクション | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256`（フレームワークデフォルトバックエンド）, `url`/`path`/`data` |

`upload_file` の `type` パラメータ：
- `"url"`：URL からアップロード（`url` を提供する必要がある）
- `"path"`：ローカルパスからアップロード（`path` を提供する必要がある）
- `"data"`：バイナリデータからアップロード（`data` を提供する必要がある）

#### 3.5.1 スライス転送（大ファイル）

OneBot12 の `upload_file_fragmented` / `get_file_fragmented` は `stage` で段階を区別します。`ApiDSL` は同一アクションの三段階または二段階を独立したメソッドに分割します（`offset` はバイトオフセット、`data` は JSON 中で Base64 で表現）；アダプターは実際の実装またはそれらのアクションをサポートするバックエンドに委託する必要があります。SDK に段階メソッドがあるからといって、実装されていると宣言してはいけません：

**スライスアップロード三段階**：`prepare` → `transfer`（各スライスを繰り返し）→ `finish`

| メソッド | 対応ステージ | パラメータ | data 戻り値 |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id`（転送中使用） |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | 無 |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str`（ファイル全体の検証） | `file_id` |

```python
total = os.path.getsize(path)
r = await adapter.Api.upload_file_fragmented_prepare(os.path.basename(path), total)
fid = r["data"]["file_id"]
offset = 0
with open(path, "rb") as f:
    while chunk := f.read(65536):
        await adapter.Api.upload_file_fragmented_transfer(fid, offset, chunk)
        offset += len(chunk)
sha256 = hashlib.sha256(open(path, "rb").read()).hexdigest()
await adapter.Api.upload_file_fragmented_finish(fid, sha256)
```

**スライスダウンロード二段階**：`prepare` → `transfer`（各スライスを繰り返し）

| メソッド | 対応ステージ | パラメータ | data 戻り値 |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data`（今回のスライスのバイト） |

#### 3.5.2 プラットフォームリソースアクションとメッセージ添付の境界

二つの層は混在しない：

- **プラットフォームリソースアクション**（`upload_file` / `get_file` / スライス）は、プラットフォームにリソース登録表がある場合に成立します：QQBot `file_info`、Kook リソース URL、WeChat 公衆号 / 企業WeChat `media_id`、Matrix `mxc://`、Yunhu `fileKey`。登録表がないプラットフォーム（Discord、Email、Minecraft、Terminal、Sandbox、Webhook）は `10002` を返すのが正しく、能力不足ではありません。
- **メッセージ添付**（メディアセグメント）は各プラットフォームに存在し、形態は様々です：URL、multipart、`media_id`、`mxc://`、`file_path`、MIME base64、`base64://`。この層はフレームワーク内部の file モデルで統一されます：
  - 入力：`event.get_files()` / `event.get_file()` は任意の形態を bytes に解析し、`sdk.file.store` で `ep:`（内容アドレス重複排除、クォータ / TTL / `max_file_mb` で管理）に铸えます；`source_file_id` はプラットフォームの元値を保持します。セグメント内の URL は source 元データとしてのみ使用されます——URL は期限切れ、認証ヘッダが必要、または外部リンク不可であり、主ストレージとして使用しないでください。
  - プラットフォーム id 解析に失敗したが、セグメント内に http(s) URL がある場合は、URL をダウンロードする（Discord などの CDN 直リンクの場面）。
  - 出力：業務は `ep:` / url / path / bytes を与え、アダプターの変換器がプラットフォームの形態にマッピングします；登録表がないプラットフォームは直接 bytes を埋め込みます（Email MIME 添付など）。
- ファイルモデルがないプラットフォームの添付は upload / get-id フローを経由せず、依然として完全に送受信されます；`10002` は添付能力の不足を意味しません。

### 3.6 メタ（Meta）アクション

メタアクションは具体的なアカウントを対象とせず、`Using()` で Bot を指定する必要はありません。

| メソッド | OB12 アクション | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | イベントオブジェクトの配列（メタイベントを含まない） |
| `get_supported_actions()` | `get_supported_actions` | 無 | `list[str]` 支持するアクション名 |
| `get_status()` | `get_status` | 無 | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | 無 | `impl`, `version`, `onebot_version` |

### 3.7 一般的な拡張アクション

| メソッド | 説明 |
|------|------|
| `call(action, **params)` | プラットフォーム拡張アクションの緊急出口、OB12 拡張命名規則 `{prefix}.{action}` に従います |

## 4. 使用方法

### 4.1 基本的な呼び出し

```python
from ErisPulse import adapter

# ユーザー情報の取得（跨プラットフォーム統一）
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"ユーザー名: {user_name}")

# グループリストの取得
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# メッセージの撤回
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 Botアカウントの指定（複数アカウントモード）

```python
# 指定された Bot アカウントで操作を実行
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 プラットフォーム拡張アクション

```python
# プラットフォーム固有の拡張アクションの呼び出し（{prefix}.{action} 命名を推奨）
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 イベントハンドラ内で使用

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # 送信者の詳細情報を取得
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"こんにちは、{user_name}！")
```

## 5. アダプター実装

### 5.1 デフォルト動作（ゼロ構成）

`ApiDSL` のデフォルト実装は、標準アクション名を `endpoint` として `adapter.call_api()` に直接渡します：

```python
# ApiDSL のデフォルト実装は以下の通り：
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **アカウントフィールド**：フレームワークはアダプター `call_api` の実際の消費方法に応じて自動的にアカウントバインディングを適応します（標準名 `account_id`；旧名 `_account_id` は自動的に書き換えられます；関数体 `params.pop` は同様に認識されます）、消費されない場合は該当フィールドをプラットフォームパラメータに漏洩させないように削除し、1 回警告します——消費形態は [アダプター開発 - アカウント解析](../developer-guide/adapters/core-concepts.md#アカウント解析) を参照してください。

**適用場面**：アダプターの下層バックエンドが OneBot12 標準アクションプロトコルに準拠している場合、`call_api` は天然に標準アクション名をサポートします（例えば、同規格のサービスに直接接続する場合）。

### 5.2 標準メソッドのオーバーライド（プラットフォームネイティブ API へのマッピング）

アダプターは個々の標準メソッドをオーバーライドし、プラットフォームネイティブ API にマッピングすることができます：

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform 標準 API アクション実装"""

        async def get_user_info(self, user_id: str) -> dict:
            # プラットフォームネイティブ API にマッピング
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # プラットフォーム側エラー：341xx～345xx の 3 桁を独自に使用（346xx はフレームワークが予約、使用しないでください）
                return self._adapter.make_error(retcode=34400, message="ユーザーが存在しません")

            user = raw["data"]
            return self._adapter.make_response(
                data={
                    "user_id": str(user["id"]),
                    "user_name": user.get("nick", ""),
                    "user_displayname": user.get("display_name", ""),
                    "user_remark": user.get("remark", ""),
                },
                raw=raw,
            )

        async def get_friend_list(self) -> dict:
            raw = await self._adapter._request("GET", "/friends")
            friends = [
                {
                    "user_id": str(u["id"]),
                    "user_name": u.get("nick", ""),
                    "user_displayname": u.get("display_name", ""),
                    "user_remark": u.get("remark", ""),
                }
                for u in raw.get("data", [])
            ]
            return self._adapter.make_response(data=friends, raw=raw)
```

### 5.3 未サポートのアクション

アダプターがオーバーライドしていない標準メソッドはデフォルト実装（`call_api` に委譲）に従います。もし `call_api` がそのアクションをサポートしていない場合は、標準エラーレスポンスを返します：

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"サポートされていないアクション: {endpoint}")
    # ... プラットフォーム API 呼び出し
```

モジュール開発者は戻り値の `retcode` でサポートの有無を判断できます：

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("このプラットフォームは友達リストの取得をサポートしていません")
```

## 6. レスポンス形式

`ApiDSL` のすべてのメソッドは、標準 API レスポンス形式を返します（[API レスポンス標準](api-response.md)を参照）：

```json
{
    "status": "ok",
    "retcode": 0,
    "data": { ... },
    "message_id": "",
    "message": "",
    "myplatform_raw": { ... }
}
```

> **注意**：情報取得系アクションの `message_id` は空文字列です（メッセージ送信系アクションにのみ `message_id` があります）。

## 7. SendDSL / RequestDSL との関係

| ステージ | 使用する DSL | 例 |
|------|---------|------|
| メッセージ送信 | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| 承認/拒否リクエスト | `Request` | `adapter.Request("req_id").accept()` |
| ユーザー/グループ情報取得 | `Api` | `adapter.Api.get_user_info("123")` |
| メッセージ撤回 | `Api` | `adapter.Api.delete_message("msg_id")` |
| グループ退出 | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. アダプター実装チェックリスト

### 標準アクション
- [ ] `call_api` は標準アクション名を処理できる（または `ApiDSL` の対応メソッドをオーバーライド）
- [ ] 未サポートのアクションは `retcode=10002` を返す
- [ ] 戻り値は標準 API レスポンス形式に従う
- [ ] `data` フィールドには OB12 標準定義のフィールドが含まれる
- [ ] チャンネルプラットフォームは `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel` を実装する
- [ ] OneBot12 実装要件に従い、標準メタアクションを提供する；`get_latest_events` は HTTP 通信方式のみ必須でサポートする
- [ ] `get_supported_actions` の data はアクション名の配列；実装済みのアクションをすべてリストする（`get_latest_events` を含まない場合もある）；SDK のメソッドリストではない
- [ ] ファイルアクションのサポート状況、取得方法、および file_id の有効範囲を説明する；直送 `SendDSL.File` はファイルリソースアクションの実装済みの証拠とはならない

### 拡張アクション
- [ ] プラットフォーム拡張アクションは `{prefix}.{action}` で命名する
- [ ] 拡張アクションのパラメータとレスポンスは OB12 アクションの要求/レスポンス構造に従う

## 9. 関連文書

**Api DSL の戻り値を実装する際に併せて参照する**：
- [API レスポンス標準](api-response.md) - アダプター API レスポンス形式の標準

**同一アダプターの他の DSL**：
- [送信メソッド規格](send-method-spec.md) - Send クラスのメソッド命名とパラメータの規格
- [リクエスト操作規格](request-action-spec.md) - Request DSL の使用方法

**イベント側の関連**：
- [イベント変換標準](event-conversion.md) - イベント形式とメッセージセグメントの標準