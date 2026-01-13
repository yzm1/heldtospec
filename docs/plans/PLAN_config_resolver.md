# Config Resolver Implementation Plan

**Task ID**: 17.15.2  
**Complexity**: Medium  
**Priority**: Could  
**Dependencies**: 17.15.1 (completed - extends/includes fields defined)

## Overview

Implement a `ConfigResolver` class that resolves config inheritance and composition by loading parent configs via `extends` and merging partial configs via `includes`.

## Requirements

### Core Functionality

1. **Load Config Files**
   - Support YAML/JSON config files
   - Handle relative paths (relative to current config file)
   - Handle absolute paths
   - Return `RootConfig` objects

2. **Resolve `extends` (Single Inheritance)**
   - If `extends: base.yaml` is present, load parent first
   - Merge current config over parent (child overrides parent)
   - Use existing `RootConfig.merge()` method

3. **Resolve `includes` (Composition)**
   - Load multiple partial config files
   - Merge them in order (last wins for conflicts)
   - Apply after `extends` resolution

4. **Path Resolution**
   - Relative paths resolved relative to config file directory
   - Support file:// URLs
   - Do NOT implement HTTP/S3 yet (that's task 17.15.5)

## Design

### Class Structure

```python
# src/quivra/config/resolver.py

from pathlib import Path
from typing import Optional
from .models import RootConfig
from .loader import load_config_file  # existing function

class ConfigResolver:
    """Resolves config inheritance and composition.
    
    Handles:
    - Single inheritance via 'extends'
    - Multiple includes via 'includes'
    - Relative/absolute path resolution
    """
    
    def __init__(self, base_path: Path | None = None):
        """Initialize resolver.
        
        Args:
            base_path: Base directory for resolving relative paths.
                       Defaults to current working directory.
        """
        self.base_path = base_path or Path.cwd()
    
    def resolve(self, config_path: Path | str) -> RootConfig:
        """Load and resolve a config file with inheritance.
        
        Args:
            config_path: Path to config file
            
        Returns:
            Fully resolved RootConfig
        """
        return self._resolve_recursive(config_path, visited=set())
    
    def _resolve_recursive(
        self, 
        config_path: Path | str,
        visited: set[Path]
    ) -> RootConfig:
        """Recursively resolve config with cycle detection.
        
        Args:
            config_path: Path to config file
            visited: Set of already-visited paths (cycle detection)
            
        Returns:
            Resolved RootConfig
            
        Raises:
            ConfigError: If cycle detected or file not found
        """
        # 1. Normalize path
        # 2. Check for cycles
        # 3. Load base config
        # 4. Resolve extends (if present)
        # 5. Resolve includes (if present)
        # 6. Merge all configs
        # 7. Return merged result
        pass
    
    def _resolve_path(self, path: str | Path, relative_to: Path) -> Path:
        """Resolve a config path relative to another path.
        
        Args:
            path: Path to resolve
            relative_to: Reference path for relative resolution
            
        Returns:
            Absolute Path
        """
        pass
```

### Integration Points

1. **Config Loader** (`src/quivra/config/loader.py`)
   - Update `load_config()` to use `ConfigResolver` when `extends`/`includes` present
   - Keep backward compatibility for simple configs

2. **CLI** (`src/quivra/cli.py`)
   - No changes needed - CLI already calls `load_config()`

3. **Error Handling**
   - Detect circular inheritance (A extends B extends A)
   - Clear error messages for missing files
   - Validation errors propagate from Pydantic

## Implementation Steps

1. **Create `src/quivra/config/resolver.py`**
   - Implement `ConfigResolver` class
   - Implement `_resolve_path()` helper
   - Implement `_resolve_recursive()` with cycle detection

2. **Update `src/quivra/config/loader.py`**
   - Import `ConfigResolver`
   - Check if config has `extends` or `includes`
   - Use `ConfigResolver.resolve()` if needed

3. **Write Unit Tests** (`tests/unit/config/test_resolver.py`)
   - Test simple inheritance (A extends B)
   - Test includes (A includes [B, C])
   - Test combined (A extends B, includes [C, D])
   - Test cycle detection
   - Test relative path resolution
   - Test missing file errors

4. **Update Documentation**
   - Task 17.15.13 will document this feature

## Testing Strategy

### Unit Tests

```python
# tests/unit/config/test_resolver.py

def test_extends_single_parent():
    # parent.yaml has data_sources: [A]
    # child.yaml extends parent.yaml, adds data_sources: [B]
    # Result: [A, B] (or [B] if B overrides A by name)
    pass

def test_includes_multiple():
    # base.yaml includes [sources.yaml, tasks.yaml]
    # Result: merged config from all three files
    pass

def test_cycle_detection():
    # a.yaml extends b.yaml
    # b.yaml extends a.yaml
    # Should raise ConfigError
    pass

def test_relative_path_resolution():
    # config/prod/main.yaml extends ../base.yaml
    # Should resolve to config/base.yaml
    pass
```

### Integration Tests

- Create example configs in `tests/fixtures/config_inheritance/`
- Test real-world inheritance scenarios
- Verify CLI works with inherited configs

## Dependencies

- **Completed**: 17.15.1 (extends/includes fields in RootConfig)
- **Uses**: Existing `RootConfig.merge()` method
- **Uses**: Existing `load_config_file()` function

## Blocked Tasks

Once 17.15.2 is complete, these tasks become available:
- 17.15.3: Implement deep merge logic (High)
- 17.15.4: Implement cycle detection (Medium) - basic version included
- 17.15.5: Implement remote config fetching (High)
- 17.15.8: Add `--show-resolved` CLI flag (Low)

## Notes

- This is a **Could** priority task - nice to have but not critical
- Focus on local file resolution first
- HTTP/S3 support deferred to 17.15.5
- Keep implementation simple and readable
- Leverage existing `RootConfig.merge()` method
