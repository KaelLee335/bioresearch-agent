from __future__ import annotations

from sqlalchemy.orm import Session

from bioresearch_agent.agent.planning import build_research_plan
from bioresearch_agent.schemas.research import ResearchPlan, ResearchRequest
from bioresearch_agent.skills.data_quality.schemas import DataQualityReport
from bioresearch_agent.skills.differential_expression.schemas import DifferentialExpressionConfig, DifferentialExpressionResult
from bioresearch_agent.skills.differential_expression.service import run_deseq2_analysis, validate_analysis_inputs
from bioresearch_agent.skills.literature.schemas import PubMedSearchRequest, PubMedSearchResponse
from bioresearch_agent.skills.literature.service import search_and_persist
from bioresearch_agent.skills.enrichment.schemas import GeneEnrichmentConfig, GeneEnrichmentResult
from bioresearch_agent.skills.enrichment.service import run_gene_enrichment
from bioresearch_agent.skills.evidence.schemas import EvidenceValidationInput, EvidenceValidationOutput
from bioresearch_agent.skills.evidence.service import validate_pubmed_evidence
from bioresearch_agent.skills.report.schemas import ReportInput, ReportOutput
from bioresearch_agent.skills.report.service import generate_research_report
from bioresearch_agent.skills.visualization.schemas import VisualizationInput, VisualizationOutput
from bioresearch_agent.skills.visualization.service import validate_plot_artifacts
from bioresearch_agent.skills.registry import SkillRegistry


def _planning_handler(payload: ResearchRequest, _context) -> ResearchPlan:
    return build_research_plan(payload)


def _literature_handler(payload: PubMedSearchRequest, context) -> PubMedSearchResponse:
    session = context if isinstance(context, Session) else context.get("session") if isinstance(context, dict) else None
    if session is None:
        raise ValueError("literature_search requires a database session for evidence persistence")
    return search_and_persist(session, payload)


def _quality_handler(payload: DifferentialExpressionConfig, _context) -> DataQualityReport:
    return DataQualityReport.model_validate(validate_analysis_inputs(payload))


def _deseq2_handler(payload: DifferentialExpressionConfig, _context) -> DifferentialExpressionResult:
    return run_deseq2_analysis(payload)


def _enrichment_handler(payload: GeneEnrichmentConfig, _context) -> GeneEnrichmentResult:
    return run_gene_enrichment(payload)


def build_default_registry() -> SkillRegistry:
    registry = SkillRegistry()
    registry.register(
        name="research_planning",
        description="Create a structured research plan and identify required data and Skills.",
        input_model=ResearchRequest,
        output_model=ResearchPlan,
        handler=_planning_handler,
        preconditions=["A research request is available."],
        required_tools=[],
        execution_steps=["Identify topic and organism cues", "Detect whether literature or count analysis is requested", "List methods, missing inputs and deliverables"],
        error_handling=["Reject malformed request using the input schema"],
        validation_rules=["All required plan fields must be present", "No scientific result is asserted"],
        human_review_requirements=["Review missing study details before running a biological analysis"],
    )
    registry.register(
        name="data_quality_check",
        description="Validate a raw count matrix, sample metadata, groups, replicate guardrail and safe input paths.",
        input_model=DifferentialExpressionConfig,
        output_model=DataQualityReport,
        handler=_quality_handler,
        preconditions=["Counts and metadata TSV paths are below data/"],
        required_tools=["Pandas", "NumPy"],
        execution_steps=["Validate file and headers", "Validate raw integer counts", "Match samples and groups", "Check minimum replicate count"],
        error_handling=["Return stable DataValidationError categories"],
        validation_rules=["No input mutation", "Exact count/metadata sample match", "At least three samples in each selected group"],
        human_review_requirements=["Review model design and blocking factor before DESeq2"],
    )
    registry.register(
        name="differential_expression",
        description="Run bulk RNA-seq differential expression with the DESeq2 R package.",
        input_model=DifferentialExpressionConfig,
        output_model=DifferentialExpressionResult,
        handler=_deseq2_handler,
        preconditions=["Input QC passes", "Rscript and DESeq2 are available", "Contrast and design are specified"],
        required_tools=["Rscript", "DESeq2", "ggplot2", "pheatmap"],
        execution_steps=["Write run JSON config", "Invoke Rscript with timeout", "Validate result table and plots", "Write provenance and hashes"],
        error_handling=["Capture stderr and status.json", "Reject partial result bundles", "Enforce subprocess timeout"],
        validation_rules=["Explicit treatment/control contrast", "Complete DESeq2 result schema", "All required plots non-empty"],
        human_review_requirements=["Interpret results as associations; review study design and QC"],
    )
    registry.register(
        name="literature_search",
        description="Search PubMed and persist source-linked article evidence without generating citations.",
        input_model=PubMedSearchRequest,
        output_model=PubMedSearchResponse,
        handler=_literature_handler,
        preconditions=["A search query is available"],
        required_tools=["NCBI E-utilities", "SQLite"],
        execution_steps=["Search PubMed via ESearch", "Fetch PMID records via EFetch", "Persist query and article evidence"],
        error_handling=["Retry transient requests", "Persist failed search status", "Return an empty list for no results"],
        validation_rules=["PMID comes from ESearch", "Fetched records match returned PMIDs", "Missing DOI/abstract remain null"],
        human_review_requirements=["Review relevance and source before citing a paper as support for a claim"],
    )
    registry.register(
        name="scientific_visualization",
        description="Validate the PCA, volcano, and heatmap artifacts generated by the DESeq2 workflow.",
        input_model=VisualizationInput, output_model=VisualizationOutput, handler=validate_plot_artifacts,
        preconditions=["DESeq2 completed and produced plots below data/results/"], required_tools=["PNG artifacts"],
        execution_steps=["Check required plot set", "Check paths stay below results root", "Check each PNG is non-empty"],
        error_handling=["Reject missing, empty, or out-of-root plot files"],
        validation_rules=["PCA, volcano, and heatmap must all be present"],
        human_review_requirements=["Review plot axes, grouping, and outliers before scientific interpretation"],
    )
    registry.register(
        name="gene_enrichment",
        description="Run g:Profiler g:GOSt over-representation analysis on DESeq2 significant genes using all tested genes as the background.",
        input_model=GeneEnrichmentConfig, output_model=GeneEnrichmentResult, handler=_enrichment_handler,
        preconditions=["The researcher opted in to send selected gene IDs and the tested-gene background to g:Profiler", "DESeq2 output is validated"],
        required_tools=["g:Profiler g:GOSt API"],
        execution_steps=["Read significant IDs and tested-gene universe", "Submit GO/KEGG/Reactome sources", "Return adjusted terms and g:Profiler data version"],
        error_handling=["Bound transient retries and timeouts", "Return stable external-service errors"],
        validation_rules=["Use configured tested genes as custom background", "Preserve FDR-adjusted p-values and annotation version"],
        human_review_requirements=["Treat enrichment as over-representation, not pathway activity or mechanism"],
    )
    registry.register(
        name="evidence_validation",
        description="Validate retrieved PubMed record identifiers and source links before report inclusion.",
        input_model=EvidenceValidationInput, output_model=EvidenceValidationOutput, handler=validate_pubmed_evidence,
        preconditions=["PubMed records were retrieved through ESearch and EFetch"], required_tools=["Pydantic", "PubMed metadata"],
        execution_steps=["Check numeric PMID", "Check unique PMID and non-empty title", "Check source URL matches PMID", "Check DOI shape"],
        error_handling=["Return rejected records and stable reason codes"],
        validation_rules=["No new citation or DOI is generated"],
        human_review_requirements=["Confirm the paper supports the intended claim before citing it"],
    )
    registry.register(
        name="research_report",
        description="Assemble a deterministic report from validated statistical outputs, enrichment terms, and retrieved evidence.",
        input_model=ReportInput, output_model=ReportOutput, handler=generate_research_report,
        preconditions=["A validated research plan is available"], required_tools=["Pydantic schemas"],
        execution_steps=["Separate statistical results and enrichment", "Link retrieved PMIDs", "Include interpretation limits and provenance"],
        error_handling=["Reject report inputs that do not match the schema"],
        validation_rules=["Do not generate unsupported biological claims", "Distinguish evidence from hypotheses"],
        human_review_requirements=["Review conclusions, paper relevance, and experimental limitations"],
    )
    return registry


default_registry = build_default_registry()
