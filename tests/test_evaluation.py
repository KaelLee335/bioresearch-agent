from bioresearch_agent.evaluation import evaluate


def test_golden_and_invalid_input_evaluation_passes():
    report = evaluate()
    assert report["metrics"]["planner_case_count"] == 8
    assert report["metrics"]["planner_failed"] == 0
    assert report["metrics"]["tool_calling_accuracy"] == 1.0
    assert report["metrics"]["parameter_accuracy"] == 1.0
    assert report["metrics"]["data_validation_accuracy"] == 1.0
    assert report["metrics"]["evidence_grounding_accuracy"] == 1.0
    assert report["workflow"]["recovery_rate"] == 1.0
    assert report["workflow"]["duplicate_tool_calls"] == 0
    assert report["workflow"]["report_direction_counts_balance"] is True
    assert report["workflow"]["outlier_and_claim_review_limits_present"] is True
    assert report["metrics"]["graceful_tool_failure_rate"] == 1.0
    assert report["metrics"]["empty_evidence_handling_rate"] == 1.0
    assert report["bad_case_coverage"]["catalog_count"] == 18
    assert len(report["bad_case_coverage"]["automatically_evaluated_ids"]) == 18
