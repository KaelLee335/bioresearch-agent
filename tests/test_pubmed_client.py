import httpx
import pytest

from bioresearch_agent.skills.literature.pubmed import PubMedClient, PubMedError


ARTICLE_XML = b'''<?xml version="1.0"?>
<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>24926665</PMID><Article>
<ArticleTitle>RNA-Seq transcriptome profiling identifies CRISPLD2</ArticleTitle>
<AuthorList><Author><LastName>Himes</LastName><ForeName>Benjamin E</ForeName></Author><Author><LastName>Jiang</LastName><ForeName>Xiaobo</ForeName></Author></AuthorList>
<Journal><Title>PLoS One</Title><JournalIssue><PubDate><Year>2014</Year></PubDate></JournalIssue></Journal>
<Abstract><AbstractText Label="BACKGROUND">Background text.</AbstractText><AbstractText Label="RESULTS">Results text.</AbstractText></Abstract>
</Article></MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="pubmed">24926665</ArticleId><ArticleId IdType="doi">10.1371/journal.pone.0099625</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>'''


def test_search_maps_realistic_pubmed_metadata_and_relevance_order():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path.endswith("esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"count": "12", "idlist": ["24926665"]}})
        return httpx.Response(200, content=ARTICLE_XML)

    client = PubMedClient(http_client=httpx.Client(transport=httpx.MockTransport(handler)), minimum_interval=0)
    result = client.search("airway smooth muscle dexamethasone", max_results=5)

    assert calls == ["/entrez/eutils/esearch.fcgi", "/entrez/eutils/efetch.fcgi"]
    assert result.total_results == 12
    assert result.returned_count == 1
    article = result.articles[0]
    assert article.pmid == "24926665"
    assert article.doi == "10.1371/journal.pone.0099625"
    assert article.publication_year == 2014
    assert article.authors == ["Benjamin E Himes", "Xiaobo Jiang"]
    assert "BACKGROUND: Background text." in article.abstract
    assert article.search_rank == 1
    assert article.source_url.endswith("/24926665/")
    assert "PMID" not in article.citation


def test_empty_search_does_not_call_efetch():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"esearchresult": {"count": "0", "idlist": []}})

    client = PubMedClient(http_client=httpx.Client(transport=httpx.MockTransport(handler)), minimum_interval=0)
    result = client.search("no results expected", max_results=10)
    assert result.total_results == 0
    assert result.articles == []
    assert calls == ["/entrez/eutils/esearch.fcgi"]


def test_search_retries_temporary_server_error():
    attempts = 0

    def handler(request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"esearchresult": {"count": "0", "idlist": []}})

    client = PubMedClient(http_client=httpx.Client(transport=httpx.MockTransport(handler)), minimum_interval=0)
    result = client.search("temporary error", max_results=1)
    assert result.total_results == 0
    assert attempts == 2


def test_invalid_pubmed_query_is_rejected_before_network():
    client = PubMedClient(http_client=httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("network must not be called"))), minimum_interval=0)
    with pytest.raises(ValueError):
        client.search(" ", max_results=1)


def test_unrecoverable_http_error_has_stable_code():
    client = PubMedClient(http_client=httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(400))), minimum_interval=0)
    with pytest.raises(PubMedError) as exc_info:
        client.search("invalid term", max_results=1)
    assert exc_info.value.code == "ncbi_request_failed"
