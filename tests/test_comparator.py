"""Unit tests for the comparison engine (no live DB required)."""

from __future__ import annotations

import pytest

from oracle_compare.comparator import DiffType, TableResult, _diff_rows


class TestDiffRows:
    def test_no_differences(self):
        row = (1, "Alice", 42)
        assert _diff_rows((1,), row, row, ["ID", "NAME", "AGE"], ["ID"]) == []

    def test_single_column_diff(self):
        diffs = _diff_rows((1,), (1, "Alice", 42), (1, "Alice", 99), ["ID", "NAME", "AGE"], ["ID"])
        assert len(diffs) == 1
        assert diffs[0].column == "AGE"
        assert diffs[0].source_value == 42
        assert diffs[0].target_value == 99

    def test_multiple_column_diffs(self):
        diffs = _diff_rows((1,), (1, "Alice", 42), (1, "Bob", 99), ["ID", "NAME", "AGE"], ["ID"])
        assert {d.column for d in diffs} == {"NAME", "AGE"}

    def test_pk_column_excluded_from_diffs(self):
        assert _diff_rows((1,), (1, "Alice"), (2, "Alice"), ["ID", "NAME"], ["ID"]) == []

    def test_null_vs_value_detected(self):
        diffs = _diff_rows((1,), (1, None), (1, "present"), ["ID", "VAL"], ["ID"])
        assert len(diffs) == 1
        assert diffs[0].source_value is None


class TestTableResult:
    def test_in_sync_when_no_diffs(self):
        assert TableResult(table_name="T", schema="S").is_in_sync is True

    def test_not_in_sync_when_missing_in_target(self):
        assert TableResult(table_name="T", schema="S", missing_in_target=1).is_in_sync is False

    def test_not_in_sync_when_error(self):
        assert TableResult(table_name="T", schema="S", error="boom").is_in_sync is False

    def test_total_discrepancies(self):
        r = TableResult(table_name="T", schema="S", missing_in_target=2,
                        missing_in_source=3, modified_rows=5)
        assert r.total_discrepancies == 10
