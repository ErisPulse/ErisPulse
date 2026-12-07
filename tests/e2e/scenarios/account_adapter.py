"""
场景：按账户组织的适配器基类——用示例适配器 ExampleAccountAdapter 接入本地假平台

对应文档：developer-guide/adapters/core-concepts.md「连接模式半成品基类」；
示例项目：examples/example-adapter-account。
验证：多账户各自建连并接收事件、事件所属账户（self）由基类补全、
缺少 Token 的账户被跳过。
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLATFORM = "ExampleAccountAdapter"
# 假平台：每个 Token 对应一个机器人；每次拉取都返回一条新事件（id 递增），
# 适配器启动阶段拉走的无人接收，处理器注册后仍能持续收到
BOTS = {"tok-A": "111", "tok-B": "222"}
# 每个 Token 对应的发送者与文案
SENDERS = {"tok-A": ("9", "hi-A", {"chat_id": "g1"}), "tok-B": ("8", "hi-B", {"chat_type": "private"})}
COUNTERS: dict[str, int] = {}
LOCK = threading.Lock()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def do_POST(self):
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        length = int(self.headers.get("Content-Length") or 0)
        json.loads(self.rfile.read(length) or b"{}")
        endpoint = self.path.split("?", 1)[0].rsplit("/", 1)[-1]
        if endpoint == "me":
            data = {"id": BOTS.get(token, "")}
        elif endpoint == "events" and token in SENDERS:
            with LOCK:
                COUNTERS[token] = COUNTERS.get(token, 0) + 1
                event_id = COUNTERS[token]
            sender, text, extra = SENDERS[token]
            data = [{"id": event_id, "type": "message", "from_id": sender, "text": text, **extra}]
        else:
            data = {"message_id": "m1"}
        payload = json.dumps({"data": data}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def start_platform() -> ThreadingHTTPServer:
    """启动假平台（进程内后台线程）"""
    global SERVER
    SERVER = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=SERVER.serve_forever, daemon=True).start()
    return SERVER


CONFIG = """
[ExampleAccountAdapter]
endpoint = "http://127.0.0.1:PORT"

[ExampleAccountAdapter.accounts.alpha]
enabled = true
token = "tok-A"
poll_interval = 0.1

[ExampleAccountAdapter.accounts.beta]
enabled = true
token = "tok-B"
poll_interval = 0.1

[ExampleAccountAdapter.accounts.no_token]
enabled = true
token = ""
poll_interval = 0.1
"""

SOURCES = {
    "plugins/ExampleAccountAdapter": "../../examples/example-adapter-account/ExampleAccountAdapter",
}


def config_values() -> dict:
    """项目生成时求值：假平台的实际端口"""
    return {"PORT": start_platform().server_address[1]}


async def scenario(ctx) -> None:
    received: list[dict] = []
    from ErisPulse.Core.Event import message

    @message.on_message(priority=1000)
    async def _collect(event):
        if event.get("platform") == PLATFORM:
            received.append(dict(event))

    # 平台持续产生事件，等两个账户各至少一条
    await ctx.wait_for(lambda: {e["alt_message"] for e in received} >= {"hi-A", "hi-B"}, timeout=10.0)
    texts = {event["alt_message"] for event in received}
    ctx.check("两个有 Token 的账户各自收到事件", texts == {"hi-A", "hi-B"}, sorted(texts))
    by_text = {event["alt_message"]: event for event in received}
    ctx.check(
        "事件所属账户由基类补全（self.user_id = 平台机器人 ID，account_id = 账户名）",
        by_text.get("hi-A", {}).get("self") == {"platform": PLATFORM, "user_id": "111", "account_id": "alpha"}
        and by_text.get("hi-B", {}).get("self") == {"platform": PLATFORM, "user_id": "222", "account_id": "beta"},
        {text: event.get("self") for text, event in by_text.items()},
    )

    states = ctx.sdk.adapter.get(PLATFORM).account_states()
    ctx.check(
        "账户状态：两个有 Token 的账户在线，缺 Token 的账户未启动",
        states.get("alpha") in {"online", "reconnecting", "connecting"}
        and states.get("beta") in {"online", "reconnecting", "connecting"}
        and "no_token" not in states,
        states,
    )
