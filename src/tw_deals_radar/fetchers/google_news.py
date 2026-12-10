"""Google News Traditional Chinese RSS deal fetcher."""

from __future__ import annotations

import hashlib
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import defusedxml.ElementTree as ET

from tw_deals_radar.fetchers.http_client import fetch_text
from tw_deals_radar.models import RawDealPost, sanitize_http_url

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

DEFAULT_CATEGORY_QUERIES: tuple[tuple[str, str], ...] = (
    ("convenience", "全家 霜淇淋 OR 7-11 特價 OR 萊爾富 優惠 when:7d"),
    ("beverage", "CoCo 珍奶 OR 手搖飲 特價 OR 路易莎 優惠 when:7d"),
    ("fast_food", "麥當勞 優惠 OR 肯德基 個人餐 OR 摩斯 漢堡王 特價 when:7d"),
    ("supermarket_drugstore", "全聯 特價 OR 家樂福 優惠 OR 屈臣氏 康是美 特價 when:7d"),
    ("apparel", "UNIQLO 特價 OR GU 限定價 OR NET 紅標 OR 無印良品 特價 when:7d"),
)


def _to_taipei_iso(raw_pub_date: str | None) -> str:
    """Convert RFC-2822 RSS pubDate string to Asia/Taipei ISO-8601."""
    if not raw_pub_date:
        return datetime.now(TAIPEI_TZ).isoformat(timespec="seconds")
    try:
        dt = parsedate_to_datetime(raw_pub_date.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TAIPEI_TZ)
        return dt.astimezone(TAIPEI_TZ).isoformat(timespec="seconds")
    except (ValueError, TypeError):
        return datetime.now(TAIPEI_TZ).isoformat(timespec="seconds")


def parse_google_news_rss(xml_text: str) -> list[RawDealPost]:
    """Parse Google News RSS XML safely via defusedxml."""
    root = ET.fromstring(xml_text)
    posts: list[RawDealPost] = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = sanitize_http_url(item.findtext("link"))
        if not title or not link:
            continue
        pub_iso = _to_taipei_iso(item.findtext("pubDate"))
        source_el = item.find("source")
        media_name = (
            source_el.text.strip()
            if source_el is not None and source_el.text
            else "Google 新聞"
        )
        suffix = f" - {media_name}"
        if title.endswith(suffix):
            title = title[: -len(suffix)].strip()
        post_id = hashlib.sha256(f"gnews:{link}".encode("utf-8")).hexdigest()[:16]
        posts.append(
            RawDealPost(
                id=f"gnews-{post_id}",
                source="google_news",
                source_name=media_name,
                title=title,
                url=link,
                published_at=pub_iso,
                summary="",
                community_score=0,
            )
        )
    return posts


def build_google_news_rss_url(query: str) -> str:
    """Build Google News Traditional Chinese Taiwan RSS URL for a query."""
    encoded = quote(query)
    return f"https://news.google.com/rss/search?q={encoded}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"


def fetch_google_news_deals(
    queries: tuple[tuple[str, str], ...] = DEFAULT_CATEGORY_QUERIES,
    *,
    delay_seconds: float = 0.35,
) -> tuple[list[RawDealPost], list[str]]:
    """Fetch and deduplicate Google News RSS deals across all tracked categories."""
    seen_urls: set[str] = set()
    results: list[RawDealPost] = []
    errors: list[str] = []

    for idx, (cat_id, query) in enumerate(queries):
        if idx > 0 and delay_seconds > 0:
            time.sleep(delay_seconds)
        url = build_google_news_rss_url(query)
        try:
            xml_text = fetch_text(url)
            parsed = parse_google_news_rss(xml_text)
            for post in parsed:
                if post.url not in seen_urls:
                    seen_urls.add(post.url)
                    results.append(post)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Google News ({cat_id}): {type(exc).__name__}: {exc}")

    return results, errors
