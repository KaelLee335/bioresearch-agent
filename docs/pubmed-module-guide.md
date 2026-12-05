# PubMed literature and evidence module

## What it does

The module accepts a PubMed query, obtains PMIDs from NCBI ESearch using PubMed's relevance ordering, fetches full bibliographic metadata with EFetch, validates identifiers, and stores the query plus article evidence in SQLite. Every article carries its PMID, source URL, retrieval timestamp, search rank, and metadata returned by NCBI. A query with zero results is a successful empty result; it never synthesizes citations.

## Architecture and data flow

```mermaid
flowchart LR
  Request[Search query] --> ESearch[NCBI ESearch JSON]
  ESearch --> IDs[Ordered PMIDs]
  IDs --> EFetch[NCBI EFetch XML]
  EFetch --> Parse[Structured article metadata]
  Parse --> DB[(SQLite search log and evidence)]
  DB --> API[Search response and lookup endpoint]
```

- `app/bioresearch_agent/skills/literature/pubmed.py`: ESearch/EFetch client, retry and throttle, XML parsing, citations.
- `app/bioresearch_agent/skills/literature/schemas.py`: request/article/search Pydantic contracts.
- `app/bioresearch_agent/skills/literature/service.py`: SQLite persistence, failed-search trace, evidence lookup.
- `app/bioresearch_agent/database/models.py`: `literature_searches` and `literature_evidence` tables.
- `app/bioresearch_agent/main.py`: `POST /literature/search` and `GET /literature/searches/{search_id}`.

## API

```http
POST /literature/search
Content-Type: application/json

{"query": "24926665[PMID]", "max_results": 5}
```

The response includes `search_id`, query, source, total/returned counts, retrieval time, and article records. Retrieve a saved result with `GET /literature/searches/{search_id}`. Each article has title, abstract, authors, publication year, journal, DOI when supplied by NCBI, PubMed source URL, generated citation string from retrieved fields, rank, and retrieval time.

The citation text is a convenience display string. The PMID and direct PubMed URL are the authoritative identifiers; no LLM constructs bibliographic metadata.

## Reliability and NCBI policy

- ESearch uses `db=pubmed`, `retmode=json`, `sort=relevance`, and a capped `retmax` (1–100).
- EFetch is called only when search returns PMIDs. The client checks that every requested PMID has a fetched record; an incomplete response is an error rather than a silently shortened result.
- E-utilities requests are throttled to at most about 3 per second per client process and retry transient transport/HTTP 429/5xx failures up to three times.
- The `tool` parameter is always sent. `NCBI_EMAIL` and `NCBI_API_KEY` are optional `.env` settings; the key is only needed for higher request rates.
- Search failures are stored with status and stable error category, then returned as HTTP 502. Empty search results are persisted as successful searches.

NCBI asks clients to stay at or below three requests per second without an API key and encourages identifying the client with `tool` and `email`. It also warns that PubMed abstracts may carry publisher/author copyright; the application preserves source links and should not republish abstracts as its own content. See the official [E-utilities usage guidance](https://eutilities.github.io/site/API_Key/usageandkey/) and [NLM E-utilities guide](https://www.nlm.nih.gov/dataguide/eutilities/utilities.html).

## Verification

- Unit tests use a deterministic mocked HTTP transport to check both E-utilities calls, XML parsing, DOI/author/year extraction, relevance order, zero-result behavior, retries, and stable errors.
- Persistence tests check successful evidence storage/retrieval and failed-search logging.
- A real API request for `24926665[PMID]` returned one matching PubMed record and was persisted and read back from SQLite on 2026-12-02.

## Limits

- Relevance order comes from NCBI ESearch; this is not semantic ranking performed by an LLM.
- The module retrieves a maximum of 100 results per request; large batch jobs and paging are out of scope.
- Abstracts may be absent. DOI may be absent. The module leaves those fields null rather than inferring them.
- This module stores evidence but does not yet claim that a paper supports any particular biological interpretation. Evidence-to-claim validation is part of the later Agent workflow.
- The process-local throttle is suitable for the current single-instance demo. A multi-worker deployment needs a shared rate limiter.

## Learning review

- ESearch returns PubMed identifiers (PMIDs); the module preserves their returned order and labels it as NCBI relevance rank.
- EFetch resolves those identifiers to article records. XML parsing reads nested title/abstract text rather than guessing missing fields.
- SQLite has one search row and child evidence rows, so the query, retrieval time, settings, and each citation can be replayed/audited.
- `PubMedClient` handles transport/retries; `search_and_persist` handles database effects; FastAPI only maps request/response and stable errors.
- The NCBI integration was exercised live. Unit tests still use mocked HTTP so routine regression tests do not depend on internet availability.

