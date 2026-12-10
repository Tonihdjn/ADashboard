"""Data contracts. State and interrupt payloads must be JSON-serializable, so graph state
holds ``model_dump()`` dicts, never these objects."""
from typing import Literal

from pydantic import BaseModel, Field


class PlanStep(BaseModel):
    id: int
    specialist: Literal["bi", "sop", "db"]
    task: str
    depends_on: list[int] = Field(default_factory=list)


class Plan(BaseModel):
    goal: str
    steps: list[PlanStep] = Field(min_length=1, max_length=5)


class SpecialistOutput(BaseModel):
    answer: str
    sources: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    status: Literal["ok", "partial", "failed"]


class Verdict(BaseModel):
    verdict: Literal["pass", "revise", "fail"]
    issues: list[str] = Field(default_factory=list)
    redo_step_ids: list[int] = Field(default_factory=list)


class ModeSuggestion(BaseModel):
    mode: Literal["standard", "deepdive", "multitask"]
