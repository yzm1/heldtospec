# Use Polars for data processing

* Status: Accepted
* Deciders: Core Team
* Date: 2023-10-27

## Context and problem statement

We need a high-performance data processing library for HeldToSpec to handle large datasets efficiently. The library should support lazy evaluation, strong typing, and be memory efficient.

## Decision drivers

* Performance (speed and memory usage)
* Lazy evaluation support
* API ergonomics
* Integration with Arrow ecosystem

## Considered options

* Pandas
* Polars
* Dask
* PySpark

## Decision outcome

Chosen option: "Polars", because it offers superior performance on single machines compared to Pandas, supports lazy evaluation out of the box, and has a modern, expressive API.

### Positive consequences

* Significant performance improvements for large datasets.
* Lower memory footprint due to Rust implementation and Arrow memory format.
* Lazy API allows for query optimization.

### Negative consequences

* Smaller ecosystem compared to Pandas (though growing rapidly).
* Learning curve for users familiar with Pandas.

## Pros and cons of the options

### Polars

* Good, because it is extremely fast (Rust backend).
* Good, because it supports lazy execution.
* Good, because it handles missing data consistently.
* Bad, because it is newer and has fewer third-party integrations than Pandas.

### Pandas

* Good, because it is the industry standard with a massive ecosystem.
* Bad, because it is memory hungry and often slower.
* Bad, because it lacks native lazy evaluation (until recently with PyArrow backend, but still evolving).
