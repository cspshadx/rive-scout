from __future__ import annotations

import random
from typing import Any

from playwright.sync_api import BrowserContext, Error, Playwright, sync_playwright

from .config import NAV_TIMEOUT_MS, PROFILE_DIR, ensure_dirs


def launch_persistent_context(headless: bool) -> tuple[Playwright, BrowserContext]:
    ensure_dirs()
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    playwright = sync_playwright().start()
    launch_kwargs = {
        "user_data_dir": str(PROFILE_DIR),
        "headless": headless,
        "viewport": {"width": 1440, "height": 900},
        "ignore_https_errors": True,
        "ignore_default_args": ["--enable-automation"],
        "args": [
            "--disable-blink-features=AutomationControlled",
        ],
    }
    try:
        # Prefer real Chrome channel for less aggressive bot detection than bundled Chromium.
        context = playwright.chromium.launch_persistent_context(
            channel="chrome",
            **launch_kwargs,
        )
    except Error:
        context = playwright.chromium.launch_persistent_context(**launch_kwargs)

    # Reduce common webdriver fingerprint checks.
    context.add_init_script(
        """
        Object.defineProperty(navigator, 'webdriver', {
          get: () => undefined
        });
        """
    )
    context.set_default_timeout(NAV_TIMEOUT_MS)
    return playwright, context


def close_context(playwright: Playwright, context: BrowserContext) -> None:
    try:
        context.close()
    except BaseException:
        pass
    try:
        playwright.stop()
    except BaseException:
        pass


def human_pause(page: Any, min_ms: int = 900, max_ms: int = 1800) -> None:
    page.wait_for_timeout(random.randint(min_ms, max_ms))
