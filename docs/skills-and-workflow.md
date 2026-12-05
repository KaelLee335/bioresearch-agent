# Skill registry and research workflow

## Registry contract

Every registered Skill has a versioned manifest with name, description, Pydantic input/output JSON Schemas, preconditions, required tools, execution steps, stable error behavior, validation rules, and human-review requirements. `SkillRegistry.execute` validates both input and output, measures elapsed time, and returns an execution trace. It does not accept arbitrary Python/R code or free-form tool names.

The current registry contains:

| Skill | Purpose | Required tools |
|---|---|---|
| `research_planning` | Convert request into a structured plan and missing-input list | none |
| `data_quality_check` | Validate counts/metadata and report sample/group dimensions | Pandas, NumPy |
| `differential_expression` | Run actual DESeq2 and validate outputs | Rscript, DESeq2, ggplot2, pheatmap |
| `literature_search` | Retrieve PubMed records and persist source-linked evidence | NCBI E-utilities, SQLite |
| `scientific_visualization` | Check PCA, volcano, and heatmap files produced by DESeq2 | PNG artifacts |
| `gene_enrichment` | Run opt-in g:Profiler over-representation using all tested genes as the custom background | g:Profiler API |
| `evidence_validation` | Check PMID, title, source URL, uniqueness, and DOI shape | PubMed record fields |
| `research_report` | Assemble validated outputs and scientific interpretation boundaries into Markdown | Pydantic schemas |

List manifests with `GET /skills`. Execute a Skill directly with `POST /skills/{skill_name}/execute` and its Pydantic input payload. Direct Skill execution returns the validated output plus a trace.

## LangGraph workflow

The research graph has explicit nodes and conditional routing:

```mermaid
flowchart LR
  Request --> Planner[research_planner Skill]
  Planner --> Select[skill_selection]
  Select -->|literature_search selected| PubMed[literature_search Skill]
  Select -->|analysis inputs provided| QC[data_quality_check]
  Select -->|no runnable inputs| Report[research_report]
  PubMed --> QC
  PubMed --> Evidence[evidence_validation]
  QC -->|pass| Approval{Human approval}
  QC -->|fail| Evidence
  Approval -->|approve| DE[differential_expression]
  Approval -->|reject| Report
  DE --> Viz[scientific_visualization]
  Viz -->|opt in| Enrich[gene_enrichment]
  Viz -->|otherwise| Evidence
  Enrich --> Evidence
  Evidence --> Report
  Report --> Validate[plan_validation]
  Validate --> Result[Persist report and execution trace]
```

For a literature request, the planner selects `literature_search`; the graph runs ESearch/EFetch through the registry and validates returned evidence before report inclusion. For a DE request without input files, the planner lists missing inputs and does not claim that analysis ran. With files, the graph runs QC and pauses for explicit approval before DESeq2.

The current planner uses deterministic keyword rules and an explicit optional `literature_query`; it does not pretend to be an LLM. A later module may add model-assisted planning behind the same structured schema and validation boundary.

## Trace fields

Workflow traces record graph node, Skill name/version, input parameters, status, elapsed time, selected Skills, and persisted literature search ID. `GET /runs/{run_id}` reloads the plan, trace, and any associated literature evidence. Failed NCBI searches retain the search failure category and do not produce citations.

## Current boundary

Gene enrichment is off by default. The user must opt in because selected gene IDs and all tested gene IDs are sent to g:Profiler. It uses the tested genes as a custom background and g:Profiler's FDR-adjusted results; this is over-representation analysis, not pathway activity inference.

## Integrated analysis request

`POST /runs` can include an `analysis_config` object with count/metadata paths (resolved below `data/`), condition contrast, optional blocking column, and thresholds. The graph runs the data-quality Skill first and pauses for human approval before calling DESeq2. If QC fails, the run completes with an error trace and skips R. This API accepts existing workspace paths; browser upload is a later frontend module. See [the P4 guide](p4-reliability-guide.md) for async status and approval calls.

```json
{
  "request": "Analyze the airway dexamethasone RNA-seq contrast and related literature",
  "literature_query": "24926665[PMID]",
  "enable_enrichment": false,
  "analysis_config": {
    "counts_file": "examples/airway_counts.tsv",
    "metadata_file": "examples/airway_metadata.tsv",
    "control_group": "untrt",
    "treatment_group": "trt",
    "blocking_column": "cell_line",
    "organism": "human"
  }
}
```
## Integrated end-to-end verification

A real `POST /runs` request with the public `airway` count/metadata paths and literature query `24926665[PMID]` completed successfully on 2026-12-02. PubMed evidence is linked by search ID; `GET /runs/{run_id}` reloads the analysis summary, validated report, and literature record.

The run demonstrates a working integrated path. It is still a technical reproduction on public data; it does not establish a mechanism or a new biological discovery.
