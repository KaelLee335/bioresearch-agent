#!/usr/bin/env Rscript

write_json <- function(value, path) {
  jsonlite::write_json(value, path, auto_unbox = TRUE, pretty = TRUE, null = "null", na = "null")
}

read_config <- function(args) {
  if (length(args) != 1) stop("Expected one argument: analysis_config.json")
  jsonlite::fromJSON(args[[1]], simplifyVector = TRUE)
}

run_analysis <- function(cfg) {
  required_packages <- c("DESeq2", "ggplot2", "pheatmap", "jsonlite", "matrixStats")
  missing_packages <- required_packages[!vapply(required_packages, requireNamespace, logical(1), quietly = TRUE)]
  if (length(missing_packages)) stop(paste("Missing R packages:", paste(missing_packages, collapse = ", ")))
  suppressPackageStartupMessages({
    library(DESeq2)
    library(ggplot2)
    library(pheatmap)
  })

  output_dir <- cfg$output_dir
  dir.create(output_dir, recursive = TRUE, showWarnings = FALSE)
  counts_df <- read.delim(cfg$counts_file, check.names = FALSE, stringsAsFactors = FALSE, na.strings = c("NA", ""))
  metadata <- read.delim(cfg$metadata_file, check.names = FALSE, stringsAsFactors = FALSE, na.strings = c("NA", ""))
  if (!"gene_id" %in% names(counts_df) || names(counts_df)[[1]] != "gene_id") stop("Count matrix must start with gene_id.")
  if (anyDuplicated(names(counts_df))) stop("Count matrix column names must be unique.")
  if (ncol(counts_df) < 2 || nrow(counts_df) < 1) stop("Count matrix must have genes and sample columns.")
  if (anyNA(counts_df$gene_id) || any(!nzchar(trimws(counts_df$gene_id))) || anyDuplicated(counts_df$gene_id)) stop("Gene IDs must be present, non-empty and unique.")
  count_values <- lapply(counts_df[-1], function(column) suppressWarnings(as.numeric(column)))
  if (any(vapply(count_values, function(column) anyNA(column), logical(1)))) stop("Count matrix has missing or non-numeric values.")
  count_matrix <- as.matrix(as.data.frame(count_values, check.names = FALSE))
  if (any(!is.finite(count_matrix)) || any(count_matrix < 0) || any(count_matrix != floor(count_matrix))) stop("Counts must be finite non-negative integers.")
  if (any(count_matrix > .Machine$integer.max)) stop("A count exceeds the supported R integer range.")
  storage.mode(count_matrix) <- "integer"
  rownames(count_matrix) <- counts_df$gene_id
  sample_ids <- names(counts_df)[-1]

  if (!all(c("sample_id", cfg$condition_column) %in% names(metadata))) stop("Metadata is missing sample_id or the condition column.")
  if (anyDuplicated(names(metadata)) || anyNA(metadata$sample_id) || anyDuplicated(metadata$sample_id)) stop("Metadata columns and sample IDs must be unique and complete.")
  if (!setequal(sample_ids, metadata$sample_id)) stop("Count matrix and metadata sample IDs do not match.")
  metadata <- metadata[match(sample_ids, metadata$sample_id), , drop = FALSE]
  rownames(metadata) <- metadata$sample_id
  condition <- as.character(metadata[[cfg$condition_column]])
  if (anyNA(condition) || !setequal(unique(condition), c(cfg$control_group, cfg$treatment_group))) stop("Metadata must contain exactly the selected control and treatment groups.")
  if (any(table(factor(condition, levels = c(cfg$control_group, cfg$treatment_group))) < 3)) stop("Each condition requires at least three biological replicates in v1.")
  metadata[[cfg$condition_column]] <- factor(condition, levels = c(cfg$control_group, cfg$treatment_group))

  terms <- character()
  if (!is.null(cfg$blocking_column) && !is.na(cfg$blocking_column) && nzchar(cfg$blocking_column)) {
    if (!cfg$blocking_column %in% names(metadata)) stop("The selected blocking column is absent from metadata.")
    blocking <- as.character(metadata[[cfg$blocking_column]])
    if (anyNA(blocking) || any(!nzchar(trimws(blocking)))) stop("Blocking-factor values must be present and non-empty.")
    metadata[[cfg$blocking_column]] <- factor(blocking)
    terms <- c(terms, cfg$blocking_column)
  }
  terms <- c(terms, cfg$condition_column)
  design <- as.formula(paste("~", paste(terms, collapse = " + ")))
  model <- model.matrix(design, data = metadata)
  if (qr(model)$rank < ncol(model)) stop("The experimental design is confounded or rank deficient.")

  dds <- DESeqDataSetFromMatrix(countData = count_matrix, colData = metadata, design = design)
  dds <- DESeq(dds, quiet = TRUE)
  res <- results(
    dds,
    contrast = c(cfg$condition_column, cfg$treatment_group, cfg$control_group),
    alpha = cfg$alpha
  )
  result_df <- data.frame(gene_id = rownames(res), as.data.frame(res), check.names = FALSE)
  result_df$significant <- !is.na(result_df$padj) & result_df$padj < cfg$alpha &
    !is.na(result_df$log2FoldChange) & abs(result_df$log2FoldChange) >= cfg$lfc_threshold
  write.table(result_df, file.path(output_dir, "differential_expression.tsv"), sep = "\t", row.names = FALSE, quote = FALSE, na = "NA")

  vst_data <- vst(dds, blind = FALSE)
  pca_args <- list(object = vst_data, intgroup = c(cfg$condition_column, if (length(terms) > 1) cfg$blocking_column), returnData = TRUE)
  pca_data <- do.call(plotPCA, pca_args)
  percent_var <- round(100 * attr(pca_data, "percentVar"))
  pca_plot <- ggplot(pca_data, aes(x = PC1, y = PC2, color = .data[[cfg$condition_column]])) +
    geom_point(size = 3) +
    labs(title = "PCA of variance-stabilized counts", x = paste0("PC1: ", percent_var[[1]], "% variance"), y = paste0("PC2: ", percent_var[[2]], "% variance"), color = cfg$condition_column) +
    theme_bw()
  ggsave(file.path(output_dir, "pca.png"), pca_plot, width = 7, height = 5, dpi = 160)

  volcano_data <- result_df[!is.na(result_df$padj) & is.finite(result_df$log2FoldChange), , drop = FALSE]
  volcano_data$neg_log10_padj <- -log10(pmax(volcano_data$padj, .Machine$double.xmin))
  volcano_data$direction <- ifelse(volcano_data$significant, ifelse(volcano_data$log2FoldChange > 0, "up", "down"), "not significant")
  volcano_plot <- ggplot(volcano_data, aes(x = log2FoldChange, y = neg_log10_padj, color = direction)) +
    geom_point(alpha = 0.65, size = 1) +
    geom_vline(xintercept = c(-cfg$lfc_threshold, cfg$lfc_threshold), linetype = "dashed", color = "grey40") +
    geom_hline(yintercept = -log10(cfg$alpha), linetype = "dashed", color = "grey40") +
    scale_color_manual(values = c("down" = "#2878B5", "not significant" = "grey70", "up" = "#C82423")) +
    labs(title = paste(cfg$treatment_group, "vs", cfg$control_group), x = "log2 fold change", y = "-log10 adjusted p-value", color = "Result") +
    theme_bw()
  ggsave(file.path(output_dir, "volcano.png"), volcano_plot, width = 7, height = 5, dpi = 160)

  transformed <- assay(vst_data)
  n_top <- min(50L, nrow(transformed))
  top_idx <- head(order(matrixStats::rowVars(transformed), decreasing = TRUE), n_top)
  heatmap_data <- transformed[top_idx, , drop = FALSE]
  annotation <- data.frame(condition = metadata[[cfg$condition_column]], row.names = rownames(metadata))
  names(annotation) <- cfg$condition_column
  if (length(terms) > 1) annotation[[cfg$blocking_column]] <- metadata[[cfg$blocking_column]]
  png(file.path(output_dir, "heatmap.png"), width = 1200, height = 1000, res = 150)
  pheatmap(heatmap_data, scale = "row", annotation_col = annotation, show_rownames = FALSE,
    main = "Top variable genes (VST)", border_color = NA)
  dev.off()

  runtime <- list(
    r_version = R.version.string,
    packages = setNames(lapply(required_packages, function(pkg) as.character(packageVersion(pkg))), required_packages),
    design_formula = paste(deparse(design), collapse = ""),
    contrast = list(variable = cfg$condition_column, numerator = cfg$treatment_group, denominator = cfg$control_group),
    independent_filtering = TRUE,
    lfc_shrinkage = FALSE,
    notes = "Volcano significance uses padj < alpha and absolute unshrunken log2FoldChange >= lfc_threshold."
  )
  write_json(runtime, file.path(output_dir, "r_runtime.json"))
  write_json(list(
    schema_version = "1.0", status = "succeeded",
    outputs = c("differential_expression.tsv", "pca.png", "volcano.png", "heatmap.png", "r_runtime.json")
  ), file.path(output_dir, "status.json"))
}

args <- commandArgs(trailingOnly = TRUE)
config_path <- if (length(args) == 1) args[[1]] else NA_character_
output_dir <- NULL
tryCatch({
  cfg <- read_config(args)
  output_dir <- cfg$output_dir
  run_analysis(cfg)
}, error = function(error) {
  if (!is.null(output_dir)) {
    dir.create(output_dir, recursive = TRUE, showWarnings = FALSE)
    write_json(list(schema_version = "1.0", status = "failed", error_category = "deseq2_failed", message = conditionMessage(error)), file.path(output_dir, "status.json"))
  }
  message("DESeq2 analysis failed: ", conditionMessage(error))
  quit(save = "no", status = 1)
})

