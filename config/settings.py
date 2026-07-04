import os

from dotenv import load_dotenv

load_dotenv()

POSTGRES_DSN: str = os.getenv(
    "POSTGRES_DSN",
    "postgresql://digikala:digikala@localhost:15432/digikala_intel",
)
REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND: str = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)

DIGIKALA_BASE_URL: str = "https://www.digikala.com"
PLAYWRIGHT_HEADLESS: bool = os.getenv("PLAYWRIGHT_HEADLESS", "true").lower() == "true"
PLAYWRIGHT_TIMEOUT_MS: int = int(os.getenv("PLAYWRIGHT_TIMEOUT_MS", "60000"))

SEARCH_MAX_PAGES: int = min(int(os.getenv("SEARCH_MAX_PAGES", "5")), 5)
RESCRAPE_INTERVAL_HOURS: float = float(os.getenv("RESCRAPE_INTERVAL_HOURS", "6"))
SCREENSHOT_DIR: str = os.getenv("SCREENSHOT_DIR", "data/screenshots")
IMAGE_DIR: str = os.getenv("IMAGE_DIR", "data/images")

LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
