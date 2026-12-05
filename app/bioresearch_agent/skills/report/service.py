from __future__ import annotations


def generate_research_report(payload: dict, _context=None) -> dict:
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump(mode="json")
    plan = payload["plan"]
    analysis = payload.get("analysis")
    enrichment = payload.get("enrichment")
    literature = payload.get("literature", [])
    if analysis:
        stats = {
            "status": analysis.get("status"),
            "tested_gene_count": analysis.get("tested_gene_count"),
            "significant_gene_count": analysis.get("significant_gene_count"),
            "upregulated_gene_count": analysis.get("upregulated_gene_count"),
            "downregulated_gene_count": analysis.get("downregulated_gene_count"),
            "top_upregulated_genes": analysis.get("top_upregulated_genes", []),
            "top_downregulated_genes": analysis.get("top_downregulated_genes", []),
            "design_formula": analysis.get("design_formula"),
            "contrast": analysis.get("contrast", {}),
            "result_table": analysis.get("differential_expression_file"),
            "plots": analysis.get("plots", {}),
        }
    else:
        stats = {"status": "not_run", "reason": "Analysis was not approved or did not pass QC."}
    enriched_terms = enrichment.get("terms", []) if enrichment else []
    if enrichment:
        enrichment_section = {
            "status": enrichment.get("status"), "method": enrichment.get("method"),
            "organism": enrichment.get("organism"), "data_version": enrichment.get("data_version"),
            "query_gene_count": enrichment.get("query_gene_count"),
            "background_gene_count": enrichment.get("background_gene_count"),
            "terms": enriched_terms,
        }
    else:
        enrichment_section = {"status": "not_run", "reason": "Enrichment was not requested or no differential-expression output is available."}
    evidence = [{
        "pmid": item.get("pmid"), "title": item.get("title"), "citation": item.get("citation"),
        "source_url": item.get("source_url"),
    } for item in literature]
    sections = {
        "research_question": plan.get("research_question"),
        "statistical_results": stats,
        "enrichment_results": enrichment_section,
        "literature_evidence": evidence,
        "sample_quality_review": (
            "Input QC passed and PCA/heatmap artifacts were generated. Automated outlier labeling is not implemented; inspect these plots and sample metadata before interpreting results."
            if analysis else "No analysis ran, so sample quality was not assessed."
        ),
        "literature_support_status": (
            "Retrieved records are source-linked evidence candidates. This workflow does not automatically verify that a paper supports a specific gene or pathway claim; researcher review is required."
            if evidence else "No retrieved records support a claim in this report."
        ),
        "follow_up_candidates": {
            "top_upregulated_genes": stats.get("top_upregulated_genes", []),
            "top_downregulated_genes": stats.get("top_downregulated_genes", []),
            "enriched_terms": enriched_terms[:20],
            "review_note": "Candidates are ranked by configured statistical results or enrichment p-value; they are not validated mechanisms or hypotheses.",
        },
        "interpretation_boundary": "Enriched gene sets indicate over-representation under the supplied statistical background. They do not establish pathway activity, mechanism, or causality.",
        "hypotheses": "This report does not generate or validate a biological hypothesis. Researcher review and experimental follow-up are required.",
        "limitations": [
            "Differential expression is an association under the specified design, not causal proof.",
            "Over-representation results depend on identifier recognition, tested-gene background, and the external annotation release.",
            "Retrieved papers are evidence candidates; relevance and claim support require researcher review.",
        ],
        "run_status": payload["run_status"],
    }
    lines = [
        "# BioResearch Agent Research Report", "", f"- Status: `{payload['run_status']}`",
        "", "## Research question", str(sections["research_question"] or "Not specified"), "", "## Statistical results",
    ]
    if analysis:
        lines.extend([
            f"- DESeq2 status: `{stats['status']}`",
            f"- Tested genes: {stats.get('tested_gene_count', 'not reported')}; genes passing configured filters: {stats['significant_gene_count']}",
            f"- Upregulated in the treatment-vs-control contrast: {stats.get('upregulated_gene_count', 'not reported')}; downregulated: {stats.get('downregulated_gene_count', 'not reported')}",
            f"- Design: `{stats.get('design_formula') or 'not reported'}`; contrast: `{stats.get('contrast') or 'not reported'}`",
            f"- Result table: `{stats['result_table']}`",
            "- Plots: PCA, volcano, heatmap (generated by the DESeq2 R workflow)",
        ])
        for label, key in [("Top upregulated candidates", "top_upregulated_genes"), ("Top downregulated candidates", "top_downregulated_genes")]:
            genes = stats.get(key, [])
            lines.append(f"- {label}: " + (", ".join(f"`{gene['gene_id']}` (log2FC={gene['log2_fold_change']:.2f}, adjusted p={gene['adjusted_p_value']:.3g})" for gene in genes[:10]) if genes else "none reported"))
    else:
        lines.append(f"Analysis not run: {stats['reason']}")
    lines.extend(["", "## Gene-set over-representation"])
    if enrichment and enriched_terms:
        lines.append(f"Method: {enrichment['method']}; organism: `{enrichment['organism']}`; data version: `{enrichment.get('data_version') or 'not provided'}`.")
        for term in enriched_terms[:20]:
            lines.append(f"- {term['source']} `{term['term_id']}` {term['term_name']} (adjusted p={term['adjusted_p_value']:.3g}; overlap={term['intersection_size']})")
    elif enrichment:
        lines.append(f"No enriched terms returned (`{enrichment['status']}`).")
    else:
        lines.append(enrichment_section["reason"])
    lines.extend(["", "## Sample quality review", sections["sample_quality_review"], "", "## Follow-up candidates", sections["follow_up_candidates"]["review_note"]])
    candidates = sections["follow_up_candidates"]
    for label, key in [("Upregulated genes", "top_upregulated_genes"), ("Downregulated genes", "top_downregulated_genes")]:
        gene_ids = [gene["gene_id"] for gene in candidates[key][:10]]
        lines.append(f"- {label}: " + (", ".join(f"`{gene_id}`" for gene_id in gene_ids) if gene_ids else "none reported"))
    if enriched_terms:
        lines.append("Enriched terms are listed above as over-representation candidates.")
    lines.extend(["", "## Retrieved literature evidence"])
    lines.extend(
        [f"- {item['citation']} [PMID {item['pmid']}]({item['source_url']})" for item in evidence]
        if evidence else ["No PubMed records were retrieved."]
    )
    lines.extend(["", "## Literature support status", sections["literature_support_status"]])
    lines.extend(["", "## Interpretation boundary", sections["interpretation_boundary"], "", "## Hypotheses", sections["hypotheses"], "", "## Limitations"])
    lines.extend(f"- {limitation}" for limitation in sections["limitations"])
    return {"report_markdown": "\n".join(lines) + "\n", "sections": sections}
