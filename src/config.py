from __future__ import annotations

from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
CACHE_DIR = DATA_DIR / "cache"
OUT_DIR = DATA_DIR / "out"
PROFILE_DIR = DATA_DIR / "profile"

CONTRA_LISTING_URL = "https://contra.com/rive?view=people"
X_RIVE_PROFILE_URL = "https://x.com/rive_app"
BEHANCE_SEARCH_QUERIES = [
    "rive animation",
    "rive",
    "rive interaction",
    "state machine rive",
    "interactive animation rive",
]

CSV_COLUMNS = [
    "Full name",
    "Email address",
    "Instagram profile",
    "Website",
    "Platform portfolio",
    "Best work",
    "Why impressive",
    "Country",
    "Source",
    "Notes",
    "Primary profile link",
    "Primary link status",
    "Evidence links (comma-separated)",
    "Validation notes",
]

HTTP_TIMEOUT_SECONDS = 15
NAV_TIMEOUT_MS = 60_000


def ensure_dirs() -> None:
    for path in (RAW_DIR, CACHE_DIR, OUT_DIR, PROFILE_DIR):
        path.mkdir(parents=True, exist_ok=True)
