import hashlib
import hmac
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from backend.main import app
from backend.webhook_store import record_webhook_event


client = TestClient(app)


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_valid_webhook_uses_razorpay_event_id_header(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    monkeypatch.setattr(
        "backend.config.settings.razorpay_webhook_db_path",
        str(tmp_path / "webhooks.sqlite3"),
    )
    body = b'{"event":"settlement.processed"}'
    response = client.post(
        "/webhooks/razorpay",
        content=body,
        headers={
            "X-Razorpay-Signature": sign(body, "test-secret"),
            "X-Razorpay-Event-Id": "evt-valid",
        },
    )
    assert response.status_code == 200
    assert response.json() == {"status": "accepted", "event_id": "evt-valid"}


def test_invalid_webhook_signature(monkeypatch):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    body = b'{"event":"settlement.processed","event_id":"evt-invalid"}'
    response = client.post(
        "/webhooks/razorpay",
        content=body,
        headers={"X-Razorpay-Signature": "bad-signature"},
    )
    assert response.status_code == 400


def test_same_event_type_with_different_event_ids_is_not_duplicate(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    monkeypatch.setattr(
        "backend.config.settings.razorpay_webhook_db_path",
        str(tmp_path / "webhooks.sqlite3"),
    )
    body = b'{"event":"payment.captured"}'
    signature = sign(body, "test-secret")
    results = [
        client.post(
            "/webhooks/razorpay",
            content=body,
            headers={
                "X-Razorpay-Signature": signature,
                "X-Razorpay-Event-Id": event_id,
            },
        )
        for event_id in ("evt-one", "evt-two")
    ]

    assert [response.json()["status"] for response in results] == [
        "accepted",
        "accepted",
    ]


def test_duplicate_webhook_is_persisted_in_database(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    monkeypatch.setattr(
        "backend.config.settings.razorpay_webhook_db_path",
        str(tmp_path / "webhooks.sqlite3"),
    )
    body = b'{"event":"payment.captured"}'
    headers = {
        "X-Razorpay-Signature": sign(body, "test-secret"),
        "X-Razorpay-Event-Id": "evt-duplicate",
    }

    first = client.post("/webhooks/razorpay", content=body, headers=headers)
    second = client.post("/webhooks/razorpay", content=body, headers=headers)

    assert first.json()["status"] == "accepted"
    assert second.json()["status"] == "duplicate"
    with closing(sqlite3.connect(tmp_path / "webhooks.sqlite3")) as connection:
        row = connection.execute(
            "SELECT event_id, event_type FROM razorpay_webhook_events"
        ).fetchone()
    assert row == ("evt-duplicate", "payment.captured")


def test_missing_event_id_header_uses_body_digest_not_event_type(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    monkeypatch.setattr(
        "backend.config.settings.razorpay_webhook_db_path",
        str(tmp_path / "webhooks.sqlite3"),
    )
    bodies = [
        b'{"event":"payment.captured","payload":{"payment_id":"pay-one"}}',
        b'{"event":"payment.captured","payload":{"payment_id":"pay-two"}}',
    ]

    responses = [
        client.post(
            "/webhooks/razorpay",
            content=body,
            headers={"X-Razorpay-Signature": sign(body, "test-secret")},
        )
        for body in bodies
    ]

    assert [response.json()["status"] for response in responses] == [
        "accepted",
        "accepted",
    ]


def test_non_ascii_signature_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    monkeypatch.setattr(
        "backend.config.settings.razorpay_webhook_db_path",
        str(tmp_path / "webhooks.sqlite3"),
    )
    body = b'{"event":"payment.captured"}'
    response = client.post(
        "/webhooks/razorpay",
        content=body,
        headers={
            "X-Razorpay-Signature": b"\xe9",
            "X-Razorpay-Event-Id": "evt-bad-signature",
        },
    )
    assert response.status_code == 400


def test_webhook_events_api_returns_recent_metadata(monkeypatch, tmp_path):
    database_path = str(tmp_path / "webhooks.sqlite3")
    monkeypatch.setattr(
        "backend.config.settings.razorpay_webhook_db_path",
        database_path,
    )
    record_webhook_event(database_path, "evt-ui", "payment.captured", "digest")

    response = client.get("/webhooks/razorpay/events")

    assert response.status_code == 200
    assert response.json()[0]["event_id"] == "evt-ui"
    assert response.json()[0]["event_type"] == "payment.captured"
    assert "body_sha256" not in response.json()[0]


def test_webhook_events_api_rejects_invalid_limit():
    response = client.get("/webhooks/razorpay/events?limit=0")
    assert response.status_code == 422
