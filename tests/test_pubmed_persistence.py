import json
from datetime import datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from bioresearch_agent.database.models import Base, LiteratureEvidence, LiteratureSearch
from bioresearch_agent.skills.literature.pubmed import PubMedClient
from bioresearch_agent.skills.literature.schemas import PubMedArticle, PubMedSearchRequest, PubMedSearchResponse
from bioresearch_agent.skills.literature.service import get_persisted_search, search_and_persist


def fake_article():
    return PubMedArticle(
        pmid="24926665", title="A real title", abstract="An abstract.", authors=["A Author"],
        publication_year=2014, journal="PLoS One", doi="10.1371/example", source_url="https://pubmed.ncbi.nlm.nih.gov/24926665/",
        citation="A Author. 2014. A real title. PLoS One. doi:10.1371/example", search_rank=1,
        retrieved_at=datetime.now(timezone.utc),
    )


class FakePubMedClient(PubMedClient):
    def __init__(self):
        pass

    def search(self, query, max_results=20):
        article = fake_article()
        return PubMedSearchResponse(search_id="", query=query, total_results=1, returned_count=1, retrieved_at=article.retrieved_at, articles=[article])


def test_search_and_evidence_persist_and_can_be_retrieved():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        response = search_and_persist(session, PubMedSearchRequest(query="dexamethasone airway", max_results=5), FakePubMedClient())
        assert response.search_id
        assert response.status == "succeeded"
        evidence = session.scalars(select(LiteratureEvidence).where(LiteratureEvidence.search_id == response.search_id)).all()
        assert len(evidence) == 1
        assert json.loads(evidence[0].authors_json) == ["A Author"]
        reread = get_persisted_search(session, response.search_id)
        assert reread.articles[0].pmid == "24926665"
        assert reread.articles[0].abstract == "An abstract."
        assert session.get(LiteratureSearch, response.search_id).query == "dexamethasone airway"
