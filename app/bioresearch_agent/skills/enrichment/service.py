from __future__ import annotations

import time
from pathlib import Path

import httpx
import pandas as pd

from bioresearch_agent.settings import RESULTS_ROOT
from bioresearch_agent.skills.enrichment.schemas import GeneEnrichmentConfig, GeneEnrichmentResult

GPROFILER_ENDPOINT = "https://biit.cs.ut.ee/gprofiler/api/gost/profile/"
ORGANISM_CODES = {
    "human": "hsapiens", "homo sapiens": "hsapiens", "hsapiens": "hsapiens",
    "mouse": "mmusculus", "mus musculus": "mmusculus", "mmusculus": "mmusculus",
    "rat": "rnorvegicus", "rattus norvegicus": "rnorvegicus", "rnorvegicus": "rnorvegicus",
}


class EnrichmentError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _load_gene_sets(path: Path, cfg: GeneEnrichmentConfig) -> tuple[list[str], list[str]]:
    result_file = path.resolve()
    try:
        result_file.relative_to(RESULTS_ROOT)
    except ValueError as exc:
        raise EnrichmentError("enrichment_path_outside_results", "Enrichment input must be a DESeq2 result below data/results/.") from exc
    if not result_file.is_file() or result_file.suffix.lower() != ".tsv":
        raise EnrichmentError("enrichment_result_missing", "Differential-expression result TSV was not found.")
    try:
        table = pd.read_csv(result_file, sep="\t", usecols=lambda column: column in {"gene_id", "padj", "log2FoldChange", "significant"})
    except Exception as exc:
        raise EnrichmentError("enrichment_result_invalid", "Could not read the DESeq2 result table.") from exc
    required = {"gene_id", "padj", "log2FoldChange"}
    if not required.issubset(table.columns):
        raise EnrichmentError("enrichment_result_schema_invalid", "DESeq2 result must include gene_id, padj, and log2FoldChange.")
    table = table.dropna(subset=["gene_id"])
    table["gene_id"] = table["gene_id"].astype(str).str.strip()
    table = table[table["gene_id"] != ""]
    background = list(dict.fromkeys(table["gene_id"].tolist()))
    if "significant" in table.columns:
        significant = table["significant"].astype(str).str.lower().isin({"true", "1", "yes"})
    else:
        significant = (table["padj"] < cfg.alpha) & (table["log2FoldChange"].abs() >= cfg.lfc_threshold)
    query = list(dict.fromkeys(table.loc[significant, "gene_id"].tolist()))
    return query, background


def run_gene_enrichment(config: GeneEnrichmentConfig | dict) -> GeneEnrichmentResult:
    cfg = config if isinstance(config, GeneEnrichmentConfig) else GeneEnrichmentConfig.model_validate(config)
    organism = ORGANISM_CODES.get(cfg.organism.strip().lower(), cfg.organism.strip().lower())
    if not organism.replace("_", "").isalnum():
        raise EnrichmentError("enrichment_organism_invalid", "Organism must be a supported g:Profiler code or common species name.")
    query, background = _load_gene_sets(cfg.differential_expression_file, cfg)
    if not query:
        return GeneEnrichmentResult(
            status="no_significant_genes", method="g:Profiler g:GOSt over-representation; custom tested-gene background",
            organism=organism, sources=cfg.sources, query_gene_count=0, background_gene_count=len(background), terms=[],
        )
    body = {
        "organism": organism, "query": query, "sources": cfg.sources,
        "domain_scope": "custom_annotated", "background": background,
        "significance_threshold_method": "fdr", "user_threshold": cfg.alpha,
        "no_iea": False, "all_results": False,
    }
    payload = None
    for attempt in range(3):
        try:
            response = httpx.post(GPROFILER_ENDPOINT, json=body, timeout=60, headers={"User-Agent": "BioResearchAgent/0.1 (gene enrichment)"})
            if response.status_code == 429 or response.status_code >= 500:
                if attempt < 2:
                    time.sleep(1 + attempt)
                    continue
            response.raise_for_status()
            payload = response.json()
            break
        except httpx.TimeoutException as exc:
            if attempt == 2:
                raise EnrichmentError("enrichment_timeout", "g:Profiler request timed out after retries.") from exc
            time.sleep(1 + attempt)
        except httpx.HTTPStatusError as exc:
            raise EnrichmentError("enrichment_http_error", f"g:Profiler returned HTTP {exc.response.status_code}.") from exc
        except httpx.HTTPError as exc:
            if attempt == 2:
                raise EnrichmentError("enrichment_network_error", "Could not connect to g:Profiler after retries.") from exc
            time.sleep(1 + attempt)
    if not isinstance(payload, dict) or not isinstance(payload.get("result"), list):
        raise EnrichmentError("enrichment_response_invalid", "g:Profiler returned an unexpected response schema.")
    terms = []
    for item in payload["result"]:
        term_id = item.get("native")
        term_name = item.get("name")
        p_value = item.get("p_value")
        if not term_id or not term_name or p_value is None:
            continue
        terms.append({
            "term_id": str(term_id), "term_name": str(term_name), "source": str(item.get("source", "unknown")),
            "adjusted_p_value": float(p_value), "intersection_size": int(item.get("intersection_size", 0)),
            "term_size": int(item.get("term_size", 0)),
        })
    meta = payload.get("meta", {})
    if not isinstance(meta, dict):
        meta = {}
    gene_meta = meta.get("genes_metadata", {})
    query_meta = gene_meta.get("query", {}) if isinstance(gene_meta, dict) else {}
    first_query = next(iter(query_meta.values()), {}) if isinstance(query_meta, dict) else {}
    recognized = len(first_query.get("ensgs", [])) if isinstance(first_query, dict) else None
    data_version = meta.get("data_version") or meta.get("version")
    return GeneEnrichmentResult(
        status="completed" if terms else "no_enriched_terms",
        method="g:Profiler g:GOSt over-representation; custom tested-gene background; g:Profiler FDR",
        organism=organism, sources=cfg.sources, query_gene_count=len(query), background_gene_count=len(background),
        recognized_query_gene_count=int(recognized) if recognized is not None else None,
        data_version=str(data_version) if data_version is not None else None, terms=terms,
    )
