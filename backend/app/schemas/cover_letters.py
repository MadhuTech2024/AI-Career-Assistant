from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

CoverLetterText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=6000),
]


class CoverLetterGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resume_id: int = Field(gt=0)
    job_id: int = Field(gt=0)


class GeneratedCoverLetter(BaseModel):
    cover_letter: CoverLetterText

    @field_validator("cover_letter")
    @classmethod
    def validate_approximate_length(cls, value: str) -> str:
        word_count = len(value.split())
        if not 100 <= word_count <= 650:
            raise ValueError(
                "Cover letter must contain approximately 100 to 650 words."
            )
        return value


class CoverLetterGenerationResponse(BaseModel):
    success: Literal[True] = True
    cover_letter: CoverLetterText
    job_title: str
    company: str
