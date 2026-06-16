from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

pa = pytest.importorskip("pyarrow")

from oracle_s3_parquet_exporter.arrow import build_column_plans, rows_to_table
from oracle_s3_parquet_exporter.config import ExportSettings


class FakeOracleDb:
    DB_TYPE_NUMBER = "number"
    DB_TYPE_VARCHAR = "varchar"
    DB_TYPE_BLOB = "blob"


def test_rows_to_table_uses_description_schema() -> None:
    description = [
        SimpleNamespace(name="ID", type_code="number", precision=10, scale=0),
        SimpleNamespace(name="NAME", type_code="varchar", precision=None, scale=None),
        SimpleNamespace(name="PAYLOAD", type_code="blob", precision=None, scale=None),
    ]
    export = ExportSettings(
        query="select * from t",
        output_uri="s3://bucket/export",
        column_name_case="lower",
    )

    plans = build_column_plans(description, export, FakeOracleDb)
    table = rows_to_table([(Decimal("1"), "Ada", b"abc")], plans)

    assert table.schema.names == ["id", "name", "payload"]
    assert table.column("id").type == pa.decimal128(10, 0)
    assert table.to_pydict() == {"id": [Decimal("1")], "name": ["Ada"], "payload": [b"abc"]}
