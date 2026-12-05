from pydantic import BaseModel, ConfigDict


class VisualizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plots: dict[str, str]


class VisualizationOutput(BaseModel):
    status: str
    validated_plots: dict[str, str]
    file_sizes: dict[str, int]
