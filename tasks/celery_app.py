"""Celery application factory and configuration."""

from celery import Celery
from celery.schedules import crontab

from core.config import settings
from core.logging_config import configure_logging

configure_logging(debug=settings.app_debug, sentry_dsn=settings.sentry_dsn)

app = Celery(
    "recruitment_lead_hunter",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["tasks.scheduled_tasks"],
)

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Europe/Paris",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=3600,
    task_time_limit=7200,
    result_expires=86400,
    worker_max_tasks_per_child=50,
    broker_connection_retry_on_startup=True,
)

app.conf.beat_schedule = {
    "daily-scan": {
        "task": "tasks.scheduled_tasks.run_full_scan",
        "schedule": crontab(
            hour=str(settings.scheduler_hour),
            minute=str(settings.scheduler_minute),
        ),
        "options": {"queue": "default"},
    },
    "health-check": {
        "task": "tasks.scheduled_tasks.run_health_check",
        "schedule": crontab(minute="*/30"),
        "options": {"queue": "default"},
    },
}
