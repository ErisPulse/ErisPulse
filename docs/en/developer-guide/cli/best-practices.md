# Best Practices for CLI Extensions

> [!TIP]
> **When to read this**: When your command is intended for public release or when maintaining backward compatibility of a published command. If you just want to get your command running first, see [Getting Started with CLI Extension Development](getting-started.md).

## Compatibility First

Published command names, aliases, parameter names, and output structures are external contracts:

- Command names and aliases are not changed or deleted; if a name needs to be changed, add a new command and retain the old name for a transitional version.
- Parameters only add new ones without changing the semantics; new parameters are given default values so that old calls remain unchanged and usable.
- The `--json` output structure only adds fields, without changing field names or types.
- Behavior changes are introduced through new switches, without silently changing default behavior.

## Testing Offline

Unit tests disable real network requests, user config reading, and hard-coded real credentials. Command parameter registration and execution are purely local operations, allowing offline assertions:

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
    args = parser.parse_args(["--name", "world"])
    assert args.name == "world"


def test_execute(capsys):
    HelloCommand().execute(Namespace(name="world"))
    assert "world" in capsys.readouterr().out
```

Both normal and exceptional paths are treated equally: missing parameters, invalid values, and uninstalled frameworks must all have assertions. Fix bugs only after having a failing test.

Manual preview scripts go into `tests/manual/`, excluded from CI by `collect_ignore` in conftest.

## Entry Point Contract

The `entry-point` key matches the `name` of the command, with its value pointing to the actual class path. After renaming, first verify that the entry point is resolvable:

```python
import importlib

module, _, attr = "erispulse_cli_hello.command:HelloCommand".partition(":")
cls = getattr(importlib.import_module(module), attr)
assert cls.name == "hello"
```

## Version and Release

The version number is consistent in three places: `pyproject.toml`, the package's `__version__`, and `CHANGELOG.md`. The CHANGELOG records net differences, and entries for updates within the same theme are finalized as the final form.

Releases are triggered via GitHub Release to PyPI (trusted publisher), without local uploads. Before the first release of a new package, a pending publisher must be configured on PyPI (the owner / repo / workflow name must match the repository).

## Repository Access Control

Each active repository must have lint + test + build gates, with the default branch CI green and blocking. The template repository already includes `.github/workflows/`; after renaming, you can continue using it as-is.

## Next Steps

- Forgot the details about contracts and discovery mechanisms → [Core Concepts of CLI Extensions](core-concepts.md)
- The process of publishing to the module store → [Publishing and Module Store Guide](../publishing.md)
- Want to reference how official built-in commands are written → [CLI Reference](../../user-guide/cli-reference.md)