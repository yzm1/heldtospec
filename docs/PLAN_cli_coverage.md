# Plan for CLI Coverage (Task 6.2.8)

## Objective
Increase test coverage for `src/quivra/cli/main.py` from 12% to >80%.

## Current State
- `src/quivra/cli/main.py` has very low coverage (12%).
- `src/quivra/cli/errors.py`, `output.py`, `help_text.py` have high coverage.
- Existing tests (`tests/unit/cli/test_cli_commands.py`, `tests/e2e/test_cli_basic_flow.py`) cover some functionality but likely miss many branches in `main.py`.

## Strategy
The `main.py` file contains the core CLI logic: argument parsing, config loading, validation, execution loop, and error handling. We need to test these components in isolation where possible, or via integration tests that exercise specific paths.

### 1. `load_configs_from_paths`
- **Happy Path**: Load single file, load multiple files (merge).
- **Edge Cases**: Empty file, file with only comments.
- **Error Cases**: File not found, invalid YAML, invalid Pydantic model.

### 2. `_validate_metric_capabilities`
- **Happy Path**: Compatible metric and strategy.
- **Error Cases**: Incompatible metric (should raise ConfigError or log warning depending on implementation).

### 3. `main` function (via `run_cli` or similar entry point)
- **Argument Parsing**:
    - `--version`
    - `--list-metrics`
    - `--validate`
    - `--build` (if enabled/mocked)
    - `--config` (single/multiple)
    - `--out` / `--format`
    - `--verbose` / `--quiet`
- **Execution Flow**:
    - Successful run (exit code 0).
    - Threshold violation (exit code 3).
    - Config error (exit code 2).
    - Generic error (exit code 1).

## Implementation Steps
1.  Create `tests/unit/cli/test_cli_main.py` to target `src/quivra/cli/main.py` functions directly.
2.  Test `load_configs_from_paths` thoroughly.
3.  Test `_validate_metric_capabilities` with mocked registry/metrics.
4.  Test `main()` using `capsys` or `mock` to simulate command line args and verify calls to internal functions.

## Notes
- `BUILDER_AVAILABLE` is False, so builder paths might be unreachable.
- We need to mock `argparse` or `sys.argv` to test `main()`.
