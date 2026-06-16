from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from typing import Any, Callable, Sequence

from .config import ConfigError, ExportSettings
from .sql import normalize_column_name

Normalizer = Callable[[Any], Any]


@dataclass(frozen=True)
class ColumnPlan:
    source_name: str
    output_name: str
    arrow_type: Any
    normalizer: Normalizer


def build_column_plans(description: Sequence[Any], export: ExportSettings, oracledb_module: Any):
    import pyarrow as pa

    plans: list[ColumnPlan] = []
    output_names: set[str] = set()
    for item in description:
        name = str(_metadata_value(item, "name", 0))
        type_code = _metadata_value(item, "type_code", 1)
        precision = _optional_int(_metadata_value(item, "precision", 4))
        scale = _optional_int(_metadata_value(item, "scale", 5))
        output_name = normalize_column_name(name, export.column_name_case)
        if output_name in output_names:
            raise ConfigError(
                f"Duplicate output column name {output_name!r}. "
                "Use export.column_name_case: preserve or alias the column in export.query."
            )
        output_names.add(output_name)
        arrow_type, normalizer = _arrow_type_and_normalizer(
            type_code=type_code,
            precision=precision,
            scale=scale,
            export=export,
            oracledb=oracledb_module,
            pa=pa,
        )
        plans.append(
            ColumnPlan(
                source_name=name,
                output_name=output_name,
                arrow_type=arrow_type,
                normalizer=normalizer,
            )
        )
    return plans


def schema_from_plans(plans: Sequence[ColumnPlan]):
    import pyarrow as pa

    return pa.schema([pa.field(plan.output_name, plan.arrow_type) for plan in plans])


def rows_to_table(rows: Sequence[Sequence[Any]], plans: Sequence[ColumnPlan]):
    import pyarrow as pa

    schema = schema_from_plans(plans)
    arrays = []
    for index, plan in enumerate(plans):
        values = [plan.normalizer(row[index]) for row in rows]
        arrays.append(pa.array(values, type=plan.arrow_type))
    return pa.Table.from_arrays(arrays, schema=schema)


def _arrow_type_and_normalizer(
    *,
    type_code: Any,
    precision: int | None,
    scale: int | None,
    export: ExportSettings,
    oracledb: Any,
    pa: Any,
) -> tuple[Any, Normalizer]:
    if _is_type(oracledb, type_code, "DB_TYPE_NUMBER", "DB_TYPE_BINARY_INTEGER"):
        if precision and scale is not None and scale >= 0:
            decimal_precision = min(max(precision, scale + 1, 1), 38)
            return pa.decimal128(decimal_precision, scale), _decimal_value
        if export.unconstrained_number_as == "float":
            return pa.float64(), _float_value
        return pa.string(), _string_value

    if _is_type(oracledb, type_code, "DB_TYPE_BINARY_FLOAT"):
        return pa.float32(), _float_value
    if _is_type(oracledb, type_code, "DB_TYPE_BINARY_DOUBLE"):
        return pa.float64(), _float_value
    if _is_type(oracledb, type_code, "DB_TYPE_BOOLEAN"):
        return pa.bool_(), _identity
    if _is_type(oracledb, type_code, "DB_TYPE_RAW", "DB_TYPE_LONG_RAW", "DB_TYPE_BLOB"):
        return pa.binary(), _bytes_value
    if _is_type(
        oracledb,
        type_code,
        "DB_TYPE_CHAR",
        "DB_TYPE_NCHAR",
        "DB_TYPE_VARCHAR",
        "DB_TYPE_NVARCHAR",
        "DB_TYPE_LONG",
        "DB_TYPE_CLOB",
        "DB_TYPE_NCLOB",
        "DB_TYPE_ROWID",
        "DB_TYPE_UROWID",
    ):
        return pa.string(), _string_or_lob_value
    if _is_type(oracledb, type_code, "DB_TYPE_DATE"):
        return pa.timestamp("s"), _identity
    if _is_type(oracledb, type_code, "DB_TYPE_TIMESTAMP"):
        return pa.timestamp("ns"), _identity
    if _is_type(oracledb, type_code, "DB_TYPE_TIMESTAMP_TZ", "DB_TYPE_TIMESTAMP_LTZ"):
        return pa.timestamp("ns", tz="UTC"), _identity
    if _is_type(oracledb, type_code, "DB_TYPE_JSON") and export.json_as_string:
        return pa.string(), _json_value
    return pa.string(), _string_or_lob_value


def _metadata_value(item: Any, attr: str, index: int) -> Any:
    if hasattr(item, attr):
        return getattr(item, attr)
    return item[index]


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _is_type(oracledb: Any, type_code: Any, *names: str) -> bool:
    for name in names:
        if hasattr(oracledb, name) and type_code == getattr(oracledb, name):
            return True
    return False


def _identity(value: Any) -> Any:
    return value


def _decimal_value(value: Any) -> Decimal | None:
    if value is None or isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _float_value(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


def _string_value(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _string_or_lob_value(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "read"):
        value = value.read()
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


def _bytes_value(value: Any) -> bytes | None:
    if value is None:
        return None
    if hasattr(value, "read"):
        value = value.read()
    if isinstance(value, memoryview):
        return value.tobytes()
    return bytes(value)


def _json_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value, default=str, separators=(",", ":"), sort_keys=True)
