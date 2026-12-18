# スコープ（scope）

> [!TIP]
> **読むタイミング**：モジュールの可用性、イベントの受信制限、出力アクションの制限を制御する必要がある場合。不要であれば飛ばしても他の機能に影響はありません。

> **読んだ後でわかる**：モジュールの可用性 / イベント受信 / 出力アクションの3つのスコープ次元ごとの設定経路、判定優先度と拒否動作、実行時APIの使い方、およびブロックがどのように観測できるか（`scope.blocked` イベント）。
>
> **本記事では扱いません**：リソースの所有権とリソースの解放（[所有権（owner）システム](ownership.md)）；コマンドACLとイベントの上書き（[イベント処理入門](../getting-started/event-handling.md)）。

> [!NOTE]
> 本機能は ErisPulse **2.8.0+** が必要です。

スコープは4つの質問に答えます：**どのモジュールが使用可能か、どのイベントを受信するか、どのテキストを処理するか、モジュールが外部に何ができるか**。制御権はすべてユーザーに任されます：モジュール / アダプタ / プロセッサ / 出力呼び出しの登録の**上位層**（設定 `ErisPulse.scope` または実行時 `sdk.scope`）で宣言し、イベントパイプラインはエントリ、プロセッサフィルター、出力ゲートで自動的に読み取り実行します。

| 次元 | 制御するもの | 拒否動作 | 設定経路 |
|------|---------|---------|---------|
| **① モジュール** | どのモジュールが使用可能か（プラットフォーム / Bot / セッションの3段階） | フィルタリングされたモジュールはトリガされず、返信もされない（ブロードキャスト `scope.blocked` イベントをブロック；ヒットしたコマンドは認定され、ブロックされる） | `scope.platforms / bots / sessions` |
| **② 身元** | イベントを受信するか（アダプタ / Bot / セッション / ユーザーの4段階） | エントリで完全に破棄される（ブロードキャスト `scope.blocked` イベントをブロック） | `scope.identity.*` |
| **③ 出力** | モジュールがどの出力呼び出しを実行できるか（メッセージ / API / リクエスト、メソッドレベルのホワイトリスト/ブラックリスト） | 失敗レスポンス（`retcode=34601`） | `scope.actions` |

> **関連システム**：コマンドは特別なメッセージイベントプロセッサであり、そのユーザーのホワイトリスト/ブラックリスト（ACL）と実装パラメータの上書きはコマンドシステムが保持する（`ErisPulse.event.command`）、[イベント処理入門](../getting-started/event-handling.md)と[設定ガイド](../user-guide/configuration.md)を参照してください。

> **Botレベルのキー口径**：`scope.bots` / `scope.identity.bots` のキーはプラットフォーム Bot ユーザーID（イベント `self.user_id`、存在しない場合は `self.account_id` にフォールバック）です。イベント内の `self.account_id`（アカウント名）は出力アカウントルーティングの口径（`Using` / `Api` / `get_file`）に属し、入力 Bot レベルのバインディングには使用されません。実行時、`event.get_self_bot_id()` / `scope.bot_id_from_event(event)` でバインディングキーを取得できます。出力アカウント識別子は `event.get_self_account_id()` / `scope.account_id_from_event(event)` で取得できます。アカウント名で書かれた Bot レベルのバインディングは、主キーがヒットしない場合、回帰的にヒットします（各プラットフォームのアカウント名ごとに1回警告が表示され、移行を促します）。ユーザーIDに移行した後、警告は表示されなくなります。

{!--< tips >!--}
1. `from ErisPulse.Core import scope` でシングルトンをインポート（`sdk.scope` は同じオブジェクト）
2. 判定：`scope.is_allowed(...)` / `scope.is_identity_allowed(...)` / `scope.is_action_allowed(...)` はそれぞれ ①②③ の3つのゲートに対応
3. 読み書き：次元化されたパラメータメソッド（IDEで補完可能）——`scope.set_module(...)` / `scope.set_identity(...)` / `scope.set_action(...)`；また、辞書式のバックアップ `scope.get(path)` / `scope.set(path, v)` / `scope.delete(path)` もあります
4. イベントハンドラーのテキスト条件上書きは [イベント処理入門 · イベント上書き](../getting-started/event-handling.md#イベント上書きモジュールコードを変更せずに任意のイベントタイプの振る舞いを上書き) を参照してください；コマンド ACL / パラメータ上書きは[イベント処理入門](../getting-started/event-handling.md)を参照してください
{!--< /tips >!--}

## マッチングエントリの構文（全システムで統一）

スコープのすべての「名前リスト」（モジュール名、身元キー、出力エントリ）は、同一のマッチング構文（`ErisPulse.Core.text_match`）を使用します：

| 構文 | 例 | 説明 |
|------|------|------|
| 精確名 | `"Chat"` | 全値比較、**大文字小文字は区別しない** |
| glob | `"Tool*"`、`"spam_*"` | `*` 任意の文字列 / `?` 単一文字 / `[seq]` 文字集合、大文字小文字は区別しない |
| 正規表現 | `"re:^Danger.*"` | `re:` で始まる正規表現 `search` でマッチ、デフォルトで大文字小文字は区別しない |

- 不正な正規表現は**静かに降格**されます（エラーをスローせず、クラッシュもしません）
- デコレータのパラメータ（`pattern=` / `regex=`）は固定の意味を持ちます：`pattern` は glob、`regex` は正規表現のソースコード（`re:` プレフィックスなし）です；スコープ設定内の正規表現エントリは**必ず** `re:` プレフィックスが必要です

## グローバルバックアップ：`default_allow`

`default_allow` は**グローバルで唯一**のバックアップスイッチ（デフォルト `true`）で、2つの判定次元に一貫して効果があります：

- **モジュール次元**：すべてのバインディングにヒットしない → `default_allow` で許可 / 拒否を決定
- **身元次元**：すべてのポリシーにヒットしない → `default_allow` で許可 / 拒否を決定

`false` に設定すると「暗黙の拒否」厳密モードが有効になり、ホワイトリスト方式で管理され、**明示的に許可されていないものはすべて拒否**されます。

> **例外**：③ 出力次元は**`default_allow`の影響を受けません**——それは独立した制限スイッチで、デフォルトはすべて許可され、明示的なルールでのみ制限されます（フレームワーク層の owner が空の呼び出しは常に許可されます）。このように厳密なグローバルモードは、すべてのモジュールのメッセージ返信を意図せず切断することはありません。コマンド ACL には独立した `ErisPulse.event.overrides.acl_default_allow` バックアップがあり、互いに影響しません。

## 設定ファイル

```toml
[ErisPulse.scope]
default_allow = true        # グローバルバックアップ（false = 暗黙の拒否厳格モード）
cache_size = 1024           # LRUキャッシュサイズ

# ── ① モジュール次元（優先度：セッション > Bot > プラットフォーム）──
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]   # ホワイトリスト：正確な名前 / glob / re: 正規表現
blocked = ["re:^Danger"]
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Chat"]
merge = true                  # プラットフォームレベルのバインディングに追加（デフォルトは全体の上書き）
[ErisPulse.scope.sessions.onebot11."789012345"]
modules = ["Chat"]

# ── ② 身元次元（優先度：ユーザー > セッション > Bot > アダプタ）──
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                   # アダプタ全体のイベントを完全に破棄
[ErisPulse.scope.identity.bots.onebot11."123456"]
deny = true
[ErisPulse.scope.identity.sessions.onebot11."g_blocked"]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true
[ErisPulse.scope.identity.users.onebot11."u_bad"]
deny = true
[ErisPulse.scope.identity.users.onebot11."spam_*"]   # 表名は glob / re: 正規表現をサポート
deny = true

# ── ③ 出力次元（デフォルトはすべて許可、明示的な制限のみ）──
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                    # 送信を完全に禁止
api = { allow = ["get_*"] }                               # 限定的な標準APIのみ許可
request = { deny = true }                                 # リクエスト処理を禁止
```

## ① モジュール次元

**一言で言えば**：プラットフォーム / Bot / セッションの3段階のバインディングで「このコンテキストでどのモジュールが使用可能か」を制御し、フィルタリングされたモジュールはトリガされず、返信もされない（ヒットしたコマンドは認定され、ブロックされる）。

「あるコンテキストで、どのモジュールが使用可能か」を回答します。デフォルトはすべて開放され、バインディングを設定した後にフィルタリングを開始します。**モジュールとアダプタは変更を必要としません**。

```mermaid
flowchart TD
    A["イベントがモジュールのプロセッサ/コマンドに到達"] --> B{"scope.is_allowed<br/>(platform, bot, module, session)"}
    B --> C{"解析のチェーン：セッションレベル > Botレベル > プラットフォームレベル<br/>（子レベルが merge = true の場合は各エントリのユニオン）"}
    C -->|"ヒット"| D["blockedがヒット → 拒否<br/>modulesが空でない → ホワイトリストのみ許可<br/>どちらも空 → default_allow"]
    C -->|"ヒットしない"| E["default_allow（デフォルトはtrue = 許可）"]
    D -->|"拒否"| Z["返信なし<br/>（ブロードキャスト `scope.blocked` イベントをブロック；ヒットしたコマンドは認定され、ブロックされる）"]
```

- **解析優先度：セッションレベル > Botレベル > プラットフォームレベル**、高優先度のバインディングは低優先度を**全体的に上書き**します。子レベルのバインディングに `merge = true` を書くと、低優先度との**各エントリのユニオン**に変更されます（modules / blocked はそれぞれ結合し、`merge` 自体は制御キーとしてカウントされません）
- **デフォルトの意味**：フィルタリングされたモジュールのコマンドとプロセッサはトリガされず、返信もされず、TRACEレベルのログに表示されます（`core.scope.denied`）。ブロックは `scope.blocked` ライフサイクルイベントをブロードキャストします（サブスクライブすると、誰がブロックされたか、なぜブロックされたかが観測できます）；**コマンド**は認定され、ブロックされます——コマンドのテキストは低優先度のメッセージプロセッサに漏れることなく、二重応答の曖昧さを排除します
- **フレームワークレベルのプロセッサ**（`scope_exempt=True` または owner が空）は影響を受けません；モジュール名が空（フレームワーク層のリソース）は常に許可されます
- **セッション感知ヘルプとコマンド検索**：コマンド検索API（`command.help` / `get_command` / `get_commands` / `get_group_commands` / `get_visible_commands`、および `module.get_commands_overview`）はオプションの `event=` または明示的な `platform=` / `bot_id=` / `session_id=` キーワードをサポートします——現在のセッションで使用できないモジュールのコマンドは結果に含まれません（`get_command` は None を返し、単一コマンドヘルプは「未登録」として処理され、デフォルトの意味と一致します）；コンテキストを渡さない場合は、全量の動作を保持します

### バインディング継承（merge）

デフォルトの上書きの意味は明確で予測可能です。上位レベルに**追加**したい場合は、子レベルに `merge = true` を書きます：

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool"]      # プラットフォームレベル：Chat、Toolを許可

[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true                    # このBotの実際の有効値 = ["Chat", "Tool", "Music"]
```

- **結合ルール**：`modules` と `blocked` はそれぞれ**ユニオン**をとります；バインディング内では `blocked` が `modules` より優先されます
- **連鎖結合**：プラットフォーム → Bot → セッションの順に重ね、各レベルは `merge` または上書きを個別に決定します

## ② 身元次元（イベント受信）

**一言で言えば**：ユーザー / セッション / Bot / アダプタの4段階のポリシーで、イベントの受信を完全に破棄し、`deny` は `allow` より優先されます。

「誰のイベントを受信するか」を回答します。拒否されたイベントは**イベント配布のエントリで完全に破棄されます**——ミドルウェアやプロセッサ（フレームワークレベルを含む）には渡されません（`core.scope.identity_denied` でTRACEレベルのログにのみ表示されます）。

- **解析優先度：ユーザー > セッション > Bot > アダプタ**、最も具体的な設定されたポリシーを取得します；`deny` は `allow` より優先されます
- 各身元には1つのバインディングがあり、バインディングは二元ポリシーです：`allow = true` または `deny = true`；身元ID（アダプタ名 / Bot ID / セッションID / ユーザーID）が表名になります
- 身元IDが表名の場合は、glob / 正規表現（例：`"spam_*"` で一括してスパムユーザーをブロック）がサポートされます
- 代表的な用途——上位の `deny` と個人の `allow` で「例外許可」を行う：

```toml
[ErisPulse.scope.identity.adapters.onebot11]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true   # アダプタレベルで拒否されても、u_adminのイベントは許可されます
```

## ③ 出力次元（モジュールが発行する出力呼び出しの制限）

**一言で言えば**：メソッドレベルのホワイトリスト/ブラックリストでモジュールが発行するメッセージ / API / リクエスト呼び出しを制限し、拒否された呼び出しはネットワークリクエストを発行せず、直接 `retcode=34601` を返します。

モジュールが**発行する出力アクション**を制限します：メッセージ送信 / 標準APIアクション / リクエスト操作。3つのアクションはそれぞれ下位DSLに対応します：`Event.reply` と `Send`（send）、`Api` / `call_api`（api）、`Request` の accept/reject（request）。イベントハンドラの実行中にモジュールが発行する出力呼び出しはモジュールのownerを携帯し、この次元で統一的に判定されます。

### 規則形態（インライン表）

各アクションのルールはインライン表です：`{ allow = [...], deny = true|[...] }`。同じアクションには1つのルールしか設定できません（TOMLのキーは重複不可、全禁止と細粒度の両方から1つ選択）：

```toml
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                  # 全てのメッセージ送信を禁止（Event.reply / Send DSL）
# またはメソッドレベルの細粒度：send = { allow = ["Text", "Image*"], deny = ["File"] }
api = { allow = ["get_*"] }                             # 限定的な標準APIのみ許可
# またはアクションレベルのブラックリスト：api = { deny = ["set_*", "leave_*"] }
request = { deny = true }                               # リクエストの処理を禁止（accept/reject）
```

- `send` のエントリは**送信メソッド名**（`Text` / `Image` / `File` ...）と一致し、`api` のエントリは**標準アクション名**（`get_group_info` / `set_group_name` ...）と一致します
- エントリは正確な名前 / glob / `re:` 正規表現（全システムで統一された構文、大文字小文字は区別しない）がサポートされます
- `allow` に文字列を1つ書くことは、1つのエントリのリストと同じです：`send = { allow = "Text" }`

### 判定意味

**デフォルトはすべて許可**——未設定、または owner が空（フレームワーク層の内部呼び出し）はすべて許可されます。ルールを設定した後は以下の順序で判定します：

1. `deny = true` → 拒否
2. `deny` リストに呼び出し名が一致 → 拒否
3. `allow` リストが空でないかつ呼び出し名が一致しない（または呼び出しに名前がない）→ 拒否
4. その他の場合 → 許可

拒否された呼び出しはネットワークリクエストを発行せず、直接標準の失敗レスポンス（`retcode = 34601`、[api-response §5.3](../standards/api-response.md#53-フレームワーク拡張返却コード34xxx-プラットフォームエラー段の下3桁のカスタム定義)）を返します。3つのアクションは互いに独立しており、1つだけ制限できます。

```python
# 実行時API
sdk.scope.set_action("MyModule", "send", deny=True)              # 全てのメッセージ送信を禁止
sdk.scope.set_action("MyModule", "send", allow=["Text"])         # 送信可能なメッセージタイプを制限
sdk.scope.is_action_allowed("MyModule", "send", name="Image")    # False
sdk.scope.is_action_allowed("MyModule", "api", name="get_user_info")  # ルールに従って判定
sdk.scope.delete_action("MyModule", "send")                      # 許可を復元
sdk.scope.get_action("MyModule", "send")                         # そのアクションの現在のルール
```

## 実行時API

スコープの実行時APIは3つの層に分かれています：**判定**（3つの質問）、**次元ごとの読み書き**（各次元の `set` / `get` / `delete` パラメータ化メソッド、型注釈がすべて、IDEで補完可能）、**辞書式バックアップ**（ドット区切りのパスで任意の節に直接アクセス）。

```python
from ErisPulse import sdk

scope = sdk.scope
```

### 判定（3つの質問）

```python
scope.is_allowed("onebot11", "123456", "Chat")                 # ① モジュール次元
scope.is_allowed("onebot11", "123456", "Chat", "789012345")    # セッションレベルを含む
scope.is_allowed("onebot11", "123456", None)                   # フレームワーク層のリソース -> True

scope.is_identity_allowed("onebot11", "123456", "group_9", "u1")   # ② 身元次元

scope.is_action_allowed("MyModule", "send")                    # ④ 出力次元
scope.is_action_allowed("MyModule", "send", name="Image")      # メソッドレベルの細粒度
```

### ① モジュール次元

```python
# バインディング（パラメータで階層が決定：session_id > bot_id > プラットフォームレベル）
scope.set_module("onebot11", bot_id="123456", modules=["Chat", "Tool*"])
scope.set_module("onebot11", blocked=["re:^Danger"])                       # プラットフォームレベル
scope.set_module("onebot11", bot_id="123456", session_id="g9", modules=["Chat"])  # セッションレベル
scope.set_module("onebot11", bot_id="123456", modules=["Music"], merge=True)      # 既存のエントリとユニオン
scope.set_module("onebot11", bot_id="123456", modules=["Chat"], persist=False)    # 実行時のみ

# 読み取り / 削除
scope.get_module("onebot11", bot_id="123456")   # {"modules": ["Chat"], "blocked": []}
scope.delete_module("onebot11", bot_id="123456")
```

> `merge=True` は**書き込み時にユニオン**（既存のバインディングとエントリを結合）です；階層間の解析時の `merge = true` 設定は上記の[バインディング継承](#バインディング継承merge)を参照してください——これらは独立したメカニズムです。

> **実行時バインディング（`persist=False`）の意味**：実行時バインディングは独立したオーバーライド層に保存され、**任意の後続の設定書き込み / 設定ファイルのホットアップデートでも上書きされません**（設定ツリーが再構築された後、書き込み順に自動的に再実行されます、実行時削除を含む）。それらは永続化されず、プロセスの再起動後に失われます；モジュールのアンロード時に、そのモジュールが書き込んだ実行時バインディングはバックアップでクリーンアップされます。その後、同じパスに対して `persist=True` で書き込み（ユーザー永続化の意味）を行うと、実行時ルールが上書きされます。

### ② 身元次元

```python
# ポリシーのバインディング（パラメータで階層が決定：user > session > bot > adapter；allow / deny は1つ選択）
scope.set_identity("onebot11", user_id="u_bad", deny=True)
scope.set_identity("onebot11", user_id="spam_*", deny=True)    # キーは glob / re: 正規表現をサポート
scope.set_identity("onebot11", bot_id="123456", session_id="g9", allow=True)

# 読み取り / 削除
scope.get_identity("onebot11", user_id="u_bad")   # {"deny": True}
scope.delete_identity("onebot11", user_id="u_bad")
```

### ③ 出力次元

```python
# 制限ルールの設定（allow: str|list；deny: bool|str|list；ルール全体の置換）
scope.set_action("MyModule", "send", deny=True)                    # 全ての送信を禁止
scope.set_action("MyModule", "send", allow=["Text"])               # 送信可能なメッセージタイプを制限
scope.set_action("MyModule", "api", deny=["set_*", "leave_*"])     # 管理系APIを禁止

# 読み取り / 削除
scope.get_action("MyModule", "send")       # {"allow": ["Text"]} 元のルール
scope.delete_action("MyModule", "send")    # 単一アクションを削除
scope.delete_action("MyModule")            # モジュールの全てのアクション制限を削除
```

### 一般

```python
scope.get("platforms")   # 辞書式バックアップ：ドット区切りのパスで任意の節を読み取り
scope.topology()         # 全設定ツリー（ダッシュボード用）
scope.stats()
# {"module_calls": .., "module_filtered": .., "identity_checks": .., "identity_denied": ..,
#  "action_checks": .., "action_denied": .., "cache_hits": .., "cache_misses": ..}
scope.reset_stats()
scope.clear()           # 全設定をクリア（メモリ内のみ有効）
```

### 高級：辞書式ドット区切りパスバックアップ

次元化されたメソッドは日常的なシナリオをカバーします；任意のノード（または将来追加される次元）に直接アクセスする必要がある場合、辞書式APIを使用できます——`get` / `set` / `delete` はドット区切りのパスを受け取り（dictの深く結合、書き込み後に即座に読み取り可能）、`scope[path]` / `scope[path] = v` / `del scope[path]` / `path in scope` のプロトコルも提供します：

```python
scope.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []})
scope.set("identity.users.onebot11.u_bad", {"deny": True})
scope.get("actions.MyModule.send")

scope["platforms.onebot11"]        # 読み取り（存在しない場合はKeyErrorをスロー）
scope["platforms.onebot11"] = {...}  # 書き込み
del scope["platforms.onebot11"]      # 削除
"actions.MyModule" in scope          # 存在性
```

## ブロックの観測：`scope.blocked` イベント

スコープのブロック（モジュールフィルタ / 身元拒否）が発生すると、ライフサイクルイベント **`scope.blocked`** がブロードキャストされ、誰がブロックされたか、どのレベルでブロックされたかをサブスクライブ、統計、ダッシュボードに表示できるようになります——ブロックはデフォルトで返信されませんが、ブラックボックスではなくなります。

| フィールド | 説明 |
|------|------|
| `dimension` | `"module"`（モジュール次元のフィルタ）/ `"identity"`（身元受信拒否） |
| `module` | フィルタされたモジュール名（モジュール次元のみ） |
| `platform` / `bot_id` / `session_id` / `user_id` | ブロックが発生したソースコンテキスト |

```python
from ErisPulse.Core.lifecycle import lifecycle

@lifecycle.on("scope.blocked")
def on_blocked(data):
    print(f"ブロック済み：{data['dimension']} {data.get('module') or data.get('user_id')}")
```

- イベントは `fire` でバックグラウンドでブロードキャストされます（リスナーがいない場合はオーバーヘッドがなく、ホットパスを遅らせません）
- キャッシュヒットした重複したブロックは**重複してブロードキャストされません**——同じ組み合わせはキャッシュが失効した時にのみ1回ブロードキャストされます
- `adapter.event.blocked`（ミドルウェアによる拒否）とは区別されます：これはイベントレベルでの破棄であり、本イベントはスコープの受信ゲートのモジュール / 身元フィルタです

## キャッシュとホットアップデート

- `is_allowed` / `is_identity_allowed` / `is_action_allowed` の結果は **LRUキャッシュ**（`scope.cache_size` で調整可能）が付いており、`set` / `delete` / 設定のホットアップデート（`config.updated` / `config.set`）で自動的に無効になります
- すべての次元の設定は**即時有効**で、再起動は必要ありません
- スコープは「イベントごとに」判断するため、イベント間で記憶しません：設定が変わると、次のイベントは新しいルールに従います

## 設定フォーマットの検証

読み込み / ホットアップデート時に各節を順次検証します：タイプエラーの節（例：`platforms` が文字列に設定された）、不正な出力ルール（例：`allow` が数値に設定された）、未知のアクション名、未知のトップレベルのキー（例：`alow` という誤字）は **WARNING** として出力され、対応する節 / 条目は無視され、他の合法な設定は正常に有効になります——誤って書いたものは静かに失敗するのではなく、警告されます。

## 一般的な問題と注意事項

### 1. 設定の階層と上書き

- モジュール次元：セッションレベル > Botレベル > プラットフォームレベル、**全体上書き**（子レベルが `merge = true` の場合は各エントリのユニオン）
- 身元次元：ユーザー > セッション > Bot > アダプタ、**最も具体的な**設定されたポリシーを取得（例外許可が可能）
- コマンドのユーザーホワイトリスト/ブラックリスト：正確なコマンド名が glob キーに優先されます（`event.overrides.acl` を参照）

### 2. モジュール/コマンドが反応しない

まず作用域が原因かどうかを疑います：

```python
from ErisPulse import sdk

print(sdk.scope.is_allowed(event.get_platform(), bot_id, "MyModule", session_id))
print(sdk.scope.is_identity_allowed(event.get_platform(), bot_id, session_id, user_id))
print(sdk.scope.stats())   # module_filtered / identity_denied > 0 ならブロック記録あり
```

フィルタリングされたモジュールはデフォルトで返信しません（モジュール次元と身元次元、ルールを露出しないようにする）；`scope.blocked` ライフサイクルイベントをブロードキャストし、統計は継続的に蓄積されます；ACLで拒否されたコマンドは「権限不足」という明示的な返信をします。

### 3. 出力アクションが拒否された場合のトラブルシューティング

```python
from ErisPulse import sdk

print(sdk.scope.get("actions.MyModule"))
print(sdk.scope.stats())   # action_denied > 0 なら呼び出しがブロックされている
```

ブロックは**明示的**です：拒否された呼び出しは `retcode = 34601` の標準失敗レスポンスを返し、ネットワークリクエストは発行されません。

### 4. セッション識別子のプラットフォーム間隔離

`(platform, session_id)` の組み合わせが唯一の識別子です。`scope.sessions.onebot11."789"` は onebot11 のみに作用し、telegram 上で同じ `789` のセッションには影響しません。身元次元のユーザー識別子も同様です。

## トポロジツリーAPI

`ModuleManager.get_topology()` と `AdapterManager.get_topology()` はモジュール/アダプタの所有関係データを提供し、`sdk.get_topology()` はすべての情報を1つに集約します：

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
#   "adapters": {                                  # アダプタ → Bot → 作用域
#     "onebot11": {
#       "status": "started", "enabled": True,
#       "bots": {"123456": {"status": "online", "scope": {...}}},
#       "scope": {"modules": [...], "blocked": [...]},
#     }
#   },
#   "scope": {                                     # 作用域（モジュール / 身元 / 出力アクション）
#     "platforms": {...}, "bots": {...}, "sessions": {...},
#     "identity": {"adapters": {...}, "bots": {...}, "sessions": {...}, "users": {...}},
#     "actions": {...},
#   },
# }
```

- モジュールのトポロジーは、登録されたコマンド、イベントハンドラ、HTTP/WS/SSEルート、ライフサイクルフックをまとめ、モジュールリソースのツリーを描くのに便利です。
- アダプタのトポロジーは、各アダプタのステータス、所属するBotのステータス、プラットフォームレベル/Botレベルの作用域バインディング（モジュール次元）をまとめます。
- **JSON安全な出力**：`get_topology(json_safe=...)` はデフォルトで `True` で、返却される構造は `json.dumps` で直接シリアライズできます——モジュール `info` は純粋なデータの `meta` サブテーブルのみを保持（`module_class` / `strategy` などの実行時オブジェクトは除外）、その他のノード（アダプタの作者が Bot `info` に挿入した任意のオブジェクトを含む）はバックアップで浄化されます（クラスオブジェクトは `__name__` を取得、シリアライズできないオブジェクトは `str()` に退化）。ダッシュボード / WebUI は直接返却可能な形式で出力できます；元のオブジェクトが必要な場合は `json_safe=False` を渡します。

## 関連ドキュメント

次の意図に応じて選択してください：

- **リソースの所有権と解放を制御したい** → [所有権（owner）システム](ownership.md)——作用域は「リソースが有効か」を制御し、所有権は「リソースは誰のものか、誰がアンロード時に解放されるか」を制御します
- **モジュール間の呼び出しを監査したい** → [モジュール間通信](module-communication.md)——`module.call` が呼び出し元の身元で出力ゲートを通過する方法
- **モジュールの新バージョンを段階的にリリースしたい** → [シャドウモジュールと段階的移行](shadow.md)——独立した所有者で並行して試行
- **設定節の書き方とホットアップデートの動作を調べたい** → [設定ガイド](../user-guide/configuration.md)