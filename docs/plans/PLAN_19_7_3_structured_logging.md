# Plan: Structured Logging with Correlation IDs (Task 19.7.3)

## Objective
Enhance `src/quivra/log.py` to support:
1.  **Structured JSON Logging**: Machine-readable logs for production/cloud environments.
2.  **Correlation IDs**: Trace execution flow via a context-local unique ID.

## Scope
-   **File**: `src/quivra/log.py`
-   **Configuration**: Environment variables (e.g., `QUIVRA_LOG_JSON`).

## Design

### 1. ContextVars for Correlation ID
-   Use `contextvars.ContextVar` to store a `correlation_id`.
-   Provide a helper `set_correlation_id(id)` and `get_correlation_id()`.
-   Middleware/Decorators can set this (e.g., at start of Pipeline execution).

### 2. Custom Formatter
-   Create `JSONFormatter` class inheriting from `logging.Formatter`.
-   Output JSON object with keys:
    -   `timestamp` (ISO8601)
    -   `level`
    -   `message`
    -   `logger`
    -   `correlation_id` (if present)
    -   `extra` (any extra fields)

### 3. Integration
-   Update `configure_logging()` in `log.py` to check `QUIVRA_LOG_JSON`.
-   If set, replace standard `rich` or `StreamHandler` with one using `JSONFormatter`.

## Implementation Steps
1.  Modify `src/quivra/log.py`:
    -   Add `correlation_id` context var.
    -   Add `JSONFormatter`.
    -   Update configuration logic.
2.  Unit Tests `tests/unit/test_log_structured.py`:
    -   Verify JSON output.
    -   Verify correlation ID propagation.

