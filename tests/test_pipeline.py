from backend.pipeline import run_batch


def test_pipeline_end_to_end_on_shipped_data(tmp_path):
    summary = run_batch(
        data_dir="data/input",
        output_dir=str(tmp_path),
        batch_id="test_pipeline",
    )

    assert summary["total_orders"] == 192
    assert summary["invalid_rows"] == 8
    assert summary["eligible_records"] == 184
    assert summary["exact_matches"] == 142
    assert summary["probable_matches"] == 0
    assert summary["exception_count"] == 50
