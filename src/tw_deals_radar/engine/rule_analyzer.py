"""Rule-based solo-saver analyzer, price extractor, and super-deal scorer."""

from __future__ import annotations

import hashlib
import re

from tw_deals_radar.engine.decomposer import detect_brand_in_text
from tw_deals_radar.models import (
    AnalyzedDeal,
    BenchmarkItem,
    OfferClause,
    TemplateConfig,
    sanitize_http_url,
)

# Non-price digit patterns to mask before numeric price extraction.
_NON_PRICE_MASKS: tuple[re.Pattern[str], ...] = (
    re.compile(r"7-?11|7-?ELEVEN", re.IGNORECASE),
    re.compile(r"50嵐"),
    re.compile(r"85\s*[度°]\s*C", re.IGNORECASE),
    re.compile(r"\b20\d{2}\s*年?"),
    re.compile(r"\b\d{1,2}\s*月(?:\s*\d{1,2}\s*[日號]?)?"),
    re.compile(r"\b\d{1,2}/\d{1,2}\b"),
    re.compile(r"買\s*\d+\s*送\s*\d+"),
    re.compile(r"第\s*\d+\s*[件杯支份盒包罐瓶碗]"),
    re.compile(r"\b\d+\s*大超商"),
    re.compile(r"\b\d+(?:\.\d+)?\s*(?:ml|cc|kg|g|l|入|包|抽|組|人|件|支|杯|個|%)\b", re.IGNORECASE),
)

_ARROW_PRICE_RE = re.compile(
    r"(\d{2,5})\s*元?\s*(?:→|->|變|降到|降至|下殺至?|特價)\s*(\d{1,5})\s*元?"
)
_ORIG_PRICE_RE = re.compile(r"原價\s*(?:NT\$|\$)?\s*(\d{2,5})\s*元?", re.IGNORECASE)
_SAVINGS_RE = re.compile(r"(?:現省|省下|省|現折|折抵|折)\s*(\d{1,5})\s*元")
_SALE_PRICE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:NT\$|\$)\s*(\d{1,5})(?!\d)", re.IGNORECASE),
    re.compile(r"(\d{1,5})\s*元"),
    re.compile(
        r"(?:特價|只要|下殺|優惠價|限定價|限定價格|獨享價|銅板價)\s*(\d{1,5})(?!折|%|入|件|杯|支|\d)"
    ),
)
_HALF_PRICE_RE = re.compile(r"半價|對折")
_FOLD_DISCOUNT_RE = re.compile(r"(?<!\d)([1-9])(\d)?\s*折")

_DEAL_KEYWORD_RE = re.compile(
    r"特價|下殺|優惠|折扣|半價|對折|折|銅板|限定價|紅標|出清|現省|省|免費|送"
)
_ROUNDUP_NOISE_RE = re.compile(
    r"(?:優惠整理|優惠懶人包|最新DM|週末優惠|攻略|開賣|回歸|新品上市|懶人包)$"
)

_CATEGORY_KEYWORD_CUES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("convenience", ("超商", "霜淇淋", "思樂冰", "雪淋霜", "CITY CAFE")),
    ("beverage", ("手搖", "珍奶", "珍珠奶茶", "純茶", "咖啡", "拿鐵", "美式", "紅茶", "綠茶")),
    ("fast_food", ("個人比薩", "個人披薩", "獨享餐", "個人餐", "漢堡", "薯條", "炸雞", "蛋撻")),
    ("supermarket_drugstore", ("超市", "量販", "藥妝", "衛生紙", "泡麵", "日用品")),
    ("apparel", ("發熱衣", "HEATTECH", "AIRism", "UT", "T恤", "寬褲", "外套", "服飾", "紅標")),
)


def _mask_non_price_tokens(text: str) -> str:
    masked = text
    for pat in _NON_PRICE_MASKS:
        masked = pat.sub(" ", masked)
    return masked


def extract_pricing(
    text: str,
) -> tuple[int | None, int | None, float | None, int | None]:
    """Extract (sale_price, original_price, discount_rate, savings_twd) from clause text."""
    working = _mask_non_price_tokens(text)

    sale_price: int | None = None
    original_price: int | None = None
    discount_rate: float | None = None
    savings_twd: int | None = None

    # 1. Arrow price transition, e.g. 259→88元
    arrow_match = _ARROW_PRICE_RE.search(working)
    if arrow_match:
        orig_cand = int(arrow_match.group(1))
        sale_cand = int(arrow_match.group(2))
        if orig_cand > sale_cand > 0 and sale_cand <= 50000:
            original_price = orig_cand
            sale_price = sale_cand
            working = _ARROW_PRICE_RE.sub(" ", working, count=1)

    # 2. Explicit "原價XXX元"
    orig_match = _ORIG_PRICE_RE.search(working)
    if orig_match:
        orig_cand = int(orig_match.group(1))
        if 0 < orig_cand <= 50000:
            original_price = orig_cand
        working = _ORIG_PRICE_RE.sub(" ", working, count=1)

    # 3. Explicit savings, e.g. 省20元 / 現折50元 (remove before scanning sale price)
    sav_match = _SAVINGS_RE.search(working)
    if sav_match:
        sav_cand = int(sav_match.group(1))
        if 0 < sav_cand <= 20000:
            savings_twd = sav_cand
        working = _SAVINGS_RE.sub(" ", working, count=1)

    # 4. Sale price
    if sale_price is None:
        for pat in _SALE_PRICE_PATTERNS:
            m = pat.search(working)
            if m:
                cand = int(m.group(1))
                if 0 < cand <= 50000:
                    sale_price = cand
                    break

    # 5. Discount rate ("半價" or "65折")
    if _HALF_PRICE_RE.search(working):
        discount_rate = 0.5
    else:
        fold_match = _FOLD_DISCOUNT_RE.search(working)
        if fold_match:
            d1 = fold_match.group(1)
            d2 = fold_match.group(2)
            rate = int(d1) / 10.0 if d2 is None else int(f"{d1}{d2}") / 100.0
            if 0.05 <= rate < 1.0:
                discount_rate = round(rate, 2)

    # 6. Derive missing discount_rate / savings_twd if both original and sale prices exist
    if original_price is not None and sale_price is not None and original_price > sale_price:
        if savings_twd is None:
            savings_twd = original_price - sale_price
        if discount_rate is None:
            discount_rate = round(sale_price / original_price, 2)

    return sale_price, original_price, discount_rate, savings_twd


def _infer_category_from_text(text: str) -> str | None:
    lowered = text.lower()
    for cat_id, cues in _CATEGORY_KEYWORD_CUES:
        if any(cue.lower() in lowered for cue in cues):
            return cat_id
    return None


def _match_benchmark(
    clause_text: str,
    brand: str | None,
    category: str | None,
    template: TemplateConfig,
) -> BenchmarkItem | None:
    lowered = clause_text.lower()
    best: BenchmarkItem | None = None
    for bm in template.super_deal_benchmarks:
        brand_ok = bm.brand == "*" and (bm.category is None or bm.category == category)
        if brand is not None and bm.brand.lower() == brand.lower():
            brand_ok = True
        if not brand_ok:
            continue
        if any(kw.lower() in lowered for kw in bm.keywords):
            # Prefer exact brand benchmark over wildcard benchmark
            if bm.brand != "*":
                return bm
            if best is None:
                best = bm
    return best


def _check_exclusion(clause_text: str, template: TemplateConfig) -> tuple[str, str] | None:
    solo = template.solo_filter
    for rule in solo.exclude_rules:
        if any(pat.search(clause_text) for pat in rule.patterns):
            if (
                rule.id == "bogo"
                and solo.allow_storable_bogo
                and any(sp.search(clause_text) for sp in solo.storable_bogo_patterns)
            ):
                continue
            return rule.id, rule.label
    return None


def _make_deal_id(clause: OfferClause) -> str:
    raw = f"{clause.parent_post.id}:{clause.clause_text}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"deal-{digest}"


def analyze_clause(clause: OfferClause, template: TemplateConfig) -> AnalyzedDeal | None:
    """Evaluate one decomposed OfferClause against solo-saver rules and benchmarks."""
    text = clause.clause_text
    post = clause.parent_post
    safe_url = sanitize_http_url(post.url) or ""

    # Identify brand and category first so filtered entries also show accurate brand/category tags.
    explicit_brand = detect_brand_in_text(text, template.brands)
    brand_name: str | None = explicit_brand.name if explicit_brand else clause.inherited_brand
    category_id: str | None = explicit_brand.category if explicit_brand else None
    if category_id is None and brand_name is not None:
        for b in template.brands:
            if b.name == brand_name:
                category_id = b.category
                break
    if category_id is None:
        category_id = _infer_category_from_text(text)

    sale_price, original_price, discount_rate, savings_twd = extract_pricing(text)

    # 1. Check solo-saver exclusion rules
    excluded = _check_exclusion(text, template)
    if excluded is not None:
        rule_id, rule_label = excluded
        return AnalyzedDeal(
            id=_make_deal_id(clause),
            title=text,
            clause_text=text,
            brand=brand_name,
            category=category_id,
            sale_price=sale_price,
            original_price=original_price,
            discount_rate=discount_rate,
            savings_twd=savings_twd,
            tier="filtered",
            score=0,
            is_super_deal=False,
            value_reasons=[],
            exclude_reason=rule_label,
            exclude_rule_id=rule_id,
            source=post.source,
            source_name=post.source_name,
            source_url=safe_url,
            published_at=post.published_at,
            community_score=post.community_score,
        )

    # 2. Discard purely informational roundup headers or clauses with no concrete offer cue
    bogo_rule = next((r for r in template.solo_filter.exclude_rules if r.id == "bogo"), None)
    is_allowed_storable_bogo = bool(
        template.solo_filter.allow_storable_bogo
        and bogo_rule is not None
        and any(pat.search(text) for pat in bogo_rule.patterns)
        and any(sp.search(text) for sp in template.solo_filter.storable_bogo_patterns)
    )

    has_numeric_offer = (
        sale_price is not None or discount_rate is not None or savings_twd is not None
    )
    if sale_price is None and _ROUNDUP_NOISE_RE.search(text):
        return None
    if not has_numeric_offer and not is_allowed_storable_bogo:
        if _ROUNDUP_NOISE_RE.search(text) or not _DEAL_KEYWORD_RE.search(text):
            return None
        if brand_name is None and category_id is None:
            return None

    # 3. Score solo-friendly deal
    score = 35 if has_numeric_offer else 20
    is_super_deal = False
    value_reasons: list[str] = []

    if is_allowed_storable_bogo:
        score += 25
        value_reasons.append("可寄杯分次領取（買一送一）")

    benchmark = _match_benchmark(text, brand_name, category_id, template)
    if benchmark is not None and sale_price is not None:
        if sale_price <= benchmark.super_price:
            score += 50
            is_super_deal = True
            if original_price is None or original_price <= sale_price:
                original_price = benchmark.regular_price
            if original_price > sale_price:
                savings_twd = original_price - sale_price
                discount_rate = round(sale_price / original_price, 2)
                fold_display = int(round(discount_rate * 100))
                value_reasons.append(
                    f"命中基準好價「{benchmark.item_label}」≤ {benchmark.super_price}元"
                    f"（原價約 {original_price}元，省 {savings_twd}元，約 {fold_display} 折）"
                )
            else:
                value_reasons.append(
                    f"命中基準好價「{benchmark.item_label}」≤ {benchmark.super_price}元"
                )
        elif sale_price < benchmark.regular_price:
            score += 20
            if original_price is None or original_price <= sale_price:
                original_price = benchmark.regular_price
                savings_twd = original_price - sale_price
                discount_rate = round(sale_price / original_price, 2)
            value_reasons.append(
                f"低於「{benchmark.item_label}」常見原價 {benchmark.regular_price}元"
            )

    if discount_rate is not None:
        fold_display = int(round(discount_rate * 100))
        if discount_rate <= template.scoring.default_super_discount_max:
            score += 45
            if not any("命中基準好價" in r for r in value_reasons):
                value_reasons.append(f"單件深度折扣（約 {fold_display} 折）")
        elif discount_rate <= 0.8:
            score += 20
            value_reasons.append(f"單件特惠（約 {fold_display} 折）")

    if savings_twd is not None and savings_twd >= 20 and not any("省 " in r for r in value_reasons):
        value_reasons.append(f"單筆現省 {savings_twd}元")

    if any(sig.lower() in text.lower() for sig in template.solo_filter.solo_positive_signals):
        score += 15
        value_reasons.append("明確單人／單件友善")

    max_spend_map = template.solo_filter.max_single_spend_twd
    if sale_price is not None and category_id in max_spend_map:
        cap = max_spend_map[category_id]
        if sale_price <= cap:
            score += 10
            if sale_price <= 50 and category_id in {"convenience", "beverage", "fast_food"}:
                value_reasons.append("銅板好價")
        else:
            score -= 30
            is_super_deal = False
            value_reasons.append(f"超過小資單筆參考上限 {cap}元")

    if post.community_score >= 100:
        score += 15
        value_reasons.append("PTT 省錢版推爆")
    elif post.community_score >= 30:
        score += 10
        value_reasons.append(f"PTT 高推文熱度（{post.community_score}推）")
    elif post.community_score >= 10:
        score += 5

    score = max(0, min(100, score))

    if is_super_deal or (
        score >= template.scoring.super_deal_threshold
        and (sale_price is not None or discount_rate is not None)
    ):
        # Guard against exceeding solo spend cap accidentally entering super tier
        if (
            sale_price is not None
            and category_id in max_spend_map
            and sale_price > max_spend_map[category_id]
        ):
            tier = "good"
            is_super_deal = False
        else:
            tier = "super"
            is_super_deal = True
    elif score >= template.scoring.good_deal_threshold:
        tier = "good"
        is_super_deal = False
    else:
        return None

    return AnalyzedDeal(
        id=_make_deal_id(clause),
        title=text,
        clause_text=text,
        brand=brand_name,
        category=category_id,
        sale_price=sale_price,
        original_price=original_price,
        discount_rate=discount_rate,
        savings_twd=savings_twd,
        tier=tier,
        score=score,
        is_super_deal=is_super_deal,
        value_reasons=value_reasons,
        source=post.source,
        source_name=post.source_name,
        source_url=safe_url,
        published_at=post.published_at,
        community_score=post.community_score,
    )
