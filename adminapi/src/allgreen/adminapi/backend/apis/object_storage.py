from dataclasses import dataclass
from typing import Protocol

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException


@dataclass
class _Config:
    endpoint: str = ""
    access_key: str = ""
    secret_key: str = ""
    bucket: str = "allgreen"
    region: str = "us-east-1"


class ObjectStorage(Protocol):

    def put(self, key: str, data: bytes, content_type: str) -> None:
        ...

    def get(self, key: str) -> tuple[bytes, str]:
        ...

    def delete(self, key: str) -> None:
        ...


@bean(config=("s3", _Config, _Config()))
class ObjectStorageImpl(ObjectStorage):
    """S3-compatible file storage. Used for avatars now and other files later."""

    def init(self, **kwargs):
        self._client = None
        self._bucket_ready = False

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._ensure_bucket()
        self._client.put_object(Bucket=self.config.bucket, Key=key, Body=data, ContentType=content_type)

    def get(self, key: str) -> tuple[bytes, str]:
        self._client_ready()
        try:
            response = self._client.get_object(Bucket=self.config.bucket, Key=key)
        except ClientError as ex:
            code = ex.response.get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404", "NotFound"):
                raise CoreException(message="File not found") from ex
            raise CoreException(message="File storage is not available") from ex
        body = response["Body"].read()
        content_type = response.get("ContentType") or "application/octet-stream"
        return body, content_type

    def delete(self, key: str) -> None:
        self._client_ready()
        self._client.delete_object(Bucket=self.config.bucket, Key=key)

    def _client_ready(self):
        if not self.config.endpoint or not self.config.access_key or not self.config.secret_key:
            raise CoreException(message="File storage is not configured")
        if self._client is None:
            self._client = boto3.client(
                "s3",
                endpoint_url=self.config.endpoint,
                aws_access_key_id=self.config.access_key,
                aws_secret_access_key=self.config.secret_key,
                region_name=self.config.region or "us-east-1",
                config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
            )

    def _ensure_bucket(self):
        self._client_ready()
        if self._bucket_ready:
            return
        try:
            self._client.head_bucket(Bucket=self.config.bucket)
        except ClientError as ex:
            code = ex.response.get("Error", {}).get("Code", "")
            if code not in ("404", "NoSuchBucket", "NotFound"):
                raise CoreException(message="File storage is not available") from ex
            self._client.create_bucket(Bucket=self.config.bucket)
        self._bucket_ready = True
