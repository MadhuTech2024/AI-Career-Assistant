
import hashlib
import logging
from pathlib import Path
from typing import Iterable

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger(__name__)


class StorageError(Exception):
    """Raised when resume storage operations fail."""


class StorageFileNotFound(StorageError):
    """Raised when a stored resume cannot be found."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _iter_local_resume_keys(settings, db=None, resume_keys: Iterable[str] | None = None):
    if resume_keys is not None:
        return [str(key) for key in resume_keys]

    root = Path(getattr(settings, "resume_upload_dir", "uploads")).resolve()
    if not root.exists():
        return []

    keys = []
    for path in sorted(root.iterdir()):
        if path.is_file() and path.name not in {".", ".."}:
            try:
                _validate_storage_key(path.name)
            except StorageFileNotFound:
                continue
            keys.append(path.name)

    if db is None:
        return keys

    try:
        from app.models import Resume
        from sqlalchemy import select

        resumes = db.scalars(select(Resume)).all()
        keys = [resume.file_path for resume in resumes if getattr(resume, "file_path", None)]
    except Exception:
        return keys

    unique_keys = []
    seen = set()
    for key in keys:
        safe_key = str(key)
        if safe_key not in seen:
            seen.add(safe_key)
            unique_keys.append(safe_key)
    return unique_keys


def _read_r2_object(client, bucket_name: str, key: str) -> bytes:
    response = client.get_object(Bucket=bucket_name, Key=key)
    body = response["Body"]
    try:
        return body.read()
    finally:
        body.close()


def _head_r2_object(client, bucket_name: str, key: str):
    return client.head_object(Bucket=bucket_name, Key=key)


def _has_r2_object(client, bucket_name: str, key: str) -> bool:
    try:
        _head_r2_object(client, bucket_name, key)
        return True
    except ClientError as exc:
        if _is_missing_object_error(exc):
            return False
        raise


def _verify_uploaded_object(client, bucket_name: str, key: str, expected_bytes: bytes) -> bool:
    try:
        remote_bytes = _read_r2_object(client, bucket_name, key)
    except ClientError as exc:
        if _is_missing_object_error(exc):
            return False
        raise

    return (
        len(remote_bytes) == len(expected_bytes)
        and _sha256_bytes(remote_bytes) == _sha256_bytes(expected_bytes)
    )


def is_r2_configured(settings) -> bool:
    values = (
        getattr(settings, "r2_account_id", None),
        getattr(settings, "r2_access_key_id", None),
        getattr(settings, "r2_secret_access_key", None),
        getattr(settings, "r2_bucket_name", None),
    )

    def has_value(value):
        if value is None:
            return False
        if hasattr(value, "get_secret_value"):
            value = value.get_secret_value()
        return bool(str(value).strip())

    return all(has_value(value) for value in values)


def _validate_storage_key(key: str) -> None:
    if (
        not key
        or key in {".", ".."}
        or "/" in key
        or "\\" in key
        or Path(key).name != key
    ):
        raise StorageFileNotFound("Stored resume is unavailable.")


def _local_path(settings, key: str) -> Path:
    _validate_storage_key(key)

    root = Path(settings.resume_upload_dir).resolve()
    path = (root / key).resolve()

    if path.parent != root or path.name != key:
        raise StorageFileNotFound("Stored resume is unavailable.")

    return path


def _secret_value(value) -> str:
    if hasattr(value, "get_secret_value"):
        return value.get_secret_value()
    return str(value)


def _get_r2_client(settings):
    account_id = settings.r2_account_id.strip()

    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        region_name="auto",
        aws_access_key_id=_secret_value(settings.r2_access_key_id),
        aws_secret_access_key=_secret_value(settings.r2_secret_access_key),
        config=Config(signature_version="s3v4"),
    )


def _is_missing_object_error(exc: ClientError) -> bool:
    response = exc.response
    error = response.get("Error", {})
    metadata = response.get("ResponseMetadata", {})

    code = str(error.get("Code", ""))
    status = metadata.get("HTTPStatusCode")

    return code in {"404", "NoSuchKey", "NotFound", "NoSuchObject"} or status == 404


def upload_resume_file(settings, key: str, data: bytes) -> None:
    _validate_storage_key(key)

    if not is_r2_configured(settings):
        try:
            path = _local_path(settings, key)
            path.parent.mkdir(parents=True, exist_ok=True)

            with path.open("xb") as file:
                file.write(data)

            return
        except OSError as exc:
            logger.error("Local resume storage upload failed: %s", type(exc).__name__)
            raise StorageError("Resume storage is unavailable.") from exc

    try:
        client = _get_r2_client(settings)
        client.put_object(
            Bucket=settings.r2_bucket_name.strip(),
            Key=key,
            Body=data,
            ContentType="application/pdf",
        )
    except (BotoCoreError, ClientError) as exc:
        logger.error("R2 resume upload failed: %s", type(exc).__name__)
        raise StorageError("Resume storage is unavailable.") from exc


def read_resume_file(settings, key: str) -> bytes:
    _validate_storage_key(key)

    if not is_r2_configured(settings):
        try:
            path = _local_path(settings, key)
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise StorageFileNotFound(
                "Stored resume is unavailable."
            ) from exc
        except OSError as exc:
            logger.error("Local resume storage read failed: %s", type(exc).__name__)
            raise StorageError("Resume storage is unavailable.") from exc

    try:
        client = _get_r2_client(settings)
        response = client.get_object(
            Bucket=settings.r2_bucket_name.strip(),
            Key=key,
        )

        body = response["Body"]
        try:
            return body.read()
        finally:
            body.close()

    except ClientError as exc:
        if _is_missing_object_error(exc):
            raise StorageFileNotFound(
                "Stored resume is unavailable."
            ) from exc

        logger.error("R2 resume read failed: %s", type(exc).__name__)
        raise StorageError("Resume storage is unavailable.") from exc

    except BotoCoreError as exc:
        logger.error("R2 resume read failed: %s", type(exc).__name__)
        raise StorageError("Resume storage is unavailable.") from exc


def delete_resume_file(settings, key: str) -> None:
    _validate_storage_key(key)

    if not is_r2_configured(settings):
        try:
            path = _local_path(settings, key)
            path.unlink(missing_ok=True)
            return
        except OSError as exc:
            logger.error("Local resume cleanup failed: %s", type(exc).__name__)
            raise StorageError("Resume cleanup failed.") from exc

    try:
        client = _get_r2_client(settings)
        client.delete_object(
            Bucket=settings.r2_bucket_name.strip(),
            Key=key,
        )
    except (BotoCoreError, ClientError) as exc:
        logger.error("R2 resume cleanup failed: %s", type(exc).__name__)
        raise StorageError("Resume cleanup failed.") from exc


def migrate_local_resume_files_to_r2(
    settings,
    db=None,
    resume_keys: Iterable[str] | None = None,
    *,
    allow_production: bool = False,
) -> dict:
    """Upload local resume files to configured Cloudflare R2 storage safely.

    The existing database file paths are preserved. Local originals are never
    deleted. If an R2 object already exists with the same content, it is treated
    as already migrated and skipped. If an object already exists with different
    content, the migration aborts for that key without overwriting it.
    """
    if not is_r2_configured(settings):
        raise StorageError(
            "Cloudflare R2 storage must be configured before migrating local files."
        )

    environment = str(getattr(settings, "environment", "development")).lower()
    if environment == "production" and not allow_production:
        raise StorageError(
            "Production Cloudflare R2 migration requires explicit approval."
        )

    bucket_name = str(getattr(settings, "r2_bucket_name", "")).strip()
    client = _get_r2_client(settings)
    keys = _iter_local_resume_keys(settings, db=db, resume_keys=resume_keys)

    report = {
        "success": 0,
        "failure": 0,
        "missing_file": 0,
        "checksum_mismatch": 0,
        "skipped_existing": 0,
        "total": 0,
        "updated": [],
        "failed": [],
        "missing": [],
        "checksum_mismatches": [],
    }

    for key in keys:
        report["total"] += 1
        _validate_storage_key(key)

        local_path = _local_path(settings, key)
        if not local_path.exists():
            report["missing_file"] += 1
            report["missing"].append(key)
            continue

        try:
            local_bytes = local_path.read_bytes()
        except OSError as exc:
            logger.error("Resume migration failed to read local file for %s: %s", key, exc)
            report["failure"] += 1
            report["failed"].append({"key": key, "reason": "read_error"})
            continue

        local_sha256 = _sha256_bytes(local_bytes)

        try:
            if _has_r2_object(client, bucket_name, key):
                remote_bytes = _read_r2_object(client, bucket_name, key)
                remote_size = len(remote_bytes)
                remote_sha256 = _sha256_bytes(remote_bytes)

                if remote_size == len(local_bytes) and remote_sha256 == local_sha256:
                    report["skipped_existing"] += 1
                    report["updated"].append({"key": key, "status": "already_present"})
                    continue

                report["failure"] += 1
                report["failed"].append(
                    {
                        "key": key,
                        "reason": "existing_r2_object_mismatch",
                        "local_sha256": local_sha256,
                        "remote_sha256": remote_sha256,
                    }
                )
                continue

            client.put_object(
                Bucket=bucket_name,
                Key=key,
                Body=local_bytes,
                ContentType="application/pdf",
            )
        except (BotoCoreError, ClientError) as exc:
            logger.error("R2 resume migration failed for %s: %s", key, type(exc).__name__)
            report["failure"] += 1
            report["failed"].append({"key": key, "reason": "upload_error"})
            continue

        try:
            verified = _verify_uploaded_object(client, bucket_name, key, local_bytes)
        except (BotoCoreError, ClientError) as exc:
            logger.error("R2 resume migration verification failed for %s: %s", key, type(exc).__name__)
            report["failure"] += 1
            report["failed"].append({"key": key, "reason": "verification_error"})
            continue

        if not verified:
            report["checksum_mismatch"] += 1
            report["checksum_mismatches"].append(key)
            continue

        report["success"] += 1
        report["updated"].append({"key": key, "status": "uploaded"})

    report["missing-file"] = report["missing_file"]
    report["checksum-mismatch"] = report["checksum_mismatch"]
    return report


def migrate_resume_files_to_r2(
    settings,
    db=None,
    resume_keys: Iterable[str] | None = None,
    *,
    allow_production: bool = False,
) -> dict:
    return migrate_local_resume_files_to_r2(
        settings,
        db=db,
        resume_keys=resume_keys,
        allow_production=allow_production,
    )


def safe_migrate_local_resumes_to_r2(
    settings,
    db=None,
    resume_keys: Iterable[str] | None = None,
    *,
    allow_production: bool = False,
) -> dict:
    return migrate_local_resume_files_to_r2(
        settings,
        db=db,
        resume_keys=resume_keys,
        allow_production=allow_production,
    )
