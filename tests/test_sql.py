from __future__ import annotations

import pytest

from oracle_s3_parquet_exporter.config import ConfigError, ExportSettings
from oracle_s3_parquet_exporter.sql import build_select_sql, normalize_column_name


def test_build_select_sql_from_table() -> None:
    settings = ExportSettings(
        table="HR.EMPLOYEES",
        columns=["EMPLOYEE_ID", "LAST_NAME"],
        where="DEPARTMENT_ID = 50",
        order_by="EMPLOYEE_ID",
        output_uri="s3://bucket/export",
    )

    assert (
        build_select_sql(settings)
        == "select EMPLOYEE_ID, LAST_NAME from HR.EMPLOYEES where DEPARTMENT_ID = 50 "
        "order by EMPLOYEE_ID"
    )


def test_query_strips_trailing_semicolon() -> None:
    settings = ExportSettings(query=" select * from dual; ", output_uri="s3://bucket/export")

    assert build_select_sql(settings) == "select * from dual"


def test_rejects_unsafe_table_identifier() -> None:
    settings = ExportSettings(table="HR.EMPLOYEES;drop table X", output_uri="s3://bucket/export")

    with pytest.raises(ConfigError, match="unsupported identifier"):
        build_select_sql(settings)


def test_normalize_column_name() -> None:
    assert normalize_column_name("Employee_ID", "preserve") == "Employee_ID"
    assert normalize_column_name("Employee_ID", "lower") == "employee_id"
    assert normalize_column_name("Employee_ID", "upper") == "EMPLOYEE_ID"
