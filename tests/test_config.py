"""Unit tests for configuration loading."""

from pathlib import Path
import pytest
import yaml
from oracle_compare.config import load_config


def _write_config(tmp_path, data):
    p = tmp_path / "config.yaml"
    p.write_text(yaml.dump(data))
    return p


_BASE = {
    "source": {"host": "src-host", "port": 1521, "service_name": "ORCL",
               "user": "src_user", "password": "src_pass"},
    "target": {"host": "tgt-host", "port": 1521, "service_name": "ORCL",
               "user": "tgt_user", "password": "tgt_pass"},
    "comparison": {"tables": [{"name": "EMPLOYEES", "schema": "HR"}, "ORDERS"],
                   "batch_size": 5000, "hash_algorithm": "sha256"},
    "report": {"formats": ["html", "json"], "output_dir": "/tmp/reports"},
}


class TestLoadConfig:
    def test_loads_source_dsn(self, tmp_path):
        cfg = load_config(_write_config(tmp_path, _BASE))
        assert "src-host" in cfg.source.get_dsn()

    def test_loads_tables(self, tmp_path):
        assert len(load_config(_write_config(tmp_path, _BASE)).comparison.tables) == 2

    def test_table_with_schema(self, tmp_path):
        emp = load_config(_write_config(tmp_path, _BASE)).comparison.tables[0]
        assert emp.qualified_name == "HR.EMPLOYEES"

    def test_table_without_schema(self, tmp_path):
        orders = load_config(_write_config(tmp_path, _BASE)).comparison.tables[1]
        assert orders.qualified_name == "ORDERS"

    def test_hash_algorithm(self, tmp_path):
        assert load_config(_write_config(tmp_path, _BASE)).comparison.hash_algorithm == "sha256"

    def test_batch_size(self, tmp_path):
        assert load_config(_write_config(tmp_path, _BASE)).comparison.batch_size == 5000

    def test_password_env_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv("SOURCE_DB_PASSWORD", "env_secret")
        assert load_config(_write_config(tmp_path, _BASE)).source.password == "env_secret"

    def test_exclude_columns_uppercased(self, tmp_path):
        data = dict(_BASE)
        data["comparison"] = {"tables": [{"name": "ORDERS", "schema": "SALES",
                                           "exclude_columns": ["last_modified", "created_at"]}]}
        cfg = load_config(_write_config(tmp_path, data))
        assert cfg.comparison.tables[0].exclude_columns == ["LAST_MODIFIED", "CREATED_AT"]
