# Quivra Plugin System

Quivra supports extending its functionality through plugins. Currently, the primary extension point is for **Data Loaders**, allowing you to support custom file formats or data sources.

## Custom Data Loaders

Quivra uses Python's `entry_points` mechanism (specifically `importlib.metadata`) to discover and load plugins. This allows you to install a separate Python package that registers a new loader, and Quivra will automatically pick it up.

### How it Works

1.  **Create a Python Package**: Your plugin must be a valid Python package.
2.  **Implement a Loader Function**: Create a function that takes a file path (str) and returns a `polars.LazyFrame`.
3.  **Register the Entry Point**: In your `pyproject.toml` (or `setup.py`), register your function under the `quivra.loaders` group.

### Example

Suppose you want to add support for a custom format `.xyz`.

**1. Directory Structure**

```text
my-quivra-plugin/
├── pyproject.toml
└── my_plugin/
    ├── __init__.py
    └── loader.py
```

**2. Implement the Loader (`my_plugin/loader.py`)**

```python
import polars as pl

def read_xyz(path: str) -> pl.LazyFrame:
    # Your custom logic to read the file
    # For example, reading a text file and parsing it
    data = {"col1": [1, 2, 3]} 
    return pl.LazyFrame(data)
```

**3. Register Entry Point (`pyproject.toml`)**

```toml
[project]
name = "my-quivra-plugin"
version = "0.1.0"

[project.entry-points."quivra.loaders"]
".xyz" = "my_plugin.loader:read_xyz"
```

The key (`".xyz"`) is the file extension you want to handle (case-insensitive). The value is the path to your function.

### Usage

Once your plugin package is installed in the same environment as Quivra:

```bash
pip install ./my-quivra-plugin
```

Quivra will automatically use your loader when it encounters a file with the `.xyz` extension in a configuration file:

```yaml
sources:
  - name: my_custom_data
    files:
      - alias: xyz_file
        path: "data/dataset.xyz"  # Quivra detects .xyz and uses your plugin
```

### Troubleshooting

-   **Plugin not loading?** Ensure you have installed the plugin package in the active Python environment (`pip list`).
-   **Extension conflict?** If multiple plugins register the same extension, the behavior is undefined (one will overwrite the other).
-   **Errors?** Check the Quivra logs. Plugin loading errors are logged as warnings on startup.

---

## See Also

- [README](../README.md) - Project overview
- [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) - Configuration reference
- [CUSTOM_METRICS.md](CUSTOM_METRICS.md) - Custom metrics guide
