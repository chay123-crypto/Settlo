# Settlo Deterministic Reconciliation Benchmark Results

## Environment

- **OS:** Microsoft Windows 11 Home Single Language (Build 22000)
- **CPU:** Intel(R) Core(TM) i5-8250U @ 1.60GHz (4 cores, 8 logical processors)
- **RAM:** 16,249 MB (~16 GB)
- **Python:** 3.14.3
- **Mode:** Deterministic batch reconciliation (`backend.pipeline.run_batch`, zero LLM calls, no Razorpay/email network calls)

## Dataset Generation

Generated deterministically with `bench/bench_reconcile.py` (`SEED = 99`), matching the 9 scenario proportions of `scripts/generate_realistic_data.py`:
- Clean exact matches, refund-adjusted matches, delayed settlements, missing settlements, amount mismatches, fee mismatches, tax mismatches, duplicate payments, invalid rows, and ambiguous composite matches.

## Exact Commands

```powershell
# 1,000 records (5 runs)
python -u bench/bench_reconcile.py --sizes 1000 --runs 5

# 10,000 records (1 run)
python -u bench/bench_reconcile.py --sizes 10000 --runs 1

# Stage breakdown on 1,000 records
python -u bench/profile_stages.py
```

## Raw Results

### `run_batch()` Timing, Throughput & Peak Traced Memory (`tracemalloc`)

| Batch Size | Runs Completed | Run Times (s) | Median Time (s) | Throughput (records/s) | Median Peak Memory (MB) | Max Peak Memory (MB) |
|---:|---:|---|---:|---:|---:|---:|
| 1,000 | 5 | `[14.6108, 16.0333, 13.5288, 14.5710, 17.1668]` | **14.6108** | **68.44** | **2.95** | **2.98** |
| 10,000 | 1 | `[221.6100]` | **221.6100** | **45.12** | **26.60** | **26.60** |
| 100,000 | 0 | Not completed (blocked by bottlenecks below) | — | — | — | — |

> Note on 10,000 and 100,000 runs: At 10,000 records, a single `run_batch()` execution took `221.61s` (~3.7 min), so 1 run was completed instead of 5. At 100,000 records, `run_batch()` was not run to completion because the unindexed $O(N^2)$ scans in `reconcile()` plus per-row `AuditLogger.log()` file open/close calls make a single 100k run infeasible within a normal local test window without modifying application code.

### Accuracy Against Labelled Scenario Manifest

| Batch Size | Precision | Recall | Exception Accuracy | Status Mismatches |
|---:|---|---|---|---:|
| 1,000 | `1.0000` (`757/757`) | `1.0000` (`757/757`) | `1.0000` (`292/292`) | **0** |
| 10,000 | `1.0000` (`7525/7525`) | `1.0000` (`7525/7525`) | `1.0000` (`2970/2970`) | **0** |

### Stage-by-Stage Breakdown (`bench/profile_stages.py`, 1,000 records)

```text
size=1000 load=0.1163s validate=0.0200s reconcile=0.3822s classify=0.0017s audit_log=14.1243s
```

## Identified Bottlenecks (Not Modified)

1. **Per-record file open/write/close in `AuditLogger.log()` (`backend/audit.py:21-25`, called from `backend/pipeline.py`):** Opens and closes `audit_log.csv` on every single order (`14.1243s` out of `14.64s` at 1,000 records = **96.5%** of runtime on Windows NTFS). Keeping a buffered file handle open for the batch (or batch-writing) would eliminate this overhead.
2. **$O(N^2)$ linear scans inside `reconcile()` (`backend/matcher.py:42,51,128`):** For every order, `reconcile()` linearly scans all `payments`, `settlements`, and `refunds` lists—and when no `order_id` matches, linearly scans all `payments` a second time for the composite date/amount window. Pre-indexing `payments` by `order_id`, `settlements` by `settlement_id`, `refunds` by `payment_id`, and unlinked `payments` by date/amount would reduce matching from $O(N^2)$ to $O(N)$.
3. **Hardcoded `scripts/scenario_manifest.csv` evaluation in `run_batch()` (`backend/pipeline.py:131-140`):** Every production/benchmark batch attempts to read and merge `scripts/scenario_manifest.csv` even when running on a different dataset.

## Post-Fix Results (`AuditLogger` Single Open Handle Per Batch)

Updated `backend/audit.py` and `backend/pipeline.py` to keep one `AuditLogger` file handle open per batch via context manager (`__enter__`/`__exit__`), flushing and closing even on failure, while keeping `reconcile()` untouched.

```powershell
pytest -p no:flask -q                              # 39 passed in 6.62s
python -u bench/bench_reconcile.py --sizes 1000 --runs 5
python -u bench/bench_reconcile.py --sizes 10000 --runs 5
```

| Batch Size | Runs | Before Median (s) | After Median (s) | Before Throughput | After Throughput | Speedup | After Peak Memory (MB) | Status Mismatches |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 5 | 14.6108 | **0.7309** | 68.44 rec/s | **1,368.19 rec/s** | **20.0x** | 3.19 (max 3.22) | 0 |
| 10,000 | 5 (1 before) | 221.6100 | **39.1180** | 45.12 rec/s | **255.64 rec/s** | **5.7x** | 26.80 (max 26.83) | 0 |

- `1,000` run times (s): `[0.8132, 0.7194, 0.7309, 0.7286, 0.8095]`
- `10,000` run times (s): `[39.0186, 39.1180, 38.9378, 41.3180, 43.7669]`
