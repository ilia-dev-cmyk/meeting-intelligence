"""Object storage abstraction over S3 / MinIO."""

import asyncio
from typing import BinaryIO, Protocol

import boto3
from botocore.config import Config as BotoConfig

from app.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class ObjectStorage(Protocol):
    async def upload(self, key: str, data: bytes | BinaryIO, content_type: str) -> str: ...
    async def download(self, key: str) -> bytes: ...
    async def presign(self, key: str, expires_seconds: int = 3600) -> str: ...
    async def delete(self, key: str) -> None: ...
    async def ensure_bucket(self) -> None: ...
    async def ping(self) -> bool: ...


class S3Storage:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._bucket = settings.s3_bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=BotoConfig(signature_version="s3v4"),
        )

    @property
    def bucket(self) -> str:
        return self._bucket

    async def upload(self, key: str, data: bytes | BinaryIO, content_type: str) -> str:
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    async def download(self, key: str) -> bytes:
        response = await asyncio.to_thread(
            self._client.get_object, Bucket=self._bucket, Key=key
        )
        return await asyncio.to_thread(response["Body"].read)

    async def presign(self, key: str, expires_seconds: int = 3600) -> str:
        return await asyncio.to_thread(
            self._client.generate_presigned_url,
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=expires_seconds,
        )

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=key)

    async def ensure_bucket(self) -> None:
        def _ensure() -> None:
            existing = {b["Name"] for b in self._client.list_buckets().get("Buckets", [])}
            if self._bucket not in existing:
                self._client.create_bucket(Bucket=self._bucket)
                logger.info("s3_bucket_created", bucket=self._bucket)

        await asyncio.to_thread(_ensure)

    async def ping(self) -> bool:
        try:
            await asyncio.to_thread(self._client.head_bucket, Bucket=self._bucket)
            return True
        except Exception:
            return False


def build_storage(settings: Settings | None = None) -> S3Storage:
    return S3Storage(settings or get_settings())
