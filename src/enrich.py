from __future__ import annotations

from .utils_text import (
    domain_key,
    extract_behance_username,
    extract_instagram_username,
    extract_x_username,
    normalize_name,
    normalize_url,
    unique_preserve_order,
)


def _identity_keys(candidate: dict) -> list[str]:
    keys: list[str] = []

    ig_user = extract_instagram_username(candidate.get("instagram_profile", ""))
    if ig_user:
        keys.append(f"instagram:{ig_user}")

    for link_key in ("platform_portfolio", "primary_profile_link"):
        link = candidate.get(link_key, "")
        behance_user = extract_behance_username(link)
        if behance_user:
            keys.append(f"behance:{behance_user}")
        x_user = extract_x_username(link)
        if x_user:
            keys.append(f"x:{x_user}")

    website_domain = domain_key(candidate.get("website", ""))
    if website_domain:
        keys.append(f"domain:{website_domain}")

    name_key = normalize_name(candidate.get("full_name", ""))
    if name_key:
        fallback_link = (
            candidate.get("website")
            or candidate.get("platform_portfolio")
            or candidate.get("primary_profile_link")
            or ""
        )
        if fallback_link:
            keys.append(f"name_link:{name_key}|{domain_key(fallback_link)}")

    return unique_preserve_order(keys)


def _merge_rows(base: dict, incoming: dict) -> dict:
    merged = dict(base)
    for field in (
        "full_name",
        "email_address",
        "instagram_profile",
        "website",
        "platform_portfolio",
        "best_work",
        "why_impressive",
        "country",
        "primary_profile_link",
        "primary_link_status",
        "validation_notes",
    ):
        if not merged.get(field) and incoming.get(field):
            merged[field] = incoming[field]

    source_values = unique_preserve_order(
        [item.strip() for item in (merged.get("source", "") + "," + incoming.get("source", "")).split(",")]
    )
    merged["source"] = ", ".join(source_values)

    note_values = unique_preserve_order(
        [item.strip() for item in (merged.get("notes", "") + ";" + incoming.get("notes", "")).split(";")]
    )
    merged["notes"] = "; ".join([n for n in note_values if n])

    evidence = unique_preserve_order(
        list(merged.get("evidence_links", [])) + list(incoming.get("evidence_links", []))
    )
    merged["evidence_links"] = evidence
    return merged


def merge_and_dedupe(candidates: list[dict]) -> list[dict]:
    deduped: list[dict] = []
    key_to_index: dict[str, int] = {}

    for row in candidates:
        if not row.get("primary_profile_link"):
            continue
        row = dict(row)
        for url_field in ("instagram_profile", "website", "platform_portfolio", "primary_profile_link", "best_work"):
            row[url_field] = normalize_url(row.get(url_field, ""))
        row["evidence_links"] = unique_preserve_order(
            [normalize_url(link) for link in row.get("evidence_links", []) if normalize_url(link)]
        )

        keys = _identity_keys(row)
        existing_index = None
        for key in keys:
            if key in key_to_index:
                existing_index = key_to_index[key]
                break

        if existing_index is None:
            deduped.append(row)
            index = len(deduped) - 1
            for key in keys:
                key_to_index[key] = index
            continue

        merged = _merge_rows(deduped[existing_index], row)
        deduped[existing_index] = merged
        for key in _identity_keys(merged):
            key_to_index[key] = existing_index

    return deduped
