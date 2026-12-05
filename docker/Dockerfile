FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    R_LIBS_USER=/usr/local/lib/R/site-library \
    BIORESEARCH_RSCRIPT=/usr/bin/Rscript

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates r-base r-bioc-deseq2 r-cran-ggplot2 r-cran-pheatmap r-cran-jsonlite r-cran-matrixstats \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY uv.lock ./
RUN pip install --no-cache-dir --index-url https://pypi.org/simple uv==0.11.11 \
    && uv sync --locked --no-dev --no-install-project --python /usr/local/bin/python
COPY app ./app
RUN uv sync --locked --no-dev --python /usr/local/bin/python
COPY r_scripts ./r_scripts
COPY frontend ./frontend
ENV PATH="/app/.venv/bin:${PATH}"
RUN mkdir -p /app/data
EXPOSE 8000
CMD ["uvicorn", "bioresearch_agent.main:app", "--host", "0.0.0.0", "--port", "8000"]
