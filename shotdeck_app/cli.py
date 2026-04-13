from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .archive import ArchiveManager
from .crawler import ShotdeckCrawler
from .utils import load_selectors, local_now, parse_active_filters, utc_now_iso


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ShotDeck MVP crawler that archives images and metadata into a design-doc-compliant local layout.")
    parser.add_argument("--browse-url", required=True, help="ShotDeck browse page URL to crawl from.")
    parser.add_argument("--archive-root", type=Path, default=Path("shotdeck_film_archive"), help="Archive root directory.")
    parser.add_argument("--user-data-dir", type=Path, default=Path(".shotdeck_profile"), help="Persistent Playwright profile directory.")
    parser.add_argument("--connect-cdp-url", help="Attach to an already-open Chrome via CDP, e.g. http://127.0.0.1:9222")
    parser.add_argument("--selectors-config", type=Path, help="Optional JSON file to override selectors.")
    parser.add_argument("--limit", type=int, default=50, help="Maximum number of shots to process in this run.")
    parser.add_argument("--shots-per-title", type=int, default=0, help="When greater than zero, crawl up to this many shots per title before rotating.")
    parser.add_argument("--max-titles", type=int, default=0, help="When greater than zero, stop after finishing this many titles in quota mode.")
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="chromium")
    parser.add_argument("--headless", action="store_true", help="Run Playwright headlessly.")
    parser.add_argument("--manual-login", action="store_true", help="Pause after opening the browser so you can complete login manually.")
    parser.add_argument("--search-term", default="", help="Capture context: current search term.")
    parser.add_argument("--sort-by", default="Unknown", help="Capture context: current sort mode.")
    parser.add_argument("--active-filter", action="append", default=[], help="Capture context filters, e.g. genre=Drama,Romance")
    parser.add_argument("--timeout-ms", type=int, default=20000, help="Playwright timeout in milliseconds.")
    parser.add_argument("--scroll-delay-ms", type=int, default=1200, help="Wait after each scroll.")
    parser.add_argument("--scroll-px", type=int, default=2600, help="Pixels to scroll per round.")
    parser.add_argument("--max-scroll-rounds", type=int, default=12, help="Stop after this many stagnant scroll rounds.")
    parser.add_argument("--open-strategy", choices=["auto", "detail-page", "modal"], default="auto")
    parser.add_argument("--no-contact-sheet", action="store_true", help="Skip contact_sheet.jpg generation.")
    parser.add_argument("--no-index-html", action="store_true", help="Skip movie-level index.html generation.")
    parser.add_argument("--stop-on-error", action="store_true", help="Raise immediately when a card fails.")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    selectors = load_selectors(args.selectors_config)
    archive = ArchiveManager(
        args.archive_root,
        generate_contact_sheet=not args.no_contact_sheet,
        generate_index_html=not args.no_index_html,
    )
    run_id = archive.build_run_id(local_now().strftime("%Y%m%d"))
    started_at = utc_now_iso()
    crawler = ShotdeckCrawler(args, selectors, archive, run_id)
    try:
        metrics = crawler.crawl()
    except KeyboardInterrupt:
        print("Interrupted by user.", file=sys.stderr)
        return 130
    archive.rebuild_indexes()
    run_record = {
        "run_id": run_id,
        "started_at": started_at,
        "ended_at": utc_now_iso(),
        "browse_url": args.browse_url,
        "search_term": args.search_term,
        "sort_by": args.sort_by,
        "active_filters": parse_active_filters(args.active_filter),
        **metrics,
    }
    archive.write_run_record(run_id, run_record)
    print(json.dumps(run_record, ensure_ascii=False, indent=2))
    print(f"Archive root: {args.archive_root.resolve()}")
    return 0
