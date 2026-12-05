from pathlib import Path

import pytest

from bioresearch_agent.skills.data_quality.counts import DataValidationError
from bioresearch_agent.skills.differential_expression.service import _read_tsv


def test_tsv_reader_rejects_duplicate_headers(tmp_path: Path):
    source = tmp_path / "counts.tsv"
    source.write_text("gene_id\tsample\tsample\nGene1\t1\t2\n", encoding="utf-8")
    with pytest.raises(DataValidationError) as exc_info:
        _read_tsv(source, "counts_file")
    assert exc_info.value.code == "duplicate_column"


def test_tsv_reader_rejects_empty_header(tmp_path: Path):
    source = tmp_path / "counts.tsv"
    source.write_text("gene_id\t\nGene1\t1\n", encoding="utf-8")
    with pytest.raises(DataValidationError) as exc_info:
        _read_tsv(source, "counts_file")
    assert exc_info.value.code == "invalid_tsv_header"


def test_tsv_reader_rejects_other_file_types(tmp_path: Path):
    source = tmp_path / "counts.csv"
    source.write_text("gene_id,s1\nGene1,1\n", encoding="utf-8")
    with pytest.raises(DataValidationError) as exc_info:
        _read_tsv(source, "counts_file")
    assert exc_info.value.code == "file_type_not_allowed"
