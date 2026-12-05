import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bioresearch_agent.main import ExpensiveRouteRateLimitMiddleware
from bioresearch_agent.security.rate_limit import ProcessRateLimiter


def test_process_rate_limiter_allows_configured_requests_then_returns_retry_time():
    limiter = ProcessRateLimiter(limit=2, window_seconds=60)
    assert limiter.allow("client-a", now=10.0) == (True, 0)
    assert limiter.allow("client-a", now=11.0) == (True, 0)
    allowed, retry_after = limiter.allow("client-a", now=12.0)
    assert allowed is False
    assert retry_after == 58
    assert limiter.allow("client-b", now=12.0) == (True, 0)
    assert limiter.allow("client-a", now=70.1) == (True, 0)


def test_rate_limiter_rejects_invalid_settings():
    with pytest.raises(ValueError):
        ProcessRateLimiter(limit=0)


def test_expensive_post_route_returns_429_and_retry_after(monkeypatch):
    monkeypatch.setenv("BIORESEARCH_API_RATE_LIMIT_PER_MINUTE", "1")
    app = FastAPI()
    app.add_middleware(ExpensiveRouteRateLimitMiddleware)

    @app.post("/runs")
    def create_run():
        return {"accepted": True}

    with TestClient(app) as client:
        assert client.post("/runs").status_code == 200
        limited = client.post("/runs")
        assert limited.status_code == 429
        assert int(limited.headers["retry-after"]) > 0
