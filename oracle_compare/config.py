"""Configuration loading and validation."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml


@dataclass
class DBConfig:
    user: str
    password: str
    host: str = "localhost"
    port: int = 1521
    service_name: str = "ORCL"
    dsn: Optional[str] = None

    def get_dsn(self) -> str:
        if self.dsn:
            return self.dsn
        return f"{self.host}:{self.port}/{self.service_name}"


@dataclass
class TableConfig:
    name: str
    schema: Optional[str] = None
    exclude_columns: list[str] = field(default_factory=list)

    @property
    def qualified_name(self) -> str:
        if self.schema:
            return f"{self.schema}.{self.name}"
        return self.name


@dataclass
class ComparisonConfig:
    tables: list[TableConfig]
    batch_size: int = 10_000
    parallel_tables: int = 4
    hash_algorithm: str = "md5"


@dataclass
class ReportConfig:
    formats: list[str] = field(default_factory=lambda: ["html", "csv", "json"])
    output_dir: Path = field(default_factory=lambda: Path("./reports"))
    include_matching_rows: bool = False


@dataclass
class AppConfig:
    source: DBConfig
    target: DBConfig
    comparison: ComparisonConfig
    report: ReportConfig


def _parse_table(raw) -> TableConfig:
    if isinstance(raw, str):
        return TableConfig(name=raw)
    return TableConfig(
        name=raw["name"],
        schema=raw.get("schema"),
        exclude_columns=[c.upper() for c in raw.get("exclude_columns", [])],
    )


def load_config(path: str | Path) -> AppConfig:
    with open(path) as fh:
        raw = yaml.safe_load(fh)

    src = raw["source"]
    tgt = raw["target"]
    src_password = os.environ.get("SOURCE_DB_PASSWORD", src.get("password", ""))
    tgt_password = os.environ.get("TARGET_DB_PASSWORD", tgt.get("password", ""))

    cmp = raw.get("comparison", {})
    rpt = raw.get("report", {})
    tables = [_parse_table(t) for t in cmp.get("tables", [])]

    formats = rpt.get("formats", ["html", "csv", "json"])
    if isinstance(formats, str):
        formats = [f.strip() for f in formats.split(",")]

    return AppConfig(
        source=DBConfig(
            user=src["user"], password=src_password,
            host=src.get("host", "localhost"), port=int(src.get("port", 1521)),
            service_name=src.get("service_name", "ORCL"), dsn=src.get("dsn"),
        ),
        target=DBConfig(
            user=tgt["user"], password=tgt_password,
            host=tgt.get("host", "localhost"), port=int(tgt.get("port", 1521)),
            service_name=tgt.get("service_name", "ORCL"), dsn=tgt.get("dsn"),
        ),
        comparison=ComparisonConfig(
            tables=tables,
            batch_size=int(cmp.get("batch_size", 10_000)),
            parallel_tables=int(cmp.get("parallel_tables", 4)),
            hash_algorithm=cmp.get("hash_algorithm", "md5"),
        ),
        report=ReportConfig(
            formats=formats,
            output_dir=Path(rpt.get("output_dir", "./reports")),
            include_matching_rows=bool(rpt.get("include_matching_rows", False)),
        ),
    )
