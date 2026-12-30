# System Architecture

```mermaid
flowchart TB
    UI[Browser UI] --> API[FastAPI]
    API --> AUTH[Auth dependencies]
    API --> SERVICES[Application services]
    SERVICES --> DB[(Supabase PostgreSQL)]
    SERVICES --> STORAGE[Local or Supabase Storage]
    API --> CACHE[Redis cache and rate limiter]
    API --> JOBS[PostgreSQL jobs]
    JOBS --> BROKER[(Redis broker)]
    BROKER --> CELERY[Celery worker]
    CELERY --> ANALYTICS[Pandas analytics pipeline]
    ANALYTICS --> DB
```

The system separates request handling from durable background processing. PostgreSQL owns durable state; Redis provides transport and acceleration.
