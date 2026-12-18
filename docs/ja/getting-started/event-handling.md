# イベント処理入門

> [!TIP]
> **この記事を読むべきタイミング**：ロボットにメッセージ、コマンド、通知、リクエストへの反応をさせたい場合、または応答待ち / マルチステップ対話の実装や「なぜコマンドが実行されないのか」のトラブルシューティングが必要な場合に読む。フレームワークの設計概念だけ知りたい場合は [基本概念](basic-concepts.md) を読むだけで十分です。必要ない場合は飛ばしてください。

イベントハンドラは、ロボットがユーザーのメッセージを「理解」して反応する場所です。この記事では、5つのイベントタイプに応じて、直接コピーできる書き方を紹介し、パラメータ解析、権限、リクエスト制限、マルチステップ対話などの実践的なシナリオをカバーします。

## イベントタイプ概要

ErisPulse は以下のイベントタイプをサポートしています：

| イベントタイプ | 説明 | 適用シーン |
|---------|------|---------|
| メッセージイベント | ユーザーが送信した任意のメッセージ | チャットロボット、コンテンツフィルタ |
| コマンドイベント | コマンドプレフィックスで始まるメッセージ | コマンド処理、機能の入口 |
| 通知イベント | システム通知（友達追加、グループメンバー変更など） | メッセージの歓迎、ステータス通知 |
| リクエストイベント | ユーザーのリクエスト（友達リクエスト、グループ招待） | リクエストの自動処理 |
| メタイベント | システムイベント（接続、ハートビート） | 接続監視、ステータスチェック |

> 各タイプには、`notice.on_notice()` / `request.on_request()` / `meta.on_meta()` という汎用のレジスタがあります（このタイプの全イベントを受け取ります）。細分化されたデコレータ（例：`on_group_increase`）は、対応するサブタイプのみをサブスクライブし、細分化されたデコレータを優先して使用してください。

## メッセージイベント処理

> **強く推奨**：イベントハンドラの `event` パラメータに `Event` クラスの型注釈を追加してください。実行時には書かなくても動作します（フレームワークがイベントインスタンスを渡しますが、IDEの補完と静的チェックのために注釈が役立ちます。プロジェクトのルートディレクトリで `epsdk types` を実行して、型のスタブを生成することで、**モジュール/アダプタのカスタムメソッド**の補完を得られます（[IDE補完](../getting-started/ide-completion.md)を参照）。

### すべてのメッセージを監視

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"受信した {user_id} からのメッセージ: {text}")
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

`pattern`（globワイルドカード）と `regex`（正規表現）をサポートする4つのメッセージデコレータ（`on_message` / `on_private_message` / `on_group_message` / `on_at_message`）は、一致しないメッセージは**ハンドラをトリガーしません**：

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

# pattern と regex 両方指定 → 両方マッチする必要がある
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` はこの2つのパラメータもサポートします（[応答待ち機能](../developer-guide/modules/event-wrapper.md#応答待ち機能)を参照）。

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
@command("echo", help="メッセージを返す")
async def echo_handler(event):
    # コマンドのパラメータを取得
    args = event.get_command_args()
    
    if not args:
        await event.reply("返すメッセージを入力してください")
    else:
        await event.reply(f"あなたが言った: {' '.join(args)}")
```

パラメータは、大文字小文字を区別しないように設定しても、コマンド名のマッチングは正規化されますが、パラメータの内容には影響しません。

### 宣言的なパラメータとオプション（args= / options=）

手動でパラメータを解析するには、自分で型変換とエラーメッセージの表示を処理する必要があります。`args=` / `options=` を宣言した後、フレームワークは権限チェックが通った後にコマンドのパラメータを自動的に解析し、**名前ごとにハンドラに注入**します。ユーザーの入力が間違っている場合、自動的にローカライズされたエラーメッセージと使用方法を表示し、エラーでクラッシュすることはありません。`/help <コマンド>` は自動的に使用方法を表示します：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="サイコロを振る",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"サイコロを {count} 回、{sides} 面で振った、合計点数：{total}")
```

`args=` の位置パラメータの構文：`<count:int>` は必須、`[sides:int=6]` はオプション（デフォルト値付き）。サポートする型は：

| 型 | 入力例 | 説明 |
|------|---------|------|
| `str` | `hello` | テキスト（デフォルト型） |
| `int` / `float` | `3` / `0.5` | 数値 |
| `bool` | `はい` / `yes` / `はい` / `да` / `true` / `no` / `取消` | ブール値、対話確認（`Event.confirm()`）の確認語を再利用 |
| `literal` | `<mode:literal=fast|slow>` | 列挙、指定された値のみを受け入れる；オプション形式ではデフォルト値が最初のものになる |
| `duration` | `90s`、`1h30m`、`1d` | 時間、秒に換算されたfloat |
| `rest` | `<text:rest>` | 残りの全部のテキスト（最後に来ることを前提） |

`options=` は辞書形式で宣言します。キーはハンドラのパラメータ名、値はフラグ形式（複数の別名は `/` で区切る）。`bool` のパラメータはブールフラグ（存在すれば `True`）です。それ以外（デフォルトは `str`）は値付きオプションで、`--label hello` と `--label=hello` の両方の形式で値を取れます。型はハンドラの注釈に従います。オプションは最初に認識されて除外され、残りのトークンは `args=` に従って解析されます（`rest` はオプションを除外した後の残りのテキストをカバーします）。

**動作要点**：

- 権限チェックはパラメータ解析よりも先に行われます。権限のないユーザーはトリガーされません。
- 解析失敗（型が合わない / パラメータが足りない / パラメータが多すぎる / 無効なオプション）は自動的にローカライズされたエラーメッセージと使用方法を表示し、コマンドは認識されます。
- ハンドラの署名に宣言されたパラメータ名は存在する必要があります。そうでなければ登録時に `ValueError` が発生します。
- `args=` / `options=` を宣言しないコマンドは動作に変化がありません（後方互換性）。

### コマンドの管理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手動でクールダウン、リクエスト制限、使用制限、廃止メッセージを宣言で置き換えることができます。これらは任意の組み合わせが可能です。

**クールダウン**——時間形式は `args=` の `duration` 型と同じです（例：`"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今日のチェックインは済みです")
async def daily_handler(event):
    await event.reply("チェックイン成功！")
```

**リクエスト制限**——スライディングウィンドウを宣言 `"回数/時間"`（例：`"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("検索結果")
```

**使用制限**——期間内の総回数の上限（例：`"100/day"`、`"10/hour"`、`"500/30d"`）、上限を超えると実行を拒否します：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日の翻訳回数は上限に達しました")
async def translate_handler(event):
    ...
```

クールダウンやリクエスト制限とは異なり、使用制限のカウントは**永続化されたストレージ**に保存されます（KVキー `erispulse.usage.<key>`、再起動しても失われません）：ストレージにアクセスできない場合は、メモリ内カウントに自動的に戻り、警告を出します（この場合、使用制限は再起動でリセットされます）。カウントは使用制限の期間が切り替わるたびにリセットされ、モジュールがアンロードされたときにクリアされます。

**廃止**——呼び出されたときに自動的に廃止文を返し、`deprecated_reject=True` の場合、実行を拒否します：

```python
@command("oldcmd", deprecated="新しいコマンドは /newcmd を使用してください", deprecated_reject=True)
async def old_handler(event): ...
```

キーの粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（デフォルト、同一ユーザーが共有）、`"session"`（同一セッションが共有、グループ内と同じ）、`"global"`（すべてのユーザー、すべてのセッションが共有）。

**動作要点**：

- クールダウン / リクエスト制限 / 使用制限がヒットした場合、**静かに破棄**されます（作用域に応じて静かに）；`cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` を宣言した場合、ヒットするとその文を返します。
- コマンドがヒットした時点で認領されます——管理がヒットしたコマンドは、優先度の低いメッセージハンドラに漏れることはありません。
- 管理判定は、すべての権限チェックとパラメータ解析が完了した後、実行前に実行されます：権限のないユーザーはトリガーされず、パラメータが間違っている場合も消費されません。
- クールダウンとリクエスト制限を同時に宣言した場合、クールダウンが先に判定されます（クールダウンがヒットした場合、リクエスト制限のウィンドウは占有されません）；使用制限はクールダウン/リクエスト制限の判定後に実行されます。
- `deprecated=` はデフォルトで返信文を返した後、**実行を継続**します；`deprecated_reject=True` の場合、実行を拒否します（`command.executed` フックは `success=False, error="deprecated"` と記録されます）。
- `/help` リストと単一のコマンドのヘルプは、廃止マークと文を自動的に表示します。
- クールダウンとリクエスト制限の状態はプロセス内メモリに保存され、モジュールがアンロードされたときに自動的にクリアされます。プロセス間共有 / 再起動時の永続化は対象外です（**使用制限のカウントを除く**——ストレージに永続化されます、上記参照）。
- 登録時に宣言を検証します（fail-fast）：構文が不正、キー粒度がホワイトリストの値ではない、reply が主宣言と組み合わされていない場合、`ValueError` が発生します。

### ハンドラのリクエスト制限（throttle=）と防じゅう（debounce=）

メッセージハンドラのスパム防止宣言——同じキーのイベントは、間隔内に1件のみ処理され、それ以外は静かに破棄されます：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

防じゅうとリクエスト制限は補完関係です：**ウィンドウ内で最後の1件のみ実行**され、前の待機中のタスクは自動的にキャンセルされます（検索連想など「入力を停止してから処理する」ような場面に適しています）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message` はすべてサポートしています。`throttle_key=` / `debounce_key=` はコマンド管理と同じキー粒度（user / session / global）で、時間形式は `duration` と同じです。リクエスト制限と `pattern=` / `regex=` などの既存の条件は重複して有効になります（すべて満たす場合にトリガー）；間隔内に破棄されたものは TRACE ログに記録されます。宣言は登録時に検証されます；`throttle=` と `debounce=` の意味は排他的です（両方宣言すると `ValueError` が発生します）。

> **防じゅうは途中で中断されません**：まだ待機ウィンドウを越えていない待機中のタスクはキャンセルされます；すでに越えていて実行中のハンドラは、新しいイベントによってキャンセルされません（awaitポイントで部分的な副作用が発生するのを避けるため）。

### 依存注入（Depends）

共通の依存（データベースセッション、設定の読み取りなど）を依存関数として抽出し、ハンドラは `Depends(依存関数)` をデフォルト値として宣言し、フレームワークはコンテキストオブジェクトを使って依存関数を自動的に呼び出し、名前で注入します：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

デフォルトで**リクエストレベルのキャッシュ**が有効です：1回のイベント配信内では、同じ依存関数は1回しか解析されず、すべての注入ポイントで結果を共有します（`get_db` が1回のイベントで1回だけデータベースセッションを確立するのと同じ）。リクエスト間で自動的に再利用されません。`Depends(get_db, use_cache=False)` を使って、1つの依存のキャッシュを無効にすることもできます。

フレームワークのすべての注入ポイントをカバーします——コマンドハンドラ、イベントハンドラ（`message.on_message()` など）、ライフサイクルフック（`sdk.lifecycle.on`）、SSEルートハンドラ。依存関数の最初の引数は注入ポイントのコンテキストオブジェクト（イベントの場合は `Event`、ライフサイクルの場合は `data`、ルートの場合は `HttpRequest` / `SseEmitter`）です。同期と非同期の依存関数を宣言できます。

**他のモジュールのサービスを宣言する**（構文糖）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(モジュール名, メソッド名, *固定パラメータ)` は、依存関数内で `sdk.module.call(...)` を呼ぶのと同じです。モジュールのインスタンス化（`__init__`）は対象外です——インスタンス化の際にはコンテキストオブジェクトがありません。FastAPIを搭載したHTTPルートは、FastAPIの元の `fastapi.Depends` を使用してください。

**動作要点**：

- 登録時に宣言を検証します（fail-fast）：依存が呼び出せない、または `args=` / `options=` パラメータと重複する場合は `ValueError` が発生します。
- 依存関数が発生する例外とハンドラ自身の例外は、同口径で処理されます（コマンドは自動的にエラーを返します）。
- `Depends` を宣言しないハンドラはゼロオーバーヘッドです（配分時にリフレクションがありません）。
- ライフサイクルフックは `lifecycle.emit_sync` によってトリガーされ、`Depends.module` が含まれる非同期依存（含む）が宣言されている場合、フック全体がイベントループでスケジュールされ、`emit_sync` が返るまで実行が完了していることを保証しません。同期エントリ `sdk.module.disable()` が呼び出された `on_unload` は同期依存を使用する必要があります。
- FastAPIを搭載したHTTPルートは、FastAPIの元の `fastapi.Depends` を使用してください。

### コマンドグループ

```python
@command("admin.reload", group="admin", help="モジュールを再読み込み")
async def reload_handler(event):
    await event.reply("モジュールを再読み込みしました")

@command("admin.stop", group="admin", help="ロボットを停止")
async def stop_handler(event):
    await event.reply("ロボットを停止しました")
```

`group` パラメータはヘルプリストの分類にのみ使用されます。上記の例では `admin.reload` は**1つの全体的なコマンド名**です（ドットは命名スタイルの一部で、ユーザーは `/admin.reload` を入力する必要があります）。

### サブコマンド

コマンド名は**空白で区切られた複数のトークン**形式をサポートし、`/admin add`、`/admin user ban` などのサブコマンドを実現します：

```python
@command("admin", help="管理コマンド")
async def admin_handler(event):
    await event.reply("使用法：/admin add | /admin remove")

@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"管理者 {target} を追加しました")

@command("admin remove", aliases=["a remove"], help="管理者を削除")
async def admin_remove_handler(event):
    await event.reply("管理者を削除しました")
```

マッチングルール（**最長前接辞マッチ**）：

- `/admin add x` は `admin add` に優先的にマッチし、`event.get_command_args()` は `["x"]`（サブコマンド名の後の引数）を返します
- `admin` だけが登録されている場合、`/admin add x` は `admin` にマッチし、`get_command_args()` は `["add", "x"]`（歴史的な動作）を返します
- 別名は複数トークン形式（例：`a remove`）もサポートし、単一トークンの別名（例：`a`）もサブコマンドに指定できます
- 親子コマンドが同時に登録されている場合、登録されていないサブコマンドの入力（例：`/admin list x`）は親コマンドに降格します

**権限継承**：サブコマンドに `permission` を宣言していない場合、直近に権限を宣言した祖先コマンドの権限を自動的に継承します——`/admin` を保護すれば、その下のすべてのサブコマンドも自動的に保護されます。サブコマンド自身が宣言した権限が優先されます：

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="管理コマンド")
async def admin_handler(event):
    ...

# permissionを再宣言する必要はありません、adminを継承します
@command("admin add", help="管理者を追加")
async def admin_add_handler(event):
    ...
```

注意：`master=True` と `hidden` **は継承されません**、必要に応じてサブコマンドで個別に宣言してください；ユーザーACL（ホワイトリスト/ブラックリスト）はコマンドの完全な名前でマッチし、glob規則はサブコマンド全体をカバーできます。

`/help` のコマンド概要では、サブコマンドは可視の親コマンドの下にインデントされて表示されます（`admin` → `admin add` は1段階インデント、`admin user` → `admin user ban` は2段階インデント）。

### コマンドの権限とアクセス制御

コマンドの権限は3層に分かれ、上から下へ順に判定されます（**上層が拒否した場合、下層は見ません**）：

```python
# ① コマンドの権限ACL（ユーザー側の設定）：コマンドのユーザーのホワイトリスト/ブラックリスト、拒否時は「権限不足」を返す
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

**コマンドのユーザーACL**（`ErisPulse.event.overrides.acl`）：ユーザーは任意のコマンドにユーザーのホワイトリスト/ブラックリストを設定できます。コマンド名とユーザー識別子のエントリは、正確なマッチ、glob、`re:` 正規表現（例：コマンド名 `"roll*"`、ユーザー識別子 `"onebot11:u_vip*"`）をサポートし、拒否時は「権限不足」を返します：

```toml
# config.toml —— 123456 だけが restart を実行可能；666 は一律拒否
[ErisPulse.event.overrides.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

`event.command.acl` / `event.command.default_allow` に記述しても効果はありません：コマンドの読み込み時にこれらのキーが検出されると警告が表示され、`event.overrides.*` に移行するよう指示されます。

判定順序：`deny` がヒット → 拒否；`allow` が空でヒットしない → 拒否；ACLが設定されていない場合は `event.overrides.acl_default_allow` に従います（`false` = より厳格なモード、ACLがなければ拒否；`true` の場合は、開発者がデフォルト `master=True` / `permission` を使用します）。

実行時API（コマンド名はglobでサポート）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 允許リスト
command.deny_user("restart", "onebot11", "666")       # 拒否リスト
command.remove_acl("restart")                          # ホワイトリスト/ブラックリストを削除
command.get_acl("restart")                             # 現在のリストを取得
```

> コマンドハンドラはイベントパッケージからインポートされます：`from ErisPulse.Core.Event import command`；SDKイベントパッケージからもアクセスできます：`sdk.Event.command`（これらは同一のシングルトンです）。モジュール内では通常、コマンドデコレータと一緒にインポートされます（`from ErisPulse.Core.Event import command`）。

コマンド間やユーザー間の**イベントレベル**のアクセス制御（特定の人の、特定のグループの、特定のBotのメッセージを受け取るかどうか）は、**アイデンティティ次元**（`scope.identity`）で行います；**モジュールレベル**の可用性（どのモジュールが使えるか）は、**モジュール次元**（`scope.platforms / bots / sessions`）で行います。
詳細は[スコープ（scope）](../advanced/scope.md)を参照してください。

> おすすめ：コマンド内部でビジネスロジックを連動させるには `master=True` / `permission` を使用してください；純粋にユーザー/グループによるアクセス制御には、スコープアイデンティティ次元を使用してください；モジュールの可用性を制御するには、スコープモジュール次元を使用してください。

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

### 並行イベント処理

ErisPulseのイベントシステムは、**同じ優先度では並行、異なる優先度では直列**のスケジューリングモデルを採用しています：

```
イベント到着
    ↓
priority=10 組: [ハンドラC || ハンドラD] 並行 → 結果を結合
    ↓ (中断されなければ)
priority=0 組: [ハンドラA || ハンドラB] 並行 → 結果を結合
    ↓
...
```

- **同じ優先度では並行**：同じ優先度の複数のハンドラは同時に実行され、スループットが向上します
- **異なる優先度では直列**：異なる優先度のグループは順番に実行されます（数値が大きいほど先に実行）、高優先度のハンドラが先に実行されます
- **Copy-On-Write**：ハンドラが変更しない場合はコピーを作成せず、オーバーヘッドをゼロにします
- **競合処理**：同じ優先度で複数のハンドラが同じフィールドを変更した場合、最後に変更された値を使用し、警告ログを記録します
- **中断機構**：任意のハンドラが `event.done()`（デフォルト）または `event.done(claim=False)` を呼び出すと、以降の低優先度のグループをスキップします。認領とブロックの違いは、以下の[「リンク制御：認領とブロック」](#リンク制御認領とブロック)を参照してください。

```python
# 例：同じ優先度のハンドラが並行実行
@message.on_message(priority=0)
async def handler_a(event):
    # 作業Aを処理
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # handler_aと並行して実行
    event['result_b'] = process_b()

# 異なる優先度で直列実行
@message.on_message(priority=10)
async def handler_c(event):
    # 一番優先度が高い、最初に実行
    pass
```

> **並行上限**：すべてのマッチするハンドラのタスクは**即座に作成**されますが、シグナルマニュアルで**同時実行数の上限**が制限されます。デフォルトの上限は **64**（`ErisPulse.framework.handler_max_concurrency`、ホットアップデート可能）です。上限を超えたタスクはシグナルマニュアルで待機し、前のタスクが完了した後に進みます。イベントの急増時にはこれが「減圧弁」になります。
>
> **遅いログ**：個々のハンドラが1秒以上かかる場合、フレームワークはログにWARNINGを出力します（`handler_slow`）。`wait_reply`の待機時間は処理時間から差し引かれ、ユーザーの返信を待つことで誤った遅延とみなされることはありません。

## ミドルウェア: 分配前に変更または拒否

ミドルウェアはイベント配分**の前に**順序的に実行され、ファイアウォール、リクエスト制限、イベントの脱敏などの正統な実装ポイントです：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 拒否: イベントは破棄され、どのハンドラにも渡されず、出力副作用もありません
    data["checked"] = True    # データを返す: イベントの負荷を変更（歴史的な動作と一致）
    # Noneを返す: 放行、負荷は変更されません（歴史的な動作）
    return data
```

| 戻り値 | 行動 |
|--------|------|
| `False` | **拒否**：イベントは即座に破棄され、どのハンドラにも渡されません |
| `dict` | イベントの負荷を変更して配分を続ける |
| `None` | 放行、負荷は変更されません |

拒否された場合、フレームワークはTRACEログを出力し、`adapter.event.blocked`ライフサイクルフックをトリガーします（ミドルウェア名と完全なイベントを含む）、ユーザーが「イベントがなぜ反応しなかったのか」を監査するために使用します。

## コマンドの配分決定チェーン: なぜコマンドが実行されないのか

1つのコマンドメッセージは次のように処理されます: **コマンドテキスト判定（プレフィックスマッチ、その後はメンションの帰属：`must_at_bot` は本アカウントをメンションすることを要求、`ignore_other_mentions` はデフォルトで有効—メッセージが他のアカウントをメンションして始まる場合はマッチしない、コマンドパラメータ内のメンションは `/ban @某人` などには影響しない）→ コマンド名/エイリアスのマッチ（マッチしなかった場合はスペルミスの提案付き）→ マッチしたら認領 → 作用域 → ユーザーACL → マスター → 権限 → クールダウン/リクエスト制限 → 使用制限（usage）→ 廃止（deprecated、notice/rejected）→ パラメータ解析 → 実行**（ミドルウェアはイベント層で拒否できる、上節参照）。途中で1つでも満たさなければ終了する；治癒がヒットした場合、デフォルトで静かに破棄される。権限系の拒否はユーザーに返信する。廃止は宣言に従って返信または拒否する。

テスト中 `ErisPulse-Testing` の `dispatch()` はこの決定チェーンを直接返します（`DispatchTrace`、`trace.explain()` で逐行の因果を出力）。本番環境では `ErisPulse.Core.Event.start_dispatch_trace()` を使って同様の記録を収集できます。trace は `must_at_bot` / メンションの帰属拒否時に、アダプタ変換層が mention セグメント（`user_id` を持つ）とイベント `self` フィールドを出力したかを確認する必要があります——これらの欠如は [イベント変換器 - メンションの帰属判定のイベント契約](../developer-guide/adapters/converter.md#メンションの帰属判定のイベント契約) を参照してください。

また `ErisPulse.runtime` は3つの診断APIを提供します：`explain_module(モジュール名)` は「モジュールがなぜロードされなかったのか」を回答します（未登録 / 遅延ロード / 設定で禁止 / 依存が不足 / SDKのバージョンが満たしていない、順に原因を示す）、`explain_event(イベント)` は「イベントがなぜ反応しなかったのか」を回答します（アダプタが登録されていない / アイデンティティがブラックリスト / モジュールセッションが遮断 / コマンドがマッチしない）、`explain_trace(trace_id)` は「このメッセージが返信されなかった理由」を回答します——trace-id に基づいてセッションのトランスクリプトから完全な出入力のタイムラインを集約し、結論を示します（返信されなかった / 返信された / トランスクリプトが有効化されていない）；`format_report()` を使って人間が読める結論をレンダリングします。`explain_trace` は [セッション転写](../advanced/transcript.md) に依存しており、有効化されていない場合は空の結果ではなく明確な結論を返します。

## スコープフィルタリング: なぜ私のモジュールはメッセージを受け取らないのか

イベントが到着した後、2つの**静かな**フィルタがあります（どちらも返信せず、エラーも出さない）：

1. **アイデンティティ次元**（`ErisPulse.scope.identity`）：イベントが分発入口に到着したときに、ユーザー > グループ > Bot > アダプタの順に、受け取るかどうかを判定します。
   拒否された**イベント全体**は直接破棄され、どのハンドラ（コマンド分発器を含む）もトリガーされません。
2. **モジュール次元**（`ErisPulse.scope`）：イベントがモジュールのハンドラ/コマンドに到着したときに、セッション > Bot > プラットフォームの順に、そのモジュールが利用可能かどうかを判定し、**通過しない場合は静かにスキップ**されます。

```toml
# 例1：特定のグループのすべてのメッセージを伝播しない
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：MyModuleを特定のBotにブロック
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

この場合、そのグループのメッセージが到着したときに、`MyModule` のコマンドとイベントハンドラは**すべてスケジュールされません**。これはバグではなく、フィルタリング機構です——「モジュールが反応しない」のトラブルシューティングでは、まず作用域のアイデンティティとモジュールのバインディングを確認してください。

- フィルタリングログは **TRACE** レベルでしか表示されません（`core.scope.identity_denied` / `core.scope.denied`）、デフォルトの INFO では痕跡が一切見えません
- フレームワークレベルのハンドラ（コマンド分発器 `scope_exempt=True`）は**モジュール次元**の影響を受けませんが、**アイデンティティ次元**の影響を受けます（イベント全体が破棄されているため）
- コマンド実行前に3つ目のフィルタがあります：コマンドユーザーACL（拒否時は「権限不足」を返す、上節参照）
- 4つ目のフィルタは**イベント上書き**（下節参照）

> [!NOTE]
> **作用域フィルタリングとイベント認領（claim）の関係**：2つの静かなフィルタはハンドラ**のスケジュール前に**発生します——フィルタでスキップされたハンドラは実行されず、当然認領状態にもなりません。イベントが認領されたかどうかは、**実行された**ハンドラ（コマンドが認領、返信が認領、明示的に呼び出された）によってのみ決定されます；作用域拒否自体は認領もブロックもしません（静かにスキップし、メッセージは分発チェーンを完了します）。

> 作用域の設定、マッチングの構文、実行時APIは [作用域（scope）](../advanced/scope.md) を参照してください。

## イベント上書き: モジュールのコードを変更せず、任意のイベントタイプの動作を上書き

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

イベントハンドラが登録時に宣言したパラメータ（`pattern` / `regex` / `master` / `hidden` など）は**開発者のデフォルト**に過ぎません。一括上書きシステムにより、ユーザーは**イベントタイプ**に基づいて任意のモジュールの動作を上書きできます——OneBot12標準タイプ（meta / message / notice / request）とErisPulse拡張タイプ（command）は、それぞれ独自の上書き可能なパラメータを持っています：

| イベントタイプ | 上書き可能なパラメータ | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | テキストトリガー条件 + メッセージサブタイプホワイトリスト |
| `notice` | `detail_types` / `pattern` / `regex` | 通知サブタイプホワイトリスト + テキスト条件 |
| `request` | `detail_types` / `pattern` / `regex` | リクエストサブタイプホワイトリスト + テキスト条件 |
| `meta` | `detail_types` | メタイベントサブタイプホワイトリスト（connect / heartbeat など） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | コマンド実装パラメータ（ユーザーが優先） |
| `acl`（command専用） | `allow` / `deny` | コマンドユーザーホワイトリスト/ブラックリスト（コマンド名とユーザー識別子は統一のマッチング構文に対応） |

```toml
# message：テキストトリガー条件を上書き（コード内の条件とAND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice：特定の通知サブタイプのみを対応
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：実装パラメータを上書き（ユーザーが優先——制限または開放可能）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：コマンドユーザーホワイトリスト/ブラックリスト（コマンド名とユーザー識別子のエントリは正確 / glob / re: 正規表現に対応）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]

# ACLのデフォルト（false = より厳格なモード：ACLがなければ拒否）
acl_default_allow = true
```

実行時API（`from ErisPulse.Core.Event import overrides` または `sdk.Event.overrides`，
**タイプサブネームスペース**——各タイプ対称の `set` / `get` / `delete` 三件組）：

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # messageテキスト条件
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # コマンドパラメータ
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # コマンドユーザーブラックリスト

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # 開発者のデフォルトに戻す
```

- 上書き条件とハンドラコード内の条件は**同時に有効**されます（ANDの意味）；`command`パラメータは開発者の宣言と**深くマージ**されます（上書きが優先）
- `detail_types`：イベントに `detail_type` が欠如している場合は通過します（未知のイベントを誤って破棄しない）
- `pattern` / `regex`：テキストのないイベント（connect / heartbeat など）は制約を受けず、直接通過します
- `command`上書きのキー `master` はストレージのキー `must_master` と同期されます；コマンドの無効化は `acl` deny に従います
- **キー名のマッピング説明**：`overrides.command.set("My", "restart", master=True)` のパラメータ名
  `master` は設定の別名に過ぎず、実際のストレージのキーと `get()` が返すキー名は統一して **`must_master`**
  （`get()` は `{"must_master": true}` を返す）——実行時の判定はストレージのキーを読み取るので、
  `master` キー名で読み取らないでください
- 設定は変更されると即座に有効化（ホットアップデート）、フォーマットの検証が警告されます（未知のパラメータ / 不正なエントリは無視されます）

## リンク制御：認領とブロック

> [!NOTE]
> `event.done()` / `event.mark_processed()` の `claim=` / `stop=` パラメータは ErisPulse **2.7.1+** が必要です。

ErisPulse は「認領」と「ブロック」の2つの正交的な概念を解き、`event.done()` で統一的に制御することで、コマンド処理の周りにログ、監査、権限などの観測層を重ねることができます。

**2つの概念の正確な定義**：

- **認領（claim）**：イベントがこのハンドラによって処理されたことをマークします（`_processed` に書き込みます）。コマンド分発器は認領されたイベントを見ると**重複を避ける**——同じメッセージが複数のコマンドハンドラに処理されないようにします。典型的なシナリオ：コマンドがマッチした後に認領し、コマンド分発器が再介入しないようにします。
- **ブロック（stop）**：イベントが**より低い優先度**のハンドラに伝播しないようにします（`_propagation_stopped` に書き込みます）。より低い優先度のハンドラはこのイベントを見なくなります。典型的なシナリオ：より高い優先度のハンドラがイベントを完全に処理した後、より低い優先度のハンドラが実行されないようにしたい場合。

| `event.done(...)` | 認領 | ブロック | シナリオ |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | コマンド / ハンドラが処理完了した標準的なやり方 |
| `event.done(stop=False)` | ✔ | ✘ | 認領のみ、低優先度の観測者（ログ / 統計）が残る |
| `event.done(claim=False)` | ✘ | ✔ | ブロックのみ（ファイアウォール / リクエスト制限）、認領はしない |

`event.done(claim=, stop=)` は `event.mark_processed(claim=, stop=)` の別名で、パラメータと動作は完全に等価です。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 認領 + ブロック（コマンド処理完了の標準的なやり方）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 認領のみ：低優先度は残る（ログ / 統計）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # ブロックのみ：低優先度は実行されないが、認領はしない
```

### コマンドと返信の block 設定

**コマンドがマッチすると認領**：メッセージが登録されたコマンド名（サブコマンド/エイリアスを含む）にマッチすると、権限や作用域の判定結果に関わらず、認領され、デフォルトでブロックされます——権限拒否されたコマンドは低優先度のメッセージハンドラに漏れることはありません（重複応答を防ぐ）。

`block` 設定を解除して、低優先度の観測者（ログ / 審計 / 権限）がこれらのメッセージを見られるようにすることができます：

```toml
[ErisPulse.event.command]
block = false   # コマンドメッセージは低優先度のハンドラに流れる（認領は影響しない、重複消費はしない）

[ErisPulse.event.wait_reply]
block = false   # wait_reply で消費された返信は低優先度のハンドラに流れる
```

> 注意：`block` は**ブロック**（stop）のみを制御しますが、**認領**（claim）には影響しません——マッチしたコマンドは決してメッセージハンドラに重複消費されません；コマンドにマッチしないメッセージは通常通りメッセージハンドラに流れます。

## 通知イベント処理

### 友達追加

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "新朋友"
    await event.reply(f"友達追加ありがとうございます、{nickname}！")
```

### グループメンバー増加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"ようこそ、{user_id} さん、グループ {group_id} へ！")
```

### グループメンバー減少

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"{user_id} さんがグループ {group_id} から退出しました")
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
    
    # アダプタAPIを使ってリクエストを処理することもできます
    # 具体的な実装は各アダプタのドキュメントを参照してください
```

### グループ招待リクエスト

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"グループ {group_id} の招待、{user_id} さんからです")
```

## メタイベント処理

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
    sdk.logger.debug(f"{platform} ハートビート検出")
```

### Botステータス照会

アダプタがメタイベントを送信すると、フレームワークは自動的にBotのステータスを追跡し、いつでも照会できます：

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

# 完全なステータスサマリーを取得
summary = sdk.adapter.get_status_summary()
```

## インタラクティブ処理

### replyメソッドを使って返信を送信

`event.reply()`メソッドは、@、返信などの機能をサポートする様々な修飾パラメータを備え、メッセージの送信を便利にします：

```python
# 簡単な返信
await event.reply("こんにちは")

# 異なるタイプのメッセージを送信
await event.reply("http://example.com/image.jpg", method="Image")  # 画像
await event.reply("http://example.com/voice.mp3", method="Voice")  # 音声

# 単一のユーザーに@
await event.reply("こんにちは", at_users=["user123"])

# 複数のユーザーに@
await event.reply("皆さんこんにちは", at_users=["user1", "user2", "user3"])

# メッセージに返信
await event.reply("返信内容", reply_to="msg_id")

# 全体に@
await event.reply("お知らせ", at_all=True)

# 組み合わせ：@ユーザー + 返信メッセージ
await event.reply("内容", at_users=["user1"], reply_to="msg_id")
```

### ユーザーの返信を待つ

```python
@command("ask", help="ユーザーに尋ねる")
async def ask_handler(event):
    await event.reply("あなたの名前を教えてください:")
    
    # 30秒のタイムアウトでユーザーの返信を待つ
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"こんにちは、{name}！")
    else:
        await event.reply("タイムアウトしました。もう一度入力してください。")
```

> [!TIP]
> **待機中でもコマンドは使用可能**（2.8.3+）：コマンドプレフィックスで始まり、登録されたコマンドにマッチするメッセージ（例：`/cancel`）は**返信内容としてではなく、コマンドとして実行**されます。待機は中断されず、ユーザーはいつでもキャンセル/切り替えができます。コマンド実行後も返信を続けることができます。以前の動作で「すべてのテキストを待つ」必要がある場合：`ErisPulse.event.wait_reply.cmdpass = true` を設定するか、`wait_reply(cmdpass=True)` を一時的に使用してください。

### 認証付きの待機返信

```python
@command("age", help="年齢を尋ねる")
async def age_handler(event):
    def validate_age(event_data):
        """年齢が有効かどうかを認証"""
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

ユーザーの確認/否定を待つ。自動的に組み込みの日本語/英語の確認語を認識します：

```python
@command("confirm", help="操作を確認")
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
        await event.reply(f"選択しました：{colors[choice]}")
    else:
        await event.reply("選択時間切れ")
```

**マージモード**：`merge_prompt=True` の場合、選択項目をプロンプトに統合し、指定された `method` で1つのメッセージとして送信します：

```python
# Markdownでマージされたプロンプト + 選択項目を送信
choice = await event.choose(
    "## 色を選択してください\n{options}\n番号を入力してください",
    ["赤", "緑", "青"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` 占位符は選択項目の挿入位置を制御します；記述しない場合はプロンプトの末尾に追加されます。
> `placeholder` パラメータでカスタム占位符（例：`placeholder="[choices]"`）を指定できます。
> `options_format="auto"`（デフォルト）は、`method` に応じて自動的に形式を選択します：Markdown→無序リスト、Html→順序リスト、その他→テキストリスト。
> テキストメソッド（Text/Markdown/Htmlなど）はデフォルトで選択項目を末尾にマージします；非テキストメソッド（Imageなど）はデフォルトで2つのメッセージに分割します。

### フォーム収集 (collect)

複数ステップでユーザー入力を収集します：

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
        await event.reply("登録時間切れまたは入力が無効")
```

### 任意のイベントを待つ (wait_for)

特定の条件を満たす任意のイベントを待つ、同一ユーザーに限定されない：

```python
@command("wait_member", help="新メンバーを待つ")
async def wait_member_handler(event):
    await event.reply("新メンバーの加入を待っています...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"ようこそ、{evt.get_user_id()} さん！")
    else:
        await event.reply("時間切れ")
```

### 多段対話 (conversation)

インタラクティブな多段対話コンテキストを作成します：

```python
@command("survey", help="アンケート")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("アンケートにご協力ありがとうございます！")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("対話が時間切れ、さようなら！")
            break
        
        text = reply.get_text()
        
        if text == "終了":
            await conv.say("さようなら！")
            break
        
        await conv.say(f"入力内容：{text}、続行するか「終了」で終了")
```

### 組み込みの確認語

ErisPulse は中英の確認語の集合を内蔵しています：

- **確認語** (`CONFIRM_YES_WORDS`): はい、yes、y、確認、確定、好、いい、ok、true、対、うん、行、同意、問題ない...
- **否定語** (`CONFIRM_NO_WORDS`): 否、no、n、キャンセル、いいえ、不要、だめ、cancel、false、間違っている、拒否、できない...

## イベントデータのアクセス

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
    
    # 元データ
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

内蔵メソッドの他、各プラットフォームアダプタはプラットフォーム固有のメソッドを登録し、プラットフォーム固有のデータにアクセスしやすくします。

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

プラットフォームが特定のメソッドを登録しているかどうかは、そのプラットフォームがどのようなメソッドを登録しているかを確認することができます。

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> 各プラットフォームが登録する固有メソッドは、対応する [プラットフォームドキュメント](../platform-guide/) を参照してください。

## イベントデータの添付ファイル直接取得

ユーザーが送信した画像 / 音声 / 動画 / ファイルは、メッセージセグメントを解析したり、file_id と URL を区別したり、ダウンロードを橋渡ししたりする必要がありません。イベントオブジェクトは3つのメソッドを提供します：

| インターフェース | 戻り値 | 解析と I/O |
|------|------|------|
| `event.files` | 元のメディアセグメントの参照リスト | 解析ゼロ、I/Oゼロ |
| `await event.get_files(type="data")` | 全ての添付ファイルのリスト | 最初の解析とローカルに保存された `ep:` リソース、以降はイベントインスタンスのキャッシュを共有 |
| `await event.get_file(type="data")` | 最初の添付ファイル；メディアセグメントがない場合は `None` | `get_files` とキャッシュを共有 |

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def handle_file(event: Event):
    for seg in event.files:              # 元のメディアセグメントの参照、解析ゼロ I/Oゼロ
        sdk.logger.debug(seg["type"])

    files = await event.get_files()      # 全ての添付ファイル（バイト列）
    for f in files:
        if "error" in f:                 # 単一セグメントの解析失敗は他の添付ファイルに影響しない
            sdk.logger.warning(f"添付ファイルの解析に失敗しました: {f['error']}")
            continue
        sdk.logger.info(f"{f['segment_type']} {f['name']}: {f['size']} バイト")

    first = await event.get_file()               # 最初の添付ファイル（添付ファイルがない場合は None）
    paths = await event.get_files(type="path")   # 全ての添付ファイルをローカルパスに保存
    urls = await event.get_files(type="url")     # 全ての添付ファイルのプラットフォーム元 URL
```

フレームワークはメッセージの最上位の `image` / `audio` / `video` / `file` メディアセグメントを収集し、各セグメントをソースに応じて解析し、フレームワークのファイルバックエンド（内容アドレス、`sdk.file`）に保存します：

| セグメントのソース | 解析方法 |
|--------|---------|
| `data.file_id` が `ep:` で始まる | フレームワークのファイルバックエンド（`sdk.file`）で解析し、アダプタ間で利用可能 |
| `data.file_id` がプラットフォームの ID である | 本イベントアダプタの `adapter.Api.get_file` で解析；失敗した場合はセグメント内に含まれる http(s) ソース URL（`data.url` / `data.file`）に回退し、それでも失敗した場合（セグメント内に URL がない）は、その項目に `error` が記録される |
| `data.file` が bytes である | 直接保存 |
| `data.file` がローカルパスである | 読み取って保存 |
| `data.file` が URL である | フレームワークの HTTP クライアントを使ってダウンロードして保存 |

各添付ファイル項目は常に `segment_type` / `name` / `file_id`（`ep:` 規格 ID に限定）/ `source_file_id`（プラットフォームの元の ID、なければ空文字）/ `sha256` / `size` を含み、`type` に応じて負荷を付加します：

| type | 付加負荷 | 説明 |
|------|---------|------|
| `data`（デフォルト） | `data`（bytes） | 添付ファイルのバイト列 |
| `path` | `path` | フレームワークのファイルバックエンドのローカルパス |
| `url` | `url` | プラットフォーム元の URL；このセグメントにプラットフォーム元の URL がない場合は `error` で記録される |
| `ref` | なし | `file_id` / メタデータ / `size` / `sha256` のみ、負荷を含まない |

解析に失敗した項目は `error`（str）で記録され、**全体がクラッシュすることはない**。イベントにメディアセグメントがない場合、`get_files()` は空のリストを返し、`get_file()` は `None` を返す。同じイベントインスタンスの解析結果はキャッシュされ、繰り返し呼び出しは繰り返しダウンロードしない。

`inbound_pin = true` の場合、これは「到着時事前取得」です：イベントの作成時に実行中のイベントループがあれば、バックグラウンドで解析してフレームワークのファイルバックエンドに保存します；`get_files` / `get_file` は事前取得タスクを待って（共有結果、繰り返しダウンロードしない）、事前取得に失敗したセグメントは初回消費時に1回だけ再試行します。

```toml
[ErisPulse.file]
inbound_pin = true   # 入力メディアの到着時事前取得：イベントの作成時にバックグラウンドで解析して保存し、ep: file_id を発行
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

- **イベントオブジェクト自体を操作したい場合**：[Eventラッパークラスの詳細](../developer-guide/modules/event-wrapper.md)を参照し、Eventの全メソッドの権威あるリファレンスを確認してください。
- **より複雑なメッセージを送信したい場合**：[プラットフォーム特徴ガイド](../platform-guide/README.md)でSendDSLチェーン送信、送信ルール、バッチ構築の詳細を確認してください。[一般的なタスクの例](common-tasks.md)には、リトライ / タイムアウト / バッチの既成コードがあります。
- **機能を書き終えて設定とデプロイが必要な場合**：[ユーザー使用ガイド](../user-guide/)に進み、設定ファイルとCLI管理はすべてそこにあります。