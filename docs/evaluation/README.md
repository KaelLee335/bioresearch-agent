# Agent evaluation protocol

Run `uv run python scripts/evaluate_agent.py` for the fast deterministic suite, or add `--with-deseq2` to execute the real R analysis twice on a generated synthetic benchmark with known truth. The command writes `data/evaluation_report.json` and exits nonzero if a required gate fails.

## What the report measures

| Metric | Evaluation method | What a passing score means |
|---|---|---|
| Planner/tool selection | Golden requests compared with exact expected Skills | Every included request selects the expected Skill set |
| Task success | Complete LangGraph route with explicitly mocked Skills | State transitions, nodes, review interrupt, and report assembly complete |
| Tool-call accuracy | Captured mock registry calls vs expected list and frequency | Every expected Skill runs once; no duplicate call in this scenario |
| Parameter accuracy | Captured QC, DE, and enrichment payloads compared with the request | Contrast, organism, paths, thresholds and opt-in reach the right Skill |
| Data validation | Valid and invalid count/design TSVs checked against stable error codes | All included acceptance and bad-input cases are classified correctly |
| Evidence / citation checks | PMID/title/URL/DOI consistency and rejected-record filtering | Only structurally valid, source-linked PMIDs reach the report |
| Recovery | MemorySaver interrupt after QC, then explicit resume | DE does not run before approval and the checkpointed workflow completes after approval |
| Scientific correctness | Optional real DESeq2 on 1,200 synthetic genes, 12 samples, 20 known changes | Precision/recall thresholds, directions, and repeat-run numeric equality pass |
| Latency | Planner microbenchmark, mocked workflow, and optional R execution durations | Measures only the named local components |

The checked-in `golden_cases.json` defines normal tool-selection requests. `bad_cases.json` enumerates 18 expected failure and edge-case categories. The machine report names which categories are exercised by this deterministic suite.

## Important limits

- Workflow success, tool selection, and parameter metrics use mock Skills. They verify orchestration contracts, not a live NCBI or g:Profiler availability check. Separate integration smoke runs exercise those services.
- The citation metric checks metadata consistency and provenance filtering. It does not prove that an article's content supports a biological claim; that needs human review or a separately curated claim–evidence benchmark.
- Synthetic DESeq2 performance is an engineering check with known truth, not biological evidence or a measure of general scientific validity.
- No LLM is called. The planner is rules based, so LLM latency and token cost do not apply; external provider cost is reported as not measured.
- The report's bad-case catalog is broader than the compact automated benchmark. Tool timeouts, long-running process-kill recovery, security penetration, and multi-user rate-limit behavior still require dedicated stress tests before production.

## Reproducibility

The synthetic benchmark uses NumPy seed `20261204` and negative-binomial counts. The DESeq2 check compares full result columns across two runs under the same local R/library environment. The report records precision, recall, direction agreement, repeat equality, and each execution time. The benchmark files are temporary; no synthetic rows are persisted as study data.

To add a regression case, edit the golden/bad-case JSON, extend `evaluation.py` with the expected assertion, then run the fast and real-analysis suites. Do not adjust expected results merely to match a failing implementation; investigate the case first.
