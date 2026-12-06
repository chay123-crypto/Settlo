import hashlib
import hmac

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

from . import agent as agent_module
from . import razorpay_client
from .config import settings
from .pipeline import run_batch

app = FastAPI(title="Settlo API", version="1.0.0")
_processed_webhook_event_ids = set()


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
    signature = request.headers.get("X-Razorpay-Signature", "")
    secret = settings.razorpay_webhook_secret
    if not secret:
        raise HTTPException(status_code=400, detail="Webhook secret is not configured")

    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=400, detail="Invalid webhook signature")

    payload = await request.json()
    event_id = payload.get("event_id") or payload.get("event") or ""
    if not event_id:
        raise HTTPException(status_code=400, detail="Missing webhook event ID")
    if event_id in _processed_webhook_event_ids:
        return {"status": "duplicate", "event_id": event_id}

    _processed_webhook_event_ids.add(event_id)
    return {"status": "accepted", "event_id": event_id}
