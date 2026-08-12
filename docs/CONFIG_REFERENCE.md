# Quivra Configuration Reference

This document provides a complete reference for all configuration options available in Quivra YAML files.

## Table of Contents

1. [Root Configuration](#root-configuration)
   - [Versioning](#versioning)
   - [Templates & Inheritance](#templates--inheritance)
   - [Main Sections](#main-sections)
2. [Sources](#sources)
   - [File Sources](#file-sources)
   - [Database Sources](#database-sources)
   - [Join Rules](#join-rules)
3. [Runtime Configuration](#runtime-configuration)
   - [Memory Management](#memory-management)
   - [Rate Limiting](#rate-limiting)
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
7. [Feature Flags](#feature-flags)
8. [Complete Example](#complete-example)

### Degradation (Partial Failures)
By default, Quivra allows independent tasks to continue if one fails (`degradation: allow_partial`). You can enforce strict execution by setting `degradation: strict` or using the `--degradation-mode` CLI flag.

```yaml
degradation:
  continue_on_error: true # Default in allow_partial mode
  max_failures: 10 # Optional: stop after 10 failures
  max_failure_percentage: 0.1 # Optional: stop if > 10% tasks fail
```

### Complete Example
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

## Root Configuration

### Versioning
Quivra uses explicit versioning to ensure backward compatibility. It is recommended to specify the version at the top of your configuration file.

```yaml
version: "v0.2"
sources: ...
```

If no version is specified, Quivra attempts to detect it. You can upgrade legacy configurations using the CLI:
`quivra migrate config.yaml`

### Templates & Inheritance
Quivra supports configuration re-use through loading external files (mixins) and inheritance.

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
- **Fields**: Top-level fields (like `degradation`) in the child overwrite the parent.

```yaml
# common-sources.yaml
sources:
  - name: users
    files: [{alias: u, path: data/users.csv}]

# common-outputs.yaml
outputs:
  - type: markdown
    path: results.md

# base.yaml
extends: null  # No parent
sources:
  - name: transactions
    files: [{alias: t1, path: base/transactions.csv}]
validate:
  - name: base_checks
    dataset: transactions
    view: table
    metrics: [row_count]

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
    view: columns
    metrics: [not_null, completeness]
```

**Using `--show-resolved` to Debug**:
To see the final merged configuration after all inheritance and includes are applied:

```bash
quivra --config production.yaml --show-resolved
```

This outputs the complete, resolved configuration in YAML format, showing exactly what Quivra will use.

### Main Sections
The root level of a Quivra configuration file contains three main sections:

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
| `sources` | list[[SourceDefinition](#sources)] | Yes | `data_sources`, `datasets` | Defines logical datasets from files or databases |
| `validate` | list[[ValidationTask](#validate)] | Yes | `analysis_tasks`, `estimators` | Defines validation checks to run on data sources |
| `metric_packages` | list[string] | No | - | Python packages/modules containing custom metrics |
| `runtime` | [RuntimeConfig](#runtime-configuration) | No | - | Runtime execution configuration (health, logging, memory, rate limits) |
| `degradation` | [DegradationPolicy](#degradation-partial-failures) | No | - | Policy for handling partial failures |
| `outputs` | list[dict] | No | - | Output destinations for validation results |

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

### SourceDefinition Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | Yes | Unique name for this source (referenced by validation tasks) |
| `files` | list[[FileSource](#file-sources) \| [DatabaseSource](#database-sources)] | Yes | One or more sources to load and optionally join |
| `join` | list[[JoinRule](#join-rules)] | No | Join rules to combine multiple files (default: []) |

---

### File Sources

Defines a file-based data source (CSV, TSV, JSON, JSONL, Parquet, Arrow/Feather, Excel, YAML, TOML, XML, SQLite, DuckDB, Avro, Delta Lake, Iceberg). Supports local paths and remote URLs (S3, HTTP/HTTPS).

```yaml
- alias: my_file                        # Required: unique identifier within data source
  path: "s3://bucket/data.parquet"      # Required: file path or URL
  cols: [col1, col2]                    # Optional: column selection
  rename: {old_name: new_name}          # Optional: column renaming
  row_query: "value > 100"              # Optional: Polars filter expression
  data_path: "records"                  # Optional: JSON path for nested data
  json_columns_to_normalize: [metadata] # Optional: expand JSON string columns
  xpath: "//record"                     # Optional: XPath for XML files
  table: "users"                        # Optional: Table name for SQLite files
  query: "SELECT * FROM users"          # Optional: SQL query for SQLite files
```

#### FileSource Fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `alias` | string | Yes | - | Unique identifier for this file within the data source |
| `path` | string | Yes | - | File path (local or remote: `s3://`, `http://`, `https://`, `gs://`, `abfs://`). Query parameters supported (e.g., `?version=2`). For Delta Lake, point to the table directory. For Iceberg, point to the metadata file or table directory (if version-hint exists). |
| `cols` | list[string] \| `"All"` \| `"None"` | No | `"All"` | Columns to select. `"All"` = all columns, `"None"` = no columns, `[...]` = specific columns |
| `rename` | dict[string, string] | No | `{}` | Map of `{old_name: new_name}` for column renaming |
| `row_query` | string \| null | No | `null` | Polars SQL-style filter expression (e.g., `"age > 18 AND status = 'active'"`) |

> **Security Warning:** The `row_query` field executes SQL expressions directly against your data. While Polars expressions are generally safe, avoid using untrusted input in `row_query` strings, especially if constructing configurations dynamically.

| `data_path` | string \| null | No | `null` | For JSON files: JSONPath to extract nested data (e.g., `"data.records"`) |
| `xpath` | string \| null | No | `null` | For XML files: XPath expression to select elements (e.g., `"//book"`). Requires `quivra[xml]`. |
| `table` | string \| null | No | `null` | For SQLite/DuckDB files: Name of the table to read. |
| `query` | string \| null | No | `null` | For SQLite/DuckDB files: SQL query to execute. Takes precedence over `table`. |
| `json_columns_to_normalize` | list[string] \| null | No | `null` | Columns containing JSON strings to expand into separate columns |

#### Supported File Formats

- **CSV**: `.csv` - standard comma-separated values
- **TSV**: `.tsv`, `.tab` - tab-separated values
- **JSON**: `.json` - Standard JSON file. Loaded eagerly into memory. Supports `data_path` for nested structures.
- **JSON Lines**: `.jsonl`, `.ndjson` - Newline Delimited JSON. Loaded lazily (streaming). Efficient for large datasets. Does not support `data_path`.
- **Parquet**: `.parquet`, `.pq`, `.parq` - columnar format (recommended for large datasets)
- **Arrow**: `.arrow`, `.feather`, `.ipc` - Arrow IPC format
- **Excel**: `.xlsx`, `.xls` - Microsoft Excel. Requires `quivra[excel]`.
- **YAML**: `.yaml`, `.yml` - YAML file. Loaded eagerly. Supports `data_path`.
- **TOML**: `.toml` - TOML file. Loaded eagerly. Supports `data_path`.
- **XML**: `.xml` - XML file. Loaded eagerly. Supports `xpath` for element selection. Requires `quivra[xml]`.
- **SQLite**: `.db`, `.sqlite`, `.sqlite3` - SQLite database file. Supports `table` or `query`. Uses `connectorx` if available (install `quivra[db]`), falls back to `sqlite3`.
- **DuckDB**: `.duckdb`, `.db` - DuckDB OLAP database. Supports `table` or `query`. Requires `quivra[duckdb]`. For `.db` files, auto-detects SQLite vs DuckDB format.

> **Important:** JSON, YAML, and TOML are first-class data sources in Quivra. Once loaded into a DataFrame, **all metrics work identically** regardless of the source format. You can join CSV with JSON, validate API responses, or analyze configuration files using the same validation logic.

#### Working with JSON, YAML, and TOML

These structured formats are fully supported and can be used anywhere CSV or Parquet files are used. They are particularly useful for:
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
    source: user_records
    scope: each_column
    column_metrics:
      - cols: [email]
        metrics: [column_null_percentage, column_uniqueness_percentage]
    thresholds:
      column_null_percentage:
        min: 1.0  # All emails must be present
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
    source: enriched_orders
    scope: each_column
    column_metrics:
      - cols: [name, email]  # Columns from JSON
        metrics: [column_null_percentage]
      - cols: [amount]  # Column from CSV
        metrics: [mean, stddev]
```

For complete examples, see:
- [examples/ex_yaml.yaml](../examples/ex_yaml.yaml) - YAML data validation
- [examples/ex_jsonl.yaml](../examples/ex_jsonl.yaml) - JSON Lines streaming
- [examples/ex_cross_format_join.yaml](../examples/ex_cross_format_join.yaml) - CSV + JSON join

#### Remote File Examples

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

#### DuckDB File Databases

DuckDB is an embedded OLAP database that's useful for local analytics and multi-format data lakes. Quivra can read DuckDB files directly or use SQL queries against DuckDB tables.

**Installation:**
```bash
pip install quivra[duckdb]
```

**Basic table read:**
```yaml
sources:
  - name: sales_data
    files:
      - alias: transactions
        path: "data/warehouse.duckdb"
        type: duckdb
        table: sales_transactions  # Read specific table
```

**Custom SQL query:**
```yaml
sources:
  - name: filtered_sales
    files:
      - alias: us_sales
        path: "data/warehouse.duckdb"
        type: duckdb
        query: |
          SELECT *
          FROM sales
          WHERE region = 'US' AND amount > 100
```

**Auto-detection for .db files:**
```yaml
# Quivra auto-detects if .db is SQLite or DuckDB
sources:
  - name: data
    files:
      - alias: mydata
        path: "data/database.db"  # Auto-detects format
        # Add 'type: duckdb' to skip detection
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

### Database Sources

Defines a database query as a data source.

```yaml
- alias: my_query                                    # Required: unique identifier
  connection_uri: "postgresql://user:pwd@host/db"    # Required: database connection string
  query: "SELECT * FROM users WHERE active = true"   # Required: SQL query
  cols: All                                          # Optional: column selection
  rename: {user_id: id}                              # Optional: column renaming
```

#### DatabaseSource Fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `alias` | string | Yes | - | Unique identifier for this query within the data source |
| `connection_uri` | string | Yes | - | Database connection URI (PostgreSQL, SQLite, etc.) |

> **Security Warning:** Avoid hardcoding credentials (passwords, API keys) directly in `connection_uri`. Use environment variables (e.g., `${DB_PASSWORD}`) or secret management systems. Quivra supports environment variable substitution in configuration files.

| `query` | string | Yes | - | SQL query to execute |
| `cols` | list[string] \| `"All"` \| `"None"` | No | `"All"` | Columns to select from query results |
| `rename` | dict[string, string] | No | `{}` | Map of `{old_name: new_name}` for column renaming |

#### Supported Databases

Requires `quivra[db]` installation:
```bash
pip install quivra[db]
```

Supported via connection URIs:
- PostgreSQL: `postgresql://user:password@host:port/database`
- MySQL: `mysql://user:password@host:port/database`
- SQLite: `sqlite:///path/to/database.db`
- DuckDB: `duckdb:///path/to/data.db` (Requires `quivra[duckdb]`)
- Other connectorx-compatible databases (Oracle, MSSQL, Redshift, Clickhouse)

---

### Join Rules

Defines how to join multiple files or database sources within a data source.

```yaml
join:
  - left: file1.column_a    # Required: left side (alias.column)
    right: file2.column_b   # Required: right side (alias.column)
    how: inner              # Optional: join type (default: inner)
```

#### JoinRule Fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `left` | string | Yes | - | Left side of join in format `alias.column_name` |
| `right` | string | Yes | - | Right side of join in format `alias.column_name` |
| `how` | string | No | `"inner"` | Join type: `inner`, `left`, `right`, `outer`, `cross`, `semi`, `anti` |

#### Join Example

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

## Runtime Configuration

The **runtime** section configures execution behavior including memory management and rate limiting.

### Memory Management

Configure memory limits and monitoring (requires `pip install quivra[memory]`):

```yaml
runtime:
  memory:
    max_memory_mb: 8192              # Maximum memory usage in MB
    buffer_mb: 500                   # Safety buffer to preserve
    check_before_load: true          # Check available memory before loading
    streaming_fallback: true         # Use streaming if memory insufficient
    gc_threshold_mb: 6144            # Trigger garbage collection threshold
    monitor_interval_sec: 5          # Background monitoring interval (0 = off)
    log_usage: true                  # Log memory usage at key points
```

**Memory Fields**:
- `max_memory_mb`: Hard limit on process memory (None = unlimited)
- `buffer_mb`: Safety margin when checking available system memory
- `check_before_load`: Pre-flight memory check before data loading
- `streaming_fallback`: Automatically switch to streaming mode if needed
- `gc_threshold_mb`: Trigger manual garbage collection when exceeded
- `monitor_interval_sec`: How often to check memory (0 disables monitoring)
- `log_usage`: Enable memory usage logging

### Rate Limiting

Configure rate limits for remote data sources to prevent overwhelming external systems:

```yaml
runtime:
  rate_limit:
    enabled: true                    # Enable rate limiting
    requests_per_second: 100         # Max requests per second
    burst_size: 200                  # Token bucket capacity (default: 2x rps)
    max_concurrent: 10               # Max concurrent requests
    retry_on_limit: true             # Retry on 429 errors
    retry_delay_sec: 1.0             # Initial retry delay (exponential backoff)
    max_retries: 3                   # Max retry attempts
```

**Rate Limit Fields**:
- `enabled`: Master switch for rate limiting
- `requests_per_second`: Sustained request rate limit
- `burst_size`: Maximum burst capacity (auto: 2× requests_per_second)
- `max_concurrent`: Maximum parallel requests
- `retry_on_limit`: Automatically retry when rate limited
- `retry_delay_sec`: Initial backoff delay (increases exponentially)
- `max_retries`: Maximum retry attempts before failing

**Source-Level Override**:

You can override the global rate limit for specific data sources:

```yaml
sources:
  - name: api_data
    files:
      - alias: api
        path: https://api.example.com/data.json
    rate_limit:                      # Override global rate_limit
      requests_per_second: 10
      max_concurrent: 2

runtime:
  rate_limit:                        # Global default
    requests_per_second: 100
    max_concurrent: 10
```

Source-level `rate_limit` takes precedence over `runtime.rate_limit`.

### Health Check

Configure health check endpoint:

```yaml
runtime:
  health:
    enabled: true
    port: 8080
    host: '0.0.0.0'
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
    strategy_options: {}                 # Required for some scopes
    checks: []                           # Metrics applied to all columns by default
    column_metrics: []                   # Column-specific metric rules
    thresholds: {}                       # Global thresholds for metrics
    column_thresholds: {}                # Column-specific thresholds
```

### ValidationTask Fields

| Field | Type | Required | Aliases | Default | Description |
|-------|------|----------|---------|---------|-------------|
| `name` | string | Yes | - | - | Unique identifier for this validation task |
| `dataset` | string | Yes | `data_source_name` | - | Name of the source to validate |
| `scope` | string | Yes | `view`, `data_view_strategy` | - | How to prepare data (see [Scopes](#scopes)) |
| `strategy_options` | dict | No* | - | `{}` | Scope-specific options (*required for some scopes) |
| `references` | dict[string, string] | No | - | `{}` | Cross-table references for referential integrity metrics (see [Cross-Table References](#cross-table-references)) |
| `group_by` | string \| list[string] | No | - | - | Top-level option for grouping (moved to strategy_options) |
| `order_by` | string \| list[string] | No | - | - | Top-level option for ordering (moved to strategy_options) |
| `expr` | string | No | - | - | Shorthand for `expr_check` metric. Polars SQL expression (e.g., `"a > 0"`). |
| `checks` | list[string] | No | `default_metrics` | `[]` | Metrics to apply to all columns (unless overridden by column_metrics) |
| `column_metrics` | list[[ColumnMetricRule](#column-metric-rules)] | No | - | `[]` | Column-specific metric rules (by column name or regex) |
| `thresholds` | dict[string, [ThresholdRule](#thresholds)] | No | - | `{}` | Global thresholds for metrics |
| `column_thresholds` | dict[string, dict[string, [ThresholdRule](#thresholds)]] | No | - | `{}` | Column-specific thresholds |

> **Note:** `view` is a deprecated alias for `scope`. Please update your configurations to use `scope`.

---

### Cross-Table References

The `references` field enables cross-table validation by mapping alias names to data sources. This allows metrics to access multiple tables for referential integrity checks, lookup coverage analysis, and other multi-table validations.

**Syntax:**

```yaml
validate:
  - name: validate_orders
    dataset: orders
    scope: each_column
    
    references:
      customers: customers_source  # alias: data_source_name
      products: products_source
      warehouses: warehouse_data
    
    column_metrics:
      - cols: [customer_id]
        metrics:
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
# Foreign key validation
column_metrics:
  - cols: [customer_id]
    metrics:
      - name: referential_integrity
        parameters:
          column: customer_id
          parent: customers
          parent_column: id
          
  - cols: [product_id]
    metrics:
      - name: orphan_count           # Count orphan FK values
        parameters:
          column: product_id
          parent: products
          parent_column: id
        threshold:
          max: 0  # Fail if any orphans

# Lookup coverage (reverse FK check)
column_metrics:
  - cols: [warehouse_id]
    metrics:
      - name: lookup_coverage         # % of warehouses with orders
        parameters:
          column: warehouse_id
          parent: warehouses
          parent_column: id
        threshold:
          min: 0.8  # Warn if <80% used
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

- References are optional—only needed for cross-table metrics
- Each analysis task can define its own references
- References use the data source's lazy frame (efficient, no duplication)
- The `parent` parameter in metrics refers to the alias, not the data source name

---

### Scopes

A **scope** determines how data is prepared and presented to metrics.

| Scope | Description | Required Options | Capabilities |
|-------|-------------|------------------|--------------|
| `each_column` | Apply metrics to each column independently across all rows | None | `PROVIDES_FULL_DATASOURCE`, `ITERATES_OVER_COLUMNS` |
| `per_group` | Group by ID, order within groups, apply metrics per column | `group_by`, `order_by` | `ACCEPTS_DATASOURCE_GROUPING`, `ACCEPTS_DATASOURCE_ORDERING`, `ITERATES_OVER_COLUMNS` |
| `column_range` | Select column range, apply metrics to each column individually | `column_range` | `ACCEPTS_COLUMN_RANGE_SLICING`, `ITERATES_OVER_COLUMNS` |
| `table` | Select column range, apply metrics to entire multi-column slice | `column_range` | `ACCEPTS_COLUMN_RANGE_SLICING`, `PROVIDES_AGGREGATE_SLICE` |
| `correlation` | Analyze relationships between predictor and target columns | `predictor_cols`, `target_cols` | `PROVIDES_PREDICTOR_TARGET_PAIR`, `ACCEPTS_DATASOURCE_GROUPING` |

**Deprecated Names:**
- `column_global`, `columns` → use `each_column`
- `grouped_column_iterative`, `grouped` → use `per_group`
- `slice_aggregate`, `aggregate` → use `table`
- `slice_column_iterative` → use `column_range`
- `predictor_target_correlation` → use `correlation`

---

### Scope Options

#### each_column

No options required.

```yaml
scope: each_column
strategy_options: {}  # Empty or omit
```

#### per_group

```yaml
scope: per_group
group_by: "group"      # Required: column to group by
order_by: "timestamp"  # Required: column to order by within groups
```

| Option | Type | Required | Description |
|--------|------|----------|-------------|
| `group_by` | string | Yes | Column name to group by (e.g., user ID, session ID) |
| `order_by` | string | Yes | Column name to order by within each group (e.g., timestamp, sequence number) |

#### column_range

```yaml
scope: column_range
strategy_options:
  column_range: "feature_1,feature_10"  # Required: start_col,end_col
```

| Option | Type | Required | Description |
|--------|------|----------|-------------|
| `column_range` | string | Yes | Column range in format `"start_col,end_col"` (inclusive). Metrics applied to each column individually. |

#### table

```yaml
scope: table
strategy_options:
  column_range: "score_1,score_5"  # Required: start_col,end_col
```

| Option | Type | Required | Description |
|--------|------|----------|-------------|
| `column_range` | string | Yes | Column range in format `"start_col,end_col"` (inclusive). Metrics applied to entire slice as a single entity. |

#### correlation

```yaml
scope: correlation
strategy_options:
  predictor_cols: [feature_a, feature_b]  # Required: predictor columns
  target_cols: [outcome]                  # Required: target columns
  # group_by: []                          # Optional: grouping columns (can be top-level too)
```

| Option | Type | Required | Default | Description |
|--------|------|----------|---------|-------------|
| `predictor_cols` | list[string] | Yes | - | List of predictor/independent variable columns (min 1) |
| `target_cols` | list[string] | Yes | - | List of target/dependent variable columns (min 1) |
| `group_by` | list[string] | No | `[]` | Optional columns to group by before computing correlations |

---

### Checks Configuration

#### checks

List of metric names to apply to all columns (or slices, depending on scope).

```yaml
checks:
  - column_null_percentage
  - column_mean
  - row_count
```

Metrics in `checks` are applied unless overridden by `column_metrics` for specific columns.

#### Parameterized Metrics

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
      allowed_values: ["draft", "published", "archived"]
```

**Common Parameterized Metrics:**

| Metric | Parameters | Description |
|--------|-----------|-------------|
| `column_percentile` | `p` (int, 0-100) | Calculate percentile value |
| `regex_match` | `pattern` (str), `case_sensitive` (bool, optional) | Match column values against regex pattern |
| `range_check` | `min` (float, optional), `max` (float, optional) | Check if values fall within range |
| `enum_check` | `allowed_values` (list[str]) | Validate categorical values against allowed list |
| `unique_key_check` | `columns` (list[str]) | Check for uniqueness across multiple columns |

For a complete list of metrics and their parameters, run:
```bash
quivra --list-metrics
```

#### Column Metric Rules

Define column-specific metrics using exact column names or regex patterns.

```yaml
column_metrics:
  - cols: [id, user_id]          # Exact column names
    metrics: [column_uniqueness_percentage]
  
  - cols: ["^score_.*$"]         # Regex pattern (all columns starting with "score_")
    metrics: [column_mean, column_std]
  
  - cols: [".*_percentage$"]     # Regex pattern (all columns ending with "_percentage")
    metrics: [column_min, column_max]
```

##### ColumnMetricRule Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `cols` | list[string] | Yes | Column names or regex patterns (patterns must be valid regex) |
| `metrics` | list[string] | Yes | Metric names to apply to matching columns |

**Regex Matching:**
- Patterns are matched case-insensitively
- Use `^` for start anchor, `$` for end anchor
- Common patterns:
  - `^prefix_.*$` - starts with "prefix_"
  - `.*_suffix$` - ends with "_suffix"
  - `^exact_name$` - exact match only
  - `^(col1|col2|col3)$` - match any of these

---

### Thresholds

Thresholds allow you to define acceptable ranges for metric values. When a metric result falls outside the threshold range, Quivra can warn or fail (exit code 3).

#### Global Thresholds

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

#### Column-Specific Thresholds

Apply different thresholds to specific columns:

```yaml
column_thresholds:
  user_id:                       # Column name
    column_null_percentage:
      max: 0.0                   # user_id must have 0% nulls (stricter than global)
    column_uniqueness_percentage:
      min: 100                   # At least 100 unique user IDs
  
  revenue:
    column_mean:
      min: 1000.0                # Average revenue must be ≥1000
      max: 1000000.0             # Average revenue must be ≤1,000,000
```

#### ThresholdRule Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `min` | float \| null | No | Minimum acceptable value (inclusive). `null` = no minimum |
| `max` | float \| null | No | Maximum acceptable value (inclusive). `null` = no maximum |

**Notes:**
- Either `min` or `max` (or both) must be specified
- Thresholds are checked after metric execution
- Violations result in:
  - Warning messages in output
  - Exit code 3 (threshold violation)
  - Logged details for troubleshooting

---

## Document Validation

The `document:` section enables validation of **non-tabular data** such as JSON, YAML, or TOML files. This is useful for validating:

- API responses
- Configuration files
- Metadata documents
- Any structured data that isn't naturally tabular

### Basic Structure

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

### DocumentValidation Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | Yes | Unique identifier for this document validation task |
| `source` | string | Yes | Path to the document file (JSON, YAML, TOML) |
| `checks` | list[[DocumentCheck](#document-checks)] | Yes | List of validation checks to perform |

### Document Checks

Each check validates a specific path within the document using JSONPath syntax.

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

## Metric Packages

Optional list of Python packages/modules containing custom metrics. Quivra will import these packages and register any metrics decorated with `@register`.

```yaml
metric_packages:
  - my_company_metrics              # Package: my_company_metrics/
  - my_company_metrics.validation   # Module: my_company_metrics/validation.py
  - custom_checks                   # Top-level module: custom_checks.py
```

**Requirements:**
- Packages/modules must be importable (in `PYTHONPATH` or installed)
- Metrics must be decorated with `@register` from `quivra.registry`
- See [Custom Metrics Guide](#) for implementation details

---

## Complete Example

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
    strategy_options:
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
    strategy_options:
      column_range: "revenue,units"
    checks: [data_exists_in_slice]
```

---

## Feature Flags

Quivra uses feature flags to enable/disable certain capabilities, typically for maintenance, minimal installations, or experimental features. These are Python-level constants defined in the codebase, not YAML configuration options.

### BUILDER_AVAILABLE

- **Location**: `src/quivra/cli/main.py`
- **Default**: `True` (since v0.2.0)
- **Purpose**: Controls availability of the `quivra --build-config` interactive configuration builder
- **Usage**: Set to `False` to disable the `build` command in minimal installations or when the interactive builder dependencies are not available

**Example** (for library integrators):
```python
from quivra.cli import main

# Disable builder before invoking CLI
main.BUILDER_AVAILABLE = False
```

When disabled, users attempting to run `quivra --build-config` will see:
```
Error: Interactive builder is not available in this installation.
```

**When to disable**:
- Headless/CI environments where interactive prompts are not desired
- Minimal installations where dependencies like `questionary` are not installed
- Containerized deployments where the builder is not part of the workflow

**Note**: This flag does **not** affect the core validation functionality (`quivra validate`). It only impacts the interactive configuration scaffolding tool.

### Future Flags

As Quivra evolves, additional feature flags may be introduced for:
- Experimental data source connectors
- Optional telemetry/observability integrations
- Beta features in development

Feature flags will be documented here when added.

---

## See Also

- [Getting Started Guide](GETTING_STARTED.md) - Step-by-step tutorial
- [README](../README.md) - Quick-start and overview
- [Metrics Reference](METRICS.md) - Complete list of built-in metrics
- [Custom Metrics Guide](CUSTOM_METRICS.md) - How to create your own metrics
- [Performance Optimization](PERFORMANCE.md) - Tips for large datasets
- [Examples Directory](../examples/) - Ready-to-run example configurations

---

*Configuration Reference for Quivra | Updated: 2026-01-10 | [Project Home](../README.md)*
