# Plan: Test Data Generation

## Overview

Generate synthetic data that:
1. **Passes all checks** - Valid test data matching your Quivra config
2. **Fails specific checks** - Negative test cases for validation logic

This enables testing of pipelines, dashboards, and ML models without production data.

## Goals

1. Generate valid data from Quivra configs or contracts
2. Generate edge cases that should fail specific checks
3. Support deterministic generation (seeded randomness)
4. Handle relationships between tables (referential integrity)
5. Realistic data distributions (not just random values)

## Non-Goals

- Privacy-preserving synthetic data from real data (use SDV, Gretel)
- ML-based generative models
- Performance testing data (use benchmarks/)

## CLI Interface

```bash
# Generate valid data
quivra generate --config config.yaml --rows 1000 --output test_data/
quivra generate --contract orders.contract.yaml --rows 10000 --output orders.parquet

# Generate with seed for reproducibility
quivra generate --config config.yaml --rows 1000 --seed 42

# Generate failing data (negative tests)
quivra generate --config config.yaml --rows 1000 --fail-check orders_quality.completeness

# Generate edge cases
quivra generate --config config.yaml --rows 1000 --edge-cases

# Preview without writing
quivra generate --config config.yaml --rows 10 --preview
```

## Config-Driven Generation

The generator reads constraints from config and inverts them:

| Constraint | Generated Data |
|------------|----------------|
| `type: Int64` | Random integers |
| `nullable: false` | No nulls |
| `nullable: true` | ~5% nulls (configurable) |
| `unique: true` | Unique values |
| `min: 0, max: 100` | Values in [0, 100] |
| `allowed_values: [a, b, c]` | Random from [a, b, c] |
| `regex: ^[A-Z]{3}$` | Strings matching pattern |
| `references: customers.id` | Valid FK from parent |

## Generation Strategies

### Numeric Columns
```python
def generate_numeric(min_val, max_val, distribution="uniform"):
    if distribution == "uniform":
        return random.uniform(min_val, max_val)
    elif distribution == "normal":
        mean = (min_val + max_val) / 2
        std = (max_val - min_val) / 6  # 99.7% within range
        return np.clip(np.random.normal(mean, std), min_val, max_val)
    elif distribution == "exponential":
        # For things like order amounts, latencies
        ...
```

### String Columns
```python
def generate_string(pattern=None, allowed_values=None, min_len=1, max_len=50):
    if allowed_values:
        return random.choice(allowed_values)
    elif pattern:
        return exrex.getone(pattern)  # Regex-based generation
    else:
        return fake.pystr(min_chars=min_len, max_chars=max_len)
```

### Date/Time Columns
```python
def generate_datetime(min_date, max_date, not_future=True):
    if not_future:
        max_date = min(max_date, datetime.now())
    return fake.date_time_between(start_date=min_date, end_date=max_date)
```

### Referential Integrity
```python
def generate_with_fk(child_config, parent_data):
    # Ensure FK values exist in parent
    valid_parent_ids = parent_data[parent_config.pk_column].to_list()
    child_fk_values = random.choices(valid_parent_ids, k=num_rows)
    ...
```

## Negative Test Generation

```bash
# Generate data that fails the completeness check
quivra generate --fail-check orders_quality.completeness --rows 1000
```

This inverts the constraint:
- `completeness >= 95%` → Generate with 50% nulls
- `value_range: [0, 100]` → Generate values like -10, 150
- `allowed_values: [a, b, c]` → Generate "x", "y", "z"

## Edge Case Generation

```bash
quivra generate --edge-cases --rows 1000
```

Generates data at boundaries:
- Min/max values exactly
- Empty strings
- Zero values
- Very long strings
- Unicode edge cases (emojis, RTL, zero-width)
- Date boundaries (epoch, year 2038, far future)

## Multi-Table Generation

```yaml
# config.yaml
datasets:
  - name: customers
    files: [...]
  
  - name: orders
    files: [...]
    # Implicit: orders.customer_id → customers.id

# Generate with relationships
quivra generate --config config.yaml --rows customers:100,orders:1000
```

Generation order:
1. Topological sort by dependencies
2. Generate parent tables first
3. Generate child tables with valid FKs

## Output Formats

```bash
quivra generate --output data.parquet  # Default: Parquet
quivra generate --output data.csv --format csv
quivra generate --output data.json --format json
quivra generate --output data/ --format parquet  # Directory for multi-table
```

## Architecture

```
src/quivra/generate/
├── __init__.py
├── models.py          # ColumnSpec, TableSpec, GenerationPlan
├── strategies/
│   ├── numeric.py     # Integer, Float generation
│   ├── string.py      # String, regex-based
│   ├── temporal.py    # Date, DateTime, Time
│   ├── boolean.py     # True/False with ratio
│   └── composite.py   # JSON, arrays
├── planners.py        # Build generation plan from config
├── generators.py      # Execute plan, produce DataFrames
├── negative.py        # Negative test case generation
├── edge_cases.py      # Edge case strategies
└── cli.py             # CLI commands
```

## Dependencies

Required (keep minimal):
- `polars` (already have)
- `exrex` or `rstr` (regex-based string generation)

Optional:
- `faker` (realistic names, addresses, etc.)
- `mimesis` (alternative to faker)

## Implementation Phases

### Phase 1: Basic Generation (Must)
- Numeric, string, boolean, date generation
- Read constraints from config
- CLI: `quivra generate`

### Phase 2: Constraint Inversion (Must)
- Generate from value_range, allowed_values, regex
- Handle nullable columns
- Unique value generation

### Phase 3: Multi-Table (Should)
- Topological sort by FK dependencies
- Generate parents first
- Valid FK generation

### Phase 4: Negative Tests (Should)
- `--fail-check` flag
- Invert specific constraints
- Generate invalid data

### Phase 5: Edge Cases (Should)
- Boundary values
- Unicode edge cases
- Date extremes

### Phase 6: Realistic Distributions (Could)
- Normal, exponential, power-law distributions
- Correlation between columns
- Faker integration for names, addresses

### Phase 7: Advanced (Could)
- Interactive mode (generate → review → adjust)
- Generation profiles (e.g., "stress test", "smoke test")
- Streaming generation for very large datasets

## Success Metrics

- 1M rows generated in < 30s
- Generated data passes all checks by default
- Negative tests fail exactly the specified check

## Open Questions

1. How much Faker-style realistic data?
   - **Decision**: Optional dependency, basic generation works without

2. How to handle complex regex patterns?
   - **Decision**: Use `exrex`, warn if pattern is too complex

3. Should we support data sampling from real data?
   - **Decision**: No, that's a different tool (privacy concerns)

## References

- [Faker](https://faker.readthedocs.io/)
- [exrex](https://github.com/asciimoo/exrex) - Regex string generation
- [SDV](https://sdv.dev/) - ML-based synthetic data (out of scope)
- [Hypothesis](https://hypothesis.readthedocs.io/) - Property-based testing strategies
