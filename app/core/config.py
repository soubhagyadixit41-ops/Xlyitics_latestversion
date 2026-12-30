from functools import lru_cache
from pathlib import Path
from typing import List, Union
from urllib.parse import parse_qs, urlsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Centralized application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    APP_NAME: str = "XLYTICS"
    APP_VERSION: str = "2.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False

    UPLOAD_DIR: Path = BASE_DIR / "uploads"
    STATIC_DIR: Path = BASE_DIR / "static"
    TEMPLATES_DIR: Path = BASE_DIR / "templates"
    DEMO_DIR: Path = BASE_DIR / "demo_datasets"
    TEMP_DIR: Path = BASE_DIR / "temp"
    REPORTS_DIR: Path = BASE_DIR / "generated_reports"

    STORAGE_BACKEND: str = "local"
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = "xlytics-datasets"
    STORAGE_TIMEOUT_SECONDS: float = 15.0

    MAX_UPLOAD_SIZE_MB: int = 25

    ALLOWED_ORIGINS: Union[List[str], str] = [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ]

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_FALLBACK_MODEL: str = "openai/gpt-oss-120b"
    OLLAMA_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.2"

    DATABASE_URL: str = ""
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_CONNECT_TIMEOUT_SECONDS: int = 5
    DB_ECHO: bool = False

    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = 10
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 60

    REDIS_URL: str = ""
    REDIS_SOCKET_TIMEOUT: float = 2.0
    REDIS_CONNECT_TIMEOUT: float = 2.0
    REDIS_MAX_CONNECTIONS: int = 10
    CACHE_DEFAULT_TTL_SECONDS: int = 900
    CACHE_CHARTS_TTL_SECONDS: int = 1800
    CACHE_DEMO_TTL_SECONDS: int = 3600
    RATE_LIMIT_CHAT_MAX: int = 20
    RATE_LIMIT_CHAT_WINDOW: int = 60
    RATE_LIMIT_ANALYTICS_MAX: int = 60
    RATE_LIMIT_ANALYTICS_WINDOW: int = 60
    RATE_LIMIT_TRUST_PROXY_HEADERS: bool = False
    CELERY_BROKER_URL: str = ""
    CELERY_RESULT_BACKEND: str = ""
    CELERY_TASK_TIME_LIMIT_SECONDS: int = 900
    CELERY_TASK_SOFT_TIME_LIMIT_SECONDS: int = 840
    CELERY_TASK_MAX_RETRIES: int = 3
    CELERY_RESULT_EXPIRES_SECONDS: int = 3600
    CELERY_FALLBACK_TO_INLINE: bool = True

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value: Union[List[str], str]) -> List[str]:
        """Parse comma-separated origins from environment variables into a clean list."""
        if isinstance(value, str):
            origins = [origin.strip() for origin in value.split(",") if origin.strip()]
            return [o for o in origins if o != "*"]
        if isinstance(value, list):
            return [str(o).strip() for o in value if str(o).strip() and str(o).strip() != "*"]
        return ["http://127.0.0.1:8000", "http://localhost:8000"]

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        """Fail closed for deployment settings that would weaken transport security."""
        if self.ENVIRONMENT.lower() not in {"production", "prod"}:
            return self

        if self.JWT_ALGORITHM != "HS256":
            raise ValueError("Production JWT_ALGORITHM must remain HS256.")
        if not self.JWT_SECRET_KEY.strip():
            raise ValueError("JWT_SECRET_KEY is required in production.")
        if not self.COOKIE_SECURE:
            raise ValueError("COOKIE_SECURE must be true in production.")
        if self.STORAGE_BACKEND.strip().lower() != "supabase":
            raise ValueError("Production storage must use the private Supabase backend.")
        if not self.SUPABASE_URL.strip() or not self.SUPABASE_SERVICE_ROLE_KEY.strip():
            raise ValueError("Supabase Storage credentials are required in production.")
        if self.CELERY_FALLBACK_TO_INLINE:
            raise ValueError("Inline Celery fallback must be disabled in production.")
        if not self.ALLOWED_ORIGINS:
            raise ValueError("ALLOWED_ORIGINS must contain an explicit production origin.")

        database_url = self.DATABASE_URL.strip()
        parsed_database = urlsplit(database_url)
        database_query = parse_qs(parsed_database.query)
        if parsed_database.scheme not in {"postgresql", "postgresql+psycopg"}:
            raise ValueError("Production DATABASE_URL must use PostgreSQL.")
        if database_query.get("sslmode", [""])[0].lower() != "require":
            raise ValueError("Production DATABASE_URL must require TLS with sslmode=require.")

        for name, value in (
            ("REDIS_URL", self.REDIS_URL),
            ("CELERY_BROKER_URL", self.CELERY_BROKER_URL),
            ("CELERY_RESULT_BACKEND", self.CELERY_RESULT_BACKEND),
        ):
            if value.strip() and not value.strip().lower().startswith("rediss://"):
                raise ValueError(f"{name} must use rediss:// in production.")
        if not any((self.REDIS_URL, self.CELERY_BROKER_URL, self.CELERY_RESULT_BACKEND)):
            raise ValueError("A Redis URL or explicit Celery Redis endpoints are required in production.")
        return self

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def ollama_base_url(self) -> str:
        return self.OLLAMA_URL.rstrip("/")

    @property
    def sqlalchemy_database_url(self) -> str:
        """Normalize postgres:// or postgresql:// URLs to use the psycopg 3 driver."""
        url = self.DATABASE_URL.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://"):]
        if url.startswith("postgresql://") and "+psycopg" not in url.split("://", 1)[0]:
            return "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @property
    def celery_broker_url(self) -> str:
        """Use the explicit Celery broker or the shared Redis URL."""
        return (self.CELERY_BROKER_URL or self.REDIS_URL).strip()

    @property
    def celery_result_backend_url(self) -> str:
        """Use the explicit Celery backend or the shared Redis URL."""
        return (self.CELERY_RESULT_BACKEND or self.REDIS_URL).strip()


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
