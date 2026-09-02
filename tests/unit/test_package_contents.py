"""What the built wheel and sdist actually contain.

The four tests below used to build into the repository's own `dist/`. Two of
them ran `python -m build` there and the other two read whatever
`heldtospec-*.tar.gz` they found, so they depended on an earlier test in the file
having produced one -- and `test_examples_in_sdist` took `sdists[0]`, an
arbitrary glob order, which could assert against an artifact left by any
previous build, including one a developer made by hand.

They now share one build into a temporary directory. That removes the
ordering dependency, the stale-artifact risk, and the writes into the working
tree, and halves the file's cost: `python -m build` creates an isolated
environment each time, and this file ran it twice.

That isolation is also where the file flakes. Under `-n auto` the suite has
failed here once with "Build failed: Creating isolated environment", while
the same tests pass alone, in parallel by themselves, and on a clean re-run.
Several workers building isolated environments at once is the likely cause,
and one build instead of two halves this file's contribution to it.
"""

import importlib.metadata
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
import tomllib

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib

from packaging.requirements import Requirement

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def built_distributions(tmp_path_factory):
    """Build the wheel and sdist once, from a pristine copy of the tree.

    Module-scoped so the four tests that inspect an artifact share one build.
    `--outdir` keeps the result out of the working tree, which is what let a
    stale `dist/` from an earlier run leak into an assertion.

    The build runs against a copy holding only git-tracked files, never the
    working tree itself, because `sdist` merges any existing
    `src/heldtospec.egg-info/SOURCES.txt` into the manifest it is about to write.
    `pip install -e .` creates that file, CONTRIBUTING tells every contributor
    to run it, and `ci.yml` runs it before pytest -- so in the working tree the
    file list is always pre-seeded, and a `MANIFEST.in` line can be deleted
    without any of these tests noticing. Measured on this repository: dropping
    `recursive-include examples ...` costs the sdist 90 entries when built from
    a clean tree and nothing at all when built from a tree with egg-info in it.

    Copying rather than exporting from HEAD keeps uncommitted packaging changes
    under test. It also stops the build writing egg-info back into the tree.
    """
    export = tmp_path_factory.mktemp("export")
    listing = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    )
    for entry in listing.stdout.split(b"\0"):
        if not entry:
            continue
        relative = Path(entry.decode())
        source = REPO_ROOT / relative
        if not source.is_file():  # a tracked file deleted in the working tree
            continue
        destination = export / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())

    outdir = tmp_path_factory.mktemp("distributions")
    completed = subprocess.run(
        [sys.executable, "-m", "build", "--outdir", str(outdir)],
        cwd=export,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, f"Build failed: {completed.stderr[-2000:]}"

    wheels = sorted(outdir.glob("heldtospec-*.whl"))
    sdists = sorted(outdir.glob("heldtospec-*.tar.gz"))
    assert len(wheels) == 1, wheels
    assert len(sdists) == 1, sdists
    return wheels[0], sdists[0]


def test_license_and_notice_in_wheel(built_distributions):
    """Verify LICENSE and NOTICE files are included in wheel distribution."""
    wheel_path, _ = built_distributions

    # Check wheel contents
    with zipfile.ZipFile(wheel_path) as zf:
        names = zf.namelist()

        # Check for LICENSE and NOTICE in dist-info/licenses/
        license_files = [n for n in names if n.endswith("/licenses/LICENSE")]
        notice_files = [n for n in names if n.endswith("/licenses/NOTICE")]

        assert len(license_files) == 1, f"LICENSE not found in wheel. Files: {names}"
        assert len(notice_files) == 1, f"NOTICE not found in wheel. Files: {names}"


def test_documentation_files_in_sdist(built_distributions):
    """Verify all documentation files are included in source distribution."""
    _, sdist_path = built_distributions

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
        # Extract just the filenames (remove heldtospec-x.y.z/ prefix)
        files_in_root = [
            name.split("/", 1)[1]
            for name in names
            if "/" in name and len(name.split("/")) == 2
        ]

        for expected in expected_files:
            assert expected in files_in_root, (
                f"{expected} not found in sdist. Root files: {sorted(files_in_root)}"
            )


def test_python_caches_are_excluded_from_sdist(built_distributions):
    """Release artifacts must not ship local bytecode or cache directories."""
    _, sdist_path = built_distributions
    with tarfile.open(sdist_path, "r:gz") as tf:
        names = tf.getnames()

    leaked = [
        name
        for name in names
        if "/__pycache__/" in name or name.endswith((".pyc", ".pyo"))
    ]
    assert not leaked, f"Internal/generated files leaked into sdist: {leaked}"


def test_examples_in_sdist(built_distributions):
    """Verify example configuration files are included in source distribution."""
    _, sdist_path = built_distributions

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
    """`heldtospec[all]` must name every implemented optional extra.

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

        return set(re.findall(r"heldtospec\[(\w+)\]", " ".join(extras["all"])))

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
        assert "heldtospec-ml" not in declared
        assert "heldtospec-llm" not in declared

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


#: Copyleft families that would place obligations on anyone shipping HeldToSpec.
#: LGPL is checked first and permitted: it is standard for a Python package,
#: which imports rather than links its dependencies. The order matters because
#: the two spellings behave differently -- "LGPL-3.0-only" matches `GPL-[23]`,
#: while the classifier "GNU Lesser General Public License" does not match
#: `GNU General Public` at all, since those words are not adjacent in it. A
#: single pattern with a "Lesser" exclusion flagged one spelling and cleared
#: the other.
_LGPL = re.compile(r"LGPL|Lesser General Public", re.IGNORECASE)
_COPYLEFT = re.compile(r"AGPL|Affero|GPL-[23]|GNU General Public", re.IGNORECASE)


def _is_copyleft(blob: str) -> bool:
    return not _LGPL.search(blob) and bool(_COPYLEFT.search(blob))


def _license_blob(name: str) -> str | None:
    """Every place a distribution may record its license, joined.

    Packages split across three conventions: PEP 639 `License-Expression`
    (pydantic, tabulate), the older `License` field (requests, pyyaml) and
    `License ::` classifiers (polars, rich). Reading only one of them
    reports most of the tree as unlicensed.
    """
    try:
        metadata = importlib.metadata.distribution(name).metadata
    except importlib.metadata.PackageNotFoundError:
        return None
    classifiers = [
        entry
        for entry in (metadata.get_all("Classifier") or [])
        if entry.startswith("License ::")
    ]
    return " ".join(
        filter(
            None,
            [
                metadata.get("License-Expression") or "",
                (metadata.get("License") or "")[:200],
                *classifiers,
            ],
        )
    )


def _declared_dependency_names() -> set[str]:
    """Runtime dependencies plus every extra, which ship to users too."""
    with (Path(__file__).parent.parent.parent / "pyproject.toml").open("rb") as f:
        project = tomllib.load(f)["project"]
    declared = list(project["dependencies"])
    for extra in project.get("optional-dependencies", {}).values():
        declared.extend(extra)
    return {Requirement(item).name for item in declared}


def test_no_declared_dependency_is_copyleft():
    """A GPL or AGPL dependency would impose terms Apache-2.0 does not.

    `test_core_regex_generator_uses_a_permissive_dependency` covers this for
    exrex, the AGPLv3 package that reached the dependency list once and was
    replaced with rstr. It names that one package, so the next one would
    arrive unremarked. This checks the whole declared surface instead.
    """
    flagged = {}
    checked = 0
    for name in sorted(_declared_dependency_names()):
        blob = _license_blob(name)
        if blob is None:
            continue
        checked += 1
        if _is_copyleft(blob):
            flagged[name] = blob[:120]

    assert checked >= 40, (
        f"only {checked} declared dependencies were installed to check, so "
        f"this test is not covering the dependency surface"
    )
    assert not flagged, f"copyleft dependencies declared: {flagged}"


def test_the_copyleft_detector_recognises_what_it_screens_for():
    """Guard: a pattern matching nothing would make the test above vacuous."""
    assert _is_copyleft(
        "License :: OSI Approved :: GNU Affero General Public License v3"
    )
    assert _is_copyleft("AGPLv3+")
    assert _is_copyleft("GPL-3.0-only")
    assert _is_copyleft("License :: OSI Approved :: GNU General Public License v2")
    assert not _is_copyleft("MIT")
    assert not _is_copyleft("License :: OSI Approved :: BSD License")
    assert not _is_copyleft("Apache-2.0 OR BSD-2-Clause")

    # Both spellings of LGPL must land on the same side.
    assert not _is_copyleft("LGPL-3.0-only")
    assert not _is_copyleft(
        "License :: OSI Approved :: GNU Lesser General Public License v3"
    )
