# Task Plan

## Goal
Deliver a reproducible AI-for-science project in complete, independently verifiable modules, followed by concentrated project-specific teaching. The assistant owns architecture, implementation, testing, and routine technical choices; the learner focuses on understanding core design and scientific reasoning.

## Phases
- [complete] P0 Foundation: FastAPI, SQLite, LangGraph planning flow, logging, pytest, Docker.
- [complete] P1 Bulk RNA-seq DESeq2 Skill: QC, Python/R subprocess, public data, plots, provenance, CLI and tests.
- [complete] P2 PubMed Literature Skill: live NCBI E-utilities, citation metadata, SQLite evidence records, search APIs and tests.
- [complete] P3 Core Skill registry and integrated LangGraph workflow: conditional PubMed/QC/DESeq2 execution with trace.
- [complete] P4 Reliability and evaluation: checkpoint/retry, background jobs, human review, golden/bad-case sets, regression/evaluation report.
- [complete] P6 Scientific completeness and learning path: four additional Skills, opt-in g:Profiler enrichment, validated source evidence, generated report, planner evaluation, and hands-on curriculum.
- [complete] P7 Evaluation and reliability baseline: golden/bad-case catalogs, routing/tool/parameter/data/evidence/recovery/report checks, real synthetic-truth DESeq2 precision/recall and repeatability benchmark, loopback binding, and process-local request limiting.

## Acceptance snapshot
- P0: 3 unit/API tests passed; WSL-built container returned `/health` 200 and `/docs` 200.
- P1: real DESeq2 integration passed; manual CLI on 63,677 × 8 public counts; all requested outputs and hashes produced.
- P2: real NCBI ESearch/EFetch and SQLite persistence/lookup succeeded for PMID 24926665.
- P3: full pytest 46 passed; real natural language + PubMed + QC + DESeq2 workflow completed and could be reloaded.
- P4: full pytest 50 passed in 29.34 seconds; evaluator 6/6; `git diff --check` clean.
- P5: Docker Compose image built; `/health`, `/docs`, and `/workbench` returned 200; image loaded R 4.2.2 / DESeq2 1.38.3; real uploaded airway + PubMed + approval + DESeq2 workflow completed with 984 filtered genes and five non-empty downloads.
- P6: full pytest 54 passed; planner evaluator 7/7. Added tests proving gene-list selection and tested-gene custom background.
- Docker rebuild: healthy; `/health` 200; `/skills` returns all eight Skills.
- Real opted-in Compose integration: public airway run completed with 984 significant genes, PMID 24926665, 953 recognized query genes out of 984, 63,677 background genes, g:Profiler release `e114_eg62_p19_9dc92ac8`, and enriched terms in the report. This run explicitly sent only the public demo gene IDs to g:Profiler.
- Added `docs/practical-learning-roadmap.md` with environment checks and five project-specific hands-on lessons.
- P7: expanded evaluation report has 18 enumerated bad-case categories and deterministic metrics for routing, task completion, tool/parameter accuracy, input validation, evidence filtering, failure/empty-result handling, approval resume, duplicates, and report boundaries. Added an optional true DESeq2 benchmark on 1,200 seeded synthetic genes: 20/20 changes found, precision 1.0, recall 1.0, directions correct, and repeat-run numeric results identical.
- P7 reliability: expensive POST routes are limited to 60/minute/client per process; Compose binds only to loopback. Pytest now uses a temporary SQLite DB separate from the Compose volume.
- Final regression after directional report and local rate-limit changes: 58 pytest tests pass; fast and R-backed evaluation reports pass; `git diff --check` clean.
- Compose P7 verification on current host port 8001: healthy; `/health` returns `ok`; `/skills` returns eight Skills; opted-in real public demo reports 63,677 tested genes, 984 significant (512 up / 472 down), and includes outlier/literature-support boundaries.

## Errors encountered
| Error | Diagnosis | Resolution |
|---|---|---|
| DESeq2 heatmap failed: `gpar fill must not be length 0` | Heatmap annotation row names did not match sample column IDs. | Set metadata row names to matched sample IDs; re-ran successfully. |
| Pytest structural filter selected all parameter cases | `invalid_counts_matrix` contains the substring `valid_counts_matrix`. | Renamed the error-case test. |
| PubMed output initially failed in Windows console | GBK stdout could not encode a micro sign in the abstract. | Re-ran with UTF-8 stdout; API stayed Unicode-safe. |
| Existing SQLite table lacked newly added columns | `create_all` does not alter an existing table. | Added/tested a small additive SQLite migration. |
| Missing LangGraph route mapping for a selected QC node | Conditional edge returned `data_quality_check`, but its mapping was absent. | Added the explicit QC edge; targeted and full test suites pass. |
| Docker build from Windows returned EOF | Windows Docker client relay was unstable; WSL build succeeded. | Build and smoke-test through WSL. |
| Container checkpoint SQLite became malformed during combined verification | Local pytest and the running Compose service had written the same bind-mounted SQLite database concurrently. | Stopped Compose, preserved the original as `data/bioresearch.corrupt-backup.sqlite`, recovered SQLite tables with `.recover`, verified recovered integrity, and isolated pytest on a temporary database using `tests/conftest.py`. |
| DESeq2 benchmark with 500 genes failed in `vst()` | The fast variance-stabilizing transform requires at least 1,000 rows. | Increased the synthetic truth fixture to 1,200 genes and reran twice successfully with identical results. |

## Inspection pass 2026-12-04 20:45
- Verified against the running stack, not the docs: `docker compose up -d` no-op, `/health` → `ok`, `/skills` → 8 registered Skills, `/docs` and `/workbench` reachable on 8001; `pytest -q` **58 passed / 32.0s**; worktree clean at `6acfc03`.
- Checked the two numeric claims in README that could drift silently: `R.version` is **4.6.2** and `packageVersion("DESeq2")` is **1.54.0**, matching the "measured on the host (R 4.6.2, DESeq2 1.54.0)" line. No stale numbers found this round.
