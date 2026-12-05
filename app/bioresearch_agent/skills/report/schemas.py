from pydantic import BaseModel, ConfigDict, Field


class ReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: dict
    run_status: str
    analysis: dict | None = None
    enrichment: dict | None = None
    literature: list[dict] = Field(default_factory=list)


class ReportOutput(BaseModel):
    report_markdown: str
    sections: dict
