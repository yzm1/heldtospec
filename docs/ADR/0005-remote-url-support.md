# 5. Remote URL support

Date: 2024-05-22

## Status

Accepted

## Context

Data pipelines often consume data directly from cloud storage (S3, GCS, Azure Blob) or HTTP endpoints, rather than local files. Requiring users to download files manually before running HeldToSpec is a friction point.

## Decision

We will support `http://`, `https://`, and `s3://` schemes in file paths. This will leverage Polars' built-in support for cloud storage (via `fsspec` and `object_store`).

## Consequences

### Positive
- Seamless integration with cloud data lakes.
- No need for intermediate local storage.

### Negative
- Handling credentials becomes a concern (see ADR 0006).
- Network latency can affect pipeline performance.
- Additional dependencies (`fsspec`, `s3fs`, etc.) may be required for specific protocols.

## References

- Roadmap v1.0, Phase 1.2
