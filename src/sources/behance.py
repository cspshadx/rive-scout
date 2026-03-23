from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.parse import quote_plus, urlparse

from playwright.sync_api import BrowserContext, TimeoutError as PlaywrightTimeoutError

from ..browser import human_pause
from ..config import RAW_DIR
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


BEHANCE_SEARCH_BASE = "https://www.behance.net/search/projects?search={query}"
PORTFOLIO_MARKERS = ("behance.net", "dribbble.com", "artstation.com", "contra.com")
BEHANCE_PROFILE_RESERVED = {"", "search", "gallery", "joblist", "prosite"}
BLOCK_MARKERS = (
    "verify you are human",
    "captcha",
    "access denied",
    "unusual traffic",
    "attention required",
    "cloudflare",
)


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _dump_debug(page, label: str) -> tuple[Path, Path]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ts = _timestamp()
    safe = "".join(ch if ch.isalnum() else "_" for ch in label)[:80]
    html_path = RAW_DIR / f"behance_{safe}_{ts}.html"
    png_path = RAW_DIR / f"behance_{safe}_{ts}.png"
    try:
        html_path.write_text(page.content(), encoding="utf-8")
    except Exception:
        html_path.write_text("", encoding="utf-8")
    try:
        page.screenshot(path=str(png_path), full_page=True)
    except Exception:
        png_path.write_bytes(b"")
    return html_path, png_path


def _extract_ldjson_creator(html: str) -> tuple[str, str]:
    # Behance project pages include ld+json with creator info.
    # We keep this parsing tolerant and only return the first Person creator.
    if not html:
        return "", ""
    creators: list[tuple[str, str]] = []
    for match in re.finditer(
        r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
        html,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        blob = match.group(1).strip()
        if not blob:
            continue
        try:
            data = json.loads(blob)
        except Exception:
            continue
        if isinstance(data, dict):
            creator = data.get("creator")
            if isinstance(creator, list):
                for item in creator:
                    if not isinstance(item, dict):
                        continue
                    if item.get("@type") != "Person":
                        continue
                    name = clean_text(str(item.get("name", "")))
                    url = normalize_url(str(item.get("url", "")))
                    if name or url:
                        creators.append((name, url))
            elif isinstance(creator, dict) and creator.get("@type") == "Person":
                name = clean_text(str(creator.get("name", "")))
                url = normalize_url(str(creator.get("url", "")))
                if name or url:
                    creators.append((name, url))
    return creators[0] if creators else ("", "")


def _extract_rive_urls_from_html(html: str) -> list[str]:
    if not html:
        return []
    urls = re.findall(r"https?://[^\s\"'<>]+", html, flags=re.IGNORECASE)
    links: list[str] = []
    for url in urls:
        url_l = url.lower()
        if "rive.app" not in url_l and ".riv" not in url_l:
            continue
        normalized = normalize_url(url)
        if normalized:
            links.append(normalized)
    return unique_preserve_order(links)


def _is_behance_project(url: str) -> bool:
    normalized = normalize_url(url)
    if not normalized:
        return False
    parsed = urlparse(normalized)
    return "behance.net" in parsed.netloc and "/gallery/" in parsed.path


def _is_behance_profile(url: str) -> bool:
    normalized = normalize_url(url)
    if not normalized:
        return False
    parsed = urlparse(normalized)
    if "behance.net" not in parsed.netloc:
        return False
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) != 1:
        return False
    return parts[0].lower() not in BEHANCE_PROFILE_RESERVED


def _first_text(page, selectors: list[str]) -> str:
    for selector in selectors:
        node = page.query_selector(selector)
        if node:
            value = clean_text(node.inner_text())
            if value:
                return value
    return ""


def _all_links(page) -> list[str]:
    hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
    links: list[str] = []
    for href in hrefs:
        normalized = normalize_url(href)
        if normalized:
            links.append(normalized)
    return unique_preserve_order(links)


def _collect_project_urls(page, search_url: str, max_projects: int) -> list[str]:
    page.goto(search_url, wait_until="domcontentloaded")
    human_pause(page, 1300, 2200)

    print(f"Behance search: {search_url}")

    project_urls: list[str] = []
    seen: set[str] = set()
    no_growth_rounds = 0

    # Prefer explicit project-card anchors. This avoids pulling the entire page link graph.
    def grab_projects() -> list[str]:
        hrefs = page.eval_on_selector_all(
            "a[href*='/gallery/']",
            "els => els.map(e => e.href)",
        )
        out: list[str] = []
        for href in hrefs:
            normalized = normalize_url(href)
            if normalized and _is_behance_project(normalized):
                out.append(normalized)
        return unique_preserve_order(out)

    # If the page is blocked, dump debug artifacts and return empty.
    try:
        body_text = clean_text(page.inner_text("body")).lower()
        if any(marker in body_text for marker in BLOCK_MARKERS):
            html, png = _dump_debug(page, "blocked_search")
            print(f"Behance appears blocked; saved debug to {html} and {png}")
            return []
    except Exception:
        pass

    try:
        page.wait_for_selector("a[href*='/gallery/']", timeout=15_000)
    except PlaywrightTimeoutError:
        # Continue anyway; we might still find some anchors without explicit wait.
        pass

    while len(project_urls) < max_projects and no_growth_rounds < 3:
        before = len(seen)
        for link in grab_projects():
            if link not in seen:
                seen.add(link)
                project_urls.append(link)
        if len(seen) == before:
            no_growth_rounds += 1
        else:
            no_growth_rounds = 0

        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(1800)

    if not project_urls:
        html, png = _dump_debug(page, "empty_search")
        print(f"Behance search returned 0 projects; saved debug to {html} and {png}")
    else:
        print(f"Behance search collected {len(project_urls)} project URLs")
        print("Behance sample projects: " + ", ".join(project_urls[:3]))
    return project_urls


def collect_behance_candidates(
    context: BrowserContext,
    target: int,
    queries: list[str],
) -> list[dict]:
    search_page = context.new_page()
    project_page = context.new_page()
    profile_page = context.new_page()

    all_project_urls: list[str] = []
    for query in queries:
        if len(all_project_urls) >= max(target * 3, 30):
            break
        url = BEHANCE_SEARCH_BASE.format(query=quote_plus(query))
        projects = _collect_project_urls(search_page, url, max(target * 2, 15))
        if not projects:
            continue
        for link in projects:
            if link not in all_project_urls:
                all_project_urls.append(link)

    candidates: list[dict] = []
    no_signal_dumps = 0
    goto_failures = 0
    processed = 0
    debug_rows = 0
    rejected_non_individual = 0
    for project_url in all_project_urls:
        if len(candidates) >= target:
            break

        try:
            project_page.goto(project_url, wait_until="domcontentloaded")
        except PlaywrightTimeoutError:
            goto_failures += 1
            if goto_failures <= 3:
                print(f"Behance project goto timed out: {project_url}")
            continue
        except Exception as exc:
            goto_failures += 1
            if goto_failures <= 3:
                print(f"Behance project goto failed: {project_url} ({exc.__class__.__name__})")
            continue
        human_pause(project_page)
        processed += 1
        if processed % 10 == 0:
            print(f"Behance processed projects: {processed} (kept {len(candidates)}, goto_failures {goto_failures})")

        project_text = ""
        project_html = ""
        try:
            project_text = clean_text(project_page.inner_text("body"))
        except Exception:
            project_text = ""
        try:
            project_html = project_page.content() or ""
        except Exception:
            project_html = ""

        combined_l = f"{project_text}\n{project_html}".lower()

        visible_l = project_text.lower()
        if any(marker in visible_l for marker in BLOCK_MARKERS):
            html, png = _dump_debug(project_page, "blocked_project")
            print(f"Behance project appears blocked; saved debug to {html} and {png}")
            continue

        rive_special_links = _extract_rive_urls_from_html(project_html)
        project_links = unique_preserve_order(_all_links(project_page) + rive_special_links)
        has_signal, signal_notes = contains_rive_signal(
            combined_l,
            project_links,
        )
        if debug_rows < 5:
            print(
                "Behance debug: "
                f"url={project_page.url} has_signal={has_signal} "
                f"combined_len={len(combined_l)} links={len(project_links)}"
            )
        if not has_signal:
            if no_signal_dumps < 3:
                html, png = _dump_debug(project_page, "project_no_rive_signal")
                print(
                    "Behance project had no Rive signal; "
                    f"url={project_page.url} saved debug to {html} and {png}"
                )
                no_signal_dumps += 1
            debug_rows += 1
            continue

        title = _first_text(project_page, ["h1", "[data-test='project-title']"])
        author_name, author_profile = _extract_ldjson_creator(project_html)

        profile_text = ""
        profile_links: list[str] = []
        location_raw = ""
        if author_profile:
            try:
                profile_page.goto(author_profile, wait_until="domcontentloaded")
                human_pause(profile_page)
                profile_text = clean_text(profile_page.inner_text("body"))
                profile_links = _all_links(profile_page)
                location_raw = _first_text(
                    profile_page,
                    ["[data-test='profile-location']", "a[href*='location']"],
                )
            except PlaywrightTimeoutError:
                pass

        if not author_name and author_profile:
            author_name = urlparse(author_profile).path.strip("/").replace("-", " ").title()
        if not author_name:
            author_name = "Unknown"
        # Decide "individual vs studio" based on the displayed name only.
        # Project/profile text often includes words like "team" and can cause false rejections.
        if not looks_like_individual(author_name):
            rejected_non_individual += 1
            if debug_rows < 5:
                print(
                    "Behance rejected as non-individual: "
                    f"name={author_name!r} profile={author_profile!r}"
                )
            debug_rows += 1
            continue
        if debug_rows < 5:
            print(
                "Behance author: "
                f"name={author_name!r} profile={author_profile!r} title={title!r}"
            )
        debug_rows += 1

        all_links = unique_preserve_order(project_links + profile_links)
        external_links = []
        for link in all_links:
            host = urlparse(link).netloc.lower()
            link_l = link.lower()
            if "behance.net" in host or "adobe.com" in host:
                continue
            if host in {"itunes.apple.com", "apps.apple.com", "play.google.com"}:
                continue
            # Filter obvious global brand accounts that show up in nav/footer.
            if host in {"instagram.com", "www.instagram.com"}:
                user = urlparse(link).path.strip("/").split("/")[0].lower() if urlparse(link).path else ""
                if user == "behance":
                    continue
            if host in {"pinterest.com", "www.pinterest.com"}:
                user = urlparse(link).path.strip("/").split("/")[0].lower() if urlparse(link).path else ""
                if user == "behance":
                    continue
            if host in {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}:
                user = urlparse(link).path.strip("/").split("/")[0].lower() if urlparse(link).path else ""
                if user == "behance":
                    continue
            external_links.append(link)
        external_links = unique_preserve_order(external_links)

        instagram = pick_first_link(external_links, ("instagram.com",))
        website = pick_website(external_links)
        platform_portfolio = author_profile or ""
        email = extract_first_email(f"{project_text} {profile_text}")

        notes = unique_preserve_order(signal_notes + ["Rive-related Behance project"])
        if title:
            notes.append(f"Project: {title}")

        candidate = {
            "full_name": author_name,
            "email_address": email,
            "instagram_profile": instagram,
            "website": website,
            "platform_portfolio": platform_portfolio or author_profile,
            "best_work": project_url,
            "why_impressive": "",
            "country": parse_country(location_raw),
            "source": "Behance",
            "notes": "; ".join(unique_preserve_order(notes)),
            "primary_profile_link": author_profile or project_url,
            "primary_link_status": "",
            "evidence_links": unique_preserve_order(
                [project_url, author_profile] + rive_special_links[:3]
            ),
            "validation_notes": "",
        }
        candidates.append(candidate)
        if len(candidates) <= 5:
            print(f"Behance kept candidate: {author_name} ({author_profile or project_url})")

    print(f"Behance projects processed={processed} goto_failures={goto_failures} candidates={len(candidates)}")
    if rejected_non_individual:
        print(f"Behance rejected_non_individual={rejected_non_individual}")

    search_page.close()
    project_page.close()
    profile_page.close()
    return candidates
