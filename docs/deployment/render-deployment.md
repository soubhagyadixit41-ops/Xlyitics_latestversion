# Render Deployment

## Services

`render.yaml` defines two services and does not provision PostgreSQL, Redis, or Storage infrastructure:

| Service | Type | Plan | Build command | Start command | Health check |
| --- | --- | --- | --- | --- | --- |
| `xlytics-v2` | Web | Free | `pip install -r requirements.txt` | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` | `/health` |
| `xlytics-worker` | Background worker | Starter | `pip install -r requirements.txt` | `celery -A app.core.celery_app:celery_app worker --loglevel=info --queues=profiling` | Process logs |

The API and worker share Supabase PostgreSQL, Upstash Redis, Supabase Storage, and authentication settings. Upstash values must use `rediss://`; the application requires certificate verification and hostname verification.

## First deployment

1. Push this local repository to the intended GitHub repository and keep `render.yaml` at the repository root.
2. In Render, choose **New +** -> **Blueprint**, connect the repository and branch, and select `render.yaml`.
3. Review `xlytics-v2` and `xlytics-worker`. Do not add a Render PostgreSQL or Key Value resource; use the existing Supabase and Upstash services.
4. Enter the `sync: false` values privately for each service. Use identical database, Redis, JWT, and Supabase values for both.
5. Set web-service `ALLOWED_ORIGINS` to the final web origin.
6. Create the Blueprint and wait for both builds to finish.
7. From a trusted release environment, run the explicit migration procedure below.
8. Redeploy the web service and worker after the migration revision is confirmed.
9. Verify `GET /health`, registration, login, a synthetic upload, job polling, analytics, chat, and deletion using test-owned data.

## Manual environment variables

Enter these in the Render dashboard; never put their values in GitHub or `render.yaml`:

- `DATABASE_URL`
- `JWT_SECRET_KEY`
- `REDIS_URL` using the Upstash `rediss://` URL
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `GROQ_API_KEY` when hosted AI is enabled
- web-only `ALLOWED_ORIGINS`

Set `STORAGE_BACKEND=supabase` and keep bucket `xlytics-datasets` private. The service-role key is server-side only. The worker needs the same Storage variables because it materializes datasets while profiling.

## Explicit migration release

The Blueprint intentionally does not run migrations automatically. Against the confirmed target database, with `DATABASE_URL` loaded but never printed:

```powershell
python -m alembic current
python -m alembic upgrade head
python -m alembic current
```

Review the target and migration chain before applying. Never run `downgrade`, reset, drop, or flush commands against production.

## Local commands

API only:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API, Redis, and worker:

```powershell
docker compose up --build
```

Worker without Compose:

```powershell
celery -A app.core.celery_app:celery_app worker --loglevel=info --queues=profiling
```
