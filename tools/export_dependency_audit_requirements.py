#!/usr/bin/env python3
"""Export auditable third-party requirement graphs for every shipped project."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

DEVELOPMENT_ONLY_EXTRAS = frozenset({"dev", "docs"})


class DependencyGraphError(ValueError):
    """A local project graph cannot be represented safely for auditing."""


def load_projects(repo_root: Path) -> dict[str, dict[str, Any]]:
    """Load root and satellite project metadata, keyed by canonical name."""
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover - Python 3.10 compatibility
        import tomli as tomllib

    manifests = [repo_root / "pyproject.toml"]
    manifests.extend(sorted((repo_root / "packages").glob("*/pyproject.toml")))
    projects: dict[str, dict[str, Any]] = {}
    for manifest in manifests:
        with manifest.open("rb") as stream:
            metadata = tomllib.load(stream)["project"]
        name = canonicalize_name(metadata["name"])
        if name in projects:
            raise DependencyGraphError(f"duplicate local project name: {name}")
        projects[name] = {
            "name": metadata["name"],
            "version": metadata["version"],
            "path": str(manifest.parent.relative_to(repo_root)) or ".",
            "dependencies": metadata.get("dependencies", []),
            "extras": metadata.get("optional-dependencies", {}),
        }
    if not projects:
        raise DependencyGraphError("no projects discovered")
    return projects


def _external_requirements(
    project_name: str,
    extras: tuple[str, ...],
    projects: dict[str, dict[str, Any]],
) -> tuple[str, ...]:
    """Expand local requirements and return only third-party requirements."""
    external: set[str] = set()
    expanded: set[tuple[str, str]] = set()

    def expand_group(name: str, group: str) -> None:
        node = (name, group)
        if node in expanded:
            return
        expanded.add(node)
        project = projects[name]
        if group == "base":
            raw_requirements = project["dependencies"]
        else:
            try:
                raw_requirements = project["extras"][group]
            except KeyError as error:
                raise DependencyGraphError(
                    f"{project['name']} references unknown local extra {group!r}"
                ) from error

        for raw in raw_requirements:
            requirement = Requirement(raw)
            dependency_name = canonicalize_name(requirement.name)
            if dependency_name not in projects:
                external.add(str(requirement))
                continue
            if requirement.marker is not None:
                raise DependencyGraphError(
                    f"conditional local requirement cannot be expanded safely: {raw}"
                )
            local = projects[dependency_name]
            if requirement.url is not None:
                raise DependencyGraphError(
                    f"local project must not use a direct URL requirement: {raw}"
                )
            if (
                requirement.specifier
                and Version(local["version"]) not in requirement.specifier
            ):
                raise DependencyGraphError(
                    f"local {local['name']} {local['version']} does not satisfy {raw}"
                )
            expand_group(dependency_name, "base")
            for extra in sorted(requirement.extras):
                expand_group(dependency_name, extra)

    expand_group(project_name, "base")
    for extra in extras:
        expand_group(project_name, extra)
    return tuple(sorted(external, key=str.casefold))


def build_graphs(
    projects: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Build base and aggregate-runtime graphs for all local projects."""
    graphs: dict[str, dict[str, Any]] = {}
    for name, project in sorted(projects.items()):
        extras = set(project["extras"])
        runtime_extras = extras - DEVELOPMENT_ONLY_EXTRAS - {"all"}
        scopes = ("base",)
        if runtime_extras:
            if "all" not in extras:
                raise DependencyGraphError(
                    f"{project['name']} has runtime extras but no aggregate 'all' extra"
                )
            aggregate = set(_external_requirements(name, ("all",), projects))
            individually = {
                requirement
                for extra in runtime_extras
                for requirement in _external_requirements(name, (extra,), projects)
            }
            missing = sorted(individually - aggregate, key=str.casefold)
            if missing:
                raise DependencyGraphError(
                    f"{project['name']}[all] omits runtime requirements: {missing}"
                )
            scopes = ("base", "all")

        for scope in scopes:
            graph_name = f"{name}--{scope}"
            graphs[graph_name] = {
                "project": project["name"],
                "path": project["path"],
                "scope": scope,
                "requirements": list(
                    _external_requirements(
                        name,
                        () if scope == "base" else ("all",),
                        projects,
                    )
                ),
            }
    return graphs


def export_graphs(repo_root: Path, output_dir: Path) -> dict[str, dict[str, Any]]:
    """Write deterministic requirement files and their provenance manifest."""
    projects = load_projects(repo_root)
    graphs = build_graphs(projects)
    output_dir.mkdir(parents=True, exist_ok=False)
    for name, graph in graphs.items():
        requirements = graph["requirements"]
        if not requirements:
            raise DependencyGraphError(f"{name} has no third-party requirements")
        (output_dir / f"{name}.txt").write_text(
            "".join(f"{requirement}\n" for requirement in requirements),
            encoding="utf-8",
        )
    manifest = {
        "schema_version": 1,
        "development_only_extras": sorted(DEVELOPMENT_ONLY_EXTRAS),
        "graphs": graphs,
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return graphs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        graphs = export_graphs(args.repo_root.resolve(), args.output_dir)
    except (DependencyGraphError, KeyError, OSError, ValueError) as error:
        parser.exit(2, f"dependency graph export failed: {error}\n")
    print(f"exported {len(graphs)} dependency graphs to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
