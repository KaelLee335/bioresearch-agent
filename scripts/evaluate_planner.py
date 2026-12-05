"""Run planner regression cases and write data/evaluation_report.json."""
import json
from pathlib import Path

from bioresearch_agent.evaluation import evaluate

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    report = evaluate()
    output = ROOT / "data" / "evaluation_report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["metrics"]["planner_failed"] == 0 and report["metrics"]["data_validation_accuracy"] == 1.0 else 1)
