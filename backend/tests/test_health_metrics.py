import app.api.v1.endpoints.health as health_module
from tests.conftest import API, FakeRedis


async def test_liveness(client):
    response = await client.get(f"{API}/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_all_ok(client, monkeypatch):
    monkeypatch.setattr(health_module, "get_redis", lambda: FakeRedis())
    response = await client.get(f"{API}/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    components = {c["name"]: c["ok"] for c in body["components"]}
    assert components == {"database": True, "redis": True, "storage": True}


async def test_readiness_degraded_when_redis_down(client, monkeypatch):
    monkeypatch.setattr(health_module, "get_redis", lambda: FakeRedis(healthy=False))
    response = await client.get(f"{API}/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    redis = next(c for c in body["components"] if c["name"] == "redis")
    assert redis["ok"] is False
    assert redis["detail"]


async def test_prometheus_metrics_endpoint(client):
    await client.get(f"{API}/health/live")  # generate some traffic
    response = await client.get("/metrics")
    assert response.status_code == 200
    assert "http_requests_total" in response.text
    assert "http_request_duration_seconds" in response.text


async def test_request_id_header_present(client):
    response = await client.get(f"{API}/health/live")
    assert "x-request-id" in response.headers
