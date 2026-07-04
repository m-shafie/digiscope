import re
import time
from pathlib import Path
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from src.core.parser import normalize_persian_text
from src.utils.logger import logger

API_BASE_URL = "https://api.digikala.com"
REQUEST_DELAY_SECONDS = 0.5

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8",
}

DKP_ID_RE = re.compile(r"dkp-(\d+)")


class RetryableAPIError(Exception):
    pass


def extract_product_id(product_id_or_url: str) -> str | None:
    """Accepts a bare dkp id ("21190850"), "dkp-21190850", or a full product URL."""
    text = str(product_id_or_url).strip()
    match = DKP_ID_RE.search(text)
    if match:
        return match.group(1)
    if text.isdigit():
        return text
    return None


@retry(
    retry=retry_if_exception_type((httpx.TransportError, RetryableAPIError)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    reraise=True,
)
def _get_json(url: str, params: dict | None = None) -> dict:
    time.sleep(REQUEST_DELAY_SECONDS)
    response = httpx.get(url, params=params, headers=HEADERS, timeout=30)
    if response.status_code >= 500 or response.status_code == 429:
        raise RetryableAPIError(f"HTTP {response.status_code} from {url}")
    response.raise_for_status()
    return response.json()


def _rial_to_toman(value: Any) -> int | None:
    if value is None:
        return None
    return int(value) // 10


def _extract_offers(variants: list[dict]) -> list[dict[str, Any]]:
    """All competing seller offers for a product, cheapest first."""
    offers = []
    seen = set()
    for variant in variants or []:
        price = variant.get("price") or {}
        seller = variant.get("seller") or {}
        warranty = variant.get("warranty") or {}
        selling = _rial_to_toman(price.get("selling_price"))
        if selling is None:
            continue
        key = (seller.get("title"), warranty.get("title_fa"), selling)
        if key in seen:
            continue
        seen.add(key)
        rating = (seller.get("rating") or {}).get("total_rate")
        offers.append(
            {
                "seller": seller.get("title"),
                "seller_rating": float(rating) if rating is not None else None,
                "warranty": warranty.get("title_fa"),
                "price": _rial_to_toman(price.get("rrp_price")),
                "discounted_price": selling,
                "discount_percent": float(price.get("discount_percent") or 0),
            }
        )
    offers.sort(key=lambda o: o["discounted_price"])
    return offers


def download_product_image(image_url: str | None, digikala_id: str, out_dir: str) -> str | None:
    """Cache the product image locally so the dashboard doesn't depend on
    Digikala's CDN being reachable from the user's browser."""
    if not image_url:
        return None
    path = Path(out_dir) / f"dkp_{digikala_id}.jpg"
    if path.exists():
        return str(path)
    try:
        # Ask the CDN for a small thumbnail instead of the full-size image.
        thumb_url = re.sub(r"resize,m_lfit,h_\d+,w_\d+", "resize,m_lfit,h_320,w_320", image_url)
        response = httpx.get(thumb_url, headers=HEADERS, timeout=30, follow_redirects=True)
        response.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)
        return str(path)
    except Exception as exc:
        logger.warning("image download failed", digikala_id=digikala_id, error=str(exc))
        return None


def scrape_product(product_id_or_url: str) -> dict[str, Any] | None:
    product_id = extract_product_id(product_id_or_url)
    if not product_id:
        logger.error("could not extract product id", input=product_id_or_url)
        return None
    try:
        payload = _get_json(f"{API_BASE_URL}/v2/product/{product_id}/")
    except Exception as exc:
        logger.error("product API request failed", product_id=product_id, error=str(exc))
        return None

    product = payload.get("data", {}).get("product") or {}
    if not product:
        logger.error("product API returned no product", product_id=product_id)
        return None

    variant = product.get("default_variant") or {}
    price = variant.get("price") or {}
    seller = variant.get("seller") or {}
    category = product.get("category") or {}
    images = product.get("images") or {}
    main_image = images.get("main") or {}
    image_urls = main_image.get("url") or []

    data: dict[str, Any] = {
        "digikala_id": str(product.get("id") or product_id),
        "product_url": f"https://www.digikala.com/product/dkp-{product.get('id') or product_id}/",
        "title_fa": normalize_persian_text(product.get("title_fa")),
        "title_en": product.get("title_en"),
        "category": normalize_persian_text(category.get("title_fa")),
        "image_url": image_urls[0] if image_urls else None,
        "price": _rial_to_toman(price.get("rrp_price")),
        "discounted_price": _rial_to_toman(price.get("selling_price")),
        "discount_percent": float(price.get("discount_percent") or 0),
        "seller": normalize_persian_text(seller.get("title")),
        "is_available": product.get("status") == "marketable",
        "offers": _extract_offers(product.get("variants") or []),
    }
    logger.info(
        "extracted product",
        digikala_id=data["digikala_id"],
        price=data["price"],
        discounted=data["discounted_price"],
        seller=data["seller"],
    )
    return data


def scrape_search(keyword: str, max_pages: int = 1) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page in range(1, max_pages + 1):
        try:
            payload = _get_json(
                f"{API_BASE_URL}/v1/search/",
                params={"q": keyword, "page": page},
            )
        except Exception as exc:
            logger.error("search API request failed", keyword=keyword, page=page, error=str(exc))
            break
        products = payload.get("data", {}).get("products") or []
        if not products:
            break
        for product in products:
            product_id = str(product.get("id") or "")
            if not product_id or product_id in seen:
                continue
            seen.add(product_id)
            results.append(
                {
                    "digikala_id": product_id,
                    "url": f"https://www.digikala.com/product/dkp-{product_id}/",
                }
            )
    logger.info("search found products", keyword=keyword, count=len(results))
    return results
