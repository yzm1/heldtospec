# HeldToSpec configuration reference

This document provides a complete reference for all configuration options available in HeldToSpec YAML files.

## Table of contents

1. [Root Configuration](#root-configuration)
   - [Versioning](#versioning)
   - [Templates & Inheritance](#templates-inheritance)
   - [Main Sections](#main-sections)
2. [Sources](#sources)
   - [File Sources](#file-sources)
   - [Database Sources](#database-sources)
   - [Join Rules](#join-rules)
3. [Runtime Configuration](#runtime-configuration)
   - [Health Check](#health-check)
   - [Logging](#logging)
4. [Validate (Analysis Tasks)](#validate)
   - [Cross-Table References](#cross-table-references)
   - [Scopes](#scopes)
   - [Scope Options](#scope-options)
   - [Checks Configuration](#checks-configuration)
   - [Thresholds](#thresholds)
5. [Document Validation](#document-validation)
6. [Metric Packages](#metric-packages)
7. [Complete Example](#complete-example)

### Degradation (partial failures)
HeldToSpec is strict by default: a source/task failure stops the run. To continue
independent work after a failure, set `continue_on_error: true` or pass
`--degradation-mode allow_partial`.

```yaml
degradation:
  continue_on_error: true
  max_failures: 10 # Optional: stop after 10 failures
  max_failure_percentage: 0.1 # Optional: stop if > 10% tasks fail
```

### Complete example
```yaml
version: "v0.2"
degradation:
  max_failure_percentage: 0.2

sources:
  - name: transactions
    files:
      - alias: daily
        path: "data/transactions_*.csv"
```

---

## Root configuration

### Versioning
HeldToSpec uses explicit versioning to ensure backward compatibility. It is recommended to specify the version at the top of your configuration file.

```yaml
version: "v0.2"
sources: ...
```

If no version is specified, HeldToSpec attempts to detect it. You can upgrade legacy configurations using the CLI:
`heldtospec migrate config config.yaml`

### Templates & inheritance
HeldToSpec supports configuration re-use through loading external files (mixins) and inheritance.

**`defaults` (Mixins - Legacy)**:
Load other configuration files before the current one. Useful for sharing common source definitions, output configurations, or metric packages. Items from these files are loaded first.

**`includes` (Composition - Recommended)**:
Load and merge multiple partial configuration files. Similar to `defaults` but uses clearer naming. Items from included files are merged in order.

**`extends` (Inheritance)**:
Specify a "parent" configuration file. The current file inherits everything from the parent. The current file can override specific items by matching their `name`.

**Merge Order (Precedence)**:
1. `defaults` (lowest priority - legacy support)
2. `includes` (low-medium priority - preferred over defaults)
3. `extends` (medium priority - parent config)
4. Current File (highest priority - overrides all others)

**Overriding Rules**:
- **Lists (`sources`, `validate`)**: Items with the same `name` replace the inherited item entirely. New items are appended.
- **Lists (Basic)**: Simple lists (like `metric_packages`) are deduped and merged.
- **Fields**: Sections like `degradation` and `runtime` merge *field by field*.
  A child that sets one field inherits the rest from the parent, at every depth:

  ```yaml
  # parent.yaml
  degradation: {continue_on_error: true, max_failures: 5}

  # child.yaml
  extends: parent.yaml
  degradation: {max_failures: 99}

  # resolved: continue_on_error stays true, max_failures becomes 99
  ```

  To turn an inherited setting off, say so explicitly
  (`continue_on_error: false`); omitting it inherits rather than resets.

```yaml
# common-sources.yaml
sources:
  - name: users
    files: [{alias: u, path: data/users.csv}]

# common-outputs.yaml
outputs:
  - type: json
    path: results.json

# base.yaml
extends: null  # No parent
sources:
  - name: transactions
    files: [{alias: t1, path: base/transactions.csv}]
validate:
  - name: base_checks
    dataset: transactions
    scope: table
    checks: [row_count]

# production.yaml (inherits base, includes partials)
extends: base.yaml
includes:
  - common-sources.yaml
  - common-outputs.yaml

sources:
  - name: transactions
    # Completely overrides 'transactions' source from base.yaml
    files: [{alias: t1, path: prod/transactions.csv}]
  # 'users' source from common-sources.yaml is also available

validate:
  - name: prod_checks
    dataset: users
    scope: each_column
    checks: [column_null_percentage]
```

**Using `--show-resolved` to Debug**:
To see the final merged configuration after all inheritance and includes are applied:

```bash
heldtospec --config production.yaml --show-resolved
```

This outputs the complete, resolved configuration in YAML format, showing exactly what HeldToSpec will use.

### Main sections
The root level contains `sources` and `validate`, plus optional composition,
output, runtime, degradation, document-validation, and extension settings:

```yaml
sources:         # Define your data sources
  - ...
validate:        # Define validation checks to run
  - ...
metric_packages: # Optional: custom metric packages to load
  - ...
```

### Fields

| Field | Type | Required | Aliases | Description |
|-------|------|----------|---------|-------------|
| `version` | string | Recommended | - | Config schema version (e.g., `"v0.2"`) |
| `extends` | string | No | - | Path to parent config file to inherit from (single inheritance) |
| `includes` | list[string] | No | - | Paths to partial config files to merge (composition) |
| `defaults` | list[string] | No | - | Legacy: Paths to config files to load first (use `includes` instead) |
| `metadata` | mapping | No | - | Descriptive name, version, author, environment, tags, and custom metadata |
| `sources` | list[[SourceDefinition](#sources)] | No* | `data_sources`, `datasets` | Defines logical datasets from files or databases |
| `validate` | list[[ValidationTask](#validate)] | No* | `analysis_tasks`, `estimators` | Defines validation checks to run on data sources |
| `document` | list[[DocumentValidation](#document-validation)] | No* | - | Defines JSON, YAML, or TOML document checks |
| `metric_packages` | list[string] | No | - | Python packages/modules containing custom metrics |
| `runtime` | [RuntimeConfig](#runtime-configuration) | No | - | Health-server and logging configuration |
| `degradation` | [DegradationPolicy](#degradation-partial-failures) | No | - | Policy for handling partial failures |
| `outputs` | list[[Output](#outputs)] | No | - | Output destinations for validation results |

\* Both lists default to empty because a config may contain only document
checks or reusable included content. A tabular validation run normally needs
at least one source and one validation task.

---

## Sources

A **source** is a logical dataset constructed by loading and optionally joining one or more files or database queries.

```yaml
sources:
  - name: my_dataset              # Unique identifier for this source
    files:                        # List of files or database sources
      - alias: source1            # Unique alias within this source
        path: "data/file.csv"     # File path (local or remote)
        cols: All                 # Columns to select (default: All)
        rename: {}                # Column renaming map (default: {})
        row_query: null           # Polars filter expression (default: null)
        data_path: null           # JSON path for nested data (default: null)
        json_columns_to_normalize: [] # Columns to expand from JSON strings
    join: []                      # Optional join rules
```

### SourceDefinition fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | Yes | Unique name for this source (referenced by validation tasks) |
| `files` | list[[FileSource](#file-sources) \| [DatabaseSource](#database-sources)] | Yes | One or more sources to load and optionally join |
| `join` | list[[JoinRule](#join-rules)] | No | Join rules to combine multiple files (default: []) |

---

### File sources

Defines a file-based data source (CSV, TSV, JSON, JSONL, Parquet,
Arrow/Feather, Excel, YAML, TOML, XML, SQLite, DuckDB, Avro, Delta Lake, or
Iceberg). Supports local paths and remote URLs (S3, GCS, Azure, and
HTTP/HTTPS).

```yaml
- alias: my_file                        # Required: unique identifier within data source
  path: "s3://bucket/data.parquet"      # Required: file path or URL
  cols: [col1, col2]                    # Optional: column selection
  rename: {old_name: new_name}          # Optional: column renaming
  row_query: "value > 100"              # Optional: Polars filter expression
  data_path: "records"                  # Optional: dotted path for nested data
  json_columns_to_normalize: [metadata] # Optional: expand JSON string columns
  json_prefix: data.records.item        # Optional: ijson streaming prefix
  sampling:                             # Optional: source-local sampling
    strategy: random
    size: 1000
    seed: 42
  xpath: "//record"                     # Optional: XPath for XML files
  table: "users"                        # Optional: Table name for SQLite files
  # query: "SELECT * FROM users"        # Alternative to table (not both)
```

#### FileSource fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `alias` | string | Yes | - | Unique identifier for this file within the data source |
| `path` | string | Yes | - | File path (local or remote: `s3://`, `http://`, `https://`, `gs://`, `abfs://`). Query parameters supported (e.g., `?version=2`). For Delta Lake, point to the table directory. For Iceberg, point to the metadata file or table directory (if version-hint exists). |
| `cols` | list[string] \| `"All"` \| `"None"` | No | `"All"` | Columns to select. `"All"` = all columns, `"None"` = no columns, `[...]` = specific columns |
| `rename` | dict[string, string] | No | `{}` | Map of `{old_name: new_name}` for column renaming |
| `row_query` | string \| null | No | `null` | Polars SQL-style filter expression (e.g., `"age > 18 AND status = 'active'"`) |
| `data_path` | string \| null | No | `null` | For JSON/YAML/TOML files: dotted struct path to extract nested data (e.g., `"data.records"`) |
| `xpath` | string \| null | No | `null` | For XML files: XPath expression to select elements (e.g., `"//book"`). Requires `heldtospec[xml]`. |
| `json_prefix` | string \| null | No | `null` | ijson prefix for incremental JSON parsing (for example, `data.records.item`). Requires `heldtospec[streaming]`. |
| `table` | string \| null | No | `null` | For SQLite/DuckDB files: table to read. Mutually exclusive with `query`; SQLite requires one of the two. |
| `query` | string \| null | No | `null` | For SQLite/DuckDB files: SQL query to execute. Mutually exclusive with `table`. |
| `json_columns_to_normalize` | list[string] \| null | No | `null` | Columns containing JSON strings to expand into separate columns |
| `sampling` | [SamplingConfig](#source-sampling) \| null | No | `null` | Source-local sampling; overrides sampling supplied by the CLI or Python caller |

> **Security Warning:** The `row_query` field executes SQL expressions directly against your data. While Polars expressions are generally safe, avoid using untrusted input in `row_query` strings, especially if constructing configurations dynamically.

#### How a relative `path` is resolved

A relative `path` resolves against the **current working directory**, not
against the config file that contains it. A config in `configs/checks.yaml`
naming `data/orders.csv` therefore looks for `./data/orders.csv` -- from
wherever `heldtospec` was started -- and not for `configs/data/orders.csv`.

This is why the orchestration examples under `examples/orchestration/` run
from their own directory: each names `data/orders.csv`, which exists beside
the example rather than at the repository root.

Use an absolute path, or an environment variable such as
`${DATA_ROOT}/orders.csv`, whenever a config must run from more than one
directory. A missing file names both the path as written and the absolute
location searched, so the two mistakes that produce it -- a typo, and the
wrong working directory -- can be told apart.

#### Supported file formats

- **CSV**: `.csv` - standard comma-separated values
- **TSV**: `.tsv`, `.tab` - tab-separated values
- **JSON**: `.json` - Standard JSON file. Loaded eagerly into memory. Supports `data_path` for nested structures.
- **JSON Lines**: `.jsonl`, `.ndjson` - Newline Delimited JSON. Loaded lazily (streaming). Efficient for large datasets. Does not support `data_path`.
- **Parquet**: `.parquet`, `.pq`, `.parq` - columnar format (recommended for large datasets)
- **Arrow**: `.arrow`, `.feather`, `.ipc` - Arrow IPC format
- **Avro**: `.avro` - loaded eagerly through Polars/PyArrow
- **Excel**: `.xlsx`, `.xls` - Microsoft Excel. Requires `heldtospec[excel]`.
- **YAML**: `.yaml`, `.yml` - YAML file. Loaded eagerly. Supports `data_path`.
- **TOML**: `.toml` - TOML file. Loaded eagerly. Supports `data_path`.
- **XML**: `.xml` - XML file. Loaded eagerly. Supports `xpath` for element selection. Requires `heldtospec[xml]`.
- **SQLite**: `.db`, `.sqlite`, `.sqlite3` - SQLite database file. Supports `table` or `query`. Uses `connectorx` if available (install `heldtospec[db]`), falls back to `sqlite3`.
- **DuckDB**: `.duckdb`, `.db` - DuckDB OLAP database. Supports `table` or `query`. Requires `heldtospec[duckdb]`. For `.db` files, auto-detects SQLite vs DuckDB format.
- **Delta Lake**: `.delta` table directory - lazy scan. Requires `heldtospec[delta]`.
- **Apache Iceberg**: `.iceberg` metadata file or table directory - lazy scan. Requires `heldtospec[iceberg]`.

> **Important:** JSON, YAML, and TOML are first-class data sources in HeldToSpec.
> Once loaded into a DataFrame, metric behavior depends on the resulting
> columns and types rather than the original file format.

#### Working with JSON, YAML, and TOML

These structured formats are accepted as first-class sources. After loading,
the available metrics depend on the resulting columns and Polars data types.
They are particularly useful for:
- Validating API responses
- Checking configuration file structure
- Analyzing log data in JSON format
- Cross-validating data from different systems

**Key feature: `data_path` for nested data extraction**

When working with nested JSON/YAML/TOML files, use `data_path` to extract specific arrays or objects:

```yaml
sources:
  - name: api_data
    files:
      - alias: users
        path: "api_response.json"
        data_path: "data.users"  # Extract nested array at $.data.users
```

**Example: Nested JSON structure**

Given this JSON file (`api_response.json`):
```json
{
  "status": "success",
  "metadata": {"version": "1.0"},
  "data": {
    "users": [
      {"id": 1, "name": "Alice", "email": "alice@example.com"},
      {"id": 2, "name": "Bob", "email": "bob@example.com"}
    ]
  }
}
```

Configuration to extract and validate the users array:
```yaml
sources:
  - name: user_records
    files:
      - alias: api_users
        path: "api_response.json"
        data_path: "data.users"  # Extracts the array, ignoring status/metadata

validate:
  - name: check_user_emails
    dataset: user_records
    scope: each_column
    column_metrics:
      - cols: [email]
        metrics: [column_null_percentage, column_uniqueness_percentage]
    column_thresholds:
      email:
        column_null_percentage:
          max: 0.0  # All emails must be present
```

**Cross-Format Joins**

You can join data from different formats seamlessly. This is useful for enriching data or performing referential integrity checks across systems:

```yaml
sources:
  - name: enriched_orders
    files:
      # CSV file with order data
      - alias: orders
        path: "data/orders.csv"
        cols: [order_id, user_id, amount]
      
      # JSON API response with user details
      - alias: users
        path: "https://api.example.com/users.json"
        data_path: "users"
    
    join:
      - left: orders.user_id
        right: users.id
        how: left  # Keep all orders, add user info where available

validate:
  - name: check_user_enrichment
    dataset: enriched_orders
    scope: each_column
    column_metrics:
      - cols: [name, email]  # Columns from JSON
        metrics: [column_null_percentage]
      - cols: [amount]  # Column from CSV
        metrics: [column_mean, column_stddev]
```

For complete examples, see:
- [examples/ex_yaml.yaml](https://github.com/yzm1/heldtospec/blob/main/examples/ex_yaml.yaml) - YAML data validation
- [examples/ex_jsonl.yaml](https://github.com/yzm1/heldtospec/blob/main/examples/ex_jsonl.yaml) - JSON Lines streaming
- [examples/ex_cross_format_join.yaml](https://github.com/yzm1/heldtospec/blob/main/examples/ex_cross_format_join.yaml) - CSV + JSON join

#### Remote file examples

**S3 with AWS credentials:**
```yaml
path: "s3://my-bucket/data/file.parquet"
# Set environment variables: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION
```

**HTTP/HTTPS:**
```yaml
path: "https://example.com/data.csv?token=abc123"
# Query parameters are automatically handled
```

#### DuckDB file databases

DuckDB is an embedded OLAP database that's useful for local analytics and multi-format data lakes. HeldToSpec can read DuckDB files directly or use SQL queries against DuckDB tables.

**Installation:**
```bash
python -m pip install "heldtospec[duckdb]"
```

**Basic table read:**
```yaml
sources:
  - name: sales_data
    files:
      - alias: transactions
        path: "data/warehouse.duckdb"
        table: sales_transactions  # Read specific table
```

**Custom SQL query:**
```yaml
sources:
  - name: filtered_sales
    files:
      - alias: us_sales
        path: "data/warehouse.duckdb"
        query: |
          SELECT *
          FROM sales
          WHERE region = 'US' AND amount > 100
```

**Auto-detection for .db files:**
```yaml
# HeldToSpec auto-detects if .db is SQLite or DuckDB
sources:
  - name: data
    files:
      - alias: mydata
        path: "data/database.db"  # Auto-detects format
```

**Notes:**
- DuckDB queries execute in the database, results are loaded into Polars
- Supports complex SQL: JOINs, aggregations, window functions
- If no `table` or `query` specified, reads first table alphabetically
- DuckDB is optimized for OLAP workloads (analytics, aggregations)
- Use DuckDB for: data lake queries, cross-format joins (Parquet + CSV), local analytics

**When to use DuckDB vs direct file loading:**
- **Use DuckDB** for: complex SQL preprocessing, multi-file joins in SQL, aggregations before validation
- **Use direct files** for: simple validation, single files, leveraging Polars lazy evaluation

---

### Database sources

Defines a database query as a data source.

```yaml
- alias: my_query                                    # Required: unique identifier
  connection_uri: "postgresql://user:pwd@host/db"    # Required: database connection string
  query: "SELECT * FROM users WHERE active = true"   # Required: SQL query
  cols: All                                          # Optional: column selection
  rename: {user_id: id}                              # Optional: column renaming
```

#### DatabaseSource fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `alias` | string | Yes | - | Unique identifier for this query within the data source |
| `connection_uri` | string | Yes | - | Database connection URI (PostgreSQL, SQLite, etc.) |
| `query` | string | Yes | - | SQL query to execute |
| `row_filter` | string \| null | No | `null` | SQL `WHERE` expression applied around the configured query |
| `cols` | list[string] \| `"All"` \| `"None"` | No | `"All"` | Columns to select from query results |
| `rename` | dict[string, string] | No | `{}` | Map of `{old_name: new_name}` for column renaming |
| `sampling` | [SamplingConfig](#source-sampling) \| null | No | `null` | Sampling applied after the query is loaded |

> **Security Warning:** Avoid hardcoding credentials (passwords, API keys) directly in `connection_uri`. Use environment variables (e.g., `${DB_PASSWORD}`) or secret management systems. HeldToSpec supports environment variable substitution in configuration files.

#### Source sampling

`sampling` is available on file and database entries:

| Field | Type | Default | Description |
|---|---|---|---|
| `enabled` | bool | `true` | Whether this source-local sampling block is active |
| `strategy` | string | `head` | `head`, `tail`, `random`, `stratified`, or `auto` |
| `size` | int | `1000` | Target row count; must be non-negative |
| `seed` | int \| null | `42` | Seed used by deterministic sampling strategies |
| `stratify_col` | string \| null | `null` | Required by `stratified`; makes `auto` choose stratified sampling |

See the [performance guide](PERFORMANCE.md#sampling) for execution and
materialization behavior.

#### Supported databases

Requires `heldtospec[db]` installation:
```bash
python -m pip install "heldtospec[db]"
```

Supported via connection URIs:
- PostgreSQL: `postgresql://user:password@host:port/database`
- MySQL: `mysql://user:password@host:port/database`
- SQLite: `sqlite:///path/to/database.db`
- DuckDB: `duckdb:///path/to/data.db` (Requires `heldtospec[duckdb]`)
- Other connectorx-compatible databases (Oracle, MSSQL, Redshift, Clickhouse)

---

### Join rules

Defines how to join multiple files or database sources within a data source.

```yaml
join:
  - left: file1.column_a    # Required: left side (alias.column)
    right: file2.column_b   # Required: right side (alias.column)
    how: inner              # Optional: join type (default: inner)
```

#### JoinRule fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `left` | string | Yes | - | Left side of join in format `alias.column_name` |
| `right` | string | Yes | - | Right side of join in format `alias.column_name` |
| `how` | string | No | `"inner"` | Join type: `inner`, `left`, `right`, `full` (`outer` is a compatibility alias), `cross`, `semi`, or `anti` |

#### Join example

```yaml
sources:
  - name: user_with_orders
    files:
      - alias: users
        path: "data/users.csv"
      - alias: orders
        path: "data/orders.csv"
    join:
      - left: users.user_id
        right: orders.user_id
        how: left  # Keep all users, add matching orders
```

---

## Runtime configuration

The **runtime** section configures the optional health server and logging.

### Health check

Configure health check endpoint:

```yaml
runtime:
  health:
    enabled: true
    port: 8080
    # Defaults to 127.0.0.1. Set 0.0.0.0 only when something outside this
    # machine needs /health, /ready or /metrics -- a container probe, say.
    # Binding all interfaces is logged as a warning when it happens.
    host: '127.0.0.1'
```

### Logging

Configure logging behavior:

```yaml
runtime:
  logging:
    format: json                     # text or json
    level: INFO                      # DEBUG, INFO, WARNING, ERROR, CRITICAL
```

---

## Validate

A **validation task** defines checks to perform on a data source using a scope and a set of metrics.

```yaml
validate:
  - name: my_checks                      # Required: unique task identifier
    dataset: my_dataset                  # Required: source name to validate
    scope: each_column                   # Required: how to slice the data
    scope_options: {}                    # Required for some scopes
    checks: []                           # Metrics applied to all columns by default
    column_metrics: []                   # Column-specific metric rules
    thresholds: {}                       # Global thresholds for metrics
    column_thresholds: {}                # Column-specific thresholds
```

### ValidationTask fields

| Field | Type | Required | Aliases | Default | Description |
|-------|------|----------|---------|---------|-------------|
| `name` | string | Yes | - | - | Unique identifier for this validation task |
| `description` | string | No | - | - | Human-readable task description |
| `dataset` | string | Yes | `data_source_name` | - | Name of the source to validate |
| `scope` | string | Yes | `view` | - | How to prepare data (see [Scopes](#scopes)) |
| `scope_options` | dict | No* | `strategy_options` | `{}` | Scope-specific options (*required for some scopes) |
| `references` | dict[string, string] | No | - | `{}` | Cross-table references for referential integrity metrics (see [Cross-Table References](#cross-table-references)) |
| `group_by` | string \| list[string] | No | - | - | Shorthand copied into `scope_options.group_by` |
| `order_by` | string \| list[string] | No | - | - | Shorthand copied into `scope_options.order_by` |
| `sample_size` | int | No | - | - | Shorthand copied into `scope_options.n` |
| `sample_seed` | int | No | - | - | Shorthand copied into `scope_options.seed` |
| `expr` | string | No | - | - | Shorthand for `expr_check` metric. Polars SQL expression (e.g., `"a > 0"`). |
| `columns` | dict[string, list[MetricSpec]] | No | - | - | Shorthand converted to exact-column `column_metrics` rules |
| `table` | list[MetricSpec] | No | - | - | Shorthand expanded into a companion `table`-scoped task |
| `checks` | list[MetricSpec] | No | `default_metrics` | `[]` | Metrics to apply to the scope; entries may be names or parameter mappings |
| `column_metrics` | list[[ColumnMetricRule](#column-metric-rules)] | No | - | `[]` | Column-specific metric rules (by column name or regex) |
| `thresholds` | dict[string, [ThresholdRule](#thresholds)] | No | - | `{}` | Global thresholds for metrics |
| `column_thresholds` | dict[string, dict[string, [ThresholdRule](#thresholds)]] | No | - | `{}` | Column-specific thresholds |
| `validators` | dict[string, [ValidatorConfig](#pluggable-validators)] | No | - | `null` | Metric validators; override a threshold for the same metric |
| `column_validators` | dict[string, dict[string, [ValidatorConfig](#pluggable-validators)]] | No | - | `null` | Column-specific metric validators |
| `anomaly_detection` | mapping | No | `anomaly` | `null` | [Per-task settings](ANOMALY_DETECTION.md#per-task-configuration) used by `heldtospec watch run` |

#### Which threshold applies

The most specific rule wins, per **(column, metric) pair**:

1. `column_thresholds[<column>][<metric>]` -- that column, that metric.
2. `thresholds[<metric>]` -- every column the metric runs on.
3. No threshold: the metric is measured and reported, and gates nothing.

Overriding one metric for a column leaves that column's other metrics on the
task-level rule. In this task, `a` is checked against its own `column_mean`
bound and still against the task-level `column_max` bound, while `b` uses the
task-level rule for both:

```yaml
checks: [column_mean, column_max]
thresholds:
  column_mean: {min: 100}
  column_max: {min: 100}
column_thresholds:
  a:
    column_mean: {min: 1}
```

A column with a `column_thresholds` entry is not otherwise exempt: nothing is
dropped by mentioning it. And a metric with no threshold anywhere passes
whatever its value, which is why a run can report a measurement and still exit
`0` -- see the warning HeldToSpec logs when a threshold cannot be evaluated
because the metric returned no value.

> **Note:** `view` is a deprecated alias for `scope`. Please update your configurations to use `scope`.

`columns`, `table`, `expr`, `group_by`, `order_by`, `sample_size`, and
`sample_seed` are normalization shorthands. They are converted into the same
task structures used by the explicit fields before execution. A `table` list
creates a task named `<task_name>_table_checks`; thresholds and validators for
the listed metrics are carried to that generated task.

---

### Cross-table references

The `references` field enables cross-table validation by mapping alias names to data sources. This allows metrics to access multiple tables for referential integrity checks, lookup coverage analysis, and other multi-table validations.

**Syntax:**

```yaml
validate:
  - name: validate_orders
    dataset: orders
    scope: table
    
    references:
      customers: customers_source  # alias: data_source_name
      products: products_source
      warehouses: warehouse_data
    
    checks:
      - name: referential_integrity
        parameters:
          column: customer_id
          parent: customers      # References the alias from 'references'
          parent_column: id
```

**How It Works:**

1. The `references` dict maps **alias names** (keys) to **data source names** (values)
2. Cross-table metrics receive a `references` parameter containing `{alias: LazyFrame}` mappings
3. The evaluator automatically detects if a metric accepts `references` via signature inspection
4. Only metrics that declare `references` in their signature receive the injected data

**Validation:**

- Config validation ensures all referenced data sources exist
- Typos in data source names trigger "did you mean" suggestions using fuzzy matching
- Missing references are caught at config load time, not at runtime

**Example Use Cases:**

```yaml
# Table/slice checks select their source columns through parameters.
checks:
  - name: referential_integrity
    parameters:
      column: customer_id
      parent: customers
      parent_column: id

  - name: orphan_count           # Count orphan FK values
    parameters:
      column: product_id
      parent: products
      parent_column: id

# Lookup coverage (reverse FK check)
  - name: lookup_coverage         # % of warehouses with orders
    parameters:
      column: warehouse_id
      parent: warehouses
      parent_column: id
```

**Available Cross-Table Metrics:**

| Metric | Description | Returns |
|--------|-------------|---------|
| `referential_integrity` | FK values exist in parent table | Ratio (0.0-1.0) of valid FKs |
| `orphan_count` | Count of orphan FK rows | Integer count |
| `orphan_rows` | Sample rows with orphan FKs | Count + sample rows (debugging) |
| `lookup_coverage` | % of parent values referenced | Ratio (0.0-1.0) of parent usage |
| `foreign_key_null_rate` | % of FK column that is NULL | Ratio (0.0-1.0) of nulls |

**Notes:**

- Cross-table metrics alone require references
- Each analysis task can define its own references
- References use the data source's lazy frame (efficient, no duplication)
- The `parent` parameter in metrics refers to the alias, not the data source name
- Cross-table metrics consume the complete slice. Put them in `checks`, not in
  `column_metrics`; their `column` parameter selects the foreign-key column.

---

### Scopes

A **scope** determines how data is prepared and presented to metrics.

| Scope | Description | Required Options |
|-------|-------------|------------------|
| `each_column` | Apply metrics to each column independently across all rows | None |
| `per_group` | Group by ID, order within groups, then apply metrics per column | `group_by`, `order_by` |
| `column_range` | Select an inclusive column range and evaluate one column at a time | `column_range` |
| `table` | Apply metrics once to the full table or an optional column range | None |
| `correlation` | Analyze predictor columns against each target column | `predictor_cols`, `target_cols` |
| `each_row` | Pass the selected table to a row-oriented metric once | None |
| `sampled` | Materialize and sample by row count or fraction before evaluation | `n` or `fraction` |
| `partitioned` | Evaluate one aggregate slice per partition value | `partition_by` |
| `windowed` | Evaluate timestamp windows | `timestamp_col`, `window_size` |

**Deprecated Names:**
- `column_global`, `columns` → use `each_column`
- `grouped_column_iterative`, `grouped` → use `per_group`
- `slice_aggregate`, `aggregate` → use `table`
- `slice_column_iterative` → use `column_range`
- `predictor_target_correlation` → use `correlation`

---

### Scope options

#### The `each_column` scope

No options required.

```yaml
scope: each_column
scope_options: {}  # Empty or omit
```

#### The `per_group` scope

```yaml
scope: per_group
group_by: "group"      # Required: column to group by
order_by: "timestamp"  # Required: column to order by within groups
```

| Option | Type | Required | Description |
|--------|------|----------|-------------|
| `group_by` | string | Yes | Column name to group by (e.g., user ID, session ID) |
| `order_by` | string | Yes | Column name to order by within each group (e.g., timestamp, sequence number) |

#### The `column_range` scope

```yaml
scope: column_range
scope_options:
  column_range: "feature_1,feature_10"  # Required: start_col,end_col
```

| Option | Type | Required | Description |
|--------|------|----------|-------------|
| `column_range` | string | Yes | Column range in format `"start_col,end_col"` (inclusive). Metrics applied to each column individually. |

#### The `table` scope

```yaml
scope: table
scope_options:
  column_range: "score_1,score_5"  # Optional: start_col,end_col
```

| Option | Type | Required | Description |
|--------|------|----------|-------------|
| `column_range` | string | No | Column range in format `"start_col,end_col"` (inclusive). Omit it to use the full table. |

#### The `correlation` scope

```yaml
scope: correlation
scope_options:
  predictor_cols: [feature_a, feature_b]  # Required: predictor columns
  target_cols: [outcome]                  # Required: target columns
  # group_by: []                          # Optional: grouping columns (can be top-level too)
```

| Option | Type | Required | Default | Description |
|--------|------|----------|---------|-------------|
| `predictor_cols` | list[string] | Yes | - | List of predictor/independent variable columns (min 1) |
| `target_cols` | list[string] | Yes | - | List of target/dependent variable columns (min 1) |
| `group_by` | list[string] | No | `[]` | Optional columns to group by before computing correlations |

#### The `each_row` scope

`each_row` accepts the shared `columns` / `exclude_columns` filters and passes
the resulting table to compatible row-oriented metrics once. The metric itself
evaluates its expression across rows; HeldToSpec does not invoke the metric once per
physical row.

#### The `sampled` scope

```yaml
scope: sampled
scope_options:
  n: 1000                 # Specify n or fraction, never both
  seed: 42
  with_replacement: false
```

The sampled frame is evaluated once with the task's table-level `checks`.

#### The `partitioned` scope

```yaml
scope: partitioned
scope_options:
  partition_by: region
```

Each distinct `partition_by` value produces one aggregate slice, and the task's
table-level `checks` run once per slice.

#### The `windowed` scope

```yaml
scope: windowed
scope_options:
  timestamp_col: event_time
  window_size: 1d
  step: 1h               # Optional; defaults to window_size
```

---

### Checks configuration

#### The `checks` list

List of metric names to apply to all columns (or slices, depending on scope).

```yaml
checks:
  - column_null_percentage
  - column_mean
  - row_count
```

Input shape controls how entries in `checks` run: slice metrics such as
`row_count` run once per window, while column metrics run for every selected
column unless a matching `column_metrics` rule replaces the defaults for that
column. Only column metrics may appear inside `column_metrics`.

#### Parameterized metrics

Metrics can accept runtime parameters. Parameters are specified using a dict/object format:

```yaml
checks:
  # Simple metric (string)
  - row_count
  
  # Parameterized metrics (dict with 'name' and 'parameters')
  - name: column_percentile
    parameters:
      p: 95  # 95th percentile
  
  - name: regex_match
    parameters:
      pattern: "^[A-Z]{3}-[0-9]{4}$"  # Format: ABC-1234
      case_sensitive: true
  
  - name: range_check
    parameters:
      min: 0
      max: 100
  
  - name: enum_check
    parameters:
      allowed: ["draft", "published", "archived"]
```

**Common Parameterized Metrics:**

| Metric | Parameters | Description |
|--------|-----------|-------------|
| `column_percentile` | `p` (int, 0-100) | Calculate percentile value |
| `regex_match` | `pattern` (str), `case_sensitive` (bool, optional) | Match column values against regex pattern |
| `range_check` | `min` (float), `max` (float) | Percentage of values inside the inclusive range |
| `enum_check` | `allowed` (list) | Validate categorical values against an allowed list |
| `unique_key_check` | `columns` (list[str]) | Check for uniqueness across multiple columns |

For a complete list of metrics and their parameters, run:
```bash
heldtospec --list-metrics
```

#### Column metric rules

Define column-specific metrics using exact column names or regex patterns.

```yaml
column_metrics:
  - cols: [id, user_id]          # Exact column names
    metrics: [column_uniqueness_percentage]
  
  - cols: ["^score_.*$"]         # Regex pattern (all columns starting with "score_")
    metrics: [column_mean, column_stddev]
  
  - cols: [".*_percentage$"]     # Regex pattern (all columns ending with "_percentage")
    metrics: [column_min, column_max]
```

##### ColumnMetricRule fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `cols` | list[string] | Yes | Column names or regex patterns (patterns must be valid regex) |
| `metrics` | list[MetricSpec] | Yes | Metric names or parameter mappings to apply to matching columns |

**Regex Matching:**
- Patterns are case-sensitive
- Use `^` for start anchor, `$` for end anchor
- Common patterns:
  - `^prefix_.*$` - starts with "prefix_"
  - `.*_suffix$` - ends with "_suffix"
  - `^exact_name$` - exact match only
  - `^(col1|col2|col3)$` - match any of these

---

### Thresholds

Thresholds allow you to define acceptable ranges for metric values. When a metric result falls outside the threshold range, HeldToSpec can warn or fail (exit code 3).

#### Global thresholds

Apply to all columns using a specific metric:

```yaml
thresholds:
  column_null_percentage:
    max: 5.0           # Alert if >5% nulls in ANY column (0-100 scale)
  
  column_mean:
    min: 0.0           # Alert if mean <0 in ANY column
    max: 100.0         # Alert if mean >100 in ANY column
  
  row_count:
    min: 1000          # Alert if <1000 rows total
```

#### Column-specific thresholds

Apply different thresholds to specific columns:

```yaml
column_thresholds:
  user_id:                       # Column name
    column_null_percentage:
      max: 0.0                   # user_id must have 0% nulls (stricter than global)
    column_uniqueness_percentage:
      min: 100                   # Every non-null user_id must be unique (0-100%)
  
  revenue:
    column_mean:
      min: 1000.0                # Average revenue must be ≥1000
      max: 1000000.0             # Average revenue must be ≤1,000,000
```

#### ThresholdRule fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `min` | float \| null | No | Minimum acceptable value (inclusive). `null` = no minimum |
| `max` | float \| null | No | Maximum acceptable value (inclusive). `null` = no maximum |
| `eq` | float \| null | No | Exact acceptable value. `null` = no equality rule |

**Notes:**
- Specify at least one of `min`, `max`, or `eq`
- Thresholds are checked after metric execution
- Violations result in:
  - Warning messages in output
  - Exit code 3 (threshold violation)
  - Logged details for troubleshooting

#### Pluggable validators

`validators` and `column_validators` provide named validation policies when a
simple `min`/`max`/`eq` threshold is not enough. Each validator has this shape:

```yaml
validators:
  row_count:
    type: min
    params:
      min_value: 1000

column_validators:
  customer_id:
    column_uniqueness_percentage:
      type: equals
      params:
        expected: 100
```

| Field | Type | Required | Description |
|---|---|---|---|
| `type` | string | Yes | Registered validator name: `min`, `max`, `range`, `equals`, or `threshold` |
| `params` | mapping | No | Keyword arguments passed to the validator factory |

An explicit validator takes precedence over a threshold declared for the same
metric and column. Unknown validator names fail semantic validation before the
task runs.

---

## Document validation

The `document:` section enables validation of **non-tabular data** such as JSON, YAML, or TOML files. This is useful for validating:

- API responses
- Configuration files
- Metadata documents
- Any structured data that isn't naturally tabular

### Basic structure

```yaml
document:
  - name: api_response_checks
    source: data/api_response.json
    checks:
      - path: "$.status"
        equals: "success"
      - path: "$.data.items"
        type: array
        min_length: 1
```

### DocumentValidation fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | Yes | Unique identifier for this document validation task |
| `source` | string | Yes | Path or supported fsspec URL to a JSON, YAML, or TOML document |
| `checks` | list[[DocumentCheck](#document-checks)] | Yes | Non-empty list of validation checks to perform |

### Document checks

Each check validates a specific path within the document using JSONPath syntax.

The supported selector subset is root (`$`), dotted keys
(`$.data.items`), quoted bracket keys (`$['release-name']`), zero-based array
indexes (`$.items[0]`), and wildcards (`$.items[*].id`). Recursive descent,
filters, slices, unions, and script expressions are rejected explicitly.
Each check must define at least one assertion. `exists: false` cannot be
combined with a value assertion because no selected value would remain to
test.

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `path` | string | Yes | JSONPath expression (e.g., `$.data.items[0].id`, `$.config.version`) |
| `exists` | bool | No | Assert path exists (`true`) or does not exist (`false`) |
| `equals` | any | No | Assert value equals this exactly |
| `contains` | string | No | Assert string value contains this substring |
| `matches` | string | No | Assert string value matches this regex pattern |
| `type` | string | No | Assert value type: `string`, `number`, `boolean`, `array`, `object`, `null` |
| `min` | float | No | Assert numeric value >= min |
| `max` | float | No | Assert numeric value <= max |
| `min_length` | int | No | Assert string/array length >= min_length |
| `max_length` | int | No | Assert string/array length <= max_length |

### Examples

**Validate API Response:**
```yaml
document:
  - name: validate_user_api
    source: responses/user.json
    checks:
      - path: "$.status"
        equals: "ok"
      - path: "$.user.email"
        exists: true
        matches: "^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\\.[a-zA-Z0-9-.]+$"
      - path: "$.user.age"
        type: number
        min: 0
        max: 150
```

**Validate Configuration File:**
```yaml
document:
  - name: validate_app_config
    source: config/settings.yaml
    checks:
      - path: "$.version"
        type: string
        matches: "^\\d+\\.\\d+\\.\\d+$"  # Semantic version
      - path: "$.database.host"
        exists: true
      - path: "$.features"
        type: array
        min_length: 1
```

**Validate JSON Schema-like Constraints:**
```yaml
document:
  - name: validate_manifest
    source: package.json
    checks:
      - path: "$.name"
        type: string
        min_length: 1
        max_length: 214  # npm package name limit
      - path: "$.version"
        exists: true
      - path: "$.dependencies"
        type: object
```

---

## Outputs

Each entry in `outputs` names a destination and its settings. Three keys are
read by HeldToSpec itself; every other key is passed to the output plugin.

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `type` | string | Yes | - | Registered output name (`json`, `csv`, `parquet`, `stdout`, `junit`, `webhook`, `slack`, `teams`, `email`, `prometheus`, `s3`) |
| `required` | bool | No | `false` | Whether a failure of this output fails the run |
| `retry` | mapping | No | - | Retry policy for this output |

### `required` decides whether a failed output fails the run

**`required` defaults to `false`, so by default a failed output does not change
the exit code.** The failure is logged, and the process still exits on the
validation result alone:

```
ERROR  Action 'configured_output:json' failed: ...
$ echo $?
0
```

That is the right default for a notification - a Slack outage should not fail a
pipeline whose data was fine. It is the wrong default for a report another job
consumes, where a green run that wrote nothing is worse than a red one. Mark
those `required: true`, which promotes the overall exit to plugin error (`7`)
while leaving `validation_exit_code` reporting what the checks themselves found:

```yaml
outputs:
  - type: json
    path: reports/results.json
    required: true          # CI depends on this file existing
  - type: slack
    webhook_url: ${SLACK_WEBHOOK_URL}
                            # best-effort; an outage should not fail the build
```

### File permissions

Written results follow the process umask, which normally means `0644` —
world-readable. That is the right default for a report another job has to
read, and the wrong one for a violation list, which quotes the offending
values straight out of your data. On a shared machine those rows are readable
by every account on it.

Tighten a specific output with `file_mode`:

```yaml
outputs:
  - type: json
    path: reports/results.json
    file_mode: "0600"      # owner only
```

It takes an octal string (`"0600"`, `"640"`). The file is created with those
permissions *before* anything is written into it, so the results never exist
on disk under looser ones, and an existing file from an earlier run is
tightened rather than left as it was. Every output that writes a local file
honours it — `json`, `csv`, `parquet`, `junit`, `stdout` with a `path`, and
`prometheus` — including the `.gz` file when `compression: gzip` renames it.

A value that cannot be parsed as an octal mode is an error rather than a
fallback to the umask: a security option that quietly fails open leaves the
file exactly as exposed as it was, under a config that says otherwise.

On Windows `file_mode` is an error for the same reason. Windows sets file
permissions with ACLs, and a mode can only toggle the read-only flag, so
`"0600"` would leave the file readable by every account that can read its
directory. Restrict the output directory instead.

HeldToSpec does not touch directories. A results file is only as private as the
directory holding it, so `file_mode` is not a substitute for putting reports
somewhere sensible.

See [Custom Outputs](CUSTOM_OUTPUTS.md) for retry policies and for writing an
output plugin, and the [CLI reference](CLI.md) for how exit codes combine.

---

## Metric packages

Optional list of Python packages/modules containing custom metrics. HeldToSpec will import these packages and register any metrics decorated with `@register`.

```yaml
metric_packages:
  - my_company_metrics              # Package: my_company_metrics/
  - my_company_metrics.validation   # Module: my_company_metrics/validation.py
  - custom_checks                   # Top-level module: custom_checks.py
```

**Requirements:**
- Packages/modules must be importable (in `PYTHONPATH` or installed)
- Metrics must be decorated with `@register` from `heldtospec.registry`
- See the [Custom Metrics Guide](CUSTOM_METRICS.md) for implementation details

---

## Complete example

```yaml
# Complete configuration demonstrating all features

# Custom metric packages (optional)
metric_packages:
  - my_company.metrics

# Source definitions
sources:
  # Example 1: Single CSV file
  - name: sales_data
    files:
      - alias: sales
        path: "s3://my-bucket/sales/2024.parquet"
        cols: [date, region, product_id, revenue, units]
        rename: {product_id: sku}
        row_query: "revenue > 0"

  # Example 2: Joined files
  - name: user_analysis
    files:
      - alias: users
        path: "data/users.csv"
        cols: [user_id, signup_date, plan_type]
      
      - alias: activity
        path: "https://api.example.com/activity.json"
        data_path: "data.records"
        json_columns_to_normalize: [metadata]
    
    join:
      - left: users.user_id
        right: activity.user_id
        how: left

  # Example 3: Database query
  - name: production_logs
    files:
      - alias: errors
        connection_uri: "postgresql://user:pwd@db.example.com:5432/logs"
        query: "SELECT timestamp, severity, message FROM error_logs WHERE timestamp > NOW() - INTERVAL '24 hours'"

# Validation tasks
validate:
  # Task 1: Basic column checks
  - name: sales_quality_checks
    dataset: sales_data
    scope: each_column
    checks:
      - row_count
      - column_null_percentage
      - column_uniqueness_percentage
    column_metrics:
      - cols: [revenue, units]
        metrics: [column_mean, column_stddev, column_min, column_max]
    thresholds:
      column_null_percentage:
        max: 1.0  # Max 1% nulls globally (column_null_percentage is 0-100)
      row_count:
        min: 1000  # At least 1000 sales records
    column_thresholds:
      sku:
        column_null_percentage:
          max: 0.0  # SKU must never be null

  # Task 2: Grouped analysis for stability checks
  - name: user_stability_analysis
    dataset: user_analysis
    scope: per_group
    group_by: user_id
    order_by: signup_date
    column_metrics:
      - cols: [plan_type]
        metrics: [cross_run_output_stability]

  # Task 3: Correlation analysis
  - name: revenue_drivers
    dataset: sales_data
    scope: correlation
    scope_options:
      predictor_cols: [units]
      target_cols: [revenue]
      group_by: [region]
    checks: [pearson_r]
    thresholds:
      pearson_r:
        min: 0.5  # Expect strong correlation (≥0.5)

  # Task 4: Table-level analysis
  - name: check_feature_consistency
    dataset: sales_data
    scope: table
    scope_options:
      column_range: "revenue,units"
    checks: [data_exists_in_slice]
```

---

## See also

- [Getting Started Guide](GETTING_STARTED.md) - Step-by-step tutorial
- [Project overview](index.md) - Quick-start and overview
- [Metrics Reference](METRICS.md) - Complete list of built-in metrics
- [Custom Metrics Guide](CUSTOM_METRICS.md) - How to create your own metrics
- [Performance Optimization](PERFORMANCE.md) - Tips for large datasets
- [Examples](examples.md) - Ready-to-run example configurations

---

*Configuration Reference for HeldToSpec | [Project Home](index.md)*
