# Quivra CLI Reference

Quivra provides a robust command-line interface (CLI) to run validation pipelines, manage data contracts, and analyze data quality.

## Usage

```bash
quivra [command] [options]
```

## Global Options

These options apply to the default execution mode (running a pipeline) and most subcommands.

### Execution Control
| Option | Description |
|--------|-------------|
| `-c, --config <file>` | Path to a YAML config file. Repeatable for merging. |
| `--out <path>` | Output file path (defaults to stdout). |
| `--format <fmt>` | Output format: `markdown` (default), `json`, `csv`, `parquet`, `yaml`, `junit`. |
| `--validate-only` | Validate config and data source reachability, then exit. |
| `--validate-config` | Validate config syntax and schema only (no data loading). |
| `--show-resolved` | Display fully resolved config (after inheritance/includes) and exit. |
| `--plan`, `--dry-run` | Show detailed execution plan without processing data. |
| `--no-cache` | Disable file schema/data caching. |
| `--timeout <sec>` | Hard timeout for execution in seconds. |
| `--parallel` | Enable parallel execution (auto-detects CPU count). |
| `-j, --workers <n>` | Explicit number of parallel workers. |
| `--degradation-mode` | `strict` (fail fast) or `allow_partial` (continue on error). |
| `--retry-attempts <n>` | Max retry attempts for remote sources. |
| `--retry-delay <sec>` | Initial retry delay in seconds. |

### Data Sampling
| Option | Description |
|--------|-------------|
| `--sample` | Enable data sampling to reduce execution time. |
| `--sample-strategy` | Strategy: `head` (default), `tail`, `random`, `stratified`. |
| `--sample-size <n>` | Number of rows to sample (default: 1000). |
| `--sample-seed <n>` | Random seed for deterministic sampling. |

### Logging & Output
| Option | Description |
|--------|-------------|
| `-v`, `--verbose` | Increase verbosity (repeatable). |
| `-q`, `--quiet` | Suppress output unless an error occurs. |
| `--log-level <lvl>` | Explicit log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). |
| `--redact-secrets` | Scrub potential secrets (keys, passwords) from logs. |

---

## Utility Commands

| Command | Description |
|---------|-------------|
| `--list-metrics` | List all available built-in and registered metrics. |
| `--build-config [path]` | Launch interactive wizard to build a config file. |
| `--migrate-config <path>`| Migrate a legacy configuration to the current version. |
| `--version` | Show Quivra version information. |

---

## Subcommands

Run `quivra <command> --help` for detailed help on any subcommand.

### `quivra contract`
Manage Data Contracts.
- **lint**: `quivra contract lint <contract.yaml>` - Validate contract syntax.
- **verify**: `quivra contract verify <contract.yaml> <data_path>` - Verify a dataset against a contract.

### `quivra watch`
Anomaly Detection and Baselines.
- **learn**: `quivra watch learn -c config.yaml` - Learn baselines from current run.
- **run**: `quivra watch run -c config.yaml` - Detect anomalies against stored baselines.
- **status**: `quivra watch status` - Show status of stored baselines.

### `quivra lineage`
Dependency and Impact Analysis.
- **show**: `quivra lineage show` - Visualize data dependencies.
- **impact**: `quivra lineage impact --source <table>` - Show downstream impact of changes.
- **deps**: `quivra lineage deps --target <table>` - Show upstream dependencies.
- **validate**: `quivra lineage validate` - Check for broken lineage references.

### `quivra generate`
Test Data Generation.
- `quivra generate -c config.yaml --rows 1000` - Generate synthetic data based on config validators.

### `quivra diff`
Data Comparison.
- `quivra diff <file1> <file2>` - Compare schematic and statistical differences.
- Options: `--schema-only`, `--rows`, `--stats`.

### `quivra profile`
Data Profiling.
- `quivra profile <file>` - Analyze a dataset to infer schema, stats, and quality rules.
- Output can be piped to `quivra generate` or saved as a config.

## Output Formats

Quivra supports various output formats suitable for different consumers:

*   **Markdown** (default): Human-readable table, ideal for console or GitHub actions summaries.
*   **JSON/CSV/Parquet**: Raw execution results, suitable for ingestion into other tools or databases.
*   **YAML**: A structured validation report containing pass/fail status and error details.
*   **JUnit**: XML format compatible with CI/CD test parsers (e.g., Jenkins, GitLab CI).

### Example: CI Integration

To generate a JUnit report for your CI pipeline:

```bash
quivra run config.yaml --format junit --out test-results.xml
```

---

## Environment Variable Integration

Some CLI flags modify environment variables at runtime. See [ENV_REFERENCE.md](ENV_REFERENCE.md) for a complete list.

| CLI Flag | Environment Variable | Effect |
|----------|---------------------|--------|
| `--no-cache` | `QUIVRA_FILE_CACHE_SIZE=0` | Disables file caching |
| `--polars-threads <n>` | `POLARS_MAX_THREADS=<n>` | Limits Polars thread pool |
| `--streaming` | (internal) | Enables streaming execution mode |

### Setting Variables via CLI

For environment variables without dedicated CLI flags, use shell syntax:

```bash
# Set streaming batch size for this run only
QUIVRA_JSON_STREAMING_BATCH_SIZE=50000 quivra run -c config.yaml

# Or export for the session
export QUIVRA_FILE_CACHE_SIZE=0
quivra run -c config.yaml
```

---

## Shell Completion

Quivra provides command-line completion for bash, zsh, and fish shells to speed up your workflow.

### Installation

**Automatic (Recommended):**
```bash
quivra --install-completion
```

This will:
- Detect your current shell (bash, zsh, or fish)
- Install the completion script to the appropriate location
- Provide instructions for activating completion

**Manual Installation:**

1. Generate the completion script for your shell:
   ```bash
   quivra --show-completion
   ```

2. Save it to the appropriate location:

   **Bash:**
   ```bash
   quivra --show-completion > ~/.local/share/bash-completion/completions/quivra
   source ~/.local/share/bash-completion/completions/quivra
   ```
   
   **Zsh:**
   ```bash
   quivra --show-completion > ~/.zsh/completions/_quivra
   # Add to ~/.zshrc:
   fpath=(~/.zsh/completions $fpath)
   autoload -Uz compinit && compinit
   ```
   
   **Fish:**
   ```bash
   quivra --show-completion > ~/.config/fish/completions/quivra.fish
   ```

3. Restart your shell or source your configuration file.

### Features

Once enabled, shell completion provides:

- **Command completion**: Press `Tab` after `quivra ` to see available commands
  ```bash
  quivra <Tab>
  # Suggests: run, validate, profile, diff, generate, lineage, ...
  ```

- **Option completion**: Press `Tab` after `--` to see available flags
  ```bash
  quivra run --<Tab>
  # Suggests: --config, --format, --out, --verbose, --help, ...
  ```

- **Subcommand completion**: Works with all subcommands
  ```bash
  quivra contract <Tab>
  # Suggests: lint, verify
  ```

### Troubleshooting

**Completion not working after installation:**

1. Make sure you've restarted your shell or sourced your rc file:
   ```bash
   # Bash
   source ~/.bashrc
   
   # Zsh
   source ~/.zshrc
   
   # Fish (automatic)
   ```

2. Verify the completion script was installed:
   ```bash
   # Bash
   ls ~/.local/share/bash-completion/completions/quivra
   
   # Zsh
   ls ~/.zsh/completions/_quivra
   
   # Fish
   ls ~/.config/fish/completions/quivra.fish
   ```

3. For zsh, ensure completion is enabled in your `~/.zshrc`:
   ```bash
   autoload -Uz compinit && compinit
   ```

**Permission errors during installation:**

If `--install-completion` fails due to permission errors, use manual installation or create the directory first:
```bash
mkdir -p ~/.local/share/bash-completion/completions  # Bash
mkdir -p ~/.zsh/completions                           # Zsh
mkdir -p ~/.config/fish/completions                   # Fish
```

---

## See Also

- [Environment Variables Reference](ENV_REFERENCE.md) - All environment variables
- [Configuration Reference](CONFIG_REFERENCE.md) - YAML configuration options
- [Performance Guide](PERFORMANCE.md) - Performance tuning tips
