"""Collision-free private GCS storage, tenant isolation, QA gating, and exact Content-Disposition."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from documents_service.ingestion import compute_sha256
from documents_service.models import DocumentQAReport, StoredArtifact

# Safe identifier pattern for tenant_id, job_id, version_id (no path traversal or slashes)
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
# Strict immutable base-CV filename allowlist pattern: CV_<NameParts>_<YYYY>_(PT|EN).pdf
# Rejects any trailing company, role, date, UUID, or version suffix even as a configured value.
_OFFICIAL_BASE_FILENAME_RE = re.compile(r"^CV_[A-Za-z]+(?:_[A-Za-z]+)+_\d{4}_(PT|EN)\.pdf$")
# Maximum signed URL lifetime (15 minutes per security policy)
MAX_SIGNED_URL_TTL_SECONDS = 900


class InvalidFilenameError(ValueError):
    """Raised when an external download filename violates the exact official filename invariant."""


class InvalidStoragePathError(ValueError):
    """Raised when a storage path segment is invalid or attempts path traversal."""


class ArtifactAlreadyExistsError(FileExistsError):
    """Raised when attempting to overwrite an immutable stored resume artifact."""


class QAGateFailedError(RuntimeError):
    """Raised when attempting to persist or sign a CV that has not passed both Text and Visual QA."""


class TenantAccessError(PermissionError):
    """Raised on cross-tenant read or signed-URL generation attempts."""


def _validate_segment(name: str, value: str) -> str:
    if not value or ".." in value or "/" in value or "\\" in value:
        raise InvalidStoragePathError(f"Invalid {name} segment: {value!r}")
    if not _SAFE_SEGMENT_RE.match(value):
        raise InvalidStoragePathError(
            f"Invalid {name} segment {value!r}: must match {_SAFE_SEGMENT_RE.pattern}"
        )
    return value


def _assert_tenant_prefix(object_path: str, tenant_id: str) -> None:
    t_id = _validate_segment("tenant_id", tenant_id)
    expected_prefix = f"tenants/{t_id}/"
    if not object_path.startswith(expected_prefix):
        raise TenantAccessError(
            f"Cross-tenant access denied: object_path {object_path!r} is outside {expected_prefix!r}."
        )


def _assert_qa_passed(qa_report: DocumentQAReport) -> None:
    if not (qa_report.passed and qa_report.text_qa.passed and qa_report.visual_qa.passed):
        raise QAGateFailedError(
            "Cannot persist resume artifact: both Text QA and Visual/Layout QA must pass."
        )


def validate_official_filename(
    filename: str,
    configured_official_filename: str,
) -> str:
    """Enforce that the external download filename matches the immutable base-CV official filename.

    Strictly rejects any company, role, date, UUID, or version suffix, path separators,
    and non-ASCII/Unicode lookalikes — both on the requested filename AND on the configured value.
    """
    if not configured_official_filename or not _OFFICIAL_BASE_FILENAME_RE.match(
        configured_official_filename
    ):
        raise InvalidFilenameError(
            f"Configured official filename violates base-CV allowlist pattern "
            f"(CV_<Name>_<YYYY>_{{PT|EN}}.pdf): {configured_official_filename!r}"
        )

    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        raise InvalidFilenameError(f"Unsafe filename rejected: {filename!r}")
    if not _OFFICIAL_BASE_FILENAME_RE.match(filename):
        raise InvalidFilenameError(
            f"Filename violates strict ASCII official base-CV allowlist: {filename!r}"
        )
    if filename != configured_official_filename:
        raise InvalidFilenameError(
            f"Download filename {filename!r} violates exact official filename invariant "
            f"(expected {configured_official_filename!r}; no company/role/version suffixes allowed)."
        )
    return filename


def build_resume_object_path(
    *,
    tenant_id: str,
    job_id: str,
    version_id: str,
    official_filename: str,
    configured_official_filename: str,
) -> str:
    """Build collision-free private GCS object key:
    tenants/{tenant_id}/jobs/{job_id}/resumes/{version_id}/{official_filename}
    """
    t_id = _validate_segment("tenant_id", tenant_id)
    j_id = _validate_segment("job_id", job_id)
    v_id = _validate_segment("version_id", version_id)
    fname = validate_official_filename(official_filename, configured_official_filename)
    return f"tenants/{t_id}/jobs/{j_id}/resumes/{v_id}/{fname}"


def build_content_disposition(
    official_filename: str,
    configured_official_filename: str,
) -> str:
    """Build RFC 6266 Content-Disposition header enforcing the exact official filename."""
    fname = validate_official_filename(official_filename, configured_official_filename)
    encoded = quote(fname, safe="")
    return f"attachment; filename=\"{fname}\"; filename*=UTF-8''{encoded}"


class StorageAdapter(Protocol):
    """Protocol for private, immutable, tenant-isolated CV artifact storage."""

    def save_resume(
        self,
        *,
        tenant_id: str,
        job_id: str,
        version_id: str,
        official_filename: str,
        configured_official_filename: str,
        pdf_bytes: bytes,
        qa_report: DocumentQAReport,
    ) -> StoredArtifact:
        """Store a QA-passed CV PDF immutably without overwriting existing versions."""

    def get_bytes(self, object_path: str, *, tenant_id: str) -> bytes:
        """Retrieve raw PDF bytes after enforcing tenant prefix ownership."""

    def generate_download_url(
        self,
        artifact: StoredArtifact,
        *,
        tenant_id: str,
        expiration_seconds: int = MAX_SIGNED_URL_TTL_SECONDS,
    ) -> str:
        """Generate a short-lived private download URL after verifying tenant ownership and QA."""


class InMemoryStorageAdapter:
    """In-memory immutable storage adapter for deterministic unit tests."""

    def __init__(self, bucket_name: str = "test-private-resumes") -> None:
        self.bucket_name = bucket_name
        self._objects: dict[str, bytes] = {}
        self._metadata: dict[str, StoredArtifact] = {}

    def save_resume(
        self,
        *,
        tenant_id: str,
        job_id: str,
        version_id: str,
        official_filename: str,
        configured_official_filename: str,
        pdf_bytes: bytes,
        qa_report: DocumentQAReport,
    ) -> StoredArtifact:
        _assert_qa_passed(qa_report)
        obj_path = build_resume_object_path(
            tenant_id=tenant_id,
            job_id=job_id,
            version_id=version_id,
            official_filename=official_filename,
            configured_official_filename=configured_official_filename,
        )
        if obj_path in self._objects:
            raise ArtifactAlreadyExistsError(
                f"Immutable resume artifact already exists at {obj_path}"
            )
        disposition = build_content_disposition(official_filename, configured_official_filename)
        artifact = StoredArtifact(
            tenant_id=tenant_id,
            job_id=job_id,
            version_id=version_id,
            official_filename=official_filename,
            object_path=obj_path,
            content_disposition=disposition,
            sha256=compute_sha256(pdf_bytes),
            size_bytes=len(pdf_bytes),
            storage_uri=f"memory://{self.bucket_name}/{obj_path}",
            qa_passed=True,
            gcs_generation=1,
        )
        self._objects[obj_path] = bytes(pdf_bytes)
        self._metadata[obj_path] = artifact
        return artifact

    def get_bytes(self, object_path: str, *, tenant_id: str) -> bytes:
        _assert_tenant_prefix(object_path, tenant_id)
        return self._objects[object_path]

    def get_metadata(self, object_path: str, *, tenant_id: str) -> StoredArtifact:
        _assert_tenant_prefix(object_path, tenant_id)
        return self._metadata[object_path]

    def list_paths(self) -> list[str]:
        return list(self._objects.keys())

    def generate_download_url(
        self,
        artifact: StoredArtifact,
        *,
        tenant_id: str,
        expiration_seconds: int = MAX_SIGNED_URL_TTL_SECONDS,
    ) -> str:
        _assert_tenant_prefix(artifact.object_path, tenant_id)
        if artifact.tenant_id != tenant_id:
            raise TenantAccessError("Artifact tenant_id mismatch.")
        if not artifact.qa_passed:
            raise QAGateFailedError("Cannot sign download URL for an artifact that failed QA.")
        if not (1 <= expiration_seconds <= MAX_SIGNED_URL_TTL_SECONDS):
            raise ValueError(
                f"Signed URL TTL must be between 1 and {MAX_SIGNED_URL_TTL_SECONDS} seconds."
            )
        disp = quote(artifact.content_disposition, safe="")
        gen_q = (
            f"&generation={artifact.gcs_generation}" if artifact.gcs_generation is not None else ""
        )
        return (
            f"https://storage.local/{self.bucket_name}/{artifact.object_path}"
            f"?expires={expiration_seconds}{gen_q}&response-content-disposition={disp}"
        )


class LocalTempStorageAdapter:
    """Local temp-directory immutable storage adapter using atomic exclusive create (open 'xb')."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def save_resume(
        self,
        *,
        tenant_id: str,
        job_id: str,
        version_id: str,
        official_filename: str,
        configured_official_filename: str,
        pdf_bytes: bytes,
        qa_report: DocumentQAReport,
    ) -> StoredArtifact:
        _assert_qa_passed(qa_report)
        obj_path = build_resume_object_path(
            tenant_id=tenant_id,
            job_id=job_id,
            version_id=version_id,
            official_filename=official_filename,
            configured_official_filename=configured_official_filename,
        )
        target = (self.root_dir / obj_path).resolve()
        if not target.is_relative_to(self.root_dir):
            raise InvalidStoragePathError("Resolved target path escaped storage root.")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(target, "xb") as fh:
                fh.write(pdf_bytes)
        except FileExistsError as exc:
            raise ArtifactAlreadyExistsError(
                f"Immutable resume artifact already exists at {obj_path}"
            ) from exc

        disposition = build_content_disposition(official_filename, configured_official_filename)
        return StoredArtifact(
            tenant_id=tenant_id,
            job_id=job_id,
            version_id=version_id,
            official_filename=official_filename,
            object_path=obj_path,
            content_disposition=disposition,
            sha256=compute_sha256(pdf_bytes),
            size_bytes=len(pdf_bytes),
            storage_uri=target.as_uri(),
            qa_passed=True,
        )

    def get_bytes(self, object_path: str, *, tenant_id: str) -> bytes:
        _assert_tenant_prefix(object_path, tenant_id)
        target = (self.root_dir / object_path).resolve()
        if not target.is_relative_to(self.root_dir):
            raise InvalidStoragePathError("Resolved path escaped storage root.")
        return target.read_bytes()

    def generate_download_url(
        self,
        artifact: StoredArtifact,
        *,
        tenant_id: str,
        expiration_seconds: int = MAX_SIGNED_URL_TTL_SECONDS,
    ) -> str:
        _assert_tenant_prefix(artifact.object_path, tenant_id)
        if artifact.tenant_id != tenant_id:
            raise TenantAccessError("Artifact tenant_id mismatch.")
        if not artifact.qa_passed:
            raise QAGateFailedError("Cannot sign download URL for an artifact that failed QA.")
        if not (1 <= expiration_seconds <= MAX_SIGNED_URL_TTL_SECONDS):
            raise ValueError(
                f"Signed URL TTL must be between 1 and {MAX_SIGNED_URL_TTL_SECONDS} seconds."
            )
        return artifact.storage_uri


class GCSStorageAdapter:
    """Private Google Cloud Storage adapter using Application Default Credentials (ADC)."""

    def __init__(self, bucket_name: str, project_id: str | None = None) -> None:
        from google.cloud import storage

        self.bucket_name = bucket_name
        self._client = storage.Client(project=project_id)
        self._bucket = self._client.bucket(bucket_name)

    def save_resume(
        self,
        *,
        tenant_id: str,
        job_id: str,
        version_id: str,
        official_filename: str,
        configured_official_filename: str,
        pdf_bytes: bytes,
        qa_report: DocumentQAReport,
    ) -> StoredArtifact:
        _assert_qa_passed(qa_report)
        obj_path = build_resume_object_path(
            tenant_id=tenant_id,
            job_id=job_id,
            version_id=version_id,
            official_filename=official_filename,
            configured_official_filename=configured_official_filename,
        )
        disposition = build_content_disposition(official_filename, configured_official_filename)
        blob = self._bucket.blob(obj_path)
        blob.content_disposition = disposition
        blob.metadata = {
            "tenant_id": tenant_id,
            "job_id": job_id,
            "version_id": version_id,
            "official_filename": official_filename,
            "qa_passed": "true",
        }
        # if_generation_match=0 guarantees atomic immutability (never overwrites existing version)
        blob.upload_from_string(
            pdf_bytes,
            content_type="application/pdf",
            if_generation_match=0,
        )
        return StoredArtifact(
            tenant_id=tenant_id,
            job_id=job_id,
            version_id=version_id,
            official_filename=official_filename,
            object_path=obj_path,
            content_disposition=disposition,
            sha256=compute_sha256(pdf_bytes),
            size_bytes=len(pdf_bytes),
            storage_uri=f"gs://{self.bucket_name}/{obj_path}",
            qa_passed=True,
            gcs_generation=blob.generation,
        )

    def get_bytes(self, object_path: str, *, tenant_id: str) -> bytes:
        _assert_tenant_prefix(object_path, tenant_id)
        blob = self._bucket.blob(object_path)
        return bytes(blob.download_as_bytes())

    def generate_download_url(
        self,
        artifact: StoredArtifact,
        *,
        tenant_id: str,
        expiration_seconds: int = MAX_SIGNED_URL_TTL_SECONDS,
    ) -> str:
        _assert_tenant_prefix(artifact.object_path, tenant_id)
        if artifact.tenant_id != tenant_id:
            raise TenantAccessError("Artifact tenant_id mismatch.")
        if not artifact.qa_passed:
            raise QAGateFailedError("Cannot sign download URL for an artifact that failed QA.")
        if not (1 <= expiration_seconds <= MAX_SIGNED_URL_TTL_SECONDS):
            raise ValueError(
                f"Signed URL TTL must be between 1 and {MAX_SIGNED_URL_TTL_SECONDS} seconds."
            )
        blob = self._bucket.blob(artifact.object_path, generation=artifact.gcs_generation)
        return str(
            blob.generate_signed_url(
                version="v4",
                expiration=dt.timedelta(seconds=expiration_seconds),
                method="GET",
                response_disposition=artifact.content_disposition,
                response_type="application/pdf",
            )
        )
