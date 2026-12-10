"""Restricted HTTPS fetcher with host allow-listing, size caps, and timeout enforcement."""

from __future__ import annotations

from urllib.parse import urljoin, urlparse

import httpx

ALLOWED_FETCH_HOSTS: frozenset[str] = frozenset({"news.google.com", "www.ptt.cc"})
MAX_RESPONSE_BYTES: int = 5 * 1024 * 1024  # 5 MiB
DEFAULT_USER_AGENT: str = "Mozilla/5.0 (compatible; tw-deals-radar/0.1)"


def validate_fetch_url(
    url: str,
    *,
    allowed_hosts: frozenset[str] = ALLOWED_FETCH_HOSTS,
) -> str:
    """Validate that url uses HTTPS and points to an allow-listed host."""
    if not url or not isinstance(url, str):
        raise ValueError("Fetch URL must be a non-empty string.")
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() != "https":
        raise ValueError(f"Only HTTPS URLs are allowed for fetching (got {parsed.scheme!r}).")
    hostname = (parsed.hostname or "").lower()
    if not hostname or hostname not in allowed_hosts:
        raise ValueError(f"Host {hostname!r} is not in fetch allow-list.")
    return url.strip()


def fetch_text(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
    allowed_hosts: frozenset[str] = ALLOWED_FETCH_HOSTS,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> str:
    """Fetch UTF-8 text from an allow-listed HTTPS endpoint with strict size and redirect checks."""
    current_url = validate_fetch_url(url, allowed_hosts=allowed_hosts)
    req_headers = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        req_headers.update(headers)

    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        for _ in range(3):
            validate_fetch_url(current_url, allowed_hosts=allowed_hosts)
            with client.stream("GET", current_url, headers=req_headers) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("Redirect response missing Location header.")
                    current_url = validate_fetch_url(
                        urljoin(current_url, location), allowed_hosts=allowed_hosts
                    )
                    continue

                response.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(
                            f"Response exceeded maximum allowed size of {max_bytes} bytes."
                        )
                    chunks.append(chunk)
                encoding = response.encoding or "utf-8"
                return b"".join(chunks).decode(encoding, errors="replace")

    raise ValueError("Too many redirects while fetching URL.")
