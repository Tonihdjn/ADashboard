"""Data contracts. State and interrupt payloads must be JSON-serializable, so graph state
holds ``model_dump()`` dicts, never these objects."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


class PlanStep(BaseModel):
    id: int
    specialist: Literal["bi", "sop", "db"]
    task: str
    depends_on: list[int] = Field(default_factory=list)


class EditedStep(BaseModel):
    """A step as the user edited it before approving. ids are renumbered on the server."""

    id: int = 0
    specialist: Literal["bi", "sop", "db"]
    task: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    depends_on: list[int] = Field(default_factory=list)


class Plan(BaseModel):
    goal: str
    language: str = Field(default="English", description="English name of the language of the user's latest message, e.g. English, Indonesian")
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
