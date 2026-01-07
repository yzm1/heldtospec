# Plan: TOML Data Format Support (Task 1.12)

## Objective
Implement support for reading TOML files as data sources in Quivra.

## Technical Approach

### 1. Library Selection
- Python 3.11+ includes `tomllib` in the standard library.
- For Python 3.10 (which Quivra supports), we need `tomli`.
- **Decision**: Use `tomllib` if available, fallback to `tomli`. Add `tomli` as a dependency for python_version < "3.11".

### 2. Implementation (`src/quivra/ingest/toml.py`)
- Function `read_toml(path: str) -> pl.LazyFrame`
- Use `fsspec` for remote file support (consistent with other loaders).
- Parse TOML into a Python dictionary.
- Convert dictionary to Polars DataFrame (eagerly), then `.lazy()`.
- **Nested Data**: TOML is hierarchical. The loader should return the root dictionary as a single-row DataFrame by default, or a list of records if the root is a list (unlikely in TOML spec, usually root is a table/dict).
- **Data Path**: The `_apply_data_path` utility in `src/quivra/ingest/utils.py` already handles extracting nested data from a LazyFrame. We just need to ensure the initial load structure is compatible.

### 3. Dependency Management
- `pyproject.toml`: Add `tomli>=2.0.1; python_version < "3.11"` to dependencies.

### 4. Integration
- Register `.toml` extension in `src/quivra/ingest/toml.py`.
- Update `src/quivra/ingest/core.py` to import `toml` module.

### 5. Testing
- `tests/unit/test_ingest_toml.py`:
  - Test basic TOML loading.
  - Test nested data extraction (using `data_path` in config/loader).
  - Test list of tables (array of tables in TOML).

## Steps
1. Update `pyproject.toml` dependencies.
2. Create `src/quivra/ingest/toml.py`.
3. Update `src/quivra/ingest/core.py`.
4. Create tests.
5. Update documentation.

# Quivra Road Map

## Readme

Should be expanded to include:
- Installation instructions (including optional dependencies).
- Detailed CLI usage (--help output is useful).
- Example config.yaml structure explanation.
- How to use the interactive builder (--build-config).
- How to add custom metrics.
- How to run tests (pytest).
- License information.
- Contribution guidelines.

## Plan (A1): Phase 5 Docs Quick-Start

Scope:
- **5.1.1**: Ensure `docs/GETTING_STARTED.md` is comprehensive and matches the current CLI.
- **5.1.2**: Ensure `README.md` has a working 5-minute quick-start.
- **8.2.5**: Verify the README quick-start remains correct and runnable.

Implementation notes:
- Use the canonical CLI entrypoint `quivra` (not `python -m quivra`).
- Keep config examples aligned with supported schema (notably `data_sources` with `datasets` as an alias).
- Avoid referencing unfinished features as available (e.g., builder is currently unavailable).
- Link to `docs/GETTING_STARTED.md` for extended walkthrough details.

Acceptance criteria:
- README quick-start runs end-to-end locally with a tiny CSV and minimal YAML.
- Commands and flags match `quivra --help`.
- No obvious stale version references.

## Plan (A1): Phase 5.2 Example Configs

Scope:
- **5.2.1** + **5.2.2–5.2.7**: Add 6+ runnable example YAML configs under `examples/`.
- **8.2.8**: Ensure examples validate out-of-the-box.

Approach:
- Use canonical schema keys (`data_sources`, `analysis_tasks`).
- Use only supported view names from the current CLI (`column_global`, `grouped_column_iterative`, `slice_column_iterative`, `slice_aggregate`, `predictor_target_correlation`).
- For “custom metrics”, provide a tiny importable Python package under `examples/` and reference it via `metric_packages`.

Acceptance criteria:
- `quivra -c examples/ex_*.yaml --validate` succeeds when run from repo root.
- No example relies on unfinished features (builder).

## Issues

- Polars supertype error
When trying to combine results from multiple evaluators to a single results file, polars can throw on type mismatches. This forces us to either wrap an existing metric in a common type (usually String) or to write a metric that does the same thing as the existing but outputs a string. Both are not ideal.

## Views Refinement

| Views Refinement                | Rationale                                                                 | Sketch                                                                                     |
|---------------------------------|---------------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| Composable “transform” layer before the view | Sometimes users want a quick column derive (log(value)), a filter, or a pivot once and then reuse in many views. | Add optional `dataset.transforms` list: ```transforms:<br> - expr: "score = B + C"<br> - expr: "rank = pl.rank('N2')"``` |
| Parametric horizontal           | Users occasionally want “columns after iteration_5_ prefix” instead of a strict A→B range. | Accept `column_glob: "iter5_*"` as alternative to `column_range`.                          |
| Built-in “window” view          | To ask “rolling average quality over last N iterations” without writing a metric. | `view: rolling` with `window: 5` and `on: iteration`.                                      |
| Graph DSL for impact            | For advanced causal / partial-dependence analyses you might need multiple target sets in one estimator. | Allow `targets: {N2: [pearson_r], N1: [mutual_info]}` so metrics can vary per target.       |

* Avoiding DAG over-engineering until we have real user stories that require multi-stage dependencies; Polars’ lazy frames already give us 80 % of DAG benefits.

## File Globbing

Quivra to support a "file globbing" source type. For example, you could specify in your Quivra YAML:

```yaml
# Hypothetical Quivra Enhancement
datasets:
  - name: all_my_json_assessments
    files:
      - alias: raw_jsons
        type: directory_glob # New hypothetical type
        base_path: data/ # Relative to project root, or an absolute path
        file_pattern: "**/raw/*.json" # Scan subdirectories
        # Optionally, a way to extract id from path or sibling .uuid file
        # id_extraction_pattern: "(?P<id>.*)/raw/.*"
```
This source type would then scan the directories, find all matching JSON files, and present them as a DataFrame (perhaps with columns like run_id, file_path, file_content_as_string_or_bytes) to your estimators and metrics. This would eliminate the need for a manually generated manifest CSV for this specific purpose. 

## Integration into pytest

Quivra to be bundled in a pytest-quivra plugin.

Benefits:
- Zero Python boilerplate for each new dataset check.
- Test output lists failures with standard pytest formatting.
- Works with -k, -x, markers, parallel pytest -n auto, etc.