# 事件日誌（records）

> [!TIP]
> **何時需要閱讀本文**：當需要查詢 API 調用、連接狀態、入站非訊息事件的完整時間線（面板時間線 / 排障審計）時。若不需要則可跳過，這不會影響訊息的收發。

事件日誌將三類運行事件統一儲存到獨立的表 `records` 中，與會話收件箱（[transcript](transcript.md)）互為補充：**收件箱管理訊息正文，日誌管理「發生了什麼」**。

| 類別（kind） | 方向 | 數據來源（lifecycle 事件） | 內容 |
|------|------|------|------|
| `api` | out | `api.call` | 適配器 API 調用：動作名 / 狀態（ok / failed / denied）/ 耗時 / 脫敏參數摘要 |
| `event` | in | `adapter.event.receive` | 入站非訊息事件（notice / request 等）：detail_type / 目標 ID / alt 文本摘要 / 字段採樣 |
| `connection` | — | `adapter.status.change` / `adapter.bot.online` / `adapter.bot.offline` / `server.websocket.connect` / `server.websocket.disconnect` | 連接狀態：適配器上下線 / Bot 上下線 / WS 連接斷開原因 |

{!--< tips >!--}
1. 訊息類事件不在日誌歸檔——全文儲存在會話收件箱（transcript），日誌僅保留事件摘要
2. meta 心跳類事件預設不歸檔（數據量大且無排障價值），請設置 `records.meta_events = true` 以明確開啟
3. 日誌不影響任何業務路徑：寫入為內存緩衝 + 後台批量落盤，未啟用時會在回調內直接跳過
{!--< /tips >!--}

## 配置（`[ErisPulse.records]`）

| 配置項 | 預設值 | 說明 |
|--------|--------|------|
| `enabled` | `true` | 總開關；關閉後三類記錄均不落庫 |
| `api` | `true` | API 調用記錄 |
| `connection` | `true` | 連接狀態記錄 |
| `events` | `true` | 入站非訊息事件記錄 |
| `meta_events` | `false` | meta 心跳類事件歸檔（量大，預設關） |
| `max_rows` | `5000` | 全表保留行數上限（保留最新；0 = 不按條數裁剪） |
| `ttl_hours` | `72` | 全局過期時間（小時，0 = 永不過期），過期記錄惰性清理 |

## 脫敏契約

帳本面向排錯與審計，**參數與詳情均為有界摘要，不儲存原始全文**：

- **API 參數**（`api.call` 載荷構造時脫敏）：鍵名保留、值轉字串截斷至 120 字符、最多 8 個參數；鍵名命中敏感模式（`token` / `password` / `secret` / `authorization` / `credential` / `api_key` / `access_key`，不區分大小寫）時值替換為 `***`
- **事件詳情**：定位字段（detail_type / sub_type / 目標 ID）+ alt 文本截斷（500 字符）+ 其餘字段脫敏採樣（最多 8 個，同款敏感鍵掩碼）；訊息正文全文在收件箱，帳本只留摘要
- **單條 detail 上限**：序列化後超過 2000 字符時降級為 `_truncated` 單鍵結構（保留前綴內容，JSON 仍可解析）

## 查詢（模組 API）

```python
records = sdk.records

# 最近一小時的 API 調用
rows = records.query(kind="api", seconds=3600)
for r in rows:
    print(r["ts"], r["platform"], r["name"], r["status"], r["duration_ms"], r["detail"])

# 按鏈路 ID 串時間線（與收件箱的 trace_id 同源，可跨表對齊）
timeline = records.query(trace_id="abc123", limit=50)

# 全部連接事件
conn = records.query(kind="connection")
```

行結構：`{kind, direction, platform, name, status, duration_ms, detail, trace_id, ts}`。查詢包含未落盤緩衝行（同進程讀取你的寫入）；手動刷盤使用 `records.flush()` / `await records.aflush()`。

寫入為純記憶體緩衝即返回（微秒級），後台任務按秒批量事務提交；儲存不可達期間緩衝滿即淘汰最舊行，不阻塞、不拖慢其餘功能（失敗語義與[儲存後端](storage-backends.md)一致）。

## 面板對接

面板時間線建議合併兩個來源：收件箱（訊息正文，`sdk.transcript`）+ 臺帳（事件流，`sdk.records.query()`），並依照 `trace_id` 與 `ts` 進行對齊。相關 API 端點由 Dashboard 提供（`/api/records/*`，讀取 `sdk.records`）。

## 相關文件

- [對話收件箱](transcript.md) - 消息正文的記錄與查詢（與帳本互補）
- [設定](../user-guide/configuration.md) - `ErisPulse.records` 設定區段
- [儲存後端](storage-backends.md) - 落庫失敗語意與後端切換