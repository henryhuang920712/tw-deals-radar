"""Tests for clause-level headline decomposition and brand inheritance."""

from __future__ import annotations

from pathlib import Path

from tw_deals_radar.engine.decomposer import clean_post_title, decompose_post, normalize_text
from tw_deals_radar.models import RawDealPost
from tw_deals_radar.template_loader import load_template

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "solo-saver.yaml"


def _make_post(title: str) -> RawDealPost:
    return RawDealPost(
        id="test-post",
        source="google_news",
        source_name="測試媒體",
        title=title,
        url="https://news.google.com/rss/articles/test",
        published_at="2026-12-10T12:00:00+08:00",
    )


def test_normalize_preserves_ideographic_space_and_converts_fullwidth_digits() -> None:
    raw = "４大超商週末優惠！霜淇淋第２支６元　CoCo珍奶３９元"
    normalized = normalize_text(raw)
    assert "4大超商" in normalized
    assert "第2支6元" in normalized
    assert " | CoCo珍奶39元" in normalized


def test_clean_post_title_strips_media_suffix_and_ptt_tag() -> None:
    assert (
        clean_post_title("[情報] UNIQLO 單件限定價290元 - NOWnews今日新聞")
        == "UNIQLO 單件限定價290元"
    )


def test_decompose_merges_lead_item_with_price_and_isolates_bogo() -> None:
    template = load_template(TEMPLATE_PATH)
    post = _make_post(
        "全家咖啡牛乳霜淇淋回歸！29元買一支就特價　奶蓋雪糕都買一送一 - NOWnews今日新聞"
    )
    clauses = decompose_post(post, template)
    texts = [c.clause_text for c in clauses]

    assert len(clauses) == 2
    assert "全家咖啡牛乳霜淇淋回歸" in texts[0]
    assert "29元買一支就特價" in texts[0]
    assert texts[1] == "奶蓋雪糕都買一送一"
    assert clauses[1].inherited_brand == "全家"


def test_decompose_inherits_brand_across_multi_item_clauses() -> None:
    template = load_template(TEMPLATE_PATH)
    post = _make_post(
        "超商買一送一！全家巧克力雪糕20元、泡麵半價　衛生紙259→88元 - NOWnews今日新聞"
    )
    clauses = decompose_post(post, template)
    by_text = {c.clause_text: c for c in clauses}

    assert "超商買一送一" in by_text
    assert "全家巧克力雪糕20元" in by_text
    assert by_text["泡麵半價"].inherited_brand == "全家"
    assert by_text["衛生紙259→88元"].inherited_brand == "全家"
