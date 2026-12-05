# Workflow

## P0 research planning API

1. Accept a research question through FastAPI.
2. Persist the run in SQLite.
3. Run a deterministic planner node and plan schema validation in LangGraph.
4. Persist node trace and structured plan.
5. Return a run identifier and plan.

No literature search or biological analysis is inferred from this planning endpoint.

## P1 standalone differential-expression Skill

1. Read counts and metadata TSVs from the configured data root.
2. Validate IDs, numeric raw counts, metadata groups/replicates, and exact sample matching.
3. Create a new run output directory and JSON config.
4. Execute the packaged R script with a timeout and capture its log.
5. Validate DESeq2 result schema, plots, status, and runtime metadata.
6. Write SHA-256 hashes and a final success/failure manifest.

## P2 target

Research request → structured plan → missing-input review → Skill selection → count/metadata QC → DESeq2 → PubMed search → evidence-linked interpretation → report. Statistical outputs, literature evidence, interpretation, hypotheses, and limitations remain separate.

## Integrated analysis with literature

`POST /runs` queues a research request and returns a run ID. The path is plan → skill selection → PubMed (when selected) → data QC → human approval → DESeq2 → plan validation. A QC failure prevents the DESeq2 node from running; a human can reject the analysis after QC. Poll `GET /runs/{run_id}` to reload status, results, literature evidence, and trace. Interrupted or failed checkpointed work can be continued with `POST /runs/{run_id}/resume`.
