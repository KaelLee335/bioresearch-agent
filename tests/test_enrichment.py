import pandas as pd

from bioresearch_agent.skills.enrichment import service


def test_enrichment_sends_significant_genes_and_tested_background(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "RESULTS_ROOT", tmp_path)
    result_file = tmp_path / "deseq2.tsv"
    pd.DataFrame({
        "gene_id": ["ENSG00000141510", "ENSG00000171862", "ENSG00000139618"],
        "padj": [0.001, 0.02, 0.7], "log2FoldChange": [2.0, -1.5, 0.3],
        "significant": [True, True, False],
    }).to_csv(result_file, sep="\t", index=False)
    captured = {}

    class Response:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"result": [{
                "native": "GO:0006281", "name": "DNA repair", "source": "GO:BP",
                "p_value": 0.01, "intersection_size": 2, "term_size": 90,
            }], "meta": {"version": "test-release", "genes_metadata": {"query": {"query_1": {"ensgs": ["1", "2"]}}}}}

    def fake_post(url, *, json, timeout, headers):
        captured.update(json)
        return Response()

    monkeypatch.setattr(service.httpx, "post", fake_post)
    output = service.run_gene_enrichment({
        "differential_expression_file": result_file, "organism": "human",
    })
    assert captured["query"] == ["ENSG00000141510", "ENSG00000171862"]
    assert captured["background"] == ["ENSG00000141510", "ENSG00000171862", "ENSG00000139618"]
    assert captured["domain_scope"] == "custom_annotated"
    assert output.data_version == "test-release"
    assert output.terms[0].term_id == "GO:0006281"
    assert output.recognized_query_gene_count == 2
