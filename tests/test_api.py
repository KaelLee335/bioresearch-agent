from fastapi.testclient import TestClient
from pathlib import Path

from bioresearch_agent.main import app


def test_health():
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}


def test_research_request_runs_graph_and_persists():
    with TestClient(app) as client:
        response = client.post("/runs", json={"request": "研究小鼠慢性炎症下的 RNA-seq 差异表达情况"})
        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "pending"
        fetched = client.get(f"/runs/{body['run_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["status"] == "completed"
        assert fetched.json()["plan"]["organism"] == "mouse"
        assert "differential_expression" in fetched.json()["plan"]["required_skills"]
        assert [item["node"] for item in fetched.json()["execution_trace"]][-2:] == ["research_report", "plan_validation"]


def test_short_request_is_rejected():
    with TestClient(app) as client:
        response = client.post("/runs", json={"request": "abc"})
        assert response.status_code == 422


def test_run_requires_human_approval_and_can_be_rejected_without_running_deseq2():
    with TestClient(app) as client:
        response = client.post("/runs", json={
            "request": "Analyze RNA-seq differential expression for this study",
            "analysis_config": {
                "counts_file": "examples/airway_counts.tsv",
                "metadata_file": "examples/airway_metadata.tsv",
                "control_group": "untrt", "treatment_group": "trt",
                "blocking_column": "cell_line", "organism": "human",
            },
        })
        assert response.status_code == 202
        run_id = response.json()["run_id"]
        pending = client.get(f"/runs/{run_id}").json()
        assert pending["status"] == "needs_approval"
        assert any(item["node"] == "human_approval" and item["status"] == "requested" for item in pending["execution_trace"])

        rejected = client.post(f"/runs/{run_id}/approval", json={"approved": False, "comment": "Review design first"})
        assert rejected.status_code == 202
        final = client.get(f"/runs/{run_id}").json()
        assert final["status"] == "rejected"
        assert not any(item["node"] == "differential_expression" for item in final["execution_trace"])


def test_workbench_upload_runs_real_airway_qc_and_stops_for_approval():
    root = Path(__file__).resolve().parents[1] / "data" / "examples"
    with (root / "airway_counts.tsv").open("rb") as counts, (root / "airway_metadata.tsv").open("rb") as metadata:
        with TestClient(app) as client:
            page = client.get("/workbench")
            assert page.status_code == 200
            assert "BioResearch Agent" in page.text
            response = client.post("/runs/upload", data={
                "request": "Analyze airway RNA-seq differential expression and review the design",
                "control_group": "untrt", "treatment_group": "trt", "organism": "human",
                "condition_column": "condition", "blocking_column": "cell_line", "literature_query": "",
            }, files={
                "counts_file": ("counts.tsv", counts, "text/tab-separated-values"),
                "metadata_file": ("metadata.tsv", metadata, "text/tab-separated-values"),
            })
            assert response.status_code == 202
            run_id = response.json()["run_id"]
            state = client.get(f"/runs/{run_id}").json()
            assert state["status"] == "needs_approval"
            qc = next(item["report"] for item in state["execution_trace"] if item["node"] == "data_quality_check")
            assert qc["sample_count"] == 8


def test_workbench_upload_rejects_non_tsv_files():
    with TestClient(app) as client:
        response = client.post("/runs/upload", data={
            "request": "Analyze differential expression for the uploaded study",
            "control_group": "control", "treatment_group": "treated", "organism": "human",
        }, files={
            "counts_file": ("counts.csv", b"sample,gene\n", "text/csv"),
            "metadata_file": ("metadata.tsv", b"sample\tcondition\n", "text/tab-separated-values"),
        })
        assert response.status_code == 415

