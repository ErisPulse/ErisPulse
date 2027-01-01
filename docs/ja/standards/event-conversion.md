# 适配器标准化変換規格

> [!TIP]
> **このドキュメントを読むべきタイミング**：プラットフォームのネイティブイベントを OneBot12 標準イベントに変換する際に、必須フィールド、メッセージセグメント構造、拡張フィールドの命名規則（`{platform}_` プレフィックス）、会話タイプの推論を確認する際。必要ない場合は飛ばしてください。

## 1. 核心原則
1. 標準と拡張の分離：OneBot12 基準フィールドは規格に従い、ErisPulse 共有拡張とプラットフォーム拡張は OneBot12 標準としない。
2. 拡張の明確化：既存のプラットフォーム拡張は既に発表された名前を使用する。新規拡張は OneBot12 の `<prefix>.` 命名を推奨し、宣言要件は[標準化ガイド](standardization-guide.md#3-標準化作業プロセス新機能を標準に導入する方法)を参照。
3. データの完全性：元のイベントデータは `{platform}_raw` に深くコピーし、元のイベントタイプは `{platform}_raw_type` に保存。これらは ErisPulse の約束事。
4. 時間の統一：イベント時間は秒単位の Unix タイムスタンプで、小数精度を保持。プラットフォームのミリ秒時間は変換器で換算し、固定の10桁整数で切り捨てない。
5. プラットフォームの統一：ErisPulse のトップレベル `platform` は、アダプタが登録したプラットフォーム識別子と一致する。OB12 のロボットプラットフォーム識別子は `self.platform` に存在。

## 2. 標準フィールドの要件

### 2.1 基本フィールド
| フィールド | タイプ | 説明 |
|------|------|------|
| id | string | すべてのイベントに必須の一意の識別子、メッセージIDとは異なります |
| time | float64 | すべてのイベントに必須の Unix タイムスタンプ、単位は秒、小数を許容 |
| type | string | すべてのイベントに必須；`meta`、`message`、`notice`、`request` のいずれか |
| detail_type | string | すべてのイベントに必須の詳細タイプ；メッセージイベントのみ会話タイプとして解釈 |
| sub_type | string | すべてのイベントに必須のサブタイプ；細分化がない場合は空文字列 |
| self | object | OB12 のメタイベント以外に必須のロボット自身の識別子；メタイベントはその定義に従う |
| self.platform | string | self オブジェクト内のロボットプラットフォーム名 |
| self.user_id | string | self オブジェクト内のロボットユーザーID |
| platform | string | ErisPulse ルーティングに使用するトップレベル拡張フィールド、OB12 基本フィールドではない |

`BaseConverter.build_base_event()` は共通の骨格と空の `sub_type` を生成し、サブクラスは `type`、`detail_type` および具体的なイベントフィールドを埋める必要があります。これは完全なイベントの検証器ではありません。2.13 からデフォルトで時間は小数精度を保持し、元のイベントは深くコピーされます。

> **アカウント拡張の境界**：`self.account_id` は ErisPulse のアカウントルーティング拡張であり、OB12 のメタイベント以外の `self.user_id` フィールドを置き換えるものではありません。プラットフォームがユーザー識別子を提供していない場合は空文字列を保持し、§6.6 に従ってアカウントルーティング情報を提供します。

**detail_type の規格**：
- OB12 標準メッセージタイプは `private`、`group`、`channel`。
- `user`、`guild`、`thread` は ErisPulse が受け入れる拡張タイプであり、OB12 標準メッセージタイプではありません。
- notice / request はそれぞれのイベントの意味論的タイプを使用し、会話タイプを一律に埋めることはできません。詳細は §9 と[会話タイプ標準](session-types.md)を参照。

### 2.2 メッセージイベントフィールド
| フィールド | タイプ | 説明 |
|------|------|------|
| message_id | string | メッセージID（OneBot12 基準必須フィールド、アダプタはイベントのトップレベルで生成する必要があります） |
| message | array | メッセージセグメントの配列 |
| alt_message | string | メッセージセグメントの代替テキスト |
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |

### 2.3 通知イベントフィールド
| フィールド | タイプ | 説明 |
|------|------|------|
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |
| operator_id | string | 操作者のID（オプション） |

### 2.4 要求イベントフィールド

以下は ErisPulse Request DSL が使用する拡張契約です。OB12 は `request` 基本タイプを定義していますが、一般的な友達/グループの要求動作を規定していません。

| フィールド | タイプ | 説明 |
|------|------|------|
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |
| comment | string | 要求の付言（オプション） |
| request_id | string | 要求識別子（**強く推奨**、同意/拒否操作に使用） |

**`request_id` フィールドの説明**：
- `request_id` は要求イベントの唯一の操作識別子であり、`Request` DSL を通じて同意/拒否操作に使用されます。
- アダプタは要求イベントを変換する際に、プラットフォームのネイティブの要求識別子をこのフィールドにマッピングする必要があります。
- プラットフォームに要求IDがない場合、アダプタは一意の識別子（例えば、タイムスタンプとユーザーIDのハッシュ）を生成する必要があります。
- `request_id` が欠落している場合、`event.approve()` / `event.reject()` は `ValueError` をスローします。

## 3. イベント形式の例

### 3.1 メッセージイベント (message)
```json
{
  "id": "1234567890",
  "time": 1752241223,
  "type": "message",
  "detail_type": "group",
  "sub_type": "",
  "message_id": "message_123",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "message": [
    {
      "type": "text",
      "data": {
        "text": "抽奖 超级大奖"
      }
    }
  ],
  "alt_message": "抽奖 超级大奖",
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "yunhu_raw": {},
  "yunhu_raw_type": "message.receive.normal",
  "yunhu_command": {
    "name": "抽奖",
    "args": "超级大奖"
  }
}
```

### 3.2 通知イベント (notice)
```json
{
  "id": "1234567891",
  "time": 1752241224,
  "type": "notice",
  "detail_type": "group_member_increase",
  "sub_type": "",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "operator_id": "",
  "yunhu_raw": {},
  "yunhu_raw_type": "bot.followed"
}
```

### 3.3 要求イベント (request)
```json
{
  "id": "1234567892",
  "time": 1752241225,
  "type": "request",
  "detail_type": "friend",
  "sub_type": "",
  "platform": "onebot11",
  "self": {
    "platform": "onebot11",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "comment": "请加好友",
  "request_id": "req_abc123",
  "onebot11_raw": {},
  "onebot11_raw_type": "request"
}
```

## 4. メッセージセグメント標準

### 4.1 標準メッセージセグメント

標準メッセージセグメントには**プラットフォームプレフィックスは必要ありません**。

| タイプ | 説明 | data フィールド |
|------|------|----------|
| `text` | 純テキスト | `text: str` |
| `image` | 画像 | `file_id: str` |
| `voice` | 音声（`audio` とは異なる、即座に録音された音声） | `file_id: str` |
| `audio` | 音楽ファイル（`voice` とは異なる、直接再生可能な音楽） | `file_id: str` |
| `video` | 動画 | `file_id: str` |
| `file` | ファイル | `file_id: str` |
| `mention` | @ユーザー | `user_id: str` |
| `mention_all` | @全員 | `data: {}`、data オブジェクトは省略しない |
| `reply` | 回答 | `message_id: str`, `user_id: str`（送信時に user_id を省略可能） |
| `location` | 位置情報 | `latitude: float`, `longitude: float`, `title: str`, `content: str` |

`face`（`id: str`）と `keyboard`（`rows: list[list[button]]`、§4.1.1 参照）は ErisPulse 共有拡張セグメントであり、OneBot12 基準メッセージセグメントではありません。既存のセグメント名は変更しません。

> **便利なインターフェースはプロトコルフィールドではない**：`file`（URL / 本地パス / bytes）、`url`、`filename`、`mention.data.user_name` は ErisPulse またはプラットフォーム拡張です。`BaseConverter.image(file)` は現在 `data.file` を直接転送する形で生成し、OneBot12 メディアリソースを自動登録しません。OneBot12 メディアセグメントを出力する場合は `file_id` を使用し、その解析性はアダプタのファイル操作によって保証されます。フレームワークには統一されたデフォルトファイルリソースバックエンド（`sdk.file`、`ep:` プレフィックス file_id）が既に内蔵されており、[API動作標準 §3.5](api-action-spec.md#35-ファイルリソース操作)を参照してください。

**メディアセグメント `file` フィールド形式**（送信方向、`image` / `audio` / `video` / `file` に共通）：

| 形態 | 例 | アダプタの要件 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/a.png` | **必須** |
| 本地ファイルパス | `/tmp/a.png`、`C:\tmp\a.png` | **必須** |
| 二進データ | `bytes` | **必須** |
| `file://` URI / Base64 / Data URI | `file:///tmp/a.png`、`data:image/png;base64,...` | **推奨** |

> 完全なメディア送信プロトコル（形態判定順序、ファイル名推論、能力降格の段階）は
> [送信方法規格 §2.1](send-method-spec.md#21-メディアメッセージ送信プロトコルimage--voice--video--file)を参照してください。

**フィールドの方向意味**：

- `file`：**送信方向**のコンテンツソース（上記の形態）；**受信方向**はアダプタが取得可能な形態（通常はダウンロード可能な URL、または `get_file` 類のアクションが利用可能なリソース識別子）をアダプタが記入する
- `url`：受信方向のプラットフォームのリンク（アダプタが可能な限り記入し、モジュールが直接利用できるようにする）；送信方向は記入不要
- `filename`：`file` セグメントのファイル名（送信方向はオプション、欠落時はアダプタが
  [送信方法規格 §2.1.3](send-method-spec.md) の推論順序に従って生成する；受信方向は**記入する**プラットフォームの元のファイル名）

```json
{
  "type": "text",
  "data": {
    "text": "Hello World"
  }
}
```

### 4.1.1 keyboard ボタン/インラインキーボードセグメント（クロスプラットフォーム共通）

複数のプラットフォーム（Telegram / 云湖 / QQBot / Kook / Discord 等）に同様の機能があり、**ErisPulse クロスプラットフォーム共有拡張**として、既存の `keyboard` セグメント名を使用し、OneBot12 基準には含まれません。アダプタはこのセグメントをプラットフォームのネイティブ構造に変換する必要があります。プラットフォームのネイティブ拡張セグメント（例: `telegram_inline_keyboard`）はそのまま透過的に保持します。

```json
{
  "type": "keyboard",
  "data": {
    "rows": [
      [
        {"label": "选项A", "type": "callback", "data": "vote:A"},
        {"label": "官网",   "type": "link",     "data": "https://example.com"}
      ]
    ]
  }
}
```

**フィールドの説明**：

| フィールド | タイプ | 必須 | 説明 |
|------|------|------|------|
| `rows` | 2次元配列 | 是 | 各サブ配列が1行のボタン |
| `rows[][].label` | str | 是 | ボタンの表示テキスト |
| `rows[][].type` | str | 是 | `callback`（クリックでデータを返す）/ `link`（URLにジャンプ） |
| `rows[][].data` | str | 是 | コールバックデータ（type=callback）またはジャンプ先アドレス（type=link） |
| `rows[][].*` | Any | 否 | プラットフォーム固有のオプションフィールド（例: `web_app`、`menus`）、アダプタが機能に応じてマッピングするか無視する |

**アダプタの変換参考**（完全なマッピングとインタラクティブイベントの標準は[クロスプラットフォームインタラクティブコンポーネント標準](standardization-guide.md)を参照）：

| プラットフォーム | 標準セグメント → プラットフォームネイティブ |
|------|------------------|
| Telegram | `inline_keyboard`：`[{text, callback_data \| url}]` |
| 云湖 | `buttons`：`[{label, action_type: 2=コールバック \| 1=ジャンプ, ...}]` |
| QQBot | `keyboard.content.rows`：`[{label, type: 2=コールバック \| 0=ジャンプ, data}]`（markdown形式のメッセージが必要） |
| Kook | カードの action-group モジュール |
| Discord | components：`action_row` + `buttons`（custom_id/url） |

### 4.2 プラットフォーム拡張メッセージセグメント

プラットフォーム固有のメッセージセグメントにはプラットフォームプレフィックスを追加する必要があります：

```json
// 云湖 - フォーム
{"type": "yunhu_form", "data": {"form_id": "123456", "form_name": "报名表"}}

// Telegram - ステッカー
{"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA...", "emoji": "😂"}}
```

**拡張メッセージセグメントの要件**：
1. **data 内部のフィールドはプレフィックスを追加しない**：`{"type": "yunhu_form", "data": {"form_id": "..."}}` ではなく `{"type": "yunhu_form", "data": {"yunhu_form_id": "..."}}`
2. **降格のための代替案を提供する**：モジュールが拡張メッセージセグメントを認識できない場合、`alt_message` にテキスト代替を提供する
3. **ドキュメントの完全性**：各拡張メッセージセグメントは、`type`、`data` の構造と使用場面をアダプタのドキュメントで説明する必要がある

## 5. 未知イベントの処理

識別できない、かつマッピングできない元のイベントは、診断を記録して `None` を返すことができます。`type="unknown"` を追加してはいけません。拡張通知を報告したい場合は、`type="notice"` を使用し、`detail_type` に拡張の意味を宣言し、必要なフィールドを保持する必要があります：

```json
{
  "id": "1234567893",
  "time": 1752241223.125,
  "type": "notice",
  "detail_type": "yunhu.unrecognized_event",
  "sub_type": "",
  "platform": "yunhu",
  "self": {"platform": "yunhu", "user_id": "bot_123"},
  "yunhu_raw": {"type": "special_event"},
  "yunhu_raw_type": "special_event"
}
```

この拡張通知の名前は例示であり、アダプタが宣言・実装する必要があります。フレームワークは自動生成しません。

---

## 6. 拡張命名規則

OneBot12 は拡張名に `<prefix>.` プレフィックスを使用することを推奨します。プレフィックスの形式は `[_a-z]+` ですが、すべての拡張にプレフィックスを付ける必要はありません。ErisPulse が既に発表した `{platform}_` フィールドとメッセージセグメントは、既存の名前で消費し、機械的に名前を変更しないでください。新規拡張はドット命名を推奨し、名前、バージョン、互換範囲はアダプタで公開する必要があります。

ドットは完全なキー名を表し、`event.get("telegram.topic_id")` はネストされた属性アクセスではなく、完全なキー名を表します。標準セグメントに追加のパラメータを追加するのと、新しい拡張セグメントを定義するのは異なる状況です。前者はパラメータにプレフィックスを付けることを推奨し、後者の `data` フィールドは独自に命名できますが、トップレベルのパラメータ名 `type` を使用してはいけません。

### 6.1 フィールド命名

**既存のフィールドの約束事**：`{platform}_{field_name}`

```
プラットフォームプレフィックス    フィールド名            完全なフィールド名
────────    ───────          ──────────
yunhu       command           yunhu_command
telegram    sticker_file_id   telegram_sticker_file_id
onebot11    anonymous         onebot11_anonymous
email       subject           email_subject
```

**要件**：
- `platform` はアダプタ登録時のプラットフォーム名と完全に一致する必要があります（大文字小文字区別）
- `field_name` は `snake_case` で命名
- `__` で始まる名前は禁止（Python で予約）
- 標準フィールド（`type`、`time`、`message` など）と同名の名前は禁止

### 6.2 メッセージセグメントタイプ命名

**既存のメッセージセグメントの約束事**：`{platform}_{segment_type}`；新規拡張セグメントは `<prefix>.<segment_type>` を推奨。

標準メッセージセグメントタイプ（`text`、`image`、`audio`、`video`、`mention`、`reply` など）は**プラットフォームプレフィックスを追加してはいけません**。プラットフォーム固有のメッセージセグメントタイプのみにプレフィックスを追加する必要があります。

### 6.3 元のデータフィールド命名

以下のフィールド名は**予約フィールド**であり、すべてのアダプタは遵守しなければなりません：

| 予約フィールド | タイプ | 説明 |
|---------|------|------|
| `{platform}_raw` | `any` | プラットフォームの元のイベントデータの完全なコピー |
| `{platform}_raw_type` | `string` | プラットフォームの元のイベントタイプの識別子 |

**要件**：
- `{platform}_raw` は元のデータの深くコピーで、参照ではなく
- `{platform}_raw_type` は文字列で、プラットフォームが数値型を使用している場合も文字列に変換する
- これら2つのフィールドはすべてのイベントに**存在しなければならない**（取得できない場合は `null` と空文字列 `""`）

### 6.4 プラットフォーム固有フィールドの例

```json
{
  "yunhu_command": {
    "name": "抽奖",
    "args": "超级大奖"
  },
  "yunhu_form": {
    "form_id": "123456"
  },
  "telegram_sticker": {
    "file_id": "CAACAgIAAxkBAA..."
  }
}
```

### 6.5 嵌套拡張フィールド

拡張フィールドは単純な値でも、ネストされたオブジェクトでも構いません：

```json
{
  "telegram_chat": {
    "id": 123456,
    "type": "supergroup",
    "title": "My Group"
  },
  "telegram_forward_from": {
    "user_id": "789",
    "user_name": "ForwardUser"
  }
}
```

**ネストされたフィールドの要件**：
- トップレベルのキーにはプラットフォームプレフィックスを付ける
- ネストされた内部のフィールドには**プラットフォームプレフィックスを追加しない**
- ネストの深さは3層以下を推奨

### 6.6 `self` フィールドの拡張

`self` オブジェクトの標準の必須フィールド（`platform`、`user_id`）は§2.1を参照。以下はErisPulseが拡張したオプションフィールドです：

| フィールド | タイプ | 説明 |
|------|------|------|
| `self.user_name` | `string` | ロボットのニックネーム |
| `self.avatar` | `string` | ロボットのアバターURL |
| `self.account_id` | `string` | **限定拡張キー（アカウント名代用）**：動的に注入されたアカウントがロボットの `user_id` を取得する前に、アカウント名/アカウント識別子で代用して代入し、イベントの所属を保証する。`self.user_id` が利用可能になったら、優先的に代入する必要がある。フレームワークは `account_id or user_id` の口径で両方を互換的に扱う。アカウント名代用時は `reply()` がアカウント名マッチングにより正しいアカウントにルーティングされる。入力スコープ/アイデンティティ Bot 級判定は `self.user_id` をキーとする（欠落した場合は `self.account_id` に降格）、`account_id` は入力 Bot 級バインディングには使用しない |

> **実行時の境界：イベントは常に `self.user_id` を保持しなければならない（バインディングが確立していない間も）**。接続層がバインディングテーブルを埋め戻し、connect meta が到着する前にイベントを受け取った場合、同様に既知の識別子を注入する。ロボットの `user_id` がまだ取得されていない場合は、アカウント名で `self.account_id` を代用して代入する（フレームワークは `account_id or user_id` の口径で解析し、アカウント名はアカウント名マッチングルーティングで正しいアカウントに戻る）。取得済みの場合は、優先的に `self.user_id` を代入する。フレームワークはイベントのどの段階でも「このイベントはどのアカウントから来たのか」を判断できる必要がある。欠落した場合の結果は確定的である：`event.reply()` はアカウントを注入せず、アカウントが指定されていない送信は最初の有効なアカウントに降格し、複数アカウントのアダプタでは「デフォルトアカウントから発信された」と表現される。

> **Bot 状態の追跡**：アダプタは `type: "meta"` イベントを送信してフレームワークに Bot の接続状態を通知する。サポートされる `detail_type`：`connect`（オンライン）、`heartbeat`（ハートビート）、`disconnect`（オフライン）。システムは自動的に `self` フィールドの Bot 元情報を抽出して状態を追跡する。また、通常のイベントの `self` フィールドも自動的に Bot を発見する。[アダプタシステム API - Bot 状態管理](../api-reference/adapter-system.md)を参照。

---

## 7. 会話タイプの拡張

OneBot12 標準メッセージタイプと ErisPulse 拡張タイプは別々に識別する必要があります：

| タイプ | 所属 | 説明 |
|------|------|------|
| `private` | OneBot12 | 1対1のプライベートチャット、`user_id` を含む |
| `group` | OneBot12 | グループチャット、`group_id`、`user_id` を含む |
| `channel` | OneBot12 | チャンネルメッセージ、`guild_id`、`channel_id`、`user_id` を含む |
| `user` | ErisPulse 拡張 | SDK プライベート送信のターゲット名、拡張受信タイプとしても受け入れる |
| `guild` | ErisPulse 拡張 | サーバー/コミュニティ会話、OB12 チャンネルメッセージの `guild_id` とは異なる |
| `thread` | ErisPulse 拡張 | トピック/サブチャンネル会話 |

**アダプタ独自のタイプ拡張**：

```python
from ErisPulse.Core.Event.session_type import register_custom_type

# アダプタ起動時に登録
register_custom_type(
    receive_type="email",      # 受信イベントの detail_type
    send_type="email",         # 送信時のターゲットタイプ
    id_field="email_id",       # 対応するIDフィールド名
    platform="email"           # プラットフォーム識別子
)
```

**独自タイプの要件**：
- アダプタの `start()` 時に登録し、`shutdown()` 時に登録解除する
- `receive_type` は標準タイプと重複しないようにする
- `id_field` は `{ターゲット}_id` の命名規則に従う

> 完全な会話タイプの定義とマッピング関係は[会話タイプ標準](session-types.md)を参照。

---

## 8. モジュール開発者ガイド

### 8.1 拡張フィールドのアクセス

```python
from ErisPulse.Core.Event import message

@message()
async def handle_message(event):
    # 標準フィールドのアクセス
    text = event.get_text()
    user_id = event.get_user_id()

    # プラットフォーム拡張フィールドのアクセス - 方法1: 直接 get
    yunhu_command = event.get("yunhu_command")

    # プラットフォーム拡張フィールドのアクセス - 方法2: ポイントアクセス（Eventラッパークラス）
    # event.yunhu_command

    # 元のデータのアクセス
    raw_data = event.get("yunhu_raw")
    raw_type = event.get_raw_type()

    # プラットフォームの判断
    platform = event.get_platform()
    if platform == "yunhu":
        pass
    elif platform == "telegram":
        pass
```

### 8.2 拡張メッセージセグメントの処理

```python
@message()
async def handle_message(event):
    message_segments = event.get("message", [])

    for segment in message_segments:
        seg_type = segment.get("type")
        seg_data = segment.get("data", {})

        if seg_type == "text":
            text = seg_data["text"]
        elif seg_type.startswith("yunhu_"):
            if seg_type == "yunhu_form":
                form_id = seg_data["form_id"]
        elif seg_type.startswith("telegram_"):
            if seg_type == "telegram_sticker":
                file_id = seg_data["file_id"]
```

### 8.3 最善の実践

1. **標準フィールドの優先使用**：拡張フィールドが必ず存在すると仮定しない
2. **プラットフォームの判断**：`event.get_platform()` でプラットフォームを判断し、拡張フィールドの存在で推定しない
3. **優雅な降格**：拡張メッセージセグメントを処理できない場合は、`alt_message` をバックアップとして使用
4. **プレフィックスのハードコーディングを避ける**：`platform` 変数を使って動的に結合する

```python
# ✅ 推奨
platform = event.get_platform()
raw_data = event.get(f"{platform}_raw")

# ❌ 推奨しない
raw_data = event.get("yunhu_raw")
```

### 8.4 要求イベントの処理

モジュール開発者は `event.approve()` と `event.reject()` を使用して要求イベントを処理できます：

```python
from ErisPulse.Core.Event import request

# フレンドリクエスト：自動承認
@request.on_friend_request()
async def handle_friend_request(event):
    user_name = event.get_user_nickname() or event.get_user_id()
    comment = event.get_comment()
    
    # 承認リクエスト
    result = await event.approve()
    if result.get("status") == "ok":
        print(f"已同意 {user_name} 的好友请求")
    else:
        print(f"同意好友请求失败: {result.get('message')}")

# グループ招待：条件に応じて決定
@request.on_group_request()
async def handle_group_request(event):
    comment = event.get_comment()
    
    # 拒否リクエスト
    result = await event.reject(comment="暂不加入新群")
```

**アダプタを通じた直接操作**（イベントハンドラーコンテキスト外の場面に適する）：

```python
from ErisPulse import adapter

# request_id で直接操作
await adapter.myplatform.Request("req_abc123").accept()
await adapter.myplatform.Request("req_abc123").reject()

# 指定した Bot アカウントで操作
await adapter.myplatform.Request("req_abc123").Using("bot1").accept()

# メッセージ付き
await adapter.myplatform.Request("req_abc123").accept(comment="欢迎")
```

---

## 9. notice / request イベントの会話タイプ推論

### 9.1 問題の背景

notice イベントと request イベントの `detail_type` は**意味論的サブタイプ**（例: `group_member_increase`、`friend_increase`）であり、会話タイプ（例: `group`、`private`）ではありません。

```
type        detail_type                  含意            会話タイプ
────        ───────────                  ────            ────────
message     group                        群聊消息         group（detail_type が会話タイプ）
message     private                      私聊消息         private（detail_type が会話タイプ）
notice      group_member_increase        群成员增加       group（group_id から推論）
notice      friend_increase              好友增加         private（user_id から推論）
request     friend                       好友请求         private（user_id から推論）
request     group                        群请求           group（detail_type が会話タイプ）
```

### 9.2 推論ルール

`infer_receive_type()` の推論順序：

1. `detail_type` が既知の会話タイプ（`private`/`group`/`channel`/`guild`/`thread`/`user`）であれば、そのまま使用
2. `detail_type` が独自会話タイプであれば、そのまま使用
3. それ以外（notice/request の意味サブタイプ）、ID フィールドに基づいて推論：
   - `group_id` があれば → `"group"`
   - `channel_id` があれば → `"channel"`
   - `guild_id` があれば → `"guild"`
   - `thread_id` があれば → `"thread"`
   - `user_id` があれば → `"private"`

### 9.3 `event.reply()` のターゲット推論

notice/request イベントにおける `event.reply()` の送信ターゲットは会話タイプの推論によって決定されます：

- 群通知イベント（`group_id` を含む）→ グループに返信
- 好友通知イベント（`user_id` のみを含む）→ ユーザーのプライベートチャットに返信

```python
from ErisPulse.Core.Event import notice

@notice.on_group_increase()
async def handle_welcome(event):
    group_id = event.get("group_id")    # "group_789"
    user_id = event.get("user_id")      # "user_456"

    # event.reply() はグループ（group/group_789）に送信される
    await event.reply("欢迎入群！")

    # 管理者に通知したい場合（プライベートチャット）、明示的にターゲットを指定：
    await adapter.Send.To("user", "admin_id").Text(f"新成员 {user_id} 加入了 {group_id}")
```

### 9.4 アダプタ開発の提案

notice/request イベントに正しい ID フィールドを含めるようにしてください：

| detail_type | 必須の ID フィールド | 推論される会話タイプ |
|-------------|-------------------|---------------|
| `group_member_increase` | `group_id` + `user_id` | `group` |
| `group_member_decrease` | `group_id` + `user_id` | `group` |
| `friend_increase` | `user_id` | `private` |
| `friend_decrease` | `user_id` | `private` |
| `friend`（リクエスト） | `user_id` | `private` |
| `group`（リクエスト） | `group_id` | `group` |

---

## 10. 関連ドキュメント

**変換器を実装する際に併せて参照**：
- [会話タイプ標準](session-types.md) - 会話タイプの定義とマッピング関係
- [APIレスポンス標準](api-response.md) - アダプタ API レスポンス形式の標準

**同一アダプタの送信側**：
- [送信方法規格](send-method-spec.md) - Send クラスのメソッド命名、パラメータ規格、および逆変換要件
- [API動作標準](api-action-spec.md) - OneBot12 標準 API 動作の統一インターフェース

**各プラットフォームの既知の拡張イベントとメッセージセグメントを確認する**：
- [各プラットフォームの特徴ドキュメント](../platform-guide/README.md) - 各プラットフォームの特徴や既知の拡張イベント、メッセージセグメントなどを確認できます。