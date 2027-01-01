# Getting Started with Storage Driver Development

> [!TIP]
> **When to read this**: When you need to integrate a new storage backend (custom database, Redis, cloud storage) into ErisPulse, allowing `sdk.storage` to directly use your backend with zero changes to your business code. If you only use sqlite / mysql / postgres, skip this and read [Storage Backends](../../advanced/storage-backends.md).

By following this guide, you will obtain a storage driver that registers upon installation and activates with configuration changes.

## Generate with epsdk create

The SDK scaffolding directly generates a skeleton that matches the template repository (the four components: ConfigClass / I18nClass / Dialect / Storage, plus register, entry point declaration, and offline testing):

```bash
epsdk create driver -n MyStorage --driver-category storage
```

The interactive mode `epsdk create`, selecting `4. Driver` and then `1. Storage`, is equivalent. The driver categories `client` / `server` are under planning; selecting them will prompt that the feature is not yet available and will not generate a project. The generated directory is `MyStorage/`: the driver implementation is in `src/erispulse_my_storage/driver.py`, and you can replace the registration name and dialect details according to the renaming checklist below.

## Getting Started with a Template

The template repository is ready with the skeleton, offline tests, and CI gate:

```bash
git clone https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate.git my-storage
cd my-storage
```

Skeleton structure:

```
my-storage/
├── pyproject.toml                          # entry-points group erispulse.driver.storage
├── src/erispulse_storage_template/
│   ├── __init__.py                         # Imports register()
│   └── driver.py                           # ConfigClass + I18nClass + Dialect + Storage
└── tests/                                  # Offline unit tests (no database connection)
```

## Renaming Checklist

Four names must be consistent; if you change one but miss another, registration will fail or the configuration will not be read:

| Location | Template Value | Change To |
|---|---|---|
| Package Directory / `pyproject.toml`'s `name` | `erispulse_storage_template` / `ErisPulse-StorageDriverTemplate` | Your package name |
| `TemplateDialect.name` | `template` | Registration name (e.g., `mydb`) |
| `pyproject.toml` entry-point key | `template` | Same registration name |
| i18n key path | `core.storage.cfg.template.*` | `core.storage.cfg.<registration name>.*` |

The registration name is also the configuration section name: `ErisPulse.storage.<registration name>`.

## Declare Driver Dependencies

Database client dependencies are declared by your package and installed along with the package; the framework does not install any dependencies at runtime:

```toml
[project]
dependencies = [
    "ErisPulse>=x.y.z,<3",
    "your-db-client>=x.y.z",
]

[project.entry-points."erispulse.driver.storage"]
mydb = "erispulse_storage_mydb"
```

In the dialect, use `driver_module` to declare the import name of the client. If it is missing, the framework will raise an error and provide installation instructions:

```python
class MyDialect(SQLDialect):
    name = "mydb"
    driver_module = "your_db_client"
```

## Install and Enable

```bash
pip install -e .
```

`config/config.toml`:

```toml
[ErisPulse.storage]
backend = "mydb"

[ErisPulse.storage.mydb]
host = "127.0.0.1"
port = 5432
database = "erispulse"
```

Configuration items are declared by your `ConfigClass`. Items not specified will use the default value of the field.

## Validation of Registration

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # Registration successful if 'mydb' is included
```

Business code should always use the facade and not import backend classes directly:

```python
from ErisPulse import sdk

await sdk.storage.aset("greeting", {"hello": "world"})
value = await sdk.storage.aget("greeting")
```

## Next Steps

- To understand the contract between registration names / dialects / configuration sections / i18n keys, or to implement connection pooling and execution throttling → [Core Driver Concepts](core-concepts.md)
- If the driver is to be released for others to use, or if the actual device behavior does not match expectations → [Driver Best Practices](best-practices.md)
- If you only want to know how to choose existing backends and how to fill in connection parameters → [Storage Backends](../../advanced/storage-backends.md)