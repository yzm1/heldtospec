# Releasing HeldToSpec

A release is built once, verified as an installed artifact, and published only
after the exact candidate has passed the repository gates. Never rebuild a
candidate between verification and publication.

## Maintainer prerequisites

Before the first public release, configure GitHub protected environments named
`testpypi` and `pypi`, add trusted-publisher records for this repository on the
matching package indexes, and require approval for the `pypi` environment.
Neither workflow uses a long-lived package-index token.

## Prepare the candidate

1. Work from `main` and finish the `Unreleased` changelog entries.
2. Set the same version in `pyproject.toml`, the changelog release heading, and
   the eventual `v<version>` tag.
3. Regenerate intentional Boundver changes with Boundver 0.14.0:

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

## Rehearse and publish

Run the `Release candidate` workflow manually with `publish_target=testpypi`.
It builds two normalized copies, compares them byte-for-byte, checks package
metadata, installs the exact wheel in a clean environment, verifies the CLI and
schema contracts, creates checksums and a runtime-only SBOM, and attests the
candidate before uploading those same files to TestPyPI.

Install that TestPyPI candidate in a clean environment and exercise the public
imports and CLI. If it passes, create and push the immutable `v<version>` tag.
Run the workflow from that tag with `publish_target=pypi`; the protected `pypi`
environment is the final human approval boundary.

After publication, verify the index version, install from PyPI into a new
environment, run `heldtospec --version` and `heldtospec doctor`, and create GitHub
release notes linked to the verified tag and checksums. Never move or replace a
published tag; prepare a new patch release instead.
