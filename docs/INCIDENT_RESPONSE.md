# Incident response

[`SECURITY.md`](https://github.com/yzm1/heldtospec/blob/main/SECURITY.md) tells a
reporter how to reach the maintainer. This page is the other half: what
happens after the report arrives. It is written for whoever is holding the
incident, which today is one person.

## The constraint this plan is built around

HeldToSpec has a single maintainer. There is no rotation, no second pair of eyes
on a fix by default, and no guaranteed response outside that person's
availability. Every step below is sized to be executable by one person under
pressure, because a plan that assumes a team is a plan that gets abandoned at
the moment it is needed.

Two consequences are stated rather than hidden:

- **The 7-day acknowledgement in `SECURITY.md` is a target, not an SLA.** It
  is achievable because GitHub's private vulnerability reporting emails the
  maintainer directly. It is not backed by a second responder.
- **Separation of duties does not exist.** The person who writes a security
  fix is the person who reviews and releases it. The compensating control is
  that the fix goes through exactly the same gates as any other change, and
  those gates are automated rather than discretionary.

If the project gains maintainers, the first thing this document should grow
is a named second responder.

## Severity

Severity decides urgency and disclosure, so it is settled before any fix is
written. These bands are HeldToSpec-specific; a CVSS score, where one applies, is
recorded in the advisory rather than used to pick the band.

| Severity | What it looks like here | Response |
|---|---|---|
| **Critical** | A published artifact on PyPI does not match what this repository built; a default-configuration run exfiltrates data or credentials; arbitrary code executes from something documented as inert (a data file, a threshold expression). | Begin immediately. Yank or unpublish before fixing if artifacts are implicated. |
| **High** | Secrets reach logs, `--show-resolved`, plan output, an exception message, or an output plugin in a run that has *not* passed `--no-redact-secrets`. A dependency vulnerability reachable through HeldToSpec's own use of it. | Fix and release within days. |
| **Medium** | A redaction gap in one output format or one code path. A denial of service reachable from a config the operator already controls. | Fix in the next release. |
| **Low** | Hardening with no demonstrated path to impact. A weakness requiring the attacker to already control the config, environment, or an installed package — the **out of scope** cases in `SECURITY.md`. | Handle as an ordinary issue, publicly. |

The out-of-scope boundary is doing real work here. A config that imports a
module, fetches a URL, or writes a file is documented behaviour, not an
incident; treating those as vulnerabilities would bury the reports that
matter.

## Response

### 1. Acknowledge, before triage

Reply to the reporter that the report arrived and is being looked at. Do this
before understanding the issue. Silence is what makes reporters disclose
publicly.

### 2. Contain, before fixing

Containment is only sometimes relevant, and skipping it when it *is* relevant
is the expensive mistake:

- **A credential is exposed.** Revoke it first. A secret in Git history stays
  recoverable after the file is changed or deleted, so rotation comes before
  any thought of rewriting history.
- **A published artifact is implicated.** Yank the release on PyPI. A yanked
  version still installs when pinned exactly, which is the point: it stops new
  resolutions without breaking a pinned build mid-incident.
- **Repository or index credentials may be compromised.** Rotate them, and
  check the trusted-publisher records for both indexes.

### 3. Reproduce, and pin the boundary

Write a failing test before writing a fix. It belongs in the suite
permanently, and until it exists the boundary of the problem is a belief
rather than a fact.

Establish and record:

- the earliest affected commit or release, and whether any tagged release is
  affected;
- what an operator must be doing for it to bite — a flag, an output type, a
  source protocol;
- whether it is observable after the fact, so the advisory can tell people
  what to look for in their own logs.

### 4. Fix

The fix takes the same route as any other change: a branch, the complete gate
in the [contributor guide](https://github.com/yzm1/heldtospec/blob/main/CONTRIBUTING.md), and CI. Under time pressure the
temptation is to skip the gate; do not. The gate is the only review a
single-maintainer fix receives.

Keep the commit narrow. A security fix mixed with refactoring cannot be
audited by anyone reading the advisory, and cannot be backported cleanly.

### 5. Release

Follow [`RELEASING.md`](RELEASING.md) unchanged. Its central rule matters
most here: a release is built once, verified as an installed artifact, and
never rebuilt between verification and publication. An incident is exactly
when someone is tempted to rebuild "just to be sure", and a rebuilt candidate
is an unverified one.

### 6. Disclose

Publish a GitHub Security Advisory. It should carry the affected versions,
the fixed version, the impact in terms an operator can act on, and — where it
exists — what they can look for in their own logs to tell whether they were
affected.

Credit the reporter unless they decline. Coordinate timing with them, as
`SECURITY.md` promises. Omit exploit detail that adds nothing to a reader
deciding whether to upgrade.

Where the advisory should have a CVE, request one through GitHub rather than
separately.

### 7. Review, once it is over

Within a week of the fix shipping, write down:

- how it was found, and why the existing gates did not find it;
- what would have caught it — a test, a lint rule, a scanner, a guard;
- whether that thing is now in the repository, or an issue exists for it.

The output is a change to the repository, not a document. "Be more careful"
is not an outcome.

## Playbooks

### A dependency vulnerability

`pip-audit` runs in CI and Dependabot opens the update. If the advisory is
public before the update lands, decide whether HeldToSpec's own use of the
dependency is a reachable path — the answer is often no, and saying so is
more useful than an emergency release. Record that reasoning in the issue, so
the next person to see the scanner alert does not repeat the analysis.

### A secret committed to the repository

Gitleaks scans the complete reachable history in CI, not just the checkout.
When it fires:

1. Revoke the credential. Do this first and do it even if the secret looks
   synthetic; a fixture that turns out to be real is a worse outcome than a
   rotated key that did not need rotating.
2. Determine whether it was ever pushed publicly. If it was, treat it as
   compromised regardless of how quickly it was removed.
3. Only then consider history rewriting, understanding it invalidates every
   fork and clone and does not un-publish anything already fetched.

Committed exceptions in `.gitleaksignore` are exact fingerprints for reviewed
synthetic fixtures. Never widen one to a path or a rule to silence an alert
during an incident — that is how the next real secret goes unnoticed.

An entry naming a file that no longer exists is not stale, and removing it
breaks the scan. The fingerprint is anchored to the commit that introduced
the finding, and history is what CI scans — the same property that makes a
committed secret recoverable after deletion, and the reason step 2 above is
"revoke" rather than "remove the file".

### A compromised or unexpected release artifact

The release workflow builds two normalized copies and compares them
byte-for-byte, so a mismatch fails the release rather than shipping. If a
published artifact is nonetheless suspect:

1. Yank it.
2. Compare the published artifact against a local build from the tag.
3. Rotate index credentials and re-check trusted-publisher configuration.
4. Publish an advisory even if the artifact turns out to be sound. "We
   checked and it was fine" is information users need; silence is not.

## What this plan does not cover

HeldToSpec is a library and a CLI. It has no hosted service, no user accounts, no
database, and holds no user data — so there is nothing here about customer
notification obligations, service restoration, or breach-notification
deadlines. If any of that changes, this document is wrong and needs rewriting
rather than extending.
