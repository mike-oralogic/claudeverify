# Oracle S3 Parquet Exporter

Python CLI utility for streaming Oracle Database query results to Amazon S3 as Parquet part files.

The exporter is built for large extracts: it fetches rows from Oracle in batches, converts each batch to Arrow, and writes rotating Parquet files directly to S3.

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

For Oracle Database 19c, the default python-oracledb thin mode is usually enough. Set `oracle.thick_mode: true` only when you need Oracle Client features such as a specific network stack or local client configuration.

## Configure

Copy `config.example.yaml` to `config.yaml` and fill in the connection details. Environment variables in the file are expanded, so secrets can stay out of the repo.

```yaml
oracle:
  user: ${ORACLE_USER}
  password: ${ORACLE_PASSWORD}
  dsn: mydbhost.example.com:1521/myservice

s3:
  region: us-east-1

export:
  table: HR.EMPLOYEES
  output_uri: s3://my-bucket/oracle/hr/employees
```

Run a dry check:

```powershell
oracle-s3-parquet-export --config config.yaml --dry-run
```

Run the export:

```powershell
oracle-s3-parquet-export --config config.yaml
```

The output will look like:

```text
s3://my-bucket/oracle/hr/employees/part-00000.parquet
s3://my-bucket/oracle/hr/employees/part-00001.parquet
```

## Query Mode

Use `export.query` for custom SQL:

```yaml
export:
  query: |
    select employee_id, first_name, last_name, hire_date
    from hr.employees
    where hire_date >= date '2020-01-01'
  output_uri: s3://my-bucket/oracle/hr/recent-employees
```

Or pass a file at runtime:

```powershell
oracle-s3-parquet-export --config config.yaml --query-file queries/employees.sql
```

## Table Mode

Use `export.table` for a simple full-table or filtered extract:

```yaml
export:
  table: HR.EMPLOYEES
  columns:
    - EMPLOYEE_ID
    - FIRST_NAME
    - LAST_NAME
  where: DEPARTMENT_ID = 50
  order_by: EMPLOYEE_ID
  output_uri: s3://my-bucket/oracle/hr/employees
```

Table and column identifiers are validated. Use query mode for quoted identifiers, joins, expressions, optimizer hints, or bind-like logic.

## Type Notes

- Oracle `NUMBER(p,s)` columns are written as Arrow decimal values.
- Unconstrained Oracle `NUMBER` columns default to strings to avoid silent precision loss. Set `export.unconstrained_number_as: float` if approximate numeric output is acceptable.
- CLOB/NCLOB values are fetched as strings by default.
- BLOB/RAW values are written as binary Parquet columns.
- JSON columns default to compact JSON strings for predictable Parquet schemas.

## S3 Credentials

If `s3.access_key` and `s3.secret_key` are omitted, PyArrow uses the normal AWS credential chain, such as environment variables, profile configuration, container credentials, or instance role credentials.

For S3-compatible storage:

```yaml
s3:
  endpoint_override: localhost:9000
  scheme: http
  access_key: ${MINIO_ACCESS_KEY}
  secret_key: ${MINIO_SECRET_KEY}
```

## Development

```powershell
python -m pytest
python -m ruff check .
```
