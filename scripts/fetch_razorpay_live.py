"""
Fetch Razorpay settlements and export them to the bank settlement CSV schema.
"""
import sys
import pandas as pd
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.razorpay_client import fetch_settlements

def main():
    print("Connecting to Razorpay Test API...")
    try:
        data = fetch_settlements(params={"count": 50})
        items = data.get("items", [])
        print(f"Successfully fetched {len(items)} settlements from Razorpay Test API!")
        rows = []
        for item in items:
            created_at = item.get("created_at")
            try:
                credit_date = datetime.fromtimestamp(int(created_at)).date().isoformat()
            except (TypeError, ValueError, OverflowError):
                credit_date = date.today().isoformat()
            rows.append({
                "bank_reference": item.get("utr") or "",
                "settlement_id": item.get("id") or "",
                "credit_date": credit_date,
                "credited_amount_paise": int(item.get("amount", 0)),
                "currency": "INR",
                "bank_status": item.get("status") or "unknown",
            })
        output_path = ROOT / "data" / "input" / "bank_settlements.csv"
        pd.DataFrame(rows, columns=[
            "bank_reference", "settlement_id", "credit_date",
            "credited_amount_paise", "currency", "bank_status",
        ]).to_csv(output_path, index=False)
        print(f"Wrote {len(rows)} settlement rows to {output_path}")
    except Exception as e:
        print(f"Error fetching from Razorpay API: {e}")

if __name__ == "__main__":
    main()
