# HeldToSpec Example Plugin

A minimal example demonstrating how to create a HeldToSpec plugin package.

**Target HeldToSpec series:** 0.3.x

> **📖 Documentation:** See the [HeldToSpec plugin compatibility guide](https://github.com/yzm1/heldtospec/blob/main/docs/PLUGIN_API_VERSIONING.md) for the versioning strategy.

## Overview

This plugin package shows how to:

1. **Register custom metrics** via the `heldtospec.metrics` entry point
2. **Add custom file loaders** via the `heldtospec.loaders` entry point
3. **Create custom output targets** via the `heldtospec.outputs` entry point

## Requirements

- Python 3.10+
- HeldToSpec 0.3.x

```toml
# Pin to specific HeldToSpec minor version for stability
dependencies = [
    "heldtospec>=0.3.0,<0.4.0",
]
```

## Installation

For local development:

```bash
pip install -e /path/to/heldtospec-example-plugin
```

Once published to PyPI:

```bash
pip install heldtospec-example-plugin
```

## Usage

After installation, your custom components are automatically available:

### Custom Metrics

The `example_metrics` bundle provides:
- `mean_deviation` - Calculates mean deviation from expected value
- `within_tolerance` - Checks percentage of values within tolerance
- `example.count_above_threshold` - Counts rows above a threshold

```yaml
sources:
  - name: measurements
    files:
      - alias: input
        path: data/measurements.xyz
validate:
  - name: measurement_quality
    dataset: measurements
    scope: each_column
    columns:
      value:
        - name: mean_deviation
          parameters:
            expected: 100.0
```

### Custom Loaders

The `.xyz` file extension is automatically handled:

```yaml
sources:
  - name: my_data
    files:
      - alias: main
        path: data/measurements.xyz
        # The custom loader is selected by the .xyz extension
```

### Custom Outputs

The `example_webhook` output type is available:

```yaml
outputs:
  - type: example_webhook
    url: https://api.example.com/webhook
    headers:
      Authorization: "Bearer ${API_TOKEN}"
```

## Project Structure

```
heldtospec-example-plugin/
├── pyproject.toml          # Package config with entry points
├── README.md
├── src/
│   └── heldtospec_example_plugin/
│       ├── __init__.py
│       ├── metrics.py      # Custom metrics
│       ├── loaders.py      # Custom file loaders
│       └── outputs.py      # Custom output targets
└── tests/
    ├── __init__.py
    └── test_metrics.py
```

## Creating Your Own Plugin

1. Copy this template directory
2. Rename `heldtospec_example_plugin` to your package name
3. Update `pyproject.toml` with your details
4. Add your custom metrics, loaders, and outputs
5. Register them via entry points in `pyproject.toml`
6. Publish to PyPI or install locally

## Entry Point Reference

### heldtospec.metrics

```toml
[project.entry-points."heldtospec.metrics"]
# Bundle name = module path
my_bundle = "my_plugin.metrics"
```

The module is imported and all `@register` decorated functions are discovered.

### heldtospec.loaders

```toml
[project.entry-points."heldtospec.loaders"]
# Extension = module:function
".xyz" = "my_plugin.loaders:read_xyz"
```

Function signature: `(path: Path) -> pl.LazyFrame`

### heldtospec.outputs

```toml
[project.entry-points."heldtospec.outputs"]
# Type name = module:class
"my_output" = "my_plugin.outputs:MyOutputClass"
```

Class must implement the `OutputTarget` protocol from `heldtospec.outputs`.

## License

MIT - See LICENSE file for details.
