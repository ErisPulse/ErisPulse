# イベント処理入門

> [!TIP]
> **この記事を読むべきタイミング**：ロボットにメッセージ、コマンド、通知、リクエストへの応答をさせたい場合、または応答待ち／複数回対話、コマンドがなぜトリガーされなかったかを調査したい場合。フレームワークの設計概念だけを知りたい場合は [基本概念](basic-concepts.md) を参照してください。必要がない場合はスキップしてください。

イベントハンドラーはロボットがユーザーのメッセージを理解し、反応する場所です。この記事では、5つのイベントタイプに応じて、コピーしてすぐに使える書き方を紹介し、パラメータ解析、権限、リクエスト制限、複数回対話といった実践的なシナリオもカバーします。

## イベントタイプ概要

ErisPulse は以下のイベントタイプをサポートしています：

| イベントタイプ | 説明 | 適用場面 |
|---------|------|---------|
| メッセージイベント | ユーザーが送信したすべてのメッセージ | チャットボット、コンテンツフィルタ |
| コマンドイベント | コマンドのプレフィックスで始まるメッセージ | コマンド処理、機能のエントリ |
| 通知イベント | システム通知（友達追加、グループメンバーの変更など） | メッセージの歓迎、ステータス通知 |
| リクエストイベント | ユーザーのリクエスト（友達リクエスト、グループ招待） | リクエストの自動処理 |
| メタイベント | システムイベント（接続、ハートビート） | 接続監視、ステータスチェック |

> 各タイプには、`notice.on_notice()` / `request.on_request()` / `meta.on_meta()` という汎型レジスタがあります。  
> （すべてのイベントタイプを受信します）；細分化されたデコレータ（例：`on_group_increase`）は、対応するサブタイプのみをサブスクライブし、細分化されたデコレータを優先して使用してください。

## メッセージイベントの処理

> **強く推奨**：イベントハンドラーの `event` パラメータに `Event` クラスの型注釈を追加してください。実行時には省略しても動作します（フレームワークがイベントインスタンスを渡します）。注釈は、IDEの補完と静的チェックに役立ちます。また、**モジュール/アダプターのカスタムメソッドの補完**を得るには、プロジェクトのルートディレクトリで一度 `epsdk types` を実行して、型のスタブを生成してください（[IDE補完](../getting-started/ide-completion.md)を参照してください）。

### すべてのメッセージを監視

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"受信したメッセージ: {text} (ユーザーID: {user_id})")
```

### プライベートメッセージを監視

```python
from ErisPulse.Core.Event import Event
@message.on_private_message()
async def private_handler(event: Event):
    user_id = event.get_user_id()
    await event.reply(f"こんにちは、{user_id}さん！これはプライベートメッセージです。")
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
    await event.reply(f"あなたが@したユーザー: {mentions}")
```

### ワイルドカードと正規表現による監視

`on_message` / `on_private_message` / `on_group_message` / `on_at_message` の4つのメッセージデコレータは、`pattern`（globワイルドカード）と `regex`（正規表現）をサポートしています。一致しないメッセージは**ハンドラーをトリガーしません**：

```python
from ErisPulse.Core.Event import Event
# globワイルドカード：* 任意の文字列、? 1文字、[seq] 文字集合
@message.on_message(pattern="签到*")
async def signin_handler(event: Event):
    await event.reply("签到成功")

# 正規表現：金額をマッチ
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"受信した金額: {event.get_text()}")

# pattern と regex 両方指定 → 両方の条件を満たす必要がある
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` はこの2つのパラメータもサポートしています（[応答待ち機能](../developer-guide/modules/event-wrapper.md#応答待ち機能)を参照）。

## コマンドイベントの処理

### 基本コマンド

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
        await event.reply(f"入力した内容: {' '.join(args)}")
```

パラメータは、大文字小文字の区別が無視される場合でも、コマンド名の正規化はパラメータに影響しません。

### 宣言的パラメータとオプション (args= / options=)

手動でパラメータを解析する必要はなく、`args=` / `options=` を宣言することで、フレームワークが権限チェックを通過した後に、コマンドパラメータを自動的に解析し、**名前でハンドラーに注入**します。ユーザーの入力が間違っている場合、自動的にローカライズされたエラーメッセージと使い方を返し、アプリケーションがクラッシュすることはありません。`/help <コマンド>` でも自動的に使い方が表示されます：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="サイコロを振る",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"{count}回 {sides}面サイコロを振った、合計: {total}")
```

`args=` 位置パラメータの構文：`<count:int>` は必須、`[sides:int=6]` はオプション（デフォルト値付き）。サポートされる型：

| 型 | 例 | 説明 |
|------|---------|------|
| `str` | `hello` | 文本（デフォルト型） |
| `int` / `float` | `3` / `0.5` | 数値 |
| `bool` | `是` / `yes` / `はい` / `да` / `true` / `no` / `取消` | ブール値、対話確認（`Event.confirm()`）の確認語を再利用 |
| `literal` | `<mode:literal=fast|slow>` | 列挙、指定された値のみを受け入れる；オプション形式ではデフォルト値が最初のものになる |
| `duration` | `90s`、`1h30m`、`1d` | 時間、秒に換算してfloatで返す |
| `rest` | `<text:rest>` | 残りのすべてのテキスト（最後に位置する必要がある） |

`options=` は辞書形式で宣言：キーはハンドラーのパラメータ名、値はフラグ形式（複数の別名は `/` で区切る）。`bool` のパラメータはブールフラグ（存在すれば `True`）；それ以外（デフォルトは `str`）は値付きオプションで、`--label hello` または `--label=hello` の両方の形式がサポートされ、型はハンドラーの注釈に従います。オプションは先に認識され、残りのトークンは `args=` に従って解析されます（`rest` はオプションを除外した残りのテキストをカバーする）。

**動作の要点**：

- 権限チェックはパラメータ解析より先に行われるため、権限のないユーザーはトリガーされない
- 解析失敗（型が合わない / パラメータが足りない / パラメータが多すぎる / 未知のオプション）は、ローカライズされたエラーメッセージと使い方を自動的に返すだけで、コマンドは認領される
- ハンドラーに宣言されたパラメータ名は、ハンドラーのシグネチャに存在する必要がある。存在しない場合は登録時に `ValueError` が発生
- `args=` / `options=` を宣言しないコマンドは、動作に変化がない（後方互換性）

### コマンドの管理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手動でクールダウン、リクエスト制限、使用制限、廃止のメッセージを宣言で置き換えることができる。これらは任意の組み合わせで使用できる。

**クールダウン**——時間形式は `args=` の `duration` 型と同じ（例：`"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今日のサインインは完了しています")
async def daily_handler(event):
    await event.reply("サインイン完了！")
```

**リクエスト制限**——スライディングウィンドウの宣言は `"回数/時間"` 形式（例：`"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("検索結果")
```

**使用制限**——期間内の総回数の上限（例：`"100/day"`、`"10/hour"`、`"500/30d"`）、上限を超えると実行を拒否する：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日の翻訳回数は上限に達しています")
async def translate_handler(event):
    ...
```

クールダウン / 限流とは異なり、使用制限のカウントは**永続化されたストレージ**に保存されます（KVキー `erispulse.usage.<key>`、再起動しても失われない）：
ストレージにアクセスできない場合は、メモリ内カウントに退化し、警告を出力します（この場合、使用制限は再起動でリセットされます）。カウントは使用制限の周期が切り替わるたびにリセットされ、モジュールをアンロードした際にはクリアされます。

**廃止**——呼び出された際に、廃止の文案を自動的に返し、`deprecated_reject=True` の場合は実行を拒否する：

```python
@command("oldcmd", deprecated="新しいコマンド /newcmd を使用してください", deprecated_reject=True)
async def old_handler(event): ...
```

キーの粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（デフォルト、同じユーザーが共有）、`"session"`（同じセッションが共有、同じグループ）、`"global"`（すべてのユーザーとセッションが共有）。

**動作の要点**：

- クールダウン / 限流 / 使用制限がヒットした場合、デフォルトでは**静かに無視**される（作用域に応じて静かに無視）
- `cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` を宣言した場合、ヒットした場合はその文案を返す
- 命令がヒットした時点で認領される——管理がヒットした命令は低優先度のメッセージハンドラーに漏れることはない
- 管理判定は、すべての権限チェックとパラメータ解析が完了した後、実行前に位置する：権限のないユーザーはトリガーされず、パラメータエラーは消費されない
- クールダウンと限流を同時に宣言した場合、クールダウンが先に判定される（クールダウンがヒットした場合、限流のウィンドウは消費されない）；使用制限はクールダウン / 限流の判定後に位置する
- `deprecated=` はデフォルトで文案を返した後に**処理を継続**する；`deprecated_reject=True` の場合は処理を拒否する（`command.executed` フックは `success=False, error="deprecated"` として記録される）
- `/help` リストと単一のコマンドヘルプは、廃止のマークと文案を自動的に表示する
- クールダウンと限流の状態はプロセス内のメモリに保存され、モジュールのアンロード時に自動的にクリアされる；プロセス間共有 / 再起動時の永続化は対象外（**使用制限のカウントは除く**——ストレージに永続化される、上記参照）
- 宣言は登録時に検証される（fail-fast）：文法が不正、キーの粒度がホワイトリスト外、reply が主宣言と併用されていない場合、`ValueError` が発生する

### ハンドラーのリクエスト制限（throttle=）とデバウンス（debounce=）

メッセージハンドラーのスパム防止宣言——同じキーのイベントは、間隔内に1件のみ処理され、それ以外は静かに無視される：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

デバウンスとリクエスト制限は補完的です：**ウィンドウ内で最後の1件のみ実行**され、前の待機中のタスクは自動的にキャンセルされます（検索のインサート後に処理するような検索連想の場面に適しています）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message` はすべてサポートしています；`throttle_key=` / `debounce_key=` はコマンド管理と同じキー粒度（user / session / global）で、時間形式は `duration` と同じです。リクエスト制限と `pattern=` / `regex=` などの既存の条件は重複して有効になります（すべての条件が満たされた場合のみトリガー）；間隔内に無視されたイベントは TRACE ログに記録されます；宣言は登録時に検証されます；`throttle=` と `debounce=` は意味的に排他的です（両方宣言すると `ValueError` が発生します）。

> **デバウンスは途中で処理を中断しない**：まだ待機ウィンドウを越えていない待機中のタスクはキャンセルされるだけです；すでに越えていて、実行中のハンドラーは新しいイベントによってキャンセルされることはありません（awaitポイントで部分的な副作用が発生するのを防ぐため）。

### 依存注入（Depends）

共通の依存（データベースセッション、設定の読み込みなど）は依存関数として抽出でき、ハンドラーは `Depends(依存関数)` をデフォルト値として宣言し、フレームワークはコンテキストオブジェクトを使って依存関数を自動的に呼び出し、名前で注入します：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

デフォルトで**リクエスト単位のキャッシュ**が有効です：1回のイベント配信内では、同じ依存関数は1回しか解析されず、すべての注入ポイントで結果を共有します（`get_db` は1回のイベントで1回だけデータベースセッションを確立します）；リクエスト間では自動的に再利用されません。`Depends(get_db, use_cache=False)` を宣言することで、1つの依存のキャッシュを無効にできます。

フレームワークのすべての注入ポイントをカバーします——コマンドハンドラー、イベントハンドラー（`message.on_message()` など）、ライフサイクルフック（`sdk.lifecycle.on`）、SSEルートハンドラー。依存関数の最初の引数は注入ポイントのコンテキストオブジェクト（イベントの場合は `Event`、ライフサイクルの場合はイベント `data`、ルートの場合は `HttpRequest` / `SseEmitter`）です；同期および非同期の依存関数を宣言できます。

**他のモジュールのサービスを宣言する**（糖衣構文）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(モジュール名, メソッド名, *固定引数)` は、依存関数内で `sdk.module.call(...)` を呼び出すのと同等です。モジュールのインスタンス化（`__init__`）は対象外です；インスタンス化時にはコンテキストオブジェクトがありません；FastAPIでホストされたHTTPルートは、FastAPIの元の `fastapi.Depends` を使用してください。

**動作の要点**：

- 宣言は登録時に検証されます（fail-fast）：依存が呼び出せない、または `args=` / `options=` パラメータと重複している場合、`ValueError` が発生します
- 依存関数が投げた例外とハンドラー自身が投げた例外は、同口径で処理されます（コマンドはエラーを自動的に返します）
- `Depends` を宣言しないハンドラーはゼロオーバーヘッドです（配布時に反射は一切行われません）
- ライフサイクルフックが `lifecycle.emit_sync` でトリガーされ、非同期依存（`Depends.module` を含む）が宣言されている場合、フックはイベントループで全体的にスケジュールされ、`emit_sync` が返るまで実行が完了しているとは限りません；同期入口 `sdk.module.disable()` で呼び出される `on_unload` は同期依存を使用する必要があります
- FastAPIでホストされたHTTPルートは、FastAPIの元の `fastapi.Depends` を使用してください

### コマンドグループ

```python
@command("admin.reload", group="admin", help="モジュールを再読み込み")
async def reload_handler(event):
    await event.reply("モジュールを再読み込みしました")

@command("admin.stop", group="admin", help="ロボットを停止")
async def stop_handler(event):
    await event.reply("ロボットを停止しました")
```

`group` パラメータはヘルプリストの分類にのみ使用されます；上記の例では `admin.reload` は**1つの全体的なコマンド名**です（ドットは単なる命名スタイルで、ユーザーは `/admin.reload` を入力する必要があります）。

### サブコマンド

コマンド名は**スペースで区切られた複数トークン形式**をサポートし、`/admin add`、`/admin user ban` のようなサブコマンドを実現できます：

```python
@command("admin", help="管理コマンド")
async def admin_handler(event):
    await event.reply("使い方：/admin add | /admin remove")

@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"管理者 {target} を追加しました")

@command("admin remove", aliases=["a remove"], help="管理者を削除")
async def admin_remove_handler(event):
    await event.reply("管理者を削除しました")
```

マッチングルール（**最長前方一致**）：

- `/admin add x` は `admin add` に優先的にマッチし、`event.get_command_args()` は `["x"]`（サブコマンド名の後の引数）を返します
- `admin` だけが登録されている場合、`/admin add x` は `admin` にマッチし、`get_command_args()` は `["add", "x"]`（歴史的な動作）を返します
- 別名は複数トークン形式（例：`a remove`）もサポートし、単一トークンの別名（例：`a`）もサブコマンドに指定できます
- 親子コマンドが同時に登録されている場合、未登録のサブコマンドの入力（例：`/admin list x`）は親コマンドに降格します

**権限継承**：サブコマンドに `permission` を宣言していない場合、自動的に親チェーン上で最近宣言された祖先コマンドの権限を継承します——`/admin` を保護すれば、その下のすべてのサブコマンドも自動的に保護されます；サブコマンド自身が宣言した権限が優先されます：

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="管理コマンド")
async def admin_handler(event):
    ...

# permission の宣言を不要にし、is_admin を自動的に継承
@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    ...
```

注意：`master=True` と `hidden` **は継承されない**ため、必要に応じてサブコマンドで個別に宣言してください；ユーザーACL（ホワイトリスト/ブラックリスト）はコマンド全名でマッチし、globパターン（例：`"admin*"`）でサブコマンド全体をカバーすることもできます。

`/help` のコマンド一覧では、サブコマンドは可視な親コマンドの下にインデントして表示されます（`admin` → `admin add` は1段階インデント、`admin user` → `admin user ban` は2段階インデント）。

### コマンドの権限とアクセス制御

コマンドの権限は3層で、上から下に順に判定されます（**上層が拒否すると下層は見ない**）：

```python
# ① コマンド権限 ACL（ユーザー側の設定）：コマンドごとのユーザーのホワイトリスト/ブラックリスト、拒否時は「権限不足」を返す
# ② master=True —— フレームワークのオーナーのみが実行できる（フレームワークが自動的にチェックし、拒否時は「権限不足」を返す）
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

**コマンドユーザーACL**（`ErisPulse.event.command.acl`）：ユーザーは任意のコマンドにユーザーのホワイトリスト/ブラックリストを設定でき、コマンド名は正確またはglobパターンで指定可能（例：`"roll*"`）、拒否時は「権限不足」を返す：

```toml
# config.toml —— restart コマンドは123456のみ実行可能；666は一律拒否
[ErisPulse.event.command.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

判定順序：`deny` がヒット → 拒否；`allow` が空でヒットしない → 拒否；ACLが設定されていない場合は `event.command.default_allow` に従う（`false` = より厳格なモード、ACLがなければ拒否；`true` の場合はデフォルトで `master=True` / `permission` を利用）。実行時API（コマンド名はglobパターンで指定可能）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 許可リスト
command.deny_user("restart", "onebot11", "666")       # 拒否リスト
command.remove_acl("restart")                          # ホワイトリスト/ブラックリストを削除
command.get_acl("restart")                             # 現在のリストを取得
```

> コマンドハンドラーはイベントパッケージからインポートされる：`from ErisPulse.Core.Event import command`；
> SDKイベントパッケージからもアクセス可能：`sdk.Event.command`（どちらも同一シングルトン）。
> モジュール内で通常はコマンドデコレータからインポートされる（`from ErisPulse.Core.Event import command`）。

コマンド間 / ユーザー間の**イベントレベル**のアクセス制御（特定の人の / 特定のグループ / 特定のBotのメッセージを受信するかどうか）は、**アイデンティティ次元**（`scope.identity`）で実現する；**モジュールレベル**の可用性（どのモジュールが使えるか）は、**モジュール次元**（`scope.platforms / bots / sessions`）で実現する。
[スコープ（scope）](../advanced/scope.md)を参照してください。

> 建議：コマンド内部でビジネスロジックを連動させる場合は `master=True` / `permission` を利用する；ユーザー / グループごとのアクセス制御を行う場合はアイデンティティ次元を使う；モジュールの可用性を制御する場合はモジュール次元を使う。

### コマンドの優先度

```python
# 優先度の数値が大きいほど、実行が早くなる
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("高優先度のハンドラー")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("低優先度のハンドラー")
```

### 並行イベント処理

ErisPulseのイベントシステムは**同優先度で並行、異なる優先度で直列**のスケジューリングモデルを採用しています：

```
イベント到着
    ↓
priority=10 組: [ハンドラーC || ハンドラーD] 並行 → 結果をマージ
    ↓ (中断されていない場合)
priority=0 組: [ハンドラーA || ハンドラーB] 並行 → 結果をマージ
    ↓
...
```

- **同優先度で並行**：優先度が同じ複数のハンドラーは同時に実行され、スループットが向上
- **異なる優先度で直列**：異なる優先度のグループは順番に実行される（数値が大きいほど先に実行される）、高優先度のハンドラーが先に実行されるように保証
- **Copy-On-Write**：ハンドラーが変更しない限りコピーを作成せず、ゼロオーバーヘッドを確保
- **競合処理**：同優先度の複数のハンドラーが同じフィールドを変更した場合、最後に変更された値を使用し、警告ログを記録
- **中断メカニズム**：任意のハンドラーが `event.done()`（デフォルト）または `event.done(claim=False)` を呼び出した後、以降の低優先度のグループをスキップする。認領とブロッキングの違いは、以下の[「ルート制御：認領とブロッキング」](#ルート制御認領とブロッキング)を参照してください。

```python
# 例：同優先度のハンドラーが並行実行される
@message.on_message(priority=0)
async def handler_a(event):
    # 作業Aを処理
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # handler_a と並行して実行される
    event['result_b'] = process_b()

# 異なる優先度で直列実行される
@message.on_message(priority=10)
async def handler_c(event):
    # 優先度が最も高い、最初に実行される
    pass
```

> **並行上限**：すべてのマッチするハンドラーのタスクは**即座に作成**されるが、シグナルマニュアルによって**同時に実行される数**が制限され、デフォルト上限は **64**（`ErisPulse.framework.handler_max_concurrency`、ホットアップデート対応）。上限を超えたタスクはシグナルマニュアルで待ち、前のタスクが完了してから実行される。イベントのピーク時にこれが「圧力緩和弁」になります。
>
> **遅延ログ**：個々のハンドラーが1秒以上かかる場合、フレームワークはWARNINGログを出力します（`handler_slow`）。`wait_reply` の待機時間は処理時間から差し引かれるため、「相手の返信を待つ」ことで誤って遅延と判定されることはありません。

## ミドルウェア：配分前に変更または拒否

ミドルウェアはイベント配分**の前に**順序的に実行され、ファイアウォール、リクエスト制限、イベントの脱敏などの正規の実装ポイントです：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 拒否：イベントは破棄され、どのハンドラーにも渡されず、出力副作用も発生しない
    data["checked"] = True    # 戻り値がdictの場合：イベントデータを変更して配分を続ける
    # Noneを返す場合：配分を続ける、データは変更されない（従来の動作）
    return data
```

| 戻り値 | 挙動 |
|--------|------|
| `False` | **拒否**：イベントは即座に破棄され、どのハンドラーにも渡されない |
| `dict` | イベントデータを変更して配分を続ける |
| `None` | 配分を続ける、データは変更されない |

拒否された場合、フレームワークはTRACEログを出力し、`adapter.event.blocked` ライフサイクルフックをトリガー（ミドルウェア名と完全なイベントが含まれる）、イベントがなぜ応答しなかったかを監査する。

## コマンド配分の決定チェーン：なぜコマンドがトリガーされなかったのか

1つのコマンドメッセージは次のように処理されます：**コマンドテキストの判定（プレフィックスの一致、その後はメンションの所属：`must_at_bot` が本アカウントにメンションが必要、`ignore_other_mentions` が有効な場合、他のアカウントにメンションされたメッセージは一致しない）→ コマンド名/エイリアスの一致（一致しない場合は類似語の提案）→ 一致した時点で認領される → 作用域 → ユーザーACL → マスター → 権限 → クールダウン/リクエスト制限 → 使用制限（usage）→ 廃止（deprecated, notice/rejected）→ パラメータの解析 → 実行**（ミドルウェアはイベント層で拒否できる、上記を参照）。途中で1つでも条件を満たさない場合、処理は中止される。管理がヒットした場合、デフォルトでは静かに無視される（作用域に応じて静かに無視）。権限の拒否はユーザーに返信され、廃止は宣言に応じて返信または拒否される。

テスト中は `ErisPulse-Testing` の `dispatch()` がこの決定チェーンを直接返す（`DispatchTrace`、`trace.explain()` で逐行の因果を出力）、プロダクション環境では `ErisPulse.Core.Event.start_dispatch_trace()` を使用して同様の記録を収集できる。

さらに `ErisPulse.runtime` は3つの診断APIを提供する：`explain_module(モジュール名)` は「モジュールがなぜロードされなかったか」を回答する（未登録 / ラグジュアリーロード / 設定で無効 / 依存が不足 / SDKのバージョンが満たさない、順に原因を提示）、`explain_event(イベント)` は「イベントがなぜ応答しなかったか」を回答する（アダプターが登録されていない / アイデンティティがブロックされている / モジュールセッションがブロックされている / コマンドが一致しない）、`explain_trace(trace_id)` は「このメッセージが受信された後なぜ応答しなかったか」を回答する——trace-idを使ってセッションのトランスクリプトから完全な出入力のタイムラインを集約し、結論を出す（受信したが応答していない / 応答済み / トランスクリプトが有効化されていない）；`format_report()` を使って人間が読みやすい結論を整形できる。`explain_trace` は[セッションのトランスクリプト](../advanced/transcript.md)に依存しており、有効化されていない場合は明確にこの結論を返すのではなく、空の結果を返す。

## 作用域フィルタリング：なぜ私のモジュールがメッセージを受け取らないのか

イベントが到着した後、2つの**静かな**フィルタリングがあります（どちらも返信せず、エラーも出さない）：

1. **アイデンティティ次元**（`ErisPulse.scope.identity`）：イベントが配分エントリに到着した時点で、ユーザー > グループ > Bot > アダプターの順に受信するかどうかを判定します。
   拒否された**イベント全体**は即座に破棄され、どのハンドラー（コマンドディスパッチャーを含む）もトリガーされません。
2. **モジュール次元**（`ErisPulse.scope`）：イベントが特定のモジュールのハンドラー/コマンドに到着した時点で、セッション > Bot > プラットフォームの順にそのモジュールが利用可能かどうかを判定し、**通過しない場合は静かにスキップ**されます。

```toml
# 例1：特定のグループのすべてのメッセージを伝播しない
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：特定のBotでMyModuleをブロックする
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

この場合、そのグループのメッセージが到着したとき、`MyModule` のコマンドとイベントハンドラーは**すべてスケジュールされない**。これはバグではなく、フィルタリング機構です——「モジュールが反応しない」ことを調査するときは、まず作用域のアイデンティティとモジュールのバインディングを確認してください。

- フィルタリングログは **TRACE** レベルでのみ表示されます（`core.scope.identity_denied` / `core.scope.denied`）、デフォルトのINFOでは痕跡は見えません
- フレームワークのハンドラー（コマンドディスパッチャー `scope_exempt=True`）は**モジュール次元**の影響を受けませんが、**アイデンティティ次元**の影響を受けます（イベント全体が破棄されているため）
- コマンド実行前に3番目のフィルタがあります：コマンドユーザーACL（拒否された場合は「権限不足」と返信、上記参照）
- 4番目のフィルタは**イベントオーバーライド**（下記参照）

> [!NOTE]
> **作用域フィルタリングとイベントの認領（claim）の関係**：2つの静かなフィルタは、ハンドラーの**スケジューリングの前に**発生します——フィルタでスキップされたハンドラーは実行されず、当然`event.done()` / `mark_processed()`の認領ステータスにも影響しません。イベントが認領されたかどうかは、**実行された**ハンドラー（コマンドの認領、返信の認領、明示的な呼び出し）によってのみ決まります；作用域の拒否自体は認領もブロックもせず（静かにスキップし、メッセージは残りの配分チェーンを完了します）。

> 作用域の設定、マッチングの構文、実行時のAPIは [作用域（scope）](../advanced/scope.md) を参照してください。

## イベントのオーバーライド：モジュールコードを変更せずに、任意のイベントタイプの動作を上書き

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

イベントハンドラーは登録時に宣言されたパラメータ（`pattern` / `regex` / `master` / `hidden` など）は**開発者のデフォルト**にすぎません。一括上書きシステムにより、ユーザーは**イベントタイプごとに**任意のモジュールの動作を上書きできます——OneBot12標準タイプ（meta / message / notice / request）とErisPulse拡張タイプ（command）は、それぞれ専用の上書き可能なパラメータを持ちます：

| イベントタイプ | 上書き可能なパラメータ | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | テキストのトリガー条件 + メッセージのサブタイプホワイトリスト |
| `notice` | `detail_types` / `pattern` / `regex` | 通知のサブタイプホワイトリスト + テキスト条件 |
| `request` | `detail_types` / `pattern` / `regex` | リクエストのサブタイプホワイトリスト + テキスト条件 |
| `meta` | `detail_types` | メタイベントのサブタイプホワイトリスト（connect / heartbeat など） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | コマンドの実装パラメータ（ユーザーが優先） |
| `acl`（command専用） | `allow` / `deny` | コマンドのユーザーのホワイトリスト/ブラックリスト（コマンド名のglob） |

```toml
# message：テキストのトリガー条件を上書き（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice：特定の通知のサブタイプのみを受信
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：実装パラメータを上書き（ユーザーが優先——制限または開放可能）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：コマンドのユーザーのホワイトリスト/ブラックリスト（globで全サブコマンドをカバー）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]

# ACLのデフォルト（false = より厳格なモード：ACLがなければ拒否）
acl_default_allow = true
```

実行時API（`from ErisPulse.Core.Event import overrides` または `sdk.Event.overrides`，
**タイプのサブネームスペース**——各タイプ対称の `set` / `get` / `delete` 3つの関数）：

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
- `detail_types`：イベントに`detail_type`がない場合は放行（未知のイベントを誤って殺さない）
- `pattern` / `regex`：テキストを持たないイベント（connect / heartbeatなど）は制約を受けず、直接放行
- `command`の上書きのキー`master`は同期的にストレージのキー`must_master`にマッピングされる；コマンドの無効化は`acl`のdenyに従う
- **キー名のマッピングの説明**：`overrides.command.set("My", "restart", master=True)`のパラメータ名`master`は単なる設定の別名で、実際のストレージのキー名と`get()`の返り値のキー名は**`must_master`**（`get()`の返り値は`{"must_master": true}`）に統一される——実行時に読み取るのはストレージのキーなので、`master`のキー名で取得しないでください
- 設定は変更されると即座に有効（ホットアップデート）、形式の検証がアラートされる（未知のパラメータ / 壊れた項目は無視）

## ルート制御：認領とブロッキング

> [!NOTE]
> `event.done()` / `event.mark_processed()` の `claim=` / `stop=` パラメータは ErisPulse **2.7.1+** が必要です。

ErisPulse は「認領」と「ブロッキング」の2つの正交な概念を分離し、`event.done()` で統一的に制御できるようにし、コマンド処理の周囲にログ、監査、権限などの観察層を重ねることができる。

**2つの概念の正確な定義**：

- **認領（claim）**：イベントがこのハンドラーによって処理されたことをマークする（`_processed` に書き込む）。コマンドディスパッチャーは、イベントが認領されたことを確認すると**重複を防ぐ**ために、そのイベントをスキップする——同じメッセージが複数のコマンドハンドラーに重複して処理されることを防ぐ。典型的な場面：コマンドがマッチした後に認領し、コマンドディスパッチャーが再介入しないようにする。
- **ブロッキング（stop）**：イベントが**より低い優先度**のハンドラーに伝播しないように阻止する（`_propagation_stopped` に書き込む）。より低い優先度のハンドラーは、このイベントを見ない。典型的な場面：より高い優先度のハンドラーがイベントを完全に処理したため、より低い優先度のハンドラーに処理をさせたくない。

| `event.done(...)` | 認領 | ブロッキング | 場面 |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | コマンド / ハンドラーの処理完了の標準的な方法 |
| `event.done(stop=False)` | ✔ | ✘ | 認領のみ、低優先度の観察者（ログ / 統計）が引き続き見えるようにする |
| `event.done(claim=False)` | ✘ | ✔ | ブロッキングのみ（例：ファイアウォール / リクエスト制限）、認領はしない |

`event.done(claim=, stop=)` は `event.mark_processed(claim=, stop=)` の別名で、パラメータと動作は完全に等価です。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 認領 + ブロッキング（コマンド処理完了の標準的な方法）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 認領のみ：低優先度のハンドラーは引き続き実行される（ログ / 統計）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # ブロッキングのみ：低優先度のハンドラーは実行されないが、認領はしない
```

### コマンドと返信の block 設定

**コマンドがヒットすると認領される**：メッセージが登録されたコマンド名（サブコマンド/エイリアス含む）に一致すると、その後の作用域や権限の判定に関係なく、認領され、デフォルトでブロッキングされる——権限で拒否されたコマンドは、低優先度のメッセージハンドラーに漏れることはない（「コマンドが拒否された後に on_message が再度反応する」ような二重応答を防ぐ）。

block 設定を解除して、低優先度の観察者（ログ / 審査 / 権限）がこれらのメッセージを見られるようにすることもできます：

```toml
[ErisPulse.event.command]
block = false   # コマンドメッセージは低優先度のハンドラーに流れる

[ErisPulse.event.wait_reply]
block = false   # wait_reply で消費された返信は低優先度のハンドラーに流れる
```

> 注意：`block` は**ブロッキング**（stop）のみを制御し、**認領**（claim）には影響しない——ヒットしたコマンドは決してメッセージハンドラーに重複して消費されることはない；コマンドにヒットしないメッセージは通常通りメッセージハンドラーに流れる。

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

### グループメンバーの増加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"欢迎新成员 {user_id} 加入群 {group_id}")
```

### グループメンバーの減少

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

アダプターがメタイベントを送信すると、フレームワークは自動的にBotの状態を追跡し、いつでも照会できます：

```python
from ErisPulse import sdk

# 某個 Bot 是否在線
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Bot 在线")

# 列出当前所有在线 Bot
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# 获取完整状态摘要
summary = sdk.adapter.get_status_summary()
```

## インタラクティブ処理

### reply メソッドを使って返信を送信

`event.reply()` メソッドは、@、返信などの機能をサポートする様々な修飾パラメータを備え、メッセージの送信が容易になります：

```python
# 簡単な返信
await event.reply("你好")

# さまざまなタイプのメッセージを送信
await event.reply("http://example.com/image.jpg", method="Image")  # 画像
await event.reply("http://example.com/voice.mp3", method="Voice")  # 音声

# @1人
await event.reply("你好", at_users=["user123"])

# @複数人
await event.reply("大家好", at_users=["user1", "user2", "user3"])

# 返信
await event.reply("返信内容", reply_to="msg_id")

# @全員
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
> **待機中でもコマンドは利用可能**（2.8.3+）：コマンドのプレフィックスで始まり、登録されたコマンドに一致するメッセージ（例：`/cancel`）は**コマンドとして実行**され、返信として扱われず、待機は継続する——ユーザーはいつでもキャンセル/切り替えでき、コマンドは実行後に返信を続けることができる。以前の動作で「テキストをすべて吸収する」必要がある場合は：設定 `ErisPulse.event.wait_reply.cmdpass = true`、または一回限り `wait_reply(cmdpass=True)`。

### バリデーション付きの返信待ち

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

### コールバック付きの返信待ち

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

ユーザーの確認または否定を待つ、自動的に組み込みの中英確認語を認識する：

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

ユーザーは選択番号または選択項目を返信できる：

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

**マージモード**：`merge_prompt=True` の場合、選択項目を提示メッセージに統合し、`method` で指定された方法で1つのメッセージとして送信する：

```python
# Markdown で統合された提示 + 選択項目を送信
choice = await event.choose(
    "## 请选择颜色\n{options}\n请回复编号",
    ["红色", "绿色", "蓝色"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` は選択項目の挿入位置を制御するプレースホルダ；指定しない場合はプロンプトの末尾に追加。`placeholder` パラメータでプレースホルダをカスタマイズ（例：`placeholder="[choices]"`）できる。`options_format="auto"`（デフォルト）は、`method` に応じて自動的にスタイルを選択：Markdown→無序リスト、Html→順序リスト、その他→テキストリスト。テキスト系メソッド（Text/Markdown/Htmlなど）はデフォルトで選択項目を末尾にマージし、非テキスト系メソッド（Imageなど）はデフォルトで2つのメッセージに分割する。

### フォーム収集 (collect)

複数ステップでユーザー入力を収集する：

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

### 任意イベントの待機 (wait_for)

条件を満たす任意のイベントを待つ、同一ユーザーに限らない：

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

インタラクティブな多段対話コンテキストを作成する：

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

内蔵メソッドに加えて、各プラットフォームアダプターはプラットフォーム固有のメソッドを登録し、プラットフォーム固有のデータにアクセスしやすくします。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # プラットフォームごとに固有メソッドを呼び出す
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram 固有メソッド
    elif platform == "email":
        subject = event.get_subject()           # 郵件固有メソッド
```

プラットフォームが特定のメソッドを登録しているかわからない場合は、各プラットフォームが登録したメソッドを確認できます：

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
        # 予期されるビジネスエラー
        await event.reply(f"パラメータエラー: {e}")
    except Exception as e:
        # 予期しないエラー
        sdk.logger.error(f"処理失敗: {e}")
        await event.reply("処理失敗、後で再試行してください")
```

### 2. ログ記録

```python
@message.on_message()
async def message_handler(event):
    user_id = event.get_user_id()
    text = event.get_text()
    
    sdk.logger.info(f"メッセージを処理: {user_id} - {text}")
    
    # モジュール独自のロガーを使用
    from ErisPulse import sdk
    logger = sdk.logger.get_child("MyHandler")
    logger.debug(f"詳細なデバッグ情報")
```

### 3. 条件処理

```python
@message.on_message(priority=0)
async def conditional_handler(event):
    """条件処理 - ハンドラー内で判定する"""
    # 特定のユーザーのメッセージだけを処理する
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # 特定のキーワードを含むメッセージだけを処理する
    if "キーワード" not in event.get_text():
        return
    
    await event.reply("条件が満たされた、メッセージを処理します")
```

## 次に進む

- **イベントオブジェクト自体を操作したい場合**：[Event 包装クラスの詳細](../developer-guide/modules/event-wrapper.md)を参照し、Event の全メソッドの公式リファレンスを確認してください。
- **より複雑なメッセージを送信したい場合**：[プラットフォーム特性ガイド](../platform-guide/README.md)で SendDSL チェーン式送信、送信ルール、バッチ構築について詳しく説明しています。[一般的なタスクの例](common-tasks.md)にはリトライ / タイムアウト / バッチの既成コードがあります。
- **機能を書き終えて設定とデプロイをしたい場合**：[ユーザー使用ガイド](../user-guide/)に進み、設定ファイルと CLI 管理について確認してください。