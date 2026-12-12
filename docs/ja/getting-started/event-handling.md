# イベント処理入門

> [!TIP]
> **読むタイミングは**：ロボットにメッセージ、コマンド、通知、リクエストへの反応をさせたい場合、または返信待ち/複数段階対話、コマンドがなぜトリガーされないかを調査したい場合に読む。フレームワークの設計を知りたいだけなら、[基本概念](basic-concepts.md)を読めば十分です；不要なら飛ばしてください。

イベントハンドラは、ロボットがユーザーのメッセージを理解して反応する場所です。このページでは、5種類のイベントに分けて、コピーして使える書き方を紹介し、パラメータ解析、権限、リクエスト制限、複数段階対話といった実践的なシナリオもカバーします。

## イベントタイプ概要

ErisPulse は以下のイベントタイプをサポートしています：

| イベントタイプ | 説明 | 適用シーン |
|---------|------|---------|
| メッセージイベント | ユーザーが送信するすべてのメッセージ | チャットロボット、コンテンツフィルタ |
| コマンドイベント | コマンドプレフィックスで始まるメッセージ | コマンド処理、機能の入口 |
| 通知イベント | システム通知（友達追加、グループメンバー変更など） | メッセージの歓迎、ステータス通知 |
| リクエストイベント | ユーザーのリクエスト（友達リクエスト、グループ招待） | リクエストの自動処理 |
| メタイベント | システムイベント（接続、ハートビート） | 接続監視、ステータスチェック |

> 各タイプには、`notice.on_notice()` / `request.on_request()` / `meta.on_meta()` などの汎用レジスタがあります。
> （全イベントを受信）；細分化されたデコレータ（`on_group_increase` など）は、対応するサブタイプのみをサブスクライブし、細分化されたデコレータを優先して使用してください。

## メッセージイベント処理

> **強く推奨**：イベントハンドラの `event` パラメータに `Event` クラスの型注釈を追加してください。実行時には型注釈がなくても実行できます（フレームワークがイベントインスタンスを渡します）；型注釈は IDE の補完と静的チェックに役立ちます。また、**モジュール/アダプタ独自のメソッド**の補完を得るには、プロジェクトのルートディレクトリで `epsdk types` を実行して、型のスタブを生成してください（[IDE補完](../getting-started/ide-completion.md)を参照）。

### 全メッセージを監視

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"受信した {user_id} のメッセージ: {text}")
```

### プライベートメッセージを監視

```python
from ErisPulse.Core.Event import Event
@message.on_private_message()
async def private_handler(event: Event):
    user_id = event.get_user_id()
    await event.reply(f"こんにちは、{user_id}！これはプライベートメッセージです。")
```

### グループメッセージを監視

```python
from ErisPulse.Core.Event import Event
@message.on_group_message()
async def group_handler(event: Event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"グループ {group_id} で {user_id} がメッセージを送信しました")
```

### @メッセージを監視

```python
from ErisPulse.Core.Event import Event
@message.on_at_message()
async def at_handler(event: Event):
    # @されたユーザーのリストを取得
    mentions = event.get_mentions()
    await event.reply(f"あなたは以下のユーザーを@しました: {mentions}")
```

### ワイルドカードと正規表現による監視

`on_message` / `on_private_message` / `on_group_message` /
`on_at_message` の4つのメッセージデコレータは、`pattern`（globワイルドカード）と `regex`（正規表現）をサポートし、一致しないメッセージは**トリガーされません**：

```python
from ErisPulse.Core.Event import Event
# globワイルドカード：* 任意の文字列、? 1文字、[seq] 文字集合
@message.on_message(pattern="签到*")
async def signin_handler(event: Event):
    await event.reply("签到成功")

# 正規表現：金額をマッチ
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"受信した金額：{event.get_text()}")

# pattern と regex が両方指定された場合 → 両方ともマッチする必要がある
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` でもこの2つのパラメータをサポートします（[返信待ち機能](../developer-guide/modules/event-wrapper.md#返信待ち機能)を参照）。

## コマンドイベント処理

### 基本コマンド

```python
from ErisPulse.Core.Event import command

@command("help", help="ヘルプ情報を表示")
async def help_handler(event):
    help_text = """
利用可能なコマンド：
/help - ヘルプを表示
/ping - 接続をテスト
/info - 情報を確認
    """
    await event.reply(help_text)
```

### コマンドのエイリアス

```python
@command(["help", "h"], aliases=["help", "h"], help="ヘルプ情報を表示")
async def help_handler(event):
    await event.reply("ヘルプ情報...")
```

ユーザーは以下のいずれかの方法で呼び出すことができます：
- `/help`
- `/h`
- `/help`

### コマンドパラメータ

```python
@command("echo", help="メッセージを繰り返す")
async def echo_handler(event):
    # コマンドパラメータを取得
    args = event.get_command_args()
    
    if not args:
        await event.reply("繰り返したいメッセージを入力してください")
    else:
        await event.reply(f"あなたが言った: {' '.join(args)}")
```

パラメータは、コマンド名が大文字小文字を区別しないように設定されても、ユーザーの入力をそのまま保持します（大文字小文字の正規化はコマンド名のマッチにのみ影響します）。

### 宣言的なパラメータとオプション（args= / options=）

手動でパラメータを解析するには、自分で型変換とエラーメッセージの表示を処理する必要があります。`args=` / `options=` を宣言した後、フレームワークは権限チェックが通った後にコマンドパラメータを自動的に解析し、**名前でハンドラに注入**します。ユーザーの入力が間違っている場合、自動的にローカライズされたエラーメッセージと使い方を表示し、エラーでクラッシュすることはありません。`/help <コマンド>` は自動的に使い方を表示します：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="サイコロを振る",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"{count}回 {sides}面サイコロを振って、合計点数：{total}")
```

`args=` の位置パラメータの構文：`<count:int>` は必須、`[sides:int=6]` はオプション（デフォルト値あり）。サポートされる型：

| 型 | サンプル入力 | 説明 |
|------|---------|------|
| `str` | `hello` | 文本（デフォルト型） |
| `int` / `float` | `3` / `0.5` | 数値 |
| `bool` | `是` / `yes` / `はい` / `да` / `true` / `no` / `取消` | ブール値、対話確認（`Event.confirm()`）の確認語リストを再利用 |
| `literal` | `<mode:literal=fast|slow>` | 列挙、指定された値のみを許可；オプション形式ではデフォルト値を最初に取ります |
| `duration` | `90s`、`1h30m`、`1d` | 時間、秒に変換されたfloat |
| `rest` | `<text:rest>` | 残りの全テキスト（最後に位置する必要があります） |

`options=` は辞書形式で宣言します：キーはハンドラのパラメータ名、値はフラグ形式（複数の別名は `/` で区切ります）。
注釈が `bool` のパラメータはブールフラグ（存在すれば `True`）です；それ以外（デフォルトは `str`）は値付きオプションで、`--label hello` と `--label=hello` の両方の値をサポートし、型はハンドラの注釈に従います。
オプションは最初に認識され、残りのトークンは `args=` で解析されます（`rest` はオプションを除外した後の残りのテキストをカバーします）。

**動作の要点**：

- 権限チェックはパラメータ解析より前に行われます——権限のないユーザーはトリガーされません
- 解析失敗（型が合わない / パラメータが足りない / パラメータが多すぎる / 未知のオプション）は自動的にローカライズされたエラーメッセージと使い方を表示し、コマンドは認識され続けます
- 宣言されたパラメータ名はハンドラの署名に存在しなければなりません、そうでなければ登録時に `ValueError` が発生します
- `args=` / `options=` を宣言しないコマンドは動作が完全に変わりません（後方互換性）

### コマンドの管理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手動でクールダウンの計時、リクエスト制限、使用量の制限、廃止のメッセージを宣言で置き換えることができます。これらは任意に組み合わせることができます。

**クールダウン**——時長の構文は `args=` の `duration` 型と同じです（例：`"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今日の签到は済みです")
async def daily_handler(event):
    await event.reply("签到成功！")
```

**リクエスト制限**——スライディングウィンドウの宣言 `"回数/時間"`（例：`"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("検索結果")
```

**使用量制限**——期間内の総回数の上限（例：`"100/day"`、`"10/hour"`、`"500/30d"`）、上限を超えた場合は実行を拒否します：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日の翻訳回数は上限に達しました")
async def translate_handler(event):
    ...
```

クールダウン / リクエスト制限とは異なり、使用量制限は**永続化されたストレージ**にカウントされます（KVキー `erispulse.usage.<key>`、再起動しても失われません）：
ストレージが利用できない場合は、メモリ内カウントに自動的に戻り、警告を出します（この場合、使用量制限は再起動時にリセットされます）。カウントは使用量制限の期間が切り替わるたびにリセットされ、モジュールがアンロードされたときにクリアされます。

**廃止**——呼び出されたときに自動的に廃止の文案を返し、`deprecated_reject=True` で実行を拒否します：

```python
@command("oldcmd", deprecated="新しいコマンド /newcmd を使用してください", deprecated_reject=True)
async def old_handler(event): ...
```

キーの粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（デフォルト、同一ユーザーが共有）、
`"session"`（同一セッションが共有、同じグループのように）、`"global"`（すべてのユーザー、すべてのセッションが共有）。

**動作の要点**：

- クールダウン / リクエスト制限 / 使用量制限がヒットした場合、**静かに破棄**されます（作用域に応じて静かに）；`cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` を宣言した場合、ヒットするとその文案を返します
- コマンドがヒットした場合、すべての権限チェックとパラメータ解析が完了した後に実行前に判定されます：権限のないユーザーはトリガーされません、パラメータが間違っていても消費されません
- クールダウンとリクエスト制限を同時に宣言した場合、クールダウンが先に判定されます（クールダウンがヒットした場合、リクエスト制限のウィンドウを占めません）；使用量制限はクールダウン/リクエスト制限の判定後に判定されます
- `deprecated=` はデフォルトで文案を返した後に**実行を続けます**；`deprecated_reject=True` で実行を拒否します（`command.executed` フックは `success=False, error="deprecated"` と記録されます）
- `/help` のリストと単一のコマンドのヘルプは自動的に廃止マークと文案を表示します
- クールダウンとリクエスト制限の状態はプロセス内メモリに保持され、モジュールがアンロードされたときに自動的にクリアされます；プロセス間共有 / 再起動時の永続化は対象外です（**使用量制限のカウントを除く**——ストレージに永続化されます、上記を参照）
- 登録時に宣言を検証します（fail-fast）：構文が不正、キーの粒度がホワイトリストの値でない、replyが主宣言と併用されていない場合は `ValueError` を投げます

### ハンドラのリクエスト制限（throttle=）とデバウンス（debounce=）

メッセージハンドラのスパム防止宣言——同じキーのイベントは、間隔内に1件だけ処理され、その他のイベントは静かに破棄されます：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

デバウンスとリクエスト制限は互いに補完します：**ウィンドウ内では最後の1件のみ実行され、以前の待機中のタスクは自動的にキャンセルされます**（検索のインテリジェント補完のようなシーンに適しています）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
はすべてサポートしています；`throttle_key=` / `debounce_key=` はコマンド管理と同じキー粒度
（user / session / global）で、時長の構文は `duration` と同じです。リクエスト制限と `pattern=` /
`regex=` などの既存の条件は重複して有効になります（すべて満たさないとトリガーされません）；間隔内に破棄されたイベントは TRACE ログに記録されます；
宣言は登録時に検証されます；`throttle=` と `debounce=` は意味的に排他的です（両方宣言すると `ValueError` を投げます）。

> **デバウンスは途中で中断されません**：まだ待機ウィンドウを越えていない待機中のタスクはキャンセルされます；すでに越えていて実行中のハンドラは新しいイベントによってキャンセルされません（awaitポイントで部分的な副作用が発生しないように）。

### 依存注入（Depends）

共通の依存（データベースセッション、設定の読み取りなど）は依存関数として抽出でき、ハンドラは
`Depends(依存関数)` をデフォルト値として宣言し、フレームワークはイベントのコンテキストオブジェクトを使って依存関数を自動的に呼び出し、名前で注入します：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

デフォルトで**リクエストレベルのキャッシュ**が有効です：1回のイベント配信内では、同じ依存関数は1回だけ解析され、すべての注入ポイントで結果を共有します（`get_db` は1回のイベント中で1回だけデータベースセッションを作成します）；リクエスト間では自動的に再利用されません。`Depends(get_db, use_cache=False)` を使って、個々の依存のキャッシュを無効にすることもできます。

フレームワークのすべての注入ポイントをカバーします——コマンドハンドラ、イベントハンドラ（`message.on_message()` など）、ライフサイクルフック（`sdk.lifecycle.on`）、SSEルートハンドラ。依存関数の最初の引数は注入ポイントのコンテキストオブジェクト（イベントの場合は `Event`、ライフサイクルの場合は `data`、ルートの場合は `HttpRequest` / `SseEmitter`）です；同期と非同期の依存関数を宣言できます。

**他のモジュールのサービスを宣言する**（構文糖）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(モジュール名, メソッド名, *固定パラメータ)` は、依存関数内で `sdk.module.call(...)` を呼ぶのと同じです。モジュールのインスタンス化（`__init__`）はカバーの対象外です；インスタンス化時にはコンテキストオブジェクトがありません；FastAPIがホストするHTTPルートはFastAPIの元の `fastapi.Depends` を使用してください。

**動作の要点**：

- 登録時に宣言を検証します（fail-fast）：依存が呼び出せない、または `args=` / `options=` パラメータと重複している場合、`ValueError` を投げます
- 依存関数が投げた例外とハンドラ自身が投げた例外は、同じ口径で処理されます（コマンドは自動的にエラーを返します）
- `Depends` を宣言しないハンドラはゼロオーバーヘッドです（配分時にリフレクションがありません）
- ライフサイクルフックは `lifecycle.emit_sync` によってトリガーされ、非同期依存（`Depends.module` を含む）が宣言されている場合、フックはイベントループ上で全体的にスケジュールされ、`emit_sync` が返る時点で実行が完了しているとは保証されません；同期エントリ `sdk.module.disable()` が呼び出した `on_unload` は同期依存を使用する必要があります
- FastAPIがホストするHTTPルートはFastAPIの元の `fastapi.Depends` を使用してください

### コマンドグループ

```python
@command("admin.reload", group="admin", help="モジュールを再読み込み")
async def reload_handler(event):
    await event.reply("モジュールを再読み込みしました")

@command("admin.stop", group="admin", help="ロボットを停止")
async def stop_handler(event):
    await event.reply("ロボットを停止しました")
```

`group` パラメータはヘルプリストの分類にのみ使用されます；上記の例の `admin.reload` は**全体のコマンド名**です（ドットは命名スタイルで、ユーザーは `/admin.reload` と入力する必要があります）。

### サブコマンド

コマンド名は**スペースで区切られた複数トークン形式**をサポートし、`/admin add`、`/admin user ban` のようなサブコマンドを実現できます：

```python
@command("admin", help="管理コマンド")
async def admin_handler(event):
    await event.reply("使い方：/admin add | /admin remove")

@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"管理者を追加しました: {target}")

@command("admin remove", aliases=["a remove"], help="管理者を削除")
async def admin_remove_handler(event):
    await event.reply("管理者を削除しました")
```

マッチングルール（**最長前方一致**）：

- `/admin add x` は `admin add` に優先的にマッチし、`event.get_command_args()` は `["x"]`（サブコマンド名の後の引数）を返します
- `admin` だけが登録されている場合、`/admin add x` は `admin` にマッチし、`get_command_args()` は `["add", "x"]` を返します（歴史的な動作は変わりません）
- 別名は複数トークン形式（例：`a remove`）もサポートし、単一トークンの別名（例：`a`）もサブコマンドに指定できます
- 親子コマンドが同時に登録されている場合、未登録のサブコマンドの入力（例：`/admin list x`）は親コマンドに降格します

**権限継承**：サブコマンドに `permission` を宣言していない場合、親コマンドの直近で権限を宣言した祖先コマンドを自動的に継承します——`/admin` を保護すれば、その下のすべてのサブコマンドも自動的に保護されます；サブコマンド自身が宣言した権限が優先されます：

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="管理コマンド")
async def admin_handler(event):
    ...

# permission の再宣言は不要、自動的に is_admin を継承
@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    ...
```

注意：`master=True` と `hidden` **は継承されません**、必要時はサブコマンドで個別に宣言してください；ユーザーの ACL（ホワイトリスト/ブラックリスト）はコマンド名全体でマッチし、glob ルールはサブコマンド全体をカバーできます。

`/help` のコマンド一覧では、サブコマンドは表示可能な親コマンドの下にインデントして表示されます（`admin` → `admin add` は1段階インデント、`admin user` → `admin user ban` は2段階インデント）。

### コマンドの権限とアクセス制御

コマンドの権限は3層に分かれ、上から下へ順に判定されます（**上層が拒否された場合、下層は見られません**）：

```python
# ① コマンドの権限 ACL（ユーザー側の設定）：コマンドのユーザーのホワイトリスト/ブラックリスト、拒否時は「権限不足」を返す
# ② master=True —— フレームワークのオーナーのみ実行可能（フレームワークが自動的にチェックし、拒否時は「権限不足」を返す）
@command("restart", master=True, help="モジュールを再起動")
async def restart_handler(event):
    await event.reply("モジュールを再起動しました")

# ③ permission=呼び出し関数 —— コマンド自身の制御ロジック（Trueを返す場合に実行）
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="管理パネル")
async def panel_handler(event):
    await event.reply("管理パネルへようこそ")
```

**コマンドのユーザー ACL**（`ErisPulse.event.command.acl`）：ユーザーは任意のコマンドにユーザーのホワイトリスト/ブラックリストを設定でき、コマンド名は正確または glob モード（例：`"roll*"`）でサポートされ、拒否時は「権限不足」を返します：

```toml
# config.toml —— 123456 だけ restart を実行可能；666 は一律拒否
[ErisPulse.event.command.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

判定順序：`deny` がヒット → 拒否；`allow` が空でないかつヒットしない → 拒否；ACL が設定されていない場合は
`event.command.default_allow`（`false` = シャープモード、ACL がない場合は拒否；`true` の場合はデフォルトで開く
`master=True` / `permission`）に従います。実行時 API（コマンド名は glob に対応）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 允許リスト
command.deny_user("restart", "onebot11", "666")       # 拒絶リスト
command.remove_acl("restart")                          # ホワイトリスト/ブラックリストを削除
command.get_acl("restart")                             # 現在のリストを取得
```

> コマンドハンドラはイベントパッケージからインポートされます：`from ErisPulse.Core.Event import command`；
> SDK イベントパッケージからもアクセスできます：`sdk.Event.command`（これらは同一のシングルトンです）。
> モジュール内で通常はコマンドデコレータと一緒にインポートされます（`from ErisPulse.Core.Event import command`）。

コマンド間 / ユーザー間の**イベントレベル**のアクセス制御（ある人 / あるグループ / ある Bot のメッセージを受け取るかどうか）
は作用域**アイデンティティ次元**（`scope.identity`）を通じて行います；**モジュールレベル**の可用性（どのモジュールが使えるか）
は作用域**モジュール次元**（`scope.platforms / bots / sessions`）を通じて行います。
[作用域（scope）](../advanced/scope.md)を参照してください。

> 建議：コマンド内部でビジネスロジックと連動する必要がある場合は `master=True` / `permission` を使用してください；純粋にユーザー / グループでアクセス制御を行う場合は作用域アイデンティティ次元を使用してください；モジュールの可用性を制御する場合は作用域モジュール次元を使用してください。

### コマンドの優先度

```python
# 優先度の数値が大きいほど、実行が早くなります
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("高優先度のハンドラ")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("低優先度のハンドラ")
```

### 並列イベント処理

ErisPulseのイベントシステムは**同じ優先度は並列、異なる優先度は直列**のスケジューリングモデルを採用しています：

```
イベント到着
    ↓
priority=10 組: [ハンドラC || ハンドラD] 並列 → 結果をマージ
    ↓ (中断されていない場合)
priority=0 組: [ハンドラA || ハンドラB] 並列 → 結果をマージ
    ↓
...
```

- **同じ優先度は並列**：同じ優先度の複数のハンドラは同時に実行され、処理量を向上させます
- **異なる優先度は直列**：異なる優先度のグループは順番に実行されます（数値が大きいほど先に実行）、高優先度のハンドラが先に実行されることを保証します
- **Copy-On-Write**：ハンドラが変更しない場合はコピーを作成せず、オーバーヘッドをゼロにします
- **競合処理**：同じ優先度の複数のハンドラが同じフィールドを変更した場合、最後に変更された値を使用し、警告ログを記録します
- **中断機構**：任意のハンドラが `event.done()`（デフォルト）または `event.done(claim=False)` を呼び出した後、以降の低優先度のグループをスキップします。認知とブロッキングの違いは以下の[「リンク制御：認知とブロッキング」](#リンク制御認知とブロッキング)を参照してください

```python
# 例：同じ優先度のハンドラが並列実行
@message.on_message(priority=0)
async def handler_a(event):
    # タスクAを処理
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # handler_a と並列に実行
    event['result_b'] = process_b()

# 異なる優先度は直列実行
@message.on_message(priority=10)
async def handler_c(event):
    # 最も優先度が高い、最初に実行される
    pass
```

> **並行上限**：すべてのマッチするハンドラのタスクは**即座に作成**されますが、シグナルマニュアルで**同時に実行中の数**を制限し、デフォルト上限は **64**（`ErisPulse.framework.handler_max_concurrency`、ホットアップデート可能）です。上限を超えたタスクはシグナルマニュアルで待ち、前のタスクが完了してから実行されます。イベントのバースト時にはこれが「圧力緩和弁」になります。
>
> **遅いログ**：個々のハンドラが1秒以上かかる場合、フレームワークはログにWARNINGを出力します（`handler_slow`）。`wait_reply` の待機時間は処理時間から除外され、ユーザーの返信を待つことで誤って遅いと判断されることはありません。

## 中間件: 分配前に変更または拒否

中間件はイベント分配**の前**に順序通り実行され、ファイアウォール、リクエスト制限、イベントの脱敏などの正統な実装ポイントです：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 拒否: イベントは破棄され、どのハンドラにも渡らず、出力副作用もありません
    data["checked"] = True    # 辞書を返す: イベントの負荷を変更して分配を続ける
    # Noneを返す: 放行、負荷は変更されない（歴史的な動作）
    return data
```

| 戻り値 | 行動 |
|--------|------|
| `False` | **拒否**：イベントは即座に破棄され、どのハンドラにも渡りません |
| `dict` | イベントの負荷を変更して分配を続ける |
| `None` | 放行、負荷は変更されない |

拒否した場合、フレームワークはTRACEログを出力し、`adapter.event.blocked`のライフサイクルフックをトリガーします（中間件名と完全なイベントを含む）、これは「イベントがなぜ反応しなかったか」の監査に役立ちます。

## コマンド配分決定チェーン: なぜコマンドがトリガーされないのか

メッセージコマンドは次のように処理されます: **コマンドテキスト判定（プレフィックスマッチ、その後はメンションの所属: `must_at_bot` は本アカウントへのメンションを要求、`ignore_other_mentions` はデフォルトで有効—メッセージが他のアカウントへのメンションで始まった場合、マッチしない、コマンドパラメータ内のメンションは `/ban @某人` などは影響しない）→ コマンド名/エイリアスマッチ（マッチしなかった場合はスペルチェックの提案付き）→ マッチしたら認知 → 作用域 → ユーザーACL → 主人 → 権限 → クールダウン/リクエスト制限 → 使用量制限（usage）→ 廃止（deprecated、notice/rejected）→ パラメータ解析 → 実行**（中間件はイベント層で拒否できる、上記参照）。どのステップが満たされない場合、処理は中断されます；管理がヒットした場合（クールダウン/リクエスト制限/使用量制限）は静かに破棄され、権限系の拒否はユーザーに返信され、廃止は宣言に応じて返信または拒否されます。

テスト中は `ErisPulse-Testing` の `dispatch()` はこの決定チェーンを直接返します（`DispatchTrace`、`trace.explain()` は逐行因果を出力）；本番環境では `ErisPulse.Core.Event.start_dispatch_trace()` を使って同じ記録を収集できます。trace は `must_at_bot` / メンション所属の拒否時に、アダプター変換層が mention セグメント（`user_id` を持つ）とイベント `self` フィールドを出力したかどうかを確認する必要があります——これらの欠如は[イベント変換器 - メンション所属判定のイベント契約](../developer-guide/adapters/converter.md#メンション所属判定のイベント契約)を参照してください。

また `ErisPulse.runtime` は3つのトラブルシューティング API を提供します：`explain_module(モジュール名)` は「モジュールがなぜロードされなかったか」を回答します（未登録 / ラグジュアリー読み込み / 設定で禁止 / 依存が不足 / SDK バージョンが満たさない、順に原因を示します）、`explain_event(イベント)` は「イベントがなぜ反応しなかったか」を回答します（アダプターが登録されていない / アイデンティティがブラックリスト / モジュールセッションが遮断 / コマンドがマッチしない）、`explain_trace(trace_id)` は「このメッセージが受信された後なぜ返信されなかったか」を回答します——trace-id に基づいてセッショントランスクリプトから完全な出入力時系列を集約し、返信されたか、返信されなかったか、トランスクリプトが有効でないかの結論を出します；`format_report()` を使って人間が読める結論をレンダリングします。`explain_trace` は[セッショントランスクリプト](../advanced/transcript.md)に依存し、有効でない場合は空の結果ではなく明確な結論を返します。

## 作用域フィルタ: なぜ私のモジュールがメッセージを受け取らないのか

イベントが到着した後、2つの**静かな**フィルタがあります（どちらも返信やエラーを出さない）：

1. **アイデンティティ次元**（`ErisPulse.scope.identity`）：イベントが配分エントリに到達した時点で、ユーザー > グループ > Bot > アダプターの順に判定します。
   拒否された**イベント全体**は直接破棄され、すべてのハンドラ（コマンド分発器を含む）はトリガーされません。
2. **モジュール次元**（`ErisPulse.scope`）：イベントが特定のモジュールのハンドラ/コマンドに到達した時点で、セッション > Bot > プラットフォームの順に判定します。
   **通過しなければ静かにスキップされます**。

```toml
# 例1：特定のグループのすべてのメッセージを伝播しないようにする
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：MyModuleを特定のBotからブロックする
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

この場合、特定のグループのメッセージが到着したときに、`MyModule` のコマンドとイベントハンドラは**すべてスケジュールされません**。これはバグではなく、フィルタリング機構です——「モジュールが反応しない」の原因を調査する際には、作用域のアイデンティティとモジュールのバインドを優先的に確認してください。

- フィルタリングのログは **TRACE** レベルでしか表示されません（`core.scope.identity_denied` / `core.scope.denied`）、デフォルトの INFO では痕跡が見えません
- フレームワークレベルのハンドラ（コマンド分発器 `scope_exempt=True`）は**モジュール次元**の影響を受けませんが、**アイデンティティ次元**の影響を受けます（イベント全体が破棄されているため）
- コマンド実行前に3つ目のフィルタがあります：コマンドのユーザー ACL（拒否時は「権限不足」を返す、上記参照）
- 4つ目のフィルタは**イベント上書き**（下節参照）です。

> [!NOTE]
> **作用域フィルタとイベント認知（claim）の関係**：2つの静かなフィルタはハンドラの**スケジューリング前**に発生します——フィルタされたハンドラは実行されず、認知状態に影響を与えません。イベントが認知されたかどうかは、**実行された**ハンドラ（コマンドマッチ認知、返信マッチ認知、明示的な呼び出し）によってのみ決定されます；作用域の拒否自体は認知もブロックもしません（静かにスキップされ、メッセージは配分チェーンを完了します）。

> 作用域の設定、マッチの構文、実行時の API は [作用域（scope）](../advanced/scope.md) を参照してください。

## イベント上書き: モジュールコードを変更せずに、任意のイベントタイプの動作を上書き

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

イベントハンドラは登録時に宣言されたパラメータ（`pattern` / `regex` / `master` / `hidden` など）は**開発者のデフォルト**にすぎません。
一元的な上書きシステムにより、ユーザーは**イベントタイプ**ごとに任意のモジュールの動作を上書きできます——OneBot12標準タイプ
（meta / message / notice / request）と ErisPulse 拡張タイプ（command）それぞれに固有の上書き可能なパラメータがあります：

| イベントタイプ | 上書き可能なパラメータ | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | テキストトリガー条件 + メッセージサブタイプホワイトリスト |
| `notice` | `detail_types` / `pattern` / `regex` | 通知サブタイプホワイトリスト + テキスト条件 |
| `request` | `detail_types` / `pattern` / `regex` | リクエストサブタイプホワイトリスト + テキスト条件 |
| `meta` | `detail_types` | メタイベントサブタイプホワイトリスト（connect / heartbeat など） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | コマンド実装パラメータ（ユーザーが優先） |
| `acl`（command専用） | `allow` / `deny` | コマンドユーザーホワイトリスト/ブラックリスト（コマンド名 glob で） |

```toml
# message：テキストトリガー条件を上書き（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice：特定の通知サブタイプのみを受信
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：実装パラメータを上書き（ユーザーが優先——絞り込むか、開くか）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：コマンドユーザーホワイトリスト/ブラックリスト（コマンド名 glob で）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]

# ACLのデフォルト（false = シャープモード：ACLがない場合は拒否）
acl_default_allow = true
```

実行時API（`from ErisPulse.Core.Event import overrides` または `sdk.Event.overrides`，
**タイプサブネームスペース**——各タイプ対称の `set` / `get` / `delete` 3つのセット）：

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # messageテキスト条件
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # コマンドパラメータ
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # コマンドユーザーブラックリスト

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # 開発者のデフォルトに戻す
```

- 上書き条件とハンドラコード内の条件は**同時に有効**（ANDの意味）；`command`パラメータは開発者の宣言と**深くマージ**（上書きが優先）
- `detail_types`：イベントに `detail_type` がない場合は放行（未知のイベントを誤って殺さない）
- `pattern` / `regex`：テキストのないイベント（connect / heartbeat など）は制約を受けず、直接放行
- `command`上書きのキー `master` はストレージキー `must_master` に同期；コマンドの無効化はすべて `acl` deny で行う
- **キー名のマッピング説明**：`overrides.command.set("My", "restart", master=True)` のパラメータ名
  `master` は単なる設定のエイリアスで、実際のストレージキーと `get()` が返すキー名は統一して **`must_master`**
  （`get()` は `{"must_master": true}` を返す）——実行時の判断はストレージキーを読みます、`master` キー名で読み取らないでください
- 設定は変更すると即座に有効になります（ホットアップデート）、フォーマットの検証がアラートされます（未知のパラメータ / 壊れたエントリーは無視されます）

## リンク制御: 認知とブロッキング

> [!NOTE]
> `event.done()` / `event.mark_processed()` の `claim=` / `stop=` パラメータは ErisPulse **2.7.1+** が必要です。

ErisPulse は「認知」と「ブロッキング」の2つの正交的な概念を分離し、`event.done()` で一括制御することで、コマンド処理の周囲にログ、監査、権限などの観測層を重ねるのに便利です。

**2つの概念の正確な定義**:

- **認知（claim）**：イベントがこのハンドラによって処理されたことをマークします（`_processed` に書き込みます）。コマンド分発器は認知されたイベントを見ると**重複を防ぎ**ます——同じメッセージが複数のコマンドハンドラに処理されないようにします。典型的なシナリオ：コマンドがマッチした後に認知し、コマンド分発器が介入しないようにします。
- **ブロッキング（stop）**：イベントが**より低い優先度**のハンドラに伝播しないようにします（`_propagation_stopped` に書き込みます）。低優先度のハンドラはこのイベントを見ません。典型的なシナリオ：高優先度のハンドラが完全に処理した後、低優先度のハンドラが実行されないようにしたい場合。

| `event.done(...)` | 認知 | ブロッキング | シナリオ |
|-------------------|------|--------------|----------|
| `event.done()`    | ✔    | ✔            | コマンド / ハンドラが処理完了の標準的な方法 |
| `event.done(stop=False)` | ✔    | ✘            | 認知のみ、低優先度の観測者（ログ / 統計）が見続ける |
| `event.done(claim=False)` | ✘    | ✔            | ブロッキングのみ（ファイアウォール / リクエスト制限）、認知は行わない |

`event.done(claim=, stop=)` は `event.mark_processed(claim=, stop=)` の別名であり、パラメータと動作は完全に等価です。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 認知 + ブロッキング（コマンド処理完了の標準的な方法）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 認知のみ：低優先度は実行される（ログ / 統計）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # ブロッキングのみ：低優先度は実行されないが、認知は行わない
```

### コマンドと返信の block 設定

**コマンドがマッチしたら認知**：メッセージが登録されたコマンド名（サブコマンド/エイリアス含む）にマッチすると、権限や作用域の判定結果に関わらず、認知され、デフォルトでブロッキングされます——権限で拒否されたコマンドは、低優先度のメッセージハンドラに漏れることはありません（「コマンドが拒否された後に on_message がもう一度反応する」二重反応を排除）。

ブロッキングを解除して、低優先度の観測者（ログ / 審査 / 権限）がこれらのメッセージを見られるようにするには、次のように設定します：

```toml
[ErisPulse.event.command]
block = false   # コマンドメッセージは低優先度のハンドラに流れる（認知は影響しない、重複消費されない）

[ErisPulse.event.wait_reply]
block = false   # wait_reply が消費した返信は低優先度のハンドラに流れる
```

> 注意：`block` は**ブロッキング**（stop）のみを制御し、**認知**（claim）には影響しません——マッチしたコマンドはメッセージハンドラに重複消費されることはありません；マッチしないメッセージは通常のメッセージハンドラに流れる。

## 通知イベント処理

### 友達追加

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "新朋友"
    await event.reply(f"ようこそ、{nickname}さん！")
```

### グループメンバー増加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"ようこそ、{user_id}さんがグループ {group_id} に参加しました")
```

### グループメンバー減少

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"{user_id}さんがグループ {group_id} から退出しました")
```

## リクエストイベント処理

### 友達リクエスト

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"友達リクエストを受け取りました: {user_id}, 付言: {comment}")
    
    # アダプターAPIでリクエストを処理することもできます
    # 具体的な実装は各アダプターのドキュメントを参照してください
```

### グループ招待リクエスト

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"グループ {group_id} からの招待、{user_id}さんからです")
```

## メタイベント処理

### 接続イベント

```python
from ErisPulse.Core.Event import meta

@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"{platform} プラットフォームに接続しました")

@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.warning(f"{platform} プラットフォームが切断されました")
```

### ハートビートイベント

```python
@meta.on_heartbeat()
async def heartbeat_handler(event):
    platform = event.get_platform()
    sdk.logger.debug(f"{platform} ハートビート検査")
```

### Bot 状態の照会

アダプターがメタイベントを送信すると、フレームワークは自動的にBotの状態を追跡し、いつでも照会できます：

```python
from ErisPulse import sdk

# 特定のBotがオンラインかどうかを確認
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Botはオンラインです")

# 現在オンラインのすべてのBotをリストアップ
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# 完全な状態の概要を取得
summary = sdk.adapter.get_status_summary()
```

## インタラクティブ処理

### replyメソッドを使って返信を送信

`event.reply()`メソッドは、@、返信などの機能をサポートする様々な修飾パラメータを提供します：

```python
# 簡単な返信
await event.reply("こんにちは")

# 異なるタイプのメッセージを送信
await event.reply("http://example.com/image.jpg", method="Image")  # 画像
await event.reply("http://example.com/voice.mp3", method="Voice")  # 音声

# 単一のユーザーを@する
await event.reply("こんにちは", at_users=["user123"])

# 複数のユーザーを@する
await event.reply("みんなこんにちは", at_users=["user1", "user2", "user3"])

# メッセージを返信する
await event.reply("返信の内容", reply_to="msg_id")

# 全体を@する
await event.reply("お知らせ", at_all=True)

# 組み合わせる：@ユーザー + 返信メッセージ
await event.reply("内容", at_users=["user1"], reply_to="msg_id")
```

### ユーザーの返信を待つ

```python
@command("ask", help="ユーザーに尋ねる")
async def ask_handler(event):
    await event.reply("あなたの名前を入力してください:")
    
    # 30秒のタイムアウトでユーザーの返信を待つ
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"こんにちは、{name}さん！")
    else:
        await event.reply("タイムアウトしました、再度入力してください。")
```

> [!TIP]
> **待機中にコマンドは使用可能**（2.8.3+）：コマンドプレフィックスで始まり、登録されたコマンドにマッチするメッセージ（例：`/cancel`）は、返信内容としてではなく、コマンドとして実行されます。待機は中断されず、ユーザーはいつでもキャンセル/切り替えできます。コマンド実行後も返信を続けることができます。待機中にすべてのテキストを消費したい古い動作が必要な場合：設定 `ErisPulse.event.wait_reply.cmdpass = true`、または単回 `wait_reply(cmdpass=True)`。

### バリデーション付きの待機返信

```python
@command("age", help="年齢を尋ねる")
async def age_handler(event):
    def validate_age(event_data):
        """年齢が有効かどうかを検証する"""
        try:
            age = int(event_data.get_text())
            return 0 <= age <= 150
        except ValueError:
            return False
    
    await event.reply("年齢を入力してください (0-150):")
    
    reply = await event.wait_reply(
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"あなたの年齢は {age} 歳です")
    else:
        await event.reply("入力が無効またはタイムアウトしました")
```

### コールバック付きの待機返信

```python
@command("confirm", help="確認操作")
async def confirm_handler(event):
    async def handle_confirmation(reply_event):
        text = reply_event.get_text().lower()
        
        if text in ["はい", "yes", "y"]:
            await event.reply("操作が確認されました！")
        else:
            await event.reply("操作はキャンセルされました。")
    
    await event.reply("この操作を実行しますか？(はい/いいえ)")
    
    await event.wait_reply(
        timeout=30,
        callback=handle_confirmation
    )
```

### 確認対話 (confirm)

ユーザーの確認/否定を待つ、自動的に組み込みの中英文確認語を認識：

```python
@command("confirm", help="確認操作")
async def confirm_handler(event):
    if await event.confirm("この操作を実行しますか？"):
        await event.reply("確認済み、実行中...")
    else:
        await event.reply("キャンセルされました")

# 自定義確認語
if await event.confirm("続ける？", yes_words={"go", "続ける"}, no_words={"stop", "停止"}):
    pass
```

### 選択メニュー (choose)

ユーザーは選択番号または選択項目のテキストを返信できます：

```python
@command("choose", help="選択")
async def choose_handler(event):
    choice = await event.choose(
        "色を選択してください：",
        ["赤", "緑", "青"]
    )
    
    if choice is not None:
        colors = ["赤", "緑", "青"]
        await event.reply(f"選択した色は：{colors[choice]}")
    else:
        await event.reply("タイムアウトして選択しませんでした")
```

**マージモード**：`merge_prompt=True` の場合、選択肢をプロンプトにマージし、指定された `method` で1つのメッセージとして送信します：

```python
# Markdownでマージしたプロンプト + 選択肢を送信
choice = await event.choose(
    "## 色を選択してください\n{options}\n番号を入力してください",
    ["赤", "緑", "青"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` は選択肢の挿入位置を制御します；記述しない場合はプロンプトの末尾に追加されます。
> `placeholder` パラメータでカスタムプレースホルダを指定できます（例：`placeholder="[choices]"`）。
> `options_format="auto"`（デフォルト）は method に応じて自動的にフォーマットを選択します：Markdown→箇条書き、Html→番号付きリスト、その他→テキストリスト。
> テキスト系メソッド（Text/Markdown/Htmlなど）はデフォルトで選択肢を末尾にマージします；非テキスト系メソッド（Imageなど）はデフォルトで2つのメッセージに分割します。

### フォーム収集 (collect)

複数ステップでユーザーの入力を収集します：

```python
@command("register", help="登録")
async def register_handler(event):
    data = await event.collect([
        {"key": "name", "prompt": "名前を入力してください："},
        {"key": "age", "prompt": "年齢を入力してください：", 
         "validator": lambda e: e.get_text().isdigit()},
        {"key": "email", "prompt": "メールアドレスを入力してください："}
    ])
    
    if data:
        await event.reply(f"登録完了！\n名前：{data['name']}\n年齢：{data['age']}\nメールアドレス：{data['email']}")
    else:
        await event.reply("登録がタイムアウトまたは入力が無効です")
```

### 任意イベントを待つ (wait_for)

同じユーザーに限らず、条件を満たす任意のイベントを待つ：

```python
@command("wait_member", help="新メンバーを待つ")
async def wait_member_handler(event):
    await event.reply("グループメンバーの追加を待っています...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"ようこそ、{evt.get_user_id()}さん！")
    else:
        await event.reply("タイムアウトしました")
```

### 複数段階対話 (conversation)

インタラクティブな複数段階対話コンテキストを作成します：

```python
@command("survey", help="アンケート調査")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("アンケートに参加していただきありがとうございます！")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("対話がタイムアウトしました、さようなら！")
            break
        
        text = reply.get_text()
        
        if text == "終了":
            await conv.say("さようなら！")
            break
        
        await conv.say(f"入力内容：{text}、続行するか「終了」を入力して終了")
```

### 内置確認語

ErisPulse には中英文の確認語の集合が内蔵されています：

- **確認語** (`CONFIRM_YES_WORDS`): はい、yes、y、確認、確定、ok、true、対、うん、行、同意、大丈夫、没问题...
- **否定語** (`CONFIRM_NO_WORDS`): いいえ、no、n、取消、不要、不行、cancel、false、間違い、拒否、不可以...

## イベントデータアクセス

### Eventオブジェクトの一般的なメソッド

```python
@command("info")
async def info_handler(event):
    # 基本情報
    event_id = event.get_id()
    event_time = event.get_time()
    event_type = event.get_type()
    detail_type = event.get_detail_type()
    
    # 送信者情報
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    
    # メッセージ内容
    message_segments = event.get_message()
    alt_message = event.get_alt_message()
    text = event.get_text()
    
    # グループ情報
    group_id = event.get_group_id()
    
    # ロボット情報
    self_id = event.get_self_user_id()
    self_platform = event.get_self_platform()
    
    # 原始データ
    raw_data = event.get_raw()
    raw_type = event.get_raw_type()
    
    # プラットフォーム情報
    platform = event.get_platform()
    
    # メッセージタイプ判定
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    
    # コマンド情報
    if event.is_command():
        cmd_name = event.get_command_name()
        cmd_args = event.get_command_args()
        cmd_raw = event.get_command_raw()
```

### プラットフォーム拡張メソッド

ビルトインメソッドに加えて、各プラットフォームアダプターはプラットフォーム固有のメソッドを登録し、プラットフォーム固有のデータにアクセスできるようにします。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # プラットフォームに応じて固有メソッドを呼び出す
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram固有メソッド
    elif platform == "email":
        subject = event.get_subject()           # メール固有メソッド
```

どのプラットフォームで特定のメソッドが登録されているか確認するには、プラットフォームで登録されたメソッドを取得できます：

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> 各プラットフォームで登録された固有メソッドは、対応する[プラットフォームドキュメント](../platform-guide/)を参照してください。

## イベント添付ファイルの直接取得

ユーザーが送信した画像 / 音声 / 動画 / ファイルは、メッセージセグメントを手動で解析し、file_id と URL を区別し、ダウンロードを橋渡しする必要がありません。イベントオブジェクトは3つのメソッドを提供します：

| インターフェース | 戻り値 | 解析と I/O |
|------|------|------|
| `event.files` | 原始メディアセグメント参照のリスト | 解析ゼロ、I/Oゼロ |
| `await event.get_files(type="data")` | 全ての添付アイテムのリスト | 初回解析で `ep:` リソースに落とし込み、以降はイベントインスタンスのキャッシュを共有 |
| `await event.get_file(type="data")` | 最初の添付アイテム；メディアセグメントがない場合は `None` | `get_files` とキャッシュを共有 |

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def handle_file(event: Event):
    for seg in event.files:              # 原始メディアセグメント参照、解析ゼロ、I/Oゼロ
        sdk.logger.debug(seg["type"])

    files = await event.get_files()      # 全ての添付ファイル（バイトデータ）
    for f in files:
        if "error" in f:                 # 単一セグメントの解析失敗は他の添付ファイルに影響しない
            sdk.logger.warning(f"添付ファイルの解析に失敗しました: {f['error']}")
            continue
        sdk.logger.info(f"{f['segment_type']} {f['name']}: {f['size']} バイト")

    first = await event.get_file()               # 最初の添付ファイル（添付ファイルがない場合は None）
    paths = await event.get_files(type="path")   # 全ての添付ファイルをローカルパスに落とす
    urls = await event.get_files(type="url")     # 全ての添付ファイルのプラットフォーム元 URL
```

フレームワークは message のトップレベルの `image` / `audio` / `video` / `file` メディアセグメントを収集し、各セグメントをソースに応じて解析し、フレームワークのファイルバックエンドに格納します（コンテンツアドレッシング、`sdk.file`）：

| セグメントソース | 解析方法 |
|--------|---------|
| `data.file_id` が `ep:` で始まる | フレームワークのファイルバックエンド（`sdk.file`）で解析し、アダプター間で利用可能 |
| `data.file_id` がプラットフォーム ID である | 本イベントアダプターの `adapter.Api.get_file` で解析；失敗した場合はセグメント内に含まれる http(s) ソース URL（`data.url` / `data.file`）に回退し、それでも失敗した場合は（セグメント内 URL がない場合）その項目に `error` を設定 |
| `data.file` が bytes である | 直接格納 |
| `data.file` がローカルパスである | 読み込んで格納 |
| `data.file` が URL である | フレームワークの HTTP クライアントを使ってダウンロードして格納 |

各添付ファイルは `segment_type` / `name` / `file_id`（`ep:` 規格 ID に限定）/ `source_file_id`（プラットフォームの元 ID、ない場合は空文字）/ `sha256` / `size` を持つと、`type` に応じて負荷を付与します：

| type | 付与負荷 | 説明 |
|------|---------|------|
| `data`（デフォルト） | `data`（bytes） | 添付ファイルのバイトデータ |
| `path` | `path` | フレームワークファイルバックエンドのローカルパス |
| `url` | `url` | プラットフォーム元 URL；このセグメントにプラットフォーム元 URL がない場合は `error` で記録 |
| `ref` | なし | 仅 id / 元データ / `size` / `sha256`、負荷を含まない |

解析に失敗した項目は `error`（str）で記録され、**全体がクラッシュしない**；イベントにメディアセグメントがない場合、`get_files()` は空リストを返し、`get_file()` は `None` を返します。同一イベントインスタンスの解析結果はキャッシュされ、繰り返し呼び出しで再ダウンロードされません。

`inbound_pin = true` の場合、これは「到着予取」です：イベントの生成時に実行中のイベントループがあれば、バックグラウンドで全メディアセグメントを解析し、フレームワークのファイルバックエンドに格納します；`get_files` / `get_file` は待機中の該当タスク（共有結果、再ダウンロードしない）を優先し、予取失敗したセグメントは初回消費時に再試行されます。

```toml
[ErisPulse.file]
inbound_pin = true   # 入力メディアの到着予取：イベント生成時にバックグラウンドで解析し、格納し、ep: file_id を発行
```

> ファイルバックエンドのクォータ / TTL / ディレクトリの設定は [設定ガイド](../user-guide/configuration.md) を参照してください。

## イベント処理のベストプラクティス

### 1. エラーハンドリング

```python
@command("process")
async def process_handler(event):
    try:
        # ビジネスロジック
        result = await do_some_work()
        await event.reply(f"結果: {result}")
    except ValueError as e:
        # 予期されたビジネスエラー
        await event.reply(f"パラメータエラー: {e}")
    except Exception as e:
        # 予期されないエラー
        sdk.logger.error(f"処理失敗: {e}")
        await event.reply("処理失敗、後で再試行してください")
```

### 2. ログ記録

```python
@message.on_message()
async def message_handler(event):
    user_id = event.get_user_id()
    text = event.get_text()
    
    sdk.logger.info(f"メッセージ処理: {user_id} - {text}")
    
    # モジュール独自のログを使用
    from ErisPulse import sdk
    logger = sdk.logger.get_child("MyHandler")
    logger.debug(f"詳細なデバッグ情報")
```

### 3. 条件処理

```python
@message.on_message(priority=0)
async def conditional_handler(event):
    """条件処理 - ハンドラ内部で判断"""
    # 特定のユーザーのメッセージだけを処理
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # 特定のキーワードを含むメッセージだけを処理
    if "キーワード" not in event.get_text():
        return
    
    await event.reply("条件が満たされました、メッセージを処理します")
```

## 次に進む

- **イベントオブジェクト自体を操作したい**：[Eventラッパークラスの詳細](../developer-guide/modules/event-wrapper.md)を参照し、Eventの全メソッドの権威あるリファレンスを確認してください。
- **より複雑なメッセージを送信したい**：[プラットフォーム特性ガイド](../platform-guide/README.md)でSendDSLチェーン送信、送信ルール、バッチ構築の詳細を確認してください；[一般的なタスクの例](common-tasks.md)にはリトライ / タイムアウト / バッチの既成コードがあります。
- **機能を書いたら設定とデプロイが必要**：[ユーザー使用ガイド](../user-guide/)に進み、設定ファイルとCLI管理を確認してください。