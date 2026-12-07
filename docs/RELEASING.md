# Releasing HeldToSpec

A release is built once, verified as an installed artifact, and published only
after the exact candidate has passed the repository gates. Never rebuild a
candidate between verification and publication.

## Maintainer prerequisites

Before the first public release, configure GitHub protected environments named
`testpypi` and `pypi`, add trusted-publisher records for this repository on the
matching package indexes, and require approval for the `pypi` environment.
Neither workflow uses a long-lived package-index token.

## Keep the release checkout in sync

Fetch `origin` before starting and update local `main` with
`git pull --ff-only`. If the checkout has unrelated edits, prepare the release
in a separate worktree. Push completed commits to the private remote as work
progresses. After each push, use `git rev-parse HEAD` and
`git ls-remote origin refs/heads/<branch>` to confirm the branch points to the
same commit in both places. Resolve divergence before tagging.

## Prepare the candidate

1. Work from `main` and finish the `Unreleased` changelog entries.
2. Set the same version in `pyproject.toml`, the changelog release heading, and
   the eventual `v<version>` tag.
3. Regenerate intentional Boundver changes with Boundver 0.19.0. The version
   bump alone moves the gated `compat` facet of `heldtospec` and
   `json-schemas`, so every release needs this step:

   ```bash
   python -m boundver validate-config
   python -m boundver generate --source working-tree
   python -m boundver verify --source working-tree --transitive
   ```

4. Run the complete local gate in `CONTRIBUTING.md` and commit every release
   input. From the clean checkout, run:

   ```bash
   python tools/verify_release_readiness.py --candidate
   ```

5. Push the candidate commit and wait for every required CI job to pass.
6. Confirm the release scope and check the current dependency audit. Review
   shipped examples as well as core runtime dependencies. Resolve any alerts
   that apply to the candidate or record their disposition before publishing.
7. Confirm the GitHub repository supports artifact attestations and the package
   index publishers name this repository, `release.yml`, and their matching
   environments. This workflow publishes the core distribution. The extension
   distributions need their own publication decision and workflows.

## Rehearse and publish

Run the `Release candidate` workflow from the candidate commit with
`publish_target=none` for a build-only rehearsal, or use `testpypi` to
rehearse publication. The workflow compares two normalized builds
byte-for-byte, installs the wheel, verifies the CLI and schema contracts, and
generates checksums and a runtime SBOM. GitHub skips provenance only for a
build-only rehearsal on a private repository. Publishing runs require
attestations.

After the rehearsal passes, create and push the immutable `v<version>` tag
for the verified commit. Dispatch the workflow from that tag with
`publish_target=pypi`. This run builds the release artifacts, checks that
TestPyPI serves both distributions byte-for-byte, and smoke-tests the wheel
from TestPyPI before requesting production approval. Both publishing jobs
consume the same workflow artifact. The protected `pypi` environment is the
final approval boundary.

If TestPyPI already has the version, the byte comparison verifies the existing
files. If they differ, investigate and use a fresh candidate version. If a run
fails after uploading to PyPI, inspect the index and compare hashes before
retrying or preparing a patch release.

After publication, verify the index version, install from PyPI into a new
environment, run `heldtospec --version` and `heldtospec doctor`, and create GitHub
release notes linked to the verified tag and checksums. Never move or replace a
published tag; prepare a new patch release instead.

## First public release checks

Use this list with the build and CI links for the exact release commit.

- **Public access.** Review the tracked tree and repository history before
  changing visibility. Check managed settings, including the repository
  description, topics, issue templates, and private vulnerability reporting.
  Enable Pages from the root of `gh-pages`. Open the docs homepage and the
  Getting Started guide without a GitHub session before setting the About
  website or publishing the package.
- **First use.** From a new directory and virtual environment, install the
  index wheel and follow the README example. Make a row fail the check and
  confirm the documented nonzero exit and diagnostic. Use Getting Started
  and the CLI reference to resolve the failure.
- **Scope and support.** Check the advertised Python versions, optional extras,
  current limitations, reporting links, and security and maintenance policies.
  The first package contains the core CLI and library. The three extension
  distributions remain available from source.
- **Evidence.** Retain the build run, distribution artifact ID, SHA-256
  checksums, SBOM, and index verification logs. Attach the final checksums
  and SBOM to the GitHub release after publication.

Register pending publishers separately on TestPyPI and PyPI for the
`heldtospec` project. Use owner `yzm1`, repository `heldtospec`, workflow
`release.yml`, and the matching `testpypi` or `pypi` environment. Configure
the production environment with a required reviewer and a **Tag** rule of
`v*` or the exact release tag. Production preflight checks these settings
and requires successful Windows and macOS endpoint jobs for the release SHA.
Confirm these settings again if the repository moves.

For recovery, rerun only failed jobs in the original workflow while the
build artifact is retained. Each index job receives the artifact ID from the
verified build. Preflight accepts a missing release or previously uploaded
files whose hashes match. It fails on conflicting files. The verification
jobs wait for both files, compare their downloaded bytes, and install the
verified wheel. If the original artifact is unavailable, investigate the
index state before choosing a new version.
