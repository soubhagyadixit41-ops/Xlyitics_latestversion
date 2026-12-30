import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select

from app.core.config import Settings
from app.core.exceptions import AuthorizationError
from app.db.base import Base
from app.db.models.dataset import Dataset
from app.db.models.job import Job
from app.db.models.user import User
from app.db.session import dispose_engines, get_session_factory
from app.jobs.queue import JobQueueService


class TestCeleryJobService(unittest.TestCase):
    def test_durable_idempotent_dispatch_and_owner_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "jobs.db"
            settings = Settings(
                ENVIRONMENT="test",
                DATABASE_URL=f"sqlite:///{db_path}",
                JWT_SECRET_KEY="test-only-job-secret",
                CELERY_FALLBACK_TO_INLINE=False,
                CELERY_BROKER_URL="memory://",
            )
            factory = get_session_factory(settings)
            engine = factory.kw["bind"]
            Base.metadata.create_all(bind=engine)
            owner_id = uuid.uuid4()
            other_id = uuid.uuid4()
            dataset_id = uuid.uuid4()
            with factory() as db:
                db.add_all([
                    User(id=owner_id, email="owner@example.com", hashed_password="hash"),
                    User(id=other_id, email="other@example.com", hashed_password="hash"),
                    Dataset(
                        id=dataset_id,
                        owner_id=owner_id,
                        filename="synthetic.csv",
                        original_filename="synthetic.csv",
                        file_type="csv",
                        file_size=12,
                        storage_path="uploads/synthetic.csv",
                        rows_count=1,
                        columns_count=2,
                    ),
                ])
                db.commit()

                fake_result = SimpleNamespace(id="celery-test-task-id")
                with patch("app.core.celery_app.celery_app.send_task", return_value=fake_result) as send_task:
                    queue = JobQueueService(settings, db)
                    first = queue.enqueue_profile_job(str(dataset_id), str(owner_id))
                    second = queue.enqueue_profile_job(str(dataset_id), str(owner_id))

                self.assertEqual(first.job_id, second.job_id)
                self.assertEqual(first.celery_task_id, "celery-test-task-id")
                self.assertEqual(send_task.call_count, 1)
                persisted = db.scalar(select(Job).where(Job.id == uuid.UUID(first.job_id)))
                self.assertEqual(persisted.status, "pending")
                self.assertEqual(persisted.celery_task_id, "celery-test-task-id")
                with self.assertRaises(AuthorizationError):
                    queue.get_job(first.job_id, str(other_id))
            dispose_engines()

    def test_missing_broker_uses_explicit_inline_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "fallback.db"
            settings = Settings(
                ENVIRONMENT="test",
                DATABASE_URL=f"sqlite:///{db_path}",
                JWT_SECRET_KEY="test-only-job-secret",
                REDIS_URL="",
                CELERY_BROKER_URL="",
                CELERY_RESULT_BACKEND="",
                CELERY_FALLBACK_TO_INLINE=True,
            )
            factory = get_session_factory(settings)
            engine = factory.kw["bind"]
            Base.metadata.create_all(bind=engine)
            owner_id = uuid.uuid4()
            dataset_id = uuid.uuid4()
            with factory() as db:
                db.add(User(id=owner_id, email="fallback@example.com", hashed_password="hash"))
                db.add(Dataset(
                    id=dataset_id, owner_id=owner_id, filename="fallback.csv",
                    original_filename="fallback.csv", file_type="csv", file_size=12,
                    storage_path="uploads/fallback.csv", rows_count=1, columns_count=2,
                ))
                db.commit()
                queue = JobQueueService(settings, db)
                with patch.object(queue, "execute_inline") as execute_inline:
                    record = queue.enqueue_profile_job(str(dataset_id), str(owner_id))
                execute_inline.assert_called_once_with(record.job_id, str(dataset_id), str(owner_id))
            dispose_engines()


if __name__ == "__main__":
    unittest.main()
