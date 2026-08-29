"""
Test package distribution includes required files.

Tests verify that LICENSE, NOTICE, and other important files are properly
included in both wheel (.whl) and source distribution (.tar.gz) packages.
"""

import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib

from packaging.requirements import Requirement


def test_license_and_notice_in_wheel():
    """Verify LICENSE and NOTICE files are included in wheel distribution."""
    # Build wheel
    result = subprocess.run(
        ["python", "-m", "build", "--wheel"],
        cwd=Path(__file__).parent.parent.parent,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Build failed: {result.stderr}"

    # Find the wheel file
    dist_dir = Path(__file__).parent.parent.parent / "dist"
    wheels = list(dist_dir.glob("lydite-*.whl"))
    assert len(wheels) > 0, "No wheel file found in dist/"

    wheel_path = wheels[0]

    # Check wheel contents
    with zipfile.ZipFile(wheel_path) as zf:
        names = zf.namelist()

        # Check for LICENSE and NOTICE in dist-info/licenses/
        license_files = [n for n in names if n.endswith("/licenses/LICENSE")]
        notice_files = [n for n in names if n.endswith("/licenses/NOTICE")]

        assert len(license_files) == 1, f"LICENSE not found in wheel. Files: {names}"
        assert len(notice_files) == 1, f"NOTICE not found in wheel. Files: {names}"


def test_documentation_files_in_sdist():
    """Verify all documentation files are included in source distribution."""
    # Build sdist
    result = subprocess.run(
        ["python", "-m", "build", "--sdist"],
        cwd=Path(__file__).parent.parent.parent,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Build failed: {result.stderr}"

    # Find the source distribution
    dist_dir = Path(__file__).parent.parent.parent / "dist"
    sdists = list(dist_dir.glob("lydite-*.tar.gz"))
    assert len(sdists) > 0, "No source distribution found in dist/"

    sdist_path = sdists[0]

    # Expected files in root of sdist
    expected_files = [
        "LICENSE",
        "NOTICE",
        "README.md",
        "CHANGELOG.md",
        "CODE_OF_CONDUCT.md",
        "CONTRIBUTING.md",
        "GOVERNANCE.md",
        "SECURITY.md",
        "SUPPORT.md",
        "CITATION.cff",
    ]

    # Check sdist contents
    with tarfile.open(sdist_path, "r:gz") as tf:
        names = tf.getnames()
        # Extract just the filenames (remove lydite-x.y.z/ prefix)
        files_in_root = [
            name.split("/", 1)[1]
            for name in names
            if "/" in name and len(name.split("/")) == 2
        ]

        for expected in expected_files:
            assert expected in files_in_root, (
                f"{expected} not found in sdist. Root files: {sorted(files_in_root)}"
            )


def test_python_caches_are_excluded_from_sdist():
    """Release artifacts must not ship local bytecode or cache directories."""
    dist_dir = Path(__file__).parent.parent.parent / "dist"
    sdists = list(dist_dir.glob("lydite-*.tar.gz"))
    assert sdists, "No source distribution found"

    # The documentation test immediately above creates a fresh archive. Using
    # mtime also makes this robust when older build artifacts are present.
    sdist_path = max(sdists, key=lambda path: path.stat().st_mtime_ns)
    with tarfile.open(sdist_path, "r:gz") as tf:
        names = tf.getnames()

    leaked = [
        name
        for name in names
        if "/__pycache__/" in name or name.endswith((".pyc", ".pyo"))
    ]
    assert not leaked, f"Internal/generated files leaked into sdist: {leaked}"


def test_examples_in_sdist():
    """Verify example configuration files are included in source distribution."""
    # Find the source distribution
    dist_dir = Path(__file__).parent.parent.parent / "dist"
    sdists = list(dist_dir.glob("lydite-*.tar.gz"))
    assert len(sdists) > 0, "No source distribution found"

    sdist_path = sdists[0]

    # Check for examples directory
    with tarfile.open(sdist_path, "r:gz") as tf:
        names = tf.getnames()
        example_files = [n for n in names if "/examples/" in n and n.endswith(".yaml")]

        # Should have at least 3-4 example YAML files
        assert len(example_files) >= 3, (
            f"Expected at least 3 example files, found {len(example_files)}: {example_files}"
        )

        # Verify examples/data/ is included
        data_files = [n for n in names if "/examples/data/" in n]
        assert len(data_files) > 0, "examples/data/ directory not included"

        # Verify examples/data/runs/ is NOT included (test data, not for distribution)
        runs_files = [n for n in names if "/examples/data/runs/" in n]
        assert len(runs_files) == 0, (
            f"examples/data/runs/ should be excluded, found: {runs_files}"
        )


def test_pyproject_toml_license_files():
    """Verify pyproject.toml specifies both LICENSE and NOTICE."""
    pyproject_path = Path(__file__).parent.parent.parent / "pyproject.toml"
    content = pyproject_path.read_text()

    # Check for license-files configuration
    assert (
        'license-files = ["LICENSE", "NOTICE"]' in content
        or "license-files = ['LICENSE', 'NOTICE']" in content
    ), "pyproject.toml should specify both LICENSE and NOTICE in license-files"


def test_core_regex_generator_uses_a_permissive_dependency():
    pyproject_path = Path(__file__).parent.parent.parent / "pyproject.toml"
    with pyproject_path.open("rb") as stream:
        dependencies = tomllib.load(stream)["project"]["dependencies"]
    by_name = {Requirement(item).name: item for item in dependencies}

    assert "exrex" not in by_name
    assert by_name["rstr"] == "rstr>=3.2.2,<4"


def test_manifest_in_exists():
    """Verify MANIFEST.in file exists and includes key directives."""
    manifest_path = Path(__file__).parent.parent.parent / "MANIFEST.in"
    assert manifest_path.exists(), "MANIFEST.in file should exist"

    content = manifest_path.read_text()

    # Check for key include directives
    assert "include LICENSE" in content, "MANIFEST.in should include LICENSE"
    assert "include NOTICE" in content, "MANIFEST.in should include NOTICE"
    assert "include README.md" in content, "MANIFEST.in should include README.md"
    assert "include CHANGELOG.md" in content, "MANIFEST.in should include CHANGELOG.md"
    assert "include GOVERNANCE.md" in content, (
        "MANIFEST.in should include GOVERNANCE.md"
    )
    assert "include SUPPORT.md" in content, "MANIFEST.in should include SUPPORT.md"
    assert "include CITATION.cff" in content, "MANIFEST.in should include CITATION.cff"

    # Check for examples
    assert "recursive-include examples" in content, (
        "MANIFEST.in should include examples"
    )

    # Check for exclusions
    assert "prune examples/data/runs" in content, (
        "MANIFEST.in should exclude runs directory"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


class TestTheAllExtraIsComplete:
    """`lydite[all]` must name every implemented optional extra.

    The assertion is derived from the metadata so adding a new extra without
    updating the aggregate is caught automatically.
    """

    META_EXTRAS = {"all", "docs", "dev", "test"}

    def _extras(self):
        import pathlib

        import tomllib

        root = pathlib.Path(__file__).resolve().parents[2]
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        return data["project"]["optional-dependencies"]

    def _named_in_all(self, extras):
        import re

        return set(re.findall(r"lydite\[(\w+)\]", " ".join(extras["all"])))

    def test_there_are_extras_to_check(self):
        """Guards the two below against passing because nothing was found."""
        extras = self._extras()
        assert len(set(extras) - self.META_EXTRAS) > 10

    def test_every_extra_is_named_in_all(self):
        extras = self._extras()
        missing = sorted(set(extras) - self._named_in_all(extras) - self.META_EXTRAS)
        assert not missing, f"defined but missing from `all`: {missing}"

    def test_all_names_nothing_that_does_not_exist(self):
        extras = self._extras()
        unknown = sorted(self._named_in_all(extras) - set(extras))
        assert not unknown, f"named in `all` but not defined: {unknown}"

    def test_core_extras_do_not_require_local_only_extension_packages(self):
        extras = self._extras()
        declared = " ".join(
            requirement for group in extras.values() for requirement in group
        )
        assert "lydite-ml" not in declared
        assert "lydite-llm" not in declared

    def test_extras_do_not_advertise_unimplemented_warehouse_connectors(self):
        extras = self._extras()
        assert {"gsheets", "snowflake", "bigquery"}.isdisjoint(extras)

    def test_scipy_is_declared_somewhere(self):
        """`ks_test` is a registered metric that needs SciPy, and SciPy was in
        no dependency list at all - so the metric was advertised by
        `--list-metrics` and could never run."""
        extras = self._extras()
        declared = " ".join(
            requirement for group in extras.values() for requirement in group
        )
        assert "scipy" in declared
        assert "scipy" in " ".join(extras["stats"])
