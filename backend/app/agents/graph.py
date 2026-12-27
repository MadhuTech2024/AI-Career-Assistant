import logging
from typing import Literal

from langgraph.graph import END, START, StateGraph
from sqlalchemy.exc import SQLAlchemyError

from app.agents.state import AgentState
from app.agents.tools import AgentToolError, execute_agent_tool
from app.services.gemini import GeminiAnalysisError, plan_agent_request

logger = logging.getLogger(__name__)
MAX_AGENT_TOOL_CALLS = 1


def _agent_node(state: AgentState) -> dict[str, object]:
    request = state["request"]
    plan = plan_agent_request(
        request.message,
        request.conversation_context,
        state["settings"],
        resume_selected=request.resume_id is not None,
        job_selected=request.job_id is not None,
    )
    return {"plan": plan}


def _route_after_agent(
    state: AgentState,
) -> Literal["tool_execution", "final_response"]:
    if state["plan"].task == "answer":
        return "final_response"
    return "tool_execution"


def _tool_execution_node(state: AgentState) -> dict[str, object]:
    plan = state["plan"]
    if plan.task == "answer":
        return {"tools_used": [], "structured_results": []}

    if len(state.get("tools_used", [])) >= MAX_AGENT_TOOL_CALLS:
        return {
            "tools_used": state.get("tools_used", []),
            "structured_results": [],
            "error": {
                "status_code": 422,
                "code": "tool_limit_exceeded",
                "message": "The assistant can execute only one tool per request.",
            },
        }
    tools_used = [*state.get("tools_used", []), plan.task]

    try:
        result = execute_agent_tool(
            task=plan.task,
            plan=plan,
            db=state["db"],
            user_id=state["user_id"],
            request_resume_id=state["request"].resume_id,
            request_job_id=state["request"].job_id,
            settings=state["settings"],
        )
    except AgentToolError as exc:
        return {
            "tools_used": tools_used,
            "structured_results": [],
            "error": {
                "status_code": exc.status_code,
                "code": exc.code,
                "message": exc.message,
            },
        }
    except GeminiAnalysisError as exc:
        return {
            "tools_used": tools_used,
            "structured_results": [],
            "error": {
                "status_code": exc.status_code,
                "code": exc.code,
                "message": exc.message,
            },
        }
    except SQLAlchemyError:
        raise
    except Exception as exc:
        logger.warning(
            "Agent tool execution failed (%s).",
            type(exc).__name__,
        )
        return {
            "tools_used": tools_used,
            "structured_results": [],
            "error": {
                "status_code": 502,
                "code": "agent_tool_failed",
                "message": "The assistant could not complete that action.",
            },
        }
    return {
        "tools_used": tools_used,
        "structured_results": [result],
    }


def _final_response_node(state: AgentState) -> dict[str, object]:
    if "error" in state:
        return {
            "assistant_message": str(state["error"]["message"]),
            "tools_used": state.get("tools_used", []),
            "structured_results": state.get("structured_results", []),
        }

    plan = state["plan"]
    if plan.task == "answer":
        message = plan.assistant_message.strip()
        if not message:
            message = "What career question can I help you with?"
        return {
            "assistant_message": message,
            "tools_used": state.get("tools_used", []),
            "structured_results": state.get("structured_results", []),
        }

    result = state["structured_results"][0]
    if plan.task == "resume_analysis":
        message = "Resume analysis is complete."
    elif plan.task == "job_discovery":
        if result["status"] == "source_unconfigured":
            message = (
                "Job discovery is unavailable because no approved public job "
                "boards are configured."
            )
        elif result["status"] == "failed":
            message = (
                "Public job sources could not be reached right now, so no "
                "live listings could be retrieved. Please try again shortly."
            )
        elif result["filtered_count"] == 0:
            query_label = ", ".join(plan.keywords) if plan.keywords else (plan.search_query or "your search")
            mode_label = f"{plan.work_mode} " if plan.work_mode else ""
            message = (
                f"Searched public job sources for {mode_label}{query_label}, "
                "and no live listings matched your filters."
            )
        else:
            message = (
                f"Discovered {result['discovered_count']} job(s); "
                f"{result['filtered_count']} passed your filters, "
                f"{result['saved_count']} saved, and "
                f"{result['duplicate_count']} duplicate(s) skipped."
            )
    elif plan.task == "saved_job_search":
        jobs = result["jobs"]
        message = (
            f"Found {result['total']} matching saved job(s); "
            f"showing up to {len(jobs)}."
        )
    elif plan.task == "resume_matching":
        message = f"Resume-to-job match complete: {result['match_score']}%."
    elif plan.task == "career_recommendation":
        message = "Career recommendations are ready."
    else:
        message = (
            f"Retrieved {result['total_returned']} application status(es)."
        )
    return {
        "assistant_message": message,
        "tools_used": state["tools_used"],
        "structured_results": state["structured_results"],
    }


def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("agent", _agent_node)
    graph.add_node("tool_execution", _tool_execution_node)
    graph.add_node("final_response", _final_response_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        _route_after_agent,
        {
            "tool_execution": "tool_execution",
            "final_response": "final_response",
        },
    )
    graph.add_edge("tool_execution", "final_response")
    graph.add_edge("final_response", END)
    return graph.compile()
