"""`quivra create-plugin` must produce a project that actually works.

The rename step only rewrote `pyproject.toml` and `README.md`, so the
generated project's own test suite still imported the template package and
failed to collect::

    tests/test_metrics.py:7: import quivra_example_plugin.metrics
    ModuleNotFoundError: No module named 'quivra_example_plugin'

The name was also unvalidated, so both of these succeeded and reported
success while producing something unusable::

    create-plugin "../escaped" -o .   wrote outside the -o directory
    create-plugin "my plugin.v2"      made src/my plugin.v2/, never importable
"""

import subprocess
import sys

import pytest

from quivra.cli.create_plugin import create_plugin

TEMPLATE_MARKERS = ("quivra_example_plugin", "quivra-example-plugin")


@pytest.fixture
def made(tmp_path):
    """Generate a plugin and return its path."""
    assert create_plugin("quivra-my-plugin", output_dir=str(tmp_path)) == 0
    project = tmp_path / "quivra-my-plugin"
    assert project.is_dir()
    return project


class TestGeneratedProjectIsUsable:
    def test_no_file_still_references_the_template(self, made):
        offenders = []
        for path in made.rglob("*"):
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if any(marker in text for marker in TEMPLATE_MARKERS):
                offenders.append(str(path.relative_to(made)))
        assert not offenders, f"still reference the template package: {offenders}"

    def test_the_generated_tests_pass(self, made):
        """The whole point of the template: `pytest` works out of the box."""
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/", "-q", "-p", "no:randomly"],
            cwd=made,
            capture_output=True,
            text=True,
            timeout=300,
            env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin:/usr/local/bin"},
        )
        assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]
        assert "ModuleNotFoundError" not in result.stdout + result.stderr

    def test_the_package_directory_is_renamed(self, made):
        assert (made / "src" / "quivra_my_plugin").is_dir()
        assert not (made / "src" / "quivra_example_plugin").exists()

    def test_pyproject_names_the_new_project(self, made):
        content = (made / "pyproject.toml").read_text(encoding="utf-8")
        assert "quivra-my-plugin" in content


class TestNameValidation:
    @pytest.mark.parametrize(
        "name,reason",
        [
            ("../escaped", "not a path"),
            ("sub/nested", "not a path"),
            ("my plugin.v2", "valid Python package"),
            ("2fast", "valid Python package"),
            ("class", "keyword"),
            ("", "empty"),
        ],
    )
    def test_bad_names_are_rejected(self, tmp_path, name, reason, capsys):
        assert create_plugin(name, output_dir=str(tmp_path)) == 1
        assert reason in capsys.readouterr().out

    def test_a_traversing_name_creates_nothing_outside_the_output_dir(self, tmp_path):
        inner = tmp_path / "inner"
        inner.mkdir()
        create_plugin("../escaped", output_dir=str(inner))
        assert not (tmp_path / "escaped").exists(), "wrote outside --output-dir"

    def test_a_good_name_is_still_accepted(self, tmp_path):
        """The risk of validation is rejecting names that were fine."""
        for name in ("quivra-my-plugin", "quivra_my_plugin", "myplugin", "plugin2"):
            target = tmp_path / name
            assert create_plugin(name, output_dir=str(tmp_path)) == 0, name
            assert target.is_dir()


class TestExistingDirectory:
    def test_refuses_to_overwrite(self, tmp_path, capsys):
        (tmp_path / "quivra-my-plugin").mkdir()
        assert create_plugin("quivra-my-plugin", output_dir=str(tmp_path)) == 1
        assert "already exists" in capsys.readouterr().out
