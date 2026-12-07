"""`heldtospec create-plugin` must produce a project that actually works.

The rename step only rewrote `pyproject.toml` and `README.md`, so the
generated project's own test suite still imported the template package and
failed to collect::

    tests/test_metrics.py:7: import heldtospec_example_plugin.metrics
    ModuleNotFoundError: No module named 'heldtospec_example_plugin'

The name was also unvalidated, so both of these succeeded and reported
success while producing something unusable::

    create-plugin "../escaped" -o .   wrote outside the -o directory
    create-plugin "my plugin.v2"      made src/my plugin.v2/, never importable
"""

import subprocess
import sys

import pytest

from heldtospec.cli.create_plugin import create_plugin
from tests.conftest import isolated_env

TEMPLATE_MARKERS = ("heldtospec_example_plugin", "heldtospec-example-plugin")


@pytest.fixture
def made(tmp_path):
    """Generate a plugin and return its path."""
    assert create_plugin("heldtospec-my-plugin", output_dir=str(tmp_path)) == 0
    project = tmp_path / "heldtospec-my-plugin"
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
            env=isolated_env("/usr/bin:/bin:/usr/local/bin", PYTHONPATH="src"),
        )
        assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]
        assert "ModuleNotFoundError" not in result.stdout + result.stderr

    def test_the_package_directory_is_renamed(self, made):
        assert (made / "src" / "heldtospec_my_plugin").is_dir()
        assert not (made / "src" / "heldtospec_example_plugin").exists()

    def test_pyproject_names_the_new_project(self, made):
        content = (made / "pyproject.toml").read_text(encoding="utf-8")
        assert "heldtospec-my-plugin" in content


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
        for name in (
            "heldtospec-my-plugin",
            "heldtospec_my_plugin",
            "myplugin",
            "plugin2",
        ):
            target = tmp_path / name
            assert create_plugin(name, output_dir=str(tmp_path)) == 0, name
            assert target.is_dir()


class TestExistingDirectory:
    def test_refuses_to_overwrite(self, tmp_path, capsys):
        (tmp_path / "heldtospec-my-plugin").mkdir()
        assert create_plugin("heldtospec-my-plugin", output_dir=str(tmp_path)) == 1
        assert "already exists" in capsys.readouterr().out


class TestTheScaffoldTeachesTheRealValidationResult:
    """`heldtospec create-plugin` hands every third-party author this code, so a
    wrong attribute name in it propagates into every plugin written from it.

    `ValidationResult` carries `passed, results, violations, exit_code, config,
    and metadata`.
    The example outputs read `result.metrics` and `result.summary` - neither
    exists - and both accesses were `hasattr`-guarded, so they failed silently.
    With `include_details: true` the webhook example sent::

        {"passed": false, "timestamp": "2026-08-23T16:11:25.469869+00:00"}

    and the file example's `format: detailed` wrote its `--- Metric Details ---`
    header followed by nothing. A documented option that does nothing, in the
    official example.
    """

    def _template_module(self, name):
        import importlib.util
        from pathlib import Path

        import heldtospec.cli

        path = (
            Path(heldtospec.cli.__file__).parent
            / "templates"
            / "plugin"
            / "src"
            / "heldtospec_example_plugin"
            / f"{name}.py"
        )
        spec = importlib.util.spec_from_file_location(f"_tpl_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def _result(self):
        import polars as pl

        from heldtospec.api import ValidationResult
        from heldtospec.errors import ExitCode

        # This said `passed=False`, which the constructor discarded; the
        # scaffold fixture was therefore a *passing* result. `passed` is
        # derived from the exit code now, so it is stated where it belongs.
        return ValidationResult(
            exit_code=ExitCode.THRESHOLD_VIOLATION,
            results=pl.DataFrame(
                {
                    "task_name": ["t", "t"],
                    "metric": ["row_count", "column_null_percentage"],
                    "column": [None, "col_a"],
                    "value": [3.0, 12.5],
                }
            ),
            violations=[
                {
                    "metric": "row_count",
                    "column": None,
                    "value": 3.0,
                    "threshold_type": "min",
                    "threshold": 10.0,
                }
            ],
        )

    def test_validation_result_has_no_metrics_or_summary_attribute(self):
        """Guard: the premise these tests rest on. If `ValidationResult` ever
        grows `metrics`/`summary`, this says so rather than the tests below
        quietly becoming pointless.

        Asserted as two directed claims rather than as equality against a frozen
        field list. The list version broke the moment `validation_exit_code` was
        added - a purely additive change that has nothing to do with what this
        guard is for - and a guard that fails for reasons outside its own remit
        teaches people to edit it without reading it. That is the same
        hand-kept-list problem the audit's other findings turn on.
        """
        import dataclasses

        from heldtospec.api import ValidationResult

        fields = {f.name for f in dataclasses.fields(ValidationResult)}

        # The premise: neither name exists, so the scaffold must not read them.
        assert not {"metrics", "summary"} & fields, (
            "ValidationResult grew a field the plugin scaffold was corrected for; "
            "the tests below need revisiting"
        )

        # And the names the scaffold does read must still be there - a rename
        # would otherwise leave those tests passing against nothing.
        #
        # Readable attributes, not dataclass fields: the scaffold does
        # `result.passed`, and `passed` is a derived property rather than a
        # stored field. Asserting field membership would fail on a change
        # that does not affect the scaffold at all.
        readable = fields | {
            name
            for name, value in vars(ValidationResult).items()
            if isinstance(value, property)
        }
        assert {
            "passed",
            "results",
            "violations",
            "exit_code",
            "config",
            "metadata",
        } <= readable

    def test_the_webhook_payload_carries_the_violations(self):
        outputs = self._template_module("outputs")
        payload = outputs.ExampleWebhookOutput()._build_payload(
            self._result(), include_details=False
        )
        assert payload["violations"], payload
        assert payload["summary"]["violations"] == 1
        assert payload["summary"]["metrics_evaluated"] == 2

    def test_include_details_actually_includes_details(self):
        outputs = self._template_module("outputs")
        payload = outputs.ExampleWebhookOutput()._build_payload(
            self._result(), include_details=True
        )
        assert "metrics" in payload, payload
        assert len(payload["metrics"]) == 2
        assert payload["metrics"][0]["metric"] == "row_count"

    def test_include_details_false_omits_them(self):
        """The case that must stay quiet - the flag has to gate something."""
        outputs = self._template_module("outputs")
        payload = outputs.ExampleWebhookOutput()._build_payload(
            self._result(), include_details=False
        )
        assert "metrics" not in payload

    def test_the_payload_is_json_serialisable(self):
        import json

        outputs = self._template_module("outputs")
        payload = outputs.ExampleWebhookOutput()._build_payload(
            self._result(), include_details=True
        )
        assert json.loads(json.dumps(payload, default=str))

    def test_the_detailed_file_format_writes_the_metrics(self, tmp_path):
        outputs = self._template_module("outputs")
        target = tmp_path / "out.txt"
        outputs.ExampleFileOutput().write(
            self._result(), {"path": str(target), "format": "detailed"}
        )
        text = target.read_text(encoding="utf-8")
        assert "row_count" in text
        assert "column_null_percentage [col_a]" in text
        assert "--- Violations ---" in text

    def test_the_summary_file_format_reports_real_counts(self, tmp_path):
        outputs = self._template_module("outputs")
        target = tmp_path / "out.txt"
        outputs.ExampleFileOutput().write(
            self._result(), {"path": str(target), "format": "summary"}
        )
        text = target.read_text(encoding="utf-8")
        assert "Metrics evaluated: 2" in text
        assert "Violations: 1" in text


class TestEveryConfigSnippetInTheScaffoldLoads:
    """The scaffold's config example was a mapping - `sources: {my_data: {...}}`
    - which `RootConfig` rejects. `sources` is a list, and each source names its
    files. The first thing a plugin author copies has to load."""

    def _snippets(self):
        import re
        from pathlib import Path

        import heldtospec.cli

        root = Path(heldtospec.cli.__file__).parent / "templates" / "plugin"
        found = []
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix not in (".py", ".md"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for match in re.finditer(r"(?m)^(\s*)sources:\s*$", text):
                indent = len(match.group(1))
                lines = text[match.start() :].splitlines()
                block = [lines[0]]
                for line in lines[1:]:
                    if line.strip() and (len(line) - len(line.lstrip())) <= indent:
                        break
                    block.append(line)
                found.append((path.name, "\n".join(x[indent:] for x in block)))
        return found

    def test_the_scan_finds_snippets_at_all(self):
        """Guard: a scan that finds nothing would pass the test below."""
        assert self._snippets()

    def test_each_one_validates(self):
        import yaml

        from heldtospec.config import RootConfig

        failures = []
        for name, snippet in self._snippets():
            data = yaml.safe_load(snippet)
            data.setdefault(
                "validate",
                [
                    {
                        "name": "t",
                        "dataset": data["sources"][0]["name"],
                        "scope": "table",
                        "checks": ["row_count"],
                    }
                ],
            )
            try:
                RootConfig.model_validate(data)
            except Exception as exc:
                failures.append(f"{name}: {type(exc).__name__}")
        assert not failures, failures


class TestTheLinksAPluginDeveloperFollows:
    """`pyproject.toml` pointed plugin developers at `docs/PLUGINS.md`. The real
    file is `docs/plugins.md`, and this is a case where the environment hides
    the bug:

        PLUGINS.md   in directory listing: False   os.path says: True

    On a case-insensitive mount `Path("docs/PLUGINS.md").exists()` is True, so a
    naive check passes while GitHub and a case-sensitive CI runner both 404.
    The directory listing is the authoritative source, and that is what these
    tests use.

    The 2026-08-12 audit recorded this and claimed to have fixed it; five
    references survived, including the one in `pyproject.toml`. mkdocs was
    reporting it the whole time.
    """

    def _repo_root(self):
        from pathlib import Path

        return Path(__file__).resolve().parents[2]

    def _docs_names(self):
        return {p.name for p in (self._repo_root() / "docs").iterdir()}

    def test_case_insensitivity_is_why_a_naive_check_is_not_enough(self):
        """Guard: if this filesystem were case-sensitive the tests below would
        be trivially true, so say which situation we are in."""

        listing_has_it = "PLUGINS.md" in self._docs_names()
        assert not listing_has_it, "docs/PLUGINS.md now exists - revisit these tests"
        # No assertion on Path.exists(): it is True here and False on a
        # case-sensitive filesystem, and both are fine. The point is that the
        # listing, not exists(), is what we check.
        assert (self._repo_root() / "docs" / "plugins.md").is_file()

    def test_no_live_markdown_link_points_at_the_wrong_case(self):
        import re

        failures = []
        for path in sorted((self._repo_root() / "docs").rglob("*.md")):
            # Audit and tracker files discuss the filename in prose.
            if path.name in {
                "AUDIT_BY_FILE.md",
            }:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for match in re.finditer(r"\]\(([^)]*PLUGINS\.md[^)]*)\)", text):
                failures.append(f"{path.name} -> {match.group(1)}")
        assert not failures, failures

    def test_pyproject_points_at_a_file_that_exists_by_that_exact_name(self):
        import re

        text = (self._repo_root() / "pyproject.toml").read_text(encoding="utf-8")
        referenced = re.findall(r"docs/([A-Za-z0-9_.-]+\.md)", text)
        assert referenced, "no docs/ reference found in pyproject.toml"
        missing = [name for name in referenced if name not in self._docs_names()]
        assert not missing, missing

    def test_every_entry_point_group_the_code_reads_is_documented(self):
        """The commented list in pyproject named three of six. `heldtospec.loaders`
        - the one the bundled scaffold uses - was not among them."""
        from heldtospec.plugin_contract import PLUGIN_ENTRY_POINT_GROUPS

        root = self._repo_root()
        read_by_code = set(PLUGIN_ENTRY_POINT_GROUPS)
        assert len(read_by_code) == 6
        pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
        undocumented = sorted(g for g in read_by_code if g not in pyproject)
        assert not undocumented, undocumented
