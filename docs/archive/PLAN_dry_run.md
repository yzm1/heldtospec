# Design: Dry-Run Mode

**Status**: Draft  
**Priority**: Should  
**Complexity**: Low  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra has no way to validate configuration without running:

1. **Config validation** - Can't check config syntax without loading data
2. **Slow feedback** - Must load large datasets to find config errors
3. **Cost concerns** - Testing against cloud data incurs costs
4. **CI/CD validation** - Can't validate config changes without execution
5. **Debugging difficulty** - Hard to see what *would* happen

## 2. Goals

- **G1**: Validate config file syntax and schema without data loading
- **G2**: Show what sources would be loaded
- **G3**: Show what metrics would be evaluated
- **G4**: Verify source accessibility without full load
- **G5**: Estimate execution time and resources

## 3. Non-Goals

- **NG1**: Partial data loading for testing
- **NG2**: Mock data generation
- **NG3**: Simulation of metric results

## 4. Technical Design

### 4.1 Dry-Run Levels

| Level | Description | Data Access |
|-------|-------------|-------------|
| `--dry-run` | Validate config only | None |
| `--dry-run=schema` | + Verify source schemas | Metadata only |
| `--dry-run=count` | + Get row counts | Minimal scan |

### 4.2 Dry-Run Output

```yaml
# quivra run config.yaml --dry-run
Dry Run Summary
===============

Config Validation: ✅ Valid

Sources (3):
  ✅ users: data/users.csv (local)
  ✅ orders: s3://bucket/orders.parquet (remote)
  ❌ products: https://api.example.com/products.json (unreachable)

Metrics (12):
  - row_count (users): min=1000
  - null_check (users.email): max_null_fraction=0.01
  - regex_match (users.phone): pattern=^\+\d{10,}$
  ... (9 more)

Estimated Execution:
  - Data load: ~5-10 seconds
  - Metric evaluation: ~2-5 seconds
  - Total: ~7-15 seconds

Issues Found: 1
  ⚠️  Source 'products' is unreachable: Connection refused
```

### 4.3 Configuration Schema

```yaml
# quivra.yaml (no changes needed)
# Dry-run is a runtime option, not config
```

### 4.4 Core Components

#### 4.4.1 DryRunLevel Enum

```python
# src/quivra/dryrun.py

from enum import Enum
from dataclasses import dataclass
from typing import List, Optional

class DryRunLevel(Enum):
    CONFIG = "config"    # Config validation only
    SCHEMA = "schema"    # + Verify source schemas
    COUNT = "count"      # + Get row counts

@dataclass
class DryRunResult:
    """Result of dry-run validation."""
    
    config_valid: bool
    config_errors: List[str]
    sources: List["SourceCheck"]
    metrics: List["MetricInfo"]
    warnings: List[str]
    estimated_time: Optional[str]

@dataclass
class SourceCheck:
    name: str
    path: str
    source_type: str  # local, s3, http, database
    accessible: bool
    error: Optional[str] = None
    schema: Optional[dict] = None
    row_count: Optional[int] = None

@dataclass
class MetricInfo:
    name: str
    source: str
    column: Optional[str]
    params: dict
```

#### 4.4.2 DryRunExecutor

```python
# src/quivra/dryrun.py (continued)

import polars as pl
from pathlib import Path

class DryRunExecutor:
    """Executes dry-run validation."""
    
    def __init__(self, config: dict, level: DryRunLevel = DryRunLevel.CONFIG):
        self.config = config
        self.level = level
    
    def execute(self) -> DryRunResult:
        """Execute dry-run validation."""
        
        # Step 1: Validate config
        config_valid, config_errors = self._validate_config()
        
        if not config_valid:
            return DryRunResult(
                config_valid=False,
                config_errors=config_errors,
                sources=[],
                metrics=[],
                warnings=[],
                estimated_time=None,
            )
        
        # Step 2: Check sources
        sources = self._check_sources()
        
        # Step 3: Collect metric info
        metrics = self._collect_metrics()
        
        # Step 4: Estimate time
        estimated = self._estimate_time(sources)
        
        # Step 5: Collect warnings
        warnings = self._collect_warnings(sources)
        
        return DryRunResult(
            config_valid=True,
            config_errors=[],
            sources=sources,
            metrics=metrics,
            warnings=warnings,
            estimated_time=estimated,
        )
    
    def _validate_config(self) -> tuple[bool, List[str]]:
        """Validate config syntax and schema."""
        errors = []
        
        # Check required fields
        if "sources" not in self.config:
            errors.append("Missing required field: 'sources'")
        if "metrics" not in self.config:
            errors.append("Missing required field: 'metrics'")
        
        # Validate source configs
        for i, source in enumerate(self.config.get("sources", [])):
            if "name" not in source:
                errors.append(f"Source {i}: Missing required field 'name'")
            if "path" not in source and "query" not in source:
                errors.append(f"Source {i}: Missing 'path' or 'query'")
        
        # Validate metric configs
        for i, metric in enumerate(self.config.get("metrics", [])):
            if not metric:
                errors.append(f"Metric {i}: Empty metric definition")
        
        return len(errors) == 0, errors
    
    def _check_sources(self) -> List[SourceCheck]:
        """Check source accessibility."""
        checks = []
        
        for source in self.config.get("sources", []):
            name = source.get("name", "unknown")
            path = source.get("path", "")
            source_type = self._detect_source_type(path)
            
            check = SourceCheck(
                name=name,
                path=path,
                source_type=source_type,
                accessible=False,
            )
            
            try:
                if source_type == "local":
                    check.accessible = Path(path).exists()
                    if not check.accessible:
                        check.error = "File not found"
                    elif self.level in (DryRunLevel.SCHEMA, DryRunLevel.COUNT):
                        check.schema = self._get_schema(path)
                        if self.level == DryRunLevel.COUNT:
                            check.row_count = self._get_row_count(path)
                        check.accessible = True
                
                elif source_type in ("s3", "http"):
                    # Light check - just verify URL format
                    check.accessible = True  # Assume accessible
                    if self.level in (DryRunLevel.SCHEMA, DryRunLevel.COUNT):
                        check.schema = self._get_schema(path)
                        if self.level == DryRunLevel.COUNT:
                            check.row_count = self._get_row_count(path)
                
                else:
                    check.accessible = True  # Assume accessible
                    
            except Exception as e:
                check.accessible = False
                check.error = str(e)
            
            checks.append(check)
        
        return checks
    
    def _detect_source_type(self, path: str) -> str:
        """Detect source type from path."""
        if path.startswith("s3://"):
            return "s3"
        elif path.startswith(("http://", "https://")):
            return "http"
        elif path.startswith(("postgresql://", "mysql://")):
            return "database"
        else:
            return "local"
    
    def _get_schema(self, path: str) -> dict:
        """Get schema without loading full data."""
        # Use Polars lazy scan to get schema only
        if path.endswith(".parquet"):
            df = pl.scan_parquet(path)
        elif path.endswith(".csv"):
            df = pl.scan_csv(path)
        else:
            df = pl.scan_parquet(path)  # Default to parquet
        
        return {name: str(dtype) for name, dtype in df.schema.items()}
    
    def _get_row_count(self, path: str) -> int:
        """Get row count with minimal scan."""
        if path.endswith(".parquet"):
            return pl.scan_parquet(path).select(pl.count()).collect().item()
        elif path.endswith(".csv"):
            return pl.scan_csv(path).select(pl.count()).collect().item()
        return 0
    
    def _collect_metrics(self) -> List[MetricInfo]:
        """Collect metric information."""
        metrics = []
        for metric_config in self.config.get("metrics", []):
            # Parse metric config (simplified)
            if isinstance(metric_config, dict):
                for name, params in metric_config.items():
                    metrics.append(MetricInfo(
                        name=name,
                        source=params.get("source", "default"),
                        column=params.get("column"),
                        params=params,
                    ))
        return metrics
    
    def _estimate_time(self, sources: List[SourceCheck]) -> str:
        """Estimate execution time."""
        total_rows = sum(s.row_count or 0 for s in sources)
        
        if total_rows == 0:
            return "~1-5 seconds"
        elif total_rows < 100_000:
            return "~5-10 seconds"
        elif total_rows < 1_000_000:
            return "~10-30 seconds"
        elif total_rows < 10_000_000:
            return "~1-5 minutes"
        else:
            return "~5+ minutes"
    
    def _collect_warnings(self, sources: List[SourceCheck]) -> List[str]:
        """Collect warnings from checks."""
        warnings = []
        for source in sources:
            if not source.accessible:
                warnings.append(f"Source '{source.name}' is unreachable: {source.error}")
        return warnings
```

### 4.5 CLI Integration

```bash
# Validate config only
quivra run config.yaml --dry-run

# Validate + check schemas
quivra run config.yaml --dry-run=schema

# Validate + check row counts
quivra run config.yaml --dry-run=count

# Validate config without running (alias)
quivra validate config.yaml
```

### 4.6 Exit Codes for Dry-Run

| Code | Meaning |
|------|---------|
| 0 | Config valid, all sources accessible |
| 1 | Config invalid |
| 2 | Config valid, but some sources unreachable |

## 5. Implementation Plan

### Phase 1: Config Validation (Must)
1. Create `src/quivra/dryrun.py`
2. Implement config validation
3. Add --dry-run flag

### Phase 2: Source Checking (Should)
4. Implement source accessibility checks
5. Add schema extraction
6. Add row count extraction

### Phase 3: Output Formatting (Should)
7. Create human-readable dry-run output
8. Create JSON dry-run output
9. Add time estimation

### Phase 4: Alias Command (Could)
10. Add `quivra validate` command
11. Document dry-run usage

## 6. Testing Strategy

### Unit Tests
- Test config validation
- Test source type detection
- Test schema extraction

### Integration Tests
- Test with valid configs
- Test with invalid configs
- Test with unreachable sources

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.14.1 | Create `src/quivra/dryrun.py` with DryRunLevel | Low | Must |
| 17.14.2 | Implement config validation logic | Medium | Must |
| 17.14.3 | Add --dry-run flag to CLI | Low | Must |
| 17.14.4 | Implement source accessibility checks | Medium | Should |
| 17.14.5 | Implement schema extraction (--dry-run=schema) | Medium | Should |
| 17.14.6 | Implement row count extraction (--dry-run=count) | Low | Should |
| 17.14.7 | Create human-readable dry-run output | Low | Should |
| 17.14.8 | Create JSON dry-run output | Low | Should |
| 17.14.9 | Add execution time estimation | Low | Could |
| 17.14.10 | Add `quivra validate` command alias | Low | Could |
| 17.14.11 | Write unit tests for dry-run | Medium | Must |
| 17.14.12 | Document dry-run mode | Low | Should |
