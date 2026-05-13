"""Oracle database connection management."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Generator

from .config import DBConfig

logger = logging.getLogger(__name__)


def _oracledb():
    """Lazily import oracledb so unit tests that don't need a live DB can run."""
    import oracledb
    return oracledb


class OracleConnection:
    """Thin wrapper around an oracledb connection with convenience helpers."""

    def __init__(self, cfg: DBConfig, label: str = "db") -> None:
        self._cfg = cfg
        self._label = label
        self._conn: Any = None

    def connect(self) -> None:
        ora = _oracledb()
        dsn = self._cfg.get_dsn()
        logger.debug("Connecting to %s (%s)", self._label, dsn)
        self._conn = ora.connect(user=self._cfg.user, password=self._cfg.password, dsn=dsn)
        self._conn.outputtypehandler = _make_lob_handler(ora)
        logger.info("Connected to %s: %s", self._label, dsn)

    def disconnect(self) -> None:
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    @property
    def connection(self) -> Any:
        if self._conn is None:
            raise RuntimeError(f"Not connected to {self._label}. Call connect() first.")
        return self._conn

    def cursor(self) -> Any:
        return self.connection.cursor()

    def __enter__(self) -> "OracleConnection":
        self.connect()
        return self

    def __exit__(self, *_) -> None:
        self.disconnect()

    def server_version(self) -> str:
        cur = self.cursor()
        try:
            cur.execute("SELECT BANNER FROM V$VERSION WHERE ROWNUM = 1")
            row = cur.fetchone()
            return row[0] if row else "unknown"
        finally:
            cur.close()

    def fetch_batched(self, sql: str, params: dict | None = None,
                      batch_size: int = 10_000) -> Generator[list, None, None]:
        """Yield lists of rows in batches to limit memory usage."""
        cur = self.cursor()
        cur.arraysize = batch_size
        try:
            cur.execute(sql, params or {})
            while True:
                rows = cur.fetchmany(batch_size)
                if not rows:
                    break
                yield rows
        finally:
            cur.close()


def _make_lob_handler(ora: Any):
    """Return an outputtypehandler that streams CLOB/BLOB as native Python types."""
    def handler(cursor, metadata):
        if metadata.type_code in (ora.DB_TYPE_CLOB, ora.DB_TYPE_NCLOB):
            return cursor.var(ora.DB_TYPE_LONG, arraysize=cursor.arraysize)
        if metadata.type_code == ora.DB_TYPE_BLOB:
            return cursor.var(ora.DB_TYPE_LONG_RAW, arraysize=cursor.arraysize)
    return handler


@contextmanager
def open_connection(cfg: DBConfig, label: str = "db") -> Generator[OracleConnection, None, None]:
    conn = OracleConnection(cfg, label)
    conn.connect()
    try:
        yield conn
    finally:
        conn.disconnect()
