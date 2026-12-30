# XLYTICS V2 Supabase PostgreSQL Setup

XLYTICS uses **Supabase PostgreSQL only**. SQLite and a local PostgreSQL container are not supported runtime databases.

## 1. Configure the single `.env` file

Open the private `.env` file and set `DATABASE_URL` to the Supabase **Session Pooler** connection string from:

`Supabase Dashboard -> Project Settings -> Database -> Connection string`

Use the SQLAlchemy/psycopg form:

```env
DATABASE_URL=postgresql+psycopg://postgres.PROJECT_REF:YOUR_DATABASE_PASSWORD@POOLER_HOST:5432/postgres?sslmode=require
```

Do not commit `.env`, print it, or place the database password in source files. `.env.example` contains only a non-secret template.

The application rejects SQLite and other database URLs. This prevents local runs from silently creating a second database with different data.

## 2. Apply migrations

Run these commands from the project root after configuring `DATABASE_URL`:

```powershell
python -m alembic current
python -m alembic upgrade head
```

Inspect the target Supabase project before applying migrations. The migrations create and update only the XLYTICS tables defined under `alembic/versions/`.

## 3. Start the application

Direct local run:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Docker API run:

```powershell
docker compose up --build
```

Docker Compose does not start PostgreSQL. It passes the configured Supabase `DATABASE_URL` to the API container.

## 4. Verify connectivity

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

The health response reports database connectivity without exposing the connection string.

## 5. Database policy

- Local development uses the Supabase development project.
- Deployment uses the Supabase production project.
- Both environments use PostgreSQL and the same Alembic migration chain.
- Keep development and production Supabase projects separate to avoid mixing users, uploads, and analytics data.
- Never reset, drop, or flush a production Supabase database from local development.
