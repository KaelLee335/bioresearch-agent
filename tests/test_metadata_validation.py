import pandas as pd
import pytest

from bioresearch_agent.skills.data_quality.counts import DataValidationError
from bioresearch_agent.skills.differential_expression.schemas import DifferentialExpressionConfig
from bioresearch_agent.skills.differential_expression.service import _validate_metadata


@pytest.fixture
def config():
    return DifferentialExpressionConfig(
        counts_file="examples/counts.tsv",
        metadata_file="examples/metadata.tsv",
        control_group="control",
        treatment_group="treated",
        organism="human", blocking_column="cell_line",
    )


def valid_metadata():
    return pd.DataFrame({
        "sample_id": ["c1", "c2", "c3", "t1", "t2", "t3"],
        "condition": ["control"] * 3 + ["treated"] * 3,
        "cell_line": ["b1", "b2", "b3", "b1", "b2", "b3"],
    })


def test_metadata_is_reordered_to_match_count_columns(config):
    metadata = valid_metadata().iloc[[3, 0, 4, 1, 5, 2]]
    result = _validate_metadata(metadata, ["c1", "c2", "c3", "t1", "t2", "t3"], config)
    assert result["sample_id"].tolist() == ["c1", "c2", "c3", "t1", "t2", "t3"]


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda df: df.drop(columns="condition"), "missing_metadata_column"),
        (lambda df: pd.concat([df, df.iloc[[0]]], ignore_index=True), "duplicate_sample_id"),
        (lambda df: df.iloc[:-1].copy(), "sample_mismatch"),
        (lambda df: df.assign(condition="control"), "invalid_condition_groups"),
        (lambda df: df.assign(condition=["control", "control", "treated", "treated", "treated", "treated"]), "insufficient_replicates"),
        (lambda df: df.assign(cell_line=""), "invalid_blocking_value"),
    ],
    ids=["missing-condition", "duplicate-sample", "sample-mismatch", "unknown-group", "low-replicates", "blank-batch"],
)
def test_metadata_validation_rejects_invalid_inputs(config, mutate, code):
    with pytest.raises(DataValidationError) as exc_info:
        _validate_metadata(mutate(valid_metadata()), ["c1", "c2", "c3", "t1", "t2", "t3"], config)
    assert exc_info.value.code == code


def test_metadata_rejects_unsafe_r_formula_column_name():
    cfg = DifferentialExpressionConfig(
        counts_file="examples/counts.tsv", metadata_file="examples/metadata.tsv",
        condition_column="condition; system", control_group="control", treatment_group="treated", organism="human", blocking_column="cell_line",
    )
    with pytest.raises(DataValidationError, match="R-safe"):
        _validate_metadata(valid_metadata(), ["c1", "c2", "c3", "t1", "t2", "t3"], cfg)




