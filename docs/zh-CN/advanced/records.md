# 事件台账（records）

> [!TIP]
> **什么时候需要读这篇**：需要查询 API 调用、连接状态、入站非消息事件的完整时间线（面板时间线 / 排障审计）时。不需要则跳过，不影响消息收发。

事件台账把三类运行事件统一落库到独立表 `records`，与会话收件箱（[transcript](transcript.md)）互补：**收件箱管消息正文，台账管"发生了什么"**。

| 类别（kind） | 方向 | 数据源（lifecycle 事件） | 内容 |
|------|------|------|------|
| `api` | out | `api.call` | 适配器 API 调用：动作名 / 状态（ok / failed / denied）/ 耗时 / 脱敏参数摘要 |
| `event` | in | `adapter.event.receive` | 入站非消息事件（notice / request 等）：detail_type / 目标 ID / alt 文本摘要 / 字段采样 |
| `connection` | — | `adapter.status.change` / `adapter.bot.online` / `adapter.bot.offline` / `server.websocket.connect` / `server.websocket.disconnect` | 连接状态：适配器上下线 / Bot 上下线 / WS 连接断开原因 |

{!--< tips >!--}
1. 消息类事件不在台账归档——全文在会话收件箱（transcript），台账只留事件摘要
2. meta 心跳类事件默认不归档（量级大且无排障价值），`records.meta_events = true` 显式开启
3. 台账不影响任何业务路径：写入为内存缓冲 + 后台批量落盘，未启用时回调内直接跳过
{!--< /tips >!--}

## 配置（`[ErisPulse.records]`）

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `enabled` | `true` | 总开关；关闭后三类记录均不落库 |
| `api` | `true` | API 调用记录 |
| `connection` | `true` | 连接状态记录 |
| `events` | `true` | 入站非消息事件记录 |
| `meta_events` | `false` | meta 心跳类事件归档（量大，默认关） |
| `max_rows` | `5000` | 全表保留行数上限（保留最新；0 = 不按条数裁剪） |
| `ttl_hours` | `72` | 全局过期时间（小时，0 = 永不过期），过期记录惰性清理 |

## 脱敏契约

台账面向排障与审计，**参数与详情均为有界摘要，不落原始全文**：

- **API 参数**（`api.call` 载荷构造时脱敏）：键名保留、值转字符串截断至 120 字符、最多 8 个参数；键名命中敏感模式（`token` / `password` / `secret` / `authorization` / `credential` / `api_key` / `access_key`，不区分大小写）时值替换为 `***`
- **事件详情**：定位字段（detail_type / sub_type / 目标 ID）+ alt 文本截断（500 字符）+ 其余字段脱敏采样（最多 8 个，同款敏感键掩码）；消息正文全文在收件箱，台账只留摘要
- **单条 detail 上限**：序列化后超过 2000 字符时降级为 `_truncated` 单键结构（保留前缀内容，JSON 仍可解析）

## 查询（模块 API）

```python
records = sdk.records

# 最近一小时的 API 调用
rows = records.query(kind="api", seconds=3600)
for r in rows:
    print(r["ts"], r["platform"], r["name"], r["status"], r["duration_ms"], r["detail"])

# 按链路 ID 串时间线（与收件箱的 trace_id 同源，可跨表对齐）
timeline = records.query(trace_id="abc123", limit=50)

# 全部连接事件
conn = records.query(kind="connection")
```

行结构：`{kind, direction, platform, name, status, duration_ms, detail, trace_id, ts}`。查询含未落盘缓冲行（同进程读你的写）；手动刷盘用 `records.flush()` / `await records.aflush()`。

写入为纯内存缓冲即返回（微秒级），后台任务按秒批量事务提交；存储不可达期间缓冲满即淘汰最旧行，不阻塞、不拖慢其余功能（失败语义与[存储后端](storage-backends.md)一致）。

## 面板对接

面板时间线建议合并两个来源：收件箱（消息正文，`sdk.transcript`）+ 台账（事件流，`sdk.records.query()`），按 `trace_id` 与 `ts` 对齐。相关 API 端点由 Dashboard 提供（`/api/records/*`，读 `sdk.records`）。

## 相关文档

- [会话收件箱](transcript.md) - 消息正文的记录与查询（与台账互补）
- [配置](../user-guide/configuration.md) - `ErisPulse.records` 配置节
- [存储后端](storage-backends.md) - 落库失败语义与后端切换
