import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
import pandas as pd
from src.database.connection import get_session
from src.database.models import Product, PriceSnapshot, SearchQuery
from src.utils.logger import logger
from dashboard.components import render_price_chart, render_product_table

st.set_page_config(page_title="Digikala Intelligence", layout="wide")
st.title("Distributed Market Intelligence Engine")


@st.cache_data(ttl=30)
def load_products():
    session = get_session()
    products = session.query(Product).order_by(Product.last_updated.desc()).limit(100).all()
    session.close()
    return products


@st.cache_data(ttl=30)
def load_price_history(product_id: int):
    session = get_session()
    snapshots = (
        session.query(PriceSnapshot)
        .filter_by(product_id=product_id)
        .order_by(PriceSnapshot.scraped_at.asc())
        .all()
    )
    session.close()
    return snapshots


@st.cache_data(ttl=30)
def load_recent_queries():
    session = get_session()
    queries = session.query(SearchQuery).order_by(SearchQuery.created_at.desc()).limit(20).all()
    session.close()
    return queries


st.sidebar.header("Search")
keyword = st.sidebar.text_input("Search keyword or product URL")
if st.sidebar.button("Submit"):
    session = get_session()
    query = SearchQuery(keyword=keyword, status="pending")
    session.add(query)
    session.commit()
    query_id = query.id
    session.close()
    from src.queue.tasks import search_keyword_task
    search_keyword_task.delay(keyword, query_id)
    st.sidebar.success(f"Queued: {keyword}")
    st.cache_data.clear()

tab1, tab2, tab3 = st.tabs(["Products", "Price History", "Recent Searches"])

with tab1:
    products = load_products()
    if products:
        render_product_table(products)
    else:
        st.info("No products yet. Submit a search keyword to start.")

with tab2:
    st.subheader("Select a product to view price history")
    all_products = load_products()
    product_options = {
        f"{p.title_fa or p.title_en or p.digikala_id} (id={p.id})": p.id
        for p in all_products
    }
    selected = st.selectbox("Product", options=list(product_options.keys()))
    if selected:
        pid = product_options[selected]
        snapshots = load_price_history(pid)
        if snapshots:
            render_price_chart(snapshots)
        else:
            st.info("No price history yet.")

with tab3:
    queries = load_recent_queries()
    if queries:
        data = [
            {"Keyword": q.keyword, "Status": q.status, "Created": q.created_at.strftime("%Y-%m-%d %H:%M")}
            for q in queries
        ]
        st.dataframe(pd.DataFrame(data), use_container_width=True)
    else:
        st.info("No searches submitted yet.")
