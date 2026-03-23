from __future__ import annotations

from urllib.parse import urlparse

from .utils_http import validate_url
from .utils_text import normalize_url


KEY_200_FIELDS = ("primary_profile_link", "website", "platform_portfolio", "best_work")


def _label(field: str) -> str:
    labels = {
        "primary_profile_link": "Primary",
        "website": "Website",
        "platform_portfolio": "Portfolio",
        "best_work": "Best work",
        "instagram_profile": "IG",
    }
    return labels.get(field, field)


def validate_candidates(candidates: list[dict]) -> list[dict]:
    kept: list[dict] = []

    for row in candidates:
        row = dict(row)
        status_map: dict[str, dict] = {}
        notes: list[str] = []

        for field in ("primary_profile_link", "website", "platform_portfolio", "best_work", "instagram_profile"):
            url = normalize_url(row.get(field, ""))
            if not url:
                continue
            result = validate_url(url)
            status_map[field] = result
            status = result.get("status_code")
            if field == "primary_profile_link":
                row["primary_link_status"] = str(status) if status is not None else ""

            if field == "instagram_profile" and status in {403, 429}:
                notes.append(f"IG blocked ({status})")
            elif status is not None:
                notes.append(f"{_label(field)} {status}")
            else:
                notes.append(f"{_label(field)} failed")

        has_required_200 = False
        for field in KEY_200_FIELDS:
            result = status_map.get(field)
            if result and result.get("status_code") == 200:
                has_required_200 = True
                break

        if not has_required_200:
            continue

        primary_host = urlparse(row.get("primary_profile_link", "")).netloc
        primary_status = status_map.get("primary_profile_link", {}).get("status_code")
        if primary_host in {"x.com", "www.x.com"} and primary_status in {403, 429}:
            notes.append(f"X blocked ({primary_status})")

        row["validation_notes"] = "; ".join(notes)
        kept.append(row)

    return kept
