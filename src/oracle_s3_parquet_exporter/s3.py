from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import urlparse

from .config import ConfigError, S3Settings


@dataclass(frozen=True)
class S3Uri:
    bucket: str
    prefix: str


def parse_s3_uri(uri: str) -> S3Uri:
    parsed = urlparse(uri)
    if parsed.scheme != "s3" or not parsed.netloc:
        raise ConfigError(f"Invalid S3 URI: {uri!r}. Expected s3://bucket/prefix.")
    prefix = parsed.path.lstrip("/")
    if parsed.query or parsed.fragment:
        raise ConfigError("S3 URI must not include query parameters or fragments.")
    return S3Uri(bucket=parsed.netloc, prefix=prefix.rstrip("/"))


def part_key(uri: S3Uri, part_prefix: str, index: int) -> str:
    filename = f"{part_prefix}-{index:05d}.parquet"
    if uri.prefix:
        return str(PurePosixPath(uri.prefix) / filename)
    return filename


def part_path(uri: S3Uri, part_prefix: str, index: int) -> str:
    return f"{uri.bucket}/{part_key(uri, part_prefix, index)}"


def create_s3_filesystem(settings: S3Settings):
    import pyarrow.fs as pafs

    kwargs = {
        "anonymous": settings.anonymous,
        "background_writes": settings.background_writes,
    }
    optional = {
        "region": settings.region,
        "endpoint_override": settings.endpoint_override,
        "scheme": settings.scheme,
        "access_key": settings.access_key,
        "secret_key": settings.secret_key,
        "session_token": settings.session_token,
        "role_arn": settings.role_arn,
        "session_name": settings.session_name,
        "external_id": settings.external_id,
    }
    kwargs.update({key: value for key, value in optional.items() if value is not None})
    return pafs.S3FileSystem(**kwargs)
