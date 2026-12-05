from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
import threading
import time
import xml.etree.ElementTree as ET

import httpx

from bioresearch_agent.settings import NCBI_API_KEY, NCBI_EMAIL
from bioresearch_agent.skills.literature.schemas import PubMedArticle, PubMedSearchRequest, PubMedSearchResponse

logger = logging.getLogger(__name__)
EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
TOOL_NAME = "BioResearchAgent"
MIN_REQUEST_INTERVAL = 0.34
_rate_lock = threading.Lock()
_last_request_time = 0.0


class PubMedError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.search_id: str | None = None


def _throttle(minimum_interval: float) -> None:
    global _last_request_time
    if minimum_interval <= 0:
        return
    with _rate_lock:
        elapsed = time.monotonic() - _last_request_time
        if elapsed < minimum_interval:
            time.sleep(minimum_interval - elapsed)
        _last_request_time = time.monotonic()


def _text(node: ET.Element | None) -> str | None:
    if node is None:
        return None
    value = "".join(node.itertext()).strip()
    return value or None


def _publication_year(article: ET.Element) -> int | None:
    year_nodes = article.findall(".//ArticleDate/Year") + article.findall(".//PubDate/Year")
    for node in year_nodes:
        value = _text(node)
        if value and re.fullmatch(r"\d{4}", value):
            return int(value)
    medline = _text(article.find(".//PubDate/MedlineDate"))
    if medline:
        match = re.search(r"\b(19|20|21)\d{2}\b", medline)
        if match:
            return int(match.group(0))
    return None


def _authors(article: ET.Element) -> list[str]:
    authors: list[str] = []
    for author in article.findall(".//AuthorList/Author"):
        collective = _text(author.find("CollectiveName"))
        if collective:
            authors.append(collective)
            continue
        last = _text(author.find("LastName"))
        fore = _text(author.find("ForeName")) or _text(author.find("Initials"))
        if last:
            authors.append(f"{fore} {last}".strip() if fore else last)
    return authors


def _abstract(article: ET.Element) -> str | None:
    sections: list[str] = []
    for section in article.findall(".//Abstract/AbstractText"):
        content = _text(section)
        if not content:
            continue
        label = section.attrib.get("Label") or section.attrib.get("NlmCategory")
        sections.append(f"{label}: {content}" if label else content)
    return "\n".join(sections) or None


def _doi(article: ET.Element) -> str | None:
    for node in article.findall(".//ArticleIdList/ArticleId"):
        if node.attrib.get("IdType", "").lower() == "doi":
            return _text(node)
    for node in article.findall(".//ELocationID"):
        if node.attrib.get("EIdType", "").lower() == "doi":
            return _text(node)
    return None


def _citation(authors: list[str], year: int | None, title: str, journal: str | None, doi: str | None, pmid: str) -> str:
    if len(authors) > 3:
        author_part = ", ".join(authors[:3]) + ", et al."
    else:
        author_part = ", ".join(authors)
    parts: list[str] = []
    if author_part:
        parts.append(f"{author_part} {year}." if year else f"{author_part}.")
    elif year:
        parts.append(f"{year}.")
    parts.append(f"{title.rstrip('. ')}.")
    if journal:
        parts.append(f"{journal.rstrip('. ')}.")
    parts.append(f"doi:{doi}" if doi else f"PMID:{pmid}")
    return " ".join(parts)


class PubMedClient:
    def __init__(
        self,
        *,
        api_key: str = NCBI_API_KEY,
        email: str = NCBI_EMAIL,
        tool: str = TOOL_NAME,
        timeout_seconds: float = 20.0,
        minimum_interval: float = MIN_REQUEST_INTERVAL,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.email = email
        self.tool = tool
        self.minimum_interval = minimum_interval
        self._owns_client = http_client is None
        self.http = http_client or httpx.Client(timeout=timeout_seconds, follow_redirects=True, headers={"User-Agent": f"{tool}/0.1"})

    def close(self) -> None:
        if self._owns_client:
            self.http.close()

    def _params(self, params: dict) -> dict:
        values = {**params, "tool": self.tool}
        if self.email:
            values["email"] = self.email
        if self.api_key:
            values["api_key"] = self.api_key
        return values

    def _get(self, endpoint: str, params: dict) -> httpx.Response:
        url = f"{EUTILS_BASE}/{endpoint}"
        last_error: Exception | None = None
        for attempt in range(3):
            _throttle(self.minimum_interval)
            try:
                response = self.http.get(url, params=self._params(params))
                if response.status_code == 429 or response.status_code in {500, 502, 503, 504}:
                    retry_after = response.headers.get("Retry-After")
                    delay = min(float(retry_after), 8.0) if retry_after and retry_after.isdigit() else 0.5 * (2**attempt)
                    last_error = PubMedError("ncbi_temporarily_unavailable", f"NCBI returned HTTP {response.status_code}.")
                    if attempt < 2:
                        time.sleep(delay)
                        continue
                response.raise_for_status()
                return response
            except httpx.TimeoutException as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(0.5 * (2**attempt))
                    continue
            except httpx.TransportError as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(0.5 * (2**attempt))
                    continue
            except httpx.HTTPStatusError as exc:
                raise PubMedError("ncbi_request_failed", f"NCBI returned HTTP {exc.response.status_code}.") from exc
        logger.warning("PubMed request failed", extra={"endpoint": endpoint, "attempts": 3})
        raise PubMedError("ncbi_request_failed", f"NCBI request failed after 3 attempts: {type(last_error).__name__ if last_error else 'unknown error'}.") from last_error

    def search(self, query: str, max_results: int = 20) -> PubMedSearchResponse:
        request = PubMedSearchRequest(query=query, max_results=max_results)
        retrieved_at = datetime.now(timezone.utc)
        try:
            response = self._get("esearch.fcgi", {
                "db": "pubmed", "term": request.query, "retmode": "json",
                "retmax": request.max_results, "sort": "relevance",
            })
            payload = response.json().get("esearchresult", {})
            if not payload:
                raise PubMedError("ncbi_invalid_response", "NCBI search response did not contain esearchresult.")
            if "error" in payload:
                raise PubMedError("ncbi_query_rejected", str(payload["error"]))
            total_results = int(payload.get("count", 0))
            pmids = [str(pmid) for pmid in payload.get("idlist", [])]
            if any(not re.fullmatch(r"\d+", pmid) for pmid in pmids):
                raise PubMedError("invalid_pmid", "NCBI returned a malformed PMID.")
            if not pmids:
                return PubMedSearchResponse(search_id="", query=request.query, max_results=request.max_results, total_results=total_results, returned_count=0, retrieved_at=retrieved_at, articles=[])
            fetch = self._get("efetch.fcgi", {
                "db": "pubmed", "id": ",".join(pmids), "retmode": "xml",
            })
            root = ET.fromstring(fetch.content)
        except PubMedError:
            raise
        except (ValueError, KeyError, ET.ParseError) as exc:
            raise PubMedError("ncbi_invalid_response", "NCBI returned an unreadable search or article response.") from exc

        by_pmid: dict[str, PubMedArticle] = {}
        for node in root.findall(".//PubmedArticle"):
            pmid = _text(node.find(".//MedlineCitation/PMID"))
            article = node.find(".//MedlineCitation/Article")
            if not pmid or article is None:
                continue
            title = _text(article.find("ArticleTitle"))
            if not title:
                continue
            authors = _authors(article)
            year = _publication_year(article)
            journal = _text(article.find("Journal/Title"))
            doi = _doi(node)
            by_pmid[pmid] = PubMedArticle(
                pmid=pmid,
                title=title,
                abstract=_abstract(article),
                authors=authors,
                publication_year=year,
                journal=journal,
                doi=doi,
                source_url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                citation=_citation(authors, year, title, journal, doi, pmid),
                search_rank=pmids.index(pmid) + 1,
                retrieved_at=retrieved_at,
            )
        articles = [by_pmid[pmid] for pmid in pmids if pmid in by_pmid]
        if len(articles) != len(pmids):
            raise PubMedError("ncbi_incomplete_response", "NCBI returned fewer article records than the PMID search result.")
        return PubMedSearchResponse(
            search_id="", query=request.query, max_results=request.max_results, total_results=total_results,
            returned_count=len(articles), retrieved_at=retrieved_at, articles=articles,
        )


def search_pubmed(query: str, max_results: int = 20) -> PubMedSearchResponse:
    client = PubMedClient()
    try:
        return client.search(query, max_results)
    finally:
        client.close()
