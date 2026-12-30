# Async Job Processing

## Contract

1. FastAPI stores the dataset and creates one active PostgreSQL job per owner/dataset.
2. FastAPI dispatches `xlytics.profile_dataset` to Celery queue `profiling`.
3. The worker claims the row with a database lock and increments `attempts`.
4. The existing profiling pipeline persists summary, quality, charts, insights, and LLM context.
5. The worker records `completed` or a bounded retry/failure state.
6. The authenticated browser polls status and retrieves only its own result.

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> processing: worker claims job
    processing --> completed: profile persisted
    processing --> processing: retryable failure
    processing --> failed: retries exhausted
    completed --> [*]
    failed --> [*]
```

`CELERY_FALLBACK_TO_INLINE=true` is a controlled development fallback for a missing or unavailable broker. Production deployments should use a real worker and set the fallback to false.
