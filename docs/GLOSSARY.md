# Glossary

## Action outcome

The recorded result of an output action or other post-validation operation. An
action can fail without changing the data-quality decision unless it is marked
as required.

## Check

A metric invocation selected by a validation task. A check measures data; a
threshold decides whether the measurement violates the specification.

## Config identity

A deterministic identity derived from the resolved validation definition. It
lets history, baselines, and consumers distinguish different specifications.

## Data contract

A YAML document describing dataset schema, constraints, ownership, consumers,
and selected service-level expectations. HeldToSpec can enforce supported
declarations through its validation machinery. A data contract is distinct
from a validation configuration.

## Dataset

The named data object a validation task uses. A dataset can come from one
source or from several joined source entries.

## Metric

A registered function or class that measures an aspect of a data slice. Metric
results can include a numeric value, structured detail, and error information.

## Output

A configured destination or formatter that receives a completed
`ValidationResult`, such as JSON, JUnit, Slack, S3, or a custom plugin.

## Scope

The rule that selects the rows and columns a metric sees. Examples include a
complete table, each column, each group, a row sample, or a time window.

## Source

A named definition that tells HeldToSpec how to load and optionally join local
files, remote objects, tables, or query results.

## Specification

The reviewable definition of acceptable data. In HeldToSpec this can mean an
executable validation configuration or a separate data contract; the two
formats serve different workflows.

## Threshold

An inclusive `min`, `max`, or `eq` bound applied to a metric value. A breached
threshold creates a violation and normally produces exit code `3`.

## Validation configuration

The YAML document containing `sources`, `validate`, runtime behavior, plugin
packages, and outputs for an executable validation run.

## Validation result

The in-memory object returned by the library and passed to hooks and configured
outputs. Its complete serialized envelope is versioned independently from the
package and configuration schema.

## Violation

Evidence that a successfully computed metric fell outside its configured
threshold. A violation differs from a configuration, data-loading, or metric
execution error.
