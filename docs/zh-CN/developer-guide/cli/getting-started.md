# CLI 扩展开发入门

> [!TIP]
> **什么时候需要读这篇**：当你要给 `epsdk` 加一个子命令（项目运维、脚手架、诊断、发布工具），装包即出现在帮助里。只想用现有命令则跳过，看[CLI 参考](../../user-guide/cli-reference.md)。

跟着这篇走完，你会得到一个 `epsdk <你的命令>` 可用的外部命令。

## 用 epsdk create 生成

SDK 脚手架直接生成与模板仓同口径的骨架（Command 子类、入口点声明、离线测试与手工预览脚本）：

```bash
epsdk create cli -n MyCommand
```

交互模式 `epsdk create` 选 `3. CLI` 等效。生成目录 `MyCommand/`：命令实现在 `src/erispulse_my_command/command.py`，`pyproject.toml` 已声明 `erispulse.cli.commands` 入口点；按下文改名清单替换命令名与类路径即可。

## 从模板开始

```bash
git clone https://github.com/ErisPulse/ErisPulse-CliTemplate.git my-cli
cd my-cli
```

骨架结构：

```
my-cli/
├── pyproject.toml                          # entry-points 组 erispulse.cli.commands
├── src/erispulse_cli_template/
│   ├── __init__.py                         # __version__
│   └── command.py                          # DemoCommand(Command)
└── tests/
    ├── test_command.py                     # 离线单元测试
    └── manual/preview.py                   # 本地预览，不依赖入口点扫描
```

## 改名清单

| 位置 | 模板值 | 改成 |
|---|---|---|
| 包目录 / `pyproject.toml` 的 `name` | `erispulse_cli_template` / `ErisPulse-CliTemplate` | 你的包名 |
| 命令类 `name` | `demo` | 你的子命令名 |
| `aliases` | `["dm"]` | 你的简写 |
| `pyproject.toml` entry-point 键与值 | `demo = "erispulse_cli_template.command:DemoCommand"` | 指向你的类 |

## 实现命令

`add_arguments` 只注册参数，`execute` 只执行，两者都是同步方法：

```python
from argparse import ArgumentParser, Namespace

from ErisPulse.CLI.base import Command


class HelloCommand(Command):
    name = "hello"
    description = "打印问候"
    aliases = ["hi"]
    category = "misc"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--name", default="ErisPulse", help="称呼")

    def execute(self, args: Namespace) -> None:
        print(f"你好，{args.name}")
```

## 声明入口点

```toml
[project.entry-points."erispulse.cli.commands"]
hello = "erispulse_cli_hello.command:HelloCommand"
```

入口点可指向 `Command` 子类，也可指向含多个 `Command` 子类的模块——后者会把模块内所有子类逐个注册。

## 安装并验证

```bash
pip install -e .
epsdk hello --name 世界
epsdk hi --name 世界
epsdk --help
```

帮助主表按 `category` 分组，你的命令出现在对应分组下。

## 本地预览

不装包也能看命令样式（模板自带，属手工脚本，不进 CI）：

```bash
PYTHONPATH=src python tests/manual/preview.py hello --name 世界
PYTHONPATH=src python tests/manual/preview.py hello --help
```

## 下一步

- 想搞清 category 取值、发现机制、软依赖与 i18n 回落 → [CLI 扩展核心概念](core-concepts.md)
- 命令要发布给别人用 → [CLI 扩展最佳实践](best-practices.md)
- 只想查现有命令怎么用 → [CLI 参考](../../user-guide/cli-reference.md)