# ErisPulse 会話タイプ標準

> [!TIP]
> **この記事を読む必要があるのはいつか**：プラットフォームのネイティブ会話（private/group/channel/guild/thread）を標準タイプにマッピングするアダプターで、またはモジュールで `Send.To()` にどのターゲットタイプを渡すべきか不明な場合、`event.reply()` の自動変換を理解したい場合に本文を参照してください。必要ない場合は飛ばしてください。

本文では、ErisPulse がサポートする会話タイプの標準を定義します。これには、受信イベントタイプと送信ターゲットタイプが含まれます。

## 1. 核心概念

### 1.1 受信タイプ && 送信タイプ

ErisPulse は2種類の会話タイプを区別します：

- **受信タイプ（Receive Type）**：イベントの `detail_type` フィールドに使用される
- **送信タイプ（Send Type）**：メッセージ送信時に `Send.To()` メソッドのターゲットタイプに使用される

### 1.2 タイプマッピング関係

```
受信タイプ (detail_type)     送信タイプ (Send.To)
─────────────────        ────────────────
private                 →        user
group                   →        group
channel                 →        channel
guild                   →        guild
thread                  →        thread
user                    →        user
```

**重要なポイント**：
- `private` は OB12 プライベートメッセージの受信タイプと `send_message.detail_type` です。`user` は ErisPulse `Send.To()` の便利なターゲット名です。プロトコルアダプターが OB12 バックエンドに送信する際には `private` に戻す必要があります。
- `group`、`channel`、`guild`、`thread` は受信と送信の両方で同じタイプです。
- **推奨経路**：`event.reply()` を直接使用してください。自動的にタイプ変換とターゲットの推定が行われ、手動で処理する必要はありません（`private` → `user` の自動変換はここで発生します）。
- **手動送信時**：送信タイプを直接渡してください（例：`Send.To("user", ...)`）。手動で `Send.To("private", ...)` を渡すと受信タイプが自動的に変換されますが、推奨されません（§6.1を参照）。

## 2. 標準会話タイプ

### 2.1 OneBot12 標準タイプ

#### private
- **受信タイプ**：`private`
- **送信タイプ**：`user`
- **説明**：1対1のプライベートメッセージ
- **IDフィールド**：`user_id`
- **対応プラットフォーム**：プライベートメッセージをサポートするすべてのプラットフォーム

#### group
- **受信タイプ**：`group`
- **送信タイプ**：`group`
- **説明**：グループチャットメッセージ。Telegram supergroup を含む、様々な形式のグループ
- **IDフィールド**：`group_id`
- **対応プラットフォーム**：グループチャットをサポートするすべてのプラットフォーム

#### channel
- **受信タイプ**：`channel`
- **送信タイプ**：`channel`
- **説明**：OneBot12 標準チャンネルメッセージ。所属する guild と channel の識別子を含む
- **イベントIDフィールド**：`guild_id`、`channel_id`、`user_id`
- **送信位置フィールド**：`guild_id`、`channel_id`
- **対応プラットフォーム**：対応するチャンネルモデルを持つプラットフォーム。標準フィールドが提供できない場合は、規格に従って対応するタイプの空値を保持する

### 2.2 ErisPulse 拡張タイプ

#### user
- **受信タイプ**：`user`（フレームワークが受け入れる拡張タイプ。OB12 プライベートイベントでは `private` を使用）
- **送信タイプ**：`user`（`Send.To()` の便利なターゲット名）
- **説明**：OneBot12 標準 detail_type ではない。OB12 プロトコル送信元は `private` に変換する
- **IDフィールド**：`user_id`

#### guild
- **受信タイプ**：`guild`
- **送信タイプ**：`guild`
- **説明**：サーバー/コミュニティメッセージ。通常は Discord Guild レベルのイベントに使用
- **IDフィールド**：`guild_id`
- **対応プラットフォーム**：Discord など

#### thread
- **受信タイプ**：`thread`
- **送信タイプ**：`thread`
- **説明**：トピック/サブチャンネルメッセージ。コミュニティ内のサブディスカッションエリアに使用
- **IDフィールド**：`thread_id`
- **対応プラットフォーム**：Discord Threads、Telegram Topics など

## 3. プラットフォームタイプマッピング

### 3.1 マッピング原則

アダプターは、プラットフォームのネイティブタイプを ErisPulse 標準タイプにマッピングする責任があります：

```
プラットフォームネイティブタイプ → ErisPulse 標準タイプ → 送信タイプ
```

### 3.2 一般的なプラットフォームマッピング例

#### Telegram
```
Telegram タイプ          ErisPulse 受信タイプ    送信タイプ
─────────────────      ────────────────       ───────────
private                private                 user
group                  group                   group
supergroup             group                   group  # group にマッピング
channel                channel                 channel
```

#### Discord
```
Discord タイプ          ErisPulse 受信タイプ    送信タイプ
─────────────────      ────────────────       ───────────
Direct Message         private                user
Text Channel           channel                channel
Guild                  guild                  guild
Thread                 thread                 thread
```

#### OneBot11
```
OneBot11 タイプ        ErisPulse 受信タイプ    送信タイプ
─────────────────      ────────────────       ───────────
private                private                user
group                  group                  group
discuss                group                  group  # group にマッピング
```

## 4. 自定义会话类型拡張

### 4.1 自定义会话类型の登録

アダプターは自定义会话类型を登録できます：

```python
from ErisPulse.Core.Event import register_custom_type

# 自定义会话类型の登録
register_custom_type(
    receive_type="my_custom_type",
    send_type="custom",
    id_field="custom_id",
    platform="MyPlatform"
)
```

### 4.2 自定义会话类型的使用

登録後、システムは自動的にそのタイプの変換と推定を処理します：

```python
# 自动推断
receive_type = infer_receive_type(event, platform="MyPlatform")
# 戻り値: "my_custom_type"

# 送信タイプへの変換
send_type = convert_to_send_type(receive_type, platform="MyPlatform")
# 戻り値: "custom"

# 対応するIDの取得
target_id = get_target_id(event, platform="MyPlatform")
# 戻り値: event["custom_id"]
```

### 4.3 自定义会话类型の解除登録

```python
from ErisPulse.Core.Event import unregister_custom_type

unregister_custom_type("my_custom_type", platform="MyPlatform")
```

## 5. 自动类型推断

イベントに明確な `detail_type` フィールドがない場合、システムは存在するIDフィールドに基づいて自動的にタイプを推定します：

> [!NOTE]
> **2.7.0+ の動作変更**：`detail_type` は**既知の会話タイプ**（標準または自定义）である場合にのみ直接採用されます。notice/request イベントの `detail_type`（例：`group_member_increase`、`friend_increase`）は**意味的なサブタイプ**であり、会話タイプではなく、IDフィールドに基づいて正しい会話タイプを推定します。

### 5.1 推定優先度

```
優先度（高い順）：
1. group_id     → group
2. channel_id   → channel
3. guild_id     → guild
4. thread_id    → thread
5. user_id      → private
```

### 5.2 使用例

```python
# イベントに group_id だけがある
event = {"group_id": "123", "user_id": "456"}
receive_type = infer_receive_type(event)
# 戻り値: "group"（group_id が優先される）

# イベントに user_id だけがある
event = {"user_id": "123"}
receive_type = infer_receive_type(event)
# 戻り値: "private"

# notice イベントの detail_type は意味的なサブタイプであり、2.7.0+ では ID フィールドから推定される
event = {"type": "notice", "detail_type": "group_member_increase", "group_id": "123"}
receive_type = infer_receive_type(event)
# 戻り値: "group"（"group_member_increase" ではなく）
```

## 6. API 使用例

### 6.1 メッセージ送信

```python
from ErisPulse import adapter

# ユーザーに送信
await adapter.myplatform.Send.To("user", "123").Text("Hello")

# グループに送信
await adapter.myplatform.Send.To("group", "456").Text("Hello")

# 自动変換 private → user：手動で受信タイプを渡すのは推奨されない書き方（互換性の問題がある可能性がある）
await adapter.myplatform.Send.To("private", "789").Text("Hello")
# 内部で自动変換される: Send.To("user", "789")
# 推奨方法：手動送信時は送信タイプ user を直接使用するか、event.reply() を使用して自动変換を行う（6.2を参照）
```

### 6.2 イベント返信

```python
from ErisPulse.Core.Event import Event

# Event.reply() は自动にタイプ変換を行う（推奨経路）
await event.reply("返信内容")
# 内部で正しい送信タイプが使用される（private → user の変換はここで自动に完了する）
```

### 6.3 コマンド処理

```python
from ErisPulse.Core.Event import command

@command(name="test")
async def handle_test(event):
    # システムが自动に会話タイプを処理する
    # group_id か user_id を手動で判断する必要はない
    await event.reply("コマンド実行成功")
```

## 7. 核心 API 参考

### 7.1 タイプ変換

```python
from ErisPulse.Core.Event import convert_to_send_type, convert_to_receive_type

# 受信タイプ → 送信タイプ
convert_to_send_type("private")  # → "user"
convert_to_send_type("group")    # → "group"

# 送信タイプ → 受信タイプ
convert_to_receive_type("user")   # → "private"
convert_to_receive_type("group")  # → "group"
```

### 7.2 IDフィールドの取得

```python
from ErisPulse.Core.Event import get_id_field, get_receive_type

get_id_field("group")    # → "group_id"
get_id_field("private")  # → "user_id"

get_receive_type("group_id")  # → "group"
get_receive_type("user_id")   # → "private"
```

### 7.3 送信情報の取得

```python
from ErisPulse.Core.Event import get_send_type_and_target_id

event = {"detail_type": "private", "user_id": "123"}
send_type, target_id = get_send_type_and_target_id(event)
# send_type = "user", target_id = "123"

# Send.To() に直接使用
await adapter.Send.To(send_type, target_id).Text("Hello")
```

### 7.4 ターゲットIDの取得

```python
from ErisPulse.Core.Event import get_target_id

event = {"detail_type": "group", "group_id": "456"}
get_target_id(event)  # → "456"
```

## 8. ユーティリティメソッド

```python
from ErisPulse.Core.Event import (
    is_standard_type,
    is_valid_send_type,
    get_standard_types,
    get_send_types,
    clear_custom_types,
)

is_standard_type("private")     # True
is_standard_type("custom_type") # False

is_valid_send_type("user")      # True
is_valid_send_type("invalid")   # False

get_standard_types()  # {"private", "group", "channel", "guild", "thread", "user"}
get_send_types()      # {"user", "group", "channel", "guild", "thread"}

clear_custom_types()                # 全ての自定义タイプをクリア
clear_custom_types(platform="discord")  # 指定プラットフォームの自定义タイプのみクリア
```

## 9. 最佳実践

### 7.1 アダプター開発者

1. **標準マッピングの使用**：可能な限り標準タイプにマッピングし、新タイプを作成しない
2. **正しい変換**：受信タイプと送信タイプのマッピング関係を正しく確保する
3. **元のデータの保持**：`{platform}_raw` に元のイベントタイプを保持する
4. **ドキュメントの説明**：アダプターのドキュメントにタイプマッピング関係を説明する

### 7.2 モジュール開発者

1. **ユーティリティメソッドの使用**：`get_send_type_and_target_id()` などのユーティリティメソッドを使用する
2. **ハードコードの回避**：`if group_id else "private"` のようなコードを書かない
3. **すべてのタイプを考慮する**：`private/group` だけでなく、すべての標準タイプをサポートする
4. **柔軟な設計**：直接フィールドにアクセスするのではなく、イベントラッパーのメソッドを使用する

### 7.3 タイプ推定

- **detail_type の優先使用**：明確なフィールドがある場合は、推定を行わない
- **推定の適切な使用**：明確なタイプがない場合にのみ使用する
- **優先度の理解**：推定の優先度を理解し、意図しない結果を避ける

## 10. 一般的な質問

### Q1: なぜ送信時に private は user に変換されるのか？

A: これは OneBot12 標準の要件です。`private` は受信時の概念であり、送信時には `user` を使用する方が意味的に適切です。

### Q2: どのように新しい会話タイプをサポートするのか？

A: `register_custom_type()` で自定义タイプを登録するか、`channel`、`guild` などの標準タイプを使用する。

### Q3: イベントに detail_type がない場合はどうすればいいのか？

A: システムは存在する ID フィールドに基づいて自動的に推定します。優先度は：group > channel > guild > thread > user。

### Q4: アダプターはどのように Telegram supergroup をマッピングするのか？

A: アダプターの変換ロジックで、`supergroup` を標準の `group` タイプにマッピングする。

### Q5: 電子メールなどの特殊なプラットフォームはどのように扱うのか？

A: 一般的でない、またはプラットフォーム固有のタイプについては、`{platform}_raw` と `{platform}_raw_type` を使用して元のデータを保持し、アダプターが独自に処理する。

## 11. 関連ドキュメント

**アダプター側（マッピングと変換）**：
- [イベント変換標準](event-conversion.md) - 完全なイベント変換規格
- [送信メソッド規格](send-method-spec.md) - Send クラスのメソッド命名とパラメータ規格
- [アダプター開発ガイド](../developer-guide/adapters/) - アダプター開発の完全ガイド

**モジュール側（手動でのタイプ変換を避けたい場合）**：
- `event.reply()` を使用すれば、タイプ変換とターゲットの推定が自動で行われます。詳しくは [Event ラッパークラスの詳細](../developer-guide/modules/event-wrapper.md) を参照してください。