# ADR 0025: Document Validation for Non-Tabular Data

**Status**: Accepted (implemented; aligned 2026-08-25)
**Date**: 2026-01-10  
**Deciders**: A2, A3  
**Technical Story**: Validate hierarchical JSON, YAML, and TOML documents

## Context

HeldToSpec's tabular engine is designed for rows and columns. Configuration files,
API responses, manifests, and similar documents need assertions about nested
paths, values, types, and lengths without first forcing the document into a
DataFrame.

## Decision

Keep tabular analysis under `validate:` and add explicit hierarchical tasks
under `document:`. Mode selection is never inferred from a file's shape, so a
JSON, YAML, or TOML source can still be used as a normal tabular source when
that is what its configuration requests.

```yaml
document:
  - name: api_response_checks
    source: data/api_response.json
    checks:
      - path: $.status
        equals: success
      - path: $.data.items
        type: array
        min_length: 1
```

### Task and Check Model

Each document task has a unique `name`, a `source`, and one or more checks.
Every check has a `path` and at least one assertion:

- `exists`
- `equals`
- `contains`
- `matches`
- `type`: `string`, `number`, `boolean`, `array`, `object`, or `null`
- `min` / `max`
- `min_length` / `max_length` for strings and arrays

Invalid regular expressions, reversed numeric or length bounds, assertion-free
checks, and `exists: false` combined with value assertions are rejected during
configuration validation.

### Selector Contract

HeldToSpec implements a deterministic JSONPath subset:

- root: `$`
- dotted keys: `$.user.email`
- quoted bracket keys: `$['release-name']`
- zero-based array indexes: `$.items[0]`
- wildcards: `$.items[*].id`

Recursive descent, filters, slices, unions, and script expressions are not
supported. They produce an explicit configuration error instead of being
partly interpreted.

### Loading and Results

JSON, YAML, and TOML are loaded through fsspec, so supported remote filesystem
URLs use the same credential and transport setup as other HeldToSpec sources.
Unsupported or extensionless document paths are rejected.

Each check produces a canonical `document_check` metric record with score
`1.0` for pass or `0.0` for fail. Its details contain the selected value,
assertions, and failure explanations. Failed assertions become ordinary
threshold violations (`eq: 1.0`), so they use exit code 3 and flow through the
same versioned `ValidationResult`, outputs, history, and terminal hooks as
tabular checks. Loading or parsing failures remain execution errors.

Document-only and mixed tabular/document configurations are both valid.
Planning and validation-only commands include document paths and checks.

## Consequences

### Positive

- Hierarchical documents retain their natural data model.
- Document and tabular checks share one result and exit-code contract.
- The supported selector subset is small, testable, and safe to extend.
- No new runtime dependency is required.

### Negative

- The selector language is intentionally smaller than full JSONPath.
- Document checks do not benefit from Polars query optimization.
- A separate task block is required instead of automatic mode detection.

## Alternatives Considered

### External JSON Schema Only

Rejected as the only interface. JSON Schema is valuable for complete schema
contracts, but it would not cover YAML/TOML authoring ergonomics or HeldToSpec's
unified result flow without an adapter.

### Convert Every Document to a Table

Rejected. Flattening nested data loses hierarchy and makes path assertions
ambiguous.

### Infer Document Mode

Rejected. The same JSON or YAML shape may legitimately be treated as a table;
configuration should make the choice explicit.

## Verification

The test suite covers all assertions, JSON/YAML/TOML parsing, root/dotted/
bracket/index/wildcard selectors, rejected selector syntax, model validation,
document-only success, canonical violations, and dry-run planning.

## Related ADRs

- [0002: YAML Configuration](0002-yaml-configuration.md)
- [0018: Schema Inference](0018-schema-inference.md)
- [0024: File Formats](0024-file-formats.md)
