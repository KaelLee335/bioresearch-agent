"""Exercise the Compose workbench through upload, approval, DESeq2, and artifacts."""
from __future__ import annotations

import os
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.getenv("BIORESEARCH_BASE_URL", "http://127.0.0.1:8001").rstrip("/")


def wait_for(client: httpx.Client, run_id: str, expected: set[str], timeout: int = 180) -> dict:
    deadline = time.monotonic() + timeout
    latest = None
    while time.monotonic() < deadline:
        response = client.get(f"{BASE_URL}/runs/{run_id}")
        response.raise_for_status()
        latest = response.json()
        if latest["status"] in expected:
            return latest
        if latest["status"] in {"failed", "completed_with_errors", "rejected"}:
            raise RuntimeError(f"Run ended as {latest['status']}: {latest['execution_trace']}")
        time.sleep(1.5)
    raise TimeoutError(f"Run {run_id} did not reach {expected} within {timeout}s; last={latest}")


def main() -> None:
    example = ROOT / "data" / "examples"
    enable_enrichment = os.getenv("BIORESEARCH_ENABLE_ENRICHMENT", "false").lower() in {"1", "true", "yes"}
    with httpx.Client(timeout=30) as client:
        assert client.get(f"{BASE_URL}/health").json() == {"status": "ok"}
        with (example / "airway_counts.tsv").open("rb") as counts, (example / "airway_metadata.tsv").open("rb") as metadata:
            submitted = client.post(
                f"{BASE_URL}/runs/upload",
                data={
                    "request": "Compare dexamethasone treated and untreated airway RNA-seq and retrieve the cited study",
                    "control_group": "untrt", "treatment_group": "trt", "organism": "human",
                    "condition_column": "condition", "blocking_column": "cell_line",
                    "literature_query": "24926665[PMID]",
                    "enable_enrichment": str(enable_enrichment).lower(),
                },
                files={
                    "counts_file": ("airway_counts.tsv", counts, "text/tab-separated-values"),
                    "metadata_file": ("airway_metadata.tsv", metadata, "text/tab-separated-values"),
                },
            )
        submitted.raise_for_status()
        run_id = submitted.json()["run_id"]
        review = wait_for(client, run_id, {"needs_approval"})
        if not any(item.get("node") == "data_quality_check" and item.get("report", {}).get("sample_count") == 8 for item in review["execution_trace"]):
            raise AssertionError("QC report did not confirm the expected eight samples")
        client.post(f"{BASE_URL}/runs/{run_id}/approval", json={"approved": True, "comment": "Compose smoke run"}).raise_for_status()
        result = wait_for(client, run_id, {"completed"})
        if not result.get("analysis") or not result.get("literature", {}).get("articles"):
            raise AssertionError("Expected both DESeq2 analysis and PubMed evidence")
        analysis = result["analysis"]
        if analysis.get("upregulated_gene_count", 0) + analysis.get("downregulated_gene_count", 0) != analysis.get("significant_gene_count"):
            raise AssertionError("Directional gene counts do not match the significant gene count")
        if enable_enrichment and not any(item.get("node") == "gene_enrichment" for item in result["execution_trace"]):
            raise AssertionError("Opted-in enrichment Skill did not run")
        artifact_names = [
            Path(result["analysis"]["differential_expression_file"]).name,
            *(Path(value).name for value in result["analysis"]["plots"].values()),
        ]
        for name in artifact_names:
            artifact = client.get(f"{BASE_URL}/runs/{run_id}/artifacts/{name}")
            artifact.raise_for_status()
            if not artifact.content:
                raise AssertionError(f"Artifact {name} is empty")
        report = client.get(f"{BASE_URL}/runs/{run_id}/report.md")
        report.raise_for_status()
        if not all(heading in report.text for heading in ("Interpretation boundary", "Sample quality review", "Literature support status")):
            raise AssertionError("The report is missing required scientific review boundaries")
        enrichment = next((item.get("result") for item in result["execution_trace"] if item.get("node") == "gene_enrichment"), None)
        print({
            "run_id": run_id,
            "status": result["status"],
            "significant_gene_count": result["analysis"]["significant_gene_count"],
            "upregulated_gene_count": result["analysis"]["upregulated_gene_count"],
            "downregulated_gene_count": result["analysis"]["downregulated_gene_count"],
            "pmids": [item["pmid"] for item in result["literature"]["articles"]],
            "enrichment": ({
                "status": enrichment.get("status"),
                "recognized_query_gene_count": enrichment.get("recognized_query_gene_count"),
                "background_gene_count": enrichment.get("background_gene_count"),
                "data_version": enrichment.get("data_version"),
                "term_count": len(enrichment.get("terms", [])),
            } if enrichment else None),
            "verified_artifacts": artifact_names + ["report.md"],
        })


if __name__ == "__main__":
    main()
