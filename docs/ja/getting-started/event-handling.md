# イベント処理入門

> [!TIP]
> **この記事を読むべきタイミング**：ロボットがメッセージ、コマンド、通知、リクエストに応答する必要があるとき、または返信の待機/複数回対話、コマンドが実行されない原因を調査する必要があるときに読む。フレームワークの設計を理解したい場合は、[基本概念](basic-concepts.md)を読むだけで十分です。不要な場合は飛ばしてください。

イベントハンドラーはロボットがユーザーのメッセージを理解し、反応する場所です。この記事では、5つのイベントタイプに応じて、直接コピーできる書き方を紹介し、パラメータ解析、権限、リクエスト制限、複数回対話などの実践的なシナリオをカバーします。

## イベントタイプの概要

ErisPulse は以下のイベントタイプをサポートしています：

| イベントタイプ | 説明 | 適用シナリオ |
|---------|------|---------|
| メッセージイベント | ユーザーが送信するすべてのメッセージ | チャットロボット、コンテンツフィルタ |
| コマンドイベント | コマンドプレフィックスで始まるメッセージ | コマンド処理、機能の入口 |
| 通知イベント | システム通知（友達追加、グループメンバー変更など） | メッセージの歓迎、ステータス通知 |
| リクエストイベント | ユーザーのリクエスト（友達リクエスト、グループ招待） | リクエストの自動処理 |
| メタイベント | システムイベント（接続、ハートビート） | 接続監視、ステータス確認 |

> 各タイプには、`notice.on_notice()` / `request.on_request()` / `meta.on_meta()` という汎用レジスタがあります。
> （すべてのイベントタイプを受け取る）；細分化されたデコレータ（例：`on_group_increase`）は、対応するサブタイプのみをサブスクライブし、細分化されたデコレータを優先して使用してください。

## メッセージイベントの処理

> **強く推奨**：イベントハンドラーの `event` パラメータに `Event` クラスの型注釈を追加することです。実行時に注釈がなくても動作します（フレームワークがイベントインスタンスを渡します）。注釈は IDE の補完と静的チェックに役立ちます。プロジェクトのルートディレクトリで `epsdk types` を実行して、型のスタブを生成することで、**モジュール/アダプタ独自のメソッド**の補完が得られます（[IDE補完](../getting-started/ide-completion.md)を参照）。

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
    await event.reply(f"あなたはこれらのユーザーを@しました: {mentions}")
```

### ワイルドカードと正規表現による監視

4つのメッセージデコレータ（`on_message` / `on_private_message` / `on_group_message` /
`on_at_message`）は、`pattern`（glob ワイルドカード）と `regex`（正規表現）をサポートしています。一致しないメッセージは**ハンドラーをトリガーしません**：

```python
from ErisPulse.Core.Event import Event
# glob ワイルドカード：* 任意の文字列、? 1文字、[seq] 文字集合
@message.on_message(pattern="サインイン*")
async def signin_handler(event: Event):
    await event.reply("サインイン成功")

# 正規表現：金額を一致させる
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"受信金額：{event.get_text()}")

# pattern と regex 両方指定 → 両方一致する必要がある
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` はこの2つのパラメータもサポートしています（[返信待機機能](../developer-guide/modules/event-wrapper.md#返信待機機能)を参照）。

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

### コマンドの別名

```python
@command(["help", "h"], aliases=["ヘルプ"], help="ヘルプ情報を表示")
async def help_handler(event):
    await event.reply("ヘルプ情報...")
```

ユーザーは以下のいずれかの方法で呼び出すことができます：
- `/help`
- `/h`
- `/ヘルプ`

### コマンドのパラメータ

```python
@command("echo", help="入力したメッセージを返す")
async def echo_handler(event):
    # コマンドパラメータを取得
    args = event.get_command_args()
    
    if not args:
        await event.reply("返信するメッセージを入力してください")
    else:
        await event.reply(f"あなたが言った: {' '.join(args)}")
```

パラメータは、大文字小文字の区別が無視されても、ユーザーの入力のまま保持されます（大文字小文字の区別が無視されても、コマンド名の一致はそのままです）。

### 宣言的パラメータとオプション（args= / options=）

手動でパラメータを解析するには、自分で型変換とエラーメッセージの提示を処理する必要があります。`args=` / `options=` を宣言すると、フレームワークは権限チェックが通過した後にコマンドパラメータを自動的に解析し、**名前でハンドラーに注入**します。ユーザーの入力が間違っている場合、フレームワークは自動的にローカライズされたエラーメッセージと使い方を表示し、エラーが発生することはありません。`/help <コマンド>` は自動的に使い方を表示します：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="サイコロを振る",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"{count}回 {sides}面のサイコロを振った、合計点数：{total}")
```

`args=` の位置パラメータの構文：`<count:int>` 必須、`[sides:int=6]` 任意（デフォルト値付き）。サポートされる型：

| 型 | 例 | 説明 |
|------|---------|------|
| `str` | `hello` | テキスト（デフォルト型） |
| `int` / `float` | `3` / `0.5` | 数値 |
| `bool` | `はい` / `yes` / `はい` / `да` / `true` / `no` / `キャンセル` | ブール値、対話確認（`Event.confirm()`）の確認語を再利用 |
| `literal` | `<mode:literal=fast|slow>` | 列挙、指定された値のみを許可；省略形はデフォルトで最初のものを使用 |
| `duration` | `90s`、`1h30m`、`1d` | 時間、秒に換算された float |
| `rest` | `<text:rest>` | 残りのすべてのテキスト（最後に位置する必要あり） |

`options=` オプションは辞書形式で宣言されます：キーはハンドラーのパラメータ名、値はフラグ形式（複数の別名は `/` で区切る）。注釈が `bool` のパラメータはブールフラグ（存在すれば `True`）です；それ以外（デフォルトは `str`）は値付きオプションで、`--label hello` と `--label=hello` の両方の値をサポートし、型はハンドラーの注釈に従います。オプションは最初に認識され、残りのトークンは `args=` で解析されます（`rest` はオプションを除外した残りのテキストをカバーします）。

**動作の要点**：

- 権限チェックはパラメータ解析より先に行われます——権限のないユーザーはトリガーされません
- 解析失敗（型が一致しない / パラメータが不足 / パラメータが多すぎる / 未知のオプション）は、ローカライズされたエラーメッセージと使い方を自動的に返し、コマンドは認識されます
- 宣言されたパラメータ名はハンドラーの署名に存在する必要があります、そうでなければ登録時に `ValueError` が発生します
- `args=` / `options=` を宣言しないコマンドは、動作が完全に変わりません（後方互換性）

### コマンドの管理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手動でクールダウン、リクエスト制限、使用制限、廃止通知を宣言することで、これらを置き換えることができます。これらは任意の組み合わせで使用できます。

**クールダウン**——時間形式は `args=` の `duration` 型と同じです（例: `"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今日のサインイン済み")
async def daily_handler(event):
    await event.reply("サインイン成功！")
```

**リクエスト制限**——スライディングウィンドウの宣言 `"回数/時間"`（例: `"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("検索結果")
```

**使用制限**——期間内の総回数の上限（例: `"100/day"`、`"10/hour"`、`"500/30d"`）、超過した場合は実行を拒否します：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日の翻訳回数が上限に達しました")
async def translate_handler(event):
    ...
```

クールダウン/リクエスト制限とは異なり、使用制限のカウントは**永続化**されます（KVキー `erispulse.usage.<key>`、再起動しても失われません）：
ストレージが利用できない場合は、自動的にメモリ内カウントに退化し、警告が出ます（この場合、使用制限は再起動時にリセットされます）。カウントは使用制限の期間が切り替わるたびにリセットされ、モジュールがアンロードされたときにクリアされます。

**廃止**——呼び出すと、廃止文案が自動的に返され、`deprecated_reject=True` で実行を拒否します：

```python
@command("oldcmd", deprecated="新しいコマンド /newcmd を使用してください", deprecated_reject=True)
async def old_handler(event): ...
```

キー粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（デフォルト、同一ユーザーが共有）、
`"session"`（同一セッションが共有、同じグループのように）、`"global"`（すべてのユーザー、すべてのセッションが共有）。

**動作の要点**：

- クールダウン / リクエスト制限 / 使用制限がヒットした場合、デフォルトでは**静かに破棄**（対称的なスコープで静かに）されます；`cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` を宣言した場合、ヒットしたらその文案を返します
- コマンドがヒットした時点で認識されます——管理がヒットしたコマンドは、低い優先度のメッセージハンドラーに漏れることはありません
- 管理判定は、すべての権限チェックとパラメータ解析が完了し、実行前に位置します：権限のないユーザーはトリガーされず、パラメータエラーは消費されません
- クールダウンとリクエスト制限を同時に宣言した場合、クールダウンが先に判定されます（クールダウンがヒットしてもリクエスト制限のウィンドウは占有されません）；使用制限はクールダウン/リクエスト制限の判定後に位置します
- `deprecated=` はデフォルトで返信文案を返した後、**処理を継続**します；`deprecated_reject=True` で処理を拒否します（`command.executed` フックは `success=False, error="deprecated"` を記録します）
- `/help` リストと単一コマンドのヘルプは、廃止マークと文案を自動的に表示します
- クールダウンとリクエスト制限の状態はプロセス内メモリに保持され、モジュールがアンロードされたときに自動的にクリアされます；プロセス間共有/再起動時の永続化は対象外です（**使用制限のカウントは除く**——ストレージに永続化されます、上記参照）
- 登録時に宣言を検証します（fail-fast）：文法が不正、キー粒度がホワイトリスト値ではない、reply が主宣言と併用されていない場合は `ValueError` を投げます

### ハンドラーのリクエスト制限（throttle=）と防抖（debounce=）

メッセージハンドラーのスパム防止宣言——同じキーのイベントは、間隔内では1件のみ処理され、それ以外は静かに破棄されます：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

防抖とリクエスト制限は補完的です：**ウィンドウ内では最後の1件のみ実行**され、前の待機中のタスクは自動的にキャンセルされます（検索連想など「入力停止後に処理する」ようなシナリオに適しています）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
はすべてサポートしています；`throttle_key=` / `debounce_key=` はコマンド管理と同じキー粒度
（user / session / global）で、時間形式は `duration` と同じです。リクエスト制限と `pattern=` /
`regex=` などの既存の条件は重複して効果を発揮します（すべて満たす場合にのみトリガー）；間隔内では破棄され、TRACEログのみ記録されます；
宣言は登録時に検証されます；`throttle=` と `debounce=` は意味的に排他的です（同時に宣言すると `ValueError` を投げます）。

> **防抖は途中で処理を中断しない**：待機ウィンドウを越えていない未実行タスクはキャンセルされるだけです；すでに越えていて実行中のハンドラーは、新しいイベントによってキャンセルされません（途中で await が発生して部分的な副作用が発生しないようにします）。

### 依存注入（Depends）

共通の依存（データベースセッション、設定の読み取りなど）は依存関数として抽出でき、ハンドラーは
`Depends(依存関数)` をデフォルト値として宣言し、フレームワークはコンテキストオブジェクトを使って依存関数を自動的に呼び出し、名前で注入します：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

デフォルトで**リクエストレベルのキャッシュ**が有効です：同じイベントの配信内では、同じ依存関数は1回だけ解析され、すべての注入ポイントで結果を共有します（`get_db` が1回のイベント内で1回だけデータベースセッションを確立するように）。リクエスト間では自動的に再利用されません。`Depends(get_db, use_cache=False)` で個々の依存のキャッシュを無効にできます。

フレームワークの注入ポイントをすべてカバーします——コマンドハンドラー、イベントハンドラー（`message.on_message()` など）、ライフサイクルフック（`sdk.lifecycle.on`）、SSEルートハンドラー。依存関数の最初の引数は注入ポイントのコンテキストオブジェクト（イベントの場合は `Event`、ライフサイクルの場合は `data`、ルートの場合は `HttpRequest` / `SseEmitter`）です；同期と非同期の依存関数を宣言できます。

**他のモジュールのサービスを宣言する**（構文糖）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(モジュール名, メソッド名, *固定引数)` は、依存関数内で `sdk.module.call(...)` を呼び出すのと同等です。モジュールのインスタンス化（`__init__`）は対象外です——インスタンス化時にはコンテキストオブジェクトがありません。FastAPI でホストされている HTTP ルートは FastAPI の元の `fastapi.Depends` を使用してください。

**動作の要点**：

- 登録時に宣言を検証します（fail-fast）：依存が呼び出せない、または `args=` / `options=` パラメータと重複する場合は `ValueError` を投げます
- 依存関数が投げた例外は、ハンドラー自身の例外と同じ口径で処理されます（コマンドは自動的にエラーを返します）
- `Depends` を宣言しないハンドラーはゼロオーバーヘッドです（配信時にリフレクションがありません）
- ライフサイクルフックが `lifecycle.emit_sync` によってトリガーされ、非同期の依存（`Depends.module` を含む）が宣言されている場合、フックはイベントループで全体的にスケジュールされ、`emit_sync` が完了していないことを保証しません；同期エントリ `sdk.module.disable()` が呼び出された `on_unload` は同期依存を使用する必要があります
- FastAPI でホストされている HTTP ルートは FastAPI の元の `fastapi.Depends` を使用してください

### コマンドグループ

```python
@command("admin.reload", group="admin", help="モジュールを再読み込み")
async def reload_handler(event):
    await event.reply("モジュールが再読み込まれました")

@command("admin.stop", group="admin", help="ロボットを停止")
async def stop_handler(event):
    await event.reply("ロボットが停止しました")
```

`group` パラメータはヘルプリストの分類にのみ使用されます；上記の例では `admin.reload` は**全体のコマンド名**（ドットは命名スタイルだけで、ユーザーは `/admin.reload` を入力する必要があります）です。

### サブコマンド

コマンド名は**スペースで区切られた複数トークン形式**をサポートし、`/admin add`、`/admin user ban` のようなサブコマンドを実現します：

```python
@command("admin", help="管理コマンド")
async def admin_handler(event):
    await event.reply("使用法：/admin add | /admin remove")

@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"管理者を追加しました: {target}")

@command("admin remove", aliases=["a remove"], help="管理者を削除")
async def admin_remove_handler(event):
    await event.reply("管理者を削除しました")
```

マッチングルール（**最長プレフィックスマッチ**）：

- `/admin add x` は `admin add` に優先的にマッチし、`event.get_command_args()` は `["x"]` を返します（サブコマンド名の後のパラメータ）
- `admin` だけが登録されている場合、`/admin add x` は `admin` にマッチし、`get_command_args()` は `["add", "x"]` を返します（歴史的な動作は変更されません）
- 別名は複数トークン形式（例：`a remove`）もサポートし、単一トークンの別名（例：`a`）もサブコマンドに指定できます
- 父子コマンドが同時に登録されている場合、未登録のサブコマンド入力（例：`/admin list x`）は親コマンドに落とされます

**権限継承**：サブコマンドが `permission` を宣言していない場合、自動的に祖先コマンドで最近宣言された権限を継承します——`/admin` を保護すれば、その下のすべてのサブコマンドも自動的に保護されます；サブコマンド自身が宣言した権限が優先されます：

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

注意：`master=True` と `hidden` は**継承されません**、必要時にサブコマンドで個別に宣言してください；ユーザー ACL（ホワイトリスト/ブラックリスト）はコマンドの完全な名前でマッチし、glob ルール（例：`"admin*"`）はサブコマンド全体をカバーできます。

`/help` のコマンド一覧では、サブコマンドは表示可能な親コマンドの下にインデントされて表示されます（`admin` → `admin add` は1段階インデント、`admin user` → `admin user ban` は2段階インデント）。

### コマンドの権限とアクセス制御

コマンドの権限は3層に分かれており、上から下へ順に判定されます（**上層が拒否すると下層は見られません**）：

```python
# ① コマンドの権限 ACL（ユーザー側の設定）：コマンドごとのユーザーのホワイトリスト/ブラックリスト、拒否時は「権限不足」を返す
# ② master=True —— フレームワークのオーナーのみ実行可能（フレームワークが自動的にチェックし、拒否時は「権限不足」を返す）
@command("restart", master=True, help="モジュールを再起動")
async def restart_handler(event):
    await event.reply("モジュールが再起動されました")

# ③ permission=呼び出し関数 —— コマンド自身の制御ロジック（True を返す場合にのみ実行）
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="管理パネル")
async def panel_handler(event):
    await event.reply("管理パネルへようこそ")
```

**コマンドのユーザー ACL**（`ErisPulse.event.overrides.acl`）：ユーザーは任意のコマンドにユーザーのホワイトリスト/ブラックリストを設定でき、コマンド名は正確または glob モード（例：`"roll*"`）で、拒否時は「権限不足」を返すことができます：

```toml
# config.toml —— restart を 123456 にのみ許可；666 は一律拒否
[ErisPulse.event.overrides.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

`event.command.acl` / `event.command.default_allow` 下に記述しても効果がありません：コマンドのロード時にこれらのキーが検出されると、`event.overrides.*` への移行を警告するメッセージが表示されます。

判定順序：`deny` がヒット → 拒否；`allow` が空でヒットしない → 拒否；ACL が設定されていない場合は `event.overrides.acl_default_allow` に従います（`false` = シャープモード、ACL がない場合は拒否；`true` の場合はデフォルトで `master=True` / `permission` が使用されます）。実行時 API（コマンド名は glob に対応）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 許可リスト
command.deny_user("restart", "onebot11", "666")       # 拒否リスト
command.remove_acl("restart")                          # ホワイトリスト/ブラックリストを削除
command.get_acl("restart")                             # 現在のリストを取得
```

> コマンドハンドラーはイベントパッケージからインポートされます：`from ErisPulse.Core.Event import command`；
> SDK イベントパッケージからもアクセスできます：`sdk.Event.command`（これらは同一のシングルトンです）。
> モジュール内で通常はコマンドデコレータからインポートされます（`from ErisPulse.Core.Event import command`）。

コマンドやユーザー間の**イベントレベル**のアクセス制御（特定の人の、特定のグループの、特定の Bot のメッセージを受け取るかどうか）
は、スコープの**アイデンティティ次元**（`scope.identity`）を通じて行います；**モジュールレベル**の利用性（どのモジュールが使えるか）
は、スコープの**モジュール次元**（`scope.platforms / bots / sessions`）を通じて行います。
詳細は[スコープ（scope）](../advanced/scope.md)を参照してください。

> おすすめ：コマンド内部でビジネスロジックを連動させるには `master=True` / `permission` を使用します；ユーザー/グループごとのアクセス制御にはスコープのアイデンティティ次元を使用します；モジュールの利用性を制御するにはスコープのモジュール次元を使用します。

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

### 並列イベント処理

ErisPulse のイベントシステムは**同じ優先度で並列、異なる優先度では直列**のスケジューリングモデルを採用しています：

```
イベント到着
    ↓
priority=10 組: [ハンドラーC || ハンドラーD] 並列 → 結果を結合
    ↓ (中断されない場合)
priority=0 組: [ハンドラーA || ハンドラーB] 並列 → 結果を結合
    ↓
...
```

- **同じ優先度で並列**：同じ優先度の複数のハンドラーが同時に実行され、処理量が向上します
- **異なる優先度で直列**：異なる優先度のグループは順番に実行されます（数値が大きいほど先に実行）、高優先度のハンドラーが先に実行されるようにします
- **Copy-On-Write**：ハンドラーが変更しない場合はコピーを作成せず、処理量がゼロになります
- **競合処理**：同じ優先度の複数のハンドラーが同じフィールドを変更した場合、最後に変更された値を使用し、警告ログを記録します
- **中断機構**：任意のハンドラーが `event.done()`（デフォルト）または `event.done(claim=False)` を呼び出した後、低優先度のグループをスキップします。認知とブロッキングの違いは下記の[「リンク制御：認知とブロッキング」](#リンク制御認知とブロッキング)を参照してください。

```python
# 例：同じ優先度のハンドラーが並列実行
@message.on_message(priority=0)
async def handler_a(event):
    # タスクAを処理
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # handler_a と並列に実行
    event['result_b'] = process_b()

# 異なる優先度で直列実行
@message.on_message(priority=10)
async def handler_c(event):
    # 一番優先度が高い、最初に実行
    pass
```

> **並列上限**：すべてのマッチするハンドラーのタスクは**即座に作成**されますが、シグナルマニュアルによって**同時に実行される数**が制限されます。デフォルト上限は **64**（`ErisPulse.framework.handler_max_concurrency`、ホットアップデート可能）です。上限を超えたタスクはシグナルマニュアルで待ち、前のタスクが完了したら進みます。イベントのピーク時にはこれが「圧力調整弁」になります。
>
> **遅延ログ**：個々のハンドラーが1秒以上かかる場合、フレームワークはログに警告を出します（`handler_slow`）。`wait_reply` の待機時間は処理時間から除外され、ユーザーの返信を待つことで誤った遅延として表示されません。

## ミドルウェア：配信前の変更または拒否

ミドルウェアはイベント配信**の前**に順序で実行され、ファイアウォール、リクエスト制限、イベントの脱敏などの正統な実装ポイントです：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 拒否：イベントは破棄され、どのハンドラーにも渡らず、出力副作用もありません
    data["checked"] = True    # データを返す：イベントの負荷を変更（従来の動作と一致）
    # Noneを返す：配信を放行、負荷は変更されない（従来の動作）
    return data
```

| 戻り値 | 行動 |
|--------|------|
| `False` | **拒否**：イベントは即座に破棄され、どのハンドラーにも渡されません |
| `dict` | 変更されたイベントの負荷で配信を継続します |
| `None` | 放行、負荷は変更されません |

拒否された場合、フレームワークはTRACEログを出力し、`adapter.event.blocked`ライフサイクルフックをトリガーします（ミドルウェア名と完全なイベントを含む）、ユーザーが「イベントが反応しなかった理由」を監査できます。

## コマンドの配分決定チェーン：なぜコマンドが実行されないのか

メッセージコマンドは、**コマンドテキストの判定**（プレフィックスの一致、その後に@メンションの所属：`must_at_bot` は本アカウントを@することを要求、`ignore_other_mentions` はデフォルトで有効—メッセージが@他のアカウントで始まっている場合、マッチしません、コマンドパラメータ内の@（例：`/ban @某人`）は影響を受けません）→ コマンド名/別名の一致（一致しなかった場合、スペルミスの提案付き）→ 一致した時点で認知 → スコープ → ユーザー ACL → メイン → 権限 → クールダウン/リクエスト制限 → 使用制限（usage）→ 廃止（deprecated, notice/rejected）→ パラメータの解析 → 実行**（ミドルウェアはイベント層で拒否できる、上記参照）**。この中の1つでも満たされない場合、処理は中断されます；管理がヒットした場合（クールダウン/リクエスト制限/使用制限）はデフォルトで静かに破棄されます、権限拒否はユーザーに返信します、廃止は宣言に従って返信または拒否します。

テスト中は `ErisPulse-Testing` の `dispatch()` はこの決定チェーンを直接返します（`DispatchTrace`、`trace.explain()` は行ごとの因果を出力）、本番環境では `ErisPulse.Core.Event.start_dispatch_trace()` を使って同じ記録を収集できます。trace は `must_at_bot` / @所属の拒否時に、まずアダプタ変換層が mention セグメント（`user_id` を持つ）とイベント `self` フィールドを生成したかどうかを確認します——これらの欠如は[イベント変換器 - @所属判定のイベント契約](../developer-guide/adapters/converter.md#@所属判定のイベント契約)を参照してください。

また `ErisPulse.runtime` は3つの診断 API を提供します：`explain_module(モジュール名)` は「モジュールがなぜロードされなかったのか」を回答します（未登録 / 遅延ロード / 設定で無効 / 依存が不足 / SDK バージョンが満たさない、順に原因を示します）、`explain_event(イベント)` は「イベントがなぜ反応しなかったのか」を回答します（アダプタが登録されていない / アイデンティティがブラックリスト / モジュールセッションが遮断 / コマンドが一致しない）、`explain_trace(trace_id)` は「このメッセージが返信されなかった理由」を回答します——trace-id からセッションのトランスクリプトを集めて完全な入出力のタイムラインを出力し、返信されたか / 未返信 / トランスクリプトが有効化されていないかを示します；`format_report()` で人間が読める結論をレンダリングします。`explain_trace` は[セッショントランスクリプト](../advanced/transcript.md)に依存しており、有効化されていない場合は空の結果ではなく、その結論を明確に返します。

## スコープフィルタリング：なぜ私のモジュールがメッセージを受け取らないのか

イベントが到着した後、2つの**静かな**フィルタがあります（返信もエラーも出ません）：

1. **アイデンティティ次元**（`ErisPulse.scope.identity`）：イベントが分発入口に到達したとき、ユーザー > グループ > Bot > アダプタの順に判定されます。
   拒否された**イベント全体**は直接破棄され、どのハンドラー（コマンド分発器を含む）もトリガーされません。
2. **モジュール次元**（`ErisPulse.scope`）：イベントが特定のモジュールのハンドラー/コマンドに到達したとき、セッション > Bot > プラットフォームの順に判定されます。
   **通過しない場合は静かにスキップされます**。

```toml
# 例1：特定のグループのすべてのメッセージを伝播しない
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：MyModuleを特定のBotにブロック
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

この場合、グループのメッセージが到着したときに、`MyModule` のコマンドとイベントハンドラーは**すべてスケジューリングされません**。これはバグではなく、フィルタリング機構です——「モジュールが反応しない」ことを調査するときは、まず作用域のアイデンティティとモジュールのバインディングを確認してください。

- フィルタリングログは **TRACE** レベルでのみ表示されます（`core.scope.identity_denied` / `core.scope.denied`）、デフォルトの INFO では痕跡が見えません
- フレームワークレベルのハンドラー（コマンド分発器 `scope_exempt=True`）は**モジュール次元**の影響を受けませんが、**アイデンティティ次元**の影響を受けます（イベント全体が破棄されているため）
- コマンド実行前に3番目のフィルタがあります：コマンドユーザー ACL（拒否時は「権限不足」と返す、上記参照）
- 4番目のフィルタは**イベント上書き**（下節参照）

> [!NOTE]
> **作用域フィルタリングとイベント認知（claim）の関係**：2つの静かなフィルタはハンドラーの**スケジューリング前**に発生します——フィルタでスキップされたハンドラーは実行されず、認知状態に影響しません。イベントが認知されたかどうかは、**実行された**ハンドラー（コマンドが認知、返信が認知、明示的に呼び出された）によってのみ決定されます；作用域拒否自体は認知もブロックもしません（静かにスキップされ、メッセージは残りの配分チェーンを完了します）。

> 作用域の設定、マッチングの文法、実行時 API は [作用域（scope）](../advanced/scope.md) を参照してください。

## イベント上書き：モジュールのコードを変更せずに、任意のイベントタイプの動作を上書き

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

イベントハンドラーは登録時に宣言されたパラメータ（`pattern` / `regex` / `master` / `hidden` など）は**開発者側のデフォルト**に過ぎません。
一括上書きシステムにより、ユーザーは**イベントタイプ**ごとに任意のモジュールの動作を上書きできます——OneBot12 標準タイプ
（meta / message / notice / request）と ErisPulse 拡張タイプ（command）はそれぞれ独自の上書き可能なパラメータを持っています：

| イベントタイプ | 上書き可能なパラメータ | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | テキストトリガー条件 + メッセージサブタイプホワイトリスト |
| `notice` | `detail_types` / `pattern` / `regex` | 通知サブタイプホワイトリスト + テキスト条件 |
| `request` | `detail_types` / `pattern` / `regex` | リクエストサブタイプホワイトリスト + テキスト条件 |
| `meta` | `detail_types` | メタイベントサブタイプホワイトリスト（connect / heartbeat など） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | コマンド実装パラメータ（ユーザー優先） |
| `acl`（command専用） | `allow` / `deny` | コマンドユーザーホワイトリスト/ブラックリスト（コマンド名 glob） |

```toml
# message：テキストトリガー条件を上書き（コード内の条件と AND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "雑談*"

# notice：特定の通知サブタイプのみを受信
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：実装パラメータを上書き（ユーザー優先——絞るか、広げるか）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：コマンドユーザーホワイトリスト/ブラックリスト（コマンド名 glob）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]

# ACL デフォルト（false = シャープモード：ACL がない場合は拒否）
acl_default_allow = true
```

実行時 API（`from ErisPulse.Core.Event import overrides` または `sdk.Event.overrides`，
**タイプサブネームスペース**——各タイプに対称的な `set` / `get` / `delete` 3つのセット）：

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="雑談*")   # message テキスト条件
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # コマンドパラメータ
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # コマンドユーザーブラックリスト

overrides.message.get("ChatModule")     # {"pattern": "雑談*"}
overrides.message.delete("ChatModule")  # 開発者デフォルトに戻す
```

- 上書き条件とハンドラーのコード内の条件は**同時に有効**（AND 論理）；`command` パラメータは開発者宣言と**深くマージ**（上書きが優先）
- `detail_types`：イベントに `detail_type` がない場合は許可（未知のイベントを誤って破棄しない）
- `pattern` / `regex`：テキストのないイベント（connect / heartbeat など）は制約を受けず、直接許可
- `command` 上書きキー `master` は同期ストアキー `must_master` にマッピング；コマンドの無効化は `acl` deny で行う
- **キー名のマッピング説明**：`overrides.command.set("My", "restart", master=True)` のパラメータ名
  `master` は設定の別名で、実際のストアキーと `get()` で返されるキー名は統一して **`must_master`**
  （`get()` は `{"must_master": true}` を返す）——実行時の判断はストアキーを読み取るので、
  `master` キー名で読み取らないでください
- 設定は即座に有効（ホットアップデート）、形式検証で警告（未知のパラメータ / 壊れた項目は無視）

## リンク制御：認知とブロッキング

> [!NOTE]
> `event.done()` / `event.mark_processed()` の `claim=` / `stop=` パラメータは ErisPulse **2.7.1+** が必要です。

ErisPulse は「認知」と「ブロッキング」の2つの正交的な概念を分離し、`event.done()` で統一的に制御します。これにより、コマンド処理の周囲にログ、監査、権限などの観察層を重ねることができます。

**2つの概念の正確な定義**：

- **認知（claim）**：イベントがこのハンドラーによって処理されたことをマークします（`_processed` に書き込み）。コマンド分発器は認知されたイベントを見ると**重複を避ける**——同じメッセージが複数のコマンドハンドラーに処理されないようにします。典型的なシナリオ：コマンドがマッチした後に認知し、コマンド分発器が再介入しないようにします。
- **ブロッキング（stop）**：イベントを**より低い優先度**のハンドラーに伝播させないようにします（`_propagation_stopped` に書き込み）。より低い優先度のハンドラーはこのイベントを見ません。典型的なシナリオ：より高い優先度のハンドラーがイベントを完全に処理したので、より低い優先度のハンドラーに処理させたくない。

| `event.done(...)` | 認知 | ブロッキング | シナリオ |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | コマンド / ハンドラーが処理完了した標準的な方法 |
| `event.done(stop=False)` | ✔ | ✘ | 認知のみ、低優先度の観測者（ログ / 統計）が引き続き確認できるように |
| `event.done(claim=False)` | ✘ | ✔ | ブロッキングのみ（ファイアウォール / リクエスト制限）、認知はしない |

`event.done(claim=, stop=)` は `event.mark_processed(claim=, stop=)` の別名で、パラメータと動作は完全に等価です。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 認知 + ブロッキング（コマンド処理完了の標準的な方法）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 認知のみ：低優先度は引き続き実行される（ログ / 統計）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # ブロッキングのみ：低優先度は実行されないが、認知はしない
```

### コマンドと返信の block 設定

**コマンドがマッチしたら認知**：メッセージが登録されたコマンド名（サブコマンド/別名を含む）にマッチすると、権限の判定結果に関わらず、認知され、デフォルトでブロッキングされます——権限拒否されたコマンドは、低優先度のメッセージハンドラーに漏れることはありません（「コマンドが拒否された後に on_message が1回反応する」二重反応を防ぐ）。

ブロッキングを解除して、低優先度の観測者（ログ / 審査 / 権限）がこれらのメッセージを見られるようにするには、設定を変更します：

```toml
[ErisPulse.event.command]
block = false   # コマンドメッセージは低優先度のハンドラーに流れる（認知は影響しない、重複消費はしない）

[ErisPulse.event.wait_reply]
block = false   # wait_reply で消費された返信は低優先度のハンドラーに流れる
```

> 注意：`block` は**ブロッキング**（stop）のみを制御し、**認知**（claim）には影響しません——マッチしたコマンドは決してメッセージハンドラーに重複消費されることはありません；コマンドにマッチしないメッセージは通常通りメッセージハンドラーに流れる。

## 通知イベントの処理

### 友達追加

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "新朋友"
    await event.reply(f"新朋友 {nickname} さん、友達追加ありがとうございます！")
```

### グループメンバー増加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"グループ {group_id} に {user_id} さんが新しく加入しました")
```

### グループメンバー減少

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"グループ {group_id} から {user_id} さんが退出しました")
```

## リクエストイベントの処理

### 友達リクエスト

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"友達リクエストを受け取りました: {user_id}, 附言: {comment}")
    
    # アダプタ API を使ってリクエストを処理することもできます
    # 具体的な実装は各アダプタのドキュメントを参照してください
```

### グループ招待リクエスト

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"グループ {group_id} の招待を {user_id} さんから受け取りました")
```

## メタイベントの処理

### 接続イベント

```python
from ErisPulse.Core.Event import meta

@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"{platform} プラットフォームが接続されました")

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

アダプタがメタイベントを送信すると、フレームワークは自動的に Bot の状態を追跡し、いつでも照会できます：

```python
from ErisPulse import sdk

# 特定の Bot がオンラインかどうかを確認
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Bot はオンラインです")

# 現在オンラインのすべての Bot をリストアップ
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# 完全な状態の要約を取得
summary = sdk.adapter.get_status_summary()
```

## インタラクティブな処理

### reply メソッドを使って返信を送信

`event.reply()` メソッドは、@、返信などの機能をサポートする様々な修飾パラメータを提供します：

```python
# 簡単な返信
await event.reply("こんにちは")

# 異なるタイプのメッセージを送信
await event.reply("http://example.com/image.jpg", method="Image")  # 画像
await event.reply("http://example.com/voice.mp3", method="Voice")  # 音声

# 単一ユーザーを@する
await event.reply("こんにちは", at_users=["user123"])

# 複数ユーザーを@する
await event.reply("みんなこんにちは", at_users=["user1", "user2", "user3"])

# メッセージを返信する
await event.reply("返信の内容", reply_to="msg_id")

# 全体を@する
await event.reply("お知らせ", at_all=True)

# 組み合わせ：@ユーザー + 返信メッセージ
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
        await event.reply("タイムアウトしました、もう一度入力してください。")
```

> [!TIP]
> **待機中のコマンドはまだ実行可能**（2.8.3+）：コマンドプレフィックスで始まり、既存のコマンドにマッチするメッセージ（例：`/cancel`）は、**返信内容としてではなくコマンドとして実行**され、待機は中断されません——ユーザーはいつでもキャンセル/切り替えでき、コマンド実行後も返信を続けることができます。以前の「すべてのテキストを待機する」挙動が必要な場合：設定 `ErisPulse.event.wait_reply.cmdpass = true`、または一時的に `wait_reply(cmdpass=True)` を使用してください。

### 検証付きの待機返信

```python
@command("age", help="年齢を尋ねる")
async def age_handler(event):
    def validate_age(event_data):
        """年齢が有効か検証する"""
        try:
            age = int(event_data.get_text())
            return 0 <= age <= 150
        except ValueError:
            return False
    
    await event.reply("あなたの年齢を入力してください (0-150):")
    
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
@command("confirm", help="操作を確認")
async def confirm_handler(event):
    async def handle_confirmation(reply_event):
        text = reply_event.get_text().lower()
        
        if text in ["はい", "yes", "y"]:
            await event.reply("操作が確認されました！")
        else:
            await event.reply("操作がキャンセルされました。")
    
    await event.reply("この操作を実行しますか？(はい/いいえ)")
    
    await event.wait_reply(
        timeout=30,
        callback=handle_confirmation
    )
```

### 確認対話 (confirm)

ユーザーの確認/否定を待つ、ビルトインの日本語/英語の確認語を自動的に認識する：

```python
@command("confirm", help="操作を確認")
async def confirm_handler(event):
    if await event.confirm("この操作を実行しますか？"):
        await event.reply("確認済み、実行中...")
    else:
        await event.reply("キャンセルされました")

# 自定义确认词
if await event.confirm("続ける？", yes_words={"go", "続ける"}, no_words={"stop", "停止"}):
    pass
```

### 選択メニュー (choose)

ユーザーは選択番号または選択項目を入力できます：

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
        await event.reply("タイムアウトしました")
```

**マージモード**：`merge_prompt=True` の場合、選択肢をプロンプトに統合し、指定された `method` で1つのメッセージとして送信します：

```python
# Markdown でプロンプトと選択肢を統合して送信
choice = await event.choose(
    "## 色を選択してください\n{options}\n番号を入力してください",
    ["赤", "緑", "青"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` は選択肢の挿入位置を制御します；記述しない場合はプロンプトの末尾に追加されます。
> `placeholder` パラメータでカスタムプレースホルダを指定できます（例：`placeholder="[選択肢]"`）。
> `options_format="auto"`（デフォルト）は、`method` に応じてスタイルを自動選択します：Markdown なら箇条書き、Html なら順序付きリスト、それ以外はテキストリスト。
> テキスト系メソッド（Text/Markdown/Html など）はデフォルトで選択肢を末尾に統合します；画像系メソッドはデフォルトで選択肢を2つのメッセージに分割します。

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
        await event.reply("登録にタイムアウトまたは入力が無効です")
```

### 任意のイベントを待つ (wait_for)

特定の条件を満たす任意のイベントを待つ、同一ユーザーに限らない：

```python
@command("wait_member", help="新メンバーを待つ")
async def wait_member_handler(event):
    await event.reply("グループメンバーの加入を待っています...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"新メンバーを歓迎します：{evt.get_user_id()}")
    else:
        await event.reply("待機がタイムアウトしました")
```

### 複数回対話 (conversation)

インタラクティブな複数回対話のコンテキストを作成します：

```python
@command("survey", help="アンケート調査")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("アンケートにようこそ！")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("対話がタイムアウトしました、さようなら！")
            break
        
        text = reply.get_text()
        
        if text == "終了":
            await conv.say("さようなら！")
            break
        
        await conv.say(f"あなたが言った：{text}、続けてくださいまたは「終了」で終了")
```

### 内置確認語

ErisPulse は中英の確認語の集合を内蔵しています：

- **確認語** (`CONFIRM_YES_WORDS`): はい、yes、y、確認、確定、好、いい、ok、true、対、うん、行、同意、大丈夫、など...
- **否定語** (`CONFIRM_NO_WORDS`): 否、no、n、取消、不、不要、不行、cancel、false、错、拒绝、不可以、など...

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

ビルトインメソッドのほか、各プラットフォームアダプタはプラットフォーム固有のメソッドを登録し、プラットフォーム固有のデータにアクセスするのに便利です。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # プラットフォームに応じて固有メソッドを呼び出す
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram 固有メソッド
    elif platform == "email":
        subject = event.get_subject()           # メール固有メソッド
```

プラットフォームが特定のメソッドを登録しているかどうかは、確認できます：

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> 各プラットフォームが登録した固有メソッドは、対応する[プラットフォームドキュメント](../platform-guide/)を参照してください。

## イベント添付ファイルの直接取得

ユーザーが送信した画像 / 音声 / 動画 / ファイルは、メッセージセグメントを解析したり、file_id と URL を区別したり、ダウンロードを橋渡ししたりする必要がありません。イベントオブジェクトは3つのメソッドを提供します：

| メソッド | 戻り値 | 解析と I/O |
|------|------|------|
| `event.files` | 原始メディアセグメントの参照リスト | 解析ゼロ、I/Oゼロ |
| `await event.get_files(type="data")` | 全ての添付アイテムのリスト | 初回解析して `ep:` リソースに落とし込み、以降はイベントインスタンスのキャッシュを共有 |
| `await event.get_file(type="data")` | 最初の添付アイテム；メディアセグメントがない場合は `None` | `get_files` とキャッシュを共有 |

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def handle_file(event: Event):
    for seg in event.files:              # 原始メディアセグメントの参照、解析ゼロ、I/Oゼロ
        sdk.logger.debug(seg["type"])

    files = await event.get_files()      # 全ての添付ファイル（バイト列）
    for f in files:
        if "error" in f:                 # 単一セグメントの解析失敗は他の添付ファイルに影響しない
            sdk.logger.warning(f"添付ファイルの解析に失敗しました: {f['error']}")
            continue
        sdk.logger.info(f"{f['segment_type']} {f['name']}: {f['size']} バイト")

    first = await event.get_file()               # 最初の添付ファイル（添付ファイルがない場合は None）
    paths = await event.get_files(type="path")   # 全ての添付ファイルをローカルパスに落とす
    urls = await event.get_files(type="url")     # 全ての添付ファイルのプラットフォームの元 URL
```

フレームワークは `message` のトップレベルの `image` / `audio` / `video` / `file` メディアセグメントを収集し、各セグメントをソースに応じて解析してフレームワークのファイルバックエンドに保存します（内容アドレス化、`sdk.file`）：

| セグメントのソース | 解析方法 |
|--------|---------|
| `data.file_id` が `ep:` で始まる | フレームワークのファイルバックエンド（`sdk.file`）で解析、アダプタ間で利用可能 |
| `data.file_id` がプラットフォーム ID である | 本イベントアダプタの `adapter.Api.get_file` で解析；失敗した場合はセグメント内に含まれる http(s) 源 URL（`data.url` / `data.file`）に回帰し、それでも失敗した場合はセグメント内に URL がないため、該当項目に `error` を付与 |
| `data.file` が bytes である | 直接保存 |
| `data.file` がローカルパスである | 読み込んで保存 |
| `data.file` が URL である | フレームワークの HTTP クライアントを使ってダウンロードして保存 |

各添付アイテムには常に `segment_type` / `name` / `file_id`（常に `ep:` 規格 ID）/ `source_file_id`（プラットフォームの元 ID、ない場合は空文字列）/ `sha256` / `size` が含まれ、`type` に応じて付加情報が付与されます：

| type | 付加情報 | 説明 |
|------|---------|------|
| `data`（デフォルト） | `data`（bytes） | 添付ファイルのバイト列 |
| `path` | `path` | フレームワークのファイルバックエンドのローカルパス |
| `url` | `url` | プラットフォームの元 URL；該当セグメントにプラットフォームの元 URL がない場合は `error` で記録 |
| `ref` | なし | `id` / 元データ / `size` / `sha256` だけ、付加情報は持たない |

解析に失敗したアイテムは `error`（str）で記録され、**全体がクラッシュすることはありません**；イベントにメディアセグメントがない場合、`get_files()` は空リストを返し、`get_file()` は `None` を返します。同じイベントインスタンスの解析結果はキャッシュされ、再利用され、重複ダウンロードは行われません。

`inbound_pin = true` の場合は「到着予取」：イベントが実行中のイベントループを持っている場合、バックグラウンドで全メディアセグメントを解析してフレームワークのファイルバックエンドに保存します；`get_files` / `get_file` は予取タスクを待って、結果を共有し、重複ダウンロードは行われません。予取に失敗したセグメントは、初めて消費するときに1回だけ再試行されます。

```toml
[ErisPulse.file]
inbound_pin = true   # 入力メディアの到着予取：イベント構築時にバックグラウンドで解析して保存し、ep: file_id を発行
```

> ファイルバックエンドの割当 / TTL / ディレクトリの設定は [設定ガイド](../user-guide/configuration.md) を参照してください。

## イベント処理のベストプラクティス

### 1. 例外処理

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
        await event.reply("処理失敗、後ほどお試しください")
```

### 2. ログ記録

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
    """条件処理 - ハンドラー内部で判断"""
    # 特定のユーザーのメッセージだけを処理
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # 特定のキーワードを含むメッセージだけを処理
    if "キーワード" not in event.get_text():
        return
    
    await event.reply("条件が満たされました、メッセージを処理します")
```

## 次に進む

- **イベントオブジェクト自体を操作したい**：[Event パッケージの詳細](../developer-guide/modules/event-wrapper.md)を参照してください。Event の全メソッドの公式リファレンス
- **より複雑なメッセージを送りたい**：[プラットフォーム特徴ガイド](../platform-guide/README.md)で SendDSL チェーン式送信、送信ルール、バッチ構築について詳しく説明しています。[一般的なタスク例](common-tasks.md)には、リトライ / タイムアウト / バッチの既成コードがあります
- **機能を書き終えて設定とデプロイをしたい**：[ユーザー使用ガイド](../user-guide/)に進み、設定ファイルと CLI 管理はすべてそこにあります