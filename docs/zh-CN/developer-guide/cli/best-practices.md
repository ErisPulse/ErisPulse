# CLI 扩展最佳实践

> [!TIP]
> **什么时候需要读这篇**：当你的命令要发布给别人用，或要保住已发布命令的兼容性。只想把命令跑通先看[CLI 扩展开发入门](getting-started.md)。

## 兼容优先

已发布的命令名、别名、参数名与输出结构是对外契约：

- 命令名与别名不改、不删；要换名就加新命令，旧名保留一个过渡版本
- 参数只增不改语义；新增参数给默认值，旧调用零改动可用
- `--json` 输出结构只增字段，不改字段名与类型
- 行为变更走新开关，不静默改默认行为

## 测试离线

单元测试禁真实网络请求、禁读用户 config、禁硬编码真实凭据。命令的参数注册与执行是纯本地行为，可离线断言：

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
    args = parser.parse_args(["--name", "世界"])
    assert args.name == "世界"


def test_execute(capsys):
    HelloCommand().execute(Namespace(name="世界"))
    assert "世界" in capsys.readouterr().out
```

异常路径与正常路径同等对待：缺参数、非法取值、框架未安装都要有断言。修 bug 先有红测试。

手工预览脚本入 `tests/manual/`，由 conftest `collect_ignore` 排除，不进 CI。

## 入口点契约

entry-point 键与命令 `name` 保持一致，值指向真实的类路径。改名后先验证入口点可解析：

```python
import importlib

module, _, attr = "erispulse_cli_hello.command:HelloCommand".partition(":")
cls = getattr(importlib.import_module(module), attr)
assert cls.name == "hello"
```

## 版本与发布

版本号三处一致：`pyproject.toml`、包内 `__version__`、`CHANGELOG.md`。CHANGELOG 记净差异，同主题更新既有条目为最终形态。

发布走 GitHub Release 触发 PyPI（trusted publisher），不本地上传。新包首次发布前需在 PyPI 配置 pending publisher（owner / repo / workflow 名三者与仓库一致）。

## 仓库门禁

每个活跃仓库须有 lint + test + build 门禁，默认分支 CI 绿且阻断。模板仓已带 `.github/workflows/`，改名后沿用即可。

## 下一步

- 契约与发现机制细节忘了 → [CLI 扩展核心概念](core-concepts.md)
- 发布到模块商店的流程 → [发布与模块商店指南](../publishing.md)
- 想参考官方内置命令怎么写 → [CLI 参考](../../user-guide/cli-reference.md)