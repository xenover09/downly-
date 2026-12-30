"""Strict schema validation tests for host requests and URL allowlisting."""

from __future__ import annotations

import pytest

from downly_host.constants import MAX_DOWNLOAD_HISTORY, MAX_URL_LENGTH
from downly_host.errors import HostError
from downly_host.protocol import error_response, ok_response, validate_request
from downly_host.urls import platform_for_host, platform_for_url

TOKEN = "eyJmb28iOiJiYXIifQ." + "A" * 43
JOB_ID = "AbCdEf12_-"


def request(op: str, params: dict | None = None, request_id: str = "r1") -> dict:
    return {"id": request_id, "op": op, "params": {} if params is None else params}


def assert_invalid(message: dict, code: str, contains: str | None = None) -> HostError:
    with pytest.raises(HostError) as excinfo:
        validate_request(message)
    assert excinfo.value.code == code
    if contains:
        assert contains in excinfo.value.message
    return excinfo.value


def test_every_documented_operation_has_a_schema():
    from downly_host.protocol import OP_SCHEMAS

    assert set(OP_SCHEMAS) == {
        "get_status",
        "start_desktop",
        "inspect_media",
        "start_download",
        "get_download_status",
        "pause_download",
        "resume_download",
        "cancel_download",
        "retry_download",
        "get_download_history",
        "open_file",
        "reveal_file",
        "open_downloads_folder",
    }


def test_validate_request_accepts_valid_operations():
    assert validate_request(request("get_status")) == ("r1", "get_status", {})
    assert validate_request(request("start_desktop")) == ("r1", "start_desktop", {})
    assert validate_request(request("open_downloads_folder")) == ("r1", "open_downloads_folder", {})

    url = "https://www.youtube.com/shorts/dQw4w9WgXcQ"
    assert validate_request(request("inspect_media", {"url": f"  {url}  "})) == (
        "r1",
        "inspect_media",
        {"url": url},
    )

    params = {
        "token": f" {TOKEN} ",
        "format": " MP4 ",
        "format_label": "  Up to 720p ",
        "title": "  My\nvideo\t title  ",
        "platform": "YouTube",
    }
    _, op, cleaned = validate_request(request("start_download", params))
    assert op == "start_download"
    assert cleaned == {
        "token": TOKEN,
        "format": "mp4",
        "format_label": "Up to 720p",
        "title": "My video title",
        "platform": "youtube",
    }

    # Optional fields may be omitted or null.
    _, _, minimal = validate_request(request("start_download", {"token": TOKEN, "title": None}))
    assert minimal == {"token": TOKEN}

    for op in ("get_download_status", "pause_download", "resume_download", "cancel_download", "retry_download", "open_file", "reveal_file"):
        assert validate_request(request(op, {"job_id": JOB_ID})) == ("r1", op, {"job_id": JOB_ID})

    assert validate_request(request("get_download_history")) == ("r1", "get_download_history", {"limit": 30})
    assert validate_request(request("get_download_history", {"limit": 1})) == ("r1", "get_download_history", {"limit": 1})
    assert validate_request(request("get_download_history", {"limit": MAX_DOWNLOAD_HISTORY})) == (
        "r1",
        "get_download_history",
        {"limit": MAX_DOWNLOAD_HISTORY},
    )


def test_request_id_op_and_envelope_validation():
    assert_invalid("not a dict", "invalid_request")  # type: ignore[arg-type]
    assert_invalid(["r1"], "invalid_request")  # type: ignore[arg-type]
    assert_invalid({"op": "get_status"}, "invalid_request")
    assert_invalid({"id": "", "op": "get_status"}, "invalid_request")
    assert_invalid({"id": "has space", "op": "get_status"}, "invalid_request")
    assert_invalid({"id": "x" * 65, "op": "get_status"}, "invalid_request")
    assert_invalid({"id": 42, "op": "get_status"}, "invalid_request")
    assert_invalid({"id": "r1", "op": "get_status", "extra": 1}, "invalid_request")
    assert_invalid({"id": "r1"}, "unsupported_operation")
    assert_invalid({"id": "r1", "op": "delete_everything"}, "unsupported_operation")
    assert_invalid({"id": "r1", "op": 123}, "unsupported_operation")
    assert_invalid({"id": "r1", "op": "get_status", "params": []}, "invalid_params")
    assert_invalid({"id": "r1", "op": "get_status", "params": {"x": 1}}, "invalid_params")
    # Null params are treated as an empty object.
    assert validate_request({"id": "r1", "op": "get_status", "params": None}) == ("r1", "get_status", {})


@pytest.mark.parametrize(
    "message, code",
    [
        (request("get_status", {"unexpected": True}), "invalid_params"),
        (request("inspect_media"), "invalid_params"),
        (request("inspect_media", {"url": 123}), "invalid_params"),
        (request("inspect_media", {"url": ""}), "invalid_params"),
        (request("inspect_media", {"url": "   "}), "invalid_params"),
        (request("inspect_media", {"url": "https://www.youtube.com/watch?v=" + "a" * MAX_URL_LENGTH}), "invalid_params"),
        (request("inspect_media", {"url": "https://www.youtube.com/watch?v=x\n&pw=1"}), "invalid_params"),
        (request("inspect_media", {"url": "https://www.youtube.com/watch?v=x\x7f"}), "invalid_params"),
        (request("inspect_media", {"url": "javascript:alert(1)"}), "invalid_params"),
        (request("inspect_media", {"url": "file:///C:/video.mp4"}), "invalid_params"),
        (request("inspect_media", {"url": "ftp://youtube.com/watch?v=x"}), "invalid_params"),
        (request("inspect_media", {"url": "https://example.com/video"}), "unsupported_platform"),
        (request("inspect_media", {"url": "https://www.youtube.com.evil.example/watch?v=x"}), "unsupported_platform"),
        (request("inspect_media", {"url": "https://user@www.youtube.com/watch?v=x"}), "unsupported_platform"),
        (request("inspect_media", {"url": "https://www.youtube.com:8443/watch?v=x"}), "unsupported_platform"),
        (request("inspect_media", {"url": "http://127.0.0.1:8000/api/v1/health"}), "unsupported_platform"),
        (request("start_download"), "invalid_params"),
        (request("start_download", {"token": "short"}), "invalid_params"),
        (request("start_download", {"token": "a" * 9 + "." + "b" * 43}), "invalid_params"),
        (request("start_download", {"token": "a" * 8 + "." + "b" * 43}), "invalid_params"),
        (request("start_download", {"token": "a" * 16 + "." + "b" * 15}), "invalid_params"),
        (request("start_download", {"token": TOKEN + "!"}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "format": "x"}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "format": "mp4; rm -rf"}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "format": "a" * 17}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "format_label": ""}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "format_label": "a" * 81}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "format_label": "bad\nlabel"}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "title": ""}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "title": "   "}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "title": "a" * 241}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "platform": "vimeo"}), "invalid_params"),
        (request("start_download", {"token": TOKEN, "path": "C:\\evil"}), "invalid_params"),
        (request("get_download_status"), "invalid_params"),
        (request("get_download_status", {"job_id": "short"}), "invalid_params"),
        (request("get_download_status", {"job_id": "bad id!"}), "invalid_params"),
        (request("get_download_status", {"job_id": "a" * 65}), "invalid_params"),
        (request("get_download_status", {"job_id": JOB_ID, "extra": True}), "invalid_params"),
        (request("open_file", {"job_id": "../secret"}), "invalid_params"),
        (request("retry_download", {"job_id": 12345678}), "invalid_params"),
        (request("get_download_history", {"limit": 0}), "invalid_params"),
        (request("get_download_history", {"limit": -1}), "invalid_params"),
        (request("get_download_history", {"limit": MAX_DOWNLOAD_HISTORY + 1}), "invalid_params"),
        (request("get_download_history", {"limit": True}), "invalid_params"),
        (request("get_download_history", {"limit": "5"}), "invalid_params"),
        (request("get_download_history", {"limit": 2.5}), "invalid_params"),
        (request("get_download_history", {"path": "x"}), "invalid_params"),
    ],
)
def test_validate_request_rejects_invalid_messages(message, code):
    assert_invalid(message, code)


def test_response_envelopes_preserve_valid_string_ids_only():
    assert ok_response("r1", {"a": 1}) == {"id": "r1", "ok": True, "data": {"a": 1}}
    assert ok_response(123, None) == {"id": None, "ok": True, "data": None}
    error = HostError("invalid_params", "Bad", detail="More")
    assert error_response("r2", error) == {
        "id": "r2",
        "ok": False,
        "error": {"code": "invalid_params", "message": "Bad", "detail": "More"},
    }
    assert error_response(None, HostError("host_error", "Oops")) == {
        "id": None,
        "ok": False,
        "error": {"code": "host_error", "message": "Oops"},
    }


@pytest.mark.parametrize(
    "url, platform",
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube"),
        ("https://youtube.com/watch?v=dQw4w9WgXcQ", "youtube"),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ", "youtube"),
        ("https://youtu.be/dQw4w9WgXcQ", "youtube"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "youtube"),
        ("https://www.instagram.com/reel/CxYz12AbC/", "instagram"),
        ("https://instagram.com/p/CxYz12AbC/", "instagram"),
        ("https://www.facebook.com/watch/?v=123", "facebook"),
        ("https://fb.watch/abc/", "facebook"),
        ("https://www.tiktok.com/@a/video/123", "tiktok"),
        ("https://vm.tiktok.com/abc/", "tiktok"),
        ("https://www.pinterest.com/pin/123/", "pinterest"),
        ("https://pin.it/abc/", "pinterest"),
        ("https://uk.pinterest.com/pin/123/", "pinterest"),
        ("http://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube"),
        ("https://WWW.YOUTUBE.COM/watch?v=dQw4w9WgXcQ", "youtube"),
        ("https://www.youtube.com:443/watch?v=dQw4w9WgXcQ", "youtube"),
    ],
)
def test_platform_for_url_accepts_supported_hosts(url, platform):
    assert platform_for_url(url) == platform


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not a url",
        "https://example.com/watch?v=1",
        "https://www.youtube.com.evil.example/watch?v=1",
        "https://evil-youtube.com/watch?v=1",
        "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
        "https://user:pass@www.youtube.com/watch?v=1",
        "https://www.youtube.com:8443/watch?v=1",
        "https://www.youtube.com:abc/watch?v=1",
        "javascript:alert(1)",
        "data:text/html,hi",
        "file:///C:/Windows/win.ini",
        "https://127.0.0.1/watch?v=1",
        "https://www.youtube.com/watch?v=1 and more",
        "https://www.youtube.com/watch?v=1\nabc",
        "https://www.pinterest.com.evil.example/pin/1/",
        "https://abc.pinterest.com/pin/1/",
        "https://com.pinterest.com/pin/1/",
        "https://www.instagram.com/" + "a" * 2049,
        None,
        123,
    ],
)
def test_platform_for_url_rejects_unsupported_or_dangerous_urls(url):
    assert platform_for_url(url) is None  # type: ignore[arg-type]


def test_platform_for_host_normalizes_case_and_trailing_dot():
    assert platform_for_host("WWW.YouTube.com.") == "youtube"
    assert platform_for_host("uk.pinterest.com") == "pinterest"
    assert platform_for_host("evil.com") is None
    assert platform_for_host("") is None
