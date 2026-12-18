# Event ラッパークラス詳解

> [!NOTE]
> **L1 コア必読**――トップページの「リーディングパス」にある5つのコアドキュメントの1つで、モジュール開発に必須です。


ハンドラー内の `event` 引数が直接 `.get_text()` / `.reply()` / `.wait_reply()` を呼び出せるのは、Event ラッパークラスのおかげです。本記事はその完全なメソッド一覧です――イベントハンドラーを書く際に必要に応じて参照し、メソッドのシグネチャと動作はここに記載の内容を正としてください。

## event 引数への型アノテーションの追加

イベントハンドラーの `event` 引数は **Event ラッパークラス**（dict のサブクラス）です。**強く推奨**されるのは、`Event` の型アノテーションを付けることです（実行時はアノテーションがなくても動作しますが、アノテーションは IDE 補完と静的チェックに役立ちます）：

```python
from ErisPulse.Core.Event import Event

@message.on_private_message()
async def handler(event: Event):
    text = event.get_text()   # IDE がすべての便利メソッドを自動補完
    await event.reply(text)   # スペルミスは静的チェック時に発見できる
```

アノテーションを付けない場合、IDE は Event 上のメソッドを認識できず（`get_text()` / `reply()` / `wait_reply()` / プラットフォーム拡張メソッドがいずれも候補に出ません）、記憶に頼って入力するしかありません。

> **区別に注意**：イベントハンドラーコールバックの `event` は **Event ラッパークラス**（`Event` とアノテーション）です。モジュールライフサイクルメソッド `on_load` / `on_unload` の `event` は普通の **dict**（`dict` とアノテーション）なので、両者を混同しないでください。

## コアの特徴

- **dict と完全な互換性**：Event は dict を継承しています
- **便利メソッド**：多数の便利メソッドを提供します
- **ドットアクセス**：ドット記号によるイベントフィールドへのアクセスをサポートします
- **後方互換性**：すべてのメソッドはオプションです

## コアフィールドメソッド

```python
from ErisPulse.Core.Event import command, Event

@command("info")
async def info_command(event: Event):
    event_id = event.get_id()
    platform = event.get_platform()
    time = event.get_time()
    print(f"ID: {event_id}, プラットフォーム: {platform}, 時刻: {time}")
```

## メッセージイベントメソッド

```python
from ErisPulse.Core.Event import message, Event

@message.on_private_message()
async def private_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"こんにちは、{nickname}さん！")
```

## メッセージタイプ判定

```python
from ErisPulse.Core.Event import message, Event

@message.on_group_message()
async def group_handler(event: Event):
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    await event.reply(f"タイプ: {'個人チャット' if is_private else 'グループチャット'}")
```

## 返信機能

```python
from ErisPulse.Core.Event import command, Event

@command("ask")
async def ask_command(event: Event):
    await event.reply("お名前を入力してください:")
    reply = await event.wait_reply(timeout=30)
    if reply:
        name = reply.get_text()
        await event.reply(f"こんにちは、{name}さん！")

@command("price")
async def price_command(event: Event):
    await event.reply("金額を入力してください（例：5円）:")
    # 返信は正規表現に一致する必要があり、一致しない場合はタイムアウトまで待ち続けます
    reply = await event.wait_reply(timeout=30, regex=r"\d+\s*円")
    if reply:
        await event.reply(f"受信した金額：{reply.get_text()}")
```

#### reply 以外：send_chain

`reply()` ではカバーできないケース――プラットフォーム固有の修飾メソッド（Expire/Board 系など）、複数の修飾の連続適用、
内容引数を持たないアクション型送信――には、`event.send_chain` で送信先と送信アカウントが設定済みの送信チェーンを取得し、
修飾を自由に追加してから送信します：

```python
await event.send_chain.At(event.user_id).Text("内容")     # チェーン修飾 + 送信
```

修飾メソッドの一覧は [送信メソッド仕様](../../standards/send-method-spec.md) を参照してください。

## 対話セッションの応用

> [!NOTE]
> 本セクションの機能には ErisPulse **2.8.0+** が必要です。

```python
# セッション定期リマインド：5 分間返信がなければリマインドし、ユーザーの返信で自動キャンセル
reminder = event.remind(300, "まだいますか？会話を終えたい場合は「終了」と返信してください")
reminder.cancel()  # 手動でもキャンセル可能

# タイムアウトエスカレーション：時刻になったら必ず発火（返信ではキャンセルされない）。長時間未処理の際にオーナーへ通知するなどの用途
event.escalate(1800, lambda e: notify_master("チケットタイムアウト"))

# マルチ待機：「同意」と「拒否」を同時に待ち、先着順
which, reply = await event.select(
    event.expect(pattern="同意*", user="10001"),
    event.expect(pattern="拒否*", user="10002"),
    timeout=60,
)
if which is None:
    await event.reply("タイムアウト：承認を受信できませんでした")

# セッションレベルの待機：同一グループの誰の返信でもマッチ可能（グループ協業）
reply = await event.wait_reply(session=True, prompt="どなたか答えていただけますか？")

# セッション受信トレイ：現在のセッションの直近 20 件のメッセージ（ボットを含む。AI コンテキスト / 重複応答防止の基盤）
messages = await event.history(20)

# メッセージトランザクション：例外時にトランザクション内で送信済みのメッセージを自動取り消し
async with event.message_tx():
    await event.reply("処理中です。お待ちください...")
    result = await do_something()
    await event.reply(f"完了：{result}")
```

## コマンド情報の取得

```python
from ErisPulse.Core.Event import command, Event

@command("cmdinfo")
async def cmdinfo_command(event: Event):
    cmd_name = event.get_command_name()
    cmd_args = event.get_command_args()
    await event.reply(f"コマンド: {cmd_name}, 引数: {cmd_args}")
```

## 通知イベントメソッド

```python
from ErisPulse.Core.Event import notice, Event

@notice.on_friend_add()
async def friend_add_handler(event: Event):
    await event.reply("友達追加ありがとうございます！")
```

## メソッド速查表

### コアメソッド

#### イベントの基本情報
- `get_id()` - イベントIDを取得
- `get_time()` - イベントのタイムスタンプ（Unix秒単位）
- `get_type()` - イベントの種類（message/notice/request/meta）
- `get_detail_type()` - イベントの詳細種類（private/group/friendなど）
- `get_platform()` - プラットフォーム名を取得

#### ロボット情報
- `get_self_platform()` - ロボットのプラットフォーム名を取得
- `get_self_user_id()` - ロボットのユーザーIDを取得
- `get_self_bot_id()` - インバウンド Bot 識別子を取得（スコープ/アイデンティティ/記録口径：`self.user_id` が優先、不足時は `self.account_id` に降格）
- `get_self_account_id()` - ロボットのアカウントIDを取得（アウトバウンドルーティング口径：`self.account_id` が優先、`get_file` / `Using` などのアウトバウンド呼び出しはこれに基づいてアカウントをバインド）
- `get_self_info()` - ロボットの完全な情報辞書を取得

#### 会話識別子
- `get_target_id()` - 統一されたターゲットIDを取得（グループチャットは `group_id` を返す、チャンネルは `channel_id` を返す、プライベートは `user_id` を返す、順序は group → channel → guild → thread → user で最初の非空値を取得）
- `get_session_id()` - セッションのユニークな識別子を取得、形式は `{platform}:{detail_type}:{target_id}`

### メッセージイベントメソッド

#### メッセージ内容
- `get_message()` - メッセージセグメントの配列を取得（OneBot12形式）
- `get_alt_message()` - メッセージの代替テキストを取得
- `get_text()` - 純粋なテキスト内容を取得（`get_alt_message()` の別名）
- `get_message_text()` - 純粋なテキスト内容を取得（`get_alt_message()` の別名）

#### 送信者情報
- `get_user_id()` - 送信者のユーザーIDを取得
- `get_user_nickname()` - 送信者のニックネームを取得
- `get_sender()` - 送信者の完全な情報辞書を取得

#### グループ/チャンネル情報
- `get_group_id()` - グループIDを取得（グループメッセージ）
- `get_channel_id()` - チャンネルIDを取得（チャンネルメッセージ）
- `get_guild_id()` - サーバーIDを取得（サーバーメッセージ）
- `get_thread_id()` - トピック/サブチャンネルIDを取得（トピックメッセージ）

#### @メッセージ関連
- `has_mention()` - @ロボットが含まれているか
- `get_mentions()` - すべての@されたユーザーIDリストを取得

### メッセージタイプの判断

#### 基本判断
- `is_message()` - メッセージイベントかどうか
- `is_private_message()` - プライベートメッセージかどうか
- `is_group_message()` - グループメッセージかどうか
- `is_at_message()` - @メッセージかどうか（`has_mention()` の別名）

### 通知イベントメソッド

#### 通知操作者
- `get_operator_id()` - 操作者のIDを取得
- `get_operator_nickname()` - 操作者のニックネームを取得

#### 通知タイプの判断
- `is_notice()` - 通知イベントかどうか
- `is_group_member_increase()` - グループメンバー増加イベント
- `is_group_member_decrease()` - グループメンバー減少イベント
- `is_friend_add()` - 友達追加イベント（`detail_type == "friend_increase"` に一致）
- `is_friend_delete()` - 友達削除イベント（`detail_type == "friend_decrease"` に一致）

### 要求イベントメソッド

#### 要求情報
- `get_comment()` - 要求の付言を取得

#### 要求タイプの判断
- `is_request()` - 要求イベントかどうか
- `is_friend_request()` - 友達要求かどうか
- `is_group_request()` - グループ要求かどうか

#### 要求承認（approve / reject）

要求ハンドラを登録し、要求に対して決定を下す：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend(event):
    request_id = event.get_request_id()   # 要求識別子（不足時は approve/reject で ValueError をスロー）
    if event.get_comment() == "暗号":
        result = await event.approve()    # 承認（備考を付けることも可能：approve(comment="歓迎")）
    else:
        result = await event.reject()     # 拒絶
    if result.get("status") != "ok":
        # 標準的なレスポンス形式、失敗時は原因を message に説明（例：34001 要求が期限切れ）
        pass

@request.on_group_request()               # グループ申請 / グループ招待
async def handle_group(event):
    await event.approve()
```

> 承認アクションはアダプターの `Request` DSL によって実行されます。返り値、エラーコード、およびアダプターの実装要件については、
> [要求操作仕様](../../standards/request-action-spec.md) を参照してください。汎用登録器
> `request.on_request()`（タイプを区別しない）も同様に使用可能です。

#### リンク制御（done / is_processed / is_stopped）

- `done(claim=True)` - 認領（デフォルト）または後続の低優先度ハンドラを単にブロック
- `is_processed()` - 現在のイベントが認領されたかどうか
- `is_stopped()` - 現在のイベント処理チェーンがブロックされたかどうか

認領とブロックの完全な意味（優先度の相互作用、コマンド認領）については、
[イベント処理入門 · リンク制御：認領とブロック](../../getting-started/event-handling.md#リンク制御認領とブロック) を参照してください。

### 返信機能

#### 基本返信
- `reply(content, method="Text", at_sender=False, quote=False, at_users=None, reply_to=None, at_all=False, via=None, **kwargs)` - 一般的な返信メソッド
  - `content`: 送信内容（テキスト、URLなど）
  - `method`: 送信方法、デフォルトは "Text"、"Image"/"Voice"/"Video"/"File" などから選択可能
  - `at_sender`: 送信者を@するかどうか（自動的に user_id を抽出）
  - `quote`: 現在のメッセージを引用して返信するかどうか（自動的に message_id を抽出）
  - `at_users`: @するユーザーのリスト、例：`["user1", "user2"]`
  - `reply_to`: 手動で指定する返信メッセージID
  - `at_all`: 全員を@するかどうか
  - `**kwargs`: 余分なパラメータ（例：Mentionメソッドの user_id）

- `reply_ob12(message)` - OneBot12メッセージセグメントを使って返信
  - `message`: OneBot12メッセージセグメントのリストまたは辞書、MessageBuilderを使って構築可能

#### プラットフォーム能力の確認
- `supports(method)` - 現在のプラットフォームが特定の送信方法（例：`"Image"`、`"Voice"`）をサポートしているか確認し、`bool`を返す
- `available_methods()` - 現在のプラットフォームで利用可能なすべての送信方法をリストで返す

#### 転送機能

> **注意**: 転送機能はアダプターの Send DSL によって実装される必要がある。Eventラッパークラス自体は直接的な転送メソッドを提供しない。

```python
# メッセージをグループに転送
adapter = sdk.adapter.get(event.get_platform())
target_id = event.get_group_id()  # または他のグループIDを指定
await adapter.Send.To("group", target_id).Text(event.get_text())
```

> **多アカウント展開**: イベント処理のチェーン内での送信には、**明示的にアカウントを指定する必要はない**——フレームワークはイベント配信エントリポイントで、イベントをトリガーしたアカウント識別子を呼び出しコンテキストに注入し、`Send` / `Api` / `Request` チェーンで明示的に指定されていない場合、自動的にイベントをトリガーしたアカウントにバインドされる（明示的な `Using()` は常に優先；タイマーやイベントコンテキストのない場面ではデフォルトアカウントを使用）。つまり、上記の転送は「このイベントを受け取ったアカウント」から行われ、追加のコードは不要。

#### 複数アカウントでの重複受領

複数のアカウントが同じグループにいる場合、同じ物理メッセージが複数のアカウントごとに1回ずつ受信される可能性がある。フレームワークは `ErisPulse.framework.cross_account_policy` で処理する（デフォルトは `off` で関連付けない）：

- `mark`: 後続のコピーは通常配信されるが、イベントの最上層に `multi_receipt` フィールド（`{"event_id": 最初の受領イベントid, "self_id": 最初の受領アカウント}`）が注入される——モジュールはこのフィールドを読み取り、応答をスキップするかどうかを独自に決定
- `drop`: コピーは配信エントリポイントで直接破棄され、モジュールは感覚しない
- **@メンション優遇**: 送信先が本アカウントのアイデンティティ（`self.user_id` / `self.account_id`）に一致するコピーは関連付け対象外（`multi_receipt` に注入されず、`drop` されない）——@されたアカウントのモジュール（`on_at_message` 駆動）は常に自分のイベントを受け取ることができる
- **セッションアカウントバインディング**: `ErisPulse.framework.session_accounts` はセッションを正確に1つの所属アカウントにバインディングできる（バインディングされたセッションは所属アカウントのみ配信され、他のアカウントのコピーは破棄される；独立して戦略が有効、@メンション優遇も同様に保持される）

> 設定形式、接頭辞キーの書き方、3層の重複除去の役割分担については、[アダプターのコアコンセプト](../adapters/core-concepts.md) と [設定ファイルの説明](../../user-guide/configuration.md) を参照してください。

### 返信待ち機能

- `wait_reply(prompt=None, timeout=60.0, callback=None, validator=None, method="Text", pattern=None, regex=None)` - ユーザーの返信を待つ
  - `prompt`: プロンプトメッセージ、提供された場合ユーザーに送信される
  - `timeout`: 待機のタイムアウト時間（秒）、デフォルトは60秒
  - `callback`: 返信を受け取ったときに実行されるコールバック関数
  - `validator`: 返信が有効かどうかを検証する関数
  - `method`: プロンプトメッセージを送信する方法、デフォルトは "Text"、"Image"/"Markdown" など非テキスト形式もサポート
  - `pattern`: glob 通配符（`*` / `?` / `[seq]`）、返信テキストが一致する必要があり、一致しない場合は待機を続ける
  - `regex`: 正規表現、返信テキストが一致する必要がある（`pattern` と `regex` のどちらか一方を選択）、一致しない場合は待機を続ける
  - ユーザーの返信の Event オブジェクトを返す、タイムアウト時は None を返す

#### インタラクティブメソッド

- `confirm(prompt=None, timeout=60.0, yes_words=None, no_words=None, method="Text", hint=False)` - 確認対話
  - `True`（確認）/ `False`（否定）/ `None`（タイムアウト）を返す
  - 内部的に中英確認語を自動認識し、独自の語集をカスタマイズ可能
  - `method`: 送信方法、デフォルトは "Text"、"Image"/"Markdown" など非テキスト形式もサポート
  - `hint`: プロンプトの末尾に自動的に確認語のヒント（例："（はい/いいえ）"）を追加するかどうか、デフォルトは False

- `choose(prompt, options, timeout=60.0, method="Text", options_format="auto", merge_prompt=False, placeholder="{options}")` - 選択メニュー
  - `options`: 選択肢のテキストリスト
  - 選択肢のインデックス（0ベース）を返す、タイムアウト時は `None` を返す
  - `method`: 送信方法、デフォルトは "Text"、テキスト系メソッド (Text/Markdown/md/Html/h5) はデフォルトで選択肢を末尾に結合
  - `options_format`: 選択肢のフォーマット（デフォルト: "auto"、method に応じて自動選択）
    - `"auto"`: Markdown→箇条書き（`- 1.選択肢`）、Html→順序付きリスト（`<ol>`）、その他→純粋なテキストリスト
    - `"list"`: 各行1つずつ、例：``1. 選択肢A\n2. 選択肢B``
    - `"inline"`: 1行に表示、例：``1.A | 2.B``
    - `"md"`: Markdown 箇条書き
    - `"html"`: Html 順序付きリスト
    - `callable`: 自定義関数、``list[str]`` を受け取り ``str`` を返す
  - `merge_prompt`: 強制的に1つのメッセージとして送信するかどうか、デフォルトは False
    - `False`（デフォルト）: テキスト系メソッドは自動的に結合；非テキスト系メソッドはまず prompt を送信し、次に Text の選択肢を送信
    - `True`: どんな method でも1つのメッセージに結合し、ユーザーが指定した method で送信
  - `placeholder`: 選択肢を挿入するプレースホルダ、デフォルトは `{options}`；prompt にこのマーカーが含まれる位置に選択肢テキストを置換し、空文字列に設定すると常に末尾に追加

- `collect(fields, timeout_per_field=60.0)` - フォーム収集
  - `fields`: フィールドのリスト、各項目には `key`、`prompt`、オプションの `validator`、オプションの `method` が含まれる
  - `{key: value}` の辞書を返す、いずれかのフィールドがタイムアウトした場合は `None` を返す
  - 各 field は `method` キーで送信方法を指定可能、例：画像を収集する場合 `{"key": "avatar", "prompt": "プロフィール画像を送信してください", "method": "Image"}`
  - 各 field はオプションの `options` キー（リスト）を提供し、該当するフィールドは選択式（自動的に choose ロジックを呼び出す）
  - 各 field はオプションの `options_format`、`merge_prompt`、`placeholder` キーを制御し、選択肢のフォーマット、メッセージの結合動作、プレースホルダを制御

- `wait_for(event_type="message", condition=None, timeout=60.0)` - 任意のイベントを待つ
  - `condition`: フィルタリング関数、`True` を返した場合に一致
  - 一致する Event オブジェクトを返す、タイムアウト時は `None` を返す

- `conversation(timeout=60.0)` - マルチホップ対話コンテキストを作成
  - `Conversation` オブジェクトを返し、`say()`/`wait()`/`confirm()`/`choose()`/`collect()`/`stop()` をサポート
  - `is_active` 属性は対話がアクティブかどうかを示す

#### インタラクティブメソッドの例

**confirm() - 確認対話：**

```python
from ErisPulse.Core.Event import Event
@command("delete", help="データを削除")
async def delete_handler(event: Event):
    if await event.confirm("すべてのデータを削除してもよろしいですか？"):
        sdk.storage.delete("all_data")
        await event.reply("データが削除されました")
    else:
        await event.reply("キャンセルしました")
```

**confirm() - プロンプト付き：**

```python
# hint=True はプロンプトの末尾に "（はい/いいえ）" を追加
if await event.confirm("続行してもよろしいですか？", hint=True):
    await event.reply("続行しました")
# ユーザーが見るのは：続行してもよろしいですか？（はい/いいえ）
```

**choose() - 選択メニュー：**

```python
from ErisPulse.Core.Event import Event
@command("color", help="色を選択")
async def color_handler(event: Event):
    choice = await event.choose("色を選択してください：", ["赤", "緑", "青"])
    if choice is not None:
        colors = ["赤", "緑", "青"]
        await event.reply(f"選択しました：{colors[choice]}")
```

**choose() - 選択肢のフォーマットとメッセージの結合：**

```python
# inline 形式：選択肢を1行に表示
choice = await event.choose("選択してください：", ["A", "B", "C"], options_format="inline")
# 出力：1.A | 2.B | 3.C

# 自定義フォーマット
choice = await event.choose("選択してください：", ["猫", "犬"],
    options_format=lambda opts: " / ".join(opts))
# 出力：猫 / 犬

# options_format="auto"（デフォルト）：method に応じて内蔵スタイルを自動選択
# Markdown → 箇条書き
choice = await event.choose(
    "## 選択してください", ["猫", "犬"],
    method="Markdown",  # auto は md リストを自動識別
)
# 出力：
# ## 選択してください
# - 1. 猫
# - 2. 犬

# Html → 順序付きリスト
choice = await event.choose(
    "<h2>選択してください</h2>", ["猫", "犬"],
    method="Html", merge_prompt=True,  # auto は html リストを自動識別
)
# 出力：
# <h2>選択してください</h2>
# <ol><li>1. 猫</li><li>2. 犬</li></ol>

# 合併モード + プレースホルダ
choice = await event.choose(
    "## 選択してください\n{options}\n番号を返信してください",
    ["猫", "犬"],
    method="Markdown", merge_prompt=True,
)

# 自定義プレースホルダ
choice = await event.choose(
    "選択してください: [choices]",
    ["猫", "犬"],
    placeholder="[choices]",
)
```

**collect() - フォーム収集：**

```python
from ErisPulse.Core.Event import Event
@command("register", help="登録")
async def register_handler(event: Event):
    data = await event.collect([
        {"key": "name", "prompt": "お名前を入力してください："},
        {"key": "age", "prompt": "年齢を入力してください：",
         "validator": lambda e: e.get_text().isdigit()},
    ])
    if data:
        await event.reply(f"登録が完了しました！{data['name']}、{data['age']}歳")
```

**非 Text メソッドの reply：**

```python
await event.reply("http://example.com/img.jpg", method="Image")
await event.reply("http://example.com/audio.mp3", method="Voice")

from ErisPulse.Core.Event import MessageBuilder
segments = MessageBuilder.text("この画像を見てください：").image("http://example.com/img.jpg").build()
await event.reply_ob12(segments)
```

> 完全な Conversation マルチホップ対話の使い方は [Conversation マルチホップ対話](../../advanced/conversation.md) を参照してください。

### コマンド情報

#### コマンドの基礎
- `get_command_name()` - コマンド名を取得
- `get_command_args()` - コマンド引数のリストを取得
- `get_command_raw()` - コマンドの元のテキストを取得
- `get_command_info()` - 完全なコマンド情報の辞書を取得
- `is_command()` - コマンドかどうか

### 元データ

- `get_raw()` - プラットフォームの元のイベントデータを取得
- `get_raw_type()` - プラットフォームの元のイベントタイプを取得

### プラットフォーム拡張メソッド

アダプターは Eventラッパークラスにプラットフォーム固有のメソッドを登録できる。メソッドは対応するプラットフォームの Event インスタンスでのみ利用可能で、他のプラットフォームでアクセスすると `AttributeError` がスローされる。

プラットフォームメソッドは `Event.__getattribute__` によって、組み込みメソッドよりも優先的に有効になるため、`confirm`、`choose`、`collect`、`wait_reply` などの組み込みインタラクティブメソッドを覆い、プラットフォームの特色実装（例：ボタン、カードなど）を提供できる。組み込み実装は覆い方用に `_builtin_*` 関数としてエクスポートされている。

```python
# メールイベント - メールメソッドのみ
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ "Hello" を返す
event.get_chat_type()    # ❌ AttributeError

# Telegram イベント - Telegram メソッドのみ
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ "private" を返す
event.get_subject()      # ❌ AttributeError

# 組み込みメソッドは常に利用可能
event.get_text()         # ✅ どのプラットフォームでも
event.reply("hi")        # ✅ どのプラットフォームでも
```

### 登録されたメソッドの照会

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("email")
# ["get_subject", "get_from", ...]
```

### `hasattr` と `dir` のサポート

```python
hasattr(event, "get_subject")   # platform="email" のみで True を返す
"get_subject" in dir(event)     # 同上
```

### 跨プラットフォーム拡張（ワイルドカード）

`register_event_method` と `register_event_mixin` は `"*"` をプラットフォーム名として渡すことで、登録されたメソッドを**すべてのプラットフォーム**の Event インスタンスで利用可能にする。AI対話、コンテキスト管理など、跨プラットフォームで再利用可能な機能に適している。

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    # self は Event インスタンス、イベントデータや組み込みメソッドにアクセス可能
    await self.reply(f"AI: {prompt}")
```

登録後、どのプラットフォームのイベントハンドラでも `event.ai_chat(...)` を呼び出すことができる。

メソッドの優先順位（高い順）：プラットフォーム固有のメソッド → ワイルドカードメソッド → 組み込みメソッド → 辞書キーのアクセス。

> アダプター開発者が拡張メソッドを登録する方法については、[イベントシステム API - 跨プラットフォーム拡張（ワイルドカード）](../../api-reference/event-system.md#跨プラatform拡張ワイルドカード) を参照してください。

## 関連ドキュメント

### モジュール開発パスの続き

- [モジュール開発入門](getting-started.md) - 最初のモジュールを作成する
- [モジュールベストプラクティス](best-practices.md) - 高品質なモジュールを開発する

### 対話機能を深める

- [Conversation マルチターン対話](../../advanced/conversation.md) - `wait_reply` の上位に位置する完全なセッションエンジン（収集、検証、分岐ジャンプ）