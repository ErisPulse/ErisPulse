"""端到端场景运行器（子进程侧）

用法::

    python -m tests.e2e.harness.runner <scenario> <project_dir> <report_path>

以 ``sdk.run(keep_running=False)`` 启动真实框架，在 ``on_ready`` 回调里执行场景，
随后调用 ``sdk.uninit()`` 走真实退出路径。场景模块约定::

    async def scenario(ctx) -> None   # 场景主体
    PLUGINS = [...]                   # 额外安装的插件（tests/e2e/plugins 下）
    SOURCES = {项目内相对路径: 池内相对路径}
    CONFIG = ""                       # 追加到 config.toml 的 TOML 片段
"""

import asyncio
import importlib
import json
import socket
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

POLL_INTERVAL_SECS = 0.02
DEFAULT_WAIT_SECS = 8.0
HTTP_TIMEOUT_SECS = 5.0
SERVER_HOST = "127.0.0.1"

__all__ = ["Context", "run", "text_of"]


def text_of(message: object) -> str:
    """把出站消息（消息段列表或字符串）拼成纯文本"""
    if isinstance(message, str):
        return message
    if not isinstance(message, (list, tuple)):
        return "" if message is None else str(message)
    parts: list[str] = []
    for segment in message:
        if not isinstance(segment, dict) or segment.get("type") != "text":
            continue
        data = segment.get("data")
        if isinstance(data, dict):
            parts.append(str(data.get("text", "")))
    return "".join(parts)


class Context:
    """场景执行上下文：真实 SDK + 回环适配器 + 观测与软断言"""

    def __init__(self, sdk, project: Path) -> None:
        self.sdk = sdk
        self.project = project
        self.loopback = None
        self.checks: list[dict] = []
        self.error: str | None = None

    @property
    def outbound(self) -> list:
        """回环适配器记录的全部出站消息"""
        return self.loopback.sent if self.loopback is not None else []

    def texts(self) -> list[str]:
        """全部出站消息的纯文本"""
        return [text_of(item.message) for item in self.outbound]

    def check(self, name: str, ok: object, detail: object = None) -> bool:
        """记录一项软断言（不抛异常，场景结束汇总）"""
        passed = bool(ok)
        self.checks.append({"name": name, "ok": passed, "detail": detail})
        return passed

    async def wait_for(self, predicate, timeout: float = DEFAULT_WAIT_SECS) -> bool:
        """条件轮询：谓词为真立即返回，超时返回 False"""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while not predicate():
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(POLL_INTERVAL_SECS)
        return True

    async def wait_sends(self, count: int, timeout: float = DEFAULT_WAIT_SECS) -> list[str]:
        """等待出站消息数达到 count 后返回全部出站纯文本"""
        await self.wait_for(lambda: len(self.outbound) >= count, timeout)
        return self.texts()

    async def push(self, text: str, **kwargs) -> str:
        """注入一条入站消息，返回事件 ID（trace_id）"""
        return await self.loopback.push(text, **kwargs)

    async def start_server(self) -> int:
        """
        在随机空闲端口上启动真实路由服务器并等待可连

        :return: 监听端口号
        """
        with socket.socket() as probe:
            probe.bind((SERVER_HOST, 0))
            port = probe.getsockname()[1]
        await self.sdk.router.start(host=SERVER_HOST, port=port)
        self.base_url = f"http://{SERVER_HOST}:{port}"
        loop = asyncio.get_running_loop()
        deadline = loop.time() + HTTP_TIMEOUT_SECS
        while (await self.http_get("/"))[0] == 0:
            if loop.time() >= deadline:
                break
            await asyncio.sleep(POLL_INTERVAL_SECS)
        return port

    @staticmethod
    def _get(url: str) -> tuple[int, str]:
        """同步 GET：返回 (状态码, 响应体)；连接失败时状态码为 0"""
        request = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECS) as response:
                return response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8", "replace")
        except Exception as error:  # 连接被拒等传输层失败
            return 0, repr(error)

    async def http_get(self, path: str) -> tuple[int, str]:
        """对真实服务器发起 GET：返回 (状态码, 响应体)，连接失败时状态码为 0"""
        return await asyncio.to_thread(self._get, self.base_url + path)


async def run(scenario_name: str, project: str, report_path: str) -> int:
    """启动框架、执行场景、收尾并写出 JSON 报告；全部通过返回 0，否则 1"""
    from ErisPulse import sdk

    scenario = importlib.import_module(f"tests.e2e.scenarios.{scenario_name}")
    ctx = Context(sdk, Path(project))
    report: dict = {"scenario": scenario_name, "initialized": False, "uninit": None}
    started = time.monotonic()

    async def on_ready() -> None:
        report["initialized"] = True
        ctx.loopback = sdk.adapter.get("LoopbackAdapter")
        try:
            await scenario.scenario(ctx)
        except Exception:  # 场景异常记入报告，收尾流程照常执行
            ctx.error = traceback.format_exc()

    try:
        if getattr(scenario, "ENTRY", "run") == "init":
            # 手动生命周期入口（文档 startup.md：await sdk.init() + uninit()）
            if not await sdk.init():
                raise RuntimeError("sdk.init() returned False")
            await on_ready()
        else:
            await sdk.run(keep_running=False, on_ready=on_ready)
        report["uninit"] = await sdk.uninit()
    except Exception:  # 启动/收尾异常同样记入报告
        ctx.error = ctx.error or traceback.format_exc()

    adapter_stopped = bool(ctx.loopback.shutdown_called) if ctx.loopback else False
    report.update(
        {
            "ok": (
                ctx.error is None
                and report["initialized"]
                and report["uninit"] is True
                and adapter_stopped
                and all(item["ok"] for item in ctx.checks)
            ),
            "checks": ctx.checks,
            "error": ctx.error,
            "outbound": ctx.texts(),
            "api_calls": ctx.loopback.api_calls if ctx.loopback is not None else [],
            "adapter_stopped": adapter_stopped,
            "duration": round(time.monotonic() - started, 2),
        }
    )
    Path(report_path).write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=repr), encoding="utf-8"
    )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run(*sys.argv[1:4])))
