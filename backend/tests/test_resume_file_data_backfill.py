import hashlib
import inspect
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.base import Base
from app.models import Resume, User
from app.services.resumes import backfill_resume_file_data_from_local_files


@pytest.fixture
def backfill_db(tmp_path: Path):
    database_url = "sqlite+pysqlite:///:memory:"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    db = session_factory()
    user = User(
        full_name="Backfill Test",
        email="backfill@example.com",
        hashed_password="test-hash",
    )
    db.add(user)
    db.commit()
    settings = SimpleNamespace(
        database_url=database_url,
        environment="development",
        resume_upload_dir=tmp_path / "resume-uploads",
    )
    settings.resume_upload_dir.mkdir()
    try:
        yield db, settings, user
    finally:
        db.rollback()
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def add_resume(
    db: Session,
    user: User,
    *,
    file_path: str,
    file_size_bytes: int | None,
    file_data: bytes | None = None,
) -> Resume:
    resume = Resume(
        user_id=user.id,
        file_name=f"{file_path}.pdf",
        file_path=file_path,
        file_data=file_data,
        file_size_bytes=file_size_bytes,
        version_group_id=f"group-{file_path}",
        version_number=1,
        is_primary=False,
    )
    db.add(resume)
    db.commit()
    return resume


def test_dry_run_defaults_true_and_limit_counts_processed_records(backfill_db):
    db, settings, user = backfill_db
    content = b"source resume bytes"
    resume = add_resume(
        db,
        user,
        file_path="first.pdf",
        file_size_bytes=len(content),
    )
    add_resume(
        db,
        user,
        file_path="second.pdf",
        file_size_bytes=1,
    )
    (settings.resume_upload_dir / "first.pdf").write_bytes(content)
    (settings.resume_upload_dir / "second.pdf").write_bytes(b"x")

    assert inspect.signature(
        backfill_resume_file_data_from_local_files
    ).parameters["dry_run"].default is True
    assert inspect.signature(
        backfill_resume_file_data_from_local_files
    ).parameters["allow_production"].default is False

    report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        limit=1,
    )

    db.expire_all()
    assert report["processed"] == 1
    assert report["would_update"] == 1
    assert report["source_sha256"]["first.pdf"] == hashlib.sha256(
        content
    ).hexdigest()
    assert report["checksum_unavailable_keys"] == ["first.pdf"]
    assert db.get(Resume, resume.id).file_data is None


def test_production_guard_uses_bound_database_target_without_connecting(tmp_path):
    production_url = (
        "postgresql+psycopg://prod-resume-db.example/neondb?sslmode=require"
    )
    bound_engine = SimpleNamespace(url=make_url(production_url))
    fake_db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(engine=bound_engine),
        in_transaction=lambda: False,
        new=(),
        dirty=(),
        deleted=(),
        scalars=Mock(
            side_effect=AssertionError(
                "The production guard must run before querying."
            )
        ),
    )
    settings = SimpleNamespace(
        database_url=production_url,
        environment="development",
        resume_upload_dir=tmp_path,
    )

    with pytest.raises(ValueError, match="allow_production=True"):
        backfill_resume_file_data_from_local_files(
            cast(Session, fake_db),
            cast(Settings, settings),
        )


def test_backfill_rejects_session_target_different_from_settings(tmp_path):
    fake_db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(
            engine=SimpleNamespace(
                url=make_url("postgresql+psycopg://user:pass@other.example/db")
            )
        ),
        scalars=Mock(
            side_effect=AssertionError(
                "A mismatched database target must be rejected before querying."
            )
        ),
    )
    settings = SimpleNamespace(
        database_url="postgresql+psycopg://user:pass@configured.example/db",
        environment="development",
        resume_upload_dir=tmp_path,
    )

    with pytest.raises(ValueError, match="does not match"):
        backfill_resume_file_data_from_local_files(
            cast(Session, fake_db),
            cast(Settings, settings),
        )


def test_missing_local_file_is_reported_without_database_changes(backfill_db):
    db, settings, user = backfill_db
    resume = add_resume(
        db,
        user,
        file_path="missing.pdf",
        file_size_bytes=20,
    )

    report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
    )

    db.expire_all()
    assert report["missing"] == 1
    assert report["missing_keys"] == ["missing.pdf"]
    assert report["failed"] == 1
    assert db.get(Resume, resume.id).file_data is None
    assert db.get(Resume, resume.id).file_path == "missing.pdf"


def test_size_mismatch_aborts_and_preserves_local_original(backfill_db):
    db, settings, user = backfill_db
    content = b"source bytes"
    resume = add_resume(
        db,
        user,
        file_path="size-mismatch.pdf",
        file_size_bytes=len(content) - 1,
    )
    source = settings.resume_upload_dir / resume.file_path
    source.write_bytes(content)

    report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
    )

    db.expire_all()
    stored = db.get(Resume, resume.id)
    assert report["failed_keys"][0]["reason"] == "size_mismatch"
    assert report["failed_keys"][0]["source_sha256"] == hashlib.sha256(
        content
    ).hexdigest()
    assert stored.file_data is None
    assert stored.file_path == resume.file_path
    assert source.read_bytes() == content


def test_database_readback_checksum_mismatch_rolls_back(backfill_db):
    db, settings, user = backfill_db
    content = b"source bytes requiring verification"
    resume = add_resume(
        db,
        user,
        file_path="readback-mismatch.pdf",
        file_size_bytes=len(content),
    )
    source = settings.resume_upload_dir / resume.file_path
    source.write_bytes(content)
    db.execute(
        text(
            "CREATE TRIGGER corrupt_resume_file_data "
            "AFTER UPDATE OF file_data ON resumes "
            "WHEN NEW.id = " + str(resume.id) + " "
            "BEGIN UPDATE resumes "
            "SET file_data = zeroblob(length(NEW.file_data)) "
            "WHERE id = NEW.id; END"
        )
    )
    db.commit()

    report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
    )

    db.expire_all()
    stored = db.get(Resume, resume.id)
    assert report["failed_keys"][0]["reason"] == "database_readback_mismatch"
    assert report["updated"] == 0
    assert report["rolled_back_keys"] == [resume.file_path]
    assert stored.file_data is None
    assert stored.file_size_bytes == len(content)
    assert stored.file_path == resume.file_path
    assert source.read_bytes() == content


def test_later_validation_failure_rolls_back_prior_staged_rows(backfill_db):
    db, settings, user = backfill_db
    first_content = b"valid first file"
    first = add_resume(
        db,
        user,
        file_path="first-valid.pdf",
        file_size_bytes=len(first_content),
    )
    second_content = b"invalid size"
    second = add_resume(
        db,
        user,
        file_path="second-invalid.pdf",
        file_size_bytes=len(second_content) + 1,
    )
    first_source = settings.resume_upload_dir / first.file_path
    second_source = settings.resume_upload_dir / second.file_path
    first_source.write_bytes(first_content)
    second_source.write_bytes(second_content)

    report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
    )

    db.expire_all()
    assert report["failed_keys"][0]["reason"] == "size_mismatch"
    assert report["updated"] == 0
    assert report["rolled_back_keys"] == [first.file_path]
    assert db.get(Resume, first.id).file_data is None
    assert db.get(Resume, second.id).file_data is None
    assert first_source.read_bytes() == first_content
    assert second_source.read_bytes() == second_content


def test_backfill_is_idempotent_and_preserves_original_file_and_path(backfill_db):
    db, settings, user = backfill_db
    content = b"idempotent source"
    resume = add_resume(
        db,
        user,
        file_path="idempotent.pdf",
        file_size_bytes=len(content),
    )
    source = settings.resume_upload_dir / resume.file_path
    source.write_bytes(content)
    original_path = resume.file_path

    first_report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
    )
    second_report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
    )

    db.expire_all()
    stored = db.get(Resume, resume.id)
    assert first_report["updated"] == 1
    assert second_report["updated"] == 0
    assert second_report["skipped"] == 1
    assert stored.file_data == content
    assert stored.file_path == original_path
    assert source.read_bytes() == content


def test_existing_file_data_is_never_overwritten(backfill_db):
    db, settings, user = backfill_db
    existing_data = b"already stored bytes"
    local_data = b"different local bytes"
    resume = add_resume(
        db,
        user,
        file_path="already-migrated.pdf",
        file_size_bytes=len(existing_data),
        file_data=existing_data,
    )
    source = settings.resume_upload_dir / resume.file_path
    source.write_bytes(local_data)

    report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
    )

    db.expire_all()
    stored = db.get(Resume, resume.id)
    assert report["skipped"] == 1
    assert report["updated"] == 0
    assert stored.file_data == existing_data
    assert stored.file_path == resume.file_path
    assert source.read_bytes() == local_data


def test_trusted_manifest_mismatch_is_reported_without_writing(backfill_db):
    db, settings, user = backfill_db
    content = b"manifest mismatch source"
    resume = add_resume(
        db,
        user,
        file_path="manifest-mismatch.pdf",
        file_size_bytes=len(content),
    )
    source = settings.resume_upload_dir / resume.file_path
    source.write_bytes(content)

    report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
        checksum_manifest={resume.file_path: "0" * 64},
    )

    db.expire_all()
    assert report["failed_keys"][0]["reason"] == "trusted_checksum_mismatch"
    assert report["failed_keys"][0]["key"] == resume.file_path
    assert db.get(Resume, resume.id).file_data is None
    assert source.read_bytes() == content


def test_commit_exception_marks_staged_keys_outcome_unknown(
    backfill_db,
    monkeypatch,
    caplog,
):
    db, settings, user = backfill_db
    content = b"commit outcome test"
    resume = add_resume(
        db,
        user,
        file_path="commit-exception.pdf",
        file_size_bytes=len(content),
    )
    source = settings.resume_upload_dir / resume.file_path
    source.write_bytes(content)

    def fail_commit():
        raise RuntimeError("credential-value-must-not-be-logged")

    monkeypatch.setattr(db, "commit", fail_commit)
    report = backfill_resume_file_data_from_local_files(
        db,
        settings,
        dry_run=False,
    )

    assert report["commit_outcome_unknown"] is True
    assert report["outcome_unknown_keys"] == [resume.file_path]
    assert report["rolled_back_keys"] == []
    assert report["rollback_failed"] is False
    assert "credential-value-must-not-be-logged" not in caplog.text
    db.expire_all()
    assert db.get(Resume, resume.id).file_data is None
    assert source.read_bytes() == content


def test_rollback_exception_does_not_claim_staged_keys_were_rolled_back(
    backfill_db,
    monkeypatch,
    caplog,
):
    db, settings, user = backfill_db
    content = b"rollback outcome test"
    resume = add_resume(
        db,
        user,
        file_path="rollback-exception.pdf",
        file_size_bytes=len(content),
    )
    source = settings.resume_upload_dir / resume.file_path
    source.write_bytes(content)

    def fail_rollback():
        raise RuntimeError("rollback-detail-must-not-be-logged")

    with monkeypatch.context() as patch:
        patch.setattr(
            db,
            "refresh",
            Mock(
                side_effect=RuntimeError(
                    "database-detail-must-not-be-logged"
                )
            ),
        )
        patch.setattr(db, "rollback", fail_rollback)
        report = backfill_resume_file_data_from_local_files(
            db,
            settings,
            dry_run=False,
        )

    assert report["commit_outcome_unknown"] is False
    assert report["rollback_failed"] is True
    assert report["outcome_unknown_keys"] == [resume.file_path]
    assert report["rolled_back_keys"] == []
    assert "database-detail-must-not-be-logged" not in caplog.text
    assert "rollback-detail-must-not-be-logged" not in caplog.text
    db.rollback()
    db.expire_all()
    assert db.get(Resume, resume.id).file_data is None
    assert source.read_bytes() == content
