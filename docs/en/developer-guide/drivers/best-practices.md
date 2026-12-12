# Storage Driver Best Practices

> [!TIP]
> **When to read this**: When your driver is ready for public release, or when CI fails with red lights, or when real device behavior does not match your expectations. If you just want to get the driver running, first see [Getting Started with Driver Development](getting-started.md).

## Testing Offline

Unit tests disable real database connections, real network requests, and reading user configs. Registration and declaration are purely in-memory operations, allowing offline assertions:

```python
import importlib

import erispulse_storage_mydb  # Importing registers it

storage_mod = importlib.import_module("ErisPulse.Core.storage")


def test_registered():
    assert "mydb" in storage_mod.get_registered_backends()


def test_config_defaults():
    from erispulse_storage_mydb import MyConfig

    cfg = MyConfig()
    assert cfg.host == "127.0.0.1"
```

The `ErisPulse.Core.storage` attribute is masked by a singleton; use `importlib.import_module` to access the actual submodule.

Both abnormal and normal paths are treated equally: connection failures, missing drivers, and unregistered backends must all have corresponding assertions. Fix bugs only after writing a failing test.

## Device Verification

Device scripts are placed in `tests/manual/` and excluded from CI by `collect_ignore` in `conftest.py`:

```
tests/
├── conftest.py          # collect_ignore = ["manual"]
├── test_driver.py       # Offline
└── manual/
    └── verify_mydb.py   # Device: table creation / read/write / transactions / disconnection cooldown
```

Device tests must cover at least: KV read/write, table queries, transaction commit and rollback, fast failure and cooldown recovery after disconnection, and concurrent write lock contention.

## Dependencies and Compatibility

- Declare the compatibility range `ErisPulse>=x.y.z,<3`; the scaffold floor is `2.13.0.dev0` (driving entry point scanning and loading period `min_sdk_version` check for the 2.13 contract), and pip specifications explicitly including the dev number accept pre-release versions.
- Declare `min_sdk_version` at the package/module level: if the user environment SDK is too low, the framework will explicitly report an error and skip loading during the loading period; if not declared, it will be allowed.
- Database client dependencies are declared with the package; the framework does not install dependencies at runtime.
- Published configuration keys must not be renamed or have their semantics changed; new items are given default values, and old configurations remain usable without any changes.
- Once a registered name is published, it is fixed; renaming it is equivalent to switching the backend.

## Version and Release

The version number is consistent in three places: `pyproject.toml`, the package's `__version__` within, and `CHANGELOG.md`. The CHANGELOG records net changes, and existing entries for updates under the same theme are finalized.

Releases are triggered via GitHub Release to PyPI (trusted publisher), without local upload:

```bash
git tag vx.y.z
git push origin vx.y.z
gh release create vx.y.z --title "vx.y.z" --notes-from-tag
```

Before the first release of a new package, configure pending publisher in PyPI (owner / repo / workflow name must match the repository).

## Repository Access Control

Each active repository must have lint + test + build gates, with the default branch CI green and blocking. The template repository already includes `.github/workflows/`; after renaming, you can continue using it as-is.

## Next Steps

- Forgot the details about contracts and hooks? → [Core Driver Concepts](core-concepts.md)
- Want to know how the official drivers are implemented? → [ErisPulse-Storage-MySQL](https://github.com/ErisPulse/ErisPulse-Storage-MySQL) / [ErisPulse-Storage-Postgres](https://github.com/ErisPulse/ErisPulse-Storage-Postgres)
- Process for publishing to the module store? → [Publishing and Module Store Guide](../publishing.md)
- Backend selection and connection parameters from the user's perspective? → [Storage Backends](../../advanced/storage-backends.md)