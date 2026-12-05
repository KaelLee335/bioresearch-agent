"""Run the deterministic evaluation suite and optionally benchmark real DESeq2."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from bioresearch_agent.evaluation import evaluate

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-deseq2", action="store_true", help="run the local R/DESeq2 known-truth and reproducibility benchmark")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "evaluation_report.json")
    args = parser.parse_args()
    report = evaluate(with_deseq2=args.with_deseq2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    print(f"Evaluation report: {args.output}")
    scientific = report.get("scientific_correctness", {})
    if args.with_deseq2:
        print(json.dumps({"scientific_correctness": scientific}, ensure_ascii=False, indent=2))
    metrics = report["metrics"]
    required_pass = all([
        metrics["planner_failed"] == 0,
        metrics["data_validation_accuracy"] == 1.0,
        metrics["citation_metadata_consistency_accuracy"] == 1.0,
        metrics["task_success_rate"] == 1.0,
        metrics["tool_calling_accuracy"] == 1.0,
        metrics["parameter_accuracy"] == 1.0,
        metrics["evidence_grounding_accuracy"] == 1.0,
        metrics["report_boundary_checks_passed"] == 1,
        report["workflow"]["report_direction_counts_balance"],
        report["workflow"]["outlier_and_claim_review_limits_present"],
        metrics["recovery_rate"] == 1.0,
        metrics["duplicate_tool_calls"] == 0,
        metrics["graceful_tool_failure_rate"] == 1.0,
        metrics["empty_evidence_handling_rate"] == 1.0,
        scientific.get("status") == ("passed" if args.with_deseq2 else "not_run"),
    ])
    return 0 if required_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
