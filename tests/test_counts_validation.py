import pandas as pd
import pytest

from bioresearch_agent.skills.data_quality.counts import DataValidationError, validate_counts_matrix


def test_valid_counts_matrix_is_accepted_without_mutation():
    counts = pd.DataFrame({"gene_id": ["GeneA", "GeneB"], "sample_1": [0, 12], "sample_2": [3, 8]})
    original = counts.copy(deep=True)
    assert validate_counts_matrix(counts) is None
    pd.testing.assert_frame_equal(counts, original)


@pytest.mark.parametrize(
    ("counts", "expected_code"),
    [
        (pd.DataFrame({"id": ["GeneA"], "sample_1": [1]}), "missing_gene_id"),
        (pd.DataFrame({"gene_id": ["", "GeneA"], "sample_1": [1, 2]}), "invalid_gene_id"),
        (pd.DataFrame({"gene_id": ["GeneA", "GeneA"], "sample_1": [1, 2]}), "duplicate_gene_id"),
        (pd.DataFrame([["GeneA", 1, 2]], columns=["gene_id", "sample_1", "sample_1"]), "duplicate_column"),
        (pd.DataFrame({"sample_1": [1], "gene_id": ["GeneA"]}), "gene_id_must_be_first"),
        (pd.DataFrame({"gene_id": ["GeneA"]}), "no_sample_columns"),
        (pd.DataFrame(columns=["gene_id", "sample_1"]), "no_genes"),
        (pd.DataFrame({"gene_id": ["GeneA"], "sample_1": [None]}), "missing_count"),
        (pd.DataFrame({"gene_id": ["GeneA"], "sample_1": [-1]}), "negative_count"),
        (pd.DataFrame({"gene_id": ["GeneA"], "sample_1": [1.5]}), "non_integer_count"),
        (pd.DataFrame({"gene_id": ["GeneA"], "sample_1": ["many"]}), "non_numeric_count"),
        (pd.DataFrame({"gene_id": ["GeneA"], "sample_1": [float("inf")]}), "non_finite_count"),
    ],
    ids=[
        "structural_missing_gene_id", "structural_invalid_gene_id", "structural_duplicate_gene_id",
        "structural_duplicate_column", "structural_gene_id_not_first", "structural_no_sample_columns",
        "structural_no_genes", "counts_missing", "counts_negative", "counts_fractional",
        "counts_non_numeric", "counts_non_finite",
    ],
)
def test_bad_matrix_reports_stable_error(counts, expected_code):
    with pytest.raises(DataValidationError) as exc_info:
        validate_counts_matrix(counts)
    assert exc_info.value.code == expected_code
