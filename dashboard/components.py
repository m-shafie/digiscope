import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
import pandas as pd
from src.database.connection import get_session
from src.database.models import PriceSnapshot


def render_price_chart(snapshots: list) -> None:
    records = [
        {
            "date": s.scraped_at.strftime("%Y-%m-%d %H:%M") if s.scraped_at else "",
            "Price (Toman)": s.discounted_price or s.price or 0,
            "seller": s.seller or "unknown",
        }
        for s in snapshots
    ]
    df = pd.DataFrame(records)
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date")
        st.line_chart(df.set_index("date")["Price (Toman)"])
        st.dataframe(df, use_container_width=True)


def render_product_table(products: list) -> None:
    rows = []
    session = get_session()
    for p in products:
        latest = (
            session.query(PriceSnapshot)
            .filter_by(product_id=p.id)
            .order_by(PriceSnapshot.scraped_at.desc())
            .first()
        )
        rows.append(
            {
                "ID": p.digikala_id,
                "Title (FA)": p.title_fa or "",
                "Title (EN)": p.title_en or "",
                "Price (Toman)": f"{latest.discounted_price or latest.price or 0:,}" if latest else "N/A",
                "Discount %": latest.discount_percent if latest else None,
                "Seller": latest.seller if latest else "",
                "Available": latest.is_available if latest else None,
                "Updated": p.last_updated.strftime("%m-%d %H:%M") if p.last_updated else "",
            }
        )
    session.close()
    st.dataframe(pd.DataFrame(rows), use_container_width=True)
