from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agents.graph import build_agent_graph
from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.models import User
from app.schemas.agent import AgentChatRequest, AgentChatResponse
from app.services.gemini import GeminiAnalysisError

router = APIRouter(prefix="/agent", tags=["agent"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]


@router.post("/chat", response_model=AgentChatResponse)
def chat_with_agent(
    payload: AgentChatRequest,
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> AgentChatResponse:
    try:
        result = build_agent_graph().invoke(
            {
                "request": payload,
                "user_id": user.id,
                "db": db,
                "settings": get_settings(),
                "tools_used": [],
                "structured_results": [],
            }
        )
    except GeminiAnalysisError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    if "error" in result:
        error = result["error"]
        raise HTTPException(
            status_code=int(error["status_code"]),
            detail={
                "code": str(error["code"]),
                "message": str(error["message"]),
            },
        )
    return AgentChatResponse.model_validate(result)
