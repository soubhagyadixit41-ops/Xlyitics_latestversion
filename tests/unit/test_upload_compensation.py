import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import Mock

from app.api.routes.datasets import _compensate_failed_upload


class TestUploadCompensation(unittest.TestCase):
    def test_profile_setup_failure_removes_persisted_dataset(self) -> None:
        dataset_id = uuid.uuid4()
        db = object()
        dataset_service = SimpleNamespace(delete_dataset=Mock())
        user = SimpleNamespace(id=uuid.uuid4())

        _compensate_failed_upload(
            dataset_service, db, SimpleNamespace(id=dataset_id), user
        )

        dataset_service.delete_dataset.assert_called_once_with(db, str(dataset_id), user)


if __name__ == "__main__":
    unittest.main()
