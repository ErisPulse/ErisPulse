# 存储驱动核心概念

> [!TIP]
> **什么时候需要读这篇**：当你已跑通模板，要搞清注册名 / 方言名 / 配置节 / i18n 键之间的契约，或要实现连接池、事务连接与语句执行漏斗。还没跑通模板先看[驱动开发入门](getting-started.md)。

## 注册与发现

后端经注册表发现，不限于内置三种。内置 sqlite 导入时自注册；mysql / postgres 由独立官方包（`ErisPulse-Storage-MySQL` / `ErisPulse-Storage-Postgres`）经 entry-points 注册，外部后端与内置后端地位相同。

| Item / 项 | Description / 说明 |
|---|---|
| 注册 / Register | 包模块导入时调用 `register_storage_backend(name, cls)`；`ErisPulse.storage.backend` 填注册名即启用 |
| 发现 / Discovery | `pyproject.toml` 声明 entry-points 组 `erispulse.driver.storage`（第二字段 driver、第三字段类目；旧组 `erispulse.storage.backends` 兼容扫描），框架创建存储实例前扫描并加载 |
| 版本声明 / min_sdk_version | 包模块级属性 `min_sdk_version = "x.y.z"`（脚手架地板 `2.13.0.dev0`）；框架加载期校验，不满足时明确报错并跳过加载，未声明放行 |
| 名字一致 / Naming | 注册名 = `dialect.name` = 配置节名 `ErisPulse.storage.<注册名>`，三处一致 |
| 未注册的后端 | 报错并列出当前可用后端，不静默回落 sqlite |

注册表查询：

```python
from ErisPulse.Core.storage import (
    get_backend_config_class,
    get_backend_schema,
    get_registered_backends,
)

print(get_registered_backends())        # 已注册后端名
print(get_backend_schema("mydb"))       # 配置声明渲染出的表单 schema
print(get_backend_config_class("mydb")) # ConfigClass 本身
```

## 四件套契约

一个 SQL 驱动由四个声明组成，框架按声明生成配置模板、面板表单与翻译键：

| 声明 | 基类 | 作用 |
|---|---|---|
| `ConfigClass` | `BaseConfig`（dataclass） | 字段即配置项，默认值 / 描述 / 控件由此声明；配置节 `ErisPulse.storage.<注册名>` |
| `I18nClass` | `BaseI18n` | 翻译键声明，注册时自动登记；未显式指定 `key` 的键取 `core.storage.cfg.<注册名>.<属性名>`，i18n 域 `storage.<注册名>` |
| `dialect` | `SQLDialect` 实例 | 注册名、驱动导入名、占位符风格、列类型、UPSERT 与 DDL |
| `Storage` | `SQLStorageBase` | 连接管理与执行漏斗；类属性挂 `ConfigClass` / `I18nClass` / `dialect` |

配置字段的描述引用 i18n 键，控件与分组写在 `metadata`：

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey


class MyI18nKeys(BaseI18n):
    host = I18nKey(default="Host", zh_CN="主机", zh_TW="主機", en="Host", ja="ホスト", ru="Хост")


@dataclass
class MyConfig(BaseConfig):
    host: str = field(
        default="127.0.0.1",
        metadata={
            "description": {"i18n": "core.storage.cfg.mydb.host", "default": "Host"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
```

完整可运行骨架见模板仓 `src/erispulse_storage_template/driver.py`。

## 方言要覆写什么

| 成员 | 默认 | 何时覆写 |
|---|---|---|
| `name` | `""` | 必填，注册名 |
| `extra_name` | `""` | 兼容旧配置节名时填 |
| `driver_module` | `""`（零依赖内置驱动） | 需要第三方客户端时填其导入名 |
| `translate_sql(sql)` | 原样返回 | 通用 `?` 占位符转平台风格（`%s` / `$1..$n`） |
| `quote(name)` | `"name"` | 平台标识符引用风格不同（反引号 / 方括号） |
| `key_column_type` / `value_column_type` | `TEXT` / `TEXT` | KV 表主键需要长度限制或二进制类型 |
| `kv_table_ddl(...)` / `upsert_kv_sql(...)` | 通用建表与 UPSERT | 平台语法不同（`ON CONFLICT` / `ON DUPLICATE KEY`） |

## 连接与执行漏斗

`SQLStorageBase` 把平台相关部分收敛成七个钩子，其余（KV / 表查询 / 事务编排 / 失败语义）由基类提供：

| 钩子 | 职责 |
|---|---|
| `_create_loop_resource()` | 建当前事件循环的连接池 |
| `_destroy_loop_resource(resource)` | 关池 |
| `_acquire_resource_conn(resource)` | 从池取连接 |
| `_release_resource_conn(resource, conn)` | 还连接 |
| `_open_txn_conn()` | 开事务专用连接 |
| `_close_txn_conn(conn)` | 关事务连接 |
| `_exec_query_on(kind, sql, params, conn)` | 语句执行漏斗，按 kind 分派读 / 写 |

配置在 `__init__` 内经 `self._load_backend_config()` 读取，得到 `ConfigClass` 实例。

## 能力声明

| 类属性 | 默认 | 含义 |
|---|---|---|
| `_SUPPORTS_THREAD_BRIDGE` | `False` | 真并发后端：sync-in-async 调用走有界线程池桥接 |
| `_SUPPORTS_CONN_ROUTING` | `False` | 同步事务连接路由 |

## 故障软降级

连接失败不阻塞、不崩溃框架：建池重试耗尽后进入冷却期，期间存储操作快速失败，冷却结束自动重连试探，并派发 `storage.unreachable` / `storage.recovered` 事件。连接参数变更需重启生效。这套语义由基类提供，驱动只负责如实抛出连接异常。

## 非 SQL 后端

Redis 一类 KV 后端继承 `BaseStorage` 实现异步 KV 接口后，可直接用 `KVQueryBuilder` 获得链式表查询能力（内存过滤，适合中小数据量）。

## 下一步

- 想按步骤把驱动跑起来 → [驱动开发入门](getting-started.md)
- 驱动要发布、要过真机验证 → [驱动最佳实践](best-practices.md)
- 想知道链式查询语法与异步 API 对照 → [SQL 查询构建器](../../advanced/sql-builder.md)
- 连接失败语义与事件想查细节 → [生命周期](../../advanced/lifecycle.md)