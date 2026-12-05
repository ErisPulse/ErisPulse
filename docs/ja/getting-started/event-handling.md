# イベント処理入門

> [!TIP]
> **この記事を読むべきタイミング**：ロボットがメッセージ、コマンド、通知、リクエストに反応させたい場合、または応答の待機 / マルチラウンド対話の実装、または「コマンドがなぜトリガーされなかったか」をトラブルシューティングする場合に読む。フレームワークの設計概念だけを知りたい場合は、[基本概念](basic-concepts.md)を参照するだけで十分です。必要ない場合は飛ばしてください。

イベントハンドラは、ロボットがユーザーのメッセージを理解して反応する場所です。この記事では、5つのイベントタイプに応じて、直接コピーできる書き方を紹介し、パラメータ解析、権限、リクエスト制限、マルチラウンド対話などの実践的なシナリオもカバーします。

## イベントタイプ概要

ErisPulse は以下のイベントタイプをサポートしています：

| イベントタイプ | 説明 | 適用シーン |
|---------|------|---------|
| メッセージイベント | ユーザーが送信したすべてのメッセージ | チャットボット、コンテンツフィルタリング |
| コマンドイベント | コマンドプレフィックスで始まるメッセージ | コマンド処理、機能のエントリ |
| 通知イベント | システム通知（友達追加、グループメンバー変更など） | ホームメッセージ、ステータス通知 |
| リクエストイベント | ユーザーのリクエスト（友達リクエスト、グループ招待） | リクエストの自動処理 |
| 元イベント | システムレベルのイベント（接続、ハートビート） | 接続監視、ステータスチェック |

> 各タイプには、`notice.on_notice()` / `request.on_request()` / `meta.on_meta()` という汎用レジスタがあります。  
> （すべての該当タイプのイベントを受け取ります）；細分化されたデコレーター（例：`on_group_increase`）は、対応するサブタイプのみをサブスクライブし、細分化されたデコレーターを優先して使用してください。

## メッセージイベント処理

> **強く推奨**：イベントハンドラの `event` パラメータに `Event` クラスの型注釈を追加することです。実行時には書かなくても動きます（フレームワークがイベントインスタンスを渡します），型注釈はIDEの補完と静的チェックに役立ちます。また、**モジュール/アダプタのカスタムメソッドの補完**を得るには、プロジェクトのルートディレクトリで一度 `epsdk types` を実行して型のスタブを生成してください（[IDE補完](../getting-started/ide-completion.md)を参照）。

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

`on_message` / `on_private_message` / `on_group_message` / `on_at_message` の4つのメッセージデコレーターは、`pattern`（ワイルドカード）と `regex`（正規表現）をサポートしています。一致しないメッセージは**ハンドラをトリガーしません**：

```python
from ErisPulse.Core.Event import Event
# ワイルドカード: * 任意の文字列、? 1文字、[seq] 文字集合
@message.on_message(pattern="签到*")
async def signin_handler(event: Event):
    await event.reply("签到成功")

# 正規表現: 金額をマッチ
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"受信した金額: {event.get_text()}")

# pattern と regex 両方指定 → 両方をマッチする必要がある
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` でもこの2つのパラメータがサポートされています（[応答を待つ機能](../developer-guide/modules/event-wrapper.md#応答を待つ機能)を参照）。

## コマンドイベント処理

### 基本コマンド

```python
from ErisPulse.Core.Event import command

@command("help", help="ヘルプ情報を表示")
async def help_handler(event):
    help_text = """
利用可能なコマンド:
/help - ヘルプ情報を表示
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

ユーザーは以下いずれかの方法で呼び出すことができます：
- `/help`
- `/h`
- `/帮助`

### コマンドのパラメータ

```python
@command("echo", help="メッセージを返す")
async def echo_handler(event):
    # コマンドのパラメータを取得
    args = event.get_command_args()
    
    if not args:
        await event.reply("返すメッセージを入力してください")
    else:
        await event.reply(f"入力した内容: {' '.join(args)}")
```

パラメータは、大文字小文字を区別せずに保持されます（大文字小文字を区別しないように設定しても、コマンド名のマッチングは統一されますが、パラメータの内容には影響しません）。

### 宣言的なパラメータとオプション（args= / options=）

手動でパラメータを解析するには、自分で型変換とエラーメッセージを処理する必要があります。`args=` / `options=` を宣言すると、フレームワークは権限チェックが通った後にコマンドパラメータを自動的に解析し、**名前でハンドラに注入**します。ユーザーの入力が間違っている場合は、自動的にローカライズされたエラーメッセージと使い方を返し、例外が発生してクラッシュすることはありません。`/help <コマンド>` でも自動的に使い方が表示されます：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="サイコロを振る",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"{count}回 {sides}面サイコロを振って合計: {total}")
```

`args=` 位置パラメータの構文: `<count:int>` 必須、`[sides:int=6]` 省略可能（デフォルト値あり）。サポートされる型は以下の通りです：

| 型 | 入力例 | 説明 |
|------|---------|------|
| `str` | `hello` | テキスト（デフォルト型） |
| `int` / `float` | `3` / `0.5` | 数値 |
| `bool` | `是` / `yes` / `はい` / `да` / `true` / `no` / `取消` | ブール値、対話確認（`Event.confirm()`）の確認語を再利用 |
| `literal` | `<mode:literal=fast|slow>` | 列挙、指定された値のみを受け入れる；省略形はデフォルトで最初の値を取る |
| `duration` | `90s`、`1h30m`、`1d` | 時間、秒に換算して float として扱う |
| `rest` | `<text:rest>` | 残りのすべてのテキスト（最後に位置する必要がある） |

`options=` は辞書形式で宣言されます：キーはハンドラのパラメータ名、値はフラグ形式（複数の別名は `/` で区切る）。`bool` に注釈されたパラメータはブールフラグ（存在すれば `True`）です；それ以外（デフォルトは `str`）は値付きオプションで、`--label hello` と `--label=hello` の両方の形式で値を取得でき、型はハンドラの注釈に従います。オプションは先に識別されて除外され、残りのトークンは `args=` に従って解析されます（`rest` はオプションを除外した後の残りのテキストをカバーします）。

**動作のポイント**：

- 権限チェックはパラメータ解析より先に行われます——権限のないユーザーはトリガーされません
- 解析失敗（型が違う / パラメータが足りない / パラメータが多すぎる / 未知のオプション）は、ローカライズされたエラーメッセージと使い方を自動的に返し、コマンドは認識されますが、例外が発生してクラッシュすることはありません
- 宣言されたパラメータ名はハンドラのシグネチャに存在しなければなりません。存在しない場合は登録時に `ValueError` を送出します
- `args=` / `options=` を宣言しないコマンドは、動作に変化はありません（後方互換性）

### コマンドの管理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手動でクールダウン、リクエスト制限、使用量制限、廃止メッセージを宣言で置き換えることができます。これらは任意に組み合わせることができます。

**クールダウン**——時長の書式は `args=` の `duration` 型と同じです（例：`"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今日のサインインは完了しています")
async def daily_handler(event):
    await event.reply("サインイン完了！")
```

**リクエスト制限**——スライディングウィンドウの宣言は `"回数/時間"`（例：`"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("検索結果")
```

**使用量制限**——期間内の総回数の上限（例：`"100/day"`、`"10/hour"`、`"500/30d"`）、超過すると実行が拒否されます：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日の翻訳回数は上限に達しました")
async def translate_handler(event):
    ...
```

クールダウンやリクエスト制限とは異なり、使用量制限は**永続化されたストレージ**にカウントされます（KVキー `erispulse.usage.<key>`、リスタートしても失われません）：
ストレージに到達できない場合は、メモリ内カウントに退化し、警告を出します（この場合、使用量制限はリスタートでリセットされます）。カウントは使用量制限の期間が切り替わるたびにリセットされ、モジュールがアンロードされたときにクリアされます。

**廃止**——呼び出されたときに廃止の文案を自動的に返し、`deprecated_reject=True` は実行を拒否します：

```python
@command("oldcmd", deprecated="新しいコマンド /newcmd を使用してください", deprecated_reject=True)
async def old_handler(event): ...
```

キーの粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（デフォルト、同じユーザーが共有）、  
`"session"`（同じセッションが共有、同じグループ内）、`"global"`（すべてのユーザー、すべてのセッションが共有）。

**動作のポイント**：

- クールダウン / リクエスト制限 / 使用量制限がヒットした場合、デフォルトでは**静かに破棄**されます（作用域に応じて静かに破棄）；`cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` を宣言した場合、ヒットするとその文案を返します
- コマンドがヒットした時点で認領されます——管理がヒットしたコマンドは、優先度の低いメッセージハンドラに漏れることはありません
- 管理判定はすべての権限チェックとパラメータ解析が通った後、実行前にあります：権限のないユーザーはトリガーされず、パラメータが間違っていても消費されません
- クールダウンとリクエスト制限を同時に宣言した場合、クールダウンが先に判定されます（クールダウンがヒットしてもリクエスト制限のウィンドウは占有されません）；使用量制限はクールダウン/リクエスト制限の判定後に実行されます
- `deprecated=` はデフォルトで文案を返した後に**実行を継続**します；`deprecated_reject=True` は実行を拒否します（`command.executed` フックは `success=False, error="deprecated"` と記録されます）
- `/help` のリストと単一コマンドのヘルプは、廃止マークと文案を自動的に表示します
- クールダウンとリクエスト制限の状態はプロセス内のメモリに保存され、モジュールがアンロードされたときに自動的にクリアされます（**使用量制限のカウントは除く**——ストレージに永続化されます、上記参照）
- 宣言は登録時に検証されます（fail-fast）：文法が不正、キーの粒度がホワイトリスト外、reply が主宣言と組み合わされていない場合は `ValueError` を送出します

### ハンドラのリクエスト制限（throttle=）とデバウンス（debounce=）

メッセージハンドラのスパム防止宣言——同じキーのイベントは、間隔内に1件のみ処理され、残りは静かに破棄されます：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

デバウンスとリクエスト制限は補完的です：**ウィンドウ内では最後の1件のみ実行**され、前の待機中のタスクは自動的にキャンセルされます（検索のインテリジェンスなど、"入力を停止してから処理する"シナリオに適しています）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message` はすべてサポートしています；`throttle_key=` / `debounce_key=` はコマンド管理と同じキー粒度（user / session / global）を使い、時長の書式は `duration` と同じです。リクエスト制限と `pattern=` / `regex=` などの既存の条件は重複して有効になります（すべて満たす場合にのみトリガー）；間隔内に破棄されたイベントは TRACE ログに記録されます；宣言は登録時に検証されます；`throttle=` と `debounce=` は意味的に排他的です（同時に宣言すると `ValueError` を送出します）。

> **デバウンスは途中で処理を中断しない**：待機ウィンドウ内にまだ越えていない待機中のタスクはキャンセルされます；既にウィンドウを越えていて、実行中のハンドラは新しいイベントによって中断されません（await 点で部分的な副作用が発生するのを避けるため）。

### 依存注入（Depends）

共通の依存（データベースセッション、設定の読み取りなど）は依存関数として抽出でき、ハンドラは `Depends(依存関数)` をデフォルト値として宣言し、フレームワークはコンテキストオブジェクトを使って依存関数を呼び出し、名前で注入します：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

デフォルトで**リクエストレベルのキャッシュ**が有効です：1回のイベント配信内で、同じ依存関数は1回だけ解析され、すべての注入ポイントで結果を共有します（`get_db` は1回のイベントで1回だけデータベースセッションを確立）。リクエスト間では自動的に共有されません。`Depends(get_db, use_cache=False)` を宣言することで、1つの依存のキャッシュを無効にできます。

フレームワークの注入ポイントをすべてカバーします——コマンドハンドラ、イベントハンドラ（`message.on_message()` など）、ライフサイクルフック（`sdk.lifecycle.on`）、SSEルートハンドラ。依存関数の最初の引数は注入ポイントのコンテキストオブジェクト（イベントの場合は `Event`、ライフサイクルの場合はイベント `data`、ルートの場合は `HttpRequest` / `SseEmitter`）です；同期と非同期の依存関数を宣言できます。

**他のモジュールのサービスを宣言する**（糖衣構文）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(モジュール名, メソッド名, *固定引数)` は、依存関数内で `sdk.module.call(...)` を呼び出すのと同等です。モジュールのインスタンス化（`__init__`）は対象外です；インスタンス化時にはコンテキストオブジェクトがありません。FastAPIがホストするHTTPルートは、FastAPIの元の `fastapi.Depends` を使用してください。

**動作のポイント**：

- 宣言は登録時に検証されます（fail-fast）：依存関数が呼び出せない、または `args=` / `options=` パラメータと重複している場合は `ValueError` を送出します
- 依存関数が送出する例外は、ハンドラ自身の例外と同じ口径で処理されます（コマンドは自動的にエラーを返します）
- `Depends` を宣言しないハンドラはゼロオーバーヘッドです（配信時にリフレクションは一切行われません）
- FastAPIがホストするHTTPルートは、FastAPIの元の `fastapi.Depends` を使用してください

### コマンドグループ

```python
@command("admin.reload", group="admin", help="モジュールを再読み込み")
async def reload_handler(event):
    await event.reply("モジュールを再読み込みしました")

@command("admin.stop", group="admin", help="ロボットを停止")
async def stop_handler(event):
    await event.reply("ロボットを停止しました")
```

`group` パラメータはヘルプリストの分類にのみ使用されます；上記の例では `admin.reload` は**全体のコマンド名**です（ドットは命名スタイルにすぎず、ユーザーは `/admin.reload` を入力する必要があります）。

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

マッチングルール（**最長接頭辞マッチ**）：

- `/admin add x` は `admin add` に優先的にマッチし、`event.get_command_args()` は `["x"]` を返します（サブコマンド名の後の引数）
- `admin` だけが登録されている場合、`/admin add x` は `admin` にマッチし、`get_command_args()` は `["add", "x"]` を返します（歴史的な動作は変わりません）
- 別名は複数トークン形式（例：`a remove`）もサポートし、単一トークンの別名（例：`a`）もサブコマンドに指定できます
- 親子コマンドが同時に登録されている場合、登録されていないサブコマンドの入力（例：`/admin list x`）は親コマンドに落ち込みます

**権限の継承**：サブコマンドが `permission` を宣言していない場合、直近の親コマンドで権限が宣言された祖先コマンドの権限を自動的に継承します——`/admin` を保護すれば、その下のすべてのサブコマンドも自動的に保護されます；サブコマンド自身が宣言した権限が優先されます：

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="管理コマンド")
async def admin_handler(event):
    ...

# permission を再宣言する必要はありません。is_admin を自動的に継承します
@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    ...
```

注意：`master=True` と `hidden` は**継承されません**。必要がある場合はサブコマンドで個別に宣言してください；ユーザーACL（ホワイトリスト/ブラックリスト）はコマンドの全名でマッチし、globパターン（例：`"admin*"`）でサブコマンド全体をカバーすることもできます。

`/help` のコマンド一覧では、サブコマンドは可視の親コマンドの下にインデントして表示されます（`admin` → `admin add` は1段階インデント、`admin user` → `admin user ban` は2段階インデント）。

### コマンドの権限とアクセス制御

コマンドの権限は3層に分かれ、上から下へ順に判定されます（**上層が拒否すれば下層は判定されません**）：

```python
# ① コマンドのACL（ユーザー側の設定）：コマンドごとのユーザーのホワイトリスト/ブラックリスト、拒否時は「権限不足」を返す
# ② master=True —— フレームワークのオーナーのみが実行可能（フレームワークが自動的にチェックし、拒否時は「権限不足」を返す）
@command("restart", master=True, help="モジュールを再起動")
async def restart_handler(event):
    await event.reply("モジュールを再起動しました")

# ③ permission=呼び出し関数 —— コマンド自身の制御ロジック（Trueを返す場合に実行される）
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="管理パネル")
async def panel_handler(event):
    await event.reply("管理パネルへようこそ")
```

**コマンドユーザーACL**（`ErisPulse.event.command.acl`）：ユーザーは任意のコマンドにユーザーのホワイトリスト/ブラックリストを設定でき、コマンド名は正確またはglobパターンで指定できます（例：`"roll*"`）、拒否時は「権限不足」を返します：

```toml
# config.toml —— 123456のみrestartを実行可能；666は一律拒否
[ErisPulse.event.command.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

判定順序：`deny`がヒット → 拒否；`allow`が存在しヒットしない → 拒否；ACLが設定されていない場合は、`event.command.default_allow`（`false` = シェアードモード、ACLがない場合は拒否；`true`の場合はデフォルトで`master=True` / `permission`を参照）に従います。実行時API（コマンド名はglobパターンに対応）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 允許リスト
command.deny_user("restart", "onebot11", "666")       # 拒否リスト
command.remove_acl("restart")                          # ホワイトリスト/ブラックリストを削除
command.get_acl("restart")                             # 現在のリストを取得
```

> コマンドハンドラはイベントパッケージからインポートされます：`from ErisPulse.Core.Event import command`；
> SDKイベントパッケージからもアクセスできます：`sdk.Event.command`（同じシングルトンです）。
> モジュール内で通常はコマンドデコレーターからインポートされています（`from ErisPulse.Core.Event import command`）。

コマンド間 / ユーザー間の**イベントレベル**のアクセス制御（特定の人の / 特定のグループ / 特定のBotのメッセージを受信するかどうか）は、作用域**アイデンティティ次元**（`scope.identity`）で行います；**モジュールレベル**の可用性（どのモジュールが使えるか）は、作用域**モジュール次元**（`scope.platforms / bots / sessions`）で行います。
詳細は[作用域（scope）](../advanced/scope.md)を参照してください。

> 推奨：コマンド内部でビジネスロジックを連動させる場合は `master=True` / `permission` を使用します；純粋にユーザー / グループでアクセス制御を行う場合は作用域アイデンティティ次元を使用します；モジュールの可用性を制御する場合は作用域モジュール次元を使用します。

### コマンドの優先度

```python
# 優先度数値が大きいほど、実行が早くなります
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("高優先度のハンドラ")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("低優先度のハンドラ")
```

### 並列イベント処理

ErisPulseのイベントシステムは**同優先度は並列、異なる優先度はシーケンシャル**なスケジューリングモデルを採用しています：

```
イベント到着
    ↓
priority=10 組: [ハンドラC || ハンドラD] 並列 → 結果をマージ
    ↓ (中断されていない場合)
priority=0 組: [ハンドラA || ハンドラB] 並列 → 結果をマージ
    ↓
...
```

- **同優先度は並列**：優先度が同じ複数のハンドラは同時に実行され、処理量が向上します
- **異なる優先度はシーケンシャル**：異なる優先度のグループは順序で実行されます（数値が大きいほど先に実行されます），高優先度のハンドラが先に実行されるようにします
- **Copy-On-Write**：ハンドラが変更しない限りコピーを作成せず、ゼロオーバーヘッドを確保します
- **競合処理**：同優先度の複数のハンドラが同じフィールドを変更した場合、最後に変更された値が使用され、警告ログが記録されます
- **中断機構**：任意のハンドラが `event.done()`（デフォルト）または `event.done(claim=False)` を呼び出した後、次の低優先度のグループに移行します。認領とブロックの違いは、以下の[「リンク制御：認領とブロック」](#リンク制御認領とブロック)を参照してください。

```python
# 例：同優先度のハンドラが並列実行
@message.on_message(priority=0)
async def handler_a(event):
    # タスクAを処理
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # handler_a と並列に実行
    event['result_b'] = process_b()

# 異なる優先度でシーケンシャル実行
@message.on_message(priority=10)
async def handler_c(event):
    # 最も優先度が高い、最初に実行される
    pass
```

> **並列上限**：すべてのマッチするハンドラのタスクは**即座に作成**されますが、シグナル量によって**同時に実行される数**を制限します。デフォルト上限は **64**（`ErisPulse.framework.handler_max_concurrency`、ホットアップデート可能）。上限を超えたタスクはシグナル上でキューに入れられ、前のタスクが完了した後に実行されます。イベントのピーク時には、これが「減圧弁」になります。
>
> **遅いログ**：単一のハンドラが1秒以上かかった場合、フレームワークはログにWARNINGを出力します（`handler_slow`）。`wait_reply`の待ち時間は処理時間から差し引かれるため、「相手の返信を待つ」ことで誤って遅いと判定されることはありません。

## ミドルウェア：配信前の変更または拒否

ミドルウェアはイベント配信**の前**に順序で実行され、ファイアウォール、リクエスト制限、イベントの脱敏などの正統な実装ポイントです：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 拒否：イベントは破棄され、どのハンドラにも渡されず、出力副作用もありません
    data["checked"] = True    # 戻り値がdictの場合：イベントのペイロードを変更して配信を続ける
    # Noneを返す場合：配信を許可し、ペイロードは変更されません（従来の動作）
    return data
```

| 戻り値 | 動作 |
|--------|------|
| `False` | **拒否**：イベントは即座に破棄され、どのハンドラにも渡されません |
| `dict` | イベントペイロードを変更して配信を続ける |
| `None` | 配信を許可し、ペイロードは変更されません |

拒否された場合、フレームワークはTRACEログを出力し、`adapter.event.blocked`ライフサイクルフックをトリガーします（ミドルウェア名と完全なイベントが渡されます），「イベントがなぜ反応しなかったか」を監査できます。

## コマンド配分の意思決定チェーン：なぜコマンドがトリガーされなかったのか

1つのコマンドメッセージは、次のように意思決定チェーンを経ます：**コマンドテキストの判定（プレフィックスマッチ、その後はメンション所属：`must_at_bot`が本アカウントへのメンションを要求し、`ignore_other_mentions`が有効な場合、他のアカウントへのメンションはマッチしません）→ コマンド名/エイリアスのマッチ（マッチしない場合はスペル補正付き）→ マッチしたら認領 → 作用域 → ユーザーACL → マスター → 権限 → クールダウン/リクエスト制限 → 使用量（usage）→ 廃止（deprecated, notice/rejected）→ パラメータ解析 → 実行**（ミドルウェアはイベント層で拒否できる、上記参照）。1つでも満たさない場合は中止されます；管理がヒットした場合、デフォルトでは静かに破棄されます；権限系の拒否はユーザーに返信され、廃止は宣言に応じて返信または拒否されます。

テスト中 `ErisPulse-Testing` の `dispatch()` はこの意思決定チェーンを直接返します（`DispatchTrace`、`trace.explain()` は逐行因果を出力）、プロダクション環境では `ErisPulse.Core.Event.start_dispatch_trace()` を使って同様の記録を収集できます。

また `ErisPulse.runtime` は3つの診断APIを提供しています：`explain_module(モジュール名)` は「モジュールがなぜロードされなかったか」を回答します（未登録 / ラグジュアリー / 設定で無効 / 依存不足 / SDKバージョン不満足、順に原因を示します）、`explain_event(イベント)` は「イベントがなぜ反応しなかったか」を回答します（アダプタが未登録 / アイデンティティがブラックリスト / モジュールセッションが遮断 / コマンドがマッチしない）、`explain_trace(trace_id)` は「このメッセージが返信されなかった理由」を回答します——trace-idからセッションのトランスクリプトを集めて、入出力のタイムラインをまとめ、結論を出します（返信された / 未返信 / トランスクリプトが有効化されていない）；`format_report()` で人間が読める結論をレンダリングします。`explain_trace` は[セッションのトランスクリプト](../advanced/transcript.md)に依存しており、有効化されていない場合は明確に該当の結論を返すのではなく、空の結果を返します。

## 作用域フィルタリング：なぜ私のモジュールがメッセージを受け取らなかったのか

イベントが到着した後、2つの**静かな**フィルタリングがあります（どちらも返信もエラーも出ません）：

1. **アイデンティティ次元**（`ErisPulse.scope.identity`）：イベントが配信エントランスに到着した時点で、ユーザー > グループ > Bot > アダプタの順に判定されます。
   拒否された**イベント全体**は直接破棄され、すべてのハンドラ（コマンドディスパッチャを含む）はトリガーされません。
2. **モジュール次元**（`ErisPulse.scope`）：イベントがモジュールのハンドラ/コマンドに到着した時点で、セッション > Bot > プラットフォームの順に判定され、**通過しない場合は静かにスキップ**されます。

```toml
# 例1：特定のグループのすべてのメッセージを伝播しない
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：MyModuleを特定のBotからブロック
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

この場合、そのグループのメッセージが到着したときに、`MyModule`のコマンドとイベントハンドラは**すべてスケジュールされません**。これはバグではなく、フィルタリング機構です——「モジュールが反応しない」の原因を調査する際には、作用域のアイデンティティとモジュールのバインドを優先して確認してください。

- フィルタリングログは **TRACE** レベルでのみ表示されます（`core.scope.identity_denied` / `core.scope.denied`）、デフォルトの INFO では痕跡が見えません
- フレームワークのハンドラ（コマンドディスパッチャ `scope_exempt=True`）は**モジュール次元**の影響を受けませんが、**アイデンティティ次元**の影響を受けます（イベント全体が破棄されているため）
- コマンド実行前にもう1つのフィルタがあります：コマンドユーザーACL（拒否時は「権限不足」を返す、上記参照）
- 4つ目のフィルタは**イベントオーバーライド**（下節参照）

> [!NOTE]
> **作用域フィルタリングとイベント認領（claim）の関係**：2つの静かなフィルタはハンドラの**スケジュール前に**発生します——フィルタでスキップされたハンドラは実行されず、当然`event.done()` / `mark_processed()`の認領状態にも影響しません。イベントが認領されたかどうかは、**実行された**ハンドラ（コマンドマッチで認領、返信で認領、明示的に呼び出された）によってのみ決まります；作用域の拒否自体は認領もブロックもせず（静かにスキップし、メッセージは残りの配分チェーンを完了します）。

> 作用域の設定、マッチの書式、実行時APIは [作用域（scope）](../advanced/scope.md) を参照してください。

## イベントオーバーライド：モジュールのコードを変更せずに、任意のイベントタイプの動作を上書き

> [!NOTE]
> 本機能はErisPulse **2.8.0+** が必要です。

イベントハンドラが登録時に宣言したパラメータ（`pattern` / `regex` / `master` / `hidden` など）は**開発者のデフォルト**にすぎません。
統一されたオーバーライドシステムにより、ユーザーは**イベントタイプごとに**任意のモジュールの動作を上書きできます——OneBot12標準タイプ（meta / message / notice / request）とErisPulse拡張タイプ（command）はそれぞれ独自の上書き可能なパラメータを持ちます：

| イベントタイプ | 上書き可能なパラメータ | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | テキストトリガ条件 + メッセージサブタイプホワイトリスト |
| `notice` | `detail_types` / `pattern` / `regex` | 通知サブタイプホワイトリスト + テキスト条件 |
| `request` | `detail_types` / `pattern` / `regex` | リクエストサブタイプホワイトリスト + テキスト条件 |
| `meta` | `detail_types` | メタイベントサブタイプホワイトリスト（connect / heartbeat など） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | コマンド実装パラメータ（ユーザーが優先） |
| `acl`（command専用） | `allow` / `deny` | コマンドユーザーホワイトリスト/ブラックリスト（コマンド名のglob） |

```toml
# message：テキストトリガ条件を上書き（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice：特定の通知サブタイプのみを受信
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：実装パラメータを上書き（ユーザーが優先——制限または開放可能）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：コマンドユーザーホワイトリスト/ブラックリスト（globで全サブコマンドをカバー）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip"]

# ACLのデフォルト（false = シェアードモード：ACLがなければ拒否）
acl_default_allow = true
```

実行時API（`from ErisPulse.Core.Event import overrides` または `sdk.Event.overrides`，
**タイプのサブネームスペース**——各タイプごとに対称的な `set` / `get` / `delete` 3つの関数）：

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # messageのテキスト条件
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # コマンドパラメータ
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # コマンドユーザーブラックリスト

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # 開発者のデフォルトに戻す
```

- 上書き条件とハンドラコード内の条件は**同時に有効**（ANDの意味）；`command`パラメータは開発者の宣言と**深くマージ**（上書きが優先）
- `detail_types`：イベントに`detail_type`がない場合は通過（未知のイベントを誤って殺さない）
- `pattern` / `regex`：テキストがないイベント（connect / heartbeat など）は制約を受けず、直接通過
- `command`の上書きキー`master`はストレージキー`must_master`に同期；コマンドの禁止はすべて`acl` denyを通る
- **キー名のマッピング**：`overrides.command.set("My", "restart", master=True)`のパラメータ名`master`は設定の別名にすぎず、実際のストレージキーと`get()`の返り値のキー名は**`must_master`**（`get()`は`{"must_master": true}`を返す）——実行時に判定する際はストレージキーを読み、`master`キー名で取得しないでください
- 設定は変更されると即座に有効（ホットアップデート）、書式の検証がアラート（未知のパラメータ / 壊れた項目は無視）

## リンク制御：認領とブロック

> [!NOTE]
> `event.done()` / `event.mark_processed()`の`claim=` / `stop=`パラメータはErisPulse **2.7.1+** が必要です。

ErisPulseは「認領」と「ブロック」の2つの正交的な概念を解き、`event.done()`で統一制御することで、コマンド処理の周囲にログ、監査、権限などの観測層を重ねることが可能になりました。

**2つの概念の正確な定義**：

- **認領（claim）**：イベントがこのハンドラによって処理されたことを記録します（`_processed`に書き込み）。コマンドディスパッチャは認領されたイベントを見ると**重複を避ける**——同じメッセージが複数のコマンドハンドラに処理されないようにします。典型的なシナリオ：コマンドがマッチした後に認領し、コマンドディスパッチャが再介入しないようにします。
- **ブロック（stop）**：イベントが**より低い優先度**のハンドラに伝播しないようにします（`_propagation_stopped`に書き込み）。低優先度のハンドラはこのイベントを見なくなります。典型的なシナリオ：高優先度のハンドラがイベントを完全に処理した後、低優先度のハンドラが再実行されないようにします。

| `event.done(...)` | 認領 | ブロック | シナリオ |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | コマンド / ハンドラが処理完了した標準的な方法 |
| `event.done(stop=False)` | ✔ | ✘ | 認領のみ：低優先度の観察者（ログ / 統計）が引き続き見る |
| `event.done(claim=False)` | ✘ | ✔ | ブロックのみ（例：ファイアウォール / リクエスト制限）、認領はしない |

`event.done(claim=, stop=)`は`event.mark_processed(claim=, stop=)`の別名で、両方のパラメータと動作は完全に等価です。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 認領 + ブロック（コマンド処理完了の標準的な方法）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 認領のみ：低優先度が引き続き実行される（ログ / 統計）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # ブロックのみ：低優先度が実行されないが、認領はしない
```

### コマンドと返信の block 設定

**コマンドがマッチした時点で認領**：メッセージが登録されたコマンド名にマッチした（サブコマンド/エイリアスも含む）場合、その後の作用域や権限の判定結果に関わらず、認領され、デフォルトでブロックされます——権限拒否されたコマンドは、低優先度のメッセージハンドラに漏れることはありません（「コマンドが拒否された後に on_message が再度反応する」二重反応を防ぐ）。

ブロックを解除して、低優先度の観察者（ログ / 審査 / 権限）がこれらのメッセージを見られるようにするには、設定を変更できます：

```toml
[ErisPulse.event.command]
block = false   # コマンドメッセージは低優先度ハンドラに流れ続ける（認領は影響しない、重複消費はしない）

[ErisPulse.event.wait_reply]
block = false   # wait_reply で消費された返信は低優先度ハンドラに流れ続ける
```

> 注意：`block`は**ブロック**（stop）のみを制御し、**認領**（claim）には影響しません——マッチしたコマンドは決してメッセージハンドラに重複消費されません；コマンドにマッチしないメッセージは通常のメッセージハンドラに流れ続けます。

## 通知イベント処理

### 友達追加

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "新朋友"
    await event.reply(f"ようこそ、{nickname}！")
```

### グループメンバー増加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"ようこそ、{user_id} さん！グループ {group_id} に参加しました")
```

### グループメンバー減少

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"メンバー {user_id} さんがグループ {group_id} から退出しました")
```

## リクエストイベント処理

### 友達リクエスト

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"友達リクエストを受け取りました: {user_id}, 附言: {comment}")
    
    # ここではアダプタAPIを使ってリクエストを処理できます
    # 具体的な実装は各アダプタのドキュメントを参照してください
```

### グループ招待リクエスト

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"グループ {group_id} からの招待、{user_id} さんからです")
```

## 元イベント処理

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

### Bot 状態照会

アダプタが元イベントを送信すると、フレームワークは自動的にBotの状態を追跡し、いつでも照会できます：

```python
from ErisPulse import sdk

# 特定のBotがオンラインかどうかを確認
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Botはオンラインです")

# 現在のすべてのオンラインBotをリスト
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# 完全な状態サマリーを取得
summary = sdk.adapter.get_status_summary()
```

## 交互処理

### reply メソッドを使って返信を送信

`event.reply()` メソッドは、@、返信などの機能をサポートする様々な修飾パラメータを持ち、便利なメッセージの送信が可能です：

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
await event.reply("返信内容", reply_to="msg_id")

# 全体を@する
await event.reply("お知らせ", at_all=True)

# 組み合わせ：@ユーザー + 返信メッセージ
await event.reply("内容", at_users=["user1"], reply_to="msg_id")
```

### ユーザーの返信を待つ

```python
@command("ask", help="ユーザーに質問する")
async def ask_handler(event):
    await event.reply("あなたの名前を入力してください:")
    
    # ユーザーの返信を待つ、タイムアウトは30秒
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"こんにちは、{name}！")
    else:
        await event.reply("タイムアウトしました、もう一度入力してください。")
```

> [!TIP]
> **待機中にコマンドは使用可能**（2.8.3+）：コマンドプレフィックスで始まり、登録されたコマンドにマッチするメッセージ（例：`/cancel`）は**コマンドとして実行**され、返信として扱われず、待機は継続します——ユーザーはいつでもキャンセル/切り替えでき、コマンド実行後も返信を続けることができます。「待機中にすべてのテキストを消費する」旧来の動作が必要な場合：設定 `ErisPulse.event.wait_reply.cmdpass = true` または単一の `wait_reply(cmdpass=True)` を使用してください。

### 認証付きの待機返信

```python
@command("age", help="年齢を尋ねる")
async def age_handler(event):
    def validate_age(event_data):
        """年齢が有効かどうかを検証"""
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
@command("confirm", help="操作を確認する")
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

ユーザーの確認または否定を待つ、ビルトインの中英確認語を自動認識：

```python
@command("confirm", help="操作を確認する")
async def confirm_handler(event):
    if await event.confirm("この操作を実行しますか？"):
        await event.reply("確認済み、実行中...")
    else:
        await event.reply("キャンセルされました")

# 自定義確認語
if await event.confirm("続行しますか？", yes_words={"go", "続行"}, no_words={"stop", "停止"}):
    pass
```

### 選択メニュー (choose)

ユーザーは選択番号または選択項目を返信できます：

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

**マージモード**：`merge_prompt=True` の場合、選択肢をプロンプトに結合し、指定された `method` で1つのメッセージとして送信します：

```python
# Markdownでマージされたプロンプト + 選択肢を送信
choice = await event.choose(
    "## 色を選択してください\n{options}\n番号を入力してください",
    ["赤", "緑", "青"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` は選択肢の挿入位置を制御します；記述しない場合はプロンプトの末尾に追加されます。
> `placeholder` パラメータでカスタムプレースホルダを指定できます（例：`placeholder="[choices]"`）。
> `options_format="auto"`（デフォルト）は method に応じてスタイルを自動選択します：Markdown→箇条書き、Html→番号付きリスト、その他の→テキストリスト。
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

### 任意イベントの待機 (wait_for)

同一ユーザーに限らず、条件を満たす任意のイベントを待つ：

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
        await event.reply(f"ようこそ、{evt.get_user_id()} さん！")
    else:
        await event.reply("タイムアウトしました")
```

### 多段対話 (conversation)

対話可能なインタラクティブなマルチラウンドコンテキストを作成します：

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
        
        await conv.say(f"入力内容: {text}、続けるか、'終了'で終了してください")
```

### ビルトイン確認語

ErisPulse には中英の確認語の集合が内蔵されています：

- **確認語** (`CONFIRM_YES_WORDS`): はい、yes、y、確認、確定、好、いい、ok、true、対、うん、行、同意、問題ない...
- **否定語** (`CONFIRM_NO_WORDS`): いいえ、no、n、キャンセル、しない、不要、だめ、cancel、false、間違っている、拒否、できない...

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

ビルトインメソッドに加えて、各プラットフォームアダプタはプラットフォーム固有のメソッドを登録し、プラットフォーム固有のデータにアクセスしやすくします。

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

プラットフォームが特定のメソッドを登録しているかどうかを確認するには、そのプラットフォームが登録したメソッドを取得できます：

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> 各プラットフォームが登録した固有メソッドは、対応する [プラットフォームドキュメント](../platform-guide/) を参照してください。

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
        await event.reply("処理失敗、後で再試行してください")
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
    """条件処理 - ハンドラ内で判定"""
    # 特定のユーザーのメッセージだけを処理
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # 特定のキーワードを含むメッセージだけを処理
    if "キーワード" not in event.get_text():
        return
    
    await event.reply("条件が満たされました、メッセージを処理します")
```

## 次に進む

- **イベントオブジェクト自体を操作したい場合**：[Eventラッパークラスの詳細](../developer-guide/modules/event-wrapper.md)を参照し、Eventの全メソッドの権威的なリファレンスを確認してください
- **より複雑なメッセージを送信したい場合**：[プラットフォーム特性ガイド](../platform-guide/README.md)でSendDSLチェーン送信、送信ルール、バッチ構築を詳しく説明しています。[よくあるタスクの例](common-tasks.md)には、リトライ / タイムアウト / バッチの既成コードがあります
- **機能を書き終えて設定とデプロイをしたい場合**：[ユーザー使用ガイド](../user-guide/)に進み、設定ファイルとCLI管理がすべて含まれています