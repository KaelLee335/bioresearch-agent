from bioresearch_agent.skills.literature.pubmed import _citation


def test_citation_format_handles_missing_author_and_doi_without_leading_punctuation():
    assert _citation([], 2020, "A title.", "Journal", None, "123") == "2020. A title. Journal. PMID:123"
