"""Dependency-audit inputs must cover local projects without auditing them as PyPI."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "tools" / "export_dependency_audit_requirements.py"
SPEC = importlib.util.spec_from_file_location(
    "export_dependency_audit_requirements", SCRIPT
)
assert SPEC is not None and SPEC.loader is not None
EXPORTER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = EXPORTER
SPEC.loader.exec_module(EXPORTER)


def _requirement_names(requirements):
    return {canonicalize_name(Requirement(item).name) for item in requirements}


def test_repository_graphs_cover_every_distribution_and_runtime_extra():
    projects = EXPORTER.load_projects(REPO_ROOT)
    graphs = EXPORTER.build_graphs(projects)

    assert set(graphs) == {
        "heldtospec--base",
        "heldtospec--all",
        "heldtospec-llm--base",
        "heldtospec-llm--all",
        "heldtospec-ml--base",
        "heldtospec-stats--base",
    }
    local_names = set(projects)
    for graph in graphs.values():
        assert _requirement_names(graph["requirements"]).isdisjoint(local_names)

    assert "scikit-learn" in _requirement_names(
        graphs["heldtospec-ml--base"]["requirements"]
    )
    assert "scipy" in _requirement_names(
        graphs["heldtospec-stats--base"]["requirements"]
    )
    assert {
        "connectorx",
        "deltalake",
        "pyiceberg",
        "s3fs",
    } <= _requirement_names(graphs["heldtospec--all"]["requirements"])
    assert {
        "openai",
        "sentence-transformers",
        "tiktoken",
    } <= _requirement_names(graphs["heldtospec-llm--all"]["requirements"])


def test_runtime_extras_require_an_audited_aggregate():
    projects = {
        "demo": {
            "name": "demo",
            "version": "1.0.0",
            "path": ".",
            "dependencies": ["base-dependency>=1"],
            "extras": {"feature": ["feature-dependency>=1"]},
        }
    }

    with pytest.raises(
        EXPORTER.DependencyGraphError,
        match="runtime extras but no aggregate 'all' extra",
    ):
        EXPORTER.build_graphs(projects)


def test_export_writes_deterministic_requirements_and_manifest(tmp_path):
    output = tmp_path / "audit-inputs"
    graphs = EXPORTER.export_graphs(REPO_ROOT, output)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["schema_version"] == 1
    assert manifest["graphs"] == graphs
    assert sorted(path.stem for path in output.glob("*.txt")) == sorted(graphs)
    for name, graph in graphs.items():
        assert (output / f"{name}.txt").read_text(encoding="utf-8").splitlines() == (
            graph["requirements"]
        )
