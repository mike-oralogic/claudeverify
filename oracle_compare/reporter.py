"""Report generation: HTML, CSV, and JSON output."""

from __future__ import annotations

import csv
import datetime
import json
import logging
from pathlib import Path
from typing import Any

from .comparator import ComparisonResult, DiffType, RowDiff, TableResult

logger = logging.getLogger(__name__)
_TS_FMT = "%Y%m%d_%H%M%S"


class _JSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (datetime.date, datetime.datetime)):
            return obj.isoformat()
        if hasattr(obj, "__float__"):
            return float(obj)
        return super().default(obj)


def _fmt(v):
    if v is None:
        return "NULL"
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    return str(v)


def _pk_label(pk):
    return ", ".join(f"{k}={_fmt(v)}" for k, v in pk.items())


def _ts():
    return datetime.datetime.now().strftime(_TS_FMT)


def write_json(result: ComparisonResult, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"comparison_{_ts()}.json"
    data = {
        "generated_at": datetime.datetime.now().isoformat(),
        "elapsed_seconds": round(result.elapsed_seconds, 2),
        "summary": {
            "total_tables": result.total_tables,
            "tables_in_sync": result.tables_in_sync,
            "tables_out_of_sync": result.tables_out_of_sync,
            "tables_errored": result.tables_errored,
        },
        "tables": [_tbl_dict(t) for t in result.tables],
    }
    path.write_text(json.dumps(data, indent=2, cls=_JSONEncoder), encoding="utf-8")
    return path


def _tbl_dict(t: TableResult) -> dict:
    d = {
        "table": f"{t.schema}.{t.table_name}", "in_sync": t.is_in_sync,
        "source_row_count": t.source_row_count, "target_row_count": t.target_row_count,
        "matching_rows": t.matching_rows, "missing_in_target": t.missing_in_target,
        "missing_in_source": t.missing_in_source, "modified_rows": t.modified_rows,
        "elapsed_seconds": round(t.elapsed_seconds, 2),
    }
    if t.error:
        d["error"] = t.error
    d["diffs"] = [_diff_dict(r) for r in t.diffs if r.diff_type != DiffType.MATCHING]
    return d


def _diff_dict(r: RowDiff) -> dict:
    d: dict = {"type": r.diff_type.value, "pk": r.pk_values}
    if r.diff_type == DiffType.MODIFIED:
        d["column_diffs"] = [{"column": cd.column, "source": cd.source_value,
                               "target": cd.target_value} for cd in r.column_diffs]
    if r.source_row:
        d["source_row"] = r.source_row
    if r.target_row:
        d["target_row"] = r.target_row
    return d


def write_csv(result: ComparisonResult, output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = _ts()
    paths = []
    for table in result.tables:
        safe = f"{table.schema}_{table.table_name}".replace(" ", "_")
        path = output_dir / f"comparison_{safe}_{ts}.csv"
        discrepant = [d for d in table.diffs if d.diff_type != DiffType.MATCHING]
        if not discrepant:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerows([
                    ["table", "status", "source_rows", "target_rows"],
                    [f"{table.schema}.{table.table_name}", "IN_SYNC",
                     table.source_row_count, table.target_row_count],
                ])
            paths.append(path)
            continue
        all_cols: list[str] = []
        for diff in discrepant:
            for col in (diff.source_row or diff.target_row or {}):
                if col not in all_cols:
                    all_cols.append(col)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["diff_type", "pk_values"]
                       + [f"SRC_{c}" for c in all_cols]
                       + [f"TGT_{c}" for c in all_cols]
                       + ["differing_columns"])
            for diff in discrepant:
                sr = diff.source_row or {}
                tr = diff.target_row or {}
                w.writerow(
                    [diff.diff_type.value, _pk_label(diff.pk_values)]
                    + [_fmt(sr.get(c)) for c in all_cols]
                    + [_fmt(tr.get(c)) for c in all_cols]
                    + [";".join(cd.column for cd in diff.column_diffs)]
                )
        paths.append(path)
    return paths


_HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Oracle DB Comparison Report</title>
<style>
  body{{font-family:Arial,sans-serif;margin:20px;background:#f5f5f5;color:#333}}
  h1{{color:#1a1a2e}}h2{{margin-top:30px}}
  .summary-box{{display:flex;gap:16px;flex-wrap:wrap;margin:16px 0}}
  .card{{background:white;border-radius:8px;padding:16px 24px;box-shadow:0 2px 4px rgba(0,0,0,.1);min-width:140px;text-align:center}}
  .card .number{{font-size:2em;font-weight:bold}}
  .card.ok{{border-top:4px solid #27ae60}}.card.warn{{border-top:4px solid #e67e22}}
  .card.err{{border-top:4px solid #e74c3c}}.card.info{{border-top:4px solid #2980b9}}
  table{{width:100%;border-collapse:collapse;background:white;border-radius:8px;overflow:hidden;box-shadow:0 2px 4px rgba(0,0,0,.1);margin-bottom:24px}}
  th{{background:#1a1a2e;color:white;padding:10px 14px;text-align:left}}
  td{{padding:8px 14px;border-bottom:1px solid #eee;font-size:.9em;vertical-align:top}}
  .badge{{display:inline-block;padding:2px 8px;border-radius:12px;font-size:.8em;font-weight:bold}}
  .badge-ok{{background:#d5f5e3;color:#1e8449}}.badge-warn{{background:#fef9e7;color:#d68910}}
  .badge-err{{background:#fdedec;color:#c0392b}}.badge-info{{background:#eaf4fb;color:#1a6fa8}}
  .diff-type-MISSING_IN_TARGET{{background:#fdedec}}
  .diff-type-MISSING_IN_SOURCE{{background:#eaf4fb}}
  .diff-type-MODIFIED{{background:#fef9e7}}
  details{{margin-bottom:12px}}
  summary{{cursor:pointer;font-weight:bold;padding:6px;background:#ecf0f1;border-radius:4px}}
  .col-diff{{font-family:monospace;font-size:.85em}}.col-diff td{{padding:3px 8px}}
  .val-src{{color:#c0392b}}.val-tgt{{color:#1e8449}}
  .meta{{color:#666;font-size:.85em;margin-bottom:8px}}
</style>
</head>
<body>
<h1>Oracle DB Comparison Report</h1>
<p class="meta">Generated: {generated_at} &nbsp;|&nbsp; Elapsed: {elapsed:.1f}s</p>
<div class="summary-box">
  <div class="card info"><div class="number">{total_tables}</div><div>Tables</div></div>
  <div class="card ok"><div class="number">{in_sync}</div><div>In Sync</div></div>
  <div class="card warn"><div class="number">{out_of_sync}</div><div>Out of Sync</div></div>
  <div class="card err"><div class="number">{errored}</div><div>Errors</div></div>
</div>
<h2>Table Summary</h2>
<table>
  <tr><th>Table</th><th>Status</th><th>Src Rows</th><th>Tgt Rows</th>
      <th>Miss&rarr;Tgt</th><th>Miss&larr;Src</th><th>Modified</th><th>Elapsed</th></tr>
  {summary_rows}
</table>
{table_details}
</body></html>
"""


def _badge(text, kind):
    return f'<span class="badge badge-{kind}">{text}</span>'


def _status_badge(t):
    if t.error:      return _badge("ERROR", "err")
    if t.is_in_sync: return _badge("IN SYNC", "ok")
    return _badge("OUT OF SYNC", "warn")


def write_html(result: ComparisonResult, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"comparison_{_ts()}.html"
    summary_rows = "".join(
        f"<tr><td>{t.schema}.{t.table_name}</td><td>{_status_badge(t)}</td>"
        f"<td>{t.source_row_count}</td><td>{t.target_row_count}</td>"
        f"<td>{t.missing_in_target}</td><td>{t.missing_in_source}</td>"
        f"<td>{t.modified_rows}</td><td>{t.elapsed_seconds:.1f}s</td></tr>"
        for t in result.tables
    )
    details = []
    for t in result.tables:
        discrepant = [d for d in t.diffs if d.diff_type != DiffType.MATCHING]
        if not discrepant:
            body = "<p>No discrepancies found.</p>"
        else:
            rows_html = ""
            for diff in discrepant:
                col_html = ""
                if diff.column_diffs:
                    inner = "".join(
                        f"<tr><td>{cd.column}</td>"
                        f"<td class='val-src'>{_fmt(cd.source_value)}</td>"
                        f"<td class='val-tgt'>{_fmt(cd.target_value)}</td></tr>"
                        for cd in diff.column_diffs
                    )
                    col_html = (
                        f"<details><summary>{len(diff.column_diffs)} column(s) differ</summary>"
                        f"<table class='col-diff'><tr><th>Column</th><th>Source</th>"
                        f"<th>Target</th></tr>{inner}</table></details>"
                    )
                rows_html += (
                    f'<tr class="diff-type-{diff.diff_type.value}">'
                    f"<td>{_badge(diff.diff_type.value.replace('_',' '), 'warn')}</td>"
                    f"<td>{_pk_label(diff.pk_values)}</td>"
                    f"<td>{col_html}</td></tr>"
                )
            body = (f"<table><tr><th>Type</th><th>Primary Key</th>"
                    f"<th>Column Differences</th></tr>{rows_html}</table>")
        details.append(
            f"<h2>Table: {t.schema}.{t.table_name}</h2>"
            f"<p class='meta'>Source rows: {t.source_row_count} | "
            f"Target rows: {t.target_row_count} | Elapsed: {t.elapsed_seconds:.1f}s</p>"
            + (f'<p class="badge badge-err">Error: {t.error}</p>' if t.error else "")
            + body
        )
    html = _HTML.format(
        generated_at=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        elapsed=result.elapsed_seconds,
        total_tables=result.total_tables,
        in_sync=result.tables_in_sync,
        out_of_sync=result.tables_out_of_sync,
        errored=result.tables_errored,
        summary_rows=summary_rows,
        table_details="".join(details),
    )
    path.write_text(html, encoding="utf-8")
    return path


def write_reports(result, formats, output_dir) -> dict:
    written = {}
    for fmt in formats:
        f = fmt.lower().strip()
        if f == "json":   written["json"] = [write_json(result, output_dir)]
        elif f == "csv":  written["csv"]  = write_csv(result, output_dir)
        elif f == "html": written["html"] = [write_html(result, output_dir)]
    return written
