"""Unit tests for the report generation module."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from oracle_compare.comparator import ColumnDiff, ComparisonResult, DiffType, RowDiff, TableResult
from oracle_compare.reporter import write_csv, write_html, write_json


def _make_result() -> ComparisonResult:
    result = ComparisonResult(started_at=time.time())
    t1 = TableResult(table_name="EMPLOYEES", schema="HR",
                     source_row_count=100, target_row_count=100, matching_rows=100)
    t2 = TableResult(table_name="ORDERS", schema="SALES",
                     source_row_count=200, target_row_count=198,
                     matching_rows=196, missing_in_target=2, modified_rows=2)
    t2.diffs = [
        RowDiff(diff_type=DiffType.MISSING_IN_TARGET, pk_values={"ORDER_ID": 501},
                source_row={"ORDER_ID": 501, "STATUS": "OPEN", "AMOUNT": 99.99}),
        RowDiff(diff_type=DiffType.MISSING_IN_TARGET, pk_values={"ORDER_ID": 502},
                source_row={"ORDER_ID": 502, "STATUS": "CLOSED", "AMOUNT": 149.0}),
        RowDiff(diff_type=DiffType.MODIFIED, pk_values={"ORDER_ID": 100},
                column_diffs=[ColumnDiff("STATUS", "OPEN", "CLOSED"),
                              ColumnDiff("AMOUNT", 50.0, 55.0)],
                source_row={"ORDER_ID": 100, "STATUS": "OPEN", "AMOUNT": 50.0},
                target_row={"ORDER_ID": 100, "STATUS": "CLOSED", "AMOUNT": 55.0}),
        RowDiff(diff_type=DiffType.MODIFIED, pk_values={"ORDER_ID": 101},
                column_diffs=[ColumnDiff("AMOUNT", None, 200.0)],
                source_row={"ORDER_ID": 101, "STATUS": "OPEN", "AMOUNT": None},
                target_row={"ORDER_ID": 101, "STATUS": "OPEN", "AMOUNT": 200.0}),
    ]
    result.tables = [t1, t2]
    result.finished_at = time.time()
    return result


class TestWriteJson:
    def test_creates_file(self, tmp_path):
        assert write_json(_make_result(), tmp_path).exists()

    def test_valid_json(self, tmp_path):
        data = json.loads(write_json(_make_result(), tmp_path).read_text())
        assert "summary" in data and "tables" in data

    def test_summary_counts(self, tmp_path):
        data = json.loads(write_json(_make_result(), tmp_path).read_text())
        assert data["summary"]["total_tables"] == 2
        assert data["summary"]["tables_in_sync"] == 1
        assert data["summary"]["tables_out_of_sync"] == 1

    def test_diffs_present(self, tmp_path):
        data = json.loads(write_json(_make_result(), tmp_path).read_text())
        orders = next(t for t in data["tables"] if "ORDERS" in t["table"])
        assert len(orders["diffs"]) == 4

    def test_column_diffs_embedded(self, tmp_path):
        data = json.loads(write_json(_make_result(), tmp_path).read_text())
        orders = next(t for t in data["tables"] if "ORDERS" in t["table"])
        modified = [d for d in orders["diffs"] if d["type"] == "MODIFIED"]
        assert len(modified[0]["column_diffs"]) == 2


class TestWriteCsv:
    def test_creates_files(self, tmp_path):
        paths = write_csv(_make_result(), tmp_path)
        assert len(paths) == 2 and all(p.exists() for p in paths)

    def test_in_sync_table_has_status(self, tmp_path):
        paths = write_csv(_make_result(), tmp_path)
        emp = next(p for p in paths if "EMPLOYEES" in p.name)
        assert "IN_SYNC" in emp.read_text()

    def test_out_of_sync_table_has_diff_rows(self, tmp_path):
        paths = write_csv(_make_result(), tmp_path)
        orders = next(p for p in paths if "ORDERS" in p.name)
        assert len(orders.read_text().splitlines()) == 5


class TestWriteHtml:
    def test_creates_file(self, tmp_path):
        assert write_html(_make_result(), tmp_path).exists()

    def test_is_html(self, tmp_path):
        content = write_html(_make_result(), tmp_path).read_text()
        assert "<!DOCTYPE html>" in content

    def test_contains_table_names(self, tmp_path):
        content = write_html(_make_result(), tmp_path).read_text()
        assert "EMPLOYEES" in content and "ORDERS" in content

    def test_contains_status_labels(self, tmp_path):
        content = write_html(_make_result(), tmp_path).read_text()
        assert "IN SYNC" in content and "OUT OF SYNC" in content

    def test_column_diffs_in_html(self, tmp_path):
        content = write_html(_make_result(), tmp_path).read_text()
        assert "STATUS" in content and "AMOUNT" in content
