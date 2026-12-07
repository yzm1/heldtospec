# Config inheritance examples

This directory demonstrates HeldToSpec's config inheritance and composition features.

## Files

- **base.yaml**: Base configuration with common settings
- **sources.yaml**: Partial config with additional data sources
- **tasks.yaml**: Partial config with additional analysis tasks
- **production.yaml**: Main config using `extends` and `includes`

## How it works

### Single inheritance (`extends`)

Use `extends` to inherit from a parent config:

```yaml
# child.yaml
extends: parent.yaml

# Add or override settings here
```

The child config inherits everything from the parent, with child settings overriding parent settings for the same keys.

### Composition (`includes`)

Use `includes` to merge multiple partial configs:

```yaml
# main.yaml
includes:
  - sources.yaml
  - tasks.yaml
  - outputs.yaml
```

All included configs are merged in order, with later configs overriding earlier ones.

### Combined usage

You can use both together:

```yaml
# production.yaml
extends: base.yaml  # Inherit from base
includes:           # Merge additional configs
  - sources.yaml
  - tasks.yaml

# Add production-specific settings
```

## Merge order

Configs are merged in this order:
1. Legacy `defaults` (if any)
2. `includes` (in order)
3. `extends` parent
4. Current config

Later configs override earlier ones.

## Running the example

Run these from the repository root. `extends` and `includes` resolve against
the config file, but the data paths (`examples/config_inheritance/data/*.csv`)
resolve against the working directory.

```bash
# Run the composed config against the sample data in data/
heldtospec -c examples/config_inheritance/production.yaml

# Validate schema and metric names without loading the data
heldtospec -c examples/config_inheritance/production.yaml --validate-config

# See the fully resolved config
heldtospec --config examples/config_inheritance/production.yaml --show-resolved
```

`--show-resolved` displays the complete merged configuration, showing:
- 2 data sources: extra_dataset (from sources.yaml) + base_dataset (from base.yaml)
- 3 analysis tasks: extra_check (from tasks.yaml) + base_check (from base.yaml) + prod_check (from production.yaml)

## Benefits

- **DRY**: Define common settings once in base configs
- **Modularity**: Split large configs into focused partial files
- **Environments**: Share base configs across dev/staging/prod
- **Maintenance**: Update base configs to affect all children
