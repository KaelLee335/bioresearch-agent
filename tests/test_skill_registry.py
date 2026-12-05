from datetime import datetime, timezone

import pytest
from pydantic import BaseModel, Field

from bioresearch_agent.skills.registry import SkillError, SkillRegistry


class InputModel(BaseModel):
    value: int = Field(gt=0)


class OutputModel(BaseModel):
    doubled: int


def test_registry_exposes_complete_manifest_contract():
    registry = SkillRegistry()
    registry.register(
        name="example", description="Test Skill", input_model=InputModel, output_model=OutputModel,
        handler=lambda payload, context: {"doubled": payload.value * 2},
        preconditions=["input exists"], required_tools=["none"], execution_steps=["double"],
        error_handling=["raise"], validation_rules=["positive value"], human_review_requirements=["none"],
    )
    manifest = registry.manifests()[0]
    assert manifest.name == "example"
    assert manifest.input_schema["properties"]["value"]["exclusiveMinimum"] == 0
    assert manifest.required_tools == ["none"]
    result = registry.execute("example", {"value": 3})
    assert result.output == {"doubled": 6}
    assert result.trace["status"] == "completed"
    assert result.trace["elapsed_seconds"] >= 0


def test_registry_rejects_invalid_input_and_unknown_skill():
    registry = SkillRegistry()
    registry.register(
        name="example", description="Test Skill", input_model=InputModel, output_model=OutputModel,
        handler=lambda payload, context: {"doubled": payload.value},
        preconditions=[], required_tools=[], execution_steps=[], error_handling=[], validation_rules=[], human_review_requirements=[],
    )
    with pytest.raises(SkillError) as validation_error:
        registry.execute("example", {"value": 0})
    assert validation_error.value.code == "skill_schema_validation"
    with pytest.raises(SkillError) as missing_error:
        registry.execute("missing", {})
    assert missing_error.value.code == "skill_not_found"


def test_default_registry_registers_working_planning_and_qc_skills():
    from bioresearch_agent.skills.default_registry import default_registry

    names = {manifest.name for manifest in default_registry.manifests()}
    assert names == {"research_planning", "data_quality_check", "differential_expression", "literature_search", "scientific_visualization", "gene_enrichment", "evidence_validation", "research_report"}
    planning = default_registry.execute("research_planning", {
        "request": "Analyze mouse RNA-seq differential expression",
    })
    assert "differential_expression" in planning.output["required_skills"]

    quality = default_registry.execute("data_quality_check", {
        "counts_file": "examples/airway_counts.tsv",
        "metadata_file": "examples/airway_metadata.tsv",
        "control_group": "untrt",
        "treatment_group": "trt",
        "blocking_column": "cell_line",
        "organism": "human",
    })
    assert quality.output["gene_count"] == 63677
    assert quality.output["sample_count"] == 8
    assert quality.output["design_formula"] == "~ cell_line + condition"
