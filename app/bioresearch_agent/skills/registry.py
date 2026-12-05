from __future__ import annotations

from typing import Any, Callable, Type
from time import monotonic
import logging

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)


class SkillError(RuntimeError):
    def __init__(self, code: str, message: str, trace: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.trace = trace or {}
        self.search_id: str | None = None


class SkillManifest(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    preconditions: list[str]
    required_tools: list[str]
    execution_steps: list[str]
    error_handling: list[str]
    validation_rules: list[str]
    human_review_requirements: list[str]
    version: str


class SkillExecution(BaseModel):
    skill_name: str
    output: dict[str, Any]
    trace: dict[str, Any]


class _Skill:
    def __init__(self, manifest: SkillManifest, input_model: Type[BaseModel], output_model: Type[BaseModel], handler: Callable):
        self.manifest = manifest
        self.input_model = input_model
        self.output_model = output_model
        self.handler = handler


class SkillRegistry:
    """Explicit registry: orchestration selects named, schema-checked handlers."""

    def __init__(self) -> None:
        self._skills: dict[str, _Skill] = {}

    def register(
        self,
        *,
        name: str,
        description: str,
        input_model: Type[BaseModel],
        output_model: Type[BaseModel],
        handler: Callable,
        preconditions: list[str],
        required_tools: list[str],
        execution_steps: list[str],
        error_handling: list[str],
        validation_rules: list[str],
        human_review_requirements: list[str],
        version: str = "1.0.0",
    ) -> None:
        if name in self._skills:
            raise ValueError(f"Skill is already registered: {name}")
        manifest = SkillManifest(
            name=name,
            description=description,
            input_schema=input_model.model_json_schema(),
            output_schema=output_model.model_json_schema(),
            preconditions=preconditions,
            required_tools=required_tools,
            execution_steps=execution_steps,
            error_handling=error_handling,
            validation_rules=validation_rules,
            human_review_requirements=human_review_requirements,
            version=version,
        )
        self._skills[name] = _Skill(manifest, input_model, output_model, handler)

    def manifests(self) -> list[SkillManifest]:
        return [self._skills[name].manifest for name in sorted(self._skills)]

    def execute(self, name: str, payload: dict, *, context: Any = None) -> SkillExecution:
        skill = self._skills.get(name)
        if not skill:
            raise SkillError("skill_not_found", f"No Skill registered as '{name}'.")
        started = monotonic()
        trace: dict[str, Any] = {
            "skill_name": name,
            "version": skill.manifest.version,
            "status": "running",
            "input_parameters": payload,
        }
        try:
            parsed_input = skill.input_model.model_validate(payload)
            output = skill.handler(parsed_input, context)
            parsed_output = skill.output_model.model_validate(output)
            trace.update({"status": "completed", "elapsed_seconds": round(monotonic() - started, 3)})
            return SkillExecution(skill_name=name, output=parsed_output.model_dump(mode="json"), trace=trace)
        except ValidationError as exc:
            trace.update({"status": "failed", "error_category": "skill_schema_validation", "elapsed_seconds": round(monotonic() - started, 3)})
            logger.info("Skill schema validation failed", extra={"skill_name": name})
            raise SkillError("skill_schema_validation", "Skill input or output did not match its schema.", trace) from exc
        except SkillError:
            raise
        except Exception as exc:
            trace.update({"status": "failed", "error_category": getattr(exc, "code", "skill_execution_failed"), "elapsed_seconds": round(monotonic() - started, 3)})
            logger.exception("Skill execution failed", extra={"skill_name": name})
            error = SkillError(trace["error_category"], str(exc), trace)
            error.search_id = getattr(exc, "search_id", None)
            raise error from exc
