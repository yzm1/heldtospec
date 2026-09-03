# Synthetic test data

`heldtospec generate` builds synthetic datasets from the columns and constraints in
a HeldToSpec validation config.

## Command line

```bash
# Generate 1,000 rows for every data source
heldtospec generate -c config.yaml --rows 1000

# Set counts independently
heldtospec generate -c config.yaml --rows "sales:5000,users:1000"

# Reproducible preview without writing files
heldtospec generate -c config.yaml --rows 100 --seed 42 --preview

# Write CSV instead of the default Parquet
heldtospec generate -c config.yaml --rows 1000 --format csv -o generated_data
```

| Option | Meaning |
|--------|---------|
| `-c, --config <path> [...]` | One or more configs to merge; required |
| `-o, --output <path>` | Output directory, or a file when one dataset is generated |
| `--rows <spec>` | One count for every dataset, or comma-separated `dataset:count` pairs; default `100` |
| `--seed <int>` | Seed used to derive reproducible per-column seeds |
| `--format <format>` | `parquet` (default), `csv`, or `json` |
| `--preview` | Print the first rows and write nothing |

The default destination is `generated_data/`. An unknown dataset name, an
invalid row count, or a config from which no columns can be inferred produces a
non-zero configuration error.

## Config-driven inference

The planner creates columns explicitly listed in a file source's `cols` or
mentioned by a validation task's `column_metrics`/`columns` rules. For example:

```yaml
sources:
  - name: users
    files:
      - alias: users
        path: users.csv
        cols: [user_id, age, status, email]

validate:
  - name: user_columns
    dataset: users
    scope: each_column
    column_metrics:
      - cols: [user_id]
        metrics: [column_uniqueness_percentage]
      - cols: [age]
        metrics: [column_min, column_max]
      - cols: [status]
        metrics:
          - name: allowed_values
            parameters:
              values: [active, inactive, pending]
      - cols: [email]
        metrics:
          - name: regex_match
            parameters:
              pattern: "[a-z]{4,10}@[a-z]{3,8}\\.com"
    column_thresholds:
      age:
        column_min: {min: 18}
        column_max: {max: 120}
```

The planner currently recognizes these constraints:

- `regex_match(pattern=...)` supplies a string pattern.
- `allowed_values(values=...)` supplies categorical values and infers their
  primitive type.
- `value_range(min_value=..., max_value=...)` supplies numeric bounds.
- `column_min`/`column_max` column thresholds supply numeric bounds.
- Uniqueness metrics request distinct generated values.
- Numeric and temporal metric names provide type hints.

Regex patterns are generated with the BSD-licensed `rstr` library. A fixed seed
reproduces their values, and generation fails with a clear error when a
requested unique set is smaller than the requested row count.

## Python API

For precise control, build a `GenerationPlan` directly:

```python
from heldtospec.generate.generators import DataGenerator
from heldtospec.generate.models import (
    ColumnSpec,
    DataType,
    DistributionType,
    GenerationPlan,
    TableSpec,
)

users = TableSpec(
    name="users",
    row_count=500,
    seed=42,
    columns=[
        ColumnSpec(
            name="user_id",
            data_type=DataType.INTEGER,
            unique=True,
            min_value=1000,
            max_value=9999,
            distribution=DistributionType.SEQUENCE,
            distribution_params={"start": 1000, "step": 1},
        ),
        ColumnSpec(
            name="score",
            data_type=DataType.FLOAT,
            min_value=0.0,
            max_value=100.0,
            distribution=DistributionType.NORMAL,
            distribution_params={"mean": 75.0, "std": 10.0},
        ),
        ColumnSpec(
            name="status",
            data_type=DataType.STRING,
            allowed_values=["active", "inactive"],
            distribution=DistributionType.CATEGORICAL,
        ),
        ColumnSpec(
            name="optional_note",
            data_type=DataType.STRING,
            nullable=True,
            null_probability=0.2,
        ),
    ],
)

plan = GenerationPlan(tables=[users], seed=42)
frame = DataGenerator(plan).generate()["users"]
```

### Data types

Generation strategies support `string`, `integer`, `float`, `boolean`, `date`,
and `datetime` columns.

### Distributions

| Distribution | Applicable behavior | Common parameters |
|--------------|---------------------|-------------------|
| `uniform` | Uniform numeric or temporal values; random strings use length/character settings | `min_len`, `max_len`, `chars` for strings |
| `normal` | Bounded normal numeric values | `mean`, `std` |
| `exponential` | Truncated exponential numeric values | `rate` (or `lambda`) |
| `fixed` | Repeat a configured value | `value` |
| `sequence` | Increment numeric or temporal values | `start`, `step` |
| `categorical` | Draw from `allowed_values` | optional `weights` |

A `date` or `datetime` column with no `min_value`/`max_value` is generated in a
fixed default window of 2020-01-01 to 2021-01-01. The window is deliberately not
relative to the current time, so that a seeded run reproduces its values on any
day; a config that wants recent timestamps declares the bounds it wants.

A distribution a strategy does not implement is logged as a warning and falls
back to uniform, rather than being substituted silently.

`null_probability` is a fraction from 0.0 to 1.0 and is applied only when
`nullable` is true. A column requested as both unique and nullable is generated
without nulls so its uniqueness contract is preserved.

## Generation boundaries

Each table and column is generated independently. Config relationships do not
currently make generated foreign keys referentially consistent, and there is
no CLI mode that deliberately violates selected checks. For those cases, use
the Python API to assemble related frames or mutate generated data in the test
that needs the negative case.

The config planner needs explicit or mentioned column names; `cols: All` alone
does not provide a schema to synthesize.
