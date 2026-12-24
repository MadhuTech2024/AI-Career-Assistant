
from io import BytesIO
from types import SimpleNamespace

import pytest
from botocore.exceptions import BotoCoreError, ClientError

from app.services import file_storage


@pytest.fixture
def local_settings(tmp_path):
    return SimpleNamespace(
        resume_upload_dir=tmp_path / "resume-uploads",
        r2_account_id=None,
        r2_access_key_id=None,
        r2_secret_access_key=None,
        r2_bucket_name=None,
    )


@pytest.fixture
def r2_settings():
    return SimpleNamespace(
        resume_upload_dir="unused-local-directory",
        r2_account_id="test-account-id",
        r2_access_key_id="test-access-key",
        r2_secret_access_key="test-secret-key",
        r2_bucket_name="test-resume-bucket",
    )


def make_client_error(code: str, status: int, operation: str):
    return ClientError(
        {
            "Error": {"Code": code, "Message": "Test provider error"},
            "ResponseMetadata": {"HTTPStatusCode": status},
        },
        operation,
    )


def test_r2_is_not_configured_when_settings_are_empty(local_settings):
    assert file_storage.is_r2_configured(local_settings) is False


def test_r2_requires_all_configuration_values(local_settings):
    local_settings.r2_account_id = "test-account-id"

    assert file_storage.is_r2_configured(local_settings) is False


def test_local_storage_upload_read_and_delete(local_settings):
    key = "test-resume.pdf"
    content = b"%PDF-1.7 test resume content"

    file_storage.upload_resume_file(local_settings, key, content)

    stored_path = local_settings.resume_upload_dir / key
    assert stored_path.exists()
    assert file_storage.read_resume_file(local_settings, key) == content

    file_storage.delete_resume_file(local_settings, key)

    assert not stored_path.exists()


def test_local_storage_missing_file_raises_not_found(local_settings):
    with pytest.raises(file_storage.StorageFileNotFound):
        file_storage.read_resume_file(local_settings, "missing.pdf")


def test_local_storage_duplicate_upload_raises_storage_error(local_settings):
    key = "duplicate.pdf"
    file_storage.upload_resume_file(local_settings, key, b"first upload")

    with pytest.raises(file_storage.StorageError):
        file_storage.upload_resume_file(local_settings, key, b"second upload")


@pytest.mark.parametrize(
    "key",
    [
        "",
        ".",
        "..",
        "../outside.pdf",
        "folder/resume.pdf",
        r"folder\resume.pdf",
    ],
)
def test_invalid_storage_keys_are_rejected(local_settings, key):
    with pytest.raises(file_storage.StorageFileNotFound):
        file_storage.upload_resume_file(local_settings, key, b"content")


def test_r2_upload_uses_expected_bucket_key_and_content_type(
    r2_settings, monkeypatch
):
    class FakeS3Client:
        def __init__(self):
            self.arguments = None

        def put_object(self, **kwargs):
            self.arguments = kwargs

    client = FakeS3Client()
    monkeypatch.setattr(
        file_storage, "_get_r2_client", lambda settings: client
    )

    content = b"%PDF-1.7 r2 test content"
    file_storage.upload_resume_file(r2_settings, "resume.pdf", content)

    assert client.arguments == {
        "Bucket": "test-resume-bucket",
        "Key": "resume.pdf",
        "Body": content,
        "ContentType": "application/pdf",
    }


def test_r2_download_returns_bytes_and_closes_response_body(
    r2_settings, monkeypatch
):
    class FakeS3Client:
        def __init__(self):
            self.body = BytesIO(b"%PDF-1.7 downloaded resume")
            self.arguments = None

        def get_object(self, **kwargs):
            self.arguments = kwargs
            return {"Body": self.body}

    client = FakeS3Client()
    monkeypatch.setattr(
        file_storage, "_get_r2_client", lambda settings: client
    )

    result = file_storage.read_resume_file(r2_settings, "resume.pdf")

    assert result == b"%PDF-1.7 downloaded resume"
    assert client.arguments == {
        "Bucket": "test-resume-bucket",
        "Key": "resume.pdf",
    }
    assert client.body.closed


def test_r2_missing_object_raises_file_not_found(r2_settings, monkeypatch):
    class FakeS3Client:
        def get_object(self, **kwargs):
            raise make_client_error("NoSuchKey", 404, "GetObject")

    monkeypatch.setattr(
        file_storage, "_get_r2_client", lambda settings: FakeS3Client()
    )

    with pytest.raises(file_storage.StorageFileNotFound):
        file_storage.read_resume_file(r2_settings, "missing.pdf")


def test_r2_access_denied_raises_storage_error(r2_settings, monkeypatch):
    class FakeS3Client:
        def get_object(self, **kwargs):
            raise make_client_error("AccessDenied", 403, "GetObject")

    monkeypatch.setattr(
        file_storage, "_get_r2_client", lambda settings: FakeS3Client()
    )

    with pytest.raises(file_storage.StorageError):
        file_storage.read_resume_file(r2_settings, "resume.pdf")


def test_r2_upload_provider_error_raises_storage_error(
    r2_settings, monkeypatch
):
    class FakeS3Client:
        def put_object(self, **kwargs):
            raise make_client_error("AccessDenied", 403, "PutObject")

    monkeypatch.setattr(
        file_storage, "_get_r2_client", lambda settings: FakeS3Client()
    )

    with pytest.raises(file_storage.StorageError):
        file_storage.upload_resume_file(r2_settings, "resume.pdf", b"content")


def test_r2_connection_error_raises_storage_error(r2_settings, monkeypatch):
    def raise_connection_error(settings):
        raise BotoCoreError()

    monkeypatch.setattr(
        file_storage, "_get_r2_client", raise_connection_error
    )

    with pytest.raises(file_storage.StorageError):
        file_storage.read_resume_file(r2_settings, "resume.pdf")


def test_r2_delete_uses_expected_bucket_and_key(r2_settings, monkeypatch):
    class FakeS3Client:
        def __init__(self):
            self.arguments = None

        def delete_object(self, **kwargs):
            self.arguments = kwargs

    client = FakeS3Client()
    monkeypatch.setattr(
        file_storage, "_get_r2_client", lambda settings: client
    )

    file_storage.delete_resume_file(r2_settings, "resume.pdf")

    assert client.arguments == {
        "Bucket": "test-resume-bucket",
        "Key": "resume.pdf",
    }


def test_r2_delete_provider_error_raises_storage_error(
    r2_settings, monkeypatch
):
    class FakeS3Client:
        def delete_object(self, **kwargs):
            raise make_client_error("AccessDenied", 403, "DeleteObject")

    monkeypatch.setattr(
        file_storage, "_get_r2_client", lambda settings: FakeS3Client()
    )

    with pytest.raises(file_storage.StorageError):
        file_storage.delete_resume_file(r2_settings, "resume.pdf")


def test_migrate_local_resume_files_to_r2_uploads_and_verifies(
    tmp_path, monkeypatch
):
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "resume-uploads",
        environment="development",
        r2_account_id="test-account",
        r2_access_key_id="test-access-key",
        r2_secret_access_key="test-secret-key",
        r2_bucket_name="test-bucket",
    )
    (settings.resume_upload_dir).mkdir()
    local_key = "resume.pdf"
    content = b"%PDF-1.7 migrated resume"
    (settings.resume_upload_dir / local_key).write_bytes(content)

    class FakeS3Client:
        def __init__(self):
            self.objects = {}

        def head_object(self, **kwargs):
            key = kwargs["Key"]
            if key not in self.objects:
                raise make_client_error("NoSuchKey", 404, "HeadObject")
            return {"ResponseMetadata": {"HTTPStatusCode": 200}}

        def get_object(self, **kwargs):
            return {"Body": BytesIO(self.objects[kwargs["Key"]])}

        def put_object(self, **kwargs):
            self.objects[kwargs["Key"]] = kwargs["Body"]

    client = FakeS3Client()
    monkeypatch.setattr(file_storage, "_get_r2_client", lambda settings: client)

    report = file_storage.migrate_local_resume_files_to_r2(
        settings,
        resume_keys=[local_key],
    )

    assert report["success"] == 1
    assert report["failure"] == 0
    assert report["missing_file"] == 0
    assert report["checksum_mismatch"] == 0
    assert client.objects[local_key] == content


def test_migrate_local_resume_files_to_r2_skips_matching_existing_object(
    tmp_path, monkeypatch
):
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "resume-uploads",
        environment="development",
        r2_account_id="test-account",
        r2_access_key_id="test-access-key",
        r2_secret_access_key="test-secret-key",
        r2_bucket_name="test-bucket",
    )
    (settings.resume_upload_dir).mkdir()
    local_key = "resume.pdf"
    content = b"%PDF-1.7 already migrated"
    (settings.resume_upload_dir / local_key).write_bytes(content)

    class FakeS3Client:
        def __init__(self):
            self.objects = {local_key: content}

        def head_object(self, **kwargs):
            return {"ResponseMetadata": {"HTTPStatusCode": 200}}

        def get_object(self, **kwargs):
            return {"Body": BytesIO(self.objects[kwargs["Key"]])}

        def put_object(self, **kwargs):
            self.objects[kwargs["Key"]] = kwargs["Body"]

    client = FakeS3Client()
    monkeypatch.setattr(file_storage, "_get_r2_client", lambda settings: client)

    report = file_storage.migrate_local_resume_files_to_r2(
        settings,
        resume_keys=[local_key],
    )

    assert report["skipped_existing"] == 1
    assert report["success"] == 0
    assert report["failure"] == 0


def test_migrate_local_resume_files_to_r2_detects_missing_files(
    tmp_path, monkeypatch
):
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "resume-uploads",
        environment="development",
        r2_account_id="test-account",
        r2_access_key_id="test-access-key",
        r2_secret_access_key="test-secret-key",
        r2_bucket_name="test-bucket",
    )
    (settings.resume_upload_dir).mkdir()

    class FakeS3Client:
        def head_object(self, **kwargs):
            raise make_client_error("NoSuchKey", 404, "HeadObject")

    monkeypatch.setattr(file_storage, "_get_r2_client", lambda settings: FakeS3Client())

    report = file_storage.migrate_local_resume_files_to_r2(
        settings,
        resume_keys=["missing.pdf"],
    )

    assert report["missing_file"] == 1
    assert report["missing-file"] == 1
    assert report["success"] == 0


def test_migrate_local_resume_files_to_r2_detects_checksum_mismatches(
    tmp_path, monkeypatch
):
    settings = SimpleNamespace(
        resume_upload_dir=tmp_path / "resume-uploads",
        environment="development",
        r2_account_id="test-account",
        r2_access_key_id="test-access-key",
        r2_secret_access_key="test-secret-key",
        r2_bucket_name="test-bucket",
    )
    (settings.resume_upload_dir).mkdir()
    local_key = "resume.pdf"
    content = b"%PDF-1.7 checksum trap"
    (settings.resume_upload_dir / local_key).write_bytes(content)

    class FakeS3Client:
        def __init__(self):
            self.objects = {}

        def head_object(self, **kwargs):
            if kwargs["Key"] not in self.objects:
                raise make_client_error("NoSuchKey", 404, "HeadObject")
            return {"ResponseMetadata": {"HTTPStatusCode": 200}}

        def get_object(self, **kwargs):
            key = kwargs["Key"]
            if key not in self.objects:
                raise make_client_error("NoSuchKey", 404, "GetObject")
            return {"Body": BytesIO(self.objects[key])}

        def put_object(self, **kwargs):
            self.objects[kwargs["Key"]] = b"%PDF-1.7 corrupt upload"

    client = FakeS3Client()
    monkeypatch.setattr(file_storage, "_get_r2_client", lambda settings: client)

    report = file_storage.migrate_local_resume_files_to_r2(
        settings,
        resume_keys=[local_key],
    )

    assert report["checksum_mismatch"] == 1
    assert report["success"] == 0
    assert report["checksum-mismatch"] == 1
