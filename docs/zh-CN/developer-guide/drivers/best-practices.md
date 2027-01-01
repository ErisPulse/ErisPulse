# 存储驱动最佳实践

> [!TIP]
> **什么时候需要读这篇**：当你的驱动要发布给别人用，或 CI 红灯、真机行为与预期对不上。只想把驱动跑通先看[驱动开发入门](getting-started.md)。

## 测试离线

单元测试禁真实数据库连接、禁真实网络请求、禁读用户 config。注册与声明是纯内存行为，可离线断言：

```python
import importlib

import erispulse_storage_mydb  # 导入即注册

storage_mod = importlib.import_module("ErisPulse.Core.storage")


def test_registered():
    assert "mydb" in storage_mod.get_registered_backends()


def test_config_defaults():
    from erispulse_storage_mydb import MyConfig

    cfg = MyConfig()
    assert cfg.host == "127.0.0.1"
```

`ErisPulse.Core.storage` 属性被单例遮蔽，取真实子模块须用 `importlib.import_module`。

异常路径与正常路径同等对待：连接失败、驱动缺失、未注册后端都要有断言。修 bug 先有红测试。

## 真机验证

真机脚本入 `tests/manual/`，由 conftest `collect_ignore` 排除，不进 CI：

```
tests/
├── conftest.py          # collect_ignore = ["manual"]
├── test_driver.py       # 离线
└── manual/
    └── verify_mydb.py   # 真机：建表 / 读写 / 事务 / 断连冷却
```

真机至少覆盖：KV 读写、表查询、事务提交与回滚、断连后快速失败与冷却恢复、并发写锁竞争。

## 依赖与兼容

- 声明 `ErisPulse>=x.y.z,<3` 兼容区间；脚手架地板 `2.13.0.dev0`（驱动入口点扫描与加载期 `min_sdk_version` 检查为 2.13 契约），pip 规格显式含 dev 号时接受预发布版本
- 包模块级声明 `min_sdk_version`：用户环境 SDK 过低时框架在加载期明确报错并跳过加载，未声明放行
- 数据库客户端依赖随包声明，框架不在运行时安装依赖
- 已发布的配置键不得改名或改语义；新增项给默认值，旧配置零改动可用
- 注册名一旦发布即固定，改名等于换后端

## 版本与发布

版本号三处一致：`pyproject.toml`、包内 `__version__`、`CHANGELOG.md`。CHANGELOG 记净差异，同主题更新既有条目为最终形态。

发布走 GitHub Release 触发 PyPI（trusted publisher），不本地上传：

```bash
git tag vx.y.z
git push origin vx.y.z
gh release create vx.y.z --title "vx.y.z" --notes-from-tag
```

新包首次发布前需在 PyPI 配置 pending publisher（owner / repo / workflow 名三者与仓库一致）。

## 仓库门禁

每个活跃仓库须有 lint + test + build 门禁，默认分支 CI 绿且阻断。模板仓已带 `.github/workflows/`，改名后沿用即可。

## 下一步

- 契约与钩子细节忘了 → [驱动核心概念](core-concepts.md)
- 想知道官方驱动怎么写的 → [ErisPulse-Storage-MySQL](https://github.com/ErisPulse/ErisPulse-Storage-MySQL) / [ErisPulse-Storage-Postgres](https://github.com/ErisPulse/ErisPulse-Storage-Postgres)
- 发布到模块商店的流程 → [发布与模块商店指南](../publishing.md)
- 使用者视角的后端选择与连接参数 → [存储后端](../../advanced/storage-backends.md)