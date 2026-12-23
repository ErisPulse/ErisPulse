# 存儲後端

> [!TIP]
> **何時需要閱讀這篇**：切換 sqlite / mysql / postgres 或自訂存儲後端時。不需要則跳過，不會影響其他功能的使用。

ErisPulse 內建 SQLite 異步原生存儲後端；MySQL / PostgreSQL 由獨立官方後端包提供（2.13 起），安裝後經 entry-points 自動發現。各後端**API 完全一致、切換零程式碼修改**：

| 後端 | 驅動 | 安裝 | 特點 |
|------|------|------|------|
| SQLite（預設） | aiosqlite | 開箱即用（內建） | 零設定、單檔案、WAL 併發 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（相容入口 `pip install ErisPulse[mysql]`） | 適合已有 MySQL 基礎設施、多實例共享 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（相容入口 `pip install ErisPulse[postgres]`） | 事務能力強、JSONB 生態、高併發 |

{!--< tips >!--}
1. 異步是原生主介面（`aget/aset/atransaction/aExecute`），同步 API 為相容層
2. 框架自身的設定持久化、會話收件箱、對話檢查點等全部走同一存儲後端——切換後端即整體遷移
3. MySQL 後端包依賴已包含 `cryptography`——MySQL 8 預設的 `caching_sha2_password` 認證必需，缺失時連接池初始化會失敗
{!--< /tips >!--}

> [!IMPORTANT]
> `backend = "mysql"` / `"postgres"` 需要安裝對應獨立包。未安裝時框架**明確報錯並附安裝指引，不會靜默回落 sqlite**；配置取值與內建時期完全一致，已用 mysql / postgres 的用戶升級後補裝包即可，配置無需修改。舊導入路徑 `ErisPulse.Core.storage.mysql` / `ErisPulse.Core.storage.postgres` 保留為相容墊片（re-export 獨立包符號，未安裝時拋帶安裝指引的 ImportError）。

## 後端選擇

在 `config/config.toml` 中配置：

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（預設）/ "mysql" / "postgres" / 已安裝的外部儲存後端
use_global_db = false     # 僅 SQLite：使用套件內全域資料庫 data/config.db
```

也支援環境變數覆蓋（Docker / 12-factor）：

```bash
ERISPULSE_STORAGE_BACKEND=postgres
ERISPULSE_STORAGE_POSTGRES_HOST=db.example.com
ERISPULSE_STORAGE_POSTGRES_PASSWORD=secret
```

環境變數命名規則：配置路徑大寫、點號換下劃線
（`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`）。

## 連接參數

各後端的配置項由後端的 `ConfigClass` 聲明，配置裡沒寫的項目取聲明預設值；完整帶註釋的各後端段見專案內的 `config/config.full.example`（只生成已安裝後端的段）。MySQL / PostgreSQL 段需安裝對應獨立包後出現。

### SQLite（`ErisPulse.storage.sqlite`）

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # 日誌模式：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # 同步級別：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # 寫鎖等待上限（毫秒，PRAGMA busy_timeout）
```

| 配置項 | 預設值 | 說明 |
|--------|--------|------|
| `journal_mode` | `WAL` | 日誌模式（不區分大小寫）。`WAL` 支援併發讀寫；`DELETE` / `TRUNCATE` / `PERSIST` 為回滾日誌，讀寫互斥；`MEMORY` / `OFF` 在進程崩潰時可能損壞資料庫 |
| `synchronous_mode` | `NORMAL` | 同步級別（不區分大小寫）。`NORMAL` 兼顧速度與安全；`FULL` / `EXTRA` 每次提交落盤，更安全但更慢；`OFF` 最快，斷電可能損壞資料庫 |
| `busy_timeout` | `5000` | 寫鎖等待上限（毫秒），調大可延長寫鎖排隊耐心 |

三項均為建立連接時應用的 PRAGMA：變動對之後新建的連接生效，已打開的連接保持舊值，配置熱更新時輸出重啟提醒日誌。

### MySQL（`ErisPulse.storage.mysql`）

```toml
[ErisPulse.storage.mysql]
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10
```

### PostgreSQL（`ErisPulse.storage.postgres`）

```toml
[ErisPulse.storage.postgres]
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

> [!NOTE]
> 連接參數變更後需重啟框架生效（配置熱更新時會輸出重啟提醒日誌）。
> 連接池按事件迴圈惰性建立，建立瞬時失敗（網路抖動 / 資料庫重啟窗口）自動指數退避重試。

## 連接失敗行為

框架啟動與運行**不依賴資料庫可達性**——MySQL / PostgreSQL 連接失敗不會導致框架崩潰或無法啟動：

1. 建池瞬時失敗自動指數退避重試（預設 3 次）
2. 重試耗盡 → 記錄 WARNING（含原因與冷卻時長），框架照常啟動 / 繼續運行，僅儲存操作暫不可用
3. 冷卻期（預設 30 秒）內後續儲存操作**快速失敗**（不阻塞、不拖慢其餘功能）
4. 冷卻結束自動重連探試——資料庫恢復後儲存隨之恢復，無需重啟

日誌範例：`mysql 連接池建立最終失敗（已重試 3 次），30 秒後自動重連；期間儲存操作將快速失敗，框架其餘功能不受影響`

## 進程退出

未呼叫 `sdk.uninit()` 就結束的進程（獨立腳本、中斷後的收尾）在解釋器退出階段自動關閉儲存：先完成依賴儲存的退出刷盤（收件箱緩衝），再停止全部資料庫連接，最後停止後台橋接循環。SQLite 的連接線程不會隨進程退出自動結束，框架因此在解釋器回收線程之前完成這三步；`atexit` 回呼晚於線程回收，不要在其中存取儲存。

## 失敗語義（2.12 起）

| 場景 | 行為 |
|------|------|
| 操作執行失敗（寫鎖超時 / SQL 錯誤 / 約束衝突） | **拋 `StorageOperationError`**（寫路徑：aset / adelete / aclear / set_multi 及同步橋同路徑）——不再靜默 `False`，重要寫入失敗必須可見 |
| 連接級不可達（冷卻期快速失敗） | 返回 `False` / `None`（連接級不可達時快速失敗，伴隨 `storage.unreachable` / `storage.recovered` 事件） |
| 事務開啟超時（>30s） | 抛 `StorageOperationError`（`STORAGE_TXN_BEGIN_TIMEOUT_SECS`） |

重要寫入請用 try/except 包裹並做補償；事務塊內只放純 DB 操作。

## 異步原生 API

```python
# KV 操作
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()

# 表操作
await sdk.storage.aCreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
})
rows = await sdk.storage.Table("users").Select("name").ToDict().aExecute()

# 異步事務
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.Table("users").Insert({"name": "Alice"}).aExecute()
```

## 同步方法（慎用）

每個以 `a` 開頭的非同步方法都有對應的同步形式（`aget`→`get`、`aset`→`set`、`atransaction`→`transaction`、`aExecute`→`Execute`），內部透過背景事件循環橋接執行——**它們會阻塞呼叫方執行緒**：

- **在非同步 handler 中呼叫會阻塞整個事件循環**，直到儲存操作完成：高頻率呼叫下會導致 handler 超時、事件處理停擺、web 卡頓，並可能連鎖觸發 `database is locked`（寫等待超時）。框架會對每個呼叫點輸出限頻警告（附 `檔案:行號 (函數名)`），收到警告時應將對應呼叫遷移為 `a` 開頭的非同步方法。
- 開發期可開啟 `ErisPulse.framework.strict.sync_in_async = true`：同步呼叫不再放行，直接拋出 `StrictModeError`（附呼叫點與遷移指引），即時暴露問題而非等到上線後才靠卡頓反推。
- 運行期止損：非同步上下文下的橋接等待預設上限為 10 秒（`ErisPulse.framework.sync_in_async_bridge_wait`），超過此時間後呼叫方會以 fail-soft 語意拿到 `None` 回傳；排隊中的寫操作**不會丟棄**（仍在背景完成，事後失敗會以 WARNING 警告），同步事務的提交 / 連線歸還同樣會完成，事務開啟超時則拋出 `StorageOperationError`——但這只是兜底，並非允許。

**請確定你清楚自己在做什麼，否則不要使用同步形式。** 純同步執行緒（無事件循環）中呼叫不受限制，是合法場景（如同步入口腳本、橋接等待事務提交）。

`asyncio.to_thread` / 線程池執行同步驅動同理，且在特定場景下有奇效：**後端支援真正並發連線時**（PostgreSQL / MySQL——每執行緒獨立連線、服務端 MVCC 並發），將同步驅動挪出事件循環是合理的手段。但 SQLite 下**不要**這麼做——執行緒連線會與框架的 aiosqlite 連線互相爭搶同一把寫鎖，競態面反而擴大，並可能造成寫入失敗乃至資料丟失。

**MySQL / PostgreSQL 後端無需手動 to_thread**：框架對真正支援並發的後端（`_SUPPORTS_THREAD_BRIDGE` 能力）會自動將非同步上下文內的同步呼叫路由至有界線程池（每 worker 獨立事件循環，互不排隊），主循環阻塞時長即操作本身耗時；等待上限與 fail-soft 語意同上。SQLite 後端維持單橋接循環串行（寫鎖模型要求）。自訂後端請按寫鎖模型宣告該能力（單寫引擎保持預設 False）。

完整方法對照請見 [SQL 查詢建構器](sql-builder.md)。

## 方言行為差異

方言差異全部收斂在框架內部，呼叫程式碼無需感知：

| 差異點 | SQLite | MySQL | PostgreSQL |
|------|------|------|------|
| 占位符 | `?` | `%s`（自動翻譯） | `$1..$n`（自動翻譯） |
| KV UPSERT | `INSERT OR REPLACE` | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT DO UPDATE` |
| KV 值欄位類型 | `TEXT` | `LONGTEXT` | `TEXT` |
| 自增主鍵 | 原生支援 | `AUTO_INCREMENT`（自動翻譯） | `SERIAL`（自動翻譯） |

建表欄位類型統一使用 SQLite 風格定義（如 `"INTEGER PRIMARY KEY AUTOINCREMENT"`、
`"TEXT NOT NULL"`、`"DOUBLE DEFAULT 0.0"`），由方言自動翻譯為目標後端等價寫法。

## SQLite "database is locked" 排查

框架 SQLite 後端預設啟用：**WAL 日誌模式**（讀寫不互斥）+ **busy_timeout**（寫鎖競爭自動等待，預設 5000ms，配置項見下）+ autocommit 連接 + 多事件循環各持共享連接 + **事務 `BEGIN IMMEDIATE`**（2.12 起——事務開始即取寫鎖，消除 deferred 事務「先读后寫」升級時的 `SQLITE_BUSY_SNAPSHOT`，該 busy 不重試、`busy_timeout` 無法緩解，是高頻讀寫混合下間歇性 locked 的框架內根因）。

2.12+ 純框架使用（存儲 / ORM / 混合雙路徑交錯寫）應不再出現 locked；仍遇到時按以下順序排查：

| 場景 | 判定 | 處置 |
|------|------|------|
| 事務內慢操作 | `atransaction` 塊內有慢活（外部 HTTP、大計算），持鎖超過 busy_timeout——框架對持鎖超過 `ErisPulse.framework.txn_slow_warn`（預設 3s，熱更新生效）的事務輸出告警並附開啟位置，可據此直接定位 | 事務塊內只做庫操作，慢操作移出 |
| 同步 API 阻塞事件循環 | 事件 handler 大量超時 + 按調用點的「存儲同步 API 在異步上下文調用」告警 | 告警指出的調用點遷移為 a 前綴異步方法（`set` → `aset` 等） |
| 混用第二套 ORM | 同一進程內 sqlmodel / SQLAlchemy / 裸 sqlite3 自開連接寫同一個庫文件 | **同一庫文件只用一套 ORM**（內置本就是異步原生），不要混用過渡 |
| 多進程同文件 | 多實例 / Dashboard / 數據庫工具打開同一 sqlite | 各實例獨立 `config/` 目錄；管理工具用只讀模式打開；高頻寫場景切 mysql / postgres（配置一改零代碼遷移） |
| 舊版本框架 | `<2.12` 的 deferred 事務升級問題 | 升級框架 |

鎖互斥矩陣（WAL 模式）：**讀與讀、讀與寫不互斥**；互斥只發生在**寫與寫**之間——事務專用連接（`BEGIN IMMEDIATE` 持鎖至提交）與各事件循環的共享連接寫操作競爭同一把寫鎖，長事務是寫等待超時的首要嫌疑。

> `busy_timeout` 經 `ErisPulse.storage.sqlite.busy_timeout` 配置（毫秒，預設 5000）；調大可延長寫鎖排隊耐心，變動需重啟生效（PRAGMA 應用於連接建立時）。日誌模式與同步級別分別經同節的 `journal_mode` / `synchronous_mode` 配置，見[連接參數](#連接參數)。

## 寫自己的後端

後端不限於內建的三種：註冊表與 entry-points 組 `erispulse.driver.storage`、四件套聲明契約（`ConfigClass` / `I18nClass` / `Dialect` / `Storage`）、連接與執行漏斗、非 SQL 後端接法，請參閱[存儲驅動開發入門](../developer-guide/drivers/getting-started.md)與[驅動核心概念](../developer-guide/drivers/core-concepts.md)。

## 相關文件

- [SQL 查詢建構器](sql-builder.md) - 鏈式查詢語法與非同步 API 對照
- [儲存驅動開發](../developer-guide/drivers/getting-started.md) - 寫自己的儲存後端
- [核心模組 API](../api-reference/core-modules.md) - Storage 模組完整 API
- [儲存基類 API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - SQLStorageBase / SQLDialect 抽象介面