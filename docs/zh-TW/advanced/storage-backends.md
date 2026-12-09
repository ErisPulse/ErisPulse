# 存儲後端

> [!TIP]
> **什麼時候需要閱讀這篇**：當切換 sqlite / mysql / postgres 或自定義存儲後端時。不需要則跳過，不會影響其他功能的使用。

ErisPulse 內建三種異步原生存儲後端，透過配置即可一鍵切換，**API 完全一致、切換零程式碼變動**：

| 後端 | 驅動 | 安裝 | 特點 |
|------|------|------|------|
| SQLite（預設） | aiosqlite | 開箱即用 | 零設定、單檔案、WAL 併發 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse[mysql]` | 適合已有 MySQL 基礎設施、多實例共享 |
| PostgreSQL | asyncpg | `pip install ErisPulse[postgres]` | 事務能力強、JSONB 生態、高併發 |

{!--< tips >!--}
1. 異步是原生主介面（`aget/aset/atransaction/aExecute`），同步 API 為相容層
2. 框架自身的配置持久化、會話收件箱、對話檢查點等全部走同一存儲後端——切換後端即整體遷移
3. `[mysql]` extra 已包含 `cryptography`——MySQL 8 預設的 `caching_sha2_password` 認證必需，缺失時連接池初始化會失敗
{!--< /tips >!--}

## 後端選擇

在 `config/config.toml` 中配置：

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（預設）/ "mysql" / "postgres" / 已安裝的外部存儲後端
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

各後端的配置項由後端的 `ConfigClass` 聲明，配置裡沒寫的項取聲明預設值；完整帶註釋的各後端段見專案內的 `config/config.full.example`。

### SQLite（`ErisPulse.storage.sqlite`）

```toml
[ErisPulse.storage.sqlite]
journal_mode = "WAL"         # 日誌模式：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"  # 同步等級：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000          # 寫鎖等待上限（毫秒，PRAGMA busy_timeout）
```

| 配置項 | 預設值 | 說明 |
|--------|--------|------|
| `journal_mode` | `WAL` | 日誌模式（不區分大小寫）。`WAL` 支援併發讀寫；`DELETE` / `TRUNCATE` / `PERSIST` 為回滾日誌，讀寫互斥；`MEMORY` / `OFF` 在進程崩潰時可能損壞資料庫 |
| `synchronous_mode` | `NORMAL` | 同步等級（不區分大小寫）。`NORMAL` 兼顧速度與安全；`FULL` / `EXTRA` 每次提交落盤，更安全但更慢；`OFF` 最快，斷電可能損壞資料庫 |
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
> 連接池按事件循環惰性建立，建立瞬時失敗（網路抖動 / 資料庫重啟窗口）自動指數退避重試。

## 連接失敗行為

框架啟動與運行**不依賴資料庫可達**——MySQL / PostgreSQL 連接失敗不會導致框架崩潰或無法啟動：

1. 建池瞬時失敗自動指數退避重試（預設 3 次）
2. 重試耗盡 → 記錄 WARNING（含原因與冷卻時長），框架照常啟動 / 繼續運行，僅儲存操作暫不可用
3. 冷卻期（預設 30 秒）內後續儲存操作**快速失敗**（不阻塞、不拖慢其餘功能）
4. 冷卻結束自動重連嘗試——資料庫恢復後儲存隨之恢復，無需重啟

日誌範例：`mysql 連接池建立最終失敗（已重試 3 次），30 秒後自動重連；期間儲存操作將快速失敗，框架其餘功能不受影響`

## 進程退出

未呼叫 `sdk.uninit()` 就結束的進程（獨立腳本、中斷後的收尾）在解釋器退出階段自動關閉儲存：先完成依賴儲存的退出刷盤（收件箱緩衝），再停止全部資料庫連接，最後停止後台橋接循環。SQLite 的連接執行緒不會隨進程退出自動結束，框架因此在解釋器回收執行緒之前完成這三步；`atexit` 回呼晚於執行緒回收，不要在其中存取儲存。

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

每個 a 前綴的異步方法都有對應的同步形式（`aget`→`get`、`aset`→`set`、`atransaction`→`transaction`、`aExecute`→`Execute`），這些方法內部透過背景事件循環橋接執行——**它們會阻塞呼叫方線程**：

- **在異步 handler 中呼叫會阻塞整個事件循環**，直到儲存操作完成：高頻率呼叫下會導致 handler 超時、事件處理停擺、web 卡頓，並可能連鎖觸發 `database is locked`（寫等待超時）。框架會對每個呼叫點輸出限頻警告（附 `檔案:行號 (函數名)`），收到警告時應將對應呼叫遷移為 a 前綴的異步方法。
- 開發期可開啟 `ErisPulse.framework.strict.sync_in_async = true`：同步呼叫不再放行，直接拋出 `StrictModeError`（附呼叫點與遷移指引），現場暴露而不是上線後靠卡頓反推。
- 運行期止損：異步上下文下的橋接等待預設上限為 10 秒（`ErisPulse.framework.sync_in_async_bridge_wait`），超時後呼叫方會以 fail-soft 語意拿到 `None` 返回；排隊中的寫操作**不會丟棄**（仍在背景完成，事後失敗以 WARNING 警告），同步事務的提交 / 連接歸還同樣會完成，事務開啟超時則拋出 `StorageOperationError`——但這是兜底，不是許可。

**請確定你在做什麼，否則不要使用同步形式。** 在純同步線程（無事件循環）中呼叫不受限，是合法場景（如同步入口腳本、橋接等待事務提交）。

`asyncio.to_thread` / 線程池執行同步驅動同理，且在特定場景下有奇效：**後端支援真正的並發連接時**（PostgreSQL / MySQL——每線程獨立連接、服務端 MVCC 並發），將同步驅動挪出事件循環是合理的手段。但在 SQLite 下**不要**這麼做——線程連接會與框架的 aiosqlite 連接互相爭搶同一把寫鎖，競爭面反而擴大，並可能造成寫入失敗乃至資料丟失。

**MySQL / PostgreSQL 後端無需手動 to_thread**：框架對真正支援並發的後端（`_SUPPORTS_THREAD_BRIDGE` 能力）會自動將異步上下文內的同步呼叫路由到有界線程池（每個 worker 獨立事件循環，互不排隊），主循環阻塞時長即操作本身耗時；等待上限與 fail-soft 語意同上。SQLite 後端維持單橋接循環串行（寫鎖模型要求）。自訂後端請按寫鎖模型宣告該能力（單寫引擎保持預設 False）。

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

## SQLite "資料庫已鎖定" 排查

框架 SQLite 後端預設啟用：**WAL 日誌模式**（讀取與寫入不互斥）+ **busy_timeout**（寫鎖競爭自動等待，預設 5000ms，設定項目見下）+ autocommit 連接 + 多事件循環各持共享連接 + **事務 `BEGIN IMMEDIATE`**（2.12 起——事務開始即取得寫鎖，消除 deferred 事務「先讀後寫」升級時的 `SQLITE_BUSY_SNAPSHOT`，該 busy 不重試、`busy_timeout` 無法緩解，是高頻讀寫混合下間歇性 locked 的框架內根本原因）。

2.12+ 純框架使用（儲存 / ORM / 混合雙路徑交錯寫）不應再出現 locked；仍遇到時請依以下順序排查：

| 場景 | 判定 | 處置 |
|------|------|------|
| 事務內慢操作 | `atransaction` 塊內有慢活（外部 HTTP、大計算），持鎖超過 busy_timeout——框架對持鎖超過 1s（`STORAGE_TXN_SLOW_WARN_SECS`）的事務輸出告警並附開啟位置，可據此直接定位 | 事務塊內只做庫操作，慢操作移出 |
| 同步 API 阻塞事件循環 | 事件 handler 大量超時 + 按調用點的「儲存同步 API 在異步上下文調用」告警 | 告警指出的調用點遷移為 a 前綴異步方法（`set` → `aset` 等） |
| 混用第二套 ORM | 同一進程內 sqlmodel / SQLAlchemy / 裸 sqlite3 自開連接寫同一個庫檔案 | **同一庫檔案只用一套 ORM**（內建本就是異步原生），不要混用過渡 |
| 多進程同檔案 | 多實例 / Dashboard / 資料庫工具開啟同一 sqlite | 各實例獨立 `config/` 目錄；管理工具用只讀模式開啟；高頻寫場景切 mysql / postgres（設定一改零程式碼遷移） |
| 舊版本框架 | `<2.12` 的 deferred 事務升級問題 | 升級框架 |

鎖互斥矩陣（WAL 模式）：**讀取與讀取、讀取與寫入不互斥**；互斥只發生在**寫入與寫入**之間——事務專用連接（`BEGIN IMMEDIATE` 持鎖至提交）與各事件循環的共享連接寫操作競爭同一把寫鎖，長事務是寫等待超時的首要嫌疑。

> `busy_timeout` 經 `ErisPulse.storage.sqlite.busy_timeout` 配置（毫秒，預設 5000）；調大可延長寫鎖排隊耐心，變動需重啟生效（PRAGMA 應用於連接建立時）。日誌模式與同步級別分別經同節的 `journal_mode` / `synchronous_mode` 配置，見[連接參數](#連接參數)。

## 後端註冊（可插拔）

後端透過註冊表發現，不限於內建的三種：

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # ['mysql', 'postgres', 'sqlite', ...外部註冊的後端]
```

| 項目 / Item | 說明 / Description |
|---|---|
| 註冊 / Register | 外部套件在模組導入時調用 `register_storage_backend(name, cls)`；`ErisPulse.storage.backend` 填寫註冊名即啟用 |
| 發現 / Discovery | 外部套件在 `pyproject.toml` 聲明 entry-points 組 `erispulse.driver.storage`（驅動層命名規範：第二字段 driver、第三字段類目；舊組 `erispulse.storage.backends` 兼容掃描），框架建立儲存實例前掃描並載入 |
| 驅動聲明 / Driver | 方言以 `driver_module` 聲明驅動導入名（空 = 零依賴內建驅動）。**驅動依賴由後端套件自身的 `pyproject.toml` 聲明、隨套件安裝**——框架不在執行時安裝任何依賴，缺失時直接報錯並附安裝指引 |
| 能力聲明 / Capability | 後端以類屬性聲明能力，框架據此路由：`_SUPPORTS_THREAD_BRIDGE`（真併發後端，sync-in-async 走有界線程池）、`_SUPPORTS_CONN_ROUTING`（同步事務連接路由） |
| 配置聲明 / ConfigClass | 後端以類屬性 `ConfigClass`（`BaseConfig` 子類）聲明配置項，配置節為 `ErisPulse.storage.<註冊名>`：框架據此補預設值、在 `config.full.example` 生成後端段，面板與 CLI 經 `get_backend_schema(name)` / `get_backend_config_class(name)` 取聲明渲染表單；未聲明的後端沒有配置項 |
| 翻譯聲明 / I18nClass | 後端以類屬性 `I18nClass`（`BaseI18n` 子類）聲明翻譯鍵，註冊時自動登記——未顯式指定 `key` 的鍵取 `core.storage.cfg.<註冊名>.<屬性名>` 路徑，i18n 域為 `storage.<註冊名>`；`ConfigClass` 字段描述引用的鍵在此聲明（與模組的 I18nClass 聲明方式一致） |
| 未註冊的後端 | 報錯並列出目前可用後端 |

內建後端同樣走這套註冊表（`sqlite` / `mysql` / `postgres` 在導入時自註冊），外部後端與內建後端地位相同。註冊名須與方言名（`dialect.name`）一致：後端按方言名讀取自己的配置節。

## 自訂 SQL 後端

純 SQL 後端可繼承共享基類，只需提供連接管理與方言執行漏斗：

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey
from ErisPulse.Core.Bases.sql_base import SQLDialect, SQLStorageBase

@dataclass
class MyStorageConfig(BaseConfig):
    """ErisPulse.storage.mydb 配置節：字段即配置項，配置里沒寫的項取字段默認值"""
    host: str = field(
        default="127.0.0.1",
        metadata={"description": {"i18n": "core.storage.cfg.mydb.host", "default": "主機地址"}},
    )
    port: int = 5432

class MyDialect(SQLDialect):
    name = "mydb"
    # 覆寫：占位符翻譯 / 標識符引用 / UPSERT / 類型映射 ...

class MyStorage(SQLStorageBase):
    dialect = MyDialect()
    ConfigClass = MyStorageConfig    # 註冊名須與方言名一致，配置節按方言名讀取

    class I18nClass(BaseI18n):       # 聲明即註冊：屬性名 → core.storage.cfg.mydb.<屬性名>
        host = I18nKey(default="主機地址", zh_CN="主機地址", zh_TW="主機位址", en="Host", ja="ホスト", ru="Хост")

    # __init__ 內讀取配置：cfg = self._load_backend_config()  →  MyStorageConfig 實例

    async def _create_loop_resource(self): ...   # 連接池
    async def _destroy_loop_resource(self, r): ...
    async def _acquire_resource_conn(self, r): ...
    async def _release_resource_conn(self, r, c): ...
    async def _open_txn_conn(self): ...
    async def _close_txn_conn(self, c): ...
    async def _exec_query_on(self, kind, sql, params, conn): ...  # 執行漏斗
```

非 SQL 後端（如 Redis）繼承 `BaseStorage` 實現 KV 異步接口後，
可直接使用 `KVQueryBuilder` 獲得鏈式表查詢能力（內存過濾，適合中小數據量）。

## 相關文件

- [SQL 查詢建構器](sql-builder.md) - 鏈式查詢語法與非同步 API 對照
- [核心模組 API](../api-reference/core-modules.md) - Storage 模組完整 API
- [儲存基類 API](../api-reference/auto_api/ErisPulse/Core/Bases/sql_base.md) - SQLStorageBase / SQLDialect 抽象介面