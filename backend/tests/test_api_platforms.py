"""End-to-end FastAPI endpoint tests using deterministic httpx MockTransport."""

from __future__ import annotations

import json
from typing import Dict

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import create_download_token
from app.main import create_app


def make_test_settings(**overrides) -> Settings:
    defaults: Dict[str, object] = {
        "app_env": "test",
        "downly_signing_secret": "test-signing-secret-1234567890",
        "cors_origins": "http://localhost:5173",
        "rate_limit_requests": 20,
        "rate_limit_window_seconds": 60,
        "max_download_size_mb": 1,
        "youtube_api_key": "",
        "instagram_access_token": "",
        "pinterest_access_token": "",
        "facebook_access_token": "",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def build_client(handler, **setting_overrides) -> TestClient:
    settings = make_test_settings(**setting_overrides)
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    app = create_app(settings=settings, http_client=async_client, verify_dns=False)
    return TestClient(app)


def test_health_and_security_headers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    with build_client(handler) as client:
        res = client.get("/api/v1/health")
        assert res.status_code == 200
        assert res.json()["status"] == "ok"
        assert res.headers["X-Content-Type-Options"] == "nosniff"
        assert res.headers["X-Frame-Options"] == "DENY"
        assert "X-Request-ID" in res.headers


def test_youtube_inspect_oembed_and_thumbnail_download() -> None:
    fake_jpg = b"\xff\xd8\xff\xe0" + b"JPEGDATA" * 32

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.youtube.com" and request.url.path == "/oembed":
            return httpx.Response(
                200,
                json={
                    "title": "Linear Architecture Walkthrough",
                    "author_name": "Design Channel",
                    "author_url": "https://www.youtube.com/@design",
                    "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                },
            )
        if request.url.host == "i.ytimg.com":
            return httpx.Response(
                200,
                content=fake_jpg,
                headers={"content-type": "image/jpeg", "content-length": str(len(fake_jpg))},
            )
        return httpx.Response(404)

    with build_client(handler) as client:
        inspect_res = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://youtu.be/dQw4w9WgXcQ"},
        )
        assert inspect_res.status_code == 200
        data = inspect_res.json()
        assert data["platform"] == "youtube"
        assert data["title"] == "Linear Architecture Walkthrough"
        assert data["creator_name"] == "Design Channel"
        assert data["download_capability"] == "partial"
        assert len(data["formats"]) == 1
        assert data["formats"][0]["downloadable"] is True
        assert "Terms of Service" in data["limitation_reason"]
        assert data["thumbnail_download_token"]

        token = data["formats"][0]["download_token"]
        preview_res = client.get(f"/api/v1/media/preview?token={token}")
        assert preview_res.status_code == 200
        assert preview_res.headers["content-disposition"].startswith("inline;")

        dl_res = client.get("/api/v1/media/download?token={}".format(data["thumbnail_download_token"]))
        assert dl_res.status_code == 200
        assert dl_res.content == fake_jpg
        assert dl_res.headers["content-type"] == "image/jpeg"
        assert "attachment; filename=" in dl_res.headers["content-disposition"]
        assert "_thumbnail" in dl_res.headers["content-disposition"]

        dl_res = client.get(f"/api/v1/media/download?token={token}")
        assert dl_res.status_code == 200
        assert dl_res.content == fake_jpg
        assert dl_res.headers["content-type"] == "image/jpeg"
        assert "attachment; filename=" in dl_res.headers["content-disposition"]


def test_youtube_data_api_enrichment() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.youtube.com" and request.url.path == "/oembed":
            return httpx.Response(
                200,
                json={
                    "title": "Fallback Title",
                    "author_name": "Channel",
                    "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                },
            )
        if request.url.host == "www.googleapis.com":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "snippet": {
                                "title": "Official API Enriched Title",
                                "channelTitle": "Official Channel",
                                "thumbnails": {
                                    "maxres": {
                                        "url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg"
                                    }
                                },
                            },
                            "contentDetails": {"duration": "PT4M13S"},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    with build_client(handler, youtube_api_key="dummy-yt-key") as client:
        res = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["title"] == "Official API Enriched Title"
        assert body["duration_formatted"] == "4:13"
        assert body["duration_seconds"] == 253
        assert body["thumbnail_url"] == "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg"


def test_instagram_without_token_and_stories_rejection() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.instagram.com":
            html = (
                '<html><head>'
                '<meta property="og:title" content="Creator on Instagram: Public Reel Caption" />'
                '<meta name="twitter:title" content="Creator (@creator_handle) • Instagram reel" />'
                '<meta property="og:image" content="https://scontent.cdninstagram.com/v/preview.jpg" />'
                '</head></html>'
            )
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})
        return httpx.Response(500)

    with build_client(handler) as client:
        res = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://www.instagram.com/reel/C9abcDEF123/"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["platform"] == "instagram"
        assert body["download_capability"] == "unavailable"
        assert body["formats"] == []
        assert body["creator_name"] == "@creator_handle"
        assert body["thumbnail_url"] == "https://scontent.cdninstagram.com/v/preview.jpg"
        assert body["preview_token"] is not None
        assert "INSTAGRAM_ACCESS_TOKEN" in body["limitation_reason"]

        stories = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://www.instagram.com/stories/someuser/123456/"},
        )
        assert stories.status_code == 403
        assert stories.json()["code"] == "media_unavailable"


def test_instagram_with_official_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.facebook.com":
            return httpx.Response(
                200,
                json={
                    "title": "Minimalist Workspace Setup",
                    "author_name": "creator_studio",
                    "thumbnail_url": "https://scontent.cdninstagram.com/v/thumb.jpg",
                },
            )
        return httpx.Response(404)

    with build_client(handler, instagram_access_token="APP|TOKEN") as client:
        res = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://www.instagram.com/p/C9abcDEF123/"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["title"] == "Minimalist Workspace Setup"
        assert body["creator_name"] == "@creator_studio"
        assert body["download_capability"] == "unavailable"


def test_pinterest_pin_it_safe_redirect_and_download() -> None:
    fake_png = b"\x89PNG\r\n\x1a\n" + b"PNGDATA" * 20

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "pin.it":
            return httpx.Response(
                302,
                headers={"location": "https://www.pinterest.com/pin/9876543210/"},
            )
        if request.url.host == "www.pinterest.com" and request.url.path == "/pin/9876543210/":
            return httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"})
        if request.url.host == "www.pinterest.com" and request.url.path == "/oembed.json":
            return httpx.Response(
                200,
                json={
                    "title": "Dark UI Typography Grid",
                    "author_name": "Studio Pin",
                    "author_url": "https://www.pinterest.com/studiopin/",
                    "thumbnail_url": "https://i.pinimg.com/originals/11/22/33/ui-grid.png",
                },
            )
        if request.url.host == "i.pinimg.com":
            return httpx.Response(
                200,
                content=fake_png,
                headers={"content-type": "image/png", "content-length": str(len(fake_png))},
            )
        return httpx.Response(404)

    with build_client(handler) as client:
        res = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://pin.it/xyz987"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["platform"] == "pinterest"
        assert body["media_id"] == "9876543210"
        assert body["download_capability"] == "available"
        assert body["formats"][0]["format"] == "png"

        token = body["formats"][0]["download_token"]
        dl = client.get(f"/api/v1/media/download?token={token}")
        assert dl.status_code == 200
        assert dl.content == fake_png
        assert dl.headers["content-type"] == "image/png"


def test_pinterest_pin_it_via_api_shortener_and_og_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "pin.it":
            return httpx.Response(
                308,
                headers={"location": "https://api.pinterest.com/url_shortener/4uQ7vPQf0/redirect/"},
            )
        if request.url.host == "api.pinterest.com":
            return httpx.Response(
                302,
                headers={"location": "https://www.pinterest.com/pin/937804322420682494/sent/?sfo=1"},
            )
        if request.url.host == "www.pinterest.com" and request.url.path.startswith("/pin/937804322420682494"):
            html = (
                '<html><head>'
                '<meta property="og:title" content="Silhouette Forest Clip" />'
                '<meta property="og:image" content="https://i.pinimg.com/736x/45/2c/92/clip.jpg" />'
                '<script type="application/ld+json">{"@type":"VideoObject","duration":"PT30S"}</script>'
                '</head></html>'
            )
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})
        if request.url.host == "www.pinterest.com" and request.url.path == "/oembed.json":
            return httpx.Response(200, json={"title": " ", "author_name": "Dear Sachin"})
        return httpx.Response(404)

    with build_client(handler) as client:
        res = client.post("/api/v1/media/inspect", json={"url": "https://pin.it/4uQ7vPQf0"})
        assert res.status_code == 200
        body = res.json()
        assert body["media_id"] == "937804322420682494"
        assert body["title"] == "Silhouette Forest Clip"
        assert body["creator_name"] == "Dear Sachin"
        assert body["duration_formatted"] == "0:30"
        assert body["download_capability"] == "available"
        assert body["formats"][0]["format"] == "jpg"


def test_pinterest_malicious_redirect_is_blocked() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "pin.it":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200)

    with build_client(handler) as client:
        res = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://pin.it/evilredirect"},
        )
        assert res.status_code == 403
        assert res.json()["code"] == "security_blocked"


def test_download_rejects_oversized_or_non_media_response() -> None:
    secret = "test-signing-secret-1234567890"
    token = create_download_token(
        secret=secret,
        media_url="https://i.pinimg.com/originals/large.jpg",
        filename="large.jpg",
        mime_type="image/jpeg",
        platform="pinterest",
    )

    def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>Not an image</html>", headers={"content-type": "text/html"})

    with build_client(html_handler) as client:
        res = client.get(f"/api/v1/media/download?token={token}")
        assert res.status_code == 422

    def oversized_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"X" * (2 * 1024 * 1024),
            headers={"content-type": "image/jpeg"},
        )

    with build_client(oversized_handler, max_download_size_mb=1) as client:
        res = client.get(f"/api/v1/media/download?token={token}")
        assert res.status_code == 413
        assert res.json()["code"] == "file_too_large"


def test_rate_limiting_enforced() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    with build_client(handler, rate_limit_requests=2, rate_limit_window_seconds=60) as client:
        assert client.get("/api/v1/platforms").status_code == 200
        assert client.get("/api/v1/platforms").status_code == 200
        limited = client.get("/api/v1/platforms")
        assert limited.status_code == 429
        assert limited.json()["code"] == "rate_limit_exceeded"
        assert "Retry-After" in limited.headers


def test_facebook_public_video_metadata_and_embed_preview() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.facebook.com" and request.url.path.rstrip("/") == "/watch":
            html = (
                '<html><head>'
                '<meta property="og:title" content="Public Facebook Video" />'
                '<meta property="og:image" content="https://example.com/preview.jpg" />'
                '</head></html>'
            )
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})
        return httpx.Response(404)

    with build_client(handler) as client:
        response = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://www.facebook.com/watch/?v=123456789"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["platform"] == "facebook"
        assert body["title"] == "Public Facebook Video"
        assert body["download_capability"] == "unavailable"
        assert body["formats"] == []
        assert "plugins/video.php" in body["embed_url"]
        assert body["authorized_alternative_url"].endswith("watch?v=123456789")


def test_platforms_status_includes_all_supported_platforms() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    with build_client(handler) as client:
        response = client.get("/api/v1/platforms")
        assert response.status_code == 200
        platforms = {item["platform"] for item in response.json()["platforms"]}
        assert platforms == {"youtube", "instagram", "pinterest", "facebook", "tiktok"}
        tiktok = next(item for item in response.json()["platforms"] if item["platform"] == "tiktok")
        assert "vm.tiktok.com" in tiktok["supported_domains"]
        assert "vt.tiktok.com" in tiktok["supported_domains"]


def test_tiktok_inspect_oembed_and_thumbnail_download() -> None:
    fake_jpeg = b"\xff\xd8\xff\xe0" + b"JPEGDATA" * 24

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.tiktok.com" and request.url.path == "/oembed":
            assert (
                request.url.params.get("url")
                == "https://www.tiktok.com/@creator/video/7312345678901234567"
            )
            return httpx.Response(
                200,
                json={
                    "title": "Public TikTok Test Post",
                    "author_name": "Creator Studio",
                    "author_url": "https://www.tiktok.com/@creator",
                    "thumbnail_url": "https://p16-sign-va.tiktokcdn.com/tos-maliva-p-0068/thumb.jpeg?x-expires=1",
                },
            )
        if request.url.host == "p16-sign-va.tiktokcdn.com":
            return httpx.Response(
                200,
                content=fake_jpeg,
                headers={"content-type": "image/jpeg", "content-length": str(len(fake_jpeg))},
            )
        return httpx.Response(404)

    with build_client(handler) as client:
        res = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://www.tiktok.com/@creator/video/7312345678901234567?is_from_webapp=1"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["platform"] == "tiktok"
        assert body["platform_display_name"] == "TikTok"
        assert body["canonical_url"] == "https://www.tiktok.com/@creator/video/7312345678901234567"
        assert body["media_id"] == "7312345678901234567"
        assert body["title"] == "Public TikTok Test Post"
        assert body["creator_name"] == "Creator Studio"
        assert body["download_capability"] == "partial"
        assert body["thumbnail_download_token"]
        assert body["formats"][0]["id"] == "tiktok-thumb-jpeg"
        assert body["formats"][0]["format"] == "jpeg"
        assert "Private, login-gated, or region-restricted" in body["limitation_reason"]

        token = body["formats"][0]["download_token"]
        dl = client.get(f"/api/v1/media/download?token={token}")
        assert dl.status_code == 200
        assert dl.content == fake_jpeg
        assert dl.headers["content-type"] == "image/jpeg"

        thumb_dl = client.get(
            "/api/v1/media/download?token=" + body["thumbnail_download_token"]
        )
        assert thumb_dl.status_code == 200
        assert thumb_dl.content == fake_jpeg
        assert "_thumbnail" in thumb_dl.headers["content-disposition"]


def test_tiktok_short_link_resolves_and_maps_photo_posts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "vm.tiktok.com":
            return httpx.Response(
                302,
                headers={"location": "https://www.tiktok.com/@creator/photo/7312345678901234567?lang=en"},
            )
        if request.url.host == "www.tiktok.com" and request.url.path == "/oembed":
            return httpx.Response(
                200,
                json={
                    "title": "Photo Carousel Post",
                    "author_name": "Creator Studio",
                    "thumbnail_url": "https://p19-sign.tiktokcdn-us.com/tos-maliva-p-0068/thumb.webp",
                },
            )
        if request.url.host == "www.tiktok.com" and request.url.path.startswith("/@creator/photo/"):
            return httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"})
        return httpx.Response(404)

    with build_client(handler) as client:
        res = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://vm.tiktok.com/ZMabc123/"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["canonical_url"] == "https://www.tiktok.com/@creator/photo/7312345678901234567"
        assert body["media_type"] == "image"
        assert body["formats"][0]["format"] == "webp"
        assert body["formats"][0]["mime_type"] == "image/webp"


def test_tiktok_short_link_blocks_untrusted_redirect_and_maps_unavailable() -> None:
    def evil_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "vm.tiktok.com":
            return httpx.Response(302, headers={"location": "https://evil.example.com/video/123456"})
        return httpx.Response(404)

    with build_client(evil_handler) as client:
        blocked = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://vm.tiktok.com/ZMevil123/"},
        )
        assert blocked.status_code == 403
        assert blocked.json()["code"] == "security_blocked"

    def missing_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.tiktok.com" and request.url.path == "/oembed":
            return httpx.Response(400, json={"message": "Something went wrong"})
        return httpx.Response(404)

    with build_client(missing_handler) as client:
        missing = client.post(
            "/api/v1/media/inspect",
            json={"url": "https://www.tiktok.com/@creator/video/7312345678901234567"},
        )
        assert missing.status_code == 404
        assert missing.json()["code"] == "media_unavailable"
