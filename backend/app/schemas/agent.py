from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

AgentTask = Literal[
    "answer",
    "resume_analysis",
    "job_discovery",
    "saved_job_search",
    "resume_matching",
    "career_recommendation",
    "application_tracking",
]
AgentToolName = Literal[
    "resume_analysis",
    "job_discovery",
    "saved_job_search",
    "resume_matching",
    "career_recommendation",
    "application_tracking",
]
AgentText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AgentContextMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(max_length=1000)]

    model_config = ConfigDict(extra="forbid")


class AgentChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    resume_id: int | None = Field(default=None, gt=0)
    job_id: int | None = Field(default=None, gt=0)
    conversation_context: list[AgentContextMessage] = Field(default_factory=list, max_length=8)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def bound_context_size(self) -> "AgentChatRequest":
        if sum(len(item.content) for item in self.conversation_context) > 8000:
            raise ValueError("Conversation context must not exceed 8,000 characters.")
        return self


class AgentPlan(BaseModel):
    task: AgentTask
    assistant_message: Annotated[str, StringConstraints(max_length=1500)] = ""
    search_query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    keywords: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]],
        Field(max_length=5),
    ] = Field(default_factory=list)
    location: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    work_mode: Literal["remote", "hybrid", "onsite"] | None = None
    experience_level: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = None
    skills: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]],
        Field(max_length=20),
    ] = Field(default_factory=list)
    max_results: int = Field(default=10, ge=1, le=50)

    model_config = ConfigDict(extra="forbid")


class AgentChatResponse(BaseModel):
    assistant_message: AgentText
    tools_used: list[AgentToolName]
    structured_results: list[dict[str, object]]
