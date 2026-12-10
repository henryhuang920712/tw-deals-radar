"""Deduplication, URL verification, sorting, and JSON export."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from tw_deals_radar.models import AnalyzedDeal, TemplateConfig, sanitize_http_url
from tw_deals_radar.template_loader import template_public_snapshot

TAIPEI_TZ = ZoneInfo("Asia/Taipei")
MAX_FILTERED_EXPORT = 80
MAX_ALTERNATE_SOURCES = 3
_CORE_KEY_RE = re.compile(r"[^\w\u4e00-\u9fff]+")


def _dedupe_key(deal: AnalyzedDeal) -> tuple[str, str, int | None, str]:
    core = deal.clause_text
    if deal.brand:
        core = core.replace(deal.brand, "")
    # Keep first 12 normalized chars + sale_price to collapse duplicate media headlines
    compact = _CORE_KEY_RE.sub("", core).lower()[:14]
    return (
        (deal.brand or "unknown").lower(),
        compact,
        deal.sale_price,
        deal.tier,
    )


def deduplicate_deals(deals: list[AnalyzedDeal]) -> list[AnalyzedDeal]:
    """Merge duplicate clauses across sources while keeping alternate source links."""
    ranked = sorted(
        deals,
        key=lambda d: (d.score, d.community_score, d.published_at),
        reverse=True,
    )
    by_key: dict[tuple[str, str, int | None, str], AnalyzedDeal] = {}

    for deal in ranked:
        safe_url = sanitize_http_url(deal.source_url)
        if not safe_url:
            continue
        deal.source_url = safe_url

        key = _dedupe_key(deal)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = deal
            continue

        if (
            safe_url != existing.source_url
            and len(existing.alternate_sources) < MAX_ALTERNATE_SOURCES
            and not any(alt["url"] == safe_url for alt in existing.alternate_sources)
        ):
            existing.alternate_sources.append(
                {
                    "source_name": deal.source_name,
                    "url": safe_url,
                }
            )

    return list(by_key.values())


def build_export_payload(
    deals: list[AnalyzedDeal],
    template: TemplateConfig,
    *,
    raw_posts_count: int,
    used_llm: bool,
    llm_provider: str | None,
    errors: list[str],
) -> dict[str, Any]:
    """Deduplicate, sort, and assemble the final JSON payload for the dashboard."""
    deduped = deduplicate_deals(deals)

    super_deals = sorted(
        [d for d in deduped if d.tier == "super"],
        key=lambda d: (-d.score, d.sale_price if d.sale_price is not None else 999999, d.published_at),
    )
    good_deals = sorted(
        [d for d in deduped if d.tier == "good"],
        key=lambda d: (-d.score, d.published_at),
        reverse=False,
    )
    filtered_deals = sorted(
        [d for d in deduped if d.tier == "filtered"],
        key=lambda d: d.published_at,
        reverse=True,
    )[:MAX_FILTERED_EXPORT]

    return {
        "generated_at": datetime.now(TAIPEI_TZ).isoformat(timespec="seconds"),
        "analysis_mode": f"llm:{llm_provider}" if used_llm and llm_provider else "rules",
        "template": template_public_snapshot(template),
        "stats": {
            "raw_posts": raw_posts_count,
            "super_count": len(super_deals),
            "good_count": len(good_deals),
            "filtered_count": len(filtered_deals),
            "source_errors": len(errors),
        },
        "super_deals": [d.to_dict() for d in super_deals],
        "good_deals": [d.to_dict() for d in good_deals],
        "filtered_deals": [d.to_dict() for d in filtered_deals],
    }


def write_export_json(payload: dict[str, Any], output_path: Path) -> Path:
    """Write formatted UTF-8 JSON output safely to disk."""
    resolved = output_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return resolved
