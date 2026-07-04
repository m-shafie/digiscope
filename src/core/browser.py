"""Playwright browser automation for what the JSON API can't provide:
live product-page screenshots and review scraping from the rendered DOM."""

import asyncio
from pathlib import Path
from typing import Any

import httpx
from playwright.async_api import async_playwright

from config.settings import (
    DIGIKALA_BASE_URL,
    PLAYWRIGHT_HEADLESS,
    PLAYWRIGHT_TIMEOUT_MS,
    SCREENSHOT_DIR,
)
from src.core.parser import normalize_persian_text
from src.utils.logger import logger

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)


async def _open_product_page(playwright, product_id: str):
    browser = await playwright.chromium.launch(
        headless=PLAYWRIGHT_HEADLESS,
        args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
    )
    context = await browser.new_context(
        user_agent=USER_AGENT,
        locale="fa-IR",
        viewport={"width": 1440, "height": 900},
        extra_http_headers={"Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8"},
    )
    page = await context.new_page()
    page.set_default_timeout(PLAYWRIGHT_TIMEOUT_MS)
    await page.goto(f"{DIGIKALA_BASE_URL}/product/dkp-{product_id}/", wait_until="domcontentloaded")
    await page.wait_for_timeout(2500)
    return browser, page


async def _capture_screenshot(product_id: str) -> str | None:
    out_dir = Path(SCREENSHOT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"dkp_{product_id}.png"
    async with async_playwright() as p:
        browser, page = await _open_product_page(p, product_id)
        try:
            await page.screenshot(path=str(out_path), full_page=False)
        finally:
            await browser.close()
    logger.info("captured screenshot", product_id=product_id, path=str(out_path))
    return str(out_path)


async def _scrape_reviews_dom(product_id: str, max_reviews: int) -> list[dict[str, Any]]:
    reviews: list[dict[str, Any]] = []
    async with async_playwright() as p:
        browser, page = await _open_product_page(p, product_id)
        try:
            # Reviews are lazy-loaded; scroll down in steps to trigger them.
            for _ in range(8):
                await page.mouse.wheel(0, 1500)
                await page.wait_for_timeout(600)
            raw = await page.evaluate(
                """
                (maxReviews) => {
                    const headers = [...document.querySelectorAll('h2, h3, h4')];
                    const anchor = headers.find(h => h.textContent.includes('دیدگاه'));
                    if (!anchor) return [];
                    const section = anchor.closest('section') || anchor.parentElement;
                    if (!section) return [];
                    const articles = [...section.querySelectorAll('article, [class*="comment"]')];
                    const out = [];
                    for (const el of articles) {
                        const body = [...el.querySelectorAll('p')]
                            .map(p => p.textContent.trim())
                            .filter(t => t.length > 20)
                            .join('\\n');
                        if (!body) continue;
                        out.push({ body, raw: el.textContent.trim().slice(0, 40) });
                        if (out.length >= maxReviews) break;
                    }
                    return out;
                }
                """,
                max_reviews,
            )
        finally:
            await browser.close()
    for item in raw:
        body = normalize_persian_text(item.get("body"))
        if body:
            reviews.append({"body": body, "rating": None, "title": None, "reviewer": None})
    return reviews


def _scrape_reviews_api(product_id: str, max_reviews: int) -> list[dict[str, Any]]:
    """Fallback: Digikala's public rate-review endpoint."""
    response = httpx.get(
        f"https://api.digikala.com/v1/rate-review/products/{product_id}/",
        params={"page": 1},
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=30,
    )
    response.raise_for_status()
    comments = response.json().get("data", {}).get("comments") or []
    reviews = []
    for c in comments[:max_reviews]:
        body = normalize_persian_text(c.get("body"))
        if not body:
            continue
        reviews.append(
            {
                "body": body,
                "rating": c.get("rate"),
                "title": normalize_persian_text(c.get("title")) or None,
                "reviewer": normalize_persian_text(c.get("user_name")) or None,
            }
        )
    return reviews


def capture_product_screenshot(product_id_or_url: str) -> str | None:
    from src.core.engine import extract_product_id

    product_id = extract_product_id(product_id_or_url)
    if not product_id:
        return None
    try:
        return asyncio.run(_capture_screenshot(product_id))
    except Exception as exc:
        logger.error("screenshot failed", product_id=product_id, error=str(exc))
        return None


def scrape_reviews(product_id_or_url: str, max_reviews: int = 10) -> list[dict[str, Any]]:
    from src.core.engine import extract_product_id

    product_id = extract_product_id(product_id_or_url)
    if not product_id:
        return []
    reviews: list[dict[str, Any]] = []
    try:
        reviews = asyncio.run(_scrape_reviews_dom(product_id, max_reviews))
    except Exception as exc:
        logger.warning("DOM review scrape failed, falling back to API", product_id=product_id, error=str(exc))
    if not reviews:
        try:
            reviews = _scrape_reviews_api(product_id, max_reviews)
        except Exception as exc:
            logger.error("review API fallback failed", product_id=product_id, error=str(exc))
    logger.info("scraped reviews", product_id=product_id, count=len(reviews))
    return reviews
