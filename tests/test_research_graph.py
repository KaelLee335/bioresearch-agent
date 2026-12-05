from datetime import datetime, timezone

from fastapi.testclient import TestClient

from bioresearch_agent.agent.graph import execute_research_workflow
from bioresearch_agent.main import app
from bioresearch_agent.schemas.research import ResearchPlan, ResearchRequest
from bioresearch_agent.skills.literature.schemas import PubMedSearchResponse
from bioresearch_agent.skills.registry import SkillExecution


class FakeRegistry:
    def __init__(self):
        self.calls = []

    def execute(self, name, payload, context=None):
        self.calls.append(name)
        if name == "research_planning":
            plan = ResearchPlan(
                research_objective=payload["request"], organism=None, experimental_condition=None,
                research_question=payload["request"], literature_query=payload.get("literature_query"),
                required_data=[], proposed_methods=["PubMed search"], required_skills=["literature_search"],
                missing_information=[], expected_deliverables=["PubMed records"],
            )
            output = plan.model_dump(mode="json")
        elif name == "literature_search":
            now = datetime.now(timezone.utc)
            output = PubMedSearchResponse(
                search_id="persisted-test-search", query=payload["query"], max_results=payload["max_results"],
                total_results=0, returned_count=0, retrieved_at=now, articles=[],
            ).model_dump(mode="json")
        elif name == "research_report":
            output = {"report_markdown": "# test", "sections": {}}
        else:
            raise AssertionError(f"Unexpected Skill: {name}")
        return SkillExecution(skill_name=name, output=output, trace={"skill_name": name, "status": "completed", "elapsed_seconds": 0.001})


def test_graph_routes_to_literature_only_when_planner_selects_skill():
    registry = FakeRegistry()
    result = execute_research_workflow(ResearchRequest(
        request="Find research evidence about airway inflammation",
        literature_query="airway inflammation",
    ), session=None, registry=registry)
    assert registry.calls == ["research_planning", "literature_search", "research_report"]
    assert result["status"] == "completed"
    assert result["literature_search_id"] == "persisted-test-search"
    assert [item["node"] for item in result["trace"]] == ["research_planner", "skill_selection", "literature_search", "research_report", "plan_validation"]


def test_skills_api_lists_manifests_and_executes_planning_skill():
    with TestClient(app) as client:
        listed = client.get("/skills")
        assert listed.status_code == 200
        assert {item["name"] for item in listed.json()} >= {"research_planning", "literature_search", "differential_expression"}
        response = client.post("/skills/research_planning/execute", json={"request": "Analyze mouse RNA-seq expression"})
        assert response.status_code == 200
        assert response.json()["output"]["organism"] == "mouse"
        assert response.json()["trace"]["status"] == "completed"
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from langgraph.checkpoint.memory import MemorySaver

from bioresearch_agent.agent.graph import execute_research_workflow
from bioresearch_agent.database.models import Base
from bioresearch_agent.schemas.research import ResearchRequest


def test_graph_records_qc_failure_and_skips_deseq2():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    request = ResearchRequest(
        request="Analyze RNA-seq differential expression in the study",
        analysis_config={
            "counts_file": str(Path("C:/outside/counts.tsv")),
            "metadata_file": str(Path("C:/outside/metadata.tsv")),
            "control_group": "control", "treatment_group": "treated", "organism": "human",
        },
    )
    with Session(engine) as session:
        result = execute_research_workflow(request, session)
    assert result["status"] == "completed_with_errors"
    assert any(item["node"] == "data_quality_check" and item["status"] == "failed" for item in result["trace"])
    assert not any(item["node"] == "differential_expression" for item in result["trace"])


class ApprovalRegistry:
    def __init__(self):
        self.de_calls = 0

    def execute(self, name, payload, context=None):
        from bioresearch_agent.schemas.research import ResearchPlan
        from bioresearch_agent.skills.registry import SkillExecution
        if name == "research_planning":
            output = ResearchPlan(
                research_objective=payload["request"], organism="human", experimental_condition=None,
                research_question=payload["request"], literature_query=None, required_data=[], proposed_methods=["DESeq2"],
                required_skills=["data_quality_check", "differential_expression"], missing_information=[], expected_deliverables=["table"],
            ).model_dump(mode="json")
        elif name == "data_quality_check":
            output = {"status": "passed"}
        elif name == "differential_expression":
            self.de_calls += 1
            output = {"status": "completed", "plots": {}}
        elif name == "scientific_visualization":
            output = {"status": "completed", "validated_plots": {}, "file_sizes": {}}
        elif name == "research_report":
            output = {"report_markdown": "# test", "sections": {}}
        else:
            raise AssertionError(f"Unexpected Skill: {name}")
        return SkillExecution(skill_name=name, output=output, trace={"status": "completed", "elapsed_seconds": 0.0})


def test_graph_pauses_after_qc_and_resumes_only_after_explicit_approval():
    registry = ApprovalRegistry()
    saver = MemorySaver()
    thread_id = "approval-test"
    config = {"configurable": {"thread_id": thread_id}}
    request = ResearchRequest(
        request="Analyze RNA-seq differential expression in the study",
        analysis_config={
            "counts_file": "data/counts.tsv", "metadata_file": "data/metadata.tsv",
            "control_group": "control", "treatment_group": "treated", "organism": "human",
        },
    )
    paused = execute_research_workflow(request, session=None, registry=registry, checkpointer=saver, thread_id=thread_id)
    assert paused["__interrupt__"][0].value["type"] == "differential_expression_approval"
    assert registry.de_calls == 0

    completed = execute_research_workflow(request, session=None, registry=registry, checkpointer=saver, thread_id=thread_id, resume={"approved": True, "comment": "QC reviewed"})
    assert completed["status"] == "completed"
    assert registry.de_calls == 1
    assert any(item["node"] == "human_approval" and item["status"] == "approved" for item in completed["trace"])


def test_graph_rejection_skips_deseq2():
    registry = ApprovalRegistry()
    saver = MemorySaver()
    thread_id = "rejection-test"
    request = ResearchRequest(
        request="Analyze RNA-seq differential expression in the study",
        analysis_config={
            "counts_file": "data/counts.tsv", "metadata_file": "data/metadata.tsv",
            "control_group": "control", "treatment_group": "treated", "organism": "human",
        },
    )
    execute_research_workflow(request, session=None, registry=registry, checkpointer=saver, thread_id=thread_id)
    rejected = execute_research_workflow(request, session=None, registry=registry, checkpointer=saver, thread_id=thread_id, resume={"approved": False, "comment": "Need review"})
    assert rejected["status"] == "rejected"
    assert registry.de_calls == 0
