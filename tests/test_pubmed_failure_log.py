import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from bioresearch_agent.database.models import Base, LiteratureSearch
from bioresearch_agent.skills.literature.pubmed import PubMedClient, PubMedError
from bioresearch_agent.skills.literature.schemas import PubMedSearchRequest
from bioresearch_agent.skills.literature.service import get_persisted_search, search_and_persist


class FailingClient(PubMedClient):
    def __init__(self):
        pass

    def search(self, query, max_results=20):
        raise PubMedError("ncbi_request_failed", "temporary network failure")


def test_failed_pubmed_search_is_persisted_for_audit():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(PubMedError) as exc_info:
            search_and_persist(session, PubMedSearchRequest(query="an inflammation pathway"), FailingClient())
        search_id = exc_info.value.search_id
        assert search_id
        saved = session.get(LiteratureSearch, search_id)
        assert saved.status == "failed"
        assert saved.error_category == "ncbi_request_failed"
        retrieved = get_persisted_search(session, search_id)
        assert retrieved.status == "failed"
        assert retrieved.articles == []
