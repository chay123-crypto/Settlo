from datetime import date

from backend.forecaster import forecast_cash
from backend.pipeline import run_batch


def test_forecaster_with_fixed_as_of_date(tmp_path):
    summary = run_batch(
        data_dir="data/input",
        output_dir=str(tmp_path),
        batch_id="test_forecast",
    )
    forecast = forecast_cash(
        summary["batch_id"],
        output_dir=str(tmp_path),
        horizon_days=14,
        as_of=date(2026, 8, 1),
    )

    assert forecast["projection"][0]["date"] == "2026-08-01"
    assert forecast["projection"][-1]["date"] == "2026-08-15"
