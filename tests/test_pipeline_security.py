"""Security, parser, exporter, and optional LLM fallback tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import defusedxml.common
import pytest

from tw_deals_radar.engine.exporter import build_export_payload
from tw_deals_radar.engine.llm_analyzer import apply_optional_llm_enhancement
from tw_deals_radar.fetchers.google_news import parse_google_news_rss
from tw_deals_radar.fetchers.http_client import fetch_text
from tw_deals_radar.fetchers.ptt_lifeismoney import parse_ptt_index_html
from tw_deals_radar.models import AnalyzedDeal, sanitize_http_url
from tw_deals_radar.template_loader import load_template

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "solo-saver.yaml"


def test_defusedxml_rejects_xxe_payload() -> None:
    xxe_rss = """<?xml version="1.0"?>
    <!DOCTYPE foo [
      <!ELEMENT foo ANY >
      <!ENTITY xxe SYSTEM "file:///etc/passwd" >
    ]>
    <rss version="2.0"><channel><item><title>&xxe;</title><link>https://news.google.com/a</link></item></channel></rss>
    """
    with pytest.raises(defusedxml.common.DefusedXmlException):
        parse_google_news_rss(xxe_rss)


def test_fetcher_rejects_non_https_and_unlisted_hosts() -> None:
    with pytest.raises(ValueError, match="HTTPS"):
        fetch_text("http://news.google.com/rss")

    with pytest.raises(ValueError, match="allow-list"):
        fetch_text("https://169.254.169.254/latest/meta-data/")

    with pytest.raises(ValueError, match="allow-list"):
        fetch_text("https://evil.example.com/deals.xml")


def test_sanitize_http_url_and_exporter_drop_unsafe_links() -> None:
    assert sanitize_http_url("javascript:alert(1)") is None
    assert sanitize_http_url("data:text/html,<script>alert(1)</script>") is None
    assert sanitize_http_url("https://www.ptt.cc/bbs/Lifeismoney/M.1.A.html") is not None

    template = load_template(TEMPLATE_PATH)
    unsafe_deal = AnalyzedDeal(
        id="xss-1",
        title="全家 霜淇淋 29元",
        clause_text="全家 霜淇淋 29元",
        brand="全家",
        category="convenience",
        sale_price=29,
        original_price=49,
        discount_rate=0.59,
        savings_twd=20,
        tier="super",
        score=95,
        is_super_deal=True,
        source="fixture",
        source_name="Untrusted",
        source_url="javascript:alert(1)",
        published_at="2026-12-10T12:00:00+08:00",
    )
    payload = build_export_payload(
        [unsafe_deal],
        template,
        raw_posts_count=1,
        used_llm=False,
        llm_provider=None,
        errors=[],
    )
    assert payload["super_deals"] == []


def test_ptt_html_parser_extracts_info_and_skips_deleted_or_announcements() -> None:
    sample_html = """
    <html><body>
      <div class="btn-group-paging">
        <a class="btn wide" href="/bbs/Lifeismoney/index4100.html">‹ 上頁</a>
      </div>
      <div class="r-ent">
        <div class="nrec"><span class="hl f1">爆</span></div>
        <div class="title"><a href="/bbs/Lifeismoney/M.1796900001.A.123.html">[情報] 全家霜淇淋29元</a></div>
        <div class="meta"><div class="date">12/10</div></div>
      </div>
      <div class="r-ent">
        <div class="nrec"><span class="hl f2">5</span></div>
        <div class="title">(本文已被刪除)</div>
        <div class="meta"><div class="date">12/10</div></div>
      </div>
      <div class="r-ent">
        <div class="nrec"><span class="hl f3">40</span></div>
        <div class="title"><a href="/bbs/Lifeismoney/M.1796900002.A.456.html">[公告] 板規更新</a></div>
        <div class="meta"><div class="date">12/01</div></div>
      </div>
    </body></html>
    """
    posts, prev_url = parse_ptt_index_html(sample_html)
    assert len(posts) == 1
    assert posts[0].title == "[情報] 全家霜淇淋29元"
    assert posts[0].community_score == 100
    assert posts[0].url == "https://www.ptt.cc/bbs/Lifeismoney/M.1796900001.A.123.html"
    assert prev_url == "https://www.ptt.cc/bbs/Lifeismoney/index4100.html"


def test_llm_analyzer_no_key_zero_calls_and_graceful_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    template = load_template(TEMPLATE_PATH)

    deal = AnalyzedDeal(
        id="d-1",
        title="CoCo 珍奶 39元",
        clause_text="CoCo 珍奶 39元",
        brand="CoCo",
        category="beverage",
        sale_price=39,
        original_price=60,
        discount_rate=0.65,
        savings_twd=21,
        tier="super",
        score=95,
        is_super_deal=True,
        source="fixture",
        source_name="測試",
        source_url="https://example.com/1",
        published_at="2026-12-10T12:00:00+08:00",
    )

    with patch("tw_deals_radar.engine.llm_analyzer.httpx.Client") as mock_client:
        out, used, provider = apply_optional_llm_enhancement([deal], template, mode="auto")
        assert used is False
        assert provider is None
        mock_client.assert_not_called()
        assert out[0].score == 95

    # Graceful fallback when API key exists but request errors out
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    with patch("tw_deals_radar.engine.llm_analyzer._call_gemini", side_effect=RuntimeError("boom")):
        out2, used2, provider2 = apply_optional_llm_enhancement([deal], template, mode="auto")
        assert used2 is False
        assert provider2 is None
        assert out2[0].score == 95
