"""Command-line interface for the Oracle DB comparison tool."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import click
from tabulate import tabulate

from .comparator import run_comparison
from .config import TableConfig, load_config
from .reporter import write_reports


def _configure_logging(verbosity: int) -> None:
    level = {0: logging.WARNING, 1: logging.INFO}.get(verbosity, logging.DEBUG)
    logging.basicConfig(format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
                        datefmt="%H:%M:%S", level=level)
    if verbosity < 2:
        logging.getLogger("oracledb").setLevel(logging.WARNING)


@click.group()
def main() -> None:
    """Oracle row-level database comparison tool."""


@main.command()
@click.option("-c", "--config", required=True,
              type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("-t", "--table", "extra_tables", multiple=True, metavar="[SCHEMA.]TABLE")
@click.option("--format", "formats", multiple=True,
              type=click.Choice(["html", "csv", "json"], case_sensitive=False))
@click.option("-o", "--output-dir", type=click.Path(file_okay=False, path_type=Path), default=None)
@click.option("--batch-size", type=int, default=None)
@click.option("-v", "--verbose", count=True)
def compare(config, extra_tables, formats, output_dir, batch_size, verbose):
    """Compare two Oracle databases and produce a discrepancy report."""
    _configure_logging(verbose)
    cfg = load_config(config)
    if extra_tables:
        cfg.comparison.tables = [
            TableConfig(name=s.split(".", 1)[1], schema=s.split(".", 1)[0])
            if "." in s else TableConfig(name=s)
            for s in extra_tables
        ]
    if formats:    cfg.report.formats        = list(formats)
    if output_dir: cfg.report.output_dir     = output_dir
    if batch_size: cfg.comparison.batch_size = batch_size
    if not cfg.comparison.tables:
        click.echo("No tables specified.", err=True); sys.exit(1)
    click.echo(f"Comparing {len(cfg.comparison.tables)} table(s)...")
    result = run_comparison(cfg)
    rows = [
        [f"{t.schema}.{t.table_name}",
         "ERROR" if t.error else ("IN SYNC" if t.is_in_sync else "OUT OF SYNC"),
         t.source_row_count, t.target_row_count,
         t.missing_in_target, t.missing_in_source, t.modified_rows,
         f"{t.elapsed_seconds:.1f}s"]
        for t in result.tables
    ]
    click.echo("\n" + tabulate(rows,
        headers=["Table", "Status", "Src Rows", "Tgt Rows",
                 "Miss->Tgt", "Miss<-Src", "Modified", "Elapsed"],
        tablefmt="simple"))
    click.echo(f"\nSummary: {result.total_tables} table(s) | "
               f"{result.tables_in_sync} in sync | "
               f"{result.tables_out_of_sync} out of sync | "
               f"{result.tables_errored} error(s) | "
               f"{result.elapsed_seconds:.1f}s total")
    written = write_reports(result, cfg.report.formats, cfg.report.output_dir)
    if written:
        click.echo("\nReports written:")
        for fmt, paths in written.items():
            for p in paths:
                click.echo(f"  [{fmt.upper()}] {p}")
    if result.tables_out_of_sync or result.tables_errored:
        sys.exit(2)


@main.command("verify-connection")
@click.option("-c", "--config", required=True,
              type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("-v", "--verbose", count=True)
def verify_connection(config, verbose):
    """Test connectivity to both Oracle databases."""
    _configure_logging(verbose)
    cfg = load_config(config)
    from .connection import open_connection
    for label, db_cfg in [("source", cfg.source), ("target", cfg.target)]:
        try:
            with open_connection(db_cfg, label) as conn:
                click.echo(f"[{label}] OK -- {conn.server_version()}")
        except Exception as exc:
            click.echo(f"[{label}] FAILED -- {exc}", err=True); sys.exit(1)


@main.command("list-tables")
@click.option("-c", "--config", required=True,
              type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--schema", default=None)
@click.option("--db", type=click.Choice(["source", "target"]), default="source")
@click.option("-v", "--verbose", count=True)
def list_tables(config, schema, db, verbose):
    """List tables visible to the connecting user."""
    _configure_logging(verbose)
    cfg = load_config(config)
    from .connection import open_connection
    db_cfg = cfg.source if db == "source" else cfg.target
    sf = f"AND t.owner = UPPER('{schema}')" if schema else ""
    sql = f"""
    SELECT t.owner, t.table_name,
           LISTAGG(c.column_name, ', ') WITHIN GROUP (ORDER BY c.position) AS pk_cols
    FROM   all_tables t
    LEFT JOIN all_constraints con ON con.owner=t.owner AND con.table_name=t.table_name
           AND con.constraint_type='P'
    LEFT JOIN all_cons_columns c ON c.owner=con.owner AND c.constraint_name=con.constraint_name
    WHERE  t.owner NOT IN ('SYS','SYSTEM','OUTLN','DBSNMP','APPQOSSYS','AUDSYS',
           'CTXSYS','DVSYS','MDSYS','OJVMSYS','OLAPSYS','ORDDATA','ORDSYS',
           'WMSYS','XDB','XS$NULL') {sf}
    GROUP BY t.owner, t.table_name ORDER BY t.owner, t.table_name
    """
    with open_connection(db_cfg, db) as conn:
        cur = conn.cursor(); cur.execute(sql); rows = cur.fetchall(); cur.close()
    if not rows:
        click.echo("No tables found."); return
    click.echo(tabulate(rows, headers=["Schema", "Table", "Primary Keys"], tablefmt="simple"))


if __name__ == "__main__":
    main()
