"""Celery application (broker=Redis, result backend=Redis)."""

from celery import Celery

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "meeting_intelligence",
    broker=settings.broker_url,
    backend=settings.result_backend,
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_queue="default",
    task_routes={"app.workers.tasks.*": {"queue": "default"}},
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
)
