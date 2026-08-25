"""Every package imported by the base CLI must be a runtime dependency."""

from pathlib import Path

from packaging.requirements import Requirement

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_builtin_generator_dependency_is_in_wheel_metadata():
    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        dependencies = tomllib.load(stream)["project"]["dependencies"]

    requirements = {Requirement(item).name.lower() for item in dependencies}
    assert "numpy" in requirements
