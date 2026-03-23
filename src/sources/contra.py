from __future__ import annotations

from urllib.parse import urlparse

from playwright.sync_api import BrowserContext, TimeoutError as PlaywrightTimeoutError

from ..browser import human_pause
from ..config import CONTRA_LISTING_URL
from ..utils_text import (
    clean_text,
    contains_rive_signal,
    extract_first_email,
    normalize_url,
    parse_country,
    pick_first_link,
    pick_website,
    unique_preserve_order,
    looks_like_individual,
)


CONTRA_RESERVED_PATHS = {
    "",
    "about",
    "browse",
    "discover",
    "feed",
    "jobs",
    "login",
    "messages",
    "inbox",
    "notifications",
    "pricing",
    "rive",
    "search",
    "signup",
    "terms",
    "u",
}
PORTFOLIO_MARKERS = ("behance.net", "dribbble.com", "artstation.com")


def _is_contra_profile(url: str) -> bool:
    normalized = normalize_url(url)
    if not normalized:
        return False
    parsed = urlparse(normalized)
    if parsed.netloc not in {"contra.com", "www.contra.com"}:
        return False
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) != 1:
        return False
    return parts[0].lower() not in CONTRA_RESERVED_PATHS


def _first_text(page, selectors: list[str]) -> str:
    for selector in selectors:
        node = page.query_selector(selector)
        if node:
            text = clean_text(node.inner_text())
            if text:
                return text
    return ""


def _all_links(page, base_url: str) -> list[str]:
    hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
    links: list[str] = []
    for href in hrefs:
        normalized = normalize_url(href)
        if normalized:
            links.append(normalized)
    return unique_preserve_order(links)


def collect_contra_candidates(context: BrowserContext, target: int) -> list[dict]:
    page = context.new_page()
    profile_urls: list[str] = []
    seen_profiles: set[str] = set()

    page.goto(CONTRA_LISTING_URL, wait_until="domcontentloaded")
    human_pause(page, 1400, 2200)

    no_growth_rounds = 0
    while len(profile_urls) < target and no_growth_rounds < 3:
        all_links = _all_links(page, CONTRA_LISTING_URL)
        before = len(seen_profiles)
        for link in all_links:
            if _is_contra_profile(link) and link not in seen_profiles:
                seen_profiles.add(link)
                profile_urls.append(link)
        if len(seen_profiles) == before:
            no_growth_rounds += 1
        else:
            no_growth_rounds = 0

        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(1500)
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except PlaywrightTimeoutError:
            pass

    candidates: list[dict] = []
    detail_page = context.new_page()
    for profile_url in profile_urls[: max(target * 2, target)]:
        try:
            detail_page.goto(profile_url, wait_until="domcontentloaded")
        except PlaywrightTimeoutError:
            continue
        human_pause(detail_page)

        body_text = clean_text(detail_page.inner_text("body"))
        links = _all_links(detail_page, profile_url)

        name = _first_text(
            detail_page,
            ["h1", "[data-testid='profile-name']", "[data-test='profile-name']"],
        )
        if not name:
            slug = urlparse(profile_url).path.strip("/")
            name = slug.replace("-", " ").title()
        if not looks_like_individual(name, body_text):
            continue

        location_raw = _first_text(
            detail_page,
            [
                "[data-testid='profile-location']",
                "[data-test='profile-location']",
                "span:has-text('Based in')",
            ],
        )
        country = parse_country(location_raw)
        email = extract_first_email(body_text)

        external_links = [
            link
            for link in links
            if urlparse(link).netloc not in {"contra.com", "www.contra.com"}
        ]
        instagram = pick_first_link(external_links, ("instagram.com",))
        website = pick_website(external_links)
        platform_portfolio = pick_first_link(external_links, PORTFOLIO_MARKERS)

        project_links = [
            link
            for link in links
            if urlparse(link).netloc in {"contra.com", "www.contra.com"}
            and "/p/" in urlparse(link).path
        ]

        is_rive, rive_notes = contains_rive_signal(
            body_text,
            links,
            force_signal="Listed in Contra Rive people results",
        )
        if not is_rive:
            continue

        availability_notes: list[str] = []
        body_l = body_text.lower()
        for token, label in [
            ("open to work", "Open to work"),
            ("available", "Availability mentioned"),
            ("hourly", "Hourly rate mentioned"),
            ("freelance", "Freelance mentioned"),
        ]:
            if token in body_l:
                availability_notes.append(label)

        candidate = {
            "full_name": name,
            "email_address": email,
            "instagram_profile": instagram,
            "website": website,
            "platform_portfolio": platform_portfolio,
            "best_work": "",
            "why_impressive": "",
            "country": country,
            "source": "Contra",
            "notes": "; ".join(unique_preserve_order(rive_notes + availability_notes)),
            "primary_profile_link": profile_url,
            "primary_link_status": "",
            "evidence_links": unique_preserve_order([profile_url] + project_links[:3]),
            "validation_notes": "",
        }
        candidates.append(candidate)

    detail_page.close()
    page.close()
    return candidates
