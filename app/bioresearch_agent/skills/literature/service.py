from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from bioresearch_agent.database.models import LiteratureEvidence, LiteratureSearch
from bioresearch_agent.skills.literature.pubmed import PubMedClient, PubMedError
from bioresearch_agent.skills.literature.schemas import PubMedArticle, PubMedSearchRequest, PubMedSearchResponse

logger = logging.getLogger(__name__)


def _persist_failed_search(session: Session, query: str, max_results: int, error: PubMedError) -> LiteratureSearch:
    record = LiteratureSearch(
        query=query,
        source="PubMed E-utilities",
        max_results=max_results,
        sort_order="relevance",
        total_results=0,
        returned_count=0,
        status="failed",
        error_category=error.code,
        error_message=str(error),
        retrieved_at=datetime.now(timezone.utc),
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def search_and_persist(session: Session, request: PubMedSearchRequest, client: PubMedClient | None = None) -> PubMedSearchResponse:
    """Fetch PubMed records, then persist a query log and article evidence in SQLite."""
    owns_client = client is None
    active_client = client or PubMedClient()
    try:
        result = active_client.search(request.query, request.max_results)
    except PubMedError as exc:
        try:
            failed = _persist_failed_search(session, request.query, request.max_results, exc)
            exc.search_id = failed.id
        except Exception:
            session.rollback()
            logger.exception("Failed to persist PubMed error trace")
        raise
    finally:
        if owns_client:
            active_client.close()

    record = LiteratureSearch(
        query=result.query,
        source=result.source,
        max_results=request.max_results,
        sort_order=result.sort_order,
        total_results=result.total_results,
        returned_count=result.returned_count,
        status="succeeded",
        retrieved_at=result.retrieved_at,
    )
    session.add(record)
    session.flush()
    for article in result.articles:
        session.add(LiteratureEvidence(
            search_id=record.id,
            pmid=article.pmid,
            title=article.title,
            abstract=article.abstract,
            authors_json=json.dumps(article.authors, ensure_ascii=False),
            publication_year=article.publication_year,
            journal=article.journal,
            doi=article.doi,
            source_url=article.source_url,
            citation=article.citation,
            search_rank=article.search_rank,
            retrieved_at=article.retrieved_at,
        ))
    session.commit()
    session.refresh(record)
    return PubMedSearchResponse(
        search_id=record.id,
        query=record.query,
        source=record.source,
        max_results=record.max_results,
        sort_order=record.sort_order,
        status=record.status,
        total_results=record.total_results,
        returned_count=record.returned_count,
        retrieved_at=record.retrieved_at,
        articles=result.articles,
    )


def get_persisted_search(session: Session, search_id: str) -> PubMedSearchResponse | None:
    record = session.get(LiteratureSearch, search_id)
    if not record:
        return None
    rows = session.scalars(
        select(LiteratureEvidence).where(LiteratureEvidence.search_id == search_id).order_by(LiteratureEvidence.search_rank)
    ).all()
    articles = [PubMedArticle(
        pmid=row.pmid,
        title=row.title,
        abstract=row.abstract,
        authors=json.loads(row.authors_json),
        publication_year=row.publication_year,
        journal=row.journal,
        doi=row.doi,
        source_url=row.source_url,
        citation=row.citation,
        search_rank=row.search_rank,
        retrieved_at=row.retrieved_at,
    ) for row in rows]
    return PubMedSearchResponse(
        search_id=record.id,
        query=record.query,
        source=record.source,
        status=record.status,
        error_category=record.error_category,
        error_message=record.error_message,
        total_results=record.total_results,
        returned_count=record.returned_count,
        retrieved_at=record.retrieved_at,
        articles=articles,
    )
