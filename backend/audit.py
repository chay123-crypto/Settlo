"""
Append-only audit log. Kept intentionally simple: one CSV row per event.
(A hash-linked tamper-evident chain is a reasonable future upgrade, but
isn't needed to demonstrate the audit-trail concept for a submission.)
"""
import csv
import os
from datetime import datetime, timezone


class AuditLogger:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_header = not os.path.exists(path)
        self._file = open(path, "a", newline="")
        self._writer = csv.writer(self._file)
        if write_header:
            self._writer.writerow(
                ["timestamp", "batch_id", "record_id", "event_type", "detail"]
            )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def close(self):
        if self._file is not None:
            self._file.flush()
            self._file.close()
            self._file = None
            self._writer = None

    def log(self, batch_id: str, record_id: str, event_type: str, detail: str = ""):
        row = [datetime.now(timezone.utc).isoformat(), batch_id, record_id, event_type, detail]
        if self._writer is not None:
            self._writer.writerow(row)
        else:
            with open(self.path, "a", newline="") as f:
                csv.writer(f).writerow(row)
