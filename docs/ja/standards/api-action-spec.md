# ErisPulse API 動作標準

> [!TIP]
> **このドキュメントを読むタイミング**：Api DSL 標準動作（get_user_info / delete_message など）をアダプターで実装するとき、またはモジュールでプラットフォーム間でこれらの標準動作を呼び出す際に、パラメータと data フィールドを確認するときに参照してください。不要な場合はスキップしてください。

本文書では、ErisPulse アダプターにおける **OneBot12 標準 API 動作**の統一インターフェース仕様を定義し、モジュール開発者が標準インターフェースに従ってプログラミングできるようにし、アダプターがプラットフォーム固有の API にマッピングするようにします。

> **対象範囲**：OneBot12 標準動作のうち、`ApiDSL` はユーザー / グループ / チャンネル（Guild）/ メッセージ管理 / メタ（Meta）の一般的なインターフェースを強タイプメソッドとして提供します（`send_message` は `SendDSL.Raw_ob12` が担当します）。ファイルリソースの動作（upload_file / get_file）はフレームワークでデフォルトで利用可能で、§3.5 を参照してください。プラットフォーム拡張の動作は `Api.call("prefix.action", ...)` で呼び出します。規格に定義されている 31 個の動作はすべて SDK で呼び出し入口があります：ユーザー 3、グループ 6、チャンネル 12、メッセージ 2、ファイル 4、メタ動作 4；2 つの分片動作は段階ごとに Python メソッドに分割されます。入口が存在しても、具体的なアダプターがサポートしているとは限りません。`get_supported_actions` で実際の実装を確認する必要があります。

## 1. 設計背景

ErisPulse は OneBot12 をメッセージ、イベント、および動作のプロトコルベースラインとして採用し、フレームワークの利便性インターフェースと拡張を提供します。各アダプターの実際のカバレッジは個別に検証する必要があります。SDK にメソッドが存在するからといって、完全に互換性があるとは限りません。

`ApiDSL` は強タイプの標準動作メソッドを提供することで、この問題を解決します：

```
モジュールコード（クロスプラットフォーム統一）             アダプター実装（プラットフォーム固有）
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  アダプター call_api / オーバーライド
adapter.Api.get_group_list()      →  アダプター call_api / オーバーライド
adapter.Api.delete_message("id")  →  アダプター call_api / オーバーライド
```

## 2. 3 層の DSL 並列構造

ErisPulse アダプターには、3 つの並列の DSL 内部クラスがあり、それぞれ異なる役割を担います：

```
BaseAdapter
├── Send(SendDSL)       ← メッセージ送信（Text/Image/Raw_ob12）
├── Request(RequestDSL)  ← 要求操作（accept/reject）
└── Api(ApiDSL)          ← 標準 API 動作（ユーザー/グループ/チャンネル/メッセージ管理/ファイル/メタ）★
```

| DSL | 職責 | メソッドスタイル | 戻り値 |
|-----|------|---------|--------|
| `Send` | メッセージ送信 | チェーン + `asyncio.Task` | 標準レスポンス |
| `Request` | 要求イベント処理 | `asyncio.Task` | 標準レスポンス |
| `Api` | クエリ/管理操作 | `async` メソッド | 標準レスポンス |

## 3. 標準動作リスト

### 3.1 ユーザー関連

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | 無 | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | 無 | `list[get_user_info 応答]` |

### 3.2 グループ関連

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | 無 | `list[get_group_info 応答]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info 応答]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | 無 |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | 無 |

### 3.3 メッセージ管理

| メソッド | OB12 動作 | パラメータ | 説明 |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | メッセージの撤回/削除 |

> **メッセージ送信**（`send_message`）は `SendDSL` の `Raw_ob12` で処理され、`ApiDSL` には含まれません。

### 3.4 チャンネル（Guild）関連

OneBot12 チャンネル体系は 2 段階に分かれています：**チャンネル（guild）** と **サブチャンネル（channel）**。

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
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

> チャンネル体系とグループ（group）は互いに独立しています：Discord / QQ チャンネル / Kook などのプラットフォームはチャンネルのインターフェースを実装し、従来の QQ / WeChat はグループのインターフェースを実装します。両者は同時に存在するか、または一方のみが存在します。

### 3.5 ファイルリソース操作

> [!TIP]
> **フレームワークでデフォルトで利用可能**：`upload_file` / `get_file` はまずアダプターに透過されます。アダプターが `10002 Unsupported Action` を返した場合、フレームワークのデフォルトのファイルバックエンド（`sdk.file`、組み込みの local バックエンド）がバックアップし、ゼロ構成で送受信の閉ループが完了します。能力宣言のマーキングは不要です。アダプターが元の実装で成功を返した場合はそのまま透過され、動作は変わりません。フレームワークが発行する `file_id` は `ep:<sha256>` の形式（コンテンツアドレス、同一コンテンツは同一 id）です。`ep:` という接頭辞が付いた id は、どのアダプターであってもフレームワークが解析します。プラットフォーム固有の id は接頭辞がなく、その id を生成したアダプターに解析を依頼する必要があります。id が存在するだけで、現在のアダプターがそのリソースをダウンロードまたはアカウント間で再利用できるとは限りません。アダプターが非 `ep:` id をサポートしない場合は `10002 Unsupported Action` を返します（フレームワークはプラットフォーム id をバックアップしません）。動作は実装されているが、要求された取得方法がサポートされていない場合は、規格に従って `10004 Unsupported Param` を返します。不可アクセスの URL やパスを返してはいけません（フレームワークの local バックエンドは `path` / `data` をサポートし、URL を生成しません）。構成セクション `[ErisPulse.file]`：`enabled`（デフォルト true、false の場合はアダプターに透過）/ `dir` / `quota_mb` / `max_file_mb`（デフォルト 64.0、単ファイルサイズの上限 MB、0 = 無制限、超過は保存を拒否）/ `ttl_hours` / `cleanup_interval`（デフォルト 3600 秒、0 = 周期的なクリーンアップを無効化）/ `inbound_pin`（デフォルト false、true の場合はイベント構造時にバックグラウンドでインバウンドメディアセグメントを事前取得し、フレームワークのファイルバックエンドに保存し、`ep:` file_id を発行）。
>
> `SendDSL.File(file, filename)` は URL / パス / バイトの直送の便利なエントリポイントです（[送信メソッド規格](send-method-spec.md)を参照してください）。`upload_file` がリソース登録を完了したことを意味するわけではありません。

小ファイルの整包転送：

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256`（フレームワークデフォルトバックエンド）, `url`/`path`/`data` |

`get_file` の `type` が省略された場合、ソースに合わせてデフォルト値が設定されます：フレームワークの `ep:` id はデフォルトで `data`、プラットフォーム固有の id はデフォルトで `url`。明示的に `type="url"` を指定しても、`ep:` を解析しても `10004` を返します。

`upload_file` の `type` パラメータ：
- `"url"`：URL からアップロード（`url` を提供する必要あり）
- `"path"`：ローカルパスからアップロード（`path` を提供する必要あり）
- `"data"`：バイナリデータからアップロード（`data` を提供する必要あり）

#### 3.5.1 分片転送（大ファイル）

OneBot12 の `upload_file_fragmented` / `get_file_fragmented` は `stage` で段階を区別します。`ApiDSL` は同一動作の 3 段階または 2 段階を独立したメソッドに分割します（`offset` はバイトオフセット、`data` は JSON 中で Base64 です）；アダプターは実際の実装またはこれらの動作をサポートするバックエンドに委託する必要があります。SDK に段階メソッドがあるからといって、それがサポートされているとは限りません：

**分片アップロード 3 ステップ**：`prepare` → `transfer`（繰り返し各ブロック）→ `finish`

| メソッド | 対応ステージ | パラメータ | data 戻り値 |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id`（転送期間中使用） |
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

**分片ダウンロード 2 ステップ**：`prepare` → `transfer`（繰り返しブロック取得）

| メソッド | 対応ステージ | パラメータ | data 戻り値 |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data`（今回のブロックのバイト） |

#### 3.5.2 プラットフォームリソース動作とメッセージ添付の境界

2 つの層は混在しない：

- **プラットフォームリソース動作**（`upload_file` / `get_file` / 分片）は、プラットフォームにリソース登録表がある場合に成立します：QQBot `file_info`、Kook リソース url、WeChat 公衆号 / 企業微信 `media_id`、Matrix `mxc://`、Yunhu `fileKey`。登録表がないプラットフォーム（Discord、Email、Minecraft、Terminal、Sandbox、Webhook）は `10002` を返すのは意味的に正しいことで、能力不足ではありません。
- **メッセージ添付**（メディアセグメント）は各プラットフォームに存在し、形態は異なります：URL、multipart、`media_id`、`mxc://`、`file_path`、MIME base64、`base64://`。この層はフレームワーク内部の file モデルで統一されます：
  - 入力：`event.get_files()` / `event.get_file()` は任意の形態を bytes に解析し、`sdk.file.store` で `ep:`（コンテンツアドレス、重複排除、配額 / TTL / `max_file_mb` による管理）に変換します。`source_file_id` はプラットフォーム固有の値を保持します。セグメント内の URL は source メタデータとしてのみ使用されます—URL は期限切れ、認証ヘッダーが必要、または外部リンク不可であり、主なストレージとして使用されません。
  - プラットフォーム id の解析に失敗しても、セグメント内に http(s) URL がある場合は、Discord などの CDN 直リンクの場面でその URL をダウンロードします。
  - 出力：業務が `ep:` / url / path / bytes を提供し、アダプターの変換器がプラットフォームの形態にマッピングします。登録表がないプラットフォームは、直接 bytes を埋め込みます（Email の MIME添付など）。
- ファイルモデルがないプラットフォームの添付は upload / get-id プロセスを経由せず、完全に送受信されます；`10002` は添付機能の欠如を意味するわけではありません。

### 3.6 メタ（Meta）動作

メタ動作は特定のアカウントを対象とせず、`Using()` で Bot を指定する必要はありません。

| メソッド | OB12 動作 | パラメータ | data 戻り値 |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | イベントオブジェクトの配列（メタイベントを除く） |
| `get_supported_actions()` | `get_supported_actions` | 無 | `list[str]` 支援される動作名 |
| `get_status()` | `get_status` | 無 | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | 無 | `impl`, `version`, `onebot_version` |

### 3.7 一般的な拡張動作

| メソッド | 説明 |
|------|------|
| `call(action, **params)` | プラットフォーム拡張動作のエスケープハッチ、OB12 拡張命名規則 `{prefix}.{action}` に従います |

## 4. 使用方法

### 4.1 基本的な呼び出し

```python
from ErisPulse import adapter

# ユーザー情報を取得（クロスプラットフォーム統一）
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"ユーザー名: {user_name}")

# グループリストを取得
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# メッセージを撤回
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 特定の Bot アカウントを使用（複数アカウントモード）

```python
# 特定の Bot アカウントで操作を実行
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 プラットフォーム拡張動作

```python
# プラットフォーム固有の拡張動作を呼び出す（{prefix}.{action} 命名を推奨）
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 イベントハンドラで使用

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

`ApiDSL` のデフォルト実装は、標準動作名を `endpoint` として `adapter.call_api()` に直接渡します：

```python
# ApiDSL のデフォルト実装は以下と同等です：
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **アカウントフィールド**：フレームワークは、アダプター `call_api` の実際の消費方法に応じて自動的にアカウントのバインディングを調整します（標準名 `account_id`；旧名 `_account_id` は自動的に書き換えられます；関数体 `params.pop` は同様に認識されます）、消費されない場合はそのフィールドをプラットフォームパラメータに漏らさないように削除し、1 回のみ警告を表示します—消費形態は [アダプター開発 - アカウント解析](../developer-guide/adapters/core-concepts.md#アカウント解析) を参照してください。

**適用場面**：アダプターのバックエンドが OneBot12 標準動作プロトコルに準拠している場合、`call_api` は標準動作名を天然にサポートします（直接プロトコルに準拠したサービスに接続している場合）。

### 5.2 標準メソッドのオーバーライド（プラットフォーム固有 API へのマッピング）

アダプターは標準メソッドをオーバーライドして、プラットフォーム固有の API にマッピングすることができます：

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform 標準 API 動作実装"""

        async def get_user_info(self, user_id: str) -> dict:
            # プラットフォーム固有の API にマッピング
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # プラットフォーム側のエラー：341xx～345xx フレームワークが予約した 346xx を除く、3 桁を自前で使用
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

### 5.3 対応していない動作

アダプターがオーバーライドしていない標準メソッドはデフォルト実装（`call_api` に委譲）に従います。もし `call_api` でもその動作に対応していない場合は、標準エラー応答を返します：

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"対応していない動作: {endpoint}")
    # ... プラットフォーム API 呼び出し
```

モジュール開発者は、返り値の `retcode` で対応しているか判断できます：

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("このプラットフォームは友達リストの取得に対応していません")
```

## 6. 応答形式

すべての `ApiDSL` メソッドは、標準 API 応答形式を返します（[API 応答標準](api-response.md)を参照してください）：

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

> **注意**：情報取得系の動作の `message_id` は空文字列です（送信系の動作のみ `message_id` が付与されます）。

## 7. SendDSL / RequestDSL との関係

| 場面 | 使用する DSL | 例 |
|------|---------|------|
| メッセージ送信 | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| 承認/拒否リクエスト | `Request` | `adapter.Request("req_id").accept()` |
| ユーザー/グループ情報取得 | `Api` | `adapter.Api.get_user_info("123")` |
| メッセージ撤回 | `Api` | `adapter.Api.delete_message("msg_id")` |
| グループ退出 | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. アダプター実装チェックリスト

### 標準動作
- [ ] `call_api` が標準動作名を処理できる（または `ApiDSL` メソッドをオーバーライド）
- [ ] 対応していない動作は `retcode=10002` を返す
- [ ] 返り値は標準 API 応答形式に従う
- [ ] `data` フィールドは OB12 標準定義のフィールドを含む
- [ ] チャンネルプラットフォームは `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel` を実装する
- [ ] OneBot12 実装要件に従って標準メタ動作を提供する；`get_latest_events` は HTTP 通信方式で必須
- [ ] `get_supported_actions` の data は動作名の配列であり、実装済みのすべての動作を列挙する（`get_latest_events` は含まれない）、SDK メソッドのリストではない
- [ ] ファイル動作の対応状況、取得方法、および file_id の有効範囲が説明されている；直送 `SendDSL.File` はファイルリソース動作が実装された証拠とはならない

### 拡張動作
- [ ] プラットフォーム拡張動作は `{prefix}.{action}` という命名を使用
- [ ] 拡張動作のパラメータと応答は OB12 動作のリクエスト/応答構造に従う

## 9. 関連ドキュメント

**Api DSL の返り値を実装する際に併せて参照**：
- [API 応答標準](api-response.md) - アダプター API 応答形式の標準

**同じアダプターの他の DSL**：
- [送信メソッド規格](send-method-spec.md) - Send クラスのメソッド命名とパラメータの規格
- [リクエスト操作規格](request-action-spec.md) - Request DSL の使用方法

**イベント側の関連**：
- [イベント変換標準](event-conversion.md) - イベント形式とメッセージセグメントの標準