from io import BytesIO
from types import SimpleNamespace

import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.schemas.agent import AgentPlan
from app.schemas.job_match import JobMatchAssessment
from app.schemas.resume_analysis import ResumeAnalysis
from app.services.gemini import GeminiAnalysisError


def register_and_login(client: TestClient, email: str) -> str:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Agent Test User",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert registration.status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-test-password"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Python developer with PostgreSQL experience.")
    content = document.tobytes()
    document.close()
    return content


def test_agent_simple_question_and_authentication(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "agent-question@example.com")
    seen = []

    def fake_plan(message, context, settings, **selection_state):
        seen.append((message, context, selection_state))
        return AgentPlan(
            task="answer",
            assistant_message="Tailor your resume to the role's requirements.",
        )

    monkeypatch.setattr("app.agents.graph.plan_agent_request", fake_plan)
    response = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={
            "message": "How can I tailor my resume?",
            "conversation_context": [
                {"role": "user", "content": "I am applying for engineering jobs."}
            ],
        },
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "assistant_message": "Tailor your resume to the role's requirements.",
        "tools_used": [],
        "structured_results": [],
    }
    assert seen[0][0] == "How can I tailor my resume?"
    assert len(seen[0][1]) == 1
    assert seen[0][2] == {"resume_selected": False, "job_selected": False}
    client.cookies.clear()
    assert client.post(
        "/api/v1/agent/chat",
        json={"message": "How can I improve my career?"},
    ).status_code == 401


def _mock_resume_settings(monkeypatch, tmp_path) -> None:
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "uploads",
        max_resume_upload_size_bytes=5 * 1024 * 1024,
        gemini_model="gemini-test",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.agent.get_settings",
        lambda: settings,
    )


def upload_resume(client: TestClient, token: str) -> int:
    response = client.post(
        "/api/v1/resumes/upload",
        headers=auth(token),
        files={
            "file": ("resume.pdf", BytesIO(create_pdf()), "application/pdf")
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_agent_resume_analysis_and_career_recommendation(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "agent-resume@example.com")
    _mock_resume_settings(monkeypatch, tmp_path)
    resume_id = upload_resume(client, token)
    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(task="resume_analysis"),
    )
    monkeypatch.setattr(
        "app.agents.tools.analyze_resume_text",
        lambda *args: ResumeAnalysis(
            overall_score=80,
            technical_skills=["Python"],
            soft_skills=["Communication"],
            education=[],
            work_experience=["Python developer"],
            projects=[],
            strengths=["Relevant backend skills"],
            weaknesses=["Few measured outcomes"],
            missing_skills=["AWS"],
            ats_compatibility=78,
            improvement_recommendations=["Quantify project impact"],
            suggested_job_roles=["Backend Engineer"],
        ),
    )

    response = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Analyze this resume", "resume_id": resume_id},
    )

    assert response.status_code == 200, response.text
    assert response.json()["tools_used"] == ["resume_analysis"]
    assert response.json()["structured_results"][0]["resume_id"] == resume_id
    assert response.json()["structured_results"][0]["analysis"]["overall_score"] == 80

    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(task="career_recommendation"),
    )
    recommendations = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Recommend roles for me", "resume_id": resume_id},
    )
    assert recommendations.status_code == 200, recommendations.text
    result = recommendations.json()["structured_results"][0]
    assert recommendations.json()["tools_used"] == ["career_recommendation"]
    assert result["suggested_job_roles"] == ["Backend Engineer"]
    assert "analysis" not in result


def _create_job(client: TestClient, token: str, title: str = "Python Engineer") -> dict:
    response = client.post(
        "/api/v1/jobs/",
        headers=auth(token),
        json={
            "title": title,
            "company": "Example Labs",
            "location": "Remote",
            "description": "Python and PostgreSQL experience required.",
            "job_url": "https://example.com/jobs/python",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_agent_job_discovery_and_application_tracking(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "agent-jobs@example.com")
    _create_job(client, token)

    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(task="saved_job_search", search_query="Python"),
    )
    jobs = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Find Python jobs"},
    )
    assert jobs.status_code == 200, jobs.text
    assert jobs.json()["tools_used"] == ["saved_job_search"]
    assert jobs.json()["structured_results"][0]["total"] == 1
    assert jobs.json()["structured_results"][0]["jobs"][0]["title"] == "Python Engineer"

    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(task="application_tracking"),
    )
    applications = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Show application status"},
    )
    assert applications.status_code == 200, applications.text
    assert applications.json()["tools_used"] == ["application_tracking"]
    assert applications.json()["structured_results"][0]["applications"][0]["status"] == "Saved"


def test_agent_invokes_controlled_automation_discovery_tool(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "agent-automation@example.com")
    seen = []

    def fake_discover(db, user_id, request, settings):
        seen.append((user_id, request))
        return SimpleNamespace(
            model_dump=lambda **_kwargs: {
                "status": "completed",
                "discovered_count": 4,
                "filtered_count": 2,
                "saved_count": 2,
                "duplicate_count": 0,
            }
        )

    monkeypatch.setattr("app.agents.tools.discover_jobs", fake_discover)
    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(
            task="job_discovery",
            assistant_message="I checked the configured job boards.",
            keywords=["Python Developer"],
            location="Hyderabad",
            experience_level="Fresher",
            skills=["Python"],
            max_results=5,
        ),
    )

    response = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Find fresher Python developer jobs in Hyderabad"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["tools_used"] == ["job_discovery"]
    assert seen[0][1].keywords == ["Python Developer"]
    assert seen[0][1].location == "Hyderabad"
    assert "4 job(s)" in response.json()["assistant_message"]


def test_agent_public_discovery_uses_real_service_without_enabled_sources(
    client: TestClient,
    monkeypatch,
) -> None:
    token = register_and_login(client, "agent-no-sources@example.com")
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
        job_discovery_public_feeds_enabled=False,
        automation_greenhouse_boards="",
        automation_lever_sites="",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.agent.get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(
            task="job_discovery",
            keywords=["React Developer"],
        ),
    )

    response = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Find new React jobs"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["tools_used"] == ["job_discovery"]
    result = response.json()["structured_results"][0]
    assert result["status"] == "source_unconfigured"
    assert result["discovered_count"] == 0
    assert result["results"] == []


def test_agent_matching_and_prevents_cross_user_access(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    owner_token = register_and_login(client, "agent-match-owner@example.com")
    other_token = register_and_login(client, "agent-match-other@example.com")
    _mock_resume_settings(monkeypatch, tmp_path)
    resume_id = upload_resume(client, owner_token)
    job = _create_job(client, owner_token)
    assessment = JobMatchAssessment(
        matching_skills=["Python"],
        missing_skills=["AWS"],
        experience_relevance=75,
        relevant_experience=["Python backend work"],
        strengths=["Relevant language experience"],
        weaknesses=["No cloud experience"],
        recommendations=["Build a cloud project"],
    )
    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(task="resume_matching"),
    )
    monkeypatch.setattr(
        "app.agents.tools.analyze_job_match",
        lambda *args: assessment,
    )

    matched = client.post(
        "/api/v1/agent/chat",
        headers=auth(owner_token),
        json={
            "message": "Match my resume",
            "resume_id": resume_id,
            "job_id": job["id"],
        },
    )
    assert matched.status_code == 200, matched.text
    result = matched.json()["structured_results"][0]
    assert matched.json()["tools_used"] == ["resume_matching"]
    assert result["match_score"] == 58

    other_job = _create_job(client, other_token, "Private role")
    cross_user_job = client.post(
        "/api/v1/agent/chat",
        headers=auth(owner_token),
        json={
            "message": "Match my resume",
            "resume_id": resume_id,
            "job_id": other_job["id"],
        },
    )
    assert cross_user_job.status_code == 404
    assert cross_user_job.json()["error"]["code"] == "job_not_found"

    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(task="resume_analysis"),
    )
    other_resume_id = upload_resume(client, other_token)
    cross_user_resume = client.post(
        "/api/v1/agent/chat",
        headers=auth(owner_token),
        json={
            "message": "Analyze this resume",
            "resume_id": other_resume_id,
        },
    )
    assert cross_user_resume.status_code == 404
    assert cross_user_resume.json()["error"]["code"] == "resume_not_found"


def test_agent_invalid_arguments_and_gemini_failures(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    token = register_and_login(client, "agent-errors@example.com")
    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(task="resume_matching"),
    )
    missing_selection = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Match a resume"},
    )
    assert missing_selection.status_code == 422
    assert missing_selection.json()["error"]["code"] == "resume_and_job_required"

    invalid_resume = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={
            "message": "Match a resume",
            "resume_id": 9999,
            "job_id": 9999,
        },
    )
    assert invalid_resume.status_code == 404

    _mock_resume_settings(monkeypatch, tmp_path)
    resume_id = upload_resume(client, token)
    monkeypatch.setattr(
        "app.agents.graph.plan_agent_request",
        lambda *args, **kwargs: AgentPlan(task="resume_analysis"),
    )

    def fail_tool(*args):
        raise GeminiAnalysisError(
            502,
            "ai_provider_error",
            "The AI provider could not process the resume analysis.",
        )

    monkeypatch.setattr("app.agents.tools.analyze_resume_text", fail_tool)
    tool_error = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Analyze my resume", "resume_id": resume_id},
    )
    assert tool_error.status_code == 502
    assert tool_error.json()["error"]["code"] == "ai_provider_error"
    assert "private" not in tool_error.text

    def fail_planning(*args, **kwargs):
        raise GeminiAnalysisError(
            429,
            "ai_rate_limited",
            "The AI assistant is temporarily rate limited. Try again later.",
        )

    monkeypatch.setattr("app.agents.graph.plan_agent_request", fail_planning)
    provider_error = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Find jobs"},
    )
    assert provider_error.status_code == 429
    assert provider_error.json()["error"]["code"] == "ai_rate_limited"


def test_agent_rejects_oversized_or_user_scoped_fields(client: TestClient) -> None:
    token = register_and_login(client, "agent-validation@example.com")
    oversized = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "x" * 2001},
    )
    spoofed_user = client.post(
        "/api/v1/agent/chat",
        headers=auth(token),
        json={"message": "Find jobs", "user_id": 42},
    )
    assert oversized.status_code == 422
    assert spoofed_user.status_code == 422
