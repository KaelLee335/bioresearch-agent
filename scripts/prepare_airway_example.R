suppressPackageStartupMessages(library(airway))
data("airway", package = "airway")
counts <- assay(airway)
metadata <- as.data.frame(colData(airway))

counts_out <- data.frame(gene_id = rownames(counts), counts, check.names = FALSE)
metadata_out <- data.frame(
  sample_id = rownames(metadata),
  condition = as.character(metadata$dex),
  cell_line = as.character(metadata$cell),
  stringsAsFactors = FALSE
)
write.table(counts_out, "data/examples/airway_counts.tsv", sep = "\t", row.names = FALSE, quote = FALSE)
write.table(metadata_out, "data/examples/airway_metadata.tsv", sep = "\t", row.names = FALSE, quote = FALSE)
