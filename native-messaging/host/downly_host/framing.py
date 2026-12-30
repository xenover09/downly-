"""Chrome native messaging framing (32-bit native-endian length + JSON)."""

from __future__ import annotations

import json
import struct
import sys
from typing import Any, BinaryIO, Optional

from .constants import MAX_INCOMING_MESSAGE_BYTES, MAX_OUTGOING_MESSAGE_BYTES
from .errors import FramingError, HostError


def set_binary_stdio() -> None:
    """Prevent Windows text-mode newline translation from corrupting frames."""
    if sys.platform == "win32":  # pragma: no cover - Windows only
        import msvcrt
        import os

        for stream in (sys.stdin, sys.stdout):
            try:
                msvcrt.setmode(stream.fileno(), os.O_BINARY)
            except (OSError, ValueError, AttributeError):
                pass


def read_message(stream: BinaryIO) -> Optional[Any]:
    """Read one JSON message.

    Returns None on clean EOF. Raises FramingError when the frame is empty,
    too large, or not valid UTF-8 JSON.
    """
    header = stream.read(4)
    if not header:
        return None
    if len(header) != 4:
        raise FramingError("invalid_request", "Incomplete message header.")
    (length,) = struct.unpack("=I", header)
    if length == 0:
        raise FramingError("invalid_request", "Empty message frame.")
    if length > MAX_INCOMING_MESSAGE_BYTES:
        raise FramingError("message_too_large", "Request message is too large.")
    payload = stream.read(length)
    if len(payload) != length:
        raise FramingError("invalid_request", "Incomplete message payload.")
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FramingError("invalid_request", "Message is not valid UTF-8.") from exc
    try:
        return json.loads(text)
    except ValueError as exc:
        raise FramingError("invalid_json", "Message is not valid JSON.") from exc


def encode_message(message: Any) -> bytes:
    raw = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_OUTGOING_MESSAGE_BYTES:
        raise HostError(
            "response_too_large",
            "The response is too large to send to the browser.",
        )
    return struct.pack("=I", len(raw)) + raw


def write_message(stream: BinaryIO, message: Any) -> None:
    stream.write(encode_message(message))
    stream.flush()


def write_raw(stream: BinaryIO, payload: bytes) -> None:
    stream.write(payload)
    stream.flush()
