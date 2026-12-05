# Public example dataset: airway

- Dataset package: Bioconductor `airway` 1.34.0
- Original study: Himes et al., PLoS ONE 2014, PMID 24926665, DOI 10.1371/journal.pone.0099625
- GEO accession: GSE52778
- Species/material: human airway smooth muscle cell lines
- Design: four cell lines measured untreated and dexamethasone treated (8 libraries total); model condition while blocking cell line (`~ batch + condition`).
- Files: `airway_counts.tsv` and `airway_metadata.tsv`, exported from the package `RangedSummarizedExperiment` with `scripts/prepare_airway_example.R`.
- Count data provenance: published/read-count data distributed by the Bioconductor airway experiment-data package. It is real public research data, not synthetic. The small synthetic fixtures used in unit tests are explicitly test-only.
- Package source: https://bioconductor.org/packages/release/data/experiment/html/airway.html
- GEO record: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE52778
- Original article: https://doi.org/10.1371/journal.pone.0099625
