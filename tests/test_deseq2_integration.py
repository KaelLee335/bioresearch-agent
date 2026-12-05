from pathlib import Path
import shutil

import pytest

from bioresearch_agent.settings import PROJECT_ROOT, RSCRIPT_EXECUTABLE
from bioresearch_agent.skills.differential_expression.schemas import DifferentialExpressionConfig
from bioresearch_agent.skills.differential_expression.service import run_deseq2_analysis


@pytest.mark.integration
def test_real_airway_dataset_runs_through_deseq2():
    rscript = Path(RSCRIPT_EXECUTABLE)
    if not rscript.is_file() and not shutil.which(RSCRIPT_EXECUTABLE):
        pytest.skip("Rscript not configured; set BIORESEARCH_RSCRIPT in .env")
    config = DifferentialExpressionConfig(
        counts_file="examples/airway_counts.tsv",
        metadata_file="examples/airway_metadata.tsv",
        control_group="untrt",
        treatment_group="trt",
        blocking_column="cell_line",
        organism="human",
    )
    result = run_deseq2_analysis(config)
    assert result.status == "succeeded"
    assert result.differential_expression_file.is_file()
    assert set(result.plots) == {"pca", "volcano", "heatmap"}
    assert all(path.stat().st_size > 0 for path in result.plots.values())
    assert result.significant_gene_count > 0
    assert result.tested_gene_count == 63677
    assert result.upregulated_gene_count + result.downregulated_gene_count == result.significant_gene_count
    assert result.contrast["numerator"] == "trt"
    assert result.contrast["denominator"] == "untrt"
    assert result.design_formula == "~cell_line + condition"
    assert result.top_upregulated_genes and result.top_downregulated_genes
    assert (result.output_dir / "analysis_metadata.json").is_file()
    assert (result.output_dir / "status.json").is_file()
