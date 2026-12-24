"""Deterministic reconciliation benchmark for Settlo (1,000 / 10,000 / 100,000 records).

Generates synthetic batches with fixed seed (99) using the same scenario mix
as scripts/generate_realistic_data.py, times deterministic `run_batch()`
(zero LLM calls) across 5 runs per batch size with `tracemalloc` peak memory,
and checks outputs against the labelled scenario manifest.
"""

import argparse
import math
import random
import shutil
import statistics
import sys
import time
import tracemalloc
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.evaluation import calculate_evaluation_metrics  # noqa: E402
from backend.pipeline import run_batch  # noqa: E402

SEED = 99
BASE_DATE = datetime(2026, 7, 1)

CATEGORIES = {
    "ecommerce_grocery": (50000, 300000),
    "ecommerce_clothing": (80000, 800000),
    "electronics": (500000, 8000000),
    "travel_booking": (150000, 2500000),
    "saas_subscription": (99900, 999900),
    "food_delivery": (20000, 80000),
    "education": (200000, 3000000),
}
FIRST_NAMES = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Saanvi", "Aanya", "Riya", "Rahul", "Priya"]
LAST_NAMES = ["Sharma", "Verma", "Patel", "Singh", "Kumar", "Gupta", "Mehta", "Nair", "Reddy", "Das"]


def _rand_name(rng: random.Random) -> str:
    return f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"


def _realistic_fee(rng: random.Random, gross: int) -> tuple[int, int]:
    fee = max(round(gross * 0.02) + rng.choice([-1, 0, 0, 0, 1]), 0)
    tax = max(round(fee * 0.18) + rng.choice([-1, 0, 0, 1]), 0)
    return fee, tax


def _rand_gross(rng: random.Random) -> int:
    lo, hi = CATEGORIES[rng.choice(list(CATEGORIES.keys()))]
    raw = rng.randint(lo // 100, hi // 100) * 100
    noise = rng.choice([0, 0, 0, 100, 200, 500, 900, 1900, 4900, 9900])
    return raw + noise


def _settlement_date(rng: random.Random, payment_dt: datetime) -> datetime:
    lag = rng.choices([1, 2, 3, 4], weights=[0.4, 0.35, 0.15, 0.1])[0]
    dt = payment_dt + timedelta(days=lag)
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt


def generate_batch(total_records: int, data_dir: Path, manifest_path: Path, seed: int = SEED) -> None:
    rng = random.Random(seed)
    data_dir.mkdir(parents=True, exist_ok=True)

    # Proportions matching scripts/generate_realistic_data.py (~192 records):
    # clean=120, refund=22, delayed=10, missing_sett=10, amt_mismatch=8,
    # fee_tax=12 (6+6), dup_pay=6, invalid=8, ambiguous=6 (scaled to exact total_records)
    weights = [
        ("clean", 120),
        ("refund", 22),
        ("delayed", 10),
        ("missing_settlement", 10),
        ("amount_mismatch", 8),
        ("fee_mismatch", 6),
        ("tax_mismatch", 6),
        ("duplicate_payment", 6),
        ("invalid_row", 8),
        ("ambiguous_composite", 6),
    ]
    w_sum = sum(w for _, w in weights)
    counts = {k: int(total_records * w / w_sum) for k, w in weights}
    counts["clean"] += total_records - sum(counts.values())

    orders, payments, bank, refunds, manifest = [], [], [], [], []
    seq = 0

    def next_ids():
        nonlocal seq
        seq += 1
        oid = f"ORD-{202607000000 + seq}"
        rorder = f"order_{seq:07d}"
        pay_id = f"pay_{seq:07d}"
        sett_id = f"setl_{seq:07d}"
        return oid, rorder, pay_id, sett_id

    for _ in range(counts["clean"]):
        oid, rorder, pay_id, sett_id = next_ids()
        gross = _rand_gross(rng)
        fee, tax = _realistic_fee(rng, gross)
        net = gross - fee - tax
        dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
        sdt = _settlement_date(rng, dt)
        orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": gross, "currency": "INR", "expected_status": "paid"})
        payments.append({"payment_id": pay_id, "order_id": rorder, "settlement_id": sett_id, "transaction_type": "payment", "payment_date": dt.date().isoformat(), "gross_amount_paise": gross, "fee_paise": fee, "tax_paise": tax, "net_amount_paise": net, "payment_status": "captured"})
        bank.append({"bank_reference": f"UTR{rng.randint(10**11, 10**12 - 1)}", "settlement_id": sett_id, "credit_date": sdt.date().isoformat(), "credited_amount_paise": net, "currency": "INR", "bank_status": "credited"})
        manifest.append({"record_id": oid, "injected_scenario": "clean_exact_match", "expected_match_status": "EXACT_MATCH", "expected_exception_type": ""})

    for _ in range(counts["refund"]):
        oid, rorder, pay_id, sett_id = next_ids()
        gross = _rand_gross(rng)
        fee, tax = _realistic_fee(rng, gross)
        net = gross - fee - tax
        ref_amt = round(gross * rng.choice([0.25, 0.5, 1.0]))
        dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
        sdt = _settlement_date(rng, dt)
        orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": gross, "currency": "INR", "expected_status": "refunded"})
        payments.append({"payment_id": pay_id, "order_id": rorder, "settlement_id": sett_id, "transaction_type": "payment", "payment_date": dt.date().isoformat(), "gross_amount_paise": gross, "fee_paise": fee, "tax_paise": tax, "net_amount_paise": net, "payment_status": "captured"})
        bank.append({"bank_reference": f"UTR{rng.randint(10**11, 10**12 - 1)}", "settlement_id": sett_id, "credit_date": sdt.date().isoformat(), "credited_amount_paise": net - ref_amt, "currency": "INR", "bank_status": "credited"})
        refunds.append({"refund_id": f"rfnd_{seq:07d}", "payment_id": pay_id, "refund_date": (dt + timedelta(days=1)).date().isoformat(), "refund_amount_paise": ref_amt, "refund_status": "processed"})
        manifest.append({"record_id": oid, "injected_scenario": "refund_adjusted_match", "expected_match_status": "EXACT_MATCH_AFTER_REFUND", "expected_exception_type": ""})

    for _ in range(counts["delayed"]):
        oid, rorder, pay_id, sett_id = next_ids()
        gross = _rand_gross(rng)
        fee, tax = _realistic_fee(rng, gross)
        net = gross - fee - tax
        dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
        sdt = dt + timedelta(days=rng.randint(6, 10))
        orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": gross, "currency": "INR", "expected_status": "paid"})
        payments.append({"payment_id": pay_id, "order_id": rorder, "settlement_id": sett_id, "transaction_type": "payment", "payment_date": dt.date().isoformat(), "gross_amount_paise": gross, "fee_paise": fee, "tax_paise": tax, "net_amount_paise": net, "payment_status": "captured"})
        bank.append({"bank_reference": f"UTR{rng.randint(10**11, 10**12 - 1)}", "settlement_id": sett_id, "credit_date": sdt.date().isoformat(), "credited_amount_paise": net, "currency": "INR", "bank_status": "credited"})
        manifest.append({"record_id": oid, "injected_scenario": "delayed_settlement", "expected_match_status": "EXACT_MATCH", "expected_exception_type": "DELAYED_SETTLEMENT_FLAG_OPTIONAL"})

    for _ in range(counts["missing_settlement"]):
        oid, rorder, pay_id, sett_id = next_ids()
        gross = _rand_gross(rng)
        fee, tax = _realistic_fee(rng, gross)
        net = gross - fee - tax
        dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
        orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": gross, "currency": "INR", "expected_status": "paid"})
        payments.append({"payment_id": pay_id, "order_id": rorder, "settlement_id": sett_id, "transaction_type": "payment", "payment_date": dt.date().isoformat(), "gross_amount_paise": gross, "fee_paise": fee, "tax_paise": tax, "net_amount_paise": net, "payment_status": "captured"})
        manifest.append({"record_id": oid, "injected_scenario": "missing_settlement", "expected_match_status": "MISSING_SETTLEMENT", "expected_exception_type": "MISSING_SETTLEMENT"})

    for _ in range(counts["amount_mismatch"]):
        oid, rorder, pay_id, sett_id = next_ids()
        gross = _rand_gross(rng)
        fee, tax = _realistic_fee(rng, gross)
        net = gross - fee - tax
        shortfall = rng.choice([1000, 2500, 5000, 10000])
        dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
        sdt = _settlement_date(rng, dt)
        orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": gross, "currency": "INR", "expected_status": "paid"})
        payments.append({"payment_id": pay_id, "order_id": rorder, "settlement_id": sett_id, "transaction_type": "payment", "payment_date": dt.date().isoformat(), "gross_amount_paise": gross, "fee_paise": fee, "tax_paise": tax, "net_amount_paise": net, "payment_status": "captured"})
        bank.append({"bank_reference": f"UTR{rng.randint(10**11, 10**12 - 1)}", "settlement_id": sett_id, "credit_date": sdt.date().isoformat(), "credited_amount_paise": net - shortfall, "currency": "INR", "bank_status": "credited"})
        manifest.append({"record_id": oid, "injected_scenario": "amount_mismatch", "expected_match_status": "AMOUNT_MISMATCH", "expected_exception_type": "AMOUNT_MISMATCH"})

    for kind in ("fee_mismatch", "tax_mismatch"):
        for _ in range(counts[kind]):
            oid, rorder, pay_id, sett_id = next_ids()
            gross = _rand_gross(rng)
            fee, tax = _realistic_fee(rng, gross)
            net = gross - fee - tax
            dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
            sdt = _settlement_date(rng, dt)
            reported_fee = fee + 500 if kind == "fee_mismatch" else 0
            reported_tax = tax + 200 if kind == "tax_mismatch" else tax
            orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": gross, "currency": "INR", "expected_status": "paid"})
            payments.append({"payment_id": pay_id, "order_id": rorder, "settlement_id": sett_id, "transaction_type": "payment", "payment_date": dt.date().isoformat(), "gross_amount_paise": gross, "fee_paise": reported_fee, "tax_paise": reported_tax, "net_amount_paise": net, "payment_status": "captured"})
            bank.append({"bank_reference": f"UTR{rng.randint(10**11, 10**12 - 1)}", "settlement_id": sett_id, "credit_date": sdt.date().isoformat(), "credited_amount_paise": net, "currency": "INR", "bank_status": "credited"})
            manifest.append({"record_id": oid, "injected_scenario": kind, "expected_match_status": "FEE_MISMATCH" if kind == "fee_mismatch" else "TAX_MISMATCH", "expected_exception_type": "FEE_MISMATCH_OR_TAX_MISMATCH"})

    for _ in range(counts["duplicate_payment"]):
        oid, rorder, pay_id, sett_id = next_ids()
        gross = _rand_gross(rng)
        fee, tax = _realistic_fee(rng, gross)
        net = gross - fee - tax
        dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
        sdt = _settlement_date(rng, dt)
        orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": gross, "currency": "INR", "expected_status": "paid"})
        for k in range(2):
            payments.append({"payment_id": f"{pay_id}_{k}", "order_id": rorder, "settlement_id": f"{sett_id}_{k}", "transaction_type": "payment", "payment_date": dt.date().isoformat(), "gross_amount_paise": gross, "fee_paise": fee, "tax_paise": tax, "net_amount_paise": net, "payment_status": "captured"})
            bank.append({"bank_reference": f"UTR{rng.randint(10**11, 10**12 - 1)}", "settlement_id": f"{sett_id}_{k}", "credit_date": sdt.date().isoformat(), "credited_amount_paise": net, "currency": "INR", "bank_status": "credited"})
        manifest.append({"record_id": oid, "injected_scenario": "duplicate_payment", "expected_match_status": "DUPLICATE_PAYMENT", "expected_exception_type": "DUPLICATE_PAYMENT"})

    for idx in range(counts["invalid_row"]):
        oid, rorder, _, _ = next_ids()
        dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
        bad_gross = -50000 if idx % 2 == 0 else "NOT_A_NUMBER"
        orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": bad_gross, "currency": "INR", "expected_status": "paid"})
        manifest.append({"record_id": oid, "injected_scenario": "invalid_row", "expected_match_status": "INPUT_VALIDATION_ERROR", "expected_exception_type": "INPUT_VALIDATION_ERROR"})

    for _ in range(counts["ambiguous_composite"]):
        oid, rorder, pay_id, sett_id = next_ids()
        gross = _rand_gross(rng)
        fee, tax = _realistic_fee(rng, gross)
        net = gross - fee - tax
        dt = BASE_DATE + timedelta(days=rng.randint(0, 45))
        orders.append({"merchant_order_id": oid, "razorpay_order_id": rorder, "customer_ref": _rand_name(rng), "order_date": dt.date().isoformat(), "gross_amount_paise": gross, "currency": "INR", "expected_status": "paid"})
        for k in range(2):
            pdt = dt + timedelta(days=1)
            sdt = _settlement_date(rng, pdt)
            payments.append({"payment_id": f"{pay_id}_{k}", "order_id": "", "settlement_id": f"{sett_id}_{k}", "transaction_type": "payment", "payment_date": pdt.date().isoformat(), "gross_amount_paise": gross, "fee_paise": fee, "tax_paise": tax, "net_amount_paise": net, "payment_status": "captured"})
            bank.append({"bank_reference": f"UTR{rng.randint(10**11, 10**12 - 1)}", "settlement_id": f"{sett_id}_{k}", "credit_date": sdt.date().isoformat(), "credited_amount_paise": net, "currency": "INR", "bank_status": "credited"})
        manifest.append({"record_id": oid, "injected_scenario": "ambiguous_composite", "expected_match_status": "AMBIGUOUS_MATCH", "expected_exception_type": "AMBIGUOUS_MATCH"})

    pd.DataFrame(orders).to_csv(data_dir / "orders.csv", index=False)
    pd.DataFrame(payments).to_csv(data_dir / "razorpay_transactions.csv", index=False)
    pd.DataFrame(bank).to_csv(data_dir / "bank_settlements.csv", index=False)
    pd.DataFrame(refunds).to_csv(data_dir / "refunds.csv", index=False)
    pd.DataFrame(manifest).to_csv(manifest_path, index=False)


def benchmark_size(size: int, runs: int = 5) -> None:
    bench_dir = Path(__file__).resolve().parent / f"_work_{size}"
    data_dir = bench_dir / "input"
    out_dir = bench_dir / "output"
    manifest_path = bench_dir / "manifest.csv"

    if bench_dir.exists():
        shutil.rmtree(bench_dir)
    generate_batch(size, data_dir, manifest_path)

    times = []
    peaks_mb = []
    last_results_path = None

    for run_idx in range(1, runs + 1):
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        tracemalloc.start()
        t0 = time.perf_counter()
        summary = run_batch(
            data_dir=str(data_dir),
            output_dir=str(out_dir),
            batch_id=f"bench_{size}_r{run_idx}",
        )
        elapsed = time.perf_counter() - t0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        times.append(elapsed)
        peaks_mb.append(peak_bytes / (1024 * 1024))
        last_results_path = summary["results_path"]
        print(f"  [size={size}] run {run_idx}/{runs}: {elapsed:.4f}s, peak={peaks_mb[-1]:.2f} MB", flush=True)

    med_time = statistics.median(times)
    med_peak = statistics.median(peaks_mb)
    max_peak = max(peaks_mb)
    rps = size / med_time

    results_df = pd.read_csv(last_results_path)
    manifest_df = pd.read_csv(manifest_path)
    metrics = calculate_evaluation_metrics(results_df, manifest_df)

    merged = results_df.merge(manifest_df, on="record_id", how="left")
    mismatches = merged[
        (merged["status"] != merged["expected_match_status"])
    ]

    print(f"=== SIZE={size} ({runs} runs) ===")
    print(f"runs_s={[round(t, 4) for t in times]}")
    print(f"median_s={med_time:.4f} records_per_sec={rps:.2f} median_peak_mb={med_peak:.2f} max_peak_mb={max_peak:.2f}")
    print(
        f"precision={metrics['precision']:.4f} ({metrics['correct_match_predictions']}/{metrics['all_match_predictions']}) "
        f"recall={metrics['recall']:.4f} ({metrics['correct_match_predictions']}/{metrics['all_true_matches']}) "
        f"exception_accuracy={metrics['exception_accuracy']:.4f} ({metrics['correct_exception']}/{metrics['exception_rows']}) "
        f"status_mismatches={len(mismatches)}"
    )
    if len(mismatches) > 0:
        print("Sample mismatches:")
        print(mismatches[["record_id", "injected_scenario", "status", "expected_match_status"]].head(10).to_string(index=False))

    shutil.rmtree(bench_dir, ignore_errors=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 10000, 100000])
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    for s in args.sizes:
        benchmark_size(s, runs=args.runs)
