# Implementation Plan: Output Format Options (Tasks 2.4.1-2.4.4)

## Overview
Add support for multiple output formats (JSON, CSV, Markdown, Parquet) to allow flexible consumption of Quivra results.

## Current State
- CLI outputs results using `tabulate` with "psql" format
- Output is always to stdout (except when `--out` specified for CSV)
- No format selection available

## Design Decisions

### 1. CLI Arguments
```python
--format {json,csv,markdown,parquet}  # Default: markdown
-o / --out <path>                      # Output file path (required for parquet)
```

### 2. Output Module Structure
Create `src/quivra/cli/output.py`:
- `OutputFormat` enum
- `output_results(df, format, output_path)` function
- Format-specific handlers

### 3. Format Behaviors
- **Markdown** (default): Pretty table to stdout using tabulate
- **JSON**: Row-oriented JSON, stdout or file
- **CSV**: CSV format, stdout or file  
- **Parquet**: Binary format, requires `-o` flag

### 4. Integration Points
- Add `--format` argument to CLI parser
- Replace current output logic in `main()` with `output_results()` call
- Keep existing `--out` behavior for backward compatibility

## Implementation Steps

1. ✅ Create `src/quivra/cli/output.py` with OutputFormat enum and formatters
2. ✅ Add `--format` argument to CLI argument parser
3. ✅ Update `main()` to use new output system
4. ✅ Write unit tests for each formatter
5. ✅ Write integration test for format switching

## Testing Strategy
- Unit tests: Each formatter with sample DataFrame
- Integration tests: Full pipeline with different formats
- Edge cases: Empty results, special characters, large datasets

## Backward Compatibility
- Default format is markdown (matches current behavior)
- `--out` still works for CSV (legacy support)
- Error messages guide users if they misuse formats

## Files to Modify
- `src/quivra/cli/output.py` (new)
- `src/quivra/cli/main.py` (add argument, replace output logic)
- `src/quivra/cli/__init__.py` (export output functions)
- `tests/unit/test_cli_output.py` (new)
