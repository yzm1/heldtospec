# Configuration API reference

Configuration models and loaders for HeldToSpec YAML files.

## Configuration models

::: heldtospec.config.models
    options:
      show_source: false
      members:
        - RootConfig
        - DataSourceDefinition
        - FileSource
        - DatabaseSource
        - AnalysisTask
        - MetricSpec
        - ParameterizedMetric
        - ThresholdRule
        - ValidatorConfig
        - RuntimeConfig
        - HealthConfig
        - LoggingConfig

## Loaders

::: heldtospec.config.loader
    options:
      show_source: false
      members:
        - ConfigLoader
        - load_configs_from_paths

## Utilities

::: heldtospec.config.utils
    options:
      show_source: false

## See also

- [Configuration Reference](../CONFIG_REFERENCE.md) - YAML schema documentation
