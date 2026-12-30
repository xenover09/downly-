"""Strict request validation and response envelopes for the host RPC."""

from __future__ import annotations

import re
from typing import Any, Optional

from .constants import (
    DEFAULT_DOWNLOAD_HISTORY,
    MAX_DOWNLOAD_HISTORY,
    MAX_FORMAT_LABEL_LENGTH,
    MAX_FORMAT_LENGTH,
    MAX_JOB_ID_LENGTH,
    MAX_TOKEN_LENGTH,
    MAX_URL_LENGTH,
    SUPPORTED_PLATFORMS,
)
from .errors import HostError

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{10,4096}\.[A-Za-z0-9_-]{16,2048}$")
FORMAT_RE = re.compile(r"^[a-z0-9_]{2,24}$")

# op -> {param: (kind, required)} limited to an allowlist of operations.
OP_SCHEMAS: dict[str, dict[str, tuple[str, bool]]] = {
    "get_status": {},
    "start_desktop": {},
    "inspect_media": {"url": ("url", True)},
    "start_download": {
        "token": ("token", True),
        "format": ("format", False),
        "format_label": ("format_label", False),
        "title": ("title", False),
        "platform": ("platform", False),
    },
    "get_download_status": {"job_id": ("job_id", True)},
    "pause_download": {"job_id": ("job_id", True)},
    "resume_download": {"job_id": ("job_id", True)},
    "cancel_download": {"job_id": ("job_id", True)},
    "retry_download": {"job_id": ("job_id", True)},
    "get_download_history": {"limit": ("limit", False)},
    "open_file": {"job_id": ("job_id", True)},
    "reveal_file": {"job_id": ("job_id", True)},
    "open_downloads_folder": {},
}
SUPPORTED_OPS = frozenset(OP_SCHEMAS)


def _invalid(message: str, detail: Optional[str] = None) -> HostError:
    return HostError("invalid_params", message, detail=detail)


def _validate_value(name: str, kind: str, value: Any) -> Any:
    if kind == "url":
        if not isinstance(value, str):
            raise _invalid(f"'{name}' must be a string.")
        url = value.strip()
        if not url or len(url) > MAX_URL_LENGTH:
            raise _invalid(f"'{name}' has an invalid length.")
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
            raise _invalid(f"'{name}' contains control characters.")
        if not (url.startswith("https://") or url.startswith("http://")):
            raise _invalid(f"'{name}' must be an http(s) URL.")
        from .urls import platform_for_url

        if platform_for_url(url) is None:
            raise HostError(
                "unsupported_platform",
                "This page is not on a platform supported by DOWNLY.",
            )
        return url
    if kind == "token":
        if not isinstance(value, str):
            raise _invalid(f"'{name}' must be a string.")
        token = value.strip()
        if len(token) > MAX_TOKEN_LENGTH or not TOKEN_RE.match(token):
            raise _invalid(f"'{name}' is not a valid download token.")
        return token
    if kind == "job_id":
        if not isinstance(value, str) or len(value) > MAX_JOB_ID_LENGTH or not JOB_ID_RE.match(value):
            raise _invalid(f"'{name}' is not a valid job id.")
        return value
    if kind == "format_label":
        if not isinstance(value, str):
            raise _invalid(f"'{name}' must be a string.")
        cleaned = value.strip()
        if not cleaned or len(cleaned) > MAX_FORMAT_LABEL_LENGTH:
            raise _invalid(f"'{name}' has an invalid length.")
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
            raise _invalid(f"'{name}' contains control characters.")
        return cleaned
    if kind == "format":
        if not isinstance(value, str):
            raise _invalid(f"'{name}' must be a string.")
        fmt = value.strip().lower()
        if len(fmt) > MAX_FORMAT_LENGTH or not FORMAT_RE.match(fmt):
            raise _invalid(f"'{name}' is not a valid format.")
        return fmt
    if kind == "title":
        if not isinstance(value, str):
            raise _invalid(f"'{name}' must be a string.")
        cleaned = " ".join("".join(ch if ch >= " " and ch != "\x7f" else " " for ch in value).split())
        if not cleaned or len(cleaned) > 240:
            raise _invalid(f"'{name}' has an invalid length.")
        return cleaned
    if kind == "platform":
        if not isinstance(value, str):
            raise _invalid(f"'{name}' must be a string.")
        platform = value.strip().lower()
        if platform not in SUPPORTED_PLATFORMS:
            raise _invalid(f"'{name}' is not a supported platform.")
        return platform
    if kind == "limit":
        if isinstance(value, bool) or not isinstance(value, int):
            raise _invalid(f"'{name}' must be an integer.")
        if value < 1 or value > MAX_DOWNLOAD_HISTORY:
            raise _invalid(f"'{name}' must be between 1 and {MAX_DOWNLOAD_HISTORY}.")
        return value
    raise _invalid(f"Unsupported parameter schema for '{name}'.")  # pragma: no cover


def validate_request(message: Any) -> tuple[str, str, dict[str, Any]]:
    """Validate an incoming request object and return (id, op, params)."""
    if not isinstance(message, dict):
        raise HostError("invalid_request", "Request must be a JSON object.")
    extra = set(message) - {"id", "op", "params"}
    if extra:
        raise HostError("invalid_request", "Request contains unsupported fields.")
    request_id = message.get("id")
    if not isinstance(request_id, str) or not REQUEST_ID_RE.match(request_id):
        raise HostError("invalid_request", "Request id is missing or invalid.")
    op = message.get("op")
    if not isinstance(op, str) or op not in OP_SCHEMAS:
        raise HostError("unsupported_operation", "Unsupported operation.")
    raw_params = message.get("params", {})
    if raw_params is None:
        raw_params = {}
    if not isinstance(raw_params, dict):
        raise HostError("invalid_params", "Operation parameters must be a JSON object.")

    schema = OP_SCHEMAS[op]
    unknown = set(raw_params) - set(schema)
    if unknown:
        raise HostError("invalid_params", "Operation contains unsupported parameters.")

    params: dict[str, Any] = {}
    for name, (kind, required) in schema.items():
        if name not in raw_params or raw_params[name] is None:
            if required:
                raise HostError("invalid_params", f"Missing required parameter '{name}'.")
            continue
        params[name] = _validate_value(name, kind, raw_params[name])

    if op == "get_download_history" and "limit" not in params:
        params["limit"] = DEFAULT_DOWNLOAD_HISTORY
    return request_id, op, params


def ok_response(request_id: Any, data: Any) -> dict[str, Any]:
    return {"id": request_id if isinstance(request_id, str) else None, "ok": True, "data": data}


def error_response(request_id: Any, error: HostError) -> dict[str, Any]:
    return {
        "id": request_id if isinstance(request_id, str) else None,
        "ok": False,
        "error": error.to_dict(),
    }
