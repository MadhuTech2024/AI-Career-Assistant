from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class JobMatchRequest(BaseModel):
    resume_id: int = Field(gt=0)


class JobMatchAssessment(BaseModel):
    matching_skills: list[NonEmptyString]
    missing_skills: list[NonEmptyString]
    experience_relevance: int = Field(ge=0, le=100)
    relevant_experience: list[NonEmptyString]
    strengths: list[NonEmptyString]
    weaknesses: list[NonEmptyString]
    recommendations: list[NonEmptyString]

    @field_validator("matching_skills", "missing_skills")
    @classmethod
    def skill_lists_must_be_disjoint(cls, values, info):
        other_field = (
            "missing_skills"
            if info.field_name == "matching_skills"
            else "matching_skills"
        )
        other_values = info.data.get(other_field, [])
        other_normalized = {value.casefold() for value in other_values}
        if any(value.casefold() in other_normalized for value in values):
            raise ValueError("A skill cannot be both matching and missing.")
        return values


class JobMatchResponse(JobMatchAssessment):
    job_id: int
    resume_id: int
    match_score: int = Field(ge=0, le=100)
    score_method: str
