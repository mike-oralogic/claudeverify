from __future__ import annotations

import pytest

from oracle_s3_parquet_exporter.config import ConfigError, parse_config, with_overrides


def valid_config() -> dict:
    return {
        "oracle": {"user": "scott", "password": "tiger", "dsn": "dbhost:1521/service"},
        "s3": {"region": "us-east-1"},
        "export": {"table": "HR.EMPLOYEES", "output_uri": "s3://bucket/prefix"},
    }


def test_parse_valid_config() -> None:
    config = parse_config(valid_config())

    assert config.oracle.dsn == "dbhost:1521/service"
    assert config.export.table == "HR.EMPLOYEES"
    assert config.export.rows_per_fetch == 10_000


def test_requires_exactly_one_query_or_table() -> None:
    raw = valid_config()
    raw["export"]["query"] = "select * from dual"

    with pytest.raises(ConfigError, match="exactly one"):
        parse_config(raw)


def test_with_overrides_replaces_table_with_query() -> None:
    config = parse_config(valid_config())

    updated = with_overrides(config, query="select * from dual", output_uri="s3://other/path")

    assert updated.export.query == "select * from dual"
    assert updated.export.table is None
    assert updated.export.output_uri == "s3://other/path"


def test_columns_must_be_list_of_strings() -> None:
    raw = valid_config()
    raw["export"]["columns"] = "EMPLOYEE_ID"

    with pytest.raises(ConfigError, match="columns"):
        parse_config(raw)
