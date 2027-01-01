# イベント台帳（records）

> [!TIP]
> **このページを読むタイミング**：API 呼び出し、接続状態、入力された非メッセージイベントの完全なタイムラインを調べる必要がある場合（パネルのタイムライン / デバッグ監査）。必要ない場合は飛ばしても、メッセージの送受信に影響はありません。

イベント台帳は、3 つの種類の実行イベントを `records` という独立したテーブルに統一的に記録します。これは、会話受信箱（[transcript](transcript.md)）と補完的な関係にあります。**受信箱はメッセージ本文を管理し、台帳は「何が起こったか」を管理します**。

| カテゴリ（kind） | 方向 | データソース（ライフサイクルイベント） | 内容 |
|------|------|------|------|
| `api` | out | `api.call` | アダプタ API 呼び出し：アクション名 / 状態（ok / failed / denied）/ 所要時間 / パラメータの脱敏された要約 |
| `event` | in | `adapter.event.receive` | 入力された非メッセージイベント（notice / request など）：detail_type / 目標 ID / alt テキストの要約 / フィールドのサンプリング |
| `connection` | — | `adapter.status.change` / `adapter.bot.online` / `adapter.bot.offline` / `server.websocket.connect` / `server.websocket.disconnect` | 接続状態：アダプタのオンライン / オフライン / Bot のオンライン / オフライン / WS 接続の切断原因 |

{!--< tips >!--}
1. メッセージイベントは台帳に記録されません。全文は会話受信箱（transcript）に保存され、台帳にはイベントの要約のみが残ります。
2. meta ハートビートイベントはデフォルトでは記録されません（量が多く、トラブルシューティングの価値が低い）。`records.meta_events = true` と設定することで明示的に有効化できます。
3. 台帳はいかなる業務経路にも影響しません。書き込みはメモリバッファに一時的に格納され、バックグラウンドで一括してディスクに保存されます。台帳が無効化されている場合は、コールバック内で直接スキップされます。
{!--< /tips >!--}

## 設定（`[ErisPulse.records]`）

| 設定項目 | デフォルト値 | 説明 |
|--------|--------|------|
| `enabled` | `true` | 全体のスイッチ；オフにすると3種類の記録がすべてデータベースに保存されません |
| `api` | `true` | API 呼び出し記録 |
| `connection` | `true` | 接続状態記録 |
| `events` | `true` | 受信したメッセージ以外のイベント記録 |
| `meta_events` | `false` | meta ハートビート系イベントのアーカイブ（量が多いのでデフォルトではオフ） |
| `max_rows` | `5000` | 全テーブルに保持する行数の上限（最新のものに限定；0 = 条件に応じて削除しない） |
| `ttl_hours` | `72` | グローバルな有効期限（時間単位、0 = 永久に有効）、有効期限切れの記録は惰性でクリーンアップされます |

## データ脱敏契約

台帳はトラブルシューティングおよび監査を目的としており、**パラメータおよび詳細情報は限定された要約であり、元の全文は保存されません**。

- **API パラメータ**（`api.call` のペイロード構築時に脱敏処理）：
  - キー名は保持され、値は文字列に変換されて最大 120 文字にトリミングされ、パラメータ数は最大 8 個まで。
  - キー名が、`token` / `password` / `secret` / `authorization` / `credential` / `api_key` / `access_key`（大文字小文字を区別しない）などのパターンに一致する場合、値は `***` に置き換えられます。
- **イベント詳細**：
  - 定位フィールド（detail_type / sub_type / 対象 ID）および alt テキストのトリミング（500 文字まで）、その他のフィールドは脱敏処理されたサンプリング（同様の敏感なキーはマスクされる、最大 8 個）。
  - メッセージ本文は受信箱に全文保存され、台帳には要約のみが残ります。
- **1 件の detail の上限**：
  - シリアライズ後の文字数が 2000 文字を超える場合、`_truncated` という単一のキー構造に変換され、先頭部分の内容のみが保持され、JSON は依然として解析可能です。

## クエリ（モジュール API）

```python
records = sdk.records

# 最近1時間のAPI呼び出し
rows = records.query(kind="api", seconds=3600)
for r in rows:
    print(r["ts"], r["platform"], r["name"], r["status"], r["duration_ms"], r["detail"])

# チェーンIDで時系列を照合（受信箱のtrace_idと同一ソースで、テーブル間で照合可能）
timeline = records.query(trace_id="abc123", limit=50)

# 全ての接続イベント
conn = records.query(kind="connection")
```

行構造: `{kind, direction, platform, name, status, duration_ms, detail, trace_id, ts}`。クエリには、まだ永続化されていないバッファ行（同じプロセスで読み書き）も含まれる。手動でバッファをフラッシュするには、`records.flush()` / `await records.aflush()` を使用する。

書き込みは純粋にメモリバッファで完了し、即座に返却される（マイクロ秒単位）。バックグラウンドタスクが毎秒バッチトランザクションでコミットする。ストレージが利用できない期間中、バッファが満杯になると最も古い行が淘汰され、他の機能をブロックしたり遅らせたりすることはない（失敗の意味は[ストレージバックエンド](storage-backends.md)と同じ）。

## パネルの接続

パネルのタイムラインは、2 つのソースをマージすることを推奨します：受信箱（メッセージ本文、`sdk.transcript`）と台帳（イベントストリーム、`sdk.records.query()`）、`trace_id` と `ts` で一致させます。関連する API エンドポイントは、Dashboard によって提供されます（`/api/records/*`、`sdk.records` の読み込み）。

## 関連ドキュメント

- [会話受信箱](transcript.md) - メッセージ本文の記録と照会（台帳の補完）
- [構成](../user-guide/configuration.md) - `ErisPulse.records` 構成節
- [ストレージバックエンド](storage-backends.md) - ロック失敗の意味とバックエンドの切り替え