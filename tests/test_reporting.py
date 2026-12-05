import json
from datetime import datetime, timezone

from bioresearch_agent.database.models import ResearchRun
from bioresearch_agent.main import _run_response
from bioresearch_agent.skills.literature.schemas import PubMedArticle, PubMedSearchResponse
from bioresearch_agent.schemas.research import ResearchPlan
from bioresearch_agent.skills.report.service import generate_research_report


def test_report_keeps_statistics_literature_and_interpretation_boundary_separate(monkeypatch):
    now = datetime.now(timezone.utc)
    article = PubMedArticle(
        pmid="24926665", title="RNA-seq profiling of human airway smooth muscle cells",
        authors=["Himes"], publication_year=2014, journal="PLOS ONE", doi="10.1371/journal.pone.0099625",
        source_url="https://pubmed.ncbi.nlm.nih.gov/24926665/", citation="Himes et al. (2014).",
        search_rank=1, retrieved_at=now,
    )
    literature = PubMedSearchResponse(
        search_id="search-1", query="24926665[PMID]", total_results=1, returned_count=1,
        retrieved_at=now, articles=[article],
    )
    monkeypatch.setattr("bioresearch_agent.main.get_persisted_search", lambda *_: literature)
    plan = ResearchPlan(
        research_objective="Analyze airway cells", research_question="Compare two conditions", required_data=[],
        proposed_methods=[], required_skills=[], missing_information=[], expected_deliverables=[],
    )
    run = ResearchRun(
        id="run-1", request="Compare two conditions", request_json="{}", status="completed",
        plan_json=plan.model_dump_json(), trace_json=json.dumps([
            {"node": "literature_search", "search_id": "search-1"},
            {"node": "research_report", "result": {"sections": {
                "literature_evidence": [{"pmid": "24926665"}],
                "limitations": ["Differential expression is an association and does not establish causation."],
            }}},
        ]),
    )

    response = _run_response(run, session=None)
    assert response.report["literature_evidence"][0]["pmid"] == "24926665"
    assert "does not establish causation" in " ".join(response.report["limitations"])


def test_report_shows_directional_statistics_candidates_and_interpretation_limits():
    report = generate_research_report({
        "plan": {"research_question": "Compare treated and control", "required_skills": []},
        "run_status": "completed",
        "analysis": {
            "status": "succeeded", "tested_gene_count": 1000, "significant_gene_count": 2,
            "upregulated_gene_count": 1, "downregulated_gene_count": 1,
            "top_upregulated_genes": [{"gene_id": "GENE_UP", "log2_fold_change": 2.1, "adjusted_p_value": 0.001}],
            "top_downregulated_genes": [{"gene_id": "GENE_DOWN", "log2_fold_change": -1.8, "adjusted_p_value": 0.02}],
            "design_formula": "~ batch + condition", "contrast": {"numerator": "treated", "denominator": "control"},
            "differential_expression_file": "results/deseq2.tsv", "plots": {},
        },
        "literature": [{"pmid": "24926665", "title": "Public paper", "citation": "Example (2014).", "source_url": "https://pubmed.ncbi.nlm.nih.gov/24926665/"}],
    })
    stats = report["sections"]["statistical_results"]
    assert stats["upregulated_gene_count"] + stats["downregulated_gene_count"] == stats["significant_gene_count"]
    assert report["sections"]["follow_up_candidates"]["top_upregulated_genes"][0]["gene_id"] == "GENE_UP"
    assert "Automated outlier labeling is not implemented" in report["sections"]["sample_quality_review"]
    assert "does not automatically verify" in report["sections"]["literature_support_status"]
    assert "do not establish pathway activity, mechanism, or causality" in report["report_markdown"].lower()
