# Examples

The repository ships runnable configurations for common HeldToSpec workflows.
Install HeldToSpec with `python -m pip install heldtospec`. The examples read
files from the repository, so run the commands on this page from the root of a
clone of the repository.

An exit code of `0` means the data met the configured thresholds. Exit code `3`
means the example found an intentional quality violation; it does not mean the
configuration failed to load. See the [CLI exit-code reference](CLI.md#exit-codes)
before using an example as a CI gate.

## Start here

### Inspect a complete local run

This example loads shipped CSV and JSON fixtures, joins them, and evaluates the
result by group:

```bash
heldtospec -c examples/example.yaml
```

[View the configuration](https://github.com/yzm1/heldtospec/blob/main/examples/example.yaml).

### Exercise a failing CI gate

This configuration requires every checked column to contain no null values.
The sample data contains a null, so the command exits with code `3`:

```bash
heldtospec -c examples/ex_ci_gates.yaml
```

Capture the tabular JSON export for a CI artifact:

```bash
heldtospec -c examples/ex_ci_gates.yaml \
  --format json --out heldtospec-results.json
```

[View the configuration](https://github.com/yzm1/heldtospec/blob/main/examples/ex_ci_gates.yaml).

### Join CSV and JSON

Use a left join to combine order data from CSV with user data extracted from a
nested JSON document:

```bash
heldtospec -c examples/ex_cross_format_join.yaml
```

[View the configuration](https://github.com/yzm1/heldtospec/blob/main/examples/ex_cross_format_join.yaml).

### Load a custom metric module

The configuration imports `examples.custom_metrics.metrics` to register its
metrics. The `heldtospec` command does not import from the current directory,
so put the repository root on `PYTHONPATH`:

```bash
PYTHONPATH=. heldtospec -c examples/ex_custom_metrics.yaml
```

[View the configuration](https://github.com/yzm1/heldtospec/blob/main/examples/ex_custom_metrics.yaml)
and [metric implementation](https://github.com/yzm1/heldtospec/blob/main/examples/custom_metrics/metrics.py).

## Examples with special prerequisites

### Custom outputs

`examples/ex_custom_outputs.yaml` is not a standalone CLI configuration. Its
custom output types exist only after the companion Python modules register
them. Run it through the supplied script:

```bash
python examples/custom_outputs/run_example.py
```

The example sends a request to `https://httpbin.org/post`, so it requires
network access. Running `heldtospec -c examples/ex_custom_outputs.yaml`
directly correctly fails with an unknown-output error.

### S3 Parquet

The checked-in configuration uses a local Parquet fixture and intentionally
trips its null-percentage threshold:

```bash
heldtospec -c examples/ex_s3_parquet.yaml
```

To use S3, install `heldtospec[s3]`, replace the source path with your own URI,
and provide credentials through the runtime environment. Never commit those
credentials to the configuration.

### Slack output

`examples/ex_slack_output.yaml` requires a real webhook destination. Copy it to
an ignored local file, provide the secret through the environment, and review
the [security model](SECURITY.md) before running it.

## More configuration patterns

| Goal | Configuration |
|---|---|
| Parameterized metrics | [`examples/ex_parameterized.yaml`](https://github.com/yzm1/heldtospec/blob/main/examples/ex_parameterized.yaml) |
| Expression checks | [`examples/ex_expr_checks.yaml`](https://github.com/yzm1/heldtospec/blob/main/examples/ex_expr_checks.yaml) |
| Join-quality checks | [`examples/ex_join_quality.yaml`](https://github.com/yzm1/heldtospec/blob/main/examples/ex_join_quality.yaml) |
| JSON Lines input | [`examples/ex_jsonl.yaml`](https://github.com/yzm1/heldtospec/blob/main/examples/ex_jsonl.yaml) |
| YAML input | [`examples/ex_yaml.yaml`](https://github.com/yzm1/heldtospec/blob/main/examples/ex_yaml.yaml) |
| Configuration inheritance | [`examples/config_inheritance/`](https://github.com/yzm1/heldtospec/tree/main/examples/config_inheritance) |
| Schema inference | [`examples/infer/`](https://github.com/yzm1/heldtospec/tree/main/examples/infer) |
| Cross-table validation | [`examples/cross-table/`](https://github.com/yzm1/heldtospec/tree/main/examples/cross-table) |

## Real-world scenarios

These examples include data with deliberate defects so you can inspect useful
failure evidence:

- [E-commerce orders](https://github.com/yzm1/heldtospec/tree/main/examples/real-world/ecommerce)
- [Financial transactions](https://github.com/yzm1/heldtospec/tree/main/examples/real-world/finance)
- [IoT sensor readings](https://github.com/yzm1/heldtospec/tree/main/examples/real-world/iot)
- [Healthcare records](https://github.com/yzm1/heldtospec/tree/main/examples/real-world/healthcare)
- [Data-lake star schema](https://github.com/yzm1/heldtospec/tree/main/examples/real-world/data-lake)
- [ML feature pipeline](https://github.com/yzm1/heldtospec/tree/main/examples/real-world/ml-pipeline)

## Write your own configuration

Use [Get started](GETTING_STARTED.md) to build the first configuration, then
consult [Configuration basics](CONFIGURATION.md) and the complete
[configuration reference](CONFIG_REFERENCE.md). Relative source paths resolve
from the process working directory, not from the configuration file.
