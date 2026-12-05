import pytest

from bioresearch_agent.skills.data_quality.counts import DataValidationError
from bioresearch_agent.skills.differential_expression.schemas import DifferentialExpressionConfig
from bioresearch_agent.skills.differential_expression.service import run_deseq2_analysis


def test_rejects_input_path_outside_data_root(tmp_path):
    config = DifferentialExpressionConfig(
        counts_file=tmp_path / "counts.tsv", metadata_file="examples/airway_metadata.tsv",
        control_group="untrt", treatment_group="trt", blocking_column="cell_line", organism="human",
    )
    with pytest.raises(DataValidationError) as exc_info:
        run_deseq2_analysis(config)
    assert exc_info.value.code == "path_outside_data_root"
