# CLI 扩展開發入門

> [!TIP]  
> **何時需要閱讀本文**：當你想要為 `epsdk` 加入一個子命令（專案運維、腳手架、診斷、發布工具），並在安裝套件後即可出現在幫助訊息中。若只想使用現有的命令則可跳過，請參考[CLI 參考](../../user-guide/cli-reference.md)。

依照本文完成後，你將會得到一個可用的外部命令 `epsdk <你的命令>`。

## 使用 epsdk create 生成

SDK 腳手架會直接生成與模板倉庫相同標準的骨架（Command 子類、入口點聲明、離線測試與手動預覽腳本）：

```bash
epsdk create cli -n MyCommand
```

互動模式下，使用 `epsdk create` 選擇 `3. CLI` 等效。生成的目錄為 `MyCommand/`，命令實現在 `src/erispulse_my_command/command.py`，`pyproject.toml` 已聲明 `erispulse.cli.commands` 入口點；按下文的重命名清單替換命令名與類路徑即可。

## 從模板開始

```bash
git clone https://github.com/ErisPulse/ErisPulse-CliTemplate.git my-cli
cd my-cli
```

骨架結構：

```
my-cli/
├── pyproject.toml                          # entry-points 組 erispulse.cli.commands
├── src/erispulse_cli_template/
│   ├── __init__.py                         # __version__
│   └── command.py                          # DemoCommand(Command)
└── tests/
    ├── test_command.py                     # 離線單元測試
    └── manual/preview.py                   # 本地預覽，不依賴入口點掃描
```

## 改名清單

| 位置 | 模板值 | 改成 |
|---|---|---|
| 包目錄 / `pyproject.toml` 的 `name` | `erispulse_cli_template` / `ErisPulse-CliTemplate` | 你的套件名 |
| 命令類別 `name` | `demo` | 你的子命令名 |
| `aliases` | `["dm"]` | 你的簡寫 |
| `pyproject.toml` entry-point 鍵與值 | `demo = "erispulse_cli_template.command:DemoCommand"` | 指向你的類別 |

## 實現命令

`add_arguments` 僅註冊參數，`execute` 僅執行，兩者都是同步方法：

```python
from argparse import ArgumentParser, Namespace

from ErisPulse.CLI.base import Command


class HelloCommand(Command):
    name = "hello"
    description = "打印問候"
    aliases = ["hi"]
    category = "misc"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--name", default="ErisPulse", help="稱呼")

    def execute(self, args: Namespace) -> None:
        print(f"你好，{args.name}")
```

## 聲明入口點

```toml
[project.entry-points."erispulse.cli.commands"]
hello = "erispulse_cli_hello.command:HelloCommand"
```

入口點可以指向 `Command` 子類，也可以指向包含多個 `Command` 子類的模組——後者會將模組內的所有子類逐一註冊。

## 安裝並驗證

```bash
pip install -e .
epsdk hello --name 世界
epsdk hi --name 世界
epsdk --help
```

幫助主表會依 `category` 分類，你的指令會出現在對應的分類下。

## 本地預覽

不裝包也能看命令樣式（模板內建，屬手動腳本，不進 CI）：

```bash
PYTHONPATH=src python tests/manual/preview.py hello --name 世界
PYTHONPATH=src python tests/manual/preview.py hello --help
```

## 下一步

- 想搞清 category 取值、發現機制、軟依賴與 i18n 回落 → [CLI 扩展核心概念](core-concepts.md)
- 命令要發布給別人用 → [CLI 扩展最佳實踐](best-practices.md)
- 只想查現有命令怎麼用 → [CLI 參考](../../user-guide/cli-reference.md)