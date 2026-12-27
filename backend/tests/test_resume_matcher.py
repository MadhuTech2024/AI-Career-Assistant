from io import BytesIO
from types import SimpleNamespace

import pymupdf
from fastapi.testclient import TestClient

from app.services.resume_matcher import (
    extract_resume_profile,
    score_job_against_profile,
)


def _register_and_login(client: TestClient, email: str) -> str:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Matcher User",
            "email": email,
            "password": "a-secure-matcher-password",
        },
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-matcher-password"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _settings(tmp_path):
    return SimpleNamespace(
        resume_upload_dir=tmp_path / "uploads",
        max_resume_upload_size_bytes=5 * 1024 * 1024,
    )


def test_extract_resume_profile_normalizes_skills_and_roles() -> None:
    profile = extract_resume_profile(
        "B.Tech Computer Science graduate (Fresher). "
        "Skills: python, js, reactjs, node.js, fastapi, postgres, docker, git. "
        "Built REST APIs with teamwork and communication."
    )
    assert "Python" in profile["technical_skills"]
    assert "JavaScript" in profile["technical_skills"]
    assert "React" in profile["technical_skills"]
    assert "Node.js" in profile["technical_skills"]
    assert "FastAPI" in profile["technical_skills"]
    assert "PostgreSQL" in profile["technical_skills"]
    assert "Docker" in profile["technical_skills"]
    assert "Bachelor's" in profile["education"]
    assert profile["experience_level"] == "Fresher"
    assert "Teamwork" in profile["soft_skills"]
    assert len(profile["suggested_roles"]) >= 2


def test_deterministic_scoring_is_reproducible_and_ranked() -> None:
    profile = extract_resume_profile(
        "Python developer with 2 years experience in FastAPI, PostgreSQL, React, Docker."
    )
    good = score_job_against_profile(
        profile,
        title="Python Backend Developer",
        company="Acme",
        description="Entry-level Python developer using FastAPI, PostgreSQL, Docker, REST API.",
    )
    weak = score_job_against_profile(
        profile,
        title="Senior iOS Swift Architect",
        company="Mobile Corp",
        description="Requires 8 years experience with Swift, Kubernetes, Terraform, AWS.",
    )
    good_repeat = score_job_against_profile(
        profile,
        title="Python Backend Developer",
        company="Acme",
        description="Entry-level Python developer using FastAPI, PostgreSQL, Docker, REST API.",
    )
    assert good["match_score"] == good_repeat["match_score"]
    assert good["match_score"] > weak["match_score"]
    assert "Python" in good["matching_skills"]
    assert "Swift" in weak["missing_skills"]
    assert 0 <= good["match_score"] <= 100
    assert 0 <= weak["match_score"] <= 100


def test_matched_recommendations_end_to_end_and_isolated(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    from app.main import app

    settings = _settings(tmp_path)
    monkeypatch.setattr("app.api.v1.endpoints.resumes.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.endpoints.recommendations.get_settings", lambda: settings)
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.database.session.SessionLocal",
        app.state.test_session_factory,
    )

    token_a = _register_and_login(client, "matcher-a@example.com")
    token_b = _register_and_login(client, "matcher-b@example.com")

    # Create two jobs for user A and one private job for user B
    j1 = client.post(
        "/api/v1/jobs/",
        headers=_auth(token_a),
        json={
            "title": "Python FastAPI Developer",
            "company": "Alpha Labs",
            "location": "Remote",
            "description": "Entry-level Python, FastAPI, PostgreSQL, React developer role.",
        },
    )
    j2 = client.post(
        "/api/v1/jobs/",
        headers=_auth(token_a),
        json={
            "title": "Senior Java Architect",
            "company": "Beta Bank",
            "location": "Hyderabad",
            "description": "Requires 10 years Java, Spring Boot, Kafka, Kubernetes.",
        },
    )
    client.post(
        "/api/v1/jobs/",
        headers=_auth(token_b),
        json={
            "title": "Private B Role",
            "company": "Secret Co",
            "description": "Python and FastAPI secret role.",
        },
    )
    assert j1.status_code == 201
    assert j2.status_code == 201

    # Upload resume for user A (triggers automatic matching)
    upload = client.post(
        "/api/v1/resumes/upload",
        headers=_auth(token_a),
        files={
            "file": (
                "dev-resume.pdf",
                BytesIO(_make_pdf("Python FastAPI PostgreSQL React developer with 1 year experience.")),
                "application/pdf",
            )
        },
    )
    assert upload.status_code == 201
    resume_id = upload.json()["id"]

    # Fetch matched recommendations (no Gemini needed!)
    matched = client.get(
        "/api/v1/recommendations/matched",
        headers=_auth(token_a),
    )
    assert matched.status_code == 200, matched.text
    body = matched.json()
    assert body["resume_id"] == resume_id
    assert body["total_jobs"] == 2
    assert len(body["recommendations"]) == 2
    assert body["recommendations"][0]["title"] == "Python FastAPI Developer"
    assert body["recommendations"][0]["match_score"] > body["recommendations"][1]["match_score"]
    assert "Python" in body["recommendations"][0]["matching_skills"]
    assert "breakdown" in body["recommendations"][0]

    # Filter by min_score and location
    filtered = client.get(
        "/api/v1/recommendations/matched?location=Remote",
        headers=_auth(token_a),
    )
    assert filtered.status_code == 200
    assert filtered.json()["filtered_total"] == 1

    # Status endpoint works
    status_res = client.get(
        f"/api/v1/recommendations/status?resume_id={resume_id}",
        headers=_auth(token_a),
    )
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "completed"

    # Refresh endpoint works without deleting applications
    refresh_res = client.post(
        "/api/v1/recommendations/refresh",
        headers=_auth(token_a),
        json={"resume_id": resume_id, "extra_skills": ["Docker"]},
    )
    assert refresh_res.status_code == 200
    assert "Docker" in refresh_res.json()["extracted_profile"]["technical_skills"]

    apps = client.get("/api/v1/applications/", headers=_auth(token_a))
    assert apps.status_code == 200
    assert apps.json()["total"] == 2

    # User B cannot access User A's resume recommendations
    forbidden = client.get(
        f"/api/v1/recommendations/matched?resume_id={resume_id}",
        headers=_auth(token_b),
    )
    assert forbidden.status_code == 404

    # Unauthenticated requests are rejected with 401
    client.cookies.clear()
    assert client.get("/api/v1/recommendations/matched").status_code == 401
    assert client.get("/api/v1/recommendations/status").status_code == 401
    assert client.post("/api/v1/recommendations/refresh").status_code == 401


def test_background_trigger_persistence_deduplication_and_second_resume(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    from sqlalchemy import func, select
    from app.main import app
    from app.models import JobRecommendationRecord, ResumeMatchProfile
    from app.services import resume_matcher

    settings = _settings(tmp_path)
    monkeypatch.setattr("app.api.v1.endpoints.resumes.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.endpoints.recommendations.get_settings", lambda: settings)
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.database.session.SessionLocal",
        app.state.test_session_factory,
    )

    triggered: list[tuple[int, int]] = []
    real_trigger = resume_matcher.trigger_background_resume_match

    def spy_trigger(user_id: int, resume_id: int) -> None:
        triggered.append((user_id, resume_id))
        real_trigger(user_id, resume_id)

    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.trigger_background_resume_match",
        spy_trigger,
    )

    token = _register_and_login(client, "persist-matcher@example.com")
    me = client.get("/api/v1/auth/me", headers=_auth(token))
    user_id = me.json()["id"]

    # Create two distinct jobs (also creates 2 applications)
    assert client.post(
        "/api/v1/jobs/",
        headers=_auth(token),
        json={
            "title": "Python Backend Developer",
            "company": "PyCorp",
            "description": "Python, FastAPI, PostgreSQL backend services.",
        },
    ).status_code == 201
    assert client.post(
        "/api/v1/jobs/",
        headers=_auth(token),
        json={
            "title": "Java Spring Boot Engineer",
            "company": "JavaCorp",
            "description": "Java, Spring Boot, SQL, REST API microservices.",
        },
    ).status_code == 201

    # Upload Resume 1 (Python-focused) -> background trigger runs automatically
    up1 = client.post(
        "/api/v1/resumes/upload",
        headers=_auth(token),
        files={
            "file": (
                "python-cv.pdf",
                BytesIO(_make_pdf("Python FastAPI PostgreSQL developer with 2 years experience.")),
                "application/pdf",
            )
        },
    )
    assert up1.status_code == 201
    resume1_id = up1.json()["id"]
    assert (user_id, resume1_id) in triggered

    # Verify DB persistence for Resume 1
    with app.state.test_session_factory() as db:
        prof1 = db.scalar(
            select(ResumeMatchProfile).where(
                ResumeMatchProfile.user_id == user_id,
                ResumeMatchProfile.resume_id == resume1_id,
            )
        )
        assert prof1 is not None
        assert prof1.status == "completed"
        assert prof1.matched_count == 2
        assert "Python" in prof1.profile_json["technical_skills"]

        rec_count_1 = db.scalar(
            select(func.count(JobRecommendationRecord.id)).where(
                JobRecommendationRecord.user_id == user_id,
                JobRecommendationRecord.resume_id == resume1_id,
            )
        )
        assert rec_count_1 == 2

    # Repeated refreshes must NOT create duplicate JobRecommendationRecord rows
    for _ in range(2):
        res = client.post(
            "/api/v1/recommendations/refresh",
            headers=_auth(token),
            json={"resume_id": resume1_id},
        )
        assert res.status_code == 200

    with app.state.test_session_factory() as db:
        rec_count_after_refresh = db.scalar(
            select(func.count(JobRecommendationRecord.id)).where(
                JobRecommendationRecord.user_id == user_id,
                JobRecommendationRecord.resume_id == resume1_id,
            )
        )
        assert rec_count_after_refresh == 2

    # Upload Resume 2 (Java-focused) -> separate recommendations, old data preserved
    up2 = client.post(
        "/api/v1/resumes/upload",
        headers=_auth(token),
        files={
            "file": (
                "java-cv.pdf",
                BytesIO(_make_pdf("Java Spring Boot SQL REST API microservices engineer 3 years.")),
                "application/pdf",
            )
        },
    )
    assert up2.status_code == 201
    resume2_id = up2.json()["id"]
    assert (user_id, resume2_id) in triggered

    # Set Resume 2 as primary -> triggers background matching again
    primary_res = client.put(f"/api/v1/resumes/{resume2_id}/primary", headers=_auth(token))
    assert primary_res.status_code == 200
    assert triggered.count((user_id, resume2_id)) == 2

    matched_r1 = client.get(
        f"/api/v1/recommendations/matched?resume_id={resume1_id}",
        headers=_auth(token),
    ).json()
    matched_r2 = client.get(
        f"/api/v1/recommendations/matched?resume_id={resume2_id}",
        headers=_auth(token),
    ).json()
    assert matched_r1["recommendations"][0]["title"] == "Python Backend Developer"
    assert matched_r2["recommendations"][0]["title"] == "Java Spring Boot Engineer"

    # Existing applications are completely preserved
    apps = client.get("/api/v1/applications/", headers=_auth(token))
    assert apps.status_code == 200
    assert apps.json()["total"] == 2

    # Total persisted recommendation rows = 2 per resume = 4 (zero duplicates)
    with app.state.test_session_factory() as db:
        total_recs = db.scalar(
            select(func.count(JobRecommendationRecord.id)).where(
                JobRecommendationRecord.user_id == user_id
            )
        )
        assert total_recs == 4

