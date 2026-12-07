# HeldToSpec example plugin

A minimal example demonstrating how to create a HeldToSpec plugin package.

**Target HeldToSpec series:** 0.4.x

> **📖 Documentation:** See the [HeldToSpec plugin compatibility guide](https://github.com/yzm1/heldtospec/blob/main/docs/PLUGIN_API_VERSIONING.md) for the versioning strategy.

## Overview

This plugin package shows how to:

1. **Register custom metrics** via the `heldtospec.metrics` entry point
2. **Add custom file loaders** via the `heldtospec.loaders` entry point
3. **Create custom output targets** via the `heldtospec.outputs` entry point

## Requirements

- Python 3.10+
- HeldToSpec 0.4.x

```toml
# Pin to specific HeldToSpec minor version for stability
dependencies = [
    "heldtospec>=0.4.0,<0.5.0",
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

### Custom metrics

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

### Custom loaders

The loader handles the `.xyz` file extension automatically:

```yaml
sources:
  - name: my_data
    files:
      - alias: main
        path: data/measurements.xyz
        # The custom loader is selected by the .xyz extension
```

### Custom outputs

The `example_webhook` output type is available:

```yaml
outputs:
  - type: example_webhook
    url: https://api.example.com/webhook
    headers:
      Authorization: "Bearer ${API_TOKEN}"
```

## Project structure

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

## Creating your own plugin

1. Copy this template directory
2. Rename `heldtospec_example_plugin` to your package name
3. Update `pyproject.toml` with your details
4. Add your custom metrics, loaders, and outputs
5. Register them via entry points in `pyproject.toml`
6. Publish to PyPI or install locally

## Entry point reference

### The `heldtospec.metrics` group

```toml
[project.entry-points."heldtospec.metrics"]
# Bundle name = module path
my_bundle = "my_plugin.metrics"
```

The module is imported and all `@register` decorated functions are discovered.

### The `heldtospec.loaders` group

```toml
[project.entry-points."heldtospec.loaders"]
# Extension = module:function
".xyz" = "my_plugin.loaders:read_xyz"
```

Function signature: `(path: Path) -> pl.LazyFrame`

### The `heldtospec.outputs` group

```toml
[project.entry-points."heldtospec.outputs"]
# Type name = module:class
"my_output" = "my_plugin.outputs:MyOutputClass"
```

Class must implement the `OutputTarget` protocol, importable from `heldtospec.output`.

## License

The license is your choice. The template's `pyproject.toml` declares MIT;
change that field if you choose another, and add a matching `LICENSE` file.
