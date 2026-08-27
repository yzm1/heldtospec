# Security Policy

## Supported versions

Quivra is pre-1.0 and currently under active development. Before the first
tagged release, only the latest commit on `main` is supported. After releases
begin, security fixes will target `main` and the latest published minor release.
Older minor releases are supported only at the maintainers' discretion.

If you need a fix for an older release, include that context in a private report
so the maintainers can evaluate it.

## Reporting a vulnerability

If you believe you have found a security vulnerability in Quivra:

1. **Do not** open a public GitHub issue or pull request.
2. Use [GitHub's private vulnerability reporting form](https://github.com/yzm1/quivra/security/advisories/new)
   when available.
3. If that form is unavailable, email
   [yalizakmalkin@gmail.com](mailto:yalizakmalkin@gmail.com?subject=%5BQuivra%20security%5D)
   with a subject beginning `[Quivra security]`.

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

## Coordinated disclosure

The maintainers will work with reporters to validate the issue, prepare and
release a fix, and agree on disclosure timing. When appropriate, the project
will publish an advisory and release notes describing the impact and resolution
without exposing unnecessary exploit details.

Thank you for helping keep Quivra and its users safe.

## Repository secret scanning

Continuous integration scans the complete reachable Git history with Gitleaks,
not only the current checkout. The committed exceptions are limited to exact
fingerprints for reviewed synthetic fixtures. A secret remains recoverable from
Git history even after its file is changed or deleted; if a real secret is ever
committed, revoke it immediately before considering any history rewrite.
