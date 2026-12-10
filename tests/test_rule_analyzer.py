"""Tests for solo-saver filtering, price extraction, and super-deal scoring."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from tw_deals_radar.engine.decomposer import decompose_post
from tw_deals_radar.engine.rule_analyzer import analyze_clause, extract_pricing
from tw_deals_radar.fetchers.fixture import load_fixture_deals
from tw_deals_radar.models import OfferClause, RawDealPost
from tw_deals_radar.template_loader import load_template

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = ROOT / "templates" / "solo-saver.yaml"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "sample_deals.json"


def _analyze_fixture():
    template = load_template(TEMPLATE_PATH)
    posts = load_fixture_deals(FIXTURE_PATH)
    results = []
    for post in posts:
        for clause in decompose_post(post, template):
            res = analyze_clause(clause, template)
            if res is not None:
                results.append(res)
    return results


def test_compound_headlines_keep_super_deals_and_filter_bogo() -> None:
    deals = _analyze_fixture()
    super_deals = [d for d in deals if d.tier == "super"]
    filtered_items = [d for d in deals if d.tier == "filtered"]

    # FamilyMart soft-serve 29 TWD (from NOWnews compound headline) and CoCo bubble tea 39 TWD must survive into super tier
    assert any(
        d.source_name == "NOWnews今日新聞"
        and "全家" in d.title
        and "霜淇淋" in d.title
        and "29元" in d.title
        for d in super_deals
    )
    assert any("CoCo" in d.title and "珍奶39元" in d.title for d in super_deals)

    # BOGO items in the exact same headlines must be filtered out
    assert any("奶蓋雪糕都買一送一" in d.title and d.exclude_rule_id == "bogo" for d in filtered_items)
    assert any("麻古金萱茶買1送1" in d.title and d.exclude_rule_id == "bogo" for d in filtered_items)


def test_bogo_second_item_and_family_meal_filters() -> None:
    deals = _analyze_fixture()
    filtered = {d.title: d for d in deals if d.tier == "filtered"}

    assert filtered["咖啡買12送12"].exclude_rule_id == "bogo"
    assert filtered["霜淇淋第2支6元"].exclude_rule_id == "second_item"
    assert filtered["必勝客 大比薩買大送大優惠"].exclude_rule_id == "bogo"

    kfc = filtered["肯德基 8塊雞全家餐桶餐特價399元"]
    assert kfc.exclude_rule_id == "family_group_meal"
    assert kfc.brand == "肯德基"
    assert kfc.category == "fast_food"


def test_apparel_and_fast_food_solo_super_deals() -> None:
    deals = _analyze_fixture()
    by_title = {d.title: d for d in deals}

    uniqlo = by_title["UNIQLO 感謝祭 HEATTECH 發熱衣 單件限定價290元"]
    assert uniqlo.tier == "super"
    assert uniqlo.category == "apparel"
    assert uniqlo.sale_price == 290
    assert uniqlo.original_price == 590

    net = by_title["NET 紅標商品單件5折出清"]
    assert net.tier == "super"
    assert net.category == "apparel"
    assert net.discount_rate == 0.5

    pizza = by_title["必勝客 個人比薩單點特價79元"]
    assert pizza.tier == "super"
    assert pizza.category == "fast_food"
    assert pizza.sale_price == 79

    tissue = by_title["衛生紙259→88元"]
    assert tissue.tier == "super"
    assert tissue.original_price == 259
    assert tissue.sale_price == 88
    assert tissue.savings_twd == 171


def test_brand_digits_not_misparsed_as_prices() -> None:
    sale, orig, disc, sav = extract_pricing("50嵐 新品上市 7-11同步登場")
    assert sale is None
    assert orig is None
    assert disc is None
    assert sav is None

    deals = _analyze_fixture()
    assert not any("50嵐 新品上市" in d.title for d in deals)


def test_allow_storable_bogo_toggle() -> None:
    base_tpl = load_template(TEMPLATE_PATH)
    post = RawDealPost(
        id="storable-1",
        source="ptt_lifeismoney",
        source_name="PTT 省錢版",
        title="[情報] 全家 Let's Cafe 拿鐵買一送一 APP隨買跨店取 寄杯",
        url="https://www.ptt.cc/bbs/Lifeismoney/M.1796800099.A.999.html",
        published_at="2026-12-10T12:00:00+08:00",
    )
    clause = OfferClause(clause_text=post.title, inherited_brand=None, parent_post=post)

    # Strict default filters it out
    strict_res = analyze_clause(clause, base_tpl)
    assert strict_res is not None
    assert strict_res.tier == "filtered"

    # Enabling allow_storable_bogo permits storable subscription BOGO
    relaxed_filter = replace(base_tpl.solo_filter, allow_storable_bogo=True)
    relaxed_tpl = replace(base_tpl, solo_filter=relaxed_filter)
    relaxed_res = analyze_clause(clause, relaxed_tpl)
    assert relaxed_res is not None
    assert relaxed_res.tier != "filtered"
    assert any("寄杯" in r for r in relaxed_res.value_reasons)


def test_spaced_second_item_quotes_split_and_ended_posts() -> None:
    template = load_template(TEMPLATE_PATH)

    # 1. Spaced second-item & multi-pack filters
    for title in (
        "全家第二杯 10 元",
        "[情報] 全聯 蚵仔煎洋芋片 3包67元",
    ):
        post = RawDealPost(
            id="s-1",
            source="google_news",
            source_name="測試",
            title=title,
            url="https://example.com/1",
            published_at="2026-12-10T12:00:00+08:00",
        )
        results = [
            r for c in decompose_post(post, template) if (r := analyze_clause(c, template))
        ]
        assert len(results) == 1
        assert results[0].tier == "filtered"
        assert results[0].exclude_rule_id == "second_item"

    # 2. Quote-separated compound headline splits ice-cream 29 TWD (super) and 2nd item 8折 (filtered)
    compound = RawDealPost(
        id="s-2",
        source="google_news",
        source_name="上報",
        title="「UCC 咖啡牛乳霜淇淋」回歸晚間限時29 元 「穀粒醇奶茶」新上市第2 件 8 折",
        url="https://example.com/2",
        published_at="2026-12-10T12:00:00+08:00",
    )
    comp_results = [
        r for c in decompose_post(compound, template) if (r := analyze_clause(c, template))
    ]
    assert any(r.tier == "super" and r.sale_price == 29 for r in comp_results)
    assert any(r.tier == "filtered" and r.exclude_rule_id == "second_item" for r in comp_results)

    # 3. Ended posts and pure roundup headlines are ignored
    ended = RawDealPost(
        id="s-3",
        source="ptt_lifeismoney",
        source_name="PTT 省錢版",
        title="[情報] (已結束)Android App Alpine特價38元 1折",
        url="https://www.ptt.cc/bbs/Lifeismoney/M.1.A.1.html",
        published_at="2026-12-10T12:00:00+08:00",
    )
    assert decompose_post(ended, template) == []

    roundup = RawDealPost(
        id="s-4",
        source="google_news",
        source_name="測試",
        title="全聯 6折優惠懶人包",
        url="https://example.com/4",
        published_at="2026-12-10T12:00:00+08:00",
    )
    assert [r for c in decompose_post(roundup, template) if (r := analyze_clause(c, template))] == []
