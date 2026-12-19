from pydantic import Field, BaseModel
from typing import Annotated, Optional, List

class RewriteSuggestion(BaseModel):
    section: Annotated[str, Field(..., description="The section of the resume to update (e.g., 'Summary', 'Experience', 'Projects')")]

    original_text: Annotated[str, Field(..., description="The original text from the resume that needs improvement")]
    suggested_text: Annotated[str, Field(..., description="The tailored, optimized text incorporating the missing JD keywords")]

    rationale: Annotated[str, Field(..., description="Why this change helps close the gap with the job description")]

from schemas.parse_resume import StructuralMetadata
from schemas.evidence import Evidence, ExtractionQuality


class MatchResponse(BaseModel):
    """
    Response schema for resume matching API.
    request_id, match_score, matched_skills, missing_skills, rewrite_suggestions, status
    """

    evidence: list[Evidence] = Field(default_factory=list)
    extraction: ExtractionQuality | None = None
    extracted_text: str = ""
    uncovered_job_lines: list[str] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    versions: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    rewrites_pending: bool = False
    rejected_rewrites: int = 0
    earned_points: int = 0
    possible_points: int = 0
    structural_metadata: Optional[StructuralMetadata] = None
    match_score: Annotated[int, Field(..., ge=0, le=100, description='Match score between 0 and 100')]
    summary: Annotated[str, Field(..., description='A concise narrative summary explaining the match score and overall fit')]

    matched_skills: Optional[List[str]] = Field(default_factory=list, description='Skills found in both resume and job description')
    missing_skills: Optional[List[str]] = Field(default_factory=list, description='Critical Skills required in job description but missing in resume')

    rewrite_suggestions: List[RewriteSuggestion] = Field(
        default_factory=list,
        description="Structured rewrite suggestions mapping directly back to resume sections",
    )
