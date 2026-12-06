# スコープ（scope）

> [!TIP]
> **この記事を読むべきタイミング**：モジュールの可用性、イベントの受信制限、または出力アクションの制限を制御する必要がある場合。不要であれば飛ばしても他の機能の使用に影響はありません。

> **読了後わかること**：モジュールの可用性 / イベントの受信制限 / 出力アクションの3つのスコープ次元それぞれの設定パス、判定優先度と拒否動作、実行時APIの使い方、およびスコープのブロッキングがどのように観測可能か（`scope.blocked` イベント）。
>
> **本記事で取り上げない内容**：リソースの所有権と解放（[所有権（owner）システム](ownership.md)）；コマンドACLとイベントのオーバーライド（[イベント処理の入門](../getting-started/event-handling.md)）。

> [!NOTE]
> この機能は ErisPulse **2.8.0+** が必要です。

スコープは以下の4つの質問に答えます：**どのモジュールが利用可能か、どのイベントを受け取るか、どのテキストを処理するか、モジュールが外部に何ができるか**。制御権は完全にユーザーに委ねられます：モジュール / アダプタ / プロセッサ / 出力呼び出しの登録の**上位**（設定 `ErisPulse.scope` または実行時 `sdk.scope`）で一括宣言し、イベントパイプラインは入口、プロセッサフィルタ、出力ゲートで自動的に読み取り実行されます。

| 次元 | 制御対象 | 拒否動作 | 設定パス |
|------|---------|---------|---------|
| **① モジュール** | どのモジュールが利用可能か（プラットフォーム / Bot / セッションの3段階） | フィルタされたモジュールはトリガされず、返信もしない（`scope.blocked` イベントをブロードキャストし、一致したコマンドはブロックされる） | `scope.platforms / bots / sessions` |
| **② 身元** | イベントの受信可否（アダプタ / Bot / セッション / ユーザーの4段階） | 入口で完全に破棄される（`scope.blocked` イベントをブロードキャスト） | `scope.identity.*` |
| **③ 出力** | モジュールがどのような出力呼び出しを実行できるか（メッセージ / API / 要求、メソッドレベルの白黒リスト） | 失敗レスポンス（`retcode=34601`） | `scope.actions` |

> **関連システム**：コマンドは特別なメッセージイベントハンドラであり、そのユーザーブラックリスト/ホワイトリスト（ACL）と実装パラメータのオーバーライドはコマンドシステムが保持する（`ErisPulse.event.command`）。
> [イベント処理の入門](../getting-started/event-handling.md) と [設定ガイド](../user-guide/configuration.md) を参照してください。

{!--< tips >!--}
1. `from ErisPulse.Core import scope` でシングルトンをインポート（`sdk.scope` は同じオブジェクト）
2. 判定：`scope.is_allowed(...)` / `scope.is_identity_allowed(...)` / `scope.is_action_allowed(...)` はそれぞれ①②③の3つのゲートに対応
3. 読み書き：次元化されたパラメータメソッド（IDEで補完可能）—— `scope.set_module(...)` / `scope.set_identity(...)` / `scope.set_action(...)`；
   また、辞書式のバックアップメソッド `scope.get(path)` / `scope.set(path, v)` / `scope.delete(path)` も存在
4. イベントハンドラのテキスト条件オーバーライドは [イベント処理の入門 · イベントオーバーライド](../getting-started/event-handling.md#イベントオーバーライド不改模块代码覆写任意事件类型的行为) を参照；
   コマンドACL / パラメータオーバーライドは[イベント処理の入門](../getting-started/event-handling.md)を参照
{!--< /tips >!--}

## マッチング条目構文（全システム共通）

スコープのすべての「名前リスト」（モジュール名、身元キー、出力条目）は、同一のマッチング構文（`ErisPulse.Core.text_match`）を使用します：

| 構文 | 例 | 説明 |
|------|------|------|
| 精確名 | `"Chat"` | 全値比較、**大文字小文字は区別しない** |
| glob | `"Tool*"`、`"spam_*"` | `*` 任意文字列 / `?` 単一文字 / `[seq]` 文字集合、大文字小文字は区別しない |
| 正規表現 | `"re:^Danger.*"` | `re:` 前置きで宣言、正規表現 `search` でマッチ、デフォルトで大文字小文字は区別しない |

- 不正な正規表現は**静かに降格**して「マッチしない」（エラーは出さず、クラッシュしない）
- デコレータのパラメータ（`pattern=` / `regex=`）は固定の意味：`pattern` は glob、`regex` は正規表現のソースコード（`re:` 前置きなし）；スコープ設定内の正規表現条目は**必ず** `re:` 前置きが必要

## グローバルバックアップ：`default_allow`

`default_allow` は**グローバルで唯一**のバックアップスイッチ（デフォルト `true`）で、2つの判定次元に共通して効果があります：

- **モジュール次元**：どのバインディングにも一致しない場合 → `default_allow` で許可 / 拒否を決定
- **身元次元**：どの戦略にも一致しない場合 → `default_allow` で許可 / 拒否を決定

`false` に設定すると「暗黙の拒否」厳密モードが有効になり、ホワイトリスト方式で管理され、**明示的に許可されていないものはすべて拒否**されます。

> **例外**：③ 出力次元は**`default_allow`の影響を受けない**——それは独立した絞り込みスイッチで、デフォルトはすべて許可され、明示的なルールのみが制限する（フレームワーク層の owner が空の呼び出しは常に許可される）。このように厳密なグローバルモードでも、すべてのモジュールのメッセージ返信が意図せず切断されることはない。コマンドACLには独立した `ErisPulse.event.command.default_allow` バックアップがあり、互いに影響しない。

## 設定ファイル

```toml
[ErisPulse.scope]
default_allow = true        # グローバルバックアップ（false = 暗黙の拒否厳密モード）
cache_size = 1024           # LRUキャッシュサイズ

# ── ① モジュール次元（優先度：セッション > Bot > プラットフォーム）──
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]   # ホワイトリスト：精確名 / glob / re: 正規表現
blocked = ["re:^Danger"]
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Chat"]
merge = true                  # プラットフォームレベルのバインディングに追加（デフォルトは全体上書き）
[ErisPulse.scope.sessions.onebot11."789012345"]
modules = ["Chat"]

# ── ② 身元次元（優先度：ユーザー > セッション > Bot > アダプタ）──
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                   # アダプタ全体のイベントを破棄
[ErisPulse.scope.identity.bots.onebot11."123456"]
deny = true
[ErisPulse.scope.identity.sessions.onebot11."g_blocked"]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true
[ErisPulse.scope.identity.users.onebot11."u_bad"]
deny = true
[ErisPulse.scope.identity.users.onebot11."spam_*"]   # 表名に glob / re: 正規表現をサポート
deny = true

# ── ③ 出力次元（デフォルトで全許可、明示的な絞り込みのみが禁止）──
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                    # 送信を全禁止
api = { allow = ["get_*"] }                               # クエリ系の標準APIのみ許可
request = { deny = true }                                 # 要求処理を禁止
```

## ① モジュール次元

**一言で言うと**：プラットフォーム / Bot / セッションの3段階のバインディングで「このコンテキストでどのモジュールが利用可能か」を制御し、フィルタされたモジュールはトリガされず、返信もしない（一致したコマンドはブロックされる）。

「あるコンテキストで、どのモジュールが利用可能か」を回答する。デフォルトではすべて開放される；バインディングを設定するとフィルタリングが開始され、**モジュールとアダプタは変更を必要としない**。

```mermaid
flowchart TD
    A["イベントがモジュールのプロセッサ/コマンドに到達"] --> B{"scope.is_allowed<br/>(platform, bot, module, session)"}
    B --> C{"解析の順序：セッションレベル > Botレベル > プラットフォームレベル<br/>（子レベル merge = true の場合、各条目を並列に結合）"}
    C -->|"一致"| D["blockedに一致 → 拒否<br/>modulesが空でない → ホワイトリストのみ許可<br/>どちらも空 → default_allow"]
    C -->|"一致しない"| E["default_allow（デフォルトはtrue = 許可）"]
    D -->|"拒否"| Z["返信しない<br/>（`scope.blocked` イベントをブロードキャストし、一致したコマンドはブロックされる）"]
```

- **解析優先度**：セッションレベル > Botレベル > プラットフォームレベル、高優先度のバインディングは低優先度を**全体上書き**する；子レベルのバインディングに `merge = true` を書くと、低優先度と**各条目を並列に結合**する（modules / blocked はそれぞれ結合、`merge` は制御キーとして扱い、条目には含まれない）
- **デフォルトの意味**：フィルタされたモジュールのコマンドとプロセッサはトリガされず、返信もしない、TRACEレベルのログで可視（`core.scope.denied`）；ブロードキャストされる `scope.blocked` ライフサイクルイベント（サブスクライブすると、誰がブロックされたか、なぜブロックされたかを観測可能）；一致した**コマンド**はブロックされる——コマンドのテキストは低優先度のメッセージプロセッサに漏れることなく、二重応答の曖昧さを解消する
- **フレームワークプロセッサ**（`scope_exempt=True` または owner が空）は影響を受けない；モジュール名が空（フレームワーク層のリソース）は常に許可される
- **セッション感知のヘルプとコマンド検索**：コマンド検索API（`command.help` / `get_command` / `get_commands` / `get_group_commands` / `get_visible_commands`、および `module.get_commands_overview`）はオプションの `event=` または明示的な `platform=` / `bot_id=` / `session_id=` キーワードをサポートする——現在のセッションで利用できないモジュールのコマンドは結果に含まれない（`get_command` は None を返し、単一コマンドヘルプは「未登録」として扱われる、デフォルトの意味と一致する）；コンテキストを渡さない場合は全量の動作を保持する

### バインディング継承（merge）

デフォルトの上書きの意味は明確で予測可能である；上位レベルに**追加**したい場合は、子レベルに `merge = true` を書く：

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool"]      # プラットフォームレベル：Chat、Toolを許可

[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true                    # このBotで実行される = ["Chat", "Tool", "Music"]
```

- 合併ルール：`modules` と `blocked` はそれぞれ**並列に結合**する；バインディング内では `blocked` が `modules` より優先される
- チェーンの合併：プラットフォーム → Bot → セッションの順に段階的に追加し、各レベルは `merge` または上書きを個別に決定する

## ② 身元次元（イベント受信制限）

**一言で言うと**：ユーザー / セッション / Bot / アダプタの4段階の戦略で、イベントの受信を完全に破棄し、"受け取るべきでないイベント"を完全に破棄する。`deny` は `allow` より優先される。

「誰のイベントを受け取るか」を回答する。拒否されたイベントは**イベントの配信入口で完全に破棄**される——ミドルウェアやプロセッサ（フレームワークレベルを含む）には届かない（`core.scope.identity_denied` でTRACEレベルのログで可視）。

- **解析優先度**：ユーザー > セッション > Bot > アダプタ、最も具体的な設定された戦略を取る；`deny` は `allow` より優先される
- 各身元に1つのバインディング、バインディングは二元戦略：`allow = true` または `deny = true`；身元ID（アダプタ名 / Bot ID / セッションID / ユーザーID）が表名となる
- 身元IDが表名となる場合、glob / 正規表現（例：`"spam_*"`）がサポートされる（一括でスパムユーザーをブロック）
- 一般的な用途——上位の `deny`、個人の `allow` で「例外許可」を行う：

```toml
[ErisPulse.scope.identity.adapters.onebot11]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true   # アダプタレベルの拒否でも、u_adminのイベントは許可される
```

## ③ 出力次元（モジュールが外部に実行するアクションの制限）

**一言で言うと**：メソッドレベルのホワイトリスト/ブラックリストでモジュールが実行するメッセージ送信 / APIアクション / 要求操作を制限し、拒否された呼び出しはネットワークリクエストを実行せず、`retcode=34601` を返す。

モジュールが**実行する出力アクション**を制限：メッセージ送信 / 標準APIアクション / 要求操作。3つのアクションはそれぞれのDSLに対応する：`Event.reply` と `Send`（send）、`Api` / `call_api`（api）、`Request` の accept/reject（request）。イベントハンドラの実行中にモジュールが実行する出力呼び出しはモジュールのownerを携帯し、この次元で一括判定される。

### 規則の形態（インライン表）

各アクションのルールはインライン表である：`{ allow = [...], deny = true|[...] }`。同一アクションには1つのルールしか存在できない（TOMLのキーは重複不可、全禁止と細粒度は両立できない）：

```toml
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                  # 全送信禁止（Event.reply / Send DSL）
# またはメソッドレベルの細粒度：send = { allow = ["Text", "Image*"], deny = ["File"] }
api = { allow = ["get_*"] }                             # クエリ系の標準APIのみ許可
# またはアクションレベルのブラックリスト：api = { deny = ["set_*", "leave_*"] }
request = { deny = true }                               # 要求処理のaccept/rejectを禁止
```

- `send` の条目は**送信メソッド名**（`Text` / `Image` / `File` ...）と一致する
- `api` の条目は**標準アクション名**（`get_group_info` / `set_group_name` ...）と一致する
- 条目は精確名 / glob / `re:` 正規表現（全システムの統一構文と一致し、大文字小文字は区別しない）がサポートされる
- `allow` に文字列を1つ書くことは、1つの条目リストと等価：`send = { allow = "Text" }`

### 判定の意味

**デフォルトで全許可**——設定されていない、または owner が空（フレームワーク層の内部呼び出し）はすべて許可される。ルールが設定された場合、以下の順序で判定される：

1. `deny = true` → 拒否
2. `deny` リストに呼び出し名が一致 → 拒否
3. `allow` リストが非空で呼び出し名が一致しない（または呼び出しに名前がない）→ 拒否
4. その他の場合 → 許可

拒否された呼び出しはネットワークリクエストを実行せず、`retcode = 34601` の標準の失敗レスポンスを返す（[api-response §5.3](../standards/api-response.md#53-框架扩展返回码34xxx-平台错误段的低三位自定义)を参照）。3つのアクションは互いに独立しており、1つだけ制限できる。

```python
# 実行時API
sdk.scope.set_action("MyModule", "send", deny=True)              # 全送信禁止
sdk.scope.set_action("MyModule", "send", allow=["Text"])         # 送信をTextのみに制限
sdk.scope.is_action_allowed("MyModule", "send", name="Image")    # False
sdk.scope.is_action_allowed("MyModule", "api", name="get_user_info")  # ルールに従って判定
sdk.scope.delete_action("MyModule", "send")                      # 許可を復元
sdk.scope.get_action("MyModule", "send")                         # そのアクションの現在のルール
```

## 実行時API

スコープの実行時APIは3層に分かれている：**判定**（3つの質問）、**次元化された読み書き**（各次元の `set` / `get` / `delete` パラメータ化メソッド、すべて型注釈付き、IDEで補完可能）、**辞書式バックアップ**（ドット区切りのパスで任意の節に直接アクセス可能）。

```python
from ErisPulse import sdk

scope = sdk.scope
```

### 判定（3つの質問）

```python
scope.is_allowed("onebot11", "123456", "Chat")                 # ① モジュール次元
scope.is_allowed("onebot11", "123456", "Chat", "789012345")    # セッションレベルを含む
scope.is_allowed("onebot11", "123456", None)                   # フレームワーク層のリソース → True

scope.is_identity_allowed("onebot11", "123456", "group_9", "u1")   # ② 身元次元

scope.is_action_allowed("MyModule", "send")                    # ④ 出力次元
scope.is_action_allowed("MyModule", "send", name="Image")      # メソッドレベルの細粒度
```

### ① モジュール次元

```python
# バインディング（パラメータによって階層が決まる：session_id > bot_id > プラットフォームレベル）
scope.set_module("onebot11", bot_id="123456", modules=["Chat", "Tool*"])
scope.set_module("onebot11", blocked=["re:^Danger"])                       # プラットフォームレベル
scope.set_module("onebot11", bot_id="123456", session_id="g9", modules=["Chat"])  # セッションレベル
scope.set_module("onebot11", bot_id="123456", modules=["Music"], merge=True)      # 現有の条目と並列に結合
scope.set_module("onebot11", bot_id="123456", modules=["Chat"], persist=False)    # 一時的な実行時バインディング

# 読み取り / 削除
scope.get_module("onebot11", bot_id="123456")   # {"modules": ["Chat"], "blocked": []}
scope.delete_module("onebot11", bot_id="123456")
```

> `merge=True` は**書き込み時に並列に結合**（既存のバインディングと条目を結合）する；階層間の解析時に `merge = true` が設定されている場合は、上記の[バインディング継承](#绑定继承merge)を参照してください——これらは独立したメカニズムです。

> **実行時バインディング（`persist=False`）の意味**：実行時バインディングは独立したオーバーライド層に保存され、**その後の任意の設定書き込み / 設定ファイルのホットアップデートでも上書きされない**（設定ツリーの再構築後に書き込み順に自動的に再適用され、実行時削除も含む）。これらは永続化されず、プロセスの再起動後に失われる；モジュールのアンロード時に、そのモジュールが書き込んだ実行時バインディングはバックアップでクリーンアップされる。その後、同じパスに対して `persist=True` で書き込み（ユーザー永続化の意味）を行うと、実行時ルールが上書きされる。

### ② 身元次元

```python
# バインディング戦略（パラメータによって階層が決まる：user > session > bot > adapter；allow / deny は二択）
scope.set_identity("onebot11", user_id="u_bad", deny=True)
scope.set_identity("onebot11", user_id="spam_*", deny=True)    # キーに glob / re: 正規表現がサポートされる
scope.set_identity("onebot11", bot_id="123456", session_id="g9", allow=True)

# 読み取り / 削除
scope.get_identity("onebot11", user_id="u_bad")   # {"deny": True}
scope.delete_identity("onebot11", user_id="u_bad")
```

### ③ 出力次元

```python
# 制限ルールを設定（allow: str|list；deny: bool|str|list；完全なルールの置き換え）
scope.set_action("MyModule", "send", deny=True)                    # 送信を全禁止
scope.set_action("MyModule", "send", allow=["Text"])               # 送信をTextのみに制限
scope.set_action("MyModule", "api", deny=["set_*", "leave_*"])     # 管理系APIを禁止

# 読み取り / 削除
scope.get_action("MyModule", "send")       # {"allow": ["Text"]} 元のルール
scope.delete_action("MyModule", "send")    # 単一アクションを削除
scope.delete_action("MyModule")            # モジュールの全アクション制限を削除
```

### 一般

```python
scope.get("platforms")   # 辞書式バックアップ：ドット区切りのパスで任意の節を読み取る
scope.topology()         # 全設定ツリー（ダッシュボード用）
scope.stats()
# {"module_calls": .., "module_filtered": .., "identity_checks": .., "identity_denied": ..,
#  "action_checks": .., "action_denied": .., "cache_hits": .., "cache_misses": ..}
scope.reset_stats()
scope.clear()           # 全設定をクリア（メモリ内のみ有効）
```

### 高度：辞書式ドット区切りパスバックアップ

次元化されたメソッドは日常的なシナリオをカバーする；任意のノード（または将来追加される次元）に直接アクセスする必要がある場合は、辞書式APIを使用する——`get` / `set` / `delete` はドット区切りのパスを受け取り（dictの深い結合、書き込み後に即座に読み取り可能）、`scope[path]` / `scope[path] = v` / `del scope[path]` / `path in scope` などのプロトコルも提供する：

```python
scope.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []})
scope.set("identity.users.onebot11.u_bad", {"deny": True})
scope.get("actions.MyModule.send")

scope["platforms.onebot11"]        # 読み取り（存在しない場合はKeyErrorを送出）
scope["platforms.onebot11"] = {...}  # 書き込み
del scope["platforms.onebot11"]      # 削除
"actions.MyModule" in scope          # 存在性
```

## ブロッキングの観測：`scope.blocked` イベント

スコープのブロッキング（モジュールフィルタ / 身元拒否）が発生すると、ライフサイクルイベント **`scope.blocked`** がブロードキャストされ、"誰がブロックされたか、どのレベルでブロックされたか"をサブスクライブ、統計、ダッシュボードに表示可能にする——ブロッキングはデフォルトで返信されないが、不可知のブラックボックスではなくなる。

| フィールド | 説明 |
|------|------|
| `dimension` | `"module"`（モジュール次元のフィルタ）/ `"identity"`（身元受信拒否） |
| `module` | フィルタされたモジュール名（モジュール次元のみ） |
| `platform` / `bot_id` / `session_id` / `user_id` | ブロッキングが発生したソースコンテキスト |

```python
from ErisPulse.Core.lifecycle import lifecycle

@lifecycle.on("scope.blocked")
def on_blocked(data):
    print(f"ブロックされた：{data['dimension']} {data.get('module') or data.get('user_id')}")
```

- イベントは `fire` でバックグラウンドでブロードキャストされる（リスナーがいない場合、ホットパスを遅延させず、オーバーヘッドはゼロ）
- キャッシュヒットの繰り返しブロッキングは**繰り返しブロードキャストされない**——同じ組み合わせはキャッシュが失効したときにのみ1回ブロードキャストされる
- `adapter.event.blocked`（ミドルウェアによる拒否）と区別される：これはイベントレベルでの破棄であり、本イベントはスコープのアクセス制限のモジュール / 身元フィルタである

## キャッシュとホットアップデート

- `is_allowed` / `is_identity_allowed` / `is_action_allowed` の結果は **LRUキャッシュ**（`scope.cache_size` で調整可能）付きで、`set` / `delete` / 設定のホットアップデート（`config.updated` / `config.set`）で自動的に無効化される
- すべての次元の設定は**即時有効**で、リスタートは不要
- スコープは「イベントごとの判定」であり、イベント間で記憶しない：設定が変わると、次のイベントは新しいルールに従う

## 設定フォーマットの検証

ロード時またはホットアップデート時に、各セクションの設定フォーマットを検証する：型の間違ったセクション（例：`platforms` が文字列として書かれた）、不正な出力ルール（例：`allow` が数字として書かれた）、未知のアクション名、未知のトップレベルキー（例：`alow` という誤字）は **WARNING** を出力し、対応するセクション / 条目は無視されるが、他の合法な設定は正常に有効になる——書き間違いは静かに失効しなくなる。

## 一般的な問題と注意事項

### 1. 設定階層と上書き

- モジュール次元：セッションレベル > Botレベル > プラットフォームレベル、**全体上書き**（子レベルで `merge = true` の場合は、各条目を並列に結合）
- 身元次元：ユーザー > セッション > Bot > アダプタ、**最も具体的な**設定された戦略を取る（例外許可が可能）
- コマンドのユーザーホワイトリスト/ブラックリスト：精確なコマンド名がglobキーに優先する（`event.command.acl`を参照）

### 2. モジュール/コマンドが反応しない

まず、モジュール自体ではなくスコープの問題を疑う：

```python
from ErisPulse import sdk

print(sdk.scope.is_allowed(event.get_platform(), bot_id, "MyModule", session_id))
print(sdk.scope.is_identity_allowed(event.get_platform(), bot_id, session_id, user_id))
print(sdk.scope.stats())   # module_filtered / identity_denied > 0 なら、ブロック記録がある
```

フィルタされたデフォルトでは返信されない（モジュール次元と身元次元、ルールを露出させない）、`scope.blocked` ライフサイクルイベントがブロードキャストされ、統計は継続的に蓄積される；コマンド次元でACLに拒否された場合は「権限不足」という明示的な返信が行われる。

### 3. 出力アクションが拒否された場合のトラブルシューティング

```python
from ErisPulse import sdk

print(sdk.scope.get("actions.MyModule"))
print(sdk.scope.stats())   # action_denied > 0 なら、呼び出しがブロックされている
```

ブロッキングは**明示的**である：拒否された呼び出しは `retcode = 34601` の標準の失敗レスポンスを返し、ネットワークリクエストは行わない。

### 4. セッション識別子のプラットフォーム間隔離

`(platform, session_id)` の組み合わせが唯一の識別子である。`scope.sessions.onebot11."789"` は onebot11 でのみ効果があり、telegram 上の同じ `789` のセッションには影響しない。身元次元のユーザーキーも同様である。

## 拓撲ツリーアプリケーションプログラミングインターフェース

`ModuleManager.get_topology()` と `AdapterManager.get_topology()` は、モジュール/アダプタの所有関係データを提供する。`sdk.get_topology()` は、すべての情報を1つに集めたものである：

```python
from ErisPulse import sdk

topology = sdk.get_topology()
# {
#   "modules": {                                   # モジュール → 持有するリソース
#     "Chat": {
#       "loaded": True, "enabled": True,
#       "commands": ["chat", "translate"],
#       "handlers": {"message": 2, "notice": 1},
#       "routes": {"http": ["/Chat/api"], "ws": [], "sse": []},
#       "lifecycle_hooks": 3,
#     }
#   },
#   "adapters": {                                  # アダプタ → Bot → スコープ
#     "onebot11": {
#       "status": "started", "enabled": True,
#       "bots": {"123456": {"status": "online", "scope": {...}}},
#       "scope": {"modules": [...], "blocked": [...]},
#     }
#   },
#   "scope": {                                     # スコープ（モジュール / 身元 / 出力アクション）
#     "platforms": {...}, "bots": {...}, "sessions": {...},
#     "identity": {"adapters": {...}, "bots": {...}, "sessions": {...}, "users": {...}},
#     "actions": {...},
#   },
# }
```

- モジュールのトポロジーは、登録されたコマンド、イベントハンドラ、HTTP/WS/SSEルート、ライフサイクルフックを統合し、モジュールリソースツリーを描画するのに便利である。
- アダプタのトポロジーは、各アダプタのステータス、下位のBotのステータス、およびプラットフォームレベル/Botレベルのスコープバインディング（モジュール次元）を統合する。
- **JSONセーフな出力**：`get_topology(json_safe=...)` はデフォルトで `True` であり、返却される構造は `json.dumps` で直接シリアライズできる——モジュールの `info` は純粋なデータの `meta`サブテーブルのみを保持し（`module_class` / `strategy`などの実行時オブジェクトは除外）、その他のノード（アダプタ作者がBot `info` に挿入した任意のオブジェクトを含む）はバックアップで浄化される（クラスオブジェクトは `__name__` を取得し、シリアライズできないオブジェクトは `str()` に退化する）。ダッシュボード / WebUIは直接返却できる；元のオブジェクトが必要な場合は `json_safe=False` を渡す。

## 関連ドキュメント

次の意図に応じて選択してください：

- **リソースの所有権と解放を制御したい** → [所有権（owner）システム](ownership.md)——スコープは「リソースが有効か」を制御し、所有権は「リソースは誰のものか、誰が解放時に解放されるか」を制御する
- **モジュール間の呼び出しを監査したい** → [モジュール間通信](module-communication.md)——`module.call` が呼び出し元の身元で出力ゲートを通過する方法
- **モジュールの新バージョンを段階的に公開したい** → [シャドウモジュールと段階的移行](shadow.md)——独立した所有者で並行して試行運転する
- **設定セクションの書き方とホットアップデートの動作を確認したい** → [設定ガイド](../user-guide/configuration.md)