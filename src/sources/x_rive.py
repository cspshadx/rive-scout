from __future__ import annotations

from urllib.parse import urljoin, urlparse

from playwright.sync_api import BrowserContext, TimeoutError as PlaywrightTimeoutError

from ..browser import human_pause
from ..config import X_RIVE_PROFILE_URL
from ..utils_text import (
    clean_text,
    extract_first_email,
    normalize_url,
    parse_country,
    pick_first_link,
    pick_website,
    unique_preserve_order,
    looks_like_individual,
)


PORTFOLIO_MARKERS = ("behance.net", "dribbble.com", "artstation.com", "contra.com")
X_RESERVED_PATHS = {"home", "search", "i", "explore", "notifications", "messages"}
RIVE_TWEET_MARKERS = ("rive", "rive.app", ".riv")


def _is_tweet_url(url: str) -> bool:
    normalized = normalize_url(url)
    if not normalized:
        return False
    parsed = urlparse(normalized)
    return parsed.netloc in {"x.com", "www.x.com"} and "/status/" in parsed.path


def _is_x_profile(url: str) -> bool:
    normalized = normalize_url(url)
    if not normalized:
        return False
    parsed = urlparse(normalized)
    if parsed.netloc not in {"x.com", "www.x.com"}:
        return False
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) != 1:
        return False
    return parts[0].lower() not in X_RESERVED_PATHS


def _author_from_tweet_url(tweet_url: str) -> str:
    parsed = urlparse(tweet_url)
    parts = [part for part in parsed.path.split("/") if part]
    if not parts:
        return ""
    return normalize_url(f"https://x.com/{parts[0]}")


def _extract_article_links(article) -> list[str]:
    hrefs = article.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
    links: list[str] = []
    for href in hrefs:
        if not href:
            continue
        absolute = normalize_url(urljoin("https://x.com", href))
        if absolute:
            links.append(absolute)
    return unique_preserve_order(links)


def collect_x_candidates(context: BrowserContext, target: int) -> list[dict]:
    timeline_page = context.new_page()
    profile_page = context.new_page()
    candidates: list[dict] = []

    try:
        timeline_page.goto(X_RIVE_PROFILE_URL, wait_until="domcontentloaded")
    except PlaywrightTimeoutError:
        timeline_page.close()
        profile_page.close()
        return candidates
    human_pause(timeline_page, 1800, 2800)

    author_to_evidence: dict[str, list[str]] = {}
    no_growth_rounds = 0
    while len(author_to_evidence) < max(target * 2, 20) and no_growth_rounds < 3:
        before = len(author_to_evidence)
        articles = timeline_page.query_selector_all("article")
        for article in articles:
            text = clean_text(article.inner_text())
            article_links = _extract_article_links(article)
            text_l = text.lower()
            if not any(marker in text_l for marker in RIVE_TWEET_MARKERS) and not any(
                "rive.app" in link for link in article_links
            ):
                continue

            tweet_url = ""
            for link in article_links:
                if _is_tweet_url(link):
                    tweet_url = link
                    break
            author_url = _author_from_tweet_url(tweet_url)
            if not author_url:
                for link in article_links:
                    if _is_x_profile(link):
                        author_url = link
                        break
            if not author_url or not _is_x_profile(author_url):
                continue

            author_to_evidence.setdefault(author_url, [])
            if tweet_url:
                author_to_evidence[author_url].append(tweet_url)

        if len(author_to_evidence) == before:
            no_growth_rounds += 1
        else:
            no_growth_rounds = 0

        timeline_page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        human_pause(timeline_page, 1000, 2000)

    for author_url, evidence in list(author_to_evidence.items())[:target]:
        try:
            profile_page.goto(author_url, wait_until="domcontentloaded")
            human_pause(profile_page, 1200, 2200)
        except PlaywrightTimeoutError:
            continue

        name = ""
        name_node = profile_page.query_selector("div[data-testid='UserName'] span")
        if name_node:
            name = clean_text(name_node.inner_text())
        if not name:
            name = urlparse(author_url).path.strip("/").replace("_", " ").replace("-", " ").title()

        bio = ""
        bio_node = profile_page.query_selector("div[data-testid='UserDescription']")
        if bio_node:
            bio = clean_text(bio_node.inner_text())

        if not looks_like_individual(name, bio):
            continue

        location = ""
        location_node = profile_page.query_selector("[data-testid='UserLocation']")
        if location_node:
            location = clean_text(location_node.inner_text())

        profile_links = profile_page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
        all_links: list[str] = []
        for href in profile_links:
            normalized = normalize_url(href)
            if normalized:
                all_links.append(normalized)
        all_links = unique_preserve_order(all_links)

        external_links = [
            link
            for link in all_links
            if urlparse(link).netloc not in {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}
        ]
        instagram = pick_first_link(external_links, ("instagram.com",))
        website = pick_website(external_links)
        platform_portfolio = pick_first_link(external_links, PORTFOLIO_MARKERS)
        email = extract_first_email(bio)

        notes = unique_preserve_order(
            ["Rive-related tweet from @rive_app timeline", "Mentions Rive in tweet evidence"]
        )

        candidate = {
            "full_name": name,
            "email_address": email,
            "instagram_profile": instagram,
            "website": website,
            "platform_portfolio": platform_portfolio,
            "best_work": "",
            "why_impressive": "",
            "country": parse_country(location),
            "source": "X",
            "notes": "; ".join(notes),
            "primary_profile_link": author_url,
            "primary_link_status": "",
            "evidence_links": unique_preserve_order([author_url] + evidence),
            "validation_notes": "",
        }
        candidates.append(candidate)

    timeline_page.close()
    profile_page.close()
    return candidates
