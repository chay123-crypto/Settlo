import hashlib
import hmac

from fastapi.testclient import TestClient

from backend.main import app
from backend.main import _processed_webhook_event_ids


client = TestClient(app)


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_valid_webhook(monkeypatch):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    body = b'{"event":"settlement.processed","event_id":"evt-valid"}'
    response = client.post(
        "/webhooks/razorpay",
        content=body,
        headers={"X-Razorpay-Signature": sign(body, "test-secret")},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "accepted"
    _processed_webhook_event_ids.discard("evt-valid")


def test_invalid_webhook_signature(monkeypatch):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    body = b'{"event":"settlement.processed","event_id":"evt-invalid"}'
    response = client.post(
        "/webhooks/razorpay",
        content=body,
        headers={"X-Razorpay-Signature": "bad-signature"},
    )
    assert response.status_code == 400


def test_duplicate_webhook(monkeypatch):
    monkeypatch.setattr("backend.config.settings.razorpay_webhook_secret", "test-secret")
    body = b'{"event":"settlement.processed","event_id":"evt-duplicate"}'
    signature = sign(body, "test-secret")
    first = client.post(
        "/webhooks/razorpay", content=body,
        headers={"X-Razorpay-Signature": signature},
    )
    second = client.post(
        "/webhooks/razorpay", content=body,
        headers={"X-Razorpay-Signature": signature},
    )
    assert first.json()["status"] == "accepted"
    assert second.json()["status"] == "duplicate"
    _processed_webhook_event_ids.discard("evt-duplicate")
