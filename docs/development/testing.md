# Testing Guide

## Test Categories

- `tests/unit/`: deterministic service, Redis behavior, storage, UI contract, Celery registration, job-service, and configuration tests.
- `tests/integration/`: database, authentication, ASGI, storage, and end-to-end route tests.
- `verify_analytics.py`: standalone analytics pipeline verification using synthetic data.

The repository uses `unittest`; pytest is not required.

## Local Checks

```powershell
python -m compileall -q app analytics alembic tests
node --check static/js/app.js
python -m pip check
python -m unittest discover -s tests -p "test_*.py" -v
python verify_analytics.py
docker compose config -q
python -m alembic heads
python -m alembic history
```

## Focused Checks

```powershell
python -m unittest tests.unit.test_celery_jobs -v
python -m unittest tests.unit.test_v2_phase4_redis -v
python -m unittest tests.unit.test_configuration_security tests.unit.test_upload_compensation -v
```

ASGI/TestClient tests require functioning loopback and AnyIO portal primitives. On the affected Windows host, run them in WSL2/Linux or CI and record the result separately from deterministic unit tests.

## Live Validation Boundaries

Live Redis, PostgreSQL, Supabase Storage, and Celery worker checks must use isolated synthetic resources. Never flush Redis, reset PostgreSQL, run an unreviewed migration, or expose credentials. Historical live validation is evidence of the earlier implementation session, not a replacement for current execution.
