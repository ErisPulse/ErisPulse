# アダプタ標準変換規格

> [!TIP]
> **このドキュメントを読むべきタイミング**：アダプタ内でプラットフォームのネイティブイベントを OneBot12 標準イベントに変換する際、必須フィールド、メッセージセグメント構造、拡張フィールド命名規則（`{platform}_` プレフィックス）、会話タイプの推論を確認する必要がある場合。不要であれば飛ばしてください。

## 1. 核心原則
1. 標準と拡張の階層化：OneBot12 の基本フィールドは元の規格に従います。ErisPulse の共有拡張とプラットフォーム拡張は OneBot12 標準としてマークしないでください。
2. 拡張の明確化：既存のプラットフォーム拡張は既に発表された名前を引き続き使用します。新規拡張は OneBot12 の `<prefix>.` という命名を推奨し、宣言の要件は[標準化ガイド](docs/ja/standardization-guide.md#3-標準化ワークフロ新能力如何进入标准)を参照してください。
3. データの完全性：元のイベントデータは `{platform}_raw` に深くコピーされ、元のイベントの型は `{platform}_raw_type` に保存されます。この2つのフィールドは ErisPulse の約束事です。
4. 時間の統一：イベント時間は秒単位の Unix タイムスタンプで、小数点精度を保持します。プラットフォームのミリ秒時間は変換器によって換算され、固定の10桁整数に切り捨てられません。
5. プラットフォームの統一：ErisPulse の最上位の `platform` はアダプタが登録したプラットフォーム識別子と一致します。OB12 のロボットのプラットフォーム識別子は `self.platform` にあります。

## 2. 標準フィールドの要件

### 2.1 基本フィールド
| フィールド | 型 | 説明 |
|------|------|------|
| id | string | すべてのイベントに必須の一意の識別子。メッセージIDとは異なります。 |
| time | float64 | すべてのイベントに必須のUnixタイムスタンプ。単位は秒で、小数点以下も許容します。 |
| type | string | すべてのイベントに必須。`meta`、`message`、`notice`、`request` のいずれかに限定します。 |
| detail_type | string | すべてのイベントに必須の詳細な種別。メッセージイベントのみ会話の種別として解釈されます。 |
| sub_type | string | すべてのイベントに必須のサブ種別。細分化がない場合は空文字列です。 |
| self | object | OB12のメタイベント以外に必須のロボット自身の識別情報。メタイベントはその具体的な定義に従います。 |
| self.platform | string | selfオブジェクト内のロボットプラットフォーム名。 |
| self.user_id | string | selfオブジェクト内のロボットのユーザーID。 |
| platform | string | ErisPulseルーティングで使用される最上位の拡張フィールド。OB12の基本フィールドではありません。 |

`BaseConverter.build_base_event()` は共通の骨格と空の `sub_type` を生成します。サブクラスは `type`、`detail_type` および具体的なイベントフィールドを記入する必要があります。これは完全なイベントの検証器ではありません。2.13以降ではデフォルトで小数精度を保持し、元のイベントは深コピーで保存されます。

> **アカウント拡張の境界**：`self.account_id` はErisPulseのアカウントルーティング拡張であり、OB12の非メタイベントの `self.user_id` フィールドを置き換えるものではありません。プラットフォームがユーザー識別子を提供していない場合は空文字列を保持し、§6.6に従ってアカウントルーティング情報を提供します。

**detail_typeの規格**：
- OB12の標準メッセージ種別は `private`、`group`、`channel` です。
- `user`、`guild`、`thread` はErisPulseが受け入れる拡張種別であり、OB12の標準メッセージ種別ではありません。
- notice / requestはそれぞれのイベントの意味論的種別を使用し、会話種別を一律に記入してはいけません。詳しくは§9および[会話種別標準](session-types.md)を参照してください。

### 2.2 メッセージイベントフィールド
| フィールド | 型 | 説明 |
|------|------|------|
| message_id | string | メッセージID（OneBot12の基準仕様の必須フィールド。アダプタはイベントの最上位に生成する必要があります） |
| message | array | メッセージセグメントの配列 |
| alt_message | string | メッセージセグメントの代替テキスト |
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |

### 2.3 通知イベントフィールド
| フィールド | 型 | 説明 |
|------|------|------|
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |
| operator_id | string | 操作者のID（オプション） |

### 2.4 要求イベントフィールド

以下はErisPulse Request DSLで使用される拡張契約です。OB12は`request`の基本型を定義していますが、一般的な友達/グループの要求動作については規定していません。

| フィールド | 型 | 説明 |
|------|------|------|
| user_id | string | ユーザーID |
| user_nickname | string | ユーザーのニックネーム（オプション） |
| comment | string | 要求の備考（オプション） |
| request_id | string | 要求識別子（**強く推奨**。同意/拒否操作に使用） |

**`request_id` フィールドの説明**：
- `request_id` は要求イベントの唯一の操作識別子であり、`Request` DSLを介して同意/拒否操作を実行するために使用されます。
- アダプタは要求イベントを変換する際に、プラットフォームの固有の要求識別子をこのフィールドにマッピングする必要があります。
- プラットフォームに要求IDがない場合、アダプタは一意の識別子（例：タイムスタンプとユーザーIDのハッシュ）を生成する必要があります。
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
        "text": "抽選 超大賞"
      }
    }
  ],
  "alt_message": "抽選 超大賞",
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "yunhu_raw": {},
  "yunhu_raw_type": "message.receive.normal",
  "yunhu_command": {
    "name": "抽選",
    "args": "超大賞"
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
  "comment": "友達追加してください",
  "request_id": "req_abc123",
  "onebot11_raw": {},
  "onebot11_raw_type": "request"
}
```

## 4. メッセージセグメント標準

### 4.1 標準メッセージセグメント

標準メッセージセグメントには**プラットフォームプレフィックス**は不要です。

| タイプ | 説明 | data フィールド |
|------|------|----------|
| `text` | 純粋なテキスト | `text: str` |
| `image` | 画像 | `file_id: str` |
| `voice` | 音声（即時録音の音声、`audio` とは区別） | `file_id: str` |
| `audio` | 音声ファイル（直接再生可能な音楽ファイル、`voice` とは区別） | `file_id: str` |
| `video` | 動画 | `file_id: str` |
| `file` | ファイル | `file_id: str` |
| `mention` | ユーザーをメンション | `user_id: str` |
| `mention_all` | 全員をメンション | `data: {}`、data オブジェクトは省略しない |
| `reply` | メッセージへの返信 | `message_id: str`, `user_id: str`（返信元の送信者、送信時に user_id は省略可能） |
| `location` | 位置情報 | `latitude: float`, `longitude: float`, `title: str`, `content: str` |

`face`（`id: str`）と `keyboard`（`rows: list[list[button]]`、§4.1.1 参照）は ErisPulse 共有拡張セグメントであり、OneBot12 の基本仕様には含まれません。セグメント名は維持されます。

> **便利インターフェースはプロトコルフィールドに等しくない**：`file`（URL / ローカルパス / bytes）、`url`、`filename`、`mention.data.user_name` は ErisPulse やプラットフォームの拡張です。`BaseConverter.image(file)` は現在 `data.file` の直送形態を生成し、OneBot12 のファイルリソースを自動登録しません。OneBot12 のメディアセグメントを出力するには `file_id` を使用し、その解析性はアダプターのファイル操作によって保証されます。フレームワークには統一されたデフォルトのファイルリソースバックエンドがまだありません。詳しくは [API 動作標準 §3.5](api-action-spec.md#35-ファイルリソース操作) を参照してください。

**メディアセグメント `file` フィールド形式**（送信方向、`image` / `audio` / `video` / `file` に共通）：

| 形態 | 例 | アダプターの要件 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/a.png` | **必須**で受け入れること |
| ローカルファイルパス | `/tmp/a.png`、`C:\tmp\a.png` | **必須**で受け入れること |
| 二進データ | `bytes` | **必須**で受け入れること |
| `file://` URI / Base64 / Data URI | `file:///tmp/a.png`、`data:image/png;base64,...` | **推奨**で受け入れること |

> 完全なメディア送信プロトコル（形態判定の順序、ファイル名の推定、機能の降格段階）は、
> [送信メソッド規格 §2.1](send-method-spec.md#21-メディアメッセージ送信プロトコルimage--voice--video--file) を参照してください。

**フィールドの方向性の意味**：

- `file`：**送信方向**のコンテンツのソース（上記の形態）；**受信方向**はアダプターがプラットフォームで取得可能な形態を埋めます
  （通常はダウンロード可能な URL または `get_file` 類のアクションで使用可能なリソース識別子）
- `url`：受信方向のプラットフォームのリンク（アダプターがプラットフォームイベントを変換する際に可能な限り埋め込み、モジュールが直接取得できるようにする）；送信方向は省略可能
- `filename`：`file` セグメントのファイル名（送信方向はオプション、省略時はアダプターが
  [送信メソッド規格 §2.1.3](send-method-spec.md) の推定順序に従って生成する；受信方向は**プラットフォームの元のファイル名を埋める**）

```json
{
  "type": "text",
  "data": {
    "text": "Hello World"
  }
}
```

### 4.1.1 keyboard ボタン/インラインキーボードセグメント（跨プラットフォーム共通）

ボタン/インラインキーボードは、Telegram / 云湖 / QQBot / Kook / Discord などの複数のプラットフォームで対応しており、
**ErisPulse 跨プラットフォーム共有拡張**に属し、既存の `keyboard` セグメント名を維持し、OneBot12 基準には含まれません。アダプターはこのセグメントを
プラットフォーム固有の構造に変換する必要があります。プラットフォーム固有の拡張セグメント（例: `telegram_inline_keyboard`）は引き続き透過的に保持されます。

```json
{
  "type": "keyboard",
  "data": {
    "rows": [
      [
        {"label": "選択肢A", "type": "callback", "data": "vote:A"},
        {"label": "公式サイト",   "type": "link",     "data": "https://example.com"}
      ]
    ]
  }
}
```

**フィールドの説明**：

| フィールド | 型 | 必須 | 説明 |
|------|------|------|------|
| `rows` | 二次元配列 | はい | 各サブ配列が一行のボタンを表す |
| `rows[][].label` | str | はい | ボタンに表示するテキスト |
| `rows[][].type` | str | はい | `callback`（クリック時にデータを返す）/ `link`（URL に移動する） |
| `rows[][].data` | str | はい | コールバックデータ（type=callback）または移動先アドレス（type=link） |
| `rows[][].*` | Any | いいえ | プラットフォーム固有のオプションフィールド（例: `web_app`、`menus`）、アダプターは機能に応じてマッピングまたは無視する |

**アダプターの変換参考**（完全なマッピングとインタラクションコールバックイベントの標準は [跨プラットフォームインタラクションコンポーネント標準](standardization-guide.md) を参照）：

| プラットフォーム | 標準セグメント → プラットフォーム固有 |
|------|------------------|
| Telegram | `inline_keyboard`：`[{text, callback_data \| url}]` |
| 云湖 | `buttons`：`[{label, action_type: 2=コールバック \| 1=移動, ...}]` |
| QQBot | `keyboard.content.rows`：`[{label, type: 2=コールバック \| 0=移動, data}]`（markdown 形式のメッセージが必要） |
| Kook | カードの action-group モジュール |
| Discord | components：`action_row` + `buttons`（custom_id/url） |

### 4.2 プラットフォーム拡張メッセージセグメント

プラットフォーム固有のメッセージセグメントには、プラットフォームプレフィックスを追加する必要があります：

```json
// 云湖 - フォーム
{"type": "yunhu_form", "data": {"form_id": "123456", "form_name": "登録フォーム"}}

// Telegram - ステッカー
{"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA...", "emoji": "😂"}}
```

**拡張メッセージセグメントの要件**：
1. **data 内部のフィールドにプレフィックスを追加しない**：`{"type": "yunhu_form", "data": {"form_id": "..."}}` ではなく `{"type": "yunhu_form", "data": {"yunhu_form_id": "..."}}`
2. **降格対応を提供する**：モジュールが拡張メッセージセグメントを認識できない可能性があるため、アダプターは `alt_message` にテキストの代替を提供する
3. **ドキュメントの充実**：各拡張メッセージセグメントは、その `type`、`data` 構造、使用場面をアダプターのドキュメントに明記する必要がある

## 5. 未知イベントの処理

認識できず、マッピングできない元のイベントは、診断情報を記録して `None` を返すことができます。`type="unknown"` を追加してはいけません。拡張通知を報告する必要がある場合は、`type="notice"` を使用し、`detail_type` で拡張の意味を宣言し、必要なフィールドを保持します。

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

ここでの拡張通知の名前は例に過ぎず、アダプターが宣言および実装する必要があります。フレームワークが自動的に生成することはありません。

## 6. 拡張名規則

OneBot12 では、拡張名に `<prefix>.` という接頭辞を使用することを推奨しています。接頭辞の形式は `[_a-z]+` ですが、すべての拡張に接頭辞を付ける必要はありません。ErisPulse が既にリリースした `{platform}_` フィールドとメッセージセグメントは、既存の名前で消費され、機械的に名前を変更する必要はありません。新規の拡張はドット命名を推奨し、名前、バージョン、互換範囲はアダプタで公開される必要があります。

名前のドットは完全なキー名を表し、たとえば `event.get("telegram.topic_id")` はネストされたプロパティアクセスを意味しません。標準のセグメントに追加のパラメータを追加することは、新しい拡張セグメントを定義することとは異なります。前者はパラメータに接頭辞を付けることを推奨し、後者の `data` フィールドは独自に名前を付けることができますが、トップレベルのパラメータ名 `type` を使用してはいけません。

### 6.1 フィールド名

**既存のフィールドの約束事**：`{platform}_{field_name}`

```
プラットフォーム前缀    フィールド名            完全なフィールド名
────────    ───────          ──────────
yunhu       command           yunhu_command
telegram    sticker_file_id   telegram_sticker_file_id
onebot11    anonymous         onebot11_anonymous
email       subject           email_subject
```

**要件**：
- `platform` はアダプタ登録時のプラットフォーム名と完全に一致する必要があります（大文字小文字を区別）
- `field_name` は `snake_case` で命名
- `__` で始まる名前は使用禁止（Python が予約）
- 標準フィールド（`type`、`time`、`message` など）と同名のフィールドは使用禁止

### 6.2 メッセージセグメントタイプ名

**既存のメッセージセグメントの約束事**：`{platform}_{segment_type}`；新規の拡張セグメントは `<prefix>.<segment_type>` を推奨。

標準のメッセージセグメントタイプ（`text`、`image`、`audio`、`video`、`mention`、`reply` など）に**プラットフォーム前缀を追加してはいけません**。プラットフォーム固有のメッセージセグメントタイプのみに前缀を追加する必要があります。

### 6.3 ロウデータフィールド名

以下のフィールド名は**予約フィールド**であり、すべてのアダプタは以下の要件を遵守しなければなりません：

| 予約フィールド | 型 | 説明 |
|---------|------|------|
| `{platform}_raw` | `any` | プラットフォームのロウイベントデータの完全なコピー |
| `{platform}_raw_type` | `string` | プラットフォームのロウイベントタイプの識別子 |

**要件**：
- `{platform}_raw` はロウデータの深いコピー（参照ではなく）でなければなりません
- `{platform}_raw_type` は文字列でなければなりません。プラットフォームが数値型を使用している場合も、文字列に変換しなければなりません
- この2つのフィールドはすべてのイベントに**必ず存在**する必要があります（取得できない場合は `null` と空文字列 `""` として扱います）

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

**ネストフィールドの要件**：
- トップレベルのキーは必ずプラットフォーム前缀を付ける
- ネストされた内部フィールドには**プラットフォーム前缀を追加しない**
- ネストの深さは3層を超えないように推奨

### 6.6 `self` フィールドの拡張

`self` オブジェクトの標準的な必須フィールド（`platform`、`user_id`）は §2.1 を参照してください。以下は ErisPulse が拡張したオプションフィールドです：

| フィールド | 型 | 説明 |
|------|------|------|
| `self.user_name` | `string` | ロボットのニックネーム |
| `self.avatar` | `string` | ロボットのアイコンの URL |
| `self.account_id` | `string` | **限定拡張キー（アカウント名の代用）**：動的に注入されたアカウントがまだロボットの `user_id` を取得していない場合、アカウント名 / アカウント識別子で代用して埋め込み、イベントが所属するアカウントを保証します。`self.user_id` が利用可能になったら、優先的に `self.user_id` を埋め込む必要があります。フレームワークは `account_id or user_id` の口径で両方を互換性を持たせます。アカウント名の代用時に `reply()` はアカウント名のマッチング解析を経て正しいアカウントにバインドされます。入力作用域 / 身分 Bot 級の判定は `self.user_id` をキーとして行い（不足時は `self.account_id` に回帰）、`account_id` は入力 Bot 級のバインドには使用しません |

> **実行時の境界**：イベントは常に `self.user_id` を含む必要があります（バインドが確立していない場合も含む）。接続層がバインド表の回填や connect meta の到達前にイベントを受け取った場合、既知の識別子を注入する必要があります。ロボットの `user_id` がまだ取得されていない場合は、アカウント名で `self.account_id` を代用して埋め込みます（フレームワークは `account_id or user_id` の口径で解析し、アカウント名のマッチング経由で正しいアカウントにルーティングされます）。取得済みの場合は優先的に `self.user_id` を埋め込む必要があります。フレームワークはイベントのどの段階でも「このイベントがどのアカウントから来たのか」を判断できるようにする必要があります。不足した場合の結果は確定的です：`event.reply()` はアカウントを注入せず、アカウントが指定されていない送信は最初に有効なアカウントに降格し、多アカウントアダプタでは「デフォルトアカウントから発信された」ように振る舞います。

> **Bot 状態の追跡**：アダプタは `type: "meta"` イベントを送信してフレームワークに Bot の接続状態を通知します。サポートされる `detail_type`：`connect`（オンライン）、`heartbeat`（ハートビート）、`disconnect`（オフライン）。システムは自動的に `self` フィールドの Bot 元情報を抽出して状態を追跡します。また、通常のイベントの `self` フィールドも自動的に Bot を発見します。詳しくは [アダプタシステム API - Bot 状態管理](../api-reference/adapter-system.md) を参照してください。

## 7. セッションタイプの拡張

OneBot12 標準メッセージタイプと ErisPulse 拡張タイプはそれぞれ別々に認識されるべきです：

| タイプ | 所属 | 説明 |
|------|------|------|
| `private` | OneBot12 | 1対1のプライベートチャット、`user_id` を含む |
| `group` | OneBot12 | グループチャット、`group_id`、`user_id` を含む |
| `channel` | OneBot12 | チャンネルメッセージ、`guild_id`、`channel_id`、`user_id` を含む |
| `user` | ErisPulse 拡張 | SDK プライベートチャット送信先名、拡張受信タイプとしても受け入れられる |
| `guild` | ErisPulse 拡張 | サーバー/コミュニティセッション；OB12 チャンネルメッセージの guild_id とは異なる |
| `thread` | ErisPulse 拡張 | トピック/サブチャンネルセッション |

**アダプタ独自のタイプ拡張**：

```python
from ErisPulse.Core.Event.session_type import register_custom_type

# アダプタ起動時に登録
register_custom_type(
    receive_type="email",      # 受信イベントの detail_type
    send_type="email",         # 送信時のターゲットタイプ
    id_field="email_id",       # 対応する ID フィールド名
    platform="email"           # プラットフォーム識別子
)
```

**独自タイプの要件**：
- アダプタの `start()` 時に登録し、`shutdown()` 時に登録を解除する必要がある
- `receive_type` は標準タイプと重複しないようにする
- `id_field` は `{ターゲット}_id` の命名規則に従う

> 完全なセッションタイプの定義とマッピング関係は [セッションタイプ標準](session-types.md) を参照してください。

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

    # プラットフォーム拡張フィールドのアクセス - 方法2: ポイント式アクセス（Event 包装クラス）
    # event.yunhu_command

    # 原始データのアクセス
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

### 8.3 最適実践

1. **標準フィールドを優先する**：拡張フィールドが必ず存在すると仮定しない
2. **プラットフォームの判断**：拡張フィールドの存在でプラットフォームを推論するのではなく、`event.get_platform()` を使用する
3. **優雅な降格**：拡張メッセージセグメントを処理できない場合は、`alt_message` をバックアップとして使用する
4. **プレフィックスをハードコードしない**：`platform` 変数を使用して動的に結合する

```python
# ✅ 推奨
platform = event.get_platform()
raw_data = event.get(f"{platform}_raw")

# ❌ 推奨しない
raw_data = event.get("yunhu_raw")
```

### 8.4 要求イベントの処理

モジュール開発者は `event.approve()` と `event.reject()` を使用して要求イベントを操作できる：

```python
from ErisPulse.Core.Event import request

# フレンドリクエスト：自動で承認
@request.on_friend_request()
async def handle_friend_request(event):
    user_name = event.get_user_nickname() or event.get_user_id()
    comment = event.get_comment()
    
    # 承認
    result = await event.approve()
    if result.get("status") == "ok":
        print(f"{user_name} のフレンドリクエストを承認しました")
    else:
        print(f"フレンドリクエストの承認に失敗しました: {result.get('message')}")

# グループリクエスト：条件に応じて決定
@request.on_group_request()
async def handle_group_request(event):
    comment = event.get_comment()
    
    # 拒否
    result = await event.reject(comment="暫定的に新しいグループに参加しません")
```

**アダプタ経由での直接操作**（イベントハンドラ外のシナリオに適用）：

```python
from ErisPulse import adapter

# request_id で直接操作
await adapter.myplatform.Request("req_abc123").accept()
await adapter.myplatform.Request("req_abc123").reject()

# 特定の Bot アカウントで操作
await adapter.myplatform.Request("req_abc123").Using("bot1").accept()

# コメントを付けて
await adapter.myplatform.Request("req_abc123").accept(comment="ようこそ")
```

---

## 9. notice / request イベントの会話タイプ推論

### 9.1 問題の背景

notice イベントと request イベントの `detail_type` は**意味のサブタイプ**（例：`group_member_increase`、`friend_increase`）であり、会話タイプ（例：`group`、`private`）ではない。

```
type        detail_type                  含義            会話タイプ
────        ───────────                  ────            ────────
message     group                        グループメッセージ         group（detail_type が会話タイプ）
message     private                      プライベートメッセージ         private（detail_type が会話タイプ）
notice      group_member_increase        グループメンバー増加       group（group_id から推論）
notice      friend_increase              フレンド増加         private（user_id から推論）
request     friend                       フレンドリクエスト         private（user_id から推論）
request     group                        グループリクエスト           group（detail_type が会話タイプ）
```

### 9.2 推論ルール

`infer_receive_type()` の推論順序：

1. `detail_type` が既知の会話タイプ（`private`/`group`/`channel`/`guild`/`thread`/`user`）の場合、そのまま使用
2. `detail_type` がカスタム会話タイプの場合、そのまま使用
3. それ以外（notice/request の意味のサブタイプ）の場合、ID フィールドから推論：
   - `group_id` があれば → `"group"`
   - `channel_id` があれば → `"channel"`
   - `guild_id` があれば → `"guild"`
   - `thread_id` があれば → `"thread"`
   - `user_id` があれば → `"private"`

### 9.3 `event.reply()` の送信先推論

notice/request イベントにおける `event.reply()` の送信先は会話タイプの推論で決定される：

- グループ通知イベント（`group_id` がある）→ グループに返信
- フレンド通知イベント（`user_id` だけがある）→ ユーザーのプライベートチャットに返信

```python
from ErisPulse.Core.Event import notice

@notice.on_group_increase()
async def handle_welcome(event):
    group_id = event.get("group_id")    # "group_789"
    user_id = event.get("user_id")      # "user_456"

    # event.reply() はグループ（group/group_789）に送信
    await event.reply("ようこそ！")

    # 管理者に通知したい場合（プライベートチャット）、送信先を明示的に指定する：
    await adapter.Send.To("user", "admin_id").Text(f"新メンバー {user_id} が {group_id} に参加しました")
```

### 9.4 アダプタ開発の推奨

notice/request イベントに正しい ID フィールドを含めるようにする：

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
- [API レスポンス標準](api-response.md) - アダプタ API レスポンス形式の標準

**同じアダプタの送信側**：
- [送信方法規格](send-method-spec.md) - Send クラスのメソッド命名、パラメータ規格および逆変換要件
- [API アクション標準](api-action-spec.md) - OneBot12 標準 API アクションの統一インターフェース

**各プラットフォームの既知の拡張イベントとメッセージセグメントを確認**：
- [各プラットフォームの特徴ドキュメント](../platform-guide/README.md) - 各プラットフォームの特徴や既知の拡張イベント、メッセージセグメントなどを確認できるドキュメントにアクセスできます。