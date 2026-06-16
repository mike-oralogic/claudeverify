from __future__ import annotations

from dataclasses import dataclass, field, replace
import os
from pathlib import Path
from typing import Any, Literal

NumberFallback = Literal["string", "float"]
ColumnNameCase = Literal["preserve", "lower", "upper"]


class ConfigError(ValueError):
    """Raised when the export configuration is missing or invalid."""


@dataclass(frozen=True)
class OracleSettings:
    user: str | None = None
    password: str | None = None
    dsn: str | None = None
    host: str | None = None
    port: int = 1521
    service_name: str | None = None
    sid: str | None = None
    thick_mode: bool = False
    lib_dir: str | None = None
    config_dir: str | None = None
    wallet_location: str | None = None
    wallet_password: str | None = None
    arraysize: int = 10_000
    prefetchrows: int = 10_000
    fetch_decimals: bool = True
    fetch_lobs_as_strings: bool = True


@dataclass(frozen=True)
class S3Settings:
    region: str | None = None
    endpoint_override: str | None = None
    scheme: str = "https"
    access_key: str | None = None
    secret_key: str | None = None
    session_token: str | None = None
    anonymous: bool = False
    role_arn: str | None = None
    session_name: str | None = None
    external_id: str | None = None
    background_writes: bool = True


@dataclass(frozen=True)
class ExportSettings:
    output_uri: str
    query: str | None = None
    table: str | None = None
    columns: list[str] = field(default_factory=list)
    where: str | None = None
    order_by: str | None = None
    rows_per_fetch: int = 10_000
    rows_per_file: int = 1_000_000
    row_group_size: int | None = None
    compression: str = "zstd"
    part_prefix: str = "part"
    column_name_case: ColumnNameCase = "preserve"
    unconstrained_number_as: NumberFallback = "string"
    json_as_string: bool = True
    empty_file: bool = True


@dataclass(frozen=True)
class AppConfig:
    oracle: OracleSettings
    s3: S3Settings
    export: ExportSettings


def load_config(path: str | Path) -> AppConfig:
    try:
        import yaml
    except ImportError as exc:
        raise ConfigError("PyYAML is required to load YAML config files.") from exc

    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ConfigError("Config root must be a mapping.")
    expanded = _expand_env(raw)
    return parse_config(expanded)


def parse_config(raw: dict[str, Any]) -> AppConfig:
    oracle_raw = _mapping(raw.get("oracle"), "oracle")
    s3_raw = _mapping(raw.get("s3", {}), "s3")
    export_raw = _mapping(raw.get("export"), "export")

    oracle = OracleSettings(**_known_fields(OracleSettings, oracle_raw))
    s3 = S3Settings(**_known_fields(S3Settings, s3_raw))
    export = ExportSettings(**_known_fields(ExportSettings, export_raw))

    _validate_oracle(oracle)
    _validate_s3(s3)
    _validate_export(export)
    return AppConfig(oracle=oracle, s3=s3, export=export)


def with_overrides(
    config: AppConfig,
    *,
    query: str | None = None,
    output_uri: str | None = None,
    table: str | None = None,
) -> AppConfig:
    export = config.export
    if query:
        export = replace(export, query=query, table=None)
    if table:
        export = replace(export, table=table, query=None)
    if output_uri:
        export = replace(export, output_uri=output_uri)
    _validate_export(export)
    return replace(config, export=export)


def _validate_oracle(settings: OracleSettings) -> None:
    if not settings.dsn:
        if not settings.host:
            raise ConfigError("oracle.dsn or oracle.host is required.")
        if not (settings.service_name or settings.sid):
            raise ConfigError("oracle.service_name or oracle.sid is required when oracle.dsn is omitted.")
    if settings.service_name and settings.sid:
        raise ConfigError("Set only one of oracle.service_name or oracle.sid.")
    if settings.arraysize <= 0:
        raise ConfigError("oracle.arraysize must be greater than zero.")
    if settings.prefetchrows <= 0:
        raise ConfigError("oracle.prefetchrows must be greater than zero.")


def _validate_s3(settings: S3Settings) -> None:
    if settings.anonymous and any([settings.access_key, settings.secret_key, settings.role_arn]):
        raise ConfigError("s3.anonymous cannot be combined with explicit credentials or role_arn.")
    if bool(settings.access_key) != bool(settings.secret_key):
        raise ConfigError("s3.access_key and s3.secret_key must be supplied together.")


def _validate_export(settings: ExportSettings) -> None:
    if not settings.output_uri.startswith("s3://"):
        raise ConfigError("export.output_uri must be an s3:// URI.")
    if bool(settings.query) == bool(settings.table):
        raise ConfigError("Set exactly one of export.query or export.table.")
    if settings.rows_per_fetch <= 0:
        raise ConfigError("export.rows_per_fetch must be greater than zero.")
    if settings.rows_per_file <= 0:
        raise ConfigError("export.rows_per_file must be greater than zero.")
    if settings.row_group_size is not None and settings.row_group_size <= 0:
        raise ConfigError("export.row_group_size must be greater than zero when set.")
    if not isinstance(settings.columns, list) or not all(
        isinstance(column, str) for column in settings.columns
    ):
        raise ConfigError("export.columns must be a list of strings.")
    if settings.column_name_case not in {"preserve", "lower", "upper"}:
        raise ConfigError("export.column_name_case must be preserve, lower, or upper.")
    if settings.unconstrained_number_as not in {"string", "float"}:
        raise ConfigError("export.unconstrained_number_as must be string or float.")
    if not settings.part_prefix:
        raise ConfigError("export.part_prefix cannot be empty.")


def _expand_env(value: Any) -> Any:
    if isinstance(value, str):
        return os.path.expandvars(value)
    if isinstance(value, list):
        return [_expand_env(item) for item in value]
    if isinstance(value, dict):
        return {key: _expand_env(item) for key, item in value.items()}
    return value


def _mapping(value: Any, name: str) -> dict[str, Any]:
    if value is None:
        raise ConfigError(f"{name} section is required.")
    if not isinstance(value, dict):
        raise ConfigError(f"{name} section must be a mapping.")
    return value


def _known_fields(cls: type[Any], values: dict[str, Any]) -> dict[str, Any]:
    names = cls.__dataclass_fields__.keys()  # type: ignore[attr-defined]
    unknown = sorted(set(values) - set(names))
    if unknown:
        joined = ", ".join(unknown)
        raise ConfigError(f"Unknown {cls.__name__} setting(s): {joined}.")
    return values
