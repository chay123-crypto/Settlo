from types import SimpleNamespace

import pytest
import requests

from frontend.webhook_events import fetch_webhook_events, resolve_backend_api_url


def test_fetch_webhook_events_calls_backend(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return [{"event_id": "evt-1", "event_type": "payment.captured"}]

    calls = {}

    def fake_get(url, params, timeout):
        calls.update(url=url, params=params, timeout=timeout)
        return FakeResponse()

    monkeypatch.setattr("frontend.webhook_events.requests.get", fake_get)
    events = fetch_webhook_events(
        "https://api.example.com/",
        "unused.sqlite3",
        limit=25,
        timeout=4,
    )

    assert events[0]["event_id"] == "evt-1"
    assert calls == {
        "url": "https://api.example.com/webhooks/razorpay/events",
        "params": {"limit": 25},
        "timeout": 4,
    }


def test_fetch_webhook_events_uses_local_ledger_when_backend_url_is_unset(
    monkeypatch,
):
    expected = [{"event_id": "evt-local"}]
    monkeypatch.setattr(
        "frontend.webhook_events.list_webhook_events",
        lambda path, limit: expected,
    )

    events = fetch_webhook_events("", "events.sqlite3", limit=10)

    assert events == expected


def test_fetch_webhook_events_surfaces_http_failures(monkeypatch):
    def failed_get(url, params, timeout):
        raise requests.ConnectionError("backend unavailable")

    monkeypatch.setattr("frontend.webhook_events.requests.get", failed_get)

    with pytest.raises(requests.ConnectionError, match="backend unavailable"):
        fetch_webhook_events("https://api.example.com", "unused.sqlite3")


def test_fetch_webhook_events_rejects_unexpected_api_shape(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"events": []}

    monkeypatch.setattr(
        "frontend.webhook_events.requests.get",
        lambda *args, **kwargs: FakeResponse(),
    )

    with pytest.raises(ValueError, match="unexpected response"):
        fetch_webhook_events("https://api.example.com", "unused.sqlite3")


def test_backend_url_resolution_handles_settings_without_new_field():
    assert resolve_backend_api_url({}, SimpleNamespace()) == ""


def test_backend_url_resolution_prefers_streamlit_secret():
    settings = SimpleNamespace(backend_api_url="https://default.example.com")
    secrets = {"BACKEND_API_URL": "https://api.example.com"}

    assert resolve_backend_api_url(secrets, settings) == "https://api.example.com"
