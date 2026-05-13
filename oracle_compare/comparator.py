"""Core comparison engine: hash-based row diffing with column-level drill-down."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .config import AppConfig, TableConfig
from .connection import OracleConnection, open_connection
from .hasher import build_row_index, extract_row_dict
from .schema import TableMeta, build_select_sql, fetch_table_meta

logger = logging.getLogger(__name__)


class DiffType(str, Enum):
    MISSING_IN_TARGET = "MISSING_IN_TARGET"
    MISSING_IN_SOURCE = "MISSING_IN_SOURCE"
    MODIFIED          = "MODIFIED"
    MATCHING          = "MATCHING"


@dataclass
class ColumnDiff:
    column: str
    source_value: Any
    target_value: Any


@dataclass
class RowDiff:
    diff_type: DiffType
    pk_values: dict[str, Any]
    column_diffs: list[ColumnDiff] = field(default_factory=list)
    source_row: dict[str, Any] | None = None
    target_row: dict[str, Any] | None = None


@dataclass
class TableResult:
    table_name: str
    schema: str
    source_row_count: int = 0
    target_row_count: int = 0
    matching_rows: int = 0
    missing_in_target: int = 0
    missing_in_source: int = 0
    modified_rows: int = 0
    diffs: list[RowDiff] = field(default_factory=list)
    elapsed_seconds: float = 0.0
    error: str | None = None

    @property
    def is_in_sync(self) -> bool:
        return (self.error is None and self.missing_in_target == 0
                and self.missing_in_source == 0 and self.modified_rows == 0)

    @property
    def total_discrepancies(self) -> int:
        return self.missing_in_target + self.missing_in_source + self.modified_rows


@dataclass
class ComparisonResult:
    tables: list[TableResult] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0

    @property
    def elapsed_seconds(self) -> float:
        return self.finished_at - self.started_at

    @property
    def total_tables(self) -> int:
        return len(self.tables)

    @property
    def tables_in_sync(self) -> int:
        return sum(1 for t in self.tables if t.is_in_sync)

    @property
    def tables_out_of_sync(self) -> int:
        return sum(1 for t in self.tables if not t.is_in_sync and t.error is None)

    @property
    def tables_errored(self) -> int:
        return sum(1 for t in self.tables if t.error is not None)


def _load_table_into_index(conn, meta, exclude_columns, batch_size, algorithm):
    sql, col_names = build_select_sql(meta, exclude_columns)
    pk_indices = [col_names.index(pk) for pk in meta.primary_keys]
    value_indices = [i for i in range(len(col_names)) if i not in pk_indices]
    hash_index: dict[tuple, str] = {}
    row_map: dict[tuple, tuple] = {}
    for batch in conn.fetch_batched(sql, batch_size=batch_size):
        hash_index.update(build_row_index(batch, pk_indices, value_indices, algorithm))
        for row in batch:
            row_map[tuple(row[i] for i in pk_indices)] = row
    return hash_index, row_map, col_names


def _diff_rows(pk_key, src_row, tgt_row, col_names, pk_cols) -> list[ColumnDiff]:
    return [
        ColumnDiff(column=col, source_value=sv, target_value=tv)
        for col, sv, tv in zip(col_names, src_row, tgt_row)
        if col not in pk_cols and sv != tv
    ]


def _compare_table(src_conn, tgt_conn, tbl_cfg, cfg, include_matching) -> TableResult:
    started = time.time()
    result = TableResult(
        table_name=tbl_cfg.name.upper(),
        schema=(tbl_cfg.schema or src_conn.connection.username).upper(),
    )
    try:
        src_meta = fetch_table_meta(src_conn, tbl_cfg.name, tbl_cfg.schema)
        tgt_meta = fetch_table_meta(tgt_conn, tbl_cfg.name, tbl_cfg.schema)
        if src_meta.primary_keys != tgt_meta.primary_keys:
            raise ValueError(f"PK mismatch: source={src_meta.primary_keys}, "
                             f"target={tgt_meta.primary_keys}")

        algo = cfg.comparison.hash_algorithm
        bs   = cfg.comparison.batch_size
        src_hash, src_rows, col_names = _load_table_into_index(
            src_conn, src_meta, tbl_cfg.exclude_columns, bs, algo)
        tgt_hash, tgt_rows, _         = _load_table_into_index(
            tgt_conn, tgt_meta, tbl_cfg.exclude_columns, bs, algo)

        result.source_row_count = len(src_hash)
        result.target_row_count = len(tgt_hash)
        pk_cols  = src_meta.primary_keys
        src_keys = set(src_hash)
        tgt_keys = set(tgt_hash)

        for pk in src_keys - tgt_keys:
            result.missing_in_target += 1
            result.diffs.append(RowDiff(
                diff_type=DiffType.MISSING_IN_TARGET,
                pk_values=dict(zip(pk_cols, pk)),
                source_row=extract_row_dict(src_rows[pk], col_names)))

        for pk in tgt_keys - src_keys:
            result.missing_in_source += 1
            result.diffs.append(RowDiff(
                diff_type=DiffType.MISSING_IN_SOURCE,
                pk_values=dict(zip(pk_cols, pk)),
                target_row=extract_row_dict(tgt_rows[pk], col_names)))

        for pk in src_keys & tgt_keys:
            if src_hash[pk] == tgt_hash[pk]:
                result.matching_rows += 1
                if include_matching:
                    result.diffs.append(RowDiff(
                        diff_type=DiffType.MATCHING,
                        pk_values=dict(zip(pk_cols, pk)),
                        source_row=extract_row_dict(src_rows[pk], col_names),
                        target_row=extract_row_dict(tgt_rows[pk], col_names)))
            else:
                result.modified_rows += 1
                result.diffs.append(RowDiff(
                    diff_type=DiffType.MODIFIED,
                    pk_values=dict(zip(pk_cols, pk)),
                    column_diffs=_diff_rows(pk, src_rows[pk], tgt_rows[pk],
                                            col_names, pk_cols),
                    source_row=extract_row_dict(src_rows[pk], col_names),
                    target_row=extract_row_dict(tgt_rows[pk], col_names)))

    except Exception as exc:
        logger.exception("Error comparing %s", tbl_cfg.qualified_name)
        result.error = str(exc)

    result.elapsed_seconds = time.time() - started
    return result


def run_comparison(cfg: AppConfig) -> ComparisonResult:
    overall = ComparisonResult()
    include_matching = cfg.report.include_matching_rows
    max_workers = max(1, cfg.comparison.parallel_tables)

    with open_connection(cfg.source, "source") as src_conn, \
         open_connection(cfg.target, "target") as tgt_conn:

        if max_workers == 1 or len(cfg.comparison.tables) == 1:
            for tbl in cfg.comparison.tables:
                r = _compare_table(src_conn, tgt_conn, tbl, cfg, include_matching)
                overall.tables.append(r)
        else:
            def _worker(tbl):
                with open_connection(cfg.source, f"src-{tbl.name}") as s, \
                     open_connection(cfg.target, f"tgt-{tbl.name}") as t:
                    return _compare_table(s, t, tbl, cfg, include_matching)

            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futs = {pool.submit(_worker, tbl): tbl for tbl in cfg.comparison.tables}
                for fut in as_completed(futs):
                    try:
                        overall.tables.append(fut.result())
                    except Exception as exc:
                        tbl = futs[fut]
                        overall.tables.append(TableResult(
                            table_name=tbl.name.upper(),
                            schema=(tbl.schema or "").upper(),
                            error=str(exc)))

    overall.finished_at = time.time()
    return overall
