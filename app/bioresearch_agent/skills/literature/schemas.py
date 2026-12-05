from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PubMedSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=1000)
    max_results: int = Field(default=20, ge=1, le=100)

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("query must contain at least 2 non-whitespace characters")
        return value


class PubMedArticle(BaseModel):
    pmid: str
    title: str
    abstract: str | None = None
    authors: list[str]
    publication_year: int | None = None
    journal: str | None = None
    doi: str | None = None
    source_url: str
    citation: str
    search_rank: int = Field(ge=1)
    retrieved_at: datetime


class PubMedSearchResponse(BaseModel):
    search_id: str
    query: str
    source: str = "PubMed E-utilities"
    max_results: int = Field(default=20, ge=1, le=100)
    sort_order: str = "relevance"
    status: Literal["succeeded", "failed"] = "succeeded"
    error_category: str | None = None
    error_message: str | None = None
    total_results: int = Field(ge=0)
    returned_count: int = Field(ge=0)
    retrieved_at: datetime
    articles: list[PubMedArticle]
