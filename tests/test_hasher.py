"""Unit tests for the row hashing module."""

import datetime
import decimal

import pytest

from oracle_compare.hasher import build_row_index, extract_row_dict, hash_row


class TestHashRow:
    def test_same_values_produce_same_hash(self):
        assert hash_row([1, "foo", None]) == hash_row([1, "foo", None])

    def test_different_values_produce_different_hash(self):
        assert hash_row([1, "foo"]) != hash_row([1, "bar"])

    def test_null_vs_empty_string_differ(self):
        assert hash_row([None]) != hash_row([""])

    def test_order_matters(self):
        assert hash_row([1, 2]) != hash_row([2, 1])

    def test_integer_normalisation(self):
        assert hash_row([1]) != hash_row([1.0])

    def test_decimal_normalisation(self):
        assert hash_row([decimal.Decimal("1.50")]) == hash_row([decimal.Decimal("1.5")])

    def test_bool_not_confused_with_int(self):
        assert hash_row([True]) != hash_row([1])
        assert hash_row([False]) != hash_row([0])

    def test_date_vs_datetime_differ(self):
        assert hash_row([datetime.date(2024, 1, 15)]) != hash_row([datetime.datetime(2024, 1, 15)])

    def test_sha256_algorithm(self):
        assert len(hash_row(["x"], algorithm="sha256")) == 64

    def test_md5_algorithm(self):
        assert len(hash_row(["x"], algorithm="md5")) == 32

    def test_empty_row(self):
        assert len(hash_row([])) > 0


class TestBuildRowIndex:
    def test_index_keys_are_pk_tuples(self):
        rows = [(1, "Alice", 100), (2, "Bob", 200), (3, "Carol", 300)]
        idx = build_row_index(rows, pk_indices=[0], value_indices=[1, 2])
        assert set(idx.keys()) == {(1,), (2,), (3,)}

    def test_composite_pk(self):
        rows = [(1, "A", 10), (1, "B", 20), (2, "A", 30)]
        idx = build_row_index(rows, pk_indices=[0, 1], value_indices=[2])
        assert set(idx.keys()) == {(1, "A"), (1, "B"), (2, "A")}

    def test_same_payload_same_hash(self):
        rows = [(1, "Alice", 100), (2, "Alice", 100)]
        idx = build_row_index(rows, pk_indices=[0], value_indices=[1, 2])
        assert idx[(1,)] == idx[(2,)]

    def test_different_payload_different_hash(self):
        rows = [(1, "Alice", 100), (2, "Bob", 200)]
        idx = build_row_index(rows, pk_indices=[0], value_indices=[1, 2])
        assert idx[(1,)] != idx[(2,)]

    def test_hash_ignores_pk_columns(self):
        idx_a = build_row_index([(10, "data")], pk_indices=[0], value_indices=[1])
        idx_b = build_row_index([(99, "data")], pk_indices=[0], value_indices=[1])
        assert idx_a[(10,)] == idx_b[(99,)]


class TestExtractRowDict:
    def test_basic(self):
        assert extract_row_dict((1, "Alice", 42), ["ID", "NAME", "AGE"]) == {"ID": 1, "NAME": "Alice", "AGE": 42}

    def test_nulls_preserved(self):
        assert extract_row_dict((1, None, "x"), ["A", "B", "C"])["B"] is None
