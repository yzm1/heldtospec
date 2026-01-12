# Test Data Generation

Quivra can generate synthetic test data based on your validation rules and column specifications. This is useful for:

- **Testing validation configs** without production data
- **Generating negative test cases** (data that should fail validation)
- **Creating development datasets** with realistic structure
- **Seeding databases** with sample data
- **Property-based testing** with randomized inputs

---

## Quick Start

Generate synthetic data from a validation config:

```bash
# Generate 1000 rows per dataset
quivra generate -c config.yaml --rows 1000 --output data/

# Specific row counts per dataset
quivra generate -c config.yaml --rows "sales:5000,users:1000" --output data/

# Preview without writing files
quivra generate -c config.yaml --preview

# Set random seed for reproducibility
quivra generate -c config.yaml --rows 100 --seed 42
```

---

## How It Works

### Column Inference from Validation Rules

Quivra analyzes your validation config to infer column specifications:

```yaml
analysis_tasks:
  - name: user_validation
    data_source_name: users
    column_metrics:
      - cols: [age]
        metrics:
          - is_numeric
          - min_value: 18
          - max_value: 120
      - cols: [email]
        metrics:
          - is_email
          - is_unique
```

The generator infers:
- `age`: numeric column with range [18, 120]
- `email`: string column with email pattern, unique values

### Supported Data Types

| Data Type | Description | Example |
|-----------|-------------|---------|
| `string` | Text values | "Alice", "Bob" |
| `integer` | Whole numbers | 1, 42, -10 |
| `float` | Decimal numbers | 3.14, -0.5 |
| `boolean` | True/False | true, false |
| `date` | Date values | 2026-01-12 |
| `datetime` | Date with time | 2026-01-12T10:30:00 |
| `json` | JSON objects | {"key": "value"} |

### Distribution Types

Control how values are distributed:

| Distribution | Description | Parameters |
|--------------|-------------|------------|
| `uniform` | Equal probability across range | `min_value`, `max_value` |
| `normal` | Bell curve distribution | `mean`, `std_dev` |
| `exponential` | Exponential decay | `lambda` |
| `categorical` | From allowed values | `allowed_values` |
| `sequence` | Sequential (1, 2, 3...) | `start`, `step` |
| `fixed` | Same value repeated | `value` |

---

## Configuration

### Column Specification Models

Define precise generation rules using `ColumnSpec`:

```python
from quivra.generate.models import ColumnSpec, DataType, DistributionType

col_spec = ColumnSpec(
    name="age",
    data_type=DataType.INTEGER,
    nullable=False,
    null_probability=0.0,  # 0% nulls
    unique=False,
    min_value=18,
    max_value=120,
    distribution=DistributionType.NORMAL,
    distribution_params={"mean": 35, "std_dev": 12}
)
```

### Table Specification

Group columns into tables:

```python
from quivra.generate.models import TableSpec

table_spec = TableSpec(
    name="users",
    row_count=1000,
    columns=[age_col, email_col, name_col],
    seed=42  # Reproducible randomness
)
```

### Generation Plan

Coordinate multiple tables:

```python
from quivra.generate.models import GenerationPlan

plan = GenerationPlan(
    tables=[users_table, orders_table],
    seed=42
)
```

---

## Usage Examples

### Example 1: Basic Numeric Data

```yaml
# config.yaml
data_sources:
  - name: measurements
    files:
      - alias: data
        path: measurements.csv
        cols: [temperature, humidity, pressure]

analysis_tasks:
  - name: sensor_validation
    data_source_name: measurements
    column_metrics:
      - cols: [temperature]
        metrics:
          - min_value: -40
          - max_value: 85
      - cols: [humidity]
        metrics:
          - min_value: 0
          - max_value: 100
      - cols: [pressure]
        metrics:
          - min_value: 950
          - max_value: 1050
```

Generate:
```bash
quivra generate -c config.yaml --rows 10000 --format parquet
```

### Example 2: String Patterns

```yaml
analysis_tasks:
  - name: user_validation
    data_source_name: users
    column_metrics:
      - cols: [email]
        metrics:
          - regex_pattern: "^[a-z0-9._%+-]+@[a-z0-9.-]+\\.[a-z]{2,}$"
      - cols: [phone]
        metrics:
          - regex_pattern: "^\\+?1?\\d{10,14}$"
      - cols: [user_id]
        metrics:
          - is_unique
          - regex_pattern: "^USR\\d{6}$"
```

### Example 3: Datetime Ranges

```yaml
analysis_tasks:
  - name: event_validation
    data_source_name: events
    column_metrics:
      - cols: [event_date]
        metrics:
          - min_value: "2024-01-01"
          - max_value: "2026-12-31"
      - cols: [created_at]
        metrics:
          - min_value: "2025-01-01T00:00:00"
          - max_value: "2026-01-12T23:59:59"
```

### Example 4: Categorical Data

```yaml
analysis_tasks:
  - name: product_validation
    data_source_name: products
    column_metrics:
      - cols: [status]
        metrics:
          - allowed_values: ["active", "inactive", "pending"]
      - cols: [category]
        metrics:
          - allowed_values: ["electronics", "clothing", "food", "books"]
```

### Example 5: Nullable Columns

Configure null probability:

```python
from quivra.generate.models import ColumnSpec, DataType

col_spec = ColumnSpec(
    name="optional_field",
    data_type=DataType.STRING,
    nullable=True,
    null_probability=0.2  # 20% of values will be null
)
```

### Example 6: Programmatic Generation

Use Python API for custom generation:

```python
import polars as pl
from quivra.generate.models import (
    ColumnSpec, TableSpec, GenerationPlan,
    DataType, DistributionType
)
from quivra.generate.generators import DataGenerator

# Define columns
columns = [
    ColumnSpec(
        name="user_id",
        data_type=DataType.INTEGER,
        unique=True,
        min_value=1000,
        max_value=9999
    ),
    ColumnSpec(
        name="score",
        data_type=DataType.FLOAT,
        distribution=DistributionType.NORMAL,
        distribution_params={"mean": 75.0, "std_dev": 10.0},
        min_value=0.0,
        max_value=100.0
    ),
    ColumnSpec(
        name="active",
        data_type=DataType.BOOLEAN,
        distribution=DistributionType.CATEGORICAL,
        allowed_values=[True, False]
    )
]

# Create table spec
table = TableSpec(
    name="users",
    row_count=5000,
    columns=columns,
    seed=42
)

# Generate data
plan = GenerationPlan(tables=[table], seed=42)
generator = DataGenerator(plan)
dataframes = generator.generate()

# Access result
df = dataframes["users"]
print(df.head())
```

---

## Command-Line Options

### `quivra generate`

Generate synthetic test data from validation configs.

**Required:**
- `-c, --config <path>` - Path to validation config file(s)

**Optional:**
- `-o, --output <path>` - Output directory or file path (default: `generated_data/`)
- `--rows <count>` - Row count(s): single int or `dataset:count,dataset:count` (default: 100)
- `--seed <int>` - Random seed for reproducibility
- `--format {csv,parquet,json}` - Output format (default: parquet)
- `--preview` - Preview generated data without writing files

**Examples:**

```bash
# Single dataset, 1000 rows
quivra generate -c config.yaml --rows 1000

# Multiple datasets with different row counts
quivra generate -c config.yaml --rows "sales:10000,users:500,products:100"

# Output to specific directory
quivra generate -c config.yaml -o /data/test/ --format csv

# Reproducible generation with seed
quivra generate -c config.yaml --seed 42 --rows 1000

# Preview without writing
quivra generate -c config.yaml --preview
```

---

## Generation Strategies

### Numeric Generators

**Integer Generation:**
```python
ColumnSpec(
    name="count",
    data_type=DataType.INTEGER,
    min_value=0,
    max_value=100,
    distribution=DistributionType.UNIFORM
)
```

**Float Generation with Normal Distribution:**
```python
ColumnSpec(
    name="temperature",
    data_type=DataType.FLOAT,
    distribution=DistributionType.NORMAL,
    distribution_params={"mean": 20.0, "std_dev": 5.0}
)
```

**Sequence Generation:**
```python
ColumnSpec(
    name="id",
    data_type=DataType.INTEGER,
    unique=True,
    distribution=DistributionType.SEQUENCE,
    distribution_params={"start": 1, "step": 1}
)
```

### String Generators

**Random Strings:**
```python
ColumnSpec(
    name="code",
    data_type=DataType.STRING,
    min_value=5,  # min length
    max_value=10  # max length
)
```

**Regex Pattern Matching:**
```python
ColumnSpec(
    name="product_code",
    data_type=DataType.STRING,
    regex_pattern=r"^PROD-\d{6}$"
)
```

**From Allowed Values:**
```python
ColumnSpec(
    name="status",
    data_type=DataType.STRING,
    distribution=DistributionType.CATEGORICAL,
    allowed_values=["active", "inactive", "pending"]
)
```

### Temporal Generators

**Date Generation:**
```python
ColumnSpec(
    name="start_date",
    data_type=DataType.DATE,
    min_value="2024-01-01",
    max_value="2026-12-31"
)
```

**DateTime Generation:**
```python
ColumnSpec(
    name="created_at",
    data_type=DataType.DATETIME,
    min_value="2025-01-01T00:00:00",
    max_value="2026-01-12T23:59:59"
)
```

### Boolean Generators

```python
ColumnSpec(
    name="is_active",
    data_type=DataType.BOOLEAN,
    # Defaults to 50/50 distribution
)
```

**Weighted Boolean:**
```python
ColumnSpec(
    name="is_premium",
    data_type=DataType.BOOLEAN,
    distribution=DistributionType.CATEGORICAL,
    distribution_params={"probabilities": [0.9, 0.1]}  # 90% False, 10% True
)
```

---

## Best Practices

### 1. Use Seeds for Reproducibility

Always set a seed when generating test data for version control:

```bash
quivra generate -c config.yaml --seed 42
```

This ensures:
- Deterministic generation across runs
- Consistent test data in CI/CD
- Reproducible bug reports

### 2. Start with Small Row Counts

Test generation with `--preview` or small row counts first:

```bash
quivra generate -c config.yaml --rows 10 --preview
```

### 3. Validate Generated Data

Run validation on generated data to ensure it meets your rules:

```bash
quivra generate -c config.yaml --rows 1000 --output test_data/
quivra run config.yaml --override-path test_data/
```

### 4. Use Realistic Distributions

For testing, use distributions that match production data:

```python
# Production ages: mean=35, std_dev=12
ColumnSpec(
    name="age",
    data_type=DataType.INTEGER,
    distribution=DistributionType.NORMAL,
    distribution_params={"mean": 35, "std_dev": 12},
    min_value=18,
    max_value=100
)
```

### 5. Generate Edge Cases

Include boundary values in your generation:

```python
# Include both extremes
ColumnSpec(
    name="score",
    data_type=DataType.INTEGER,
    min_value=0,
    max_value=100,
    # Normal distribution will naturally include edge cases
    distribution=DistributionType.NORMAL,
    distribution_params={"mean": 50, "std_dev": 30}
)
```

---

## Limitations & Future Enhancements

### Current Limitations

- **No Foreign Key Support**: Cannot generate referentially consistent data across tables (planned: Task 16.5.9)
- **No Negative Testing**: Cannot generate data that intentionally fails checks (planned: Task 16.5.10 `--fail-check` flag)
- **Limited Pattern Support**: Regex patterns are basic, no Faker integration (planned: Task 16.5.12)
- **No Edge Case Mode**: Manual specification required for boundary values (planned: Task 16.5.11 `--edge-cases` flag)

### Planned Enhancements

**v0.3.0:**
- Foreign key-aware generation with topological sorting
- `--fail-check <rule>` to generate data that violates specific checks
- `--edge-cases` flag for boundary value generation
- Faker integration for realistic names, addresses, emails

**v0.4.0:**
- Custom generator plugins
- Distribution composition (mix multiple distributions)
- Correlation between columns
- Time-series generation with trends

---

## Troubleshooting

### Issue: Column Not Generated

**Problem:** Generator skips expected columns.

**Solution:** Ensure columns are explicitly mentioned in your config:

```yaml
data_sources:
  - name: users
    files:
      - alias: data
        path: users.csv
        cols: [id, name, email]  # Explicit list
```

Or reference columns in validation rules:

```yaml
analysis_tasks:
  - name: user_checks
    data_source_name: users
    column_metrics:
      - cols: [id, name, email]  # Generator will find these
        metrics: [...]
```

### Issue: Type Inference Incorrect

**Problem:** Generator uses wrong data type.

**Solution:** Use explicit type hints in metrics:

```yaml
column_metrics:
  - cols: [age]
    metrics:
      - is_numeric  # Triggers numeric inference
      - min_value: 18
      - max_value: 120
```

### Issue: Unique Constraint Violation

**Problem:** Cannot generate enough unique values.

**Solution:** Increase value range or adjust row count:

```python
# Generating 10000 unique integers in range [0, 100] will fail
ColumnSpec(
    name="id",
    data_type=DataType.INTEGER,
    unique=True,
    min_value=0,
    max_value=99  # Only 100 possible values!
)

# Solution: Expand range
ColumnSpec(
    name="id",
    data_type=DataType.INTEGER,
    unique=True,
    min_value=1000,
    max_value=99999  # 99000 possible values
)
```

### Issue: Regex Pattern Too Restrictive

**Problem:** Generator struggles with complex regex patterns.

**Solution:** Use simpler patterns or categorical values:

```python
# Instead of complex regex
regex_pattern=r"^[A-Z]{2}\d{4}-[A-Z]{3}$"

# Use categorical with realistic values
allowed_values=["AB1234-XYZ", "CD5678-PQR", "EF9012-LMN"]
```

---

## See Also

- [Schema Inference](SCHEMA_INFERENCE.md) - Auto-detect schema from existing data
- [Config Reference](CONFIG_REFERENCE.md) - Full validation config documentation
- [CLI Reference](CLI.md) - Complete CLI command guide
- [Profiling](PROFILING.md) - Analyze existing data to inform generation

---

**Next Steps:**
- Try generating test data: `quivra generate -c examples/example.yaml --preview`
- Validate generated data: `quivra run config.yaml`
- Explore real-world examples: `examples/cross-table/generate_data.py`
