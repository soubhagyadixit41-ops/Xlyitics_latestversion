"""Celery application configuration for independent worker processes."""

import ssl

from celery import Celery

from app.core.config import get_settings

settings = get_settings()
broker_url = settings.celery_broker_url or "memory://"
result_backend = settings.celery_result_backend_url or "cache+memory://"

celery_app = Celery(
    "xlytics",
    broker=broker_url,
    backend=result_backend,
    include=["app.jobs.celery_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=settings.CELERY_TASK_TIME_LIMIT_SECONDS,
    task_soft_time_limit=settings.CELERY_TASK_SOFT_TIME_LIMIT_SECONDS,
    result_expires=settings.CELERY_RESULT_EXPIRES_SECONDS,
    task_default_queue="profiling",
    task_default_exchange="xlytics",
    task_default_routing_key="profiling",
    task_routes={"xlytics.profile_dataset": {"queue": "profiling"}},
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "socket_timeout": settings.REDIS_SOCKET_TIMEOUT,
        "socket_connect_timeout": settings.REDIS_CONNECT_TIMEOUT,
        "retry_policy": {"max_retries": 1, "interval_start": 0, "interval_step": 0, "interval_max": 0},
    },
    redis_backend_transport_options={
        "socket_timeout": settings.REDIS_SOCKET_TIMEOUT,
        "socket_connect_timeout": settings.REDIS_CONNECT_TIMEOUT,
        "retry_policy": {"max_retries": 1, "interval_start": 0, "interval_step": 0, "interval_max": 0},
    },
    result_backend_transport_options={
        "retry_policy": {"max_retries": 1, "interval_start": 0, "interval_step": 0, "interval_max": 0},
    },
)

if settings.celery_broker_url.lower().startswith("rediss://"):
    _tls_options = {
        "ssl_cert_reqs": ssl.CERT_REQUIRED,
        "ssl_check_hostname": True,
    }
    celery_app.conf.broker_use_ssl = _tls_options
    if settings.celery_result_backend_url.lower().startswith("rediss://"):
        celery_app.conf.redis_backend_use_ssl = _tls_options

# Import the task module so CLI checks and worker startup both see the task
# immediately, while keeping the task implementation in its own module.
import app.jobs.celery_tasks  # noqa: E402,F401
