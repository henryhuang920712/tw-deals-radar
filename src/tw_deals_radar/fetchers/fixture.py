"""Offline JSON fixture loader for deterministic tests and CLI dry runs."""

from __future__ import annotations

import json
from pathlib import Path

from tw_deals_radar.models import RawDealPost


def load_fixture_deals(path: Path) -> list[RawDealPost]:
    """Load RawDealPost records from a JSON array fixture file."""
    resolved = path.resolve()
    raw_items = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(raw_items, list):
        raise ValueError("Fixture file must contain a JSON array.")

    posts: list[RawDealPost] = []
    for idx, item in enumerate(raw_items):
        posts.append(
            RawDealPost(
                id=str(item.get("id") or f"fixture-{idx}"),
                source=str(item.get("source") or "fixture"),
                source_name=str(item.get("source_name") or "範例情報"),
                title=str(item["title"]),
                url=str(item.get("url") or "https://example.com/deals"),
                published_at=str(item.get("published_at") or "2026-12-10T12:00:00+08:00"),
                summary=str(item.get("summary") or ""),
                community_score=int(item.get("community_score") or 0),
            )
        )
    return posts
