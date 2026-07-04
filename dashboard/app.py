import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import streamlit as st

from config.settings import SCREENSHOT_DIR, SEARCH_MAX_PAGES
from dashboard.components import (
    df_to_csv_bytes,
    fetch_alerts_df,
    fetch_price_history_df,
    fetch_products_df,
    fetch_reviews,
    render_price_chart,
    render_product_table,
)
from src.database.connection import get_session, init_db
from src.database.models import PriceAlert, SearchQuery

st.set_page_config(page_title="Digikala Intelligence", page_icon="📊", layout="wide")


@st.cache_resource
def _init_db_once():
    init_db()
    return True


_init_db_once()

st.title("📊 Digikala Market Intelligence")


@st.cache_data(ttl=20)
def load_products():
    return fetch_products_df()


@st.cache_data(ttl=20)
def load_price_history(product_db_id: int):
    return fetch_price_history_df(product_db_id)


@st.cache_data(ttl=20)
def load_alerts():
    return fetch_alerts_df()


@st.cache_data(ttl=20)
def load_recent_queries():
    session = get_session()
    try:
        queries = session.query(SearchQuery).order_by(SearchQuery.created_at.desc()).limit(20).all()
        return [
            {
                "Keyword": q.keyword,
                "Status": q.status,
                "Created": q.created_at.strftime("%Y-%m-%d %H:%M") if q.created_at else "",
            }
            for q in queries
        ]
    finally:
        session.close()


# --- Sidebar: submit a scrape job ---
st.sidebar.header("Scrape")
keyword = st.sidebar.text_input("Search keyword or product URL")
max_pages = st.sidebar.number_input(
    "Search pages to scrape", min_value=1, max_value=SEARCH_MAX_PAGES, value=1
)
if st.sidebar.button("Submit", type="primary"):
    if keyword.strip():
        session = get_session()
        query = SearchQuery(keyword=keyword.strip(), status="pending")
        session.add(query)
        session.commit()
        query_id = query.id
        session.close()
        from src.queue.tasks import search_keyword_task

        search_keyword_task.delay(keyword.strip(), query_id, int(max_pages))
        st.sidebar.success(f"Queued: {keyword.strip()[:40]}")
        st.cache_data.clear()
    else:
        st.sidebar.error("Enter a keyword or product URL first.")
st.sidebar.caption("Results appear within ~1 min. Data refreshes every 20 s.")

# --- Triggered alert banner ---
alerts_df = load_alerts()
if not alerts_df.empty:
    triggered = alerts_df[alerts_df["Status"] == "🔔 Triggered"]
    if not triggered.empty:
        names = ", ".join(str(t)[:40] for t in triggered["Product"].head(3))
        st.warning(f"🔔 {len(triggered)} price alert(s) triggered: {names}")

tab_products, tab_history, tab_alerts, tab_searches = st.tabs(
    ["🛒 Products", "📈 Price History", "🔔 Alerts", "🔍 Recent Searches"]
)

# --- Products tab ---
with tab_products:
    df = load_products()
    if df.empty:
        st.info("No products yet. Submit a search keyword to start.")
    else:
        f1, f2, f3, f4 = st.columns(4)
        min_price = f1.number_input("Min price (Toman)", min_value=0, value=0, step=1_000_000)
        max_price = f2.number_input(
            "Max price (Toman)", min_value=0, value=0, step=1_000_000, help="0 = no limit"
        )
        sellers = ["All"] + sorted({s for s in df["Seller"] if s})
        seller = f3.selectbox("Seller", sellers)
        in_stock = f4.checkbox("In stock only", value=False)

        filtered = df.copy()
        if min_price:
            filtered = filtered[filtered["Price (Toman)"].fillna(0) >= min_price]
        if max_price:
            filtered = filtered[filtered["Price (Toman)"].fillna(0) <= max_price]
        if seller != "All":
            filtered = filtered[filtered["Seller"] == seller]
        if in_stock:
            filtered = filtered[filtered["Available"]]

        st.caption(f"{len(filtered)} of {len(df)} products")
        render_product_table(filtered)
        st.download_button(
            "⬇️ Download CSV",
            data=df_to_csv_bytes(filtered.drop(columns=["db_id"])),
            file_name="digikala_products.csv",
            mime="text/csv",
        )

# --- Price History tab ---
with tab_history:
    df = load_products()
    if df.empty:
        st.info("No products yet.")
    else:
        options = {
            f"{row['Title (FA)'] or row['Title (EN)']} (dkp)": row["db_id"] for _, row in df.iterrows()
        }
        selected = st.selectbox("Product", options=list(options.keys()))
        if selected:
            pid = options[selected]
            row = df[df["db_id"] == pid].iloc[0]

            col_img, col_info = st.columns([1, 3])
            with col_img:
                if row["Image"]:
                    st.image(row["Image"], width=180)
            with col_info:
                st.markdown(f"**{row['Title (FA)']}**")
                st.markdown(f"[Open product page ↗]({row['Link']})")
                if pd.notna(row["Price (Toman)"]):
                    st.metric("Latest price", f"{int(row['Price (Toman)']):,} Toman")

            history = load_price_history(pid)
            if history.empty:
                st.info("No price history yet.")
            else:
                render_price_chart(history)
                st.download_button(
                    "⬇️ Download price history CSV",
                    data=df_to_csv_bytes(history),
                    file_name=f"price_history_{pid}.csv",
                    mime="text/csv",
                )

            st.divider()
            st.subheader("Browser automation (Playwright)")
            b1, b2 = st.columns(2)
            if b1.button("📸 Capture live screenshot"):
                from src.queue.tasks import capture_screenshot_task

                capture_screenshot_task.delay(pid)
                st.toast("Screenshot task queued — refresh in ~20 s")
            if b2.button("💬 Fetch reviews"):
                from src.queue.tasks import scrape_reviews_task

                scrape_reviews_task.delay(pid)
                st.toast("Review task queued — refresh in ~30 s")

            digikala_id = row["Link"].rstrip("/").split("dkp-")[-1]
            shot = Path(SCREENSHOT_DIR) / f"dkp_{digikala_id}.png"
            if shot.exists():
                with st.expander("📸 Latest captured screenshot", expanded=False):
                    st.image(str(shot))

            reviews = fetch_reviews(pid)
            if reviews:
                st.subheader(f"💬 Reviews ({len(reviews)})")
                for r in reviews:
                    stars = f"{'⭐' * int(r['rating'])} " if r.get("rating") else ""
                    header = " — ".join(x for x in [r.get("reviewer"), r.get("title")] if x)
                    header_md = f"**{header}**  \n" if header else ""
                    st.markdown(f"> {stars}{header_md}{r['body']}")

# --- Alerts tab ---
with tab_alerts:
    df = load_products()
    if df.empty:
        st.info("Scrape some products first, then set price alerts here.")
    else:
        with st.form("new_alert"):
            st.subheader("Create price alert")
            options = {f"{row['Title (FA)'] or row['Title (EN)']}": row["db_id"] for _, row in df.iterrows()}
            chosen = st.selectbox("Product", options=list(options.keys()))
            target = st.number_input("Notify when price drops to (Toman)", min_value=0, step=100_000)
            if st.form_submit_button("Create alert", type="primary"):
                if target > 0:
                    session = get_session()
                    session.add(PriceAlert(product_id=options[chosen], target_price=int(target)))
                    session.commit()
                    session.close()
                    st.success("Alert created — it triggers on the next scrape at or below the target.")
                    st.cache_data.clear()
                else:
                    st.error("Target price must be greater than 0.")
        alerts = load_alerts()
        if not alerts.empty:
            st.dataframe(alerts, use_container_width=True, hide_index=True)

# --- Recent Searches tab ---
with tab_searches:
    queries = load_recent_queries()
    if queries:
        st.dataframe(pd.DataFrame(queries), use_container_width=True, hide_index=True)
    else:
        st.info("No searches submitted yet.")
