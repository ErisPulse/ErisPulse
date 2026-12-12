# 儲存驅動最佳實踐

> [!TIP]
> **何時需要閱讀本文**：當你的驅動要發布給他人使用，或是 CI 紅燈、真機行為與預期不符時。若只想先讓驅動跑通，請先閱讀[驅動開發入門](getting-started.md)。

## 測試離線

單元測試禁用真實資料庫連接、禁用真實網路請求、禁用讀取使用者 config。註冊與宣告是純記憶體行為，可離線斷言：

```python
import importlib

import erispulse_storage_mydb  # 導入即註冊

storage_mod = importlib.import_module("ErisPulse.Core.storage")


def test_registered():
    assert "mydb" in storage_mod.get_registered_backends()


def test_config_defaults():
    from erispulse_storage_mydb import MyConfig

    cfg = MyConfig()
    assert cfg.host == "127.0.0.1"
```

`ErisPulse.Core.storage` 屬性被單例遮蔽，要取得真實子模組須使用 `importlib.import_module`。

異常路徑與正常路徑同等對待：連線失敗、驅動遺失、未註冊後端都要有斷言。修 bug 先有紅測試。

## 真機驗證

真機腳本放入 `tests/manual/`，由 `conftest` 的 `collect_ignore` 排除，不進入 CI：

```
tests/
├── conftest.py          # collect_ignore = ["manual"]
├── test_driver.py       # 離線
└── manual/
    └── verify_mydb.py   # 真機：建表 / 讀寫 / 事務 / 斷連冷卻
```

真機至少需覆蓋：KV 讀寫、表查詢、事務提交與回滾、斷連後快速失敗與冷卻恢復。

## 依賴與相容性

- 聲明 `ErisPulse>=x.y.z,<3` 相容區間；腳手架地板 `2.13.0.dev0`（驅動入口點掃描與加載期 `min_sdk_version` 檢查為 2.13 契約），pip 規格顯式含 dev 號時接受預發布版本
- 包模組級聲明 `min_sdk_version`：使用者環境 SDK 過低時框架在加載期明確報錯並跳過加載，未聲明則放行
- 資料庫用戶端依賴隨包聲明，框架不在執行時安裝依賴
- 已發布的配置鍵不得改名或改語意；新增項目給預設值，舊配置零變動可用
- 註冊名一旦發布即固定，改名等於換後端

## 版本與發布

版本號三處一致：`pyproject.toml`、套件內 `__version__`、`CHANGELOG.md`。CHANGELOG 記錄淨差異，同主題更新既有條目為最終形態。

發布走 GitHub Release 觸發 PyPI（可信發布者），不本地上傳：

```bash
git tag vx.y.z
git push origin vx.y.z
gh release create vx.y.z --title "vx.y.z" --notes-from-tag
```

新套件首次發布前需在 PyPI 設定 pending publisher（owner / repo / workflow 名三者與倉庫一致）。

## 倉庫門禁

每個活躍倉庫須有 lint + test + build 門禁，預設分支 CI 為綠色且阻斷。範本倉庫已帶 `.github/workflows/`，改名後沿用即可。

## 下一步

- 忘記契約與鉤子細節 → [驅動核心概念](core-concepts.md)
- 想知道官方驅動怎麼寫的 → [ErisPulse-Storage-MySQL](https://github.com/ErisPulse/ErisPulse-Storage-MySQL) / [ErisPulse-Storage-Postgres](https://github.com/ErisPulse/ErisPulse-Storage-Postgres)
- 發布到模組商店的流程 → [發布與模組商店指南](../publishing.md)
- 使用者視角的後端選擇與連接參數 → [儲存後端](../../advanced/storage-backends.md)