from pydantic import BaseModel


class DataQualityReport(BaseModel):
    status: str = "valid"
    gene_count: int
    sample_ids: list[str]
    sample_count: int
    group_counts: dict[str, int]
    blocking_column: str | None = None
    design_formula: str
