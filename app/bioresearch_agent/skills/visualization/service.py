from pathlib import Path

from bioresearch_agent.settings import RESULTS_ROOT
from bioresearch_agent.skills.registry import SkillError

REQUIRED_PLOTS = {"pca", "volcano", "heatmap"}


def validate_plot_artifacts(payload: dict, _context=None) -> dict:
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump()
    plots = payload["plots"]
    if set(plots) != REQUIRED_PLOTS:
        raise SkillError("visualization_outputs_incomplete", f"Expected exactly {sorted(REQUIRED_PLOTS)} plots.")
    validated, sizes = {}, {}
    for name, raw_path in plots.items():
        path = Path(raw_path).resolve()
        try:
            path.relative_to(RESULTS_ROOT)
        except ValueError as exc:
            raise SkillError("visualization_path_outside_results", "Plot files must stay below data/results/.") from exc
        if path.suffix.lower() != ".png" or not path.is_file() or path.stat().st_size < 100:
            raise SkillError("visualization_artifact_invalid", f"The {name} plot is missing or too small to be valid.")
        validated[name] = str(path)
        sizes[name] = path.stat().st_size
    return {"status": "validated", "validated_plots": validated, "file_sizes": sizes}
