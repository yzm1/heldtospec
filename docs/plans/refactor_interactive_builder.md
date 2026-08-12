# Plan: Refactor Interactive Builder (Task 19.4.2)

**Owner**: A3
**Date**: 2026-01-10
**Complexity**: High
**Status**: Planned

## Context
The `src/quivra/builder/interactive.py` file has grown to ~1000 lines. It contains mixed concerns: file I/O, prompt handling, config generation logic, and the main wizard flow. This makes it hard to test and maintain.

## Objectives
1.  **Separation of Concerns**: Isolate prompt logic from business logic (file inspection, config validation).
2.  **Modularity**: Split the wizard into distinct steps (Data Source, Analysis Task, Metrics).
3.  **maintainability**: Reduce file size and improve readability.

## Proposed Architecture

We will restructure `src/quivra/builder/` as follows:

```
src/quivra/builder/
├── __init__.py          # Exports run_interactive_builder
├── core.py              # Main wizard loop (run_interactive_builder)
├── utils/
│   ├── __init__.py
│   ├── console.py       # UI helpers (standardized styling, error handling)
│   └── inspection.py    # inspect_file_schema, _get_available_columns_for_estimator
└── steps/
    ├── __init__.py
    ├── datasource.py    # _prompt_dataset, _prompt_file_spec
    ├── analysistask.py  # _prompt_estimator
    └── metrics.py       # _prompt_metric_parameters, _prompt_thresholds
```

## Migration Steps

1.  **Create Directory Structure**:
    *   Create `src/quivra/builder/utils/` and `src/quivra/builder/steps/`.
2.  **Extract Utils**:
    *   Move `inspect_file_schema` to `utils/inspection.py`.
    *   Create `utils/console.py` for common questionary usage patterns (optional, or just keep direct usage for now).
3.  **Extract Steps**:
    *   Move `_prompt_dataset` and `_prompt_file_spec` to `steps/datasource.py`.
    *   Move `_prompt_estimator` to `steps/analysistask.py`.
    *   Move `_prompt_metric_parameters` and `_prompt_thresholds` to `steps/metrics.py`.
4.  **Refactor Main Entry**:
    *   Update `src/quivra/builder/interactive.py` to import from new modules.
    *   (Optionally) rename `interactive.py` to `core.py` and expose via `__init__.py`.
5.  **Verify**:
    *   The `quivra --build-config` command (via restored `main.py`) relies on `quivra.builder.interactive.run_interactive_builder`. We must ensure the public API remains compatible.

## Testing Strategy
*   Since `interactive` is hard to unit test (requires partial mocking of user input), we will focus on regression testing the pure functions (inspection logic) and verifying the module imports correct.
*   We can't easily auto-test the full wizard flow without complex mocks, but we can verify syntax and imports.

