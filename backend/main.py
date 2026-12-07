import hashlib
import hmac
import json

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

from . import agent as agent_module
from . import razorpay_client
from .config import settings
from .pipeline import run_batch
from .webhook_store import list_webhook_events, record_webhook_event

app = FastAPI(title="Settlo API", version="1.0.0")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/razorpay/status")
def razorpay_status():
    """Shows whether the app is in mock mode or hitting live Razorpay Test Mode."""
    return razorpay_client.connectivity_check()


@app.post("/batches/run")
def run(batch_id: str = None):
    try:
        return run_batch(batch_id=batch_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc))


class AgentQuery(BaseModel):
    question: str
    batch_id: str


@app.post("/agent/query")
def agent_query(payload: AgentQuery):
    try:
        return agent_module.ask(payload.question, payload.batch_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request):
    body = await request.body()
    signature = next(
        (
            value
            for name, value in request.scope["headers"]
            if name.lower() == b"x-razorpay-signature"
        ),
        b"",
    )
    secret = settings.razorpay_webhook_secret
    if not secret:
        raise HTTPException(status_code=400, detail="Webhook secret is not configured")

    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest().encode("ascii")
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=400, detail="Invalid webhook signature")

    try:
        payload = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON body") from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Webhook body must be a JSON object")

    event_header = next(
        (
            value
            for name, value in request.scope["headers"]
            if name.lower() == b"x-razorpay-event-id"
        ),
        b"",
    )
    try:
        event_id = event_header.decode("utf-8").strip() if event_header else ""
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Invalid webhook event ID header") from None

    if not event_id:
        payload_event_id = payload.get("event_id")
        event_id = (
            payload_event_id.strip()
            if isinstance(payload_event_id, str) and payload_event_id.strip()
            else hashlib.sha256(body).hexdigest()
        )

    event_type = payload.get("event")
    if not isinstance(event_type, str):
        event_type = ""
    inserted = record_webhook_event(
        settings.razorpay_webhook_db_path,
        event_id,
        event_type,
        hashlib.sha256(body).hexdigest(),
    )
    if not inserted:
        return {"status": "duplicate", "event_id": event_id}
    return {"status": "accepted", "event_id": event_id}


@app.get("/webhooks/razorpay/events")
def razorpay_webhook_events(limit: int = Query(default=100, ge=1, le=500)):
    return list_webhook_events(settings.razorpay_webhook_db_path, limit=limit)
