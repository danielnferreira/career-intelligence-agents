import hashlib
from datetime import timedelta
from typing import Protocol

import google.cloud.storage as storage
from google.api_core.exceptions import PreconditionFailed
from google.auth.transport.requests import Request as GoogleRequest


class ObjectStorage(Protocol):
    def put_original(self, key: str, content: bytes) -> None: ...
    def read(self, key: str) -> bytes: ...
    def delete_prefix_page(self, prefix: str, limit: int = 100) -> int: ...
    def signed_download(self, key: str, filename: str, sha256: str, signer: str) -> str: ...


class GCSStorage:
    def __init__(self, project: str, bucket: str):
        self.bucket = storage.Client(project=project).bucket(bucket)
        self.check_ready()

    def check_ready(self):
        self.bucket.reload(timeout=15)
        if str(self.bucket.project_number) != "000000000000":
            raise ValueError("Storage bucket must belong to the official project")
        iam = self.bucket.iam_configuration
        if (
            not iam.uniform_bucket_level_access_enabled
            or iam.public_access_prevention != "enforced"
        ):
            raise ValueError(
                "Private bucket with uniform access and public access prevention required"
            )

    def put_original(self, key: str, content: bytes) -> None:
        try:
            blob = self.bucket.blob(key)
            blob.metadata = {"sha256": hashlib.sha256(content).hexdigest()}
            blob.upload_from_string(
                content,
                content_type="application/json" if key.endswith(".json") else "application/pdf",
                if_generation_match=0,
                checksum="auto",
                timeout=30,
            )
        except PreconditionFailed:
            if self.read(key) != content:
                raise ValueError("Immutable object conflict") from None

    def read(self, key: str) -> bytes:
        return self.bucket.blob(key).download_as_bytes(checksum="auto", timeout=30)

    def delete_prefix_page(self, prefix: str, limit: int = 100) -> int:
        if "/tenants/" not in prefix or not prefix.endswith("/"):
            raise ValueError("Tenant-scoped prefix required")
        removed = 0
        # All object generations: previous versions must not silently escape an erasure request.
        for blob in self.bucket.list_blobs(prefix=prefix, versions=True, max_results=limit):
            blob.delete(if_generation_match=blob.generation, timeout=30)
            removed += 1
        return removed

    def signed_download(self, key: str, filename: str, sha256: str, signer: str) -> str:
        if not signer.endswith("@your-gcp-project-id.iam.gserviceaccount.com"):
            raise ValueError("Official-project IAM signing identity is required")
        blob = self.bucket.blob(key)
        blob.reload(timeout=15)
        if (blob.metadata or {}).get("sha256") != sha256:
            raise ValueError("Object integrity metadata mismatch")
        credentials = self.bucket.client._credentials
        credentials.refresh(GoogleRequest())
        return blob.generate_signed_url(
            version="v4",
            expiration=timedelta(minutes=5),
            method="GET",
            generation=blob.generation,
            service_account_email=signer,
            access_token=credentials.token,
            response_disposition=f'attachment; filename="{filename}"',
            response_type="application/pdf",
        )
