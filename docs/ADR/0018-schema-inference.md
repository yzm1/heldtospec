# 18. Schema inference

Date: 2026-01-04

## Status

Accepted (implemented; aligned 2026-08-25)

## Context

Writing a useful validation configuration from scratch is tedious. A user
should be able to profile one representative local dataset, review generated
rules, and then tune those rules for production.

## Decision

Provide `heldtospec infer <path>` for a single local file supported by the normal
ingestion registry.

```bash
# Print generated YAML to stdout
heldtospec infer data.parquet

# Select rule tolerance
heldtospec infer data.parquet --strictness relaxed

# Write generated YAML
heldtospec infer data.parquet --strictness moderate --output config.yaml
```

The accepted strictness values are:

| Mode | Behavior |
|---|---|
| `strict` | Preserve observed ranges and require observed complete/unique columns to remain exact |
| `moderate` | Default; add small null and range tolerances |
| `relaxed` | Add wider tolerances and allow nullable behavior |

Inference reads data through the same source plugin used by a real run. An
unsupported extension, missing path, or load error returns the data-error exit
code rather than falling back to a different parser.

### Generated rules

Depending on the observed columns, the generator emits current v0.2
`sources:` and `validate:` configuration for:

- exact Polars schema matching;
- column null percentages;
- uniqueness candidates;
- numeric ranges;
- string-length ranges;
- detected string patterns; and
- low-cardinality allowed values.

Generated parameterized checks use the public `{name, parameters}` shape and
place pass/fail bounds under `thresholds`. The generated source path is the
path the user supplied, not a placeholder.

### Review boundary

Inference describes the sample; it cannot prove future business intent. The
output begins with an `AUTO-GENERATED` warning and is printed to stdout unless
`--output` is explicit. Users must review identifiers, tolerances, categorical
sets, and patterns before treating the file as a production gate.

## Consequences

### Positive

- Faster onboarding from representative data.
- Generated YAML is accepted by the same schema and metric registry as
  hand-written configuration.
- Loading behavior does not drift into a second format implementation.

### Negative

- Inference can encode anomalies present in the sample.
- Small samples provide weak evidence for uniqueness and categorical rules.
- The command currently infers one local file at a time; multi-file common
  schema inference is not part of this decision.

## Verification

CLI tests execute strictness handling, output failures, unsupported formats,
and schema-valid generated configuration. Property and regression tests align
generated uniqueness, range, pattern, and categorical rules with the metrics
that later enforce them.

## References

- [CLI reference](../CLI.md)
- [Configuration reference](../CONFIG_REFERENCE.md)
