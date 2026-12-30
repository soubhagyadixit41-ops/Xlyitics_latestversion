"""Durable PostgreSQL job queue backed by Celery."""

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from celery.exceptions import CeleryError
from fastapi import BackgroundTasks
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AuthorizationError, DatasetNotFoundError, DatabaseOperationError
from app.db.models.dataset_profile import DatasetProfile
from app.db.models.job import Job
from app.db.session import get_session_factory
from app.jobs.base import JobRecord, JobStatus
from app.jobs.tasks import run_dataset_profile_job

logger = logging.getLogger("xlytics.jobs.queue")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _record(job: Job) -> JobRecord:
    return JobRecord(
        job_id=str(job.id), task_name=job.task_name, dataset_id=str(job.dataset_id),
        user_id=str(job.user_id), status=job.status, attempts=job.attempts,
        max_retries=job.max_retries, execution_mode=job.execution_mode,
        celery_task_id=job.celery_task_id,
        result_reference=job.result_reference, started_at=_iso(job.started_at),
        completed_at=_iso(job.completed_at), created_at=_iso(job.created_at) or "",
        updated_at=_iso(job.updated_at) or "", error=job.error,
        metadata_json=job.metadata_json,
    )


class JobQueueService:
    """Create and inspect owner-scoped jobs persisted in PostgreSQL."""

    def __init__(self, settings: Settings, db: Session):
        self.settings = settings
        self.db = db

    def _load(self, job_id: str, user_id: str) -> Job:
        try:
            parsed_id = uuid.UUID(job_id)
        except ValueError as exc:
            raise DatasetNotFoundError("Job not found.") from exc
        job = self.db.get(Job, parsed_id)
        if job is None:
            raise DatasetNotFoundError("Job not found.")
        if str(job.user_id) != user_id:
            raise AuthorizationError("You do not have permission to view this job.")
        return job

    def get_job(self, job_id: str, user_id: str) -> JobRecord:
        return _record(self._load(job_id, user_id))

    def list_user_jobs(self, user_id: str) -> list[JobRecord]:
        rows = self.db.scalars(
            select(Job).where(Job.user_id == uuid.UUID(user_id)).order_by(Job.created_at.desc())
        ).all()
        return [_record(job) for job in rows]

    def get_result(self, job_id: str, user_id: str) -> dict[str, Any]:
        job = self._load(job_id, user_id)
        if job.status != JobStatus.COMPLETED.value:
            return {"job_id": str(job.id), "status": job.status, "detail": "The profiling result is not ready yet."}
        profile = self.db.scalar(select(DatasetProfile).where(DatasetProfile.dataset_id == job.dataset_id))
        if profile is None:
            raise DatasetNotFoundError("Profiling result not found.")
        return {
            "job_id": str(job.id), "dataset_id": str(job.dataset_id), "status": job.status,
            "result": {"summary": profile.summary, "quality": profile.data_quality,
                       "charts": profile.charts, "insights": profile.insights},
        }

    def enqueue_profile_job(
        self, dataset_id: str, user_id: str,
        background_tasks: Optional[BackgroundTasks] = None,
    ) -> JobRecord:
        """Create one active job per owner/dataset and dispatch it to Celery."""
        dataset_uuid = uuid.UUID(dataset_id)
        user_uuid = uuid.UUID(user_id)
        active = self.db.scalar(select(Job).where(
            Job.user_id == user_uuid, Job.dataset_id == dataset_uuid,
            Job.status.in_((JobStatus.PENDING.value, JobStatus.PROCESSING.value)),
        ).order_by(Job.created_at.desc()))
        if active is not None:
            return _record(active)

        job = Job(user_id=user_uuid, dataset_id=dataset_uuid,
                  task_name="xlytics.profile_dataset", status=JobStatus.PENDING.value,
                  execution_mode="celery", max_retries=self.settings.CELERY_TASK_MAX_RETRIES)
        self.db.add(job)
        try:
            self.db.commit()
            self.db.refresh(job)
        except IntegrityError:
            self.db.rollback()
            active = self.db.scalar(select(Job).where(
                Job.user_id == user_uuid, Job.dataset_id == dataset_uuid,
                Job.status.in_((JobStatus.PENDING.value, JobStatus.PROCESSING.value)),
            ).order_by(Job.created_at.desc()))
            if active is not None:
                return _record(active)
            raise DatabaseOperationError() from None

        try:
            if not self.settings.celery_broker_url:
                raise CeleryError("Celery broker is not configured.")
            from app.core.celery_app import celery_app
            async_result = celery_app.send_task(
                "xlytics.profile_dataset", args=[str(job.id), dataset_id, user_id], queue="profiling"
            )
            job.celery_task_id = async_result.id
            self.db.commit()
        except (CeleryError, OperationalError, RedisError, OSError, ConnectionError, RuntimeError) as exc:
            self.db.rollback()
            logger.warning("Celery dispatch unavailable; fallback=%s error=%s",
                           self.settings.CELERY_FALLBACK_TO_INLINE, exc.__class__.__name__)
            if not self.settings.CELERY_FALLBACK_TO_INLINE:
                job.status = JobStatus.FAILED.value
                job.error = "Background worker is unavailable."
                job.completed_at = _utc_now()
                self.db.commit()
            elif background_tasks is not None:
                job.execution_mode = "inline"
                self.db.add(job)
                self.db.commit()
                background_tasks.add_task(self.execute_inline, str(job.id), dataset_id, user_id)
            else:
                job.execution_mode = "inline"
                self.db.add(job)
                self.db.commit()
                self.execute_inline(str(job.id), dataset_id, user_id)

        self.db.refresh(job)
        return _record(job)

    def execute_inline(self, job_id: str, dataset_id: str, user_id: str) -> None:
        """Controlled single-process fallback when Celery is unavailable."""
        with get_session_factory(self.settings)() as db:
            job = db.get(Job, uuid.UUID(job_id))
            if job is None or str(job.user_id) != user_id or job.status == JobStatus.COMPLETED.value:
                return
            job.status = JobStatus.PROCESSING.value
            job.attempts += 1
            job.started_at = _utc_now()
            db.commit()
            try:
                run_dataset_profile_job(dataset_id, user_id, self.settings)
                job.status = JobStatus.COMPLETED.value
                job.result_reference = f"dataset_profile:{dataset_id}"
                job.error = None
            except Exception as exc:
                job.status = JobStatus.FAILED.value
                job.error = "Dataset profiling job failed."
                logger.error("Inline profiling failed: job_id=%s error=%s", job_id, exc.__class__.__name__)
            finally:
                job.completed_at = _utc_now()
                db.commit()
