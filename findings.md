# Findings

## Environment (2026-12-02, Asia/Shanghai)
- Workspace `D:\ba` contains no visible project files and is not a Git repository.
- Python 3.12.10, uv, pytest, Git 2.49.0, Docker CLI 29.9.3 available.
- Docker daemon responds (server 29.1.3).
- `Rscript` not found; real DESeq2 cannot run until R/Bioconductor are installed or containerized.
- Project should be created at `D:\ba\bioresearch-agent` to avoid overwriting.

## Architecture
See README and docs/architecture.md; initial boundary is Python/FastAPI/LangGraph/SQLite plus Rscript subprocess for scientific analysis.

## MVP boundary
P0 establishes runnable infrastructure and a small deterministic planning graph. It does not claim literature retrieval or biological analysis yet. P1 uses a documented count matrix fixture explicitly labeled simulated and a real DESeq2 runtime. P2 joins planning, PubMed, skill execution, evidence, and report.

## Dependencies / data to obtain
- P0 Python: FastAPI, Uvicorn, LangGraph, Pydantic, SQLAlchemy, pytest, httpx (pin through lockfile once network/package index availability is confirmed).
- P1 R: R >= 4.3, BiocManager, DESeq2, ggplot2, pheatmap (or ComplexHeatmap); Python pandas/numpy for validation/results.
- P1 fixture: small simulated integer gene-count matrix + sample metadata, generated with seed and labeled synthetic; later replace/add a public processed GEO count dataset with accession, source URL, license, and preprocessing recorded.
- P2 PubMed E-utilities over HTTPS; no invented citations.
- Docker Engine is running; R environment strategy to decide after checking availability of suitable local base image/network.

## P0 implementation update
- Added health endpoint, run creation/retrieval, SQLite persistence, LangGraph planning+schema validation, tests and container files.
- `uv sync --extra dev`: succeeded; dependency lock generated.
- `uv run pytest -q`: 3 passed.
- Docker build attempted twice (standard and host network); both failed at pip build dependency download with `unexpected EOF`. Need resolve container package access/build pipeline before P0 passes.
- Rscript remains unavailable, intentionally not required for P0; P1 needs an R/Bioconductor environment.

## P0 verified
- P0 acceptance now met: local tests pass and the WSL-built container responds at `/health` and `/docs`.
- R environment verified with explicit `R_LIBS_USER`; versions: R 4.6.2, DESeq2 1.54.0, ggplot2 4.0.4, pheatmap 1.0.13, BiocManager 1.30.27.
- Environment detail: raw Codex process did not find `Rscript` on PATH and initially did not load the user's R package library. Full executable path + `R_LIBS_USER` succeeded. `.env.example` captures both.

## Collaboration mode (current)
- The researcher clarified that learning should be practice-oriented and the assistant should finish the design first, then teach it.
- `docs/learning-contract.md` is now authoritative for teaching approach.
- P1 design choices are pre-selected as v1 defaults with rationale in `docs/p1-task.md`; implementation is divided into five lessons.

## P1 verified data and result
- Data: Bioconductor `airway` 1.34.0, original public study Himes et al. PLoS ONE 2014, PMID 24926665, GEO GSE52778.
- Input dimensions: 63,677 genes × 8 samples. Metadata has 4 cell lines paired across untreated and dexamethasone conditions.
- Model: `~ cell_line + condition`; explicit contrast `trt` / `untrt`.
- R runtime: R 4.6.2; DESeq2 1.54.0; ggplot2 4.0.4; pheatmap 1.0.13; jsonlite 2.0.0; matrixStats 1.5.0.
- Demonstration run: 23.7 seconds; 984 rows pass result display rule at alpha 0.05 and absolute LFC >= 1. Full table preserves all 63,677 gene rows.
- Results are a technical reproduction on public data, not claims of causality or new discoveries.

## P2 literature module design
- Uses NCBI ESearch `sort=relevance` for retrieval order and EFetch XML for citation metadata; the rank is NCBI's order, not a model-generated relevance score.
- NCBI API behavior verified live with PMID 24926665; returned title, abstract, 16 authors, year 2014, DOI 10.1371/journal.pone.0099625, and source URL.
- The live API route persisted the search and evidence in SQLite and a GET lookup returned the same PMID.
- NCBI policy: default limit is 3 requests/second; tool and optional email are included/configurable, with API key optional.

## P2 verification
- NCBI ESearch + EFetch for `24926665[PMID]` returned exactly one record: title, abstract, 16 authors, 2014, DOI `10.1371/journal.pone.0099625`, PubMed URL.
- Live API POST returned 200 and a `search_id`; GET returned 200 and the same PMID from SQLite.
- E-utilities request identity includes `tool=BioResearchAgent`; optional email/API key are configurable. Default rate is limited to <=3 requests/sec.
- Database query captures query, max_results, sort order, source, total/returned counts, retrieval time, status/errors; articles capture bibliographic fields, rank and source.

## P3 integrated workflow verification
- Real workflow request selected `data_quality_check`, `differential_expression`, and `literature_search`.
- Trace order: research_planner → skill_selection → literature_search → data_quality_check → differential_expression → plan_validation.
- Response was HTTP 201, status completed, PMID 24926665 attached, DESeq2 status succeeded, 984 genes passed `padj < .05` and `|LFC| >= 1` display filter; analysis runtime 24.562 sec.
- GET of the research run returned the same analysis result and retrieved literature record.
- A bad-path graph test ensures QC failure prevents DESeq2 execution.

## P7 evaluation and environment findings (2026-12-04)
- `uv run pytest -q`: final suite 58 passed. `uv run python scripts/evaluate_agent.py --with-deseq2`: deterministic orchestration/data/evidence/report checks passed; synthetic known-truth DESeq2 run had precision=1.0, recall=1.0, correct directions, and identical numeric results on repeat.
- Mocked workflow metrics verify graph routing, parameter pass-through, approval resume, tool failures/empty literature handling, and duplicate calls; they do not claim live external-service latency or semantic claim-to-paper entailment.
- Current Compose host port is `127.0.0.1:8001`, because Enterprise Support Agent V2 owns host port 8000. Container listens on 8000 internally. The earlier `curl.exe -sS http://127.0.0.1:8000/health` failed with `curl: (7) Failed to connect ... port 8000`; `http://127.0.0.1:8001/health` returns `{"status":"ok"}`.
- Compose and host pytest previously shared `data/bioresearch.sqlite`, causing `sqlite3.DatabaseError: database disk image is malformed`. Original preserved at `data/bioresearch.corrupt-backup.sqlite`; SQLite `.recover` produced an integrity-valid active database. Pytest now points at a unique temp SQLite file (`tests/conftest.py`), preventing repeat collisions.
