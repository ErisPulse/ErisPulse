"""
adapter.event.receive 生命周期载荷信封契约

信封保留键 ``event`` / ``timestamp`` / ``source`` / ``msg`` 不得承载非字符串值；
原始事件体挂 ``data`` 键（引用传递），事件台账按 ``data`` 归档。
"""

from ErisPulse.Core.records import RecordsManager


class TestReceivePayloadEnvelope:
    def test_envelope_key_not_dict(self):
        """载荷不得占用 event 保留键承载原始事件体"""
        from ErisPulse.Core.adapter import _receive_payload

        raw = {"event": {"type": "notice"}, "detail_type": "group", "group_id": "1"}
        payload = _receive_payload(
            platform="snowluma",
            event_type="notice",
            raw_event_type="notify",
            trace_id="t-1",
            raw_event=raw,
        )
        assert "event" not in payload
        assert payload["data"] is raw
        assert payload["platform"] == "snowluma"
        assert payload["_trace_id"] == "t-1"


class TestRecordsConsumeDataKey:
    def _prepare(self):
        rm = RecordsManager()
        rm._config = lambda: {  # type: ignore[method-assign]
            "enabled": True,
            "events": True,
            "meta_events": False,
        }
        captured: list[dict] = []
        rm.record = lambda *a, **kw: captured.append(kw)  # type: ignore[method-assign]
        return rm, captured

    def test_records_detail_from_data_key(self):
        """台账从 data 键读取原始事件体并抽取定位字段"""
        rm, captured = self._prepare()
        rm._on_event_receive(
            {
                "platform": "snowluma",
                "event_type": "notice",
                "raw_event_type": "notify",
                "data": {"detail_type": "group", "group_id": "123", "sub_type": "join"},
            }
        )
        assert captured and captured[0]["detail"]["detail_type"] == "group"
        assert captured[0]["detail"]["group_id"] == "123"

    def test_legacy_event_dict_payload_ignored_without_crash(self):
        """历史污染载荷（event 为字典且无 data）不崩溃、body 视为空"""
        rm, captured = self._prepare()
        rm._on_event_receive(
            {
                "platform": "snowluma",
                "event_type": "notice",
                "event": {"detail_type": "group"},
            }
        )
        assert captured
        assert captured[0]["detail"] == {}
