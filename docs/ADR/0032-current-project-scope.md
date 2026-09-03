# 32. Current project scope

**Status**: Accepted

**Date**: 2026-08-27

**Deciders**: HeldToSpec maintainer

## Context

ADR-0011 captured the project's early v1 scope. Since then HeldToSpec added
configured notification outputs and bounded-memory readers, so its original
wording no longer described the implementation accurately. The project still
needs explicit non-goals that separate local integrations from a hosted
service, and batch streaming from a real-time stream processor.

## Decision

HeldToSpec remains a Python CLI and library for local, batch-oriented data-quality
validation. The following are non-goals:

- operating a hosted UI, control plane, or managed incident-response service;
- scheduling or orchestrating workflows;
- transforming data or acting as a data catalog;
- distributed cluster execution;
- continuous real-time stream processing; and
- non-Python SDKs.

HeldToSpec may provide opt-in integrations that send the completed validation
result to a user-configured system. Webhook, Slack, Teams, email, S3, and
Prometheus outputs do not make HeldToSpec a hosted alerting service. Incremental
readers and streaming execution options still operate on a finite batch and do
not make HeldToSpec a stream processor.

## Consequences

The core can concentrate on deterministic validation, local automation, and
extension contracts. Users remain responsible for scheduling, external service
operation, destination access control, and incident workflows. New features
that cross these boundaries require a new ADR rather than being added by
accident.
