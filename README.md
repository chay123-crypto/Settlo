# Settlo - AI Settlement Reconciliation & Exception Analyst

> Automated multi-source reconciliation, bounded AI exception analysis, and forward cash liquidity forecasting for finance operations.

Live demo: https://settlo.streamlit.app/

## Executive Summary

Merchant orders, pay transactions, bank settlement credits, and refunds must agree before finance teams can close reconciliation work. Settlo combines a deterministic reconciliation engine, an auditable exception taxonomy, a bounded agent, and a forward cash forecaster.

### Key Highlights

- Deterministic reconciliation using integer `paise` amounts.
- Priority-ordered rule chain in `backend/matcher.py`.
- 12-code exception taxonomy in `backend/classifier.py`.
- Bounded AI assistant with read-only evidence tools.
- 14-day forward cash liquidity forecasting.
- Razorpay Settlements API client for test mode, with a local mock fallback.
- Custom CSV upload in the Streamlit frontend.

**Metrics are on a synthetic batch with injected, labeled scenarios and do not represent real-world accuracy.**

## System Architecture

```text
CSV inputs
  Orders -> Validation -> Priority-ordered reconcile() rule chain
  Payments       |          |
  Settlements    |          +-> Exact order-ID match
  Refunds        |              - duplicate payment
                 |              - duplicate settlement
                 |              - amount/fee/tax/currency checks
                 |              - delayed settlement evidence
                 |              - exact or refund-adjusted match
                 |
                 +-> If no order-ID candidate exists:
                     composite date +/- 3 days + gross amount fallback
                     - single candidate -> probable match
                     - multiple candidates -> ambiguous match
                     - no candidate -> unmatched

Validated decisions -> classify() -> one fixed exception code
                   -> batch results + audit CSV
                   -> forecaster + bounded agent
```

The pipeline first validates each order row. `matcher.reconcile()` then applies a priority-ordered chain of rules and returns the first applicable decision. The composite date-and-gross-amount window is the fallback only when no exact order-ID payment candidate exists; it is not a separate fourth reconciliation pass.

## Ground-Truth Benchmark Results

The independent evaluation script merges `scripts/scenario_manifest.csv` with batch results. The benchmark is synthetic and does not claim real-world accuracy.

```text
============================================================
BATCH: batch_75404619
============================================================
Total input records:        192
Invalid rows:                8
Eligible records:            184
Exact matches:               142
Probable matches:            0
Exception count:             50
------------------------------------------------------------
MATCHING CONFUSION MATRIX:
  True Positive (Match | Match):     142
  False Positive (Match | Non-Match): 0
  False Negative (Non-Match | Match): 0
  True Negative (Non-Match | Non-Match): 50
------------------------------------------------------------
Precision: 142/142 = 1.000
Recall:    142/142 = 1.000
Exception accuracy: 60/60 = 1.000
Match rate:          0.740
Manual review rate:  0.260
Processing duration: 2.731s
------------------------------------------------------------
EXCEPTION ACCURACY BREAKDOWN:
  AMBIGUOUS_MATCH: 6/6 (1.00)
  AMOUNT_MISMATCH: 8/8 (1.00)
  DELAYED_SETTLEMENT_FLAG_OPTIONAL: 10/10 (1.00)
  DUPLICATE_PAYMENT: 6/6 (1.00)
  FEE_MISMATCH_OR_TAX_MISMATCH: 12/12 (1.00)
  INPUT_VALIDATION_ERROR: 8/8 (1.00)
  MISSING_SETTLEMENT: 10/10 (1.00)
------------------------------------------------------------
```

## Tech Stack

- **Frontend:** Streamlit, Plotly
- **Backend:** FastAPI, Python 3.10+, Uvicorn
- **AI / LLM:** Groq (`llama-3.3-70b-versatile` default) or Anthropic via `LLM_PROVIDER` in `backend/config.py`, with a deterministic rule-based mock fallback when `LLM_API_KEY` is unset
- **Integrations:** Razorpay Settlements API in test mode, plus deterministic local mock data
- **Data:** Pandas and integer-paise CSV records
- **Testing:** Pytest
- **Coverage:** 39 tests passing; 50% combined (`pytest --cov=backend --cov=scripts`); 73% backend-only (`pytest --cov=backend`)

## 12-Code Exception Taxonomy

The benchmark currently exercises these taxonomy scenarios:

1. `MISSING_PAYMENT` - not exercised by the shipped benchmark
2. `MISSING_SETTLEMENT` - exercised
3. `AMOUNT_MISMATCH` - exercised
4. `FEE_MISMATCH` - exercised as `FEE_MISMATCH_OR_TAX_MISMATCH`
5. `TAX_MISMATCH` - exercised as `FEE_MISMATCH_OR_TAX_MISMATCH`
6. `DUPLICATE_PAYMENT` - exercised
7. `DUPLICATE_SETTLEMENT` - not exercised by the shipped benchmark
8. `REFUND_PENDING` - defined in `EXCEPTION_TAXONOMY`, not currently emitted by `matcher.reconcile()`
9. `DELAYED_SETTLEMENT` - defined in `EXCEPTION_TAXONOMY`; `matcher.reconcile()` attaches `delayed_settlement: True` and `delay_days` in `evidence` on matched records rather than emitting an exception code (exercised via `DELAYED_SETTLEMENT_FLAG_OPTIONAL`)
10. `AMBIGUOUS_MATCH` - exercised
11. `CURRENCY_MISMATCH` - not exercised by the shipped benchmark
12. `INPUT_VALIDATION_ERROR` - exercised

## Razorpay Integration

`backend/razorpay_client.py` implements a Razorpay Settlements API client for `GET /settlements` in Razorpay test mode. It uses tenacity retry/backoff for transient failures, separates authentication failures from retryable 408/429/5xx errors, applies request timeouts, and provides a deterministic mock fallback when credentials are absent.

The reconciliation pipeline currently reads the local CSV files in `data/input/`; it does not consume live API data during a batch run. `scripts/fetch_razorpay_live.py` can fetch settlements and write the existing `bank_settlements.csv` schema.

`POST /webhooks/razorpay` verifies `X-Razorpay-Signature` using HMAC-SHA256 over the raw request body and a configured `RAZORPAY_WEBHOOK_SECRET`. It deduplicates using Razorpay's `X-Razorpay-Event-Id` header (with a body-digest fallback), then stores event metadata in a SQLite ledger at `RAZORPAY_WEBHOOK_DB_PATH`. SQLite supports persistence and coordination between workers sharing that database file; multi-host deployments need a shared database. The endpoint currently records/acknowledges events but does not trigger reconciliation or update the CSV inputs. The FastAPI `GET /webhooks/razorpay/events` endpoint and Streamlit's **Razorpay Events** tab display recent event metadata.

For separate Streamlit and FastAPI deployments, set `BACKEND_API_URL` in the Streamlit environment (or Streamlit secrets) to the FastAPI origin, such as `https://api.example.com`. The dashboard then reads event metadata from the FastAPI endpoint instead of its local SQLite file. Set `RAZORPAY_WEBHOOK_DB_PATH` on the FastAPI service to a durable path.

## Quick Start

### Prerequisites

- Python 3.10+
- Git

### Installation

```powershell
git clone https://github.com/chay123-crypto/Settlo.git
cd Settlo
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Environment

```powershell
copy .env.example .env
```

To enable Groq (or set `LLM_PROVIDER=anthropic` for Anthropic; if `LLM_API_KEY` is omitted, the agent uses rule-based mock mode):

```env
LLM_API_KEY=gsk_your_groq_api_key_here
LLM_PROVIDER=groq
LLM_MODEL=llama-3.3-70b-versatile
```

To enable Razorpay test-mode API access:

```env
RAZORPAY_KEY_ID=rzp_test_your_key_id
RAZORPAY_KEY_SECRET=your_key_secret
```

Without credentials, mock mode is used for local API behavior.

## Run the Application

Streamlit:

```powershell
streamlit run frontend/streamlit_app.py
```

FastAPI:

```powershell
uvicorn backend.main:app --reload --port 8000
```

Benchmark:

```powershell
python scripts/evaluate.py
```

Tests:

```powershell
pytest
pytest --cov=backend --cov=scripts --cov-report=term-missing
pytest --cov=backend --cov-report=term-missing
```

## Local Benchmark Results

Measured locally on Windows 11 (Python 3.14.3, Intel i5-8250U, 16 GB RAM) using deterministic synthetic batches (`SEED = 99`, zero LLM calls, 5 runs per size) via `bench/bench_reconcile.py`. Keeping one `AuditLogger` file handle open per batch (`backend/audit.py`, `backend/pipeline.py`) reduced audit I/O overhead across runs. See [`bench/RESULTS.md`](bench/RESULTS.md) for full details.

| Batch Size | Before Median (s) | After Median (s) | After Throughput | Speedup | Peak Memory (MB) | Mismatches |
|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 14.6108 | **0.7309** | **1,368.19 rec/s** | **20.0x** | 3.19 (max 3.22) | 0 (`1.000` prec/rec/acc) |
| 10,000 | 221.6100 (1 run) | **39.1180** | **255.64 rec/s** | **5.7x** | 26.80 (max 26.83) | 0 (`1.000` prec/rec/acc) |

- **Remaining bottleneck:** `reconcile()` in `backend/matcher.py` uses $O(N^2)$ linear scans over payments, settlements, and refunds per order (a 100,000-record run was not completed under linear-scan scaling).

## Synthetic Data Generators

The shipped `data/input/*.csv` files are produced by `scripts/generate_realistic_data.py`, which seeds its randomness and writes the four reconciliation inputs plus `scripts/scenario_manifest.csv`.

## Project Structure

```text
Settlo/
├── backend/
│   ├── main.py
│   ├── pipeline.py
│   ├── matcher.py
│   ├── classifier.py
│   ├── validation.py
│   ├── agent.py
│   ├── agent_tools.py
│   ├── forecaster.py
│   ├── razorpay_client.py
│   ├── evaluation.py
│   └── audit.py
├── frontend/
│   └── streamlit_app.py
├── scripts/
│   ├── generate_realistic_data.py
│   ├── evaluate.py
│   ├── fetch_razorpay_live.py
│   └── scenario_manifest.csv
├── tests/
├── data/input/
├── data/output/
├── .github/workflows/
└── requirements.txt
```

## License

Distributed under the MIT License. See [LICENSE](LICENSE).
