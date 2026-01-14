# Planning Doc: dbt Export CLI Command (10.5.1)

**Task**: Implement `quivra export-dbt` CLI command
**Complexity**: Medium
**Priority**: Could
**Status**: Planning

## Overview

Create a CLI command that exports Quivra validation configurations to dbt-compatible `schema.yml` format. This enables users to:
- Migrate Quivra checks to dbt
- Run equivalent validations in dbt projects
- Share checks across different validation frameworks

## Goals

1. Export Quivra configs to dbt `schema.yml` format
2. Map Quivra metrics to dbt test equivalents
3. Support standard dbt test types (relationships, accepted_values, not_null, unique)
4. Handle unmappable metrics gracefully with warnings

## Non-Goals (Future Tasks)

- dbt manifest.json parsing (10.5.5, 10.5.6)
- Auto-discovery of dbt models (10.5.8, 10.5.9)
- Full bidirectional sync

## Design

### CLI Interface

```bash
# Basic usage
quivra export-dbt -c config.yaml -o schema.yml

# Optional: specify output format (v1 vs v2)
quivra export-dbt -c config.yaml -o schema.yml --dbt-version 2

# Optional: only export specific sources
quivra export-dbt -c config.yaml --source users -o users_schema.yml
```

### Mapping Strategy

#### Quivra → dbt Test Mappings

| Quivra Metric | dbt Test | Notes |
|---------------|----------|-------|
| `column_not_null` | `not_null` | Direct 1:1 mapping |
| `column_unique` | `unique` | Direct 1:1 mapping |
| `column_accepted_values` | `accepted_values` | Requires `parameters.values` list |
| Foreign key checks | `relationships` | Map to `to:` and `field:` |

#### Unmappable Metrics

- Statistical metrics (mean, std, etc.) → Export as **custom test placeholders**
- Complex aggregations → Add TODO comments
- Custom metrics → Export as dbt macro stubs with warnings

### Output Format

```yaml
# schema.yml output
version: 2

models:
  - name: users
    description: "Exported from Quivra config.yaml"
    columns:
      - name: email
        description: "User email address"
        tests:
          - not_null
          - unique
      
      - name: status
        tests:
          - accepted_values:
              values: ['active', 'inactive', 'pending']
      
      - name: organization_id
        tests:
          - relationships:
              to: ref('organizations')
              field: id
```

### Implementation Plan

#### Phase 1: Core Exporter (this task)

**File**: `src/quivra/cli/dbt.py`

```python
"""dbt integration utilities."""

from pathlib import Path
from typing import Any
import yaml

from ..config import RootConfig
from ..log import logger


class DbtExporter:
    """Export Quivra config to dbt schema.yml format."""
    
    def __init__(self, config: RootConfig, dbt_version: int = 2):
        self.config = config
        self.dbt_version = dbt_version
        self.unmapped_metrics: list[dict[str, Any]] = []
    
    def export(self) -> dict[str, Any]:
        """Generate dbt schema.yml structure."""
        models = []
        
        for source in self.config.sources:
            model = self._export_source(source)
            if model:
                models.append(model)
        
        schema = {
            "version": self.dbt_version,
            "models": models
        }
        
        if self.unmapped_metrics:
            logger.warning(
                f"Found {len(self.unmapped_metrics)} unmappable metrics. "
                "See output comments for details."
            )
        
        return schema
    
    def _export_source(self, source) -> dict[str, Any]:
        """Export a single data source as a dbt model."""
        # Implementation details...
        pass
    
    def _map_metric_to_dbt_test(self, metric_name: str, params: dict) -> dict | None:
        """Map Quivra metric to dbt test."""
        # Core mapping logic
        pass


def export_dbt_command(
    config_path: Path,
    output_path: Path,
    dbt_version: int = 2,
    source_filter: str | None = None
):
    """CLI entrypoint for dbt export."""
    from ..config.loader import load_config
    
    # Load config
    cfg = load_config(config_path)
    
    # Create exporter
    exporter = DbtExporter(cfg, dbt_version=dbt_version)
    
    # Apply source filter if provided
    if source_filter:
        cfg.sources = [s for s in cfg.sources if s.name == source_filter]
    
    # Export to dbt format
    schema = exporter.export()
    
    # Write output
    with open(output_path, 'w') as f:
        yaml.dump(schema, f, sort_keys=False, default_flow_style=False)
    
    logger.info(f"Exported dbt schema to {output_path}")
```

#### Phase 2: CLI Integration

**File**: `src/quivra/cli/main.py` (add new command)

```python
@app.command()
def export_dbt(
    config: Annotated[Path, typer.Option("--config", "-c", help="Quivra config file")],
    output: Annotated[Path, typer.Option("--output", "-o", help="Output schema.yml path")],
    dbt_version: Annotated[int, typer.Option(help="dbt schema version")] = 2,
    source: Annotated[str | None, typer.Option(help="Filter to specific source")] = None,
):
    """Export Quivra config to dbt schema.yml format."""
    from .dbt import export_dbt_command
    export_dbt_command(config, output, dbt_version, source)
```

#### Phase 3: Testing

**File**: `tests/unit/test_dbt_export.py`

```python
"""Tests for dbt export functionality."""

import pytest
from pathlib import Path
from quivra.cli.dbt import DbtExporter
from quivra.config import RootConfig


def test_export_not_null_metric():
    """Test exporting column_not_null to dbt not_null."""
    # ...

def test_export_unique_metric():
    """Test exporting column_unique to dbt unique."""
    # ...

def test_export_accepted_values():
    """Test exporting column_accepted_values to dbt accepted_values."""
    # ...

def test_unmapped_metric_warning():
    """Test that unmappable metrics generate warnings."""
    # ...
```

## Success Criteria

- [ ] `quivra export-dbt` command exists and runs without error
- [ ] Maps `column_not_null` → dbt `not_null` test
- [ ] Maps `column_unique` → dbt `unique` test
- [ ] Maps parameterized metrics to `accepted_values` where applicable
- [ ] Generates valid YAML output (parseable by dbt)
- [ ] Warns on unmappable metrics with clear messages
- [ ] Unit tests cover core mapping logic
- [ ] Can export multi-source configs

## Risks & Mitigations

**Risk**: dbt schema format changes between versions
- **Mitigation**: Support v1 and v2 with `--dbt-version` flag

**Risk**: Many Quivra metrics don't map cleanly to dbt
- **Mitigation**: Export as commented placeholders, warn users

**Risk**: Users expect full feature parity
- **Mitigation**: Clear docs stating scope and limitations

## Future Enhancements (Other Tasks)

- 10.5.2: Export to dbt schema.yml (more metrics)
- 10.5.3: Map to dbt-utils macros
- 10.5.5: Parse dbt manifest.json (reverse direction)
- 10.5.10: Full DBT_INTEGRATION.md documentation

## References

- [dbt schema.yml docs](https://docs.getdbt.com/reference/resource-properties/schema)
- [dbt tests documentation](https://docs.getdbt.com/docs/build/data-tests)
- Quivra metrics registry: `src/quivra/metrics/`
