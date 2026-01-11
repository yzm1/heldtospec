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

## Loaders

::: quivra.config.loader
    options:
      show_source: false

## Utilities

::: quivra.config.utils
    options:
      show_source: false

## See Also

- [Configuration Reference](../CONFIG_REFERENCE.md) - YAML schema documentation
- [Config Reference V2](../CONFIG_REFERENCE_V2.md) - Latest config format
