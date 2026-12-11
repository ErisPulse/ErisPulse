# CLI 扩展最佳實踐

> [!TIP]
> **什麼時候需要閱讀本文**：當你的命令要發布給別人使用，或要確保已發布命令的相容性。只想先讓命令運行起來，請先看[CLI 扩展开发入门](getting-started.md)。

## 相容性優先

已發布的命令名、別名、參數名與輸出結構是對外契約：

- 命令名與別名不改、不刪；要換名就加新命令，舊名保留一個過渡版本
- 參數只增不改語義；新增參數給預設值，舊呼叫零變動可用
- `--json` 輸出結構只增欄位，不改欄位名與類型
- 行為變更走新開關，不靜默改預設行為

## 測試離線

單元測試禁真實網路請求、禁讀用戶 config、禁硬編碼真實憑證。命令的參數註冊與執行是純本地行為，可離線斷言：

```python
from argparse import ArgumentParser, Namespace

from erispulse_cli_hello.command import HelloCommand


def test_metadata():
    cmd = HelloCommand()
    assert cmd.name == "hello"
    assert cmd.description


def test_add_arguments():
    parser = ArgumentParser()
    HelloCommand().add_arguments(parser)
    args = parser.parse_args(["--name", "世界"])
    assert args.name == "世界"


def test_execute(capsys):
    HelloCommand().execute(Namespace(name="世界"))
    assert "世界" in capsys.readouterr().out
```

異常路徑與正常路徑同等對待：缺參數、非法取值、框架未安裝都要有斷言。修 bug 先有紅測試。

手動預覽腳本入 `tests/manual/`，由 conftest `collect_ignore` 排除，不進 CI。

## 入口點契約

entry-point 鍵與命令 `name` 保持一致，值指向真實的類路徑。改名後先驗證入口點可解析：

```python
import importlib

module, _, attr = "erispulse_cli_hello.command:HelloCommand".partition(":")
cls = getattr(importlib.import_module(module), attr)
assert cls.name == "hello"
```

## 版本與發布

版本號三處一致：`pyproject.toml`、包內 `__version__`、`CHANGELOG.md`。CHANGELOG 記淨差異，同主題更新既有條目為最終形態。

發布走 GitHub Release 觸發 PyPI（trusted publisher），不本地上傳。新包首次發布前需在 PyPI 配置 pending publisher（owner / repo / workflow 名三者與倉庫一致）。

## 倉庫門禁

每個活躍倉庫須有 lint + test + build 門禁，預設分支 CI 綠且阻斷。模板倉已帶 `.github/workflows/`，改名後沿用即可。

## 下一步

- 契約與發現機制細節忘了 → [CLI 扩展核心概念](core-concepts.md)
- 發布到模組商店的流程 → [發布與模組商店指南](../publishing.md)
- 想參考官方內建命令怎麼寫 → [CLI 參考](../../user-guide/cli-reference.md)