"""Oracle schema introspection: primary keys, column metadata."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .connection import OracleConnection

logger = logging.getLogger(__name__)


@dataclass
class ColumnInfo:
    name: str
    data_type: str
    nullable: bool
    position: int


@dataclass
class TableMeta:
    schema: str
    table_name: str
    primary_keys: list[str]
    columns: list[ColumnInfo]

    @property
    def non_pk_columns(self) -> list[ColumnInfo]:
        pk_set = set(self.primary_keys)
        return [c for c in self.columns if c.name not in pk_set]

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]


_PK_QUERY = """
SELECT cols.column_name
FROM   all_constraints cons
JOIN   all_cons_columns cols
       ON  cols.constraint_name = cons.constraint_name
       AND cols.owner           = cons.owner
WHERE  cons.constraint_type = 'P'
  AND  cons.owner      = UPPER(:schema)
  AND  cons.table_name = UPPER(:table)
ORDER BY cols.position
"""

_COLS_QUERY = """
SELECT column_name, data_type, nullable, column_id
FROM   all_tab_columns
WHERE  owner      = UPPER(:schema)
  AND  table_name = UPPER(:table)
ORDER BY column_id
"""


def fetch_table_meta(conn: OracleConnection, table_name: str,
                     schema: str | None = None) -> TableMeta:
    resolved_schema = (schema or conn.connection.username).upper()
    resolved_table = table_name.upper()
    cur = conn.cursor()
    try:
        cur.execute(_PK_QUERY, {"schema": resolved_schema, "table": resolved_table})
        primary_keys = [r[0] for r in cur.fetchall()]
        cur.execute(_COLS_QUERY, {"schema": resolved_schema, "table": resolved_table})
        col_rows = cur.fetchall()
    finally:
        cur.close()

    if not col_rows:
        raise ValueError(f"Table {resolved_schema}.{resolved_table} not found or has no columns.")
    if not primary_keys:
        raise ValueError(f"Table {resolved_schema}.{resolved_table} has no primary key.")

    columns = [ColumnInfo(name=r[0], data_type=r[1], nullable=(r[2] == "Y"),
                          position=r[3]) for r in col_rows]
    return TableMeta(schema=resolved_schema, table_name=resolved_table,
                     primary_keys=primary_keys, columns=columns)


def build_select_sql(meta: TableMeta,
                     exclude_columns: list[str] | None = None) -> tuple[str, list[str]]:
    excluded = {c.upper() for c in (exclude_columns or [])}
    selected = [c.name for c in meta.columns if c.name not in excluded]
    pk_order = ", ".join(meta.primary_keys)
    col_list = ", ".join(selected)
    sql = f"SELECT {col_list} FROM {meta.schema}.{meta.table_name} ORDER BY {pk_order}"
    return sql, selected
