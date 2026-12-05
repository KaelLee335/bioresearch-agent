# Phase 2 module: Bulk RNA-seq DESeq2 Skill

## Status: implemented and locally verified

The module accepts TSV counts and metadata, validates raw counts, sample mappings, two-group contrasts and replicate guardrails, optionally blocks on a metadata factor, runs DESeq2 through a real Rscript subprocess, generates the requested plots, validates outputs, and writes provenance plus SHA-256 hashes.

### Selected design

- Public example data: Bioconductor `airway` 1.34.0 / GEO GSE52778; export script and provenance are in `scripts/prepare_airway_example.R` and `data/examples/README.md`.
- Design: `~ cell_line + condition`; explicit contrast `trt` over `untrt`.
- Guardrail: at least 3 rows per condition; this is a project default, not a universal DESeq2 minimum.
- No arbitrary formula evaluation; only a simple validated metadata column can be used as the blocking term.
- Result flag: `padj < alpha` AND `abs(log2FoldChange) >= lfc_threshold`; full unfiltered result columns remain present.

### Inputs and outputs

Inputs are `.tsv` files below `data/` (max 2 GiB each). Counts begin with unique `gene_id`; every following column is a sample. Metadata includes `sample_id`, `condition`, and the optional blocking column. Count samples must match metadata exactly.

Each new run writes under `data/results/<run-id>/`: `analysis_config.json`, `differential_expression.tsv`, `pca.png`, `volcano.png`, `heatmap.png`, `r_runtime.json`, `analysis_metadata.json`, `status.json`, and `execution.log`.

### Run

```powershell
uv sync --extra dev
uv run pytest -q
uv run python -m bioresearch_agent.cli analyze --counts examples/airway_counts.tsv --metadata examples/airway_metadata.tsv --control untrt --treatment trt --blocking-column cell_line --organism human
```

See [deseq2-module-guide.md](deseq2-module-guide.md) for implementation map, design rationale, failure handling, and concentrated learning notes.

### Verification

A real local run on 63,677 genes × 8 samples completed with DESeq2. Results, all three plots, runtime metadata, execution trace, and hashes were written. Current full pytest verification is recorded in `progress.md`.


