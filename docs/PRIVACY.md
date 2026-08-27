# Privacy and Network Access

The Quivra Python package does not include telemetry, usage analytics,
automatic update checks, or automatic crash reporting. Importing Quivra does
not contact a Quivra-operated service, and Quivra has no hosted control plane.

A run that uses only local files, local outputs, and the default disabled
health server can remain on the local host. Installing the package and its
dependencies is separate from runtime behavior and may contact the configured
package index.

## Features that can use the network

Quivra makes a network connection when the user explicitly configures a
network-backed feature, including:

- HTTP/S, S3, GCS, Azure, database, Delta, or Iceberg data sources;
- webhook, Slack, Teams, email/SMTP, S3, or Prometheus PushGateway outputs;
- the `research_source_url_validity` network metric;
- a third-party plugin that implements network behavior; or
- the optional health server, which listens on the configured interface and
  port rather than making an outbound request.

Review the destination, credentials, transport security, and plugin source
before enabling one of these features. Binding the health server to
`0.0.0.0` exposes it to networks that can reach the host; use a loopback or
restricted interface unless remote access is intentional.

## Data sent by outputs

Configured outputs can transmit validation metadata, metric values, threshold
violations, status, and user-provided task, dataset, column, or label names.
Those fields can reveal schema or operational information even when the source
rows are not included. Inspect the configured output and its destination before
running Quivra on sensitive data.

Credentials can be resolved from environment variables. Quivra redacts common
credential shapes in logs by default, but redaction is a defense in depth—not
permission to commit secrets or place them in untrusted logs. See
[Security](SECURITY.md) for the supported patterns and debugging exception.

## Documentation site

The checked-in MkDocs configuration does not enable analytics or remote web
fonts. A future documentation host may retain ordinary HTTP request metadata
under that host's own privacy terms; any additional tracking must be documented
before it is enabled.
