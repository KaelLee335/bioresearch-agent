from __future__ import annotations

import argparse
import json
import sys

from bioresearch_agent.skills.data_quality.counts import DataValidationError
from bioresearch_agent.skills.differential_expression.schemas import DifferentialExpressionConfig
from bioresearch_agent.skills.differential_expression.service import run_deseq2_analysis


def main() -> int:
    parser = argparse.ArgumentParser(description="BioResearch Agent command line tools.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    analyze = subparsers.add_parser("analyze", help="Run a validated bulk RNA-seq DESeq2 analysis.")
    analyze.add_argument("--counts", required=True, help="Counts TSV inside the project's data/ directory")
    analyze.add_argument("--metadata", required=True, help="Sample metadata TSV inside the project's data/ directory")
    analyze.add_argument("--control", required=True)
    analyze.add_argument("--treatment", required=True)
    analyze.add_argument("--organism", required=True)
    analyze.add_argument("--blocking-column", help="Optional design factor to block on, such as cell_line or batch")
    analyze.add_argument("--alpha", type=float, default=0.05)
    analyze.add_argument("--lfc-threshold", type=float, default=1.0)
    analyze.add_argument("--output-dir")
    args = parser.parse_args()
    config = DifferentialExpressionConfig(
        counts_file=args.counts,
        metadata_file=args.metadata,
        control_group=args.control,
        treatment_group=args.treatment,
        organism=args.organism,
        blocking_column=args.blocking_column,
        alpha=args.alpha,
        lfc_threshold=args.lfc_threshold,
        output_dir=args.output_dir,
    )
    try:
        result = run_deseq2_analysis(config)
    except DataValidationError as exc:
        print(json.dumps({"status": "failed", "error_category": exc.code, "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
