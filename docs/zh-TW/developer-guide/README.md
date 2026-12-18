# 開發者指南

> [!TIP]
> **什麼時候需要閱讀本文**：當你準備為 ErisPulse 開發擴展時——為機器人增加功能（模組）、接入新平台（適配器）、連接新的儲存後端（驅動）或為 `epsdk` 增加子命令（CLI 擴展）——時。如果你只想使用機器人，則跳過本文，直接閱讀[快速開始](../quick-start.md)。

從這裡找到你的開發路徑：**模組開發**讓你透過命令、訊息處理器擴展機器人的功能；**適配器開發**讓機器人連接到新的訊息平台；**驅動開發**讓 `sdk.storage` 支援你的資料庫；**CLI 擴展開發**讓 `epsdk` 支援你的子命令。這四條路徑都涵蓋了從建立專案到測試、發布的完整流程。

## 內容列表

### 模組開發

1. [模組開發入門](modules/getting-started.md) - 創建第一個模組
2. [模組核心概念](modules/core-concepts.md) - 模組的核心概念和架構
3. [Event 包裝類詳解](modules/event-wrapper.md) - Event 對象的完整說明
4. [模組最佳實踐](modules/best-practices.md) - 開發高品質模組的建議
5. [數據模型層（ORM）](orm.md) - 模組開發進階：宣告式模型、自動建表與增刪改查

### 適配器開發

1. [適配器開發入門](adapters/getting-started.md) - 創建第一個適配器
2. [適配器核心概念](adapters/core-concepts.md) - 適配器的核心概念（含 start() 兩種寫法與 PollingAdapter / WebhookAdapter 連接模式基類）
3. [SendDSL 詳解](adapters/send-dsl.md) - Send 消息發送 DSL 的完整說明
4. [事件轉換器](adapters/converter.md) - 實現事件轉換器
5. [適配器最佳實踐](adapters/best-practices.md) - 開發高品質適配器的建議

### 存儲驅動開發

1. [存儲驅動開發入門](drivers/getting-started.md) - 從模板到裝包即註冊、改配置即啟用
2. [驅動核心概念](drivers/core-concepts.md) - 注冊與發現、四件套宣告契約、方言與執行漏斗
3. [驅動最佳實踐](drivers/best-practices.md) - 離線測試、真機驗證、依賴區間與發布

### CLI 扩展开发

1. [CLI 扩展开发入门](cli/getting-started.md) - 从模板到 `epsdk <你的命令>`
2. [CLI 扩展核心概念](cli/core-concepts.md) - Command 契约、category 分组、入口点发现、软依赖与 i18n
3. [CLI 扩展最佳实践](cli/best-practices.md) - 命令兼容、离线测试与发布

### 測試與排查

1. [模組測試（ErisPulse-Testing）](testing.md) - TestBot、事件工廠與斷言面

### 通用規範

1. [配置與 UI 元數據](configuration.md) - 宣告式配置：widget / 條件顯隱 / 值形態 / 兼容性契約（適配器與模組通用）

### 發布指南

- [發布與模組商店指南](publishing.md) - 將你的作品發布到 PyPI 和 ErisPulse 模組商店

## 開發準備

在開始開發之前，請確保你：

1. 閱讀了[基礎概念](../getting-started/basic-concepts.md)
2. 熟悉了[事件處理](../getting-started/event-handling.md)
3. 安裝了開發環境（Python >= 3.10）
4. 安裝了 ErisPulse SDK

## 開發類型選擇

根據你的需求選擇合適的開發類型：

| 開發類型 | 適用場景 | 入門指南 |
|---------|---------|---------|
| **模組開發** | 擴展機器人功能、實現業務邏輯、提供命令和訊息處理 | [模組開發入門](modules/getting-started.md) |
| **適配器開發** | 連接新的訊息平台、實現跨平台通信、提供平台特定功能 | [適配器開發入門](adapters/getting-started.md) |
| **儲存驅動開發** | 接入新的儲存後端，讓 `sdk.storage` 支援你的資料庫、業務程式碼零修改 | [儲存驅動開發入門](drivers/getting-started.md) |
| **CLI 扩展开发** | 為 `epsdk` 加入子命令：專案運維、腳手架、診斷、發布工具 | [CLI 扩展开发入門](cli/getting-started.md) |

> 擴展機器人功能（命令、訊息處理）選**模組開發**；連接新訊息平台選**適配器開發**；更換資料儲存位置選**儲存驅動開發**；為命令列工具增加功能選**CLI 扩展开发**。驅動是 I/O 實現後端，業務能力是模組，兩者不互相替代。

## 開發工具

### 項目模板

ErisPulse 提供了腳手架模板倉（含骨架、離線測試與 CI 門禁，可直接用作 GitHub template）：

- [ErisPulse-ModuleTemplate](https://github.com/ErisPulse/ErisPulse-ModuleTemplate) - 模塊腳手架
- [ErisPulse-AdapterTemplate](https://github.com/ErisPulse/ErisPulse-AdapterTemplate) - 适配器腳手架
- [ErisPulse-StorageDriverTemplate](https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate) - 存儲驅動腳手架
- [ErisPulse-CliTemplate](https://github.com/ErisPulse/ErisPulse-CliTemplate) - CLI 扩展腳手架

另有示例項目作為參考：

- [模塊示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module) - 模塊的完整項目結構（命令 / 配置 / ORM / 依賴注入）
- [Web 能力示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-web) - 路由裝飾器 / 中間件 / WebSocket 鈎子 / router.app 逃生艙
- [交互進階示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-interactive) - 消息事務與回執 / ORM 聯合唯一與事務 / 請求審批 / 發送鏈
- [運維治理示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-ops) - 線程任務歸屬 / 延遲任務 / 內存體檢 / 隱私開關
- [适配器示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter) - 适配器的完整項目結構（另有 [輪詢](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-polling) / [Webhook](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-webhook) / [按帳戶連接](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-account) 變體）

### 開發模式

使用熱重載模式進行開發，代碼修改後自動重載：

```bash
epsdk run main.py --reload
```

### 調試技巧

在 `config/config.toml` 中啟用 DEBUG 或 TRACE 級別日誌：

```toml
[ErisPulse.logger]
# DEBUG: 輸出模塊加載、路由註冊等開發調試信息
# TRACE: 最低級別，輸出事件分發、存儲寫入、懶加載等框架內部詳細流程
level = "DEBUG"
```

## 發布你的模組

完整的發布流程請參考 [發布與模組商店指南](publishing.md)，包括 PyPI 發布步驟、ErisPulse 模組商店提交流程等。

## 相關文件

- [標準規範](../standards/) - 確保相容性的技術標準
- [平台特性指南](../platform-guide/) - 了解各平台配接器的特性