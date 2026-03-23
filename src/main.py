from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone

from dotenv import load_dotenv

from .browser import close_context, launch_persistent_context
from .config import BEHANCE_SEARCH_QUERIES, OUT_DIR, RAW_DIR, ensure_dirs
from .enrich import merge_and_dedupe
from .export_csv import export_candidates
from .sources.behance import collect_behance_candidates
from .sources.contra import collect_contra_candidates
from .sources.x_rive import collect_x_candidates
from .validate import validate_candidates


def parse_bool(value: str) -> bool:
    value_l = str(value).strip().lower()
    if value_l in {"1", "true", "yes", "y", "on"}:
        return True
    if value_l in {"0", "false", "no", "n", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"Invalid bool value: {value}")


def source_targets(global_target: int) -> tuple[int, int, int]:
    contra_target = max(10, int(global_target * 0.5))
    behance_target = max(8, int(global_target * 0.4))
    x_target = max(6, int(global_target * 0.3))
    return contra_target, behance_target, x_target


def run_login_mode() -> None:
    print("Launching persistent browser profile for login...")
    playwright, context = launch_persistent_context(headless=False)
    try:
        page = context.new_page()
        page.goto("https://x.com", wait_until="domcontentloaded")
        page2 = context.new_page()
        page2.goto("https://www.instagram.com", wait_until="domcontentloaded")
        page3 = context.new_page()
        page3.goto("https://contra.com", wait_until="domcontentloaded")
        page4 = context.new_page()
        page4.goto("https://www.behance.net", wait_until="domcontentloaded")
        print(
            "\nLog in manually in opened tabs.\n"
            "When done, return to terminal and press Enter to close session."
        )
        input()
    finally:
        close_context(playwright, context)
    print("Login profile saved to data/profile.")


def _write_raw_snapshot(name: str, payload: list[dict]) -> None:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = RAW_DIR / f"{name}_{timestamp}.json"
    with output.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


def run_pipeline(target: int, headless: bool) -> None:
    ensure_dirs()
    contra_target, behance_target, x_target = source_targets(target)
    print(
        f"Starting scrape: Contra={contra_target}, Behance={behance_target}, X={x_target}, "
        f"target final={target}, headless={headless}"
    )

    playwright, context = launch_persistent_context(headless=headless)
    try:
        contra = collect_contra_candidates(context, contra_target)
        print(f"Contra candidates: {len(contra)}")
        behance = collect_behance_candidates(context, behance_target, BEHANCE_SEARCH_QUERIES)
        print(f"Behance candidates: {len(behance)}")
        x_candidates = collect_x_candidates(context, x_target)
        print(f"X candidates: {len(x_candidates)}")
    finally:
        close_context(playwright, context)

    collected = contra + behance + x_candidates
    _write_raw_snapshot("collected", collected)
    print(f"Total collected: {len(collected)}")

    merged = merge_and_dedupe(collected)
    _write_raw_snapshot("deduped", merged)
    print(f"After dedupe: {len(merged)}")

    validated = validate_candidates(merged)
    validated = validated[:target]
    _write_raw_snapshot("validated", validated)
    print(f"After validation: {len(validated)}")

    output_file = OUT_DIR / "candidates.csv"
    export_candidates(validated, output_file)
    print(f"CSV exported: {output_file}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Rive creator scouting pipeline")
    parser.add_argument("--login", action="store_true", help="Open headed browser to save login session")
    parser.add_argument("--run", action="store_true", help="Run scraping + enrich + validate + export")
    parser.add_argument("--target", type=int, default=50, help="Target final candidate count")
    parser.add_argument(
        "--headless",
        type=parse_bool,
        default=True,
        help="Run browser headless during --run (true/false)",
    )
    parser.add_argument(
        "--sources",
        type=str,
        default="contra,behance,x",
        help="Comma-separated sources to run: contra,behance,x",
    )
    return parser


def main() -> None:
    load_dotenv()
    args = build_parser().parse_args()
    if args.login:
        run_login_mode()
    if args.run:
        selected = {s.strip().lower() for s in (args.sources or "").split(",") if s.strip()}
        run_pipeline_selected(target=args.target, headless=args.headless, sources=selected)
    if not args.login and not args.run:
        raise SystemExit("Use --login or --run (or both).")


def run_pipeline_selected(target: int, headless: bool, sources: set[str]) -> None:
    ensure_dirs()
    contra_target, behance_target, x_target = source_targets(target)
    sources_str = ",".join(sorted(sources))
    print(
        f"Starting scrape: sources={sources_str} "
        f"Contra={contra_target}, Behance={behance_target}, X={x_target}, "
        f"target final={target}, headless={headless}"
    )

    playwright, context = launch_persistent_context(headless=headless)
    try:
        contra: list[dict] = []
        behance: list[dict] = []
        x_candidates: list[dict] = []

        if "contra" in sources:
            contra = collect_contra_candidates(context, contra_target)
            print(f"Contra candidates: {len(contra)}")
        if "behance" in sources:
            behance = collect_behance_candidates(context, behance_target, BEHANCE_SEARCH_QUERIES)
            print(f"Behance candidates: {len(behance)}")
        if "x" in sources:
            x_candidates = collect_x_candidates(context, x_target)
            print(f"X candidates: {len(x_candidates)}")
    finally:
        close_context(playwright, context)

    collected = contra + behance + x_candidates
    _write_raw_snapshot("collected", collected)
    print(f"Total collected: {len(collected)}")

    merged = merge_and_dedupe(collected)
    _write_raw_snapshot("deduped", merged)
    print(f"After dedupe: {len(merged)}")

    validated = validate_candidates(merged)
    validated = validated[:target]
    _write_raw_snapshot("validated", validated)
    print(f"After validation: {len(validated)}")

    # Avoid clobbering the main output when running a single-source debug session.
    output_file = (
        OUT_DIR / "candidates.csv"
        if sources_str == "behance,contra,x"
        else OUT_DIR / f"candidates_{sources_str}.csv"
    )
    export_candidates(validated, output_file)
    print(f"CSV exported: {output_file}")


if __name__ == "__main__":
    main()
