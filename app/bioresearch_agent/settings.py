from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")
DATABASE_URL = os.getenv("BIORESEARCH_DATABASE_URL", f"sqlite:///{(PROJECT_ROOT / 'data' / 'bioresearch.sqlite').as_posix()}")
DATA_ROOT = Path(os.getenv("BIORESEARCH_DATA_ROOT", str(PROJECT_ROOT / "data"))).resolve()
RESULTS_ROOT = (DATA_ROOT / "results").resolve()
RSCRIPT_EXECUTABLE = os.getenv("BIORESEARCH_RSCRIPT", "Rscript")
R_LIBS_USER = os.getenv("R_LIBS_USER", "")
NCBI_EMAIL = os.getenv("NCBI_EMAIL", "")
NCBI_API_KEY = os.getenv("NCBI_API_KEY", "")
