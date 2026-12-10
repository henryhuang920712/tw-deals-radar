"""YAML template loader, validator, and public summary exporter."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from tw_deals_radar.models import (
    BenchmarkItem,
    BrandConfig,
    CategoryConfig,
    ExcludeRule,
    ScoringConfig,
    SoloFilterConfig,
    TemplateConfig,
)

REQUIRED_TOP_KEYS = (
    "meta",
    "scoring",
    "solo_filter",
    "categories",
    "brands",
    "super_deal_benchmarks",
)


def _compile_brand_pattern(name: str, aliases: list[str], regex_override: str | None) -> re.Pattern[str]:
    """Compile a case-insensitive regex matching the brand name or aliases."""
    parts: list[str] = []
    if regex_override:
        parts.append(regex_override)
    else:
        parts.append(re.escape(name))
    for alias in aliases:
        if not alias:
            continue
        escaped = re.escape(alias)
        if alias.isascii() and alias.isalnum() and len(alias) <= 4:
            parts.append(rf"(?<![A-Za-z]){escaped}(?![A-Za-z])")
        else:
            parts.append(escaped)
    # Deduplicate preserving order
    unique_parts = list(dict.fromkeys(parts))
    return re.compile("|".join(unique_parts), re.IGNORECASE)


def load_template(path: Path) -> TemplateConfig:
    """Load and validate a deal-filtering template YAML file using yaml.safe_load."""
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Template file not found: {resolved}")

    raw_text = resolved.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Template YAML root must be a mapping.")

    missing = [key for key in REQUIRED_TOP_KEYS if key not in data]
    if missing:
        raise ValueError(f"Template YAML missing required keys: {', '.join(missing)}")

    meta = data["meta"]
    scoring_raw = data["scoring"]
    filter_raw = data["solo_filter"]

    scoring = ScoringConfig(
        super_deal_threshold=int(scoring_raw["super_deal_threshold"]),
        good_deal_threshold=int(scoring_raw["good_deal_threshold"]),
        default_super_discount_max=float(scoring_raw["default_super_discount_max"]),
    )

    exclude_rules: list[ExcludeRule] = []
    for item in filter_raw.get("exclude_rules", []):
        raw_patterns = tuple(str(p) for p in item.get("patterns", []))
        compiled = tuple(re.compile(p, re.IGNORECASE) for p in raw_patterns)
        exclude_rules.append(
            ExcludeRule(
                id=str(item["id"]),
                label=str(item["label"]),
                raw_patterns=raw_patterns,
                patterns=compiled,
            )
        )

    storable_patterns = tuple(
        re.compile(re.escape(str(p)), re.IGNORECASE)
        for p in filter_raw.get("storable_bogo_patterns", [])
    )

    max_spend = {
        str(k): int(v) for k, v in (filter_raw.get("max_single_spend_twd") or {}).items()
    }

    solo_filter = SoloFilterConfig(
        allow_storable_bogo=bool(filter_raw.get("allow_storable_bogo", False)),
        storable_bogo_patterns=storable_patterns,
        max_single_spend_twd=max_spend,
        exclude_rules=tuple(exclude_rules),
        solo_positive_signals=tuple(str(s) for s in filter_raw.get("solo_positive_signals", [])),
    )

    categories = tuple(
        CategoryConfig(id=str(c["id"]), name=str(c["name"]), icon=str(c.get("icon", "")))
        for c in data["categories"]
    )

    brands: list[BrandConfig] = []
    for b in data["brands"]:
        aliases = [str(a) for a in b.get("aliases", [])]
        pattern = _compile_brand_pattern(
            str(b["name"]),
            aliases,
            str(b["regex_override"]) if b.get("regex_override") else None,
        )
        brands.append(
            BrandConfig(
                name=str(b["name"]),
                category=str(b["category"]),
                aliases=tuple(aliases),
                pattern=pattern,
            )
        )

    benchmarks = tuple(
        BenchmarkItem(
            brand=str(bm["brand"]),
            category=str(bm["category"]) if bm.get("category") else None,
            item_label=str(bm["item_label"]),
            keywords=tuple(str(k) for k in bm.get("keywords", [])),
            regular_price=int(bm["regular_price"]),
            super_price=int(bm["super_price"]),
        )
        for bm in data["super_deal_benchmarks"]
    )

    return TemplateConfig(
        id=str(meta["id"]),
        name=str(meta["name"]),
        description=str(meta.get("description", "")),
        version=str(meta.get("version", "1.0")),
        scoring=scoring,
        solo_filter=solo_filter,
        categories=categories,
        brands=tuple(brands),
        super_deal_benchmarks=benchmarks,
    )


def template_public_snapshot(template: TemplateConfig) -> dict[str, Any]:
    """Export safe template metadata and benchmarks for the static dashboard."""
    return {
        "id": template.id,
        "name": template.name,
        "description": template.description,
        "version": template.version,
        "allow_storable_bogo": template.solo_filter.allow_storable_bogo,
        "max_single_spend_twd": dict(template.solo_filter.max_single_spend_twd),
        "exclude_rules": [
            {"id": r.id, "label": r.label} for r in template.solo_filter.exclude_rules
        ],
        "categories": [
            {"id": c.id, "name": c.name, "icon": c.icon} for c in template.categories
        ],
        "super_deal_benchmarks": [
            {
                "brand": bm.brand,
                "category": bm.category,
                "item_label": bm.item_label,
                "regular_price": bm.regular_price,
                "super_price": bm.super_price,
            }
            for bm in template.super_deal_benchmarks
        ],
    }
