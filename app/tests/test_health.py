"""
app/tests/test_health.py
─────────────────────────
Stage 0 tests: verify the application scaffolding works end-to-end.

Tests:
    - GET /health returns 200 with expected shape
    - X-Request-ID header is echoed back in the response
    - Unknown routes return 404
    - Swagger UI is accessible
"""


def test_health_returns_ok(client):
    """Health endpoint must return status='ok'."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


def test_health_returns_app_name(client):
    """Health endpoint must include the application name."""
    response = client.get("/health")
    data = response.json()
    assert "app" in data
    assert len(data["app"]) > 0


def test_health_returns_version(client):
    """Health endpoint must include a version string."""
    response = client.get("/health")
    data = response.json()
    assert "version" in data
    assert len(data["version"]) > 0


def test_request_id_echoed_in_response_headers(client):
    """Middleware must echo X-Request-ID back in response headers."""
    custom_rid = "test-request-id-abc123"
    response = client.get("/health", headers={"X-Request-ID": custom_rid})
    assert response.headers.get("X-Request-ID") == custom_rid


def test_auto_generated_request_id_when_absent(client):
    """Middleware must generate an X-Request-ID when not provided by client."""
    response = client.get("/health")
    assert "X-Request-ID" in response.headers
    # Should be a non-empty UUID-like string
    assert len(response.headers["X-Request-ID"]) > 0


def test_unknown_route_returns_404(client):
    """Non-existent routes must return 404."""
    response = client.get("/this-route-does-not-exist")
    assert response.status_code == 404


def test_swagger_ui_accessible(client):
    """Swagger UI docs must be accessible at /docs."""
    response = client.get("/docs")
    assert response.status_code == 200


def test_openapi_schema_accessible(client):
    """OpenAPI JSON schema must be accessible at /openapi.json."""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert "openapi" in schema
    assert "paths" in schema
