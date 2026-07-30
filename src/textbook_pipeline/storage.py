from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Protocol

import boto3


class ObjectStore(Protocol):
    def put_bytes(self, key: str, data: bytes, content_type: str) -> str: ...

    def get_bytes(self, key: str) -> bytes: ...


def _safe_key(key: str) -> PurePosixPath:
    path = PurePosixPath(key)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"unsafe object key: {key!r}")
    return path


class FileObjectStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        del content_type
        relative = _safe_key(key)
        destination = self.root.joinpath(*relative.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(destination)
        return f"file://{destination}"

    def get_bytes(self, key: str) -> bytes:
        relative = _safe_key(key)
        return self.root.joinpath(*relative.parts).read_bytes()


class S3ObjectStore:
    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None,
        access_key: str | None,
        secret_key: str | None,
        region: str,
    ) -> None:
        self.bucket = bucket
        self.region = region
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
        )

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except self.client.exceptions.ClientError as error:
            status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status != 404:
                raise
            arguments: dict[str, object] = {"Bucket": self.bucket}
            if self.region != "us-east-1":
                arguments["CreateBucketConfiguration"] = {"LocationConstraint": self.region}
            self.client.create_bucket(**arguments)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        safe = str(_safe_key(key))
        self.client.put_object(
            Bucket=self.bucket,
            Key=safe,
            Body=data,
            ContentType=content_type,
        )
        return f"s3://{self.bucket}/{safe}"

    def get_bytes(self, key: str) -> bytes:
        safe = str(_safe_key(key))
        response = self.client.get_object(Bucket=self.bucket, Key=safe)
        return response["Body"].read()
