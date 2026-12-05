import re

PMID_PATTERN = re.compile(r"^[1-9]\d{0,9}$")


def validate_pubmed_evidence(payload: dict, _context=None) -> dict:
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump()
    validated, rejected, seen = [], [], set()
    for article in payload["articles"]:
        pmid = str(article.get("pmid", ""))
        reasons = []
        if not PMID_PATTERN.fullmatch(pmid):
            reasons.append("invalid_pmid")
        if pmid in seen:
            reasons.append("duplicate_pmid")
        if not article.get("title", "").strip():
            reasons.append("missing_title")
        if article.get("source_url") != f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/":
            reasons.append("source_url_pmid_mismatch")
        doi = article.get("doi")
        if doi and not str(doi).lower().startswith("10."):
            reasons.append("invalid_doi_format")
        if reasons:
            rejected.append({"pmid": pmid, "reasons": reasons})
        else:
            validated.append(pmid)
            seen.add(pmid)
    return {
        "status": "validated" if not rejected else "completed_with_rejections",
        "article_count": len(payload["articles"]), "validated_pmids": validated, "rejected_records": rejected,
    }
