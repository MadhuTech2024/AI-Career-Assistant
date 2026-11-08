from typing import TypedDict

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.schemas.agent import AgentChatRequest, AgentPlan


class AgentState(TypedDict, total=False):
    request: AgentChatRequest
    user_id: int
    db: Session
    settings: Settings
    plan: AgentPlan
    tools_used: list[str]
    structured_results: list[dict[str, object]]
    assistant_message: str
    error: dict[str, int | str]
