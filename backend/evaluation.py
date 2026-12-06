import pandas as pd


def calculate_evaluation_metrics(results_df: pd.DataFrame, manifest_df: pd.DataFrame) -> dict:
    """Calculate benchmark metrics against a scenario manifest."""
    merged = results_df.merge(manifest_df, on="record_id", how="left")

    is_match_prediction = merged["status"].isin(["EXACT_MATCH", "EXACT_MATCH_AFTER_REFUND"])
    is_true_match = merged["expected_match_status"].isin(["EXACT_MATCH", "EXACT_MATCH_AFTER_REFUND"])
    correct_match = int((is_match_prediction & is_true_match).sum())
    match_predictions = int(is_match_prediction.sum())
    true_matches = int(is_true_match.sum())

    exception_rows = merged[
        merged["expected_exception_type"].notna()
        & (merged["expected_exception_type"] != "")
    ]

    def exception_is_correct(row) -> bool:
        expected = str(row["expected_exception_type"])
        if expected == "DELAYED_SETTLEMENT_FLAG_OPTIONAL":
            return bool(row["delay_flag"] is True or str(row["delay_flag"]).lower() == "true")
        actual = str(row["exception_code"])
        return actual in expected.split("_OR_") or expected in actual

    correct_exception = int(exception_rows.apply(exception_is_correct, axis=1).sum()) if len(exception_rows) else 0
    breakdown = []
    for expected_type, group in exception_rows.groupby("expected_exception_type"):
        correct = int(group.apply(exception_is_correct, axis=1).sum())
        breakdown.append({
            "expected_exception_type": expected_type,
            "correct": correct,
            "total": len(group),
        })

    true_negative = int(
        (~is_match_prediction & ~is_true_match).sum()
    )
    return {
        "correct_match_predictions": correct_match,
        "all_match_predictions": match_predictions,
        "all_true_matches": true_matches,
        "false_positive": match_predictions - correct_match,
        "false_negative": true_matches - correct_match,
        "true_negative": true_negative,
        "precision": correct_match / match_predictions if match_predictions else 0,
        "recall": correct_match / true_matches if true_matches else 0,
        "correct_exception": correct_exception,
        "exception_rows": len(exception_rows),
        "exception_accuracy": correct_exception / len(exception_rows) if len(exception_rows) else 0,
        "exception_breakdown": breakdown,
    }
