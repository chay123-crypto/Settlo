from collections.abc import Mapping

import requests

from backend.webhook_store import list_webhook_events


def resolve_backend_api_url(
    secret_values: Mapping[str, str],
    settings: object,
) -> str:
    """Resolve Streamlit secret first, tolerating older settings objects."""
    default_url = getattr(settings, "backend_api_url", "")
    return secret_values.get("BACKEND_API_URL", default_url) or default_url


def fetch_webhook_events(
    backend_api_url: str,
    local_db_path: str,
    limit: int = 100,
    timeout: int = 20,
) -> list[dict]:
    """Fetch event metadata from FastAPI, or use the local ledger when unset."""
    if not backend_api_url.strip():
        return list_webhook_events(local_db_path, limit=limit)

    endpoint = f"{backend_api_url.rstrip('/')}/webhooks/razorpay/events"
    response = requests.get(endpoint, params={"limit": limit}, timeout=timeout)
    response.raise_for_status()
    events = response.json()
    if not isinstance(events, list) or not all(isinstance(event, dict) for event in events):
        raise ValueError("Webhook events API returned an unexpected response.")
    return events
