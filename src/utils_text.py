from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse, urlunparse


EMAIL_RE = re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.IGNORECASE)
RIVE_KEYWORDS = ("rive", "rive.app", ".riv")
INDIVIDUAL_REJECT_TERMS = (
    "studio",
    "agency",
    "collective",
    "team",
    "lab",
    "labs",
    "inc",
    "llc",
    "company",
)
US_STATE_CODES = {
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
    "DC",
}


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def unique_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in values:
        if not item:
            continue
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def normalize_url(url: str | None) -> str:
    if not url:
        return ""
    value = url.strip()
    if not value:
        return ""
    if value.startswith("//"):
        value = f"https:{value}"
    parsed = urlparse(value)
    if not parsed.scheme:
        parsed = urlparse(f"https://{value}")
    if parsed.scheme not in {"http", "https"}:
        return ""
    netloc = parsed.netloc.lower()
    if not netloc:
        return ""
    path = parsed.path.rstrip("/")
    if not path:
        path = "/"
    return urlunparse((parsed.scheme.lower(), netloc, path, "", "", ""))


def absolute_url(base: str, href: str | None) -> str:
    if not href:
        return ""
    return normalize_url(urljoin(base, href))


def extract_first_email(text: str) -> str:
    match = EMAIL_RE.search(text or "")
    return match.group(0) if match else ""


def normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def domain_key(url: str) -> str:
    normalized = normalize_url(url)
    if not normalized:
        return ""
    host = urlparse(normalized).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def extract_instagram_username(url: str) -> str:
    normalized = normalize_url(url)
    if not normalized:
        return ""
    parsed = urlparse(normalized)
    if "instagram.com" not in parsed.netloc:
        return ""
    segment = parsed.path.strip("/").split("/")[0] if parsed.path else ""
    if segment in {"p", "reel", "stories", "explore"}:
        return ""
    return segment.lower()


def extract_behance_username(url: str) -> str:
    normalized = normalize_url(url)
    if not normalized:
        return ""
    parsed = urlparse(normalized)
    if "behance.net" not in parsed.netloc:
        return ""
    segment = parsed.path.strip("/").split("/")[0] if parsed.path else ""
    if segment in {"search", "gallery", "joblist", "prosite"}:
        return ""
    return segment.lower()


def extract_x_username(url: str) -> str:
    normalized = normalize_url(url)
    if not normalized:
        return ""
    parsed = urlparse(normalized)
    if parsed.netloc not in {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}:
        return ""
    segment = parsed.path.strip("/").split("/")[0] if parsed.path else ""
    if segment in {"home", "search", "i", "explore", "notifications", "messages"}:
        return ""
    return segment.lower()


def looks_like_individual(name: str, text: str = "") -> bool:
    normalized = normalize_name(name)
    blob = f"{normalized} {normalize_name(text)}"
    if not normalized:
        return False
    if any(term in blob for term in INDIVIDUAL_REJECT_TERMS):
        return False
    return True


def parse_country(location_text: str) -> str:
    location = clean_text(location_text)
    if not location:
        return ""
    parts = [clean_text(part) for part in location.split(",") if clean_text(part)]
    if not parts:
        return ""
    last = parts[-1]
    if last.upper() in US_STATE_CODES and len(parts) >= 2:
        return "United States"
    return last


def contains_rive_signal(
    text: str,
    links: list[str],
    force_signal: str | None = None,
) -> tuple[bool, list[str]]:
    notes: list[str] = []
    text_l = (text or "").lower()
    links_l = [link.lower() for link in links]
    if force_signal:
        notes.append(force_signal)
    if "rive" in text_l:
        notes.append("Mentions Rive in page text")
    if any("rive.app" in link for link in links_l):
        notes.append("Links to rive.app")
    if any(".riv" in link for link in links_l):
        notes.append("Links to .riv file")
    if "state machine" in text_l:
        notes.append("Mentions state machine")
    return bool(notes), unique_preserve_order(notes)


def pick_first_link(links: list[str], includes: tuple[str, ...]) -> str:
    for link in links:
        link_l = link.lower()
        if any(token in link_l for token in includes):
            return link
    return ""


def pick_website(links: list[str]) -> str:
    social_markers = (
        "instagram.com",
        "x.com",
        "twitter.com",
        "behance.net",
        "dribbble.com",
        "artstation.com",
        "contra.com",
        "linkedin.com",
        "facebook.com",
        "youtube.com",
        "tiktok.com",
    )
    for link in links:
        if not any(marker in link.lower() for marker in social_markers):
            return link
    return ""
