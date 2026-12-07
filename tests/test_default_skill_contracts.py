"""The eight default Skills must each publish a usable contract, not just a name.

`SkillRegistry.register` allows empty contract lists on purpose: unit tests need a minimal Skill,
and an experimental Skill may legitimately start with a thin manifest. The *default* registry is a
different claim — its entries are what a planner and a caller read before running anything, and a
Skill that states only what it does (and never what it requires) is a rule nobody can follow.

This file pins the invariant that was, until now, only true by inspection: every default Skill
declares all six contract fields and a non-empty precondition. The 2026-12-07 inspection verified the
eight manifests by hand; a hand check does not survive the next edit, so it becomes a test.
"""
import pytest

from bioresearch_agent.skills.default_registry import build_default_registry

EXPECTED_SKILLS = {
    "research_planning",
    "data_quality_check",
    "differential_expression",
    "literature_search",
    "scientific_visualization",
    "gene_enrichment",
    "evidence_validation",
    "research_report",
}


def manifests():
    return {manifest.name: manifest for manifest in build_default_registry().manifests()}


def test_the_default_registry_still_exposes_the_eight_skills():
    assert set(manifests()) == EXPECTED_SKILLS


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILLS))
def test_every_default_skill_publishes_a_complete_contract(name):
    manifest = manifests()[name]
    assert manifest.description, name
    assert manifest.preconditions, f"{name} publishes no precondition"
    assert manifest.execution_steps, f"{name} publishes no execution steps"
    assert manifest.error_handling, f"{name} publishes no error handling"
    assert manifest.validation_rules, f"{name} publishes no validation rules"
    assert manifest.human_review_requirements, f"{name} publishes no human-review requirement"
    assert manifest.input_schema["type"] == "object"


def test_the_irreversible_skill_names_its_prerequisites():
    """`differential_expression` writes results; running it before QC is the expensive mistake.

    The precondition list is the only place a caller can read that ordering, so it has to name both
    halves: QC passed, and an R/DESeq2 runtime present.
    """
    preconditions = " ".join(manifests()["differential_expression"].preconditions).lower()
    assert "qc" in preconditions
    assert "deseq2" in preconditions


def test_every_skill_has_a_distinct_description():
    descriptions = [manifest.description for manifest in manifests().values()]
    assert len(descriptions) == len(set(descriptions))
