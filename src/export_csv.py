from __future__ import annotations

import csv
from pathlib import Path

from .config import CSV_COLUMNS
from .utils_text import unique_preserve_order


def export_candidates(candidates: list[dict], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in candidates:
            writer.writerow(
                {
                    "Full name": row.get("full_name", ""),
                    "Email address": row.get("email_address", ""),
                    "Instagram profile": row.get("instagram_profile", ""),
                    "Website": row.get("website", ""),
                    "Platform portfolio": row.get("platform_portfolio", ""),
                    "Best work": row.get("best_work", ""),
                    "Why impressive": row.get("why_impressive", ""),
                    "Country": row.get("country", ""),
                    "Source": row.get("source", ""),
                    "Notes": row.get("notes", ""),
                    "Primary profile link": row.get("primary_profile_link", ""),
                    "Primary link status": row.get("primary_link_status", ""),
                    "Evidence links (comma-separated)": ", ".join(
                        unique_preserve_order(row.get("evidence_links", []))
                    ),
                    "Validation notes": row.get("validation_notes", ""),
                }
            )
