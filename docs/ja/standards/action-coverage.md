# OneBot12 標準アクションアダプタ上書き対照表

> [!TIP]
> **この文書を読むタイミング**：モジュールが標準アクション（`get_group_member_list` / `upload_file` など）をプラットフォーム間で呼び出す場合、対象のアダプタがそのアクションをサポートしているか、サポートしていない場合にどのような値を返すかを確認する必要があるとき。または、アダプタの標準アクション上書きのレビュー、特定の unsupported リストを照合する際に本文を参照する。必要がない場合はスキップしてください。

本文は、[API アクション標準](api-action-spec.md)の 31 個の標準アクションが各公式アダプタに対して静的監査した結果を示しています。各アダプタの `Core.py` の `call_api` ルーティング、`Api` 内部クラスの上書き、および 10002 集合を読み取り、判定を行いました。**監査時点：2026-12-11**、各アダプタのリポジトリの当時のソースコード（バージョンは[略語対照](#アダプタ略語対照)を参照）に基づいています。アダプタは継続的に更新されるため、実行時のサポート性は `get_supported_actions` と実際の `retcode` の返り値によって判断してください。

## 図例

| マーク | 意味 |
|------|------|
| **N** | ネイティブ実装：`Api` がカバーする、または `call_api` ルートがプラットフォーム API にマッピングされる（`send_message` は `Send.Raw_ob12` を経由）、プラットフォームの機能は公開文書に従っており、またはアダプタのローカル動作 |
| **P** | 透かし転送：アクション名をそのままプロトコルサービスに転送し、プロトコルに従ってサポートが期待できる（OB12 サービスには全部 31 動作が期待できる；OB11 サービスは同名のアクションのみ） |
| **U** | 不支持：アダプタが明示的に `10002` を返す、または実装がなくプロトコルの期待もない（一部の未実装アクションは原始エンドポイントに転送され、実際にはプラットフォームのエラーコードとなる、[一般的な注記](#一般的な注記)を参照） |
| **?** | 核査不能：アダプタに実装コードまたは透かし経路があるが、プラットフォーム / サービスには公開文書がなく、実際の可用性を核査できない（[公開文書のないプラットフォーム](#公開文書のないプラットフォーム)を参照） |

`†` は、署名が標準から逸脱している（追加のコンテキストパラメータが必要）ことを示し、[署名逸脱注記](#署名逸脱注記)を参照。

## カバレッジマトリクス

行 = 31の標準アクション（カテゴリ別にグループ化）、列 = アダプタの略称。`send_message` 行は、標準エントリ `Send.Raw_ob12` に基づいて判定されます。

| アクション | OB11 | OB12 | SL | DC | Kook | QQ | Oopz | TG | MX | YH | YHU | BILI | Allons | WeCom | MP | Email | MC | Term | SB | WH |
|------|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
| **ユーザー（3）** | | | | | | | | | | | | | | | | | | | | |
| `get_self_info` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | U | N | N | N | N | N | N | N |
| `get_user_info` | N | P | ? | N | N | U | ? | N | N | N | U | ? | U | N | U | U | U | N | U | U |
| `get_friend_list` | P | P | ? | U | U | U | ? | U | U | U | U | U | U | U | U | U | U | N | U | U |
| **グループ（6）** | | | | | | | | | | | | | | | | | | | | |
| `get_group_info` | P | P | ? | U | U | N | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U |
| `get_group_list` | P | P | ? | U | U | U | ? | U | N | U | U | U | U | U | U | U | U | N | U | U |
| `get_group_member_info` | P | P | ? | U | U | N | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| `get_group_member_list` | P | P | ? | U | U | N | U | U | N | U | ? | U | U | U | U | U | U | U | U | U |
| `set_group_name` | P | P | ? | U | U | U | U | U | N | U | U | U | U | U | U | U | U | U | U | U |
| `leave_group` | N | P | ? | U | U | U | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| **メッセージ（2）** | | | | | | | | | | | | | | | | | | | | |
| `send_message` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | ? | N | N | N | N | N | N | N |
| `delete_message` | N | P | ? | N | N | N | ? | N | N | N† | ?† | U | ? | U | U | U | U | U | U | U |
| **チャンネル（12）** | | | | | | | | | | | | | | | | | | | | |
| `get_guild_info` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_guild_name` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_info` | U | P | ? | N | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_list` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_guild` | U | P | ? | N | U | U | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_info` | U | P | ? | N | N | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_channel_name` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_info` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_list` | U | P | ? | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_channel` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **ファイル（4）** | | | | | | | | | | | | | | | | | | | | |
| `upload_file` | N† | P | ?† | U | N | N† | U | U | N | N | U | U | U | N | N | U | U | U | U | U |
| `get_file` | U | P | ? | U | N | U | ? | N | N | N | U | U | U | N | N | U | U | U | U | U |
| `upload_file_fragmented` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_file_fragmented` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **メタ（4）** | | | | | | | | | | | | | | | | | | | | |
| `get_latest_events` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_supported_actions` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_status` | P | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_version` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |

## 适配器略称一覧

| 略称 | 适配器リポジトリ | 審査済みバージョン |
|------|-----------|---------|
| OB11 | ErisPulse-OneBotAdapter | 4.6.6 |
| OB12 | ErisPulse-OneBot12Adapter | 4.6.4 |
| SL | ErisPulse-SnowLumaAdapter | 0.3.7 |
| DC | ErisPulse-DiscordAdapter | 4.4.7 |
| Kook | ErisPulse-KookAdapter | 4.3.11 |
| QQ | ErisPulse-QQBotAdapter | 5.3.8 |
| Oopz | ErisPulse-OopzAdapter | 0.1.4 |
| TG | ErisPulse-TelegramAdapter | 4.3.7 |
| MX | ErisPulse-MatrixAdapter | 4.6.6 |
| YH | ErisPulse-YunhuAdapter | 4.6.7 |
| YHU | ErisPulse-YunhuUserAdapter | 4.6.3 |
| BILI | ErisPulse-BilibiliAdapter | 0.3.4 |
| Allons | ErisPulse-AllonsAdapter | 4.3.6 |
| WeCom | ErisPulse-WeComAdapter | 0.1.5 |
| MP | ErisPulse-WechatMpAdapter | 4.3.5 |
| Email | ErisPulse-EmailAdapter | 4.3.5 |
| MC | ErisPulse-MinecraftAdapter | 0.1.4 |
| Term | ErisPulse-TerminalAdapter | 1.2.3 |
| SB | ErisPulse-SandboxAdapter | 4.2.6 |
| WH | ErisPulse-WebhookAdapter | 4.3.3 |

## 一般注記

- **ファイル操作の U は呼び出しの失敗を必ずしも意味しない**：`upload_file` / `get_file` / 2 つの断片操作が `10002` を返した場合、フレームワークはデフォルトのファイルバックエンド（`sdk.file`）でバックアップし、`ep:` プレフィックス付きの file_id を発行する。マトリックスはアダプタ層の動作を記録する。プラットフォームのネイティブ ID は `ep:` プレフィックスを持たず、フレームワークはバックアップしない。詳細は [API 動作標準 §3.5](api-action-spec.md#35-ファイルリソース操作) を参照。
- **U の2つの表現**：Kook / QQ / Oopz / Allons / BILI / YHU / Email / MC / Term / SB / WH は、未実装の操作に対して明示的に `10002` を返す。DC / TG / MX / WeCom / MP / YH の一部の未実装操作（下表に個別に記載）は、元のエンドポイントを透過し、実際には `34100` などのプラットフォームのエラーコードを返す。モジュールは `retcode == 10002` を基準にサポートを判断し、透過失敗も利用できない。
- **断片操作は基本動作名でルーティングされる**：`ApiDSL` の段階メソッド（prepare / transfer / finish）は `upload_file_fragmented` / `get_file_fragmented` 動作名に `stage` パラメータを追加して `call_api` を呼び出し、マトリックスは基本動作名で判定する。
- **OB11 の P は OB11 同名の動作に限る**（`get_friend_list` / グループ 5 個 / `get_status`）：data は OB11 協定のフィールドであり、OB12 標準フィールドに統一されていない。OB12 固有の動作名（チャンネル 12、`get_file`、断片 2、`get_latest_events`、`get_supported_actions`、`get_version`）は OB11 協定に対応せず、標準 OB11 サーバーはサポートしないエラーを返し、U と記録する。

## 各家 unsupported 摘要と注記

### OB11（OneBot11）

- N マッピング: `get_self_info`→`get_login_info`、`get_user_info`→`get_stranger_info`、`delete_message`→`delete_msg`、`leave_group`→`set_group_leave`、`send_message`→`send_msg`；`upload_file` には `group_id` / `user_id` が必要（†）。
- U（18）: チャンネル 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`——動作名は OB11 サーバに透かし、プロトコルに該当するものはない。

### OB12（OneBot12）

- 31 動作すべて P: 動作名は OB12 サーバにそのまま転送され、実際の対応は接続しているサーバの実装による。

### SL（SnowLuma）

- 31 動作すべて ?: 機制は OB11 プロトコルの透かし + 5 つの標準マッピング（OB11 と同じ）+ `upload_file` には `group_id` / `user_id` が必要（†）；SnowLuma サーバの実装は公開文書がないため、利用可能性は検証不能。

### DC（Discord）

- 明示的 10002: `set_guild_name`、`get_guild_member_list`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、ファイル 4。
- 透かし失敗（34100）: `get_friend_list`、グループ 6、`set_channel_name`、`get_latest_events`。
- `get_guild_info` / `get_guild_list` の data には旧 `group_*` フィールドも保持；`get_channel_info` は旧単引数シグネチャに互換。

### Kook

- U（17、すべて明示的 10002）: `get_friend_list`、グループ 6、`get_guild_member_info`、`get_guild_member_list`、`set_guild_name`、`leave_guild`、`get_channel_member_info`、`set_channel_name`、`leave_channel`、分片 2、`get_latest_events`。
- `upload_file` は `asset/create` を経て、file_id はリソース URL；`get_file` は http(s) file_id のみ解析（URL またはダウンロードバイトを返す）、その他の id は 10002 を返す。
- `get_channel_list` の `joined_only=True` は 10004 を返す。

### QQ（QQBot）

- U（12）: `get_user_info`、`get_friend_list`、`get_group_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_channel_member_info`、`get_channel_member_list`、`get_file`、`get_file_fragmented`、`get_latest_events`（イベント履歴はキャッシュしない）。
- `upload_file` / 分片アップロードには `target_type` + `target_id`（†、`group_id` / `user_id` と互換）が必要；file_id はプラットフォームの `file_info`（TTL付き）、同一ターゲットの豊富なメディア送信にのみ使用可能；QQ 開放プラットフォームにはファイルダウンロードインターフェースがないため、`get_file` は明示的 10002。
- `leave_channel` は `DELETE /channels/{channel_id}` にマッピング。

### Oopz

- ?（12）: 原生ルーティング `get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`、`get_group_list`、`get_guild_info`、`get_guild_list`、`get_channel_list`、`delete_message`、`get_file`、`leave_guild`、および `send_message`（Send DSL）。
- U（16）: `get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_guild_member_info`、`get_guild_member_list`、`get_channel_info`、`set_channel_name`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、`upload_file`、分片 2、`get_latest_events`。
- `call_api("send_message")` は明示的 10002、送信は Send DSL を経る；元動作 3 はローカルステータス（N）。

### TG（Telegram）

- 明示的 10002: `get_friend_list`、`get_group_list`、`upload_file`、分片 2。
- 透かし失敗（34100）: `get_group_member_list`、`set_group_name`、チャンネル 12、`get_latest_events`。
- `get_file` は `getFile` + ファイルダウンロードを経る；`get_user_info` / `get_group_info` は `getChat` を経る。

### MX（Matrix）

- 明示的 10002: `get_friend_list`（プロトコルにフレンド概念がない）、分片 2。
- 透かし失敗（34100）: チャンネル 12、`get_latest_events`。
- `upload_file` はコンテンツリポジトリにアップロードされ、`mxc://` file_id が返る；`get_file` はバイトをダウンロード、`type=url` は 10004 を返す。

### YH（云湖 Bot）

- 明示的 10002: `get_friend_list`、`get_group_list`、`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、分片 2。
- 透かし失敗（34100）: チャンネル 12、元動作 4（`get_latest_events` / `get_supported_actions` / `get_status` / `get_version` はいずれも実装されていない）。
- 情報取得（`get_self_info` / `get_user_info` / `get_group_info`）は非公式公開 Web API を経る；`delete_message` には `chat_id` / `chat_type`（†）が必要；`get_file` は CDN からダウンロード（Referer 盗難防止）、`call_api` パスは base64 を返す。

### YHU（云湖用户端）

- ?（5）: `get_self_info`、`get_group_info`、`get_group_member_list`、`delete_message`（†）、`send_message`（Send DSL）。
- U（23）: `call_api` は `/send`、`/edit`、`/recall` などのプラットフォームエンドポイントのみルーティング、他の標準動作名は明示的 10002；`get_user_info` は実装されていない（プラットフォーム拡張では `get_user` に）。
- 元動作 3 はローカルステータス（N）；`get_group_member_list` にはオプション拡張パラメータ `keywords` が付く。

### BILI（Bilibili）

- ?（3）: `get_self_info`、`get_user_info`、`send_message`。
- U（25）: 他の動作は `call_api` で 10002 を返す。
- 元動作 3 はローカル実装（N）；`get_status` の data は `{"status": "ok"}`、`good` / `bots` は含まれない。

### Allons

- ?（2）: `send_message`（Send DSL）、`delete_message`。
- U（29）: 他の標準動作名（元動作 3 を含む）は明示的 10002、HTTP パスに透かししない。

### WeCom（企业微信）

- U（23）: `get_friend_list`、グループ 6、`delete_message`、チャンネル 12、`get_latest_events` はエンドポイント透かし（34100）；分片 2 は明示的 10002。
- `upload_file` / `get_file` は `media/upload` / `media/get`（一時素材 `media_id`）を経る。

### MP（微信公众号）

- U（24）: `get_user_info`、`get_friend_list`、グループ 6、`delete_message`、チャンネル 12、`get_latest_events` はエンドポイント透かし（34100）；分片 2 は明示的 10002。
- `upload_file` / `get_file` は一時素材 `media_id` を経る；認証されていない番号はプッシュ制限（受動的返信の上下文外は 10003 を返す）。

### Email / MC（Minecraft）/ SB（Sandbox）/ WH（Webhook）

- 四社同構: N = `get_self_info`、`send_message`、元動作 3；他の 26 動作は U（`call_api` で 10002 を返す）。
- MC の `send_message` は RCON を経る、text 段のみ（空メッセージ / 不正な target_id は 10002 を返す）；プラットフォーム拡張 `get_player_list` / `exec`。
- WH の `send_message` は `outgoing_url` の設定が必要、未設定は 10002 を返す。

### Term（Terminal）

- N（8）: `get_self_info`、`get_user_info`、`get_friend_list`、`get_group_list`（常に空リスト）、`send_message`、元動作 3。
- U（23）: `get_group_info`、`get_group_member_info`、`get_group_member_list`、`delete_message` は明示的 10002；`set_group_name`、`leave_group`、チャンネル 12、ファイル 4、`get_latest_events` は 10002 を返す。

## 公開文書のないプラットフォーム

以下のプラットフォーム / サーバーには公開 API 文書が存在せず、Matrix でそのプラットフォームの動作に依存するセルは ? と記載されています（アダプター側の実装コードは対応する `Core.py` で確認できますが、機能の可用性は公開文書に基づいて検証できません）：

| プラットフォーム | ? 範囲 | 説明 |
|------|--------|------|
| SnowLuma | 全部 31 | OB11 プロトコルの透過 + 標準マッピング、サーバー側実装には公開文書がありません |
| Oopz | 12 個のネイティブルートアクション + send_message | プライベート Web API |
| Allons | send_message、delete_message | プライベート HTTP API |
| Bilibili IM | get_self_info、get_user_info、send_message | IM の送受信には公開文書がありません |
| YunhuUser | get_self_info、get_group_info、get_group_member_list、delete_message、send_message | ユーザー側プロトコルには公開文書がありません |

これらの U セルはアダプターの明示的な動作（10002）であり、文書の欠如に影響されません。また、ローカルメタアクション（N）もプラットフォーム機能に依存しません。

## 署名の逸脱メモ

| アダプタ | 動作 | 逸脱 |
|--------|------|------|
| YH | `delete_message` | `chat_id`、`chat_type`（`group` / `user`）をキーワード引数で必要とし、欠落すると 10003 を返す |
| YHU | `delete_message` | `chat_id`、`chat_type`（int）を位置引数で必要とし、標準的な単引数呼び出しは成立しない |
| OB11 / SL | `upload_file` | `group_id` または `user_id`（`upload_group_file` / `upload_private_file` にマッピング）が必要で、欠落すると 10003 を返す |
| QQ | `upload_file` | `target_type`（user / group）+ `target_id`（`group_id` / `user_id` に互換）が必要で、欠落すると 10003 を返す |
| YHU | `get_group_member_list` | 任意パラメータ `keywords`（検索フィルタ）が追加で利用可能 |

## 関連ドキュメント

**アクションのパラメータと返り値のフィールドを確認したい場合**：
- [API アクション標準](api-action-spec.md) - 31 動作の統一インターフェース仕様とファイル操作用の基本フレームワーク
- [API レスポンス標準](api-response.md) - retcode の分類と標準レスポンス構造

**適切なアダプターの標準アクションを実装または補完したい場合**：
- [アダプター標準化ガイド（概要）](standardization-guide.md) - OB12 ベースラインと拡張のリリースプロセス
- [送信メソッド規格](send-method-spec.md) - Send DSL と Raw_ob12 の相互変換方法

**特定プラットフォームの完全な機能と拡張アクションを確認したい場合**：
- [プラットフォーム機能ガイド](../platform-guide/README.md) - 各プラットフォームの機能と拡張宣言