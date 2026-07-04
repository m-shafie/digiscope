import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import streamlit as st

from config.settings import SCREENSHOT_DIR, SEARCH_MAX_PAGES
from dashboard.components import (
    add_products_to_collection,
    create_collection,
    delete_alert,
    delete_collection,
    delete_products,
    df_to_csv_bytes,
    dismiss_alert,
    fetch_active_jobs,
    fetch_alerts_df,
    fetch_collections,
    fetch_offers_df,
    fetch_price_history_df,
    fetch_products_df,
    fetch_recent_queries,
    fetch_reviews,
    remove_products_from_collection,
    render_price_chart,
    render_product_table,
)
from src.database.connection import get_session, init_db
from src.database.models import PriceAlert, SearchQuery

st.set_page_config(page_title="Digikala Intelligence", page_icon=":material/monitoring:", layout="wide")


@st.cache_resource
def _init_db_once():
    init_db()
    return True


_init_db_once()

st.title(":material/monitoring: Digikala Market Intelligence")


@st.cache_data(ttl=20)
def load_products(query_id=None, collection_id=None):
    return fetch_products_df(query_id=query_id, collection_id=collection_id)


@st.cache_data(ttl=20)
def load_price_history(product_db_id: int):
    return fetch_price_history_df(product_db_id)


@st.cache_data(ttl=20)
def load_offers(product_db_id: int):
    return fetch_offers_df(product_db_id)


@st.cache_data(ttl=20)
def load_alerts():
    return fetch_alerts_df()


@st.cache_data(ttl=20)
def load_recent_queries():
    return fetch_recent_queries()


# --- Sidebar: submit a scrape job ---
st.sidebar.header("Scrape")
keyword = st.sidebar.text_input("Search keyword or product URL")
max_pages = st.sidebar.number_input(
    "Search pages to scrape", min_value=1, max_value=SEARCH_MAX_PAGES, value=1
)
if st.sidebar.button("Submit", type="primary", icon=":material/search:"):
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


# --- Live job status (auto-refreshing) ---
@st.fragment(run_every="4s")
def job_status_panel():
    jobs = fetch_active_jobs()
    if jobs:
        st.session_state["jobs_were_running"] = True
        for job in jobs:
            if job["status"] == "pending":
                st.progress(0.0, text=f":material/hourglass_top: Searching «{job['keyword'][:50]}»…")
            else:
                total = job["total"] or 1
                done = min(job["done"], total)
                st.progress(
                    done / total,
                    text=f":material/sync: Scraping «{job['keyword'][:50]}» — {done}/{total} products",
                )
    elif st.session_state.pop("jobs_were_running", False):
        st.cache_data.clear()
        st.rerun(scope="app")


job_status_panel()

# --- Triggered alert banner (dismissable) ---
alerts_df = load_alerts()
if not alerts_df.empty:
    triggered = alerts_df[(alerts_df["Status"] == "Triggered") & (~alerts_df["Dismissed"])]
    for _, alert in triggered.iterrows():
        c_msg, c_btn = st.columns([6, 1])
        c_msg.warning(
            f"Price alert: **{str(alert['Product'])[:60]}** reached {alert['Target (Toman)']:,} Toman",
            icon=":material/notifications_active:",
        )
        if c_btn.button("Dismiss", key=f"dismiss_{alert['alert_id']}", icon=":material/close:"):
            dismiss_alert(int(alert["alert_id"]))
            st.cache_data.clear()
            st.rerun()

tab_products, tab_searches, tab_collections, tab_history, tab_alerts = st.tabs(
    [
        ":material/shopping_cart: Products",
        ":material/search: Searches",
        ":material/folder: Collections",
        ":material/show_chart: Price History",
        ":material/notifications: Alerts",
    ]
)


def product_actions(selected_ids: list[int], context: str) -> None:
    """Remove / add-to-collection controls shown under a selectable product table."""
    if not selected_ids:
        st.caption("Select rows (checkboxes on the left) to remove products or add them to a collection.")
        return
    c1, c2, c3 = st.columns([1.2, 1.5, 3])
    if c1.button(
        f"Remove {len(selected_ids)} product(s)",
        key=f"rm_{context}",
        icon=":material/delete:",
        type="secondary",
    ):
        deleted = delete_products(selected_ids)
        st.toast(f"Removed {deleted} product(s) and their history")
        st.cache_data.clear()
        st.rerun()
    collections = fetch_collections()
    if collections:
        names = {c["name"]: c["id"] for c in collections}
        target = c2.selectbox(
            "Collection", list(names.keys()), key=f"col_sel_{context}", label_visibility="collapsed"
        )
        if c3.button("Add to collection", key=f"add_{context}", icon=":material/create_new_folder:"):
            added = add_products_to_collection(selected_ids, names[target])
            st.toast(f"Added {added} product(s) to “{target}”")
            st.cache_data.clear()
            st.rerun()
    else:
        c2.caption("Create a collection in the Collections tab to organize products.")


# --- Products tab ---
with tab_products:
    df = load_products()
    if df.empty:
        st.info("No products yet. Submit a search keyword to start.", icon=":material/info:")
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
        selected = render_product_table(filtered, key="products_table", selectable=True)
        product_actions(selected, "products")
        st.download_button(
            "Download CSV",
            data=df_to_csv_bytes(filtered.drop(columns=["db_id", "Image"])),
            file_name="digikala_products.csv",
            mime="text/csv",
            icon=":material/download:",
        )

# --- Searches tab (each search = its own result set) ---
with tab_searches:
    queries = load_recent_queries()
    if not queries:
        st.info("No searches submitted yet.", icon=":material/info:")
    else:
        labels = {f"{q['Keyword'][:60]}  ·  {q['Created']}  ·  {q['Status']}": q["id"] for q in queries}
        chosen = st.selectbox("Pick a search to see its results", list(labels.keys()))
        if chosen:
            qdf = load_products(query_id=labels[chosen])
            if qdf.empty:
                st.info("No results linked to this search (yet).", icon=":material/hourglass_top:")
            else:
                st.caption(f"{len(qdf)} products from this search")
                selected = render_product_table(qdf, key=f"search_table_{labels[chosen]}", selectable=True)
                product_actions(selected, f"search_{labels[chosen]}")
                st.download_button(
                    "Download CSV",
                    data=df_to_csv_bytes(qdf.drop(columns=["db_id", "Image"])),
                    file_name="digikala_search_results.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    key=f"dl_search_{labels[chosen]}",
                )
        with st.expander("All searches"):
            st.dataframe(
                pd.DataFrame(queries).drop(columns=["id"]),
                use_container_width=True,
                hide_index=True,
            )

# --- Collections tab ---
with tab_collections:
    c_new, c_btn = st.columns([3, 1])
    new_name = c_new.text_input(
        "New collection name", label_visibility="collapsed", placeholder="New collection name…"
    )
    if c_btn.button("Create", icon=":material/create_new_folder:"):
        if new_name.strip():
            if create_collection(new_name.strip()):
                st.toast(f"Collection “{new_name.strip()}” created")
                st.rerun()
            else:
                st.error("A collection with that name already exists.")
        else:
            st.error("Enter a name first.")

    collections = fetch_collections()
    if not collections:
        st.info(
            "No collections yet. Create one above, then add products from any table.",
            icon=":material/folder_open:",
        )
    else:
        names = {f"{c['name']} ({c['count']})": c["id"] for c in collections}
        chosen = st.selectbox("Collection", list(names.keys()))
        if chosen:
            cid = names[chosen]
            cdf = load_products(collection_id=cid)
            if cdf.empty:
                st.info(
                    "Empty collection — select products in the Products tab and add them here.",
                    icon=":material/info:",
                )
            else:
                selected = render_product_table(cdf, key=f"collection_table_{cid}", selectable=True)
                if selected and st.button(
                    f"Remove {len(selected)} from collection",
                    icon=":material/folder_delete:",
                    key=f"rm_from_col_{cid}",
                ):
                    remove_products_from_collection(selected, cid)
                    st.cache_data.clear()
                    st.rerun()
            if st.button("Delete this collection", icon=":material/delete_forever:", key=f"del_col_{cid}"):
                delete_collection(cid)
                st.toast("Collection deleted (products are kept)")
                st.cache_data.clear()
                st.rerun()

# --- Price History tab ---
with tab_history:
    df = load_products()
    if df.empty:
        st.info("No products yet.", icon=":material/info:")
    else:
        options = {f"{row['Title (FA)'] or row['Title (EN)']}": row["db_id"] for _, row in df.iterrows()}
        selected_label = st.selectbox("Product", options=list(options.keys()))
        if selected_label:
            pid = options[selected_label]
            row = df[df["db_id"] == pid].iloc[0]

            col_img, col_info = st.columns([1, 3])
            with col_img:
                if row["Image"]:
                    st.image(row["Image"], width=180)
            with col_info:
                st.markdown(f"**{row['Title (FA)']}**")
                st.markdown(f"[Open product page]({row['Link']})")
                if pd.notna(row["Price (Toman)"]):
                    st.metric("Latest price", f"{int(row['Price (Toman)']):,} Toman")

            offers = load_offers(pid)
            if not offers.empty:
                st.subheader(":material/storefront: Sellers & offers")
                st.caption("All distributors currently selling this product, cheapest first.")
                st.dataframe(
                    offers,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Price (Toman)": st.column_config.NumberColumn(format="localized"),
                        "Discount %": st.column_config.NumberColumn(format="%.0f%%"),
                        "Seller rating": st.column_config.NumberColumn(format="%.0f"),
                    },
                )

            history = load_price_history(pid)
            if history.empty:
                st.info("No price history yet.", icon=":material/info:")
            else:
                st.subheader(":material/show_chart: Price history")
                render_price_chart(history)
                st.download_button(
                    "Download price history CSV",
                    data=df_to_csv_bytes(history),
                    file_name=f"price_history_{pid}.csv",
                    mime="text/csv",
                    icon=":material/download:",
                )

            st.divider()
            st.subheader(":material/smart_toy: Browser automation (Playwright)")
            b1, b2 = st.columns(2)
            if b1.button("Capture live screenshot", icon=":material/photo_camera:"):
                from src.queue.tasks import capture_screenshot_task

                capture_screenshot_task.delay(pid)
                st.toast("Screenshot task queued — it appears below when ready")
            if b2.button("Fetch reviews", icon=":material/reviews:"):
                from src.queue.tasks import scrape_reviews_task

                scrape_reviews_task.delay(pid)
                st.toast("Review task queued — reviews appear below when ready")

            digikala_id = row["Link"].rstrip("/").split("dkp-")[-1]
            shot = Path(SCREENSHOT_DIR) / f"dkp_{digikala_id}.png"
            if shot.exists():
                with st.expander("Latest captured screenshot", expanded=True):
                    st.image(str(shot))

            reviews = fetch_reviews(pid)
            if reviews:
                st.subheader(f":material/reviews: Reviews ({len(reviews)})")
                for r in reviews:
                    stars = ":material/star:" * int(r["rating"]) if r.get("rating") else ""
                    header = " — ".join(x for x in [r.get("reviewer"), r.get("title")] if x)
                    header_md = f"**{header}**  \n" if header else ""
                    st.markdown(f"> {stars}{' ' if stars else ''}{header_md}{r['body']}")

# --- Alerts tab ---
with tab_alerts:
    df = load_products()
    if df.empty:
        st.info("Scrape some products first, then set price alerts here.", icon=":material/info:")
    else:
        with st.form("new_alert"):
            st.subheader(":material/add_alert: Create price alert")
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
            st.subheader("All alerts")
            for _, a in alerts.iterrows():
                c_info, c_dismiss, c_del = st.columns([5, 1, 1])
                status = a["Status"] + (" (dismissed)" if a["Dismissed"] else "")
                c_info.markdown(
                    f"**{str(a['Product'])[:60]}** — target {a['Target (Toman)']:,} Toman · {status}"
                )
                if a["Status"] == "Triggered" and not a["Dismissed"]:
                    if c_dismiss.button(
                        "Dismiss", key=f"tab_dismiss_{a['alert_id']}", icon=":material/close:"
                    ):
                        dismiss_alert(int(a["alert_id"]))
                        st.cache_data.clear()
                        st.rerun()
                if c_del.button("Delete", key=f"tab_del_{a['alert_id']}", icon=":material/delete:"):
                    delete_alert(int(a["alert_id"]))
                    st.cache_data.clear()
                    st.rerun()
