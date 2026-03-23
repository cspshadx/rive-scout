from __future__ import annotations

from typing import Any

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .config import HTTP_TIMEOUT_SECONDS
from .utils_text import normalize_url


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    )
}


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
    retry=retry_if_exception_type(
        (requests.exceptions.Timeout, requests.exceptions.ConnectionError)
    ),
)
def _request(method: str, url: str, session: requests.Session) -> requests.Response:
    return session.request(
        method=method,
        url=url,
        headers=DEFAULT_HEADERS,
        timeout=HTTP_TIMEOUT_SECONDS,
        allow_redirects=True,
    )


def validate_url(url: str) -> dict[str, Any]:
    normalized = normalize_url(url)
    if not normalized:
        return {"url": "", "final_url": "", "status_code": None, "note": "Invalid URL"}

    with requests.Session() as session:
        try:
            head = _request("HEAD", normalized, session)
            status = head.status_code
            final_url = head.url
            note = f"HEAD {status}"
            if status >= 400 or status in {405, 429}:
                get = _request("GET", normalized, session)
                status = get.status_code
                final_url = get.url
                note = f"HEAD {head.status_code}; GET {get.status_code}"
            return {
                "url": normalized,
                "final_url": final_url,
                "status_code": status,
                "note": note,
            }
        except requests.RequestException as exc:
            return {
                "url": normalized,
                "final_url": normalized,
                "status_code": None,
                "note": f"Request failed: {exc.__class__.__name__}",
            }
