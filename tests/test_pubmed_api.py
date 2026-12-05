from datetime import datetime, timezone

from fastapi.testclient import TestClient

import bioresearch_agent.main as main_module
from bioresearch_agent.main import app
from bioresearch_agent.skills.literature.schemas import PubMedSearchResponse


def test_literature_search_request_validation():
    with TestClient(app) as client:
        response = client.post("/literature/search", json={"query": " "})
        assert response.status_code == 422


def test_literature_search_endpoint_returns_persisted_evidence(monkeypatch):
    now = datetime.now(timezone.utc)
    payload = PubMedSearchResponse(
        search_id="search-1", query="cytokine pathway", total_results=1, returned_count=1,
        retrieved_at=now, articles=[{
            "pmid": "123456", "title": "Retrieved title", "authors": ["A Author"], "publication_year": 2024,
            "journal": "Example Journal", "source_url": "https://pubmed.ncbi.nlm.nih.gov/123456/",
            "citation": "A Author 2024. Retrieved title. Example Journal. PMID:123456", "search_rank": 1, "retrieved_at": now,
        }],
    )
    monkeypatch.setattr(main_module, "search_and_persist", lambda session, request: payload)
    with TestClient(app) as client:
        response = client.post("/literature/search", json={"query": "cytokine pathway", "max_results": 10})
        assert response.status_code == 200
        body = response.json()
        assert body["articles"][0]["pmid"] == "123456"
        assert body["articles"][0]["source_url"].endswith("/123456/")
