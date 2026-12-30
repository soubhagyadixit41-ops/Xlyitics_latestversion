from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel


class JobStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    QUEUED = "pending"
    RUNNING = "processing"


class JobRecord(BaseModel):
    job_id: str
    task_name: str
    dataset_id: str
    user_id: str
    status: JobStatus
    attempts: int = 0
    max_retries: int = 3
    execution_mode: str = "celery"
    celery_task_id: Optional[str] = None
    result_reference: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    created_at: str
    updated_at: str
    error: Optional[str] = None
    metadata_json: Optional[dict[str, Any]] = None

    model_config = {"from_attributes": True}
