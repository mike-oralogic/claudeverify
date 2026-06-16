from __future__ import annotations

import re

from .config import ConfigError, ExportSettings

_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_$#]*$")


def build_select_sql(settings: ExportSettings) -> str:
    if settings.query:
        return _strip_trailing_semicolon(settings.query)

    if not settings.table:
        raise ConfigError("export.table is required when export.query is not set.")

    table = _qualified_identifier(settings.table, "export.table")
    columns = ", ".join(_identifier(column, "export.columns") for column in settings.columns)
    if not columns:
        columns = "*"

    sql = f"select {columns} from {table}"
    if settings.where:
        sql += f" where {settings.where.strip()}"
    if settings.order_by:
        sql += f" order by {settings.order_by.strip()}"
    return sql


def normalize_column_name(name: str, column_name_case: str) -> str:
    if column_name_case == "lower":
        return name.lower()
    if column_name_case == "upper":
        return name.upper()
    return name


def _identifier(value: str, field_name: str) -> str:
    if not _IDENTIFIER.match(value):
        raise ConfigError(
            f"{field_name} contains unsupported identifier {value!r}. "
            "Use export.query for quoted or expression-based SQL."
        )
    return value


def _qualified_identifier(value: str, field_name: str) -> str:
    parts = value.split(".")
    if not 1 <= len(parts) <= 2:
        raise ConfigError(f"{field_name} must be TABLE or OWNER.TABLE.")
    return ".".join(_identifier(part, field_name) for part in parts)


def _strip_trailing_semicolon(query: str) -> str:
    stripped = query.strip()
    while stripped.endswith(";"):
        stripped = stripped[:-1].rstrip()
    return stripped
