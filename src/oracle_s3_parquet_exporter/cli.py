from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from . import __version__
from .config import ConfigError, load_config, with_overrides
from .exporter import run_export
from .sql import build_select_sql


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s %(message)s")

    try:
        _validate_sql_overrides(args)
        config = load_config(args.config)
        query = _read_query(args.query_file) if args.query_file else args.query
        config = with_overrides(config, query=query, table=args.table, output_uri=args.output_uri)

        sql = build_select_sql(config.export)
        if args.dry_run:
            print(sql)
            print(f"Output: {config.export.output_uri}")
            return 0

        result = run_export(config)
    except (ConfigError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"Exported {result.rows} row(s) to {len(result.parts)} Parquet file(s).")
    for part in result.parts:
        print(f"{part.uri} rows={part.rows}")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oracle-s3-parquet-export",
        description="Stream Oracle query results to S3 as Parquet part files.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-c", "--config", default="config.yaml", help="Path to YAML config.")
    parser.add_argument("--query", help="SQL query override.")
    parser.add_argument("--query-file", help="SQL file override.")
    parser.add_argument("--table", help="OWNER.TABLE table-mode override.")
    parser.add_argument("--output-uri", help="s3://bucket/prefix override.")
    parser.add_argument("--dry-run", action="store_true", help="Print SQL and output target only.")
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Python logging level.",
    )
    return parser


def _read_query(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _validate_sql_overrides(args: argparse.Namespace) -> None:
    overrides = [value for value in (args.query, args.query_file, args.table) if value]
    if len(overrides) > 1:
        raise ConfigError("Set only one of --query, --query-file, or --table.")


if __name__ == "__main__":
    raise SystemExit(main())
