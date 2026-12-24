"""Measure stage-by-stage breakdown of Settlo's deterministic pipeline on 1,000 records."""

import shutil
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.audit import AuditLogger  # noqa: E402
from backend.classifier import classify  # noqa: E402
from backend.matcher import reconcile  # noqa: E402
from backend.normalization import normalize_currency, normalize_id  # noqa: E402
from backend.pipeline import _coerce_int_fields, _read_csv  # noqa: E402
from backend.validation import validate_order  # noqa: E402
from bench.bench_reconcile import generate_batch  # noqa: E402

if __name__ == "__main__":
    work = Path(__file__).resolve().parent / "_prof_1000"
    if work.exists():
        shutil.rmtree(work)
    data_dir = work / "input"
    out_dir = work / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    generate_batch(1000, data_dir, work / "manifest.csv")

    t0 = time.perf_counter()
    orders = _coerce_int_fields(_read_csv(data_dir / "orders.csv"), ["gross_amount_paise"])
    payments = _coerce_int_fields(_read_csv(data_dir / "razorpay_transactions.csv"), ["gross_amount_paise", "fee_paise", "tax_paise", "net_amount_paise"])
    settlements = _coerce_int_fields(_read_csv(data_dir / "bank_settlements.csv"), ["credited_amount_paise"])
    refunds = _coerce_int_fields(_read_csv(data_dir / "refunds.csv"), ["refund_amount_paise"])
    t_load = time.perf_counter() - t0

    t_val = 0.0
    t_rec = 0.0
    t_cls = 0.0
    t_aud = 0.0
    audit = AuditLogger(str(out_dir / "audit_log.csv"))

    for order in orders:
        record_id = order.get("merchant_order_id", "UNKNOWN")
        a = time.perf_counter()
        v = validate_order(order)
        b = time.perf_counter()
        t_val += b - a
        if not v.is_valid:
            c = time.perf_counter()
            audit.log("prof", record_id, "VALIDATION_FAILED", "; ".join(v.errors))
            t_aud += time.perf_counter() - c
            continue
        c = time.perf_counter()
        d = reconcile(order, payments, settlements, refunds)
        e = time.perf_counter()
        t_rec += e - c
        f = time.perf_counter()
        _ = classify(d)
        g = time.perf_counter()
        t_cls += g - f
        h = time.perf_counter()
        audit.log("prof", record_id, "RECONCILED", f"{d.status} via {d.rule_code}")
        t_aud += time.perf_counter() - h

    print(
        f"size=1000 load={t_load:.4f}s validate={t_val:.4f}s "
        f"reconcile={t_rec:.4f}s classify={t_cls:.4f}s audit_log={t_aud:.4f}s"
    )
    shutil.rmtree(work, ignore_errors=True)
