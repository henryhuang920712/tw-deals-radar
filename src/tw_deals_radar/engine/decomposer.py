"""Clause-level headline decomposition and brand context inheritance."""

from __future__ import annotations

import re
import unicodedata

from tw_deals_radar.models import BrandConfig, OfferClause, RawDealPost, TemplateConfig

# Full-width ideographic space (\u3000) is frequently used in Taiwan news headlines as a topic boundary.
_CLAUSE_SPLIT_RE = re.compile(
    r"[|、!！;；》\n]+|(?<!\d),(?!\d{3}\b)|(?<![7７])／|(?<=元|\d)\s+(?=[「『])"
)
_ENDED_POST_RE = re.compile(r"^\s*[\[(【]?\s*已結束\s*[\])】]?")
_MEDIA_SUFFIX_RE = re.compile(
    r"\s*(?:-|—|–|\|)\s*(?:"
    r"NOWnews今日新聞|ETtoday[\w\u4e00-\u9fff]*|TVBS新聞|食尚玩家|"
    r"自由時報[\w\u4e00-\u9fff]*|聯合新聞網|中時新聞網|三立新聞網|"
    r"Yahoo奇摩[\w\u4e00-\u9fff]*|鏡週刊|風傳媒|LINE TODAY|民視新聞網|"
    r"東森新聞|太報|美麗佳人|Marie Claire|UDN|CTWANT"
    r")\s*$",
    re.IGNORECASE,
)
_PTT_TAG_RE = re.compile(r"^\s*\[(?:情報|省錢)\]\s*")
_HAS_PRICE_OR_DISCOUNT_RE = re.compile(
    r"(?:NT\$|\$)\s*\d+|\d+\s*元|半價|對折|[1-9]\d?\s*折|\d+\s*(?:→|->)\s*\d+"
    r"|(?:特價|只要|下殺|優惠價|限定價|獨享價)\s*\d+",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    """Normalize full-width characters while preserving ideographic space boundaries."""
    preserved = text.replace("\u3000", " | ")
    normalized = unicodedata.normalize("NFKC", preserved)
    # Collapse excess spaces
    return re.sub(r"\s+", " ", normalized).strip()


def clean_post_title(title: str) -> str:
    """Strip media publisher suffix and PTT prefix tag, then normalize text."""
    stripped = _MEDIA_SUFFIX_RE.sub("", title.strip())
    stripped = _PTT_TAG_RE.sub("", stripped)
    return normalize_text(stripped)


def detect_brand_in_text(text: str, brands: tuple[BrandConfig, ...]) -> BrandConfig | None:
    """Return the first matching BrandConfig found in text, if any."""
    for brand in brands:
        if brand.pattern.search(text):
            return brand
    return None


def _matches_any_exclude(text: str, template: TemplateConfig) -> bool:
    for rule in template.solo_filter.exclude_rules:
        if any(pat.search(text) for pat in rule.patterns):
            return True
    return False


def _matching_benchmark_labels(
    text: str,
    template: TemplateConfig,
    brand_name: str | None = None,
) -> set[str]:
    lowered = text.lower()
    matched: set[str] = set()
    for bm in template.super_deal_benchmarks:
        brand_relevant = (
            bm.brand == "*"
            or (brand_name is not None and bm.brand.lower() == brand_name.lower())
        )
        if not brand_relevant:
            continue
        if any(kw.lower() in lowered for kw in bm.keywords):
            matched.add(bm.item_label)
    return matched


def _should_merge_adjacent(
    left: str, right: str, template: TemplateConfig
) -> bool:
    """Decide whether an item/brand lead-in clause should merge with its adjacent price clause."""
    if _matches_any_exclude(left, template) or _matches_any_exclude(right, template):
        return False
    if _HAS_PRICE_OR_DISCOUNT_RE.search(left):
        return False
    if not _HAS_PRICE_OR_DISCOUNT_RE.search(right):
        return False

    left_brand = detect_brand_in_text(left, template.brands)
    right_brand = detect_brand_in_text(right, template.brands)
    if left_brand and right_brand and left_brand.name != right_brand.name:
        return False
    if right_brand and left_brand is None:
        return False

    left_benchmarks = _matching_benchmark_labels(
        left, template, left_brand.name if left_brand else None
    )
    right_benchmarks = _matching_benchmark_labels(
        right, template, right_brand.name if right_brand else None
    )
    if left_benchmarks and right_benchmarks and not (left_benchmarks & right_benchmarks):
        return False

    return bool(left_brand or left_benchmarks)


def decompose_post(post: RawDealPost, template: TemplateConfig) -> list[OfferClause]:
    """Decompose a raw post headline into independent offer clauses with inherited brands."""
    cleaned = clean_post_title(post.title)
    if not cleaned or _ENDED_POST_RE.search(cleaned):
        return []

    raw_parts = [
        part.strip(" ,|、!！;；")
        for part in _CLAUSE_SPLIT_RE.split(cleaned)
    ]
    parts = [p for p in raw_parts if len(p) >= 2]
    if not parts:
        return []

    merged: list[str] = []
    idx = 0
    while idx < len(parts):
        current = parts[idx]
        if idx + 1 < len(parts) and _should_merge_adjacent(current, parts[idx + 1], template):
            merged.append(f"{current} {parts[idx + 1]}")
            idx += 2
        else:
            merged.append(current)
            idx += 1

    brand_cat_map = {b.name: b.category for b in template.brands}
    clauses: list[OfferClause] = []
    last_brand: str | None = None
    for text in merged:
        if len(text) < 3 or _ENDED_POST_RE.search(text):
            continue
        explicit_brand = detect_brand_in_text(text, template.brands)
        if explicit_brand is not None:
            last_brand = explicit_brand.name
            inherited = None
        else:
            # Avoid inheriting a brand across conflicting explicit category cues (e.g. 超商 vs 麥當勞)
            inherited = last_brand
            if last_brand is not None:
                last_cat = brand_cat_map.get(last_brand)
                if (
                    ("超商" in text and last_cat != "convenience")
                    or ("手搖" in text and last_cat != "beverage")
                    or ("速食" in text and last_cat != "fast_food")
                    or ("超市" in text and last_cat != "supermarket_drugstore")
                ):
                    inherited = None
                    last_brand = None
        clauses.append(
            OfferClause(
                clause_text=text,
                inherited_brand=inherited,
                parent_post=post,
            )
        )

    return clauses
