from src.queue.broker import celery_app
from src.core.engine import DKP_ID_RE, scrape_product, scrape_search
from src.database.connection import get_session
from src.database.models import Product, PriceSnapshot, SearchQuery
from src.utils.logger import logger


def _set_query_status(query_id: int | None, status: str) -> None:
    if query_id is None:
        return
    session = get_session()
    try:
        query = session.query(SearchQuery).filter_by(id=query_id).first()
        if query:
            query.status = status
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def scrape_product_task(self, url: str, query_id: int | None = None):
    logger.info("scraping product", url=url)
    data = scrape_product(url)
    if not data:
        if self.request.retries >= self.max_retries:
            _set_query_status(query_id, "failed")
        raise self.retry(exc=Exception("scrape returned no data"))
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
        session.commit()
        logger.info("product scraped", digikala_id=data["digikala_id"], product_id=product.id)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    _set_query_status(query_id, "completed")


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def search_keyword_task(self, keyword: str, query_id: int):
    logger.info("searching keyword", keyword=keyword, query_id=query_id)

    # A pasted product URL (or bare dkp id) should scrape that product directly,
    # not be sent through site search as literal text.
    if DKP_ID_RE.search(keyword) or keyword.strip().isdigit():
        scrape_product_task.delay(keyword, query_id)
        return

    results = scrape_search(keyword)
    if not results:
        if self.request.retries >= self.max_retries:
            _set_query_status(query_id, "failed")
        raise self.retry(exc=Exception("search returned no results"))
    _set_query_status(query_id, "completed")
    for product_data in results:
        scrape_product_task.delay(product_data["url"])
