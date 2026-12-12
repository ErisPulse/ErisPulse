# CLI 扩展核心概念

> [!TIP]
> **什么时候需要读这篇**：当你已跑通模板，要搞清命令归类、入口点发现顺序、框架软依赖探测与文案 i18n 回落。还没跑通模板先看[CLI 扩展开发入门](getting-started.md)。

## Command 契约

| 成员 | 必填 | 说明 |
|---|---|---|
| `name` | 是 | 子命令名，`epsdk <name>` |
| `description` | 是 | 帮助文本，同时是 `help` 属性的返回值 |
| `aliases` | 否 | 简写列表，如 `["i", "add"]` |
| `category` | 否 | 主帮助分组标识，空串归入 `misc` |
| `min_sdk_version` | 否 | 类属性，运行时最低 SDK 版本（脚手架地板 `2.13.0.dev0`）；`epsdk` 加载期校验，不满足时报错并跳过注册 |
| `add_arguments(parser)` | 是 | 只注册参数，不执行副作用 |
| `execute(args)` | 是 | 同步方法，接收解析后的 `Namespace` |

`category` 取值：

| 值 | 归类 |
|---|---|
| `project` | 项目级操作 |
| `components` | 适配器 / 模块 / 驱动等组件管理 |
| `config` | 配置读写 |
| `misc` | 其它（默认） |

## 发现机制

`epsdk` 启动时两条发现路径并存：

1. 内置命令：包内扫描 `ErisPulse/CLI/commands/`
2. 外部命令：扫描 entry-points 组 `erispulse.cli.commands`

外部入口点的值可以是 `Command` 子类，也可以是模块；指向模块时，模块内所有 `Command` 子类被逐个实例化注册。

加载失败不中断 CLI：入口点导入失败、实例化失败分别打印告警并跳过该命令，其余命令照常可用。

外部命令注册前校验 `min_sdk_version` 声明（与模块 / 适配器同口径）：不满足时明确报错并跳过该命令，未声明放行。

命令名在注册表内互斥，与内置命令同名会冲突——取名前先 `epsdk --help` 查一遍。

## 框架软依赖

CLI 扩展不硬绑定框架版本：`dependencies` 留空，运行时探测。这样框架未安装时包仍可导入，便于离线测试。

```python
def _framework_version() -> str:
    try:
        from ErisPulse import __version__ as fw_version
    except Exception:
        return "unknown"
    return str(fw_version)
```

用到新 API 时在文档注明最低版本，不在运行时做版本分支兜底。

## 文案 i18n

文案集中在键表，缺语言回落 `en`，不散落硬编码：

```python
_I18N = {
    "greeting": {"zh-CN": "你好，{name}", "en": "Hello, {name}"},
}


def _t(key: str, lang: str, **fmt: str) -> str:
    table = _I18N.get(key, {})
    text = table.get(lang) or table.get("en") or key
    return text.format(**fmt) if fmt else text
```

语言来源优先取用户显式参数，其次框架语言设置。

## 输出与退出

`execute` 内用 `print` 或框架 `console` 输出；结构化输出给 `--json` 开关，便于脚本消费。`execute` 不得抛出未捕获异常——失败路径打印可读错误并返回，不让 traceback 直接甩给用户。

## 下一步

- 想按步骤把命令跑起来 → [CLI 扩展开发入门](getting-started.md)
- 命令要发布、要保兼容 → [CLI 扩展最佳实践](best-practices.md)
- 想查内置命令的参数与行为 → [CLI 参考](../../user-guide/cli-reference.md)