"""Native messaging host entry point.

Chrome/Edge/Brave start this executable and exchange length-prefixed JSON
messages over stdin/stdout. The loop is strictly sequential: one request in,
one response out, until the browser closes the pipe.
"""

from __future__ import annotations

import sys
from typing import Any, BinaryIO, Optional

from . import framing
from .errors import FramingError, HostError
from .hostlog import log_event
from .protocol import error_response, ok_response, validate_request
from .service import HostService


def handle_message(message: Any, service: HostService) -> dict[str, Any]:
    raw_id = message.get("id") if isinstance(message, dict) else None
    request_id = raw_id if isinstance(raw_id, str) else None
    try:
        request_id, op, params = validate_request(message)
        data = service.execute(op, params)
        return ok_response(request_id, data)
    except HostError as exc:
        return error_response(request_id, exc)
    except Exception as exc:  # pragma: no cover - defensive boundary
        log_event(f"Unhandled host error: {type(exc).__name__}")
        return error_response(request_id, HostError("host_error", "The DOWNLY helper could not complete the request."))


def serve(
    stream_in: Optional[BinaryIO] = None,
    stream_out: Optional[BinaryIO] = None,
    service: Optional[HostService] = None,
) -> int:
    if stream_in is None or stream_out is None:
        framing.set_binary_stdio()
        stream_in = stream_in or sys.stdin.buffer
        stream_out = stream_out or sys.stdout.buffer
    service = service or HostService()
    while True:
        try:
            message = framing.read_message(stream_in)
        except FramingError as exc:
            try:
                framing.write_message(stream_out, error_response(None, exc))
            except OSError:
                pass
            return 1
        if message is None:
            return 0
        response = handle_message(message, service)
        try:
            payload = framing.encode_message(response)
        except HostError as exc:
            payload = framing.encode_message(error_response(response.get("id"), exc))
        try:
            framing.write_raw(stream_out, payload)
        except (BrokenPipeError, OSError):
            return 0


def main() -> int:
    if "--version" in sys.argv[1:]:
        from .constants import HOST_VERSION

        print(HOST_VERSION)
        return 0
    try:
        return serve()
    except KeyboardInterrupt:
        return 0
