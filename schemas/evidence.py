from typing import Literal
from pydantic import BaseModel, Field


class Requirement(BaseModel):
    line: int
    term: str
    priority: Literal["required", "preferred"]


class RequirementPlan(BaseModel):
    requirements: list[Requirement]
    context_lines: list[int] = Field(default_factory=list)


class Assessment(BaseModel):
    requirement: int
    passage: int | None
    status: Literal["demonstrated", "mentioned", "negated", "uncertain", "insufficient"]


class Assessments(BaseModel):
    decisions: list[Assessment]


class Evidence(Requirement):
    job_quote: str
    status: str
    resume_quote: str = ""


class ExtractionQuality(BaseModel):
    sparse_pages: list[int] = Field(default_factory=list)
    skipped_pages: list[int] = Field(default_factory=list)
    layout_sample_truncated: bool = False
    assessment_truncated: bool = False
    outside_body_text: bool = False
