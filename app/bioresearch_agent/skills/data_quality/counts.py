from __future__ import annotations

import numpy as np
import pandas as pd


class DataValidationError(ValueError):
    """A stable, user-safe error raised when scientific input data is invalid."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> None:
    raise DataValidationError(code, message)


def validate_counts_matrix(counts: pd.DataFrame) -> None:
    """Validate gene IDs and raw integer counts without modifying the input."""
    if "gene_id" not in counts.columns:
        _fail("missing_gene_id", "The count matrix must contain a 'gene_id' column.")
    if counts.columns.duplicated().any():
        _fail("duplicate_column", "Count matrix column names must be unique.")
    if counts.columns[0] != "gene_id":
        _fail("gene_id_must_be_first", "The first count matrix column must be 'gene_id'.")
    if counts.shape[1] < 2:
        _fail("no_sample_columns", "The count matrix must contain at least one sample column.")
    if counts.empty:
        _fail("no_genes", "The count matrix must contain at least one gene row.")

    gene_ids = counts["gene_id"]
    if gene_ids.isna().any() or gene_ids.astype("string").str.strip().eq("").any():
        _fail("invalid_gene_id", "Gene IDs must be present and non-empty.")
    if gene_ids.duplicated().any():
        _fail("duplicate_gene_id", "Gene IDs must be unique.")

    sample_counts = counts.iloc[:, 1:]
    if sample_counts.isna().any().any():
        _fail("missing_count", "Count values cannot be missing.")
    numeric = sample_counts.apply(pd.to_numeric, errors="coerce")
    if numeric.isna().any().any():
        _fail("non_numeric_count", "Every sample value must be numeric.")
    values = numeric.to_numpy(dtype=np.float64)
    if not np.isfinite(values).all():
        _fail("non_finite_count", "Count values must be finite.")
    if (values < 0).any():
        _fail("negative_count", "Raw counts cannot be negative.")
    if not np.equal(values, np.floor(values)).all():
        _fail("non_integer_count", "Raw counts must be whole numbers; normalized values are not accepted.")
