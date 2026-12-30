import fnmatch
import os
import statistics
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from typing import Optional, Set
from unittest.mock import patch

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event

from app.core.config import Settings, get_settings
from app.core.exceptions import RateLimitError
from app.core.rate_limiter import DistributedRateLimiter, auth_rate_limiter
from app.core.redis_client import (
    _CLIENT_CACHE,
    check_redis_connection,
    close_redis_clients,
    get_redis_client,
)
from app.db.base import Base
from app.db.session import dispose_engines, get_session_factory
from app.core.celery_app import celery_app
from app.main import create_app
from app.services.cache_service import CacheMetrics, CacheService, cache_metrics


class MockRedisStore:
    """Stateful in-process Redis test double for cache, sets, TTL, and Lua rate limiting."""

    def __init__(self) -> None:
        self.kv: dict[str, tuple[str, Optional[float]]] = {}
        self.sets: dict[str, set[str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.fail_mode = False

    def _check_fail(self) -> None:
        if self.fail_mode:
            raise RedisConnectionError("Simulated Redis outage")

    def _evict_if_expired(self, key: str) -> None:
        if key in self.kv:
            _, exp = self.kv[key]
            if exp is not None and time.monotonic() >= exp:
                del self.kv[key]

    def ping(self) -> bool:
        self._check_fail()
        return True

    def get(self, key: str):
        self._check_fail()
        self._evict_if_expired(key)
        item = self.kv.get(key)
        return item[0] if item else None

    def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self._check_fail()
        exp = (time.monotonic() + ex) if ex is not None else None
        self.kv[key] = (value, exp)
        return True

    def delete(self, *keys: str) -> int:
        self._check_fail()
        removed = 0
        for k in keys:
            if k in self.kv:
                del self.kv[k]
                removed += 1
        return removed

    def exists(self, key: str) -> int:
        self._check_fail()
        self._evict_if_expired(key)
        return 1 if key in self.kv else 0

    def scan_iter(self, match: str = "*", count: int = 100):
        self._check_fail()
        for k in list(self.kv.keys()):
            self._evict_if_expired(k)
            if k in self.kv and fnmatch.fnmatch(k, match):
                yield k

    def sadd(self, key: str, *values: str) -> int:
        self._check_fail()
        s = self.sets.setdefault(key, set())
        before = len(s)
        s.update(values)
        return len(s) - before

    def smembers(self, key: str) -> Set[str]:
        self._check_fail()
        return set(self.sets.get(key, set()))

    def expire(self, key: str, seconds: int) -> bool:
        self._check_fail()
        return True

    def eval(self, script: str, numkeys: int, *args):
        self._check_fail()
        key = args[0]
        now_ms = int(args[1])
        window_ms = int(args[2])
        max_req = int(args[3])
        member = str(args[4])

        zset = self.zsets.setdefault(key, {})
        cutoff = now_ms - window_ms
        for m in [k for k, score in zset.items() if score <= cutoff]:
            del zset[m]

        if len(zset) >= max_req:
            oldest_score = min(zset.values()) if zset else now_ms
            retry_ms = max(1000, int((oldest_score + window_ms) - now_ms))
            return [0, (retry_ms + 999) // 1000]

        zset[member] = float(now_ms)
        return [1, 0]

    def close(self) -> None:
        pass


class TestXLyticsV2Phase4Redis(unittest.TestCase):
    """Comprehensive tests for Redis caching, invalidation, distributed rate limiting, and jobs."""

    def setUp(self) -> None:
        auth_rate_limiter.reset()
        cache_metrics.reset()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self.temp_dir.name) / "uploads"
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(self.temp_dir.name) / "test_phase4.db"

        self.settings = Settings(
            ENVIRONMENT="test",
            UPLOAD_DIR=self.upload_dir,
            MAX_UPLOAD_SIZE_MB=2,
            DATABASE_URL=f"sqlite:///{self.db_path}",
            JWT_SECRET_KEY="test_phase4_jwt_secret_key_for_unit_tests_only",
            REDIS_URL="redis://localhost:6379/0",
            CACHE_DEFAULT_TTL_SECONDS=60,
            CACHE_CHARTS_TTL_SECONDS=120,
            CACHE_DEMO_TTL_SECONDS=180,
            RATE_LIMIT_ANALYTICS_MAX=50,
            RATE_LIMIT_CHAT_MAX=20,
            GROQ_API_KEY="gsk_test_key",
            GROQ_MODEL="openai/gpt-oss-20b",
        )

        self.session_factory = get_session_factory(self.settings)
        self.engine = self.session_factory.kw["bind"]

        @event.listens_for(self.engine, "connect")
        def _enable_fk(dbapi_conn, _record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(bind=self.engine)
        self.redis_mock = MockRedisStore()
        _CLIENT_CACHE[self.settings.REDIS_URL] = self.redis_mock

    def tearDown(self) -> None:
        auth_rate_limiter.reset()
        cache_metrics.reset()
        _CLIENT_CACHE.clear()
        close_redis_clients()
        dispose_engines()
        self.temp_dir.cleanup()

    def _build_client(self) -> TestClient:
        with patch("app.main.get_settings", return_value=self.settings):
            application = create_app()
        application.dependency_overrides[get_settings] = lambda: self.settings
        return TestClient(application)

    def _auth_headers(self, client: TestClient, email: str) -> dict:
        client.post(
            "/api/auth/register",
            json={"full_name": "Phase4 User", "email": email, "password": "StrongPass123!"},
        )
        login = client.post(
            "/api/auth/login",
            json={"email": email, "password": "StrongPass123!"},
        )
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    def test_redis_connection_states_and_shutdown(self) -> None:
        unconf = Settings(REDIS_URL="")
        self.assertEqual(check_redis_connection(unconf), "unconfigured")
        self.assertIsNone(get_redis_client(unconf))

        with patch("app.core.redis_client.get_redis_client", return_value=self.redis_mock):
            self.assertEqual(check_redis_connection(self.settings), "connected")
            self.redis_mock.fail_mode = True
            self.assertEqual(check_redis_connection(self.settings), "unavailable")
            self.redis_mock.fail_mode = False

        tls_settings = Settings(REDIS_URL="rediss://default:placeholder@example.upstash.io:6379")
        tls_client = get_redis_client(tls_settings)
        self.assertIsNotNone(tls_client)
        close_redis_clients()

    def test_rediss_client_requires_certificate_and_hostname_verification(self) -> None:
        secure_settings = Settings(
            REDIS_URL="rediss://default:placeholder@example.upstash.io:6379",
            REDIS_MAX_CONNECTIONS=2,
        )
        _CLIENT_CACHE.clear()
        client = get_redis_client(secure_settings)
        self.assertIsNotNone(client)
        connection_kwargs = client.connection_pool.connection_kwargs
        self.assertEqual(connection_kwargs["ssl_cert_reqs"], "required")
        self.assertTrue(connection_kwargs["ssl_check_hostname"])
        client.close()
        client.connection_pool.disconnect()
        _CLIENT_CACHE.clear()

    def test_cache_service_hit_miss_ttl_serialization_and_outage(self) -> None:
        metrics = CacheMetrics()
        cache = CacheService(self.settings, client=self.redis_mock, metrics=metrics)

        self.assertIsNone(cache.get("missing:key"))
        self.assertEqual(metrics.misses, 1)

        self.assertTrue(cache.set("k1", {"rows": 42}, ttl_seconds=1))
        self.assertTrue(cache.exists("k1"))
        self.assertEqual(cache.get("k1"), {"rows": 42})
        self.assertEqual(metrics.hits, 1)

        # Non-serializable object fails gracefully
        self.assertFalse(cache.set("bad", {1, 2, 3}))
        self.assertEqual(metrics.write_failures, 1)

        # TTL expiration
        self.redis_mock.kv["k1"] = (self.redis_mock.kv["k1"][0], time.monotonic() - 1)
        self.assertIsNone(cache.get("k1"))

        # Namespace invalidation
        cache.set("xlytics:analytics:user:u1:dataset:d1:summary", {"a": 1})
        cache.set("xlytics:analytics:user:u1:dataset:d1:charts", {"b": 2})
        cache.set("xlytics:analytics:user:u2:dataset:d2:summary", {"c": 3})
        removed = cache.delete_namespace("xlytics:analytics:user:u1:dataset:d1")
        self.assertEqual(removed, 2)
        self.assertEqual(cache.get("xlytics:analytics:user:u2:dataset:d2:summary"), {"c": 3})

        # Outage fail-open
        self.redis_mock.fail_mode = True
        self.assertIsNone(cache.get("xlytics:analytics:user:u2:dataset:d2:summary"))
        self.assertFalse(cache.set("k2", {"x": 1}))
        self.assertGreaterEqual(metrics.connection_errors, 2)

    def test_analytics_caching_isolation_invalidation_and_health(self) -> None:
        with patch("app.core.redis_client.get_redis_client", return_value=self.redis_mock):
            client = self._build_client()
            headers_a = self._auth_headers(client, "cache_a@example.com")
            headers_b = self._auth_headers(client, "cache_b@example.com")

            csv_bytes = (
                "Date,Region,Sales,Profit\n"
                "2026-01-01,North,100,20\n"
                "2026-01-02,South,150,35\n"
                "2026-01-03,North,200,50\n"
                "2026-01-04,East,250,60\n"
                "2026-01-05,North,900,300\n"
            ).encode("utf-8")

            up_a = client.post(
                "/upload",
                files={"file": ("a.csv", csv_bytes, "text/csv")},
                headers=headers_a,
            )
            file_id_a = up_a.json()["file_id"]

            # Cold request -> miss then populates Redis
            r1 = client.get(f"/api/summary/{file_id_a}", headers=headers_a)
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(cache_metrics.misses, 1)

            # Warm request -> cache hit
            r2 = client.get(f"/api/summary/{file_id_a}", headers=headers_a)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(cache_metrics.hits, 1)

            # User B cannot access User A's cached dataset (403)
            r_b = client.get(f"/api/summary/{file_id_a}", headers=headers_b)
            self.assertEqual(r_b.status_code, 403)

            # Delete dataset -> invalidates Redis cache & prevents stale access
            del_resp = client.delete(f"/api/datasets/{file_id_a}", headers=headers_a)
            self.assertEqual(del_resp.status_code, 200)
            summary_keys = [k for k in self.redis_mock.kv if file_id_a in k]
            self.assertEqual(len(summary_keys), 0)
            self.assertEqual(client.get(f"/api/summary/{file_id_a}", headers=headers_a).status_code, 404)

            # Health & Metrics endpoints; Redis outage does NOT break /health
            health_ok = client.get("/health").json()
            self.assertEqual(health_ok["status"], "ok")
            self.assertEqual(health_ok["redis"], "connected")

            self.redis_mock.fail_mode = True
            health_degraded = client.get("/health").json()
            self.assertEqual(health_degraded["status"], "ok")
            self.assertEqual(health_degraded["redis"], "unavailable")

            metrics_resp = client.get("/api/metrics")
            self.assertEqual(metrics_resp.status_code, 200)
            self.assertIn("cache_hit_ratio", metrics_resp.json())

    def test_distributed_rate_limiter_and_fallback(self) -> None:
        limiter_instance_1 = DistributedRateLimiter()
        limiter_instance_2 = DistributedRateLimiter()

        # Shared Redis state across 2 separate app instances
        limiter_instance_1.check("chat:user:1", 3, 60, client=self.redis_mock)
        limiter_instance_2.check("chat:user:1", 3, 60, client=self.redis_mock)
        limiter_instance_1.check("chat:user:1", 3, 60, client=self.redis_mock)

        with self.assertRaises(RateLimitError) as ctx:
            limiter_instance_2.check("chat:user:1", 3, 60, client=self.redis_mock)
        self.assertGreaterEqual(ctx.exception.retry_after, 1)

        # Separate user has separate limit
        limiter_instance_1.check("chat:user:2", 3, 60, client=self.redis_mock)

        # Redis outage falls back cleanly to in-memory limiter
        self.redis_mock.fail_mode = True
        limiter_instance_1.check("ip:127.0.0.1", 2, 60, client=self.redis_mock)
        limiter_instance_1.check("ip:127.0.0.1", 2, 60, client=self.redis_mock)
        with self.assertRaises(RateLimitError):
            limiter_instance_1.check("ip:127.0.0.1", 2, 60, client=self.redis_mock)

    def test_celery_task_registration_and_job_contract(self) -> None:
        self.assertIn("xlytics.profile_dataset", celery_app.tasks)
        self.assertEqual(celery_app.conf.task_routes["xlytics.profile_dataset"]["queue"], "profiling")
        self.assertTrue(celery_app.conf.task_acks_late)
        self.assertTrue(celery_app.conf.task_reject_on_worker_lost)

    def test_cache_performance_benchmark(self) -> None:
        """Measure uncached vs cold-cache vs warm-cache latency on /api/charts."""
        with patch("app.core.redis_client.get_redis_client", return_value=self.redis_mock):
            client = self._build_client()
            headers = self._auth_headers(client, "bench@example.com")

            rows = ["Date,Region,Sales,Profit"]
            for i in range(250):
                rows.append(f"2026-01-{(i % 28) + 1:02d},Region{i % 4},{100 + i},{20 + (i % 50)}")
            csv_bytes = "\n".join(rows).encode("utf-8")

            file_id = client.post(
                "/upload",
                files={"file": ("bench.csv", csv_bytes, "text/csv")},
                headers=headers,
            ).json()["file_id"]

            # Cold cache (compute + DB + Redis write)
            t0 = time.perf_counter()
            self.assertEqual(client.get(f"/api/charts/{file_id}", headers=headers).status_code, 200)
            cold_ms = (time.perf_counter() - t0) * 1000.0

            # Warm cache (10 requests)
            warm_times = []
            for _ in range(10):
                t = time.perf_counter()
                self.assertEqual(client.get(f"/api/charts/{file_id}", headers=headers).status_code, 200)
                warm_times.append((time.perf_counter() - t) * 1000.0)

            avg_warm = statistics.mean(warm_times)
            med_warm = statistics.median(warm_times)
            print(
                f"\n[BENCHMARK] /api/charts 250 rows | cold={cold_ms:.2f}ms | "
                f"warm_avg={avg_warm:.2f}ms | warm_median={med_warm:.2f}ms | "
                f"hits={cache_metrics.hits} misses={cache_metrics.misses}"
            )
            self.assertGreaterEqual(cache_metrics.hits, 10)
            self.assertLess(avg_warm, cold_ms)


if __name__ == "__main__":
    unittest.main()


