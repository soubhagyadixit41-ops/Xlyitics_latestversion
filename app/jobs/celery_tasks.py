"""Celery tasks for durable dataset profiling."""

import logging
import uuid
from datetime import datetime, timezone

from celery.exceptions import MaxRetriesExceededError
from sqlalchemy import select

from app.core.celery_app import celery_app
from app.core.config import get_settings
from app.db.models.dataset_profile import DatasetProfile
from app.db.models.job import Job
from app.db.session import get_session_factory
from app.jobs.base import JobStatus
from app.jobs.tasks import run_dataset_profile_job

logger = logging.getLogger("xlytics.jobs.celery_tasks")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _claim_job(job_id: str, user_id: str) -> bool:
    factory = get_session_factory(get_settings())
    with factory() as db:
        job = db.execute(select(Job).where(Job.id == uuid.UUID(job_id)).with_for_update()).scalar_one_or_none()
        if job is None or str(job.user_id) != user_id or job.status == JobStatus.COMPLETED.value:
            return False
        job.status = JobStatus.PROCESSING.value
        job.attempts += 1
        job.started_at = _utc_now()
        job.error = None
        db.commit()
        return True


def _mark_completed(job_id: str, dataset_id: str) -> None:
    with get_session_factory()() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None:
            return
        job.status = JobStatus.COMPLETED.value
        job.error = None
        job.result_reference = f"dataset_profile:{dataset_id}"
        job.completed_at = _utc_now()
        db.commit()


def _mark_failed(job_id: str, message: str = "Dataset profiling job failed.") -> None:
    with get_session_factory()() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None:
            return
        job.status = JobStatus.FAILED.value
        job.error = message
        job.completed_at = _utc_now()
        db.commit()


@celery_app.task(bind=True, name="xlytics.profile_dataset", acks_late=True,
                 reject_on_worker_lost=True, track_started=True)
def profile_dataset_task(self, job_id: str, dataset_id: str, user_id: str) -> dict:
    settings = get_settings()
    if not _claim_job(job_id, user_id):
        return {"job_id": job_id, "dataset_id": dataset_id, "status": "completed"}
    try:
        run_dataset_profile_job(dataset_id, user_id, settings)
    except Exception as exc:
        retries_used = int(getattr(self.request, "retries", 0))
        if retries_used < settings.CELERY_TASK_MAX_RETRIES - 1:
            countdown = min(2 ** retries_used * 10, 300)
            logger.warning("Dataset profile task will retry: job_id=%s attempt=%d error=%s",
                           job_id, retries_used + 1, exc.__class__.__name__)
            try:
                raise self.retry(exc=exc, countdown=countdown,
                                 max_retries=settings.CELERY_TASK_MAX_RETRIES)
            except MaxRetriesExceededError:
                _mark_failed(job_id)
                raise
        _mark_failed(job_id)
        logger.error("Dataset profile task exhausted retries: job_id=%s", job_id)
        raise
    _mark_completed(job_id, dataset_id)
    return {"job_id": job_id, "dataset_id": dataset_id, "status": "completed"}
