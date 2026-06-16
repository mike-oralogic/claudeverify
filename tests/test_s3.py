from __future__ import annotations

import pytest

from oracle_s3_parquet_exporter.config import ConfigError
from oracle_s3_parquet_exporter.s3 import parse_s3_uri, part_key, part_path


def test_parse_s3_uri_and_part_paths() -> None:
    uri = parse_s3_uri("s3://bucket/a/b/")

    assert uri.bucket == "bucket"
    assert uri.prefix == "a/b"
    assert part_key(uri, "part", 3) == "a/b/part-00003.parquet"
    assert part_path(uri, "part", 3) == "bucket/a/b/part-00003.parquet"


def test_rejects_non_s3_uri() -> None:
    with pytest.raises(ConfigError):
        parse_s3_uri("file:///tmp/out")
