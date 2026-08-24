# Configuration API Reference

Configuration models and loaders for Quivra YAML files.

## Configuration Models

::: quivra.config.models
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

::: quivra.config.loader
    options:
      show_source: false
      members:
        - ConfigLoader
        - load_configs_from_paths

## Utilities

::: quivra.config.utils
    options:
      show_source: false

## See Also

- [Configuration Reference](../CONFIG_REFERENCE.md) - YAML schema documentation
