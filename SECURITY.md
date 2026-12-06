# Security policy

## Supported versions

HeldToSpec is pre-1.0. Security fixes target `main` and the latest published
minor release line.

| Version | Supported |
| ------- | --------- |
| 0.4.x   | Yes       |
| < 0.4   | Never published |

When a newer minor line ships, fixes to older lines are at the maintainer's
discretion.

If you need a fix for an older release, include that context in a private report
so the maintainers can evaluate it.

## What HeldToSpec trusts

A HeldToSpec configuration is **executable input**, not inert data. Anyone who can
supply the config you run can, by design:

- **Import arbitrary installed modules.** `metric_packages:` names Python
  packages to load, and any installed distribution exposing a `heldtospec.hooks`,
  `heldtospec.ingest`, `heldtospec.loaders`, `heldtospec.metrics`, `heldtospec.outputs` or
  `heldtospec.scopes` entry point is discovered and imported. Importing runs that
  package's top-level code.
- **Read any path the process can read**, and fetch `http(s)://`, `s3://` and
  other fsspec URLs named as sources.
- **Write to any path the process can write**, and send results to the
  configured outputs, including webhooks, Slack, Teams, email and S3.
- **Expand environment variables** through `${VAR}` substitution, so a config
  decides which of the process's environment reaches a connection string.

Treat a config the way you would treat a script: run configs you trust, from
sources you trust, and review one from a pull request before running it in CI.
Checks written in `expr_check` and `row_filter` are parsed by Polars' SQL
expression parser rather than evaluated as Python, so they are not a route to
arbitrary execution on their own - but everything above already is.

### In scope

Reports are most useful when they show HeldToSpec doing something its own
documentation says it will not:

- secrets reaching logs, `--show-resolved`, plan output, an exception message
  or an output plugin, in a run that has not passed `--no-redact-secrets`;
- a sandbox or path restriction that a config can step outside of;
- a dependency vulnerability reachable through HeldToSpec's own use of it;
- a supply-chain weakness in the released artifacts or the workflows that
  build them.

### Out of scope

- A config causing an import, a network fetch or a file write, as described
  above. That is the documented behaviour of the plugin and source system.
- Anything requiring an attacker to already control the config, the
  environment, or an installed package.

## Reporting a vulnerability

If you believe you have found a security vulnerability in HeldToSpec:

1. **Do not** open a public GitHub issue or pull request.
2. Use [GitHub's private vulnerability reporting form](https://github.com/yzm1/heldtospec/security/advisories/new)
   when available.
3. If that form is unavailable, email
   [yalizakmalkin@gmail.com](mailto:yalizakmalkin@gmail.com?subject=%5BHeldToSpec%20security%5D)
   with a subject beginning `[HeldToSpec security]`.

Your report should include:

- A clear description of the issue and impact
- Steps to reproduce (proof-of-concept if possible)
- Affected versions/commits (if known)
- Any suggested mitigation

Do not send real credentials, personal data, or other third-party secrets. Use
minimal synthetic data and describe how the maintainers can reproduce the
problem safely.

We aim to acknowledge reports within **7 days** and provide a remediation plan
as soon as practical. If you receive no acknowledgement within that period,
please resend the email with `FOLLOW-UP` in the subject.

## What happens after a report

[`docs/INCIDENT_RESPONSE.md`](docs/INCIDENT_RESPONSE.md) documents the
maintainer side: how severity is decided, when containment comes before a fix,
and how the fix is released and disclosed. It is written for a single
maintainer and says so, including what that means for the acknowledgement
target above.

## Coordinated disclosure

The maintainers will work with reporters to validate the issue, prepare and
release a fix, and agree on disclosure timing. When appropriate, the project
will publish an advisory and release notes describing the impact and resolution
without exposing unnecessary exploit details.

Thank you for helping keep HeldToSpec and its users safe.

## Supply chain

How the published packages are built, and what you can verify yourself:

- **Trusted publishing.** PyPI uploads use GitHub's OpenID Connect identity
  from `.github/workflows/release.yml`; no long-lived package-index token
  exists.
- **Reproducible builds.** Every release is built twice and the two builds are
  compared byte for byte before anything is published.
- **Provenance and SBOM.** Release files have GitHub build-provenance
  attestations, and the wheel has an attested CycloneDX software bill of
  materials, also attached to the GitHub release with SHA-256 checksums.
  Check a download with `gh attestation verify <file> --repo yzm1/heldtospec`.
- **Pinned automation.** Every GitHub Action is pinned to a full commit SHA,
  and each workflow job requests only the permissions it uses.
- **Continuous checks.** CI runs Bandit over the source, `pip-audit` over the
  dependency set on every supported Python version, and CodeQL code scanning.

## Repository secret scanning

Continuous integration scans the complete reachable Git history with Gitleaks,
not only the current checkout. The committed exceptions are limited to exact
fingerprints for reviewed synthetic fixtures. Git history retains a secret even
after you change or delete its file; if a real secret ever enters a commit,
revoke it immediately before considering any history rewrite.
