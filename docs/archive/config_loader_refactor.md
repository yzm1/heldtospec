# Plan: Config Loader Refactoring

## Objective
Refactor the configuration loading logic from `src/quivra/cli.py` into a dedicated `ConfigLoader` class in `src/quivra/config/loader.py`. This aligns with tasks 2.7.2, 2.7.3, 2.7.4, and 2.7.5.

## Tasks

### 1. Create `src/quivra/config/loader.py`
- Define `ConfigLoader` class.
- Implement `load_from_paths(paths: list[Path]) -> RootConfig`.
- Move environment variable substitution logic here (or keep using `config_utils`).
- Implement merging logic (currently in `RootConfig.merge`, but `ConfigLoader` should orchestrate it).

### 2. Refactor `src/quivra/cli.py`
- Remove `load_configs_from_paths`.
- Import `ConfigLoader`.
- Update `run_pipeline` and `validate_config_command` to use `ConfigLoader`.

### 3. Enhance Config Merging
- Ensure `RootConfig.merge` handles all fields correctly (data_sources, analysis_tasks, metric_packages).
- Verify that later configs override earlier ones for same-named items (e.g. data sources).

### 4. Testing
- Create `tests/unit/test_config_loader.py`.
- Test loading single file.
- Test loading multiple files with merging.
- Test environment variable substitution.
- Test error handling (missing files, invalid YAML).

## Implementation Details

### `ConfigLoader` Interface
```python
class ConfigLoader:
    def load(self, paths: list[Path]) -> RootConfig:
        ...
```

### Location
- `src/quivra/config/loader.py`

## Dependencies
- `src/quivra/config.py` (RootConfig)
- `src/quivra/config_utils.py` (substitute_env_vars)
