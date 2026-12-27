from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database.base import Base
from app.models import (
    Application,
    GmailAccount,
    GmailOAuthState,
    Job,
    Resume,
    User,
)


def test_model_relationships_and_constraints() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            user = User(
                full_name="Alex Morgan",
                email="alex@example.com",
                hashed_password="test-hash",
            )
            resume = Resume(file_name="resume.pdf", file_path="uploads/resume.pdf")
            user.resumes.append(resume)
            job = Job(
                user=user,
                title="Product Designer",
                company="Example Co.",
                location="Remote",
                description="Design useful products.",
                job_url="https://example.com/jobs/1",
            )
            application = Application(user=user, job=job, status="Saved")
            oauth_state = GmailOAuthState(
                user=user,
                state_hash="a" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            )
            gmail_account = GmailAccount(
                user=user,
                encrypted_refresh_token=b"c" * 32,
                nonce=b"n" * 12,
                key_version="v1",
                granted_scopes=["https://www.googleapis.com/auth/gmail.compose"],
            )
            session.add_all(
                [user, job, application, oauth_state, gmail_account]
            )
            session.commit()

            assert resume.user is user
            assert resume.user_id == user.id
            assert user.resumes == [resume]
            assert job.id is not None
            assert job.user is user
            assert application.user is user
            assert application.job is job
            assert oauth_state.user is user
            assert user.gmail_oauth_states == [oauth_state]
            assert gmail_account.user is user
            assert user.gmail_account is gmail_account
            assert user.created_at is not None
            assert user.updated_at is not None
            assert resume.uploaded_at is not None
            assert job.created_at is not None

        inspector = inspect(engine)
        assert set(inspector.get_table_names()) == {
            "users",
            "resumes",
            "resume_analyses",
            "resume_match_profiles",
            "jobs",
            "job_recommendations",
            "applications",
            "auth_rate_limit_windows",
            "auth_sessions",
            "password_reset_tokens",
            "automation_runs",
            "gmail_oauth_states",
            "gmail_accounts",
            "application_status_history",
            "interviews",
            "reminders",
            "application_activities",
        }
        assert inspector.get_foreign_keys("resume_match_profiles")
        assert inspector.get_foreign_keys("job_recommendations")
        rec_unique = {
            tuple(constraint["column_names"])
            for constraint in inspector.get_unique_constraints("job_recommendations")
        }
        assert ("user_id", "resume_id", "job_id") in rec_unique
        assert inspector.get_unique_constraints("users")[0]["column_names"] == [
            "email"
        ]
        assert inspector.get_foreign_keys("resumes")[0]["referred_table"] == "users"
        assert inspector.get_foreign_keys("jobs")[0]["referred_table"] == "users"
        assert len(inspector.get_foreign_keys("applications")) == 2
        assert inspector.get_foreign_keys("gmail_oauth_states")[0][
            "referred_table"
        ] == "users"
        assert inspector.get_unique_constraints("gmail_oauth_states")[0][
            "column_names"
        ] == ["state_hash"]
        assert inspector.get_foreign_keys("gmail_accounts")[0][
            "referred_table"
        ] == "users"
        assert inspector.get_unique_constraints("gmail_accounts")[0][
            "column_names"
        ] == ["user_id"]
        assert {
            index["name"]
            for index in inspector.get_indexes("gmail_accounts")
        } == {"ix_gmail_accounts_key_version"}
        assert {
            index["name"]
            for index in inspector.get_indexes("gmail_oauth_states")
        } == {
            "ix_gmail_oauth_states_user_id",
            "ix_gmail_oauth_states_expires_at",
        }
        application_unique_constraints = {
            tuple(constraint["column_names"])
            for constraint in inspector.get_unique_constraints("applications")
        }
        assert application_unique_constraints == {
            ("user_id", "job_id"),
            ("user_id", "id"),
        }
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_settings_parse_postgresql_psycopg_connection_url() -> None:
    settings = Settings(
        database_url=(
            "postgresql+psycopg://db.example.neon.tech/"
            "career?sslmode=require"
        ),
        jwt_secret="test-only-signing-secret-not-for-production-123456",
    )
    parsed_url = make_url(settings.database_url)

    assert parsed_url.drivername == "postgresql+psycopg"
    assert parsed_url.host == "db.example.neon.tech"
    assert parsed_url.database == "career"
    assert parsed_url.query["sslmode"] == "require"


def test_settings_normalize_plain_postgresql_connection_url() -> None:
    settings = Settings(
        database_url="postgresql://user:pass@db.example/neondb",
        jwt_secret="test-only-signing-secret-not-for-production-123456",
    )

    assert make_url(settings.database_url).drivername == "postgresql+psycopg"
