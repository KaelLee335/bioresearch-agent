from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DifferentialExpressionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counts_file: Path
    metadata_file: Path
    condition_column: str = "condition"
    control_group: str
    treatment_group: str
    blocking_column: str | None = None
    organism: str
    alpha: float = Field(default=0.05, gt=0, lt=1)
    lfc_threshold: float = Field(default=1.0, ge=0)
    timeout_seconds: int = Field(default=1800, gt=0, le=86400)
    output_dir: Path | None = None

    @model_validator(mode="after")
    def validate_contrast(self):
        if self.control_group == self.treatment_group:
            raise ValueError("control_group and treatment_group must differ")
        if not self.organism.strip():
            raise ValueError("organism cannot be blank")
        return self


class DifferentialExpressionResult(BaseModel):
    run_id: str
    status: Literal["succeeded"]
    output_dir: Path
    differential_expression_file: Path
    plots: dict[str, Path]
    significant_gene_count: int
    tested_gene_count: int
    upregulated_gene_count: int
    downregulated_gene_count: int
    top_upregulated_genes: list[dict]
    top_downregulated_genes: list[dict]
    design_formula: str
    contrast: dict[str, str]
    execution_seconds: float
