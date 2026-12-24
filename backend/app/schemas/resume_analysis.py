from datetime import datetime

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

TechnicalSkill = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=80),
]


class ResumeAnalysis(BaseModel):
    overall_score: int = Field(ge=0, le=100)
    technical_skills: list[str]
    soft_skills: list[str]
    education: list[str]
    work_experience: list[str]
    projects: list[str]
    strengths: list[str]
    weaknesses: list[str]
    missing_skills: list[str]
    ats_compatibility: int = Field(ge=0, le=100)
    improvement_recommendations: list[str]
    suggested_job_roles: list[str]

    @field_validator(
        "technical_skills",
        "soft_skills",
        "education",
        "work_experience",
        "projects",
        "strengths",
        "weaknesses",
        "missing_skills",
        "improvement_recommendations",
        "suggested_job_roles",
    )
    @classmethod
    def values_must_be_strings(cls, values: list[str]) -> list[str]:
        if any(not value.strip() for value in values):
            raise ValueError("Analysis list items must not be empty.")
        return values


class ResumeAnalysisResponse(BaseModel):
    resume_id: int
    analysis: ResumeAnalysis

    model_config = ConfigDict(from_attributes=True)


class ResumeTechnicalSkillsUpdate(BaseModel):
    technical_skills: list[TechnicalSkill] = Field(max_length=50)

    @field_validator("technical_skills")
    @classmethod
    def skills_must_be_unique(cls, values: list[str]) -> list[str]:
        normalized = [value.casefold() for value in values]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Technical skills must be unique.")
        return values


class ResumeAnalysisHistoryItem(BaseModel):
    id: int
    resume_id: int
    file_name: str
    version_number: int
    created_at: datetime
    analysis: ResumeAnalysis


class ResumeAnalysisHistoryResponse(BaseModel):
    analyses: list[ResumeAnalysisHistoryItem]
