# 5-minute BioResearch Agent demo script

## Scenario

Use the public Bioconductor `airway` example to compare dexamethasone-treated and untreated airway smooth-muscle samples, while retrieving a real PubMed record. The files are `data/examples/airway_counts.tsv` and `data/examples/airway_metadata.tsv`.

## Demo sequence

1. Start with `docker compose up --build` (or `uv run uvicorn bioresearch_agent.main:app --reload` in the local environment), then open `http://127.0.0.1:8001/workbench`. The container uses Debian's R/DESeq2 packages; its analysis provenance reports the exact installed versions.
2. Upload the two TSV files. Set control=`untrt`, treatment=`trt`, condition column=`condition`, blocking column=`cell_line`, organism=`human`; use PubMed query `24926665[PMID]` for a deterministic article example.
3. Show the run ID and planner output, then explain the graph trace: planning → skill selection → literature search → QC.
4. At `needs_approval`, inspect sample counts, contrast, and design formula. Approve the DESeq2 run.
5. Review the differential expression table, PCA, volcano plot, heatmap, PubMed metadata, and downloadable Markdown report.
6. If you want to demonstrate pathway over-representation, opt in before submitting. Explain that the selected and tested gene IDs go to g:Profiler, and that over-representation does not establish pathway activity or a causal mechanism.
7. Run `uv run --extra dev python scripts/smoke_compose.py` to replay the container demo. For opted-in pathway enrichment on the public demo data, set `$env:BIORESEARCH_ENABLE_ENRICHMENT='true'` first. Then run `uv run pytest -q` and `uv run python scripts/evaluate_agent.py --with-deseq2`.

## What to say about the data

The airway example is public data distributed with Bioconductor's experiment-data package. It includes four human airway smooth-muscle cell lines under untreated and dexamethasone conditions. It is an engineering and methods demo, not a new biological discovery.

## Expected P4/P5 behavior

- The UI gets a run ID before analysis work starts and refreshes status by polling.
- Invalid or mismatched TSV input fails at QC and does not reach DESeq2.
- A successful QC creates a human approval pause.
- Rejection records the review comment and never starts DESeq2.
- Analysis files can only be downloaded through the artifact route for the run that produced them.
- PubMed records retain PMID and source URL; the report distinguishes evidence from interpretation.
