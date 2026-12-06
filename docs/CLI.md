# HeldToSpec CLI reference

HeldToSpec provides a command-line interface (CLI) to run validation pipelines,
manage data contracts, and analyze data quality. Installing the package exposes
the `heldtospec` command on Linux and macOS and `heldtospec.exe` on Windows. A
pipeline in any language can launch this process and consume its semantic exit
code and structured output.

## Usage

```bash
heldtospec [command] [options]
```

## Global options

These options apply to the default pipeline execution mode. Subcommands define
their own options; use `heldtospec <command> --help` for those.

### Execution control

| Option | Description |
|--------|-------------|
| `-c, --config <file>` | Path to a YAML config. Repeat the option to merge configs in order. |
| `--out <path>` | Output file path; output goes to stdout when omitted. |
| `--stream <path>` | Stream execution results to a Parquet file. |
| `--format <fmt>` | `table` (default), `markdown`, `json`, `csv`, `parquet`, `yaml`, or `junit`. Parquet requires `--out`. |
| `--validate`, `--dry-run` | Validate the resolved config and its data references without executing metrics. |
| `--validate-config` | Validate everything checkable without reading the data: syntax, schema, metric names and arguments, scope options, output types. Cannot see anything that depends on the data's own schema — see below. |
| `--show-resolved` | Print the merged config after inheritance/includes and exit. |
| `--plan` | Build and print an execution plan without running analysis. |
| `--no-cache` | Disable file caching for this process. |
| `--timeout <sec>` | Global pipeline timeout in seconds. Cooperative: checked between tasks, slices and columns, so a run can overshoot by the duration of one such unit. Exits `8`. |
| `--profile-execution` | Record Python `cProfile` data for the run. |
| `--schema-cache-path <dir>` | Use a specific directory for inferred-schema caching. |
| `--parallel` | Enable process-based parallel analysis work. |
| `-j, --workers <n>` | Worker count; defaults to 1. |
| `--degradation-mode <mode>` | `strict` or `allow_partial`; overrides the config policy. |
| `--retry-attempts <n>` | Enable remote-source retries with this many attempts. |
| `--retry-delay <sec>` | Enable retries with this initial delay. |
| `--health-port <port>` | Start the health server on this port. |
| `--explain` | Print each source's logical Polars plan. |
| `--explain-optimized` | Print each source's optimized Polars plan. |
| `--polars-threads <n>` | Set `POLARS_MAX_THREADS` for the spawned workers of a parallel run. Has no effect on a serial run, which warns and tells you to set the variable in the environment instead. |
| `--streaming` | Request Polars streaming execution where supported. Results can differ from in-memory execution in the last bits of a float; see PERFORMANCE.md. |
| `--profile-timing` | Include task and source timing details. |
| `--progress` | Display slice-evaluation progress on stderr. Suppressed by `--quiet`. |
| `--no-batch-metrics` | Disable metric batching/vertical fusion. |

### Data sampling

| Option | Description |
|--------|-------------|
| `--sample` | Enable sampling. |
| `--sample-strategy <strategy>` | `head` (default), `tail`, `random`, `stratified`, or `auto`. |
| `--sample-size <n>` | Rows to sample; defaults to 1000. |
| `--sample-seed <n>` | Random seed; defaults to 42. |
| `--stratify-col <column>` | Column to stratify by. Required by `--sample-strategy stratified`, which cannot run without it. |

### Logging

| Option | Description |
|--------|-------------|
| `-v`, `--verbose` | Increase verbosity; repeat up to `-vvv`. |
| `-q`, `--quiet` | Suppress non-error console output. |
| `--log-level <level>` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. |
| `--log-format <format>` | `text` or structured `json`. |
| `--redact-secrets` / `--no-redact-secrets` | Enable or disable log redaction; enabled by default. |

### History and trends

| Option | Description |
|--------|-------------|
| `--store-results` | Store this run in the local history database. |
| `--db-path <path>` | Override the history database path. |
| `--compare-to-baseline` | Report values against previous runs. |
| `--baseline-runs <n>` | Number of previous runs in the baseline. |
| `--baseline-tolerance <pct>` | Fail when deviation exceeds this percentage. |

## Utility options

| Option | Description |
|--------|-------------|
| `--list-metrics` | List all built-in and registered metrics, including parameters, input shape, and capabilities. |
| `--build-config [path]` | Launch the interactive config builder. |
| `--migrate-config <path>` | Legacy spelling for `heldtospec migrate config <path>`. |
| `--version` | Print the installed version. |
| `--install-completion` | Install completion for the selected/current shell. |
| `--show-completion` | Print a completion script. |
| `--completion-shell <shell>` | Select `bash`, `zsh`, or `fish`. |

## Subcommands

| Command | Purpose | Representative usage |
|---------|---------|----------------------|
| `init` | Create a config interactively or from a template. | `heldtospec init --non-interactive --template basic -o heldtospec.yaml` |
| `contract` | Lint, initialize, verify, prove, or document data contracts. | `heldtospec contract verify contract.yaml data.parquet` |
| `watch` | Learn baselines, inspect status, or detect anomalies. | `heldtospec watch learn --history-dir .heldtospec/runs` |
| `lineage` | Render lineage, calculate impact/dependencies, or validate the graph. | `heldtospec lineage show -c config.yaml --format mermaid` |
| `generate` | Generate synthetic data from one or more configs. | `heldtospec generate -c config.yaml --rows 1000` |
| `diff` | Compare schema and aggregate statistics. With `--exit-code`: `0` identical, `1` differences found, `2` a dataset could not be read. | `heldtospec diff old.parquet new.parquet --exit-code` |
| `profile` | Profile a dataset. | `heldtospec profile data.parquet --format json` |
| `infer` | Infer a validation config from a dataset. | `heldtospec infer data.csv -o config.yaml` |
| `migrate` | Upgrade HeldToSpec configs or convert Great Expectations suites. | `heldtospec migrate config old.yaml --dry-run` |
| `plugins` | List loaded plugins or raw entry points. | `heldtospec plugins list` |
| `create-plugin` | Scaffold an external plugin project. | `heldtospec create-plugin heldtospec-example` |
| `export-dbt` | Convert HeldToSpec checks to dbt `schema.yml`. | `heldtospec export-dbt -c config.yaml -o schema.yml` |
| `doctor` | Diagnose the environment and optionally a config. | `heldtospec doctor -c config.yaml` |

The `contract` command provides `lint`, `init`, `verify`, `prove`, and `docs`; `watch`
provides `learn`, `status`, and `run`; `lineage` provides `show`, `impact`,
`deps`, and `validate`; `migrate` provides `config` and `gx`; and `plugins`
provides `list` and `entrypoints`.

### Subcommand options

Options each subcommand accepts beyond the shared ones above. `--help` on any
subcommand prints the full list.

| Command | Option | Meaning |
|---------|--------|---------|
| `generate` | `--seed <int>` | Seed for the random generators, making a run reproducible. Without it each run differs. |
| `generate` | `--preview` | Print the data that would be produced instead of writing it. |
| `diff` | `--schema-only` | Compare schemas and skip the aggregate statistics, which is faster on large inputs. |
| `diff` | `--format <format>` | `console` (default) or `json`. |
| `profile` | `--minimal` | Skip the expensive statistics — quantiles and cardinality — on wide or large frames. |
| `infer` | `--strictness <level>` | How tight the inferred rules should be. Defaults to `moderate`. |
| `export-dbt` | `--source <name>` | Emit only the named source rather than every one in the config. |
| `export-dbt` | `--dbt-version <n>` | dbt schema version to target. Defaults to `2`. |
| `create-plugin` | `--output-dir <path>` | Where to scaffold the project. Defaults to the current directory. |
| `contract init` | `--name <name>` | Set the contract name instead of deriving it from the destination. |
| `contract verify` | `--reference ALIAS=PATH` | Parent table for a foreign-key clause. Repeatable. |
| `contract verify` | `--strict` | Fail if the contract declares a promise that compiles to no check. |
| `contract prove` | `--register <path>` | Where the soundness register is written or read. Defaults to `soundness.json`. |
| `contract prove` | `--check` | Compare against the committed register instead of rewriting it. Exits `3` on a lost defence, `4` if the register is stale. |
| `contract prove` | `--reference ALIAS=PATH` | Parent table for a foreign-key clause. Repeatable. |
| `watch learn` | `--min-samples <n>` | Require this many history samples before establishing a baseline. |
| `watch run` | `--sensitivity <level>` | Select `low`, `medium`, or `high` anomaly sensitivity. |
| `watch run` | `--algorithm <name>` | Select the `zscore`, `iqr`, or `mad` detector. |
| `lineage show` | `--orientation <direction>` | Choose the rendered graph orientation. |
| `lineage impact` | `--column <name>` | Find the downstream impact of a column. |
| `lineage impact` | `--dataset <name>` | Limit impact analysis to a dataset. |
| `lineage impact` | `--file <path>` | Read lineage from a saved graph file. |
| `lineage deps` | `--check <name>` | Find the dependencies of one check. |
| `migrate config` | `--backup` / `--no-backup` | Enable or disable the backup created for an in-place migration. |

`plugins list` renders four of the six plugin entry-point groups —
`--metrics`, `--loaders`, `--outputs`, `--scopes` — and shows all four when
given no filter. `heldtospec.hooks` and `heldtospec.ingest` plugins appear only in
`plugins entrypoints`, which iterates all six groups.

## Output formats

- **Table** (default): Rich terminal table.
- **Markdown**: GitHub-flavored Markdown table.
- **JSON, CSV, and Parquet**: Machine-readable tabular results.
- **YAML**: Structured validation report.
- **JUnit**: XML for CI test-report consumers.

### Example: CI integration

To generate a JUnit report for your CI pipeline:

```bash
heldtospec -c config.yaml --format junit --out test-results.xml
```

## Exit codes

| Code | Meaning |
|---:|---|
| `0` | All checks passed. |
| `1` | Configuration error — including a config naming a column the data does not have (see below). |
| `2` | Data loading error — **or** an argument-parsing error (see below). |
| `3` | Quality threshold or enforced baseline-tolerance violation. |
| `4` | Metric execution error. |
| `5` | Unexpected internal error. |
| `6` | Partial success under degradation mode. |
| `7` | Plugin loading or registration error. |
| `8` | Timeout. |
| `9` | Cancellation by the user or a signal. |

An interrupt before a run starts exits `130`, the shell's convention
(128 + SIGINT), rather than `9`. So does a second Ctrl-C, which forces a quit.

`--plan` and `--validate-config` do not use this table. Both exit `0` when
they find nothing wrong and `1` when they do, whatever the kind of problem —
so a missing data file, which a run reports as `2`, is reported as `1` by
`--plan`. That is deliberate: a preview answers one question, "would this
run?", and a single failure code is easier to script against than a
classification the preview cannot always make. Branch on the run's exit code
when you need the distinction.

### `--validate-config` cannot catch every configuration error

It reads no data, so any fault that depends on the data's own schema is
invisible to it — a join naming a column the file does not have, for
instance. That is still a configuration error, and the run reports it as
one:

```
$ heldtospec -c config.yaml --validate-config   # exit 0
$ heldtospec -c config.yaml                     # exit 1
  Join csv_data.id <-> json_data.nonexistent_column:
  Right join column 'nonexistent_column' not found
```

Use `--validate` (or `--dry-run`) for the stronger check: it resolves data
references without executing metrics, and exits `1` on the config above.
In CI, `--validate-config` is the fast gate on a config alone;
`--validate` is the one that answers whether this config works against
this data.

### A missing column is classified by which command you ran

A column that the data no longer has is reported two ways, and the
difference is deliberate:

- `heldtospec contract verify` exits `3`. A contract states what the data
  should contain, so a dropped column is a breach of it — the situation
  the command exists to detect.
- A normal run exits `1`, with `column pattern 'x' matches no resolved
  column`. A config is an instruction set, and a name that matches
  nothing is as likely to be a typo as it is drift.

The tool cannot tell a typo from a dropped column, so it answers
according to what you asked it to do. This matters most for a config
produced by `heldtospec infer`, which describes data the way a contract does
but is run the way a config is: schema drift there exits `1`, not `3`.

Treat every nonzero value as a failed quality gate unless a caller explicitly
handles partial success (`6`).

**`2` is not unambiguous.** `argparse` exits `2` for an invalid invocation, which
is the long-standing convention for a usage error, so an unknown flag, an unknown
subcommand or a bad flag value all exit `2` — the same code as a data-loading
failure:

| Invocation | Exit | Why |
|---|---:|---|
| `heldtospec --no-such-flag` | `2` | usage — unknown flag |
| `heldtospec --timeout notanumber` | `2` | usage — bad flag value |
| `heldtospec -c config.yaml` with a missing source file | `2` | data loading |

A caller that routes `2` to whoever owns the data will misattribute a typo in the
command line. The two are distinguishable on stderr: a usage error is a single
`heldtospec: error: ...` line from the argument parser and produces no run log,
while a data error is logged and reported through the normal result path. A
pipeline that needs to tell them apart reliably should validate its own
invocation before calling `heldtospec`.

HeldToSpec keeps `2` for usage errors rather than remapping them onto
`1` (Configuration error), because deviating from the convention would surprise
every caller that already relies on it. Remapping is a defensible alternative that
HeldToSpec has not taken.

The result also preserves the pre-action decision as `validation_exit_code`.
For example, checks may pass with `validation_exit_code == 0` while a failed
configured output marked `required: true` makes the overall process exit with
plugin error (`7`). Optional output failures are recorded without changing the
overall exit.

---

## Environment variable integration

Some CLI flags set process-wide execution controls. See
[ENV_REFERENCE.md](ENV_REFERENCE.md) for the environment variables that can
also be configured before startup.

| CLI Flag | Environment Variable | Effect |
|----------|---------------------|--------|
| `--no-cache` | Runtime flag and `HELDTOSPEC_FILE_CACHE_SIZE=0` | Clears and bypasses caches in this process; child processes inherit the zero cache size |
| `--polars-threads <n>` | `POLARS_MAX_THREADS=<n>` | Limits the Polars thread pool of each spawned worker; requires `--parallel` or `--workers >1` |
| `--streaming` | (internal) | Enables streaming execution mode |

### Setting variables via CLI

For environment variables without dedicated CLI flags, use shell syntax:

```bash
# Set streaming batch size for this run only
HELDTOSPEC_JSON_STREAMING_BATCH_SIZE=50000 heldtospec -c config.yaml

# Or export for the session
export HELDTOSPEC_FILE_CACHE_SIZE=0
heldtospec -c config.yaml
```

---

## Shell completion

HeldToSpec provides command-line completion for bash, zsh, and fish shells to speed up your workflow.

### Installation

**Automatic (Recommended):**
```bash
heldtospec --install-completion
```

This will:
- Detect your current shell (bash, zsh, or fish)
- Install the completion script to the appropriate location
- Provide instructions for activating completion

**Manual Installation:**

1. Generate the completion script for your shell:
   ```bash
   heldtospec --show-completion
   ```

2. Save it to the appropriate location:

   **Bash:**
   ```bash
   heldtospec --show-completion > ~/.local/share/bash-completion/completions/heldtospec
   source ~/.local/share/bash-completion/completions/heldtospec
   ```
   
   **Zsh:**
   ```bash
   heldtospec --show-completion > ~/.zsh/completions/_heldtospec
   # Add to ~/.zshrc:
   fpath=(~/.zsh/completions $fpath)
   autoload -Uz compinit && compinit
   ```
   
   **Fish:**
   ```bash
   heldtospec --show-completion > ~/.config/fish/completions/heldtospec.fish
   ```

3. Restart your shell or source your configuration file.

### Features

Once enabled, shell completion provides:

- **Command completion**: Press `Tab` after `heldtospec ` to see available commands
  ```bash
  heldtospec <Tab>
  # Suggests: init, contract, watch, lineage, generate, diff, profile, ...
  ```

- **Option completion**: Press `Tab` after `--` to see available flags
  ```bash
  heldtospec --<Tab>
  # Suggests: --config, --format, --out, --verbose, --help, ...
  ```

- **Subcommand completion**: Works with all subcommands
  ```bash
  heldtospec contract <Tab>
  # Suggests: docs, init, lint, prove, verify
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
   ls ~/.local/share/bash-completion/completions/heldtospec
   
   # Zsh
   ls ~/.zsh/completions/_heldtospec
   
   # Fish
   ls ~/.config/fish/completions/heldtospec.fish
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

## See also

- [Environment Variables Reference](ENV_REFERENCE.md) - All environment variables
- [Configuration Reference](CONFIG_REFERENCE.md) - YAML configuration options
- [Performance Guide](PERFORMANCE.md) - Performance tuning tips

<!-- BEGIN GENERATED CLI INDEX -->
## Complete command and option index

This section is generated from the argparse tree. Run
`python scripts/generate_cli_reference.py` after changing a command.

### `heldtospec`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to a YAML config file. Repeat to merge multiple configs in order. |
| `--out OUT` | Output file path (defaults to stdout when omitted). |
| `--stream STREAM` | Stream results to Parquet file. |
| `--format {table,markdown,json,csv,parquet,yaml,junit}` | Output format (default: table). Parquet requires --out. |
| `--validate, --dry-run` | Validate config and exit without running the pipeline. |
| `--validate-config` | Validate config syntax/schema only, without loading data or running. |
| `--show-resolved` | Display the fully resolved config (after inheritance and includes) and exit. |
| `--plan` | Generate an execution plan without running analysis. |
| `--no-cache` | Disable file caching (equivalent to setting HELDTOSPEC_FILE_CACHE_SIZE=0). |
| `--timeout TIMEOUT` | Global timeout for the pipeline execution in seconds. |
| `--profile-execution` | Enable Python cProfile for performance debugging. |
| `--schema-cache-path SCHEMA_CACHE_PATH` | Path to directory for caching inferred schemas. |
| `--sample` | Enable data sampling (auto strategy if not specified). |
| `--sample-size SAMPLE_SIZE` | Sample size (rows) when sampling is active (default: 1000). |
| `--sample-seed SAMPLE_SEED` | Random seed for sampling (default: 42). |
| `--sample-strategy {head,tail,random,stratified,auto}` | Sampling strategy to use (default: head). |
| `--stratify-col COLUMN` | Column to stratify by. Required by --sample-strategy stratified, which cannot run without it. |
| `--parallel` | Enable parallel execution (auto-detects CPU count if --workers not specified). |
| `-j, --workers WORKERS` | Number of parallel workers for ingestion and evaluation (default: 1). |
| `--degradation-mode {strict,allow_partial}` | Degradation mode: 'strict' (fail fast) or 'allow_partial' (continue on error). Overrides the config's degradation.continue_on_error; defaults to strict unless the config opts into partial runs. |
| `--retry-attempts RETRY_ATTEMPTS` | Enable retries for remote sources, with this many attempts. Retries are OFF unless this or --retry-delay is given; passing only --retry-delay uses 3 attempts. |
| `--retry-delay RETRY_DELAY` | Enable retries for remote sources, with this initial delay in seconds. Retries are OFF unless this or --retry-attempts is given; passing only --retry-attempts uses 1.0s. |
| `--health-port HEALTH_PORT` | Port to bind the health check server (enables health server if set). |
| `--explain` | Show Polars logical query plan (explain) for each data source. |
| `--explain-optimized` | Show Polars optimized query plan for each data source. |
| `--polars-threads POLARS_THREADS` | Set POLARS_MAX_THREADS (per process). Recommended with --workers > 1. |
| `--streaming` | Enable streaming mode for data processing (reduces memory usage). |
| `--profile-timing` | Output detailed timing information per task and data source. |
| `--progress` | Display slice-evaluation progress on stderr (disabled by --quiet). |
| `--no-batch-metrics` | Disable metric computation batching (vertical fusion) optimization. |
| `-v, --verbose` | Increase verbosity: -v=DEBUG, -vv=DEBUG+libs, -vvv=full trace. |
| `-q, --quiet` | Suppress output unless an error occurs. |
| `--log-level LOG_LEVEL` | Explicit log level (DEBUG, INFO, WARNING, ERROR, CRITICAL). |
| `--log-format {text,json}` | Log output format (text=rich console, json=structured data). |
| `--redact-secrets, --no-redact-secrets` | Redact potential secrets in logs (enabled by default; use --no-redact-secrets only in a controlled environment). |
| `--list-metrics` | List all registered metrics and exit. |
| `--build-config BUILD_CONFIG` | Interactive builder. |
| `--migrate-config MIGRATE_CONFIG` | Migrate a configuration file to the latest version. |
| `--version` | show program's version number and exit |
| `--install-completion` | Install shell completion for the current shell |
| `--show-completion` | Show shell completion script |
| `--completion-shell {bash,zsh,fish}` | Specify shell for completion (auto-detected if not provided) |
| `--store-results` | Store execution results in the local history database. |
| `--db-path DB_PATH` | Path to the history SQLite database. |
| `--compare-to-baseline` | Report each metric against its historical baseline (avg of the last N runs). Use --baseline-tolerance to make a deviation fail the run. |
| `--baseline-runs BASELINE_RUNS` | Number of previous runs to use for baseline calculation. |
| `--baseline-tolerance PCT` | Fail the run when a metric deviates from its baseline by more than this percentage. Off by default, so --compare-to-baseline alone only reports. |

### `heldtospec contract`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |

### `heldtospec create-plugin`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `name` | Name of the plugin package (e.g., 'heldtospec-my-plugin') |
| `--output-dir, -o OUTPUT_DIR` | Directory where to create the plugin (default: current dir) |

### `heldtospec diff`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `old` | Path to the original dataset |
| `new` | Path to the new dataset |
| `--schema-only` | Only compare schemas (faster) |
| `--format {console,json}` | Output format |
| `--exit-code` | Exit 1 when differences are found, like `git diff --exit-code`. Off by default so existing scripts keep their exit codes. |

### `heldtospec doctor`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to configuration file to validate. |

### `heldtospec export-dbt`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to HeldToSpec config file |
| `-o, --output OUTPUT` | Path to write dbt schema.yml output |
| `--dbt-version {1,2}` | dbt schema version (default: 2) |
| `--source SOURCE` | Filter to specific source name |

### `heldtospec generate`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to config file(s) |
| `-o, --output OUTPUT` | Output directory or file |
| `--rows ROWS` | Number of rows (int or dataset:count,dataset:count) |
| `--seed SEED` | Random seed |
| `--format {csv,parquet,json}` | Output format |
| `--preview` | Preview data without writing |

### `heldtospec infer`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `path` | Path to the dataset |
| `--output, -o OUTPUT` | File path to write the generated config |
| `--strictness {strict,moderate,relaxed}` | Strictness of inferred rules |

### `heldtospec init`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--output, -o OUTPUT` | Output file path for the generated config (default: heldtospec.yaml) |
| `--non-interactive, -n` | Generate a minimal template without prompts |
| `--template, -t {minimal,basic,comprehensive}` | Template type for non-interactive mode (default: basic) |

### `heldtospec lineage`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |

### `heldtospec migrate`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |

### `heldtospec plugins`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |

### `heldtospec profile`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `path` | Path to the dataset |
| `--minimal` | Skip expensive statistics |
| `--format {console,json}` | Output format |

### `heldtospec watch`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |

### `heldtospec contract docs`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `contract_path` | Path to the contract YAML file |
| `--output, -o OUTPUT` | Output markdown file (defaults to stdout) |

### `heldtospec contract init`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `path` | Path to data file |
| `--name NAME` | Contract name |
| `--output, -o OUTPUT` | Output file |

### `heldtospec contract lint`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `path` | Path to the contract YAML file |

### `heldtospec contract prove`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `contract_path` | Path to the contract YAML file |
| `--register REGISTER` | Where the soundness register is written or read (default: soundness.json) |
| `--check` | Compare against the committed register instead of rewriting it. Exits 3 on a lost defence, 4 if the register is stale. |
| `--reference ALIAS=PATH` | Parent table for a foreign-key clause. Repeatable. |

### `heldtospec contract verify`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `contract_path` | Path to the contract YAML file |
| `data_path` | Path to the data file (CSV, Parquet, JSON) |
| `--reference ALIAS=PATH` | Parent table for a foreign-key clause, e.g. --reference customers=customers.parquet. Repeatable. |
| `--strict` | Fail if the contract declares a promise that compiles to no check. |

### `heldtospec lineage deps`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to config file(s) |
| `--check CHECK` | Check name |

### `heldtospec lineage impact`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to config file(s) |
| `--column COLUMN` | Column name (dataset.column) |
| `--dataset DATASET` | Dataset name |
| `--file FILE` | File path |

### `heldtospec lineage show`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to config file(s) |
| `--format {mermaid,dot}` | Output format |
| `--orientation ORIENTATION` | Graph orientation (LR, TD, etc.) |

### `heldtospec lineage validate`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to config file(s) |

### `heldtospec migrate config`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `config` | Path to the configuration file to migrate |
| `-o, --output OUTPUT` | Output path (defaults to overwriting input) |
| `--dry-run` | Simulate migration and print result without saving |
| `--backup` | Create a backup (.bak) of the original file. Already on by default when migrating in place; use --no-backup to skip it. |
| `--no-backup` | Overwrite the input without keeping a .bak copy. |

### `heldtospec migrate gx`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `suite` | Path to GX suite JSON file |
| `-o, --output OUTPUT` | Output HeldToSpec YAML file path (required unless --preview is used) |
| `--preview, --dry-run` | Preview the generated configuration without saving to file |

### `heldtospec plugins entrypoints`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |

### `heldtospec plugins list`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--metrics, -m` | Show only metrics |
| `--loaders, -l` | Show only file loaders |
| `--outputs, -o` | Show only output targets |
| `--scopes, -s` | Show only scopes |
| `--verbose, -v` | Show additional details (parameters, etc.) |

### `heldtospec watch learn`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `--history-dir HISTORY_DIR` | Directory containing historical JSON run results |
| `--min-samples MIN_SAMPLES` | Minimum samples required to learn baseline |

### `heldtospec watch run`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |
| `-c, --config CONFIG` | Path to configuration file |
| `--sensitivity {low,medium,high}` | Anomaly detection sensitivity |
| `--algorithm {zscore,iqr,mad}` | Detection algorithm |
| `-v, --verbose` | Verbose output |

### `heldtospec watch status`

| Argument or option | Description |
|---|---|
| `-h, --help` | show this help message and exit |

<!-- END GENERATED CLI INDEX -->
