"""SSRF-hardened HTTP client with manual redirect validation."""

from __future__ import annotations

from typing import Callable, Optional, Tuple
from urllib.parse import urljoin

import httpx

from app.core.exceptions import SsrfBlockedError, UpstreamApiError
from app.core.security import sanitize_and_validate_url, verify_public_dns_resolution

SAFE_USER_AGENT = "DOWNLY-MediaInspector/1.0 (+https://downly.app)"


async def safe_fetch(
    client: httpx.AsyncClient,
    url: str,
    *,
    allowed_host_check: Callable[[str], bool],
    max_redirects: int = 5,
    verify_dns: bool = True,
    headers: Optional[dict[str, str]] = None,
    platform: Optional[str] = None,
) -> Tuple[httpx.Response, str]:
    """Perform a GET request with SSRF DNS checks and strict per-hop redirect validation."""
    current_url = sanitize_and_validate_url(url).normalized
    req_headers = {"User-Agent": SAFE_USER_AGENT, "Accept": "application/json,text/html,*/*;q=0.8"}
    if headers:
        req_headers.update(headers)

    for _hop in range(max_redirects + 1):
        parsed = sanitize_and_validate_url(current_url)
        if not allowed_host_check(parsed.hostname):
            raise SsrfBlockedError(
                f"Host '{parsed.hostname}' is outside the authorized domain allowlist."
            )
        if verify_dns:
            verify_public_dns_resolution(parsed.hostname)

        try:
            response = await client.get(
                current_url,
                headers=req_headers,
                follow_redirects=False,
            )
        except httpx.TimeoutException as exc:
            raise UpstreamApiError(
                "The upstream platform timed out while responding.",
                platform=platform,
                detail="Please try again in a moment.",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise UpstreamApiError(
                "Unable to reach the upstream platform.",
                platform=platform,
                detail="Check network connectivity or try again shortly.",
                status_code=502,
            ) from exc

        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get("location")
            if not location:
                raise UpstreamApiError(
                    "Upstream platform returned an incomplete redirect.",
                    platform=platform,
                )
            next_url = urljoin(current_url, location.strip())
            next_sanitized = sanitize_and_validate_url(next_url)
            if not allowed_host_check(next_sanitized.hostname):
                raise SsrfBlockedError(
                    f"Redirect target '{next_sanitized.hostname}' is not on the authorized allowlist."
                )
            current_url = next_sanitized.normalized
            continue

        return response, current_url

    raise UpstreamApiError(
        "Too many redirects while resolving the media URL.",
        platform=platform,
        status_code=502,
    )
