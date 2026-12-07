# Deployment

HeldToSpec is a batch command-line application: run it as a local process,
container, Kubernetes Job/CronJob, or CI step and use its process exit code as
the quality gate. Any pipeline or job runner that can launch a process can use
this interface; its implementation language does not need to be Python.

## Installed command

Installing the distribution exposes `heldtospec` on Linux and macOS and
`heldtospec.exe` on Windows. The command accepts YAML configuration, reports a
semantic process exit code, and can write JSON, YAML, JUnit, CSV, Parquet, or
Markdown for downstream automation.

HeldToSpec is published to PyPI as a Python wheel and source distribution.
The installed command is therefore not a self-contained binary:
its environment must provide a supported Python runtime and any connector
extras used by the configuration. The calling pipeline itself can be written
in any language.

## Docker

The repository includes a `Dockerfile`. Build the core image from the
repository root:

```bash
docker build -t heldtospec:latest .
```

Pass a comma-separated extras list when the configuration needs optional
backends:

```bash
docker build --build-arg HELDTOSPEC_EXTRAS=s3,db -t heldtospec:latest .
```

The image entry point is `heldtospec`, so pass normal HeldToSpec options directly:

```bash
docker run --rm \
  -v "$(pwd)/config:/app/config:ro" \
  -v "$(pwd)/data:/app/data:ro" \
  heldtospec:latest -c /app/config/validation.yaml
```

Paths inside the mounted configuration must refer to container paths such as
`/app/data/orders.parquet`, not paths from the host. The image runs as an
unprivileged `heldtospec` user (UID 10001). Mounted files and directories must
be readable by that user, and any output path must be writable by it.

The ML and LLM extensions are separate packages under `packages/` and are not
published to PyPI. Add them in a derived image if that deployment uses their
metrics.

## Kubernetes

A `Job` or `CronJob` matches HeldToSpec's run-to-completion process model. This
example runs at 06:00 every day and mounts a configuration and a data volume:

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: daily-data-validation
spec:
  schedule: "0 6 * * *"
  concurrencyPolicy: Forbid
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 5
  jobTemplate:
    spec:
      backoffLimit: 2
      template:
        spec:
          restartPolicy: OnFailure
          containers:
            - name: heldtospec
              image: my-registry/heldtospec:latest
              args: ["-c", "/config/production.yaml"]
              env:
                - name: POLARS_MAX_THREADS
                  value: "2"
              resources:
                requests:
                  memory: 512Mi
                  cpu: 500m
                limits:
                  memory: 2Gi
                  cpu: "2"
              volumeMounts:
                - name: config
                  mountPath: /config
                  readOnly: true
                - name: data
                  mountPath: /data
                  readOnly: true
          volumes:
            - name: config
              configMap:
                name: heldtospec-config
            - name: data
              persistentVolumeClaim:
                claimName: production-data-pvc
```

Set provider credentials through Kubernetes Secrets or workload identity. See
[Environment Variables](ENV_REFERENCE.md) for the variables read by HeldToSpec
itself and common cloud-provider variables.

## CI

The same exit-code contract works in CI. Validate configuration structure in a
fast step, then run the pipeline:

```yaml
name: Data quality

on: [push, pull_request]

jobs:
  validate-data:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: python -m pip install "heldtospec==0.4.0"
      - run: heldtospec -c config/ci_validation.yaml --validate-config
      - run: heldtospec -c config/ci_validation.yaml
```

Use `--format junit --out heldtospec-results.xml` when the CI system accepts JUnit
reports, or choose JSON/YAML for further automation.

## Health server

For a sufficiently long run, HeldToSpec can expose a small HTTP server in the same
process. Enable it on the command line:

```bash
heldtospec -c config.yaml --health-port 8080
```

Or enable it in configuration:

```yaml
runtime:
  health:
    enabled: true
    # 0.0.0.0 is deliberate here: a container's health probe reaches the
    # endpoint from outside the process. The default is 127.0.0.1.
    host: 0.0.0.0
    port: 8080
```

The endpoints are:

| Endpoint | Response |
|---|---|
| `/health` | Liveness response; HTTP 200 while the server can answer. |
| `/ready` | HTTP 503 during initialization and 200 afterward. |
| `/status` | JSON state, uptime, run count, error count, and last-run duration. |
| `/metrics` | The same counters and gauges in Prometheus text format. |

For example, a container that enables port 8080 can use:

```yaml
livenessProbe:
  httpGet:
    path: /health
    port: 8080
  initialDelaySeconds: 5
  periodSeconds: 10
readinessProbe:
  httpGet:
    path: /ready
    port: 8080
  initialDelaySeconds: 1
  periodSeconds: 5
```

The server exists only for the lifetime of the CLI process; it is not a
separate HeldToSpec service.

## Operational controls

- Set `POLARS_MAX_THREADS` before process startup to cap Polars threads. This
  is the only route that works for a serial run: Polars fixes its thread pool
  when it is imported, so `--polars-threads` can only reach the workers a
  parallel run spawns. A value already in the environment is left alone rather
  than overwritten by HeldToSpec's per-worker auto-tuning, which matters under a
  container CPU quota -- `cpu_count()` reports the host's CPUs, not the quota.
- Set memory and CPU limits at the container/orchestrator level.
- Use a configured output target for durable files, notifications, or metrics.
  See [Custom Outputs](CUSTOM_OUTPUTS.md).
- Keep credentials out of YAML and image layers; inject them at runtime.
