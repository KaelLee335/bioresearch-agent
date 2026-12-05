from pydantic import BaseModel, Field, field_validator
from bioresearch_agent.skills.differential_expression.schemas import DifferentialExpressionConfig


class ResearchRequest(BaseModel):
    request: str = Field(min_length=10, max_length=4000)
    literature_query: str | None = Field(default=None, min_length=2, max_length=1000)
    analysis_config: DifferentialExpressionConfig | None = None
    enable_enrichment: bool = False

    @field_validator("literature_query")
    @classmethod
    def normalize_literature_query(cls, value: str | None) -> str | None:
        value = value.strip() if value is not None else None
        if value is not None and len(value) < 2:
            raise ValueError("literature_query must contain at least 2 non-whitespace characters")
        return value


class ResearchPlan(BaseModel):
    research_objective: str
    organism: str | None = None
    experimental_condition: str | None = None
    research_question: str
    literature_query: str | None = None
    required_data: list[str]
    proposed_methods: list[str]
    required_skills: list[str]
    missing_information: list[str]
    expected_deliverables: list[str]


class RunResponse(BaseModel):
    run_id: str
    status: str
    plan: ResearchPlan | None = None
    execution_trace: list[dict]
    literature: dict | None = None
    analysis: dict | None = None
    report: dict | None = None


class RunApproval(BaseModel):
    approved: bool
    comment: str | None = Field(default=None, max_length=1000)
