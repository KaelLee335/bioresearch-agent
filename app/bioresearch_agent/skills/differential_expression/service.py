from __future__ import annotations

import hashlib
import csv
import json
import logging
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pandas as pd

from bioresearch_agent.settings import DATA_ROOT, PROJECT_ROOT, RESULTS_ROOT, R_LIBS_USER, RSCRIPT_EXECUTABLE
from bioresearch_agent.skills.data_quality.counts import DataValidationError, validate_counts_matrix
from bioresearch_agent.skills.differential_expression.schemas import DifferentialExpressionConfig, DifferentialExpressionResult

logger = logging.getLogger(__name__)
REQUIRED_RESULT_COLUMNS = {"gene_id", "baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj", "significant"}
PLOT_NAMES = {"pca": "pca.png", "volcano": "volcano.png", "heatmap": "heatmap.png"}
MAX_INPUT_BYTES = 2 * 1024 * 1024 * 1024


def _resolve_under(path: Path, root: Path, label: str, *, must_exist: bool) -> Path:
    resolved_root = root.resolve()
    resolved = (path if path.is_absolute() else resolved_root / path).resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise DataValidationError("path_outside_data_root", f"{label} must be inside {resolved_root}.") from exc
    if must_exist and (not resolved.is_file()):
        raise DataValidationError("input_file_not_found", f"{label} does not exist or is not a file.")
    return resolved


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_tsv(path: Path, label: str, **kwargs) -> pd.DataFrame:
    if path.suffix.lower() != ".tsv":
        raise DataValidationError("file_type_not_allowed", f"{label} must be a .tsv file.")
    if path.stat().st_size > MAX_INPUT_BYTES:
        raise DataValidationError("input_too_large", f"{label} exceeds the 2 GiB input limit.")
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            header = next(csv.reader(stream, delimiter="\t"), None)
        if not header or any(not item.strip() for item in header):
            raise DataValidationError("invalid_tsv_header", f"{label} must have non-empty column names.")
        if len(header) != len(set(header)):
            raise DataValidationError("duplicate_column", f"{label} column names must be unique.")
        return pd.read_csv(path, sep="\t", **kwargs)
    except DataValidationError:
        raise
    except (UnicodeDecodeError, pd.errors.ParserError, csv.Error, StopIteration) as exc:
        raise DataValidationError("invalid_tsv", f"{label} is not a readable tab-separated file.") from exc


def _write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _validate_metadata(metadata: pd.DataFrame, sample_ids: list[str], cfg: DifferentialExpressionConfig) -> pd.DataFrame:
    for column_name in (cfg.condition_column, cfg.blocking_column):
        if column_name and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.]*", column_name):
            raise DataValidationError("invalid_column_name", "Condition and batch column names must be simple R-safe identifiers.")
    required = {"sample_id", cfg.condition_column}
    if cfg.blocking_column:
        required.add(cfg.blocking_column)
    missing_columns = sorted(required - set(metadata.columns))
    if missing_columns:
        raise DataValidationError("missing_metadata_column", f"Metadata is missing required columns: {', '.join(missing_columns)}.")
    if metadata.columns.duplicated().any():
        raise DataValidationError("duplicate_metadata_column", "Metadata column names must be unique.")
    if metadata["sample_id"].isna().any() or metadata["sample_id"].astype("string").str.strip().eq("").any():
        raise DataValidationError("invalid_sample_id", "Metadata sample IDs must be present and non-empty.")
    metadata = metadata.copy()
    metadata["sample_id"] = metadata["sample_id"].astype(str).str.strip()
    if metadata["sample_id"].duplicated().any():
        raise DataValidationError("duplicate_sample_id", "Metadata sample IDs must be unique.")
    count_set, metadata_set = set(sample_ids), set(metadata["sample_id"])
    if count_set != metadata_set:
        missing = sorted(count_set - metadata_set)
        extra = sorted(metadata_set - count_set)
        details = []
        if missing:
            details.append(f"missing metadata for: {', '.join(missing[:8])}")
        if extra:
            details.append(f"metadata has unmatched samples: {', '.join(extra[:8])}")
        raise DataValidationError("sample_mismatch", "; ".join(details) or "Count and metadata samples do not match.")
    if metadata[cfg.condition_column].isna().any() or metadata[cfg.condition_column].astype("string").str.strip().eq("").any():
        raise DataValidationError("invalid_condition", "Condition labels cannot be missing or blank.")
    metadata[cfg.condition_column] = metadata[cfg.condition_column].astype(str).str.strip()
    observed = set(metadata[cfg.condition_column])
    expected = {cfg.control_group, cfg.treatment_group}
    if observed != expected:
        raise DataValidationError("invalid_condition_groups", f"Expected exactly groups {sorted(expected)}; found {sorted(observed)}.")
    for group in (cfg.control_group, cfg.treatment_group):
        n = int((metadata[cfg.condition_column] == group).sum())
        if n < 3:
            raise DataValidationError("insufficient_replicates", f"Group '{group}' has {n} samples; v1 requires at least 3 biological replicates.")
    if cfg.blocking_column:
        if metadata[cfg.blocking_column].isna().any() or metadata[cfg.blocking_column].astype("string").str.strip().eq("").any():
            raise DataValidationError("invalid_blocking_value", "Blocking-factor values cannot be missing or blank.")
        metadata[cfg.blocking_column] = metadata[cfg.blocking_column].astype(str).str.strip()
    return metadata.set_index("sample_id").loc[sample_ids].reset_index()


def _validate_outputs(output_dir: Path) -> tuple[Path, dict[str, Path], dict, dict]:
    status_path = output_dir / "status.json"
    if not status_path.is_file():
        raise DataValidationError("missing_status", "R analysis did not write status.json.")
    status = json.loads(status_path.read_text(encoding="utf-8"))
    if status.get("status") != "succeeded":
        raise DataValidationError(status.get("error_category", "r_execution_failed"), status.get("message", "R analysis failed."))
    result_path = output_dir / "differential_expression.tsv"
    metadata_path = output_dir / "r_runtime.json"
    if not result_path.is_file() or not metadata_path.is_file():
        raise DataValidationError("missing_analysis_output", "R analysis is missing its result table or runtime metadata.")
    results = pd.read_csv(result_path, sep="\t")
    missing = REQUIRED_RESULT_COLUMNS - set(results.columns)
    if missing:
        raise DataValidationError("invalid_result_schema", f"Result table is missing columns: {', '.join(sorted(missing))}.")
    plots: dict[str, Path] = {}
    for key, filename in PLOT_NAMES.items():
        path = output_dir / filename
        if not path.is_file() or path.stat().st_size == 0:
            raise DataValidationError("missing_plot", f"Required plot is missing or empty: {filename}.")
        plots[key] = path
    significant_mask = results["significant"].fillna(False).astype(bool)
    fold_change = pd.to_numeric(results["log2FoldChange"], errors="coerce")
    def top_genes(frame: pd.DataFrame) -> list[dict]:
        ranked = frame.assign(_padj=pd.to_numeric(frame["padj"], errors="coerce"))
        ranked = ranked.sort_values(["_padj", "gene_id"], ascending=[True, True], na_position="last").head(10)
        return [{
            "gene_id": str(row.gene_id), "log2_fold_change": float(row.log2FoldChange),
            "adjusted_p_value": float(row.padj),
        } for row in ranked.itertuples() if pd.notna(row.log2FoldChange) and pd.notna(row.padj)]

    summary = {
        "tested_gene_count": int(len(results)),
        "significant_gene_count": int(significant_mask.sum()),
        "upregulated_gene_count": int((significant_mask & (fold_change > 0)).sum()),
        "downregulated_gene_count": int((significant_mask & (fold_change < 0)).sum()),
        "top_upregulated_genes": top_genes(results.loc[significant_mask & (fold_change > 0)]),
        "top_downregulated_genes": top_genes(results.loc[significant_mask & (fold_change < 0)]),
    }
    return result_path, plots, summary, json.loads(metadata_path.read_text(encoding="utf-8"))


def _load_validated_inputs(cfg: DifferentialExpressionConfig) -> tuple[Path, Path, pd.DataFrame, pd.DataFrame]:
    counts_path = _resolve_under(cfg.counts_file, DATA_ROOT, "counts_file", must_exist=True)
    metadata_path = _resolve_under(cfg.metadata_file, DATA_ROOT, "metadata_file", must_exist=True)
    counts = _read_tsv(counts_path, "counts_file", dtype={"gene_id": "string"})
    validate_counts_matrix(counts)
    metadata = _read_tsv(metadata_path, "metadata_file", dtype={"sample_id": "string"})
    samples = [str(column) for column in counts.columns[1:]]
    metadata = _validate_metadata(metadata, samples, cfg)
    return counts_path, metadata_path, counts, metadata


def validate_analysis_inputs(config: DifferentialExpressionConfig | dict) -> dict:
    """Run the full Python-side input QC without invoking R or modifying input files."""
    cfg = config if isinstance(config, DifferentialExpressionConfig) else DifferentialExpressionConfig.model_validate(config)
    _, _, counts, metadata = _load_validated_inputs(cfg)
    groups = metadata[cfg.condition_column].value_counts().to_dict()
    return {
        "gene_count": int(len(counts)),
        "sample_ids": [str(value) for value in counts.columns[1:]],
        "sample_count": int(len(counts.columns) - 1),
        "group_counts": {str(key): int(value) for key, value in groups.items()},
        "blocking_column": cfg.blocking_column,
        "design_formula": f"~ {cfg.blocking_column} + {cfg.condition_column}" if cfg.blocking_column else f"~ {cfg.condition_column}",
    }


def run_deseq2_analysis(config: DifferentialExpressionConfig | dict) -> DifferentialExpressionResult:
    """Run a validated count-matrix analysis with real DESeq2 via Rscript."""
    cfg = config if isinstance(config, DifferentialExpressionConfig) else DifferentialExpressionConfig.model_validate(config)
    counts_path, metadata_path, _, _ = _load_validated_inputs(cfg)

    if cfg.output_dir:
        output_dir = _resolve_under(cfg.output_dir, RESULTS_ROOT, "output_dir", must_exist=False)
        output_dir.mkdir(parents=True, exist_ok=False)
    else:
        run_id = str(uuid4())
        output_dir = RESULTS_ROOT / run_id
        output_dir.mkdir(parents=True, exist_ok=False)
    run_id = output_dir.name
    script = PROJECT_ROOT / "r_scripts" / "deseq2_analysis.R"
    if not script.is_file():
        raise DataValidationError("analysis_script_missing", "Packaged DESeq2 R script is missing.")
    executable = shutil.which(RSCRIPT_EXECUTABLE) if not Path(RSCRIPT_EXECUTABLE).is_absolute() else RSCRIPT_EXECUTABLE
    if not executable or not Path(executable).is_file():
        raise DataValidationError("rscript_not_found", "Rscript was not found; set BIORESEARCH_RSCRIPT to its full path.")

    r_config = {
        "schema_version": "1.0",
        "counts_file": str(counts_path),
        "metadata_file": str(metadata_path),
        "condition_column": cfg.condition_column,
        "control_group": cfg.control_group,
        "treatment_group": cfg.treatment_group,
        "blocking_column": cfg.blocking_column,
        "organism": cfg.organism,
        "alpha": cfg.alpha,
        "lfc_threshold": cfg.lfc_threshold,
        "output_dir": str(output_dir),
    }
    config_path = output_dir / "analysis_config.json"
    _write_json(config_path, r_config)
    started = time.monotonic()
    env = os.environ.copy()
    if R_LIBS_USER:
        env["R_LIBS_USER"] = R_LIBS_USER
    try:
        completed = subprocess.run(
            [str(executable), "--vanilla", str(script), str(config_path)],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=cfg.timeout_seconds,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - started
        (output_dir / "execution.log").write_text(f"TIMEOUT after {cfg.timeout_seconds}s\n{exc.stderr or ''}", encoding="utf-8")
        _write_json(output_dir / "status.json", {"schema_version": "1.0", "status": "failed", "error_category": "r_timeout", "message": f"Rscript exceeded {cfg.timeout_seconds} seconds."})
        raise DataValidationError("r_timeout", f"DESeq2 exceeded the {cfg.timeout_seconds}-second timeout.") from exc

    elapsed = time.monotonic() - started
    (output_dir / "execution.log").write_text(
        f"exit_code={completed.returncode}\n--- stdout ---\n{completed.stdout}\n--- stderr ---\n{completed.stderr}",
        encoding="utf-8",
    )
    try:
        if completed.returncode != 0:
            status = json.loads((output_dir / "status.json").read_text(encoding="utf-8")) if (output_dir / "status.json").exists() else {}
            category = status.get("error_category", "r_execution_failed")
            message = status.get("message", completed.stderr[-2000:] or "Rscript failed.")
            raise DataValidationError(category, message)
        result_path, plots, summary, r_runtime = _validate_outputs(output_dir)
        significant = summary["significant_gene_count"]
        analysis_metadata = {
            **r_runtime,
            "run_id": run_id,
            "parameters": r_config,
            "execution_seconds": round(elapsed, 3),
            "hashes_sha256": {
                "counts_file": _sha256(counts_path),
                "metadata_file": _sha256(metadata_path),
                "analysis_config.json": _sha256(config_path),
                "r_script": _sha256(script),
                "differential_expression.tsv": _sha256(result_path),
                **{path.name: _sha256(path) for path in plots.values()},
            },
        }
        _write_json(output_dir / "analysis_metadata.json", analysis_metadata)
        _write_json(output_dir / "status.json", {
            "schema_version": "1.0", "status": "succeeded", "run_id": run_id,
            "significant_gene_count": significant,
            "outputs": ["differential_expression.tsv", "pca.png", "volcano.png", "heatmap.png", "analysis_metadata.json", "execution.log"],
        })
    except Exception as exc:
        if isinstance(exc, DataValidationError):
            category, message = exc.code, str(exc)
        else:
            category, message = "output_validation_failed", str(exc)
        _write_json(output_dir / "status.json", {"schema_version": "1.0", "status": "failed", "run_id": run_id, "error_category": category, "message": message})
        raise

    logger.info("DESeq2 analysis succeeded", extra={"run_id": run_id, "output_dir": str(output_dir)})
    return DifferentialExpressionResult(
        run_id=run_id,
        status="succeeded",
        output_dir=output_dir,
        differential_expression_file=result_path,
        plots=plots,
        significant_gene_count=significant,
        tested_gene_count=summary["tested_gene_count"],
        upregulated_gene_count=summary["upregulated_gene_count"],
        downregulated_gene_count=summary["downregulated_gene_count"],
        top_upregulated_genes=summary["top_upregulated_genes"],
        top_downregulated_genes=summary["top_downregulated_genes"],
        design_formula=str(r_runtime.get("design_formula", "")),
        contrast={str(key): str(value) for key, value in r_runtime.get("contrast", {}).items()},
        execution_seconds=round(elapsed, 3),
    )


