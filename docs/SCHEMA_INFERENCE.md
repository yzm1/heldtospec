# Schema Inference

Quivra allows you to automatically generate validation rules and data contracts by analyzing your existing data. This feature, known as **Schema Inference**, helps you bootstrapping a new Quivra project quickly without writing configuration files from scratch.

## `quivra infer` Command

The core of this feature is the `quivra infer` CLI command. It scans a data file (CSV, Parquet, JSON, NDJSON) and outputs a valid Quivra configuration (yaml).

### Basic Usage

```bash
quivra infer path/to/your/data.csv
```

This will print the generated configuration to standard output.

### Saving to a File

To save the configuration directly to a file:

```bash
quivra infer data.csv --output quivra_config.yaml
```

### Strictness Levels

You can control how "strict" the generated rules are. Quivra offers three levels:

1.  **Strict** (`--strictness strict`):
    *   **Nulls**: 0% tolerance. If no nulls are seen in the sample, the column is marked as non-nullable.
    *   **Uniqueness**: Enforces uniqueness if 100% unique in sample.
    *   **Ranges**: Uses exact min/max bounds observed (zero buffer).

2.  **Moderate** (Default, `--strictness moderate`):
    *   **Nulls**: Allows small tolerance (e.g., 1%).
    *   **Ranges**: Adds a ±10% buffer to numeric ranges.
    *   **Uniqueness**: Enforces uniqueness if >99% unique (likely Keys).

3.  **Relaxed** (`--strictness relaxed`):
    *   **Nulls**: More permissive (e.g., 5%). Marks columns as nullable if any doubt exists.
    *   **Ranges**: Adds a ±20% buffer.
    *   **Uniqueness**: Only enforces if absolutely certain.

Example:
```bash
quivra infer large_dataset.parquet --strictness relaxed -o config.yaml
```

## Generated Checks

The inference engine automatically detects and generates rules for:

*   **Schema Schema**: Checks column names and types match the inferred schema.
*   **Completeness**: `column_null_percentage` checks based on observed null rates.
*   **Uniqueness**: `column_uniqueness_percentage` for potential primary keys.
*   **Numeric Ranges**: `range_check` with min/max bounds (and buffers).
*   **Allowed Values**: `allowed_values` for low-cardinality string columns (enums/categoricals).

## Data Contracts

You can also generate Data Contracts using the inference engine:

```bash
quivra contract init data.csv --name my_dataset -o contract.yaml
```

This creates a `contract.yaml` defining schema, constraints, and SLAs.

## Workflow: Infer, Review, Customize

The recommended workflow for using inference is:

1.  **Infer**: Run `quivra infer` on a representative sample of your data.
2.  **Review**: Inspect the generated YAML. Check if the inferred types and thresholds make sense for your domain business logic.
3.  **Customize**: Edit the YAML to add domain-specific rules (e.g., regex patterns, cross-table checks) that cannot be inferred from a single file.
4.  **Run**: Use `quivra validate` with your new config.

## Supported Formats

*   CSV (`.csv`)
*   Parquet (`.parquet`)
*   JSON (`.json`)
*   Newline Delimited JSON (`.jsonl`, `.ndjson`)
