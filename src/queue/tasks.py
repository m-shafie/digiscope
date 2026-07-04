from datetime import datetime, timezone

from celery.signals import worker_ready
from sqlalchemy.dialects.postgresql import insert as pg_insert

from config.settings import IMAGE_DIR
from src.core.engine import DKP_ID_RE, download_product_image, scrape_product, scrape_search
from src.database.connection import get_session
from src.database.models import (
    PriceAlert,
    PriceSnapshot,
    Product,
    Review,
    SearchQuery,
    SellerOffer,
    search_results,
)
from src.queue.broker import celery_app
from src.utils.logger import logger


@worker_ready.connect
def _ensure_tables(**kwargs):
    from src.database.connection import init_db

    init_db()


def _set_query_status(query_id: int | None, status: str, total_results: int | None = None) -> None:
    if query_id is None:
        return
    session = get_session()
    try:
        query = session.query(SearchQuery).filter_by(id=query_id).first()
        if query:
            query.status = status
            if total_results is not None:
                query.total_results = total_results
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _check_price_alerts(session, product_id: int, current_price: int | None) -> None:
    if current_price is None:
        return
    alerts = (
        session.query(PriceAlert)
        .filter_by(product_id=product_id, is_active=True)
        .filter(PriceAlert.target_price >= current_price)
        .all()
    )
    for alert in alerts:
        alert.is_active = False
        alert.triggered_at = datetime.now(timezone.utc)
        logger.info(
            "price alert triggered",
            product_id=product_id,
            target=alert.target_price,
            current=current_price,
        )


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def scrape_product_task(self, url: str, query_id: int | None = None, update_status: bool = True):
    logger.info("scraping product", url=url)
    data = scrape_product(url)
    if not data:
        if update_status and self.request.retries >= self.max_retries:
            _set_query_status(query_id, "failed")
        raise self.retry(exc=Exception("scrape returned no data"))
    download_product_image(data.get("image_url"), data["digikala_id"], IMAGE_DIR)
    session = get_session()
    try:
        product = session.query(Product).filter_by(digikala_id=data["digikala_id"]).first()
        if not product:
            product = Product(digikala_id=data["digikala_id"])
            session.add(product)
        product.title_fa = data.get("title_fa") or product.title_fa
        product.title_en = data.get("title_en") or product.title_en
        product.category = data.get("category") or product.category
        product.image_url = data.get("image_url") or product.image_url
        session.flush()
        snapshot = PriceSnapshot(
            product_id=product.id,
            price=data.get("price"),
            discounted_price=data.get("discounted_price"),
            discount_percent=data.get("discount_percent"),
            seller=data.get("seller"),
            is_available=data.get("is_available", True),
        )
        session.add(snapshot)
        session.query(SellerOffer).filter_by(product_id=product.id).delete()
        for offer in data.get("offers") or []:
            session.add(SellerOffer(product_id=product.id, **offer))
        if query_id is not None:
            session.execute(
                pg_insert(search_results)
                .values(query_id=query_id, product_id=product.id)
                .on_conflict_do_nothing()
            )
        _check_price_alerts(session, product.id, data.get("discounted_price"))
        session.commit()
        logger.info("product scraped", digikala_id=data["digikala_id"], product_id=product.id)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    if update_status:
        _set_query_status(query_id, "completed")


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def search_keyword_task(self, keyword: str, query_id: int, max_pages: int = 1):
    logger.info("searching keyword", keyword=keyword, query_id=query_id, max_pages=max_pages)

    # A pasted product URL (or bare dkp id) should scrape that product directly,
    # not be sent through site search as literal text.
    if DKP_ID_RE.search(keyword) or keyword.strip().isdigit():
        _set_query_status(query_id, "scraping", total_results=1)
        scrape_product_task.delay(keyword, query_id)
        return

    results = scrape_search(keyword, max_pages=max_pages)
    if not results:
        if self.request.retries >= self.max_retries:
            _set_query_status(query_id, "failed")
        raise self.retry(exc=Exception("search returned no results"))
    # "scraping" until all product tasks have linked their results;
    # the dashboard flips it to "completed" when the counts match.
    _set_query_status(query_id, "scraping", total_results=len(results))
    for product_data in results:
        scrape_product_task.delay(product_data["url"], query_id, False)


@celery_app.task
def rescrape_all_products_task():
    """Periodic (Celery Beat): refresh price snapshots for every known product."""
    session = get_session()
    try:
        digikala_ids = [row[0] for row in session.query(Product.digikala_id).all()]
    finally:
        session.close()
    logger.info("rescraping all products", count=len(digikala_ids))
    for digikala_id in digikala_ids:
        scrape_product_task.delay(digikala_id)
    return len(digikala_ids)


@celery_app.task(bind=True, max_retries=2, default_retry_delay=30)
def scrape_reviews_task(self, product_db_id: int):
    from src.core.browser import scrape_reviews

    session = get_session()
    try:
        product = session.query(Product).filter_by(id=product_db_id).first()
        if not product:
            return
        reviews = scrape_reviews(product.digikala_id)
        if not reviews:
            raise self.retry(exc=Exception("no reviews scraped"))
        session.query(Review).filter_by(product_id=product.id).delete()
        for r in reviews:
            session.add(
                Review(
                    product_id=product.id,
                    rating=r.get("rating"),
                    title=r.get("title"),
                    body=r["body"],
                    reviewer=r.get("reviewer"),
                )
            )
        session.commit()
        logger.info("reviews saved", product_id=product.id, count=len(reviews))
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@celery_app.task(bind=True, max_retries=2, default_retry_delay=30)
def capture_screenshot_task(self, product_db_id: int):
    from src.core.browser import capture_product_screenshot

    session = get_session()
    try:
        product = session.query(Product).filter_by(id=product_db_id).first()
    finally:
        session.close()
    if not product:
        return None
    path = capture_product_screenshot(product.digikala_id)
    if not path:
        raise self.retry(exc=Exception("screenshot failed"))
    return path
