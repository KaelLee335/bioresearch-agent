from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import interrupt
from sqlalchemy.orm import Session

from bioresearch_agent.schemas.research import ResearchRequest
from bioresearch_agent.skills.default_registry import default_registry
from bioresearch_agent.skills.registry import SkillError, SkillRegistry


class ResearchState(TypedDict, total=False):
    request: str
    literature_query: str | None
    analysis_config: dict | None
    enable_enrichment: bool
    plan: dict
    selected_skills: list[str]
    literature_search_id: str | None
    literature_articles: list[dict]
    literature_error: dict | None
    analysis_result: dict | None
    analysis_error: dict | None
    enrichment_result: dict | None
    enrichment_error: dict | None
    visualization_result: dict | None
    evidence_validation_result: dict | None
    report_result: dict | None
    approval_rejected: bool
    trace: list[dict]
    status: str


def build_research_graph(session: Session, registry: SkillRegistry = default_registry, checkpointer=None):
    checkpointer = checkpointer or MemorySaver()
    def research_planner(state: ResearchState) -> ResearchState:
        execution = registry.execute(
            "research_planning",
            {
                "request": state["request"],
                "literature_query": state.get("literature_query"),
                "analysis_config": state.get("analysis_config"),
                "enable_enrichment": state.get("enable_enrichment", False),
            },
        )
        trace = state.get("trace", []) + [{"node": "research_planner", **execution.trace}]
        return {"plan": execution.output, "trace": trace}

    def skill_selection(state: ResearchState) -> ResearchState:
        selected = state["plan"]["required_skills"]
        trace = state.get("trace", []) + [{"node": "skill_selection", "status": "completed", "selected_skills": selected}]
        return {"selected_skills": selected, "trace": trace}

    def route_selected_skills(state: ResearchState) -> str:
        if "literature_search" in state.get("selected_skills", []) and state["plan"].get("literature_query"):
            return "literature_search"
        if state.get("analysis_config") and "data_quality_check" in state.get("selected_skills", []):
            return "data_quality_check"
        return "report_generation"

    def route_after_literature(state: ResearchState) -> str:
        if state.get("analysis_config") and "data_quality_check" in state.get("selected_skills", []):
            return "data_quality_check"
        if state.get("literature_articles"):
            return "evidence_validation"
        return "report_generation"

    def literature_search(state: ResearchState) -> ResearchState:
        query = state["plan"].get("literature_query")
        try:
            execution = registry.execute(
                "literature_search",
                {"query": query, "max_results": 20},
                context=session,
            )
            search_id = execution.output["search_id"]
            trace_item = {"node": "literature_search", **execution.trace, "search_id": search_id}
            return {
                "literature_search_id": search_id, "literature_articles": execution.output.get("articles", []),
                "trace": state.get("trace", []) + [trace_item],
            }
        except SkillError as exc:
            trace_item = {"node": "literature_search", **exc.trace, "status": "failed", "error_category": exc.code}
            search_id = getattr(exc, "search_id", None)
            if search_id:
                trace_item["search_id"] = search_id
            return {
                "literature_search_id": search_id,
                "literature_articles": [],
                "literature_error": {"error_category": exc.code, "message": str(exc)},
                "trace": state.get("trace", []) + [trace_item],
            }

    def data_quality_check(state: ResearchState) -> ResearchState:
        try:
            execution = registry.execute("data_quality_check", state["analysis_config"], context=session)
            trace_item = {"node": "data_quality_check", **execution.trace, "report": execution.output}
            return {"trace": state.get("trace", []) + [trace_item]}
        except SkillError as exc:
            trace_item = {"node": "data_quality_check", **exc.trace, "status": "failed", "error_category": exc.code}
            return {
                "analysis_error": {"error_category": exc.code, "message": str(exc)},
                "trace": state.get("trace", []) + [trace_item],
            }

    def route_after_qc(state: ResearchState) -> str:
        if state.get("analysis_error"):
            return "evidence_validation" if state.get("literature_articles") else "report_generation"
        return "differential_expression"

    def differential_expression(state: ResearchState) -> ResearchState:
        approval = interrupt({
            "type": "differential_expression_approval",
            "message": "QC passed. Approve running the DESeq2 analysis?",
            "analysis_config": state["analysis_config"],
        })
        if not isinstance(approval, dict) or not approval.get("approved"):
            trace_item = {"node": "human_approval", "status": "rejected", "comment": approval.get("comment") if isinstance(approval, dict) else None}
            return {"approval_rejected": True, "trace": state.get("trace", []) + [trace_item]}
        trace_prefix = state.get("trace", []) + [{"node": "human_approval", "status": "approved", "comment": approval.get("comment")}]
        try:
            execution = registry.execute("differential_expression", state["analysis_config"], context=session)
            trace_item = {"node": "differential_expression", **execution.trace, "result": execution.output}
            return {"analysis_result": execution.output, "trace": trace_prefix + [trace_item]}
        except SkillError as exc:
            trace_item = {"node": "differential_expression", **exc.trace, "status": "failed", "error_category": exc.code}
            return {
                "analysis_error": {"error_category": exc.code, "message": str(exc)},
                "trace": trace_prefix + [trace_item],
            }

    def route_after_analysis(state: ResearchState) -> str:
        if state.get("approval_rejected"):
            return "evidence_validation" if state.get("literature_articles") else "report_generation"
        if state.get("analysis_error"):
            return "evidence_validation" if state.get("literature_articles") else "report_generation"
        return "scientific_visualization"

    def scientific_visualization(state: ResearchState) -> ResearchState:
        try:
            execution = registry.execute("scientific_visualization", {"plots": state["analysis_result"].get("plots", {})})
            item = {"node": "scientific_visualization", **execution.trace, "result": execution.output}
            return {"visualization_result": execution.output, "trace": state.get("trace", []) + [item]}
        except SkillError as exc:
            item = {"node": "scientific_visualization", **exc.trace, "status": "failed", "error_category": exc.code}
            return {"analysis_error": {"error_category": exc.code, "message": str(exc)}, "trace": state.get("trace", []) + [item]}

    def route_after_visualization(state: ResearchState) -> str:
        if state.get("enable_enrichment") and state.get("analysis_result"):
            return "gene_enrichment"
        return "evidence_validation" if state.get("literature_articles") else "report_generation"

    def gene_enrichment(state: ResearchState) -> ResearchState:
        analysis = state["analysis_result"]
        try:
            execution = registry.execute("gene_enrichment", {
                "differential_expression_file": analysis["differential_expression_file"],
                "organism": state.get("analysis_config", {}).get("organism", "human"),
                "alpha": state.get("analysis_config", {}).get("alpha", 0.05),
                "lfc_threshold": state.get("analysis_config", {}).get("lfc_threshold", 1.0),
            })
            item = {"node": "gene_enrichment", **execution.trace, "result": execution.output}
            return {"enrichment_result": execution.output, "trace": state.get("trace", []) + [item]}
        except SkillError as exc:
            item = {"node": "gene_enrichment", **exc.trace, "status": "failed", "error_category": exc.code}
            return {"enrichment_error": {"error_category": exc.code, "message": str(exc)}, "trace": state.get("trace", []) + [item]}

    def evidence_validation(state: ResearchState) -> ResearchState:
        try:
            execution = registry.execute("evidence_validation", {"articles": state.get("literature_articles", [])})
            item = {"node": "evidence_validation", **execution.trace, "result": execution.output}
            return {"evidence_validation_result": execution.output, "trace": state.get("trace", []) + [item]}
        except SkillError as exc:
            item = {"node": "evidence_validation", **exc.trace, "status": "failed", "error_category": exc.code}
            return {"literature_error": {"error_category": exc.code, "message": str(exc)}, "trace": state.get("trace", []) + [item]}

    def report_generation(state: ResearchState) -> ResearchState:
        validation = state.get("evidence_validation_result") or {}
        valid_pmids = set(validation.get("validated_pmids", []))
        articles = [item for item in state.get("literature_articles", []) if item.get("pmid") in valid_pmids] if validation else []
        report_status = "completed_with_errors" if state.get("literature_error") or state.get("analysis_error") or state.get("enrichment_error") else "completed"
        try:
            execution = registry.execute("research_report", {
                "plan": state["plan"], "run_status": report_status,
                "analysis": state.get("analysis_result"), "enrichment": state.get("enrichment_result"),
                "literature": articles,
            })
            item = {"node": "research_report", **execution.trace, "result": execution.output}
            return {"report_result": execution.output, "trace": state.get("trace", []) + [item]}
        except SkillError as exc:
            item = {"node": "research_report", **exc.trace, "status": "failed", "error_category": exc.code}
            return {"report_result": None, "literature_error": {"error_category": exc.code, "message": str(exc)}, "trace": state.get("trace", []) + [item]}

    def plan_validation(state: ResearchState) -> ResearchState:
        required = {
            "research_objective", "organism", "experimental_condition", "research_question",
            "literature_query", "required_data", "proposed_methods", "required_skills",
            "missing_information", "expected_deliverables",
        }
        if not required.issubset(state.get("plan", {})):
            raise ValueError("Research plan is missing required fields.")
        status = "rejected" if state.get("approval_rejected") else ("completed_with_errors" if state.get("literature_error") or state.get("analysis_error") or state.get("enrichment_error") else "completed")
        trace = state.get("trace", []) + [{"node": "plan_validation", "status": "completed", "detail": "Plan schema validated."}]
        return {"status": status, "trace": trace}

    graph = StateGraph(ResearchState)
    graph.add_node("research_planner", research_planner)
    graph.add_node("skill_selection", skill_selection)
    graph.add_node("literature_search", literature_search)
    graph.add_node("data_quality_check", data_quality_check)
    graph.add_node("differential_expression", differential_expression)
    graph.add_node("scientific_visualization", scientific_visualization)
    graph.add_node("gene_enrichment", gene_enrichment)
    graph.add_node("evidence_validation", evidence_validation)
    graph.add_node("report_generation", report_generation)
    graph.add_node("plan_validation", plan_validation)
    graph.add_edge(START, "research_planner")
    graph.add_edge("research_planner", "skill_selection")
    graph.add_conditional_edges("skill_selection", route_selected_skills, {
        "literature_search": "literature_search",
        "data_quality_check": "data_quality_check",
        "report_generation": "report_generation",
    })
    graph.add_conditional_edges("literature_search", route_after_literature, {
        "data_quality_check": "data_quality_check",
        "report_generation": "report_generation",
    })
    graph.add_conditional_edges("data_quality_check", route_after_qc, {
        "differential_expression": "differential_expression",
        "report_generation": "report_generation",
        "evidence_validation": "evidence_validation",
    })
    graph.add_conditional_edges("differential_expression", route_after_analysis, {
        "scientific_visualization": "scientific_visualization",
        "evidence_validation": "evidence_validation",
        "report_generation": "report_generation",
    })
    graph.add_conditional_edges("scientific_visualization", route_after_visualization, {
        "gene_enrichment": "gene_enrichment",
        "evidence_validation": "evidence_validation",
        "report_generation": "report_generation",
    })
    graph.add_conditional_edges("gene_enrichment", lambda state: "evidence_validation" if state.get("literature_articles") else "report_generation", {
        "evidence_validation": "evidence_validation", "report_generation": "report_generation",
    })
    graph.add_edge("evidence_validation", "report_generation")
    graph.add_edge("report_generation", "plan_validation")
    graph.add_edge("plan_validation", END)
    return graph.compile(checkpointer=checkpointer)


def execute_research_workflow(request: ResearchRequest, session: Session, registry: SkillRegistry = default_registry, checkpointer=None, thread_id: str | None = None, resume: dict | None = None, continue_existing: bool = False) -> ResearchState:
    graph = build_research_graph(session, registry, checkpointer)
    import uuid
    config = {"configurable": {"thread_id": thread_id or str(uuid.uuid4())}}
    if resume is not None:
        from langgraph.types import Command
        return graph.invoke(Command(resume=resume), config=config)
    if continue_existing and checkpointer.get_tuple(config) is not None:
        return graph.invoke(None, config=config)
    return graph.invoke({
        "request": request.request,
        "literature_query": request.literature_query,
        "analysis_config": request.analysis_config.model_dump(mode="json") if request.analysis_config else None,
        "enable_enrichment": request.enable_enrichment,
        "trace": [],
    }, config=config)
