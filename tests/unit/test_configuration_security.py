import unittest

from app.core.config import Settings


class TestProductionConfigurationSecurity(unittest.TestCase):
    def _production_settings(self, **overrides):
        values = {
            "ENVIRONMENT": "production",
            "DATABASE_URL": "postgresql+psycopg://user:pass@db.supabase.co:5432/postgres?sslmode=require",
            "JWT_SECRET_KEY": "test-only-production-secret",
            "COOKIE_SECURE": True,
            "ALLOWED_ORIGINS": ["https://xlytics.example.com"],
            "STORAGE_BACKEND": "supabase",
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_SERVICE_ROLE_KEY": "test-only-service-role-placeholder",
            "REDIS_URL": "rediss://default:placeholder@redis.example:6379/0",
            "CELERY_FALLBACK_TO_INLINE": False,
        }
        values.update(overrides)
        return Settings(**values)

    def test_secure_production_configuration_is_accepted(self) -> None:
        self.assertEqual(self._production_settings().ENVIRONMENT, "production")

    def test_production_rejects_insecure_redis(self) -> None:
        with self.assertRaises(ValueError):
            self._production_settings(REDIS_URL="redis://redis.example:6379/0")

    def test_production_rejects_inline_fallback(self) -> None:
        with self.assertRaises(ValueError):
            self._production_settings(CELERY_FALLBACK_TO_INLINE=True)


if __name__ == "__main__":
    unittest.main()
