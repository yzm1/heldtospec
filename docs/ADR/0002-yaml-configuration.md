# Use YAML for Configuration

* Status: Accepted
* Deciders: Core Team
* Date: 2023-10-27

## Context and Problem Statement

HeldToSpec needs a configuration format that is human-readable, easy to write, and supports hierarchical data structures for defining data sources, metrics, and tasks.

## Decision Drivers

* Human readability
* Support for complex nested structures
* Wide adoption and tooling support
* Ease of parsing in Python

## Considered Options

* YAML
* JSON
* TOML
* Python files

## Decision Outcome

Chosen option: "YAML", because it is widely used for configuration (e.g., Kubernetes, CI/CD), supports comments, and handles nested structures well.

### Positive Consequences

* Easy for users to read and write.
* Supports comments, which are crucial for documenting configuration.
* Good support in Python via PyYAML.

### Negative Consequences

* Whitespace sensitivity can be error-prone.
* Security concerns with unsafe loading (mitigated by using `safe_load`).

## Pros and Cons of the Options

### YAML

* Good, because it is concise and readable.
* Good, because it supports comments.
* Bad, because of whitespace sensitivity.

### JSON

* Good, because it is simple and ubiquitous.
* Bad, because it does not support comments (standard JSON).
* Bad, because it is verbose for configuration.

### TOML

* Good, because it is explicit and safe.
* Bad, because it can be verbose for deeply nested structures.
