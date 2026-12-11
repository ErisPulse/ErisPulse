# CLI 扩展核心概念

> [!TIP]
> **何時需要閱讀本文**：當你已成功運行模板，並希望了解命令分類、入口點發現順序、框架軟依賴探測與文案 i18n 回落機制。若尚未成功運行模板，請先閱讀[CLI 扩展开发入门](getting-started.md)。

## Command 契約

| 成員 | 必填 | 說明 |
|---|---|---|
| `name` | 是 | 子命令名，`epsdk <name>` |
| `description` | 是 | 幫助文本，同時是 `help` 屬性的返回值 |
| `aliases` | 否 | 簡寫列表，如 `["i", "add"]` |
| `category` | 否 | 主幫助分組標識，空字串歸入 `misc` |
| `add_arguments(parser)` | 是 | 只註冊參數，不執行副作用 |
| `execute(args)` | 是 | 同步方法，接收解析後的 `Namespace` |

`category` 取值：

| 值 | 歸類 |
|---|---|
| `project` | 項目級操作 |
| `components` | 適配器 / 模組 / 驅動等組件管理 |
| `config` | 配置讀寫 |
| `misc` | 其它（預設） |

## 發現機制

`epsdk` 啟動時會同時使用兩條發現路徑：

1. 內建命令：包內掃描 `ErisPulse/CLI/commands/`
2. 外部命令：掃描 entry-points 組 `erispulse.cli.commands`

外部入口點的值可以是 `Command` 子類，也可以是模組；指向模組時，模組內所有 `Command` 子類會被逐一實例化註冊。

載入失敗不會中斷 CLI：入口點導入失敗、實例化失敗會分別打印警告並跳過該命令，其餘命令照常可用。

命令名在註冊表內是互斥的，與內建命令同名會發生衝突——取名前請先 `epsdk --help` 查閱一遍。

## 框架軟依賴

CLI 扩展不硬绑定框架版本：`dependencies` 留空，運行時探測。這樣框架未安裝時包仍可導入，便於離線測試。

```python
def _framework_version() -> str:
    try:
        from ErisPulse import __version__ as fw_version
    except Exception:
        return "unknown"
    return str(fw_version)
```

用到新 API 時在文件中註明最低版本，不在運行時做版本分支兜底。

## 文案 i18n

文案集中在鍵表，缺語言回落 `en`，不散落硬編碼：

```python
_I18N = {
    "greeting": {"zh-CN": "你好，{name}", "en": "Hello, {name}"},
}


def _t(key: str, lang: str, **fmt: str) -> str:
    table = _I18N.get(key, {})
    text = table.get(lang) or table.get("en") or key
    return text.format(**fmt) if fmt else text
```

語言來源優先取用戶顯式參數，其次框架語言設定。

## 輸出與退出

`execute` 內使用 `print` 或框架 `console` 進行輸出；結構化輸出提供給 `--json` 開關，便於腳本使用。`execute` 不得拋出未捕獲的例外——失敗路徑會列印可讀的錯誤訊息並返回，不會讓 traceback 直接丟給使用者。

## 下一步

- 想按步驟把命令跑起來 → [CLI 扩展開發入門](getting-started.md)
- 命令要發布、要保兼容 → [CLI 扩展最佳實踐](best-practices.md)
- 想查內置命令的參數與行為 → [CLI 參考](../../user-guide/cli-reference.md)