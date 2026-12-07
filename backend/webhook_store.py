import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def record_webhook_event(
    db_path: str,
    event_id: str,
    event_type: str,
    body_sha256: str,
) -> bool:
    """Persist webhook metadata; return False when the event ID already exists."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(path, timeout=30)) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS razorpay_webhook_events (
                    event_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    body_sha256 TEXT NOT NULL,
                    received_at TEXT NOT NULL
                )
                """
            )
            cursor = connection.execute(
                """
                INSERT INTO razorpay_webhook_events
                    (event_id, event_type, body_sha256, received_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(event_id) DO NOTHING
                """,
                (
                    event_id,
                    event_type,
                    body_sha256,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            inserted = cursor.rowcount == 1
    return inserted
