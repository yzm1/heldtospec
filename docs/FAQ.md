# Frequently asked questions

## Is HeldToSpec a dataframe schema library?

It overlaps with schema validation but focuses on an operational quality gate:
reviewable YAML, repeatable execution, metrics, thresholds, exit semantics,
structured results, history, and extension points. Use a code-first dataframe
schema library when schemas and checks should live primarily in Python.

## Does HeldToSpec upload my data?

HeldToSpec has no required hosted service or telemetry path. It runs in your
environment. Remote sources and configured outputs can make explicit network
requests, so review the [privacy](PRIVACY.md) and [security](SECURITY.md) pages
before granting credentials or network access.

## Can it run in CI?

Yes. Install the project, run `heldtospec -c config.yaml`, and treat every
nonzero exit code as a failed gate unless your workflow deliberately handles a
specific code. Code `3` means the validation ran and found a threshold
violation. See [Deployment](DEPLOYMENT.md) and the [CLI reference](CLI.md).

## Does my pipeline need to be written in Python?

No. Any pipeline, CI system, or job runner can launch the installed
`heldtospec` command (`heldtospec.exe` on Windows), branch on its semantic exit
code, and collect structured output. Use the Python API only when an in-process
integration is preferable.

## Does it require Polars application code?

No. The CLI can load supported sources and run YAML-defined checks without an
application-code integration. Polars powers the execution engine on supported
paths. Python callers can also use the public library API.

## Does streaming guarantee bounded memory?

No. Memory behavior depends on the format, connector, join, metric, and output.
Measure the representative workload before relying on a limit. The
[performance guide](PERFORMANCE.md) states the supported lazy and streaming
boundaries.

## Where do relative source paths resolve?

They currently resolve from the process working directory, not from the
configuration file. Use a stable working directory in automation or provide an
absolute path through the environment.

## What is the stable machine-readable output?

The versioned complete envelope comes from `ValidationResult.to_dict()`,
`ValidationResult.to_json()`, or a configured JSON output. Direct CLI formats
also provide useful exports but do not all share that envelope. See [Result
formats and compatibility](RESULT_FORMATS.md).

## Can I write custom checks or connectors?

Yes. HeldToSpec supports Python extension points for metrics, scopes, data
sources, hooks, loaders, and outputs. Start with [Custom metrics](CUSTOM_METRICS.md)
or the [plugin system](plugins.md).

## Is it ready for a stable production API?

HeldToSpec is pre-1.0 software under active development. Pin the package,
review the changelog during upgrades, and test the exit codes and result fields
your pipeline consumes. See [API versioning](API_VERSIONING.md).

## How do I report a problem?

Use [GitHub issues](https://github.com/yzm1/heldtospec/issues) for reproducible
bugs and feature discussions, and follow [Support](https://github.com/yzm1/heldtospec/blob/main/SUPPORT.md)
for usage questions. Report suspected vulnerabilities through the private path
on the [security page](SECURITY.md), not through a public issue.
