from celery import Celery

from config.settings import CELERY_BROKER_URL, CELERY_RESULT_BACKEND, RESCRAPE_INTERVAL_HOURS

celery_app = Celery(
    "digikala_worker",
    broker=CELERY_BROKER_URL,
    backend=CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)

celery_app.conf.beat_schedule = {
    "rescrape-all-products": {
        "task": "src.queue.tasks.rescrape_all_products_task",
        "schedule": RESCRAPE_INTERVAL_HOURS * 3600,
    },
}
