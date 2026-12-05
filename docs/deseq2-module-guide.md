# Concentrated learning guide: DESeq2 analysis module

## What this module does

It accepts raw gene counts plus sample metadata, validates both, invokes the actual R/Bioconductor DESeq2 implementation, validates the output contract, and records provenance. It is a standalone Skill that can be called from the CLI now and registered with the Agent in the next workflow phase.

## Real dataset and actual run

The example is Bioconductor `airway` 1.34.0, derived from human airway smooth muscle RNA-seq in GEO GSE52778. Eight libraries come from four cell lines, each measured untreated and after dexamethasone. `cell_line` is therefore a paired/blocking factor and the fitted design is `~ cell_line + condition`. The comparison is `trt` over `untrt`.

A real run on 63,677 rows completed with R 4.6.2 and DESeq2 1.54.0 in 23.7 seconds. With `alpha=0.05`, `|log2FoldChange| >= 1`, and DESeq2's independent filtering, the module flagged 984 genes. This count describes this run and its thresholds; it does not establish causal effects or a general biological mechanism.

Dataset provenance is in `data/examples/README.md`. The data exporter is `scripts/prepare_airway_example.R`.

## Data flow

```mermaid
flowchart LR
  CLI --> Config[Pydantic config]
  Config --> Paths[Path and file checks]
  Paths --> QC[Count and metadata validation]
  QC --> JSON[Run-scoped JSON config]
  JSON --> Process[Python subprocess with timeout]
  Process --> R[Rscript]
  R --> DE[DESeq2 model and explicit contrast]
  DE --> Files[TSV, PCA, volcano, heatmap, R versions]
  Files --> Check[Python output validation]
  Check --> Provenance[Hashes, run metadata, status]
```

## Important implementation locations

- Input and scientific table checks: `app/bioresearch_agent/skills/data_quality/counts.py`
- Pydantic analysis contract: `app/bioresearch_agent/skills/differential_expression/schemas.py`
- Path policy, metadata QC, subprocess, result checks, hashes: `app/bioresearch_agent/skills/differential_expression/service.py`
- DESeq2 and plots: `r_scripts/deseq2_analysis.R`
- CLI: `app/bioresearch_agent/cli.py`
- Unit and integration checks: `tests/test_counts_validation.py`, `tests/test_metadata_validation.py`, `tests/test_deseq2_integration.py`

## Why the design is split this way

- Python is good at API/CLI control, path restrictions, validation, subprocess management, and hashing.
- R/DESeq2 remains responsible for the established statistical model. Python does not reproduce or approximate the algorithm.
- JSON carries small, explicit parameters; TSV carries the large matrices.
- The subprocess receives an argument array, not a shell string, and has a timeout.
- Both Python and R check key input assumptions; successful process exit alone is insufficient, so Python also validates required result files and columns.
- The design formula is constructed from validated column names. User input is never evaluated as R code.

## Statistical choices

- DESeq2 fits negative-binomial generalized linear models to integer counts and estimates library size factors and gene-wise dispersion.
- The formula `~ cell_line + condition` controls stable differences between paired cell lines while estimating the condition coefficient.
- The explicit `contrast=c("condition", "trt", "untrt")` makes the log2 fold change direction unambiguous: treatment relative to control.
- `padj` is DESeq2's Benjamini-Hochberg adjusted p-value; the result table retains unadjusted `pvalue` and `padj`.
- DESeq2's default independent filtering and Cook's-distance behavior are retained. No custom low-count prefilter or LFC shrinkage is added in v1.
- The `significant` flag is a separate display/filter convenience: `padj < alpha` and `abs(log2FoldChange) >= lfc_threshold`.
- PCA and the top-variable-gene heatmap use variance-stabilized counts for visualization, not for the DE test.

## Run it

From `D:\ba\bioresearch-agent`:

```powershell
uv sync --extra dev
uv run pytest -q
uv run python -m bioresearch_agent.cli analyze `
  --counts examples/airway_counts.tsv `
  --metadata examples/airway_metadata.tsv `
  --control untrt `
  --treatment trt `
  --blocking-column cell_line `
  --organism human
```

`.env.example` shows the Rscript executable and R package library settings. The app loads a project-local `.env` if present. The input paths are relative to `data/`; the module confines them to that root and creates a new result directory under `data/results/`.

To regenerate the public example files, install the `airway` Bioconductor data package and run `Rscript scripts/prepare_airway_example.R` from the project root.

## Errors and troubleshooting

The CLI prints stable JSON error categories such as `sample_mismatch`, `insufficient_replicates`, `path_outside_data_root`, `rscript_not_found`, `r_timeout`, `deseq2_failed`, and `invalid_result_schema`. The complete child process output is saved as `execution.log` when an analysis directory has been created.

- `rscript_not_found`: check `BIORESEARCH_RSCRIPT` in `.env` and use the full executable path.
- missing R packages: set `R_LIBS_USER` to the library containing DESeq2, ggplot2, pheatmap, jsonlite and matrixStats.
- sample mismatch: compare count column names with metadata `sample_id`; no silent row dropping/reordering occurs except deterministic metadata reorder to match counts.
- rank-deficient design: the blocking factor is confounded with condition or the design has insufficient independent samples. The R script rejects this before fitting.
- missing output: check `execution.log` and `status.json`; the Python runner only marks success after validating the result table and all three plots.

## Current limits

- Two condition groups and one optional blocking factor are supported.
- At least three sample rows per condition are required as a v1 project guardrail; it is not a universal theorem about all DESeq2 designs.
- The module requires the Windows R installation configured in `.env` when run locally. The P0 Python Docker image does not yet contain the R runtime; containerizing the combined science runtime is a deployment follow-up.
- The module is not yet connected to the LangGraph Skill registry or a file-upload endpoint.
- The public example is human data; organism is recorded as provenance but does not alter DESeq2's model.

