# Upload Database Error Diagnosis

Date: 2026-12-29

## Verdict

**Root cause established and fixed.** The upload reached the durable job queue after the dataset and profile context were persisted. The queue's first PostgreSQL query selected `jobs.task_name`, but the authorized development database created by Alembic revision `0005_celery_jobs` contains `jobs.task_type`. PostgreSQL therefore raised a `ProgrammingError` before a job could be dispatched to Celery.

The source model and migration were aligned with the already-applied development schema. No migration was run, no existing records were changed, and no Redis keys were flushed.

## Exact Failure Boundary

The request path is:

1. `POST /upload` enters [`app/api/routes/datasets.py`](../../app/api/routes/datasets.py).
2. `DatasetService.save_upload()` parses the file, persists the storage object, and commits the dataset metadata.
3. `LLMService.cache_dataset_context()` persists the initial dataset context.
4. `JobQueueService.enqueue_profile_job()` executes its active-job query in [`app/jobs/queue.py`](../../app/jobs/queue.py).
5. The ORM query selected the nonexistent `jobs.task_name` column.
6. Celery `send_task()` was never reached, matching the absence of a worker `task-received` log.

The failing operation was the `select(Job)` active-job lookup, not CSV parsing, storage, Redis, or analytics.

## Evidence

Read-only inspection of the configured development PostgreSQL database showed:

- Alembic revision: `0005_celery_jobs`.
- `jobs` columns include `task_type`, `execution_mode`, and `metadata_json`.
- The live job table has 16 columns, including the four job indexes and the partial active-job uniqueness index.
- The live schema uses a nullable `user_id` foreign key with `ON DELETE SET NULL` and a dataset foreign key with `ON DELETE CASCADE`.
- A read-only SQLAlchemy `select(Job).limit(1)` succeeds after the source alignment.

The original source generated a query shaped like:

```sql
SELECT jobs.id, jobs.user_id, jobs.dataset_id, jobs.task_name,
       jobs.celery_task_id, jobs.status, jobs.attempts, jobs.max_retries,
       jobs.error, jobs.result_reference, jobs.started_at,
       jobs.completed_at, jobs.created_at, jobs.updated_at
FROM jobs
WHERE jobs.user_id = ...
  AND jobs.dataset_id = ...
  AND jobs.status IN ('pending', 'processing')
ORDER BY jobs.created_at DESC
```

The live schema has `task_type`, not `task_name`. This is the direct model/schema mismatch responsible for the `ProgrammingError`.

## Related Schema Differences

The source model and migration were also missing live-schema fields and constraints:

- Added ORM mapping from Python attribute `task_name` to database column `task_type`.
- Added `execution_mode` with the live default of `celery`.
- Added `metadata_json` as JSON.
- Aligned `celery_task_id` with the live unique constraint.
- Aligned the user foreign key to nullable `SET NULL` behavior.
- Aligned the user/status indexes and the partial unique active `(dataset_id, task_type)` index.

The migration file was corrected for future clean installations. It was not executed against the development database because revision `0005_celery_jobs` was already applied there.

## Why the Log Only Said `ProgrammingError`

The database dependency in [`app/db/session.py`](../../app/db/session.py) intentionally logs only `exc.__class__.__name__` and raises a generic `DatabaseOperationError`. The API response therefore hides SQLSTATE, relation and column details. That is appropriate for client safety, but it made the original diagnosis less specific. The live schema comparison and post-fix workflow established the exact mismatch without exposing credentials or SQL parameters.

## Fixes Applied

- [`app/db/models/job.py`](../../app/db/models/job.py): aligned ORM column names, fields, constraints, and indexes.
- [`app/jobs/base.py`](../../app/jobs/base.py): exposed execution mode and metadata in the job record contract.
- [`app/jobs/queue.py`](../../app/jobs/queue.py): persisted execution mode and metadata, and retained explicit inline fallback behavior.
- [`alembic/versions/0005_celery_jobs.py`](../../alembic/versions/0005_celery_jobs.py): aligned the migration for fresh databases; no live migration was run.

## Validation

The repaired live workflow completed with a real API and real Celery worker:

| Check | Result |
| --- | --- |
| Worker connected to Redis over TLS | PASS |
| Worker registered `xlytics.profile_dataset` and reached READY | PASS |
| Synthetic authenticated registration/login | PASS |
| Upload response | HTTP 202 with dataset and job IDs |
| Job lifecycle | `pending -> processing -> completed` |
| Worker attempt count | 1 |
| Worker task receipt and success log | PASS |
| Duplicate dispatch | Returned the same active job ID |
| Authenticated result retrieval | HTTP 200 with persisted profile result |
| Unauthenticated job access | HTTP 401 |
| Synthetic dataset cleanup | DELETE succeeded; subsequent metadata lookup returned 404 |

The worker log recorded receipt and success for `xlytics.profile_dataset`. No credentials or connection strings were printed.

## Remaining Test Limitation

The Windows `unittest` runner still hangs in TestClient/AnyIO portal-based tests, including `test_analytics_caching_isolation_invalidation_and_health` and the cache benchmark. The same host-level socket limitation was documented previously. This does not affect the successful live HTTP API workflow, which used a real Uvicorn process and HTTPX, or the real Celery worker validation.

## Status

The upload database defect is **fixed and verified live**. Full TestClient-based regression completion remains **blocked by the Windows host socket limitation**; run those tests in the configured Linux/WSL environment for an unblocked suite result.
