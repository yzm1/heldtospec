# Design: Config Inheritance and Includes

**Status**: Draft  
**Priority**: Could  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra configs cannot share or inherit common settings:

1. **Copy-paste duplication** - Common settings repeated across configs
2. **Environment variants** - Separate prod/staging/dev configs with duplication
3. **Team standards** - No way to enforce shared base configs
4. **Maintenance burden** - Changes must be made in multiple files
5. **No modularity** - Can't compose configs from smaller pieces

## 2. Goals

- **G1**: Support config inheritance (`extends: base.yaml`)
- **G2**: Support config includes (`includes: [metrics.yaml, sources.yaml]`)
- **G3**: Support environment-specific overrides
- **G4**: Clear merge semantics (deep merge with override)
- **G5**: Cycle detection for circular references

## 3. Non-Goals

- **NG1**: Remote config fetching (URL-based includes)
- **NG2**: Config templating language
- **NG3**: Dynamic config generation

## 4. Technical Design

### 4.1 Inheritance vs Includes

| Feature | Syntax | Behavior |
|---------|--------|----------|
| Extends | `extends: base.yaml` | Single parent, full config inheritance |
| Includes | `includes: [a.yaml, b.yaml]` | Multiple partial configs, merged |

### 4.2 Configuration Syntax

```yaml
# prod.yaml - Extends base config
extends: base.yaml

sources:
  - name: users
    path: s3://prod-bucket/users.parquet  # Override path

# Settings from base.yaml are inherited unless overridden
```

```yaml
# config.yaml - Includes partial configs
includes:
  - sources/users.yaml
  - sources/orders.yaml
  - metrics/completeness.yaml
  - metrics/consistency.yaml

# Additional settings merged on top
runtime:
  log_level: debug
```

### 4.3 Merge Semantics

| Type | Behavior |
|------|----------|
| Scalar | Child overrides parent |
| List | Child replaces parent (no merge) |
| Dict | Deep merge (recursive) |
| List of named items | Merge by name, child overrides |

```yaml
# base.yaml
sources:
  - name: users
    path: local/users.csv
    options:
      header: true

# child.yaml
extends: base.yaml
sources:
  - name: users
    path: s3://bucket/users.parquet  # Overrides path
    # options.header is inherited
```

### 4.4 Core Components

#### 4.4.1 ConfigResolver

```python
# src/quivra/config/resolver.py

from pathlib import Path
from typing import Set, Dict, Any, List
import yaml

class ConfigResolver:
    """Resolves config inheritance and includes."""
    
    def __init__(self, base_path: Path):
        self.base_path = base_path
        self._resolved_cache: Dict[Path, dict] = {}
        self._resolution_stack: Set[Path] = set()
    
    def resolve(self, config_path: Path) -> dict:
        """Resolve config with all inheritance and includes."""
        
        abs_path = (self.base_path / config_path).resolve()
        
        # Check cache
        if abs_path in self._resolved_cache:
            return self._resolved_cache[abs_path]
        
        # Check for cycles
        if abs_path in self._resolution_stack:
            cycle = " -> ".join(str(p) for p in self._resolution_stack)
            raise ConfigCycleError(f"Circular config reference: {cycle} -> {abs_path}")
        
        self._resolution_stack.add(abs_path)
        
        try:
            # Load raw config
            with open(abs_path) as f:
                config = yaml.safe_load(f) or {}
            
            # Handle extends
            if "extends" in config:
                parent_path = Path(config.pop("extends"))
                parent = self.resolve(self.base_path / parent_path)
                config = self._deep_merge(parent, config)
            
            # Handle includes
            if "includes" in config:
                includes = config.pop("includes")
                for include_path in includes:
                    include = self.resolve(self.base_path / include_path)
                    config = self._deep_merge(config, include)
            
            self._resolved_cache[abs_path] = config
            return config
            
        finally:
            self._resolution_stack.discard(abs_path)
    
    def _deep_merge(self, base: dict, override: dict) -> dict:
        """Deep merge two dicts, override wins for conflicts."""
        result = base.copy()
        
        for key, value in override.items():
            if key in result:
                base_value = result[key]
                
                # Both are dicts - deep merge
                if isinstance(base_value, dict) and isinstance(value, dict):
                    result[key] = self._deep_merge(base_value, value)
                
                # Both are lists of named items - merge by name
                elif (isinstance(base_value, list) and isinstance(value, list) and
                      self._is_named_list(base_value) and self._is_named_list(value)):
                    result[key] = self._merge_named_lists(base_value, value)
                
                # Otherwise, override wins
                else:
                    result[key] = value
            else:
                result[key] = value
        
        return result
    
    def _is_named_list(self, lst: list) -> bool:
        """Check if list contains named items (dicts with 'name' key)."""
        return all(isinstance(item, dict) and "name" in item for item in lst)
    
    def _merge_named_lists(self, base: list, override: list) -> list:
        """Merge lists of named items by name."""
        result = {item["name"]: item for item in base}
        
        for item in override:
            name = item["name"]
            if name in result:
                # Merge with existing
                result[name] = self._deep_merge(result[name], item)
            else:
                # Add new
                result[name] = item
        
        return list(result.values())


class ConfigCycleError(Exception):
    """Raised when circular config reference is detected."""
    pass
```

#### 4.4.2 Environment Overrides

```python
# src/quivra/config/env.py

import os
from typing import Dict, Any

def apply_env_overrides(config: dict) -> dict:
    """Apply environment-specific overrides."""
    
    env = os.environ.get("QUIVRA_ENV", "default")
    
    if "environments" in config:
        env_config = config.get("environments", {}).get(env, {})
        config = deep_merge(config, env_config)
        del config["environments"]  # Remove env section after applying
    
    return config
```

### 4.5 Example Configs

#### Base Config

```yaml
# base.yaml
version: "1"

runtime:
  log_level: info
  parallel:
    enabled: true
    workers: 4

metrics:
  - row_count:
      min: 1
  - null_check:
      columns: ["*"]
      max_null_fraction: 0.1
```

#### Production Config

```yaml
# prod.yaml
extends: base.yaml

sources:
  - name: users
    path: s3://prod-bucket/users/

runtime:
  log_level: warning
```

#### Development Config

```yaml
# dev.yaml
extends: base.yaml

sources:
  - name: users
    path: ./test_data/users.csv

runtime:
  log_level: debug
  parallel:
    enabled: false
```

#### Modular Config

```yaml
# config.yaml
version: "1"

includes:
  - ./configs/sources/users.yaml
  - ./configs/sources/orders.yaml
  - ./configs/metrics/data_quality.yaml

runtime:
  log_level: info
```

### 4.6 CLI Integration

```bash
# Use config with inheritance
quivra run prod.yaml

# Show resolved config (after inheritance)
quivra config show prod.yaml --resolved

# Validate inheritance chain
quivra config validate prod.yaml --check-extends

# Use with environment override
QUIVRA_ENV=staging quivra run config.yaml
```

### 4.7 Path Resolution

| Path Type | Resolution |
|-----------|------------|
| Relative | Relative to including config |
| Absolute | As-is |
| Package | `quivra:///presets/base.yaml` (future) |

## 5. Implementation Plan

### Phase 1: Basic Inheritance (Should)
1. Create `src/quivra/config/resolver.py`
2. Implement `extends` support
3. Implement cycle detection

### Phase 2: Deep Merge (Should)
4. Implement deep merge logic
5. Implement named list merging
6. Handle edge cases

### Phase 3: Includes (Should)
7. Implement `includes` support
8. Support multiple includes
9. Order-aware merging

### Phase 4: Environment Overrides (Could)
10. Implement `environments` section
11. Add `QUIVRA_ENV` support
12. Document usage

### Phase 5: CLI Integration (Could)
13. Add `quivra config show --resolved`
14. Add `quivra config validate --check-extends`

## 6. Testing Strategy

### Unit Tests
- Test deep merge logic
- Test cycle detection
- Test named list merging

### Integration Tests
- Test inheritance chains
- Test multiple includes
- Test environment overrides

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.15.1 | Create `src/quivra/config/resolver.py` | Medium | Should |
| 17.15.2 | Implement `extends` keyword support | Medium | Should |
| 17.15.3 | Implement cycle detection | Low | Must |
| 17.15.4 | Implement deep merge logic | Medium | Should |
| 17.15.5 | Implement named list merging | Medium | Should |
| 17.15.6 | Implement `includes` keyword support | Medium | Should |
| 17.15.7 | Support multiple includes with ordering | Low | Should |
| 17.15.8 | Implement `environments` section | Medium | Could |
| 17.15.9 | Add QUIVRA_ENV environment variable | Low | Could |
| 17.15.10 | Add `quivra config show --resolved` | Low | Could |
| 17.15.11 | Add `quivra config validate --check-extends` | Low | Could |
| 17.15.12 | Write unit tests for config resolution | Medium | Must |
| 17.15.13 | Document config inheritance | Low | Should |
