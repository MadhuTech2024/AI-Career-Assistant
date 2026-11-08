from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class ResumeAnalysisSummary(BaseModel):
    id: int
    created_at: datetime
    overall_score: int
    ats_compatibility: int


class ResumeResponse(BaseModel):
    id: int
    file_name: str
    file_size_bytes: int | None
    uploaded_at: datetime
    version_group_id: str
    version_number: int
    is_primary: bool
    latest_analysis: ResumeAnalysisSummary | None = None

    model_config = ConfigDict(from_attributes=True)


class ResumeListResponse(BaseModel):
    resumes: list[ResumeResponse]


class ResumeDetailResponse(ResumeResponse):
    extracted_text: str
    extraction_status: Literal["extracted", "no_extractable_text"]
    extraction_message: str | None = None


class ResumeDeleteResponse(BaseModel):
    message: str


class ResumePrimaryResponse(BaseModel):
    message: str
    resume_id: int
