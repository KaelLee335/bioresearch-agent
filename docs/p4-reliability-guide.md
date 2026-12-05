# P4 reliability and evaluation lab

## What changed

`POST /runs` saves the request before scheduling work and returns HTTP 202 with a `run_id`. Poll `GET /runs/{run_id}` for progress. The graph checkpoint is stored by LangGraph's `SqliteSaver` in the configured SQLite database, keyed by the run ID. On application startup, records left `pending` or `running` are marked `interrupted`; continue one with `POST /runs/{run_id}/resume`.

If the workflow includes a DESeq2 analysis, the graph first validates the input files. After QC passes, it pauses at a human approval interrupt. Review the proposed files and contrast, then call:

```json
POST /runs/{run_id}/approval
{"approved": true, "comment": "Reviewed the contrast and design"}
```

Set `approved` to `false` to end the run as `rejected`. Rejected runs never invoke the DESeq2 Skill. The approval decision and comment are stored in the execution trace.

Typical run statuses are:

```text
pending -> running -> needs_approval -> running -> completed
                  \-> completed_with_errors
                  \-> interrupted -> running (resume)
                  \-> failed -> running (resume)
needs_approval -> running -> rejected
```

## Retry and recovery policy

PubMed already retries transient HTTP failures with bounded attempts. Validation errors and terminal HTTP failures are not retried. A persisted LangGraph checkpoint lets the operator continue a failed/interrupted run from its latest saved graph state. Do not add automatic retries around the DESeq2 subprocess: it creates files and can consume substantial compute. A manual recovery should inspect `GET /runs/{id}` and `data/results/` first.

This version uses FastAPI `BackgroundTasks`: graph state and run records persist, but the in-process task scheduler is not a durable queue. An interrupted run is surfaced and can be resumed through the API; it is not silently restarted. SQLite checkpointing is intended for this local learning/demo scale. For concurrent production workers, use a durable queue and a production-grade checkpoint store such as PostgreSQL.

## Regression evaluation

Run:

```powershell
uv run python scripts/evaluate_agent.py
```

The suite in `docs/evaluation/golden_cases.json` covers plan-only, literature-only, analysis-only, and combined requests. Two malformed requests cover input rejection. The report includes total accuracy, Skill-routing accuracy, and invalid-input rejection rate, and is written to `data/evaluation_report.json`. The tests also exercise a real graph pause/resume using LangGraph's in-memory saver and an API-level QC -> approval rejection flow using the public airway fixture. They do not grade biological interpretation or claim scientific accuracy from a planner-routing score.

## Practice: understand the checkpoint boundary

1. Start the API, submit an analysis request, and note that the first response is HTTP 202 with an ID.
2. Poll until `needs_approval`; inspect the QC report and requested contrast in the trace.
3. Reject the run and confirm the terminal status is `rejected` and there is no `differential_expression` trace node.
4. Submit again and approve. The R analysis runs only after approval; inspect its output paths and provenance.
5. Run the evaluator, then deliberately change one expected Skill in the JSON fixture. The command should report a mismatch and exit with a failing status. Restore the expected value.

The LangGraph SQLite checkpointer is documented for lightweight synchronous use; its official reference cautions that it does not scale to multiple concurrent threads. The project intentionally keeps this P4 runtime local and small.
