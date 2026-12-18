# 存储驱动开发入门

> [!TIP]
> **什么时候需要读这篇**：当你要给 ErisPulse 接一个新的存储后端（自研数据库、Redis、云存储），让 `sdk.storage` 直接说你的后端、业务代码零改动。只用 sqlite / mysql / postgres 则跳过，看[存储后端](../../advanced/storage-backends.md)。

跟着这篇走完，你会得到一个装包即注册、改配置即启用的存储驱动。

## 用 epsdk create 生成

SDK 脚手架直接生成与模板仓同口径的骨架（ConfigClass / I18nClass / Dialect / Storage 四件套 + register、入口点声明与离线测试）：

```bash
epsdk create driver -n MyStorage --driver-category storage
```

交互模式 `epsdk create` 选 `4. Driver` 后再选 `1. Storage` 等效。驱动类目 `client` / `server` 规划中，选择后提示暂未开放、不生成项目。生成目录 `MyStorage/`：驱动实现在 `src/erispulse_my_storage/driver.py`，按下文改名清单替换注册名与方言细节即可。

## 从模板开始

模板仓已备齐骨架、离线测试与 CI 门禁：

```bash
git clone https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate.git my-storage
cd my-storage
```

骨架结构：

```
my-storage/
├── pyproject.toml                          # entry-points 组 erispulse.driver.storage
├── src/erispulse_storage_template/
│   ├── __init__.py                         # 导入即调用 register()
│   └── driver.py                           # ConfigClass + I18nClass + Dialect + Storage
└── tests/                                  # 离线单元测试（不连数据库）
```

## 改名清单

四处名字必须一致，改一处漏一处就会注册不上或读不到配置：

| 位置 | 模板值 | 改成 |
|---|---|---|
| 包目录 / `pyproject.toml` 的 `name` | `erispulse_storage_template` / `ErisPulse-StorageDriverTemplate` | 你的包名 |
| `TemplateDialect.name` | `template` | 注册名（如 `mydb`） |
| `pyproject.toml` entry-point 键 | `template` | 同上注册名 |
| i18n 键路径 | `core.storage.cfg.template.*` | `core.storage.cfg.<注册名>.*` |

注册名同时是配置节名：`ErisPulse.storage.<注册名>`。

## 声明驱动依赖

数据库客户端依赖由你的包声明、随包安装，框架不在运行时安装任何依赖：

```toml
[project]
dependencies = [
    "ErisPulse>=x.y.z,<3",
    "your-db-client>=x.y.z",
]

[project.entry-points."erispulse.driver.storage"]
mydb = "erispulse_storage_mydb"
```

方言里用 `driver_module` 声明客户端的导入名，缺失时框架报错并附安装指引：

```python
class MyDialect(SQLDialect):
    name = "mydb"
    driver_module = "your_db_client"
```

## 安装并启用

```bash
pip install -e .
```

`config/config.toml`：

```toml
[ErisPulse.storage]
backend = "mydb"

[ErisPulse.storage.mydb]
host = "127.0.0.1"
port = 5432
database = "erispulse"
```

配置项由你的 `ConfigClass` 声明，没写的项取字段默认值。

## 验证注册

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # 含 'mydb' 即注册成功
```

业务代码一律走门面，不 import 后端类：

```python
from ErisPulse import sdk

await sdk.storage.aset("greeting", {"hello": "world"})
value = await sdk.storage.aget("greeting")
```

## 下一步

- 想搞清注册名 / 方言 / 配置节 / i18n 键之间的契约，或要实现连接池与执行漏斗 → [驱动核心概念](core-concepts.md)
- 驱动要发布给别人用，或真机行为与预期对不上 → [驱动最佳实践](best-practices.md)
- 只想知道现有后端怎么选、连接参数怎么填 → [存储后端](../../advanced/storage-backends.md)