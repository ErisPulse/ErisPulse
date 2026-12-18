# 存儲驅動開發入門

> [!TIP]
> **什麼時候需要閱讀這篇**：當你需要為 ErisPulse 接入新的存儲後端（自研資料庫、Redis、雲端儲存），讓 `sdk.storage` 直接支援你的後端，且業務程式碼無需修改。如果你只使用 sqlite / mysql / postgres 則跳過，請閱讀[存儲後端](../../advanced/storage-backends.md)。

跟著這篇完成，你將得到一個安裝即註冊、修改設定即啟用的存儲驅動。

## 使用 epsdk create 生成

SDK 腳手架會直接生成與模板倉同口徑的骨架（ConfigClass / I18nClass / Dialect / Storage 四件套 + register、入口點聲明與離線測試）：

```bash
epsdk create driver -n MyStorage --driver-category storage
```

互動模式 `epsdk create` 選 `4. Driver` 後再選 `1. Storage` 等效。驅動類目 `client` / `server` 規劃中，選擇後提示暫未開放、不生成項目。生成目錄 `MyStorage/`：驅動實現在 `src/erispulse_my_storage/driver.py`，按下文改名清單替換註冊名與方言細節即可。

## 從模板開始

模板倉庫已備齊骨架、離線測試與 CI 門禁：

```bash
git clone https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate.git my-storage
cd my-storage
```

骨架結構：

```
my-storage/
├── pyproject.toml                          # entry-points 組 erispulse.driver.storage
├── src/erispulse_storage_template/
│   ├── __init__.py                         # 導入即調用 register()
│   └── driver.py                           # ConfigClass + I18nClass + Dialect + Storage
└── tests/                                  # 離線單元測試（不連資料庫）
```

## 改名清單

四處名稱必須一致，改一處漏一處就會註冊不上或讀不到配置：

| 位置 | 模板值 | 改成 |
|---|---|---|
| 包目錄 / `pyproject.toml` 的 `name` | `erispulse_storage_template` / `ErisPulse-StorageDriverTemplate` | 你的套件名 |
| `TemplateDialect.name` | `template` | 註冊名（例如 `mydb`） |
| `pyproject.toml` entry-point 鍵 | `template` | 同上註冊名 |
| i18n 鍵路徑 | `core.storage.cfg.template.*` | `core.storage.cfg.<註冊名>.*` |

註冊名同時也是設定區段名：`ErisPulse.storage.<註冊名>`。

## 聲明驅動依賴

資料庫客戶端的依賴由你的套件宣告、隨套件安裝，框架在執行時不會安裝任何依賴：

```toml
[project]
dependencies = [
    "ErisPulse>=x.y.z,<3",
    "your-db-client>=x.y.z",
]

[project.entry-points."erispulse.driver.storage"]
mydb = "erispulse_storage_mydb"
```

方言中使用 `driver_module` 聲明客戶端的導入名，若缺失，框架會報錯並附上安裝指引：

```python
class MyDialect(SQLDialect):
    name = "mydb"
    driver_module = "your_db_client"
```

## 安裝並啟用

```bash
pip install -e .
```

`config/config.toml`：

```toml
[ErisPulse.storage]
backend = "mydb"

[ErisPulse.storage.mydb]
host = "127.0.0.1"
port = 5432
database = "erispulse"
```

配置項由你的 `ConfigClass` 進行宣告，未設定的項目會取用欄位的預設值。

## 驗證註冊

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # 若包含 'mydb' 即表示註冊成功
```

業務程式碼一律透過門面呼叫，不直接 import 後端類別：

```python
from ErisPulse import sdk

await sdk.storage.aset("greeting", {"hello": "world"})
value = await sdk.storage.aget("greeting")
```

## 下一步

- 想搞清楚註冊名 / 方言 / 配置節 / i18n 鍵之間的契約，或要實現連接池與執行漏斗 → [驅動核心概念](core-concepts.md)
- 驅動要發布給別人用，或真機行為與預期對不上 → [驅動最佳實踐](best-practices.md)
- 只想知道現有後端怎麼選、連接參數怎麼填 → [儲存後端](../../advanced/storage-backends.md)