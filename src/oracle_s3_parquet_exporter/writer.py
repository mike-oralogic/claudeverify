from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .config import ExportSettings, S3Settings
from .s3 import S3Uri, create_s3_filesystem, parse_s3_uri, part_path


@dataclass(frozen=True)
class PartResult:
    uri: str
    rows: int


@dataclass(frozen=True)
class ExportResult:
    rows: int = 0
    parts: list[PartResult] = field(default_factory=list)


class ParquetPartWriter:
    def __init__(self, s3: S3Settings, export: ExportSettings):
        self.s3 = s3
        self.export = export
        self.output = parse_s3_uri(export.output_uri)
        self.filesystem = create_s3_filesystem(s3)

    def write_batches(self, batches: Iterable[Any], schema: Any) -> ExportResult:
        import pyarrow.parquet as pq

        writer = None
        part_index = 0
        current_rows = 0
        total_rows = 0
        parts: list[PartResult] = []

        def open_writer() -> Any:
            path = part_path(self.output, self.export.part_prefix, part_index)
            return pq.ParquetWriter(
                path,
                schema,
                filesystem=self.filesystem,
                compression=self.export.compression,
            )

        try:
            for table in batches:
                offset = 0
                while offset < table.num_rows:
                    if writer is None:
                        writer = open_writer()
                        current_rows = 0
                    remaining = self.export.rows_per_file - current_rows
                    chunk = table.slice(offset, min(remaining, table.num_rows - offset))
                    writer.write_table(chunk, row_group_size=self.export.row_group_size)
                    current_rows += chunk.num_rows
                    total_rows += chunk.num_rows
                    offset += chunk.num_rows
                    if current_rows >= self.export.rows_per_file:
                        writer.close()
                        parts.append(
                            PartResult(
                                uri=_display_uri(self.output, self.export.part_prefix, part_index),
                                rows=current_rows,
                            )
                        )
                        writer = None
                        part_index += 1

            if writer is not None:
                writer.close()
                parts.append(
                    PartResult(
                        uri=_display_uri(self.output, self.export.part_prefix, part_index),
                        rows=current_rows,
                    )
                )
                writer = None
            elif total_rows == 0 and self.export.empty_file:
                writer = open_writer()
                writer.close()
                parts.append(
                    PartResult(
                        uri=_display_uri(self.output, self.export.part_prefix, part_index),
                        rows=0,
                    )
                )
                writer = None
        finally:
            if writer is not None:
                writer.close()

        return ExportResult(rows=total_rows, parts=parts)


def _display_uri(uri: S3Uri, part_prefix: str, index: int) -> str:
    return f"s3://{part_path(uri, part_prefix, index)}"
