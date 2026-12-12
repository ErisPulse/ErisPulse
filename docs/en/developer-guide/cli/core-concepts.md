# Core Concepts of CLI Extensions

> [!TIP]
> **When to read this**: When you have already run through the template and want to understand command categorization, entry point discovery order, framework soft dependency detection, and i18n fallback for documentation. If you haven't run through the template yet, first see [Getting Started with CLI Extension Development](getting-started.md).

## Command Contract

| Member | Required | Description |
|---|---|---|
| `name` | Yes | Subcommand name, `epsdk <name>` |
| `description` | Yes | Help text, also the return value of the `help` attribute |
| `aliases` | No | List of abbreviations, such as `["i", "add"]` |
| `category` | No | Main help group identifier; empty string falls into `misc` |
| `min_sdk_version` | No | Class attribute, minimum required SDK version at runtime (scaffold floor `2.13.0.dev0`); `epsdk` validates during loading, errors and skips registration if not met |
| `add_arguments(parser)` | Yes | Only registers arguments, does not perform side effects |
| `execute(args)` | Yes | Synchronous method, receives parsed `Namespace` |

`category` values:

| Value | Classification |
|---|---|
| `project` | Project-level operations |
| `components` | Adapter/module/driver component management |
| `config` | Configuration reading and writing |
| `misc` | Other (default) |

## Discovery Mechanism

When `epsdk` starts, two discovery paths are used in parallel:

1. Built-in commands: Scanning within the package at `ErisPulse/CLI/commands/`
2. External commands: Scanning entry points group `erispulse.cli.commands`

The value of external entry points can be a subclass of `Command`, or a module; when pointing to a module, all `Command` subclasses within the module are instantiated and registered one by one.

CLI loading does not stop on errors: warnings are printed and the command is skipped if the entry point import fails or instantiation fails, while other commands remain available.

Before registering external commands, the `min_sdk_version` declaration is validated (consistent with modules/adapters): if not satisfied, an error is raised and the command is skipped; if not declared, it is allowed.

Command names must be unique in the registry; conflicts occur if they share a name with built-in commands — check `epsdk --help` before naming.

## Framework Soft Dependencies

CLI extensions do not hard-bind to framework versions: `dependencies` is left empty, and the version is detected at runtime. This allows the package to be imported even when the framework is not installed, facilitating offline testing.

```python
def _framework_version() -> str:
    try:
        from ErisPulse import __version__ as fw_version
    except Exception:
        return "unknown"
    return str(fw_version)
```

When new APIs are used, the minimum required version is noted in the documentation, and version branching fallbacks are not implemented at runtime.

## i18n for Text Content

Text content is centralized in key tables, with a fallback to `en` if a language is missing, avoiding scattered hardcoded strings:

```python
_I18N = {
    "greeting": {"zh-CN": "你好，{name}", "en": "Hello, {name}"},
}


def _t(key: str, lang: str, **fmt: str) -> str:
    table = _I18N.get(key, {})
    text = table.get(lang) or table.get("en") or key
    return text.format(**fmt) if fmt else text
```

Language selection prioritizes the user's explicit parameter, falling back to the framework's language setting if not provided.

## Output and Exit

Use `print` or the framework `console` for output within `execute`; structured output is provided via the `--json` flag, making it convenient for scripts to consume. The `execute` function must not throw uncaught exceptions—on failure paths, print readable errors and return, preventing tracebacks from being directly exposed to the user.

## Next Steps

- Want to run the commands step-by-step → [Getting Started with CLI Extension Development](getting-started.md)
- Commands need to be released and remain compatible → [CLI Extension Best Practices](best-practices.md)
- Want to check the parameters and behaviors of built-in commands → [CLI Reference](../../user-guide/cli-reference.md)