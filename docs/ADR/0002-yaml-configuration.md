# Use YAML for configuration

* Status: Accepted
* Deciders: Core Team
* Date: 2023-10-27

## Context and problem statement

HeldToSpec needs a readable configuration format that supports hierarchical
definitions of data sources, metrics, and tasks.

## Decision drivers

* Human readability
* Support for complex nested structures
* Wide adoption and tooling support
* Ease of parsing in Python

## Considered options

* YAML
* JSON
* TOML
* Python files

## Decision outcome

The project chose YAML because many tools use it for configuration, it supports
comments, and it handles nested structures well.

### Positive consequences

* Readable and writable without a specialized editor.
* Supports comments, which are crucial for documenting configuration.
* Good support in Python via PyYAML.

### Negative consequences

* Whitespace sensitivity can be error-prone.
* Security concerns with unsafe loading (mitigated by using `safe_load`).

## Pros and cons of the options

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
