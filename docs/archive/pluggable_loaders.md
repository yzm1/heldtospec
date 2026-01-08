# Plan: Pluggable Loader Architecture (Task 1.5.2)

**Status**: Draft
**Owner**: A1
**Date**: 2026-01-03

## Objective
Enable third-party packages to register custom data loaders with Quivra using Python's entry point mechanism. This allows extending Quivra to support new file formats without modifying the core codebase.

## Scope
- **1.5.2**: Implement entry point loading in `src/quivra/ingest/loaders.py`.

## Design

### 1. Entry Point Group
We will use the entry point group `quivra.loaders`.
Plugins should define entry points where the name is the file extension (e.g., `.avro`) and the value is the loader function.

Example `pyproject.toml` for a plugin:
```toml
[project.entry-points."quivra.loaders"]
".avro" = "my_plugin:read_avro"
```

### 2. Implementation (`src/quivra/ingest/loaders.py`)

We will add a function `load_plugins()` that discovers and registers entry points.

```python
import sys

if sys.version_info < (3, 10):
    from importlib_metadata import entry_points
else:
    from importlib.metadata import entry_points

def load_plugins():
    """Discover and register loaders from entry points."""
    eps = entry_points(group="quivra.loaders")
    for ep in eps:
        try:
            loader_func = ep.load()
            # Register the loader
            # The entry point name is the extension (e.g., ".avro")
            ext = ep.name
            if not ext.startswith("."):
                ext = "." + ext
            _LOADER_REGISTRY[ext.lower()] = loader_func
            logger.info(f"Registered plugin loader for '{ext}'")
        except Exception as e:
            logger.warning(f"Failed to load plugin '{ep.name}': {e}")
```

### 3. Integration
We need to call `load_plugins()` when the module is imported or when `get_loader` is called for the first time.
Calling it at module level is simplest but might cause import loops if plugins import Quivra.
Calling it lazily in `get_loader` is safer.

```python
_PLUGINS_LOADED = False

def get_loader(extension: str) -> LoaderFn | None:
    global _PLUGINS_LOADED
    if not _PLUGINS_LOADED:
        load_plugins()
        _PLUGINS_LOADED = True
    ...
```

## Implementation Steps

1.  **Update `src/quivra/ingest/loaders.py`**:
    - Import `entry_points`.
    - Implement `load_plugins`.
    - Call it lazily in `get_loader`.

2.  **Testing**:
    - Mock `entry_points` to return a fake entry point.
    - Verify `get_loader` returns the mocked loader.

## Verification
- Run `pytest tests/unit/test_ingest_loaders.py` (need to create this if not exists).
