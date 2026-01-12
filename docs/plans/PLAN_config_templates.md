# Plan: Configuration Templates & Inheritance (Phase 23.7)

## Problem
As Quivra projects grow, configuration files become repetitive. Users copying/pasting metric definitions across multiple tables/files leads to maintenance issues.

## Solution
Implement extensive configuration reuse capabilities:
1.  **Inheritance (`extends`)**: Allow a config to inherit defaults from a parent.
2.  **Imports (`defaults`)**: Allow including shared definition files.
3.  **Metric Templates**: Define reusable groups of metrics.

## Architecture

### 1. New Keywords (Raw YAML Level)

We will process these keywords **before** Pydantic validation.

```yaml
# child.yaml
extends: ./base.yaml
defaults:
  - ./common_metrics.yaml

sources:
  - name: my_source
    ...
```

### 2. Loading Logic Update (`src/quivra/config/loader.py`)

The `load_configs` method currently iterates over passed paths. We will refactor `_load_single_config` to be recursive.

```python
def load_raw_config_with_inheritance(path: Path, seen: set) -> dict:
    # 1. Read & Parse YAML
    # 2. Check circular dependencies
    # 3. Handle 'extends':
    #    base = load_raw_config_with_inheritance(extends_path)
    #    current = deep_merge(base, current)
    # 4. Handle 'defaults' (imports):
    #    for p in defaults:
    #       imported = load_raw_config_with_inheritance(p)
    #       current = deep_merge(current, imported) # or specific merge strategy
    return current
```

### 3. Merge Strategy

- **Dictionaries**: Deep merge. Keys in child overwrite parent.
- **Lists** (e.g., `sources`, `checks`): 
    - Default behavior: **Append**? Or **Replace**?
    - For `sources` and `checks`, we generally want to **accumulate**.
    - For simple lists like `columns`, maybe replace?
    - **Decision**: Lists are **concatenated** by default for top-level keys (`sources`, `checks`). For deeper keys, we might need a specific strategy or just stick to "replace" to be safe, or "append" for all.
    - *Refinement*: Let's stick to "Top-level lists (checks, sources) append; others replace". Using `quivra.config.utils.deep_merge(target, source, merge_lists=True)`.

### 4. Templated Metrics

Add a `templates` section to `RootConfig`.

```yaml
templates:
  metrics:
    standard_dq:
      - metric: not_null
      - metric: unique
      - metric: schema_match

checks:
  - scope: each_column
    metrics:
      - template: standard_dq
```

*Note: This might be handled better in DSL v2 planning, but we can add basic support now.*

## Implementation Steps

1.  **Utilities**: Create `deep_merge` helper in `src/quivra/config/utils.py`.
2.  **Loader**: Refactor `ConfigLoader` to support recursion and `extends/defaults`.
3.  **Models**: Update `RootConfig` to allow `extends` and `defaults` fields (as implementation details, or remove them before validation).
4.  **Testing**: Create circular dependency tests, multi-level inheritance tests.

## Compatibility

- Completely backward compatible. Old configs don't use these keys.
