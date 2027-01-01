# 存儲驅動核心概念

> [!TIP]
> **什麼時候需要閱讀本文**：當你已經跑通範本，想要搞清楚註冊名 / 方言名 / 配置節 / i18n 鍵之間的契約，或者想要實現連接池、事務連接與語句執行漏斗。還沒有跑通範本的話，請先閱讀[驅動開發入門](getting-started.md)。

## 注冊與發現

後端經註冊表發現，不限於內建三種。內建 sqlite 導入時自註冊；mysql / postgres 由獨立官方包（`ErisPulse-Storage-MySQL` / `ErisPulse-Storage-Postgres`）經 entry-points 註冊，外部後端與內建後端地位相同。

| Item / 項 | Description / 說明 |
|---|---|
| 注冊 / Register | 包模組導入時調用 `register_storage_backend(name, cls)`；`ErisPulse.storage.backend` 填註冊名即啟用 |
| 發現 / Discovery | `pyproject.toml` 聲明 entry-points 組 `erispulse.driver.storage`（第二字段 driver、第三字段類目；舊組 `erispulse.storage.backends` 兼容掃描），框架建立儲存實例前掃描並載入 |
| 版本聲明 / min_sdk_version | 包模組級屬性 `min_sdk_version = "x.y.z"`（腳手架地板 `2.13.0.dev0`）；框架載入期校驗，不滿足時明確報錯並跳過載入，未聲明放行 |
| 名字一致 / Naming | 註冊名 = `dialect.name` = 配置節名 `ErisPulse.storage.<註冊名>`，三處一致 |
| 未註冊的後端 | 報錯並列出當前可用後端，不靜默回落 sqlite |

註冊表查詢：

```python
from ErisPulse.Core.storage import (
    get_backend_config_class,
    get_backend_schema,
    get_registered_backends,
)

print(get_registered_backends())        # 已註冊後端名
print(get_backend_schema("mydb"))       # 配置宣告渲染出的表單 schema
print(get_backend_config_class("mydb")) # ConfigClass 本身
```

## 四件套契約

一個 SQL 驅動由四個聲明組成，框架根據這些聲明生成配置模板、面板表單與翻譯鍵：

| 聲明 | 基類 | 作用 |
|---|---|---|
| `ConfigClass` | `BaseConfig`（dataclass） | 欄位即配置項，預設值 / 描述 / 控件由此聲明；配置節 `ErisPulse.storage.<註冊名>` |
| `I18nClass` | `BaseI18n` | 翻譯鍵聲明，註冊時自動登記；未顯式指定 `key` 的鍵取 `core.storage.cfg.<註冊名>.<屬性名>`，i18n 域 `storage.<註冊名>` |
| `dialect` | `SQLDialect` 實例 | 註冊名、驅動導入名、占位符風格、欄位類型、UPSERT 與 DDL |
| `Storage` | `SQLStorageBase` | 連線管理與執行漏斗；類屬性掛 `ConfigClass` / `I18nClass` / `dialect` |

配置欄位的描述引用 i18n 鍵，控件與分組寫在 `metadata`：

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey


class MyI18nKeys(BaseI18n):
    host = I18nKey(default="Host", zh_CN="主機", zh_TW="主機", en="Host", ja="ホスト", ru="Хост")


@dataclass
class MyConfig(BaseConfig):
    host: str = field(
        default="127.0.0.1",
        metadata={
            "description": {"i18n": "core.storage.cfg.mydb.host", "default": "Host"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
```

完整可執行骨架見模板倉 `src/erispulse_storage_template/driver.py`。

## 方言要覆寫什麼

| 成員 | 預設值 | 何時覆寫 |
|---|---|---|
| `name` | `""` | 必填，註冊名 |
| `extra_name` | `""` | 兼容舊配置節名時填入 |
| `driver_module` | `""`（零依賴內建驅動） | 需要第三方客戶端時填入其導入名 |
| `translate_sql(sql)` | 原樣返回 | 通用 `?` 占位符轉平台風格（`%s` / `$1..$n`） |
| `quote(name)` | `"name"` | 平台標識符引用風格不同（反引號 / 方括號） |
| `key_column_type` / `value_column_type` | `TEXT` / `TEXT` | KV 表主鍵需要長度限制或二進制類型 |
| `kv_table_ddl(...)` / `upsert_kv_sql(...)` | 通用建表與 UPSERT | 平台語法不同（`ON CONFLICT` / `ON DUPLICATE KEY`） |

## 連接與執行漏斗

`SQLStorageBase` 將平台相關部分收斂成七個鈎子，其餘（KV / 表查詢 / 事務編排 / 失敗語義）由基類提供：

| 鈎子 | 職責 |
|---|---|
| `_create_loop_resource()` | 建立當前事件循環的連接池 |
| `_destroy_loop_resource(resource)` | 關閉連接池 |
| `_acquire_resource_conn(resource)` | 從池中取得連接 |
| `_release_resource_conn(resource, conn)` | 釋放連接 |
| `_open_txn_conn()` | 開啟事務專用連接 |
| `_close_txn_conn(conn)` | 關閉事務連接 |
| `_exec_query_on(kind, sql, params, conn)` | 語句執行漏斗，根據 kind 分派讀 / 寫操作 |

配置在 `__init__` 內經由 `self._load_backend_config()` 讀取，得到 `ConfigClass` 實例。

## 能力聲明

| 類屬性 | 預設 | 含義 |
|---|---|---|
| `_SUPPORTS_THREAD_BRIDGE` | `False` | 真並發後端：sync-in-async 調用走有界線程池橋接 |
| `_SUPPORTS_CONN_ROUTING` | `False` | 同步事務連接路由 |

## 故障軟降級

連接失敗不會阻塞或導致框架崩潰：當建立連接池的重試次數耗盡後，進入冷卻期，在此期間存儲操作會快速失敗，冷卻結束後會自動嘗試重新連接，並發送 `storage.unreachable` / `storage.recovered` 事件。連接參數的變更需要重啟後才會生效。這套語義由基類提供，驅動只需負責如實拋出連接異常。

## 非 SQL 後端

Redis 一類 KV 後端繼承 `BaseStorage` 實現異步 KV 接口後，可直接用 `KVQueryBuilder` 獲得鏈式表查詢能力（內存過濾，適合中小數據量）。

## 下一步

- 想按步驟把驅動跑起來 → [驅動開發入門](getting-started.md)
- 驅動要發布、要過真機驗證 → [驅動最佳實踐](best-practices.md)
- 想知道鏈式查詢語法與非同步 API 對照 → [SQL 查詢建構器](../../advanced/sql-builder.md)
- 連線失敗語義與事件想查細節 → [生命週期](../../advanced/lifecycle.md)