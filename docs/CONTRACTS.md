# Data Contracts in Quivra

Quivra supports Data Contracts to define strict schemas, SLAs, and ownership for your datasets.

## Contract Structure

A contract is a YAML file with the following structure:

```yaml
contract:
  name: orders
  version: 1.0.0
  owner:
    team: checkout
    slack: "#checkout-data"
  schema:
    columns:
      - name: id
        type: Int64
        nullable: false
        unique: true
      - name: amount
        type: Float64
        constraints:
          min: 0.0
      - name: status
        type: String
        allowed_values: ["pending", "paid", "failed"]
  sla:
    freshness:
      max_age: 24h
      timestamp_column: created_at
    completeness:
      min_rows: 100
```

## CLI Commands

### Lint a Contract

Validate the syntax of a contract file:

```bash
quivra contract lint path/to/contract.yaml
```

### Verify Data Against a Contract

Check if a dataset satisfies the contract:

```bash
quivra contract verify path/to/contract.yaml path/to/data.csv
```

This command:
1. Loads the contract.
2. Generates Quivra checks from the contract constraints (schema, uniqueness, allowed values, SLAs).
3. Runs the checks against the provided data file.
4. Reports success or failure.
