"""
WebhookAdapter 回调处理器单元测试

覆盖：请求体读取失败返回 400、异步挑战应答钩子短路、异步校验钩子
（verify_payload 回落 verify_request）、异步事件拆分、单条上报失败隔离、
载荷非法返回 400。
"""

import json

import pytest

from ErisPulse.Core.Bases.adapter_patterns import WebhookAdapter

HTTP_STATUS_BAD_REQUEST = 400
HTTP_STATUS_FORBIDDEN = 403


class _Request:
    """最小请求桩：仅提供 body() 与 headers"""

    def __init__(self, body: bytes = b"", *, body_error: Exception | None = None):
        self._body = body
        self._body_error = body_error
        self.headers: dict[str, str] = {}
        self.reads = 0

    async def body(self) -> bytes:
        self.reads += 1
        if self._body_error is not None:
            raise self._body_error
        return self._body


class _Webhook(WebhookAdapter):
    """钩子默认返回值可由实例属性或测试内闭包覆写；上报事件记入 emitted"""

    def __init__(self, sdk=None):
        super().__init__(sdk)
        self._platform = "hookplat"
        self.emitted: list[dict] = []
        self.challenge_result = None
        self.payload_result = ...
        self.request_result = True
        self.emit_error_for: set[str] = set()

    async def call_api(self, endpoint, **params):
        return {"status": "ok"}

    def handle_challenge(self, request, body):
        return self.challenge_result

    def verify_payload(self, request, body):
        return self.payload_result

    def verify_request(self, request):
        return self.request_result

    def convert(self, payload):
        return {"type": "message", "detail_type": "private", "payload": payload}

    async def emit_event(self, event):
        name = event["detail_type"]
        if name in self.emit_error_for:
            raise RuntimeError(f"emit {name} failed")
        self.emitted.append(event)


def _post(payload, **hook_kwargs):
    adapter = _Webhook()
    for key, value in hook_kwargs.items():
        setattr(adapter, key, value)
    return adapter, _Request(json.dumps(payload).encode("utf-8"))


class TestWebhookHandler:
    """回调处理器固定编排的失败与异步钩子分支"""

    @pytest.mark.asyncio
    async def test_body_read_failure_returns_400(self):
        adapter = _Webhook()
        request = _Request(body_error=RuntimeError("stream broken"))

        adapter.verify_payload = lambda request, body: pytest.fail("请求体读取失败后不应进入校验")

        assert await adapter._webhook_handler(request) == (
            {"status": "bad request"},
            HTTP_STATUS_BAD_REQUEST,
        )

    @pytest.mark.asyncio
    async def test_invalid_json_returns_400(self):
        adapter = _Webhook()

        assert await adapter._webhook_handler(_Request(b"{not json")) == (
            {"status": "bad request"},
            HTTP_STATUS_BAD_REQUEST,
        )
        assert adapter.emitted == []

    @pytest.mark.asyncio
    async def test_async_challenge_short_circuits_before_verify(self):
        calls: list[str] = []

        async def challenge(request, body):
            calls.append("challenge")
            return {"challenge": "ok"}, 200

        def verify(request, body):
            calls.append("verify")
            return True

        adapter, request = _post({"type": "url_verification"}, handle_challenge=challenge)
        adapter.verify_payload = verify

        assert await adapter._webhook_handler(request) == ({"challenge": "ok"}, 200)
        assert calls == ["challenge"]
        assert adapter.emitted == []

    @pytest.mark.asyncio
    async def test_async_verify_payload_allows(self):
        calls: list[str] = []

        async def verify_payload(request, body):
            calls.append("payload")
            return True

        def verify_request(request):
            calls.append("request")
            return False

        adapter, request = _post({"text": "hi"}, verify_payload=verify_payload)
        adapter.verify_request = verify_request

        assert await adapter._webhook_handler(request) == {"status": "ok"}
        assert calls == ["payload"]
        assert len(adapter.emitted) == 1

    @pytest.mark.asyncio
    async def test_verify_payload_none_falls_back_to_async_verify_request(self):
        calls: list[str] = []

        def verify_payload(request, body):
            calls.append("payload")

        async def verify_request(request):
            calls.append("request")
            return False

        adapter, request = _post({"text": "hi"}, verify_payload=verify_payload)
        adapter.verify_request = verify_request

        assert await adapter._webhook_handler(request) == (
            {"status": "denied"},
            HTTP_STATUS_FORBIDDEN,
        )
        assert calls == ["payload", "request"]
        assert adapter.emitted == []

    @pytest.mark.asyncio
    async def test_async_convert_events_splits_batch(self):
        async def convert_events(payload):
            return [
                {"type": "message", "detail_type": name, "payload": payload}
                for name in ("first", "second")
            ]

        adapter, request = _post({"items": [1, 2]}, convert_events=convert_events)

        assert await adapter._webhook_handler(request) == {"status": "ok"}
        assert [event["detail_type"] for event in adapter.emitted] == ["first", "second"]

    @pytest.mark.asyncio
    async def test_emit_failure_does_not_drop_sibling_events(self):
        adapter, request = _post({"items": [1, 2]})
        adapter.emit_error_for = {"first"}
        adapter.convert_events = lambda payload: [
            {"type": "message", "detail_type": "first"},
            {"type": "message", "detail_type": "second"},
        ]

        assert await adapter._webhook_handler(request) == {"status": "ok"}
        assert [event["detail_type"] for event in adapter.emitted] == ["second"]
