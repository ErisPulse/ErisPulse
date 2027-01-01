# イベント変換器の実装ガイド

> [!TIP]
> **この記事を読むべきタイミング**：アダプタ開発経路内に必須（イベント変換器）。不要であれば飛ばしても、他の機能の使用に影響はありません。

プラットフォームのネイティブイベントをアダプタが受信した後、イベント変換器 (Converter) がそれを ErisPulse が統一した OneBot12 標準フォーマットに変換します。プラットフォームのイベントがフレームワークにどのように入るかは、このクラスによって決定されます。

## Converter の役割

```
プラットフォームのネイティブイベント ──→ Converter.convert() ──→ OneBot12 標準イベント
```

Converter は**正方向の変換**（受信方向）のみを担当し、プラットフォームのネイティブイベントデータを OneBot12 標準フォーマットに変換します。逆方向の変換（送信方向）は `Send.Raw_ob12()` メソッドで処理されます。

### 核心原則

1. **無損変換**：元のデータは `{platform}_raw` フィールドに完全に保持されなければならない
2. **標準互換**：変換後のイベントは OneBot12 標準フォーマットに準拠していること
3. **プラットフォーム拡張**：プラットフォーム固有のデータは `{platform}_` で始まるフィールドに保存すること

## BaseConverter 基底クラス（推奨）

2.7.0 以降、フレームワークは `BaseConverter` 基底クラス（`ErisPulse.Core.Bases`）を提供しており、OneBot12 イベントの**共通フィールドの構築**と**一般的なメッセージセグメントの補助**をカプセル化しています。これにより、変換器はタイプマッピングに集中できるようになります。

```python
from ErisPulse.Core.Bases import BaseConverter


class MyConverter(BaseConverter):
    def __init__(self):
        super().__init__(platform="myplatform")

    def convert(self, raw_event: dict) -> dict | None:
        if not isinstance(raw_event, dict):
            return None
        event_type = raw_event.get("type", "")
        base = self.build_base_event(raw_event, event_type)  # id/time/platform/self/raw
        if event_type == "message":
            base["type"] = "message"
            base["detail_type"] = "group" if raw_event.get("group_id") else "private"
            base["user_id"] = str(raw_event.get("sender_id", ""))
            base["message"] = [self.text(raw_event.get("content", ""))]
            base["alt_message"] = raw_event.get("content", "")
            return base
        return None
```

`build_base_event()` で埋め込まれる共通フィールド：

| フィールド | 情報源 |
|------|------|
| `id` | `raw_event["event_id"]`、不足時は UUID を自動生成 |
| `time` | `raw_event["timestamp"]`、不足時は現在時刻 |
| `platform` | コンストラクタで渡された `platform` |
| `self` | `{"platform": ..., "user_id": raw_event["bot_id"]}` |
| `{platform}_raw` | 元のイベント（「無損変換」の原則を満たす） |
| `{platform}_raw_type` | 元のイベントの型 |

一般的なメッセージセグメント補助メソッド（すべて静的メソッドで、直接再利用可能）：

```python
converter.text("hi")          # {"type": "text", "data": {"text": "hi"}}
converter.at("123456")        # {"type": "mention", "data": {"user_id": "123456"}}
converter.image("file.png")   # {"type": "image", "data": {"file": "file.png"}}
```

> 手動実装する場合、`build_base_event` の共通フィールドの構築は繰り返し書く必要のある定型コードであり、`BaseConverter` を使用することでこの部分を省略でき、自然に「無損変換」（元のイベントは常に `{platform}_raw` に格納される）を満たします。

## convert() メソッド

### メソッド署名

```python
def convert(self, raw_event: dict) -> dict:
    """
    プラットフォームのネイティブイベントを OneBot12 標準フォーマットに変換する

    :param raw_event: プラットフォームのネイティブイベントデータ
    :return: OneBot12 標準フォーマットのイベント辞書
    """
    pass
```

### 戻り値の構造

変換後のイベント辞書には以下の標準フィールドが含まれる必要があります：

```python
{
    "id": "イベントの一意ID",
    "time": 1234567890,           # Unix タイムスタンプ（秒）
    "type": "message",             # イベントの種類
    "detail_type": "private",      # 詳細なタイプ
    "platform": "myplatform",      # プラットフォーム名
    "self": {
        "platform": "myplatform",
        "user_id": "bot_user_id"
    },

    # メッセージイベント用のフィールド
    "user_id": "sender_id",
    "message": [...],              # OneBot12 メッセージセグメントのリスト
    "alt_message": "プレーンテキストの内容",

    # 元のデータを必ず保持
    "myplatform_raw": { ... },     # プラットフォームのネイティブイベントの完全なデータ
    "myplatform_raw_type": "元のイベントの型名",
}
```

## 必須フィールドのマッピング

### 一般的なフィールド（すべてのイベントタイプ）

| OB12 フィールド | 型 | 説明 |
|-----------|------|------|
| `id` | str | イベントの一意の識別子 |
| `time` | int | Unix タイムスタンプ（秒） |
| `type` | str | イベントの種類：`message` / `notice` / `request` / `meta` |
| `detail_type` | str | 詳細なタイプ：`private` / `group` / `friend` など |
| `platform` | str | プラットフォーム名、アダプタ登録名と一致する |
| `self` | dict | ロボットの情報：`{"platform": "...", "user_id": "..."}` |

### メッセージイベント用の追加フィールド

| OB12 フィールド | 型 | 説明 |
|-----------|------|------|
| `user_id` | str | 送信者の ID |
| `message` | list[dict] | OneBot12 メッセージセグメントのリスト |
| `alt_message` | str | プレーンテキストの代替内容 |

### 通知イベント用の追加フィールド

| OB12 フィールド | 型 | 説明 |
|-----------|------|------|
| `user_id` | str | 関連するユーザーの ID |
| `operator_id` | str | 操作者の ID（例：グループメンバーの変更） |

## @メンションの所属判定のイベント契約

フレームワークのコマンド@メンションの所属判定（`must_at_bot` / `ignore_other_mentions`）、@メンションの優待（@されたアカウントは他のアカウントの@を除外しない）とエコーフィルタリングは、以下の2つの変換結果に依存しています：

1. **mention 段**：プラットフォームの@イベントを `{"type": "mention", "data": {"user_id": "..."}}` に変換し、`user_id` が欠落している場合はフレームワークはこのメンションを見ることができません（`@全員` などの放送形態は `user_id` を生成せず、メンションと見なされません）
2. **`self` フィールド**：`{"platform": ..., "user_id": "ロボットID"}`、複数アカウントのアダプタでは `account_id`（アカウント名）も含める必要があります —— フレームワークはこれにより「@されたのが本アカウントかどうか」を判定します

変換結果が欠落している場合のフレームワークの動作（「コマンドが発火しない / メンションのブロックが効かない」などの問題の調査方向）：

| 欠落した結果 | 表現 |
|---|---|
| mention 段を生成しない | フレームワークはすべてのメンションを見ることができません：`must_at_bot` は常に満たされません（すべてのグループコマンドが拒否される）；`ignore_other_mentions` はすべてのメッセージをブロックしません（他のアカウントのメンション付きコマンドは正常に発火します） |
| `self` フィールドを生成しない | 本アカウントの身元が不明：`must_at_bot` はすべて未メンションと見なされます（グループコマンドが拒否される）；`ignore_other_mentions` は効果がありません（ブロックせず、他人のメンションを拒否しません）；エコーフィルタリングは `user_id` 比較に退化します |

`AccountAdapter` 基底クラスを継承する場合、`self` フィールドはアカウントに応じて基底クラスが自動的に補完されます（[アダプタのコア概念](core-concepts.md)を参照）。変換器は mention 段の生成だけに集中すればよいです。

## メッセージセグメントの変換

OneBot12 標準では以下のメッセージセグメントタイプが定義されています：

```python
# テキスト
{"type": "text", "data": {"text": "Hello"}}

# 画像
{"type": "image", "data": {"file": "https://example.com/img.jpg"}}

# 音声
{"type": "audio", "data": {"file": "https://example.com/audio.mp3"}}

# 動画
{"type": "video", "data": {"file": "https://example.com/video.mp4"}}

# ファイル
{"type": "file", "data": {"file": "https://example.com/doc.pdf"}}

# @メンション
{"type": "mention", "data": {"user_id": "123"}}

# @全員
{"type": "mention_all", "data": {}}

# 回答
{"type": "reply", "data": {"message_id": "msg_123"}}
```

プラットフォームがサポートしていないメッセージセグメントタイプがある場合、そのセグメントを省略するか、最も近い標準タイプに変換することができます。

## alt_message レンダリングの約束

`alt_message` はメッセージイベントのプレーンテキストの代替内容であり、ログのアーカイブ、`extract_text` テキストマッチ、コマンドの配信のバックアップに使用されます。各アダプタが `alt_message` を生成する際には、以下の約束に従う必要があります（特に mention 段に注意）：

- **mention 段**は `@ニックネーム` として優先的にレンダリングする。プラットフォームがニックネームを提供していない場合は `@{user_id}` に回退する。`user_id` が `all`（@全員）の場合は `@全員` とレンダリングする
- ニックネームと `user_id` の両方が欠落している場合はその段を省略する。空の `"@"` を出力してはならない —— 例：`"@ 助け"` はテキストマッチやコマンド解析の基準を汚染する
- 注意：`data.get("user_name", fallback)` の罠：`user_name` にデフォルトで空文字列が格納されている場合、キーが存在するため fallback は決して有効にならない。`data.get("user_name") or data.get("user_id")` の書き方を用いるべき
- 他のメッセージセグメントのレンダリングスタイル（例：`[画像]`、`[音声]`）とセグメント間の結合方法（`""` または `" "`）は、アダプタ自身の既存の基準を維持し、強制的に統一しない

```python
# mention 段のレンダリング例
data = seg.get("data") or {}
user_id = str(data.get("user_id") or "").strip()
user_name = str(data.get("user_name") or "").strip()
if user_id == "all":
    parts.append("@全員")
elif user_name:
    parts.append(f"@{user_name}")
elif user_id:
    parts.append(f"@{user_id}")
```

## プラットフォーム拡張フィールド

プラットフォーム固有のデータは `{platform}_` で始まる前接辞を用いて保存し、標準フィールドとの衝突を避ける必要があります：

```python
{
    # 標準フィールド
    "type": "message",
    "detail_type": "group",
    # ...

    # プラットフォーム拡張フィールド
    "myplatform_raw": { ... },          # 元のイベントデータ（必須）
    "myplatform_raw_type": "chat",      # 元のイベントの型（必須）

    # その他のプラットフォーム特有のフィールド
    "myplatform_group_name": "グループ名",
    "myplatform_sender_role": "管理者",
}
```

> **重要**：`{platform}_raw` フィールドは必須であり、ErisPulse のイベントシステムやモジュールは、このフィールドを介してプラットフォームの元のデータにアクセスする可能性があります。

## 完全な実装例

以下は完全な Converter 実装の一例です：

```python
class MyConverter:
    def __init__(self, platform: str):
        self.platform = platform

    def convert(self, raw_event: dict) -> dict:
        event_type = raw_event.get("type", "")

        base_event = {
            "id": raw_event.get("id", ""),
            "time": raw_event.get("timestamp", 0),
            "platform": self.platform,
            "self": {
                "platform": self.platform,
                "user_id": raw_event.get("self_id", ""),
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": event_type,
        }

        if event_type == "chat":
            return self._convert_message(raw_event, base_event)
        elif event_type == "notification":
            return self._convert_notice(raw_event, base_event)
        elif event_type == "request":
            return self._convert_request(raw_event, base_event)

        return base_event

    def _convert_message(self, raw: dict, base: dict) -> dict:
        base["type"] = "message"
        base["detail_type"] = "group" if raw.get("group_id") else "private"
        base["user_id"] = raw.get("sender_id", "")
        base["message"] = self._convert_message_segments(raw.get("content", ""))
        base["alt_message"] = raw.get("content", "")

        if raw.get("group_id"):
            base["group_id"] = raw["group_id"]

        return base

    def _convert_message_segments(self, content: str) -> list:
        segments = []
        if content:
            segments.append({"type": "text", "data": {"text": content}})
        return segments

    def _convert_notice(self, raw: dict, base: dict) -> dict:
        base["type"] = "notice"
        notification_type = raw.get("notification_type", "")

        if notification_type == "member_join":
            base["detail_type"] = "group_member_increase"
            base["user_id"] = raw.get("user_id", "")
            base["group_id"] = raw.get("group_id", "")
            base["operator_id"] = raw.get("operator_id", "")
        elif notification_type == "friend_add":
            base["detail_type"] = "friend_increase"
            base["user_id"] = raw.get("user_id", "")

        return base

    def _convert_request(self, raw: dict, base: dict) -> dict:
        base["type"] = "request"
        request_type = raw.get("request_type", "")

        if request_type == "friend":
            base["detail_type"] = "friend"
            base["user_id"] = raw.get("user_id", "")
            base["comment"] = raw.get("message", "")
        elif request_type == "group_invite":
            base["detail_type"] = "group"
            base["group_id"] = raw.get("group_id", "")
            base["user_id"] = raw.get("inviter_id", "")

        return base
```

## ファイバーメディアメッセージの変換例

実際のプラットフォームのメッセージには、画像、@メンション、返信などのファイバーメディアコンテンツが含まれることが多いです。以下は `_convert_message_segments` が複数のメッセージタイプを処理する例です：

```python
def _convert_message_segments(self, raw_content: list) -> list:
    """プラットフォームのネイティブメッセージセグメントリストを OneBot12 標準メッセージセグメントに変換する"""
    segments = []

    for item in raw_content:
        item_type = item.get("type", "")

        if item_type == "text":
            segments.append({
                "type": "text",
                "data": {"text": item.get("content", "")}
            })

        elif item_type == "image":
            file_url = item.get("url") or item.get("file_id", "")
            segments.append({
                "type": "image",
                "data": {"file": file_url}
            })

        elif item_type == "at":
            segments.append({
                "type": "mention",
                "data": {"user_id": item.get("target_id", "")}
            })

        elif item_type == "reply":
            segments.append({
                "type": "reply",
                "data": {"message_id": item.get("reply_to_id", "")}
            })

        elif item_type == "at_all":
            segments.append({"type": "mention_all", "data": {}})

        else:
            segments.append({
                "type": "text",
                "data": {"text": f"[サポートされていないメッセージタイプ: {item_type}]"}
            })

    return segments
```

## 一般的な落とし穴

### 1. `{platform}_raw` フィールドの欠落

最も一般的なエラーです。元のデータフィールドが欠落していると、モジュールがプラットフォーム固有の情報をアクセスできなくなります。

```python
base_event["myplatform_raw"] = raw_event        # 必須！
base_event["myplatform_raw_type"] = event_type   # 必須！
```

### 2. タイムスタンプのフォーマットエラー

OneBot12 標準では `time` フィールドは Unix 秒単位のタイムスタンプ（整数）である必要があります。プラットフォームがミリ秒タイムスタンプや ISO 形式の文字列を返している場合、変換する必要があります。

```python
import time

# ミリ秒 → 秒
"time": raw_event.get("timestamp", 0) // 1000

# ISO 文字列 → 秒
"time": int(time.mktime(time.strptime(raw_event["created_at"], "%Y-%m-%dT%H:%M:%S")))
```

### 3. `self` フィールドの欠落

`self` フィールドにはロボット自身の情報が含まれ、`user_id` はロボットのアカウント ID です。複数 Bot の場面ではこのフィールドが重要です。

```python
"self": {
    "platform": self.platform,
    "user_id": raw_event.get("bot_id", ""),   # ロボット自身の ID
}
```

### 4. `detail_type` に非標準値を使用

`detail_type` には OneBot12 標準で定義されている値（例：`private`、`group`、`friend_increase`、`group_member_increase` など）を使用する必要があります。プラットフォーム固有の命名は使用しないでください。

### 5. 往復の一貫性

Converter が生成するメッセージセグメントの型と Send 端の対応するメソッドが一致していることを確認してください。たとえば、Converter がプラットフォームの画像メッセージを `{"type": "image", ...}` に変換した場合、Send 端の `Image()` メソッドは画像送信に対応している必要があります。

## 最善の実践

1. **常に元のデータを保持する**：`{platform}_raw` フィールドは省略しない
2. **標準メッセージセグメントを使用する**：できるだけプラットフォームのメッセージを OneBot12 標準メッセージセグメントに変換する
3. **detail_type を適切に設定する**：標準タイプ（`private`/`group`/`channel` など）を使用し、独自の命名はしない
4. **境界ケースを処理する**：元のイベントには特定のフィールドが欠落している可能性があるため、`.get()` を使用して適切なデフォルト値を提供する
5. **パフォーマンスの考慮**：`convert()` は各イベントで呼び出されるため、ここで時間のかかる処理を実行しない

## 関連ドキュメント

### アダプタ開発を続ける

- [アダプタのコア概念](core-concepts.md) - アダプタの全体的なアーキテクチャ
- [SendDSL 詳解](send-dsl.md) - 逆方向の変換（送信方向）

### 公式規格に従う

- [イベント変換標準](../../standards/event-conversion.md) - 公式のイベント変換規格
- [セッションタイプシステム](../../standards/session-types.md) - セッションタイプのマッピングルール