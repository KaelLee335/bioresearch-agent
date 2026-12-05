from pydantic import BaseModel, ConfigDict, Field


class EvidenceValidationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    articles: list[dict]


class EvidenceValidationOutput(BaseModel):
    status: str
    article_count: int = Field(ge=0)
    validated_pmids: list[str]
    rejected_records: list[dict]
