# BioResearch Agent

A runnable AI-for-science workflow for bulk RNA-seq research. You upload a count matrix and sample metadata, describe the study in plain language, and the agent plans the analysis, checks the data, runs **real R/DESeq2**, draws the standard figures, retrieves PubMed evidence, and assembles a report in which every number is traceable to a tool execution.

The design rule is that four things never share a bucket: statistically executed results, literature evidence, model-written interpretation, and unverified hypotheses. A sentence in the report can always be traced back to a result row, a PMID, or a labelled hypothesis.

## What the demo does

```text
count matrix + metadata  →  research plan  →  input/QC validation  →  DESeq2 (R)
                          →  PCA / volcano / heatmap  →  PubMed evidence  →  report
```

1. Submit a run with a literature query and an analysis config (`POST /runs`).
2. The planner turns the request into a structured plan: organism, condition, contrast, required data, required Skills, missing information.
3. `data_quality_check` validates the matrix and metadata — non-negative integer counts, matching sample names, group sizes, forbidden normalized values such as TPM/FPKM.
4. The run pauses at `needs_approval`; approving it starts DESeq2 with an explicit contrast and optional blocking factor.
5. `differential_expression` executes `Rscript` and returns the full DESeq2 table (baseMean, log2FoldChange, lfcSE, stat, pvalue, padj).
6. `scientific_visualization` validates the PCA, volcano and heatmap artifacts produced by the same workflow.
7. `literature_search` + `evidence_validation` attach PubMed records with PMID, DOI, source and retrieval time.
8. `research_report` assembles the report from validated outputs; the run record keeps parameters, R and package versions, file hashes and timings.

## Quick start

```bash
docker compose up --build
```

| Surface | URL |
|---|---|
| Workbench (upload + review UI) | http://127.0.0.1:8001/workbench |
| API docs | http://127.0.0.1:8001/docs |
| Health | http://127.0.0.1:8001/health |
| Registered Skills | http://127.0.0.1:8001/skills |

The container image bundles Python plus Debian-packaged R/Bioconductor DESeq2, so the analysis runs inside the stack with no host R installation. Host port **8001** is used because another local service already owns 8000. Uploaded files, SQLite records, checkpoints and results persist under the mounted `data/` directory.

A worked end-to-end request — literature query plus contrast — is in [docs/skills-and-workflow.md](docs/skills-and-workflow.md). `POST /runs` returns an ID immediately; poll `GET /runs/{id}`, approve with `POST /runs/{id}/approval`, and continue an interrupted run with `POST /runs/{id}/resume`.

### CLI, without the API

```bash
uv sync --extra dev
uv run python -m bioresearch_agent.cli analyze \
  --counts examples/airway_counts.tsv --metadata examples/airway_metadata.tsv \
  --control untrt --treatment trt --blocking-column cell_line --organism human
```

Each run writes a new directory under `data/results/` containing the DE table, three plots, a run log, and a provenance record.

### Tests

```bash
uv run pytest -q                 # 69 tests: unit, API, live DESeq2, rate limiting, recovery, Skill contracts
uv run python scripts/evaluate_agent.py --with-deseq2
```

## Architecture

```mermaid
flowchart LR
  API[FastAPI] --> Planner[LangGraph planner]
  Planner --> Registry[Skill registry]
  Registry --> QC[data_quality_check]
  Registry --> DE[differential_expression]
  Registry --> LIT[literature_search]
  Registry --> ENR[gene_enrichment]
  Registry --> REP[research_report]
  QC -->|validated paths| DE
  DE -->|JSON config + TSV| R[Rscript / DESeq2]
  R --> Artifacts[DE table, PCA, volcano, heatmap]
  Artifacts --> REP
  LIT --> PubMed[(PubMed E-utilities)]
  LIT --> Evidence[(SQLite evidence rows)]
  Evidence --> REP
  ENR -.opt-in.-> GProfiler[(g:Profiler)]
  REP --> Report[Report + run record]
```

Python owns orchestration, path validation, process execution, persistence and provenance. R owns the statistical model and the scientific plots. Small parameters travel as JSON; the count matrix and metadata travel as TSV files. Every R run records the script version, the package versions reported by `sessionInfo()`, the resolved parameters, the wall time, and SHA-256 hashes of the output files.

## Skills

Eight versioned Skills, each with an input schema, preconditions, validation rules and its own tests. The agent selects and schedules Skills; it does not contain the domain logic in its prompt.

| Skill | Responsibility |
|---|---|
| `research_planning` | Structured research plan: organism, condition, contrast, required data, missing information |
| `literature_search` | PubMed E-utilities search; persists source-linked records, never invents PMIDs or DOIs |
| `data_quality_check` | Count matrix and metadata validation, replicate guardrail, safe input paths |
| `differential_expression` | Bulk RNA-seq DE via R/DESeq2 with an explicit contrast and optional blocking factor |
| `scientific_visualization` | Validates the PCA, volcano and heatmap artifacts of the same run |
| `gene_enrichment` | Opt-in g:Profiler over-representation on significant genes, tested genes as background |
| `evidence_validation` | Checks that every cited identifier and source link exists before it enters a report |
| `research_report` | Deterministic report assembly from validated statistical and evidence outputs |

`GET /skills` returns the live registry with schemas.

## Reliability and control

- **Background execution with checkpoints.** Runs are submitted asynchronously and persisted through LangGraph SQLite checkpoints, so a process restart does not lose a finished DESeq2 job.
- **Human approval gate.** DESeq2 does not start until the run is approved; the approval decision is recorded.
- **Resume.** `POST /runs/{id}/resume` continues interrupted or failed runs from the last checkpoint.
- **Input safety.** All paths resolve below `data/`; uploads are extension- and size-checked (`.tsv`, 100 MB per file); original data is opened read-only and results go to their own directory.
- **Cost control.** Expensive POST routes are rate-limited to 60 requests per client per minute in the single local process.
- **No hidden LLM evaluation.** The evaluation suite scores tool calls, parameters, data checks and evidence identifiers against expected values; no model judges its own answer.

## Evaluation

```bash
uv run python scripts/evaluate_agent.py               # planning, routing, tools, data, evidence, boundaries, bad cases
uv run python scripts/evaluate_agent.py --with-deseq2  # adds a real R/DESeq2 known-truth benchmark
```

The suite covers normal research requests, missing inputs, malformed files, mismatched sample sheets, wrong groupings, tool failures, absent literature, insufficient evidence, statistical misreading, unreasonable hypotheses, duplicate tool calls, and interrupted-run recovery. Scores are computed against expected tool calls, parameters, data checks and evidence identifiers.

The DESeq2 benchmark runs synthetic negative-binomial counts with a known differential gene set, so the expected answer is exact: **20/20 known-truth genes recovered, precision 1.0, recall 1.0, all directions correct**, and a repeat run on the same machine reproduces identical numbers. Measured on the host (R 4.6.2, DESeq2 1.54.0): 15.8 s first run, 11.2 s repeat. Methodology and metric definitions are in [docs/evaluation/README.md](docs/evaluation/README.md).

The **shipped image runs a different R** — Debian's R 4.2.2 with DESeq2 1.38.3, not the host's 4.6.2/1.54.0 — so the numbers above were host-only until 2026-12-04, when the same airway example was run inside `bioresearch-agent-api-1` (`r_scripts/deseq2_analysis.R`) and compared with a host run: **byte-identical log2 fold changes (max |Δ| 0.0000 over 33,469 genes) and the same 4,028 genes at padj < 0.05**. Two Bioconductor majors apart, same answer on this dataset. Provenance of that container run is in `data/results/_container_r_check/r_runtime.json`; the image does not ship `scripts/`, so the known-truth benchmark itself still has to be run on a host.

Current state on the host (2026-12-07): **69 pytest tests pass**, the Compose stack is healthy on `127.0.0.1:8001`, and all eight Skills are registered. (58 of those were the suite as of 2026-12-04; the eleven added on 2026-12-07 pin the eight default Skill contracts — preconditions, execution steps, error handling, validation rules and human-review requirements — so a silently degraded description fails the suite instead of the user.)

## Scientific scope

- Two condition groups plus one optional blocking factor, minimum three samples per group.
- Raw integer counts only; normalized values (TPM/FPKM) are rejected rather than silently transformed.
- DESeq2's adjusted p-values and independent filtering are preserved; the significance flag additionally applies a configured absolute fold-change threshold.
- Differential expression and the plots describe association and exploratory structure; causal or mechanistic claims are marked as hypotheses in the report.
- The bundled example is Bioconductor `airway` (GEO GSE52778), a public human airway smooth-muscle dataset, exported by [scripts/prepare_airway_example.R](scripts/prepare_airway_example.R).

## Configuration

Copy `.env.example` to `.env` and adjust as needed:

| Variable | Purpose |
|---|---|
| `BIORESEARCH_RSCRIPT` | Path to `Rscript` (defaults to `Rscript` on `PATH`) |
| `R_LIBS_USER` | R library holding DESeq2, ggplot2, pheatmap, jsonlite, matrixStats |
| `BIORESEARCH_DATA_ROOT` | Root for uploads, results and generated files |
| `BIORESEARCH_DATABASE_URL` | SQLite database URL |
| `NCBI_EMAIL`, `NCBI_API_KEY` | Optional PubMed contact and rate settings |

Enrichment is the only outbound call that sends gene identifiers. It is off unless a run sets `enable_enrichment: true`, and then it sends the significant genes plus the full tested-gene list as the custom background.

## Documentation

| Document | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Module boundaries and data flow |
| [docs/skills-and-workflow.md](docs/skills-and-workflow.md) | Skill contracts and the end-to-end request |
| [docs/deseq2-module-guide.md](docs/deseq2-module-guide.md) | DESeq2 Skill internals, inputs, outputs, troubleshooting |
| [docs/pubmed-module-guide.md](docs/pubmed-module-guide.md) | PubMed client, evidence fields, rate behaviour |
| [docs/p4-reliability-guide.md](docs/p4-reliability-guide.md) | Checkpoints, approval, resume, failure taxonomy |
| [docs/evaluation/README.md](docs/evaluation/README.md) | Evaluation categories, metrics, benchmark design |
| [docs/demo-script.md](docs/demo-script.md) | Scripted walkthrough of the demo |

## Repository layout

```text
app/bioresearch_agent/
  api/            FastAPI routers
  agent/          LangGraph graph, planning, routing
  skills/         the eight Skills, one package each
  database/       SQLAlchemy models and SQLite access
  schemas/        Pydantic request/response and Skill schemas
  security/       path, upload and execution guards
  evaluation.py   deterministic scoring used by the scripts
r_scripts/        DESeq2, visualization, enrichment entry points
data/             examples, uploads, results (generated)
tests/            unit, API, live-DESeq2 and rate-limit tests
frontend/         upload and review workbench
docs/             architecture, Skill, reliability and evaluation guides
```
