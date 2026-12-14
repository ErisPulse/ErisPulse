# Bug 追蹤器

本文檔記錄 ErisPulse SDK 的已知 Bug 及其修復情況，按修復版本時間順序排列。

> **寫給讀者**
> 沒有任何軟體天生完美，再細心的開發者也會留下小錯誤。本追蹤收錄的都是對運行有實際影響的問題——那些過於細微、連「輕微」等級都達不到的瑕疵並不會出現在這裡。清單中「嚴重」項看起來不少，但公開記錄這些 Bug 的初衷是讓排查與回溯更順暢，而非製造焦慮：能被看見、被記錄、被修復的問題，本身就是項目不斷變好的證明。看到這份清單不必緊張，它是一份排查工具，而不是恐懼的來源。

> **如何閱讀 & 維護約定**
> - 每條 Bug 記錄包含問題描述、根因分析、影響版本範圍、修復方案等結構化字段，建議升級前先檢索「影響版本」是否覆蓋當前使用的版本。
> - 如需新增 Bug 條目，請在對應位置補充內容，遵循下文字段規範與嚴重性/類型分類。

---

## 字段說明

### 必填字段

| 字段 | 說明 |
|------|------|
| **問題** | Bug 的外在表現、用戶可觀察到的異常現象。盡量給出報錯信息或典型場景 |
| **原因** | 根因分析，指向具體的代碼缺陷（含「根因鏈路」圖示用於複雜場景） |
| **影響版本** | 受影響的版本區間，格式 `引入版本 - 修復版本`（含兩端 dev 版本） |
| **修復版本** | 修復該 Bug 的具體版本號 |
| **修復內容** | 修復方案的簡要描述，含關鍵代碼變更點 |
| **修復日期** | 對應修復版本的發布日期，採用 `YYYY/MM/DD` 格式 |
| **嚴重性** | 按下文「嚴重性分級」標註 |
| **類型** | 按下文「類型分類」標註，可組合（如 `適配器 / 路由`） |

### 可選字段

| 字段 | 說明 | 適用場景 |
|------|------|---------|
| **重現步驟** | 觸發該 Bug 的最小可重現路徑 | 複雜 Bug、偶發性 Bug 建議補充 |
| **關聯** | 相關 Issue / PR / Commit 鏈接 | 有外部討論記錄時補充 |
| **回歸測試** | 驗證修復、防止再次回歸的測試用例位置 | 已編寫對應 pytest 用例時補充 |

---

## 嚴重性分級

| 標識 | 級別 | 判定標準 | 典型表現 |
|------|------|---------|---------|
| 🔴 | 嚴重 | 導致進程崩潰、數據丟失/損壞、核心功能完全不可用、安全漏洞 | OOM Kill、消息無法發送、模塊無法加載、熱重載失敗 |
| 🟡 | 中等 | 功能異常但有规避路徑、非核心功能失效、偶發問題 | 狀態判斷錯誤、重複觸發、緩存過期、錯誤提示不准 |
| 🟢 | 輕微 | 不影響核心功能、僅代碼質量或體驗問題、潛在風險未爆發 | 棄用 API、死代碼、缺失 warning 日誌 |

---

## 類型分類

| 類型 | 覆蓋範圍 |
|------|---------|
| 配置系統 | `ConfigManager`、配置讀寫、配置 Schema、熱更新 |
| 事件系統 | `Event` 模塊（command/message/notice/request/meta）、事件分發、處理器註冊 |
| 適配器 | `AdapterManager`、`BaseAdapter`、帳戶解析、Bot 狀態、中間件 |
| 路由 | `RouterManager`、HTTP/WebSocket/SSE 路由、限流、CORS |
| 客戶端 | `HttpClient`、`ClientWebSocket`、aiohttp 封裝 |
| 存儲 | `StorageManager`、SQLite、SQL 構建器、嵌套鍵 |
| 加載系統 | `Loader`、`LazyModule`、`ModuleInitializer`、嚴格模式、模塊發現 |
| CLI | `epsdk` 命令、`init`/`run`/`install`、參數解析、信號處理 |
| 運行時 | `sdk.run`/`restart`/`uninit`、生命週期、信號、子進程 |

---

## 條目模板

新增 Bug 條目請遵循以下格式：

```markdown
### [BUG-XXX] 標題

**問題**: 問題描述（報錯信息或典型現象）
**原因**: 根因分析
**影響版本**: 引入版本 - 修復版本
**修復版本**: x.x.x
**修復內容**: 修復方案
**修復日期**: YYYY/MM/DD

<!-- 可選字段 -->
**重現步驟**: （複雜 Bug 建議補充）
**關聯**: （Issue/PR 鏈接）
**回歸測試**: （驗證用例路徑）

**嚴重性**: 🔴 嚴重 | 🟡 中等 | 🟢 輕微
**類型**: 配置系統 / 事件系統 / 適配器 / 路由 / 客戶端 / 存儲 / 加載系統 / CLI / 運行時
```

---

## 統計概覽

| 嚴重性 | 數量 |
|--------|------|
| 🔴 嚴重 | 20 |
| 🟡 中等 | 33 |
| 🟢 輕微 | 8 |
| **合計** | **61** |

| 類型 | 數量 |
|------|------|
| 事件系統 | 13 |
| 配置系統 | 14 |
| 適配器 | 9 |
| 加載系統 | 7 |
| 儲存 | 6 |
| CLI | 5 |
| 運行時 | 4 |
| 路由 | 2 |
| 客戶端 | 1 |

> 註：單條 Bug 可歸屬多個類型，上表按各條目標註的首個類型統計；統計覆蓋全部條目（含歷史遺留條目）。
> 註：BUG-028 / BUG-031 編號空缺（登記時廢棄，為保持既有編號穩定不回收重排）。

## 已修復的 Bug

### [BUG-001] 事件處理器重複註冊導致事件被多次處理

**問題**: 使用多個 `@message` / `@notice` 等裝飾器註冊處理器時，同一事件會被重複觸發多次，導致命令被執行多遍、日誌重複輸出。

**原因**: `BaseEventHandler` 向適配器事件總線註冊處理器時缺少去重邏輯，每個裝飾器都會向總線掛載一次，事件分發時被多次調用。

**影響版本**: 2.2.0-dev.0 - 2.2.1-dev.0

**修復版本**: 2.2.1-dev.0

**修復內容**: 優化 `BaseEventHandler`，確保每個事件類型只向適配器註冊一次處理器，避免重複觸發。

**修復日期**: 2025/08/18

**嚴重性**: 🔴 嚴重

**類型**: 事件系統

---

### [BUG-002] Init 命令適配器配置路徑類型錯誤

**問題**: 使用 `ep init` 命令進行交互式初始化時，選擇配置適配器會出現類型錯誤：

```
交互式初始化失敗: unsupported operand type(s) for /: 'str' and 'str'
```

**原因**: 2.3.7 版本調整配置文件路徑時，方法參數類型不一致。`_configure_adapters_interactive_sync` 接收 `str` 類型參數，但內部使用 `Path` 的 `/` 操作符拼接路徑。

**影響版本**: 2.3.7 - 2.3.9-dev.1

**修復版本**: 2.3.9-dev.1

**修復內容**: 將 `_configure_adapters_interactive_sync` 方法的參數類型從 `str` 改為 `Path`，調用時直接傳遞 `Path` 對象。

**修復日期**: 2026/03/23

**嚴重性**: 🟡 中等

**類型**: CLI

---

### [BUG-003] 重啟後命令事件失效

**問題**: 調用 `sdk.restart()` 後，通過 `@command` 註冊的命令無法被觸發，表現為發送命令後機器人無響應。

**原因**: `adapter.shutdown()` 清空事件總線後，`BaseEventHandler` 的 `_linked_to_adapter_bus` 狀態未重置為 `False`，導致 `_process_event` 方法認為已經掛載到適配器總線，跳過重新掛載操作。

**影響版本**: 2.2.x - 2.4.0-dev.2

**修復版本**: 2.4.0-dev.3

**修復內容**: 引入 `_linked_to_adapter_bus` 狀態追蹤，`_clear_handlers()` 斷開總線連接後，下次 `register()` 自動重新掛載，適配 shutdown/restart 場景。

**修復日期**: 2026/04/09

**嚴重性**: 🔴 嚴重

**類型**: 事件系統

---

### [BUG-004] 生命週期事件處理器未清理

**問題**: `sdk.restart()` 後，舊的生命週期事件處理器仍然存在並重複觸發，導致同一個事件被多次處理。

**原因**: `lifecycle._handlers` 字典在 `uninit()` 時從未被清理，restart 後舊處理器與新處理器同時存在。

**影響版本**: 2.3.0 - 2.4.0-dev.2

**修復版本**: 2.4.0-dev.3

**修復內容**: 在 `Uninitializer` 的清理流程末尾（所有事件提交之後），清空 `lifecycle._handlers`。

**修復日期**: 2026/04/09

**嚴重性**: 🟡 中等

**類型**: 運行時

---

### [BUG-005] Event.is_friend_add/is_friend_delete 的 detail_type 與 OB12 標準不一致

**問題**: `Event.is_friend_add()` 檢查 `detail_type == "friend_add"`，`Event.is_friend_delete()` 檢查 `detail_type == "friend_delete"`，但 OneBot12 標準定義的 `detail_type` 值為 `"friend_increase"` 和 `"friend_decrease"`。與 `notice.py` 中 `on_friend_add`/`on_friend_remove` 裝飾器使用的值不一致，導致通過裝飾器註冊的處理器觸發時，對應的 `is_friend_add()`/`is_friend_delete()` 判斷方法返回 `False`。

**原因**: `wrapper.py` 中使用了非標準的命名，而 `notice.py` 使用了正確的 OB12 標準命名。

**影響版本**: 實裝至今

**修復版本**: 2.4.2-dev.1

**修復內容**: 將 `is_friend_add()` 的匹配值從 `"friend_add"` 改為 `"friend_increase"`，`is_friend_delete()` 從 `"friend_delete"` 改為 `"friend_decrease"`。

**修復日期**: 2026/04/13

**嚴重性**: 🟡 中等

**類型**: 事件系統

---

### [BUG-006] adapter.clear() 未清理 _started_instances 導致重啟後狀態不正確

**問題**: `AdapterManager.clear()` 方法清除了 `_adapters`、`_adapter_info`、處理器和 `_bots`，但遺漏了 `_started_instances` 集合。如果適配器正在運行時調用 `clear()`，`_started_instances` 會保留懸空引用，導致重啟後狀態判斷錯誤。

**原因**: 2.4.0-dev.1 引入 `_started_instances` 時未在 `clear()` 中同步清理。

**影響版本**: 2.4.0-dev.1 - 2.4.2-dev.0

**修復版本**: 2.4.2-dev.1

**修復內容**: 在 `clear()` 方法中添加 `self._started_instances.clear()`。

**修復日期**: 2026/04/13

**嚴重性**: 🟡 中等

**類型**: 適配器

---

### [BUG-007] command.wait_reply() 使用已棄用的 asyncio.get_event_loop()

**問題**: `CommandHandler.wait_reply()` 方法使用 `asyncio.get_event_loop()` 創建 future 和獲取時間戳，該方法在 Python 3.10+ 中已棄用，在異步上下文中應使用 `asyncio.get_running_loop()`。與同文件中 `wrapper.py` 的 `wait_for()` 方法使用的 `get_running_loop()` 不一致。

**原因**: 開發時使用了舊版 API，後續新增的 `wait_for()` 使用了正確的 API 但未回溯修復舊代碼。

**影響版本**: 2.3.0-dev.0

**修復版本**: 2.4.2-dev.1

**修復內容**: 將 `command.py` 中兩處 `asyncio.get_event_loop()` 替換為 `asyncio.get_running_loop()`。

**修復日期**: 2026/04/13

**嚴重性**: 🟢 輕微

**類型**: 事件系統

---

### [BUG-008] Bot 離線事件在 shutdown 過程中被重複提交

**問題**: 調用 `adapter.shutdown()` 關閉所有適配器時，`_update_bot_status()` 會在關閉流程中反覆提交 Bot 離線事件，導致同一批 Bot 被多次標記離線並觸發多次 `adapter.bot.offline` 生命週期事件。

**原因**: 2.4.0-dev.1 引入的 Bot 狀態追蹤系統未在 `shutdown()` 期間設置"正在關閉"標誌，`_update_bot_status()` 無法區分正常離線與關閉流程中的級聯離線。

**影響版本**: 2.4.0-dev.1 - 2.4.2-dev.1

**修復版本**: 2.4.2-dev.1

**修復內容**: 在 `AdapterManager` 中新增 `_is_being_shutdown` 標誌，`shutdown()` 開始時置為 True、結束時清除；`_update_bot_status()` 檢查該標誌後跳過關閉過程中的重複提交。

**修復日期**: 2026/04/21

**嚴重性**: 🟡 中等

**類型**: 適配器

---

### [BUG-009] LazyModule 同步訪問 BaseModule 導致未初始化完成

**問題**: 用戶在同步上下文中訪問懶加載的 BaseModule 屬性時，模塊使用 `loop.create_task()` 異步初始化但不等待，導致屬性訪問時可能未初始化完成，引發競態條件。

**原因**: `_ensure_initialized()` 對 BaseModule 使用 `loop.create_task(self._initialize())` 後立即返回，未確保初始化完成。

**影響版本**: 2.4.0-dev.0 - 2.4.2-dev.1

**修復版本**: 2.4.2-dev.2

**修復內容**: 在同步上下文中，BaseModule 的初始化改為使用 `asyncio.run(self._initialize())`，確保初始化完成後再返回。保持透明代理特性，用戶無需感知同步/異步差異。

**修復日期**: 2026/04/21

**嚴重性**: 🟡 中等

**類型**: 加載系統

---

### [BUG-010] 配置系統多線程寫入導致數據丟失

**問題**: 在多線程環境下，多個線程同時調用 `config.setConfig()` 時，`_flush_config()` 讀取-修改-寫入操作不是原子性的，可能導致部分寫入丟失。

**原因**: `_flush_config()` 雖然使用了 `RLock`，但文件讀取和寫入之間沒有文件鎖保護，且 `_schedule_write` 的 Timer 可能被多次觸發導致覆蓋。

**影響版本**: 2.3.0 - 2.4.2-dev.1

**修復版本**: 2.4.2-dev.2

**修復內容**:
1. 添加文件鎖機制（`_file_lock`）確保文件操作原子性
2. 使用臨時文件寫入後原子性重命名（`os.replace`/`os.rename`）
3. 改進 `_schedule_write` 的 Timer 取消和重新調度邏輯

**修復日期**: 2026/04/21

**嚴重性**: 🔴 嚴重

**類型**: 配置系統

---

### [BUG-011] Windows 下 CTRL+C 無法停止程序

**問題**: 在 Windows 上直接運行 `python main.py` 時，按下 CTRL+C 無法終止程序。程序正常啟動並輸出路由伺服器信息後，CTRL+C 完全無響應，只能通過任務管理器強殺進程。而通過 `epsdk run` 啟動時可以正常停止——但 `epsdk run` 是通過子進程模型運行的。

**原因**: Hypercorn ASGI 伺服器的 `serve()` 函數內部通過 `signal.signal(SIGINT, handler)` 註冊了自己的 SIGINT 處理器，覆蓋了 Python 默認的 `KeyboardInterrupt` 處理機制。當通過 `asyncio.create_task()` 啟動 Hypercorn 作為後台任務時，Hypercorn 的內部 shutdown 流程無法正常觸發（因為它期望的是 `worker_serve` 模式），導致 CTRL+C 信號被 Hypercorn 吞掉但不會引發任何清理動作。

**影響版本**: 2.3.6 - 2.4.2

**修復版本**: 2.4.3-dev.0

**修復內容**:
1. 將 ASGI 伺服器從 Hypercorn 切換為 Uvicorn（`pyproject.toml` 依賴變更）
2. 使用 `uvicorn.Server._serve()` 直接啟動伺服器，**繞過** `capture_signals()` 信號處理上下文管理器
3. 通過 `server.should_exit = True` 實現優雅停止，超時則取消後台任務
4. 同步移除子進程運行模型和 `runtime/cleanup.py` 清理模塊（子進程清理機制不再需要）

**修復日期**: 2026/04/28

**嚴重性**: 🔴 嚴重

**類型**: CLI / 運行時

---

### [BUG-012] 熱重啟後已更新模塊的 Python 代碼未生效

**問題**: 執行 `sdk.restart()` 軟重啟後，已通過 `epsdk install` 升級的模塊/適配器的新代碼（如新增 API 路由）不生效，仍運行舊版本邏輯。必須完全重啟進程才能加載最新代碼。

**原因**: `_do_restart()` 在重新初始化時調用 `entry_point.load()`，但該函數從 `sys.modules` 返回了緩存的舊版本模塊對象，而非從磁盤重新加載。

**影響版本**: 早期版本 - 2.4.3-dev.1

**修復版本**: 2.4.3-dev.1

**修復內容**: 在 `uninit()` 後、`init()` 前清理 `sys.modules` 中已加載模塊/適配器包的緩存，使 `entry_point.load()` 從磁盤加載最新代碼。新增 `_collect_top_level_modules()` 與 `_invalidate_module_cache()` 幫助方法，通過 `top_level.txt` 或 entry-point value 推導頂層模塊名。

**修復日期**: 2026/05/03

**嚴重性**: 🔴 嚴重

**類型**: 加載系統 / 運行時

---

### [BUG-013] 模塊加載策略排序邏輯錯誤

**問題**: `ModuleLoadStrategy` 提供了 `priority` 字段用於聲明模塊的初始化優先級，但加載策略的實現存在失誤，導致模塊未按預期的優先級順序初始化，實際按 `entry_points()` 的默認順序加載。當模塊間存在加載依賴時，無法通過 `priority` 確保正確的初始化先後關係。

**原因**: 加載策略的實現中排序邏輯有誤，`initialize_modules()` 未使用 `priority` 對模塊列表進行排序。

**影響版本**: 2.3.4 - 2.4.5-dev.2

**修復版本**: 2.4.5-dev.3

**修復內容**: 在 `initialize_modules()` 遍歷前，按 `priority` 降序排序模塊列表。同 priority 的模塊保持原有相對順序（穩定排序）。

**修復日期**: 2026/05/15

**嚴重性**: 🟡 中等

**類型**: 加載系統

---

### [BUG-014] 適配器中間件返回 None 導致事件數據丟失

**問題**: `adapter.emit()` 在執行 OneBot12 中間件鏈時，如果某個中間件返回 `None`（例如忘記 `return data`），後續中間件和所有事件處理器收到的 `processed_data` 變為 `None`，導致事件處理完全失效。

**原因**: 中間件鏈的實現 `processed_data = await middleware(processed_data)` 未檢查返回值是否為 `None`，直接覆蓋了上一步的處理結果。

**影響版本**: unknown - 2.4.5-dev.3

**修復版本**: 2.4.5-dev.4

**修復內容**: 中間件返回 `None` 時忽略該返回值，保留原數據繼續傳遞，並輸出 warning 級別日誌。

**修復日期**: 2026/05/15

**嚴重性**: 🔴 嚴重

**類型**: 適配器 / 事件系統

---

### [BUG-015] 配置文件路徑依賴工作目錄

**問題**: `ConfigManager` 的配置文件路徑默認為相對路徑 `"config/config.toml"`，在運行時依賴 `os.getcwd()` 解析。如果工作目錄在運行期間發生變化（例如通過 `os.chdir()`），配置文件的讀寫操作會指向錯誤的位置，導致配置丟失或讀取到舊數據。

**原因**: `__init__` 中直接存儲相對路徑，未在初始化時將其解析為絕對路徑。

**影響版本**: 2.3.7 - 2.4.5-dev.3

**修復版本**: 2.4.5-dev.4

**修復內容**: 在 `ConfigManager.__init__()` 中，如果傳入的路徑為相對路徑，自動通過 `os.path.abspath()` 解析為絕對路徑。

**修復日期**: 2026/05/15

**嚴重性**: 🟡 中等

**類型**: 配置系統

---

### [BUG-016] BaseStorage 將存儲值 None 與鍵不存在混淆

**問題**: `BaseStorage.get_multi()` / `__getattr__()` 無法區分"鍵不存在"與"鍵的值就是 `None`"兩種情況，用戶顯式存入 `None` 後再讀取時會被當作鍵不存在處理。

**原因**: 取值邏輯直接用 `value is None` 判斷鍵是否存在，缺少獨立的"缺失"標記。

**影響版本**: 早期版本 - 2.4.6-dev.6

**修復版本**: 2.4.6-dev.6

**修復內容**: 引入 `_SENTINEL` 哨兵值區分"鍵不存在"與"值為 None"，二者不再混淆。

**修復日期**: 2026/06/07

**嚴重性**: 🟡 中等

**類型**: 存儲

---

### [BUG-017] WebSocket 路由 auto_accept 標誌在服務重啟後丟失

**問題**: 服務重啟（如 `sdk.restart()`）後，所有 WebSocket 路由的 `auto_accept` 配置都變回 `False`，原本期望自動 accept 的連接變為掛起狀態，客戶端長時間收不到響應，表現為 WS 連接卡死。

**原因**: `_restore_routes_from_records()` 在從持久化記錄恢復路由時把 `auto_accept` 硬編碼為 `False`，未讀取原始記錄中的值；同時路由存儲元組也從二元組擴展為三元組時未同步更新恢復邏輯。

**影響版本**: 2.3.8-dev.0 - 2.4.6-dev.6

**修復版本**: 2.4.6-dev.6

**修復內容**: 路由存儲元組擴展為 `(handler, auth_handler, auto_accept)`，`_restore_routes_from_records()` 從記錄讀取真實 `auto_accept` 值而非硬編碼 `False`。

**修復日期**: 2026/06/07

**嚴重性**: 🔴 嚴重

**類型**: 路由

---

### [BUG-018] HTTP/WS 客戶端並發調用導致崩潰與連接泄漏

**問題**: `Core/client.py` 的 HTTP 與 WebSocket 客戶端在並發場景下存在多個穩定性缺陷，會導致連接泄漏或進程崩潰：
- 多協程並發調用 `ClientWebSocket.receive()` 時 aiohttp 抛出 `Concurrent call to receive() is not allowed`
- `_get_http_session()` / `_get_ws_session()` 並發調用可能創建多個 session 且 `_drain_sessions()` 未關閉舊連接，造成連接泄漏
- `request()` 的異常捕獲順序錯誤：`except ClientConnectionError`（ErisPulse 異常）永不觸發，aiohttp 的連接錯誤被通用 `except Exception` 接住，導致"連接重試 + session 重建"邏輯（死代碼）從未執行
- `send_json()` 忽略 `mode="binary"` 參數；`_get_ws_session()` 未傳入默認請求頭

**原因**: 客戶端初次實現（2.4.6-dev.5）缺少並發保護與異常分類，對 aiohttp 異常體系與 ErisPulse 自定義異常的繼承關係處理不當。

**影響版本**: 2.4.6-dev.5 - 2.4.8

**修復版本**: 2.4.8

**修復內容**:
1. 新增 `_recv_lock` 序列化所有 `receive()` / `receive_text()` / `receive_bytes()` 調用
2. 新增 `_session_lock` 保護 session 創建；`_drain_sessions()` 改為異步方法並真正關閉舊 session
3. 重構 `request()` 異常捕獲順序：`asyncio.TimeoutError` → `aiohttp.ClientConnectionError`（觸發 session 重建）→ `aiohttp.ClientError` → `ClientError`（透傳）→ `Exception`
4. 修復 `send_json()` 的 mode 處理、`_get_ws_session()` 默認請求頭透傳、`close()` 的並發競態、`HttpResponse.__aexit__` 重複 `release()`

**修復日期**: 2026/06/12

**嚴重性**: 🔴 嚴重

**類型**: 客戶端

---

### [BUG-019] 適配器熱重載時路由衝突導致重載失敗

**問題**: 第三方模塊（如 Dashboard）觸發適配器熱重載，或適配器啟動失敗重試時，因上次註冊的舊路由（如 `onebot11_default`）未清理，拋出 `WebSocket路徑 ... 已註冊` 衝突，導致重載失敗。需要完全重啟進程才能恢復。

**原因**: `AdapterManager.shutdown()` 僅以 `unregister_all_by_namespace(platform)` 清理路由，但適配器（如 OneBot11）以 `onebot11_{account_name}` 為命名空間註冊 WS 路由，顆粒度不匹配導致清理為空操作；啟動失敗重試路徑也未清理上次殘留路由。

**影響版本**: 早期版本 - 2.4.9

**修復版本**: 2.4.9

**修復內容**:
1. 路由註冊時通過 `current_owner` ContextVar 自動追蹤 `owner → namespace` 歸屬關係
2. 新增 `unregister_all_by_owner(owner)`，停止/重啟時同時按 owner 清理，覆蓋細顆粒度命名空間
3. 新增 `_stop_adapter(platform)` 原語（"停止即清理"），將停止適配器與回收其註冊的資源綁定在一次調用裡，`restart()` 和啟動失敗重試均經此入口
4. 新增框架級 `adapter.restart(platform)` API，第三方模塊應調用此方法而非直接操作適配器實例

**修復日期**: 2026/06/12

**嚴重性**: 🔴 嚴重

**類型**: 適配器 / 路由

---

### [BUG-020] 子進程模式 `ep run <script>` 找不到腳本所在目錄的子包

**問題**: 使用 `ep r .\main.py` 非熱重載模式運行腳本時，如果腳本有相對導入（如 `from qg import ...`），會報 `No module named 'qg'` 錯誤。而 `--reload` 模式可以正常運行。

**原因**: 非熱重載模式直接調用 `runpy.run_path()` 執行腳本，該函數不會自動將腳本所在目錄加入 `sys.path`。而 `--reload` 模式通過 `subprocess.Popen` 子進程運行，子進程自動繼承當前工作目錄，`sys.path[0]` 即為腳本所在目錄，所以能正常工作。

**影響版本**: 2.5.0 - 2.5.2-dev.0

**修復版本**: 2.5.2-dev.0

**修復內容**: 在 `runpy.run_path()` 調用前，手動將腳本所在目錄插入 `sys.path[0]`。

**修復日期**: 2026/06/27

**嚴重性**: 🟡 中等

**類型**: CLI

---

### [BUG-021] SQL 查詢構建器拒絕合法通配符和列表達式

**問題**: `SQLiteQueryBuilder` 的 `_build_select_sql()` 對所有 SELECT 列調用 `_validate_identifier()`，該函數使用嚴格的白名單正則 `^[a-zA-Z_][a-zA-Z0-9_]*$`，導致合法 SQL 語法被誤判為不安全列名：

- `SELECT *` — `*` 是 SQL 標準通配符
- `SELECT COUNT(*)` — 聚合函數
- `SELECT users.name` — 限定列名
- `SELECT col AS alias` — 列別名

其中 `Select("*")` 被 Cron 等模塊使用，導致模塊 `on_load` 執行失敗，模塊無法加載。

**原因**: 2.4.6 版本增強了 SQL 注入防護，引入了 `_validate_identifier()` 白名單校驗。該校驗應用於所有列名，但未區分讀取端（SELECT/ORDER BY）和寫入端（INSERT/UPDATE）。SELECT 列允許複雜的 SQL 表達式，不應受簡單標識符白名單限制。

**影響版本**: 2.4.6 - 2.5.2-dev.1

**修復版本**: 2.5.2-dev.2

**修復內容**: 將 SELECT/ORDER BY 的列校驗從白名單模式改為黑名單模式：
1. 新增 `_validate_select_column()` 函數，僅拦截 SQL 注入危險字符（`;` `'` `"` `--` `/*` `*/` `\x00` 換行符）
2. 允許任意合法 SQL 列表達式（`*`、`table.*`、`table.column`、`COUNT(*)`、`col AS alias` 等）
3. INSERT/UPDATE 列名仍保持嚴格白名單校驗（僅允許簡單標識符）

**修復日期**: 2026/06/29

**嚴重性**: 🔴 嚴重

**類型**: 存儲

---

### [BUG-022] _resolve_account() 賬戶解析回歸（_accounts_data 未填充）

**問題**: 2.5.2 配置系統重構後，聲明了 `AccountConfigClass` 的多賬戶適配器在調用 `wait_reply`、`reply` 等需要發送消息的方法時，報錯 `ValueError("未聲明 AccountConfigClass，無法解析賬戶")`。即使適配器正確配置了多賬戶信息，賬戶解析仍然失敗。

**原因**: 2.5.2-dev.5 將 `_load_accounts()`（負責讀取配置 + 校驗 + 填充 `_accounts_data`）重構為 `_ensure_accounts_exist()`（僅生成配置模板），但 `_resolve_account()` 仍檢查 `self._accounts_data is None`。由於 `_ensure_accounts_exist()` 不再填充 `_accounts_data`，該屬性始終為 `None`，導致 `_resolve_account()` 提前返回 `(None, None)`，賬戶解析完全失效。

**根因鏈路**:
```
_load_accounts() 被刪除
  → __init__ 不再填充 _accounts_data
    → _accounts_data 恆為 None
      → _resolve_account() 檢查 _accounts_data is None → return (None, None)
        → 下游調用 _resolve_account 的地方（如 call_api）拿到 None
          → 觸發報錯
```

**影響版本**: 2.5.2-dev.5 - 2.5.2

**修復版本**: 2.5.3

**修復內容**: 在 `BaseAdapter.__init__` 中，`_ensure_accounts_exist()` 之後恢復 `_accounts_data` 的填充：
```python
if self.AccountConfigClass is not None:
    self._ensure_accounts_exist()
    self._accounts_data = self.accounts  # 恢復填充，數據源為實時讀取的 accounts 屬性
```
`_resolve_account()` 逻辑保持不变，完全向后兼容：
- 不聲明 `AccountConfigClass` 的適配器：`_accounts_data` 保持 `None` → 返回 `(None, None)`
- 聲明了 `AccountConfigClass` 的適配器：`_accounts_data` 被填充 → 正常解析
- 覆寫 `_load_accounts` 或手動設置 `_accounts_data` 的適配器：在 `super().__init__()` 後覆蓋，優先級最高

**修復日期**: 2026/07/07

**嚴重性**: 🔴 嚴重

**類型**: 適配器 / 配置系統

---

### [BUG-023] 修改賬戶配置後適配器緩存未刷新導致賬戶解析失敗

**問題**: 用戶通過 Dashboard 修改多賬戶適配器的賬戶配置（如填寫 token）後，適配器仍使用舊緩存，調用發送消息相關方法時報 `未找到可用賬戶 (account_id=default)`。必須重啟進程才能讓新配置生效。

**原因**: `_accounts_data` 僅在 `BaseAdapter.__init__` 時從配置存儲讀取一次，之後不再刷新。`AdapterManager._run_adapter()` 與 `restart()` 在調用 `adapter.start()` 前未重新讀取賬戶配置，導致緩存與實際配置脫節。

**影響版本**: 2.4.6 - 2.5.4

**修復版本**: 2.5.4

**修復內容**: 在 `AdapterManager._run_adapter()` 和 `restart()` 中，調用 `adapter.start()` 之前刷新 `adapter._accounts_data = adapter.accounts`，確保每次啟動時使用最新配置。

**修復日期**: 2026/07/09

**嚴重性**: 🔴 嚴重

**類型**: 適配器 / 配置系統

---

### [BUG-024] storage.set() 寫入大數字 ID 鍵時觸發 OOM Kill

**問題**: 調用 `storage.set()` 寫入包含大純數字段（如 QQ 群號 `871684833`）的嵌套鍵路徑時，進程被容器 OOM Kill（退出碼 -9），服務直接崩潰無法恢復。

**原因**: `_set_nested_value` 的遞歸實現中，嵌套鍵路徑裡的純數字段被 `isdigit()` 误判為列表索引，觸發 `current.extend([None] * (index - len(current) + 1))`，試圖分配數億元素的列表，瞬間耗盡內存。

**根因鏈路**:
```
鍵路徑包含純數字段（如群號 871684833）
  → isdigit() 误判為數組索引
    → extend([None] * (871684833 - len(current) + 1))
      → 試圖分配數億元素
        → 內存耗盡 → 容器 OOM Kill（退出碼 -9）
```

**影響版本**: 2.5.1 - 2.5.5

**修復版本**: 2.5.5

**修復內容**:
1. 預創建中間層時始終使用字典，不再根據下一段是否為數字猜測容器類型
2. 設置最終值時，僅當容器本身已是列表且索引小於 `STORAGE_MAX_LIST_INDEX`（10000）時才按索引處理，超大索引安全跳過
3. 將遞歸實現改為迭代實現，消除原代碼中潛在的無限遞歸風險
4. 新增 `STORAGE_MAX_LIST_INDEX` 常量到 `Core/constants.py`，集中管理索引安全上限

**修復日期**: 2026/07/10

**重現步驟**:
```python
# 寫入包含大數字段（如 QQ 群號）的嵌套鍵路徑即可觸發
await sdk.storage.aset("groups.871684833.name", "某群")
# → 進程內存瞬間飆升，被 OOM Kill
```

**回歸測試**: `tests/unit/test_unit_storage.py` 新增 4 個回歸用例
- `test_nested_key_numeric_segment_as_dict_key` — 精確復現 OOM 場景
- `test_nested_key_numeric_segment_multiple` — 多個連續數字段均作為字典鍵
- `test_nested_key_existing_list_index_set_within_limit` — 已有列表合理索引寫入
- `test_nested_key_list_index_safety_limit` — 超大索引安全限制驗證

**嚴重性**: 🔴 嚴重

**類型**: 存儲

---

### [BUG-025] on_config_update 回調未被核心路由

**問題**: `on_config_update(old, new)` 回調在基類（`BaseModule` / `BaseAdapter`）中已定義，但框架核心未將其與配置變更事件關聯。實際表現：通過配置管理面板改配置時可以觸發，而手動編輯 `config.toml` 或代碼調用 `setConfig()` 時不會觸發 `on_config_update`。

**原因**: `ConfigManager` 在配置變更時會發射 `config.set` / `config.updated` 生命週期事件，但缺少將這些事件轉發到各組件 `on_config_update` 方法的訂閱邏輯。

**根因鏈路**:
```
核心未訂閱 config.set / config.updated
  → 配置變更事件無轉發
    → on_config_update 未被調用
      → 手動編輯文件 / 代碼 setConfig 不觸發熱更新回調
```

**影響版本**: 全版本

**修復版本**: 2.6.2

**修復內容**: `ModuleManager` / `AdapterManager` 註冊 `config.set`（覆蓋代碼 `setConfig()` 路徑）與 `config.updated`（覆蓋手動編輯文件路徑）事件訂閱，按配置鍵前綴匹配後調用對應組件的 `on_config_update`，傳入類型安全的配置對象。同時修復 `_flush_config()` 寫入文件後未同步 `_config_mtime` 的問題，避免框架自身寫入被文件監聽任務誤判為外部修改而重複觸發 `config.updated`。

**兼容性說明**: 配置熱更新現由框架核心統一維護。此前由配置管理面板代為觸發的邏輯已移除，升級框架後需同步升級配置管理面板，否則會出現重複觸發（核心 + 面板各調一次）。`on_config_update` 方法簽名與語義保持不變，子類無需修改。

**修復日期**: 2026/07/23

**嚴重性**: 🟡 中等

**類型**: 配置系統

---

### [BUG-026] notice/request 事件 reply 目標推斷錯誤

**問題**: 在群通知事件（如成員加群 `group_member_increase`）中調用 `event.reply()`，消息被發送到觸發事件的用戶私聊，而非事件所在的群。好友通知事件同理，回覆目標可能錯亂。

**原因**: `infer_receive_type()` 將事件的 `detail_type` 直接當作會話類型返回。對於 message 事件這是正確的（`detail_type` 值 `private`/`group` 即會話類型），但 notice/request 事件的 `detail_type` 是語義子類型（如 `group_member_increase`、`friend_increase`），不是會話類型。後續的 `convert_to_send_type()` 和 `get_id_field()` 在映射表中找不到該值，回退到默認的 `"user"` / `"user_id"`，導致回覆目標錯亂。

**根因鏈路**:
```
notice 事件 detail_type="group_member_increase"
  → infer_receive_type() 直接返回 "group_member_increase"
    → convert_to_send_type("group_member_increase") 不在映射表 → 回退 "user"
    → get_id_field("group_member_increase") 不在映射表 → 回退 "user_id"
      → target_id = event["user_id"]  ← 新成員私聊（而非群）
```

**影響版本**: 全版本

**修復版本**: 2.7.0-dev.3

**修復內容**: `infer_receive_type()` 增加判斷——`detail_type` 只有在是已知會話類型（標準類型或自定義類型）時才直接返回；否則根據 ID 字段（`group_id` / `channel_id` / `user_id` 等）推斷正確的會話類型。

**回歸測試**: `tests/unit/test_unit_session_type.py` → `TestNoticeRequestTypeInference`（10 用例）

**修復日期**: 2026/07/29

**嚴重性**: 🟢 輕微

**類型**: 事件系統

---

### [BUG-027] 路由限流清理任務使用固定窗口導致長窗口限流規則失效

**問題**: 將路由限流配置為長窗口規則（如 `100/hour`、`{"requests": 100, "window": 3600}`）時，限流形同虛設——實際表現近似 `100/minute`（每小時可放過至約 6000 次請求），完全無法起到預期的小時級防護作用。

**原因**: `_apply_rate_limit` 解析得到每路由的實際 `window`（最高 3600 秒），per-request 檢查也確實使用該窗口；但後台清理任務 `_cleanup_expired_rate_limits` 卻用固定常量 `DEFAULT_RATE_LIMIT_WINDOW_SECS`（60 秒）作為**所有**路由的統一清理閾值。於是 `100/hour` 路由中早於 60 秒的時間戳被清理任務提前清除，小時窗口內永遠累積不到接近 100 條記錄，限流被嚴重削弱。

**根因鏈路**:
```
_apply_rate_limit 解析 window=3600（100/hour）
  → per-request 檢查按 3600s 保留時間戳（正確）
  → 但 _cleanup_expired_rate_limits 用固定 max_window=60s 清理
    → 60s 前的時間戳被全部清除
      → 小時窗口永遠只餘最近 1 分鐘的記錄
        → 100/hour 實際退化為 ~100/minute（放寬約 60 倍）
```

**影響版本**: 2.6.0-dev.0 - 2.7.0-dev.4

**修復版本**: 2.7.0-dev.5

**修復內容**: 新增 `_rate_limit_windows: dict[str, int]` 按 store key 記錄每路由實際窗口；`_apply_rate_limit` 首次創建條目時寫入窗口；`_cleanup_expired_rate_limits` 改為按各 key 自身窗口清理（缺失時回退默認值）；清理刪除條目與 `stop()` 時同步維護兩個字典。

**修復日期**: 2026/07/31

**回歸測試**: `tests/unit/test_unit_router.py` → `TestRateLimit::test_cleanup_respects_per_route_window`

**嚴重性**: 🔴 嚴重

**類型**: 路由

---

### [BUG-029] 配置監聽任務廣播半成品 TOML 並靜默吞掉異常

**問題**: 用戶手動編輯 `config.toml` 保存到一半（產生瞬時的語法錯誤）時，配置監聽後台線程會檢測到 mtime 變化、重載配置，但加載失敗後仍以空配置 `{}` 發射 `config.updated` 事件，導致適配器/模塊的 `on_config_update` 收到空配置、誤以為所有配置項被清空而回退默認值。此外監聽循環用 `except Exception: pass` 靜默吞掉所有異常，watcher 故障無從排查。

**原因**: 兩個缺陷疊加：
1. `_load_config` 在 TOML 語法錯誤/權限錯誤時把 `self._cache` 擦寫為 `{}`，但後台監聽線程 `_watch_loop` 與緩存超時路徑 `_check_cache_validity` 都在調用 `_load_config()` 後**無條件**執行 `_emit_config_updated()`，把"加載失敗產生的空緩存"當作真實變更廣播。
2. `_watch_loop` 的 `except Exception` 改為以 warning 級別記錄（新增 i18n 鍵 `core.config.watcher_error`，五語言同步）

**根因鏈路**:
```
用戶保存到一半 → TOML 語法錯誤
  → _load_config() 擦寫 _cache = {}
    → _watch_loop 無條件 _emit_config_updated(new_config={})
      → 適配器/模塊 on_config_update 收到空配置
        → 誤判配置被清空，回退默認值
```

**影響版本**: 2.6.2-dev.1 - 2.7.0-dev.4

**修復版本**: 2.7.0-dev.5

**修復內容**:
1. `_load_config` 改為返回 `bool`；TOML 語法錯誤/權限/其他錯誤時**保留上次有效緩存**（不再擦寫為 `{}`），僅記錄診斷日誌並返回 `False`
2. `_watch_loop` 與 `_check_cache_validity` 僅在 `_load_config()` 返回 `True` 時才發射 `config.updated`
3. `_watch_loop` 的 `except Exception` 改為以 warning 級別記錄（新增 i18n 鍵 `core.config.watcher_error`，五語言同步）

**修復日期**: 2026/07/31

**回歸測試**: `tests/unit/test_unit_config.py` → `test_malformed_toml_preserves_last_valid_cache`、`test_permission_denied_logs_clear_message`（更新為驗證保留緩存 + 返回 False）

**嚴重性**: 🟡 中等

**類型**: 配置系統

---

### [BUG-030] 配置 watcher 競態導致 setConfig 延遲寫入靜默丟數據

**問題**: 多個用戶報告使用 `config.setConfig(key, value)`（默認 `immediate=False`）後，自己的模塊配置未寫入 `config.toml`，而其它模塊的配置正常。設置 `immediate=True`（強制刷盤）可規避。表現為：運行期寫入的配置在下次重啟後丟失，啟動期模板生成的配置保留。

**原因**: 兩個疊加缺陷：
1. **邏輯缺陷**：`_check_file_change()` 返回 `True` 時無條件 `_dirty_keys.clear()` 丟棄所有待寫鍵。但 `_check_file_change()` 僅用 `!=` 對比 mtime，框架自身的 `_flush_config` 寫盤也會改變 mtime——雖然 `_flush_config` 在寫盤後更新 `_config_mtime`，但 watcher 線程在文件寫入與 mtime 賦值之間（以及粗粒度文件系統上）仍可能觀測到 mtime 差值，誤判為"外部修改"並清空全部待寫鍵。
2. **線程缺陷**：`_watch_loop` 操作 `_write_timer`/`_dirty_keys` 時未持有 `_lock`，與 `setConfig`（持鎖寫 `_dirty_keys`）、`_schedule_write`（持鎖寫 `_write_timer`）存在數據競爭。

**根因鏈路**:
```
模塊A setConfig(immediate=True) → flush 寫盤，mtime 變化
  → 用戶模塊 setConfig(immediate=False) → 進入 _dirty_keys，5s 後刷盤
    → watcher 輪詢，_check_file_change 觀測到先前自身寫入的 mtime 差值
      → _dirty_keys.clear() → 用戶模塊的待寫鍵被靜默丟棄
        → 重啟後配置缺失
```

**影響版本**: 2.6.0 - 2.7.0

**修復版本**: 2.7.1

**修復內容**:
1. 新增 `_last_self_write_mtime` 字段，`_flush_config` 寫盤後同步記錄；`_check_file_change` 在 mtime 變化時先對比該值，匹配則判定為自身寫入返回 `False`
2. `_watch_loop` 整段持 `_lock`；真正外部修改時保留 `_dirty_keys`（merge 語義），下次 flush 與外部內容合併（臟鍵優先），不再 `clear()`
3. `getConfig`/`_check_cache_validity` 路徑不受影響（其 reload 本就不清臟鍵）

**修復日期**: 2026/08/06

**回歸測試**: `tests/unit/test_unit_config.py` → `test_self_write_not_detected_as_external`、`test_external_change_preserves_dirty_keys`、`test_flush_merges_dirty_with_external`

**嚴重性**: 🔴 嚴重

**類型**: 配置系統

---

### [BUG-032] 配置延遲刷盤期間「寫後立讀」讀到舊值

**問題**: `config.setConfig()`（默認 `immediate=False` 延遲約 5 秒刷盤）寫入點分鍵後，立即讀取其**父級/祖先節點**（如 `set_erispulse_section("scope.actions.MyModule", {...})` 後調用 `get_erispulse_config()`）返回的是舊值，寫入的子鍵"消失"，直到刷盤後才可見。作用域配置熱更新等"寫-讀-寫"場景受影響（2.8.0 測試插件 `/t_section` 用例暴露）。

**原因**: `setConfig` 將點分鍵以**扁平形式**存入待寫隊列 `_dirty_keys`，僅 `getConfig` 的**精確鍵查詢**命中待寫隊列；樹形路徑查詢（`getConfig("ErisPulse.scope")`）只走緩存樹，不加載待寫值——延遲刷盤（`_flush_config` 才將臟鍵合併進緩存並清隊列）期間形成讀-你-寫斷層。

**影響版本**: 2.6.0 - 2.8.0-dev.1

**修復版本**: 2.8.0-dev.1

**修復內容**: `getConfig` 引入待寫加載語義——① 精確命中待寫鍵直接返回（原有行為不變）；② 待寫鍵是查詢鍵的祖先 → 取最長待寫祖先，在其值子樹內解析剩餘路徑；③ 待寫鍵是查詢鍵的後代 → 構建加載子樹（`_dirty_overlay`）與緩存子樹深合併（`_deep_merge`，override 优先，不修改原緩存對象）。無待寫鍵時走原快路徑，零額外開銷。

**修復日期**: 2026/09/04

**回歸測試**: `tests/unit/test_unit_config.py` → `test_get_config_overlays_dirty_descendant`、`test_get_config_overlay_merges_with_cache_siblings`、`test_get_config_overlay_new_branch`、`test_get_config_dirty_ancestor_query`、`test_get_config_dirty_exact_key_still_wins`

**嚴重性**: 🟡 中等

**類型**: 配置系統

---

### [BUG-033] wait_reply 挂起的回覆被高優先級處理器餓死

**問題**: 模塊調用 `wait_reply()` 等待用戶回覆期間，若該回覆消息被更高優先級的事件處理器認領（`mark_processed()`），命令分發器在入口看到 `_processed` 標記後直接返回，排在分發器末尾的回覆匹配邏輯永遠執行不到——等待方收不到回覆，只能干等到超時返回 `None`。典型觸發場景：使用了高優先級消息處理器（記錄/審計/拦截類）的機器人，所有對話式交互隨機性失效。

**原因**: 回覆匹配 `_check_pending_reply` 掛在 `_handle_message` 末尾（命令未匹配時才執行），而 `_processed` 檢查在其之前——認領檢查與回覆命中判定的順序顛倒。交互等待是框架級的會話延續機制而非競爭處理器，不應受其他處理器的認領影響。

**影響版本**: 2.2.0-dev.0 - 2.8.0-dev.1

**修復版本**: 2.8.0-dev.2

**修復內容**: 回覆命中判定提前至 `_handle_message` 入口（`_processed` 檢查之前、僅 message 事件）：先嘗試完成掛起的對話，命中後事件被標記已處理、下方檢查自然短路；未命中則繼續原有命令匹配流程。同時判定鏈委託新的交互會話管理器（`Core/Event/interaction.py`），順帶獲得按歸屬取消與權限復查能力。

**修復日期**: 2026/09/08

**回歸測試**: `tests/unit/test_unit_interaction.py`（`TestRegisterResolve` 命中/未命中/認領標記）、`tests/unit/test_unit_event.py`（wait_reply 全鏈路）

**嚴重性**: 🟡 中等

**類型**: 事件系統 / 命令系統

---

### [BUG-034] 作用域 persist=False 運行時綁定被任意後續配置寫入靜默沖掉

**問題**: `scope.set_module(..., persist=False)` 等運行時寫入僅修改內存 `self._data`；但 scope 訂閱了 `config.set` / `config.updated` 事件，任意一處代碼寫配置（如某模塊加載時寫自己的預設配置）都會觸發 scope 從配置文件整體重建配置樹，此前所有運行時綁定靜默丟失（判定回退為預設放行），且無任何日誌提示。依賴運行時綁定的場景（Dashboard"僅運行時"開關、模塊運行期動態禁用）在無關模塊寫配置後行為回退。

**原因**: 根因鏈路：`scope.set/delete(persist=False)` 僅寫內存（`Core/scope.py`）→ 任意 `setConfig` 觸發 `config.set` 事件 → `_on_config_updated` 無條件 `_load_config()` → `_apply_tree()` 以 `self._data = {...}` 整體替換 → 不在配置文件中的運行時綁定被丟棄。

**影響版本**: 2.8.0-dev.1 - 2.8.0-dev.2  
**修復版本**: 2.8.0-dev.2  
**修復內容**: 引入運行時覆蓋層 `_runtime_overrides`（含刪除哨兵）：`persist=False` 寫/刪記錄進覆蓋層，`_apply_tree()` 重建持久層後按寫入順序重放，運行時規則在任意配置寫入後保持有效；`persist=True` 寫/刪清除對應覆蓋記錄（用戶持久化語義优先）；`config.set` 按事件 key 精確過濾、`config.updated` 對比新舊 scope 節，僅 scope 實際變化時才重建（附帶避免無關寫入沖刷判定 LRU 缓存）；新增 `unregister_by_owner()` 供模塊卸載時隨調用方兜底清理。`Core.Event.overrides` 的 persist=False 運行時覆寫存在同類問題，同步以覆蓋層架構修復。  
**修復日期**: 2026/09/09

**複現步驟**: ① `scope.set_module("testplat", blocked=["TestB"], persist=False)` → 判定 False；② 任意模塊執行 `config.setConfig("HelpModule", {...})` → 觸發 scope 重建；③ `scope.is_allowed("testplat", None, "TestB")` 返回 True（預期仍為 False）。  
**關聯**: Issue #432  
**回歸測試**: `tests/unit/test_unit_scope.py::TestRuntimeOverrideSurvival`（無關寫入存活/樹重建重放/刪除哨兵/持久化清除/精確失效/owner 清理）

**嚴重性**: 🟡 中等  
**類型**: 配置系統 / 運行時

---

### [BUG-035] 配置面板 select 選項與字典字段渲染為 [object Object]

**問題**: WebUI 配置面板中，select 字段的選項下拉顯示 `[object Object]`（如動態生成的配色風格選項）；未聲明控件類型的 dict 字段（如 `stalker_mode`、`knowledge_base` 等嵌套配置段）在文本框中顯示 `[object Object]`，無法正常查看與編輯。

**原因**: 兩處獨立缺陷：① 框架 i18n 解析器 `_resolve_i18n_text` 僅還原帶 `i18n` 鍵的字典，選項標籤為僅含 `default` 的字典（無 i18n 鍵的動態文本）時原樣透傳，前端 `esc(label)` 字符串強轉得到 `[object Object]`；② Dashboard 渲染分支只對 array 類型做 JSON textarea，dict 值落入純文本輸入分支被 `String()` 強轉。此外模塊若將 `_schema_meta` 誤聲明為普通 dataclass 字段（缺 `ClassVar` 注解），會作為配置字段進入 schema 加劇混亂。

**影響版本**: 2.7.0 - 2.8.0-dev.2  
**修復版本**: 2.8.0-dev.2  
**修復內容**: ① `_resolve_i18n_text` 支持僅含 `default` 的字典還原為文本；② 框架 schema/模板/預設值/填充/校驗五處一律排除下劃線前綴字段（誤聲明無害化）；③ Dashboard select 選項 label 對象兜底解析（`default` 优先）、dict/table 字段渲染為 JSON textarea（保存路徑按 `tp=object` JSON.parse 回寫，完整往返）。  
**修復日期**: 2026/09/09

**回歸測試**: `tests/unit/test_unit_config.py::TestResolveI18nDefaultOnlyDict`、`TestSchemaUnderscoreFieldExclusion`

**嚴重性**: 🟡 中等  
**類型**: 配置系統

---

### [BUG-036] 多實例共享配置目錄時配置寫入偶發失敗（ENOENT）

**問題**: Docker 部署場景下（多容器掛載同一宿主機配置目錄），日誌偶發連續兩條 `Failed to write configuration file ... [Errno 2] No such file or directory: '...config.toml.tmp' -> '...config.toml'`。該次配置寫入被丟棄（舊配置完整保留，未觀察到配置丟失），功能不受影響，但告警反覆出現干擾排查，且待寫入的配置項需等待下次寫入才能落盤。

**原因**: 根因鏈路：`_flush_config` / `setConfigTemplate` 使用**固定名**臨時文件 `config.toml.tmp` 承載新內容，`write()` 後不 `fsync` 直接 `rename()`。兩個 ErisPulse 實例共享同一配置目錄時，B 實例 `open("w")` 可能 **truncate** A 實例正在寫的臨時文件 → A rename 時目標已被 B 取走或內容被截斷，報 ENOENT（即用戶日誌中的連續兩條錯誤）。已報告案例中僅表現為寫入失敗告警（舊配置保留）；若交錯時序更極端，rename 可能輸出空/半截的 `config.toml`（屬潛在風險，尚未在真實環境爆發）。單實例場景下 ext4 延遲分配同樣存在「rename 元數據先於數據塊落盤」的崩潰窗口（SIGKILL / 斷電）。`_file_lock` 為進程內 `threading.RLock`，對跨進程/跨容器寫入無約束。

**影響版本**: 2.2.0-dev.0 - 2.8.0  
**修復版本**: 2.8.1  
**修復內容**: 配置寫入統一收斂到 `_atomic_write_text()`：同目錄 `mkstemp` 生成進程唯一臨時文件（消除固定名爭搶，多實例下退化為 last-writer-wins，不再 ENOENT）→ 寫畢 `flush + fsync` 強制數據落盤（消除「rename 已生效、數據未落盤」窗口）→ `os.replace` 原子替換目標（POSIX/Windows 均原子，任一時刻磁盤上要么完整舊內容、要么完整新內容）；POSIX 下額外 fsync 配置目錄。`_flush_config`、`setConfigTemplate`、根目錄配置遷移三處寫入點全部切換；異常路徑清理邏輯隨唯一臨時文件名重構。新增**多實例檢測**：啟動時 advisory lock（POSIX `flock` / Windows `msvcrt.locking`）獨占持有配置目錄鎖文件 `.erispulse_config.lock`，被占用即輸出 i18n 告警（不阻塞啟動），鎖由 OS 在進程退出時自動釋放、無幽靈鎖。  
**修復日期**: 2026/09/13

**複現步驟**: ① 兩個容器掛載同一宿主機 `config/` 目錄並同時運行 ErisPulse；② 任一實例觸發配置寫入（如模塊註冊預設配置）；③ 觀察日誌出現 ENOENT 寫失敗告警，本次寫入被丟棄（舊配置保留）。  
**關聯**: 用戶報告（1Panel 容器 ×2）  
**回歸測試**: `tests/unit/test_unit_config_atomic_write.py`（內容完整寫入/無臨時文件殘留/寫失敗保原文件/雙實例並發寫入文件始終合法/鎖文件創建/多實例告警/遷移原子寫入）

**嚴重性**: 🟢 輕微  
**類型**: 配置系統

---

### [BUG-037] 空格子命令名註冊後永遠無法被觸發

**問題**: 以空格分隔的多 token 命令名註冊子命令（如 `@command("admin add")`）後，命令可正常註冊並出現在幫助列表中，但用戶發送 `/admin add` 時機器人永遠無回應——輸入被父 token 命令匹配為 `admin` + 參數 `["add"]`；若父 token 也未註冊則完全無回應。僅當使用點分命名（`admin.reload`，整體為單 token）時可規避。

**原因**: 根因鏈路：`CommandHandler.__call__` 將任意命令名（含空格形式）原樣存入平鋪的 `self.commands` 字典 → 分發階段 `_try_execute_command` 僅取消息首 token 匹配（`cmd_name = parts[0]`）→ 多 token 命令名作為字典鍵永遠查不到。註冊與匹配兩階段對命令名的空間假設不一致，且無任何註冊期告警（靜默失效）。

**影響版本**: 引入命令系統起 - 2.8.0  
**修復版本**: 2.8.1  
**修復內容**: 匹配層改為**最長前綴匹配**：從最長候選（`" ".join(parts[:n])`，n 上限為已註冊命令名/別名的最大 token 數緩存 `_max_name_tokens`）逐級降級嘗試，命中即以剩余 token 為參數執行，下游作用域/ACL/覆寫/master/權限鏈對命令全名自然生效。配套語義：父子並存時未註冊的子命令輸入回落父命令（歷史行為不變）；子命令未聲明 `permission` 時沿父鏈繼承最近聲明權限的祖先命令（保護父命令即保護其下全部子命令）；僅註冊單 token 命令時首輪即命中，分發開銷與原先一致。`unregister` / `unregister_by_owner` / 全量清理同步維護 token 數緩存。  
**修復日期**: 2026/09/13

**複現步驟**: ① 模塊內 `@command("admin add")` 註冊；② 發送 `/admin add x`；③ 修復前無回應（或被同時註冊的 `/admin` 以參數形式接住），修復後 `admin add` 觸發且 `get_command_args()` 為 `["x"]`。  
**回歸測試**: `tests/unit/test_unit_command_subcommand.py`（最長前綴匹配/僅子命令觸發/三級嵌套/大小寫敏感兩模式/單與多 token 別名/事件載荷全名/生命週期鉤子全名/權限繼承六例/ACL glob 全名/master/註銷回落與緩存重算）

**嚴重性**: 🟡 中等  
**類型**: 事件系統

---

### [BUG-038] persist=False 運行時綁定被持久化寫入順帶落盤，模塊卸載後從磁盤"復活"

**問題**: 以 `scope.set(path, value, persist=False)` 寫入的運行時綁定（文檔承諾不落盤、進程重啟即失效、模塊卸載時清理）會隨任意一次無關的 `persist=True` 寫入（預設值，如模塊 `set_module` / WebUI 保存配置）被差量寫入用戶 `config.toml`；此後即使模塊卸載註銷了運行時綁定，下次配置重載時該綁定仍從磁盤"復活"繼續生效、進程重啟後依然存在——與"運行時綁定不落盤"的語義契約相反，且極難排查。

**原因**: 根因鏈路：`ScopeManager.set()` 先把值寫入內存配置樹 `_data`（運行時綁定同樣直接寫入 `_data`）→ 持久化分支對**整棵 `_data`** 做深拷貝快照提交給 `update_erispulse_config` 差量落盤 → 快照中混入了 `persist=False` 綁定的值。`delete(persist=True)` 同源：把 `_data` 的活引用（`parent` 節點）交給延遲寫臟隊列，延遲刷盤期間對該節點下兄弟鍵的運行時修改會被一並落盤，且活引用在臟隊列滯留期間存在跨寫污染窗口。

**影響版本**: 2.8.0-dev.2 - 2.9.0-dev.0  
**修復版本**: 2.9.0-dev.2  
**修復內容**: 引入持久化基線 `_persisted_tree`（配置樹重建時以磁盤加載、校驗後的樹刷新）作為磁盤真相鏡像：`set(persist=True)` 只在基線上應用本次變更後提交差量，運行時綁定永不進入持久化內容；"寫後立讀"改用內存最終態快照直接恢復，不再經 `_apply_tree` 重建以免污染基線。`delete(persist=True)` 同口徑：在基線上應用刪除並把基線子樹的深拷貝交給持久化層；`set_action` 整體替換語義先按同口徑刪除再寫入，舊規則鍵不殘留在持久化內容中。  
**修復日期**: 2026/09/27

**複現步驟**: ① 模塊內執行 `scope.set("bots.p.debug_mode", {"blocked": ["X"]}, persist=False)`；② 觸發任意持久化寫入（如另一模塊調用 `set_module`）；③ 打開 `config/config.toml`，可見 `debug_mode` 已被寫入（修復前）；④ 卸載該模塊（運行時綁定被註銷）後觸發配置重載，`scope.get("bots.p.debug_mode")` 仍返回綁定值。  
**回歸測試**: `tests/unit/test_unit_scope.py::TestPersistBaseline`（運行時綁定不隨無關持久化寫入落盤 / 卸載註銷後配置重載不復活 / delete 提交基線子樹不帶運行時兄弟鍵 / set_action 替換不留殘留鍵 / cache_size 配置生效）

**嚴重性**: 🔴 严重  
**類型**: 配置系統

---

### [BUG-039] 整節寫與點分寫並存時讀寫不一致（點分覆寫丟失）

**問題**: 延遲刷盤窗口內，同節並存整節寫（`setConfig("Mod", {...})`，如 `BaseModule.cfg` 寫回）與點分寫（`setConfig("Mod.key", v)`，如配置熱更 / 測試工具覆寫）時有兩個變體：變體 A（讀路徑）——`getConfig("Mod")` 整節讀取返回舊整節待寫快照，看不到更晚的點分覆寫（點分讀取路徑正常）；變體 B（寫路徑，更重）——點分寫在前、整節寫在後（測試工具注入覆寫 → 模塊 `self.cfg = ...` 寫回的常見時序）時，flush 按插入序應用臟鍵，整節寫整體替換該節，**點分覆寫在磁盤上永久丟失**。生產環境"配置熱更 + 模塊運行時寫回"組合即可觸發，與測試環境無關（ErisPulse-DailyCard 測試反饋暴露）。

**原因**: `getConfig` 第①段（精確命中 `_dirty_keys`）提前 `return self._dirty_keys[key]`，完全繞過第④段 `_dirty_overlay` 後代疊加；`_flush_config` 按 `_dirty_keys` 插入序應用臟鍵，整節/祖先先、點分/後代後，穩定排序保持同深度寫入時序。另：第①段返回臟隊列**原對象引用**，調用方原地修改返回 dict 會直接改動待落盤狀態。

**影響版本**: 2.6.0 - 2.9.0-dev.2  
**修復版本**: 2.9.0-dev.2  
**修復內容**: 脏窗口內統一為**特異性优先**語義——點分（更具體）待寫值优先於整節（較寬）待寫值，讀路徑與落盤路徑同口徑：① `getConfig` 精確命中待寫鍵後仍疊加 `_dirty_overlay` 後代待寫值（非 dict 值返回疊加子樹，與③+④標量邊角同口徑）；② `_flush_config` 脏鍵按路徑深度排序應用（整節/祖先先、點分/後代後，穩定排序保持同深度寫入時序）。代價：同一臟窗口內（約 5 秒）整節寫回無法覆蓋仍掛起的點分寫——讀路徑修復後讀-改-寫自然攜帶點分值，實際影響面極小。③ 涉及待寫值的 `getConfig` 返回（精確命中 / 祖先子樹 / 疊加合併）改為 `copy.deepcopy` 隔離拷貝，不再泄漏臟隊列內部引用；無臟鍵快路徑與純緩存讀行為不變。  
**修復日期**: 2026/09/28

**複現步驟**: ① `setConfig("FB.y", 1)`；② `setConfig("FB", {"z": 2})`；③ `force_save()`——修復前磁盤只剩 `[FB] z = 2`（y 丟失），修復後 `{"y": 1, "z": 2}`；變體 A：步驟①②後不落盤直接 `getConfig("FB")`——修復前不含 `y`，修復後可見。  
**回歸測試**: `tests/unit/test_unit_config.py::TestSectionAndDottedDirtyConsistency`（變體 A 兩種插入序 / 變體 B 落盤與順序無關 / 三層混合存活 / 隔離拷貝 / 祖先子樹隔離）

**嚴重性**: 🟡 中等  
**類型**: 配置系統

---

### [BUG-040] 平台切段消息的命令尾部參數靜默丟失

**問題**: 平台把一條消息切成多個 text 段（如 `/kick` 與參數之間夾著 mention 段、或輸入法分段）時，命令分發只取第一個 text 段做匹配——`/艾特 @xxx 123` 解析為無參數的 `艾特`，聲明了 `args=` 的命令直接報"參數缺失"，且無任何留痕。  
**原因**: `command.py` 的文本提取循環取到首個 `type=="text"` 段後 `break`，其餘段（含全部非文本段）被丟棄。  
**影響版本**: 2.6.0（命令分發引入）- 2.10.0  
**修復版本**: 2.10.1-dev.0  
**修復內容**: 命令文本改為按段順序收集全部 text 段空格拼接；mention/圖片夾層不再導致命令整體無法解析；同步补齐畸形段容錯（`message` 為 None/字符串/非 dict 段不再擊穿分發器）。  
**回歸測試**: tests/unit/test_unit_command_multiseg.py  
**嚴重性**: 🟡 中等  
**類型**: 事件系統

---

### [BUG-041] 被拒絕命令經 alt_message 整鏈重跑：重複回覆與權限函數副作用雙觸發

**問題**: 适配器的 `alt_message` 與消息段文本不一致時（如 alt 含 @文本前綴），命中命令被 scope/ACL/master/permission 拒絕後，分發器用 alt_message 把整條鏈重跑一遍——用戶收到兩條"權限不足"回覆，自定義權限函數（常帶查庫/計數副作用）被調用兩次。  
**原因**: 拒絕路徑 `return False` 與"未命中命令"共用同一返回值，分發器據此認為可嘗試 alt 兜底；而事件在拒絕前已被認領，重跑僅多執行了回覆與權限判定。  
**影響版本**: 2.9.0（治理/權限鏈成形）- 2.10.0  
**修復版本**: 2.10.1-dev.0  
**修復內容**: 文本處理改三態契約（unmatched/consumed/rejected）——命中註冊命令後（無論拒絕與否）不再 alt 回退；僅未命中任何命令時保持 alt 兜底。  
**回歸測試**: tests/unit/test_unit_command_multiseg.py::test_denied_command_not_rerun_via_alt  
**嚴重性**: 🟡 中等  
**類型**: 事件系統

---

### [BUG-042] 命令處理器內註冊的 wait_reply 被同一條觸發消息立即消費

**問題**: 命令執行體內調用 `wait_reply` / 註冊交互等待時，等待被同一條命令消息立即命中——交互流首問被跳過，"用戶回覆"實為命令文本本身（答非所問/數據污染）。  
**原因**: `_handle_message` 在方法開頭與結尾各調用一次 `interaction.resolve`，命令執行後結尾的二次 resolve 會命中執行期間新註冊的等待；cmdpass 關閉時 alt 缺失場景判定為空串直接放行，加重了該問題。  
**影響版本**: 2.8.0（交互會話系統引入）- 2.10.0  
**修復版本**: 2.10.1-dev.0  
**修復內容**: 分發鏈收斂為單次 `interaction.resolve`（方法開頭處），刪除結尾二次調用；等待統一由下一條消息消費。  
**回歸測試**: tests/unit/test_unit_command_multiseg.py::test_wait_reply_not_consumed_by_command_trigger  
**嚴重性**: 🟡 中等  
**類型**: 事件系統

---

### [BUG-043] select() 同鍵多路等待後者靜默取消前者

**問題**: `event.select()` 的多條期望推導出同一會話鍵（同 user 不同 pattern、多條 session 期望等）時，後註冊路把先註冊路以"衝突"取消，select 直接拋 `InteractionCancelled` 而非文檔承諾的超時返回 `(None, None)`。  
**原因**: 每路獨立調用 `interaction.register`，其互斥語義對同鍵舊等待發 `REASON_CONFLICT` 取消；註釋聲稱"同 user 多路因事件副本獨立互不衝突"不成立——副本只改 user_id，同 user 多路的鍵完全相同。  
**影響版本**: 2.9.0（select 引入）- 2.10.0  
**修復版本**: 2.10.1-dev.0  
**修復內容**: select 改為聚合等待——全部期望合併為自定義 matcher 的單條目（按鍵集合登記、共享同一 future），任一路命中即返回對應下標；同鍵多路天然共存。  
**回歸測試**: tests/unit/test_unit_command_multiseg.py::test_select_same_user_multi_branch  
**嚴重性**: 🟡 中等  
**類型**: 事件系統

---

### [BUG-044] BaseConverter.at() 產出 OB11 遺留 "at" 段，全框架 mention 判定不識別

**問題**: 适配器用 `BaseConverter.at()` 組裝入站事件時，`must_at_bot` / `has_mention()` / `on_at_message` 全部失明——@機器人命令在群里靜默失效。  
**原因**: `at()` 產出 `{"type": "at"}`（OB11 形態），而框架全部 mention 判定與構建側（MessageBuilder/發送修飾器）均為 OB12 的 `"mention"`，雙軌並存且無任何告警。  
**影響版本**: 引入版本不早於 2.5.0 - 2.10.0  
**修復版本**: 2.10.1-dev.0  
**修復內容**: `at()` 改產 `{"type": "mention", "data": {"user_id": ...}}`（方法名保留別名，新增 `mention` 別名）。  
**回歸測試**: tests/unit/test_unit_command_multiseg.py::test_converter_at_produces_mention  
**嚴重性**: 🟡 中等  
**類型**: 适配器

---

### [BUG-045] 無 alt_message 的适配器上交互原語永久超時、命令穿透失效

**問題**: 适配器只填 message 段不填 `alt_message` 時：`confirm` / `choose` / `collect` 對用戶明文回覆（如"是"）永久等待；等待期間的已註冊命令永遠無法穿透執行；`Event.get_text()` 返回空串導致腳手架示例靜默失效。  
**原因**: 上述路徑全部直取 `alt_message` 字符串、無消息段回退——框架"alt_message 為适配器可選字段"的契約下，僅段填充是合法形態。  
**影響版本**: 各交互原語引入版本 - 2.10.0  
**修復版本**: 2.10.1-dev.0  
**修復內容**: 統一走 `alt_message` 优先 + text 段回退的 `extract_text` 口徑（交互原語五處取值/校驗點、cmdpass 判定、`Event.get_text()/get_message_text()`）。  
**回歸測試**: tests/unit/test_unit_command_multiseg.py  
**嚴重性**: 🟡 中等  
**類型**: 事件系統

---

### [BUG-046] 聲明式配置模板的嵌套子表頭漂移為頂層表

**問題**: 嵌套 dataclass 聲明的配置（ConfigClass 內嵌 dataclass 字段）首次生成配置模板時，子表頭 `[Nested]` 落在文件頂層而非組件節內——适配器讀 `cfg.嵌套字段` 拿不到值；`config.full.example` 中同樣錯位。  
**原因**: 模板生成器對嵌套 dataclass 渲染相對表頭（`[Nested]`），而 TOML 表頭語義是從根算起的絕對路徑；`setConfigTemplate` 舊實現把解析後的表對象搬進組件節、`full.example` 直接文本拼裝，兩條路徑都未把相對表頭重錨到組件路徑下。  
**影響版本**: 2.10.0 - 2.10.1（嵌套 dataclass 模板渲染隨該版本引入）  
**修復版本**: 2.10.2  
**修復內容**: `setConfigTemplate` 按模板解析出的子表路徑集合精確重錨表頭（`[Nested]` → `[組件名.Nested]`）；`config.full.example` 生成側改傳 `_prefix` 直接產出絕對表頭。  
**回歸測試**: tests/unit/test_unit_config.py::TestTomlclassEngineMigration::test_template_write_idempotent_and_nested_anchored  
**嚴重性**: 🟡 中等  
**類型**: 配置系統 / 适配器

---

### [BUG-047] 服務目錄全量枚舉漏掉懶加載模塊

**問題**: `sdk.module.services()` 全量目錄對未實例化（懶加載）模塊一律跳過——模塊聲明了 `meta.services` 也不出現在目錄中，以目錄為發現入口的消費方（AI 智能體、help 模塊等）無法發現其服務；單模塊精確查詢 `services("Name")` 與拓撲 `get_topology()` 不受影響。  
**原因**: `ModuleManager.services()` 全量枚舉分支對無契約緩存（未加載）的模塊在**現場解析契約之後**仍無條件 `continue`——本意是跳過"未聲明服務的模塊"，實際把未加載模塊整體跳過了；已加載模塊因加載時寫入契約緩存不受影響。  
**影響版本**: 2.9.0 - 2.10.1（模塊 RPC 與服務目錄隨 2.9.0 引入）  
**修復版本**: 2.10.2  
**修復內容**: 刪除無條件跳過，統一由"解析結果為空才跳過"裁決；未加載模塊現場解析 `get_meta().services`（與 `module.call()` 白名單同口徑），聲明了服務的照常進入目錄。  
**回歸測試**: tests/unit/test_unit_module_rpc.py::TestServicesDirectory::test_lazy_declared_module_in_full_directory  
**嚴重性**: 🟡 中等  
**類型**: 加載系統

---

### [BUG-048] 會話收件箱查詢 API 丟失消息歸因（sender 與事件元數據）

**問題**: 收件箱所有查詢接口（`get()` / `get_by_trace()` / `event.history()`）返回的記錄只有 `role/text/ts/event_id`——存儲層已存在的 `sender` 列被查詢層丟棄，群聊回放時不同成員的消息在 API 層不可區分（AI 把成員 B 誤認為上一輪對話者 A）；入站記錄同時不歸檔事件時刻的昵稱等元數據，事後反查拿到的是"現在的昵稱"而非"當時的昵稱"。  
**原因**: 2.8.0 加 `sender` 列時的註釋即寫明用於"回放時還原消息來源"，但 Select 與返回構造均未攜帶（實現疏漏）；元數據歸檔則從未設計——`append()` 無 meta 通道，表結構無對應列。  
**影響版本**: 2.8.0 - 2.11.0（sender 列隨 2.8.0 引入）  
**修復版本**: 2.11.1-dev.0  
**修復內容**: 新增 `meta` 列（白名單契約：入站 nickname/self_id/sub_type/message_id，出站發送上下文與 module；舊表自動遷移，後端不支持 ALTER 時靜默回退 `{}`）；`append()` 增加 `meta` 参数貫穿內存緩衝與批量落盤；`get` / `recent` / `get_by_trace` / `event.history` 統一返回 `sender` + `meta`（JSON 損壞回退 `{}`）。  
**關聯**: #467（同批 #468 / #469 / #470）  
**回歸測試**: tests/unit/test_unit_transcript_attribution.py::TestSenderMetaReadback / TestMetaMigration  
**嚴重性**: 🟡 中等  
**類型**: 會話收件箱 / 存儲系統

---

### [BUG-049] 入站 bot 自發消息回聲被記為 user，污染收件箱歸因

**問題**: 開啟消息回顯的平台/協議端（OneBot v11 `report-self-message`、Telegram outgoing 等）把 bot 自己發的消息以 message 事件上報時，收件箱一律記 `role="user"`——機器人自發言與真實用戶輸入不可區分，下游模塊把 bot 自發言當成用戶輸入處理（AI 據此回應"用戶"說過的話），role 統計失真。  
**原因**: 入站自動記錄點（`Core/adapter.py`）對所有 `event_type == "message"` 無條件記 `role="user"`，未消費 `self` 字段做 bot 回聲判定——而緊隨其後的 bot 自動發現邏輯已在消費同一字段（記錄時刻可用，記錄邏輯漏用）。  
**影響版本**: 2.8.0 - 2.11.0（收件箱自動記錄隨 2.8.0 引入）  
**修復版本**: 2.11.1-dev.0  
**修復內容**: 記錄前按 `self.user_id == user_id` 识别回声，按新配置 `ErisPulse.transcript.self_echo` 三模式處理：`"bot"`（預設）記 `role="bot"` + `sender=self_id` + `meta.self_echo=true`；`"skip"` 不記錄；`"user"` 保持旧行為。非回聲平台（self 缺失或不相等）逐字段回歸不變。  
**關聯**: #470（依賴 #467 的 meta 列承載 self_echo 標記）  
**回歸測試**: tests/unit/test_unit_transcript_attribution.py::TestSelfEcho  
**嚴重性**: 🟡 中等  
**類型**: 适配器 / 會話收件箱

---

### [BUG-050] 容器內執行 epsdk restart 直接退出容器

**問題**: 框架作為容器主進程（PID 1）運行時（官方鏡像 `CMD ["epsdk", "run"]` 或直啟腳本），`ep i <包>` 安裝組件後按提示執行 `epsdk restart`，容器直接退出且不再拉起——安裝的新組件未生效，服務中斷。  
**原因**: `epsdk restart` 的實現是「終止運行實例 + 按原參數重拉」——重拉由 epsdk CLI 進程托管。容器場景下目標實例是 PID 1（容器主進程），SIGINT/SIGTERM 使其退出即整個 PID namespace 銷毀，CLI 自身與待重拉的子進程一並被殺，重拉永遠無法發生。  
**影響版本**: 2.11.0 - 2.11.2（runtime.json 實例控制隨 2.11.0 引入；更早版本無 restart 命令）  
**修復版本**: 2.12.0-dev.0  
**修復內容**: `epsdk restart` 檢測狀態文件 `pid == 1`（容器主進程特徵）時不再終止重拉，改向框架進程發送 `SIGUSR1`，框架在進程內完成組件級軟重啟（`sdk.restart()`：模塊與適配器熱重載管線，運行中新裝適配器 entry-point 即刻生效）；`sdk.run()` 註冊 `SIGUSR1` 處理器承載該通道。整進程重啟場景交由容器重啟（`docker restart` / restart 策略）承載。  
**回歸測試**: tests/unit/test_unit_cli_runtime.py::TestRestartContainerHot  
**嚴重性**: 🔴 严重（容器部署重啟即服務中斷）  
**類型**: CLI / 部署

---

### [BUG-051] 跨帳戶重複受理（drop）誤傷 at 點名消息，多帳戶部署消息隨機丟失

**問題**: 多帳戶部署啟用 `ErisPulse.framework.cross_account_policy = "drop"` 後，群里用戶 @ 某一帳戶時該帳戶經常收不到事件（框架事件流中該帳戶連事件都未出現），時好時壞。實測同一群 22 條消息僅 3 條到達被點名的帳戶，@ 驅動的多帳戶模塊隨機失聰，下游模塊無任何報錯。  
**原因**: `_cross_receipt_check` 的內容級去重鍵為四元組（同平台 + 同會話 + 同發送者 + 同 `alt_message` 摘要），不含帳戶與 mention 維度。同一群消息經多個帳戶連接各自 emit 時，先到者占位、後到者按 drop 在分發入口直接丟棄——被 @ 的目標帳戶常是"後到者"，事件被吞且下游無感。  
**影響版本**: 2.12.0（cross_account_policy 隨 2.12.0 引入）  
**修復版本**: 2.12.1-dev.0  
**修復內容**: mention 目標命中接收帳戶自身身份（`self.user_id` / `self.account_id` 双口徑）的副本不參與跨帳戶關聯（mark / drop 均豁免）——被點名的帳戶必定收到自己的事件，其餘帳戶副本照常去重（@ 驅動模塊以 `on_at_message` 條件過濾，天然單次響應）。順帶修復：`cross_account_policy` 配置變更不熱生效（惰性緩存隨 config.set / config.updated 失效）；`core.adapter.event_duplicated` 翻譯鍵缺失（trace 原樣輸出鍵名）。  
**回歸測試**: tests/unit/test_unit_adapter.py::TestCrossAccountReceipt（test_drop_preserves_mentioned_account_copy 等 6 項新增用例）  
**嚴重性**: 🟢 輕微（drop 為顯式配置啟用的非預設路徑，僅影響 @ 點名消息的分發）  
**類型**: 适配器

---

### [BUG-052] 存儲併發首取死鎖凍結事件循環，web 全站掛起並持續 database is locked

**問題**: 特定窗口（冷啟動首批併發 / 連接失效自動重建後的併發首取）後，進程出現持續性故障：該事件循環上全部協程凍結——web（含 404 等錯誤頁）無響應、定時器停擺；其他循環 / 線程的存儲寫每條精確等待 busy_timeout（預設 5s）後報 `設置存儲項 xxx 失敗: database is locked`（kv / ORM / transcript 全後端風味均命中），持續到進程重啟。若凍結時循環上恰有開放事務，其 `BEGIN IMMEDIATE` 永不提交，寫鎖被無限期持有——這是各場景 `database is locked` 的框架內最大持鎖源。  
**原因**: `SQLStorageBase._get_loop_resource` 的建連競爭處理存在雙重缺陷：同一循環上 ≥2 個協程併發首次取用時各自建連，輸家在**類級 threading.Lock 臨界區內 `await` 銷毀多餘連接**；等待該鎖的其他協程執行的是**同步阻塞獲取**，直接凍結事件循環線程，銷毀完成回調又依賴該循環調度——鎖持有者等循環、循環被鎖凍住，經典互等死鎖。  
**影響版本**: 2.10.0（連接失效快速失敗重構引入該建連競爭結構）- 2.12.1-dev.1  
**修復版本**: 2.12.1-dev.1  
**修復內容**: 建連競爭改經**每事件循環 asyncio.Lock** 串行化（協程讓出而非凍結循環；輸家在獲得串行鎖後重查資源表，命中即復用——重複建連不再產生）；資源表臨界區僅含同步字典操作，銷毀一律移出鎖外執行。  
**修復日期**: 2026/11/23  
**複現步驟**: 全框架拓撲復現（分階段 A1-A3/B）與 WSL 同拓撲獨立復現（locked 于 5.01s 精確拋出）均已在修復驗證中覆蓋  
**回歸測試**: tests/unit/test_unit_storage.py::TestConcurrentFirstAcquire（併發首取 15s 內完成 + 每循環恰一條資源）  
**嚴重性**: 🔴 严重（整循環凍結 + 寫丟失，kv/ORM/transcript 共用基座全命中）  
**類型**: 存儲

---

### [BUG-053] 存儲連接未關閉時進程退出掛死（aiosqlite 0.22 連接線程不再是 daemon 線程）

**問題**: 未顯式關閉存儲（或調用 `sdk.uninit()`）就結束的進程——獨立腳本、Ctrl+C 中斷後的收尾、測試進程——在業務代碼跑完後不退出，永久停在解釋器退出階段；Windows / Linux 均復現。  
**原因**: CPython 退出先執行 `threading._shutdown()`（join 全部非 daemon 線程），之後才執行 `atexit` 回調。aiosqlite 0.22 起連接工作線程不再帶 `daemon=True`，而存儲關閉鉤子與收件箱退出刷盤都註冊在 `atexit`：連接線程等關閉、關閉等 join 結束，互等。  
**影響版本**: 依賴解析到 aiosqlite ≥ 0.22 的全部版本（`aiosqlite>=0.20.0` 無上限，預設 SQLite 後端必現）  
**修復版本**: 2.12.1-dev.1  
**修復內容**: 存儲層新增先於線程回收的退出鉤子序列（經 `threading._register_atexit` 登記）：依賴存儲的退出刷盤（收件箱緩衝）→ 同步停止全部存活連接的工作線程（不經事件循環）→ 停止橋接循環。同步橋接的有界等待語義一並收口：超時後寫操作不取消（仍在後台完成，事後失敗告警）、事務收尾必達、事務開啟超時拋 StorageOperationError——此前排隊中的寫會被取消丟棄，事務收尾被取消則連接與寫鎖永不釋放。  
**修復日期**: 2026/11/25  
**回歸測試**: tests/unit/test_unit_storage.py::TestStorageExitHooks（鉤子順序 / 单步失敗不阻斷 / 登記通道 / SQLite 連接不經事件循環即停止）、::TestSyncBridgeTimeoutSemantics（寫不丟 / 事後失敗留痕 / 開啟超時拋錯 / 收尾必達）  
**嚴重性**: 🔴 严重（預設 SQLite 後端必現，進程無法正常退出）  
**類型**: 存儲

---

### [BUG-054] 長駐部署下進程內生態組件遺留的僵尸子進程持續占用進程表

**問題**: 長期運行的 `epsdk run` 實例（尤其 Docker 容器）進程名下持續累積僵尸子進程（`<defunct>`）——生產實例運行 8 天累積 10 個（python / git / grep / head），另有未被回收的常駐日誌管道子進程掛在監督進程名下；僵尸本身不耗資源，但持續累積會泄漏進程表 pid。  
**原因**: 生態模塊（面板的包管理、日誌查看等）在框架進程內直接 spawn 子進程且不自行回收；子進程退出後成為僵尸，而 `epsdk run` 監督進程只回收自身拉起的框架 worker，不對進程內其它組件遺留的僵尸兜底。  
**影響版本**: 長駐部署的各版本（監督結構自早期版本引入）  
**修復版本**: 2.12.2  
**修復內容**: 新增 `CLI/utils/child_reaper.py`（`ChildZombieReaper` 守護線程）：`epsdk run` 兩處監督循環周期掃描 `/proc` 中自身的僵尸直接子進程並按 pid 精確回收；跳過正在 `wait()` 的框架 worker 以保留硬重啟退出碼契約；不使用 `waitpid(-1)`，與 `Popen.wait()` 及 asyncio 子進程監視器互不影響。掃描間隔常量 `CHILD_REAP_SCAN_INTERVAL_SECS`；非 POSIX 或無 `/proc` 環境為空操作。  
**修復日期**: 2026/12/02  
**回歸測試**: tests/unit/test_unit_child_reaper.py（回收 / skip_pid 保退出碼 / 空掃描 / 生命週期）  
**嚴重性**: 🟢 輕微（長駐部署進程表緩慢累積 pid，重啟實例即清零）  
**類型**: CLI / 運行時

---

### [BUG-055] 影子模塊裝載期未帶影子標記：灰度期頂掉線上同名命令、路由被真實掛載

**問題**: `shadow_start` 啟動影子後，影子的 `on_load` 內註冊的同名命令**覆蓋線上模塊的命令**（灰度期該命令無任何響應，`dismiss_shadow` 後線上命令消失直到重載）；影子註冊的 HTTP 路由被真實掛載並可從外部訪問；影子自身的 `module.register / load / init` 生命週期事件照常廣播給訂閱方——與文檔「五道隔離閘」承諾的命令分流 / 路由屏蔽 / 生命週期靜默相悖。  
**原因**: `ShadowManager.start` 先執行 `manager.load(owner)`（觸發影子 `on_load`、註冊命令與路由），裝載完成後才 `bind()` → `ownership.register_shadow(owner)`。三道閘都在**註冊時刻**判定 `is_shadow(owner)`，此時 owner 尚未帶影子標記，全部落到真實側。既有單測的夾具順序是「先標記再註冊」，恰好跳過了真實啟動順序。  
**影響版本**: 影子模塊自引入至 2.12.x  
**修復版本**: 2.13.0  
**修復內容**: `ShadowManager.start` 把影子標記登記提前到裝載之前（裝載失敗時回滾標記）；`bind()` 不再重複登記。同時补齐同根因的兩處：平台事件方法注入（`register_event_method` / `register_event_mixin`）在影子上下文內不生效（此前文檔承諾但無實現）；轉正 / 放棄後影子實例走標準卸載管線（`on_unload` + 歸屬資源回收），不再殘留於已加載集合。  
**修復日期**: 2026/12/05  
**回歸測試**: tests/unit/test_unit_shadow.py::TestStartViaRealLoader；tests/e2e/scenarios/shadow_basic.py、shadow_routes.py、shadow_dismiss.py  
**嚴重性**: 🟡 中等（僅在主動發起灰度期間出現：線上同名命令失效、未轉正代碼的路由對外可達；放棄影子或重載後恢復）  
**類型**: 加載系統 / 事件系統 / 路由

---

### [BUG-056] 上传與已安装包同名的 whl 灰度时静默装载旧版，转正假成功

**問題**: 對經 entry-points 安裝的模塊上傳同名 whl 做影子測試（面板「上传 whl 并启动影子」的常規用法）時，啟動、diff、轉正全程返回成功，但影子裝載的是**已安裝的舊版代碼**——新版代碼從未執行，對比報告展示的是舊版行為，轉正後線上行為不變。  
**原因**: 影子 owner 默認取源目錄名（= 包名），裝載器對包目錄走 `sys.path` + `importlib.import_module(owner)`；該鍵在 `sys.modules` 中已被線上舊版占用，直接返回舊模塊對象。既有單測的 whl 僅含一個賦值語句的空殼包，未覆蓋「包內有模塊類且與已安裝包同名」的路徑。  
**影響版本**: `shadow_ingest_whl` 自 2.12.0 引入至 2.12.x  
**修復版本**: 2.13.0  
**修復內容**: 影子源的包目錄改經 `PluginFolderLoader._load_shadow_plugin` 以別名鍵（`SHADOW_MODULE_PREFIX + owner`）按 `__init__.py` 显式路徑構造包規格導入，包內子模塊解析到影子目錄，已安裝包的 `sys.modules` 條目與 `__path__` 不受影響；源目錄名與被灰度模塊名相同時 owner 自動回退 `<模塊名>_shadow`（顯式傳入同名 owner 視為調用錯誤並拒絕）；`dismiss` 的 purge 清理按別名鍵命中。  
**遺留邊界**: 包內以**絕對導入**引用自身包名（`from mypkg import x`）時解析到的仍是已安裝的舊版子模塊，僅相對導入解析到影子目錄——此類模塊的灰度只覆蓋相對導入可達的那部分代碼（完整重定向需包級 import 鉤子，未實現）。  
**修復日期**: 2026/12/05  
**回歸測試**: tests/unit/test_unit_shadow.py::TestStartViaRealLoader；tests/e2e/scenarios/shadow_whl_same_name.py  
**嚴重性**: 🟡 中等（灰度驗證結論失真且無任何報錯；線上行為不受影響）  
**類型**: 加載系統

---

### [BUG-057] 任意模塊卸載后歸屬審計恒報 transcript 孤兒

**問題**: 任何項目卸載任何模塊，日誌都會出現 `ownership audit: 1 orphan owner(s) ... ['transcript']`——框架自身的收件箱刷盤任務被當成資源泄漏，真實泄漏告警被噪音淹沒。  
**原因**: 刷盤任務以字符串 owner `"transcript"` 啟動，而孤兒掃描 `orphans()` 只把「已註冊模塊 / 適配器」視為合法 owner，框架內部服務的 owner 不在其中。  
**影響版本**: 孤兒掃描自引入至 2.12.x  
**修復版本**: 2.13.0  
**修復內容**: 新增常量 `FRAMEWORK_OWNERS`（框架自有 owner 集合，含 `TRANSCRIPT_OWNER`），孤兒掃描將其視為合法 owner；刷盤任務的歸屬改引用同一常量。  
**修復日期**: 2026/12/05  
**回歸測試**: tests/unit/test_unit_owner_cleanup.py::TestOrphanScanFrameworkOwners  
**嚴重性**: 🟢 輕微（誤報告警，不影響功能）  
**類型**: 運行時

---

### [BUG-058] 作用域文檔的用戶級身份配置示例靜默失效

**問題**: 按 `advanced/scope.md` 配置示例的寫法在 `config.toml` 里拉黑用戶——`[ErisPulse.scope.identity.users.<平台>]` 節下直接寫 `deny = ["u_bad", "spam_*"]`——啟動後**不生效且無任何告警**，被「拉黑」的用戶照常觸發命令與處理器。  
**原因**: 實現的身份綁定解析（`ScopeManager._is_identity_binding`）只識別「用戶 ID 作表名 + 布爾值」的形態（`[ErisPulse.scope.identity.users.<平台>."u_bad"]` / `deny = true`）；對列表值返回 `None`。按示例寫法，`allow` / `deny` 兩個鍵被當成用戶 ID、值是列表而非布爾，整段規則被跳過。同一示例的會話級（`scope.md:91-92`）用的是正確形態，文檔自相矛盾。面板走運行時 API `set_identity`，產出正確形態，不受影響。  
**影響版本**: 文檔自引入該示例起  
**修復版本**: 2.13.0  
**修復內容**: 修正 `scope.md` 的兩處示例（配置文件一節、身份維度一節的「例外放行」示例）為「身份 ID 作表名 + 布爾值」；實現側在裝配配置樹時檢測身份維度平台節之下直接出現 `allow` / `deny` 鍵的形態，告警並給出正確層級的示例。解析行為不變：錯位寫法的規則仍不生效。  
**修復日期**: 2026/12/05  
**回歸測試**: tests/unit/test_unit_scope.py::TestIdentityBindingLayoutWarning；tests/e2e/scenarios/scope_rules.py（正確形態的行為基線）  
**嚴重性**: 🟡 中等（按文檔配置的訪問控制不生效，且無任何提示；不影響未使用該功能的部署）  
**類型**: 配置系統 / 事件系統

---

### [BUG-059] `await sdk.init()` 啟動的項目未登記主事件循環：裸任務無歸屬、後台線程發起的任務不執行

**問題**: 用 `await sdk.init()` 手動控制啟動流程（嵌入式 / 自管生命週期）時有兩個後果：  
1. 模塊 `on_load` 裡用 `asyncio.create_task(...)` 創建的後台任務不進歸屬表；模塊卸載後任務仍在運行並持有已卸載的模塊實例，熱重載會逐次累積；  
2. 在**沒有事件循環的線程**裡（配置監視線程的回調、模塊自起的 `threading.Thread` 等）調用 `spawn_background`，任務被放入待發隊列後**永不執行**，不報錯、無告警，返回值為 `None`，調用方無從察覺。  
經 `sdk.run()` 啟動時兩者均正常；模塊內用 `self.spawn()` 創建任務不受第 1 條影響。  
**原因**: `sdk.run()` 在初始化前調用 `runtime.tasks.register_main_loop(loop)`，`sdk.init()` 不調用。該函數負責三件事：登記主事件循環（供後台線程把協程調度回主循環；未登記時 `spawn_background` 只能入隊等待）、安裝歸屬任務工廠（給裸 `create_task` 兜底 owner）、沖空待發隊列。  
**影響版本**: 任務工廠引入起至 2.13.0-dev  
**修復版本**: 2.13.0  
**修復內容**: `sdk.init()` 入口與 `sdk.run()` 對齊：進入 `init()` 即以當前運行中的事件循環調用 `register_main_loop`（幂等，先於初始化器執行，init 期間創建的任務即被任務工廠攔截）。  
**修復日期**: 2026/12/07  
**發現日期**: 2026/12/05  
**回歸測試**: tests/e2e/scenarios/ownership_init_entry.py；tests/unit/test_unit_sdk_callbacks.py::TestInitRegistersMainLoop  
**嚴重性**: 🟡 中等（後台線程發起的任務靜默丟失，調用方無感知；僅影響 `sdk.init()` 入口）  
**類型**: 運行時

---

### [BUG-060] 同步生命週期分發上帶 `Depends.module` 的鉤子不執行

**問題**: 模塊用 `@sdk.lifecycle.on(...)` 註冊的同步鉤子若聲明了 `Depends.module(...)` 依賴，事件經同步鏈路（`lifecycle.emit_sync`，如配置監視線程廣播的 `config.updated`）觸發時**鉤子整體不執行**，僅留一條錯誤日誌。文檔寫明依賴注入覆蓋生命週期鉤子，未提此限制。異步鏈路（`lifecycle.emit`）與同步依賴均正常。  
**原因**: `Depends.module` 生成的依賴函數恆為協程函數；同步分發鏈 `call_with_depends_sync` 只支持同步依賴，遇到協程依賴拋 `TypeError`，分發器捕獲後跳過該處理器。  
**影響版本**: `Depends.module` 引入起  
**修復版本**: 2.13.0  
**修復內容**: 同步分發鏈上，聲明了協程依賴的處理器（無論其自身同步或異步）整體調度到事件循環執行，依賴在調度後解析；處理器自身拋出的異常仍按處理器錯誤留痕。同步入口 `sdk.module.disable()` 調用的 `on_unload` 保持內聯執行，不支持異步依賴。  
**修復日期**: 2026/12/05  
**回歸測試**: tests/unit/test_unit_lifecycle.py::TestSyncDispatchWithAsyncDepends；tests/e2e/scenarios/di_depends.py  
**嚴重性**: 🟢 輕微（冷門組合；異步鏈路與同步依賴不受影響）  
**類型**: 事件系統

---

### [BUG-061] 程式碼錯誤被診斷提示誤歸為框架內部錯誤

**問題**: 模組載入失敗的真正原因是用戶程式碼問題（例如模組類別未實作抽象方法 `on_unload`：`Can't instantiate abstract class Main ...`），但框架的診斷提示卻是「未找到用戶程式碼框架，可能是框架內部錯誤」，將用戶引導至錯誤的排錯方向。  
**原因**: `runtime/diagnostics.py` 的 `log_diagnostic` 以「呼叫堆疊中是否存在用戶程式碼框架」來判定歸屬；實例化階段（`__new__`）拋出的 `TypeError` 堆疊中沒有用戶模組的框架。  
**影響版本**: 從診斷提示引入開始  
**修復版本**: 2.13.0（部分）  
**修復內容**: 「無用戶程式碼框架」的說明行不再推斷為框架內部錯誤，改為陳述「異常在元件的類別定義或基類呼叫處拋出」並提示檢查類別定義與抽象方法實作；此情況下異常類型與訊息照常輸出（此前遺漏）。  
**修復日期**: 2026/12/06  
**回歸測試**: tests/unit/test_unit_diagnostics.py::TestFormatDiagnosticBlock  
**遺留**: 慣性載入模組經 `module.call` 喚醒失敗時，診斷區塊輸出的是包裝異常 `RuntimeError: 模組 X 透過 manager.load() 載入失敗`，原始異常（如抽象方法未實作的 `TypeError`）只出現在上一行日誌中，未掛到包裝異常的 `__cause__`。

**嚴重性**: 🟢 輕微（功能不受影響，誤導排錯方向）  
**類型**: 載入系統

---

### [BUG-062] PostgreSQL 後端：內容含 NUL 字元時整條寫入失敗

**問題**: 使用 postgres 後端時，對話收件箱（transcript）每條訊息都寫入失敗，日誌持續輸出 `[Transcript] 訊息記錄失敗: invalid byte sequence for encoding "UTF8": 0x00`。訊息收發不受影響，但收件箱資料全部丟失。同一份資料在 sqlite / mysql 上正常。  
**原因**: PostgreSQL 的 `text` / `varchar` 不接受 NUL 字元（`0x00`），而協定側透傳的原始內容可能帶 NUL（如個別平台的二進位殘片混入文字欄位）。pg 後端把參數原樣交給 asyncpg，服務端直接拒絕整條語句；sqlite 與 MySQL 的文字類型可容忍 NUL，因此長期未暴露。  
**影響版本**: postgres 後端引入起至 2.12.x  
**修復版本**: 2.13.0  
**修復內容**: PostgreSQL 執行漏斗（`_exec_query_on`）在參數綁定前統一剝除字串中的 NUL 字元，逐格清理普通參數與 `dml_multi` 參數行；非字串值（bytes / int / None）原樣傳遞，無 NUL 時原物件返回避免多餘分配。sqlite / MySQL 行為不變。  
**修復日期**: 2026/12/08  
**回歸測試**: tests/unit/test_unit_storage.py::TestStoragePluggable::test_pg_sanitize_params_strips_nul、test_pg_sanitize_params_list_of_lists

**嚴重性**: 🟡 中等（資料靜默丟失，訊息收發不受影響；僅 postgres 後端）  
**類型**: 存儲

### [BUG-063] SendDSL 出站訊息不進對話收件箱（async def 方法 / 具名呼叫 / 私聊對話鍵）

**問題**: 經 `adapter.Send.To(...).Text(...)` 發出的訊息不出現在對話收件箱，介面板只見入站不見出站；`async def` 形態發送方法上掛載的發送規則（重試 / 限流）同樣不生效。同一對話的入站訊息記錄正常。  
**原因**: 三處疊加——① 發送包裝器只對返回 `asyncio.Task` 的方法掛鉤子，`async def` 方法呼叫返回的是 coroutine，在鉤子掛接前提前返回；② 訊息預覽只取首個位置參數，具名呼叫（`Text(text=...)`）預覽為空字串，收件箱對空預覽直接丟棄；③ 出站對話鍵用發送側類型（私聊為 `user`）拼接，與入站的 `private` 鍵不一致，即使記錄也落在另一個對話。  
**影響版本**: 2.10.0 起  
**修復版本**: 2.13.0  
**修復內容**: 發送包裝器把 coroutine 包裝為委託標記內的 Task（方法體執行期間保持標記，內部 Text → Raw_ob12 委託不重複觸發鉤子，鉤子與發送規則路徑統一）；預覽回退首個字串型關鍵字參數；出站對話鍵經 `convert_to_receive_type` 歸一為接收側類型。  
**修復日期**: 2026/12/09  
**回歸測試**: tests/unit/test_unit_send_rules.py::TestRealAdapterPatternIntegration::test_async_def_send_method_fires_lifecycle_with_preview、tests/unit/test_unit_transcript.py::TestOutboundHook::test_ctx_key_normalizes_send_type

**嚴重性**: 🟡 中等（出站記錄全部缺失，收發功能不受影響；Dashboard 的呼叫側兜底在框架修復後自動退化為去重守護）  
**類型**: 收件箱

### [BUG-064] Bot 級作用域與身分綁定按帳戶名判定，介面板按 Bot 用戶 ID 寫入的 deny 被繞過

**問題**: 在介面板（Dashboard）對某個 Bot 配置 Bot 級模組綁定或身分 deny 後不生效：該 Bot 的訊息照常分發、模組照常響應。同一配置在單帳戶適配器（僅填 `self.user_id`）上正常，多帳戶適配器（`self.user_id` 與 `self.account_id` 並存）上被繞過。  
**原因**: 寫入口徑與執行時判定口徑錯位——介面板按 Bot 用戶 ID（`self.user_id`）寫入 `scope.bots` / `scope.identity.bots` 綁定鍵，而入站分發從事件提取 Bot 標識時按 `account_id` 优先（`self.account_id` 為帳戶名，如 `main`），Bot 級綁定鍵不命中，檢查退化為"無綁定"放行；同一錯誤口徑還波及命令治理鍵、對話檢查點與互動等待鍵。關聯缺陷：`ignore_self` 自訊息比較用帳戶名比發送者平台用戶 ID，兩側恆不相等，機器人自身訊息不被忽略而重複分發。  
**影響版本**: 2.8.0 起至 2.13.0  
**修復版本**: 2.13.0  
**修復內容**: 入站 Bot 身分統一為 `self.user_id` 优先、`self.account_id` 僅在 `user_id` 缺失時代位（`scope.bot_id_from_event` / 新增 `event.get_self_bot_id()`），作用域判定、身分准入、命令治理鍵、對話檢查點、互動等待鍵與自訊息忽略全部切換該口徑；出站帳戶路由（`Using` / `Api` / `get_file` / `current_event_account`）保持 `account_id` 优先，新增 `scope.account_id_from_event()` 与 `event.get_self_account_id()` 對齊出站口徑。歷史按帳戶名寫的 Bot 級綁定在用戶 ID 主鍵未命中時回退命中（每平台每帳戶名告警一次提示遷移），升級不靜默改變既有攔截結果。  
**修復日期**: 2026/12/13  
**回歸測試**: tests/unit/test_unit_scope_bot_identity.py（口徑三態矩陣、Bot 級 deny / 模組綁定、ignore_self、治理鍵與檢查點、出站路由鎖定）

**嚴重性**: 🔴 嚴重（安全：Bot 級身分拒絕可被繞過；相關作用域過濾失效）  
**類型**: 事件系統 / 適配器

---

### [BUG-065] 含 "." 的 Bot / 對話 / 用戶 ID 作用域規則拆層失效（fail-open）

**問題**: 對含 "." 的 Bot / 對話 / 用戶 ID（Matrix `@united_bot:millions.bridge18.qzz.io`、電郵式 ID 等）設定作用域後規則不生效：`set_module` / `set_identity` 寫入的綁定在配置樹中被按 "." 拆成多層嵌套節點，判定按完整 ID 直查取不到綁定，回落 `default_allow` 放行——Bot 級模組隔離與身分 deny 均可被繞過；持久化寫入同樣落為嵌套子表。  
**原因**: `ScopeManager._module_path` / `_identity_path` 直接以 "." 拼接原始 ID，`_split_path` 無條件按 "." 切分，`set` / `delete` 與持久化建樹均使用切分結果；完整 ID 與拆層後的鍵永不相等，`is_allowed` / `is_identity_allowed` 退化為無綁定放行。  
**影響版本**: 2.8.0 - 2.13.0.dev2  
**修復版本**: 2.13.0  
**修復內容**: 點分路徑引入引號分段（`"..."` 段內 "." 不作為分隔符，段內 `\"` / `\\` 轉義）：路徑建構對含特殊字元的平台 / Bot / 對話 / 用戶 ID 自動加引號，配置樹與持久化均以完整 ID 單鍵存取；`ConfigManager` 鍵路徑解析與葉子差分寫入同步支持引號段（磁盤落為引號鍵單表）。加載時檢測並拍平歷史嵌套綁定（模組維度葉子含 `modules` / `blocked` / `merge`，身分維度葉子含 `allow` / `deny`），一次性回寫配置並輸出 WARN；執行時覆蓋層（`persist=False`）在遷移後照常重放。`scope.actions` 的模組名含 "." 場景未納入本次修復。  
**修復日期**: 2026/12/14  
**回歸測試**: tests/unit/test_unit_scope_dotted_ids.py（單鍵存取 / 判定 / 刪除 / 持久化重載 / 舊配置遷移 / 引號轉義）

**嚴重性**: 🔴 嚴重（安全：含點 ID 的作用域與身分拒絕規則完全失效）  
**類型**: 配置系統 / 事件系統

---

### [BUG-066] 命令 ACL 用戶標識條目按整串字面比較，glob / `re:` 條目靜默不生效

**問題**: 按文件在 `event.overrides.acl.<命令>` 寫 glob 或 `re:` 形式的用戶條目（如 `deny = ["onebot11:u_bad*"]`、`allow = ["re:^onebot11:u_vip\\d+$"]`）不生效：deny 模式條目不攔截本應拒絕的用戶（安全繞過），allow 模式條目不命中導致白名單用戶被拒。  
**原因**: `_AclNamespace.is_allowed` 把 `f"{platform}:{user_id}"` 與 allow/deny 列表做整串 `in` 比較，未接入統一匹配器；模組文件宣稱的統一精確 / glob / `re:` 語法僅在命令名側經 `Core/text_match.py` 實現，用戶標識側一直是字面比較。  
**影響版本**: 2.8.0 起至 2.13.0  
**修復版本**: 2.13.0  
**修復內容**: `is_allowed` 改為經 `Core/text_match.compile_entry_list` 編譯 allow / deny 條目：含 `*` / `?` / `[` 或 `re:` 前綴的條目按 glob / 正則匹配（與命令名 ACL 同口徑，大小寫不敏感），純字條目保持整串精確；deny 优先與 `acl_default_allow` 判定順序不變。  
**修復日期**: 2026/12/14  
**回歸測試**: tests/unit/test_unit_command_acl.py::TestCommandACL（glob / re: 用戶條目、字面特殊字元不模式化、deny 模式優先、分發鏈路）

**嚴重性**: 🔴 嚴重（安全：deny 模式條目失效可放行本應攔截的用戶；allow 白名單失效）  
**類型**: 事件系統

---

### [BUG-068] 配置點分路徑無條件按 "." 拆分，含點帳戶名 / 平台名 / 模組名配置被拆成嵌套表

**問題**: 帳戶名、平台名或模組名含 `.`（如 `a.b`）時配置讀寫錯位：適配器寫入的帳戶在 `accounts` 下查不到（帳戶靜默消失、帳戶列表缺項）；`ErisPulse.modules.status.<名>` / `ErisPulse.adapters.status.<名>` 與註冊名錯位導致啟用狀態判定失效；`ErisPulse.master.users.<platform>` 平台主人鍵落盤為嵌套表而非單鍵。  
**原因**: `ConfigManager` 的路徑解析（get / set / delete / 遍歷 / 落盤刪除）對鍵無條件按 `.` 拆分，與無損 TOML 引擎的引號鍵語義不一致——讀側把 `"a.b"` 當單鍵消費，寫側卻把 `accounts.a.b` 展開為 `accounts > a > b` 子表。  
**影響版本**: 2.0.0 - 2.13.0  
**修復版本**: 2.13.0  
**修復內容**: 路徑解析統一為引號感知拆分（雙引號段視為單段，`\"` / `\` 轉義還原，非法引號形態回退傳統點分），臟隊列鍵統一規範化口徑，set / get / delete / 全量快照 / 模板節頭與字段註釋定位同一語義；新增公共路徑建構 `quote_config_path`，適配器帳戶讀寫、平台 / 模組啟用狀態鍵、`update_erispulse_config` 葉差分路徑與 CLI 狀態寫入切換到該建構。TOML 落盤保持引號鍵（`[X.accounts."a.b"]`），既有裸鍵路徑零遷移。  
**修復日期**: 2026/12/14  
**回歸測試**: tests/unit/test_unit_config_quoted_paths.py（單鍵往返 / 枚舉 / 刪除 / 轉義 / 延遲隊列 / 狀態鍵 / master 平台鍵 / 適配器帳戶 CRUD，常規裸鍵路徑不回歸）

**嚴重性**: 🔴 嚴重（配置寫入位置錯誤、帳戶靜默消失）  
**類型**: 配置系統 / 適配器