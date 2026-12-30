# XLYTICS

**AI-powered Excel and CSV analytics for faster, clearer decisions.**

XLYTICS is a full-stack analytics platform that turns spreadsheet data into a responsive dashboard, statistical profile, data-quality report, interactive Plotly charts, automated insights, and grounded dataset conversations. Users can upload a private dataset, try a bundled demo dataset, inspect the results, ask questions about the data, and export a print-ready report.

The application is designed as a portfolio-grade FastAPI system with a real persistence layer, ownership-aware authentication, storage abstraction, modular analytics services, and a provider-agnostic AI integration.

## Highlights

- Upload `.csv`, `.xlsx`, and `.xls` files with size and format validation.
- Try bundled Sales, Agriculture, and Customer Segmentation datasets without uploading a file.
- Generate dataset summaries, column profiles, descriptive statistics, missing-value analysis, duplicate checks, and anomaly signals.
- Render interactive Plotly charts for distributions, categories, trends, correlations, and outliers.
- Produce automated insights about data quality, correlations, trends, category dominance, and statistical anomalies.
- Chat with a dataset using persisted analytical context and either Groq Cloud or local Ollama.
- Protect private datasets with JWT access tokens, refresh-token rotation, ownership checks, and secure refresh cookies.
- Store datasets locally for development or in a private Supabase Storage bucket for persistent deployments.
- Export dashboard results as JSON and use the dashboard's print/PDF workflow for a shareable report.
- Run locally with Redis and a separate Celery worker, or use the explicitly controlled inline fallback for development.

## Product Flow

```text
Upload a spreadsheet or choose a demo dataset
        |
        v
Validate and store the dataset; create a durable PostgreSQL job
        |
        v
Dispatch `xlytics.profile_dataset` through Redis to Celery
        |
        v
Persist analytics and dataset context in PostgreSQL
        |
        v
Frontend polls the authenticated job endpoint and renders the result
```

## Architecture

```mermaid
flowchart LR
    U[Browser UI<br/>Jinja2 + CSS + JavaScript] -->|HTTP / JSON| A[FastAPI application]
    A --> AUTH[JWT authentication<br/>ownership checks]
    A --> DS[Dataset service]
    DS --> ST[Storage service]
    ST --> LOCAL[Local filesystem]
    ST --> SUPA[Private Supabase Storage]
    A --> AN[Analytics service]
    AN --> P[Pandas profiling pipeline]
    P --> DB[(PostgreSQL)]
    A --> AI[LLM service]
    AI --> GROQ[Groq Cloud]
    AI --> OLLAMA[Local Ollama]
    A --> JOBS[PostgreSQL jobs table]
    JOBS -->|send task| R[(Redis broker/result backend)]
    R --> W[Celery profiling worker]
    W --> P
    W --> JOBS
```

### Request and data lifecycle

1. The browser sends a multipart upload or demo-dataset request to FastAPI.
2. `DatasetService` validates the extension and size, writes the object through `StorageService`, loads it with Pandas, and stores dataset metadata in PostgreSQL.
3. FastAPI creates a durable `pending` job and dispatches `xlytics.profile_dataset` through Redis to the Celery worker.
4. The worker calculates the summary, quality profile, charts, insights, and LLM context. Results are persisted in `DatasetProfile`.
5. The dashboard polls the authenticated job endpoint, then fetches the API resources and renders the results with Plotly and the XLYTICS frontend components.
6. Dataset deletion removes database metadata and attempts storage cleanup. Failed storage cleanup is recorded for safe retry.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| API | FastAPI, Uvicorn, Pydantic Settings |
| Database | Supabase PostgreSQL, SQLAlchemy, Alembic, Psycopg 3 |
| Analytics | Pandas, NumPy, OpenPyXL |
| Visualization | Plotly JSON specifications, browser-side Plotly rendering |
| Frontend | Jinja2, HTML, CSS, JavaScript |
| Authentication | JWT, Argon2 password hashing, refresh-token rotation |
| Storage | Local filesystem or private Supabase Storage REST API |
| AI | Groq Cloud API and local Ollama with Llama 3.2 |
| Validation | Python compilation, analytics verification, and GitHub Actions |
| Deployment | Docker, Docker Compose, Render Blueprint, GitHub Actions |

## Repository Structure

```text
XLYTICS/
├── app/
│   ├── main.py                 # FastAPI application factory and lifespan
│   ├── api/
│   │   ├── deps.py             # Dependency providers
│   │   ├── dependencies/       # Authentication dependencies
│   │   └── routes/             # Auth, datasets, analytics, chat, jobs, pages, health
│   ├── core/
│   │   ├── config.py           # Environment-backed settings
│   │   ├── exceptions.py        # Application errors and HTTP handlers
│   │   ├── logging.py           # Safe structured logging setup
│   │   ├── celery_app.py        # Celery broker/backend and worker policy
│   │   ├── rate_limiter.py      # Redis Lua limiter with memory fallback
│   │   ├── redis_client.py      # Pooled Redis clients and health checks
│   │   └── security.py          # Password and JWT helpers
│   ├── db/
│   │   ├── models/             # SQLAlchemy models
│   │   ├── base.py             # Declarative metadata
│   │   └── session.py          # Engine and session lifecycle
│   ├── jobs/                   # Durable queue service and Celery tasks
│   ├── schemas/                # Pydantic request and response models
│   └── services/
│       ├── analytics_service.py
│       ├── auth_service.py
│       ├── dataset_service.py
│       ├── llm_service.py
│       └── storage_service.py
├── analytics/                  # Profiling, charts, quality, insights, context logic
├── alembic/                    # Database migrations
├── demo_datasets/              # Bundled demo CSV files
├── static/                     # CSS, JavaScript, and favicon
├── templates/                  # Landing page and dashboard templates
├── tests/
│   ├── unit/                   # Deterministic component and contract tests
│   └── integration/            # ASGI, database, auth, and storage flows
├── docs/
│   ├── architecture/           # Current system and component design
│   ├── deployment/             # Render and release procedures
│   ├── development/            # Local testing and development guides
│   └── verification/           # Current validation evidence
├── .github/workflows/          # CI workflow
├── .dockerignore
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── Procfile
├── render.yaml
├── requirements.txt
├── runtime.txt
├── .env.example
├── DATABASE_SETUP.md
└── verify_analytics.py
```

Development and testing instructions are maintained in [`docs/development/testing.md`](docs/development/testing.md).

### Local-only paths

The following paths may appear after local development, testing, or deployment setup. They are intentionally excluded from the repository and should not be added to version control:

```text
.env                         # local secrets and overrides
.venv/ or .venv-*            # Python virtual environments
__pycache__/                 # Python bytecode caches
uploads/                     # local user-uploaded datasets
temp/                        # temporary materialized files
generated_reports/           # local generated output
```

Keeping these paths separate from the source tree makes the repository reproducible without exposing credentials or user data.

## Prerequisites

- Python 3.11 recommended.
- Supabase PostgreSQL is the only supported database for local development and deployment.
- Optional: Ollama and the `llama3.2` model for local AI responses.
- Optional: Docker Desktop for containerized development.
- Optional: Supabase project with a private Storage bucket for production-style storage.

Redis carries Celery messages/results and independently supports analytics caching and distributed rate limiting. When it is unset or unavailable, cache and rate limiting fail open; job dispatch uses the explicit `CELERY_FALLBACK_TO_INLINE` development fallback. Production workers should use a real Redis broker.

## Installation

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Linux or macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Configuration

Copy the example configuration and fill in only the values required for your environment:

```powershell
Copy-Item .env.example .env
```

The application loads operating-system environment variables first and falls back to one local `.env` file. Never commit `.env` or place service-role credentials in frontend code.

### Core variables

| Variable | Purpose | Typical value |
| --- | --- | --- |
| `DATABASE_URL` | PostgreSQL connection URL | `postgresql+psycopg://user:password@host:5432/db` |
| `DB_CONNECT_TIMEOUT_SECONDS` | Maximum PostgreSQL connection wait | `5` |
| `JWT_SECRET_KEY` | Signs access and refresh tokens | Generate a long random value |
| `COOKIE_SECURE` | Sends refresh cookies only over HTTPS when enabled | `true` in production |
| `ALLOWED_ORIGINS` | Comma-separated browser origins | `http://localhost:8000` |
| `STORAGE_BACKEND` | Selects `local` or `supabase` storage | `local` |
| `MAX_UPLOAD_SIZE_MB` | Maximum accepted upload size | `25` |

### Redis and background jobs

| Variable | Purpose |
| --- | --- |
| `REDIS_URL` | Optional Redis connection; use `rediss://` for Upstash |
| `REDIS_SOCKET_TIMEOUT`, `REDIS_CONNECT_TIMEOUT` | Bounded Redis network timeouts |
| `CACHE_DEFAULT_TTL_SECONDS`, `CACHE_CHARTS_TTL_SECONDS`, `CACHE_DEMO_TTL_SECONDS` | Analytics cache TTL policy |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Celery broker/result URLs; default to `REDIS_URL` |
| `CELERY_TASK_TIME_LIMIT_SECONDS`, `CELERY_TASK_SOFT_TIME_LIMIT_SECONDS` | Bounded profiling task execution |
| `CELERY_TASK_MAX_RETRIES`, `CELERY_RESULT_EXPIRES_SECONDS` | Retry and Celery result retention policy |
| `CELERY_FALLBACK_TO_INLINE` | Development-only fallback when no worker is reachable |

### AI variables

| Variable | Purpose | Typical value |
| --- | --- | --- |
| `GROQ_API_KEY` | Enables hosted Groq inference | Server-side secret |
| `GROQ_MODEL` | Primary Groq model | `openai/gpt-oss-120b` |
| `GROQ_FALLBACK_MODEL` | Fallback Groq model | `openai/gpt-oss-120b` |
| `OLLAMA_URL` | Local Ollama endpoint | `http://localhost:11434` |
| `OLLAMA_MODEL` | Local Ollama model | `llama3.2` |

When `GROQ_API_KEY` is configured, Groq is preferred. Without it, XLYTICS can use Ollama when the local service and model are available.

### Supabase Storage variables

Set these only when `STORAGE_BACKEND=supabase`:

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | Backend-only Storage API credential |
| `SUPABASE_STORAGE_BUCKET` | Private bucket name, normally `xlytics-datasets` |
| `STORAGE_TIMEOUT_SECONDS` | Storage request timeout |

Create the private bucket before starting the application, then apply the migrations:

```powershell
alembic upgrade head
```

Dataset objects are scoped to paths like `users/{user_id}/datasets/{dataset_id}/{filename}` and are accessed through the backend rather than public URLs.

## Database Setup

The migration chain is stored in `alembic/versions/` and includes the base schema, authentication tables, Supabase Storage metadata, durable storage-cleanup records, and the PostgreSQL-backed Celery `jobs` table. The development database has been validated at `0005_celery_jobs`; review the target before applying migrations.

Configure `DATABASE_URL` with the Supabase PostgreSQL Session Pooler connection string, then run migrations against the intended Supabase project:

```bash
alembic current
alembic upgrade head
```

See [`DATABASE_SETUP.md`](DATABASE_SETUP.md) for PostgreSQL, Supabase, and migration details.

## Run Locally

Configure the Supabase database connection, authentication secret, storage backend, and AI settings in the single `.env` file:

```bash
alembic upgrade head
```

The application does not start or manage a local database. Docker Compose runs the API, a local Redis service, and the Celery profiling worker; it passes the Supabase `DATABASE_URL` through to the API and worker.

In production, configuration fails closed unless PostgreSQL uses `sslmode=require`, Redis/Celery URLs use `rediss://`, cookies are secure, Supabase Storage is selected, and inline profiling fallback is disabled.

Start the API with:

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The main user workflow is:

1. Register or log in.
2. Upload a CSV/Excel file or select **Try Demo Dataset**.
3. Open the generated dashboard.
4. Review overview, data quality, charts, and insights.
5. Ask questions in Dataset Chat.
6. Export JSON or print the dashboard to PDF.

### Optional Ollama setup

```bash
ollama pull llama3.2
ollama serve
```

## Docker

Build the application image:

```bash
docker build -t xlytics-api .
```

Start the API container using Supabase PostgreSQL:

```bash
docker compose up --build
```

The Compose stack contains `api`, `redis`, and `worker` services. The image runs as a non-root user, connects to Supabase PostgreSQL, and mounts local uploads for development.

Stop the services when finished:

```bash
docker compose down
```

There is no local database volume in this Compose configuration.

## API Overview

### Pages and health

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Landing page and demo selector |
| `GET` | `/dashboard?file_id={id}` | Analytics dashboard |
| `GET` | `/health` | Application, database, and AI-provider status |
| `GET` | `/api/metrics` | Process-local rate-limit metrics |

### Authentication

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/register` | Create an account |
| `POST` | `/api/auth/login` | Issue access token and refresh cookie |
| `POST` | `/api/auth/refresh` | Rotate a refresh token |
| `POST` | `/api/auth/logout` | Revoke a refresh token |
| `GET` | `/api/auth/me` | Return the authenticated user |

### Datasets and analytics

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/upload` | Upload a private dataset |
| `GET` | `/api/datasets` | List the current user's datasets |
| `GET` | `/api/datasets/{file_id}` | Read dataset metadata |
| `DELETE` | `/api/datasets/{file_id}` | Delete an owned dataset |
| `GET` | `/api/demo-datasets` | List bundled demos |
| `POST` | `/api/demo-dataset/{dataset_id}` | Load a demo dataset |
| `GET` | `/api/summary/{file_id}` | Summary and schema profile |
| `GET` | `/api/quality/{file_id}` | Data quality and anomaly profile |
| `GET` | `/api/charts/{file_id}` | Plotly chart specifications |
| `GET` | `/api/insights/{file_id}` | Automated insight list |
| `GET` | `/api/download-export/{file_id}` | JSON export payload |

### Dataset chat and profiling jobs

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/ai-provider` | Show the selected AI provider |
| `GET` | `/api/chat/{file_id}/history` | Read authorized chat history |
| `POST` | `/api/chat` | Ask a grounded dataset question |
| `POST` | `/api/query/{file_id}` | Backward-compatible dataset query |
| `POST` | `/api/jobs/profile/{file_id}` | Schedule an owner-scoped Celery profiling job |
| `GET` | `/api/jobs` | List the current user's jobs |
| `GET` | `/api/jobs/{job_id}` | Read an owned job status |
| `GET` | `/api/jobs/{job_id}/result` | Read an owned completed profile result |

## Validation

The repository keeps deterministic unit/component checks separate from ASGI and external-service integration checks. The included checks validate compilation, imports, analytics behavior, job contracts, and deployment configuration.

### Local checks

```bash
python -m compileall -q app analytics alembic tests
python verify_analytics.py
python -m unittest discover -s tests -v
```

### CI

GitHub Actions is defined in [`.github/workflows/ci.yml`](.github/workflows/ci.yml). The workflow installs declared dependencies, compiles Python modules, and executes analytics verification. ASGI integration checks should run in Linux/CI where the Windows host socket limitation is absent.

## Deployment

### Render

The repository includes [`render.yaml`](render.yaml) with separate FastAPI web and Celery worker services, Supabase Storage configuration, and production environment variable names. The worker uses `celery -A app.core.celery_app:celery_app worker --loglevel=info --queues=profiling`.

Before deployment:

1. Connect the repository to Render.
2. Enter all `sync: false` values privately in the Render dashboard.
3. Keep `STORAGE_BACKEND=supabase` and the Storage bucket private.
4. Set `ALLOWED_ORIGINS` to the deployed Render URL, for example `https://xlytics-v2.onrender.com`.
5. Run `alembic current`, `alembic upgrade head`, and `alembic current` from a trusted release environment against the confirmed database.
6. Deploy the web service and worker using the commands in `docs/deployment/render-deployment.md`.
7. Verify `/health`, authentication, upload, job polling, dashboard analytics, chat, and deletion using test-owned data.

Render filesystems are ephemeral. Do not use local filesystem storage for production uploads.

See [`docs/deployment/render-deployment.md`](docs/deployment/render-deployment.md) for the full Blueprint procedure and manual environment-variable checklist.

### Procfile

The included `Procfile` provides the equivalent start command for platforms that use Heroku-style process definitions:

```text
web: uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

## Security Notes

- Never commit `.env`, service-role keys, JWT secrets, API keys, certificates, or private uploads.
- Keep `SUPABASE_SERVICE_ROLE_KEY` server-side only.
- Use a long random `JWT_SECRET_KEY` in production.
- Set `COOKIE_SECURE=true` behind HTTPS.
- Keep `ALLOWED_ORIGINS` explicit; do not use `*` in production.
- Dataset routes enforce authentication and ownership for private datasets.
- Refresh tokens are rotated and revocation is persisted in the database.
- Storage paths are sanitized and scoped by user and dataset identifiers.
- The application uses process-local rate limiting. For multi-instance production deployments, place a platform or gateway-level rate limit in front of the service.

## Current Scope and Trade-offs

- Analytics profiles and LLM context are persisted in PostgreSQL rather than an external cache.
- Background profiling jobs are durable PostgreSQL `jobs` rows dispatched to Celery. FastAPI `BackgroundTasks` is only the controlled local fallback when `CELERY_FALLBACK_TO_INLINE=true`.
- PostgreSQL is the source of truth for users, datasets, profiles, and jobs. Redis is transport/cache infrastructure, not durable job storage.
- Groq and Supabase are optional integrations; local storage and Ollama remain available for development.

## License

Add the project's chosen license here before public distribution.
