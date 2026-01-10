# Deployment Guide

This guide covers how to deploy Quivra in various production environments, including Docker, Kubernetes, and CI/CD pipelines.

## Docker

Quivra includes a standard `Dockerfile` in the root of the repository.

### Building the Image

```bash
docker build -t quivra:latest .
```

### Running a Container

You can map your local configuration and data into the container:

```bash
docker run --rm \
  -v $(pwd)/config:/app/config \
  -v $(pwd)/data:/app/data \
  quivra:latest run /app/config/my_pipeline.yaml
```

*Note: The `ENTRYPOINT` is set to `quivra`, so you just pass the command arguments.*

### Docker Best Practices

**Multi-stage Build**: Minimize image size:
```dockerfile
# Build stage
FROM python:3.12-slim as builder
WORKDIR /app
RUN pip install --user quivra

# Runtime stage
FROM python:3.12-slim
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH
ENTRYPOINT ["quivra"]
```

**Docker Compose**: Local development with data validation:
```yaml
# docker-compose.yaml
version: '3.8'
services:
  validate:
    build: .
    volumes:
      - ./config:/app/config:ro
      - ./data:/app/data:ro
    command: run /app/config/validate.yaml
    environment:
      - POLARS_MAX_THREADS=4
      - LOG_LEVEL=INFO
```

**Non-root User**: Security best practice:
```dockerfile
FROM python:3.12-slim
RUN useradd -m quivra && pip install quivra
USER quivra
WORKDIR /home/quivra
ENTRYPOINT ["quivra"]
```

---

## Kubernetes

Since Quivra is a CLI tool that runs to completion, it is best deployed as a **Job** or **CronJob** in Kubernetes.

### Example CronJob

This example runs a data validation pipeline every morning at 6 AM.

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: daily-data-validation
spec:
  schedule: "0 6 * * *"
  concurrencyPolicy: Forbid  # Don't overlap runs
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 5
  jobTemplate:
    spec:
      backoffLimit: 2  # Retry twice on failure
      template:
        spec:
          containers:
          - name: quivra
            image: my-registry/quivra:latest
            args: ["run", "/config/production.yaml"]
            resources:
              requests:
                memory: "512Mi"
                cpu: "500m"
              limits:
                memory: "2Gi"
                cpu: "2000m"
            volumeMounts:
            - name: config-vol
              mountPath: /config
            - name: data-vol
              mountPath: /data
            env:
            - name: QUIVRA_METRIC_PATH
              value: "/config/metrics"
            - name: POLARS_MAX_THREADS
              value: "2"
          restartPolicy: OnFailure
          volumes:
          - name: config-vol
            configMap:
              name: quivra-config
          - name: data-vol
            persistentVolumeClaim:
              claimName: production-data-pvc
```

### Kubernetes Best Practices

**Resource Limits**: Always set memory limits. Polars can use significant memory for large datasets:
```yaml
resources:
  limits:
    memory: "4Gi"  # Adjust based on data size
```

**Thread Control**: Limit Polars threads in shared clusters:
```yaml
env:
- name: POLARS_MAX_THREADS
  value: "2"
```

**Secrets Management**: Use Kubernetes secrets for credentials:
```yaml
env:
- name: AWS_ACCESS_KEY_ID
  valueFrom:
    secretKeyRef:
      name: aws-creds
      key: access-key-id
```

**Init Containers**: Pre-download large datasets:
```yaml
initContainers:
- name: fetch-data
  image: amazon/aws-cli
  command: ["aws", "s3", "sync", "s3://my-bucket/data", "/data"]
  volumeMounts:
  - name: data-vol
    mountPath: /data
```

---

## CI/CD Integration

Quivra is ideal for validating data quality within your CI/CD pipelines (e.g., checking reference data in a Git repo).

### GitHub Actions Example

```yaml
name: Data Quality Check

on: [push, pull_request]

jobs:
  validate-data:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v3
    
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: "3.10"
        
    - name: Install Quivra
      run: pip install quivra
      
    - name: Run Validation
      run: quivra run config/ci_validation.yaml

---

## Health Checks

For long-running pipelines or specialized deployments, Quivra can expose a lightweight HTTP health server. This is useful for Kubernetes liveness/readiness probes.

### Enabling Health Server

You can enable the health server via CLI or Configuration.

**CLI:**
```bash
quivra run config.yaml --health-port 8080
```

**Configuration (`quivra.yaml`):**
```yaml
runtime:
  health:
    enabled: true
    port: 8080
    host: "0.0.0.0"
```

### Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Returns 200 OK if the server is running. |
| `/ready` | GET | Returns 200 OK if the pipeline is running (not initializing). Returns 503 if stopping. |
| `/status` | GET | Returns JSON status (idle, running, stopping, uptime). |
| `/metrics` | GET | Returns minimal internal metrics (Prometheus format). |

### Kubernetes Liveness Probe Example

```yaml
          livenessProbe:
            httpGet:
              path: /health
              port: 8080
            initialDelaySeconds: 10
            periodSeconds: 30
```
```

---

## Environment Variables

Quivra respects the following environment variables:

| Variable | Description | Default |
|----------|-------------|---------|
| `QUIVRA_METRIC_PATH` | Path to load custom metrics from | None |
| `QUIVRA_FILE_CACHE_SIZE` | Max entries in file loader LRU cache (0 to disable) | 32 |
| `QUIVRA_INFER_SCHEMA_LENGTH` | Rows to sample for CSV/TSV schema inference | 1000 |
| `QUIVRA_SCHEMA_CACHE` | Enable/disable schema caching (0 or 1) | 1 |
| `LOG_LEVEL` | Logging verbosity (DEBUG, INFO, WARN, ERROR) | INFO |
| `NO_COLOR` | Disable terminal colors (useful for logs) | False |

## Monitoring & Telemetry

To integrate with your existing observability stack (e.g., Datadog, Prometheus Pushgateway), configure an **Output Plugin** in your YAML file. See [PLUGINS.md](PLUGINS.md) for details on creating custom output targets.
