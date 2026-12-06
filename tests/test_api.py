from fastapi.testclient import TestClient

from backend.main import app


client = TestClient(app)


def test_health_route():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_batches_run_route():
    response = client.post("/batches/run", params={"batch_id": "test_api_batch"})
    assert response.status_code == 200
    body = response.json()
    assert body["total_orders"] == 192
    assert body["exact_matches"] == 142


def test_agent_query_mock_route(monkeypatch):
    monkeypatch.setattr("backend.config.settings.llm_api_key", "")
    response = client.post(
        "/agent/query",
        json={"question": "Show the batch summary", "batch_id": "test_api_batch"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "MOCK"
