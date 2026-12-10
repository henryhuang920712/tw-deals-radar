"""Core data models and URL sanitization utilities for tw-deals-radar."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse


def sanitize_http_url(url: str | None) -> str | None:
    """Return a clean HTTP/HTTPS URL or None if unsafe or malformed."""
    if not url or not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"}:
        return None
    if not parsed.netloc:
        return None
    return cleaned


@dataclass(frozen=True, slots=True)
class RawDealPost:
    """Raw deal entry fetched from a public source or fixture."""

    id: str
    source: str
    source_name: str
    title: str
    url: str
    published_at: str
    summary: str = ""
    community_score: int = 0


@dataclass(frozen=True, slots=True)
class OfferClause:
    """Single decomposed offer clause extracted from a raw deal post."""

    clause_text: str
    inherited_brand: str | None
    parent_post: RawDealPost


@dataclass(slots=True)
class AnalyzedDeal:
    """Evaluated offer item ready for scoring, LLM enhancement, and export."""

    id: str
    title: str
    clause_text: str
    brand: str | None
    category: str | None
    sale_price: int | None
    original_price: int | None
    discount_rate: float | None
    savings_twd: int | None
    tier: str  # "super" | "good" | "filtered"
    score: int
    is_super_deal: bool
    value_reasons: list[str] = field(default_factory=list)
    exclude_reason: str | None = None
    exclude_rule_id: str | None = None
    ai_note: str | None = None
    source: str = ""
    source_name: str = ""
    source_url: str = ""
    published_at: str = ""
    community_score: int = 0
    alternate_sources: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize deal item to JSON-safe dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "clause_text": self.clause_text,
            "brand": self.brand,
            "category": self.category,
            "sale_price": self.sale_price,
            "original_price": self.original_price,
            "discount_rate": self.discount_rate,
            "savings_twd": self.savings_twd,
            "tier": self.tier,
            "score": self.score,
            "is_super_deal": self.is_super_deal,
            "value_reasons": list(self.value_reasons),
            "exclude_reason": self.exclude_reason,
            "exclude_rule_id": self.exclude_rule_id,
            "ai_note": self.ai_note,
            "source": self.source,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "published_at": self.published_at,
            "community_score": self.community_score,
            "alternate_sources": list(self.alternate_sources),
        }


@dataclass(frozen=True, slots=True)
class ExcludeRule:
    """Compiled exclusion rule for solo-saver filtering."""

    id: str
    label: str
    raw_patterns: tuple[str, ...]
    patterns: tuple[re.Pattern[str], ...]


@dataclass(frozen=True, slots=True)
class CategoryConfig:
    """Tracked deal category."""

    id: str
    name: str
    icon: str


@dataclass(frozen=True, slots=True)
class BrandConfig:
    """Tracked chain brand with compiled detection pattern."""

    name: str
    category: str
    aliases: tuple[str, ...]
    pattern: re.Pattern[str]


@dataclass(frozen=True, slots=True)
class BenchmarkItem:
    """Known item regular and super-deal threshold prices."""

    brand: str
    category: str | None
    item_label: str
    keywords: tuple[str, ...]
    regular_price: int
    super_price: int


@dataclass(frozen=True, slots=True)
class ScoringConfig:
    """Score thresholds for super and good deal classification."""

    super_deal_threshold: int
    good_deal_threshold: int
    default_super_discount_max: float


@dataclass(frozen=True, slots=True)
class SoloFilterConfig:
    """Solo-friendly filter parameters and compiled rules."""

    allow_storable_bogo: bool
    storable_bogo_patterns: tuple[re.Pattern[str], ...]
    max_single_spend_twd: dict[str, int]
    exclude_rules: tuple[ExcludeRule, ...]
    solo_positive_signals: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TemplateConfig:
    """Validated and compiled template configuration."""

    id: str
    name: str
    description: str
    version: str
    scoring: ScoringConfig
    solo_filter: SoloFilterConfig
    categories: tuple[CategoryConfig, ...]
    brands: tuple[BrandConfig, ...]
    super_deal_benchmarks: tuple[BenchmarkItem, ...]


@dataclass(frozen=True, slots=True)
class PipelineReport:
    """Execution summary returned by the CLI pipeline runner."""

    raw_posts_count: int
    clauses_count: int
    super_count: int
    good_count: int
    filtered_count: int
    used_llm: bool
    llm_provider: str | None
    errors: tuple[str, ...]
