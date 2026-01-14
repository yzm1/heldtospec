# Plan: Update Data Loaders to Use Managed Resources

**Task ID**: 17.18.13
**Feature**: Resource Cleanup
**Status**: In Progress

## Objective

Update existing data loaders in `src/quivra/ingest/` to use `ManagedResource` classes (specifically `ManagedFileHandle` and a new `ManagedFsspecFile`) instead of raw `open()` or `fsspec.open()`. This ensures that file handles are tracked by the `CleanupRegistry` and can be closed gracefully in case of signals, exceptions, or cancellation, improving the robustness of the application.

## Analysis

### Existing Managed Resources

`src/quivra/resources.py` defines:
- `ManagedResource`: Base class.
- `ManagedTempFile`: Creates and manages a temp file.
- `ManagedTempDir`: Creates and manages a temp directory.
- `ManagedFileHandle`: Wraps `open()`.
- `ManagedDBConnection`: Wraps generic DB connections.
- `ManagedDataFrame`: Wraps DataFrames for memory cleanup.

### Gap Analysis

1.  **Missing `fsspec` Support**: Many loaders (`xml`, `yaml`, `toml`, `json`, `duckdb`) use `fsspec.open()` to support remote files. `ManagedFileHandle` only supports built-in `open()`.
2.  **Generic `open()` Usage**: Some loaders use `open()` directly for local files. These should be upgraded to `ManagedFileHandle`.

### Target Files

The following files were identified as using `open()` or `fsspec.open()`:

1.  `src/quivra/ingest/xml.py`: Use `ManagedFsspecFile`.
2.  `src/quivra/ingest/yaml.py`: Use `ManagedFsspecFile`.
3.  `src/quivra/ingest/toml.py`: Use `ManagedFsspecFile`.
4.  `src/quivra/ingest/json.py`: Use `ManagedFsspecFile`.
5.  `src/quivra/ingest/json_streaming.py`: Use `ManagedFileHandle` (for local) and `ManagedFsspecFile` (for remote).
6.  `src/quivra/ingest/duckdb.py`: Use `ManagedFileHandle`.

## Design

### 1. `ManagedFsspecFile`

We need a new managed resource in `src/quivra/resources.py`:

```python
class ManagedFsspecFile(ManagedResource):
    """
    Wraps fsspec.open() to ensure the file is closed on cleanup.
    """
    def __init__(
        self,
        path: str,
        mode: str = "rb",
        priority: CleanupPriority = CleanupPriority.NORMAL,
        **kwargs # passed to fsspec.open
    ):
        ...
        self._fs_open_context = fsspec.open(path, mode=mode, **kwargs)
        self._file = self._fs_open_context.__enter__()
        ...

    def cleanup(self) -> None:
        if self._fs_open_context:
             # fsspec open returns a context manager, we need to exit it or close the file.
             # self._file.close() should be sufficient if it's the file object.
             # But proper way for context manager is __exit__.
             ...
```

Actually, `fsspec.open` context manager yields an `OpenFile` instance or the file-like object depending on version/usage. Usually it yields a file-like object. Calling `close()` on that object is correct.

### 2. Implementation Steps

1.  Implement `ManagedFsspecFile` in `src/quivra/resources.py`.
    *   Add `fsspec` import (make sure it's available, it is).
2.  Update `src/quivra/ingest/xml.py` to use `ManagedFsspecFile`.
3.  Update `src/quivra/ingest/yaml.py` to use `ManagedFsspecFile`.
4.  Update `src/quivra/ingest/toml.py` to use `ManagedFsspecFile`.
5.  Update `src/quivra/ingest/json.py` to use `ManagedFsspecFile`.
6.  Update `src/quivra/ingest/json_streaming.py` to use `ManagedFileHandle`/`ManagedFsspecFile`.
7.  Update `src/quivra/ingest/duckdb.py` to use `ManagedFileHandle`.

## Risks

-   **Performance**: Slight overhead of registering/unregistering with `CleanupRegistry`. Negligible for IO operations.
-   **Compatibility**: Ensure `ManagedFsspecFile` behaves exactly like the file object returned by `fsspec.open`. It should probably delegate methods (`read`, `seek`, `__iter__`, etc.) or be a proxy. `ManagedFileHandle` forwards methods.

## Verification

-   Run existing unit tests for each loader.
-   Run `tests/integration/test_resource_cleanup.py` (if exists) or add a test case verifying that `ManagedFsspecFile` registers itself.

