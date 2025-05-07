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

## Views Refinement

| Views Refinement                | Rationale                                                                 | Sketch                                                                                     |
|---------------------------------|---------------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| Composable “transform” layer before the view | Sometimes users want a quick column derive (log(value)), a filter, or a pivot once and then reuse in many views. | Add optional `dataset.transforms` list: ```transforms:<br> - expr: "score = B + C"<br> - expr: "rank = pl.rank('N2')"``` |
| Parametric horizontal           | Users occasionally want “columns after iteration_5_ prefix” instead of a strict A→B range. | Accept `column_glob: "iter5_*"` as alternative to `column_range`.                          |
| Built-in “window” view          | To ask “rolling average quality over last N iterations” without writing a metric. | `view: rolling` with `window: 5` and `on: iteration`.                                      |
| Graph DSL for impact            | For advanced causal / partial-dependence analyses you might need multiple target sets in one estimator. | Allow `targets: {N2: [pearson_r], N1: [mutual_info]}` so metrics can vary per target.       |

* Avoiding DAG over-engineering until we have real user stories that require multi-stage dependencies; Polars’ lazy frames already give us 80 % of DAG benefits.
