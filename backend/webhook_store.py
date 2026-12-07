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


def list_webhook_events(db_path: str, limit: int = 100) -> list[dict]:
    """Return recent webhook event metadata without exposing request bodies."""
    path = Path(db_path)
    if not path.is_file():
        return []

    with closing(sqlite3.connect(path, timeout=30)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT event_id, event_type, received_at
            FROM razorpay_webhook_events
            ORDER BY received_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]
