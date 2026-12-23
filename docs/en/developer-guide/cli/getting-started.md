# Getting Started with CLI Extension Development

> [!TIP]
> **When to read this**: When you want to add a subcommand (project operations, scaffolding, diagnostics, publishing tools) to `epsdk` that appears in the help when installed. If you only want to use existing commands, skip this and see [CLI Reference](../../user-guide/cli-reference.md).

Following this guide, you will have a new external command `epsdk <your command>` available.

## Generating with `epsdk create`

The SDK scaffolding directly generates a skeleton in the same format as the template repository (Command subclass, entry point declaration, offline testing and manual preview scripts):

```bash
epsdk create cli -n MyCommand
```

In interactive mode, selecting `3. CLI` in `epsdk create` is equivalent. The generated directory `MyCommand/` contains the command implementation in `src/erispulse_my_command/command.py`, and `pyproject.toml` already declares the `erispulse.cli.commands` entry point. Just follow the renaming checklist below to replace the command name and class path.

## Starting from the Template

```bash
git clone https://github.com/ErisPulse/ErisPulse-CliTemplate.git my-cli
cd my-cli
```

The skeleton structure is as follows:

```
my-cli/
├── pyproject.toml                          # entry-points group erispulse.cli.commands
├── src/erispulse_cli_template/
│   ├── __init__.py                         # __version__
│   └── command.py                          # DemoCommand(Command)
└── tests/
    ├── test_command.py                     # Offline unit tests
    └── manual/preview.py                   # Local preview, does not depend on entry point scanning
```

## Renaming Checklist

| Location | Template Value | Replace With |
|---|---|---|
| Package directory / `pyproject.toml`'s `name` | `erispulse_cli_template` / `ErisPulse-CliTemplate` | Your package name |
| Command class `name` | `demo` | Your subcommand name |
| `aliases` | `["dm"]` | Your short names |
| `pyproject.toml` entry-point key and value | `demo = "erispulse_cli_template.command:DemoCommand"` | Point to your class |

## Implementing the Command

`add_arguments` only registers arguments, and `execute` only executes; both are synchronous methods:

```python
from argparse import ArgumentParser, Namespace

from ErisPulse.CLI.base import Command


class HelloCommand(Command):
    name = "hello"
    description = "Print a greeting"
    aliases = ["hi"]
    category = "misc"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--name", default="ErisPulse", help="Name to greet")

    def execute(self, args: Namespace) -> None:
        print(f"Hello, {args.name}")
```

## Declaring the Entry Point

```toml
[project.entry-points."erispulse.cli.commands"]
hello = "erispulse_cli_hello.command:HelloCommand"
```

The entry point can point to a `Command` subclass or to a module containing multiple `Command` subclasses—the latter will register all subclasses within the module individually.

## Installing and Verifying

```bash
pip install -e .
epsdk hello --name World
epsdk hi --name World
epsdk --help
```

The main help table groups by `category`, and your command appears under the corresponding group.

## Local Preview

You can preview the command style without installing the package (provided by the template, manual script, not included in CI):

```bash
PYTHONPATH=src python tests/manual/preview.py hello --name World
PYTHONPATH=src python tests/manual/preview.py hello --help
```

## Next Steps

- To understand `category` values, discovery mechanism, soft dependencies, and i18n fallback → [Core Concepts of CLI Extensions](core-concepts.md)
- If your command is intended for public release → [Best Practices for CLI Extensions](best-practices.md)
- If you only want to check how existing commands are used → [CLI Reference](../../user-guide/cli-reference.md)