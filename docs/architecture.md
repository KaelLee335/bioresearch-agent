# Architecture and interfaces

## P0 runtime

`POST /runs` accepts a `ResearchRequest`, persists the input, and returns a run ID with HTTP 202. SQLite stores status, input, structured plan JSON, trace JSON, and LangGraph checkpoints. `GET /runs/{id}` retrieves the current record. DESeq2 workflows pause after QC until a human approves or rejects them. The deterministic planner records uncertainty and does not infer biological facts beyond the request text. Future LLM planning must validate against the same schema and preserve missing information.

## Python/R contract (P1)

Python validates input paths and formats, creates a run-scoped immutable `config.json` with group names, design formula, organism, parameters, input hashes, and output directory, and invokes `Rscript` with a timeout and a controlled environment. R reads integer counts plus metadata, runs DESeq2, writes a results TSV, plots, package/session metadata, hashes, and `status.json`. Nonzero exit or malformed status is a tool failure; partial output is never marked successful. Raw files are read-only.

## Security boundary

The API does not execute user-provided code or shell strings. File paths are resolved under configured input/output roots; upload size/type limits are enforced; raw count data is read without modification; and generated outputs are stored separately. R is invoked as an argument array with a timeout. Expensive POST routes have a process-local per-client rate limit. The Compose port binds to loopback. Logs avoid credentials, but local execution logs can contain filesystem paths and subprocess output; treat the local data volume as sensitive.

## MVP choices

SQLite is accessed using SQLAlchemy and persistent LangGraph checkpoints. LangGraph is a single graph, not a multi-agent system. The deterministic planner is currently rules based. The per-process limiter and SQLite store are single-instance controls, not shared multi-worker infrastructure.
