# Maintenance and support policy

HeldToSpec is pre-1.0 software under active development. There is no committed
release date or fixed release cadence.

## Supported environments

- Python 3.10 through 3.14 is the current supported interpreter range.
- Linux is the primary CI platform and runs on every pull request and push to
  `main`.
- Windows and macOS test the oldest and newest supported Python versions on
  manual dispatch and automatically when the repository is public.
- Optional connectors and outputs require their documented extras and may also
  depend on platform-specific system libraries or external services.

The package metadata, CI matrix, and this page must change together when the
support window changes.

## Version support

Before the first tagged release, only the latest commit on `main` is supported.
After releases begin, fixes target `main` and the latest published minor line;
backports to older minors are discretionary. The
[security policy](https://github.com/yzm1/heldtospec/blob/main/SECURITY.md) defines
how to report vulnerabilities and how supported security versions are handled.

## Compatibility and deprecation

HeldToSpec follows Semantic Versioning, with these pre-1.0 expectations:

- patch releases should remain backward-compatible within a minor line;
- a minor release may make a documented breaking change;
- when practical, a replacement is documented for at least one minor release
  before an old interface is removed; and
- urgent security or correctness fixes may require a faster change, explained
  in the changelog and migration notes.

The public Python imports, CLI, configuration schema, plugin contracts, and
serialized result envelope are explicit compatibility surfaces. See
[API Versioning](API_VERSIONING.md) for their detailed rules.

## Dependencies and end of life

Runtime dependencies are bounded where upstream major versions may introduce
breaking behavior and are audited in CI. Automated dependency updates still
require the normal test, compatibility, packaging, and benchmark gates.

If the project can no longer be maintained responsibly, the repository will be
archived with a prominent notice instead of silently implying active support.
The project currently has one maintainer; continuity expectations are recorded
in the [governance policy](https://github.com/yzm1/heldtospec/blob/main/GOVERNANCE.md).
