# Security and trust model

HeldToSpec runs beside your data with the permissions of its Python process.
This page explains what a configuration can do, which boundaries HeldToSpec
enforces, and how to report a vulnerability privately.

## Treat configuration as executable input

A HeldToSpec configuration is not inert data. Anyone who controls a
configuration you run can, by design:

- import installed Python modules through `metric_packages` and discovered
  plugin entry points;
- read any local path the process can read;
- fetch remote sources such as HTTPS and S3 URLs;
- write to any path the process can write;
- send results through configured outputs, including webhooks and messaging
  services; and
- select environment variables for expansion through `${VAR}` references.

Treat a configuration as you would a script: run definitions you trust, review
changes before CI executes them, and give the process only the filesystem,
network, and credential access it needs.

Expressions in `expr_check` and `row_filter` go through Polars' SQL expression
parser rather than Python evaluation. That does not reduce the broader trust
granted to sources, plugins, and outputs.

## Custom Python extensions

Custom metrics and plugins are ordinary Python code, not sandboxed formulas.
Installing a package makes its import-time code available to Python; selecting
it through `metric_packages` or an entry point then loads it into the
HeldToSpec process. Pin and review third-party extension packages, and run them
with the least filesystem, network, and credential access the validation needs.

## What HeldToSpec protects

Security reports are especially useful when they demonstrate:

- a secret reaching logs, resolved configuration, plan output, exception text,
  or an output plugin without `--no-redact-secrets`;
- a documented sandbox or path boundary being bypassed;
- a dependency vulnerability reachable through HeldToSpec's use of it; or
- a weakness in release artifacts or the workflows that build them.

The following are not vulnerabilities by themselves because they are part of
the documented trust model:

- a trusted configuration importing an installed plugin;
- a trusted configuration reading a named local or remote source;
- a configured output writing to its destination; or
- behavior that requires an attacker to already control the configuration,
  process environment, or installed packages.

## Log redaction

HeldToSpec redacts common secrets in CLI logs by default, including URI
passwords, common password and token assignments, and AWS secret access keys.

```bash
heldtospec -c config.yaml
```

`--no-redact-secrets` disables this protection. Use it only in a controlled
debugging environment whose logs cannot leave the machine.

Library users can attach the same filter to a standard Python logger:

```python
import logging

from heldtospec.redaction import RedactingFilter

logger = logging.getLogger("my_app")
handler = logging.StreamHandler()
handler.addFilter(RedactingFilter())
logger.addHandler(handler)
```

Custom patterns are supported through `SecretPattern`. Redaction reduces
accidental exposure; it is not a substitute for least-privilege credentials or
reviewing configured destinations.

## Report a vulnerability privately

Do not open a public issue or pull request for a suspected vulnerability.

1. Use [GitHub private vulnerability reporting](https://github.com/yzm1/heldtospec/security/advisories/new)
   when it is available.
2. Otherwise, email
   [yalizakmalkin@gmail.com](mailto:yalizakmalkin@gmail.com?subject=%5BHeldToSpec%20security%5D)
   with a subject beginning `[HeldToSpec security]`.

Include the impact, reproduction steps, affected versions or commits, and any
suggested mitigation. Use synthetic data and credentials. The project aims to
acknowledge a report within seven days and will coordinate disclosure with the
reporter.

See the repository [security policy](https://github.com/yzm1/heldtospec/blob/main/SECURITY.md)
for supported versions and the complete reporting policy. Maintainers use the
[incident-response procedure](INCIDENT_RESPONSE.md) to assess, contain, fix,
and disclose confirmed vulnerabilities.

## Repository and release controls

CI scans the complete reachable Git history with Gitleaks. Release workflows
also run the project's security and artifact checks. If a real secret reaches
Git history, revoke it immediately; deleting or rewriting a file does not
invalidate a credential that has already escaped.
