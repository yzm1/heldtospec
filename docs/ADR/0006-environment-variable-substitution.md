# 6. Environment Variable Substitution

Date: 2024-05-22

## Status

Accepted

## Context

Hardcoding sensitive information (like credentials) or environment-specific paths in YAML configuration files is a security risk and makes deployment across different environments (dev, staging, prod) difficult.

## Decision

We will implement environment variable substitution in the configuration loader. The syntax `${VAR_NAME}` will be used. Substitution will happen before the YAML is parsed into Pydantic models.

## Consequences

### Positive
- Secrets can be managed securely via environment variables.
- Configurations become portable across environments.

### Negative
- Adds a preprocessing step to config loading.
- Users must ensure environment variables are set correctly.

## References

- Roadmap v1.0, Phase 2.1
