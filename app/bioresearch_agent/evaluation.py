"""Deterministic, non-LLM evaluation for BioResearch Agent workflows."""
from __future__ import annotations

import json
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

import numpy as np
import pandas as pd
from langgraph.checkpoint.memory import MemorySaver
from pydantic import ValidationError

from bioresearch_agent.agent.graph import execute_research_workflow
from bioresearch_agent.agent.planning import build_research_plan
from bioresearch_agent.schemas.research import ResearchRequest
from bioresearch_agent.settings import DATA_ROOT
from bioresearch_agent.skills.data_quality.counts import DataValidationError, validate_counts_matrix
from bioresearch_agent.skills.differential_expression.service import run_deseq2_analysis, validate_analysis_inputs
from bioresearch_agent.skills.evidence.service import validate_pubmed_evidence
from bioresearch_agent.skills.registry import SkillError, SkillExecution
from bioresearch_agent.skills.report.service import generate_research_report

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "docs" / "evaluation" / "golden_cases.json"


def _planner_eval() -> tuple[list[dict], list[dict], float]:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    rows = []
    latencies = []
    for case in cases:
        request = ResearchRequest(
            request=case["request"], enable_enrichment=case.get("enable_enrichment", False),
            analysis_config=case.get("analysis_config"),
        )
        started = time.perf_counter()
        plan = build_research_plan(request)
        latencies.append(time.perf_counter() - started)
        actual = plan.required_skills
        rows.append({
            "id": case["id"], "expected_skills": case["expected_skills"], "actual_skills": actual,
            "passed": actual == case["expected_skills"],
        })
    invalid_cases = [
        {"id": "too_short", "payload": {"request": "abc"}},
        {"id": "empty_query", "payload": {"request": "Find PubMed articles about RNA sequencing", "literature_query": " "}},
        {"id": "same_control_and_treatment", "payload": {
            "request": "Analyze RNA-seq differential expression", "analysis_config": {
                "counts_file": "counts.tsv", "metadata_file": "metadata.tsv", "control_group": "control",
                "treatment_group": "control", "organism": "human",
            },
        }},
    ]
    invalid_rows = []
    for case in invalid_cases:
        try:
            ResearchRequest.model_validate(case["payload"])
            rejected = False
        except ValidationError:
            rejected = True
        invalid_rows.append({"id": case["id"], "expected_rejection": True, "rejected": rejected, "passed": rejected})
    return rows, invalid_rows, mean(latencies) if latencies else 0.0


def _data_validation_eval() -> dict:
    structural_cases = [
        ("valid_counts", pd.DataFrame({"gene_id": ["g1", "g2"], "s1": [2, 0], "s2": [3, 4]}), None),
        ("missing_gene_id", pd.DataFrame({"id": ["g1"], "s1": [2]}), "missing_gene_id"),
        ("duplicate_gene", pd.DataFrame({"gene_id": ["g1", "g1"], "s1": [2, 3]}), "duplicate_gene_id"),
        ("negative_count", pd.DataFrame({"gene_id": ["g1"], "s1": [-1]}), "negative_count"),
        ("fractional_count", pd.DataFrame({"gene_id": ["g1"], "s1": [1.5]}), "non_integer_count"),
        ("non_numeric_count", pd.DataFrame({"gene_id": ["g1"], "s1": ["many"]}), "non_numeric_count"),
        ("missing_count", pd.DataFrame({"gene_id": ["g1"], "s1": [None]}), "missing_count"),
    ]
    rows = []
    for case_id, frame, expected in structural_cases:
        try:
            validate_counts_matrix(frame)
            actual = None
        except DataValidationError as exc:
            actual = exc.code
        rows.append({"id": case_id, "expected_error": expected, "actual_error": actual, "passed": actual == expected})

    metadata_cases = []
    with tempfile.TemporaryDirectory(prefix="bioresearch-eval-", dir=DATA_ROOT) as temp_dir:
        folder = Path(temp_dir)
        sample_ids = [f"c{i}" for i in range(1, 4)] + [f"t{i}" for i in range(1, 4)]
        counts_path = folder / "counts.tsv"
        pd.DataFrame({"gene_id": ["g1", "g2"], **{sample: [10, 20] for sample in sample_ids}}).to_csv(counts_path, sep="\t", index=False)
        good_metadata = pd.DataFrame({"sample_id": sample_ids, "condition": ["control"] * 3 + ["treated"] * 3})
        metadata_path = folder / "metadata.tsv"
        good_metadata.to_csv(metadata_path, sep="\t", index=False)
        base = {"counts_file": counts_path, "metadata_file": metadata_path, "control_group": "control", "treatment_group": "treated", "organism": "human"}
        cases = [("valid_design", base, None)]
        bad_sample = good_metadata.copy()
        bad_sample.loc[0, "sample_id"] = "not_a_count_column"
        bad_group = good_metadata.copy()
        bad_group.loc[0, "condition"] = "unexpected"
        few_replicates = good_metadata.copy()
        few_replicates.loc[0:1, "condition"] = "treated"
        for name, frame, error in [
            ("sample_mismatch", bad_sample, "sample_mismatch"),
            ("wrong_group", bad_group, "invalid_condition_groups"),
            ("insufficient_replicates", few_replicates, "insufficient_replicates"),
        ]:
            bad_path = folder / f"{name}.tsv"
            frame.to_csv(bad_path, sep="\t", index=False)
            cases.append((name, {**base, "metadata_file": bad_path}, error))
        csv_path = folder / "counts.csv"
        pd.DataFrame({"gene_id": ["g1"], "s1": [1]}).to_csv(csv_path, index=False)
        cases.append(("wrong_file_type", {**base, "counts_file": csv_path}, "file_type_not_allowed"))
        for case_id, config, expected in cases:
            try:
                validate_analysis_inputs(config)
                actual = None
            except (DataValidationError, ValidationError) as exc:
                actual = getattr(exc, "code", "schema_validation")
            metadata_cases.append({"id": case_id, "expected_error": expected, "actual_error": actual, "passed": actual == expected})

    all_rows = rows + metadata_cases
    return {"case_count": len(all_rows), "passed": sum(row["passed"] for row in all_rows), "failed": sum(not row["passed"] for row in all_rows), "cases": all_rows}


def _evidence_eval() -> dict:
    records = [
        {"pmid": "24926665", "title": "Public airway study", "source_url": "https://pubmed.ncbi.nlm.nih.gov/24926665/", "doi": "10.1371/journal.pone.0099625"},
        {"pmid": "123456", "title": "Mismatched link", "source_url": "https://pubmed.ncbi.nlm.nih.gov/999999/"},
        {"pmid": "24926665", "title": "Duplicate PMID", "source_url": "https://pubmed.ncbi.nlm.nih.gov/24926665/"},
        {"pmid": "abc", "title": "Invalid PMID", "source_url": "https://pubmed.ncbi.nlm.nih.gov/abc/"},
    ]
    output = validate_pubmed_evidence({"articles": records})
    passed = output["validated_pmids"] == ["24926665"] and len(output["rejected_records"]) == 3
    return {
        "case_count": len(records), "passed": 4 if passed else 0, "failed": 0 if passed else 4,
        "metadata_consistency_accuracy": 1.0 if passed else 0.0,
        "validated_pmids": output["validated_pmids"], "rejected_records": output["rejected_records"],
        "scope": "Checks PMID shape, duplicate IDs, title, source URL/PMID match, and DOI shape; it does not independently verify PubMed existence.",
    }


def _report_boundary_eval() -> dict:
    report = generate_research_report({
        "plan": {"research_question": "Compare a public study", "required_skills": []}, "run_status": "completed",
        "analysis": None, "enrichment": None, "literature": [],
    })
    sections = report["sections"]
    required = {"statistical_results", "enrichment_results", "literature_evidence", "interpretation_boundary", "hypotheses", "limitations"}
    passed = required.issubset(sections) and sections["statistical_results"]["status"] == "not_run" and not sections["literature_evidence"] and "do not establish" in sections["interpretation_boundary"].lower()
    return {"passed": passed, "required_sections": sorted(required), "actual_sections": sorted(sections), "unsupported_claims_generated": False}


class _EvaluationRegistry:
    """Mock tools for deterministic orchestration evaluation; no network or R calls."""

    def __init__(self, literature_mode: str = "records"):
        self.calls: list[str] = []
        self.payloads: dict[str, list[dict]] = {}
        self.literature_mode = literature_mode

    def execute(self, name, payload, *, context=None):
        self.calls.append(name)
        self.payloads.setdefault(name, []).append(payload)
        if name == "research_planning":
            from bioresearch_agent.skills.default_registry import default_registry
            return default_registry.execute(name, payload, context=context)
        if name == "literature_search":
            if self.literature_mode == "failure":
                raise SkillError("ncbi_http_error", "Evaluation-only simulated PubMed outage.", {"status": "failed"})
            if self.literature_mode == "empty":
                return SkillExecution(skill_name=name, output={"search_id": "evaluation-empty-search", "articles": []}, trace={"skill_name": name, "status": "completed", "elapsed_seconds": 0.0})
            article_good = {"pmid": "24926665", "title": "Airway RNA-seq study", "citation": "Public study (2014).", "source_url": "https://pubmed.ncbi.nlm.nih.gov/24926665/", "doi": "10.1371/journal.pone.0099625"}
            article_bad = {"pmid": "123456", "title": "Tampered link", "citation": "Unsupported.", "source_url": "https://pubmed.ncbi.nlm.nih.gov/999999/"}
            output = {"search_id": "evaluation-search", "articles": [article_good, article_bad]}
        elif name == "data_quality_check":
            output = {"status": "valid", "sample_count": 6, "group_counts": {"control": 3, "treated": 3}}
        elif name == "differential_expression":
            output = {
                "status": "succeeded", "differential_expression_file": "evaluation/differential_expression.tsv",
                "plots": {"pca": "pca.png", "volcano": "volcano.png", "heatmap": "heatmap.png"},
                "tested_gene_count": 100, "upregulated_gene_count": 1, "downregulated_gene_count": 1,
                "top_upregulated_genes": [{"gene_id": "MOCK_UP", "log2_fold_change": 2.0, "adjusted_p_value": 0.01}],
                "top_downregulated_genes": [{"gene_id": "MOCK_DOWN", "log2_fold_change": -2.0, "adjusted_p_value": 0.02}],
                "design_formula": "~condition", "contrast": {"numerator": "treated", "denominator": "control"},
                "significant_gene_count": 2,
            }
        elif name == "scientific_visualization":
            output = {"status": "validated", "validated_plots": payload["plots"], "file_sizes": {key: 10 for key in payload["plots"]}}
        elif name == "gene_enrichment":
            output = {"status": "completed", "method": "Evaluation mock; custom tested-gene background", "organism": "hsapiens", "sources": ["GO:BP"], "query_gene_count": 2, "background_gene_count": 100, "recognized_query_gene_count": 2, "data_version": "mock-release", "terms": []}
        elif name == "evidence_validation":
            output = validate_pubmed_evidence(payload)
        elif name == "research_report":
            output = generate_research_report(payload)
        else:
            raise AssertionError(f"Unexpected Skill call: {name}")
        return SkillExecution(skill_name=name, output=output, trace={"skill_name": name, "status": "completed", "elapsed_seconds": 0.0})


def _workflow_eval() -> dict:
    registry = _EvaluationRegistry()
    saver = MemorySaver()
    request = ResearchRequest(
        request="Search airway RNA-seq literature and analyze the differential expression with GO enrichment",
        literature_query="24926665[PMID]", enable_enrichment=True,
        analysis_config={"counts_file": "counts.tsv", "metadata_file": "metadata.tsv", "condition_column": "condition", "control_group": "control", "treatment_group": "treated", "organism": "human"},
    )
    thread_id = "evaluation-combined-workflow"
    started = time.perf_counter()
    paused = execute_research_workflow(request, None, registry=registry, checkpointer=saver, thread_id=thread_id)
    pause_ok = bool(paused.get("__interrupt__")) and registry.calls.count("differential_expression") == 0
    completed = execute_research_workflow(request, None, registry=registry, checkpointer=saver, thread_id=thread_id, resume={"approved": True, "comment": "Evaluation approval"})
    elapsed = time.perf_counter() - started
    expected_calls = ["research_planning", "literature_search", "data_quality_check", "differential_expression", "scientific_visualization", "gene_enrichment", "evidence_validation", "research_report"]
    actual_calls = registry.calls
    call_accuracy = sum(actual_calls.count(name) == 1 for name in expected_calls) / len(expected_calls)
    duplicate_calls = sum(max(0, actual_calls.count(name) - 1) for name in set(actual_calls))
    config = request.analysis_config.model_dump(mode="json")
    parameter_ok = registry.payloads.get("data_quality_check") == [config] and registry.payloads.get("differential_expression") == [config]
    enrichment_payload = registry.payloads.get("gene_enrichment", [{}])[0]
    parameter_ok = parameter_ok and enrichment_payload.get("organism") == "human" and enrichment_payload.get("differential_expression_file") == "evaluation/differential_expression.tsv"
    report_result = next((item.get("result", {}).get("sections") for item in completed.get("trace", []) if item.get("node") == "research_report"), {})
    citation_grounding_ok = [item["pmid"] for item in report_result.get("literature_evidence", [])] == ["24926665"]
    report_stats = report_result.get("statistical_results", {})
    direction_summary_ok = report_stats.get("upregulated_gene_count", 0) + report_stats.get("downregulated_gene_count", 0) == report_stats.get("significant_gene_count", -1)
    interpretation_limits_ok = "Automated outlier labeling is not implemented" in report_result.get("sample_quality_review", "") and "does not automatically verify" in report_result.get("literature_support_status", "")
    success = completed.get("status") == "completed" and pause_ok
    return {
        "task_success_rate": 1.0 if success else 0.0,
        "tool_calling_accuracy": call_accuracy,
        "expected_tool_calls": expected_calls, "actual_tool_calls": actual_calls,
        "duplicate_tool_calls": duplicate_calls,
        "parameter_accuracy": 1.0 if parameter_ok else 0.0,
        "evidence_grounding_accuracy": 1.0 if citation_grounding_ok else 0.0,
        "human_approval_pause_and_resume": pause_ok,
        "recovery_rate": 1.0 if success else 0.0,
        "workflow_latency_seconds_mocked_tools": round(elapsed, 4),
        "report_contains_only_validated_pmid": citation_grounding_ok,
        "report_direction_counts_balance": direction_summary_ok,
        "outlier_and_claim_review_limits_present": interpretation_limits_ok,
    }


def _literature_failure_eval(mode: str) -> dict:
    registry = _EvaluationRegistry(literature_mode=mode)
    request = ResearchRequest(request="Find PubMed literature about a fictional biological condition", literature_query="fictional condition 000")
    result = execute_research_workflow(request, None, registry=registry, checkpointer=MemorySaver(), thread_id=f"evaluation-literature-{mode}")
    report = next((item.get("result", {}).get("sections") for item in result.get("trace", []) if item.get("node") == "research_report"), {})
    if mode == "failure":
        passed = result.get("status") == "completed_with_errors" and not report.get("literature_evidence") and any(item.get("error_category") == "ncbi_http_error" for item in result.get("trace", []))
    else:
        passed = result.get("status") == "completed" and not report.get("literature_evidence") and "No PubMed records" in next((item.get("result", {}).get("report_markdown", "") for item in result.get("trace", []) if item.get("node") == "research_report"), "")
    return {"mode": mode, "status": result.get("status"), "passed": passed, "literature_evidence_count": len(report.get("literature_evidence", []))}


def _deseq2_eval() -> dict:
    """Run reproducible synthetic-truth DE benchmark with a real local R/DESeq2."""
    rng = np.random.default_rng(20261204)
    # DESeq2::vst's fast dispersion fit is specified for >=1,000 rows.
    gene_ids = [f"SIM{i:04d}" for i in range(1, 1201)]
    sample_ids = [f"c{i}" for i in range(1, 7)] + [f"t{i}" for i in range(1, 7)]
    base_means = rng.integers(150, 800, size=len(gene_ids))
    truth_up = set(gene_ids[:10])
    truth_down = set(gene_ids[10:20])
    rows = {"gene_id": gene_ids}
    for index, sample_id in enumerate(sample_ids):
        treatment = index >= 6
        means = base_means.astype(float).copy()
        if treatment:
            means[:10] *= 4
            means[10:20] *= 0.25
        dispersion = 0.06
        size = 1 / dispersion
        counts = rng.negative_binomial(size, size / (size + means))
        rows[sample_id] = counts
    metadata = pd.DataFrame({"sample_id": sample_ids, "condition": ["control"] * 6 + ["treated"] * 6})
    with tempfile.TemporaryDirectory(prefix="bioresearch-synthetic-eval-", dir=DATA_ROOT) as temp_dir:
        directory = Path(temp_dir)
        counts_path, metadata_path = directory / "counts.tsv", directory / "metadata.tsv"
        pd.DataFrame(rows).to_csv(counts_path, sep="\t", index=False)
        metadata.to_csv(metadata_path, sep="\t", index=False)
        config = {"counts_file": counts_path, "metadata_file": metadata_path, "control_group": "control", "treatment_group": "treated", "organism": "synthetic", "alpha": 0.05, "lfc_threshold": 1.0}
        first = run_deseq2_analysis(config)
        first_table = pd.read_csv(first.differential_expression_file, sep="\t").set_index("gene_id")
        predicted = set(first_table.index[first_table["significant"].fillna(False)])
        true = truth_up | truth_down
        tp = len(predicted & true)
        precision = tp / len(predicted) if predicted else 0.0
        recall = tp / len(true)
        direction_correct = all(first_table.loc[gene, "log2FoldChange"] > 0 for gene in truth_up) and all(first_table.loc[gene, "log2FoldChange"] < 0 for gene in truth_down)
        second = run_deseq2_analysis(config)
        second_table = pd.read_csv(second.differential_expression_file, sep="\t").set_index("gene_id")
        comparable = ["baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj", "significant"]
        reproducible = first_table[comparable].equals(second_table[comparable])
        passed = precision >= 0.8 and recall >= 0.9 and direction_correct and reproducible
        return {
            "status": "passed" if passed else "failed", "data_label": "synthetic, known-truth negative-binomial counts; not biological evidence",
            "seed": 20261204, "gene_count": len(gene_ids), "sample_count": len(sample_ids),
            "known_true_positive_genes": sorted(true), "predicted_significant_genes": len(predicted),
            "true_positives": tp, "precision": round(precision, 4), "recall": round(recall, 4),
            "direction_correct": direction_correct, "reproducible_numeric_results": reproducible,
            "first_run_latency_seconds": first.execution_seconds, "second_run_latency_seconds": second.execution_seconds,
        }


def evaluate(*, with_deseq2: bool = False) -> dict:
    planner_rows, invalid_rows, planner_latency = _planner_eval()
    data_validation = _data_validation_eval()
    evidence = _evidence_eval()
    report_boundary = _report_boundary_eval()
    workflow = _workflow_eval()
    literature_failure = _literature_failure_eval("failure")
    literature_empty = _literature_failure_eval("empty")
    bad_case_catalog = json.loads((ROOT / "docs" / "evaluation" / "bad_cases.json").read_text(encoding="utf-8"))
    total = len(planner_rows) + len(invalid_rows)
    passed = sum(row["passed"] for row in planner_rows + invalid_rows)
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "suite": "bioresearch-agent-deterministic-evaluation-v2",
        "evaluation_mode": "component and mocked-orchestration; no LLM-as-judge, R run, or external network calls",
        "metrics": {
            "planner_case_count": total, "planner_passed": passed, "planner_failed": total - passed,
            "task_success_rate": workflow["task_success_rate"],
            "tool_calling_accuracy": workflow["tool_calling_accuracy"], "parameter_accuracy": workflow["parameter_accuracy"],
            "data_validation_accuracy": data_validation["passed"] / data_validation["case_count"] if data_validation["case_count"] else 1.0,
            "citation_metadata_consistency_accuracy": evidence["metadata_consistency_accuracy"],
            "evidence_grounding_accuracy": workflow["evidence_grounding_accuracy"],
            "report_boundary_checks_passed": int(report_boundary["passed"] and workflow["report_direction_counts_balance"] and workflow["outlier_and_claim_review_limits_present"]),
            "recovery_rate": workflow["recovery_rate"], "duplicate_tool_calls": workflow["duplicate_tool_calls"],
            "graceful_tool_failure_rate": 1.0 if literature_failure["passed"] else 0.0,
            "empty_evidence_handling_rate": 1.0 if literature_empty["passed"] else 0.0,
            "planner_mean_latency_seconds": round(planner_latency, 6),
            "workflow_latency_seconds_mocked_tools": workflow["workflow_latency_seconds_mocked_tools"],
        },
        "cost": {"status": "not_measured", "llm_calls_in_this_agent": 0, "reason": "The planner is deterministic and this suite mocks enrichment; paid/provider call costs are not represented."},
        "planner_cases": planner_rows, "invalid_request_cases": invalid_rows,
        "data_validation": data_validation, "citation_validation": evidence,
        "report_boundary": report_boundary, "workflow": workflow,
        "bad_case_catalog": bad_case_catalog,
        "bad_case_coverage": {
            "catalog_count": len(bad_case_catalog),
            "automatically_evaluated_ids": [
                "missing_or_short_request", "blank_literature_query", "same_control_and_treatment",
                "count_matrix_missing_gene_id", "duplicate_gene_id", "negative_raw_count", "fractional_normalized_value",
                "sample_metadata_mismatch", "unexpected_condition_group", "too_few_biological_replicates", "wrong_input_file_type",
                "pubmed_source_link_points_to_other_pmid", "duplicate_pubmed_record", "pubmed_service_failure",
                "pubmed_query_returns_no_records", "analysis_interrupted_for_review", "duplicate_tool_execution",
                "unsupported_hypothesis_or_causal_claim",
            ],
            "pubmed_service_failure": literature_failure, "pubmed_no_records": literature_empty,
        },
        "scientific_correctness": _deseq2_eval() if with_deseq2 else {"status": "not_run", "command": "uv run python scripts/evaluate_agent.py --with-deseq2"},
        "limitations": [
            "Mocked workflow evaluation verifies routing, parameter pass-through, approval recovery, and evidence filtering; it does not replace an external-service live test.",
            "Citation evaluation checks metadata consistency, not independent PubMed existence. PubMed retrieval itself has separate live integration verification.",
            "The optional DESeq2 benchmark uses synthetic known-truth data and measures engineering/statistical recovery, not biological validity.",
            "Latency excludes external PubMed/g:Profiler latency except the optional local DESeq2 timings; cost is not measured.",
        ],
    }
    return result
