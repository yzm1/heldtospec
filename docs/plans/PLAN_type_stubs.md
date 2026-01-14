# Planning Doc: Type Stubs (.pyi files)

**Task ID**: 19.14.2  
**Complexity**: Medium  
**Priority**: Could  
**Owner**: A1  
**Date**: 2026-01-14

## Goal

Add comprehensive type stub (.pyi) files to improve type checking and IDE support for Quivra users. Type stubs provide explicit type information without cluttering implementation code, improving developer experience and enabling better static analysis.

## Background

Python type stubs (.pyi files) are:
- Separate from implementation files (.py)
- Contain only type signatures, no implementation
- Processed by type checkers (mypy, pyright, Pylance)
- Improve IDE autocomplete and type inference
- Allow gradual typing without modifying source

## Scope

### In Scope
1. Create .pyi stubs for public API modules:
   - `src/quivra/__init__.py` → `src/quivra/__init__.pyi`
   - `src/quivra/config/models.py` → `.pyi`
   - `src/quivra/metrics/` public interfaces
   - `src/quivra/evaluator.py` → `.pyi`
   - `src/quivra/registry.py` → `.pyi`
2. Type protocol definitions for plugin interfaces
3. Generic type parameters where applicable
4. Comprehensive docstrings in stubs
5. PEP 561 compliance (`py.typed` marker)

### Out of Scope
- Internal implementation details (private modules)
- CLI modules (already well-typed in source)
- Test modules
- Complete coverage of all modules (focus on public API)

## Technical Design

### File Structure
```
src/quivra/
├── __init__.pyi              # Main exports
├── py.typed                  # PEP 561 marker
├── config/
│   ├── __init__.pyi
│   └── models.pyi            # RootConfig, DataSource, etc.
├── metrics/
│   ├── __init__.pyi
│   └── base.pyi              # Metric protocol
├── evaluator.pyi             # Pipeline executor
├── registry.pyi              # Metric registration
└── validation/
    ├── __init__.pyi
    └── models.pyi            # ValidationResult, etc.
```

### Key Types to Define

#### 1. Public API (`__init__.pyi`)
```python
from typing import Any, Protocol

from .config.models import RootConfig
from .evaluator import evaluate
from .registry import register_metric

__version__: str

def validate_config(config_path: str) -> RootConfig: ...
def list_metrics() -> list[dict[str, Any]]: ...
```

#### 2. Metric Protocol (`metrics/base.pyi`)
```python
from typing import Protocol, Any
import polars as pl

class Metric(Protocol):
    name: str
    description: str
    
    def compute(self, df: pl.DataFrame, **kwargs: Any) -> pl.DataFrame: ...
```

#### 3. Config Models (`config/models.pyi`)
```python
from typing import Optional, Any
from pydantic import BaseModel

class DataSource(BaseModel):
    name: str
    files: list[FileSpec]
    ...

class RootConfig(BaseModel):
    sources: list[DataSource]
    validate: list[ValidationTask]
    ...
```

#### 4. Evaluator (`evaluator.pyi`)
```python
from .config.models import RootConfig
from .validation.models import ValidationResult

def evaluate(config: RootConfig) -> ValidationResult: ...
```

### Generic Type Parameters

Use TypeVars for generic functions:
```python
from typing import TypeVar, Callable

T = TypeVar('T')
MetricFunc = Callable[[pl.DataFrame], pl.DataFrame]
```

### Protocol Definitions

Define structural types for plugin interfaces:
```python
class MetricProtocol(Protocol):
    @property
    def name(self) -> str: ...
    
    def compute(self, df: pl.DataFrame) -> pl.DataFrame: ...

class OutputPlugin(Protocol):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None: ...
```

## Implementation Plan

### Phase 1: Core API Stubs (High Priority)
1. Create `src/quivra/py.typed` marker file (empty)
2. Create `src/quivra/__init__.pyi` with main exports
3. Create `src/quivra/config/models.pyi` with config types
4. Create `src/quivra/evaluator.pyi` with evaluation functions

### Phase 2: Metrics & Validation (Medium Priority)
5. Create `src/quivra/metrics/base.pyi` with Metric protocol
6. Create `src/quivra/registry.pyi` with registration functions
7. Create `src/quivra/validation/models.pyi` with result types

### Phase 3: Plugin Interfaces (Lower Priority)
8. Create stub files for output plugins
9. Create stub files for loader plugins
10. Document type stub usage in `docs/DEVELOPMENT.md`

## Testing Strategy

### Type Checker Validation
1. Run `mypy` on stub files: `mypy src/quivra/*.pyi`
2. Verify no conflicts with implementation types
3. Test IDE autocomplete with stubs present

### Documentation Testing
4. Ensure stubs don't break Sphinx/MkDocs API documentation
5. Verify docstrings in stubs appear in generated docs

### User Experience Testing
6. Test in VS Code with Pylance (should show improved completions)
7. Test in PyCharm (should recognize stub types)
8. Create example usage scripts to verify type inference

## Success Criteria

- [ ] PEP 561 compliant (`py.typed` marker present)
- [ ] All public API functions have type stubs
- [ ] `mypy` passes on stub files with no errors
- [ ] IDE autocomplete improves for key functions
- [ ] No conflicts between stubs and implementation
- [ ] Stubs include comprehensive docstrings
- [ ] Documentation updated with stub file usage

## Risks & Mitigations

### Risk 1: Type Conflicts
**Risk**: Stubs might conflict with runtime types  
**Mitigation**: Use `mypy --check-untyped-defs` to validate both

### Risk 2: Maintenance Burden
**Risk**: Stubs drift from implementation  
**Mitigation**: Add CI check to compare stub signatures with implementations

### Risk 3: Breaking Changes
**Risk**: Users depend on stub types, breaking changes impact them  
**Mitigation**: Follow semantic versioning for type signature changes

## Dependencies

- None (standalone task)
- Recommended: Run after major API stabilization (v0.3.0+)

## References

- PEP 561: Distributing and Packaging Type Information
- PEP 484: Type Hints
- mypy documentation: https://mypy.readthedocs.io/en/stable/stubs.html
- Typeshed repository: https://github.com/python/typeshed

## Notes

- Focus on user-facing API, not internals
- Stubs should be minimal - only signatures, no implementation
- Consider using `stubgen` as starting point: `stubgen -p quivra -o stubs/`
- Type stubs are optional but significantly improve DX
