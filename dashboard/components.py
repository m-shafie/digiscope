import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import streamlit as st
from sqlalchemy import func

from src.database.connection import get_session
from src.database.models import PriceAlert, PriceSnapshot, Product, Review


def fetch_products_df(limit: int = 200) -> pd.DataFrame:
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
        rows = (
            session.query(Product, PriceSnapshot)
            .outerjoin(latest, latest.c.product_id == Product.id)
            .outerjoin(
                PriceSnapshot,
                (PriceSnapshot.product_id == Product.id) & (PriceSnapshot.scraped_at == latest.c.max_at),
            )
            .order_by(Product.last_updated.desc())
            .limit(limit)
            .all()
        )
        records = []
        for product, snapshot in rows:
            records.append(
                {
                    "db_id": product.id,
                    "Image": product.image_url,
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
                    "Product": p.title_fa or p.digikala_id,
                    "Target (Toman)": a.target_price,
                    "Status": "🔔 Triggered" if a.triggered_at else ("Active" if a.is_active else "Inactive"),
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


def render_product_table(df: pd.DataFrame) -> None:
    st.dataframe(
        df.drop(columns=["db_id"]),
        use_container_width=True,
        hide_index=True,
        column_config={
            "Image": st.column_config.ImageColumn("Image", width="small"),
            "Price (Toman)": st.column_config.NumberColumn("Price (Toman)", format="localized"),
            "Discount %": st.column_config.NumberColumn("Discount %", format="%.0f%%"),
            "Link": st.column_config.LinkColumn("Product page", display_text="Open ↗"),
            "Updated": st.column_config.DatetimeColumn("Updated", format="MM-DD HH:mm"),
        },
    )


def render_price_chart(df: pd.DataFrame) -> None:
    chart_df = df.dropna(subset=["Price (Toman)"]).copy()
    chart_df["Date"] = pd.to_datetime(chart_df["Date"])
    st.line_chart(chart_df.set_index("Date")["Price (Toman)"])
    st.dataframe(df, use_container_width=True, hide_index=True)


def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    # utf-8-sig so Persian text opens correctly in Excel
    return df.to_csv(index=False).encode("utf-8-sig")
