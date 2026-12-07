# ErisPulse Example Account Adapter

ErisPulse 按账户组织的连接型适配器参考实现：继承 `AccountAdapter` 接入「每个机器人账户各自连接」的平台（Telegram / Discord / Kook 型）——账户遍历、每账户一个接收任务、断线后的指数退避重连、关闭时的任务回收与下线上报全部由基类管理，示例只实现 `open_account`（探测机器人身份并上报上线）与 `run_account`（在连接上拉取并提交事件），`self` 字段由基类按账户补全。

## 运行方式

```bash
# 方式一：本地插件（免打包）
cp -r ExampleAccountAdapter /path/to/your-bot/plugins/
epsdk run

# 方式二：开发安装
pip install -e .
epsdk run
```

运行后在 `config.toml` 的 `[ExampleAccountAdapter]` 节填入 `endpoint`，并在 `[ExampleAccountAdapter.accounts.<账户名>]` 添加账户的 `token`（账户可在 Dashboard 的账户向导中添加）。每个启用的账户各自建立连接；缺少 `token` 的账户被跳过。

## 相关文档

- [适配器核心概念 - 连接模式半成品基类](../../docs/zh-CN/developer-guide/adapters/core-concepts.md)
- 多账户连接型平台优先使用 `AccountAdapter`；单账户轮询 / 回调型平台可分别使用 `PollingAdapter` / `WebhookAdapter`
