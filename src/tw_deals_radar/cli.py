"""CLI entry point for running the tw-deals-radar pipeline and local preview server."""

from __future__ import annotations

import argparse
import functools
import http.server
import sys
from pathlib import Path

from tw_deals_radar.engine.decomposer import decompose_post
from tw_deals_radar.engine.exporter import build_export_payload, write_export_json
from tw_deals_radar.engine.llm_analyzer import apply_optional_llm_enhancement
from tw_deals_radar.engine.rule_analyzer import analyze_clause
from tw_deals_radar.fetchers.fixture import load_fixture_deals
from tw_deals_radar.fetchers.google_news import fetch_google_news_deals
from tw_deals_radar.fetchers.ptt_lifeismoney import fetch_ptt_lifeismoney_deals
from tw_deals_radar.models import AnalyzedDeal, PipelineReport, RawDealPost
from tw_deals_radar.template_loader import load_template


def run_pipeline(
    *,
    template_path: Path,
    output_path: Path,
    llm_mode: str = "auto",
    fixture_path: Path | None = None,
) -> PipelineReport:
    """Execute the full fetch -> decompose -> filter/score -> optional LLM -> export pipeline."""
    template = load_template(template_path)
    raw_posts: list[RawDealPost] = []
    errors: list[str] = []

    if fixture_path is not None:
        raw_posts = load_fixture_deals(fixture_path)
    else:
        gnews_posts, gnews_errs = fetch_google_news_deals()
        ptt_posts, ptt_errs = fetch_ptt_lifeismoney_deals(pages=3)
        raw_posts.extend(gnews_posts)
        raw_posts.extend(ptt_posts)
        errors.extend(gnews_errs)
        errors.extend(ptt_errs)

    clauses = []
    for post in raw_posts:
        clauses.extend(decompose_post(post, template))

    analyzed: list[AnalyzedDeal] = []
    for clause in clauses:
        result = analyze_clause(clause, template)
        if result is not None:
            analyzed.append(result)

    analyzed, used_llm, llm_provider = apply_optional_llm_enhancement(
        analyzed, template, mode=llm_mode
    )

    payload = build_export_payload(
        analyzed,
        template,
        raw_posts_count=len(raw_posts),
        used_llm=used_llm,
        llm_provider=llm_provider,
        errors=errors,
    )
    write_export_json(payload, output_path)

    stats = payload["stats"]
    return PipelineReport(
        raw_posts_count=stats["raw_posts"],
        clauses_count=len(clauses),
        super_count=stats["super_count"],
        good_count=stats["good_count"],
        filtered_count=stats["filtered_count"],
        used_llm=used_llm,
        llm_provider=llm_provider,
        errors=tuple(errors),
    )


def serve_static_dashboard(directory: Path, port: int) -> None:
    """Serve the static dashboard strictly on 127.0.0.1 (never 0.0.0.0)."""
    resolved_dir = directory.resolve()
    if not resolved_dir.is_dir():
        raise FileNotFoundError(f"Dashboard directory not found: {resolved_dir}")

    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler,
        directory=str(resolved_dir),
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    print(f"小資族單人優惠雷達預覽伺服器啟動：http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n預覽伺服器已停止。")
    finally:
        server.server_close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tw-deals-radar",
        description="台灣連鎖品牌小資族單人優惠雷達",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="抓取並分析優惠資料，輸出儀表板 JSON")
    run_cmd.add_argument(
        "--template",
        type=Path,
        default=Path("templates/solo-saver.yaml"),
        help="過濾與評分模板 YAML 路徑",
    )
    run_cmd.add_argument(
        "--output",
        type=Path,
        default=Path("web/data/deals.json"),
        help="輸出的 JSON 檔案路徑",
    )
    run_cmd.add_argument(
        "--llm",
        choices=("auto", "off"),
        default="auto",
        help="雙模式設定：auto（偵測 API Key 自動啟用）或 off（純規則模式）",
    )
    run_cmd.add_argument(
        "--fixture",
        type=Path,
        default=None,
        help="選填：使用離線 JSON 範例資料替代線上抓取",
    )

    serve_cmd = sub.add_parser("serve", help="於本機 127.0.0.1 啟動靜態儀表板預覽")
    serve_cmd.add_argument("--dir", type=Path, default=Path("web"), help="靜態網頁目錄")
    serve_cmd.add_argument("--port", type=int, default=8000, help="監聽埠號")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        report = run_pipeline(
            template_path=args.template,
            output_path=args.output,
            llm_mode=args.llm,
            fixture_path=args.fixture,
        )
        mode_str = f"LLM ({report.llm_provider})" if report.used_llm else "規則＋基準價表"
        print(
            f"[tw-deals-radar] 模式={mode_str} | 原始貼文={report.raw_posts_count} | "
            f"拆解子句={report.clauses_count} | 超值必衝={report.super_count} | "
            f"單人優惠={report.good_count} | 已濾除={report.filtered_count}"
        )
        for err in report.errors:
            print(f"[警告] {err}", file=sys.stderr)
        return 0

    if args.command == "serve":
        serve_static_dashboard(args.dir, args.port)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
