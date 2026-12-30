# Storage and Analytics

```mermaid
flowchart LR
    UP[Upload] --> DS[DatasetService]
    DS --> META[(Dataset metadata in PostgreSQL)]
    DS --> STORE[StorageService]
    STORE --> LOCAL[Local uploads]
    STORE --> PRIVATE[Private Supabase bucket]
    JOB[Celery profile task] --> MAT[Materialize dataset]
    MAT --> PANDAS[Pandas summary, quality, charts, insights]
    PANDAS --> PROFILE[(DatasetProfile in PostgreSQL)]
    PROFILE --> CHAT[Grounded dataset chat context]
    PROFILE --> DASH[Dashboard API responses]
```

Storage paths are scoped by user and dataset identifiers. Supabase Storage is private and accessed server-side. Analytics profiles are persisted in PostgreSQL and optionally accelerated by namespaced Redis cache entries with TTL and invalidation.
