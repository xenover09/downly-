"""Framing, message loop and request validation tests for the native host."""

from __future__ import annotations

import io
import json
import struct
from typing import Any

import pytest

from downly_host import framing, main as host_main
from downly_host.constants import HOST_VERSION, MAX_INCOMING_MESSAGE_BYTES, MAX_OUTGOING_MESSAGE_BYTES
from downly_host.errors import FramingError, HostError


def frame(payload: Any, *, raw: bytes | None = None) -> bytes:
    body = raw if raw is not None else json.dumps(payload).encode("utf-8")
    return struct.pack("=I", len(body)) + body


def read_all(data: bytes) -> list[dict[str, Any]]:
    stream = io.BytesIO(data)
    messages = []
    while True:
        header = stream.read(4)
        if not header:
            break
        assert len(header) == 4
        (length,) = struct.unpack("=I", header)
        messages.append(json.loads(stream.read(length).decode("utf-8")))
    return messages


def test_encode_decode_round_trip_including_unicode():
    message = {"id": "r1", "ok": True, "data": {"title": "Café \u2013 \u4f60\u597d \U0001f3ac"}}
    encoded = framing.encode_message(message)
    (length,) = struct.unpack("=I", encoded[:4])
    assert length == len(encoded) - 4
    decoded = framing.read_message(io.BytesIO(encoded))
    assert decoded == message


@pytest.mark.parametrize("payload", [[], "text", 42, None, {"id": "a"}])
def test_read_message_accepts_any_json_value(payload):
    assert framing.read_message(io.BytesIO(frame(payload))) == payload


def test_read_message_clean_eof_returns_none():
    assert framing.read_message(io.BytesIO(b"")) is None


def test_read_message_rejects_bad_frames():
    with pytest.raises(FramingError) as excinfo:
        framing.read_message(io.BytesIO(b"\x01\x00"))
    assert excinfo.value.code == "invalid_request"

    with pytest.raises(FramingError) as excinfo:
        framing.read_message(io.BytesIO(struct.pack("=I", 0)))
    assert excinfo.value.code == "invalid_request"

    with pytest.raises(FramingError) as excinfo:
        framing.read_message(io.BytesIO(struct.pack("=I", MAX_INCOMING_MESSAGE_BYTES + 1)))
    assert excinfo.value.code == "message_too_large"

    with pytest.raises(FramingError) as excinfo:
        framing.read_message(io.BytesIO(struct.pack("=I", 10) + b"short"))
    assert excinfo.value.code == "invalid_request"

    bad_utf8 = struct.pack("=I", 2) + b"\xff\xfe"
    with pytest.raises(FramingError) as excinfo:
        framing.read_message(io.BytesIO(bad_utf8))
    assert excinfo.value.code == "invalid_request"

    with pytest.raises(FramingError) as excinfo:
        framing.read_message(io.BytesIO(frame(None, raw=b"{not json")))
    assert excinfo.value.code == "invalid_json"


def test_encode_message_rejects_oversized_responses():
    with pytest.raises(HostError) as excinfo:
        framing.encode_message({"data": "x" * (MAX_OUTGOING_MESSAGE_BYTES + 10)})
    assert excinfo.value.code == "response_too_large"


class FakeService:
    def __init__(self, responses: dict[str, Any] | None = None, error: Exception | None = None) -> None:
        self.responses = responses or {}
        self.error = error
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute(self, op: str, params: dict[str, Any]) -> Any:
        self.calls.append((op, params))
        if self.error is not None:
            raise self.error
        result = self.responses.get(op, {"op": op})
        if isinstance(result, Exception):
            raise result
        return result


def test_serve_handles_multiple_messages_until_eof():
    requests = [
        {"id": "r1", "op": "get_status", "params": {}},
        {"id": "r2", "op": "get_download_history", "params": {"limit": 3}},
    ]
    stream_in = io.BytesIO(b"".join(frame(item) for item in requests))
    stream_out = io.BytesIO()
    service = FakeService({"get_status": {"available": True}, "get_download_history": {"items": []}})

    assert host_main.serve(stream_in, stream_out, service) == 0
    responses = read_all(stream_out.getvalue())
    assert [r["id"] for r in responses] == ["r1", "r2"]
    assert responses[0] == {"id": "r1", "ok": True, "data": {"available": True}}
    assert responses[1] == {"id": "r2", "ok": True, "data": {"items": []}}
    assert [op for op, _ in service.calls] == ["get_status", "get_download_history"]
    # The default limit is filled in by the schema validator.
    assert service.calls[1][1] == {"limit": 3}


def test_serve_reports_bad_frames_and_stops():
    stream_out = io.BytesIO()
    assert host_main.serve(io.BytesIO(b"\x00\x00"), stream_out, FakeService()) == 1
    responses = read_all(stream_out.getvalue())
    assert responses == [
        {"id": None, "ok": False, "error": {"code": "invalid_request", "message": "Incomplete message header."}}
    ]

    stream_out = io.BytesIO()
    assert host_main.serve(io.BytesIO(frame(None, raw=b"nope")), stream_out, FakeService()) == 1
    responses = read_all(stream_out.getvalue())
    assert responses[0]["ok"] is False
    assert responses[0]["error"]["code"] == "invalid_json"


def test_serve_maps_host_errors_and_invalid_requests():
    stream_in = io.BytesIO(
        frame({"id": "r1", "op": "get_status", "params": {}})
        + frame({"id": "r2", "op": "nope", "params": {}})
        + frame(["not", "an", "object"])
        + frame({"id": "r3", "op": "get_status", "params": {}, "extra": True})
        + frame({"op": "get_status"})
    )
    stream_out = io.BytesIO()
    service = FakeService({"get_status": HostError("desktop_not_running", "Not running", detail="Open it")})
    assert host_main.serve(stream_in, stream_out, service) == 0
    responses = read_all(stream_out.getvalue())
    assert responses[0] == {
        "id": "r1",
        "ok": False,
        "error": {"code": "desktop_not_running", "message": "Not running", "detail": "Open it"},
    }
    assert responses[1]["id"] == "r2"
    assert responses[1]["error"]["code"] == "unsupported_operation"
    assert responses[2]["id"] is None
    assert responses[2]["error"]["code"] == "invalid_request"
    assert responses[3]["id"] == "r3"
    assert responses[3]["error"]["code"] == "invalid_request"
    assert responses[4]["id"] is None
    assert responses[4]["error"]["code"] == "invalid_request"


def test_serve_converts_unexpected_exceptions_to_safe_errors():
    stream_in = io.BytesIO(frame({"id": "r1", "op": "get_status", "params": {}}))
    stream_out = io.BytesIO()
    service = FakeService(error=RuntimeError("C:\\secret\\path exploded"))
    assert host_main.serve(stream_in, stream_out, service) == 0
    responses = read_all(stream_out.getvalue())
    assert responses[0]["ok"] is False
    assert responses[0]["error"]["code"] == "host_error"
    assert "secret" not in json.dumps(responses[0])


def test_serve_replaces_oversized_responses_with_an_error():
    stream_in = io.BytesIO(
        frame({"id": "r1", "op": "get_status", "params": {}})
        + frame({"id": "r2", "op": "get_status", "params": {}})
    )
    stream_out = io.BytesIO()
    service = FakeService({"get_status": {"blob": "x" * (MAX_OUTGOING_MESSAGE_BYTES + 100)}})
    assert host_main.serve(stream_in, stream_out, service) == 0
    responses = read_all(stream_out.getvalue())
    assert len(responses) == 2
    for response in responses:
        assert response["ok"] is False
        assert response["error"]["code"] == "response_too_large"


def test_serve_stops_quietly_when_the_browser_closes_the_pipe():
    class BrokenStream:
        def write(self, _data: bytes) -> int:
            raise BrokenPipeError()

        def flush(self) -> None:
            pass

    stream_in = io.BytesIO(frame({"id": "r1", "op": "get_status", "params": {}}))
    assert host_main.serve(stream_in, BrokenStream(), FakeService()) == 0


def test_main_version_flag(monkeypatch, capsys):
    monkeypatch.setattr(host_main.sys, "argv", ["downly_native_host.exe", "--version"])
    assert host_main.main() == 0
    assert capsys.readouterr().out.strip() == HOST_VERSION
