from io import BytesIO
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Resume
from app.services.gemini import GeminiAnalysisError


def build_pdf(text: str | None = None) -> bytes:
    document = fitz.open()
    page = document.new_page()
    if text is not None:
        page.insert_text((72, 72), text)
    output = document.tobytes()
    document.close()
    return output


def build_scanned_pdf() -> bytes:
    document = fitz.open()
    page = document.new_page()
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 20), False)
    pixmap.clear_with(255)
    page.insert_image(page.rect, stream=pixmap.tobytes("png"))
    output = document.tobytes()
    document.close()
    return output


def build_encrypted_pdf() -> bytes:
    document = fitz.open()
    document.new_page().insert_text((72, 72), "Protected content")
    output = document.tobytes(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner-secret",
        user_pw="user-secret",
    )
    document.close()
    return output


@pytest.fixture
def resume_storage(tmp_path, monkeypatch):
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "resume-uploads",
        max_resume_upload_size_bytes=5 * 1024 * 1024,
        gemini_model="gemini-test-model",
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.get_settings",
        lambda: settings,
    )
    return settings


def register_and_login(client: TestClient, email: str) -> tuple[dict, str]:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Resume Test User",
            "email": email,
            "password": "a-secure-test-password",
        },
    )
    assert registration.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-secure-test-password"},
    )
    assert login.status_code == 200
    return registration.json(), login.json()["access_token"]


def upload_pdf(
    client: TestClient,
    token: str,
    content: bytes,
    filename: str = "resume.pdf",
    content_type: str = "application/pdf",
):
    return client.post(
        "/api/v1/resumes/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (filename, BytesIO(content), content_type)},
    )


def get_resume_row(resume_id: int):
    with app.state.test_session_factory() as db:
        return db.scalar(select(Resume).where(Resume.id == resume_id))


def test_upload_pdf_extracts_all_page_text_without_exposing_path(
    client: TestClient,
    resume_storage,
) -> None:
    _, token = register_and_login(client, "resume-upload@example.com")
    content = build_pdf("First page career text")
    document = fitz.open(stream=content, filetype="pdf")
    page = document.new_page()
    page.insert_text((72, 72), "Second page project details")
    content = document.tobytes()
    document.close()

    response = upload_pdf(
        client,
        token,
        content,
        filename=r"..\private\resume.pdf",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["file_name"] == r"..\private\resume.pdf"
    assert body["file_size_bytes"] == len(content)
    assert body["extraction_status"] == "extracted"
    assert "First page career text" in body["extracted_text"]
    assert "Second page project details" in body["extracted_text"]
    assert "file_path" not in body
    assert str(resume_storage.resume_upload_dir) not in response.text
    row = get_resume_row(body["id"])
    assert row is not None
    assert row.file_data == content
    assert row.file_size_bytes == len(content)
    assert row.file_name == r"..\private\resume.pdf"
    assert row.file_path.endswith(".pdf")


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("resume.txt", "text/plain"),
        ("resume.pdf", "text/plain"),
        ("resume.txt", "application/pdf"),
    ],
)
def test_upload_rejects_non_pdf_extension_or_mime(
    client: TestClient,
    resume_storage,
    filename: str,
    content_type: str,
) -> None:
    _, token = register_and_login(client, "invalid-type@example.com")

    response = upload_pdf(
        client,
        token,
        build_pdf("Valid content"),
        filename=filename,
        content_type=content_type,
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"].startswith("unsupported_")
    assert client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"] == []


def test_upload_rejects_invalid_pdf_signature(
    client: TestClient,
    resume_storage,
) -> None:
    _, token = register_and_login(client, "invalid-signature@example.com")

    response = upload_pdf(
        client,
        token,
        b"not a PDF document",
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "invalid_pdf_signature"
    assert client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"] == []


def test_upload_enforces_configured_size_limit(
    client: TestClient,
    resume_storage,
) -> None:
    _, token = register_and_login(client, "oversized-resume@example.com")
    resume_storage.max_resume_upload_size_bytes = 128

    response = upload_pdf(client, token, build_pdf("x" * 1000))

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"
    assert client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"] == []


def test_upload_rejects_corrupted_pdf(client: TestClient, resume_storage) -> None:
    _, token = register_and_login(client, "corrupted-resume@example.com")

    response = upload_pdf(
        client,
        token,
        b"%PDF-1.7\nthis file is corrupted and has no valid xref",
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_pdf"
    assert client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"] == []


@pytest.mark.parametrize(
    ("email", "content"),
    [
        ("empty-resume@example.com", build_pdf()),
        ("scanned-resume@example.com", build_scanned_pdf()),
    ],
)
def test_upload_reports_pdf_without_extractable_text(
    client: TestClient,
    resume_storage,
    email: str,
    content: bytes,
) -> None:
    _, token = register_and_login(client, email)

    response = upload_pdf(client, token, content)

    assert response.status_code == 201
    assert response.json()["extraction_status"] == "no_extractable_text"
    assert response.json()["extracted_text"] == ""
    assert "OCR" in response.json()["extraction_message"]
    row = get_resume_row(response.json()["id"])
    assert row is not None
    assert row.file_data == content
    assert row.file_size_bytes == len(content)


def test_upload_rejects_encrypted_pdf(client: TestClient, resume_storage) -> None:
    _, token = register_and_login(client, "encrypted-resume@example.com")

    response = upload_pdf(client, token, build_encrypted_pdf())

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "encrypted_pdf"
    assert client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"] == []


def test_resume_upload_requires_authentication(
    client: TestClient,
    resume_storage,
) -> None:
    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("resume.pdf", BytesIO(build_pdf("private")), "application/pdf")},
    )

    assert response.status_code == 401


def test_list_and_read_resumes_are_scoped_to_owner(
    client: TestClient,
    resume_storage,
) -> None:
    owner, owner_token = register_and_login(client, "resume-owner@example.com")
    _, other_token = register_and_login(client, "resume-other@example.com")
    upload = upload_pdf(client, owner_token, build_pdf("Owner private text"))
    resume_id = upload.json()["id"]

    listing = client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    other_listing = client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    detail = client.get(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    cross_user_detail = client.get(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {other_token}"},
    )

    assert listing.status_code == 200
    assert [resume["id"] for resume in listing.json()["resumes"]] == [resume_id]
    assert other_listing.status_code == 200
    assert other_listing.json()["resumes"] == []
    assert detail.status_code == 200
    assert detail.json()["extracted_text"].strip() == "Owner private text"
    assert detail.json()["id"] == resume_id
    assert detail.json()["file_name"] == "resume.pdf"
    assert "file_path" not in detail.json()
    assert str(resume_storage.resume_upload_dir) not in detail.text
    assert cross_user_detail.status_code == 404
    assert cross_user_detail.json()["error"]["code"] == "resume_not_found"
    assert owner["id"] != 0


def test_delete_removes_only_owned_resume_and_file(
    client: TestClient,
    resume_storage,
) -> None:
    _, owner_token = register_and_login(client, "resume-delete-owner@example.com")
    _, other_token = register_and_login(client, "resume-delete-other@example.com")
    upload = upload_pdf(client, owner_token, build_pdf("Delete me"))
    resume_id = upload.json()["id"]
    row = get_resume_row(resume_id)
    assert row is not None
    assert row.file_data is not None

    cross_user_delete = client.delete(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert cross_user_delete.status_code == 404
    assert get_resume_row(resume_id) is not None

    response = client.delete(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"message": "Resume deleted."}
    assert get_resume_row(resume_id) is None
    listing = client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert listing.json()["resumes"] == []


def test_all_resume_routes_require_authentication(
    client: TestClient,
    resume_storage,
) -> None:
    assert client.get("/api/v1/resumes/").status_code == 401
    assert client.get("/api/v1/resumes/1").status_code == 401
    assert client.get("/api/v1/resumes/1/file").status_code == 401
    assert client.get("/api/v1/resumes/1/analyses").status_code == 401
    assert client.patch(
        "/api/v1/resumes/1/skills",
        json={"technical_skills": ["Python"]},
    ).status_code == 401
    assert client.put("/api/v1/resumes/1/primary").status_code == 401
    assert client.delete("/api/v1/resumes/1").status_code == 401


def test_analyze_resume_uses_mocked_gemini_response(
    client: TestClient,
    resume_storage,
    monkeypatch,
) -> None:
    _, token = register_and_login(client, "resume-analysis@example.com")
    upload = upload_pdf(
        client,
        token,
        build_pdf("Senior Python engineer with project leadership experience."),
    )
    resume_id = upload.json()["id"]
    calls = []

    def fake_analyze(text, settings):
        calls.append((text, settings.gemini_model))
        return {
            "overall_score": 82,
            "technical_skills": ["Python"],
            "soft_skills": ["Leadership"],
            "education": [],
            "work_experience": ["Senior engineer"],
            "projects": [],
            "strengths": ["Clear technical experience"],
            "weaknesses": [],
            "missing_skills": [],
            "ats_compatibility": 78,
            "improvement_recommendations": ["Add measurable outcomes"],
            "suggested_job_roles": ["Senior Python Engineer"],
        }

    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.analyze_resume_text",
        fake_analyze,
    )
    response = client.post(
        f"/api/v1/resumes/{resume_id}/analyze",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["resume_id"] == resume_id
    assert response.json()["analysis"]["overall_score"] == 82
    listing = client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"]
    assert listing[0]["latest_analysis"]["overall_score"] == 82
    assert listing[0]["latest_analysis"]["ats_compatibility"] == 78

    skills_update = client.patch(
        f"/api/v1/resumes/{resume_id}/skills",
        headers={"Authorization": f"Bearer {token}"},
        json={"technical_skills": ["Python", "FastAPI"]},
    )
    assert skills_update.status_code == 200
    assert skills_update.json()["analysis"]["technical_skills"] == [
        "Python",
        "FastAPI",
    ]
    history = client.get(
        f"/api/v1/resumes/{resume_id}/analyses",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert history.status_code == 200
    assert history.json()["analyses"][0]["analysis"]["technical_skills"] == [
        "Python",
        "FastAPI",
    ]
    assert calls == [
        (
            "Senior Python engineer with project leadership experience.",
            "gemini-test-model",
        )
    ]


def test_analysis_rejects_cross_user_resume_without_calling_gemini(
    client: TestClient,
    resume_storage,
    monkeypatch,
) -> None:
    _, owner_token = register_and_login(client, "analysis-owner@example.com")
    _, other_token = register_and_login(client, "analysis-other@example.com")
    upload = upload_pdf(client, owner_token, build_pdf("Private owner resume text"))
    called = False

    def fake_analyze(text, settings):
        nonlocal called
        called = True
        raise AssertionError("Gemini must not be called for a non-owner.")

    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.analyze_resume_text",
        fake_analyze,
    )

    response = client.post(
        f"/api/v1/resumes/{upload.json()['id']}/analyze",
        headers={"Authorization": f"Bearer {other_token}"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "resume_not_found"
    assert called is False


def test_analysis_requires_authentication(
    client: TestClient,
    resume_storage,
) -> None:
    response = client.post("/api/v1/resumes/1/analyze")

    assert response.status_code == 401


def test_analysis_rejects_resume_without_extractable_text(
    client: TestClient,
    resume_storage,
    monkeypatch,
) -> None:
    _, token = register_and_login(client, "analysis-empty@example.com")
    upload = upload_pdf(client, token, build_pdf())
    called = False

    def fake_analyze(text, settings):
        nonlocal called
        called = True
        raise AssertionError("Gemini must not be called without resume text.")

    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.analyze_resume_text",
        fake_analyze,
    )
    response = client.post(
        f"/api/v1/resumes/{upload.json()['id']}/analyze",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_resume_text"
    assert called is False


def test_analysis_returns_provider_error_without_sensitive_details(
    client: TestClient,
    resume_storage,
    monkeypatch,
) -> None:
    _, token = register_and_login(client, "analysis-provider-error@example.com")
    upload = upload_pdf(client, token, build_pdf("Resume text for provider test"))

    def fail_analyze(text, settings):
        raise GeminiAnalysisError(
            429,
            "ai_rate_limited",
            "Resume analysis is temporarily rate limited. Try again later.",
        )

    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.analyze_resume_text",
        fail_analyze,
    )
    response = client.post(
        f"/api/v1/resumes/{upload.json()['id']}/analyze",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "ai_rate_limited"
    assert "Resume text for provider test" not in response.text


def test_resume_versions_primary_selection_and_analysis_history(
    client: TestClient,
    resume_storage,
    monkeypatch,
) -> None:
    _, token = register_and_login(client, "resume-history@example.com")
    first = upload_pdf(client, token, build_pdf("Version one content"), "first.pdf")
    first_id = first.json()["id"]
    assert first.json()["is_primary"] is True
    assert first.json()["version_number"] == 1

    second_resume = upload_pdf(
        client,
        token,
        build_pdf("A separate resume"),
        "separate.pdf",
    )
    assert second_resume.json()["is_primary"] is False

    second_version_response = client.post(
        f"/api/v1/resumes/{first_id}/versions",
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "second.pdf",
                BytesIO(build_pdf("Version two content")),
                "application/pdf",
            )
        },
    )
    assert second_version_response.status_code == 201
    second_version = second_version_response.json()
    assert second_version["version_number"] == 2
    assert second_version["version_group_id"] == first.json()["version_group_id"]
    assert second_version["is_primary"] is True

    listing = client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"]
    assert sum(resume["is_primary"] for resume in listing) == 1
    assert next(item for item in listing if item["id"] == first_id)["is_primary"] is False

    def fake_analyze(text, settings):
        return {
            "overall_score": 80 if "Version one" in text else 90,
            "technical_skills": ["Python"] if "Version one" in text else ["Python", "SQL"],
            "soft_skills": ["Leadership"],
            "education": [],
            "work_experience": [],
            "projects": [],
            "strengths": [],
            "weaknesses": [],
            "missing_skills": [],
            "ats_compatibility": 75 if "Version one" in text else 85,
            "improvement_recommendations": [],
            "suggested_job_roles": [],
        }

    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.analyze_resume_text",
        fake_analyze,
    )
    for resume_id in (first_id, second_version["id"]):
        response = client.post(
            f"/api/v1/resumes/{resume_id}/analyze",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200

    history = client.get(
        f"/api/v1/resumes/{first_id}/analyses",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert history.status_code == 200
    records = history.json()["analyses"]
    assert len(records) == 2
    assert records[0]["version_number"] == 2
    assert records[0]["analysis"]["overall_score"] == 90
    assert records[1]["version_number"] == 1
    assert records[1]["analysis"]["overall_score"] == 80

    new_primary = client.put(
        f"/api/v1/resumes/{first_id}/primary",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert new_primary.status_code == 200
    primary_listing = client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"]
    assert sum(resume["is_primary"] for resume in primary_listing) == 1
    assert next(item for item in primary_listing if item["id"] == first_id)[
        "is_primary"
    ] is True

    deleted = client.delete(
        f"/api/v1/resumes/{first_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert deleted.status_code == 200
    remaining = client.get(
        "/api/v1/resumes/",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["resumes"]
    assert sum(resume["is_primary"] for resume in remaining) == 1
    assert next(item for item in remaining if item["id"] == second_version["id"])[
        "is_primary"
    ] is True


def test_resume_preview_and_analysis_history_are_user_scoped(
    client: TestClient,
    resume_storage,
) -> None:
    _, owner_token = register_and_login(client, "resume-file-owner@example.com")
    _, other_token = register_and_login(client, "resume-file-other@example.com")
    content = build_pdf("Private preview content")
    resume = upload_pdf(client, owner_token, content)
    resume_id = resume.json()["id"]

    preview = client.get(
        f"/api/v1/resumes/{resume_id}/file",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    download = client.get(
        f"/api/v1/resumes/{resume_id}/file?download=true",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    cross_user_preview = client.get(
        f"/api/v1/resumes/{resume_id}/file",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    cross_user_history = client.get(
        f"/api/v1/resumes/{resume_id}/analyses",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    cross_user_primary = client.put(
        f"/api/v1/resumes/{resume_id}/primary",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    cross_user_version = client.post(
        f"/api/v1/resumes/{resume_id}/versions",
        headers={"Authorization": f"Bearer {other_token}"},
        files={
            "file": (
                "other.pdf",
                BytesIO(build_pdf("Other user")),
                "application/pdf",
            )
        },
    )

    assert preview.status_code == 200
    assert preview.content == content
    assert preview.headers["content-disposition"].startswith("inline;")
    assert preview.headers["cache-control"] == "private, no-store"
    assert download.status_code == 200
    assert download.headers["content-disposition"].startswith("attachment;")
    assert cross_user_preview.status_code == 404
    assert cross_user_history.status_code == 404
    assert cross_user_primary.status_code == 404
    assert cross_user_version.status_code == 404


def test_analysis_provider_failure_does_not_create_history(
    client: TestClient,
    resume_storage,
    monkeypatch,
) -> None:
    _, token = register_and_login(client, "resume-no-history@example.com")
    upload = upload_pdf(client, token, build_pdf("Private resume content"))

    def fail_analyze(text, settings):
        raise GeminiAnalysisError(
            429,
            "ai_rate_limited",
            "Resume analysis is temporarily rate limited. Try again later.",
        )

    monkeypatch.setattr(
        "app.api.v1.endpoints.resumes.analyze_resume_text",
        fail_analyze,
    )
    response = client.post(
        f"/api/v1/resumes/{upload.json()['id']}/analyze",
        headers={"Authorization": f"Bearer {token}"},
    )
    history = client.get(
        f"/api/v1/resumes/{upload.json()['id']}/analyses",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 429
    assert history.status_code == 200
    assert history.json()["analyses"] == []
