import base64
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import streamlit as st
from sqlalchemy import func, select

from config.settings import IMAGE_DIR
from src.database.connection import get_session
from src.database.models import (
    Collection,
    PriceAlert,
    PriceSnapshot,
    Product,
    Review,
    SearchQuery,
    SellerOffer,
    collection_products,
    search_results,
)

STALE_JOB_MINUTES = 10


@st.cache_data(ttl=300)
def image_src(digikala_id: str, remote_url: str | None) -> str | None:
    """Locally cached image as a data URI (works even when the browser can't
    reach Digikala's CDN); falls back to the remote URL."""
    path = Path(IMAGE_DIR) / f"dkp_{digikala_id}.jpg"
    if path.exists():
        encoded = base64.b64encode(path.read_bytes()).decode()
        return f"data:image/jpeg;base64,{encoded}"
    return remote_url


def fetch_products_df(
    limit: int = 200,
    query_id: int | None = None,
    collection_id: int | None = None,
) -> pd.DataFrame:
    """Products with their latest price snapshot in a single query (no N+1)."""
    session = get_session()
    try:
        latest = (
            session.query(
                PriceSnapshot.product_id,
                func.max(PriceSnapshot.scraped_at).label("max_at"),
            )
            .group_by(PriceSnapshot.product_id)
            .subquery()
        )
        q = (
            session.query(Product, PriceSnapshot)
            .outerjoin(latest, latest.c.product_id == Product.id)
            .outerjoin(
                PriceSnapshot,
                (PriceSnapshot.product_id == Product.id) & (PriceSnapshot.scraped_at == latest.c.max_at),
            )
        )
        if query_id is not None:
            q = q.join(search_results, search_results.c.product_id == Product.id).filter(
                search_results.c.query_id == query_id
            )
        if collection_id is not None:
            q = q.join(collection_products, collection_products.c.product_id == Product.id).filter(
                collection_products.c.collection_id == collection_id
            )
        rows = q.order_by(Product.last_updated.desc()).limit(limit).all()
        records = []
        for product, snapshot in rows:
            records.append(
                {
                    "db_id": product.id,
                    "Image": image_src(product.digikala_id, product.image_url),
                    "Title (FA)": product.title_fa or "",
                    "Title (EN)": product.title_en or "",
                    "Price (Toman)": snapshot.discounted_price if snapshot else None,
                    "Discount %": snapshot.discount_percent if snapshot else None,
                    "Seller": (snapshot.seller if snapshot else "") or "",
                    "Available": bool(snapshot.is_available) if snapshot else False,
                    "Link": product.url,
                    "Updated": product.last_updated,
                }
            )
        return pd.DataFrame(records)
    finally:
        session.close()


def fetch_price_history_df(product_db_id: int) -> pd.DataFrame:
    session = get_session()
    try:
        snapshots = (
            session.query(PriceSnapshot)
            .filter_by(product_id=product_db_id)
            .order_by(PriceSnapshot.scraped_at.asc())
            .all()
        )
        return pd.DataFrame(
            [
                {
                    "Date": s.scraped_at,
                    "Price (Toman)": s.discounted_price or s.price,
                    "Discount %": s.discount_percent,
                    "Seller": s.seller or "unknown",
                    "Available": s.is_available,
                }
                for s in snapshots
            ]
        )
    finally:
        session.close()


def fetch_offers_df(product_db_id: int) -> pd.DataFrame:
    session = get_session()
    try:
        offers = (
            session.query(SellerOffer)
            .filter_by(product_id=product_db_id)
            .order_by(SellerOffer.discounted_price.asc())
            .all()
        )
        return pd.DataFrame(
            [
                {
                    "Seller": o.seller or "",
                    "Seller rating": o.seller_rating,
                    "Warranty": o.warranty or "",
                    "Price (Toman)": o.discounted_price,
                    "Discount %": o.discount_percent,
                }
                for o in offers
            ]
        )
    finally:
        session.close()


def fetch_alerts_df() -> pd.DataFrame:
    session = get_session()
    try:
        rows = (
            session.query(PriceAlert, Product)
            .join(Product, Product.id == PriceAlert.product_id)
            .order_by(PriceAlert.created_at.desc())
            .all()
        )
        return pd.DataFrame(
            [
                {
                    "alert_id": a.id,
                    "Product": p.title_fa or p.digikala_id,
                    "Target (Toman)": a.target_price,
                    "Status": "Triggered" if a.triggered_at else ("Active" if a.is_active else "Inactive"),
                    "Dismissed": bool(a.dismissed),
                    "Triggered at": a.triggered_at,
                    "Created": a.created_at,
                }
                for a, p in rows
            ]
        )
    finally:
        session.close()


def fetch_reviews(product_db_id: int) -> list[dict]:
    session = get_session()
    try:
        reviews = session.query(Review).filter_by(product_id=product_db_id).order_by(Review.id.asc()).all()
        return [
            {"rating": r.rating, "title": r.title, "body": r.body, "reviewer": r.reviewer} for r in reviews
        ]
    finally:
        session.close()


def fetch_collections() -> list[dict]:
    session = get_session()
    try:
        collections = session.query(Collection).order_by(Collection.name.asc()).all()
        return [{"id": c.id, "name": c.name, "count": len(c.products)} for c in collections]
    finally:
        session.close()


def fetch_recent_queries() -> list[dict]:
    session = get_session()
    try:
        queries = session.query(SearchQuery).order_by(SearchQuery.created_at.desc()).limit(30).all()
        return [
            {
                "id": q.id,
                "Keyword": q.keyword,
                "Status": q.status,
                "Results": q.total_results,
                "Created": q.created_at.strftime("%Y-%m-%d %H:%M") if q.created_at else "",
            }
            for q in queries
        ]
    finally:
        session.close()


def fetch_active_jobs() -> list[dict]:
    """Running searches, with progress. Flips 'scraping' queries to
    'completed' once all their product tasks have reported in."""
    session = get_session()
    try:
        active = (
            session.query(SearchQuery)
            .filter(SearchQuery.status.in_(["pending", "scraping"]))
            .order_by(SearchQuery.created_at.asc())
            .all()
        )
        jobs = []
        now = datetime.now(timezone.utc)
        for q in active:
            linked = session.execute(
                select(func.count()).select_from(search_results).where(search_results.c.query_id == q.id)
            ).scalar()
            stale = q.created_at and (now - q.created_at) > timedelta(minutes=STALE_JOB_MINUTES)
            if q.status == "scraping" and ((q.total_results and linked >= q.total_results) or stale):
                q.status = "completed"
                session.commit()
                continue
            jobs.append(
                {
                    "keyword": q.keyword,
                    "status": q.status,
                    "done": linked,
                    "total": q.total_results,
                }
            )
        return jobs
    finally:
        session.close()


# --- Mutations ---


def delete_products(product_db_ids: list[int]) -> int:
    session = get_session()
    try:
        products = session.query(Product).filter(Product.id.in_(product_db_ids)).all()
        for p in products:
            session.delete(p)  # cascades snapshots, alerts, reviews, offers, links
        session.commit()
        return len(products)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def create_collection(name: str) -> bool:
    session = get_session()
    try:
        if session.query(Collection).filter_by(name=name).first():
            return False
        session.add(Collection(name=name))
        session.commit()
        return True
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def delete_collection(collection_id: int) -> None:
    session = get_session()
    try:
        collection = session.query(Collection).filter_by(id=collection_id).first()
        if collection:
            session.delete(collection)
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def add_products_to_collection(product_db_ids: list[int], collection_id: int) -> int:
    session = get_session()
    try:
        collection = session.query(Collection).filter_by(id=collection_id).first()
        if not collection:
            return 0
        existing = {p.id for p in collection.products}
        added = 0
        for p in session.query(Product).filter(Product.id.in_(product_db_ids)).all():
            if p.id not in existing:
                collection.products.append(p)
                added += 1
        session.commit()
        return added
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def remove_products_from_collection(product_db_ids: list[int], collection_id: int) -> None:
    session = get_session()
    try:
        collection = session.query(Collection).filter_by(id=collection_id).first()
        if collection:
            collection.products = [p for p in collection.products if p.id not in set(product_db_ids)]
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def dismiss_alert(alert_id: int) -> None:
    session = get_session()
    try:
        alert = session.query(PriceAlert).filter_by(id=alert_id).first()
        if alert:
            alert.dismissed = True
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def delete_alert(alert_id: int) -> None:
    session = get_session()
    try:
        session.query(PriceAlert).filter_by(id=alert_id).delete()
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# --- Renderers ---


def render_product_table(df: pd.DataFrame, key: str, selectable: bool = False) -> list[int]:
    """Renders the product table; returns selected db_ids when selectable."""
    display = df.reset_index(drop=True)
    event = st.dataframe(
        display.drop(columns=["db_id"]),
        use_container_width=True,
        hide_index=True,
        key=key,
        on_select="rerun" if selectable else "ignore",
        selection_mode="multi-row",
        column_config={
            "Image": st.column_config.ImageColumn("Image", width="small"),
            "Price (Toman)": st.column_config.NumberColumn("Price (Toman)", format="localized"),
            "Discount %": st.column_config.NumberColumn("Discount %", format="%.0f%%"),
            "Link": st.column_config.LinkColumn("Product page", display_text="Open"),
            "Updated": st.column_config.DatetimeColumn("Updated", format="MM-DD HH:mm"),
        },
    )
    if selectable and event is not None:
        return [int(display.iloc[i]["db_id"]) for i in event.selection.rows]
    return []


def render_price_chart(df: pd.DataFrame) -> None:
    chart_df = df.dropna(subset=["Price (Toman)"]).copy()
    chart_df["Date"] = pd.to_datetime(chart_df["Date"])
    st.line_chart(chart_df.set_index("Date")["Price (Toman)"])
    st.dataframe(df, use_container_width=True, hide_index=True)


def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    # utf-8-sig so Persian text opens correctly in Excel
    return df.to_csv(index=False).encode("utf-8-sig")
