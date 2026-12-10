"""PTT Lifeismoney board fetcher with HTML list parsing and Atom XML fallback."""

from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import defusedxml.ElementTree as ET
from bs4 import BeautifulSoup

from tw_deals_radar.fetchers.http_client import fetch_text
from tw_deals_radar.models import RawDealPost, sanitize_http_url

TAIPEI_TZ = ZoneInfo("Asia/Taipei")
PTT_INDEX_URL = "https://www.ptt.cc/bbs/Lifeismoney/index.html"
PTT_ATOM_URL = "https://www.ptt.cc/atom/Lifeismoney.xml"
PTT_HEADERS = {"Cookie": "over18=1"}
ALLOWED_PTT_TAGS = ("[情報]", "[省錢]")


def _parse_nrec(raw: str) -> int:
    """Convert PTT push count text ('爆', 'X1', 'XX', '37') to integer score."""
    text = raw.strip()
    if not text:
        return 0
    if text == "爆":
        return 100
    if text == "XX":
        return -100
    if text.startswith("X") and len(text) > 1 and text[1:].isdigit():
        return -10 * int(text[1:])
    if text.isdigit():
        return int(text)
    return 0


def _parse_ptt_date(mmdd: str) -> str:
    """Convert PTT MM/DD date string into an Asia/Taipei ISO-8601 timestamp."""
    now = datetime.now(TAIPEI_TZ)
    match = re.match(r"^\s*(\d{1,2})/(\d{1,2})\s*$", mmdd)
    if not match:
        return now.isoformat(timespec="seconds")
    month, day = int(match.group(1)), int(match.group(2))
    year = now.year
    try:
        candidate = datetime(year, month, day, now.hour, now.minute, tzinfo=TAIPEI_TZ)
        # Handle year rollover around Jan 1
        if (candidate - now).days > 7:
            candidate = candidate.replace(year=year - 1)
        return candidate.isoformat(timespec="seconds")
    except ValueError:
        return now.isoformat(timespec="seconds")


def parse_ptt_index_html(html: str) -> tuple[list[RawDealPost], str | None]:
    """Parse PTT Lifeismoney board index HTML into RawDealPost items and previous-page URL."""
    soup = BeautifulSoup(html, "html.parser")
    posts: list[RawDealPost] = []

    for ent in soup.select("div.r-ent"):
        link_el = ent.select_one("div.title > a")
        if link_el is None:
            continue
        title = link_el.get_text(strip=True)
        if not title.startswith(ALLOWED_PTT_TAGS):
            continue

        href = link_el.get("href")
        if not href:
            continue
        abs_url = sanitize_http_url(urljoin("https://www.ptt.cc", str(href)))
        if not abs_url:
            continue

        nrec_el = ent.select_one("div.nrec")
        community_score = _parse_nrec(nrec_el.get_text(strip=True) if nrec_el else "")
        date_el = ent.select_one("div.meta > div.date")
        published_at = _parse_ptt_date(date_el.get_text(strip=True) if date_el else "")

        post_id = hashlib.sha256(f"ptt:{abs_url}".encode("utf-8")).hexdigest()[:16]
        posts.append(
            RawDealPost(
                id=f"ptt-{post_id}",
                source="ptt_lifeismoney",
                source_name="PTT 省錢版",
                title=title,
                url=abs_url,
                published_at=published_at,
                summary="",
                community_score=community_score,
            )
        )

    prev_url: str | None = None
    for btn in soup.select("div.btn-group-paging a.btn.wide"):
        if "上頁" in btn.get_text():
            href = btn.get("href")
            if href:
                prev_url = sanitize_http_url(urljoin("https://www.ptt.cc", str(href)))
            break

    return posts, prev_url


def parse_ptt_atom_xml(xml_text: str) -> list[RawDealPost]:
    """Parse PTT Atom XML fallback feed safely using defusedxml."""
    root = ET.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    posts: list[RawDealPost] = []

    for entry in root.findall("atom:entry", ns):
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        if not title.startswith(ALLOWED_PTT_TAGS):
            continue
        link_el = entry.find("atom:link", ns)
        href = link_el.get("href") if link_el is not None else None
        url = sanitize_http_url(href)
        if not url:
            continue
        updated = (entry.findtext("atom:updated", default="", namespaces=ns) or "").strip()
        if not updated:
            updated = datetime.now(TAIPEI_TZ).isoformat(timespec="seconds")
        post_id = hashlib.sha256(f"ptt:{url}".encode("utf-8")).hexdigest()[:16]
        posts.append(
            RawDealPost(
                id=f"ptt-{post_id}",
                source="ptt_lifeismoney",
                source_name="PTT 省錢版",
                title=title,
                url=url,
                published_at=updated,
                summary="",
                community_score=0,
            )
        )
    return posts


def fetch_ptt_lifeismoney_deals(
    pages: int = 3,
    *,
    delay_seconds: float = 0.35,
) -> tuple[list[RawDealPost], list[str]]:
    """Fetch recent [情報]/[省錢] posts from PTT Lifeismoney, falling back to Atom XML."""
    seen_urls: set[str] = set()
    results: list[RawDealPost] = []
    errors: list[str] = []

    current_url: str | None = PTT_INDEX_URL
    try:
        for page_idx in range(max(1, pages)):
            if not current_url:
                break
            if page_idx > 0 and delay_seconds > 0:
                time.sleep(delay_seconds)
            html = fetch_text(current_url, headers=PTT_HEADERS)
            page_posts, prev_url = parse_ptt_index_html(html)
            for post in page_posts:
                if post.url not in seen_urls:
                    seen_urls.add(post.url)
                    results.append(post)
            current_url = prev_url
    except Exception as exc:  # noqa: BLE001
        errors.append(f"PTT HTML: {type(exc).__name__}: {exc}")

    if results:
        return results, errors

    # Atom fallback when HTML index fails or returns no parsed entries
    try:
        atom_xml = fetch_text(PTT_ATOM_URL, headers=PTT_HEADERS)
        for post in parse_ptt_atom_xml(atom_xml):
            if post.url not in seen_urls:
                seen_urls.add(post.url)
                results.append(post)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"PTT Atom fallback: {type(exc).__name__}: {exc}")

    return results, errors
