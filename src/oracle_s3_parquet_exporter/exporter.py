from __future__ import annotations

from .config import AppConfig
from .oracle import OracleArrowReader, connect
from .sql import build_select_sql
from .writer import ExportResult, ParquetPartWriter


def run_export(config: AppConfig) -> ExportResult:
    sql = build_select_sql(config.export)
    connection = connect(config.oracle)
    try:
        with OracleArrowReader(connection, sql, config.oracle, config.export) as reader:
            writer = ParquetPartWriter(config.s3, config.export)
            return writer.write_batches(reader.batches(), reader.schema)
    finally:
        connection.close()
