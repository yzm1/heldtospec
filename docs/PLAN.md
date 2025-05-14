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