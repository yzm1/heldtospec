# GX migration example

This directory contains examples for migrating from Great Expectations to HeldToSpec.

## Resources

- `example_suite.json`: A standard Great Expectations suite JSON file.

## How to migrate

Run the following command from the repository root:

```bash
heldtospec migrate gx examples/migrate/gx/example_suite.json -o examples/migrate/gx/converted_config.yaml
```

This will produce a HeldToSpec configuration file with the equivalent checks.

> **Note**: After migration, don't forget to update the `REPLACE_WITH_DATA_PATH` in the generated YAML to point to your actual data.
