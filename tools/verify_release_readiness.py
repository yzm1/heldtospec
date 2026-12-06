"""Fail-closed static checks for a HeldToSpec release candidate checkout."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

_VERSION = re.compile(r'^version\s*=\s*["\']([^"\']+)["\']\s*$', re.MULTILINE)
_EXACT_REQUIREMENT = re.compile(r"^[A-Za-z0-9_.-]+(?:\[[^]]+\])?==[^=\s]+$")
_FORBIDDEN_PARTS = {
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tmp",
    "build",
    "dist",
}
_INTERNAL_DOC_PREFIXES = ("docs/archive/", "docs/plans/", "plans/")
_INTERNAL_DOCS = {"docs/AUDIT_BY_FILE.md", "docs/README_DOCS.md"}


def _git(root: Path, *args: str) -> list[str]:
    completed = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}")
    return completed.stdout.splitlines()


def _project_version(root: Path) -> str:
    manifest = (root / "pyproject.toml").read_text(encoding="utf-8")
    project_section = manifest.split("[project]", 1)[-1].split("\n[", 1)[0]
    match = _VERSION.search(project_section)
    if match is None:
        raise ValueError("pyproject.toml [project] has no literal version")
    return match.group(1)


def _identity_failures(
    root: Path, tag: str | None, *, candidate: bool = False
) -> list[str]:
    version = _project_version(root)
    failures: list[str] = []
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    if f"## [{version}]" not in changelog:
        failures.append(f"CHANGELOG.md has no release section for {version}")
    if tag and tag != f"v{version}":
        failures.append(f"tag {tag!r} does not match project version v{version}")
    if candidate:
        unreleased = changelog.split("## [Unreleased]", 1)[-1].split("\n## [", 1)[0]
        entries = [
            line
            for line in unreleased.splitlines()
            if line.strip() and not line.startswith("### ")
        ]
        if entries:
            dated = re.search(
                rf"^## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}",
                changelog,
                re.MULTILINE,
            )
            if dated:
                # Promoting into a dated section would file the pending work
                # under a release that already closed, and describes something
                # else. The version is what is stale here, not the changelog.
                failures.append(
                    f"CHANGELOG.md still has Unreleased entries and {version} "
                    "is already a dated release section; bump [project].version "
                    "and give the new version its own section"
                )
            else:
                failures.append(
                    "CHANGELOG.md still has Unreleased entries; move them into "
                    f"the {version} release section"
                )
    return failures


def _boundary_failures(root: Path) -> list[str]:
    failures: list[str] = []
    config = json.loads((root / "boundary.config.json").read_text(encoding="utf-8"))
    lock = json.loads((root / "boundary.lock.json").read_text(encoding="utf-8"))
    schema = str(config.get("$schema", ""))
    if "/v0.14.1/" not in schema:
        failures.append("boundary.config.json schema is not pinned to Boundver v0.14.1")
    if lock.get("schema") != "boundary-lock/v3":
        failures.append("boundary.lock.json is not a v3 lock")
    if lock.get("config_contract") != "boundver-semantic-config/v2":
        failures.append("boundary.lock.json lacks the semantic-config v2 contract")
    return failures


def _profile_failures(root: Path) -> list[str]:
    failures: list[str] = []
    for relative in (
        "requirements/quality-tools.txt",
        "requirements/ci-tools.txt",
        "requirements/release-tools.txt",
    ):
        path = root / relative
        for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if (
                line
                and not line.startswith("#")
                and not _EXACT_REQUIREMENT.fullmatch(line)
            ):
                failures.append(
                    f"{relative}:{number} is not an exact requirement: {line}"
                )
    return failures


def _hygiene_failures(root: Path) -> list[str]:
    tracked = _git(root, "ls-files")
    failures: list[str] = []
    folded: dict[str, str] = {}
    for raw in tracked:
        path = Path(raw)
        lowered = raw.casefold()
        if lowered in folded and folded[lowered] != raw:
            failures.append(
                f"case-colliding tracked paths: {folded[lowered]} and {raw}"
            )
        folded[lowered] = raw
        if (
            _FORBIDDEN_PARTS.intersection(path.parts)
            or path.suffix in {".pyc", ".pyo"}
            or any(part.endswith(".egg-info") for part in path.parts)
        ):
            failures.append(f"generated artifact is tracked: {raw}")
        if raw in _INTERNAL_DOCS or raw.startswith(_INTERNAL_DOC_PREFIXES):
            failures.append(f"maintainer-only document is tracked: {raw}")
    return failures


def verify(
    root: Path, *, tag: str | None, allow_dirty: bool, candidate: bool = False
) -> list[str]:
    failures: list[str] = []
    required = (
        "CHANGELOG.md",
        "LICENSE",
        "README.md",
        "SECURITY.md",
        "boundary.config.json",
        "boundary.lock.json",
        "benchmarks/benchmark_baseline.json",
        "docs/RELEASING.md",
    )
    failures.extend(
        f"required release input is missing: {relative}"
        for relative in required
        if not (root / relative).is_file()
    )
    if failures:
        return failures

    failures.extend(_identity_failures(root, tag, candidate=candidate))
    failures.extend(_boundary_failures(root))
    failures.extend(_profile_failures(root))
    failures.extend(_hygiene_failures(root))
    if not allow_dirty:
        dirty = _git(root, "status", "--porcelain=v1", "--untracked-files=all")
        if dirty:
            failures.append("release checkout is dirty")
    return failures


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Release tag, which must equal v<version>")
    parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="Skip only the clean-checkout assertion for local development",
    )
    parser.add_argument(
        "--candidate",
        action="store_true",
        help="Also require Unreleased changelog entries to be promoted",
    )
    return parser


def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv[1:])
    root = Path(__file__).resolve().parent.parent
    tag = args.tag
    if tag is None and os.environ.get("GITHUB_REF_TYPE") == "tag":
        tag = os.environ.get("GITHUB_REF_NAME")
    try:
        failures = verify(
            root,
            tag=tag,
            allow_dirty=args.allow_dirty,
            candidate=args.candidate,
        )
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as error:
        failures = [str(error)]
    if failures:
        print("Release readiness failed:", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        return 1
    print("Release readiness checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
