# イベント処理入門

> [!TIP]
> **この記事を読むべきタイミング**：ロボットにメッセージ、コマンド、通知、リクエストに反応させたい、または応答の待機 / マルチラウンド対話、コマンドがなぜトリガーされないかをトラブルシューティングしたい場合。フレームワークの設計概念だけを知りたい場合は、[基本概念](basic-concepts.md)を参照してください。必要なければスキップしてください。

イベントハンドラーは、ロボットがユーザーのメッセージを理解して反応する場所です。この記事では、5つのイベントタイプに応じて、直接コピーできる書き方を提供し、パラメータ解析、権限、リクエスト制限、マルチラウンド対話などの実践的なシナリオをカバーします。

## イベントタイプの概要

ErisPulse は以下のイベントタイプをサポートしています：

| イベントタイプ | 説明 | 適用シーン |
|---------|------|---------|
| メッセージイベント | ユーザーが送信したすべてのメッセージ | チャットボット、コンテンツフィルタリング |
| コマンドイベント | コマンドプレフィックスで始まるメッセージ | コマンド処理、機能の入口 |
| 通知イベント | システム通知（友達追加、グループメンバー変更など） | メッセージの歓迎、ステータス通知 |
| リクエストイベント | ユーザーのリクエスト（友達リクエスト、グループ招待） | リクエストの自動処理 |
| メタイベント | システムイベント（接続、ハートビート） | 接続監視、ステータスチェック |

> 各タイプには、`notice.on_notice()` / `request.on_request()` / `meta.on_meta()` という汎型レジスタがあります。
> （すべてのイベントタイプを受信します）；細分化されたデコレータ（例：`on_group_increase`）は、対応するサブタイプのみをサブスクライブし、細分化されたデコレータを優先して使用してください。

## メッセージイベントの処理

> **強く推奨**：イベントハンドラーの `event` パラメータに `Event` クラスの型アノテーションを追加してください。実行時には問題なく動きます（フレームワークがイベントインスタンスを渡します）。型アノテーションは IDE の補完と静的チェックに役立ちます。また、**モジュール/アダプターのカスタムメソッドの補完**を得るには、プロジェクトのルートディレクトリで一度 `epsdk types` を実行して型のスタブを生成してください（[IDE 補完](../getting-started/ide-completion.md)を参照してください）。

### すべてのメッセージを監視

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"{user_id} からのメッセージを受信: {text}")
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
    await event.reply(f"@されたユーザー: {mentions}")
```

### ワイルドカードと正規表現による監視

4つのメッセージデコレータ（`on_message` / `on_private_message` / `on_group_message` /
`on_at_message`）は、`pattern`（glob ワイルドカード）と `regex`（正規表現）をサポートします。一致しないメッセージは**ハンドラーのトリガーを防ぎます**：

```python
from ErisPulse.Core.Event import Event
# glob ワイルドカード：* 任意の文字列、? 1文字、[seq] 文字集合
@message.on_message(pattern="签到*")
async def signin_handler(event: Event):
    await event.reply("签到成功")

# 正規表現：金額を一致させる
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"受信した金額：{event.get_text()}")

# pattern と regex が両方指定された場合 → 両方一致する必要がある
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` はこの2つのパラメータもサポートします（[待機返信機能](../developer-guide/modules/event-wrapper.md#待機返信機能)を参照してください）。

## コマンドイベントの処理

### 基本的なコマンド

```python
from ErisPulse.Core.Event import command

@command("help", help="ヘルプ情報を表示")
async def help_handler(event):
    help_text = """
利用可能なコマンド：
/help - ヘルプを表示
/ping - 接続をテスト
/info - 情報を表示
    """
    await event.reply(help_text)
```

### コマンドのエイリアス

```python
@command(["help", "h"], aliases=["帮助"], help="ヘルプ情報を表示")
async def help_handler(event):
    await event.reply("ヘルプ情報...")
```

ユーザーは以下のいずれかの方法で呼び出すことができます：
- `/help`
- `/h`
- `/帮助`

### コマンドのパラメータ

```python
@command("echo", help="メッセージを繰り返す")
async def echo_handler(event):
    # コマンドのパラメータを取得
    args = event.get_command_args()
    
    if not args:
        await event.reply("繰り返したいメッセージを入力してください")
    else:
        await event.reply(f"あなたが言った: {' '.join(args)}")
```

パラメータは、大文字小文字を区別しないように設定しても、コマンド名の一致は大文字小文字を区別しないままです。パラメータの内容には影響しません。

### 宣言的パラメータとオプション（args= / options=）

手動でパラメータを解析するには、自分で型変換とエラーメッセージを処理する必要があります。`args=` / `options=` を宣言すると、
権限チェックが通過した後、フレームワークがコマンドのパラメータを自動的に解析し、**名前でハンドラーに注入**します。ユーザーの入力が間違っている場合、
自動的にローカライズされたエラーメッセージと使用方法が返され、エラーが発生してクラッシュすることはありません。`/help <コマンド>` は、
自動的に使用方法を表示します：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="サイコロを振る",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"{count}回 {sides}面サイコロを振った、合計点数：{total}")
```

`args=` の位置パラメータの構文：`<count:int>` は必須、`[sides:int=6]` はオプション（デフォルト値あり）。サポートされる型：

| 型 | 例 | 説明 |
|------|---------|------|
| `str` | `hello` | テキスト（デフォルトの型） |
| `int` / `float` | `3` / `0.5` | 数値 |
| `bool` | `是` / `yes` / `はい` / `да` / `true` / `no` / `取消` | ブール値、対話確認（`Event.confirm()`）の確認語リストを再利用 |
| `literal` | `<mode:literal=fast|slow>` | 列挙、指定された値のみを受け入れる；オプション形式ではデフォルトで最初の値を取る |
| `duration` | `90s`、`1h30m`、`1d` | 時間、秒に換算して float で返す |
| `rest` | `<text:rest>` | 残りのすべてのテキスト（最後に位置する必要がある） |

`options=` は辞書形式で宣言：キーはハンドラーのパラメータ名、値はフラグ形式（複数の別名は `/` で区切る）。`bool` に注釈されたパラメータはブールフラグ（存在すれば `True`）；それ以外（デフォルトは `str`）は値付きオプションで、`--label hello` と `--label=hello` の両方の値を受け入れる。型はハンドラーの注釈に従う。オプションはまず認識されて削除され、残りのトークンは `args=` で解析される（`rest` はオプションを削除した後の残りのテキストをカバーする）。

**動作のポイント**：

- 権限チェックはパラメータ解析より先に行われる — 無権限ユーザーはトリガーされない
- 解析失敗（型が合わない / パラメータが足りない / パラメータが多すぎる / 未知のオプション）は、自動的にローカライズされたエラーメッセージと使用方法を返し、コマンドは認識される
- 声明されたパラメータ名はハンドラーの署名に存在する必要があり、そうでなければ登録時に `ValueError` が発生する
- `args=` / `options=` を宣言しないコマンドは、動作が完全に変わらない（後方互換性）

### コマンドの管理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手動でクールダウン、リクエスト制限、使用制限、廃止通知を宣言で置き換えることができ、これらは任意に組み合わせることができます。

**クールダウン** — 時間の書式は `args=` の `duration` 型と同じ（例：`"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今日既にサインイン済み")
async def daily_handler(event):
    await event.reply("サインイン成功！")
```

**リクエスト制限** — スライディングウィンドウの宣言は `"回数/時間"`（例：`"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("検索結果")
```

**使用制限** — 期間内に最大回数（例：`"100/day"`、`"10/hour"`、`"500/30d"`）、超過すると実行を拒否：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日の翻訳回数は上限に達しました")
async def translate_handler(event):
    ...
```

クールダウン / リクエスト制限とは異なり、使用制限のカウントは**永続化されたストレージ**に保存されます（KV キー `erispulse.usage.<key>`、リスタートしても失われません）：
ストレージにアクセスできない場合は、自動的にメモリ内カウントに退化し、警告を出します（この場合、使用制限はリスタートでリセットされます）。カウントは使用制限の周期が切り替わるたびにリセットされ、モジュールがアンロードされたときにクリアされます。

**廃止** — 呼び出されたときに廃止の文案を自動的に返し、`deprecated_reject=True` の場合は実行を拒否します：

```python
@command("oldcmd", deprecated="新しいコマンド /newcmd を使用してください", deprecated_reject=True)
async def old_handler(event): ...
```

キーの粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（デフォルト、同一ユーザーが共有）、
`"session"`（同一セッションが共有、同じグループ）、`"global"`（すべてのユーザー、すべてのセッションが共有）。

**動作のポイント**：

- クールダウン / リクエスト制限 / 使用制限がヒットした場合、デフォルトでは**静かに破棄**されます（対称的に作用域で静かに）
- 命令がヒットした場合、コマンドは漏れることなく低優先度のメッセージハンドラーに渡されます
- 権限チェックとパラメータ解析がすべて通過した後、実行前に判定されます：無権限ユーザーはトリガーされず、パラメータエラーは消費されません
- クールダウンとリクエスト制限を同時に宣言した場合、クールダウンが先に判定されます（クールダウンがヒットした場合、リクエスト制限のウィンドウは占有されません）；使用制限はクールダウン/リクエスト制限の判定後に実行されます
- `deprecated=` はデフォルトで文案を返した後**実行を続行**します；`deprecated_reject=True` の場合は実行を拒否します（`command.executed` フックは `success=False, error="deprecated"` で記録されます）
- `/help` リストと単一コマンドのヘルプは、廃止マークと文案を自動的に表示します
- クールダウンとリクエスト制限の状態はプロセス内メモリに保存され、モジュールがアンロードされたときに自動的にクリアされます；プロセス間共有 / リスタート時の永続化は対象外です（**使用制限のカウントは除く** — ストレージに永続化されます、上記参照）
- 登録時に検証されます（fail-fast）：構文が不正、キー粒度がホワイトリスト値、reply が主宣言と併用されていない場合は `ValueError` が発生

### ハンドラーのリクエスト制限（throttle=）とデバウンス（debounce=）

メッセージハンドラーのスパム防止宣言 — 同キーのイベントは間隔内に1件のみ処理され、それ以外は静かに破棄されます：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

デバウンスとリクエスト制限は補完的です：**ウィンドウ内では最後の1件のみ実行**され、以前の待機中のタスクは自動的にキャンセルされます（検索のインテリジェンス入力のような「入力停止後に処理する」シナリオに適しています）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
はすべてサポートしています；`throttle_key=` / `debounce_key=` はコマンド管理と同じキー粒度
（user / session / global）で、時間の書式は `duration` と同じです。リクエスト制限と `pattern=` /
`regex=` などの既存の条件は重複して有効になります（すべて満たす場合のみトリガー）；間隔内の破棄は TRACE ログに記録されます；
宣言は登録時に検証されます；`throttle=` と `debounce=` は意味的に排他的です（同時に宣言すると `ValueError` が発生します）。

> **デバウンスは途中で中断しない**：まだ待機ウィンドウを越えていない待機中のタスクはキャンセルされます；すでに越えていて実行中のハンドラーは新しいイベントによってキャンセルされません（await のどこでも部分的な副作用が発生しないように、途中で停止しないようにします）。

### 依存注入（Depends）

共通の依存（データベースセッション、設定の読み込みなど）は依存関数として抽出でき、ハンドラーは
`Depends(依存関数)` をデフォルト値として宣言し、フレームワークはイベントコンテキストオブジェクトを使って依存関数を自動的に呼び出し、名前で注入します：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

デフォルトで**リクエストレベルのキャッシュ**が有効です：1回のイベント配信内では、同じ依存関数は1回だけ解析され、すべての注入ポイントで結果を共有します（`get_db` は1回のイベントで1回だけデータベースセッションを生成します）；リクエスト間では自動的に再利用されません。`Depends(get_db, use_cache=False)` を宣言することで、1つの依存のキャッシュを無効にできます。

フレームワークのすべての注入ポイントをカバーします — コマンドハンドラー、イベントハンドラー（`message.on_message()` など）、ライフサイクルフック（`sdk.lifecycle.on`）、SSEルートハンドラー。依存関数の最初の引数は注入ポイントのコンテキストオブジェクト（イベントの場合は `Event`、ライフサイクルの場合は `data`、ルートの場合は `HttpRequest` / `SseEmitter`）です；同期と非同期の依存関数を宣言できます。

**他のモジュールのサービスを宣言する**（構文糖衣）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(モジュール名, メソッド名, *固定引数)` は、依存関数内で `sdk.module.call(...)` を呼び出すのと同等です。モジュールのインスタンス化（`__init__`）は対象外です — インスタンス化時にはコンテキストオブジェクトがありません；FastAPI が提供する HTTP ルートは FastAPI の元の `fastapi.Depends` を使用してください。

**動作のポイント**：

- 登録時に検証されます（fail-fast）：依存が呼び出せない、または `args=` / `options=` パラメータと重複する場合は `ValueError` が発生します
- 依存関数が発生した例外とハンドラー自身の例外は、同じ口径で処理されます（コマンドは自動的にエラーを返します）
- `Depends` を宣言しないハンドラーはゼロオーバーヘッドです（配信時にリフレクションが一切ありません）
- ライフサイクルフックが `lifecycle.emit_sync` でトリガーされ、非同期の依存（`Depends.module` を含む）が宣言されている場合、フックはイベントループで全体的にスケジュールされ、`emit_sync` が返るまで実行が完了しているとは限りません；同期のエントリ `sdk.module.disable()` で呼び出される `on_unload` は同期の依存を使用する必要があります
- FastAPI が提供する HTTP ルートは FastAPI の元の `fastapi.Depends` を使用してください

### コマンドグループ

```python
@command("admin.reload", group="admin", help="モジュールを再読み込み")
async def reload_handler(event):
    await event.reply("モジュールを再読み込みしました")

@command("admin.stop", group="admin", help="ロボットを停止")
async def stop_handler(event):
    await event.reply("ロボットを停止しました")
```

`group` パラメータはヘルプリストの分類にのみ使用されます。上記の例では `admin.reload` は**全体のコマンド名**です（ドットは単なる命名スタイルで、ユーザーは `/admin.reload` を入力する必要があります）。

### サブコマンド

コマンド名は**スペースで区切られた複数トークン**形式をサポートし、`/admin add`、`/admin user ban` のようなサブコマンドを実現します：

```python
@command("admin", help="管理コマンド")
async def admin_handler(event):
    await event.reply("使い方：/admin add | /admin remove")

@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"追加しました: {target}")

@command("admin remove", aliases=["a remove"], help="管理者を削除")
async def admin_remove_handler(event):
    await event.reply("削除しました")
```

一致ルール（**最長プレフィックス一致**）：

- `/admin add x` は `admin add` に優先的に一致し、`event.get_command_args()` は `["x"]` を返します（サブコマンド名の後の引数）
- `admin` だけが登録されている場合、`/admin add x` は `admin` に一致し、`get_command_args()` は `["add", "x"]` を返します（過去の動作のまま）
- 別名は複数トークン形式（例：`a remove`）もサポートし、単一トークンの別名（例：`a`）もサブコマンドに指定できます
- 親子コマンドが同時に登録されている場合、登録されていないサブコマンドの入力（例：`/admin list x`）は親コマンドに降格します

**権限の継承**：サブコマンドが `permission` を宣言していない場合、自動的に親コマンドで最も近い `permission` を宣言した祖先コマンドを継承します —
`/admin` を保護すれば、その下のすべてのサブコマンドも自動的に保護されます。サブコマンド自身が宣言した権限が優先されます：

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="管理コマンド")
async def admin_handler(event):
    ...

# permission を再宣言する必要はありません、自動的に is_admin を継承します
@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    ...
```

注意：`master=True` と `hidden` **は継承されません**、必要であればサブコマンドで個別に宣言してください；
ユーザーの ACL（ホワイトリスト/ブラックリスト）はコマンドの完全名で一致し、glob ルールは `"admin*"` のようにサブコマンド全体をカバーできます。

`/help` のコマンド一覧では、サブコマンドは表示可能な親コマンドにインデントして表示されます
（`admin` → `admin add` は1段階インデント、`admin user` → `admin user ban` は2段階インデント）。

### コマンドの権限とアクセス制御

コマンドの権限は3層に分かれ、上から下へ順に判定されます（**上層が拒否すれば下層は判定されません**）：

```python
# ① コマンドの権限 ACL（ユーザー側の設定）：コマンドごとのユーザーのホワイトリスト/ブラックリスト、拒否時は「権限不足」を返す
# ② master=True — フレームワークのオーナーのみ実行可能（フレームワークが自動的にチェックし、拒否時は「権限不足」を返す）
@command("restart", master=True, help="モジュールを再起動")
async def restart_handler(event):
    await event.reply("モジュールを再起動しました")

# ③ permission=呼び出し関数 — コマンド自体の制御ロジック（True を返す場合のみ実行）
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="管理パネル")
async def panel_handler(event):
    await event.reply("管理パネルへようこそ")
```

**コマンドユーザーの ACL**（`ErisPulse.event.command.acl`）：ユーザーは任意のコマンドにユーザーのホワイトリスト/ブラックリストを設定でき、コマンド名は正確な一致と glob モード（例：`"roll*"`）をサポートし、拒否時は「権限不足」を返します：

```toml
# config.toml — restart コマンドは 123456 にのみ実行を許可、666 は一律拒否
[ErisPulse.event.command.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

判定の順序：`deny` がヒット → 拒否；`allow` が空でヒットしない → 拒否；ACL が設定されていない場合は
`event.command.default_allow`（`false` = より厳格なモード、ACL がなければ拒否；`true` の場合はデフォルトで
`master=True` / `permission`）に従います。実行時 API（コマンド名は glob をサポート）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 許可リスト
command.deny_user("restart", "onebot11", "666")       # 拒否リスト
command.remove_acl("restart")                          # ホワイトリスト/ブラックリストを削除
command.get_acl("restart")                             # 現在のリストを取得
```

> コマンドハンドラーはイベントパッケージからインポートされます：`from ErisPulse.Core.Event import command`；
> SDK イベントパッケージからもアクセスできます：`sdk.Event.command`（両者は同一のシングルトンです）。
> モジュール内では通常、コマンドデコレータからインポートされます（`from ErisPulse.Core.Event import command`）。

コマンド間 / ユーザー間の**イベントレベル**のアクセス制御（特定の人の / 特定のグループ / 特定の Bot のメッセージを受け取るかどうか）
は、**アイデンティティ次元**のスコープ（`scope.identity`）を介して行います；**モジュールレベル**の可用性（どのモジュールが使えるか）
は、**モジュール次元**のスコープ（`scope.platforms / bots / sessions`）を介して行います。
詳細は[スコープ（scope）](../advanced/scope.md)を参照してください。

> おすすめ：コマンド内にビジネスロジックを連動させる場合は `master=True` / `permission` を使用してください；ユーザー / グループごとのアクセス制御をしたい場合はアイデンティティ次元のスコープを使用してください；モジュールの可用性を制御したい場合はモジュール次元のスコープを使用してください。

### コマンドの優先度

```python
# 優先度の数値が大きいほど、実行が早くなります
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("高優先度のハンドラー")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("低優先度のハンドラー")
```

### 並行イベント処理

ErisPulse のイベントシステムは**同じ優先度では並行、異なる優先度では直列**のスケジューリングモデルを採用しています：

```
イベント到着
    ↓
priority=10 組: [ハンドラーC || ハンドラーD] 並行 → 結果を結合
    ↓ (中断されていない場合)
priority=0 組: [ハンドラーA || ハンドラーB] 並行 → 結果を結合
    ↓
...
```

- **同じ優先度では並行**：優先度が同じ複数のハンドラーは同時に実行され、スループットが向上します
- **異なる優先度では直列**：異なる優先度のグループは順番に実行されます（数値が大きいほど先に実行）、高優先度のハンドラーが先に実行されます
- **Copy-On-Write**：ハンドラーが変更しない場合はコピーを作成せず、ゼロオーバーヘッドを確保します
- **競合処理**：同じ優先度の複数のハンドラーが同じフィールドを変更した場合、最後の変更値を使用し、警告ログを記録します
- **中断機構**：任意のハンドラーが `event.done()`（デフォルト）または `event.done(claim=False)` を呼び出した後、低優先度のグループはスキップされます。認領とブロックの違いは下記の[「リンク制御：認領とブロック」](#リンク制御認領とブロック)を参照してください。

```python
# 例：同じ優先度のハンドラーが並行実行
@message.on_message(priority=0)
async def handler_a(event):
    # 作業Aを処理
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # handler_a と並行して実行
    event['result_b'] = process_b()

# 異なる優先度で直列実行
@message.on_message(priority=10)
async def handler_c(event):
    # 最も優先度が高い、最初に実行
    pass
```

> **並行上限**：すべてのマッチするハンドラーのタスクは**即座に作成**されますが、シグナルを介して**同時に実行できる数**を制限します。デフォルトの上限は **64**（`ErisPulse.framework.handler_max_concurrency`、ホットアップデート可能）です。上限を超えたタスクはシグナル上でキューイングされ、前のタスクが完了した後に実行されます。イベントの洪水時にこれが「減圧弁」になります。
>
> **遅延ログ**：個々のハンドラーが1秒以上かかる場合、フレームワークはログに WARNINGを出力します（`handler_slow`）。`wait_reply` の待機時間は処理時間から差し引かれ、ユーザーの返信を待つことで誤った遅延ログが記録されることはありません。

## 中間件：配信前に変更または拒否

中間件はイベント配分**の前に**順序実行され、ファイアウォール、リクエスト制限、イベントの脱敏などの正統な実装ポイントです：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 拒否：イベントは破棄され、すべてのハンドラーには渡らず、出力副作用もありません
    data["checked"] = True    # 戻り値が dict：イベントの負荷を変更して配分を継続
    # None を返す：配信、負荷は変更されません（過去の動作）
    return data
```

| 戻り値 | 行動 |
|--------|------|
| `False` | **拒否**：イベントは即座に破棄され、ハンドラーには渡りません |
| `dict` | イベントの負荷を変更して配分を継続 |
| `None` | 配信、負荷は変更されません |

拒否された場合、フレームワークは TRACE ログを出力し、`adapter.event.blocked` ライフサイクルフックをトリガーします（中間件名と完全なイベントを含む）、イベントがなぜ応答しなかったかを監査できます。

## コマンド配分決定チェーン：なぜコマンドがトリガーされないのか

メッセージがコマンドであると判定されるまで、次のように処理されます：**コマンドのテキスト判定（プレフィックス一致、その後はメンションの所属確認：`must_at_bot` はこのアカウントをメンションする必要があり、`ignore_other_mentions` はデフォルトで有効 — メッセージが他のアカウントのメンションで始まっている場合、一致しません、コマンドパラメータ内のメンション（例：`/ban @某人`）は影響を受けません）→ コマンド名/エイリアスの一致（一致しない場合は類似の提案）→ 一致した時点で認領 → スコープ → ユーザー ACL → マスター → 権限 → クールダウン/リクエスト制限 → 使用制限（usage）→ 廃止（deprecated, notice/rejected）→ パラメータ解析 → 実行**（中間件はイベント層で拒否できる、上記参照）。いずれかのステップが満たされない場合、処理は中断します；制限がヒットした場合、デフォルトでは静かに破棄されます、権限系の拒否はユーザーに返信し、廃止は宣言に応じて返信または拒否します。

テスト中は `ErisPulse-Testing` の `dispatch()` はこの決定チェーンを直接返します（`DispatchTrace`、`trace.explain()` は逐行の因果を出力）、本番環境では `ErisPulse.Core.Event.start_dispatch_trace()` を使って同じような記録を収集できます。trace は `must_at_bot` / メンション所属の拒否時に、アダプターの変換層が mention セグメント（`user_id` を持つ）とイベントの `self` フィールドを出力したか確認します — 両方の欠如は[イベント変換器 - メンション所属判定のイベント契約](../developer-guide/adapters/converter.md#メンション所属判定のイベント契約)を参照してください。

また `ErisPulse.runtime` は3つの診断用 API を提供します：`explain_module(モジュール名)` は「モジュールがなぜロードされなかったのか」を回答します（未登録 / ラグジュアリーロード / 設定で無効 / 依存が不足 / SDK バージョンが満たされない、順に原因を示します）、`explain_event(イベント)` は「イベントがなぜ応答しなかったのか」を回答します（アダプターが未登録 / アイデンティティがブラックリスト / モジュールセッションが遮断 / コマンドが一致しない）、`explain_trace(trace_id)` は「このメッセージが返信されなかった理由」を回答します — trace-id に基づいてセッションのトランスクリプトから完全な出入力のタイムラインを集約し、返信されたか / 未返信 / トランスクリプトが有効でないかを結論します；`format_report()` を使って人間が読める結論をレンダリングできます。`explain_trace` は[セッション転写](../advanced/transcript.md)に依存し、有効でない場合は明確にその結論を返します、空の結果ではありません。

## スコープフィルタリング：なぜ私のモジュールがメッセージを受け取らないのか

イベントが到着した後、2つの**静かな**フィルタリングがあります（どちらも返信せず、エラーも出ません）：

1. **アイデンティティ次元**（`ErisPulse.scope.identity`）：イベントが配分エントリに到着した時点で、ユーザー > グループ > Bot > アダプターの順に判定されます。拒否された**イベント全体**は直接破棄され、すべてのハンドラー（コマンド配分器を含む）はトリガーされません。
2. **モジュール次元**（`ErisPulse.scope`）：イベントがモジュールのハンドラー/コマンドに到着した時点で、セッション > Bot > プラットフォームの順に判定され、**通過しない場合は静かにスキップ**されます。

```toml
# 例1：特定のグループのすべてのメッセージを配信しない
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：特定の Bot で MyModule を遮断する
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

この場合、そのグループのメッセージが到着したとき、`MyModule` のコマンドとイベントハンドラーは**すべてスケジュールされません**。これはバグではなく、フィルタリング機構です — 「モジュールが反応しない」ことを調査するときは、まずスコープのアイデンティティとモジュールのバインディングを確認してください。

- フィルタリングログは **TRACE** レベルでしか表示されません（`core.scope.identity_denied` / `core.scope.denied`）、デフォルトの INFO では痕跡が見えません
- フレームワークレベルのハンドラー（コマンド配分器 `scope_exempt=True`）は**モジュール次元**の影響を受けませんが、**アイデンティティ次元**の影響を受けます（イベント全体が破棄されているため）
- コマンド実行前に3つ目のフィルタがあります：コマンドユーザー ACL（拒否時は「権限不足」を返します、上記参照）
- 4つ目のフィルタは**イベントの上書き**（下節参照）

> [!NOTE]
> **スコープフィルタリングとイベントの認領（claim）の関係**：2つの静かなフィルタはハンドラー**スケジューリングの前**に実行されます — フィルタでスキップされたハンドラーは実行されず、認領ステータスには影響しません。イベントが認領されたかどうかは、**実際の**ハンドラー（コマンドが認領、返信が認領、明示的に呼び出される）によってのみ決定されます；スコープ拒否自体は認領もブロックもせず（静かにスキップ）、メッセージは残りの配分チェーンを完了します。

> スコープの設定、マッチングの書式、実行時の API は [スコープ（scope）](../advanced/scope.md) を参照してください。

## イベントの上書き：モジュールのコードを変更せずに、任意のイベントタイプの動作を上書き

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

イベントハンドラーが登録時に宣言するパラメータ（`pattern` / `regex` / `master` / `hidden` など）は**開発者のデフォルト**にすぎません。
統一された上書きシステムにより、ユーザーは**イベントタイプ**ごとに任意のモジュールの動作を上書きできます — OneBot12 標準タイプ
（meta / message / notice / request）と ErisPulse 拡張タイプ（command）それぞれに専用の上書き可能なパラメータがあります：

| イベントタイプ | 上書き可能なパラメータ | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | テキストのトリガー条件 + メッセージのサブタイプホワイトリスト |
| `notice` | `detail_types` / `pattern` / `regex` | 通知のサブタイプホワイトリスト + テキスト条件 |
| `request` | `detail_types` / `pattern` / `regex` | リクエストのサブタイプホワイトリスト + テキスト条件 |
| `meta` | `detail_types` | メタイベントのサブタイプホワイトリスト（connect / heartbeat など） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | コマンドの実装パラメータ（ユーザー優先） |
| `acl`（command専用） | `allow` / `deny` | コマンドのユーザーのホワイトリスト/ブラックリスト（コマンド名のglob） |

```toml
# message：テキストのトリガー条件を上書き（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice：特定の通知サブタイプのみを受信
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：実装パラメータを上書き（ユーザー優先 — 拡張または制限可能）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：コマンドのユーザーのホワイトリスト/ブラックリスト（globで全サブコマンドをカバー）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]

# ACLのデフォルト（false = より厳格なモード：ACLがなければ拒否）
acl_default_allow = true
```

実行時 API（`from ErisPulse.Core.Event import overrides` または `sdk.Event.overrides`，
**タイプのサブネームスペース** — 各タイプに対称的な `set` / `get` / `delete` の3つのメソッド）：

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # messageのテキスト条件
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # コマンドのパラメータ
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # コマンドのユーザーのブラックリスト

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # 開発者のデフォルトに戻す
```

- 上書き条件とハンドラーのコード内の条件は**同時に有効**（ANDの意味）；`command`のパラメータは開発者の宣言と**深くマージ**（上書きが優先）
- `detail_types`：イベントに `detail_type` がない場合は通過（未知のイベントを誤って破棄しない）
- `pattern` / `regex`：テキストのないイベント（connect / heartbeat など）は制約を受けず、直接通過
- `command`の上書きキー `master` はストレージキー `must_master` に同期；コマンドの禁止はすべて `acl` deny に通す
- **キー名のマッピング説明**：`overrides.command.set("My", "restart", master=True)` のパラメータ名
  `master` は単なる設定の別名で、実際のストレージキーと `get()` で返されるキー名は**`must_master`** に統一されます
  （`get()` は `{"must_master": true}` を返す）— 実行時に判断する際はストレージキーを読み取ってください、`master` キー名で読み取らないでください
- 設定は変更されると即座に有効（ホットアップデート）、形式の検証で警告（未知のパラメータ / 不正な項目は無視）

## リンク制御：認領とブロック

> [!NOTE]
> `event.done()` / `event.mark_processed()` の `claim=` / `stop=` パラメータは ErisPulse **2.7.1+** が必要です。

ErisPulse は「認領」と「ブロック」の2つの正交的な概念を分離し、`event.done()` で統一的に制御することで、コマンド処理の周囲にログ、監査、権限などの観測層を重ねることができます。

**2つの概念の正確な定義**：

- **認領（claim）**：イベントがこのハンドラーによって処理されたことをマークします（`_processed` に書き込み）。コマンド配分器は認領されたイベントを見ると**重複を防ぐ** — 同じメッセージが複数のコマンドハンドラーに重複して処理されることを防ぎます。典型的なシナリオ：コマンドが一致した後に認領し、コマンド配分器が再介入しないようにします。
- **ブロック（stop）**：イベントが**より低い優先度**のハンドラーに伝播しないように阻止します（`_propagation_stopped` に書き込み）。より低い優先度のハンドラーはこのイベントを見ません。典型的なシナリオ：高優先度のハンドラーがイベントを完全に処理したので、低優先度のハンドラーに処理させたくない場合。

| `event.done(...)` | 認領 | ブロック | シナリオ |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | コマンド / ハンドラーが処理完了した標準的なやり方 |
| `event.done(stop=False)` | ✔ | ✘ | 認領のみ、低優先度の観測者（ログ / 統計）が引き続き見られるようにする |
| `event.done(claim=False)` | ✘ | ✔ | ブロックのみ（ファイアウォール / 限界など）、認領は行わない |

`event.done(claim=, stop=)` は `event.mark_processed(claim=, stop=)` の別名で、パラメータと動作は完全に同じです。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 認領 + ブロック（コマンド処理完了の標準的なやり方）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 認領のみ：低優先度ハンドラーが引き続き実行される（ログ / 統計）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # ブロックのみ：低優先度ハンドラーが実行されないが、認領は行わない
```

### コマンドと返信の block 設定

**コマンドが一致すると認領**：メッセージが登録されたコマンド名（サブコマンド/エイリアスを含む）に一致すると、無条件に認領され、デフォルトでブロックされます — 権限拒否されたコマンドは、低優先度のメッセージハンドラーに漏れることなく、2度応答されることはありません。

`block` を設定してブロックを解除し、低優先度の観測者（ログ / 審査 / 権限）がこれらのメッセージを見られるようにすることができます：

```toml
[ErisPulse.event.command]
block = false   # コマンドメッセージは低優先度ハンドラーに引き続き流れる（認領は影響しない、重複消費はしない）

[ErisPulse.event.wait_reply]
block = false   # wait_reply で消費された返信は低優先度ハンドラーに引き続き流れる
```

> 注意：`block` は**ブロック**（stop）のみを制御し、**認領**（claim）には影響しません — 認領されたコマンドは決してメッセージハンドラーに重複して消費されることはありません；コマンドに一致しないメッセージは、通常のメッセージハンドラーに引き続き流れます。

## 通知イベントの処理

### 友達追加

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "新朋友"
    await event.reply(f"欢迎添加我为好友，{nickname}！")
```

### グループメンバー増加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"欢迎新成员 {user_id} 加入群 {group_id}")
```

### グループメンバー減少

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"成员 {user_id} 离开了群 {group_id}")
```

## リクエストイベントの処理

### 友達リクエスト

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"收到好友请求: {user_id}, 附言: {comment}")
    
    # 通过适配器 API 处理请求
    # 具体实现请参考各适配器文档
```

### グループ招待リクエスト

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"收到群 {group_id} 的邀请，来自 {user_id}")
```

## メタイベントの処理

### 接続イベント

```python
from ErisPulse.Core.Event import meta

@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"{platform} 平台已连接")

@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.warning(f"{platform} 平台已断开连接")
```

### ハートビートイベント

```python
@meta.on_heartbeat()
async def heartbeat_handler(event):
    platform = event.get_platform()
    sdk.logger.debug(f"{platform} 心跳检测")
```

### Bot 状態の照会

適切なアダプターがメタイベントを送信すると、フレームワークは自動的に Bot の状態を追跡し、いつでも照会できます：

```python
from ErisPulse import sdk

# 某 Bot がオンラインかどうかを確認
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Bot 在线")

# 現在のすべてのオンライン Bot をリスト
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# 完全な状態のサマリーを取得
summary = sdk.adapter.get_status_summary()
```

## インタラクティブ処理

### reply メソッドを使って返信を送信

`event.reply()` メソッドは、@、返信などの機能をサポートする様々な修飾パラメータを提供します：

```python
# 簡単な返信
await event.reply("你好")

# 異なるタイプのメッセージを送信
await event.reply("http://example.com/image.jpg", method="Image")  # 画像
await event.reply("http://example.com/voice.mp3", method="Voice")  # 音声

# 単一のユーザーに @
await event.reply("你好", at_users=["user123"])

# 複数のユーザーに @
await event.reply("大家好", at_users=["user1", "user2", "user3"])

# メッセージに返信
await event.reply("回复内容", reply_to="msg_id")

# 全体に @
await event.reply("公告", at_all=True)

# 組み合わせ：@ユーザー + 返信メッセージ
await event.reply("内容", at_users=["user1"], reply_to="msg_id")
```

### ユーザーの返信を待つ

```python
@command("ask", help="询问用户")
async def ask_handler(event):
    await event.reply("请输入你的名字:")
    
    # ユーザーの返信を待つ、タイムアウト時間 30 秒
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"你好，{name}！")
    else:
        await event.reply("等待超时，请重新输入。")
```

> [!TIP]
> **待機中にコマンドは使用可能**（2.8.3+）：コマンドプレフィックスで始まり、登録されたコマンドに一致するメッセージ（例：`/cancel`）は**コマンドとして実行**され、返信内容として扱われず、待機は継続します — ユーザーはいつでもキャンセル/切り替えでき、コマンドが実行された後も返信を続けることができます。過去の「すべてのテキストを待機する」挙動が必要な場合は：設定 `ErisPulse.event.wait_reply.cmdpass = true`、または単回 `wait_reply(cmdpass=True)`。

### バリデーション付きの待機返信

```python
@command("age", help="询问年龄")
async def age_handler(event):
    def validate_age(event_data):
        """年齢が有効かどうかを検証"""
        try:
            age = int(event_data.get_text())
            return 0 <= age <= 150
        except ValueError:
            return False
    
    await event.reply("请输入你的年龄 (0-150):")
    
    reply = await event.wait_reply(
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"你的年龄是 {age} 岁")
    else:
        await event.reply("输入无效或超时")
```

### コールバック付きの待機返信

```python
@command("confirm", help="确认操作")
async def confirm_handler(event):
    async def handle_confirmation(reply_event):
        text = reply_event.get_text().lower()
        
        if text in ["是", "yes", "y"]:
            await event.reply("操作已确认！")
        else:
            await event.reply("操作已取消。")
    
    await event.reply("确认执行此操作吗？(是/否)")
    
    await event.wait_reply(
        timeout=30,
        callback=handle_confirmation
    )
```

### 確認対話 (confirm)

ユーザーの確認/否定を待つ、自動的に中英の確認語を認識します：

```python
@command("confirm", help="确认操作")
async def confirm_handler(event):
    if await event.confirm("确定要执行此操作吗？"):
        await event.reply("已确认，执行中...")
    else:
        await event.reply("已取消")

# 自定义确认语
if await event.confirm("继续吗？", yes_words={"go", "继续"}, no_words={"stop", "停止"}):
    pass
```

### 選択メニュー (choose)

ユーザーは選択番号または選択項目を返信できます：

```python
@command("choose", help="选择")
async def choose_handler(event):
    choice = await event.choose(
        "请选择颜色：",
        ["红色", "绿色", "蓝色"]
    )
    
    if choice is not None:
        colors = ["红色", "绿色", "蓝色"]
        await event.reply(f"你选择了：{colors[choice]}")
    else:
        await event.reply("超时未选择")
```

**マージモード**：`merge_prompt=True` の場合、選択肢を提示メッセージに組み込み、指定された `method` で1つのメッセージとして送信します：

```python
# Markdown で送信する場合、選択肢を提示の末尾に追加
choice = await event.choose(
    "## 请选择颜色\n{options}\n请回复编号",
    ["红色", "绿色", "蓝色"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` は選択肢の挿入位置を制御します；書かなければ提示の末尾に追加されます。
> `placeholder` パラメータでカスタムプレースホルダを指定できます（例：`placeholder="[choices]"`）。
> `options_format="auto"`（デフォルト）は、`method` に応じてスタイルを自動選択します：Markdown→無序リスト、Html→有序リスト、その他の→純テキストリスト。
> テキスト系メソッド（Text/Markdown/Htmlなど）はデフォルトで選択肢を末尾に追加します；非テキスト系メソッド（Imageなど）はデフォルトで2つのメッセージに分割します。

### フォーム収集 (collect)

複数ステップでユーザー入力を収集します：

```python
@command("register", help="注册")
async def register_handler(event):
    data = await event.collect([
        {"key": "name", "prompt": "请输入姓名："},
        {"key": "age", "prompt": "请输入年龄：", 
         "validator": lambda e: e.get_text().isdigit()},
        {"key": "email", "prompt": "请输入邮箱："}
    ])
    
    if data:
        await event.reply(f"注册成功！\n姓名：{data['name']}\n年龄：{data['age']}\n邮箱：{data['email']}")
    else:
        await event.reply("注册超时或输入无效")
```

### 任意イベントを待つ (wait_for)

同一ユーザーに限らず、条件を満たす任意のイベントを待つ：

```python
@command("wait_member", help="等待新成员")
async def wait_member_handler(event):
    await event.reply("等待群成员加入...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"欢迎新成员：{evt.get_user_id()}")
    else:
        await event.reply("等待超时")
```

### 多段対話 (conversation)

インタラクティブな多段対話コンテキストを作成します：

```python
@command("survey", help="问卷调查")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("欢迎参与问卷调查！")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("对话超时，再见！")
            break
        
        text = reply.get_text()
        
        if text == "退出":
            await conv.say("再见！")
            break
        
        await conv.say(f"你说了：{text}，继续输入或回复'退出'结束")
```

### 内置確認語

ErisPulse には中英の確認語の集合が内蔵されています：

- **確認語** (`CONFIRM_YES_WORDS`): 是、yes、y、确认、确定、好、好的、ok、true、对、嗯、行、同意、没问题...
- **否定語** (`CONFIRM_NO_WORDS`): 否、no、n、取消、不、不要、不行、cancel、false、错、拒绝、不可以...

## イベントデータのアクセス

### Event オブジェクトの一般的なメソッド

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
    
    # メッセージタイプの判定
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

内蔵メソッドに加えて、各プラットフォームアダプターはプラットフォーム固有のメソッドを登録し、プラットフォーム特有のデータにアクセスしやすくします。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # プラットフォームに応じて固有メソッドを呼び出す
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram 固有メソッド
    elif platform == "email":
        subject = event.get_subject()           # 郵便固有メソッド
```

プラットフォームが特定のメソッドを登録しているかどうかは、そのプラットフォームが登録したメソッドを確認することで調べられます：

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> 各プラットフォームが登録した固有メソッドは、対応する [プラットフォームガイド](../platform-guide/) を参照してください。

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
        # 予期しないエラー
        sdk.logger.error(f"処理失敗: {e}")
        await event.reply("処理失敗、後ほど再試行してください")
```

### 2. ログの記録

```python
@message.on_message()
async def message_handler(event):
    user_id = event.get_user_id()
    text = event.get_text()
    
    sdk.logger.info(f"メッセージを処理: {user_id} - {text}")
    
    # モジュール独自のログを使用
    from ErisPulse import sdk
    logger = sdk.logger.get_child("MyHandler")
    logger.debug(f"詳細なデバッグ情報")
```

### 3. 条件処理

```python
@message.on_message(priority=0)
async def conditional_handler(event):
    """条件処理 - ハンドラー内で判定"""
    # 特定のユーザーのメッセージだけを処理する
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # 特定のキーワードを含むメッセージだけを処理する
    if "キーワード" not in event.get_text():
        return
    
    await event.reply("条件が満たされた、メッセージを処理します")
```

## 次に進む

- **イベントオブジェクト自体を操作したい**：[Event 包装クラスの詳細](../developer-guide/modules/event-wrapper.md) を参照してください。Event の全メソッドの公式リファレンス
- **より複雑なメッセージを送信したい**：[プラットフォーム特性ガイド](../platform-guide/README.md) で SendDSL チェーン送信、送信ルール、バッチ構築を詳しく説明しています。[一般的なタスクの例](common-tasks.md) には、リトライ / タイムアウト / バッチの既成コードがあります
- **機能を書き終えて設定とデプロイをしたい**：[ユーザー使用ガイド](../user-guide/) に進んでください。設定ファイルと CLI 管理はすべてそこにあります