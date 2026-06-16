from __future__ import annotations

from collections.abc import Iterator
from types import TracebackType
from typing import Any

from .arrow import ColumnPlan, build_column_plans, rows_to_table, schema_from_plans
from .config import ConfigError, OracleSettings, ExportSettings


def connect(settings: OracleSettings):
    oracledb = _import_oracledb()
    _configure_driver(oracledb, settings)

    dsn = settings.dsn
    if not dsn:
        dsn = oracledb.makedsn(
            settings.host,
            settings.port,
            service_name=settings.service_name,
            sid=settings.sid,
        )

    kwargs: dict[str, Any] = {
        "user": settings.user,
        "password": settings.password,
        "dsn": dsn,
    }
    for key in ("config_dir", "wallet_location", "wallet_password"):
        value = getattr(settings, key)
        if value:
            kwargs[key] = value
    return oracledb.connect(**kwargs)


class OracleArrowReader:
    def __init__(self, connection: Any, sql: str, oracle: OracleSettings, export: ExportSettings):
        self.connection = connection
        self.sql = sql
        self.oracle = oracle
        self.export = export
        self.cursor: Any | None = None
        self.column_plans: list[ColumnPlan] = []
        self.schema: Any | None = None
        self._oracledb = _import_oracledb()

    def __enter__(self) -> "OracleArrowReader":
        cursor = self.connection.cursor()
        cursor.arraysize = self.export.rows_per_fetch
        cursor.prefetchrows = self.oracle.prefetchrows
        cursor.execute(self.sql)
        if cursor.description is None:
            raise ConfigError("The configured SQL did not return a result set.")
        self.cursor = cursor
        self.column_plans = build_column_plans(cursor.description, self.export, self._oracledb)
        self.schema = schema_from_plans(self.column_plans)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self.cursor is not None:
            self.cursor.close()

    def batches(self) -> Iterator[Any]:
        if self.cursor is None:
            raise RuntimeError("OracleArrowReader must be entered before reading batches.")
        while True:
            rows = self.cursor.fetchmany(self.export.rows_per_fetch)
            if not rows:
                return
            yield rows_to_table(rows, self.column_plans)


def _configure_driver(oracledb: Any, settings: OracleSettings) -> None:
    if settings.thick_mode:
        init_kwargs = {}
        if settings.lib_dir:
            init_kwargs["lib_dir"] = settings.lib_dir
        if settings.config_dir:
            init_kwargs["config_dir"] = settings.config_dir
        oracledb.init_oracle_client(**init_kwargs)

    oracledb.defaults.arraysize = settings.arraysize
    oracledb.defaults.prefetchrows = settings.prefetchrows
    oracledb.defaults.fetch_decimals = settings.fetch_decimals
    oracledb.defaults.fetch_lobs = not settings.fetch_lobs_as_strings


def _import_oracledb():
    try:
        import oracledb
    except ImportError as exc:
        raise RuntimeError(
            "The 'oracledb' package is required. Install this project with its runtime "
            "dependencies before running an export."
        ) from exc
    return oracledb
