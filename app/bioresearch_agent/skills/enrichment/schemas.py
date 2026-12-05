from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GeneEnrichmentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    differential_expression_file: Path
    organism: str
    alpha: float = Field(default=0.05, gt=0, lt=1)
    lfc_threshold: float = Field(default=1.0, ge=0)
    sources: list[str] = Field(default_factory=lambda: ["GO:BP", "GO:MF", "GO:CC", "KEGG", "REAC"])


class EnrichmentTerm(BaseModel):
    term_id: str
    term_name: str
    source: str
    adjusted_p_value: float = Field(ge=0, le=1)
    intersection_size: int = Field(ge=0)
    term_size: int = Field(ge=0)


class GeneEnrichmentResult(BaseModel):
    status: Literal["completed", "no_significant_genes", "no_enriched_terms"]
    method: str
    organism: str
    sources: list[str]
    query_gene_count: int = Field(ge=0)
    background_gene_count: int = Field(ge=0)
    recognized_query_gene_count: int | None = Field(default=None, ge=0)
    data_version: str | None = None
    terms: list[EnrichmentTerm]
    source_url: str = "https://biit.cs.ut.ee/gprofiler/"
