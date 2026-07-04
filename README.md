# 📊 Digikala Market Intelligence

A distributed market-intelligence engine for [Digikala](https://www.digikala.com) (Iran's largest e-commerce platform): it tracks product prices over time, monitors sellers and stock, triggers price-drop alerts, and scrapes reviews — all behind a live Streamlit dashboard.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-browser_automation-2EAD33?logo=playwright&logoColor=white)
![Celery](https://img.shields.io/badge/Celery-distributed_tasks-37814A?logo=celery&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-broker-DC382D?logo=redis&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-FF4B4B?logo=streamlit&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

![Products dashboard](docs/screenshots/dashboard_products.png)

## Features

- 🔍 **Keyword & URL scraping** — submit a search keyword (Persian supported) or paste a product URL; results stream in asynchronously via Celery workers with **live progress bars** (no manual refresh)
- 📄 **Multi-page search** — scrape up to 5 result pages per query; every search keeps **its own result set**, browsable separately
- 🗂️ **Collections** — organize products into custom folders; add/remove via row selection, delete products (with full history) in one click
- 📈 **Historical price tracking** — every scrape stores a price snapshot; Celery Beat re-scrapes all tracked products on a schedule (default: every 6 h) so charts fill up on their own
- 🏪 **Multi-seller offers** — all distributors selling a product, with price, discount, warranty, and seller rating, cheapest first
- 🔔 **Price-drop alerts** — set a target price per product; a dismissable banner flags it the moment a scrape lands at or below the target
- 🛒 **Rich product data** — Persian + English titles, category, product image, current/original price (Toman), discount %, buy-box seller, stock status
- 🖼️ **Local image cache** — product images are downloaded server-side and served from disk, so they display even when the CDN is unreachable from the browser (VPN-friendly)
- 💬 **Review scraping** (Playwright) — extracts customer reviews from the rendered product page, with an API fallback so the feature always works
- 📸 **Live page screenshots** (Playwright) — capture the product page on demand, straight from the dashboard
- ⬇️ **CSV export** — download product tables and price histories (UTF-8 BOM, Excel-safe Persian text)
- 🧹 **Persian text normalization** — Arabic → Persian character mapping, Farsi digit conversion

| Price history & alerts | Alert management |
|---|---|
| ![Price history](docs/screenshots/dashboard_history.png) | ![Alerts](docs/screenshots/dashboard_alerts.png) |

## Architecture

```mermaid
flowchart LR
    U([User]) --> D[Streamlit Dashboard]
    D -- queue job --> R[(Redis)]
    B[Celery Beat<br/>scheduler] -- every 6h --> R
    R --> W[Celery Worker]
    W --> E[API Engine<br/>httpx + tenacity]
    W --> P[Playwright<br/>Chromium]
    E -- prices, sellers, stock --> DB[(PostgreSQL)]
    P -- reviews, screenshots --> DB
    DB --> D
```

**Two scraping strategies, used deliberately:**

1. **JSON API engine** (`src/core/engine.py`) — product prices, search results, and metadata come from Digikala's public JSON endpoints via `httpx` with exponential-backoff retries. Fast (~1 s/product), immune to DOM layout changes, and returns exact search results.
2. **Browser automation** (`src/core/browser.py`) — Playwright drives headless Chromium for what an API can't give you: rendered-page screenshots and lazy-loaded customer reviews (scroll-triggered DOM extraction with an API fallback).

Prices are converted from Rials to **Tomans** once at extraction time and stored consistently.

## Quick start (Docker — one command)

```bash
docker compose up -d
```

That's it: PostgreSQL, Redis, the Celery worker, the Beat scheduler, and the dashboard all start together. Open **http://localhost:8501**, type a keyword (e.g. `گوشی شیائومی`), and products appear within a minute.

## Manual setup (Windows / local dev)

```powershell
# 1. Install dependencies
pip install -r requirements.txt
playwright install chromium

# 2. Start databases only
docker compose up -d postgres redis

# 3. Start the worker (solo pool is required on Windows)
celery -A src.queue.tasks worker --loglevel=info --pool=solo

# 4. (optional) Start the scheduler for automatic re-scraping
celery -A src.queue.tasks beat --loglevel=info

# 5. Launch the dashboard
streamlit run dashboard/app.py
```

Database tables are created automatically on first start.

## Configuration

Copy `.env.example` to `.env` and adjust as needed:

| Variable | Default | Description |
|---|---|---|
| `POSTGRES_DSN` | `postgresql://digikala:digikala@localhost:15432/digikala_intel` | Database connection |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker/backend |
| `SEARCH_MAX_PAGES` | `5` | Max search pages per query |
| `RESCRAPE_INTERVAL_HOURS` | `6` | Automatic re-scrape interval |
| `PLAYWRIGHT_HEADLESS` | `true` | Set `false` to watch the browser work |
| `SCREENSHOT_DIR` | `data/screenshots` | Where captured pages are saved |

## Project structure

```
digikala_intelligence/
├── config/settings.py        # Environment-driven configuration
├── src/
│   ├── core/
│   │   ├── engine.py         # JSON API scraper (httpx + tenacity retries)
│   │   ├── browser.py        # Playwright automation (screenshots, reviews)
│   │   └── parser.py         # Persian text normalization
│   ├── queue/
│   │   ├── broker.py         # Celery app + Beat schedule
│   │   └── tasks.py          # Scrape / rescrape / review / alert tasks
│   ├── database/
│   │   ├── models.py         # Products, snapshots, alerts, reviews (SQLAlchemy)
│   │   └── connection.py     # Engine + session factory
│   └── utils/logger.py       # Structured JSON logging (structlog)
├── dashboard/
│   ├── app.py                # Streamlit UI (tabs, filters, forms)
│   └── components.py         # Data loaders + table/chart renderers
├── docker-compose.yml        # postgres, redis, worker, beat, dashboard
└── Dockerfile
```

## Disclaimer

Educational / portfolio project. It uses Digikala's publicly accessible endpoints with polite request delays and no authentication bypass. Respect the site's terms of service if you deploy it.

## License

[MIT](LICENSE)
