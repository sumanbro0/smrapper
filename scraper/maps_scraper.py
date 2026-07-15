"""Playwright-driven Google Maps search, scroll, and detail scraping."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import unquote, urlparse

from playwright.sync_api import Page, Playwright, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

ProgressCallback = Callable[[str], None]
StopCallback = Callable[[], bool]


@dataclass
class ScrapeResult:
    rows: list[dict[str, str]] = field(default_factory=list)
    stopped: bool = False
    error: str | None = None


def _noop_progress(_msg: str) -> None:
    return None


def _never_stop() -> bool:
    return False


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _place_key(href: str) -> str:
    if not href:
        return ""
    parsed = urlparse(href)
    path = parsed.path.split("?")[0]
    return path if "/maps/place/" in path else href.split("&")[0]


def _sleep(seconds: float, should_stop: StopCallback) -> bool:
    """Sleep in small chunks; return True if stop was requested."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if should_stop():
            return True
        time.sleep(min(0.2, end - time.monotonic()))
    return should_stop()


def scrape_maps(
    query: str,
    max_results: int = 50,
    *,
    headless: bool = False,
    should_stop: StopCallback = _never_stop,
    on_progress: ProgressCallback = _noop_progress,
) -> ScrapeResult:
    """Search Maps, scroll the results list, open each place, return rows."""
    result = ScrapeResult()
    query = (query or "").strip()
    if not query:
        result.error = "Search query is required."
        return result
    if max_results < 1:
        result.error = "Max results must be at least 1."
        return result

    try:
        with sync_playwright() as playwright:
            result = _run(
                playwright,
                query,
                max_results,
                headless=headless,
                should_stop=should_stop,
                on_progress=on_progress,
            )
    except Exception as exc:  # noqa: BLE001 — surface to GUI
        result.error = str(exc) or "Scrape failed."
    return result


def _run(
    playwright: Playwright,
    query: str,
    max_results: int,
    *,
    headless: bool,
    should_stop: StopCallback,
    on_progress: ProgressCallback,
) -> ScrapeResult:
    result = ScrapeResult()
    mode = "headless" if headless else "headed"
    on_progress(f"Launching Chromium ({mode})…")
    browser = playwright.chromium.launch(headless=headless)
    try:
        context = browser.new_context(
            viewport={"width": 1280, "height": 900},
            locale="en-US",
        )
        page = context.new_page()
        page.set_default_timeout(20000)

        on_progress("Opening Google Maps…")
        page.goto("https://www.google.com/maps", wait_until="domcontentloaded")
        _dismiss_consent(page)

        if should_stop():
            result.stopped = True
            return result

        on_progress(f"Searching for “{query}”…")
        _search(page, query)

        if should_stop():
            result.stopped = True
            return result

        places = _scroll_and_collect(page, max_results, should_stop, on_progress)
        if not places:
            if should_stop():
                result.stopped = True
                return result
            result.error = "No business list found for that search."
            return result

        total = len(places)
        rows: list[dict[str, str]] = []
        for index, place in enumerate(places, start=1):
            if should_stop():
                result.stopped = True
                break
            name_hint = place.get("name") or f"place {index}"
            on_progress(f"Scraping {index}/{total}: {name_hint}")
            try:
                row = _scrape_place_detail(page, place)
                if row.get("name"):
                    rows.append(row)
            except Exception as exc:  # noqa: BLE001
                on_progress(f"Skipped {name_hint}: {exc}")
            if _sleep(1.0, should_stop):
                result.stopped = True
                break

        result.rows = rows
        if result.stopped:
            on_progress(f"Stopped. Collected {len(rows)} businesses.")
        else:
            on_progress(f"Done. Collected {len(rows)} businesses.")
        return result
    finally:
        browser.close()


def _dismiss_consent(page: Page) -> None:
    selectors = [
        'button:has-text("Accept all")',
        'button:has-text("I agree")',
        'button:has-text("Reject all")',
        'form[action*="consent"] button',
    ]
    for sel in selectors:
        try:
            btn = page.locator(sel).first
            if btn.is_visible(timeout=1500):
                btn.click(timeout=2000)
                page.wait_for_timeout(500)
                return
        except PlaywrightTimeout:
            continue
        except Exception:  # noqa: BLE001
            continue


def _search(page: Page, query: str) -> None:
    search = page.locator("div[role=search] input[name=q]")
    search.wait_for(state="visible")
    search.fill(query)
    search.press("Enter")
    # Wait for either a results feed or a single place panel.
    page.wait_for_timeout(2000)
    try:
        page.locator('a[href*="/maps/place/"]').first.wait_for(
            state="attached", timeout=25000
        )
    except PlaywrightTimeout:
        page.locator('[role="feed"]').first.wait_for(state="attached", timeout=10000)


def _collect_visible_places(page: Page, seen: dict[str, dict[str, str]]) -> int:
    added = 0
    links = page.locator('a[href*="/maps/place/"]')
    count = links.count()
    for i in range(count):
        link = links.nth(i)
        try:
            href = link.get_attribute("href") or ""
            key = _place_key(href)
            if not key or key in seen:
                continue
            name = _clean(link.get_attribute("aria-label")) or ""
            # Prefer absolute URL
            if href.startswith("/"):
                href = "https://www.google.com" + href
            seen[key] = {"name": name, "url": href.split("&")[0]}
            added += 1
        except Exception:  # noqa: BLE001
            continue
    return added


def _scroll_and_collect(
    page: Page,
    max_results: int,
    should_stop: StopCallback,
    on_progress: ProgressCallback,
) -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    _collect_visible_places(page, seen)
    on_progress(f"Scrolling… {len(seen)} places")

    stagnant = 0
    max_scrolls = max(40, max_results * 2)

    for _ in range(max_scrolls):
        if should_stop() or len(seen) >= max_results:
            break

        before = len(seen)
        # Scroll the feed via JS — Maps often virtualizes inside role=feed.
        page.evaluate(
            """() => {
              const feed = document.querySelector('[role="feed"]');
              if (feed) {
                feed.scrollTop = feed.scrollHeight;
                return;
              }
              const results = document.querySelector('div[aria-label*="Results"]');
              if (results) results.scrollTop = results.scrollHeight;
            }"""
        )
        if _sleep(0.8, should_stop):
            break

        _collect_visible_places(page, seen)
        on_progress(f"Scrolling… {min(len(seen), max_results)} places")

        if len(seen) > before:
            stagnant = 0
        else:
            stagnant += 1
            if stagnant >= 4:
                break

    places = list(seen.values())[:max_results]
    on_progress(f"Found {len(places)} places. Opening details…")
    return places


def _text_from_data_item(page: Page, prefix: str) -> str:
    loc = page.locator(
        f'button[data-item-id^="{prefix}"], a[data-item-id^="{prefix}"]'
    ).first
    try:
        if loc.count() == 0:
            return ""
        # Prefer aria-label (often "Address: …") then visible text
        label = _clean(loc.get_attribute("aria-label"))
        text = _clean(loc.inner_text(timeout=2000))
        for candidate in (label, text):
            if not candidate:
                continue
            # Strip common prefixes like "Address: "
            cleaned = re.sub(
                r"^(Address|Phone|Website|Hours|Plus code)\s*:\s*",
                "",
                candidate,
                flags=re.I,
            )
            return _clean(cleaned)
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _scrape_place_detail(page: Page, place: dict[str, str]) -> dict[str, str]:
    url = place.get("url") or ""
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(1500)

    # Title / name: h1 in the main place panel
    name = ""
    try:
        h1 = page.locator("h1").first
        h1.wait_for(state="visible", timeout=10000)
        name = _clean(h1.inner_text())
    except PlaywrightTimeout:
        name = place.get("name") or ""

    address = _text_from_data_item(page, "address")
    phone = _text_from_data_item(page, "phone:tel:")
    if not phone:
        phone = _text_from_data_item(page, "phone")

    website = ""
    try:
        site = page.locator('a[data-item-id="authority"]').first
        if site.count():
            website = _clean(site.get_attribute("href")) or _clean(site.inner_text())
    except Exception:  # noqa: BLE001
        website = ""

    hours = ""
    try:
        hours_btn = page.locator(
            'button[data-item-id="oh"], '
            '[aria-label*="Hours" i], '
            '[aria-label*="Open" i][data-item-id]'
        ).first
        if hours_btn.count():
            hours = _clean(hours_btn.get_attribute("aria-label")) or _clean(
                hours_btn.inner_text()
            )
            hours = re.sub(r"^Hours\s*:\s*", "", hours, flags=re.I)
    except Exception:  # noqa: BLE001
        hours = ""

    rating = ""
    review_count = ""
    try:
        rating_el = page.locator(
            'div.fontDisplayLarge, span[role="img"][aria-label*="star" i]'
        ).first
        if rating_el.count():
            aria = rating_el.get_attribute("aria-label") or ""
            m = re.search(r"([0-5](?:\.\d)?)\s*star", aria, re.I)
            if m:
                rating = m.group(1)
            else:
                txt = _clean(rating_el.inner_text())
                if re.fullmatch(r"[0-5](?:\.\d)?", txt):
                    rating = txt
        # Review count often near rating
        reviews = page.locator(
            'button[aria-label*="review" i], span[aria-label*="review" i]'
        ).first
        if reviews.count():
            rlabel = reviews.get_attribute("aria-label") or reviews.inner_text()
            rm = re.search(r"([\d,]+)\s*review", rlabel or "", re.I)
            if rm:
                review_count = rm.group(1).replace(",", "")
    except Exception:  # noqa: BLE001
        pass

    category = ""
    try:
        cat = page.locator(
            'button[jsaction*="category"], button[jsaction*="pane.rating.category"]'
        ).first
        if cat.count():
            category = _clean(cat.inner_text())
    except Exception:  # noqa: BLE001
        category = ""

    # Decode percent-encoded place name from URL as last-resort name
    if not name and "/maps/place/" in url:
        try:
            part = url.split("/maps/place/")[1].split("/")[0]
            name = _clean(unquote(part).replace("+", " "))
        except Exception:  # noqa: BLE001
            pass

    maps_url = page.url.split("&")[0]

    return {
        "name": name,
        "rating": rating,
        "review_count": review_count,
        "category": category,
        "address": address,
        "phone": phone,
        "website": website,
        "hours": hours,
        "maps_url": maps_url,
    }
