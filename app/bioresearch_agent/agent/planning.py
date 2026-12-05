from __future__ import annotations

from bioresearch_agent.schemas.research import ResearchPlan, ResearchRequest


def build_research_plan(payload: ResearchRequest) -> ResearchPlan:
    request = payload.request.strip()
    lowered = request.lower()
    organism = "mouse" if any(word in lowered for word in ("mouse", "mice", "小鼠")) else None
    needs_literature = payload.literature_query is not None or any(
        word in lowered for word in ("literature", "pubmed", "paper", "文献", "通路", "pathway", "相关研究")
    )
    needs_analysis = payload.analysis_config is not None or any(word in lowered for word in ("rna-seq", "rnaseq", "差异表达", "gene expression", "基因表达"))
    required_data = ["Gene count matrix", "Sample metadata"] if needs_analysis else []
    methods = (["Differential expression analysis with DESeq2"] if needs_analysis else [])
    methods += (["PubMed E-utilities search"] if needs_literature else [])
    skills = (["data_quality_check", "differential_expression"] if needs_analysis else [])
    if needs_analysis and payload.enable_enrichment:
        skills.append("gene_enrichment")
        methods.append("g:Profiler GO / KEGG / Reactome over-representation analysis")
    skills += (["literature_search"] if needs_literature else [])
    missing = []
    if needs_analysis and payload.analysis_config is None:
        missing = ["Counts matrix", "Sample metadata", "Control and treatment labels", "Experimental design / blocking factor"]
    deliverables = (["Differential expression table", "PCA plot", "Volcano plot", "Heatmap"] if needs_analysis else [])
    if needs_literature:
        deliverables.append("Retrieved literature records with PMID and source links")
    if needs_analysis:
        skills.append("scientific_visualization")
    if needs_literature:
        skills.append("evidence_validation")
    skills.append("research_report")
    if needs_literature or needs_analysis:
        # Preserve deterministic registry order while avoiding duplicate entries.
        skills = list(dict.fromkeys(skills))
    if not deliverables:
        deliverables = ["Structured research plan"]
    literature_query = payload.literature_query or (request if needs_literature else None)
    return ResearchPlan(
        research_objective=request,
        organism=organism,
        experimental_condition=None,
        research_question=request,
        literature_query=literature_query,
        required_data=required_data,
        proposed_methods=methods,
        required_skills=skills,
        missing_information=missing,
        expected_deliverables=deliverables,
    )
