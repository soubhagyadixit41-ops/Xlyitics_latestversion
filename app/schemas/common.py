from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    provider: str
    database: str
    redis: str = "unconfigured"
    version: str
    environment: str


class MetricsResponse(BaseModel):
    rate_limit_rejections: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    cache_hit_ratio: float = 0.0
    cache_write_failures: int = 0
    redis_connection_errors: int = 0
    avg_read_latency_ms: float = 0.0
    avg_write_latency_ms: float = 0.0
